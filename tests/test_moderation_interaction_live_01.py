"""MODERATION-INTERACTION-CORE-01 - live 2.58.325 interaction regressions.

Reproduced live findings (test chat, messages 825-842):

* a new independent kick was coalesced into a pending two-minute mute and got
  the old mute's tariff question;
* a model-decided admin turn with a non-reply response style was replaced by
  the generic "only via vote" refusal instead of the existing checkout;
* a "2-minute" mute answered with day tariffs labelled as hours and offered
  text-only alternatives with no actionable buttons.

These tests use the real handler / durable intake / session store / panel
callbacks.  Only the model and Telegram provider are simulated (the planner
input and the Telegram transport boundary), never the handler result.
"""
from __future__ import annotations

import json

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services.direct_l1 import (
    L1Plan,
    REQUEST_KIND_ADMIN_ACTION,
    REQUEST_KIND_SOURCE_LLM,
    ServiceParams,
)
from services.shop_catalog import ProductKey
from services.shop_moderation_intake import (
    STATUS_CLARIFICATION,
    STATUS_PREVIEW,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    _INTAKE_STORES,
    FakeMessage,
    make_intake,
    make_stack,
)
from tests.test_shop_natural_purchase import _effects


def _values() -> dict:
    """A real-style per-chat tariff grid: 1h / 6h / 1d / 7d."""
    return {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 21600, "price_xtr": 25, "label": "6 часов"},
            {"duration_seconds": 86400, "price_xtr": 50, "label": "1 день"},
            {"duration_seconds": 604800, "price_xtr": 100, "label": "7 дней"},
        ],
        # A fixed-only action (kick) keeps its own compatible price instead of
        # inheriting the unrelated duration grid.
        "shop.products.moderation.price_xtr": 75,
    }


def _plan(action: str, description: str, duration: int | None = None,
          *, username: str = "light34", label: str = "LightNight34") -> L1Plan:
    return L1Plan(
        action="reply",
        request_kind=REQUEST_KIND_ADMIN_ACTION,
        request_kind_source=REQUEST_KIND_SOURCE_LLM,
        service_id="",
        service_params=ServiceParams(
            description=description, duration_seconds=duration,
            action=action, target_username=username, target_label=label),
    )


def _target_message(message_id: int = 301) -> FakeMessage:
    reply = FakeMessage("сообщение цели", user_id=5005, message_id=message_id,
                        chat_id=CHAT)
    reply.from_user.first_name = "LightNight34"
    reply.from_user.username = "light34"
    return reply


def _setup(stack):
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    return stack


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _make_tiered_stack():
    stack = make_stack(effects=_effects(), values=_values())
    _setup(stack)
    return stack


def _payload(capability: str, duration: int | None) -> str:
    return json.dumps({
        "capability": capability,
        "duration_seconds": duration,
        "target_ref": "reply",
        "needs_clarification": False,
    })


@pytest.mark.asyncio
async def test_new_kick_is_independent_from_pending_two_minute_mute():
    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[
        _payload("mute", 120),
        _payload("kick", None),
    ])
    reply = _target_message()

    mute = FakeMessage("мут LightNight34 на 2 минуты", bot=stack.bot,
                       message_id=825, reply_to_message=reply)
    assert await panel_handler.execute_service_request(
        _plan("mute", "мут LightNight34 на 2 минуты", 120), mute) is True
    first = panel_handler._sessions.get(CHAT, BUYER)
    assert first is not None and first.stage == "awaiting_description"
    first_token = first.token
    first_text = stack.bot.sent[-1]["text"]
    # The real catalog terms are shown with a correct day unit.
    assert "1 сут" in first_text and "7 сут" in first_text
    assert "1 ч (сут.)" not in first_text

    kick = FakeMessage("кикни LightNight34", bot=stack.bot, message_id=827,
                       reply_to_message=reply)
    assert await panel_handler.execute_service_request(
        _plan("kick", "кикни LightNight34"), kick) is True

    second = panel_handler._sessions.get(CHAT, BUYER)
    assert second is not None and second.token != first_token
    # The new turn is parsed on its own: the old mute proposal is not appended.
    last_user = intake._llm.calls[-1][-1]["content"]
    request_text = last_user.split("Просьба пользователя:", 1)[-1].strip()
    assert request_text.startswith("кикни LightNight34")
    assert "мут" not in request_text
    # The new kick never inherits the old 2-minute tariff question.
    assert "2 мин" not in stack.bot.sent[-1]["text"]


@pytest.mark.asyncio
async def test_same_action_duration_answer_completes_open_order():
    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[
        _payload("mute", 120),
        _payload("mute", 3600),
    ])
    reply = _target_message()
    mute = FakeMessage("мут LightNight34 на 2 минуты", bot=stack.bot,
                       message_id=825, reply_to_message=reply)
    assert await panel_handler.execute_service_request(
        _plan("mute", "мут LightNight34 на 2 минуты", 120), mute) is True
    first = panel_handler._sessions.get(CHAT, BUYER)
    assert first is not None and first.stage == "awaiting_description"

    # A free-form answer routed by L1 as the same action continues the order
    # (no second order, no repeated question).
    answer = FakeMessage("на час", bot=stack.bot, message_id=831)
    assert await panel_handler.execute_service_request(
        _plan("mute", "на час", 3600), answer) is True

    same = panel_handler._sessions.get(CHAT, BUYER)
    assert same is not None and same.token == first.token
    assert same.stage == "intake_preview"
    preview_text = stack.bot.edited[-1]["text"]
    assert "Срок действия: 1 ч" in preview_text
    assert "тарифа нет" not in preview_text


@pytest.mark.asyncio
async def test_ordinary_chat_turn_is_not_consumed_by_open_draft():
    stack = _make_tiered_stack()
    make_intake(stack, payload=[_payload("mute", 120)])
    reply = _target_message()
    mute = FakeMessage("мут LightNight34 на 2 минуты", bot=stack.bot,
                       message_id=825, reply_to_message=reply)
    assert await panel_handler.execute_service_request(
        _plan("mute", "мут LightNight34 на 2 минуты", 120), mute) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    token = session.token
    sent_before = len(stack.bot.sent)

    ordinary = FakeMessage("как сам?", bot=stack.bot, message_id=835)
    assert await panel_handler.try_pending_session(
        stack.bot, ordinary, "как сам?") is False
    assert len(stack.bot.sent) == sent_before
    still = panel_handler._sessions.get(CHAT, BUYER)
    assert still is not None and still.token == token
    assert still.stage == "awaiting_description"


@pytest.mark.asyncio
async def test_missing_tariff_clarification_has_actionable_buttons_and_days():
    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[_payload("mute", 120)])
    outcome = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="мут LightNight34 на 2 минуты",
        reply=_reply_target())
    assert outcome.status == STATUS_CLARIFICATION
    options = outcome.preview.get("duration_options") or []
    assert {int(item["seconds"]) for item in options} >= {
        3600, 21600, 86400, 604800}
    assert "1 сут" in outcome.text and "7 сут" in outcome.text
    assert "1 ч (сут.)" not in outcome.text and "7 ч (сут.)" not in outcome.text
    # Prices are the real server-priced values, not invented labels.
    assert "10 ★" in outcome.text and "100 ★" in outcome.text

    session = panel.PanelSession(
        token="abcd1234", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.MODERATION, duration_seconds=120,
        stage="awaiting_description")
    view = panel.intake_view(session, outcome)
    callbacks = [button.data for row in view.rows
                 for button in row if button.data]
    assert "sp:ifd:abcd1234:3600" in callbacks
    assert "sp:ifd:abcd1234:604800" in callbacks
    assert "ответ" in view.text.lower()  # free-form answer stays possible


def _reply_target():
    from services.shop_moderation_intent import ReplyTarget
    return ReplyTarget(user_id=5005, username="light34",
                       name="LightNight34", message_id=301, is_bot=False)


@pytest.mark.asyncio
async def test_clicked_duration_option_reprices_and_keeps_action_and_target():
    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[_payload("mute", 120)])
    outcome = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="мут LightNight34 на 2 минуты", reply=_reply_target())
    assert outcome.status == STATUS_CLARIFICATION

    # Exactly the existing `ifd` callback path: choose the 1h button.
    edited = await intake.edit_field(
        user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
        field="duration", duration_seconds=3600)
    assert edited.status == STATUS_PREVIEW
    assert "Срок действия: 1 ч" in edited.text
    assert "10 ★" in edited.text
    # The goal (action) and the verified addressee are retained.
    stored = stack.intake_store.session(outcome.session_id)
    assert stored.intent["capability"] == "mute"
    assert stored.intent["params"]["target_user_id"] == 5005
    assert stored.intent["params"]["target_username"] == "light34"


@pytest.mark.asyncio
async def test_intake_exception_keeps_durable_draft_and_concrete_retry(
        monkeypatch):
    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[_payload("mute", 120)])

    async def boom(**_kwargs):
        raise RuntimeError("isolated provider failure")

    monkeypatch.setattr(intake, "describe", boom)
    message = FakeMessage("мут LightNight34 на 2 минуты", bot=stack.bot,
                          message_id=831, reply_to_message=_target_message())
    assert await panel_handler.execute_service_request(
        _plan("mute", "мут LightNight34 на 2 минуты", 120), message) is True
    sent = stack.bot.sent[-1]["text"]
    assert "не удалось разобрать действие" in sent.lower()
    # Parameters are not thrown away: the same draft can be retried.
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_description"


@pytest.mark.asyncio
async def test_handler_safety_net_reports_retry_not_generic_direct_refusal(
        monkeypatch):
    stack = _make_tiered_stack()
    make_intake(stack, payload=[_payload("mute", 120)])

    async def boom(*_args, **_kwargs):
        raise RuntimeError("isolated save failure")

    monkeypatch.setattr(panel_handler, "_handle_intake_describe", boom)
    message = FakeMessage("мут LightNight34 на 2 минуты", bot=stack.bot,
                          message_id=832, reply_to_message=_target_message())
    assert await panel_handler.execute_service_request(
        _plan("mute", "мут LightNight34 на 2 минуты", 120), message) is True
    sent = message.answers[-1][0]
    assert "Не удалось подготовить оформление" in sent
    assert "Параметры сохранены" in sent
    assert "только существующим голосованием" not in sent


class _FlakyBeginConn:
    def __init__(self, *, failures: int, message: str):
        self.failures = int(failures)
        self.message = message
        self.calls = 0

    def execute(self, statement: str):
        self.calls += 1
        if statement.startswith("BEGIN") and self.calls <= self.failures:
            import sqlite3
            raise sqlite3.OperationalError(self.message)
        return None


def test_panel_store_retries_a_transient_begin_lock():
    from services.shop_panel_store import SQLitePanelDraftStore

    store = object.__new__(SQLitePanelDraftStore)
    store._conn = _FlakyBeginConn(failures=2, message="database is locked")
    store._begin_immediate()
    assert store._conn.calls == 3          # initial + two bounded retries


def test_panel_store_does_not_mask_a_non_lock_error():
    from services.shop_panel_store import SQLitePanelDraftStore

    store = object.__new__(SQLitePanelDraftStore)
    store._conn = _FlakyBeginConn(failures=99, message="no such table: x")
    with pytest.raises(Exception, match="no such table"):
        store._begin_immediate()
    assert store._conn.calls == 1          # not retried


@pytest.mark.asyncio
async def test_established_action_read_failure_keeps_open_order(
        monkeypatch):
    import sqlite3

    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[
        _payload("mute", 120),
        _payload("kick", None),
    ])
    reply = _target_message()
    mute = FakeMessage("мут LightNight34 на 2 минуты", bot=stack.bot,
                       message_id=825, reply_to_message=reply)
    assert await panel_handler.execute_service_request(
        _plan("mute", "мут LightNight34 на 2 минуты", 120), mute) is True
    first = panel_handler._sessions.get(CHAT, BUYER)
    assert first is not None

    def boom(**_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(intake, "established_action", boom)
    kick = FakeMessage("кикни LightNight34", bot=stack.bot, message_id=827,
                       reply_to_message=reply)
    assert await panel_handler.execute_service_request(
        _plan("kick", "кикни LightNight34"), kick) is True
    sent = kick.answers[-1][0]
    assert "Параметры сохранены" in sent
    still = panel_handler._sessions.get(CHAT, BUYER)
    assert still is not None and still.token == first.token
    assert still.stage == "awaiting_description"


@pytest.mark.asyncio
async def test_locked_draft_save_keeps_open_order_and_reports_retry(
        monkeypatch, tmp_path):
    """A transient lock on the continuation save must not lose the order."""
    import sqlite3

    from services.shop_panel_store import SQLitePanelDraftStore
    from tests.test_shop_panel import NOW

    stack = _make_tiered_stack()
    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                  now_fn=lambda: NOW)
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        intake = make_intake(stack, payload=[
            _payload("mute", 120),
            _payload("mute", 3600),
        ])
        reply = _target_message()
        mute = FakeMessage("мут LightNight34 на 2 минуты", bot=stack.bot,
                           message_id=825, reply_to_message=reply)
        assert await panel_handler.execute_service_request(
            _plan("mute", "мут LightNight34 на 2 минуты", 120), mute) is True
        first = store.get(CHAT, BUYER)
        assert first is not None and first.stage == "awaiting_description"
        token = first.token

        def locked(*_args, **_kwargs):
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(store, "save", locked)
        answer = FakeMessage("на час", bot=stack.bot, message_id=831)
        assert await panel_handler.execute_service_request(
            _plan("mute", "на час", 3600), answer) is True
        sent = answer.answers[-1][0]
        assert "занято" in sent.lower()
        assert "не исполнено" in sent.lower() and "не списано" in sent.lower()
        still = store.get(CHAT, BUYER)
        assert still is not None and still.token == token
        assert still.stage == "awaiting_description"
    finally:
        panel_handler._sessions = panel.SessionStore()
        store.close()

    """Live 2.58.325 message 831: `database is locked` at `_sessions.create`.

    The exception escaped to Direct and surfaced as the generic "only via
    vote" refusal even though no vote was attempted.  A transient lock must
    keep the turn handled, report the real condition and charge nothing.
    """
    import sqlite3

    stack = _make_tiered_stack()
    make_intake(stack, payload=[_payload("mute", 3600)])

    def locked(**_kwargs):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(panel_handler._sessions, "create", locked)
    message = FakeMessage("мут LightNight34 на 1 час", bot=stack.bot,
                          message_id=831, reply_to_message=_target_message())
    assert await panel_handler.execute_service_request(
        _plan("mute", "мут LightNight34 на 1 час", 3600), message) is True
    sent = message.answers[-1][0]
    assert "занято" in sent.lower()
    assert "не исполнено" in sent.lower() and "не списано" in sent.lower()
    assert "только существующим голосованием" not in sent
    assert stack.store.list_by_user(BUYER) == []

