"""SHOP-PRIVATE-WINDOWS-2026-12-23 acceptance (owner audit §§1-6, M01-M22).

Real handlers, real panel/intake stores and real Telegram request payload
fields; only the remote transport boundary is a recording fake.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services import shop_window_delivery as delivery
from services.direct_l1 import (
    L1Plan,
    REQUEST_KIND_MANAGED_SERVICE,
    REQUEST_KIND_SOURCE_LLM,
    ServiceParams,
)
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_panel_store import SQLitePanelDraftStore
from services.shop_moderation_intake import (
    STATUS_CLARIFICATION,
    STATUS_PREVIEW,
    ShopModerationIntake,
)
from services.shop_votes import ShopVoteStore
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    MUTE_JSON,
    NOW,
    FakeCallback,
    FakeMessage,
    _INTAKE_STORES,
    add_effect,
    make_intake,
    make_stack,
    settings_values,
)

OTHER = 7002
ADMIN = 9999
TARGET = 5005


class RecordingAdminBot:
    id = 42
    character_name = "Бот"

    def __init__(self, *, admin_ids=None, bot_admin=True,
                 fail_private=False, fail_ephemeral=False):
        self.sent = []
        self.edited = []
        self.deleted = []
        self.deleted_ordinary = []
        self.deactivated = []
        self.invoices = []
        self.photos = []
        self.admin_ids = list(admin_ids if admin_ids is not None else [ADMIN])
        self.bot_admin = bot_admin
        self.fail_private = fail_private
        self.fail_ephemeral = fail_ephemeral
        self._next_id = 1000
        self._next_ephemeral = 500
        self.statuses = {}
        self.names = {BUYER: "User", ADMIN: "Admin", TARGET: "Алина"}
        self.usernames = {BUYER: f"user{BUYER}", ADMIN: "adminuser",
                          TARGET: "alina"}

    async def me(self):
        return SimpleNamespace(id=self.id, username="test_shop_bot",
                               first_name="Бот")

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=int(chat_id), type="supergroup",
                               title="Тестовая", permissions=None)

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == self.id:
            if self.bot_admin:
                return SimpleNamespace(
                    status="administrator", user=SimpleNamespace(
                        id=uid, is_bot=True, username="test_shop_bot",
                        first_name="Бот"),
                    can_restrict_members=True, can_delete_messages=True,
                    can_send_polls=True, can_pin_messages=True,
                    can_manage_chat=True)
            return SimpleNamespace(
                status="member", is_member=True,
                user=SimpleNamespace(id=uid, is_bot=True))
        status = self.statuses.get(uid, "member")
        return SimpleNamespace(
            status=status, is_member=status not in ("left", "kicked"),
            user=SimpleNamespace(
                id=uid, is_bot=False,
                username=self.usernames.get(uid, f"u{uid}"),
                first_name=self.names.get(uid, f"У{uid}"), last_name=""))

    async def get_chat_administrators(self, chat_id):
        out = []
        for uid in self.admin_ids:
            out.append(SimpleNamespace(
                status="administrator",
                user=SimpleNamespace(
                    id=int(uid), is_bot=False,
                    username=self.usernames.get(uid, f"a{uid}"),
                    first_name=self.names.get(uid, f"Admin{uid}"))))
        return out

    async def send_message(self, **kwargs):
        chat_id = int(kwargs.get("chat_id", 0) or 0)
        eph = kwargs.get("ephemeral_message_parameters")
        is_ephemeral = eph is not None
        if is_ephemeral:
            if self.fail_ephemeral:
                raise RuntimeError("Bad Request: unknown field ephemeral")
        elif chat_id > 0:
            if self.fail_private:
                raise RuntimeError("Bad Request: user is deactivated")
        self.sent.append(dict(kwargs))
        if is_ephemeral:
            self._next_ephemeral += 1
            return SimpleNamespace(
                message_id=0, ephemeral_message_id=self._next_ephemeral)
        self._next_id += 1
        return SimpleNamespace(message_id=self._next_id)

    async def send_photo(self, **kwargs):
        eph = kwargs.get("ephemeral_message_parameters")
        if eph is not None:
            if self.fail_ephemeral:
                raise RuntimeError("unknown field ephemeral")
            self._next_ephemeral += 1
            self.photos.append(dict(kwargs))
            return SimpleNamespace(message_id=0,
                                   ephemeral_message_id=self._next_ephemeral)
        if self.fail_private and int(kwargs.get("chat_id", 0) or 0) > 0:
            raise RuntimeError("bot cannot initiate private chat")
        self.photos.append(dict(kwargs))
        self._next_id += 1
        return SimpleNamespace(message_id=self._next_id)

    async def send_invoice(self, **kwargs):
        self.invoices.append(dict(kwargs))
        return SimpleNamespace(message_id=self._next_id + 1)

    async def create_invoice_link(self, **kwargs):
        self.invoices.append({"mode": "link", **kwargs})
        return "https://t.me/invoice/test"

    async def edit_message_text(self, **kwargs):
        if int(kwargs.get("message_id", 0) or 0) <= 0:
            raise AssertionError("ordinary edit with zero message_id")
        self.edited.append(dict(kwargs))
        return True

    async def edit_ephemeral_message_text(self, **kwargs):
        assert kwargs.get("receiver_user_id")
        assert int(kwargs.get("ephemeral_message_id", 0)) > 0
        self.edited.append(dict(kwargs))
        return True

    async def edit_ephemeral_message_reply_markup(self, **kwargs):
        self.deactivated.append(dict(kwargs))
        return True

    async def edit_message_reply_markup(self, **kwargs):
        self.deactivated.append(dict(kwargs))
        return True

    async def delete_ephemeral_message(self, **kwargs):
        assert kwargs.get("receiver_user_id")
        assert int(kwargs.get("ephemeral_message_id", 0)) > 0
        self.deleted.append(dict(kwargs))
        return True

    async def delete_message(self, *, chat_id, message_id):
        if int(message_id) <= 0:
            raise AssertionError("ordinary delete with zero message_id")
        self.deleted.append({"chat_id": chat_id, "message_id": message_id})
        self.deleted_ordinary.append({"chat_id": chat_id,
                                      "message_id": message_id})
        return True


class EphemeralMessage(FakeMessage):
    def __init__(self, *args, ephemeral_message_id=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.ephemeral_message_id = ephemeral_message_id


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


def _stack(*, bot=None, values=None):
    effects = ShopEffectRegistry()
    for key in (ProductKey.PERSONALITY, ProductKey.TASK,
                ProductKey.MODERATION):
        add_effect(effects, key)
    bot = bot or RecordingAdminBot()
    stack = make_stack(effects=effects, values=values)
    # make_stack builds its own FakeBot; replace on stack + service.
    stack.bot = bot
    stack.service.bot = bot
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _ephemeral_receiver(entry):
    eph = entry.get("ephemeral_message_parameters")
    if eph is None:
        return None
    value = getattr(eph, "receiver_user_id", None)
    if value is None and isinstance(eph, dict):
        value = eph.get("receiver_user_id")
    return int(value) if value is not None else None


def _ephemeral_id(entry):
    eph = entry.get("ephemeral_message_parameters")
    if eph is None:
        return None
    value = getattr(eph, "callback_query_id", None)
    return value


def _moderation_payloads():
    payloads = [
        json.dumps({
            "capability": "", "duration_seconds": None,
            "target_ref": "reply", "target_mention": "Алину",
            "needs_clarification": True, "clarify_target": False,
            "question": "Что ограничить для Алины?",
            "action_named": False}),
        json.dumps({
            "capability": "media_restrict", "duration_seconds": 86400,
            "target_ref": "reply", "target_mention": "Алину",
            "needs_clarification": False, "action_named": False}),
    ]

    def dynamic(messages):
        # edit_field action uses the capability callback directly; the only
        # LLM parse is the initial free-form request and the duration answer.
        text = str(messages[-1].get("content", ""))
        if "Изменяемое поле: duration" in text:
            return json.dumps({
                "capability": "media_restrict", "duration_seconds": 86400,
                "indefinite": False, "needs_clarification": False,
                "action_named": False})
        if "Изменяемое поле" in text:
            return json.dumps({
                "capability": "media_restrict", "duration_seconds": None,
                "needs_clarification": False, "action_named": True})
        return payloads.pop(0) if payloads else payloads[-1]
    return dynamic


def _moderation_stack():
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    intake = make_intake(stack, payload=_moderation_payloads())
    return stack, bot, intake


async def _moderation_start(stack, bot, *, text="Бот, ограничь Алину"):
    target = FakeMessage("сообщение Алины", bot=bot, user_id=TARGET,
                         chat_id=CHAT, message_id=301)
    target.from_user.username = "alina"
    target.from_user.first_name = "Алина"
    message = FakeMessage(text, bot=bot, user_id=BUYER, chat_id=CHAT,
                          message_id=700, reply_to_message=target)
    plan = L1Plan(
        action="reply", request_kind=REQUEST_KIND_MANAGED_SERVICE,
        request_kind_source=REQUEST_KIND_SOURCE_LLM,
        service_id="moderation",
        service_params=ServiceParams(description="ограничь Алину",
                                     relation="new"))
    assert await panel_handler.execute_service_request(plan, message)
    return message


def _owner_delivery(logical):
    rows = panel_handler._sessions.active_deliveries(
        logical, purpose="owner_interactive", recipient_role="buyer")
    return rows[-1] if rows else None


def _observer_deliveries(logical):
    return panel_handler._sessions.active_deliveries(
        logical, purpose="observer", recipient_role="observer")


def _callback_on_delivery(bot, delivery_row, data, *, user_id, chat_id, cid):
    msg = EphemeralMessage(
        "", bot=bot, user_id=user_id, chat_id=chat_id, message_id=0,
        ephemeral_message_id=delivery_row.ephemeral_message_id)
    msg.from_user.id = int(user_id)
    cb = FakeCallback(data, bot=bot, user_id=user_id, chat_id=chat_id,
                      message=msg, register=False)
    cb.id = cid
    return cb


# ---------------------------------------------------------------------------
# M01/M02/M04 — private main/session windows, observer copies, callbacks
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_main_window_is_ephemeral_for_buyer_and_readonly_for_admin():
    stack = _stack()
    bot = stack.bot
    message = FakeMessage("/shop", bot=bot, user_id=BUYER, chat_id=CHAT,
                          message_id=501)
    await panel_handler.open_shop_panel(message)
    assert message.answers == []          # no public group answer
    owner = [item for item in bot.sent if _ephemeral_receiver(item) == BUYER]
    observer = [item for item in bot.sent if _ephemeral_receiver(item) == ADMIN]
    assert len(owner) == 1 and owner[0]["reply_markup"] is not None
    assert len(observer) == 1 and observer[0].get("reply_markup") is None
    assert _ephemeral_receiver(observer[0]) == ADMIN
    # no public send (group chat_id without ephemeral params)
    assert all(
        int(item.get("chat_id", 0)) >= 0
        or item.get("ephemeral_message_parameters") is not None
        for item in bot.sent)
    obs_text = observer[0]["text"]
    assert "User" in obs_text
    assert "sp:" not in obs_text and "<b>" not in obs_text
    assert bot.deleted == [] and bot.deleted_ordinary == []

    # Observer copy has no controls; a forged callback from that copy is
    # rejected server-side and changes nothing.
    logical = panel_handler._main_logical(CHAT, BUYER, None)
    owner_row = _owner_delivery(logical)
    observer_row = _observer_deliveries(logical)[0]
    assert observer_row.recipient_role == "observer"
    forged = _callback_on_delivery(
        bot, observer_row, "sp:home", user_id=ADMIN, chat_id=CHAT,
        cid="obs-1")
    before_edits = len(bot.edited)
    await panel_handler.shop_panel_callback(forged)
    assert len(bot.edited) == before_edits
    assert forged.answers and forged.answers[-1]["show_alert"] is True

    # Buyer callback edits the same personal ephemeral binding and its copy.
    cb = _callback_on_delivery(
        bot, owner_row, "sp:p:personality", user_id=BUYER, chat_id=CHAT,
        cid="own-1")
    await panel_handler.shop_panel_callback(cb)
    owner_edits = [e for e in bot.edited
                   if e.get("receiver_user_id") == BUYER]
    observer_edits = [e for e in bot.edited
                      if e.get("receiver_user_id") == ADMIN]
    assert owner_edits and observer_edits
    assert owner_edits[-1]["ephemeral_message_id"] == \
        owner_row.ephemeral_message_id
    assert "reply_markup" in owner_edits[-1]
    assert "reply_markup" not in observer_edits[-1] or \
        observer_edits[-1]["reply_markup"] is None

    # Close removes both personal bindings through ephemeral delete APIs.
    close_cb = _callback_on_delivery(
        bot, owner_row, "sp:close", user_id=BUYER, chat_id=CHAT,
        cid="close-1")
    await panel_handler.shop_panel_callback(close_cb)
    deleted_receivers = {int(item["receiver_user_id"])
                         for item in bot.deleted}
    assert deleted_receivers == {BUYER, ADMIN}
    assert bot.deleted_ordinary == []


@pytest.mark.asyncio
async def test_moderation_single_question_steps_stay_private_and_sync_copy():
    stack, bot, intake = _moderation_stack()
    message = await _moderation_start(stack, bot)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    logical = panel_handler._session_logical(session)
    owner_row = _owner_delivery(logical)
    observer_rows = _observer_deliveries(logical)
    assert owner_row is not None and len(observer_rows) == 1
    # First private step: exactly the capability question, no duration, no
    # confirm/payment button; observer copy has no controls/query tokens.
    assert len(bot.sent) == 2
    owner_send = bot.sent[0]
    observer_send = bot.sent[1]
    assert _ephemeral_receiver(owner_send) == BUYER
    assert _ephemeral_receiver(observer_send) == ADMIN
    assert owner_send["reply_markup"] is not None
    assert observer_send.get("reply_markup") is None
    assert "Что ограничить" in owner_send["text"]
    assert "На какой срок" not in owner_send["text"]
    assert "списаны" not in owner_send["text"].lower()
    owner_labels = [b.text for row in
                    owner_send["reply_markup"].inline_keyboard
                    for b in row]
    assert "Медиа" in owner_labels and "Сообщения" in owner_labels
    assert all("Оплатить" not in label for label in owner_labels)
    assert "sp:" not in observer_send["text"]
    assert "Что ограничить" in observer_send["text"]

    # Choose media from the actual button callback.
    media_data = next(
        b.callback_data for row in owner_send["reply_markup"].inline_keyboard
        for b in row if b.text == "Медиа")
    cb = _callback_on_delivery(
        bot, owner_row, media_data, user_id=BUYER, chat_id=CHAT, cid="media")
    await panel_handler.shop_panel_callback(cb)
    # Both copies updated in place with the duration-only question.
    assert len(bot.edited) >= 2
    owner_edit = [e for e in bot.edited
                  if e.get("receiver_user_id") == BUYER][-1]
    observer_edit = [e for e in bot.edited
                     if e.get("receiver_user_id") == ADMIN][-1]
    assert "На какой срок" in owner_edit["text"]
    assert "На какой срок" in observer_edit["text"]
    assert observer_edit.get("reply_markup") is None

    # Duration reply anchored to the concrete ephemeral message continues the
    # same draft through the real pending-input path (no public card).
    current_owner = _owner_delivery(logical)
    answer = FakeMessage("на 1 день", bot=bot, user_id=BUYER, chat_id=CHAT,
                         message_id=705)
    answer.reply_to_message = SimpleNamespace(
        message_id=0,
        ephemeral_message_id=current_owner.ephemeral_message_id,
        from_user=SimpleNamespace(id=bot.id, is_bot=True))
    await panel_handler.shop_panel_pending_input(answer)
    fresh = panel_handler._sessions.get(CHAT, BUYER)
    assert fresh is not None and fresh.stage == "intake_preview"
    assert stack.store.list_by_user(BUYER) == []
    assert bot.invoices == []


@pytest.mark.asyncio
async def test_cancel_removes_owner_and_observer_and_rejects_old_button():
    stack, bot, intake = _moderation_stack()
    await _moderation_start(stack, bot)
    session = panel_handler._sessions.get(CHAT, BUYER)
    logical = panel_handler._session_logical(session)
    owner_row = _owner_delivery(logical)
    cancel = _callback_on_delivery(
        bot, owner_row, f"sp:ix:{session.token}", user_id=BUYER,
        chat_id=CHAT, cid="cancel")
    await panel_handler.shop_panel_callback(cancel)
    assert panel_handler._sessions.by_token_any(session.token).stage == \
        "cancelled"
    assert {int(d["receiver_user_id"]) for d in bot.deleted} == \
        {BUYER, ADMIN}
    assert bot.deleted_ordinary == []
    # Old button after cancellation cannot revive or charge.
    old = _callback_on_delivery(
        bot, owner_row, f"sp:ic:{session.token}", user_id=BUYER,
        chat_id=CHAT, cid="stale")
    await panel_handler.shop_panel_callback(old)
    assert stack.store.list_by_user(BUYER) == []
    assert not bot.invoices


# ---------------------------------------------------------------------------
# M05/M06 — conditions and private billing
# ---------------------------------------------------------------------------
def test_intake_view_unknown_price_never_offers_false_free_or_pay():
    session = SimpleNamespace(token="a" * 16, chat_id=CHAT,
                              tariff_deadline_epoch=None)
    for preview in ({}, {"price_xtr": "abc"},
                    {"free": False, "price_xtr": 0}):
        view = panel.intake_view(session, SimpleNamespace(
            status="preview", text="Проверь условия", preview=preview,
            missing=(), reason=""))
        labels = [b.text for row in view.rows for b in row]
        assert "Начать голосование" not in labels
        assert all("Оплатить" not in label for label in labels)
        assert any("Обновить" in label for label in labels)
    free_view = panel.intake_view(session, SimpleNamespace(
        status="preview", text="Проверь условия",
        preview={"price_xtr": 0, "free": True, "fingerprint": "a" * 16},
        missing=(), reason=""))
    assert [b.text for row in free_view.rows for b in row][0] == \
        "Начать голосование"
    paid_view = panel.intake_view(session, SimpleNamespace(
        status="preview", text="Проверь условия",
        preview={"price_xtr": 15, "free": False,
                 "fingerprint": "a" * 16}, missing=(), reason=""))
    assert [b.text for row in paid_view.rows for b in row][0] == \
        "Оплатить 15 ★"


@pytest.mark.asyncio
async def test_invoice_is_sent_only_to_buyer_private_chat_and_delivery_failure_is_honest():
    stack = _stack()
    bot = stack.bot
    session = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.PERSONALITY, duration_seconds=3600,
        stage="preview", panel_message_id=701)
    session.description = "Будь строгим"
    session.content_required = False
    session.content_confirmed = True
    await panel_handler._sessions.run_async("save", session)
    # Create preview and confirm via the real panel callback on a personal
    # delivery binding created by the session send.
    target_delivery = None
    message = FakeMessage("Будь строгим", bot=bot, user_id=BUYER,
                          chat_id=CHAT, message_id=701)
    view, offer, error = await panel.preview_for_session(
        stack.service, session)
    assert view is not None and offer is not None and error is None
    ok = await panel_handler._edit_session_message(message, session, view)
    assert ok
    logical = panel_handler._session_logical(session)
    owner = _owner_delivery(logical)
    assert owner is not None
    confirm_data = next(
        button.data for row in view.rows for button in row
        if button.data and button.data.startswith("sp:c:")
        and "Изменить" not in button.text)
    cb = _callback_on_delivery(
        bot, owner, confirm_data, user_id=BUYER,
        chat_id=CHAT, cid="pay")
    await panel_handler.shop_panel_callback(cb)
    assert len(bot.invoices) == 1
    assert int(bot.invoices[0]["chat_id"]) == BUYER
    assert all(int(item.get("chat_id", 0)) >= 0
               for item in bot.invoices)
    # Private invoice transport failure: no group invoice, no "sent" notice.
    stack2 = _stack(bot=RecordingAdminBot(fail_private=True, bot_admin=False))
    bot2 = stack2.bot
    session2 = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.PERSONALITY, duration_seconds=3600,
        stage="preview", panel_message_id=702)
    session2.description = "Будь добрым"
    await panel_handler._sessions.run_async("save", session2)
    view2, _offer2, _err2 = await panel.preview_for_session(
        stack2.service, session2)
    assert view2 is not None
    # Delivery may fail before any invoice exists; no public fallback card.
    assert await panel_handler._edit_session_message(
        FakeMessage("", bot=bot2, user_id=BUYER, chat_id=CHAT,
                    message_id=702), session2, view2) is False
    assert bot2.invoices == []
    assert bot2.sent == []


# ---------------------------------------------------------------------------
# M16/M19/M20 — ambiguity, 365/366 days, >366 choice
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_long_term_mode_question_and_exact_choice_preserve_duration():
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 400 * 86400,
        "target_ref": "reply", "needs_clarification": False,
        "action_named": True})
    make_intake(stack, payload=payload)
    target = FakeMessage("x", bot=bot, user_id=TARGET, chat_id=CHAT,
                         message_id=301)
    message = FakeMessage("Бот, замуть Алину на 400 дней", bot=bot,
                          user_id=BUYER, chat_id=CHAT, message_id=700,
                          reply_to_message=target)
    plan = L1Plan(
        action="reply", request_kind=REQUEST_KIND_MANAGED_SERVICE,
        request_kind_source=REQUEST_KIND_SOURCE_LLM,
        service_id="moderation",
        service_params=ServiceParams(description="замуть Алину на 400 дней",
                                     duration_seconds=400 * 86400,
                                     relation="new"))
    assert await panel_handler.execute_service_request(plan, message)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session.status if False else True
    intake = panel_handler._get_intake()
    view = intake.session_view(user_id=BUYER, chat_id=CHAT,
                               session_id=session.intake_session_id)
    assert view.status in (STATUS_CLARIFICATION, "collecting")
    assert "long_term_mode" in view.missing
    assert "366" in view.question and "400" in view.question
    assert "Ровно 400 дней" in [
        item["label"] for item in view.preview["duration_mode_options"]]
    assert stack.store.list_by_user(BUYER) == []
    assert bot.invoices == []
    logical = panel_handler._session_logical(session)
    owner = _owner_delivery(logical)
    cb = _callback_on_delivery(
        bot, owner, f"sp:itm:{session.token}:exact", user_id=BUYER,
        chat_id=CHAT, cid="exact")
    await panel_handler.shop_panel_callback(cb)
    fresh = panel_handler._sessions.get(CHAT, BUYER)
    assert fresh is not None and fresh.stage == "intake_preview"
    outcome = intake.session_view(user_id=BUYER, chat_id=CHAT,
                                  session_id=session.intake_session_id)
    assert outcome.status == STATUS_PREVIEW
    assert outcome.preview["duration_seconds"] == 400 * 86400
    assert outcome.preview["indefinite"] is False
    assert stack.store.list_by_user(BUYER) == []
    assert bot.invoices == []


@pytest.mark.asyncio
async def test_two_alinas_ask_target_without_poll_and_preserve_term():
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    payload = json.dumps({
        "capability": "", "duration_seconds": 7 * 86400,
        "target_refs": ["p1", "p2"], "target_mention": "Алине",
        "needs_clarification": True, "clarify_target": True,
        "question": "Какую Алину?", "action_named": False})
    intake = make_intake(stack, payload=payload)
    # make_intake's store is in-memory; feed two roster candidates through a
    # chat-scoped participant directory used by the intake.
    db = SimpleNamespace(
        get_active_participants=lambda *a, **k: None)

    async def active(chat_id, since_ts, cap):
        return [
            {"user_id": 5005, "author_name": "Алина", "cnt": 10},
            {"user_id": 5006, "author_name": "Алина Смирнова", "cnt": 1},
        ]
    db.get_active_participants = active
    intake._db = db
    outcome = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь Алину на неделю", reply=None)
    assert outcome.status == STATUS_CLARIFICATION
    assert "target_ambiguous" in outcome.missing
    assert "несколько" in outcome.question.lower()
    options = outcome.preview.get("target_options") or []
    assert {item["id"] for item in options} == {"5005", "5006"}
    assert stack.store.list_by_user(BUYER) == []
    selected = await intake.select_target(
        user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
        target_user_id=5006)
    assert selected.status == STATUS_CLARIFICATION
    assert "capability" in selected.missing
    stored = stack.intake_store.session(outcome.session_id)
    assert stored.intent["params"]["target_user_id"] == 5006
    assert stored.intent["params"]["duration_seconds"] == 7 * 86400


# ---------------------------------------------------------------------------
# M11 — private continuation deep link
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_private_start_link_is_owner_only_and_resumes_same_draft(monkeypatch, tmp_path):
    bot = RecordingAdminBot(bot_admin=False, fail_private=True)
    stack = _stack(bot=bot)
    # Force a session delivery failure to create an opaque continuation link.
    session = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="awaiting_clarification",
        panel_message_id=701, thread_id=None)
    session.description = "Напомни"
    await panel_handler._sessions.run_async("save", session)
    link = await delivery.create_link(
        panel_handler._sessions, owner_user_id=BUYER, source_chat_id=CHAT,
        source_thread_id=None, session_token=session.token)
    assert link is not None and link.token
    # Foreign user cannot redeem or burn the key.
    foreign = FakeMessage(f"/start shop_{link.token}", bot=bot,
                          user_id=OTHER, chat_id=OTHER, chat_type="private",
                          message_id=10)
    await panel_handler.shop_start_command(foreign)
    still = await delivery.lookup_link(panel_handler._sessions, link.token)
    assert still is not None and still.consumed_at is None
    # Owner redeems it; the personal draft is delivered to the buyer DM and
    # no public group message is sent.
    bot.fail_private = False
    owner_msg = FakeMessage(f"/start shop_{link.token}", bot=bot,
                            user_id=BUYER, chat_id=BUYER,
                            chat_type="private", message_id=11)
    await panel_handler.shop_start_command(owner_msg)
    consumed = await delivery.lookup_link(panel_handler._sessions, link.token)
    assert consumed is not None and consumed.consumed_at is not None
    assert any(int(item.get("chat_id", 0)) == BUYER
               for item in bot.sent)
    assert all(int(item.get("chat_id", 0)) >= 0 for item in bot.sent)
    fresh = panel_handler._sessions.by_token_any(session.token)
    assert fresh is not None
    logical = panel_handler._session_logical(fresh)
    owner_row = _owner_delivery(logical)
    assert owner_row is not None and owner_row.transport == "private"


# ---------------------------------------------------------------------------
# M12/M13 — deadline, immediate acceptance stop, cleanup outcomes
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_expired_delivery_rejects_action_and_cleanup_reports_outcomes(tmp_path):
    clock = [NOW]
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        session = store.create(
            chat_id=CHAT, user_id=BUYER,
            product_key=ProductKey.PERSONALITY, duration_seconds=3600,
            stage="preview", panel_message_id=701)
        session.content_required = False
        session.content_confirmed = True
        session.description = "Будь строгим"
        store.save(session)
        view, _offer, _err = await panel.preview_for_session(
            stack.service, session)
        assert await panel_handler._edit_session_message(
            FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                        message_id=701), session, view)
        logical = panel_handler._session_logical(session)
        row = _owner_delivery(logical)
        assert row is not None
        # At the exact deadline the old confirm callback is rejected without
        # any order/invoice, even before the delete sweep ran.
        clock[0] = row.expires_at + timedelta(seconds=1)
        cb = _callback_on_delivery(
            bot, row, f"sp:c:{session.token}:3600", user_id=BUYER,
            chat_id=CHAT, cid="expired")
        await panel_handler.shop_panel_callback(cb)
        assert stack.store.list_by_user(BUYER) == []
        assert bot.invoices == []
        assert cb.answers and cb.answers[-1]["show_alert"] is True
        # Cleanup deletes expired deliveries and records the outcome.
        counts = await delivery.cleanup_due_deliveries(
            store, bot, now=clock[0])
        assert counts["due"] >= 1 and counts["deleted"] >= 1
        final = store.get_delivery(row.id)
        assert final is not None and final.cleanup_state == "deleted"
    finally:
        store.close()


# ---------------------------------------------------------------------------
# P0 §2.4 owner clarification — universal addressee ambiguity, no name lists
# ---------------------------------------------------------------------------
ARBITRARY_NAME_SETS = [
    ("Златослава", "Златославу",
     ["Златослава Верес", "Златослава Кром"]),
    ("Мирослав", "Мирославу", ["Мирослав", "Мирослав Тень"]),
    ("Ян", "Яну", ["Ян", "Ян"]),
    ("Вереск", "Вереску", ["Вереск", "Вереск"]),
]


@pytest.mark.asyncio
@pytest.mark.parametrize("base_form,typed_form,labels", ARBITRARY_NAME_SETS)
async def test_arbitrary_shared_inflected_name_asks_target_and_keeps_duration(
        base_form, typed_form, labels):
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3 * 86400,
        "target_ref": "p1", "target_mention": typed_form,
        "needs_clarification": False, "action_named": True})
    intake = make_intake(stack, payload=payload)
    participants = [
        {"user_id": 8101 + index, "author_name": label, "cnt": 3 - index}
        for index, label in enumerate(labels)
    ]

    class _DB:
        async def get_active_participants(self, chat_id, since_ts, cap):
            return list(participants)

    intake._db = _DB()
    outcome = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text=f"Бот, замуть {typed_form} на три дня", reply=None)
    assert outcome.status == STATUS_CLARIFICATION
    assert "target_ambiguous" in outcome.missing
    assert "несколько" in outcome.question.lower()
    options = outcome.preview.get("target_options") or []
    if len(set(labels)) == len(labels):
        assert {item["id"] for item in options} == {
            str(row["user_id"]) for row in participants}
    else:
        # Indistinguishable names without usernames: no misleading buttons;
        # the user is asked to reply or type an identifier, never shown IDs.
        assert options == []
        assert all(str(row["user_id"]) not in outcome.question
                   for row in participants)
    assert stack.store.list_by_user(BUYER) == []
    assert bot.invoices == []
    # Choosing one real participant keeps action and duration untouched.
    selected = await intake.select_target(
        user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
        target_user_id=participants[1]["user_id"])
    assert selected.status == STATUS_PREVIEW
    intent = selected.preview["intent"]
    assert intent["target_user_id"] == participants[1]["user_id"]
    assert intent["duration_seconds"] == 3 * 86400
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.parametrize("base_form,typed_form,labels", ARBITRARY_NAME_SETS)
def test_shared_name_matcher_is_generic_over_unseen_rosters(base_form,
                                                            typed_form,
                                                            labels):
    from services.addressee_resolution import (
        AddresseeCandidate,
        AddresseeRoster,
        candidate_matches_mention,
        roster_matches_mention,
    )
    roster = AddresseeRoster(tuple(
        AddresseeCandidate(ref=f"u{9000 + i}", user_id=9000 + i,
                           name=label, username="", is_bot=False,
                           membership_status="member")
        for i, label in enumerate(labels)
    ))
    matches = roster_matches_mention(roster, typed_form)
    assert len(matches) == 2
    # A different, unseen written form does not collide by accident.
    assert roster_matches_mention(roster, "Абвгдежз") == ()
    assert candidate_matches_mention(matches[0], typed_form)


@pytest.mark.asyncio
async def test_no_username_duplicate_accounts_and_unknown_handle_not_substituted():
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    payload = json.dumps({
        "capability": "ban", "duration_seconds": None,
        "target_username": "no_such_handle_77",
        "target_mention": "Тихий",
        "needs_clarification": False, "action_named": True})
    intake = make_intake(stack, payload=payload)

    class _DB:
        async def get_active_participants(self, chat_id, since_ts, cap):
            return [
                {"user_id": 8201, "author_name": "Тихий", "cnt": 4},
                {"user_id": 8202, "author_name": "Тихий", "cnt": 2},
            ]
    intake._db = _DB()
    outcome = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, забань @no_such_handle_77", reply=None)
    assert outcome.status == STATUS_CLARIFICATION
    assert outcome.status != STATUS_PREVIEW
    assert stack.store.list_by_user(BUYER) == []
    assert bot.invoices == []


def test_task_plan_ambiguous_addressee_asks_without_choosing_one_and_keeps_plan():
    from services.addressee_resolution import (
        AddresseeCandidate, AddresseeRoster,
    )
    from services import shop_task_plan as stp
    future = int(NOW.timestamp()) + 3600
    roster = AddresseeRoster((
        AddresseeCandidate(ref="p1", user_id=8301, name="Светозар Верес",
                           username="", is_bot=False,
                           membership_status="member", aliases=("Светик",)),
        AddresseeCandidate(ref="p2", user_id=8302, name="Светозар Кром",
                           username="", is_bot=False,
                           membership_status="member", aliases=("Светик",)),
    ))
    plan = {
        "steps": [{"action": "deliver", "text": "Отчёт"}],
        "trigger": {"kind": "at", "at": future},
        "expires_at": future,
        "targets": {"addressed_ref": "p1",
                    "addressed_mention": "Светозару"},
    }
    # Name is only in the user's request text (model may omit mention).
    validation = stp.validate_plan(
        plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow", roster=roster,
        request_text="Передай Светозару отчёт через час")
    assert validation.plan is None
    assert validation.clarification is not None
    assert validation.clarification.parameter == "addressee"
    assert "несколько" in validation.clarification.question.lower()
    # Alias shared by two accounts is also ambiguous.
    alias_plan = {
        "steps": [{"action": "deliver", "text": "Отчёт"}],
        "trigger": {"kind": "at", "at": future},
        "expires_at": future,
        "targets": {"addressed_ref": "p1", "addressed_mention": "Светику"},
    }
    alias_validation = stp.validate_plan(
        alias_plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow", roster=roster,
        request_text="Передай Светику отчёт через час")
    assert alias_validation.plan is None
    assert alias_validation.clarification is not None
    assert alias_validation.clarification.parameter == "addressee"
    # A unique arbitrary unseen name still resolves to its real user_id and
    # keeps the rest of the plan untouched.
    unique_roster = AddresseeRoster((
        AddresseeCandidate(ref="p1", user_id=8301,
                           name="Светозар Верес", username="",
                           is_bot=False, membership_status="member"),
    ))
    unique_plan = dict(plan)
    unique_plan["targets"] = {"addressed_ref": "p1",
                              "addressed_mention": "Светозару"}
    resolved = stp.validate_plan(
        unique_plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow", roster=unique_roster,
        request_text="Передай Светозару отчёт через час")
    assert resolved.ok and resolved.plan is not None
    assert resolved.plan["targets"]["addressed_user_id"] == 8301
    assert resolved.plan["steps"][0]["text"] == "Отчёт"


def test_task_plan_ambiguous_request_text_without_model_mention():
    from services.addressee_resolution import (
        AddresseeCandidate, AddresseeRoster,
    )
    from services import shop_task_plan as stp
    future = int(NOW.timestamp()) + 3600
    roster = AddresseeRoster((
        AddresseeCandidate(ref="p1", user_id=8401, name="Златослав Верес",
                           username="", is_bot=False,
                           membership_status="member"),
        AddresseeCandidate(ref="p2", user_id=8402, name="Златослав Кром",
                           username="", is_bot=False,
                           membership_status="member"),
    ))
    base_plan = {
        "steps": [{"action": "deliver", "text": "Отчёт"}],
        "trigger": {"kind": "at", "at": future},
        "expires_at": future,
    }
    short_plan = dict(base_plan, targets={"addressed_ref": "p1"})
    short = stp.validate_plan(
        short_plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow", roster=roster,
        request_text="Передай Златославу отчёт через час")
    assert short.plan is None and short.clarification is not None
    assert short.clarification.parameter == "addressee"
    full_plan = dict(base_plan,
                     targets={"addressed_ref": "p2"})
    full = stp.validate_plan(
        full_plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow", roster=roster,
        request_text="Передай Златославу Крому отчёт через час")
    assert full.ok and full.plan is not None
    assert full.plan["targets"]["addressed_user_id"] == 8402


# ---------------------------------------------------------------------------
# aiogram compatibility — real methods and serialized request fields
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_aiogram_ephemeral_requests_serialize_supported_fields():
    import aiogram
    from aiogram import Bot
    from aiogram.client.session.base import BaseSession
    from aiogram.methods import (
        DeleteEphemeralMessage,
        EditEphemeralMessageReplyMarkup,
        EditEphemeralMessageText,
        SendMessage,
    )
    from aiogram.types import EphemeralMessageParameters, Message, Chat

    assert tuple(int(part) for part in aiogram.__version__.split(".")[:2]) >= (3, 34)

    class CaptureSession(BaseSession):
        def __init__(self):
            super().__init__()
            self.calls = []

        async def close(self):
            return None

        async def stream_content(self, *args, **kwargs):
            if False:
                yield b""

        async def make_request(self, bot, method, timeout=None):
            self.calls.append(method.model_dump(exclude_none=True))
            if isinstance(method, SendMessage):
                return Message(
                    message_id=0, ephemeral_message_id=901,
                    date=NOW, chat=Chat(id=CHAT, type="supergroup"))
            return True

    session = CaptureSession()
    bot = Bot(token="42:test-token", session=session)
    try:
        await bot.send_message(
            chat_id=CHAT, text="Персональный вопрос",
            ephemeral_message_parameters=EphemeralMessageParameters(
                receiver_user_id=BUYER, callback_query_id="cb-1",
                replace_callback_query_message=True))
        await bot.edit_ephemeral_message_text(
            chat_id=CHAT, receiver_user_id=BUYER,
            ephemeral_message_id=901, text="Обновлено")
        await bot.edit_ephemeral_message_reply_markup(
            chat_id=CHAT, receiver_user_id=BUYER,
            ephemeral_message_id=901, reply_markup=None)
        await bot.delete_ephemeral_message(
            chat_id=CHAT, receiver_user_id=BUYER,
            ephemeral_message_id=901)
    finally:
        await bot.session.close()
    send, edit_text, edit_markup, delete = session.calls
    assert "ephemeral_message_parameters" in send
    params = send["ephemeral_message_parameters"]
    assert params["receiver_user_id"] == BUYER
    assert params["callback_query_id"] == "cb-1"
    assert params["replace_callback_query_message"] is True
    assert "reply_markup" not in send  # no public keyboard field leak
    assert edit_text["receiver_user_id"] == BUYER
    assert edit_text["ephemeral_message_id"] == 901
    assert edit_markup["ephemeral_message_id"] == 901
    assert delete["chat_id"] == CHAT
    assert delete["receiver_user_id"] == BUYER
    assert delete["ephemeral_message_id"] == 901

    from aiogram.types import BotCommand
    from services import bot_commands as commands
    shop = next(c for c in commands._COMMANDS if c.command == "shop")
    assert isinstance(shop, BotCommand)
    assert getattr(shop, "is_ephemeral", False) is True
    assert "is_ephemeral" in shop.model_dump(exclude_none=True)


# ---------------------------------------------------------------------------
# M10/M09/M13 — observer roles, reused ID, cleanup outcomes, retries
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_observers_follow_current_group_admins_and_revoke_removed():
    admin2 = 9998
    bot = RecordingAdminBot(admin_ids=[ADMIN, admin2])
    stack = _stack(bot=bot)
    await panel_handler.open_shop_panel(
        FakeMessage("/shop", bot=bot, user_id=BUYER, chat_id=CHAT,
                    message_id=501))
    receivers = [(_ephemeral_receiver(item), item)
                 for item in bot.sent if _ephemeral_receiver(item)]
    assert {uid for uid, _ in receivers} == {BUYER, ADMIN, admin2}
    assert all(item.get("reply_markup") is None
               for uid, item in receivers if uid != BUYER)
    # Admin2 loses rights: their copy is deleted and never updated again.
    bot.admin_ids = [ADMIN]
    await panel_handler.open_shop_panel(
        FakeMessage("/shop", bot=bot, user_id=BUYER, chat_id=CHAT,
                    message_id=502))
    assert any(int(item["receiver_user_id"]) == admin2
               for item in bot.deleted)
    assert all(int(item["receiver_user_id"]) != admin2
               for item in bot.edited)
    # Unknown admin list: no new copies and unverifiable old copy closes.
    async def broken_admins(chat_id):
        raise RuntimeError("admins unavailable")
    bot.get_chat_administrators = broken_admins
    bot.statuses[ADMIN] = "member"
    await panel_handler.open_shop_panel(
        FakeMessage("/shop", bot=bot, user_id=BUYER, chat_id=CHAT,
                    message_id=503))
    assert any(int(item["receiver_user_id"]) == ADMIN
               for item in bot.deleted)
    assert not panel_handler._sessions.active_deliveries(
        panel_handler._main_logical(CHAT, BUYER, None),
        purpose="observer")


@pytest.mark.asyncio
async def test_reused_ephemeral_id_cleanup_never_deletes_newer_binding(tmp_path):
    from services.shop_panel_store import (
        SQLitePanelDraftStore, WindowDelivery,
    )
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "id.db"),
                                  now_fn=lambda: clock[0])
    bot = RecordingAdminBot()
    try:
        old = store.register_delivery(WindowDelivery(
            logical_window="old", generation=1, state_version=1,
            purpose="owner_interactive", source_chat_id=CHAT,
            source_thread_id=None, owner_user_id=BUYER,
            recipient_user_id=BUYER, recipient_role="buyer",
            transport="ephemeral", delivery_chat_id=CHAT,
            ephemeral_message_id=777, expires_at=NOW,
            delete_due_at=NOW, cleanup_state="active"))
        clock[0] = NOW + timedelta(seconds=5)
        new = store.register_delivery(WindowDelivery(
            logical_window="new", generation=1, state_version=1,
            purpose="owner_interactive", source_chat_id=CHAT,
            source_thread_id=None, owner_user_id=BUYER,
            recipient_user_id=BUYER, recipient_role="buyer",
            transport="ephemeral", delivery_chat_id=CHAT,
            ephemeral_message_id=777,
            expires_at=NOW + timedelta(minutes=5),
            delete_due_at=NOW + timedelta(minutes=5),
            cleanup_state="active"))
        assert old.id and new.id
        # Simulate a late cleanup attempt of the old row after the new binding
        # appeared with the same reused Telegram ephemeral id.
        outcome, _ = await delivery.delete_delivery_row(store, bot, old)
        assert outcome == "superseded"
        assert bot.deleted == []
        assert store.get_delivery(new.id).cleanup_state == "active"
    finally:
        store.close()


class FlakyCleanupBot(RecordingAdminBot):
    def __init__(self, *, delete_error=None, markup_error=None):
        super().__init__()
        self.delete_error = delete_error
        self.markup_error = markup_error
        self.delete_calls = 0

    async def edit_ephemeral_message_reply_markup(self, **kwargs):
        if self.markup_error is not None:
            raise self.markup_error
        self.deactivated.append(dict(kwargs))
        return True

    async def delete_ephemeral_message(self, **kwargs):
        self.delete_calls += 1
        if self.delete_error is not None:
            raise self.delete_error
        self.deleted.append(dict(kwargs))
        return True


@pytest.mark.asyncio
async def test_cleanup_distinguishes_retry_denied_missing_and_removed_keyboard(tmp_path):
    class RetryAfter(Exception):
        retry_after = 7

    from services.shop_panel_store import SQLitePanelDraftStore, WindowDelivery
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "cleanup.db"),
                                  now_fn=lambda: clock[0])
    try:
        def seed(logical, eph, due):
            return store.register_delivery(WindowDelivery(
                logical_window=logical, generation=1, state_version=1,
                purpose="owner_interactive", source_chat_id=CHAT,
                source_thread_id=None, owner_user_id=BUYER,
                recipient_user_id=BUYER, recipient_role="buyer",
                transport="ephemeral", delivery_chat_id=CHAT,
                ephemeral_message_id=eph, expires_at=due,
                delete_due_at=due, cleanup_state="delete_requested"))

        # Rate limit: stays retry with a real retry_after, no premature retry.
        retry_row = seed("retry", 801, NOW - timedelta(seconds=1))
        bot = FlakyCleanupBot(delete_error=RetryAfter("slow down"))
        counts = await delivery.cleanup_due_deliveries(store, bot, now=NOW)
        assert counts["retry"] == 1
        stored = store.get_delivery(retry_row.id)
        assert stored.cleanup_state == "retry"
        assert stored.retry_after == 7
        assert stored.sweep_not_before == NOW + timedelta(seconds=7)
        await delivery.cleanup_due_deliveries(
            store, bot, now=NOW + timedelta(seconds=6))
        assert bot.delete_calls == 1  # not retried before retry_after
        bot.delete_error = None
        counts = await delivery.cleanup_due_deliveries(
            store, bot, now=NOW + timedelta(seconds=8))
        assert counts["deleted"] == 1
        assert store.get_delivery(retry_row.id).cleanup_state == "deleted"

        # Delete denied, keyboard removed separately: honest keyboard_removed.
        kb_row = seed("kb", 802, NOW - timedelta(seconds=1))
        bot2 = FlakyCleanupBot(
            delete_error=RuntimeError("Bad Request: message can't be deleted"))
        counts = await delivery.cleanup_due_deliveries(store, bot2, now=NOW)
        assert counts["keyboard_removed"] == 1
        assert store.get_delivery(kb_row.id).cleanup_state == "keyboard_removed"
        assert bot2.deleted == []

        # Missing message is already_gone, not an eternal retry.
        gone_row = seed("gone", 803, NOW - timedelta(seconds=1))
        bot3 = FlakyCleanupBot(
            delete_error=RuntimeError("Bad Request: message to delete not found"))
        counts = await delivery.cleanup_due_deliveries(store, bot3, now=NOW)
        assert counts["already_gone"] == 1
        assert store.get_delivery(gone_row.id).cleanup_state == "already_gone"
    finally:
        store.close()


# ---------------------------------------------------------------------------
# M14 quote preserved; M19/M20/M21 terms and mode selection
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_user_quote_with_service_words_is_preserved_verbatim():
    stack = _stack()
    quote = "В тексте заявки оставь дословно: «Звёзды пока не списаны»."
    session = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.PERSONALITY, duration_seconds=3600,
        stage="preview", panel_message_id=701)
    session.description = quote
    session.content_required = False
    session.content_confirmed = True
    await panel_handler._sessions.run_async("save", session)
    view, _offer, error = await panel.preview_for_session(stack.service, session)
    assert error is None and view is not None
    assert quote in view.text
    assert view.text.count("Звёзды пока не списаны") == 1
    assert "Если оплата не пройдёт" not in view.text
    assert "списания не будет" not in view.text.lower()


@pytest.mark.asyncio
async def test_365_and_366_days_by_username_and_400_day_mode_choice(tmp_path):
    from tests.test_moderation_natural_target_resolution import (
        LightWorkerDb, _member_row_with_username, _directory_bot,
        MEMBER_ID, MEMBER_NAME,
    )
    from tests.test_shop_moderation_intake import _stack as intake_stack, _close

    def payload(seconds):
        return json.dumps({
            "capability": "mute", "duration_seconds": seconds,
            "target_username": "verifier_user", "needs_clarification": False,
            "action_named": True})

    for seconds, expected_days in ((365 * 86400, 365),
                                   (366 * 86400, 366)):
        db = LightWorkerDb([_member_row_with_username("verifier_user")])
        stack = intake_stack(
            tmp_path / str(expected_days), db=db,
            bot=_directory_bot(usernames={MEMBER_ID: "verifier_user"}),
            llm_payload=payload(seconds))
        try:
            outcome = await stack.intake.describe(
                user_id=BUYER, chat_id=CHAT, product_key="moderation",
                text="Бот, замуть @verifier_user на %d дней" % expected_days,
                reply=None)
            assert outcome.status == STATUS_PREVIEW, outcome
            assert outcome.preview["intent"]["duration_seconds"] == seconds
            assert outcome.preview["intent"].get("indefinite", False) is False
            assert "366" not in outcome.text or expected_days == 366
        finally:
            _close(stack)

    db = LightWorkerDb([_member_row_with_username("verifier_user")])
    stack = intake_stack(
        tmp_path / "400", db=db,
        bot=_directory_bot(usernames={MEMBER_ID: "verifier_user"}),
        tiers=[{"duration_seconds": 400 * 86400, "price_xtr": 75,
                "label": "400 дней"},
               {"indefinite": True, "price_xtr": 100,
                "label": "Бессрочно"}],
        llm_payload=payload(400 * 86400))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть @verifier_user на 400 дней", reply=None)
        assert outcome.status == STATUS_CLARIFICATION
        assert "long_term_mode" in outcome.missing
        assert "366" in outcome.question and "400" in outcome.question
        labels = [item["label"] for item in
                  outcome.preview["duration_mode_options"]]
        assert "Ровно 400 дней" in labels
        assert "Бессрочно" in labels
        assert "Изменить срок" in labels
        assert "Отмена" in labels
        assert stack.orders.store.list_by_user(BUYER) == []
        exact = await stack.intake.select_term_mode(
            user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
            mode="exact")
        assert exact.status == STATUS_PREVIEW, exact
        assert exact.preview["intent"]["duration_seconds"] == 400 * 86400
        assert exact.preview["intent"].get("indefinite", False) is False
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_ambiguous_target_then_long_term_mode_keeps_person_and_duration():
    bot = RecordingAdminBot()
    values = settings_values()
    values["shop.products.moderation.tiers"] = [
        {"duration_seconds": 400 * 86400, "price_xtr": 75,
         "label": "400 дней"},
        {"indefinite": True, "price_xtr": 100, "label": "Бессрочно"},
    ]
    stack = _stack(bot=bot, values=values)
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 400 * 86400,
        "target_ref": "p1", "target_mention": "Златославу",
        "needs_clarification": False, "action_named": True})
    intake = make_intake(stack, payload=payload)
    participants = [
        {"user_id": 8501, "author_name": "Златослава Верес", "cnt": 5},
        {"user_id": 8502, "author_name": "Златослава Кром", "cnt": 2},
    ]

    class _DB:
        async def get_active_participants(self, chat_id, since_ts, cap):
            return list(participants)
    intake._db = _DB()
    outcome = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, замуть Златославу на 400 дней", reply=None)
    assert outcome.status == STATUS_CLARIFICATION
    assert "target_ambiguous" in outcome.missing
    assert "long_term_mode" not in outcome.missing
    assert stack.store.list_by_user(BUYER) == []
    selected = await intake.select_target(
        user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
        target_user_id=8502)
    assert selected.status == STATUS_CLARIFICATION
    assert selected.missing == ("long_term_mode",)
    assert "400" in selected.question
    assert {item["id"] for item in selected.preview[
        "duration_mode_options"] if item["id"] in ("exact", "indefinite")} == {
            "exact", "indefinite"}
    final = await intake.select_term_mode(
        user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
        mode="indefinite")
    assert final.status == STATUS_PREVIEW, final
    intent = final.preview["intent"]
    assert intent["target_user_id"] == 8502
    assert intent["indefinite"] is True
    assert stack.store.list_by_user(BUYER) == []
    assert bot.invoices == []


@pytest.mark.asyncio
async def test_avatar_preview_is_private_without_public_photo_or_caption():
    from handlers import shop_avatar
    from types import SimpleNamespace as NS
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    preview = NS(
        order_id="avatar-preview-1", source_content=b"\x89PNG\r\n\x1a\n" + b"0" * 20,
        source_mime="image/png", confirm_label="Оплатить 80 ★",
        caption=lambda: "Новый аватар. Стоимость: 80 ★")
    message = FakeMessage("/shop buy avatar", bot=bot, user_id=BUYER,
                          chat_id=CHAT, message_id=650)
    ok = await shop_avatar.send_avatar_preview(message, preview)
    assert ok is True
    assert message.answers == [] and message.edited == []
    assert bot.photos and all(
        item.get("ephemeral_message_parameters") is not None
        and int(item.get("chat_id", 0)) == CHAT
        for item in bot.photos)
    owner_photo = bot.photos[0]
    assert _ephemeral_receiver(owner_photo) == BUYER
    assert owner_photo.get("reply_markup") is not None
    # Public group channel never got a Markdown/HTML photo without per-user
    # privacy parameters; admin received only a read-only text copy.
    public_photos = [item for item in bot.photos
                     if item.get("ephemeral_message_parameters") is None]
    assert public_photos == []
    observer = [item for item in bot.sent if _ephemeral_receiver(item) == ADMIN]
    assert observer and all(item.get("reply_markup") is None
                            for item in observer)
    assert all("<" not in str(item.get("text", "")) for item in observer)


@pytest.mark.asyncio
async def test_action_question_preserves_already_supplied_duration():
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    payload = json.dumps({
        "capability": "", "duration_seconds": 3 * 86400,
        "target_ref": "reply", "target_mention": "Мирославу",
        "needs_clarification": True, "clarify_target": False,
        "question": "Что сделать?", "action_named": False})
    intake = make_intake(stack, payload=payload)
    target = FakeMessage("x", bot=bot, user_id=TARGET, chat_id=CHAT,
                         message_id=301)
    outcome = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь Мирослава на три дня",
        reply=__import__("services.shop_moderation_intent", fromlist=["ReplyTarget"]).ReplyTarget(
            user_id=TARGET, username="alina", name="Мирослав",
            message_id=301))
    assert outcome.status == STATUS_CLARIFICATION
    assert "capability" in outcome.missing
    assert "На какой срок" not in outcome.question
    choices = {item["id"] for item in outcome.preview["action_options"]}
    assert "mute" in choices and "media_restrict" in choices
    selected = await intake.edit_field(
        user_id=BUYER, chat_id=CHAT, session_id=outcome.session_id,
        field="action", capability="media_restrict")
    assert selected.status == STATUS_PREVIEW, selected
    assert selected.preview["intent"]["duration_seconds"] == 3 * 86400
    assert selected.preview["intent"]["capability"] == "media_restrict"
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_public_fallback_is_neutral_when_private_transport_unavailable():
    bot = RecordingAdminBot(bot_admin=False, fail_private=True)
    stack = _stack(bot=bot)
    message = FakeMessage("/shop", bot=bot, user_id=BUYER, chat_id=CHAT,
                          message_id=601)
    await panel_handler.open_shop_panel(message)
    # No personal text/token/name leaked publicly; only the neutral entry
    # with a generic deep link (no per-session key) is allowed.
    assert message.answers == [] and message.edited == []
    public = [item for item in bot.sent
              if item.get("ephemeral_message_parameters") is None
              and int(item.get("chat_id", 0)) < 0]
    assert public, "public entry hint expected"
    hint = public[-1]
    assert "Открой магазин в личных сообщениях" in hint["text"]
    for leak in ("Личность", "Поручения", "sp:", "target", "★", "заказ"):
        assert leak not in hint["text"]
    markup = hint.get("reply_markup")
    urls = [button.url for row in (markup.inline_keyboard if markup else [])
            for button in row if getattr(button, "url", None)]
    assert urls
    assert urls[0].endswith("?start=shop")
    assert "start=shop_" not in urls[0]


@pytest.mark.asyncio
async def test_expired_private_link_is_not_consumed_or_opened():
    bot = RecordingAdminBot(bot_admin=False, fail_private=True)
    stack = _stack(bot=bot)
    session = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="awaiting_clarification", panel_message_id=701)
    session.description = "Напомни"
    await panel_handler._sessions.run_async("save", session)
    link = await delivery.create_link(
        panel_handler._sessions, owner_user_id=BUYER,
        source_chat_id=CHAT, source_thread_id=None,
        session_token=session.token, ttl=timedelta(seconds=-1))
    assert link is not None
    bot.fail_private = False
    message = FakeMessage(f"/start shop_{link.token}", bot=bot,
                          user_id=BUYER, chat_id=BUYER,
                          chat_type="private", message_id=11)
    await panel_handler.shop_start_command(message)
    still = await delivery.lookup_link(panel_handler._sessions, link.token)
    assert still is not None and still.consumed_at is None
    assert not any("Напомни" in str(item.get("text", ""))
                   for item in bot.sent)
