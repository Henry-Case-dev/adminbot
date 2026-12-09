"""Floating Shop Window + owner isolation + cleanup acceptance (A–M).

A stateful virtual Telegram is used: every send/edit/delete mutates an actual
message record, so assertions are about message existence, owner, keyboard,
order and deletion — not SQLite counters.  Message ids come from one sequence
(commands and bot sends interleave like a real chat).
"""
from __future__ import annotations

import asyncio
from datetime import timedelta
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.shop_execution import ShopEffectRegistry
from services.shop_panel_store import SQLitePanelDraftStore
from tests.test_shop_panel import (
    CHAT,
    BUYER,
    NOW,
    OTHER,
    FakeBot,
    FakeCallback,
    add_effect,
    flat_data,
    make_stack,
    settings_values,
)


class Retryable(Exception):
    def __init__(self, retry_after=0):
        super().__init__("FloodWait")
        self.retry_after = retry_after


class StatefulMessage:
    def __init__(self, bot, chat_id, message_id, text="", *, thread_id=None,
                 from_user=None):
        self.bot = bot
        self.chat = SimpleNamespace(id=int(chat_id), type="supergroup",
                                    title="Виртуальная беседа")
        self.message_id = int(message_id)
        self.message_thread_id = thread_id
        self.text = text
        self.from_user = from_user or bot.bot_user
        self.answers: list = []
        self.edited: list = []
        self.deleted = False
        self.reply_markup = None

    async def edit_text(self, text, **kwargs):
        await self.bot.edit_message_text(chat_id=self.chat.id,
                                         message_id=self.message_id,
                                         text=text, **kwargs)
        self.edited.append((text, kwargs))
        return True

    async def answer(self, text, **kwargs):
        thread = kwargs.pop("message_thread_id", self.message_thread_id)
        sent = await self.bot.send_message(chat_id=self.chat.id, text=text,
                                           message_thread_id=thread, **kwargs)
        self.answers.append((text, kwargs))
        return sent

    async def delete(self):
        await self.bot.delete_message(chat_id=self.chat.id,
                                      message_id=self.message_id)
        self.deleted = True
        return True


class StatefulBot(FakeBot):
    def __init__(self):
        super().__init__()
        self.messages: dict[int, StatefulMessage] = {}
        self.order: list[int] = []
        self.fail_edit_ids: set[int] = set()
        self.retry_delete_ids: set[int] = set()
        self.fail_send_count = 0
        self.deactivated: list = []
        self.bot_user = SimpleNamespace(id=self.id, is_bot=True,
                                        username="permsoc_bot",
                                        first_name=self.character_name)

    async def send_message(self, **kwargs):
        if self.fail_send_count > 0:
            self.fail_send_count -= 1
            raise RuntimeError("send failed")
        mid = self._message_id()
        record = StatefulMessage(
            self, int(kwargs.get("chat_id")), mid, kwargs.get("text", ""),
            thread_id=kwargs.get("message_thread_id"))
        record.reply_markup = kwargs.get("reply_markup")
        self.messages[mid] = record
        self.order.append(mid)
        self.sent.append(dict(kwargs))
        return record

    async def edit_message_text(self, **kwargs):
        mid = int(kwargs.get("message_id"))
        if mid in self.fail_edit_ids:
            raise RuntimeError("message can't be edited")
        record = self.messages.get(mid)
        if record is None or record.deleted:
            raise RuntimeError("message not found")
        record.text = kwargs.get("text", record.text)
        if "reply_markup" in kwargs:
            record.reply_markup = kwargs.get("reply_markup")
        self.edited.append(dict(kwargs))
        return True

    async def edit_message_reply_markup(self, **kwargs):
        mid = int(kwargs.get("message_id"))
        record = self.messages.get(mid)
        if record is not None and not record.deleted:
            record.reply_markup = kwargs.get("reply_markup")
        self.deactivated.append(dict(kwargs))
        return True

    async def delete_message(self, *, chat_id, message_id):
        mid = int(message_id)
        if mid in self.retry_delete_ids:
            raise Retryable(0)
        record = self.messages.get(mid)
        if record is not None:
            record.deleted = True
        self.deleted.append((int(chat_id), mid))
        return True


def _user(uid):
    return SimpleNamespace(id=int(uid), username=f"user{uid}",
                           first_name=f"У{uid}", last_name="", is_bot=False)


def _new_message(bot, uid, text, *, thread_id=None):
    mid = bot._message_id()
    msg = StatefulMessage(bot, CHAT, mid, text, thread_id=thread_id,
                          from_user=_user(uid))
    bot.messages[mid] = msg
    bot.order.append(mid)
    return msg


def _incoming(bot, uid, text, *, thread_id=None):
    msg = _new_message(bot, uid, text, thread_id=thread_id)
    panel_handler.note_incoming_message(msg)
    return msg


def _callback(bot, data, uid, message):
    return FakeCallback(data, user_id=uid, chat_id=CHAT, bot=bot,
                        message=message, register=False)


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()


def _keyboard_data(record):
    markup = getattr(record, "reply_markup", None)
    if markup is None:
        return []
    return [button.callback_data
            for row in markup.inline_keyboard for button in row
            if button.callback_data]


def _make(tmp_path, *, durable=False, clock=None):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects, values=settings_values())
    bot = StatefulBot()
    stack.bot = bot
    stack.service.bot = bot
    store = None
    if durable:
        store = SQLitePanelDraftStore(
            str(tmp_path / "panel.db"),
            now_fn=(lambda: clock[0]) if clock is not None else None)
        panel_handler.setup_shop_panel(stack.service, store=store)
    else:
        panel_handler.setup_shop_panel(stack.service)
    panel_handler.reset_shop_panel_state()
    return stack, store, bot


async def _open(stack, user_id, *, thread_id=None):
    command = _new_message(stack.bot, user_id, "/shop", thread_id=thread_id)
    panel_handler.note_incoming_message(command)
    await panel_handler.open_shop_panel(command)
    return panel_handler._main_window(CHAT, user_id, thread_id)


def _live_windows(bot):
    return [m for m in bot.messages.values()
            if not m.deleted and m.reply_markup is not None
            and m.chat.id == CHAT]


@pytest.mark.asyncio
async def test_a_repeated_open_floats_one_window(tmp_path):
    stack, _store, bot = _make(tmp_path)
    first = await _open(stack, BUYER)
    second = await _open(stack, BUYER)
    assert second is not None and first is not None
    assert second.message_id != first.message_id
    assert bot.messages[first.message_id].deleted is True
    assert bot.messages[second.message_id].deleted is False
    assert len(_live_windows(bot)) == 1


@pytest.mark.asyncio
async def test_b_navigation_in_old_window_floats_and_preserves_section(tmp_path):
    stack, _store, bot = _make(tmp_path)
    first = await _open(stack, BUYER)
    _incoming(bot, OTHER, "просто болтаю")
    click = _callback(bot, "sp:p:personality", BUYER,
                      bot.messages[first.message_id])
    await panel_handler.shop_panel_callback(click)
    window = panel_handler._main_window(CHAT, BUYER)
    assert window is not None and window.message_id != first.message_id
    assert bot.messages[first.message_id].deleted is True
    new = bot.messages[window.message_id]
    assert "Переписать личность" in new.text
    assert any(item.startswith("sp:start:personality")
               for item in _keyboard_data(new))


@pytest.mark.asyncio
async def test_c_concurrent_opens_by_two_users_are_independent(tmp_path):
    stack, _store, bot = _make(tmp_path)
    a = await _open(stack, BUYER)
    b = await _open(stack, OTHER)
    assert a.message_id != b.message_id
    click = _callback(bot, "sp:p:task", BUYER, bot.messages[a.message_id])
    await panel_handler.shop_panel_callback(click)
    assert panel_handler._main_window(CHAT, OTHER).message_id == b.message_id
    assert bot.messages[b.message_id].deleted is False


@pytest.mark.asyncio
async def test_d_foreign_button_is_a_toast_without_edit_or_registry(tmp_path):
    stack, _store, bot = _make(tmp_path)
    a = await _open(stack, BUYER)
    before = bot.messages[a.message_id].text
    foreign = _callback(bot, "sp:p:task", OTHER, bot.messages[a.message_id])
    await panel_handler.shop_panel_callback(foreign)
    assert foreign.answers[-1]["show_alert"] is True
    assert "другого участника" in foreign.answers[-1]["text"]
    assert bot.messages[a.message_id].text == before
    assert panel_handler._main_window(CHAT, BUYER).message_id == a.message_id
    assert panel_handler._main_window(CHAT, OTHER) is None


@pytest.mark.asyncio
async def test_e_foreign_close_preserves_owner_window(tmp_path):
    stack, _store, bot = _make(tmp_path)
    a = await _open(stack, BUYER)
    foreign = _callback(bot, "sp:close", OTHER, bot.messages[a.message_id])
    await panel_handler.shop_panel_callback(foreign)
    assert foreign.answers[-1]["show_alert"] is True
    assert bot.messages[a.message_id].deleted is False
    assert panel_handler._main_window(CHAT, BUYER).message_id == a.message_id


@pytest.mark.asyncio
async def test_f_two_concurrent_opens_leave_exactly_one_window(tmp_path):
    stack, _store, bot = _make(tmp_path)
    a = _new_message(bot, BUYER, "/shop")
    b = _new_message(bot, BUYER, "/shop")
    await asyncio.gather(panel_handler.open_shop_panel(a),
                         panel_handler.open_shop_panel(b))
    registered = panel_handler._main_window(CHAT, BUYER)
    assert registered is not None
    live = _live_windows(bot)
    assert len(live) == 1
    assert live[0].message_id == registered.message_id


@pytest.mark.asyncio
async def test_g_parallel_checkouts_keep_independent_drafts(tmp_path):
    stack, _store, bot = _make(tmp_path)
    a = await _open(stack, BUYER)
    b = await _open(stack, OTHER)
    start_a = _callback(bot, "sp:start:personality:3600", BUYER,
                        bot.messages[a.message_id])
    start_b = _callback(bot, "sp:start:personality:21600", OTHER,
                        bot.messages[b.message_id])
    await panel_handler.shop_panel_callback(start_a)
    await panel_handler.shop_panel_callback(start_b)
    sa = panel_handler._sessions.get(CHAT, BUYER)
    sb = panel_handler._sessions.get(CHAT, OTHER)
    assert sa is not None and sb is not None
    assert sa.token != sb.token and sa.duration_seconds != sb.duration_seconds


@pytest.mark.asyncio
async def test_h_ttl_expiry_removes_idle_windows(tmp_path):
    clock = [NOW]
    stack, store, bot = _make(tmp_path, durable=True, clock=clock)
    a = await _open(stack, BUYER)
    b = await _open(stack, OTHER)
    clock[0] = NOW + timedelta(hours=2)
    await panel_handler.sweep_shop_windows(now=clock[0])
    assert bot.messages[a.message_id].deleted is True
    assert bot.messages[b.message_id].deleted is True
    again = await _open(stack, OTHER)
    assert panel_handler._main_window(CHAT, OTHER).message_id == again.message_id


@pytest.mark.asyncio
async def test_i_delete_error_keeps_registration_then_retries(tmp_path):
    clock = [NOW]
    stack, store, bot = _make(tmp_path, durable=True, clock=clock)
    await _open(stack, BUYER)
    window_id = panel_handler._main_window(CHAT, BUYER).message_id
    clock[0] = NOW + timedelta(minutes=5)
    bot.retry_delete_ids.add(window_id)
    result = await panel_handler.sweep_shop_windows(now=clock[0])
    assert result["deferred"] >= 1
    assert store.window(CHAT, BUYER) is not None
    assert bot.messages[window_id].deleted is False
    bot.retry_delete_ids.clear()
    clock[0] = clock[0] + timedelta(minutes=10)
    await panel_handler.sweep_shop_windows(now=clock[0])
    assert bot.messages[window_id].deleted is True
    assert store.window(CHAT, BUYER) is None


@pytest.mark.asyncio
async def test_j_replacement_send_failure_keeps_previous_surface(tmp_path):
    stack, _store, bot = _make(tmp_path)
    old = await _open(stack, BUYER)
    bot.fail_send_count = 5
    newer = _new_message(bot, BUYER, "/shop")
    await panel_handler.open_shop_panel(newer)
    assert bot.messages[old.message_id].deleted is False
    assert panel_handler._main_window(CHAT, BUYER).message_id == old.message_id


@pytest.mark.asyncio
async def test_k_restart_restores_window_and_draft(tmp_path):
    clock = [NOW]
    stack, store, bot = _make(tmp_path, durable=True, clock=clock)
    await _open(stack, BUYER)
    window_id = panel_handler._main_window(CHAT, BUYER).message_id
    store.close()

    store2 = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                   now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store2)
    assert store2.window(CHAT, BUYER).message_id == window_id

    start = _callback(bot, "sp:start:personality:3600", BUYER,
                      bot.messages[window_id])
    await panel_handler.shop_panel_callback(start)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    store2.close()

    store3 = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                   now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store3)
    assert store3.by_token_any(session.token) is not None
    store3.close()


@pytest.mark.asyncio
async def test_l_completion_leaves_compact_terminal_not_checkout(tmp_path):
    stack, _store, bot = _make(tmp_path)
    await _open(stack, BUYER)
    start = _callback(bot, "sp:start:personality:3600", BUYER,
                      bot.messages[panel_handler._main_window(
                          CHAT, BUYER).message_id])
    await panel_handler.shop_panel_callback(start)
    session = panel_handler._sessions.get(CHAT, BUYER)
    prompt = bot.messages[session.session_message_id]
    result = await bot.send_message(chat_id=CHAT, text="Результат/опрос")
    confirm = _callback(bot, f"sp:c:{session.token}", BUYER, prompt)
    await panel_handler.shop_panel_callback(confirm)
    fresh = panel_handler._sessions.by_token_any(session.token) or session
    terminal = bot.messages[fresh.session_message_id]
    data = _keyboard_data(terminal)
    assert not any(item.startswith(("sp:c:", "sp:e:")) for item in data)
    assert bot.messages[result.message_id].deleted is False


@pytest.mark.asyncio
async def test_m_public_menu_hides_other_users_personal_finance(tmp_path):
    stack, _store, bot = _make(tmp_path)
    result = await stack.service.start_purchase(
        "personality", user_id=BUYER, chat_id=CHAT, duration_seconds=3600)
    assert result.order is not None
    other = await _open(stack, OTHER)
    text = bot.messages[other.message_id].text
    assert "Ожидаю оплату" not in text
    assert str(result.order.order_id) not in text
    buyer = await _open(stack, BUYER)
    click = _callback(bot, "sp:mine", BUYER, bot.messages[buyer.message_id])
    await panel_handler.shop_panel_callback(click)
    private = [m for m in bot.messages.values()
               if m.chat.id == BUYER and not m.deleted]
    assert private, "personal purchases must go to the buyer's DM"
