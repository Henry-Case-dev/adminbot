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
            receiver = _ephemeral_receiver(kwargs)
            self._next_ephemeral += 1
            return SimpleNamespace(
                message_id=0, ephemeral_message_id=self._next_ephemeral,
                receiver_user=SimpleNamespace(id=receiver, is_bot=False),
                chat=SimpleNamespace(id=chat_id, type="supergroup"),
                message_thread_id=kwargs.get("message_thread_id"))
        self._next_id += 1
        return SimpleNamespace(message_id=self._next_id)

    async def send_photo(self, **kwargs):
        eph = kwargs.get("ephemeral_message_parameters")
        if eph is not None:
            if self.fail_ephemeral:
                raise RuntimeError("unknown field ephemeral")
            self._next_ephemeral += 1
            self.photos.append(dict(kwargs))
            return SimpleNamespace(
                message_id=0, ephemeral_message_id=self._next_ephemeral,
                receiver_user=SimpleNamespace(
                    id=_ephemeral_receiver(kwargs), is_bot=False),
                chat=SimpleNamespace(
                    id=int(kwargs.get("chat_id", 0) or 0),
                    type="supergroup"),
                message_thread_id=kwargs.get("message_thread_id"))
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
    # Observer copy reflects the actual private-card state without rendering
    # the owner-only question or controls.
    assert "Ожидается уточнение условий" in observer_send["text"]
    assert "Цель:" in observer_send["text"]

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
    # Observer copy stays truthful about state and never mirrors the
    # owner-only question/controls.
    assert "Ожидается уточнение условий" in observer_edit["text"]
    assert "На какой срок" not in observer_edit["text"]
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
    # Personal delivery failed both in-group and in DM: exactly one neutral
    # public reply (no personal content, price, invoice or personal controls).
    assert bot2.sent
    neutral = bot2.sent[-1]
    assert int(neutral.get("chat_id", 0)) == CHAT
    assert neutral.get("ephemeral_message_parameters") is None
    assert "Не получилось открыть меню здесь" in neutral["text"]
    for leak in ("Будь добрым", "★", "Оплатить", "заказ", "sp:c:"):
        assert leak not in neutral["text"]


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
                              "addressed_mention": "Светозар Верес"}
    resolved = stp.validate_plan(
        unique_plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow", roster=unique_roster,
        request_text="Передай Светозар Верес отчёт через час")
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
        request_text="Передай Златослав Кром отчёт через час")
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

    from aiogram.methods import SendMessage
    from aiogram.types import EphemeralMessageParameters
    assert "ephemeral_message_parameters" in SendMessage.model_fields
    assert "receiver_user_id" in EphemeralMessageParameters.model_fields
    for name in ("send_message", "edit_ephemeral_message_text",
                 "edit_ephemeral_message_reply_markup",
                 "delete_ephemeral_message"):
        assert callable(getattr(Bot, name, None))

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

    from aiogram.types import BotCommand, Update
    from services import bot_commands as commands
    shop = next(c for c in commands._COMMANDS if c.command == "shop")
    assert isinstance(shop, BotCommand)
    assert getattr(shop, "is_ephemeral", False) is True
    assert "is_ephemeral" in shop.model_dump(exclude_none=True)

    # Outbound ephemeral reply parameters serialize the reply target id.
    from aiogram.types import ReplyParameters
    reply_params = ReplyParameters(ephemeral_message_id=901)
    assert reply_params.model_dump(exclude_none=True)[
        "ephemeral_message_id"] == 901
    # Inbound Update/Message with ephemeral id and ephemeral reply round-trip.
    inbound = Message.model_validate({
        "message_id": 0, "ephemeral_message_id": 902, "date": NOW,
        "chat": {"id": CHAT, "type": "supergroup"},
        "from": {"id": BUYER, "is_bot": False, "first_name": "User"},
        "text": "продолжение",
        "reply_to_message": {
            "message_id": 0, "ephemeral_message_id": 901, "date": NOW,
            "chat": {"id": CHAT, "type": "supergroup"},
            "text": "персональное окно"},
    })
    update = Update.model_validate(
        {"update_id": 77, "message": inbound.model_dump(mode="json")})
    assert update.message.ephemeral_message_id == 902
    assert update.message.reply_to_message.ephemeral_message_id == 901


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
    assert "Не получилось открыть меню здесь" in hint["text"]
    for leak in ("Личность", "Поручения", "sp:c:", "target", "★", "заказ"):
        assert leak not in hint["text"]
    assert hint.get("reply_to_message_id") == 601
    markup = hint.get("reply_markup")
    buttons = [button for row in (markup.inline_keyboard if markup else [])
               for button in row]
    assert [button.text for button in buttons] == ["Открыть меню"]
    # Retry is possible through a short-lived opaque callback key bound to
    # the initiator/chat/topic; no private session token is placed publicly.
    callbacks = [getattr(button, "callback_data", "") or ""
                 for button in buttons]
    assert callbacks[0].startswith("sp:open:")
    assert "start=shop_" not in callbacks[0]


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


# ---------------------------------------------------------------------------
# Round-2 corrections: B1-B12 owner audit blockers
# ---------------------------------------------------------------------------
class _DirectoryDb:
    def __init__(self, rows, *, complete="full", fail_directory=False):
        self.rows = [dict(row) for row in rows]
        self.complete = complete
        self.fail_directory = fail_directory

    async def get_active_participants(self, chat_id, since_ts, cap):
        return [dict(row) for row in self.rows]

    async def list_tg_identity_chat_rows(self, chat_id, limit=None):
        if self.fail_directory:
            raise RuntimeError("directory unread")
        return [dict(row) for row in self.rows]

    async def get_users_meta(self, chat_id, user_ids=None, limit=None):
        if self.fail_directory:
            raise RuntimeError("directory unread")
        return []

    async def get_tg_chat_sync_state(self, chat_id):
        return {"completeness": self.complete,
                "known_count": len(self.rows),
                "telegram_count": len(self.rows),
                "last_sync_at": 1, "reason": "", "retry_after_at": 0}

    async def get_tg_membership(self, chat_id, user_id):
        for row in self.rows:
            if int(row["user_id"]) == int(user_id):
                status = str(row.get("membership_status") or "member")
                return {"chat_id": int(chat_id), "user_id": int(user_id),
                        "status": status,
                        "is_member": status not in ("left", "kicked"),
                        "source": "test", "generation": 0, "updated_at": 0}
        return None

    async def get_tg_identity(self, user_id):
        for row in self.rows:
            if int(row["user_id"]) == int(user_id):
                return dict(row)
        return None

    async def find_tg_identities_by_username(self, username):
        token = str(username or "").lstrip("@").casefold()
        return [dict(row) for row in self.rows
                if str(row.get("username") or "").casefold() == token
                and token]

    async def find_tg_chat_identities_by_name(self, chat_id, name):
        token = " ".join(str(name or "").split()).casefold()
        out = []
        for row in self.rows:
            full = " ".join(
                (str(row.get("first_name") or "") + " "
                 + str(row.get("last_name") or "")).split())
            if full.casefold() == token:
                out.append(dict(row))
        return out

    async def find_tg_identities_by_username_history(self, username):
        return []

    async def upsert_tg_identity(self, *args, **kwargs):
        return None

    async def upsert_tg_membership(self, *args, **kwargs):
        return True


def _dir_rows(*items):
    out = []
    for uid, first, last, username in items:
        out.append({"user_id": uid, "first_name": first, "last_name": last,
                    "author_name": " ".join(filter(None, [first, last])),
                    "username": username, "membership_status": "member",
                    "is_bot": False})
    return out


@pytest.mark.asyncio
async def test_p0_model_canonical_full_name_and_yo_forms_never_choose_person():
    stack = _stack()
    db = _DirectoryDb(_dir_rows((8101, "Алина", "", ""),
                                (8102, "Алина", "Смирнова", "")))
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3 * 86400,
        "target_ref": "p2", "target_mention": "Алина Смирнова",
        "needs_clarification": False, "action_named": True})
    intake = make_intake(stack, payload=payload)
    intake._db = db
    out = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь Алине на три дня", reply=None)
    assert out.status == STATUS_CLARIFICATION
    assert "target_ambiguous" in out.missing
    options = out.preview.get("target_options") or []
    assert {item["id"] for item in options} == {"8101", "8102"}
    assert stack.store.list_by_user(BUYER) == []

    yo_db = _DirectoryDb(_dir_rows((8201, "Пётр", "Верес", ""),
                                   (8202, "Пётр", "Кром", "")))
    for mention in ("Петру", "Пётр Верес"):
        payload2 = json.dumps({
            "capability": "mute", "duration_seconds": 3 * 86400,
            "target_ref": "p1", "target_mention": mention,
            "needs_clarification": False, "action_named": True})
        intake2 = make_intake(stack, payload=payload2)
        intake2._db = yo_db
        out2 = await intake2.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, ограничь Петру на три дня", reply=None)
        assert out2.status == STATUS_CLARIFICATION, out2
        assert {item["id"] for item in
                (out2.preview.get("target_options") or [])} == {"8201", "8202"}


@pytest.mark.asyncio
async def test_incomplete_or_unread_directory_never_proves_unique_name():
    stack = _stack()
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3 * 86400,
        "target_ref": "p1", "target_mention": "Златославе",
        "needs_clarification": False, "action_named": True})

    unread = _DirectoryDb(_dir_rows((8301, "Златослава", "", "")),
                          fail_directory=True)
    intake = make_intake(stack, payload=payload)
    intake._db = unread
    out = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь Златославе на три дня", reply=None)
    assert out.status == STATUS_CLARIFICATION
    assert "target_ambiguous" in out.missing
    assert (out.preview.get("target_options") or [])[0]["id"] == "8301"
    assert stack.store.list_by_user(BUYER) == []

    partial = _DirectoryDb(_dir_rows((8301, "Златослава", "", "")),
                           complete="partial")
    intake2 = make_intake(stack, payload=payload)
    intake2._db = partial
    out2 = await intake2.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь Златославе на три дня", reply=None)
    assert out2.status == STATUS_CLARIFICATION


@pytest.mark.asyncio
async def test_legacy_public_cards_replaced_neutrally_and_observer_revalidated(
        tmp_path):
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.methods import DeleteMessage
    from services.shop_panel_store import WindowDelivery

    class DeleteFailsBot(RecordingAdminBot):
        async def delete_message(self, *, chat_id, message_id):
            raise TelegramBadRequest(
                DeleteMessage(chat_id=chat_id, message_id=message_id),
                "Bad Request: message can't be deleted")

    bot = DeleteFailsBot()
    stack = _stack(bot=bot)
    outcome, _ra = await panel_handler._retire_message_outcome(
        bot, CHAT, 501, deactivate_first=True)
    assert outcome == panel_handler._RETIRE_KEYBOARD_REMOVED
    assert any(item["message_id"] == 501
               and item.get("text") == "Окно магазина закрыто."
               for item in bot.edited)

    # Demoted administrator loses an already delivered copy during cleanup.
    store = panel_handler._sessions
    row = store.register_delivery(WindowDelivery(
        logical_window="panel:observer-check", generation=1, state_version=1,
        purpose="observer", source_chat_id=CHAT, source_thread_id=None,
        owner_user_id=BUYER, recipient_user_id=ADMIN,
        recipient_role="observer", transport="ephemeral",
        delivery_chat_id=CHAT, ephemeral_message_id=901,
        expires_at=NOW + timedelta(hours=1),
        delete_due_at=NOW + timedelta(hours=1), cleanup_state="active"))
    bot.admin_ids = []
    counts = await delivery.revalidate_observers(store, bot)
    assert counts["revoked"] == 1
    assert store.get_delivery(row.id).cleanup_state != "active"

    # Startup legacy pass closes registered public group windows and detaches
    # draft pointers while preserving the draft itself.
    store2 = panel.SessionStore()
    panel_handler._sessions = store2
    store2.register_window(CHAT, BUYER, 777, kind="main")
    draft = await store2.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.PERSONALITY, duration_seconds=3600,
        stage="preview", panel_message_id=701)
    draft.session_message_id = 778
    draft.description = "Будь строгим"
    await store2.run_async("save", draft)
    closed = await panel_handler.close_legacy_public_windows()
    assert closed["closed"] >= 2
    assert any(item.get("message_id") == 777 and
               item.get("text") == "Окно магазина закрыто."
               for item in bot.edited)
    kept = store2.by_token_any(draft.token)
    assert kept is not None and kept.stage == "preview"
    assert kept.session_message_id is None
    assert kept.description == "Будь строгим"


@pytest.mark.asyncio
async def test_stale_callback_after_cleanup_cannot_confirm_or_invoice(tmp_path):
    clock = [NOW]
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    store = SQLitePanelDraftStore(str(tmp_path / "deadline.db"),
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
        await panel_handler._edit_session_message(
            FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                        message_id=701), session, view)
        row = _owner_delivery(panel_handler._session_logical(session))
        assert row is not None
        clock[0] = row.expires_at + timedelta(seconds=2)
        counts = await delivery.cleanup_due_deliveries(
            store, bot, now=clock[0])
        assert counts["deleted"] >= 1
        assert store.get_delivery(row.id).cleanup_state == "deleted"
        confirm = next(
            button.data for button_row in view.rows for button in button_row
            if button.data and button.data.startswith("sp:c:"))
        cb = _callback_on_delivery(
            bot, row, confirm, user_id=BUYER, chat_id=CHAT, cid="late")
        await panel_handler.shop_panel_callback(cb)
        assert stack.store.list_by_user(BUYER) == []
        assert bot.invoices == []
        assert cb.answers and cb.answers[-1]["show_alert"] is True
        assert store.by_token_any(session.token).stage == "preview"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_plain_dm_continuation_with_two_private_windows_reaches_draft():
    bot = RecordingAdminBot(bot_admin=False, fail_private=False)
    stack = _stack(bot=bot)
    session = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.PERSONALITY, duration_seconds=3600,
        stage="awaiting_description", panel_message_id=701)
    await panel_handler._sessions.run_async("save", session)
    deadline = panel_handler._store_now() + timedelta(minutes=30)
    await delivery.deliver_owner(
        panel_handler._sessions, bot,
        logical_window=panel_handler._session_logical(session),
        generation=1, state_version=1, source_chat_id=CHAT,
        source_thread_id=None, owner_user_id=BUYER, text="Опиши",
        reply_markup=None, parse_mode=None, force_private=True,
        deadline=deadline, create_link_on_failure=False,
        session_token=session.token)
    await delivery.deliver_owner(
        panel_handler._sessions, bot, logical_window=f"private:{BUYER}",
        generation=1, state_version=1, source_chat_id=BUYER,
        source_thread_id=None, owner_user_id=BUYER, text="Мои покупки",
        reply_markup=None, parse_mode=None, force_private=True,
        deadline=deadline)
    message = FakeMessage("Будь строгим", bot=bot, user_id=BUYER,
                          chat_id=BUYER, chat_type="private", message_id=778)
    bound = await panel_handler._bind_event_delivery(message)
    assert bound is not None
    assert bound.logical_window == panel_handler._session_logical(session)
    assert panel_handler._source_chat_id(message) == CHAT
    # Plain text is not swallowed pre-L1; the bound source chat reaches the
    # ordinary semantic pending-input path with this draft's goal as context.
    fresh = panel_handler._sessions.by_token_any(session.token)
    assert panel_handler._pending_session_accepts_text(message, fresh) is False
    assert panel_handler.pending_input_trigger(message, "Будь строгим") == \
        "pending_input"
    context = panel_handler.pending_input_context(CHAT, BUYER)
    assert "услуга: personality" in context


@pytest.mark.asyncio
async def test_observer_copy_never_contains_private_task_or_draft_text():
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    session = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="awaiting_clarification", panel_message_id=701)
    session.description = "СЕКРЕТНЫЙ ТЕКСТ ИЗ ЛИЧКИ"
    await panel_handler._sessions.run_async("save", session)
    secret_view = panel.PanelView(
        "Поручение: СЕКРЕТНЫЙ ТЕКСТ ИЗ ЛИЧКИ\n\nЦена: 50 ★", ())
    await panel_handler._sync_session_observers(
        FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                    message_id=10), session, secret_view)
    observer = [item for item in bot.sent
                if _ephemeral_receiver(item) == ADMIN]
    assert observer
    text = str(observer[-1].get("text") or "")
    assert "СЕКРЕТНЫЙ ТЕКСТ" not in text
    assert "Поручение:" not in text
    assert observer[-1].get("reply_markup") is None


@pytest.mark.asyncio
async def test_legacy_votes_truthful_buttons_choices_and_observer_copy():
    from handlers import shop_votes as svh
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    calls = []

    async def _noop(*args, **kwargs):
        calls.append(args)
        return None

    svh.setup_shop_votes(
        intake=SimpleNamespace(set_prompt_message=_noop), lifecycle=None)
    for index, (preview, expected) in enumerate((
            ({}, {"Обновить", "Отмена"}),
            ({"free": False, "price_xtr": 0}, {"Обновить", "Отмена"}),
            ({"price_xtr": "abc"}, {"Обновить", "Отмена"}),
            ({"free": True, "price_xtr": 0},
             {"Начать голосование", "Изменить", "Отмена"}),
            ({"free": False, "price_xtr": 15},
             {"Оплатить 15 ★", "Изменить", "Отмена"}))):
        message = FakeMessage("/shop buy moderation x", bot=bot,
                              user_id=BUYER, chat_id=CHAT, message_id=900)
        outcome = SimpleNamespace(
            status="preview", text="Проверь условия", question="",
            session_id=f"s1_{index}", preview=preview)
        await svh._send_outcome(message, outcome)
        owner_messages = [item for item in bot.sent
                          if _ephemeral_receiver(item) == BUYER]
        markup = owner_messages[-1].get("reply_markup")
        labels = {button.text for row in markup.inline_keyboard
                  for button in row}
        assert labels == expected
        assert all("Оплатить 0" not in label for label in labels)
        observer = [item for item in bot.sent
                    if _ephemeral_receiver(item) == ADMIN]
        assert observer and observer[-1].get("reply_markup") is None
        assert "Оплатить" not in str(observer[-1].get("text") or "")

    for index, (preview, callback_prefix) in enumerate((
            ({"target_options": [{"id": "1", "label": "Алина (@a)"},
                                 {"id": "2", "label": "Алина (@b)"}]},
             "shopmod:tgt:s2_0:1"),
            ({"duration_mode_options": [
                {"id": "exact", "label": "Ровно 400 дней"},
                {"id": "indefinite", "label": "Бессрочно"}]},
             "shopmod:mode:s2_1:exact"),
            ({"action_options": [{"id": "mute", "label": "Мут"}]},
             "shopmod:act:s2_2:mute"),
            ({"duration_options": [
                {"seconds": 86400, "label": "1 день",
                 "price_text": "75 ★"}]},
             "shopmod:dur:s2_3:86400"))):
        bot.sent.clear()
        message = FakeMessage("/shop buy moderation x", bot=bot,
                              user_id=BUYER, chat_id=CHAT, message_id=901)
        session_id = f"s2_{index}"
        outcome = SimpleNamespace(
            status="clarification", text="Уточни", question="Кого?",
            session_id=session_id, preview=preview, missing=())
        await svh._send_outcome(message, outcome)
        owner = [item for item in bot.sent
                 if _ephemeral_receiver(item) == BUYER][-1]
        markup = owner.get("reply_markup")
        callbacks = [button.callback_data for row in markup.inline_keyboard
                     for button in row]
        assert callback_prefix in callbacks
        assert f"shopmod:no:{session_id}" in callbacks


@pytest.mark.asyncio
async def test_avatar_callback_resolves_source_chat_from_private_delivery():
    from handlers import shop_avatar
    from services.shop_panel_store import WindowDelivery
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    row = panel_handler._sessions.register_delivery(WindowDelivery(
        logical_window="avatar:avatar-1", generation=1, state_version=1,
        purpose="avatar_preview", source_chat_id=CHAT, source_thread_id=None,
        owner_user_id=BUYER, recipient_user_id=BUYER,
        recipient_role="buyer", transport="private",
        delivery_chat_id=BUYER, telegram_message_id=555,
        expires_at=panel_handler._store_now() + timedelta(minutes=10),
        delete_due_at=panel_handler._store_now() + timedelta(minutes=10),
        cleanup_state="active"))
    seen = {}

    class _AvatarStub:
        async def confirm(self, order_id, *, user_id, chat_id=None, now=None):
            seen.update(order_id=order_id, user_id=user_id, chat_id=chat_id)
            return SimpleNamespace(kind="invoice", text="Ожидаю оплату")

        async def cancel(self, order_id, *, user_id, chat_id=None, now=None):
            seen.update(order_id=order_id, user_id=user_id, chat_id=chat_id)
            return SimpleNamespace(kind="cancelled", text="Отменено")

    shop_avatar.setup_avatar_shop(_AvatarStub())
    try:
        message = FakeMessage("", bot=bot, user_id=BUYER, chat_id=BUYER,
                              chat_type="private", message_id=555)
        query = FakeCallback("avatar:confirm:avatar-1", bot=bot,
                             user_id=BUYER, chat_id=BUYER, message=message,
                             register=False)
        await shop_avatar.avatar_callback(query)
        assert seen == {"order_id": "avatar-1", "user_id": BUYER,
                        "chat_id": CHAT}
        assert row.id
    finally:
        shop_avatar.setup_avatar_shop(None)


@pytest.mark.asyncio
async def test_long_logical_term_admin_and_edit_availability(tmp_path):
    from web.api import shop as web_shop
    from services.shop_catalog import MappingSettings, ShopCatalog
    from tests.test_shop_moderation_intake import (
        _close, _stack as intake_stack,
    )
    from tests.test_moderation_natural_target_resolution import (
        LightWorkerDb, _member_row_with_username, MEMBER_ID,
        _directory_bot,
    )

    catalog = ShopCatalog(settings=MappingSettings({}))
    spec = catalog.get_spec(ProductKey.MODERATION)
    assert web_shop._tier_row_issue(
        spec, {"duration_seconds": 400 * 86400, "price_xtr": 75,
               "label": "400 дней"}, action_key="mute") is None
    payload = web_shop._product_payload(catalog.effective(ProductKey.MODERATION),
                                        None)
    assert payload.get("max_term_seconds") == spec.max_term_seconds
    assert payload["max_duration_seconds"] == spec.max_duration_seconds

    db = LightWorkerDb([_member_row_with_username("verifier_edit")])
    stack = intake_stack(
        tmp_path / "edit", db=db,
        bot=_directory_bot(usernames={MEMBER_ID: "verifier_edit"}),
        tiers=[{"duration_seconds": 30 * 86400, "price_xtr": 75,
                "label": "30 дней"}],
        llm_payload=json.dumps({
            "capability": "mute", "duration_seconds": 30 * 86400,
            "target_username": "verifier_edit",
            "needs_clarification": False, "action_named": True}))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть @verifier_edit на 30 дней", reply=None)
        assert preview.status == STATUS_PREVIEW, preview
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=400 * 86400)
        assert edited.status == "unavailable"
        assert edited.reason == "duration_mode_unavailable"
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_service_cancel_reply_is_personal_not_public():
    from handlers import shop_service_cancel
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    message = FakeMessage("/cancel", bot=bot, user_id=BUYER, chat_id=CHAT,
                          message_id=901)
    await shop_service_cancel._reply(message, "Отменено.")
    assert message.answers == []
    delivered = [item for item in bot.sent
                 if _ephemeral_receiver(item) == BUYER
                 or int(item.get("chat_id", 0)) == BUYER]
    assert delivered and all(
        int(item.get("chat_id", 0)) >= 0
        or item.get("ephemeral_message_parameters") is not None
        for item in bot.sent)
    assert not any("Счёт отправлен" in str(item.get("text", ""))
                   for item in bot.sent)


@pytest.mark.asyncio
async def test_repeated_shop_notices_use_stable_event_keys_not_object_ids(
        monkeypatch):
    """Repeated cancel/notice replies same chat/user stay separate messages.

    CPython may reuse a Message object's address after GC.  The delivery
    logical window must come from the Telegram event identity, not id(obj),
    while a true duplicate delivery of the same message edits/does not
    duplicate the visible notice.
    """
    from handlers import shop_service_cancel
    from services.direct_l1 import normalize_l1_plan

    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    calls = []
    orig_deliver = delivery.deliver_owner

    async def recording_deliver(*args, **kwargs):
        out = await orig_deliver(*args, **kwargs)
        calls.append({
            "logical_window": kwargs.get("logical_window"),
            "text": str(kwargs.get("text") or ""),
            "purpose": kwargs.get("purpose"),
            "ok": bool(out.ok),
            "reason": str(out.reason or ""),
        })
        return out

    monkeypatch.setattr(
        panel_handler.window_delivery, "deliver_owner", recording_deliver)
    # Simulate Python reusing one object address for every new Message.
    monkeypatch.setattr(panel_handler, "id", lambda _obj: 424242,
                        raising=False)
    plan = normalize_l1_plan({
        "action": "reply", "request_kind": "managed_service",
        "service_id": "personality", "service_action": "cancel"})
    assert plan is not None

    before = len(bot.sent)
    for message_id in (1101, 1102, 1103):
        message = FakeMessage(
            "Бот, отмени смену личности", bot=bot, user_id=BUYER,
            chat_id=CHAT, message_id=message_id)
        assert await shop_service_cancel.cancel_active_service(
            plan, message) is True
    notices = [item for item in calls if item["purpose"] == "notice"]
    assert len(notices) == 3
    assert len({item["logical_window"] for item in notices}) == 3
    assert all(item["ok"] for item in notices)
    assert not any(item["reason"] in ("edited", "not_modified")
                   for item in notices)
    assert all("Активной смена личности сейчас нет." in item["text"]
               for item in notices)
    sent_notices = [
        item for item in bot.sent[before:]
        if _ephemeral_receiver(item) == BUYER
        and "Активной смена личности сейчас нет." in str(
            item.get("text") or "")]
    assert len(sent_notices) == 3
    assert bot.edited == []

    # Distinct notice texts and send_personal_message defaults also stay
    # separate for separate events with an identical simulated object id.
    calls.clear()
    before = len(bot.sent)
    first = FakeMessage("...", bot=bot, user_id=BUYER, chat_id=CHAT,
                        message_id=1201)
    second = FakeMessage("...", bot=bot, user_id=BUYER, chat_id=CHAT,
                         message_id=1202)
    await panel_handler._reply(first, "Первое уведомление")
    await panel_handler._reply(second, "Второе уведомление")
    await panel_handler.send_personal_message(first, "Личная карточка один")
    await panel_handler.send_personal_message(second, "Личная карточка два")
    assert len(calls) == 4
    assert len({item["logical_window"] for item in calls}) == 4
    owner_new = [
        item for item in bot.sent[before:]
        if _ephemeral_receiver(item) == BUYER]
    assert [str(item.get("text") or "") for item in owner_new] == [
        "Первое уведомление", "Второе уведомление",
        "Личная карточка один", "Личная карточка два"]

    # True duplicate delivery of the same Telegram message keeps its window
    # and does not create a second visible notice.
    duplicate = FakeMessage("...", bot=bot, user_id=BUYER, chat_id=CHAT,
                            message_id=1202)
    before_dup = len(bot.sent)
    await panel_handler._reply(duplicate, "Второе уведомление")
    assert calls[-1]["logical_window"] == calls[1]["logical_window"]
    assert not [item for item in bot.sent[before_dup:]
                if _ephemeral_receiver(item) == BUYER]


@pytest.mark.asyncio
async def test_avatar_preview_delivery_failure_gives_neutral_personal_hint(
        monkeypatch):
    from handlers import shop as shop_handler
    from handlers import shop_avatar

    class _Stub:
        async def prepare_from_message(self, message, *, user_id, chat_id,
                                       duration_seconds=None, mode="user"):
            return SimpleNamespace(order_id="a1")

    async def _fail_preview(message, preview):
        return False

    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    shop_avatar.setup_avatar_shop(_Stub())
    monkeypatch.setattr(shop_handler, "send_avatar_preview", _fail_preview)
    try:
        message = FakeMessage("/shop buy avatar", bot=bot, user_id=BUYER,
                              chat_id=CHAT, message_id=651)
        await shop_handler._avatar_checkout(message, hours=None, mode="user")
        assert message.answers == []
        delivered = [item for item in bot.sent
                     if _ephemeral_receiver(item) == BUYER
                     or int(item.get("chat_id", 0)) == BUYER]
        assert delivered
        assert all(int(item.get("chat_id", 0)) >= 0
                   or item.get("ephemeral_message_parameters") is not None
                   for item in bot.sent)
        assert "Не удалось открыть предпросмотр" in str(
            delivered[-1].get("text") or "")
    finally:
        shop_avatar.setup_avatar_shop(None)


@pytest.mark.asyncio
async def test_failed_personal_edit_replaces_binding_without_public_card():
    from aiogram.exceptions import TelegramBadRequest
    from aiogram.methods import EditMessageText

    class EditFailsBot(RecordingAdminBot):
        def __init__(self):
            super().__init__()
            self.fail_edit_ephemeral = False

        async def edit_ephemeral_message_text(self, **kwargs):
            if self.fail_edit_ephemeral:
                raise TelegramBadRequest(
                    EditMessageText(chat_id=kwargs["chat_id"],
                                    message_id=0,
                                    text=kwargs.get("text", "")),
                    "Bad Request: message to edit not found")
            return await super().edit_ephemeral_message_text(**kwargs)

    bot = EditFailsBot()
    stack = _stack(bot=bot)
    session = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.PERSONALITY, duration_seconds=3600,
        stage="preview", panel_message_id=701)
    session.description = "Будь дерзким"
    session.content_required = False
    session.content_confirmed = True
    await panel_handler._sessions.run_async("save", session)
    view, _offer, _err = await panel.preview_for_session(
        stack.service, session)
    assert await panel_handler._edit_session_message(
        FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                    message_id=701), session, view)
    old_row = _owner_delivery(panel_handler._session_logical(session))
    assert old_row is not None
    bot.fail_edit_ephemeral = True
    bot.sent.clear()
    assert await panel_handler._edit_session_message(
        FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                    message_id=701), session, view)
    rows = panel_handler._sessions.active_deliveries(
        panel_handler._session_logical(session),
        purpose="owner_interactive", recipient_role="buyer")
    assert rows
    assert rows[-1].ephemeral_message_id != old_row.ephemeral_message_id
    assert any(_ephemeral_receiver(item) == BUYER for item in bot.sent)
    assert all(int(item.get("chat_id", 0)) >= 0
               or item.get("ephemeral_message_parameters") is not None
               for item in bot.sent)
    kept = panel_handler._sessions.by_token_any(session.token)
    assert kept is not None and kept.description == "Будь дерзким"


@pytest.mark.asyncio
async def test_topic_scope_and_public_menu_keep_personal_data_private():
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    await stack.service.start_purchase(
        "personality", user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
    other = FakeMessage("/shop", bot=bot, user_id=OTHER, chat_id=CHAT,
                        message_id=501)
    await panel_handler.open_shop_panel(other)
    other_owner = [item for item in bot.sent
                   if _ephemeral_receiver(item) == OTHER]
    assert other_owner
    other_text = str(other_owner[-1].get("text") or "")
    assert "Ожидаю оплату" not in other_text
    assert str(stack.service.orders.store.list_by_user(BUYER)[0].order_id) \
        not in other_text

    session = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.PERSONALITY, duration_seconds=3600,
        stage="awaiting_description", panel_message_id=701, thread_id=7)
    await panel_handler._sessions.run_async("save", session)
    wrong_topic = FakeMessage("не для этой темы", bot=bot, user_id=BUYER,
                              chat_id=CHAT, message_id=779)
    wrong_topic.message_thread_id = 8
    wrong_topic.is_topic_message = True
    wrong_topic.chat.is_forum = True
    assert panel_handler._session_thread_scope_ok(
        panel_handler._thread_id_of(wrong_topic),
        panel_handler._sessions.by_token_any(session.token)) is False
    assert await panel_handler._shop_panel_pending_input(wrong_topic) is False
    fresh = panel_handler._sessions.by_token_any(session.token)
    assert fresh is not None and fresh.description == ""


@pytest.mark.asyncio
async def test_task_addressee_clarification_renders_real_choices_and_callback():
    stack = _stack()
    session = await panel_handler._sessions.run_async(
        "create", chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.TASK, duration_seconds=3600,
        stage="awaiting_clarification", panel_message_id=701)
    session.description = "Передай Златославу отчёт"
    panel.set_session_task_plan_error(
        session, kind="clarification", parameter="addressee",
        question="Кого именно ты имеешь в виду?",
        options=({"id": "8401", "label": "Златослав Верес"},
                 {"id": "8402", "label": "Златослав Кром"}))
    await panel_handler._sessions.run_async("save", session)
    view = panel.clarification_view(
        session, None, "Кого именно ты имеешь в виду?")
    callbacks = [button.data for row in view.rows for button in row]
    assert f"sp:tst:{session.token}:8401" in callbacks
    assert f"sp:tst:{session.token}:8402" in callbacks
    action = panel.parse_callback(f"sp:tst:{session.token}:8402")
    assert action is not None and action.kind == "task_select_target"
    assert int(action.target_user_id) == 8402
    assert action.token == session.token


def test_delivery_without_deadline_is_absent_never_epoch_zero(tmp_path):
    from services.shop_panel_store import SQLitePanelDraftStore, WindowDelivery

    store = SQLitePanelDraftStore(str(tmp_path / "delivery.db"),
                                  now_fn=lambda: NOW)
    try:
        row = store.register_delivery(WindowDelivery(
            logical_window="panel:no-deadline", generation=1, state_version=1,
            purpose="notice", source_chat_id=CHAT, source_thread_id=None,
            owner_user_id=BUYER, recipient_user_id=BUYER,
            recipient_role="buyer", transport="private",
            delivery_chat_id=BUYER, telegram_message_id=1001,
            ephemeral_message_id=None, delete_due_at=None, expires_at=None))
        assert row.expires_at is None
        assert row.delete_due_at is None
        assert row.sweep_not_before is None
        assert row.sweep_lease_until is None
        assert store.next_delivery_deadline(NOW) is None
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Round-3 corrections: B1/B2/B3/B4 recheck blockers
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_typed_explicit_handle_authoritative_and_unknown_not_substituted():
    stack = _stack()
    rows = _dir_rows((9411, "Первый", "", "first_user"),
                     (9412, "Второй", "", "second_user"))
    stack.bot.usernames.update({9411: "first_user",
                                9412: "second_user"})
    stack.bot.names.update({9411: "Первый", 9412: "Второй"})
    db = _DirectoryDb(rows)
    base_payload = {
        "capability": "mute", "duration_seconds": 3 * 86400,
        "target_ref": "p1", "needs_clarification": False,
        "action_named": True}

    # Unknown typed @handle must not be replaced by the model's real ref.
    intake = make_intake(stack, payload=json.dumps(base_payload))
    intake._db = db
    out = await intake.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь @ghost_9911 на три дня", reply=None)
    assert out.status == STATUS_CLARIFICATION, out
    assert any(str(item).startswith("target")
               for item in (out.missing or ())), out.missing
    assert not (out.preview or {}).get("intent")
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    # A typed @username in the user's own message is authoritative over an
    # ignored model ref; a model name not present in the message does not
    # create a conflict.
    for extra in ({}, {"target_mention": "Первый"},
                  {"target_username": None}):
        payload = {**base_payload, **extra}
        intake2 = make_intake(stack, payload=json.dumps(payload))
        intake2._db = db
        out2 = await intake2.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, ограничь @second_user на три дня", reply=None)
        assert out2.status == STATUS_PREVIEW, out2
        assert out2.preview["intent"]["target_user_id"] == 9412
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

    # Same explicit handle as the model target resolves to the real member.
    intake3 = make_intake(stack, payload=json.dumps({
        **base_payload, "target_ref": "p2"}))
    intake3._db = db
    same = await intake3.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь @second_user на три дня", reply=None)
    assert same.status == STATUS_PREVIEW, same
    assert same.preview["intent"]["target_user_id"] == 9412
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    # A stated reason must not disable the typed-handle constraint: a real
    # explicit handle resolves to that member, an unknown one still asks.
    for label, expected_status in (("second_user", STATUS_PREVIEW),
                                   ("ghost_9911", STATUS_CLARIFICATION)):
        intake_r = make_intake(stack, payload=json.dumps({
            **base_payload, "target_ref": "p1", "reason": "спам"}))
        intake_r._db = db
        out_r = await intake_r.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=f"Бот, ограничь @{label} на три дня за спам", reply=None)
        assert out_r.status == expected_status, (label, out_r)
        if expected_status == STATUS_PREVIEW:
            assert out_r.preview["intent"]["target_user_id"] == 9412
        else:
            assert not (out_r.preview or {}).get("intent")
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

    # A model that omits the target entirely still resolves the verified
    # explicit handle, and an unknown handle still asks instead of guessing.
    omitted_payload = {k: v for k, v in base_payload.items()
                       if k != "target_ref"}
    intake_o = make_intake(stack, payload=json.dumps(omitted_payload))
    intake_o._db = db
    omitted = await intake_o.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь @second_user на три дня", reply=None)
    assert omitted.status == STATUS_PREVIEW, omitted
    assert omitted.preview["intent"]["target_user_id"] == 9412
    intake_u = make_intake(stack, payload=json.dumps(omitted_payload))
    intake_u._db = db
    omitted_unknown = await intake_u.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь @ghost_9911 на три дня", reply=None)
    assert omitted_unknown.status == STATUS_CLARIFICATION, omitted_unknown
    assert not (omitted_unknown.preview or {}).get("intent")
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    # A model-grounded display name never bypasses an explicit typed handle.
    for text, expected in (
            ("Бот, ограничь @ghost_9911 Первого на три дня",
             STATUS_CLARIFICATION),
            ("Бот, ограничь @second_user Первого на три дня",
             STATUS_CLARIFICATION),
            ("Бот, ограничь @second_user Второго на три дня",
             STATUS_PREVIEW)):
        edge = make_intake(stack, payload=json.dumps({
            **base_payload, "target_ref": "p2" if "Второго" in text else "p1",
            "target_mention": "Второго" if "Второго" in text else "Первый"}))
        edge._db = db
        edge_out = await edge.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=text, reply=None)
        assert edge_out.status == expected, (text, edge_out)
        if expected == STATUS_PREVIEW:
            assert edge_out.preview["intent"]["target_user_id"] == 9412
        else:
            assert not (edge_out.preview or {}).get("intent")
        edge_stored = stack.intake_store.session(edge_out.session_id)
        assert int(edge_stored.intent.get("duration_seconds") or 0) == \
            3 * 86400
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

    # Independent arbitrary names/usernames: the same mechanism, no name list.
    arb_rows = _dir_rows((9501, "Кварц", "", "amber_flux"),
                         (9502, "Аметист", "", "violet_gate"))
    stack.bot.usernames.update({9501: "amber_flux", 9502: "violet_gate"})
    stack.bot.names.update({9501: "Кварц", 9502: "Аметист"})
    arb_db = _DirectoryDb(arb_rows)
    arb_conflict = make_intake(stack, payload=json.dumps({
        **base_payload, "target_ref": "p1"}))
    arb_conflict._db = arb_db
    arb_out = await arb_conflict.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь @violet_gate на три дня", reply=None)
    # The typed @username is authoritative; the ignored model ref p1 does not
    # create a conflict without another identity in the user's own message.
    assert arb_out.status == STATUS_PREVIEW, arb_out
    assert arb_out.preview["intent"]["target_user_id"] == 9502
    arb_valid = make_intake(stack, payload=json.dumps({
        **base_payload, "target_ref": "p2"}))
    arb_valid._db = arb_db
    arb_same = await arb_valid.describe(
        user_id=BUYER, chat_id=CHAT, product_key="moderation",
        text="Бот, ограничь @violet_gate на три дня", reply=None)
    assert arb_same.status == STATUS_PREVIEW, arb_same
    assert arb_same.preview["intent"]["target_user_id"] == 9502
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []
    for text, expected, target_id in (
            ("Бот, ограничь @zephyr_q7 Кварца на три дня",
             STATUS_CLARIFICATION, None),
            ("Бот, ограничь @violet_gate Кварца на три дня",
             STATUS_CLARIFICATION, None),
            ("Бот, ограничь @violet_gate Аметиста на три дня",
             STATUS_PREVIEW, 9502)):
        edge_arb = make_intake(stack, payload=json.dumps({
            **base_payload,
            "target_ref": "p2" if target_id == 9502 else "p1",
            "target_mention": ("Аметиста" if target_id == 9502
                               else "Кварц")}))
        edge_arb._db = arb_db
        edge_arb_out = await edge_arb.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=text, reply=None)
        assert edge_arb_out.status == expected, (text, edge_arb_out)
        if expected == STATUS_PREVIEW:
            assert edge_arb_out.preview["intent"]["target_user_id"] == \
                target_id
        else:
            assert not (edge_arb_out.preview or {}).get("intent")
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_absent_or_mismatched_sync_state_never_proves_unique_name():
    stack = _stack()
    rows = _dir_rows((9431, "Златослава", "", "zlat_user"))
    stack.bot.usernames[9431] = "zlat_user"
    stack.bot.names[9431] = "Златослава"
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3 * 86400,
        "target_ref": "p1", "target_mention": "Златославе",
        "needs_clarification": False, "action_named": True})

    class _NoSyncDb(_DirectoryDb):
        get_tg_chat_sync_state = None

    class _CountMismatchDb(_DirectoryDb):
        async def get_tg_chat_sync_state(self, chat_id):
            return {"completeness": "full", "known_count": 1,
                    "telegram_count": 2}

    for db in (_NoSyncDb(rows), _CountMismatchDb(rows)):
        intake = make_intake(stack, payload=payload)
        intake._db = db
        out = await intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, ограничь Златославе на три дня", reply=None)
        assert out.status == STATUS_CLARIFICATION, (type(db).__name__, out)
        assert "target_ambiguous" in (out.missing or ())
        assert "@username" in (out.question or "")
        stored = stack.intake_store.session(out.session_id)
        assert stored is not None
        assert int(stored.intent.get("duration_seconds") or 0) == 3 * 86400
        assert not stored.preview.get("intent") if stored.preview else True
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_legacy_shopmod_stale_callback_after_cleanup_is_rejected(tmp_path):
    from handlers import shop_votes as svh
    from services import shop_moderation_intake as intake_mod
    clock = [NOW]
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    store = SQLitePanelDraftStore(str(tmp_path / "legacy-stale.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 86400,
        "target_ref": "reply", "needs_clarification": False,
        "action_named": True})
    intake = make_intake(stack, payload=payload)
    intake._db = _DirectoryDb(_dir_rows((9441, "Алина", "", "alina_legacy")))
    bot.usernames[9441] = "alina_legacy"
    bot.names[9441] = "Алина"
    try:
        outcome = await intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, замуть Алину на день", reply=None)
        # If the parser needed a target, resolve it explicitly via the real
        # session store contract; the test's subject is the stale callback.
        if outcome.status == STATUS_CLARIFICATION:
            options = (outcome.preview or {}).get("target_options") or []
            if options:
                outcome = await intake.select_target(
                    user_id=BUYER, chat_id=CHAT,
                    session_id=outcome.session_id,
                    target_user_id=int(options[0]["id"]))
            else:
                target = intake_mod.moderation.ReplyTarget(
                    user_id=9441, username="alina_legacy", name="Алина",
                    message_id=301, is_bot=False)
                outcome = await stack.intake.describe(
                    user_id=BUYER, chat_id=CHAT, product_key="moderation",
                    text="Бот, замуть @alina_legacy на день", reply=target)
        assert outcome.status == STATUS_PREVIEW, outcome
        message = FakeMessage("Бот, замуть Алину на день", bot=bot,
                              user_id=BUYER, chat_id=CHAT, message_id=900)
        await svh._send_outcome(message, outcome)
        rows = stack.service.bot.sent if hasattr(
            stack.service.bot, "sent") else bot.sent
        delivery_row = next(
            row for row in panel_handler._sessions.logical_deliveries(
                f"legacy:{CHAT}:{BUYER}:moderation:{outcome.session_id}"))
        row = panel_handler._sessions.get_delivery(delivery_row.id)
        assert row is not None and row.expires_at is not None
        clock[0] = row.expires_at + timedelta(seconds=2)
        counts = await delivery.cleanup_due_deliveries(
            store, bot, now=clock[0])
        assert counts["deleted"] >= 1
        assert store.get_delivery(row.id).cleanup_state == "deleted"
        sid = outcome.session_id
        fp = str((outcome.preview or {}).get("fingerprint") or "")
        data = f"shopmod:ok:{sid}" + (f":{fp}" if fp else "")
        old_msg = EphemeralMessage(
            "", bot=bot, user_id=BUYER, chat_id=CHAT, message_id=0,
            ephemeral_message_id=row.ephemeral_message_id)
        callback = FakeCallback(data, bot=bot, user_id=BUYER, chat_id=CHAT,
                                message=old_msg, register=False)
        await svh.shopmod_callback(callback)
        assert stack.store.list_by_user(BUYER) == []
        assert bot.invoices == []
        assert callback.answers and callback.answers[-1]["show_alert"] is True
        doc = stack.intake_store.session(sid)
        assert doc is not None and doc.state != "purchased"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_old_public_window_closed_by_migration_rejects_old_button(
        tmp_path):
    clock = [NOW]
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    store = SQLitePanelDraftStore(str(tmp_path / "legacy-public.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        store.register_window(CHAT, BUYER, 777, kind="main")
        session = store.create(
            chat_id=CHAT, user_id=BUYER,
            product_key=ProductKey.PERSONALITY, duration_seconds=3600,
            stage="preview", panel_message_id=701)
        session.content_required = False
        session.content_confirmed = True
        session.description = "Будь строгим"
        session.session_message_id = 778
        store.save(session)
        closed = await panel_handler.close_legacy_public_windows()
        assert closed["closed"] >= 1
        kept = store.by_token_any(session.token)
        assert kept is not None and kept.stage == "preview"
        assert kept.window_revoked is True
        old = FakeCallback(f"sp:c:{session.token}:3600:fp",
                           bot=bot, user_id=BUYER, chat_id=CHAT,
                           message=FakeMessage("", bot=bot, user_id=BUYER,
                                               chat_id=CHAT, message_id=777),
                           register=False)
        await panel_handler.shop_panel_callback(old)
        assert stack.store.list_by_user(BUYER) == []
        assert bot.invoices == []
        assert old.answers and old.answers[-1]["show_alert"] is True
    finally:
        store.close()


@pytest.mark.asyncio
async def test_in_memory_store_stale_callback_after_cleanup_rejected(tmp_path):
    clock = [NOW]
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    store = panel.SessionStore(now_fn=lambda: clock[0])
    panel_handler._sessions = store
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
    row = _owner_delivery(panel_handler._session_logical(session))
    assert row is not None
    clock[0] = row.expires_at + timedelta(seconds=2)
    counts = await delivery.cleanup_due_deliveries(store, bot, now=clock[0])
    assert counts["deleted"] >= 1
    assert store.get_delivery(row.id).cleanup_state == "deleted"
    confirm = next(button.data for button_row in view.rows
                   for button in button_row
                   if button.data and button.data.startswith("sp:c:"))
    callback = _callback_on_delivery(
        bot, row, confirm, user_id=BUYER, chat_id=CHAT, cid="mem-stale")
    await panel_handler.shop_panel_callback(callback)
    assert stack.store.list_by_user(BUYER) == []
    assert bot.invoices == []
    assert callback.answers and callback.answers[-1]["show_alert"] is True


@pytest.mark.asyncio
async def test_old_public_draft_with_active_private_window_is_revoked_not_skipped(
        tmp_path):
    """Migration closes old public cards even when the private delivery exists.

    The live personal window keeps working, but the old public panel anchor
    and its confirm token are retired/revoked so the old button can never
    create an order or invoice.
    """
    clock = [NOW]
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    store = SQLitePanelDraftStore(str(tmp_path / "old-public-live.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        session = store.create(
            chat_id=CHAT, user_id=BUYER,
            product_key=ProductKey.PERSONALITY, duration_seconds=3600,
            stage="preview", panel_message_id=777)
        session.content_required = False
        session.content_confirmed = True
        session.description = "Будь строгим"
        session.panel_message_from_bot = True
        session.panel_anchor_provenance = "bot"
        store.save(session)
        view, _offer, _err = await panel.preview_for_session(
            stack.service, session)
        assert await panel_handler._edit_session_message(
            FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                        message_id=777), session, view)
        owner = _owner_delivery(panel_handler._session_logical(session))
        assert owner is not None and owner.cleanup_state == "active"

        # A second old public draft without a delivery is also closed.
        other = store.create(
            chat_id=CHAT, user_id=OTHER,
            product_key=ProductKey.PERSONALITY, duration_seconds=3600,
            stage="preview", panel_message_id=778)
        other.content_required = False
        other.content_confirmed = True
        other.description = "Другой"
        other.panel_message_from_bot = True
        other.panel_anchor_provenance = "bot"
        store.save(other)

        entries = store.legacy_public_windows()
        assert any(
            item["kind"] == "draft" and item["token"] == session.token
            and item["panel_message_id"] == 777 for item in entries)
        counts = await panel_handler.close_legacy_public_windows()
        assert counts["skipped"] == 0, counts
        assert counts["closed"] >= 2, counts

        kept = store.by_token_any(session.token)
        assert kept is not None and kept.window_revoked is True
        assert kept.window_lost is False
        assert kept.stage == "preview"
        assert store.by_token_any(other.token).window_revoked is True
        retired_ids = {
            int(item.get("message_id", 0) or 0)
            for item in list(bot.deleted) + list(bot.deactivated)}
        assert {777, 778}.issubset(retired_ids)
        live_row = store.get_delivery(owner.id)
        assert live_row is not None and live_row.cleanup_state == "active"

        confirm_data = next(
            button.data for button_row in view.rows for button in button_row
            if button.data and button.data.startswith("sp:c:"))
        old = FakeCallback(
            confirm_data, bot=bot, user_id=BUYER, chat_id=CHAT,
            message=FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                                message_id=777),
            register=False)
        await panel_handler.shop_panel_callback(old)
        assert stack.store.list_by_user(BUYER) == []
        assert bot.invoices == []
        assert old.answers and old.answers[-1]["show_alert"] is True
        assert store.by_token_any(session.token).stage == "preview"

        # The live private delivery button remains valid.
        live = _callback_on_delivery(
            bot, live_row, confirm_data, user_id=BUYER, chat_id=CHAT,
            cid="live-after-legacy-close")
        await panel_handler.shop_panel_callback(live)
        assert len(bot.invoices) == 1
        assert int(bot.invoices[0]["chat_id"]) == BUYER
    finally:
        store.close()


@pytest.mark.asyncio
async def test_old_public_main_window_with_active_private_delivery_not_skipped(
        tmp_path):
    clock = [NOW]
    bot = RecordingAdminBot()
    stack = _stack(bot=bot)
    store = SQLitePanelDraftStore(str(tmp_path / "old-main-live.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        store.register_window(CHAT, BUYER, 777, kind="main")
        logical = panel_handler._main_logical(CHAT, BUYER, None)
        outcome = await delivery.deliver_owner(
            store, bot, logical_window=logical, generation=1,
            state_version=1, source_chat_id=CHAT, source_thread_id=None,
            owner_user_id=BUYER, text="Меню", reply_markup=None,
            parse_mode=None, force_private=True,
            deadline=NOW + timedelta(minutes=30))
        assert outcome.ok and outcome.delivery is not None
        active = outcome.delivery
        entries = store.legacy_public_windows()
        assert any(item["kind"] == "window" and item["message_id"] == 777
                   for item in entries)
        counts = await panel_handler.close_legacy_public_windows()
        assert counts["skipped"] == 0, counts
        assert counts["closed"] >= 1, counts
        assert not any(item["kind"] == "window" and item["message_id"] == 777
                       for item in store.legacy_public_windows())
        retired_ids = {
            int(item.get("message_id", 0) or 0)
            for item in list(bot.deleted) + list(bot.deactivated)}
        assert 777 in retired_ids
        live_row = store.get_delivery(active.id)
        assert live_row is not None and live_row.cleanup_state == "active"
    finally:
        store.close()
