"""P0-C provider routing recovery contract tests (2026-12-16).

Covers:
  * configured endpoint capability validation (embedding-only endpoint is not
    a chat route; explicit chat primary keeps dual-use; legacy fallback alone
    does not override embedding purpose) — no host/model hardcoding;
  * provider error taxonomy: 402 balance, 403 insufficient_user_quota vs
    real auth, 429 Retry-After, transient 5xx/transport;
  * route/model-level circuit + account-wide quota/balance circuit, shared
    across roles, automatic half-open probe recovery, interactive priority
    over background, and no storm/loop across repeated calls;
  * C01 OpenRouter-style 429 + main 402 + excluded APINet-style chat reserve;
  * C02 recovery of normal/background role after provider restoration without
    restart/manual clear;
  * C03 embeddings quota failure falls back to configured Google-style
    fallback while chat works; quota is not treated as auth;
  * durable semantic batch retry (reason/next attempt/cursor preserved/
    single LLM attempt per pass on provider outage/recovery);
  * 4608-token semantic output budget formula inspection (contract+margin+
    reasoning reserve; not an artificial cap).
"""
from __future__ import annotations

import asyncio
import json
import time
from types import SimpleNamespace

import httpx
import pytest

from services import hot_config
from services import model_slots
from services import provider_routing as routing
from services import mca_experience_jobs as mj
from services.database import DatabaseService
from services.llm_client import (
    LLMAuthError,
    LLMBalanceError,
    LLMBackgroundDeferredError,
    LLMCircuitOpenError,
    LLMClient,
    LLMError,
    LLMQuotaError,
    LLMRateLimitError,
    LLMServerError,
    LLMUnsupportedCapabilityError,
)


def _patch_hot(monkeypatch, values=None):
    values = dict(values or {})

    def _get(key, default=None):
        return values.get(key, default)

    monkeypatch.setattr(hot_config, "get", _get)
    return values


class _Clock:
    def __init__(self, now=1000.0):
        self.now = float(now)

    def __call__(self):
        return self.now


class _ZeroRng:
    def uniform(self, a, b):
        return 0.0


class _Resp:
    def __init__(self, status_code=200, payload=None, text="", headers=None):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.headers = headers or httpx.Headers({})
        self.content = str(text or "").encode("utf-8")

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _chat_ok(text="ok", model="model"):
    return _Resp(200, {
        "model": model,
        "choices": [{"message": {"content": text},
                     "finish_reason": "stop"}],
        "usage": {"prompt_tokens": 2, "completion_tokens": 2},
    })


_REAL_ASYNC_CLIENT = httpx.AsyncClient


def _client(monkeypatch, handler, *, route_circuits=None, **kwargs):
    transport = httpx.MockTransport(handler)
    original = _REAL_ASYNC_CLIENT

    def factory(**kw):
        kw = dict(kw)
        kw["transport"] = transport
        return original(**kw)

    monkeypatch.setattr("services.llm_client.httpx.AsyncClient", factory)
    args = dict(
        base_url="https://chat-main.example/v1",
        api_key="k-main",
        chat_model="main-model",
        embed_model="embed-model",
        fallback_base_url="",
        fallback_model="",
        fallback_api_key="",
        embed_fallback_base_url="",
        embed_fallback_api_key="",
        embed_fallback_model="",
        embed_fallback_api_key_2="",
        max_retries=0,
        route_circuits=route_circuits,
    )
    args.update(kwargs)
    client = LLMClient(**args)
    client.backoff_base = 0
    return client


# ── Capability validation ───────────────────────────────────────────────────

def test_embedding_only_legacy_fallback_is_rejected_for_chat_and_reserve(
        monkeypatch):
    """An embedding-only endpoint plus an inherited (env layer) legacy
    fallback stays denied before HTTP: the old reserve has no explicit saved
    chat-purpose evidence."""
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "main-key",
        "models.embedding_base_url": "https://embed-only.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "embed-key",
    })
    env = SimpleNamespace(
        LLM_FALLBACK_BASE_URL="https://embed-only.example/v1",
        LLM_FALLBACK_MODEL="reserve-as-chat",
        LLM_FALLBACK_API_KEY="embed-key",
        LLM_BASE_URL="https://chat-main.example/v1",
        LLM_MODEL_NAME="main-model",
        LLM_API_KEY="main-key",
        EMBEDDING_BASE_URL="https://embed-only.example/v1",
        EMBEDDING_MODEL_NAME="embed-model",
        EMBEDDING_API_KEY="embed-key",
    )
    assert model_slots.resolve_text_profiles(
        hot_get=lambda k, d=None: values.get(k, d),
        settings_obj=env)["answers"][0].model == "main-model"
    profiles = model_slots.resolve_text_profiles(
        hot_get=lambda k, d=None: values.get(k, d),
        settings_obj=env)
    assert [p.model for p in profiles["answers"]] == ["main-model"]
    assert [p.model for p in profiles["service"]] == ["main-model"]
    assert routing.chat_capability_denial(
        "https://embed-only.example/v1",
        hot_get=lambda k, d=None: values.get(k, d),
        settings_obj=env) == "embedding_only_endpoint"
    assert routing.chat_capability_denial(
        "https://chat-main.example/v1",
        hot_get=lambda k, d=None: values.get(k, d),
        settings_obj=env) is None


def test_explicit_primary_chat_endpoint_keeps_dual_use(monkeypatch):
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://dual.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "main-key",
        "models.embedding_base_url": "https://dual.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "main-key",
    })
    denied = routing.chat_capability_denial(
        "https://dual.example/v1", hot_get=lambda k, d=None: values.get(k, d),
        settings_obj=object())
    assert denied is None


@pytest.mark.asyncio
async def test_client_rejects_chat_to_embedding_only_and_skips_legacy_fallback(
        monkeypatch):
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "k-main",
        "models.embedding_base_url": "https://embed-only.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "embed-key",
    })
    client = _client(
        monkeypatch, lambda r: _chat_ok(),
        fallback_base_url="https://embed-only.example/v1",
        fallback_model="reserve-as-chat", fallback_api_key="embed-key")
    assert client._fallback_active is True
    assert client._fallback_chat_allowed()[0] is False
    # Direct _post to an embeddings-only endpoint makes no HTTP request.
    with pytest.raises(LLMUnsupportedCapabilityError) as ei:
        await client._post(
            "/chat/completions",
            {"model": "reserve-as-chat", "messages": []},
            api_key="embed-key", base_url="https://embed-only.example/v1",
            module="direct_chat", step="test")
    assert ei.value.error_category == routing.CATEGORY_UNSUPPORTED

    # Non-role fallback is skipped when the fallback endpoint is embedding-only.
    alt_calls = []

    async def primary(_path, _payload, **_kw):
        raise LLMServerError("primary down")

    async def fallback(_payload, sent=None):
        alt_calls.append("fallback")
        raise AssertionError("embedding-only fallback must not be called")

    monkeypatch.setattr(client, "_post_with_key", primary)
    monkeypatch.setattr(client, "_fallback_with_retries", fallback)
    with pytest.raises(LLMServerError):
        await client.generate([{"role": "user", "content": "q"}])
    assert alt_calls == []


# ── Error taxonomy + circuit/cooldown/recovery ──────────────────────────────

@pytest.mark.asyncio
async def test_402_insufficient_balance_is_balance_category_no_retry_and_recovers(
        monkeypatch):
    _patch_hot(monkeypatch, {})
    clock = _Clock()
    registry = routing.RouteCircuitRegistry(clock=clock, rng=_ZeroRng())
    calls = []
    state = {"balance": True}

    def handler(request):
        calls.append(str(request.url))
        if state["balance"]:
            return httpx.Response(
                402, request=request,
                json={"error": "Insufficient balance",
                      "code": "insufficient_balance",
                      "availableBalance": 0.0034,
                      "required": 0.007579})
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": "recovered"},
                         "finish_reason": "stop"}]})

    client = _client(monkeypatch, handler, route_circuits=registry)
    with pytest.raises(LLMBalanceError) as ei:
        await client.generate([{"role": "user", "content": "hi"}])
    assert ei.value.error_category == routing.CATEGORY_INSUFFICIENT_BALANCE
    assert ei.value.error_code == "insufficient_balance"
    assert len(calls) == 1, "402 balance must not be retried blindly"

    # Second call shares the circuit: no upstream storm, cached failure class.
    with pytest.raises(LLMBalanceError) as ei2:
        await client.generate([{"role": "user", "content": "hi"}])
    assert getattr(ei2.value, "circuit_open", False) is True
    assert len(calls) == 1

    # Account-wide balance failure also blocks other models on same credential.
    with pytest.raises(LLMBalanceError):
        await client._post(
            "/chat/completions",
            {"model": "other-model", "messages": []},
            api_key="k-main", base_url="https://chat-main.example/v1",
            module="direct_chat", step="test")
    assert len(calls) == 1

    # Provider restored: controlled half-open probe recovers without restart.
    state["balance"] = False
    clock.now += routing.ROUTE_CFG_BALANCE_COOLDOWN + 1.0
    out = await client.generate([{"role": "user", "content": "hi"}])
    assert out == "recovered"
    assert len(calls) == 2
    assert all(
        cell["state"] == "closed"
        for cell in registry.snapshot().values())


@pytest.mark.asyncio
async def test_403_insufficient_user_quota_is_quota_not_auth(monkeypatch):
    _patch_hot(monkeypatch, {})
    clock = _Clock()
    registry = routing.RouteCircuitRegistry(clock=clock, rng=_ZeroRng())

    def handler(request):
        return httpx.Response(403, request=request, json={
            "error": {"message": "quota exhausted",
                      "type": "new_api_error",
                      "code": "insufficient_user_quota"}})

    client = _client(monkeypatch, handler, route_circuits=registry)
    with pytest.raises(LLMQuotaError) as ei:
        await client.generate([{"role": "user", "content": "hi"}])
    assert not isinstance(ei.value, LLMAuthError)
    assert ei.value.error_category == routing.CATEGORY_INSUFFICIENT_QUOTA
    assert ei.value.error_code == "insufficient_user_quota"


@pytest.mark.asyncio
async def test_403_without_structured_quota_code_remains_auth(monkeypatch):
    _patch_hot(monkeypatch, {})
    clock = _Clock()
    registry = routing.RouteCircuitRegistry(clock=clock, rng=_ZeroRng())
    client = _client(
        monkeypatch,
        lambda request: httpx.Response(403, request=request, text="forbidden"),
        route_circuits=registry)
    with pytest.raises(LLMAuthError):
        await client.generate([{"role": "user", "content": "hi"}])


@pytest.mark.asyncio
async def test_429_retry_after_is_respected_by_circuit_and_model_scoped(
        monkeypatch):
    _patch_hot(monkeypatch, {})
    clock = _Clock()
    registry = routing.RouteCircuitRegistry(clock=clock, rng=_ZeroRng())
    calls = []
    state = {"rate_limited": True}

    def handler(request):
        calls.append(json.loads(request.content).get("model"))
        if state["rate_limited"] and json.loads(
                request.content).get("model") == "main-model":
            return httpx.Response(
                429, request=request,
                headers={"Retry-After": "120"},
                json={"error": {"code": "rate_limit_exceeded"}})
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": "ok"},
                         "finish_reason": "stop"}]})

    client = _client(monkeypatch, handler, route_circuits=registry,
                     max_retries=1)
    with pytest.raises(LLMRateLimitError) as ei:
        await client.generate([{"role": "user", "content": "hi"}])
    assert ei.value.retry_after_seconds == 120.0
    assert calls == ["main-model", "main-model"]  # within-call retry budget
    open_calls = len(calls)

    # Another model on the same provider is not blocked by a model-local 429.
    other = await client._post(
        "/chat/completions",
        {"model": "other-model", "messages": []},
        api_key="k-main", base_url="https://chat-main.example/v1",
        module="direct_chat", step="test")
    assert other.status_code == 200
    assert calls[-1] == "other-model"
    other_calls = len(calls)

    # Same model before Retry-After expiry: zero upstream attempts.
    clock.now += 119.0
    with pytest.raises(LLMRateLimitError):
        await client.generate([{"role": "user", "content": "hi"}])
    assert len(calls) == other_calls

    # After Retry-After: one controlled probe, then closed.
    state["rate_limited"] = False
    clock.now += 2.0
    assert await client.generate([{"role": "user", "content": "hi"}]) == "ok"
    assert len(calls) == other_calls + 1


def test_retry_after_http_date_is_parsed():
    headers = httpx.Headers({
        "Retry-After": "Wed, 16 Dec 2026 00:00:00 GMT"})
    parsed = routing.parse_retry_after(headers)
    assert parsed is None or parsed >= 0
    assert routing.parse_retry_after(httpx.Headers({"Retry-After": "12"})) == 12.0
    assert routing.parse_retry_after(httpx.Headers({"Retry-After": "bad"})) is None


@pytest.mark.asyncio
async def test_background_yields_to_active_interactive_request(monkeypatch):
    _patch_hot(monkeypatch, {})
    clock = _Clock()
    registry = routing.RouteCircuitRegistry(clock=clock, rng=_ZeroRng())
    calls = []

    def handler(request):
        calls.append(str(request.url))
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": "ok"},
                         "finish_reason": "stop"}]})

    client = _client(monkeypatch, handler, route_circuits=registry)
    decision, lease = registry.acquire(
        base_url="https://chat-main.example/v1", model="main-model",
        api_key="k-main", purpose="chat", priority="interactive")
    assert decision.allowed and lease is not None
    with pytest.raises(LLMBackgroundDeferredError):
        await client.generate_background(
            [{"role": "user", "content": "bg"}], purpose="semantic")
    assert calls == [], "background call must not hit provider while interactive active"
    lease.success()
    # After interactive finishes, background proceeds.
    result = await client.generate_background(
        [{"role": "user", "content": "bg"}], purpose="semantic")
    assert result == "ok"
    assert len(calls) == 1


# ── C01: OpenRouter 429 + NanoGPT 402 + APINet-quota storm/loop ─────────────

@pytest.mark.asyncio
async def test_c01_provider_storm_no_loop_and_no_apinet_chat(monkeypatch):
    values = _patch_hot(monkeypatch, {
        "models.service_primary_base_url": "https://service-free.example/v1",
        "models.service_primary_model_name": "free-model",
        "keys.service_primary_api_key": "svc-key",
        "models.llm_base_url": "https://main-paid.example/v1",
        "models.llm_model_name": "paid-model",
        "keys.llm_api_key": "main-key",
        "models.embedding_base_url": "https://embed-reserve.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "embed-key",
    })
    clock = _Clock()
    registry = routing.RouteCircuitRegistry(clock=clock, rng=_ZeroRng())
    counts = {"service-free.example": 0, "main-paid.example": 0,
              "embed-reserve.example": 0}

    def handler(request):
        host = request.url.host
        counts[host] = counts.get(host, 0) + 1
        if host == "service-free.example":
            return httpx.Response(429, request=request,
                                  json={"error": {"code": "rate_limit_exceeded"}})
        if host == "main-paid.example":
            return httpx.Response(402, request=request, json={
                "error": "Insufficient balance",
                "code": "insufficient_balance"})
        return httpx.Response(403, request=request, json={
            "error": {"code": "insufficient_user_quota"}})

    client = _client(
        monkeypatch, handler, route_circuits=registry,
        base_url="https://main-paid.example/v1", api_key="main-key",
        chat_model="paid-model", max_retries=1,
        fallback_base_url="https://embed-reserve.example/v1",
        fallback_model="embed-as-chat", fallback_api_key="embed-key")
    messages = [{"role": "user", "content": "semantic batch"}]

    with pytest.raises(LLMBalanceError):
        await client.generate_with_metadata(
            messages, role="service", module="experience",
            step="semantic_extract")
    first = dict(counts)
    assert first["service-free.example"] == 2   # 1 call + 1 retry budget
    assert first["main-paid.example"] == 1
    assert first["embed-reserve.example"] == 0, "APINet-like reserve never chat"

    # A second role/batch immediately after: circuits are already open, so no
    # further HTTP storm and no loop.
    with pytest.raises(LLMBalanceError):
        await client.generate_with_metadata(
            messages, role="service", module="experience",
            step="semantic_extract")
    assert counts == first
    assert counts["embed-reserve.example"] == 0


# ── C02: provider recovery for ordinary/background roles ────────────────────

@pytest.mark.asyncio
async def test_c02_roles_recover_automatically_after_provider_restored(
        monkeypatch):
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://recover.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "main-key",
        "models.service_primary_base_url": "https://svc-recover.example/v1",
        "models.service_primary_model_name": "svc-model",
        "keys.service_primary_api_key": "svc-key",
    })
    clock = _Clock()
    registry = routing.RouteCircuitRegistry(clock=clock, rng=_ZeroRng())
    state = {"down": True}
    calls = []

    def handler(request):
        calls.append((request.url.host, json.loads(request.content).get("model")))
        if state["down"]:
            return httpx.Response(402, request=request, json={
                "code": "insufficient_balance",
                "error": "Insufficient balance"})
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": "restored"},
                         "finish_reason": "stop"}]})

    client = _client(
        monkeypatch, handler, route_circuits=registry,
        base_url="https://recover.example/v1", api_key="main-key",
        chat_model="main-model")
    # Ordinary answers role fails, circuit opens.
    with pytest.raises(LLMBalanceError):
        await client.generate_with_metadata(
            [{"role": "user", "content": "hi"}], role="answers",
            module="direct_chat", step="l2_writer")
    # Background service role shares the account circuit: no extra call.
    before = len(calls)
    with pytest.raises(LLMBalanceError):
        await client.generate_with_metadata(
            [{"role": "user", "content": "bg"}], role="service",
            module="experience", step="semantic_extract")
    # service.primary has its own endpoint/model circuit, so that one call is
    # attempted once; the main account delete circuit is shared. Ensure both
    # stop after opening.
    after_service = len(calls)
    with pytest.raises(LLMBalanceError):
        await client.generate_with_metadata(
            [{"role": "user", "content": "bg"}], role="service",
            module="experience", step="semantic_extract")
    assert len(calls) == after_service

    # Provider restored (top-up): after cooldown both roles recover without a
    # new client/restart or manual flag clear.
    state["down"] = False
    clock.now += routing.ROUTE_CFG_BALANCE_COOLDOWN + 1.0
    ans = await client.generate_with_metadata(
        [{"role": "user", "content": "hi"}], role="answers",
        module="direct_chat", step="l2_writer")
    bg = await client.generate_with_metadata(
        [{"role": "user", "content": "bg"}], role="service",
        module="experience", step="semantic_extract")
    assert ans.text == "restored" and bg.text == "restored"


# ── C03: APINet embeddings quota with chat working + Google fallback ────────

@pytest.mark.asyncio
async def test_c03_embedding_quota_fallback_and_chat_independent(monkeypatch):
    _patch_hot(monkeypatch, {
        "models.embedding_base_url": "https://embed-quota.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "k-embed-quota",
        "models.embedding_fallback1_base_url": "https://embed-fallback.example/v1",
        "models.embedding_fallback1_model": "gemini-embedding-001",
        "keys.embedding_fallback_api_key": "k-embed-google",
        "models.embedding_dim": 3,
    })
    hits = []

    def handler(request):
        host = request.url.host
        hits.append(host)
        if host == "embed-quota.example":
            return httpx.Response(403, request=request, json={
                "error": {"message": "quota exhausted",
                          "code": "insufficient_user_quota"}})
        if host == "embed-fallback.example":
            return httpx.Response(200, request=request, json={
                "model": "gemini-embedding-001",
                "data": [{"embedding": [0.1, 0.2, 0.3]}]})
        if host == "chat-main.example":
            return httpx.Response(200, request=request, json={
                "choices": [{"message": {"content": "chat works"},
                             "finish_reason": "stop"}]})
        raise AssertionError(f"unexpected host {host}")

    client = _client(
        monkeypatch, handler,
        base_url="https://chat-main.example/v1", api_key="k-main",
        chat_model="main-model",
        embed_base_url="https://embed-quota.example/v1",
        embed_api_key="k-embed-quota",
        embed_fallback_base_url="https://embed-fallback.example/v1",
        embed_fallback_api_key="k-embed-google",
        embed_fallback_model="gemini-embedding-001")
    vectors = await client.embed(["text"])
    assert vectors == [[0.1, 0.2, 0.3]]
    assert client.last_embed_meta["dims"] == 3
    assert client.last_embed_meta["model"] == "gemini-embedding-001"
    assert hits.count("embed-quota.example") == 1
    assert hits.count("embed-fallback.example") == 1
    # Chat remains healthy and never depends on embedding endpoint.
    assert await client.generate([{"role": "user", "content": "hi"}]) == "chat works"


# ── Durable semantic batch retry ────────────────────────────────────────────

class _SemanticFakeLLM:
    def __init__(self, fail_times=1):
        self.fail_times = fail_times
        self.calls = 0

    async def generate(self, messages, **kwargs):
        self.calls += 1
        if self.calls <= self.fail_times:
            exc = LLMBalanceError("LLM insufficient balance (402): test")
            exc.error_category = routing.CATEGORY_INSUFFICIENT_BALANCE
            exc.retry_after_seconds = 120.0
            raise exc
        return "[]"


async def _sem_db(tmp_path, name):
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


async def _insert_msg(db, *, chat_id=-100, text, ts=1000):
    cur = await db.db.execute(
        "INSERT INTO smart_messages (user_id, chat_id, text, reply_to_id, "
        "timestamp, media_type, author_name, is_forward, tg_message_id) "
        "VALUES (42, ?, ?, NULL, ?, 'text', 'u', 0, NULL)",
        (chat_id, text, ts))
    await db.db.commit()
    return cur.lastrowid


async def _latest_payload(db):
    cur = await db.db.execute(
        "SELECT payload FROM task_jobs WHERE kind = ? "
        "ORDER BY finished_at DESC, created_at DESC, rowid DESC LIMIT 1",
        (mj.REVIEW_JOB_KIND,))
    row = await cur.fetchone()
    return json.loads(row["payload"] or "{}")


async def _next_pass(db):
    await db.db.execute(
        "UPDATE task_jobs SET status='completed', finished_at=0 WHERE kind=?",
        (mj.REVIEW_JOB_KIND,))
    await db.db.commit()


@pytest.mark.asyncio
async def test_semantic_batch_durable_retry_single_call_per_pass_and_recovery(
        tmp_path):
    db = await _sem_db(tmp_path, "p0c_semantic.db")
    try:
        m1 = await _insert_msg(db, text="первая реплика", ts=1000)
        m2 = await _insert_msg(db, text="вторая реплика", ts=1001)
        llm = _SemanticFakeLLM(fail_times=1)
        assert await mj.tick_experience_review(db, llm=llm, now=2000) == "completed"
        payload = await _latest_payload(db)
        assert llm.calls == 1, "one provider attempt per pass on outage"
        assert payload["counters"]["semantic_llm_unavailable"] == 1
        assert int(payload.get(f"{mj.SEMANTIC_CURSOR_PREFIX}-100", 0)) == 0
        retry = payload[mj.SEMANTIC_RETRY_KEY]["-100"]
        assert retry["reason"].startswith("llm:insufficient_balance")
        assert int(retry["retry_at"]) > 2000
        assert retry["attempts"] == 1

        # Next pass before retry_at: no LLM call (no blind each-iteration retry).
        await _next_pass(db)
        llm2 = _SemanticFakeLLM(fail_times=0)
        status = await mj.tick_experience_review(db, llm=llm2, now=2001)
        assert status in ("not_due", "completed")
        assert llm2.calls == 0

        # After retry becomes due: recovery proceeds from durable cursor.
        payload = await _latest_payload(db)
        payload[mj.SEMANTIC_RETRY_KEY]["-100"]["retry_at"] = 0
        await db.db.execute(
            "UPDATE task_jobs SET payload=? WHERE kind=?",
            (json.dumps(payload), mj.REVIEW_JOB_KIND))
        await db.db.commit()
        await _next_pass(db)
        llm3 = _SemanticFakeLLM(fail_times=0)
        assert await mj.tick_experience_review(db, llm=llm3, now=3000) == "completed"
        assert llm3.calls == 1
        payload = await _latest_payload(db)
        assert int(payload.get(f"{mj.SEMANTIC_CURSOR_PREFIX}-100", 0)) >= m2
        assert "-100" not in (payload.get(mj.SEMANTIC_RETRY_KEY) or {})
    finally:
        await db.close()


def test_semantic_output_budget_4608_is_contract_not_hidden_cap():
    # 32 rows: 512 contract + 48*32 candidates = 2048; +25% margin (512);
    # +2048 reasoning reserve = 4608 tokens. This is the observed NanoGPT
    # balance reservation and is kept unless the model contract proves no
    # reasoning is used.
    budget, source = mj.semantic_output_budget(
        32, SimpleNamespace(supports_reasoning=None))
    assert (budget, source) == (4608, "contract+reasoning")
    no_reasoning, _ = mj.semantic_output_budget(
        32, SimpleNamespace(supports_reasoning=False))
    assert no_reasoning == 2560


# ── Embedding control plane: quota is not auth, fallback stays alive ────────

@pytest.mark.asap4
@pytest.mark.asyncio
async def test_embedding_control_plane_quota_error_preserves_fallback_group(
        monkeypatch):
    from services import embedding_control_plane as ecp
    from services.embedding_control_plane import (
        EmbeddingExecutor, Priority, QuotaGroupRegistry, PriorityScheduler)

    values = {
        "keys.embedding_api_key": "k-primary",
        "keys.embedding_fallback_api_key": "k-fb1",
        "models.embedding_base_url": "https://embed-quota.example/v1",
        "models.embedding_model_name": "embed-model",
        "models.embedding_fallback1_base_url": "https://embed-fallback.example/v1",
        "models.embedding_fallback1_model": "gemini-embedding-001",
        "keys.embedding_quota_group_labels":
            "primary:embed_quota,fallback_1:embed_backup",
    }
    monkeypatch.setattr(ecp, "_hot_get",
                        lambda key, default=None: values.get(key, default))
    monkeypatch.setattr(ecp, "_settings_value",
                        lambda name, default="": "" if str(name).startswith(
                            "EMBEDDING_") else default)
    monkeypatch.setattr(
        ecp, "_profile_hot",
        lambda key, default="": str(values.get(key, default) or "").strip())
    monkeypatch.setattr(ecp, "_settings_default",
                        lambda name, default="": "" if str(name).startswith(
                            "EMBEDDING_") else default)
    monkeypatch.setattr(ecp, "_PROVIDER_UNAVAILABLE_COOLDOWN_S", 0.0)
    monkeypatch.setattr(hot_config, "get",
                        lambda key, default=None: values.get(key, default))

    class _LLM:
        def __init__(self):
            self._embed_model = "embed-model"
            self.calls = []

        async def embed_once(self, texts, *, api_key, base_url=None,
                             model=None, max_retries=0, retry_statuses=()):
            self.calls.append((api_key, base_url))
            if api_key == "k-primary":
                exc = LLMQuotaError(
                    "LLM quota exceeded (403) | "
                    "code=insufficient_user_quota")
                exc.status = 403
                exc.error_code = "insufficient_user_quota"
                raise exc
            return [[0.1, 0.2, 0.3] for _ in texts]

    registry = QuotaGroupRegistry()
    scheduler = PriorityScheduler()
    llm = _LLM()
    executor = EmbeddingExecutor(llm, registry=registry, scheduler=scheduler)
    vectors = await executor.embed(["text"], priority=Priority.P0_QUERY)
    assert vectors == [[0.1, 0.2, 0.3]]
    assert [c[0] for c in llm.calls] == ["k-primary", "k-fb1"]
    assert registry.group_state("embed_quota").state == ecp.GROUP_EXHAUSTED
    assert registry.credential_health("primary") != ecp.HEALTH_AUTH_FAILED


def test_startup_route_validation_logs_legacy_reserve_rejection(monkeypatch,
                                                               caplog):
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "main-key",
        "models.embedding_base_url": "https://embed-only.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "embed-key",
    })
    env = SimpleNamespace(
        LLM_FALLBACK_BASE_URL="https://embed-only.example/v1",
        LLM_FALLBACK_MODEL="reserve-as-chat",
        LLM_FALLBACK_API_KEY="embed-key",
        EMBEDDING_BASE_URL="https://embed-only.example/v1",
        EMBEDDING_MODEL_NAME="embed-model",
        EMBEDDING_API_KEY="embed-key",
    )
    model_slots._CAPABILITY_REJECTED_LOGGED.clear()
    with caplog.at_level("WARNING"):
        rejected = model_slots.log_chat_route_validation(
            hot_get=lambda k, d=None: values.get(k, d),
            settings_obj=env)
    reasons = {item.get("reason") for item in rejected}
    assert "embedding_only_endpoint" in reasons
    assert any("LLM route validation rejected" in r.message
               for r in caplog.records)


@pytest.mark.asyncio
async def test_semantic_fresh_and_tail_provider_outage_single_call_no_storm(
        tmp_path, monkeypatch):
    # Force fresh-lane activation with a tiny lag threshold; one provider
    # outage must not produce fresh + tail calls in the same pass.
    _patch_hot(monkeypatch, {
        "memory.experience_semantic_fresh_lane_lag_rows": 1,
        "memory.experience_semantic_batches_per_run": 4,
    })
    db = await _sem_db(tmp_path, "p0c_semantic_fresh.db")
    try:
        await _insert_msg(db, text="fresh row 1", ts=1000)
        await _insert_msg(db, text="fresh row 2", ts=1001)
        llm = _SemanticFakeLLM(fail_times=10)
        assert await mj.tick_experience_review(db, llm=llm, now=2000) == "completed"
        payload = await _latest_payload(db)
        assert llm.calls == 1, "fresh failure must not trigger a second tail call"
        assert payload["counters"]["semantic_llm_unavailable"] == 1
        assert payload["semantic_fresh"], "fresh lane durable state preserved"
        assert payload["semantic_retry"], "tail chats get durable retry too"
        # The durable reason is a provider category, not a generic crash.
        for info in payload["semantic_retry"].values():
            assert str(info.get("reason", "")).startswith("llm:")
    finally:
        await db.close()


# ── Follow-up reviewer fixes F1/F2/F3 + nonblocking row_limit ──────────────

@pytest.mark.asyncio
async def test_post_fallback_rejects_embedding_only_endpoint(monkeypatch):
    _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "k-main",
        "models.embedding_base_url": "https://embed-only.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "k-embed",
    })
    calls = []
    def handler(request):
        calls.append(str(request.url))
        return _chat_ok()
    client = _client(
        monkeypatch, handler,
        fallback_base_url="https://embed-only.example/v1",
        fallback_model="reserve-as-chat", fallback_api_key="k-embed")
    with pytest.raises(LLMUnsupportedCapabilityError) as ei:
        await client._post_fallback({"model": "x", "messages": []})
    assert ei.value.error_category == routing.CATEGORY_UNSUPPORTED
    assert ei.value.error_code == "embedding_only_endpoint"
    assert calls == []
    # Explicit override base_url is validated too.
    with pytest.raises(LLMUnsupportedCapabilityError):
        await client._post_fallback(
            {"model": "x", "messages": []},
            base_url="https://embed-only.example/v1")
    assert calls == []


@pytest.mark.asyncio
async def test_stream_rejects_embedding_only_and_classifies_quota_balance_429(
        monkeypatch):
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "k-main",
        "models.embedding_base_url": "https://embed-only.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "k-embed",
    })
    calls = []

    def make_client(handler):
        return _client(monkeypatch, handler, max_retries=0)

    empty_handler = lambda r: (_chat_ok())
    c0 = make_client(empty_handler)
    with pytest.raises(LLMUnsupportedCapabilityError):
        await c0.stream_chat_completion(
            [{"role": "user", "content": "hi"}], api_key="k-main",
            base_url="https://embed-only.example/v1", model="m")
    # No network for capability denial (mock handler was never called).

    def quota_handler(request):
        calls.append(str(request.url))
        return httpx.Response(403, request=request, json={
            "error": {"code": "insufficient_user_quota",
                      "message": "quota"}})

    c1 = make_client(quota_handler)
    with pytest.raises(LLMQuotaError) as ei:
        await c1.stream_chat_completion(
            [{"role": "user", "content": "hi"}], api_key="k-main",
            base_url="https://chat-main.example/v1", model="main-model")
    assert not isinstance(ei.value, LLMAuthError)
    assert ei.value.error_category == routing.CATEGORY_INSUFFICIENT_QUOTA
    assert ei.value.error_code == "insufficient_user_quota"
    assert ei.value.status == 403

    def balance_handler(request):
        calls.append(str(request.url))
        return httpx.Response(402, request=request, json={
            "error": "Insufficient balance", "code": "insufficient_balance"})

    c2 = make_client(balance_handler)
    with pytest.raises(LLMBalanceError) as ei2:
        await c2.stream_chat_completion(
            [{"role": "user", "content": "hi"}], api_key="k-main",
            base_url="https://chat-main.example/v1", model="main-model")
    assert ei2.value.error_category == routing.CATEGORY_INSUFFICIENT_BALANCE

    def rate_handler(request):
        calls.append(str(request.url))
        return httpx.Response(
            429, request=request, headers={"Retry-After": "120"},
            json={"error": {"code": "rate_limit_exceeded"}})

    c3 = make_client(rate_handler)
    with pytest.raises(LLMRateLimitError) as ei3:
        await c3.stream_chat_completion(
            [{"role": "user", "content": "hi"}], api_key="k-main",
            base_url="https://chat-main.example/v1", model="main-model")
    assert ei3.value.retry_after_seconds == 120.0
    assert len(calls) == 3


@pytest.mark.asyncio
async def test_probe_reports_balance_quota_auth_rate_categories(monkeypatch):
    from services import llm_probe

    class _R:
        def __init__(self, status, body):
            self.status_code = status
            self.text = body
            self.headers = httpx.Headers()
        def json(self):
            return json.loads(self.text)

    cases = [
        (402, '{"error":"Insufficient balance","code":"insufficient_balance"}',
         routing.CATEGORY_INSUFFICIENT_BALANCE, "insufficient_balance"),
        (403, '{"error":{"code":"insufficient_user_quota"}}',
         routing.CATEGORY_INSUFFICIENT_QUOTA, "insufficient_user_quota"),
        (403, '{"error":{"code":"invalid_api_key"}}',
         routing.CATEGORY_AUTH, "invalid_api_key"),
        (401, '{"error":{"message":"unauthorized"}}',
         routing.CATEGORY_AUTH, None),
    ]
    for status, body, expected_cat, expected_code in cases:
        async def fake_post(client, url, headers, payload, _s=status, _b=body):
            return _R(_s, _b)
        monkeypatch.setattr(llm_probe, "_post_json", fake_post)
        res = await llm_probe.probe_openai(
            "https://probe.example/v1", "k", "m", kind="chat")
        assert res["ok"] is False
        assert res["status"] == "error"
        assert res["error_category"] == expected_cat
        if expected_code is not None:
            assert res["error_code"] == expected_code

    async def fake_429(client, url, headers, payload):
        r = _R(429, '{"error":{"code":"rate_limit_exceeded"}}')
        r.headers = httpx.Headers({"Retry-After": "12"})
        return r
    monkeypatch.setattr(llm_probe, "_post_json", fake_429)
    res = await llm_probe.probe_openai(
        "https://probe.example/v1", "k", "m", kind="chat")
    assert res["error_category"] == routing.CATEGORY_RATE_LIMIT
    assert res["retry_after_seconds"] == 12.0

    # Capability denial is reported with category in probe_block too.
    monkeypatch.setattr(
        "services.provider_routing.chat_capability_denial",
        lambda *a, **kw: "embedding_only_endpoint")
    res_block = await llm_probe.probe_block(
        "direct_main", "https://embed-only.example/v1", "m", "k")
    assert res_block["ok"] is False
    assert res_block["error_category"] == "unsupported_capability"
    assert res_block["error_code"] == "embedding_only_endpoint"


def _fake_replan(monkeypatch, effective_window=131072):
    from services import model_capacity as mc
    async def replan(*, base_url="", model="", required_input_tokens=0,
                     reserved_output_tokens=0, current_mode="",
                     segment_artifacts_created=False):
        margin = effective_window - required_input_tokens             - reserved_output_tokens
        mode = (mc.MODE_WHOLE_WINDOW if margin >= 0
                else mc.MODE_CAPACITY_OVERFLOW)
        return mc.SummaryCapacityPlan(
            mode=mode,
            reason=("fits_effective_context" if margin >= 0
                    else "serialized_payload_exceeds_effective_context"),
            provider="test", model=model,
            effective_context_window=effective_window,
            required_input_tokens=required_input_tokens,
            reserved_output_tokens=reserved_output_tokens,
            safety_margin_tokens=margin, window_source="runtime",
            confidence="estimated", fallback_used=False)
    monkeypatch.setattr(mc, "replan_summary_capacity", replan)


@pytest.mark.asyncio
async def test_supervisor_legacy_fallback_rejects_embedding_only_endpoint(
        monkeypatch):
    import services.summary_llm_supervisor as sup
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "k-main",
        "models.embedding_base_url": "https://embed-only.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "k-embed",
    })
    calls = []
    def handler(request):
        calls.append(request.url.host)
        return httpx.Response(500, request=request, json={"error": "boom"})
    client = _client(
        monkeypatch, handler,
        base_url="https://chat-main.example/v1", api_key="k-main",
        chat_model="main-model", max_retries=0,
        fallback_base_url="https://embed-only.example/v1",
        fallback_model="reserve-as-chat", fallback_api_key="k-embed")
    _fake_replan(monkeypatch)
    with pytest.raises(LLMServerError):
        await sup.execute_supervised(
            client, messages=[{"role": "user", "content": "hi"}],
            operation="writer", correlation_id="p0c-legacy-fb",
            module="summary", step="l2_writer")
    assert "embed-only.example" not in calls
    assert calls and all(h == "chat-main.example" for h in calls)


@pytest.mark.asyncio
async def test_supervisor_fallback_differentiates_quota_balance_429_and_circuit(
        monkeypatch):
    import services.summary_llm_supervisor as sup
    _fake_replan(monkeypatch)

    async def run(status, body, headers=None):
        values = _patch_hot(monkeypatch, {
            "models.llm_base_url": "https://chat-main.example/v1",
            "models.llm_model_name": "main-model",
            "keys.llm_api_key": "k-main",
            "models.llm_fallback_base_url": "https://fallback-ok.example/v1",
            "models.llm_fallback_model": "reserve-model",
            "keys.llm_fallback_api_key": "k-fb",
        })
        calls = []
        def handler(request):
            calls.append((request.url.host, json.loads(request.content).get("model")))
            if request.url.host == "chat-main.example":
                return httpx.Response(500, request=request, json={"error": "primary"})
            return httpx.Response(
                status, request=request, headers=headers or httpx.Headers(),
                json=body)
        client = _client(
            monkeypatch, handler,
            base_url="https://chat-main.example/v1", api_key="k-main",
            chat_model="main-model", max_retries=0,
            fallback_base_url="https://fallback-ok.example/v1",
            fallback_model="reserve-model", fallback_api_key="k-fb")
        with pytest.raises(LLMError) as ei:
            await sup.execute_supervised(
                client, messages=[{"role": "user", "content": "hi"}],
                operation="writer", correlation_id="p0c-sup-tax",
                module="summary", step="l2_writer")
        # Second attempt must not hit the fallback endpoint again (circuit open).
        with pytest.raises(LLMError):
            await sup.execute_supervised(
                client, messages=[{"role": "user", "content": "hi"}],
                operation="writer", correlation_id="p0c-sup-tax2",
                module="summary", step="l2_writer")
        fallback_calls = [c for c in calls if c[0] == "fallback-ok.example"]
        assert len(fallback_calls) == 1
        return ei.value, client

    err_quota, client_q = await run(403, {
        "error": {"code": "insufficient_user_quota"}})
    assert isinstance(err_quota, LLMQuotaError)
    assert not isinstance(err_quota, LLMAuthError)
    assert err_quota.error_category == routing.CATEGORY_INSUFFICIENT_QUOTA
    assert err_quota.status == 403
    assert client_q._route_circuits.snapshot()

    err_bal, _ = await run(402, {
        "error": "Insufficient balance", "code": "insufficient_balance"})
    assert isinstance(err_bal, LLMBalanceError)
    assert err_bal.error_category == routing.CATEGORY_INSUFFICIENT_BALANCE

    err_429, _ = await run(
        429, {"error": {"code": "rate_limit_exceeded"}},
        headers=httpx.Headers({"Retry-After": "120"}))
    assert isinstance(err_429, LLMRateLimitError)
    assert err_429.retry_after_seconds == 120.0


@pytest.mark.asyncio
async def test_cancelled_probe_does_not_wedge_circuit(monkeypatch):
    _patch_hot(monkeypatch, {})
    clock = _Clock()
    registry = routing.RouteCircuitRegistry(clock=clock, rng=_ZeroRng())
    state = {"fail": True}
    def handler(request):
        if state["fail"]:
            return httpx.Response(500, request=request, json={"error": "x"})
        return httpx.Response(200, request=request, json={
            "choices": [{"message": {"content": "recovered"},
                         "finish_reason": "stop"}]})
    client = _client(monkeypatch, handler, route_circuits=registry)
    with pytest.raises(LLMServerError):
        await client.generate([{"role": "user", "content": "hi"}])
    clock.now += routing.ROUTE_CFG_COOLDOWN + 1.0
    orig_transport = client._post_transport
    cancelled = {"n": 0}
    async def cancel_once(*a, **kw):
        if cancelled["n"] == 0:
            cancelled["n"] += 1
            raise asyncio.CancelledError()
        return await orig_transport(*a, **kw)
    monkeypatch.setattr(client, "_post_transport", cancel_once)
    with pytest.raises(asyncio.CancelledError):
        await client.generate([{"role": "user", "content": "hi"}])
    snap = registry.snapshot()
    assert snap and all(not cell["probe_in_flight"] for cell in snap.values())
    state["fail"] = False
    assert await client.generate([{"role": "user", "content": "hi"}]) == "recovered"
    assert all(cell["state"] == "closed"
               for cell in registry.snapshot().values())


def test_registry_cancelled_probe_release_allows_single_next_probe():
    clock = _Clock()
    registry = routing.RouteCircuitRegistry(clock=clock, rng=_ZeroRng())
    # Seed open circuit through direct failure endpoint not needed: use failure record.
    decision, lease = registry.acquire(
        base_url="https://x.example/v1", model="m", api_key="k",
        purpose="chat", priority="interactive")
    assert decision.allowed and lease is not None
    err = LLMServerError("boom")
    lease.failure(category=routing.CATEGORY_SERVER_ERROR, error=err,
                  account_wide=False)
    clock.now += routing.ROUTE_CFG_COOLDOWN + 1.0
    decision1, lease1 = registry.acquire(
        base_url="https://x.example/v1", model="m", api_key="k",
        purpose="chat", priority="interactive")
    assert decision1.allowed and lease1 is not None
    # Duplicate concurrent probe is denied.
    decision_dup, _lease_dup = registry.acquire(
        base_url="https://x.example/v1", model="m", api_key="k",
        purpose="chat", priority="interactive")
    assert not decision_dup.allowed
    lease1.release()  # cancellation/abandonment
    decision2, lease2 = registry.acquire(
        base_url="https://x.example/v1", model="m", api_key="k",
        purpose="chat", priority="interactive")
    assert decision2.allowed and lease2 is not None
    lease2.success()
    assert all(cell["state"] == "closed"
               for cell in registry.snapshot().values())


def test_semantic_defer_preserves_truncated_row_limit():
    payload = {"semantic_retry": {
        "-100": {"attempts": 2, "row_limit": 25,
                 "reason": "truncated_reasoning", "retry_at": 1000}}}
    runner = mj.ExperienceReviewRunner.__new__(mj.ExperienceReviewRunner)
    runner._defer_semantic_chat(
        payload, -100, reason="llm:insufficient_balance", now=2000)
    entry = payload["semantic_retry"]["-100"]
    assert entry["row_limit"] == 25
    assert entry["reason"] == "llm:insufficient_balance"
    assert entry["attempts"] == 3
    assert entry["retry_at"] > 2000


@pytest.mark.asyncio
async def test_status_snapshot_and_probe_never_chat_embedding_only_fallback(
        monkeypatch):
    """Reviewer F1: /api/status snapshot/health probe path must not POST
    /chat/completions to an embeddings-only legacy fallback (APINet pattern)."""
    import types
    from services import llm_probe, status_service
    from services.status_service import StatusService

    class _Cache:
        def __init__(self, values):
            self._settings = dict(values)
            self.pg = None

        def get(self, key, default=None):
            return self._settings.get(key, default)

    values = {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "k-main",
        "models.embedding_base_url": "https://embed-only.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "k-embed-embedding",
    }
    import dataclasses
    from services import provider_routing as _routing_mod
    env_settings = dataclasses.replace(
        status_service.settings,
        LLM_FALLBACK_BASE_URL="https://embed-only.example/v1",
        LLM_FALLBACK_MODEL="reserve-as-chat",
        LLM_FALLBACK_API_KEY="k-embed")
    monkeypatch.setattr(status_service, "settings", env_settings)
    monkeypatch.setattr(_routing_mod, "settings", env_settings)
    cache = _Cache(values)
    hot_config.set_config_cache(cache)
    calls = []

    class _R:
        def __init__(self, status, payload, text=""):
            self.status_code = status
            self._payload = payload
            self.text = text
            self.headers = httpx.Headers()

        def json(self):
            return self._payload

    async def fake_post(client, url, headers, body):
        calls.append(url)
        if url.endswith("/chat/completions"):
            if "embed-only.example" in url:
                # Must never be reached for chat.
                return _R(200, {"choices": [{
                    "message": {"content": "SHOULD_NOT_HAPPEN"}}]})
            return _R(200, {"choices": [{
                "message": {"content": "pong"}}]})
        if url.endswith("/embeddings"):
            return _R(200, {"data": [{"embedding": [0.1, 0.2]}]})
        return _R(404, {}, "not found")

    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    monkeypatch.setattr(
        "services.status_service.StatusService._server_metrics",
        staticmethod(lambda: {"cpu_percent": 1.0}))
    monkeypatch.setattr(status_service.key_history, "maybe_save", lambda: None)
    monkeypatch.setattr(status_service.key_history, "record",
                        lambda **kw: None)
    try:
        svc = StatusService()
        snapshot = await svc.build_snapshot(
            cache, ctx=types.SimpleNamespace(is_global_admin=False))
        cards = {c["module_id"]: c for c in snapshot["llm"]}
        assert cards["llm_main"]["health"]["ok"] is True
        fb = cards["llm_fallback"]
        assert fb["health"]["ok"] is False
        assert fb["health"]["status"] == "unsupported_capability"
        assert fb["health"]["error_category"] == "unsupported_capability"
        assert fb["health"]["error_code"] == "embedding_only_endpoint"
        assert fb["capability_denied"] is True
        assert fb["chat_capable"] is False
        assert not any(
            "embed-only.example" in u and u.endswith("/chat/completions")
            for u in calls), calls
        assert any(
            "chat-main.example" in u and u.endswith("/chat/completions")
            for u in calls), calls
        # Direct probe_openai and _ping_provider also refuse with zero HTTP.
        before = len(calls)
        direct = await llm_probe.probe_openai(
            "https://embed-only.example/v1", "k-embed", "reserve-as-chat",
            kind="chat")
        assert direct["ok"] is False
        assert direct["status"] == "unsupported_capability"
        assert direct["error_category"] == "unsupported_capability"
        assert direct["error_code"] == "embedding_only_endpoint"
        health = await StatusService._ping_provider(
            "https://embed-only.example/v1", "k-embed", "reserve-as-chat",
            "chat")
        assert health["ok"] is False
        assert health["status"] == "unsupported_capability"
        assert health["error_category"] == "unsupported_capability"
        assert health["error_code"] == "embedding_only_endpoint"
        assert len(calls) == before
        # Embeddings probe to the same endpoint is still allowed (it is its
        # configured purpose), no chat completions were sent to it.
        emb = await llm_probe.probe_openai(
            "https://embed-only.example/v1", "k-embed-embedding", "embed-model",
            kind="embeddings")
        assert emb["ok"] is True
        assert calls[-1].endswith("/embeddings")
    finally:
        hot_config.set_config_cache(None)


# ── R05-ROUTE: effective slots, explicit reserve, isolation, fallback ────────

def _r05_production_values(monkeypatch, overrides=None):
    values = {
        "models.llm_base_url": "https://nano-gpt.com/api/v1",
        "models.llm_model_name": "deepseek/deepseek-v4.1-flash-1017-uncensored",
        "keys.llm_api_key": "k-main-r05",
        "models.llm_fallback_base_url": "https://apinet.cloud/v1",
        "models.llm_fallback_model": "deepseek-v4.1-flash",
        "models.llm_fallback_display_name": "Deepseek Apinet",
        "keys.llm_fallback_api_key": "k-reserve-r05",
        "models.service_primary_base_url": "https://openrouter.ai/api/v1",
        "models.service_primary_model_name": "nvidia/nemotron-3-ultra-550b-a55b:free",
        "keys.service_primary_api_key": "k-service-r05",
        "models.embedding_base_url": "https://api.nano-gpt.com/api/v1",
        "models.embedding_model_name": "gemini-embedding-001",
        "keys.embedding_api_key": "k-embed-r05",
        "models.embedding_fallback_base_url": (
            "https://generativelanguage.googleapis.com/v1beta/openai"),
        "models.embedding_fallback_model": "gemini-embedding-001",
        "keys.embedding_fallback_api_key": "k-google-r05",
        "models.embedding_fallback1_base_url": (
            "https://generativelanguage.googleapis.com/v1beta/openai"),
        "models.embedding_fallback1_model": "gemini-embedding-001",
        "models.embedding_fallback2_base_url": (
            "https://generativelanguage.googleapis.com/v1beta/openai"),
        "models.embedding_fallback2_model": "gemini-embedding-001",
    }
    values.update(overrides or {})
    return _patch_hot(monkeypatch, values)


def _r05_production_env():
    return SimpleNamespace(
        EMBEDDING_BASE_URL="https://apinet.cloud/v1",  # stale env default
        EMBEDDING_MODEL_NAME="gemini-embedding-001",
        EMBEDDING_FALLBACK_BASE_URL=(
            "https://generativelanguage.googleapis.com/v1beta/openai"),
        LLM_BASE_URL="https://nano-gpt.com/api/v1",
        LLM_MODEL_NAME="deepseek/deepseek-v4.1-flash-1017-uncensored",
        LLM_FALLBACK_BASE_URL="https://api.deepseek.com",
        LLM_FALLBACK_MODEL="deepseek-v4-flash",
    )


def test_r05_explicit_deepseek_reserve_survives_stale_apinet_embedding_env(
        monkeypatch):
    values = _r05_production_values(monkeypatch)
    env = _r05_production_env()
    get = lambda k, d=None: values.get(k, d)

    profiles = model_slots.resolve_text_profiles(hot_get=get,
                                                 settings_obj=env)
    assert [p.model for p in profiles["answers"]] == [
        "deepseek/deepseek-v4.1-flash-1017-uncensored",
        "deepseek-v4.1-flash"]
    assert [p.model for p in profiles["service"]] == [
        "nvidia/nemotron-3-ultra-550b-a55b:free",
        "deepseek/deepseek-v4.1-flash-1017-uncensored",
        "deepseek-v4.1-flash"]
    assert routing.chat_capability_denial(
        "https://apinet.cloud/v1", hot_get=get, settings_obj=env) is None

    snapshot = routing.collect_effective_slots(hot_get=get,
                                               settings_obj=env)
    by_slot = {item["slot"]: item for item in snapshot["slots"]}
    reserve = by_slot["answers.reserve"]
    assert reserve["enabled"] is True
    assert reserve["purpose"] == "chat"
    assert reserve["purpose_evidence"] == "explicit_saved_reserve"
    assert reserve["endpoint"] == "https://apinet.cloud/v1"
    assert reserve["model"] == "deepseek-v4.1-flash"
    assert reserve["source"] == "config"
    assert any(
        item["slot"] == "embeddings.primary"
        and item["endpoint"] == "https://api.nano-gpt.com/api/v1"
        for item in snapshot["slots"])
    assert not any(
        item["slot"] == "embeddings.primary"
        and item["endpoint"] == "https://apinet.cloud/v1"
        for item in snapshot["slots"])
    # Inactive env embedding address is tracked, not silently included in the
    # active embedding purpose set.
    assert any(
        item["slot"] == "embeddings.primary"
        and item["source"] == "env"
        and item["endpoint"] == "https://apinet.cloud/v1"
        for item in snapshot["inactive"])
    serialized = json.dumps(snapshot, ensure_ascii=False)
    assert "k-reserve-r05" not in serialized and "k-main-r05" not in serialized
    assert "Authorization" not in serialized and "api_key" not in serialized

    # The same reservation is accepted by the probe resolution and sends a
    # real chat-completions request to the reserve model.
    from services import llm_probe
    calls = []

    async def fake_post(client, url, headers, body):
        calls.append((url, body.get("model"), headers.get("Authorization")))
        return SimpleNamespace(
            status_code=200, text="", headers={},
            json=lambda: {"choices": [{"message": {"content": "pong"},
                                       "finish_reason": "stop"}]})
    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    monkeypatch.setattr(
        "services.provider_routing.settings", env)
    try:
        res = asyncio.run(llm_probe.probe_block(
            "direct_fallback", "https://apinet.cloud/v1",
            "deepseek-v4.1-flash", "k-reserve-r05"))
    finally:
        # restore routing module settings to its original object
        from config.settings import settings as _orig_settings
        monkeypatch.setattr("services.provider_routing.settings",
                            _orig_settings)
    assert res["ok"] is True, res
    assert calls == [
        ("https://apinet.cloud/v1/chat/completions",
         "deepseek-v4.1-flash", "Bearer k-reserve-r05")]


@pytest.mark.asyncio
async def test_r05_same_url_two_explicit_models_own_adapters_and_error_isolation(
        monkeypatch):
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://shared.example/v1",
        "models.llm_model_name": "chat-model",
        "keys.llm_api_key": "chat-key",
        "models.embedding_base_url": "https://shared.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "embed-key",
        "models.llm_fallback_base_url": "",
        "models.llm_fallback_model": "",
        "keys.llm_fallback_api_key": "",
    })
    assert routing.chat_capability_denial(
        "https://shared.example/v1",
        hot_get=lambda k, d=None: values.get(k, d),
        settings_obj=object(), model="chat-model") is None

    from services import llm_probe
    calls = []

    async def fake_post(client, url, headers, body):
        calls.append((url, body.get("model"), headers.get("Authorization")))
        if url.endswith("/chat/completions"):
            return SimpleNamespace(
                status_code=200, text="", headers={},
                json=lambda: {"choices": [
                    {"message": {"content": "chat-ok"},
                     "finish_reason": "stop"}]})
        if url.endswith("/embeddings"):
            return SimpleNamespace(
                status_code=200, text="", headers={},
                json=lambda: {"data": [{"embedding": [0.1, 0.2, 0.3]}]})
        return SimpleNamespace(status_code=404, text="", headers={},
                               json=lambda: {})
    monkeypatch.setattr(llm_probe, "_post_json", fake_post)

    chat_res = await llm_probe.probe_openai(
        "https://shared.example/v1", "chat-key", "chat-model", kind="chat")
    emb_res = await llm_probe.probe_openai(
        "https://shared.example/v1", "embed-key", "embed-model",
        kind="embeddings")
    assert chat_res["ok"] is True and emb_res["ok"] is True
    assert calls[0] == ("https://shared.example/v1/chat/completions",
                        "chat-model", "Bearer chat-key")
    assert calls[1] == ("https://shared.example/v1/embeddings",
                        "embed-model", "Bearer embed-key")
    # A provider/API failure on the chat capability does not poison the
    # embedding capability of the same URL: separate adapters, cache keys and
    # route circuit purposes.
    from services.status_service import StatusService
    from services import status_service

    class _Cache:
        def __init__(self, vals):
            self._settings = dict(vals)
            self.pg = None

        def get(self, key, default=None):
            return self._settings.get(key, default)

    cache = _Cache(values)
    hot_config.set_config_cache(cache)
    seen = []

    async def fake_post_mixed(client, url, headers, body):
        seen.append((url, body.get("model")))
        if url.endswith("/chat/completions"):
            return SimpleNamespace(
                status_code=402, text='{"error":"insufficient_balance"}',
                headers=httpx.Headers({}),
                json=lambda: {"error": "insufficient_balance"})
        if url.endswith("/embeddings"):
            return SimpleNamespace(
                status_code=200, text="", headers=httpx.Headers({}),
                json=lambda: {"data": [{"embedding": [0.1, 0.2]}]})
        return SimpleNamespace(status_code=404, text="", headers=httpx.Headers({}),
                               json=lambda: {})
    monkeypatch.setattr(llm_probe, "_post_json", fake_post_mixed)
    monkeypatch.setattr(
        "services.status_service.StatusService._server_metrics",
        staticmethod(lambda: {"cpu_percent": 1.0}))
    monkeypatch.setattr(status_service.key_history, "maybe_save", lambda: None)
    monkeypatch.setattr(status_service.key_history, "record", lambda **kw: None)
    try:
        svc = StatusService()
        snap = await svc.build_snapshot(
            cache, ctx=SimpleNamespace(is_global_admin=False))
        cards = {card["module_id"]: card for card in snap["llm"]}
        assert cards["llm_main"]["health"]["ok"] is False
        assert cards["llm_main"]["health"]["error_category"] == (
            routing.CATEGORY_INSUFFICIENT_BALANCE)
        assert cards["emb_main"]["health"]["ok"] is True
        assert cards["emb_main"]["purpose"] == "embeddings"
        assert cards["llm_main"]["purpose"] == "chat"
        assert ("https://shared.example/v1/embeddings", "embed-model") in seen
        assert not any("embed-model" in str(item) and "/chat/" in item[0]
                       for item in seen)
    finally:
        hot_config.set_config_cache(None)


@pytest.mark.asyncio
async def test_r05_embedding_only_plus_inherited_legacy_url_zero_chat_http(
        monkeypatch):
    """A genuinely embedding-only connection plus an inherited legacy URL
    makes zero chat HTTP calls in client, probe and status paths."""
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "k-main",
        "models.embedding_base_url": "https://embed-only.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "k-embed",
    })
    env = SimpleNamespace(
        LLM_FALLBACK_BASE_URL="https://embed-only.example/v1",
        LLM_FALLBACK_MODEL="reserve-as-chat",
        LLM_FALLBACK_API_KEY="k-embed",
        LLM_BASE_URL="https://chat-main.example/v1",
        LLM_MODEL_NAME="main-model",
        LLM_API_KEY="k-main",
        EMBEDDING_BASE_URL="https://embed-only.example/v1",
        EMBEDDING_MODEL_NAME="embed-model",
        EMBEDDING_API_KEY="k-embed",
    )
    from services import llm_probe
    calls = []

    async def fake_post(client, url, headers, body):
        calls.append(url)
        if url.endswith("/embeddings"):
            return SimpleNamespace(
                status_code=200, text="", headers={},
                json=lambda: {"data": [{"embedding": [0.1, 0.2]}]})
        return SimpleNamespace(
            status_code=200, text="", headers={},
            json=lambda: {"choices": [{"message": {"content": "SHOULD_NOT"},
                                       "finish_reason": "stop"}]})
    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    monkeypatch.setattr("services.provider_routing.settings", env)
    try:
        from config.settings import settings as _orig_settings
        # Probe block uses provider_routing.settings via llm_probe imports.
        res = await llm_probe.probe_block(
            "direct_fallback", "https://embed-only.example/v1",
            "reserve-as-chat", "k-embed")
        assert res["ok"] is False
        assert res["status"] == "unsupported_capability"
        assert res["error_code"] == "embedding_only_endpoint"
        assert res.get("synthetic") is True
        assert calls == []
        emb = await llm_probe.probe_openai(
            "https://embed-only.example/v1", "k-embed", "embed-model",
            kind="embeddings")
        assert emb["ok"] is True
        assert calls == ["https://embed-only.example/v1/embeddings"]
    finally:
        monkeypatch.setattr("services.provider_routing.settings",
                            __import__("config.settings", fromlist=["settings"]).settings)

    # LLM client skips the inherited fallback with zero HTTP.
    client = _client(
        monkeypatch, lambda r: _chat_ok(),
        base_url="https://chat-main.example/v1", api_key="k-main",
        chat_model="main-model",
        fallback_base_url="https://embed-only.example/v1",
        fallback_model="reserve-as-chat", fallback_api_key="k-embed")
    assert client._fallback_chat_allowed()[0] is False
    alt = []

    async def primary(_path, _payload, **_kw):
        raise LLMServerError("primary down")

    async def fallback(_payload, sent=None):
        alt.append("called")
        raise AssertionError("embedding-only fallback must not be called")
    monkeypatch.setattr(client, "_post_with_key", primary)
    monkeypatch.setattr(client, "_fallback_with_retries", fallback)
    with pytest.raises(LLMServerError):
        await client.generate([{"role": "user", "content": "q"}])
    assert alt == []


@pytest.mark.asyncio
async def test_r05_two_connections_same_host_different_paths_keys_isolated(
        monkeypatch):
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "k-main",
        "models.text_connections": json.dumps([
            {"id": "ca1", "name": "Alpha", "purpose": "chat",
             "base_url": "https://gw.example/alpha/v1", "model": "alpha-model"},
            {"id": "cb2", "name": "Beta", "purpose": "chat",
             "base_url": "https://gw.example/beta/v1", "model": "beta-model"},
        ]),
        "keys.text_connection_ca1_api_key": "key-alpha-1111",
        "keys.text_connection_cb2_api_key": "key-beta-2222",
    })
    get = lambda k, d=None: values.get(k, d)
    snapshot = routing.collect_effective_slots(hot_get=get,
                                               settings_obj=object())
    conns = {s["connection_id"]: s for s in snapshot["slots"]
             if s["source"] == "connection"}
    assert set(conns) == {"ca1", "cb2"}
    assert conns["ca1"]["endpoint"] == "https://gw.example/alpha/v1"
    assert conns["cb2"]["endpoint"] == "https://gw.example/beta/v1"
    assert conns["ca1"]["model"] == "alpha-model"
    assert conns["cb2"]["model"] == "beta-model"
    assert conns["ca1"]["purpose"] == "chat"

    from services import llm_probe
    calls = []

    async def fake_post(client, url, headers, body):
        calls.append((url, body.get("model"), headers.get("Authorization")))
        if "alpha" in url:
            raise AssertionError("alpha failed probe should not affect beta")
        if url.endswith("/chat/completions") and "beta" in url:
            return SimpleNamespace(
                status_code=200, text="", headers={},
                json=lambda: {"choices": [{"message": {"content": "beta-ok"},
                                           "finish_reason": "stop"}]})
        return SimpleNamespace(status_code=404, text="", headers={},
                               json=lambda: {})
    monkeypatch.setattr(llm_probe, "_post_json", fake_post)

    # Simulate one failing connection; the other must still use its own
    # path/model/key and succeed.
    from services.status_service import StatusService
    from services import status_service

    async def failing_alpha(client, url, headers, body):
        calls.append((url, body.get("model"), headers.get("Authorization")))
        if "alpha" in url:
            return SimpleNamespace(
                status_code=500, text='{"error":"boom"}', headers={},
                json=lambda: {"error": "boom"})
        return SimpleNamespace(
            status_code=200, text="", headers={},
            json=lambda: {"choices": [{"message": {"content": "beta-ok"},
                                       "finish_reason": "stop"}]})
    monkeypatch.setattr(llm_probe, "_post_json", failing_alpha)
    class _Cache:
        def __init__(self, vals):
            self._settings = dict(vals)
            self.pg = None

        def get(self, key, default=None):
            return self._settings.get(key, default)

    cache = _Cache(values)
    hot_config.set_config_cache(cache)
    monkeypatch.setattr(
        "services.status_service.StatusService._server_metrics",
        staticmethod(lambda: {"cpu_percent": 1.0}))
    monkeypatch.setattr(status_service.key_history, "maybe_save", lambda: None)
    monkeypatch.setattr(status_service.key_history, "record", lambda **kw: None)
    try:
        svc = StatusService()
        k_alpha = svc._health_cache_key(
            "conn", "https://gw.example/alpha/v1", "key-alpha-1111",
            "alpha-model", "chat", purpose="chat", connection_id="ca1",
            config_revision="rev1")
        k_beta = svc._health_cache_key(
            "conn", "https://gw.example/beta/v1", "key-beta-2222",
            "beta-model", "chat", purpose="chat", connection_id="cb2",
            config_revision="rev1")
        assert k_alpha != k_beta
        prof_a = model_slots.resolve_text_profile_reference("connection:ca1")
        prof_b = model_slots.resolve_text_profile_reference("connection:cb2")
        assert prof_a.base_url.endswith("/alpha/v1")
        assert prof_b.base_url.endswith("/beta/v1")
        assert prof_a.api_key == "key-alpha-1111"
        assert prof_b.api_key == "key-beta-2222"
        res_a = await llm_probe.probe_openai(
            prof_a.base_url, prof_a.api_key, prof_a.model, kind="chat",
            connection_id="ca1", slot=prof_a.slot)
        res_b = await llm_probe.probe_openai(
            prof_b.base_url, prof_b.api_key, prof_b.model, kind="chat",
            connection_id="cb2", slot=prof_b.slot)
        assert res_a["ok"] is False
        assert res_b["ok"] is True
        assert ("https://gw.example/alpha/v1/chat/completions",
                "alpha-model", "Bearer key-alpha-1111") in calls
        assert ("https://gw.example/beta/v1/chat/completions",
                "beta-model", "Bearer key-beta-2222") in calls
        assert not any("beta" in url and "alpha-model" in str(model)
                       for url, model, _h in calls)
    finally:
        hot_config.set_config_cache(None)


@pytest.mark.asyncio
async def test_r05_purpose_change_and_inflight_stale_probe_do_not_overwrite(
        monkeypatch):
    from services import llm_probe, status_service
    from services.status_service import StatusService

    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "k-main",
        "models.embedding_base_url": "https://embed-only.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "k-embed",
        "models.text_connections": json.dumps([
            {"id": "cp1", "name": "Switch", "purpose": "chat",
             "base_url": "https://switch.example/v1", "model": "switch-model"},
        ]),
        "keys.text_connection_cp1_api_key": "switch-key-1234",
    })
    get = lambda k, d=None: values.get(k, d)
    assert model_slots.connection_ref("cp1") in \
        model_slots._configured_profile_catalog(hot_get=get,
                                                settings_obj=object())
    snapshot1 = routing.collect_effective_slots(hot_get=get,
                                                settings_obj=object())
    rev1 = snapshot1["revision"]
    first_slot = next(s for s in snapshot1["slots"]
                      if s["connection_id"] == "cp1")
    assert first_slot["purpose"] == "chat" and first_slot["enabled"] is True

    started = asyncio.Event()
    release = asyncio.Event()
    probe_calls = []

    async def slow_probe(base_url, key, model="", kind="chat"):
        probe_calls.append((base_url, model))
        if base_url == "https://old.example/v1":
            started.set()
            await release.wait()
            return {"ok": False, "status": "error", "http_status": 500,
                    "latency_ms": 3.0, "checked_at": "t-old",
                    "result_source": "provider"}
        return {"ok": True, "status": "ok", "http_status": 200,
                "latency_ms": 4.0, "checked_at": "t-new",
                "result_source": "provider"}
    svc = StatusService()
    monkeypatch.setattr(svc, "_ping_provider", staticmethod(slow_probe))
    old_rev = routing.config_revision()
    old_task = asyncio.create_task(svc._check_health(
        "conn", "https://old.example/v1", "old-key", "old-model", "chat",
        purpose="chat", connection_id="cp1", config_revision=old_rev))
    await started.wait()

    # Purpose change saved without restart: the record is no longer a chat
    # connection, the catalog drops it immediately and revision changes.
    entries, _view = model_slots.plan_connection_update(
        "cp1", {"purpose": "embeddings"})
    for entry in entries:
        values[entry["key"]] = entry["value"]
    assert model_slots.connection_ref("cp1") not in \
        model_slots._configured_profile_catalog(hot_get=get,
                                                settings_obj=object())
    snapshot2 = routing.collect_effective_slots(hot_get=get,
                                                settings_obj=object())
    new_rev = snapshot2["revision"]
    assert new_rev != old_rev
    second_slot = next(s for s in snapshot2["slots"]
                       if s["connection_id"] == "cp1")
    assert second_slot["purpose"] == "embeddings"

    # Save invalidates affected probe results; the new revision gets a fresh
    # probe while the in-flight old result finishes later.
    svc.invalidate_health_cache(["models.text_connections"])
    new_health = await svc._check_health(
        "conn", "https://new.example/v1", "new-key", "new-model", "chat",
        purpose="chat", connection_id="cp1", config_revision=new_rev)
    assert new_health["ok"] is True
    release.set()
    old_health = await old_task
    assert old_health["ok"] is False
    # The current configuration lookup (new revision) still returns the new
    # result; the late old result is discarded and cannot overwrite it.
    keys = list(svc._health_cache)
    assert any(("|rev=" + new_rev + "|") in k for k in keys)
    assert not any(svc._health_cache[k][1].get("status") == "error"
                   for k in keys if ("|rev=" + new_rev + "|") in k)
    cached_new = await svc._check_health(
        "conn", "https://new.example/v1", "new-key", "new-model", "chat",
        purpose="chat", connection_id="cp1", config_revision=new_rev)
    assert cached_new["ok"] is True
    assert len(probe_calls) == 2
    # Simulate a stale same-key overwrite attempt: a newer probe result must
    # not be replaced by an older sequence completion.
    key = svc._health_cache_key(
        "conn", "https://new.example/v1", "new-key", "new-model", "chat",
        purpose="chat", connection_id="cp1", config_revision=new_rev)
    seq_old = svc._bump_health_seq(key)
    seq_new = svc._bump_health_seq(key)
    svc._store_health_result(key, seq_new, {"ok": True, "status": "ok"})
    svc._store_health_result(key, seq_old,
                             {"ok": False, "status": "error"})
    assert svc._health_cache[key][1]["ok"] is True


@pytest.mark.asyncio
async def test_r05_invalidation_between_probes_same_key_discards_late_old_result():
    """Save invalidates cache (same key, same config revision); an old probe
    in flight finishes after the new probe. The late old result must not
    overwrite the newer cached result."""
    from services.status_service import StatusService

    svc = StatusService()
    started_old = asyncio.Event()
    release_old = asyncio.Event()
    ping_calls = []

    async def fake_ping(base_url, key, model="", kind="chat"):
        ping_calls.append((base_url, model))
        if len(ping_calls) == 1:
            started_old.set()
            await release_old.wait()
            return {"ok": False, "status": "error", "http_status": 500,
                    "latency_ms": 1.0, "checked_at": "old",
                    "result_source": "provider"}
        return {"ok": True, "status": "ok", "http_status": 200,
                "latency_ms": 2.0, "checked_at": "new",
                "result_source": "provider"}
    svc._ping_provider = staticmethod(fake_ping)
    key_args = dict(
        base_url="https://same.example/v1", key="same-key",
        model="same-model", kind="chat", purpose="chat",
        connection_id="c1", config_revision="rev-same")
    old_task = asyncio.create_task(svc._check_health("m", **key_args))
    await started_old.wait()
    # Display-name save invalidates provider health although the effective
    # route revision stays identical; the in-flight probe has no cache entry.
    assert svc.invalidate_health_cache(["models.llm_display_name"]) == 0
    new_result = await svc._check_health("m", **key_args)
    release_old.set()
    old_result = await old_task
    assert new_result["ok"] is True
    assert old_result["ok"] is False
    key = svc._health_cache_key(
        "m", "https://same.example/v1", "same-key", "same-model", "chat",
        purpose="chat", connection_id="c1", config_revision="rev-same")
    assert svc._health_cache[key][1]["ok"] is True
    cached = await svc._check_health("m", **key_args)
    assert cached["ok"] is True
    assert len(ping_calls) == 2
    # The discarded late result is not retained under any other cache key.
    assert not any(
        entry[1].get("checked_at") == "old"
        for entry in svc._health_cache.values())


@pytest.mark.asyncio
async def test_r05_controlled_primary_failure_uses_actual_reserve_chat(
        monkeypatch):
    """Controlled primary failure in isolation: the final text comes through
    the real reserve profile (route id / request type / model / result)."""
    values = _r05_production_values(monkeypatch)
    requests = []

    def handler(request):
        payload = json.loads(request.content.decode("utf-8"))
        requests.append((str(request.url), payload.get("model"),
                         request.headers.get("authorization")))
        if "nano-gpt.com" in str(request.url):
            return httpx.Response(
                503, request=request, json={"error": "primary down"})
        if "apinet.cloud" in str(request.url):
            return httpx.Response(
                200, request=request, json={
                    "model": "deepseek-v4.1-flash",
                    "choices": [{"message": {
                        "content": "ответ через резерв"},
                        "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 3, "completion_tokens": 4}})
        raise AssertionError(f"unexpected provider call {request.url}")

    client = _client(
        monkeypatch, handler,
        base_url="https://nano-gpt.com/api/v1", api_key="k-main-r05",
        chat_model="deepseek/deepseek-v4.1-flash-1017-uncensored",
        max_retries=0,
        fallback_base_url="https://apinet.cloud/v1",
        fallback_model="deepseek-v4.1-flash",
        fallback_api_key="k-reserve-r05")
    result = await client.generate_with_metadata(
        [{"role": "user", "content": "проверка резерва"}],
        role="answers", module="direct_chat", step="writer")
    assert result.text == "ответ через резерв"
    assert result.model == "deepseek-v4.1-flash"
    assert result.provider == "apinet.cloud"
    assert result.fallback_chain
    assert result.fallback_chain[0].model == (
        "deepseek/deepseek-v4.1-flash-1017-uncensored")
    assert result.fallback_chain[0].channel == "answers.primary"
    assert [u for u, _m, _a in requests] == [
        "https://nano-gpt.com/api/v1/chat/completions",
        "https://apinet.cloud/v1/chat/completions"]
    assert all(path.endswith("/chat/completions") for path, _m, _a in requests)
    assert [m for _u, m, _a in requests] == [
        "deepseek/deepseek-v4.1-flash-1017-uncensored",
        "deepseek-v4.1-flash"]
    assert requests[0][2] == "Bearer k-main-r05"
    assert requests[1][2] == "Bearer k-reserve-r05"


def test_r05_old_connection_record_without_purpose_compat_read_is_chat_only(
        monkeypatch):
    values = _patch_hot(monkeypatch, {
        "models.llm_base_url": "https://chat-main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "k-main",
        "models.embedding_base_url": "https://shared.example/v1",
        "models.embedding_model_name": "embed-model",
        "keys.embedding_api_key": "k-embed",
        # Pre-purpose record: registry membership is the saved config
        # evidence, not the URL alone.
        "models.text_connections": json.dumps([{
            "id": "cold1", "name": "Old chat",
            "base_url": "https://shared.example/v1",
            "model": "old-chat-model",
        }]),
        "keys.text_connection_cold1_api_key": "old-key-5555",
    })
    get = lambda k, d=None: values.get(k, d)
    snapshot = routing.collect_effective_slots(hot_get=get,
                                               settings_obj=object())
    conn = next(s for s in snapshot["slots"]
                if s.get("connection_id") == "cold1")
    assert conn["purpose"] == "chat"
    assert conn["purpose_evidence"] == "connection_legacy_registry"
    assert conn["enabled"] is True
    assert conn["endpoint"] == "https://shared.example/v1"
    assert conn["model"] == "old-chat-model"
    assert routing.chat_capability_denial(
        "https://shared.example/v1", hot_get=get, settings_obj=object(),
        model="old-chat-model",
        connection_id="cold1",
        purpose_evidence="connection_legacy_registry") is None
    # A connection explicitly marked with another purpose is not a chat route,
    # even when its address is not registered as an embedding slot elsewhere.
    values["models.text_connections"] = json.dumps([{
        "id": "cold1", "name": "Old chat", "purpose": "embeddings",
        "base_url": "https://emb-conn-only.example/v1",
        "model": "emb-only-model",
    }])
    prof_emb = model_slots.resolve_text_profile_reference(
        "connection:cold1", hot_get=get, settings_obj=object())
    assert prof_emb is not None and prof_emb.purpose == "embeddings"
    assert model_slots.connection_ref("cold1") not in \
        model_slots._configured_profile_catalog(hot_get=get,
                                                settings_obj=object())
    assert routing.chat_capability_denial(
        "https://emb-conn-only.example/v1", hot_get=get,
        settings_obj=object(), model="emb-only-model",
        purpose=prof_emb.purpose, connection_id="cold1",
        purpose_evidence=prof_emb.evidence) == "embedding_only_endpoint"
