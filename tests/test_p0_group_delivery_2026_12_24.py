"""P0 2026-12-24 group delivery/privacy acceptance (amended owner TZ).

Covers Telegram-fake transport and one real aiogram Dispatcher/Update path:
group/topic personal menu uses ephemeral first, old private windows do not
intercept a new group request, private DM fallback is used only when group
ephemeral is technically unavailable, neutral fallback/retry is bound to the
initiator/chat/topic/session, unexpected public/wrong-recipient ephemeral
results are cleaned, and public group messages remain public.
"""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest
from aiogram import Dispatcher
from aiogram.types import Chat, Message, Update, User

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services import shop_window_delivery as delivery
from services.shop_panel_store import SQLitePanelDraftStore, WindowDelivery
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeCallback,
    FakeMessage,
)
from tests.test_shop_private_windows_2026_12_23 import (
    OTHER,
    RecordingAdminBot,
    _ephemeral_id,
    _ephemeral_receiver,
    _stack as _private_stack,
)

ADMIN = 9999
TOPIC = 7


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    panel_handler.shop_panel_router._parent_router = None
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    panel_handler.shop_panel_router._parent_router = None
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _private_rows(bot):
    return [item for item in bot.sent
            if item.get("ephemeral_message_parameters") is None
            and int(item.get("chat_id", 0) or 0) > 0]


def _ephemeral_rows(bot):
    return [item for item in bot.sent
            if item.get("ephemeral_message_parameters") is not None]


def _public_rows(bot):
    return [item for item in bot.sent
            if item.get("ephemeral_message_parameters") is None
            and int(item.get("chat_id", 0) or 0) < 0]


def _topic_message(text, *, message_id, user_id=BUYER, thread=TOPIC):
    message = FakeMessage(text, bot=None, user_id=user_id, chat_id=CHAT,
                          message_id=message_id)
    message.chat.is_forum = True
    message.message_thread_id = int(thread)
    message.is_topic_message = True
    return message


def _seed_private_window(*, chat_id=CHAT, thread=TOPIC, message_id=555,
                         logical=None):
    store = panel_handler._sessions
    row = store.register_delivery(WindowDelivery(
        logical_window=(logical or panel_handler._main_logical(
            chat_id, BUYER, thread)),
        generation=1, state_version=1, purpose="owner_interactive",
        source_chat_id=int(chat_id), source_thread_id=thread,
        owner_user_id=BUYER, recipient_user_id=BUYER,
        recipient_role="buyer", transport="private",
        delivery_chat_id=BUYER, telegram_message_id=int(message_id),
        expires_at=panel_handler._store_now() + timedelta(minutes=30),
        delete_due_at=panel_handler._store_now() + timedelta(minutes=30),
        cleanup_state="active"))
    return row


@pytest.mark.asyncio
async def test_group_topic_menu_is_ephemeral_and_does_not_edit_old_private_window():
    bot = RecordingAdminBot()
    stack = _private_stack(bot=bot)
    old = _seed_private_window()
    message = _topic_message("/shop", message_id=601)
    message.bot = bot
    await panel_handler.open_shop_panel(message)

    assert _private_rows(bot) == []
    assert all(int(item.get("message_id", 0) or 0) != 555
               for item in bot.edited)
    owner = [item for item in _ephemeral_rows(bot)
             if _ephemeral_receiver(item) == BUYER]
    assert owner
    assert int(owner[-1]["chat_id"]) == CHAT
    assert int(owner[-1]["message_thread_id"]) == TOPIC
    assert owner[-1].get("reply_markup") is not None
    observer = [item for item in _ephemeral_rows(bot)
                if _ephemeral_receiver(item) == ADMIN]
    assert observer and all(item.get("reply_markup") is None
                            for item in observer)
    assert _private_rows(bot) == []
    # Old private binding stays untouched (not edited, not used for the request).
    stored = panel_handler._sessions.get_delivery(old.id)
    assert stored is not None and stored.cleanup_state == "active"
    assert stored.transport == "private"


@pytest.mark.asyncio
async def test_ephemeral_edit_failure_replaces_in_group_without_dm():
    class FailingEditBot(RecordingAdminBot):
        def __init__(self):
            super().__init__()
            self.fail_ephemeral_edit = False
            self.edit_attempts = 0

        async def edit_ephemeral_message_text(self, **kwargs):
            self.edit_attempts += 1
            if self.fail_ephemeral_edit:
                raise RuntimeError("Bad Request: message to edit not found")
            return await super().edit_ephemeral_message_text(**kwargs)

    bot = FailingEditBot()
    stack = _private_stack(bot=bot)
    first = _topic_message("/shop", message_id=611)
    first.bot = bot
    await panel_handler.open_shop_panel(first)
    assert len([i for i in _ephemeral_rows(bot)
                if _ephemeral_receiver(i) == BUYER]) == 1
    before_private = len(_private_rows(bot))
    bot.fail_ephemeral_edit = True
    second = _topic_message("/shop", message_id=612)
    second.bot = bot
    await panel_handler.open_shop_panel(second)
    assert bot.edit_attempts >= 1
    # Replacement happened in the same group/topic; no private DM fallback
    # merely because the old ephemeral edit failed.
    assert len([i for i in _ephemeral_rows(bot)
                if _ephemeral_receiver(i) == BUYER]) == 2
    assert len(_private_rows(bot)) == before_private
    assert all(int(i.get("chat_id", 0)) == CHAT
               for i in _ephemeral_rows(bot)
               if _ephemeral_receiver(i) == BUYER)
    assert all(int(i.get("message_thread_id", 0)) == TOPIC
               for i in _ephemeral_rows(bot)
               if _ephemeral_receiver(i) == BUYER)
    # Re-opening the view after ephemeral expiry creates no order/invoice/vote.
    assert stack.store.list_by_user(BUYER) == []
    assert bot.invoices == []


@pytest.mark.asyncio
async def test_non_admin_group_menu_falls_back_to_dm_per_amendment():
    bot = RecordingAdminBot(bot_admin=False, fail_private=False)
    stack = _private_stack(bot=bot)
    message = _topic_message("/shop", message_id=621)
    message.bot = bot
    await panel_handler.open_shop_panel(message)
    assert _ephemeral_rows(bot) == []
    private = _private_rows(bot)
    assert len(private) == 1 and int(private[0]["chat_id"]) == BUYER
    assert _public_rows(bot) == []


@pytest.mark.asyncio
async def test_neutral_fallback_retry_ephemeral_and_foreign_click_isolated():
    bot = RecordingAdminBot(bot_admin=False, fail_private=True)
    stack = _private_stack(bot=bot)
    message = _topic_message("/shop", message_id=631)
    message.bot = bot
    await panel_handler.open_shop_panel(message)
    assert _ephemeral_rows(bot) == [] and _private_rows(bot) == []
    public = _public_rows(bot)
    assert len(public) == 1
    hint = public[0]
    assert int(hint["chat_id"]) == CHAT
    assert int(hint["message_thread_id"]) == TOPIC
    assert int(hint["reply_to_message_id"]) == 631
    assert "Не получилось открыть меню здесь" in hint["text"]
    for leak in ("★", "заказ", "sp:c:", "Алина", "Кик"):
        assert leak not in hint["text"]
    buttons = [b for row in hint["reply_markup"].inline_keyboard for b in row]
    assert [b.text for b in buttons] == ["Открыть меню"]
    data = buttons[0].callback_data
    assert data.startswith("sp:open:")
    token = data.split(":", 2)[2]
    link = await delivery.lookup_link(panel_handler._sessions, token)
    assert link is not None
    assert link.owner_user_id == BUYER
    assert link.source_chat_id == CHAT
    assert link.source_thread_id == TOPIC

    # Foreign click cannot open the initiator's session or send anything.
    before = len(bot.sent)
    foreign_msg = FakeMessage("", bot=bot, user_id=OTHER, chat_id=CHAT,
                              message_id=999)
    foreign_msg.chat.is_forum = True
    foreign_msg.message_thread_id = TOPIC
    foreign_msg.is_topic_message = True
    foreign_cb = FakeCallback(data, bot=bot, user_id=OTHER, chat_id=CHAT,
                              message=foreign_msg, register=False)
    await panel_handler.shop_panel_callback(foreign_cb)
    assert len(bot.sent) == before
    assert foreign_cb.answers and foreign_cb.answers[-1]["show_alert"] is True

    # Owner retry click reopens in the group/topic through callback ephemeral.
    owner_msg = FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                            message_id=999)
    owner_msg.chat.is_forum = True
    owner_msg.message_thread_id = TOPIC
    owner_msg.is_topic_message = True
    owner_cb = FakeCallback(data, bot=bot, user_id=BUYER, chat_id=CHAT,
                            message=owner_msg, register=False)
    owner_cb.id = "cb-retry-owner"
    await panel_handler.shop_panel_callback(owner_cb)
    owner = [item for item in _ephemeral_rows(bot)
             if _ephemeral_receiver(item) == BUYER]
    assert owner
    assert _ephemeral_id(owner[-1]) == "cb-retry-owner"
    assert _private_rows(bot) == []
    assert owner_cb.answers


@pytest.mark.asyncio
async def test_transport_unsupported_uses_dm_or_url_neutral_without_personal_leak():
    bot = RecordingAdminBot(fail_private=False)
    bot.supports_ephemeral = False
    stack = _private_stack(bot=bot)
    message = _topic_message("/shop", message_id=641)
    message.bot = bot
    await panel_handler.open_shop_panel(message)
    assert _ephemeral_rows(bot) == []
    assert len(_private_rows(bot)) == 1
    assert _public_rows(bot) == []

    bot2 = RecordingAdminBot(fail_private=True)
    bot2.supports_ephemeral = False
    _private_stack(bot=bot2)
    message2 = _topic_message("/shop", message_id=642)
    message2.bot = bot2
    await panel_handler.open_shop_panel(message2)
    assert _ephemeral_rows(bot2) == [] and _private_rows(bot2) == []
    public = _public_rows(bot2)
    assert len(public) == 1
    hint = public[0]
    assert "Не получилось открыть меню здесь" in hint["text"]
    buttons = [b for row in hint["reply_markup"].inline_keyboard for b in row]
    assert buttons[0].text == "Открыть меню"
    assert buttons[0].url.endswith("?start=shop")
    assert "start=shop_" not in buttons[0].url
    for leak in ("Личность", "★", "заказ", "sp:c:"):
        assert leak not in hint["text"]


@pytest.mark.asyncio
async def test_unexpected_public_ephemeral_is_cleaned_and_no_dm_is_sent():
    class PublicLeakBot(RecordingAdminBot):
        async def send_message(self, **kwargs):
            self.sent.append(dict(kwargs))
            return SimpleNamespace(message_id=777)

    bot = PublicLeakBot()
    stack = _private_stack(bot=bot)
    message = _topic_message("/shop", message_id=651)
    message.bot = bot
    await panel_handler.open_shop_panel(message)
    assert _private_rows(bot) == []
    assert any(int(item.get("chat_id", 0)) == CHAT
               and int(item.get("message_id", 0)) == 777
               for item in bot.deleted_ordinary)
    assert any(item.get("message_id") == 777
               for item in bot.deactivated)
    public = _public_rows(bot)
    assert len(public) == 1
    assert public[0]["text"] == "Не получилось открыть меню здесь."
    assert "Личность" not in public[0]["text"]


@pytest.mark.asyncio
async def test_wrong_receiver_ephemeral_is_cleaned_and_no_dm_is_sent():
    class WrongReceiverBot(RecordingAdminBot):
        async def send_message(self, **kwargs):
            eph = kwargs.get("ephemeral_message_parameters")
            if eph is not None:
                self.sent.append(dict(kwargs))
                return SimpleNamespace(
                    message_id=0, ephemeral_message_id=888,
                    receiver_user=SimpleNamespace(id=OTHER, is_bot=False),
                    chat=SimpleNamespace(id=CHAT, type="supergroup"),
                    message_thread_id=kwargs.get("message_thread_id"))
            return await super().send_message(**kwargs)

    bot = WrongReceiverBot()
    stack = _private_stack(bot=bot)
    message = _topic_message("/shop", message_id=661)
    message.bot = bot
    await panel_handler.open_shop_panel(message)
    assert _private_rows(bot) == []
    assert any(int(item.get("receiver_user_id", 0)) == OTHER
               and int(item.get("ephemeral_message_id", 0)) == 888
               for item in bot.deleted)
    public = _public_rows(bot)
    assert len(public) == 1
    assert public[0]["text"] == "Не получилось открыть меню здесь."


@pytest.mark.asyncio
async def test_wrong_topic_ephemeral_is_cleaned_and_no_dm_is_sent():
    class WrongTopicBot(RecordingAdminBot):
        async def send_message(self, **kwargs):
            eph = kwargs.get("ephemeral_message_parameters")
            if eph is not None:
                self.sent.append(dict(kwargs))
                receiver = getattr(eph, "receiver_user_id", None)
                if receiver is None and isinstance(eph, dict):
                    receiver = eph.get("receiver_user_id")
                return SimpleNamespace(
                    message_id=0, ephemeral_message_id=889,
                    receiver_user=SimpleNamespace(id=int(receiver or 0),
                                                  is_bot=False),
                    chat=SimpleNamespace(id=CHAT, type="supergroup"),
                    message_thread_id=TOPIC + 1)
            return await super().send_message(**kwargs)

    bot = WrongTopicBot()
    stack = _private_stack(bot=bot)
    message = _topic_message("/shop", message_id=665)
    message.bot = bot
    await panel_handler.open_shop_panel(message)
    assert _private_rows(bot) == []
    assert any(int(item.get("receiver_user_id", 0)) == BUYER
               and int(item.get("ephemeral_message_id", 0)) == 889
               for item in bot.deleted)
    public = _public_rows(bot)
    assert len(public) == 1
    assert public[0]["text"] == "Не получилось открыть меню здесь."


@pytest.mark.asyncio
async def test_restart_keeps_ephemeral_binding_and_ignores_old_private(tmp_path):
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "p0.db"),
                                  now_fn=lambda: clock[0])
    bot = RecordingAdminBot()
    stack = _private_stack(bot=bot)
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        old = store.register_delivery(WindowDelivery(
            logical_window=panel_handler._main_logical(CHAT, BUYER, TOPIC),
            generation=1, state_version=1, purpose="owner_interactive",
            source_chat_id=CHAT, source_thread_id=TOPIC,
            owner_user_id=BUYER, recipient_user_id=BUYER,
            recipient_role="buyer", transport="private",
            delivery_chat_id=BUYER, telegram_message_id=555,
            expires_at=NOW + timedelta(minutes=30),
            delete_due_at=NOW + timedelta(minutes=30),
            cleanup_state="active"))
        first = _topic_message("/shop", message_id=671)
        first.bot = bot
        await panel_handler.open_shop_panel(first)
        owner_row = next(row for row in store.active_deliveries(
            panel_handler._main_logical(CHAT, BUYER, TOPIC),
            purpose="owner_interactive", recipient_role="buyer")
            if row.transport == "ephemeral")
        ephemeral_id = owner_row.ephemeral_message_id
        store.close()

        store2 = SQLitePanelDraftStore(str(tmp_path / "p0.db"),
                                       now_fn=lambda: clock[0])
        panel_handler.setup_shop_panel(stack.service, store=store2)
        try:
            second = _topic_message("/shop", message_id=672)
            second.bot = bot
            await panel_handler.open_shop_panel(second)
            assert _private_rows(bot) == []
            assert not any(int(e.get("message_id", 0) or 0) == 555
                           for e in bot.edited)
            edits = [e for e in bot.edited
                     if int(e.get("ephemeral_message_id", 0) or 0)
                     == int(ephemeral_id)]
            assert edits
            restored = store2.get_delivery(owner_row.id)
            assert restored is not None and restored.cleanup_state == "active"
            assert store2.get_delivery(old.id).cleanup_state == "active"
        finally:
            store2.close()
    finally:
        try:
            store.close()
        except Exception:
            pass


@pytest.mark.asyncio
async def test_group_ephemeral_reply_continuation_uses_ephemeral_prompt_id():
    bot = RecordingAdminBot()
    stack = _private_stack(bot=bot)
    seen = {}
    prompt = {}

    async def set_prompt(session_id, message_id):
        prompt[session_id] = int(message_id)

    class IntakeStub:
        async def set_prompt_message(self, session_id, message_id):
            await set_prompt(session_id, message_id)

        async def continue_reply(self, **kwargs):
            seen.update(kwargs)
            return SimpleNamespace(
                status=shop_votes_handler.STATUS_CLARIFICATION,
                session_id="mod-1", revision=3, text="",
                question="На какой срок?", preview={}, missing=())

        async def refresh_preview(self, **_kwargs):
            return None

        async def confirm(self, **_kwargs):
            return None

        async def cancel(self, **_kwargs):
            return None

    shop_votes_handler.setup_shop_votes(intake=IntakeStub(), lifecycle=None)
    message = _topic_message("Бот, кикни @someone", message_id=681)
    message.bot = bot
    outcome = SimpleNamespace(
        status=shop_votes_handler.STATUS_CLARIFICATION,
        session_id="mod-1", revision=2, text="",
        question="Какой срок?",
        preview={"action_options": [{"id": "kick", "label": "Кик"}]},
        missing=())
    await shop_votes_handler._send_outcome(message, outcome)
    owner = [item for item in _ephemeral_rows(bot)
             if _ephemeral_receiver(item) == BUYER]
    assert owner and owner[-1].get("reply_markup") is not None
    ephemeral_id = int((await _owner_row_ephemeral_id()))
    assert prompt.get("mod-1") == ephemeral_id
    reply_msg = _topic_message("на 1 день", message_id=682)
    reply_msg.bot = bot
    reply_msg.reply_to_message = SimpleNamespace(
        message_id=0, ephemeral_message_id=ephemeral_id,
        from_user=SimpleNamespace(id=bot.id, is_bot=True, username="bot"))
    await shop_votes_handler.shop_vote_message(reply_msg)
    assert seen.get("prompt_message_id") == ephemeral_id
    assert seen.get("chat_id") == CHAT
    assert seen.get("user_id") == BUYER


async def _owner_row_ephemeral_id():
    logical = f"legacy:{CHAT}:{BUYER}:moderation:mod-1"
    rows = panel_handler._sessions.active_deliveries(
        logical, purpose="owner_interactive", recipient_role="buyer")
    assert rows
    return rows[-1].ephemeral_message_id


@pytest.mark.asyncio
async def test_ephemeral_capability_uses_installed_models_not_version_gate(
        monkeypatch):
    import aiogram
    from aiogram.methods import SendMessage
    from aiogram.types import EphemeralMessageParameters

    class SurfaceBot:
        async def send_message(self, **kwargs):
            return None

        async def edit_ephemeral_message_text(self, **kwargs):
            return True

        async def delete_ephemeral_message(self, **kwargs):
            return True

    monkeypatch.setattr(aiogram, "__version__", "3.31.0")
    assert delivery._ephemeral_supported(SurfaceBot()) is True
    assert "ephemeral_message_parameters" in SendMessage.model_fields
    assert "receiver_user_id" in EphemeralMessageParameters.model_fields
    missing = SimpleNamespace(send_message=lambda **k: None)
    assert delivery._ephemeral_supported(missing) is False
    explicit = SimpleNamespace(supports_ephemeral=False,
                               send_message=lambda **k: None,
                               edit_ephemeral_message_text=lambda **k: None,
                               delete_ephemeral_message=lambda **k: None)
    assert delivery._ephemeral_supported(explicit) is False


@pytest.mark.asyncio
async def test_neutral_fallback_retry_reopens_same_moderation_state():
    bot = RecordingAdminBot(bot_admin=False, fail_private=True)
    stack = _private_stack(bot=bot)
    state = {"status": shop_votes_handler.STATUS_CLARIFICATION,
             "session_id": "mod-retry", "revision": 4,
             "text": "", "question": "На какой срок?",
             "preview": {"action_options": [{"id": "kick",
                                              "label": "Кик"}]},
             "missing": ()}

    class IntakeStub:
        async def set_prompt_message(self, session_id, message_id):
            return None

        async def continue_reply(self, **_kwargs):
            return None

        async def refresh_preview(self, **_kwargs):
            return None

        async def confirm(self, **_kwargs):
            return None

        async def cancel(self, **_kwargs):
            return None

        def session_view(self, *, user_id, chat_id, session_id):
            assert int(user_id) == BUYER and int(chat_id) == CHAT
            assert session_id == "mod-retry"
            return SimpleNamespace(**state)

    intake = IntakeStub()
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    original = shop_votes_handler._send_outcome

    async def fake_outcome(target, outcome):
        # Let the real outcome renderer run against the callback target.
        return await original(target, outcome)

    shop_votes_handler._send_outcome = fake_outcome
    try:
        message = _topic_message("Бот, кикни @someone", message_id=691)
        message.bot = bot
        await shop_votes_handler._send_outcome(
            message, SimpleNamespace(**state))
        public = _public_rows(bot)
        assert len(public) == 1
        buttons = [b for row in public[0]["reply_markup"].inline_keyboard
                   for b in row]
        data = buttons[0].callback_data
        assert data.startswith("sp:open:")
        link = await delivery.lookup_link(
            panel_handler._sessions, data.split(":", 2)[2])
        assert link is not None and link.session_token == "intake:mod-retry"
        before_ephemeral = len(_ephemeral_rows(bot))
        owner_msg = FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                                message_id=998)
        owner_msg.chat.is_forum = True
        owner_msg.message_thread_id = TOPIC
        owner_msg.is_topic_message = True
        cb = FakeCallback(data, bot=bot, user_id=BUYER, chat_id=CHAT,
                          message=owner_msg, register=False)
        cb.id = "cb-intake-retry"
        await panel_handler.shop_panel_callback(cb)
        owner = [item for item in _ephemeral_rows(bot)
                 if _ephemeral_receiver(item) == BUYER]
        assert len(owner) == before_ephemeral + 1
        assert _ephemeral_id(owner[-1]) == "cb-intake-retry"
        assert _private_rows(bot) == []
        assert cb.answers
    finally:
        shop_votes_handler._send_outcome = original


@pytest.mark.asyncio
async def test_real_dispatcher_update_group_topic_with_old_private_window(
        tmp_path, monkeypatch):
    """One real aiogram Dispatcher/Update path with the shared fake Telegram."""
    from tests.test_shop_acceptance_virtual_e2e import (
        DEFAULT_BUYER,
        DEFAULT_CHAT,
        _panel_dispatcher,
        make_stack,
    )

    stack = await make_stack(tmp_path)
    panel_handler.setup_shop_panel(stack.service)
    dispatcher = _panel_dispatcher()
    try:
        old = _seed_private_window(
            chat_id=DEFAULT_CHAT, thread=TOPIC, message_id=555)
        now = stack.now
        msg = Message(
            message_id=701, date=now,
            chat=Chat(id=DEFAULT_CHAT, type="supergroup", title="Тестовая",
                      is_forum=True),
            from_user=User(id=DEFAULT_BUYER, is_bot=False, first_name="U"),
            message_thread_id=TOPIC, is_topic_message=True, text="/shop")
        await dispatcher.feed_update(
            stack.bot, Update(update_id=701, message=msg))
        buyer_ephemeral = [
            item for item in stack.session.ephemeral_messages
            if int(item.get("receiver_user_id") or 0) == DEFAULT_BUYER]
        assert len(buyer_ephemeral) == 1
        assert int(buyer_ephemeral[0]["chat_id"]) == DEFAULT_CHAT
        assert int(buyer_ephemeral[0].get("message_thread_id") or 0) == TOPIC
        assert stack.session.messages == []
        assert not [e for e in stack.session.edited_messages
                    if int(e.get("message_id") or 0) == 555]
        assert not [e for e in stack.session.edited_messages
                    if int(e.get("receiver_user_id") or 0) == DEFAULT_BUYER
                    and int(e.get("message_id") or 0) == 0
                    and int(e.get("chat_id") or 0) == DEFAULT_BUYER]
        stored = panel_handler._sessions.get_delivery(old.id)
        assert stored is not None and stored.cleanup_state == "active"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_private_window_under_group_is_inert_and_same_scope_cleanup_works():
    """A private DM delivery id stored under a group main window never retires
    an ordinary group message; the same id stays retirable in private scope."""
    bot = RecordingAdminBot()
    _private_stack(bot=bot)
    old = _seed_private_window(message_id=555)
    panel_handler._sessions.register_window(
        CHAT, BUYER, 555, kind="main", thread_id=TOPIC)
    legacy = panel_handler._sessions.window(
        CHAT, BUYER, kind="main", thread_id=TOPIC)
    assert legacy is not None and int(legacy.message_id) == 555

    first = _topic_message("/shop", message_id=601)
    first.bot = bot
    await panel_handler.open_shop_panel(first)
    owner = [item for item in _ephemeral_rows(bot)
             if _ephemeral_receiver(item) == BUYER]
    assert owner and int(owner[-1]["chat_id"]) == CHAT
    assert owner[-1].get("reply_markup") is not None

    def _group_actions():
        return (
            [e for e in bot.edited
             if int(e.get("chat_id", 0) or 0) == CHAT
             and int(e.get("message_id", 0) or 0) == 555],
            [e for e in bot.deactivated
             if int(e.get("chat_id", 0) or 0) == CHAT
             and int(e.get("message_id", 0) or 0) == 555],
            [e for e in bot.deleted_ordinary
             if int(e.get("chat_id", 0) or 0) == CHAT
             and int(e.get("message_id", 0) or 0) == 555],
        )
    assert _group_actions() == ([], [], [])
    assert panel_handler._sessions.get_delivery(old.id).cleanup_state == "active"
    stored_window = panel_handler._sessions.window(
        CHAT, BUYER, kind="main", thread_id=TOPIC)
    assert stored_window is not None
    assert int(stored_window.message_id) == 555

    # A repeated group request also leaves the stale pointer inert.
    bot.edited.clear()
    bot.deactivated.clear()
    bot.deleted_ordinary.clear()
    second = _topic_message("/shop", message_id=602)
    second.bot = bot
    await panel_handler.open_shop_panel(second)
    assert _group_actions() == ([], [], [])
    assert panel_handler._sessions.get_delivery(old.id).cleanup_state == "active"

    # Same-scope private cleanup is still allowed to retire id 555 in DM.
    await panel_handler._retire_old_message(bot, BUYER, 555)
    assert {"chat_id": BUYER, "message_id": 555} in bot.deleted_ordinary
    assert not [e for e in bot.deleted_ordinary
                if int(e.get("chat_id", 0) or 0) == CHAT
                and int(e.get("message_id", 0) or 0) == 555]


@pytest.mark.asyncio
async def test_legacy_private_session_message_id_is_inert_in_group():
    """A legacy private draft pointer under a group scope is not deleted or
    keyboard-neutralized in the group even after its private delivery row was
    cleaned; its private binding remains recorded as scope evidence."""
    bot = RecordingAdminBot()
    _private_stack(bot=bot)
    old = _seed_private_window(message_id=556)
    panel_handler._sessions.update_delivery(old.id, cleanup_state="deleted")
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.MODERATION,
        duration_seconds=3600, stage="preview",
        panel_message_id=556, panel_message_from_bot=True, thread_id=TOPIC)
    session.session_message_id = 556
    panel_handler._sessions.save(session)

    counts = await panel_handler.close_legacy_public_windows()
    assert counts["skipped"] >= 1
    assert not any(
        int(e.get("chat_id", 0) or 0) == CHAT
        and int(e.get("message_id", 0) or 0) == 556
        for e in (*bot.edited, *bot.deactivated, *bot.deleted_ordinary))
    # Direct session-surface closure uses the same guard.
    await panel_handler._close_session_surface(bot, session)
    assert not any(
        int(e.get("chat_id", 0) or 0) == CHAT
        and int(e.get("message_id", 0) or 0) == 556
        for e in (*bot.edited, *bot.deactivated, *bot.deleted_ordinary))


@pytest.mark.asyncio
async def test_same_scope_legacy_group_window_and_session_cleanup_still_works():
    bot = RecordingAdminBot()
    _private_stack(bot=bot)
    panel_handler._sessions.register_window(
        CHAT, BUYER, 559, kind="main", thread_id=TOPIC)
    session = panel_handler._sessions.create(
        chat_id=CHAT, user_id=OTHER, product_key=ProductKey.MODERATION,
        duration_seconds=3600, stage="preview",
        panel_message_id=558, panel_message_from_bot=True, thread_id=TOPIC)
    session.session_message_id = 558
    panel_handler._sessions.save(session)

    counts = await panel_handler.close_legacy_public_windows()
    assert counts["closed"] >= 2
    deleted = {(int(e["chat_id"]), int(e["message_id"]))
               for e in bot.deleted_ordinary}
    assert (CHAT, 559) in deleted
    assert (CHAT, 558) in deleted


@pytest.mark.asyncio
async def test_sweep_skips_conflicting_legacy_group_pointer_and_keeps_private_delivery():
    bot = RecordingAdminBot()
    _private_stack(bot=bot)
    old = _seed_private_window(message_id=557)
    panel_handler._sessions.register_window(
        CHAT, BUYER, 557, kind="main", thread_id=TOPIC)
    result = await panel_handler._sweep_shop_windows_impl(
        now=panel_handler._store_now() + timedelta(minutes=3))
    assert result["skipped"] >= 1
    assert not any(
        int(e.get("chat_id", 0) or 0) == CHAT
        and int(e.get("message_id", 0) or 0) == 557
        for e in (*bot.edited, *bot.deactivated, *bot.deleted_ordinary))
    assert panel_handler._sessions.get_delivery(old.id).cleanup_state == "active"
    assert panel_handler._sessions.window(
        CHAT, BUYER, kind="main", thread_id=TOPIC) is None
