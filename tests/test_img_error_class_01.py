"""IMG-ERROR-CLASS-01 — classify image-provider failures by the real outcome.

Live acceptance evidence (`image-provider-balance-01.md`) proved the defect:
the single configured image provider answered HTTP 402 `insufficient_balance`
(empty account balance), but `capability_registry` mapped `payment_required`
to `not_configured`, so the user was told «генератор не подключён — доступа к
провайдеру нет». The provider is reachable; its account has no funds.

This contract is about the STRUCTURED classification of the external call
result, never about user wording:

  * 402 / `payment_required`      -> `payment_required` class;
  * 401/403 (unauthorized/forbidden) -> `authorization` class;
  * 429 / `rate_limited`          -> `rate_limited` class;
  * 5xx / network / timeout       -> `temporarily_unavailable` class;
  * a provider that really has no key/model -> `not_configured`.

The user text stays short, honest and secret/balance-free. Fail-closed is
preserved on the real orchestration point (`produce_artifact`): a 402 releases
the durable reservation, consumes no credit and writes no ledger row.

TEST-LIFECYCLE: CONTRACT owner=IMG-ERROR-CLASS-01 (2.58.308 base)
"""
from __future__ import annotations

import base64

import httpx
import pytest

from services import capability_registry as caps
from services import image_credits
from services import image_generation as ig
from services import worker_budget
from services.database import DatabaseService

CHAT = -1005778012842
USER = 7001

#: real provider reason (image_generation._reason_from_status / generate) ->
#: failure template class. HTTP variants are the raw `http_<n>` codes.
CLASS_BY_REASON = {
    "payment_required": "payment_required",
    "http_402": "payment_required",
    "unauthorized": "authorization",
    "forbidden": "authorization",
    "http_401": "authorization",
    "http_403": "authorization",
    "rate_limited": "rate_limited",
    "http_429": "rate_limited",
    "bad_gateway": "temporarily_unavailable",
    "unavailable": "temporarily_unavailable",
    "http_500": "temporarily_unavailable",
    "http_502": "temporarily_unavailable",
    "http_503": "temporarily_unavailable",
    "http_504": "temporarily_unavailable",
    "timeout": "temporarily_unavailable",
    "network": "temporarily_unavailable",
    "unreachable": "temporarily_unavailable",
    "provider_unavailable": "temporarily_unavailable",
    "provider_unconfigured": "not_configured",
    "key_absent": "not_configured",
    "model_absent": "not_configured",
}


class _Resp:
    def __init__(self, status, *, text="", payload=None):
        self.status_code = status
        self.text = text
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no json body")
        return self._payload


def _patch_http(monkeypatch, response):
    calls = {"n": 0}

    async def fake_http(method, url, *, json_body=None, headers=None,
                        timeout=90.0):
        calls["n"] += 1
        if isinstance(response, BaseException):
            raise response
        return response

    monkeypatch.setattr(ig, "_http_request", fake_http)
    return calls


@pytest.fixture(autouse=True)
def _reset_caps():
    caps.reset_cache()
    yield
    caps.reset_cache()


# ── 1. External outcome -> machine reason (real generate path) ──────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("status,reason", [
    (401, "unauthorized"),
    (402, "payment_required"),
    (403, "forbidden"),
    (429, "rate_limited"),
    (500, "http_500"),
    (502, "bad_gateway"),
    (503, "unavailable"),
])
async def test_generate_maps_http_status_to_reason(monkeypatch, status, reason):
    """The REAL provider call maps the HTTP status to the honest reason."""
    _patch_http(monkeypatch, _Resp(status, text='{"error":"x"}'))
    result = await ig.generate("кот", chat_id=CHAT, consume_budget=False,
                               retry=False)
    assert result.ok is False
    assert result.reason == reason


@pytest.mark.asyncio
@pytest.mark.parametrize("exc,reason", [
    (httpx.ReadTimeout("slow"), "timeout"),
    (httpx.ConnectError("down"), "network"),
])
async def test_generate_maps_transport_failure_to_reason(monkeypatch, exc, reason):
    _patch_http(monkeypatch, exc)
    result = await ig.generate("кот", chat_id=CHAT, consume_budget=False,
                               retry=False)
    assert result.ok is False and result.reason == reason


@pytest.mark.asyncio
async def test_generate_success_path_unchanged(monkeypatch):
    """A 200 provider answer still produces image bytes (no regression)."""
    png = b"\x89PNG\r\n\x1a\n" + b"0" * 16
    _patch_http(monkeypatch, _Resp(
        200, text="{}", payload={"data": [{
            "b64_json": base64.b64encode(png).decode("ascii")}]}))
    result = await ig.generate("кот", chat_id=CHAT, consume_budget=False)
    assert result.ok is True and result.content == png


# ── 2. Machine reason -> failure template class (public mapping) ────────────

@pytest.mark.parametrize("reason,expected", sorted(CLASS_BY_REASON.items()))
def test_failure_code_taxonomy(reason, expected):
    assert caps.failure_code_for_reason(reason) == expected


def test_payment_is_not_reported_as_not_configured():
    """The exact live defect: 402 must not collapse into «not connected»."""
    code = caps.failure_code_for_reason("payment_required")
    assert code != "not_configured"
    assert code == "payment_required"
    text, block, _src = caps.failure_message_for_reason("payment_required")
    assert block == "message.image_failure.payment_required"
    low = text.lower()
    # honest: payment/billing, not «provider not connected»; no secret/balance.
    assert "не подключ" not in low
    assert "доступа к провайдеру нет" not in low
    assert "счёт" in low or "счет" in low or "баланс" in low or "оплат" in low
    assert "$" not in text and "usd" not in low


def test_new_classes_have_distinct_honest_texts():
    codes = ("not_configured", "payment_required", "authorization",
             "rate_limited", "temporarily_unavailable")
    texts = {}
    for code in codes:
        text, block, _src = caps.failure_text(code)
        assert block == f"message.image_failure.{code}"
        assert text.strip()
        texts[code] = text
    assert len(set(texts.values())) == len(codes), "классы должны различаться"
    # authorization names the rejected key/access, not payment and not "not
    # connected".
    auth = texts["authorization"].lower()
    assert "ключ" in auth or "доступ" in auth
    assert "счёт" not in auth and "счет" not in auth
    # rate limit names the provider asking to wait, not user quota.
    rate = texts["rate_limited"].lower()
    assert "подожд" in rate or "част" in rate or "лимит" in rate


# ── 3. Real orchestration seam: failure -> user-visible block ───────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("reason,expected", [
    ("payment_required", "payment_required"),
    ("unauthorized", "authorization"),
    ("forbidden", "authorization"),
    ("rate_limited", "rate_limited"),
    ("timeout", "temporarily_unavailable"),
    ("http_503", "temporarily_unavailable"),
])
async def test_maybe_handle_keyword_uses_class_text(monkeypatch, reason,
                                                    expected):
    from services.tool_router import ToolContext

    async def _true(*_a, **_k):
        return True

    async def fail_run(request, *, bot=None, correlation_id=None):
        return ig.GenerationResult(ok=False, reason=reason)

    monkeypatch.setattr(ig, "resolve_module_enabled", _true)
    monkeypatch.setattr(ig, "run_image_request", fail_run)
    ctx = ToolContext(1, "Бот, нарисуй кота", bot=object())
    block = await ig.maybe_handle_keyword(ctx, "Бот, нарисуй кота")
    text, block_id, _src = caps.failure_text(expected)
    assert f'reason="{expected}"' in block
    assert text in block
    assert block_id == f"message.image_failure.{expected}"
    if expected != "not_configured":
        assert "не подключ" not in block.lower()


# ── 4. Fail-closed on the real reservation/release orchestration ────────────

class _FakeBot:
    id = 999


@pytest.mark.asyncio
async def test_402_fail_closed_releases_reservation_no_charge(tmp_path,
                                                              monkeypatch):
    """HTTP 402 through the REAL generate path + REAL durable reservation:
    reservation released, no credit consumed, no ledger row."""
    db = DatabaseService(str(tmp_path / "credits.db"))
    await db.initialize()
    ig.set_entitlement_db(db)

    async def no_freq(chat_id, user_id):
        return ig.ImageFreqDecision(
            applied=False, allowed=True, limits=None, remaining_seconds=0)

    async def reserve_mode(chat_id):
        return "reserve", "ok"

    _patch_http(monkeypatch, _Resp(
        402, text='{"error":"insufficient_balance"}'))
    monkeypatch.setattr(ig, "image_freq_state", no_freq)
    monkeypatch.setattr(ig, "image_reserve_mode", reserve_mode)
    monkeypatch.setattr(image_credits, "free_daily_limit", lambda: 1)
    monkeypatch.setenv("IMAGE_ARTIFACT_DIR", str(tmp_path / "artifacts"))

    try:
        day = worker_budget.image_day(CHAT)
        await image_credits.grant_pack(
            db, order_id="o-402", chat_id=CHAT, user_id=USER, quantity=2)
        # Exhaust the single free unit so the request takes a PAID lot.
        await image_credits.reserve_credit(
            db, chat_id=CHAT, user_id=USER, idem_key="free-402", day=day,
            free_limit=1)

        production = await ig.produce_artifact(
            _FakeBot(), CHAT, "кот", user_id=USER, db=db,
            correlation_id="req-402", source="tool")

        assert production.deliverable is False
        assert production.result.ok is False
        assert production.result.reason == "payment_required"

        cur = await db.db.execute(
            f"SELECT status, error_code FROM {image_credits.RESERVATIONS_TABLE} "
            "WHERE idem_key != ?", ("free-402",))
        rows = await cur.fetchall()
        assert rows, "paid reservation row must exist"
        assert any(status == "released" and code == "payment_required"
                   for status, code in rows), rows

        cur = await db.db.execute(
            f"SELECT COALESCE(SUM(consumed),0), COALESCE(SUM(reserved),0), "
            f"COALESCE(SUM(revoked),0) FROM {image_credits.LOTS_TABLE}")
        consumed, reserved, revoked = await cur.fetchone()
        assert (consumed, reserved, revoked) == (0, 0, 0)

        balance = await image_credits.balance(
            db, chat_id=CHAT, user_id=USER, day=day)
        assert balance["paid_available"] == 2

        cur = await db.db.execute("SELECT COUNT(*) FROM shop_ledger")
        assert (await cur.fetchone())[0] == 0
    finally:
        ig.set_entitlement_db(None)
        await db.close()
