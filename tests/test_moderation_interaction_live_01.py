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

import asyncio
import contextlib
import json
import sqlite3
import time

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
        # A one-shot action has its own explicit fixed price; a product grid
        # or product-level fixed value is never its price.
        "shop.moderation.actions.kick.price_xtr": 75,
    }


def _plan(action: str, description: str, duration: int | None = None,
          *, username: str = "light34", label: str = "LightNight34",
          relation: str = "") -> L1Plan:
    return L1Plan(
        action="reply",
        request_kind=REQUEST_KIND_ADMIN_ACTION,
        request_kind_source=REQUEST_KIND_SOURCE_LLM,
        service_id="",
        service_params=ServiceParams(
            description=description, duration_seconds=duration,
            action=action, target_username=username, target_label=label,
            relation=relation),
    )


def _target_message(message_id: int = 301, *, user_id: int = 5005,
                    username: str = "light34",
                    label: str = "LightNight34") -> FakeMessage:
    reply = FakeMessage("сообщение цели", user_id=user_id,
                        message_id=message_id, chat_id=CHAT)
    reply.from_user.first_name = label
    reply.from_user.username = username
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
    stack = make_stack(effects=_effects(), values=_values(),
                       usernames={5005: "light34", 6006: "another"})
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
    assert first is not None and first.stage == panel_handler.PANEL_TIER_WAIT_STAGE
    first_token = first.token
    first_text = stack.bot.sent[-1]["text"]
    # The missing exact term is an explicit nearest-term warning, not a silent
    # preselect; the real nearest term and price are named in the text.
    assert "1 ч" in first_text and "10" in first_text
    assert "1 ч (сут.)" not in first_text

    kick = FakeMessage("кикни LightNight34", bot=stack.bot, message_id=827,
                       reply_to_message=reply)
    assert await panel_handler.execute_service_request(
        _plan("kick", "кикни LightNight34", relation="new"), kick) is True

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
async def test_same_action_new_target_is_an_independent_order():
    """F1a: a second mute of another participant is not a continuation.

    The model marks it ``new`` even though the action is the same as the open
    order.  The handler must create a new panel/intake, keep the new target and
    leave the old order's target untouched.
    """
    stack = _make_tiered_stack()
    intake = make_intake(stack, payload=[
        _payload("mute", 120),
        _payload("mute", 3600),
    ])
    reply_a = _target_message()
    a = FakeMessage("мут LightNight34 на 2 минуты", bot=stack.bot,
                    message_id=825, reply_to_message=reply_a)
    assert await panel_handler.execute_service_request(
        _plan("mute", "мут LightNight34 на 2 минуты", 120,
              relation="new"), a) is True
    first = panel_handler._sessions.get(CHAT, BUYER)
    assert first is not None

    reply_b = _target_message(302, user_id=6006, username="another",
                              label="Другой")
    b = FakeMessage("И отдельно запрети Другому писать на час", bot=stack.bot,
                    message_id=827, reply_to_message=reply_b)
    assert await panel_handler.execute_service_request(
        _plan("mute", b.text, 3600, username="another", label="Другой",
              relation="new"), b) is True
    second = panel_handler._sessions.get(CHAT, BUYER)
    assert second is not None and second.token != first.token
    assert second.intake_session_id != first.intake_session_id
    stored = stack.intake_store.session(second.intake_session_id)
    assert stored.intent["params"]["target_user_id"] == 6006
    assert stored.intent["params"]["target_username"] == "another"
    # The first order keeps its own target; it was not overwritten.
    old = stack.intake_store.session(first.intake_session_id)
    assert old.intent["params"]["target_user_id"] == 5005
    # The parser saw only the new goal, not the old one concatenated.
    request_text = intake._llm.calls[-1][-1]["content"].split(
        "Просьба пользователя:", 1)[-1].strip()
    assert request_text.startswith("И отдельно запрети Другому")
    assert "LightNight34" not in request_text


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
    assert first is not None and first.stage == panel_handler.PANEL_TIER_WAIT_STAGE

    # A free-form answer routed by L1 as the same action continues the order
    # (no second order, no repeated question).
    answer = FakeMessage("на час", bot=stack.bot, message_id=831)
    assert await panel_handler.execute_service_request(
        _plan("mute", "на час", 3600, relation="continue"), answer) is True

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
    assert still.stage == panel_handler.PANEL_TIER_WAIT_STAGE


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
    # The warning names the nearest real term; every real term stays available
    # as an actionable option with its own server price.
    labels = {str(item.get("label") or "") for item in options}
    assert {"1 сут", "7 сут"} <= labels
    prices = {str(item.get("price_text") or "") for item in options}
    assert any("10" in price for price in prices)
    assert any("100" in price for price in prices)

    session = panel.PanelSession(
        token="abcd1234", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.MODERATION, duration_seconds=120,
        stage="awaiting_description")
    view = panel.intake_view(session, outcome)
    callbacks = [button.data for row in view.rows
                 for button in row if button.data]
    assert any(item.startswith("sp:ifd:abcd1234:3600:")
               for item in callbacks)
    assert any(item.startswith("sp:ifd:abcd1234:604800:")
               for item in callbacks)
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
    sent = message.answers[-1][0]
    assert "Не удалось подготовить оформление" in sent
    assert "Параметры сохранены" in sent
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


@pytest.mark.asyncio
async def test_panel_store_write_does_not_block_event_loop(tmp_path):
    """F2: a writer lock must not freeze the event loop.

    The store write runs in a worker thread; a coroutine that releases the
    lock mid-acquisition must run, and a heartbeat must progress while the
    write waits.
    """
    from services.shop_panel_store import SQLitePanelDraftStore

    path = str(tmp_path / "contention.db")
    store = SQLitePanelDraftStore(path)
    writer = sqlite3.connect(path)
    writer.execute("BEGIN IMMEDIATE")
    released: list[float] = []
    ticks: list[int] = []

    async def release():
        await asyncio.sleep(0.02)
        writer.rollback()
        released.append(time.monotonic())

    async def heartbeat():
        for _ in range(30):
            ticks.append(1)
            await asyncio.sleep(0.01)

    release_task = asyncio.create_task(release())
    beat_task = asyncio.create_task(heartbeat())
    await asyncio.sleep(0)
    started = time.monotonic()
    session = await asyncio.to_thread(
        store.create, chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.MODERATION, duration_seconds=3600,
        stage="awaiting_description")
    elapsed = time.monotonic() - started
    await release_task
    await beat_task
    try:
        assert session is not None
        assert released, "release coroutine did not run during acquisition"
        assert len(ticks) >= 2, "event loop did not progress during acquisition"
        assert elapsed < 3.0
    finally:
        store.close()
        writer.close()


@pytest.mark.asyncio
async def test_reply_to_prompt_edit_agrees_and_keeps_target():
    """The pre-L1 reply path is an edit of the same open order too."""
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
    assert first is not None and first.session_message_id is not None

    prompt = FakeMessage("уточняющий вопрос", user_id=42,
                         message_id=first.session_message_id)
    prompt.from_user.is_bot = True
    correction = FakeMessage(
        "Исправь: лучше просто исключи его", bot=stack.bot, message_id=828,
        reply_to_message=prompt)
    # The tier-wait card is a waiting window, not a description editor: a
    # reply is not swallowed by the pre-L1 hook, and the same turn reaches L1
    # which continues the same order with the corrected action and target.
    assert await panel_handler.try_pending_session(
        stack.bot, correction, correction.text) is False
    assert await panel_handler.execute_service_request(
        _plan("kick", correction.text, relation="continue"), correction) is True
    same = panel_handler._sessions.get(CHAT, BUYER)
    assert same is not None and same.token == first.token
    assert same.stage == "intake_preview"
    stored = stack.intake_store.session(same.intake_session_id)
    assert stored.intent["capability"] == "kick"
    assert stored.intent["params"]["target_user_id"] == 5005


@pytest.mark.asyncio
async def test_handler_draft_create_yields_to_writer_release(tmp_path):
    """F2: the real handler entrypoint must not block the event loop."""
    from services.shop_panel_store import SQLitePanelDraftStore
    from tests.test_shop_panel import NOW

    stack = _make_tiered_stack()
    store = SQLitePanelDraftStore(str(tmp_path / "handler-drafts.db"),
                                  now_fn=lambda: NOW)
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service, store=store)
    make_intake(stack, payload=[_payload("mute", 3600)])
    path = str(tmp_path / "handler-drafts.db")
    writer = sqlite3.connect(path)
    writer.execute("BEGIN IMMEDIATE")
    released: list[int] = []
    ticks: list[int] = []

    async def release():
        await asyncio.sleep(0.02)
        writer.rollback()
        released.append(1)

    async def heartbeat():
        for _ in range(30):
            ticks.append(1)
            await asyncio.sleep(0.01)

    release_task = asyncio.create_task(release())
    beat_task = asyncio.create_task(heartbeat())
    await asyncio.sleep(0)
    message = FakeMessage("мут LightNight34 на 1 час", bot=stack.bot,
                          message_id=900,
                          reply_to_message=_target_message())
    try:
        assert await panel_handler.execute_service_request(
            _plan("mute", "мут LightNight34 на 1 час", 3600,
                  relation="new"), message) is True
        await release_task
        await beat_task
        assert released, "handler blocked the release coroutine"
        assert len(ticks) >= 2, "event loop did not progress"
        assert panel_handler._sessions.get(CHAT, BUYER) is not None
    finally:
        panel_handler._sessions = panel.SessionStore()
        store.close()
        writer.close()


@pytest.mark.asyncio
async def test_panel_read_does_not_wait_for_blocked_write_lock(tmp_path):
    """F2: a routing/peek read stays responsive while a write waits."""
    from services.shop_panel_store import SQLitePanelDraftStore

    path = str(tmp_path / "read-during-write.db")
    store = SQLitePanelDraftStore(path)
    store.create(chat_id=CHAT, user_id=BUYER,
                 product_key=ProductKey.MODERATION, duration_seconds=120,
                 stage="awaiting_description")
    writer = sqlite3.connect(path)
    writer.execute("BEGIN IMMEDIATE")
    blocked = asyncio.create_task(asyncio.to_thread(
        store.create, chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.MODERATION, duration_seconds=3600,
        stage="awaiting_description"))
    await asyncio.sleep(0.05)       # the worker is now blocked in BEGIN
    try:
        started = time.monotonic()
        current = store.get(CHAT, BUYER)
        elapsed = time.monotonic() - started
        assert current is not None
        assert elapsed < 0.5, "peek waited for the blocked write lock"
    finally:
        writer.rollback()
        await blocked
        writer.close()
        store.close()


@pytest.mark.asyncio
async def test_sustained_lock_is_typed_and_next_attempt_succeeds(tmp_path):
    """F2: long contention is a typed failure, not an event-loop freeze."""
    from services.shop_panel_store import SQLitePanelDraftStore

    path = str(tmp_path / "sustained.db")
    store = SQLitePanelDraftStore(path)
    # Keep the test fast while preserving the real acquisition semantics.
    store._conn.execute("PRAGMA busy_timeout=150")
    writer = sqlite3.connect(path)
    writer.execute("BEGIN IMMEDIATE")
    ticks: list[int] = []

    async def heartbeat():
        for _ in range(40):
            ticks.append(1)
            await asyncio.sleep(0.01)

    beat_task = asyncio.create_task(heartbeat())
    await asyncio.sleep(0)
    with pytest.raises(sqlite3.OperationalError, match="locked"):
        await asyncio.to_thread(
            store.create, chat_id=CHAT, user_id=BUYER,
            product_key=ProductKey.MODERATION, duration_seconds=3600,
            stage="awaiting_description")
    assert len(ticks) >= 5, "event loop did not progress during the wait"
    writer.rollback()
    writer.close()
    session = await asyncio.to_thread(
        store.create, chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.MODERATION, duration_seconds=3600,
        stage="awaiting_description")
    await beat_task
    try:
        assert session is not None
    finally:
        store.close()



@pytest.mark.asyncio
async def test_explicit_edit_changes_action_and_keeps_verified_target():
    """F1b: an explicit correction edits the open order, not a new one.

    The model marks the turn ``edit``; the handler keeps the same panel and
    durable intake, changes the action to kick and retains the verified
    addressee.  It must not lose the target or ask whom again.
    """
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

    correction = FakeMessage(
        "Исправь это поручение: лучше просто исключи его", bot=stack.bot,
        message_id=827)
    assert await panel_handler.execute_service_request(
        _plan("kick", correction.text, relation="edit",
              username="", label=""), correction) is True
    same = panel_handler._sessions.get(CHAT, BUYER)
    assert same is not None and same.token == first.token
    assert same.stage == "intake_preview"
    stored = stack.intake_store.session(same.intake_session_id)
    assert stored.intent["capability"] == "kick"
    assert stored.intent["params"]["target_user_id"] == 5005
    assert stored.intent["params"]["target_username"] == "light34"
    preview = stack.bot.edited[-1]["text"]
    assert "Кого именно" not in preview
    assert "исключить из чата" in preview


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
        assert first is not None and first.stage == panel_handler.PANEL_TIER_WAIT_STAGE
        token = first.token

        def locked(*_args, **_kwargs):
            raise sqlite3.OperationalError("database is locked")

        monkeypatch.setattr(store, "save", locked)
        answer = FakeMessage("на час", bot=stack.bot, message_id=831)
        assert await panel_handler.execute_service_request(
            _plan("mute", "на час", 3600, relation="continue"), answer) is True
        sent = answer.answers[-1][0]
        assert "занято" in sent.lower()
        assert "не исполнено" in sent.lower() and "не списано" in sent.lower()
        still = store.get(CHAT, BUYER)
        assert still is not None and still.token == token
        assert still.stage in (panel_handler.PANEL_TIER_WAIT_STAGE,
                               panel_handler.PANEL_TIER_RESOLVING_STAGE)
    finally:
        panel_handler._sessions = panel.SessionStore()
        store.close()


@pytest.mark.asyncio
async def test_locked_draft_create_reports_concrete_retry(monkeypatch):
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
    # The request is durable in the intake store and can be reattached without
    # re-entering the goal after the panel store is available again.
    recovered = stack.intake.latest_open_session(
        user_id=BUYER, chat_id=CHAT, product_key="moderation")
    assert recovered is not None
    monkeypatch.undo()
    stack.intake._llm.payload = _payload("mute", 3600)
    retry = FakeMessage("мут LightNight34 на 1 час", bot=stack.bot,
                        message_id=833,
                        reply_to_message=_target_message())
    assert await panel_handler.execute_service_request(
        _plan("mute", "мут LightNight34 на 1 час", 3600,
              relation="continue"), retry) is True
    restored = panel_handler._sessions.get(CHAT, BUYER)
    assert restored is not None
    assert restored.intake_session_id == recovered.session_id


@pytest.mark.asyncio
async def test_bot_mention_with_reply_target_uses_named_participant():
    """A bot mention is the addressee; the replied participant is the target."""
    stack = _make_tiered_stack()
    stack.bot.username = "PERMsoc_bot"
    make_intake(stack, payload=[_payload("mute", 3600)])
    reply = _target_message()
    message = FakeMessage("@PERMsoc_bot, замуть LightNight34 на час",
                          bot=stack.bot, message_id=847,
                          reply_to_message=reply)
    assert await panel_handler.execute_service_request(
        _plan("mute", message.text, 3600, username="PERMsoc_bot",
              label="PERMsoc_bot", relation="new"), message) is True
    assert stack.bot.sent, "no moderation answer rendered"
    sent = stack.bot.sent[-1]["text"]
    assert "У5005" in sent
    assert "@light34" not in sent
    assert "Не нашёл участника @PERMsoc_bot" not in sent


@pytest.mark.asyncio
async def test_bot_mention_without_other_target_refuses_own_bot():
    """An explicit bot target is refused; a bare bot question reply is not."""
    stack = _make_tiered_stack()
    stack.bot.username = "PERMsoc_bot"
    make_intake(stack, payload=[json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_username": "PERMsoc_bot", "needs_clarification": False})])
    message = FakeMessage("@PERMsoc_bot, замуть кого-нибудь на час",
                          bot=stack.bot, message_id=848)
    assert await panel_handler.execute_service_request(
        _plan("mute", message.text, 3600, username="PERMsoc_bot",
              label="PERMsoc_bot", relation="new"), message) is True
    sent = (message.answers[-1][0] if message.answers else
            (stack.bot.sent[-1]["text"] if stack.bot.sent else ""))
    assert "боту" in sent.lower()
    assert "Кого именно" not in sent
    assert "Не нашёл участника @PERMsoc_bot" not in sent


@pytest.mark.asyncio
async def test_unknown_username_gets_an_honest_answer_not_silence():
    """An unknown explicit username must end in a visible answer."""
    stack = _make_tiered_stack()
    make_intake(stack, payload=[json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_username": "NoSuchUser_zzz", "needs_clarification": False})])
    message = FakeMessage("@NoSuchUser_zzz", bot=stack.bot, message_id=858)
    assert await panel_handler.execute_service_request(
        _plan("mute", message.text, 3600, username="NoSuchUser_zzz",
              label="NoSuchUser_zzz", relation="new"), message) is True
    sent = (message.answers[-1][0] if message.answers else
            (stack.bot.sent[-1]["text"] if stack.bot.sent else ""))
    assert sent.strip()
    assert "NoSuchUser_zzz" in sent


@pytest.mark.asyncio
async def test_vote_store_write_does_not_block_event_loop(tmp_path):
    """The moderation checkout store write runs off the event loop."""
    from services.shop_votes import (
        SESSION_COLLECTING,
        CheckoutSession,
        ShopVoteStore,
    )

    path = str(tmp_path / "votes.db")
    store = ShopVoteStore(path)
    writer = sqlite3.connect(path)
    writer.execute("BEGIN IMMEDIATE")
    released: list[int] = []
    ticks: list[int] = []

    async def release():
        await asyncio.sleep(0.02)
        writer.rollback()
        released.append(1)

    async def heartbeat():
        for _ in range(30):
            ticks.append(1)
            await asyncio.sleep(0.01)

    release_task = asyncio.create_task(release())
    beat_task = asyncio.create_task(heartbeat())
    await asyncio.sleep(0)
    try:
        session = CheckoutSession(
            session_id="vote-store-probe", user_id=BUYER, chat_id=CHAT,
            product_key="moderation", state=SESSION_COLLECTING,
            proposal_text="probe")
        created = await store.run_async("create_session", session)
        await release_task
        await beat_task
        assert created is True
        assert released, "release coroutine did not run"
        assert len(ticks) >= 2, "event loop did not progress"
    finally:
        store.close()
        writer.close()


@pytest.mark.asyncio
async def test_session_read_survives_blocked_write_and_heartbeat(tmp_path):
    """D3: a routing read must not wait for a blocked off-loop write.

    Real two-connection contention: a raw connection holds ``BEGIN IMMEDIATE``
    and the store's own write waits in ``run_async`` (worker thread).  A
    synchronous ``session()`` on the event loop must keep returning while the
    write is blocked, so the release coroutine can run and the write succeeds.
    """
    from services.shop_votes import (
        SESSION_COLLECTING,
        SESSION_PREVIEW,
        CheckoutSession,
        ShopVoteStore,
    )

    path = str(tmp_path / "vote-read-contention.db")
    store = ShopVoteStore(path)
    seed = CheckoutSession(
        session_id="seed", user_id=BUYER, chat_id=CHAT,
        product_key="moderation", state=SESSION_COLLECTING,
        proposal_text="seed")
    assert store.create_session(seed) is True

    writer = sqlite3.connect(path)
    writer.execute("BEGIN IMMEDIATE")
    release_ran: list[int] = []
    ticks: list[float] = []
    result: dict = {}

    async def release():
        await asyncio.sleep(0.05)
        writer.rollback()
        release_ran.append(1)

    async def heartbeat():
        last = time.monotonic()
        while True:
            now = time.monotonic()
            ticks.append(now - last)
            last = now
            await asyncio.sleep(0.01)

    async def blocked_write():
        session = CheckoutSession(
            session_id="contended", user_id=BUYER, chat_id=CHAT,
            product_key="moderation", state=SESSION_COLLECTING,
            proposal_text="contended")
        try:
            result["created"] = await store.run_async(
                "create_session", session)
        except Exception as exc:      # noqa: BLE001 — base regression probe
            result["error"] = repr(exc)

    release_task = asyncio.create_task(release())
    beat_task = asyncio.create_task(heartbeat())
    write_task = asyncio.create_task(blocked_write())
    await asyncio.sleep(0.02)          # the worker is now blocked in BEGIN
    try:
        started = time.monotonic()
        seen = store.session("seed")
        read_elapsed = time.monotonic() - started
        assert seen is not None and seen.session_id == "seed"
        assert read_elapsed < 0.25, (
            f"session() waited {read_elapsed * 1000:.0f} ms for the write lock")
        await asyncio.gather(release_task, write_task)
        assert release_ran, "release coroutine did not run"
        assert "error" not in result, result.get("error")
        assert result.get("created") is True
        # A committed write is immediately visible; no stale WAL snapshot.
        created = store.session("contended")
        assert created is not None and created.session_id == "contended"
        # CAS/window decisions use the committed revision, never an older one.
        assert await store.run_async(
            "update_session", "contended", state=SESSION_PREVIEW,
            expected_revision=1, revision=2) is True
        fresh = store.session("contended")
        assert fresh is not None and fresh.revision == 2
        assert fresh.state == SESSION_PREVIEW
    finally:
        beat_task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await beat_task
        for task in (release_task, write_task):
            if not task.done():
                task.cancel()
        writer.close()
        store.close()
    # The loop kept running while the write was blocked (base: ~5 s stall).
    assert ticks, "heartbeat never ran"
    assert max(ticks) < 0.25, (
        f"event loop stalled {max(ticks) * 1000:.0f} ms during the write")
    assert len(ticks) >= 3


def test_is_bot_target_matches_real_bot_identity_only():
    """The bot guard uses the real bot identity, never a hardcoded name."""
    from types import SimpleNamespace

    from services import shop_moderation_intent as mi

    bot = SimpleNamespace(id=4242, username="PERMsoc_bot",
                          first_name="PERM")
    assert mi.is_bot_target(bot=bot, username="PERMsoc_bot")
    assert mi.is_bot_target(bot=bot, username="@permsoc_bot")
    assert mi.is_bot_target(bot=bot, user_id=4242)
    assert mi.is_bot_target(bot=bot, name="@PERMsoc_bot")
    assert mi.is_bot_target(bot=bot, name="perm")
    assert not mi.is_bot_target(bot=bot, username="light34")
    assert not mi.is_bot_target(bot=bot, name="LightNight34")
    assert not mi.is_bot_target(bot=bot, username="", name="")


@pytest.mark.asyncio
async def test_materialize_keeps_own_bot_identity_as_refused_target():
    """Explicit own-bot identity is preserved and marked as a real target.

    The server (not "participant not found") refuses it later; the
    authoritative Telegram id is used, never a model-supplied number.
    """
    from types import SimpleNamespace

    from services import shop_moderation_intent as mi

    bot = SimpleNamespace(id=4242, username="PERMsoc_bot",
                          first_name="PERM")
    parsed = mi.parse_llm_intent(json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_username": "PERMsoc_bot", "target_mention": "PERMsoc_bot",
        "target_ref": "reply", "needs_clarification": False}))
    materialized = await mi._materialize_target(parsed, roster=None, bot=bot)
    assert materialized.target_resolution == "own_bot"
    assert materialized.target_user_id == 4242
    assert materialized.target_username == "permsoc_bot"
    assert materialized.target_mention == "PERMsoc_bot"
    # The formal roster handle is not an alternative human target.
    assert materialized.target_ref == ""
    target, reason = mi.resolve_target(
        materialized, reply=None, buyer_user_id=1, bot=bot)
    assert target.user_id is None and reason == "target_own_bot"
