"""P0 25.12.2026 — единая диагностика провайдеров, безопасное сохранение
секретов, проверка черновика и реальный статус «работает резерв».

Контракт:
  * ошибки провайдера классифицируются по статусу/структурным кодам/заголовкам
    и дают человеческое сообщение (§8), не раскрывая тело/ключ;
  * смена хоста без нового ключа в том же атомарном пакете отклоняется (422),
    сохранённый секрет не передаётся другому получателю;
  * новая конфигурация и ключ сохраняются одной транзакцией;
  * draft-проверка использует видимые поля и не берёт сохранённый ключ для
    другого хоста;
  * фактический маршрут последнего вызова (primary/reserve) доступен
    админке без секретов.
"""
from __future__ import annotations

import asyncio

import pytest

from services import llm_probe
from services import provider_routing as pr
from tests.test_webapp_api import (  # noqa: F401
    ADMIN_ID, USER_ID, _hdr, client)


@pytest.fixture(autouse=True)
def _reset_runtime_route():
    pr.reset_runtime_route_state()
    yield
    pr.reset_runtime_route_state()


class _Resp:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self.headers = {}

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


def _chat_payload(model, content="pong"):
    return {"model": model,
            "choices": [{"message": {"content": content}}]}


def test_provider_error_classification_user_messages_are_specific():
    auth = pr.classify_provider_error(
        401, body='{"error":{"message":"Incorrect API key sk-raw-secret"}}')
    assert auth.category == pr.CATEGORY_AUTH
    assert "отклонил API-ключ" in auth.user_message
    assert "sk-raw-secret" not in auth.user_message
    assert "Incorrect" not in auth.user_message

    balance = pr.classify_provider_error(
        402, body='{"error":{"code":"insufficient_balance"}}')
    assert balance.category == pr.CATEGORY_INSUFFICIENT_BALANCE
    assert "недостаточно средств" in balance.user_message

    rate = pr.classify_provider_error(
        429, headers={"Retry-After": "30"}, body="slow down")
    assert rate.category == pr.CATEGORY_RATE_LIMIT
    assert rate.retry_after_seconds == 30
    assert "30 секунд" in rate.user_message

    budget = pr.classify_provider_error(
        400, body='{"error":{"code":"budget_exhausted"}}')
    assert budget.category == pr.CATEGORY_BUDGET_LIMIT
    assert "лимит расходов" in budget.user_message

    missing = pr.classify_provider_error(
        404, body='{"error":{"code":"model_not_found"}}')
    assert missing.category == pr.CATEGORY_MODEL_NOT_FOUND
    assert "не найдена" in missing.user_message

    denied = pr.classify_provider_error(
        403, body='{"error":{"code":"model_access_denied"}}')
    assert denied.category == pr.CATEGORY_MODEL_ACCESS
    assert "нет доступа" in denied.user_message

    upstream = pr.classify_provider_error(503, body="unavailable")
    assert upstream.category == pr.CATEGORY_SERVER_ERROR
    assert "повторите попытку позже" in upstream.user_message.lower()

    dns = pr.classify_transport_error(
        OSError("getaddrinfo failed: Name or service not known"))
    assert dns.category == pr.CATEGORY_DNS
    assert "определить адрес" in dns.user_message


def test_legacy_host_change_requires_new_key_for_new_host():
    values = {
        "models.llm_base_url": "https://old.example/v1",
        "keys.llm_api_key": "saved-key",
        "models.llm_fallback_base_url": "",
        "keys.llm_fallback_api_key": "",
    }
    hot_get = lambda key, default=None: values.get(key, default)

    conflicts = pr.legacy_host_change_conflicts(
        {"models.llm_base_url": "https://new.example/v1"}, hot_get=hot_get)
    assert len(conflicts) == 1
    assert conflicts[0]["secret_key"] == "keys.llm_api_key"

    # Same host, different path — the credential stays with the recipient.
    assert pr.legacy_host_change_conflicts(
        {"models.llm_base_url": "https://old.example/v2"},
        hot_get=hot_get) == []

    # New key (or explicit clear) in the same batch is safe.
    assert pr.legacy_host_change_conflicts(
        {"models.llm_base_url": "https://new.example/v1",
         "keys.llm_api_key": "new-key"}, hot_get=hot_get) == []
    assert pr.legacy_host_change_conflicts(
        {"models.llm_base_url": "https://new.example/v1",
         "keys.llm_api_key": ""}, hot_get=hot_get) == []


def test_embedding_fallback_inheritance_guard_binds_each_saved_key():
    values = {
        "models.embedding_fallback_base_url": "https://legacy.example/v1",
        "models.embedding_fallback1_base_url": "https://fb1.example/v1",
        "models.embedding_fallback1_model": "fb1-model",
        "keys.embedding_fallback_api_key": "fb1-key",
        "keys.embedding_fallback_api_key_2": "fb2-key",
    }
    hot_get = lambda key, default=None: values.get(key, default)
    # fallback2 inherits effective fallback1: moving it moves both recipients.
    conflicts = pr.legacy_host_change_conflicts(
        {"models.embedding_fallback1_base_url": "https://fb2.example/v1"},
        hot_get=hot_get)
    by_key = {c["key"]: c for c in conflicts}
    assert set(by_key) == {
        "models.embedding_fallback1_base_url",
        "models.embedding_fallback2_base_url"}
    assert (by_key["models.embedding_fallback2_base_url"]["old_base"]
            == "https://fb1.example/v1")
    # A new fallback1 key does not authorize moving fallback2's saved key.
    conflicts = pr.legacy_host_change_conflicts({
        "models.embedding_fallback1_base_url": "https://fb2.example/v1",
        "keys.embedding_fallback_api_key": "new-fb1-key"}, hot_get=hot_get)
    assert [c["key"] for c in conflicts] == [
        "models.embedding_fallback2_base_url"]
    # A fallback2 with its own endpoint is unaffected by fallback1 changes.
    own_fb2 = dict(values, **{
        "models.embedding_fallback2_base_url": "https://own.example/v1"})
    conflicts = pr.legacy_host_change_conflicts(
        {"models.embedding_fallback1_base_url": "https://fb2.example/v1"},
        hot_get=lambda key, default=None: own_fb2.get(key, default))
    assert [c["key"] for c in conflicts] == [
        "models.embedding_fallback1_base_url"]
    # Clearing the only address leaves no recipient for the saved key.
    no_base = {
        "models.embedding_fallback_base_url": "",
        "models.embedding_fallback1_base_url": "https://fb1.example/v1",
        "keys.embedding_fallback_api_key": "fb1-key",
    }
    assert pr.legacy_host_change_conflicts(
        {"models.embedding_fallback1_base_url": ""},
        hot_get=lambda key, default=None: no_base.get(key, default)) == []


def test_atomic_config_save_applies_provider_model_and_key_together(client):
    response = client.post(
        "/api/config",
        json={"items": [
            {"key": "models.llm_base_url",
             "value": "https://new.example/v1"},
            {"key": "models.llm_model_name", "value": "new-model"},
            {"key": "keys.llm_api_key", "value": "sk-new-atomic"},
        ]},
        headers=_hdr(ADMIN_ID))
    assert response.status_code == 200, response.text
    assert client.cache.get("models.llm_base_url") == "https://new.example/v1"
    assert client.cache.get("models.llm_model_name") == "new-model"
    assert client.cache.get("keys.llm_api_key") == "sk-new-atomic"

    # Another host without a key in the same batch is rejected before write.
    rejected = client.post(
        "/api/config",
        json={"items": [
            {"key": "models.llm_base_url",
             "value": "https://other.example/v1"},
            {"key": "models.llm_model_name", "value": "other-model"},
        ]},
        headers=_hdr(ADMIN_ID))
    assert rejected.status_code == 422
    assert "новый API-ключ" in rejected.text
    assert client.cache.get("models.llm_base_url") == "https://new.example/v1"
    assert client.cache.get("models.llm_model_name") == "new-model"
    assert client.cache.get("keys.llm_api_key") == "sk-new-atomic"

    # GET /api/config never returns the raw secret.
    readback = client.get("/api/config", headers=_hdr(ADMIN_ID))
    assert readback.status_code == 200
    assert "sk-new-atomic" not in readback.text


def test_draft_probe_never_sends_saved_key_to_new_host(monkeypatch):
    values = {
        "models.llm_base_url": "https://old.example/v1",
        "models.llm_model_name": "old-model",
        "keys.llm_api_key": "saved-key",
        "models.llm_fallback_base_url": "",
        "models.llm_fallback_model": "",
        "keys.llm_fallback_api_key": "",
    }
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))
    calls = []

    async def fake_post(client, url, headers, body):
        calls.append({"url": url, "headers": headers, "body": body})
        return _Resp(payload=_chat_payload(body.get("model") or "m"))

    monkeypatch.setattr(llm_probe, "_post_json", fake_post)

    # New host, empty key: refuse before any provider call.
    res = asyncio.run(llm_probe.probe_block(
        "direct_main", "https://new.example/v1", "new-model", "",
        draft=True))
    assert res["ok"] is False
    assert res["error_category"] == "missing_api_key"
    assert "API-ключ" in res["error"]
    assert calls == []

    # Same host, empty key: saved credential belongs to this recipient.
    res = asyncio.run(llm_probe.probe_block(
        "direct_main", "https://old.example/v2", "new-model", "",
        draft=True))
    assert res["ok"] is True, res
    assert len(calls) == 1
    assert calls[0]["url"] == "https://old.example/v2/chat/completions"
    assert calls[0]["headers"]["Authorization"] == "Bearer saved-key"
    assert calls[0]["body"]["model"] == "new-model"
    # Probe does not modify working configuration.
    assert values["models.llm_base_url"] == "https://old.example/v1"
    assert values["models.llm_model_name"] == "old-model"


def test_runtime_route_state_is_recorded_and_exposed_without_secrets(client):
    pr.record_runtime_route(
        active="reserve", model="reserve-model",
        provider="https://user:pass@reserve.example/v1",
        primary_model="main-model",
        primary_provider="https://main.example/v1",
        reserve_model="reserve-model",
        reserve_provider="https://reserve.example/v1",
        reason_category=pr.CATEGORY_RATE_LIMIT,
        reason_message="Превышен лимит запросов. Повторите попытку через 30 секунд.",
        source="test")
    snap = pr.runtime_route_snapshot()
    assert snap["active"] == "reserve"
    assert snap["active_reserve"] is True
    assert snap["provider"] == "reserve.example"
    assert "user" not in snap["provider"] and "pass" not in snap["provider"]
    assert snap["reason_category"] == pr.CATEGORY_RATE_LIMIT
    assert "30 секунд" in snap["reason_message"]

    response = client.get("/api/model-routing", headers=_hdr(ADMIN_ID))
    assert response.status_code == 200
    runtime = response.json()["runtime"]
    assert runtime["active"] == "reserve"
    assert runtime["reserve_model"] == "reserve-model"
    assert "main-model" in runtime["primary_model"]
    assert "pass" not in response.text

    # A successful primary call clears the reserve reason.
    pr.record_runtime_route(
        active="primary", model="main-model",
        provider="https://main.example/v1",
        primary_model="main-model",
        primary_provider="https://main.example/v1")
    cleared = pr.runtime_route_snapshot()
    assert cleared["active"] == "primary"
    assert cleared["active_reserve"] is False
    assert cleared["reason_message"] == ""


def test_image_probe_draft_does_not_borrow_saved_key_for_new_host(monkeypatch):
    from services import image_generation as ig
    values = {
        "models.image_base_url": "https://old-image.example/v1",
        "models.image_model": "old-image-model",
        "keys.image_api_key": "saved-image-key",
        "models.image_get_mode": False,
    }
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))
    calls = []

    async def fake_probe_post(base_url, model, prompt, key, timeout):
        calls.append((base_url, model, key))
        return 200, "ok", ""

    monkeypatch.setattr(ig, "_probe_post", fake_probe_post)

    blocked = asyncio.run(ig.probe(
        draft=True, base_url="https://new-image.example/v1",
        model="new-image-model", api_key=""))
    assert blocked.ok is False
    assert blocked.error_category == "missing_api_key"
    assert "нового адреса" in blocked.user_message
    assert calls == []

    same_host = asyncio.run(ig.probe(
        draft=True, base_url="https://old-image.example/v2",
        model="new-image-model", api_key=""))
    assert same_host.ok is True, same_host.as_dict()
    assert len(calls) == 1
    assert calls[0] == ("https://old-image.example/v2",
                        "new-image-model", "saved-image-key")
    # Working configuration is untouched by the draft probe.
    assert values["models.image_base_url"] == "https://old-image.example/v1"
    assert values["models.image_model"] == "old-image-model"


def test_provider_error_classification_uses_structured_codes_and_context():
    # HTTP status alone is not the decision for ambiguous cases.
    quota_429 = pr.classify_provider_error(
        429, body='{"error":{"code":"insufficient_quota"}}')
    assert quota_429.category == pr.CATEGORY_INSUFFICIENT_QUOTA
    assert "квота" in quota_429.user_message

    auth_400 = pr.classify_provider_error(
        400, body='{"error":{"code":"invalid_api_key"}}')
    assert auth_400.category == pr.CATEGORY_AUTH

    bare_404 = pr.classify_provider_error(404, body="404 page not found")
    assert bare_404.category == pr.CATEGORY_BAD_URL
    assert "адрес" in bare_404.user_message

    model_404 = pr.classify_provider_error(
        404, body='{"error":{"message":"model \"m-404\" does not exist"}}',
        model="m-404")
    assert model_404.category == pr.CATEGORY_MODEL_NOT_FOUND

    context_400 = pr.classify_provider_error(
        400, body='{"error":{"code":"context_length_exceeded"}}')
    assert context_400.category == pr.CATEGORY_CONTEXT_OVERFLOW

    assert pr.classify_provider_error(403, body="").category == \
        pr.CATEGORY_UNKNOWN
    forbidden = pr.classify_provider_error(403, body="forbidden")
    assert forbidden.category == pr.CATEGORY_AUTH

    tls = pr.classify_transport_error(
        OSError("[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed"))
    assert tls.category == pr.CATEGORY_TLS
    timeout = pr.classify_transport_error(TimeoutError("timed out"))
    assert timeout.category == pr.CATEGORY_TIMEOUT


def test_list_models_uses_visible_draft_and_never_returns_secret(monkeypatch):
    values = {
        "models.llm_base_url": "https://old.example/v1",
        "keys.llm_api_key": "saved-key",
        "models.llm_model_name": "old-model",
    }
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))
    calls = []

    class _FakeResp:
        def __init__(self, status=200, payload=None, text="", headers=None):
            self.status_code = status
            self._payload = payload
            self.text = text
            self.headers = headers or {}

        def json(self):
            if isinstance(self._payload, Exception):
                raise self._payload
            return self._payload

    class _FakeAsyncClient:
        def __init__(self, *, timeout=None):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            calls.append({"url": url, "headers": headers or {}})
            if url.startswith("https://new.example"):
                return _FakeResp(
                    401, text='{"error":{"code":"invalid_api_key"}}',
                    headers={"x-request-id": "req-models-1"})
            return _FakeResp(
                200, payload={"data": [{"id": "models/zeta"},
                                       {"id": "alpha"}]})

    monkeypatch.setattr(llm_probe.httpx, "AsyncClient", _FakeAsyncClient)

    # Same host (different path): saved credential belongs to this recipient.
    same = asyncio.run(llm_probe.list_models(
        "direct_main", "https://old.example/v2", "", draft=True))
    assert same["ok"] is True
    assert same["models"] == ["alpha", "zeta"]
    assert calls[0]["url"] == "https://old.example/v2/models"
    assert calls[0]["headers"]["Authorization"] == "Bearer saved-key"
    assert "saved-key" not in str(same)

    # New host without a key: refuse before any network request.
    blocked = asyncio.run(llm_probe.list_models(
        "direct_main", "https://new.example/v1", "", draft=True))
    assert blocked["ok"] is False
    assert blocked["error_category"] == "missing_api_key"
    assert "нового адреса" in blocked["user_message"]
    assert len(calls) == 1

    # New host with explicit new key: provider auth error is classified safely.
    auth = asyncio.run(llm_probe.list_models(
        "connection:draft", "https://new.example/v1", "sk-new-secret",
        draft=True))
    assert auth["ok"] is False
    assert auth["error_category"] == pr.CATEGORY_AUTH
    assert "API-ключ" in auth["user_message"]
    assert auth["request_id"] == "req-models-1"
    assert "sk-new-secret" not in str(auth)


def test_llm_models_route_requires_admin_and_is_safe(monkeypatch, client):
    captured = {}

    async def fake_list(block, base_url, api_key, **kwargs):
        captured.update({"block": block, "base_url": base_url,
                         "api_key": api_key, "kwargs": kwargs})
        return {"ok": True, "models": ["m1"], "http_status": 200}

    monkeypatch.setattr("services.llm_probe.list_models", fake_list)
    ok = client.post(
        "/api/llm/models",
        json={"block": "connection:c1", "base_url": "https://api.example/v1",
              "api_key": "sk-body-secret", "provider": "custom"},
        headers=_hdr(ADMIN_ID))
    assert ok.status_code == 200
    assert ok.json()["models"] == ["m1"]
    assert captured["kwargs"].get("draft") is True
    denied = client.post(
        "/api/llm/models",
        json={"block": "connection:c1", "base_url": "https://api.example/v1"},
        headers=_hdr(USER_ID))
    assert denied.status_code == 403


def test_vision_route_config_problem_accepts_draft_key(monkeypatch):
    from services import mca_vision as mv
    monkeypatch.setattr(mv, "_vision_base_url",
                        lambda: "https://vision.example/v1")
    monkeypatch.setattr(mv, "_main_route", lambda chat_id=None: (
        "https://main.example/v1", "main-model", True))
    route = mv.VisionRoute(
        source="dedicated", base_url="https://vision.example/v1",
        model="vision-model", api_type="openai_compatible",
        api_key_present=False, config_revision="rev")
    assert mv.route_config_problem(route) == "vision_key_missing"
    assert mv.route_config_problem(route, has_key=True) == ""
    assert mv.route_config_problem(route, has_key=False) == "vision_key_missing"


def test_rate_limit_message_uses_russian_seconds_forms():
    for n, word in ((1, "секунду"), (2, "секунды"), (4, "секунды"),
                    (5, "секунд"), (11, "секунд"), (12, "секунд"),
                    (21, "секунду"), (30, "секунд")):
        msg = pr.provider_user_message(
            pr.CATEGORY_RATE_LIMIT, retry_after_seconds=n)
        assert f"через {n} {word}" in msg, msg


def test_probe_bad_url_is_classified_with_human_message(monkeypatch):
    res = asyncio.run(llm_probe.probe_block(
        "direct_main", "ftp://127.0.0.1/v1", "model-x", "sk-test-key",
        draft=True))
    assert res["ok"] is False
    assert res["error_category"] == pr.CATEGORY_BAD_URL
    assert "Проверьте адрес сервера" in res["user_message"]
    assert "base_url должен" not in res.get("user_message", "")


def test_provider_echoed_secret_is_sanitized_in_all_structured_fields():
    secret = "sk-echo-SECRET-9876"
    body = ('{"error":{"code":"invalid_key_' + secret + '",'
            '"type":"' + secret + '",'
            '"message":"Rejected key ' + secret + '",'
            '"request_id":"' + secret + '"}}')
    info = pr.classify_provider_error(
        401, body=body, headers={"x-request-id": secret}, api_key=secret)
    assert info.category == pr.CATEGORY_AUTH
    dumped = " ".join(str(v) for v in (
        info.error_code, info.request_id, info.user_message, info.category))
    assert secret.lower() not in dumped.lower()
    assert info.error_code == "invalid_key"


def test_probe_echoed_key_never_returned_in_response(monkeypatch):
    secret = "sk-echo-SECRET-9876"

    class _EchoResp:
        status_code = 401
        headers = {"x-request-id": secret}
        text = ('{"error":{"code":"invalid_key_' + secret + '",'
                '"message":"Rejected key ' + secret + '"}}')

        def json(self):
            return {"error": {"code": "invalid_key_" + secret,
                              "message": "Rejected key " + secret}}

    async def fake_post(client, url, headers, body):
        return _EchoResp()

    monkeypatch.setattr(llm_probe, "_post_json", fake_post)
    res = asyncio.run(llm_probe.probe_openai(
        "https://provider.example/v1", secret, "model-x"))
    assert res["ok"] is False
    assert secret.lower() not in str(res).lower()
    assert res["error_category"] == pr.CATEGORY_AUTH


def test_server_rejects_secret_mask_as_new_key(client):
    before = client.cache.get("keys.llm_api_key")
    mask = "\u2022" * 8 + "1111"
    r = client.post(
        "/api/config", headers=_hdr(ADMIN_ID),
        json={"items": [{"key": "keys.llm_api_key", "value": mask}]})
    assert r.status_code == 422
    assert client.cache.get("keys.llm_api_key") == before

    image_before = client.cache.get("keys.image_api_key")
    r2 = client.put(
        "/api/config/keys/own", headers=_hdr(ADMIN_ID),
        json={"key_name": "keys.image_api_key", "value": mask,
              "scope": "global"})
    assert r2.status_code == 422
    assert client.cache.get("keys.image_api_key") == image_before

    r3 = client.post(
        "/api/model-routing/connections", headers=_hdr(ADMIN_ID),
        json={"name": "Masked", "base_url": "https://provider.example/v1",
              "model": "m1", "api_key": mask})
    assert r3.status_code == 422


def test_runtime_reserve_snapshot_invalidated_on_config_save(client):
    pr.record_runtime_route(
        active="reserve", model="reserve-model",
        primary_model="local-model", reason_category=pr.CATEGORY_AUTH,
        reason_message=pr.provider_user_message(pr.CATEGORY_AUTH),
        source="test")
    assert pr.runtime_route_snapshot()["active"] == "reserve"
    r = client.post(
        "/api/config", headers=_hdr(ADMIN_ID),
        json={"items": [
            {"key": "keys.llm_api_key", "value": "sk-rotated-9999"},
            {"key": "models.llm_model_name", "value": "rotated-model"},
        ]})
    assert r.status_code == 200, r.text
    assert pr.runtime_route_snapshot()["active"] == ""
    runtime = client.get(
        "/api/model-routing", headers=_hdr(ADMIN_ID)).json().get("runtime") or {}
    assert runtime.get("active") != "reserve"
    assert runtime.get("primary_model") != "local-model"


def test_vision_draft_route_inherits_only_same_endpoint_credential(monkeypatch):
    from services import mca_vision as mv
    values = {
        "models.llm_base_url": "https://main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "saved-main-key",
        "models.vision_api_base_url": "",
        "models.vision_model": "",
        "models.vision_api_type": "openai_compatible",
        "keys.vision_api_key": "",
    }
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))
    route, inherited = mv.resolve_draft_route(base_url="", model="")
    assert route.base_url == "https://main.example/v1"
    assert route.model == "main-model"
    assert inherited == "saved-main-key"
    route2, inherited2 = mv.resolve_draft_route(
        base_url="https://new.example/v1", model="other-model")
    assert route2.base_url == "https://new.example/v1"
    assert inherited2 == ""


def test_llm_client_note_runtime_route_maps_reserve_and_primary():
    from services.llm_client import (LLMClient, LLMAuthError,
                                      get_default_chat_llm,
                                      set_default_chat_llm)

    class _Exc(LLMAuthError):
        error_category = pr.CATEGORY_AUTH

    client = LLMClient.__new__(LLMClient)
    client._chat_model = "main-model"
    client._base_url = "https://main.example/v1"
    client._fallback_model = "reserve-model"
    client._fallback_base_url = "https://reserve.example/v1"
    err = _Exc("auth failed")
    client._note_runtime_route(
        reserve=True, model="reserve-model",
        provider="reserve.example", reason_exc=err)
    snap = pr.runtime_route_snapshot()
    assert snap["active"] == "reserve"
    assert snap["active_reserve"] is True
    assert snap["model"] == "reserve-model"
    assert snap["primary_model"] == "main-model"
    assert snap["reason_category"] == pr.CATEGORY_AUTH
    assert "отклонил API-ключ" in snap["reason_message"]

    client._note_runtime_route(
        reserve=False, model="main-model", provider="main.example")
    snap = pr.runtime_route_snapshot()
    assert snap["active"] == "primary"
    assert snap["active_reserve"] is False
    assert snap["reason_message"] == ""

def test_vision_saved_foreign_host_key_is_not_inherited_by_main_draft(monkeypatch):
    from services import mca_vision as mv
    values = {
        "models.vision_api_base_url": "https://vision.example/v1",
        "keys.vision_api_key": "sk-vision-secret",
        "models.vision_model": "vision-model",
        "models.vision_api_type": "openai_compatible",
        "models.llm_base_url": "https://main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "",
    }
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))
    saved = mv.resolve_route()
    assert saved.source == "dedicated"
    assert saved.base_url == "https://vision.example/v1"
    assert saved.api_key_present is True
    assert mv.api_key_for(saved) == "sk-vision-secret"

    # Draft cleared to inherit main: the foreign-host Vision key must not be
    # sent to the main host.
    draft, inherited = mv.resolve_draft_route(base_url="", model="")
    assert draft.base_url == "https://main.example/v1"
    assert draft.model == "main-model"
    assert draft.api_key_present is False
    assert inherited == ""
    assert mv.api_key_for(draft) == ""

    draft_main, inherited_main = mv.resolve_draft_route(
        base_url="https://main.example/v1", model="vision-model")
    assert draft_main.base_url == "https://main.example/v1"
    assert inherited_main == ""
    assert mv.api_key_for(draft_main) == ""

    # Dedicated endpoint comparison is aligned with host/port (not raw path).
    assert mv._vision_endpoint_is_dedicated(
        "https://vision.example/v1", "https://main.example/v1") is True
    assert mv._vision_endpoint_is_dedicated(
        "https://main.example/v1", "https://main.example/v2") is False
    assert mv._vision_endpoint_is_dedicated(
        "http://127.0.0.1:8000/v1", "http://127.0.0.1:8000/v2") is False
    assert mv._vision_endpoint_is_dedicated(
        "http://127.0.0.1:8001/v1", "http://127.0.0.1:8000/v1") is True


def test_vision_test_draft_foreign_key_missing_without_network(
        client, monkeypatch):
    from services import mca_vision as mv
    from web.api import routes
    values = {
        "models.vision_api_base_url": "https://vision.example/v1",
        "keys.vision_api_key": "sk-vision-secret",
        "models.vision_model": "vision-model",
        "models.vision_api_type": "openai_compatible",
        "models.llm_base_url": "https://main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "",
    }
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))
    called = []

    async def _no_network(*args, **kwargs):
        called.append((args, kwargs))
        raise AssertionError("vision probe must not call network")

    monkeypatch.setattr(mv, "probe_connection", _no_network)
    routes.reset_vision_test_rate_limit()
    resp = client.post(
        "/api/vision/test",
        json={"draft": True, "base_url": "https://main.example/v1",
              "model": "vision-model", "api_key": ""},
        headers=_hdr(ADMIN_ID))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert body["error_category"] == "missing_api_key"
    assert body["user_message"] == "Укажите API-ключ для нового адреса сервера."
    assert called == []


@pytest.mark.parametrize("block", [
    "intel_history_main", "intel_background_main", "intel_reflection_main",
])
def test_probe_draft_inherited_intel_resolves_main_base_model_key(
        monkeypatch, block):
    values = {
        "models.llm_base_url": "https://main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "main-key",
    }
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))
    calls = []

    async def fake_openai(base_url, api_key="", model="", kind="chat",
                          timeout=None, **kwargs):
        calls.append((base_url, api_key, model, kind))
        return {"ok": True, "status": "ok", "http_status": 200,
                "latency_ms": 1, "checked_at": "2026-12-25T00:00:00Z"}

    monkeypatch.setattr(llm_probe, "probe_openai", fake_openai)
    res = asyncio.run(llm_probe.probe_block(block, "", "", "", draft=True))
    assert res["ok"] is True, res
    assert calls == [("https://main.example/v1", "main-key", "main-model",
                      "chat")]
    # Draft probe never mutates working values.
    assert values["models.llm_base_url"] == "https://main.example/v1"


def test_probe_draft_inherited_embeddings_fallback_rules(monkeypatch):
    values = {
        "models.embedding_model_name": "primary-model",
        "models.embedding_fallback_base_url": "https://legacy.example/v1",
        "models.embedding_fallback_model": "legacy-model",
        "models.embedding_fallback1_base_url": "https://fb1.example/v1",
        "models.embedding_fallback1_model": "fb1-model",
        "keys.embedding_fallback_api_key": "legacy-key",
        "keys.embedding_fallback_api_key_2": "key2",
    }
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))
    calls = []

    async def fake_openai(base_url, api_key="", model="", kind="chat",
                          timeout=None, **kwargs):
        calls.append((base_url, api_key, model, kind))
        return {"ok": True, "status": "ok", "http_status": 200,
                "latency_ms": 1, "checked_at": "2026-12-25T00:00:00Z"}

    monkeypatch.setattr(llm_probe, "probe_openai", fake_openai)

    res1 = asyncio.run(llm_probe.probe_block(
        "embeddings_fallback1", "", "", "", draft=True))
    assert res1["ok"] is True, res1
    assert calls[-1] == ("https://fb1.example/v1", "legacy-key",
                         "fb1-model", "embeddings")

    res2 = asyncio.run(llm_probe.probe_block(
        "embeddings_fallback2", "", "", "", draft=True))
    assert res2["ok"] is True, res2
    assert calls[-1] == ("https://fb1.example/v1", "key2",
                         "fb1-model", "embeddings")
    res2saved = asyncio.run(llm_probe.probe_block(
        "embeddings_fallback2", "", "", "", draft=False))
    assert res2saved["ok"] is True, res2saved
    assert calls[-1] == ("https://fb1.example/v1", "key2",
                         "fb1-model", "embeddings")

    # New host without a key: honest missing_api_key, no network.
    calls.clear()
    blocked = asyncio.run(llm_probe.probe_block(
        "embeddings_fallback2", "https://new.example/v1", "", "", draft=True))
    assert blocked["ok"] is False
    assert blocked["error_category"] == "missing_api_key"
    assert blocked["user_message"] == "Укажите API-ключ для нового адреса сервера."
    assert calls == []

    # The saved address is the only recipient, even when another address
    # used to be the shared fallback. Explicit blank form fields inherit.
    for draft in (True, False):
        for action in (llm_probe.probe_block, llm_probe.list_models):
            result = asyncio.run(action(
                "embeddings_fallback1", "https://legacy.example/v1", draft=draft))
            assert result["error_category"] == "missing_api_key"
    assert not calls
    values["models.embedding_fallback1_base_url"] = ""
    values["models.embedding_fallback1_model"] = ""
    assert asyncio.run(llm_probe.probe_block("embeddings_fallback1"))["ok"]
    assert calls == [("https://legacy.example/v1", "legacy-key",
                      "legacy-model", "embeddings")]


def test_embedding_form_omission_clear_and_cascade_save(client, monkeypatch):
    from services import embedding_control_plane as ecp
    from services import hot_config as hot
    from services.llm_client import LLMClient
    from web.api import routes

    monkeypatch.setattr(hot, "_cache", client.cache)
    runtime = LLMClient("https://chat.test", "", "chat", "primary")
    headers = _hdr(ADMIN_ID)
    first = "https://first.example/v1"
    second = "https://second.example/v1"

    def save(values):
        return client.post("/api/config", headers=headers, json={"items": [
            {"key": key, "value": value} for key, value in values.items()]})

    assert save({"models.embedding_fallback1_base_url": first,
                 "models.embedding_fallback1_model": "first",
                 "models.embedding_fallback2_base_url": second,
                 "models.embedding_fallback2_model": "second",
                 "keys.embedding_fallback_api_key": "one",
                 "keys.embedding_fallback_api_key_2": "two"}).status_code == 200
    calls = []

    async def probe(base, key, model, **kwargs):
        calls.append((base, key, model))
        return {"ok": True, "http_status": 200}

    monkeypatch.setattr(llm_probe, "probe_openai", probe)

    def check(**draft):
        routes.reset_llm_test_rate_limit()
        return client.post("/api/llm/test", headers=headers, json={
            "block": "embeddings_fallback2", "draft": True, **draft}).json()

    assert check()["ok"] and check(model="")["ok"]
    assert check(base_url="")["error_category"] == "missing_api_key"
    assert check(base_url="", api_key="fresh")["ok"]
    assert calls == [(second, "two", "second"), (second, "two", "first"),
                     (first, "fresh", "second")]
    assert runtime._embed_fallback_profiles[1]["base_url"] == second
    assert client.post("/api/llm/models", headers=headers, json={
        "block": "embeddings_fallback2", "base_url": ""}).json()[
            "error_category"] == "missing_api_key"
    clear = {"models.embedding_fallback2_base_url": ""}
    assert save(clear).status_code == 422
    assert save({**clear, "keys.embedding_fallback_api_key_2": "fresh"}).status_code == 200
    inherited = save({"models.embedding_fallback1_base_url": second,
                      "keys.embedding_fallback_api_key": "new"})
    assert inherited.status_code == 422
    assert "Запасная модель 2" in inherited.text
    assert runtime._embed_fallback_profiles[1] == {
        "alias": "fallback_2", "base_url": first, "key": "fresh", "model": "second"}
    assert ecp.resolve_embedding_profiles()["fallback_2"].base_url == first
    assert client.cache.get("keys.embedding_fallback_api_key") == "one"


def test_probe_draft_inherited_intel_new_host_requires_key(monkeypatch):
    values = {
        "models.llm_base_url": "https://main.example/v1",
        "models.llm_model_name": "main-model",
        "keys.llm_api_key": "main-key",
        "models.intel_history_base_url": "https://intel.example/v1",
        "models.intel_history_model_name": "intel-model",
        "keys.intel_history_api_key": "intel-key",
    }
    monkeypatch.setattr(
        "services.hot_config.get",
        lambda key, default=None: values.get(key, default))
    calls = []

    async def fake_openai(*args, **kwargs):
        calls.append((args, kwargs))
        return {"ok": True, "status": "ok", "http_status": 200,
                "latency_ms": 1}

    monkeypatch.setattr(llm_probe, "probe_openai", fake_openai)
    # Empty draft inherits main base/model + main key (not the foreign intel key).
    res = asyncio.run(llm_probe.probe_block(
        "intel_history_main", "", "", "", draft=True))
    assert res["ok"] is True, res
    assert calls[-1][0][:3] == ("https://main.example/v1", "main-key",
                                "main-model")
    # Explicit new host without key is refused before network.
    calls.clear()
    blocked = asyncio.run(llm_probe.probe_block(
        "intel_history_main", "https://new.example/v1", "new-model", "",
        draft=True))
    assert blocked["ok"] is False
    assert blocked["error_category"] == "missing_api_key"
    assert blocked["user_message"] == "Укажите API-ключ для нового адреса сервера."
    assert calls == []


def test_early_probe_refusals_always_have_category_and_human_message(
        monkeypatch):
    monkeypatch.setattr(
        "services.hot_config.get", lambda key, default=None: "")
    monkeypatch.setattr(
        llm_probe, "_resolve_reference_profile", lambda block: None)

    class _NoNet:
        def __init__(self, *args, **kwargs):
            raise AssertionError("network must not be called")

    monkeypatch.setattr(llm_probe.httpx, "AsyncClient", _NoNet)

    for result in (
        asyncio.run(llm_probe.probe_openai("", "sk-x", "m")),
        asyncio.run(llm_probe.probe_block("direct_main", "", "", "")),
        asyncio.run(llm_probe.list_models("direct_main", "", "", draft=True)),
    ):
        assert result["ok"] is False
        assert result.get("error_category") == "not_configured", result
        assert "Укажите адрес сервера" in result.get("user_message", ""), result

    missing_key = asyncio.run(
        llm_probe.probe_block("direct_fallback", "https://api.example/v1",
                              "m", ""))
    assert missing_key["error_category"] == "not_configured"
    assert missing_key["user_message"] == "Укажите API-ключ подключения."

    bad_url = asyncio.run(llm_probe.probe_block(
        "direct_main", "ftp://127.0.0.1/v1", "m", "sk-x", draft=True))
    assert bad_url["error_category"] == pr.CATEGORY_BAD_URL
    assert "Проверьте адрес сервера" in bad_url["user_message"]

    mask = "\u2022" * 8 + "1111"
    masked = asyncio.run(llm_probe.probe_openai(
        "https://api.example/v1", mask, "m"))
    assert masked["error_category"] == "config_defect"
    assert masked["user_message"]
    masked_models = asyncio.run(llm_probe.list_models(
        "direct_main", "https://api.example/v1", mask, draft=True))
    assert masked_models["error_category"] == "config_defect"
    assert masked_models["user_message"]

    search = asyncio.run(llm_probe.probe_block("search_keys:bad", "", "", ""))
    assert search["error_category"] == "config_defect"
    assert search["user_message"] == "Неизвестный блок проверки."

    share = asyncio.run(llm_probe.probe_block("media_share", "", "", ""))
    assert share["error_category"] == "not_configured"
    assert share["user_message"] == "Укажите ключ доступа."


def test_revoke_key_flow_reports_unified_config_error_without_network(
        client, monkeypatch):
    from web.api import routes
    monkeypatch.setattr(
        "services.hot_config.get", lambda key, default=None: "")
    called = []

    async def _no_network(*args, **kwargs):
        called.append((args, kwargs))
        raise AssertionError("network must not be called")

    monkeypatch.setattr(llm_probe, "_post_json", _no_network)
    cleared = client.post(
        "/api/config",
        json={"items": [{"key": "keys.llm_api_key", "value": ""}]},
        headers=_hdr(ADMIN_ID))
    assert cleared.status_code == 200, cleared.text
    routes.reset_llm_test_rate_limit()
    resp = client.post(
        "/api/llm/test",
        json={"block": "direct_main", "base_url": "https://api.example/v1",
              "model": "m", "api_key": ""},
        headers=_hdr(ADMIN_ID))
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["ok"] is False
    assert body["error_category"] == "not_configured"
    assert "Укажите API-ключ" in body.get("user_message", "")
    assert called == []


def test_global_secret_batch_response_returns_only_mask(client):
    r = client.post(
        "/api/config", headers=_hdr(ADMIN_ID),
        json={"items": [{"key": "keys.image_api_key",
                         "value": "sk-image-batch-1234"}]})
    assert r.status_code == 200, r.text
    assert "sk-image-batch-1234" not in r.text
    state = r.json().get("secret_states", {}).get("keys.image_api_key")
    assert state == {"configured": True, "last4": "1234"}
    # Пустой ввод не удаляет сохранённый глобальный секрет.
    r2 = client.put(
        "/api/config/keys/own", headers=_hdr(ADMIN_ID),
        json={"key_name": "keys.image_api_key", "value": "",
              "scope": "global"})
    assert r2.status_code == 422
    assert client.cache.get("keys.image_api_key") == "sk-image-batch-1234"


def test_chat_key_probe_checks_draft_without_saving(client, monkeypatch):
    from web.api import routes as routes_mod
    routes_mod._LLM_TEST_LAST.clear()
    seen = {}

    async def fake_probe(base, key, model, **kwargs):
        seen.update(base=base, key=key, model=model, kwargs=kwargs)
        return {"ok": True, "status": "ok", "user_message": "Доступна",
                "checked_at": "2026-12-25T10:00:00Z", "latency_ms": 12}

    monkeypatch.setattr(llm_probe, "probe_openai", fake_probe)
    hdr = {**_hdr(USER_ID), "X-Chat-Id": str(USER_ID)}
    before = client.cache.get("keys.llm_api_key")
    r = client.post(
        "/api/config/keys/own/test", headers=hdr,
        json={"key_name": "keys.llm_api_key", "scope": "chat",
              "value": "sk-chat-draft-1234"})
    assert r.status_code == 200, r.text
    assert seen["key"] == "sk-chat-draft-1234"
    assert seen["kwargs"].get("slot") == "answers.primary"
    assert "sk-chat-draft-1234" not in r.text
    assert client.cache.get("keys.llm_api_key") == before
    mask = "\u2022" * 8 + "1234"
    r2 = client.post(
        "/api/config/keys/own/test", headers=hdr,
        json={"key_name": "keys.llm_api_key", "scope": "chat",
              "value": mask})
    assert r2.status_code == 422
    r3 = client.post(
        "/api/config/keys/own/test", headers=hdr,
        json={"key_name": "keys.llm_api_key", "scope": "global",
              "value": "sk-other"})
    assert r3.status_code == 422
