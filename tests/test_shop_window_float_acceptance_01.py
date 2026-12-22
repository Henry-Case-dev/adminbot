"""Private shop window lifecycle acceptance (owner audit 2026-12-23).

The old "floating public card" contract is replaced by the single personal
window: repeated /shop and navigation edit the buyer's own ephemeral/private
delivery in place, observer copies update without controls, and expiry/close
removes the personal deliveries while the durable draft remains resumable.
"""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services import shop_window_delivery as window_delivery
from services.shop_execution import ShopEffectRegistry
from services.shop_panel_store import SQLitePanelDraftStore
from tests.test_shop_panel import (
    CHAT, BUYER, NOW, OTHER, FakeBot, FakeCallback, FakeMessage,
    add_effect, make_stack, settings_values,
)


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()


def _make(tmp_path=None, *, store=None):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects, values=settings_values())
    bot = FakeBot()
    stack.bot = bot
    stack.service.bot = bot
    if store is not None:
        panel_handler.setup_shop_panel(stack.service, store=store)
    else:
        panel_handler.setup_shop_panel(stack.service)
    return stack, bot


def _ephemeral_for(bot, user_id):
    return [item for item in bot.sent
            if (getattr(item.get("ephemeral_message_parameters"),
                        "receiver_user_id", None) == user_id)]


def _main_delivery(user_id=BUYER):
    rows = panel_handler._sessions.active_deliveries(
        panel_handler._main_logical(CHAT, user_id, None),
        purpose="owner_interactive", recipient_role="buyer")
    return rows[-1] if rows else None


def _ephemeral_message(bot, delivery):
    msg = FakeMessage("", bot=bot, user_id=delivery.recipient_user_id,
                      message_id=0)
    msg.ephemeral_message_id = delivery.ephemeral_message_id
    return msg


@pytest.mark.asyncio
async def test_a_repeated_open_edits_one_personal_window():
    _stack, bot = _make()
    first = FakeMessage("/shop", bot=bot, user_id=BUYER, chat_id=CHAT,
                        message_id=500)
    await panel_handler.open_shop_panel(first)
    owner = _main_delivery()
    assert owner is not None and owner.transport == "ephemeral"
    assert len(_ephemeral_for(bot, BUYER)) == 1
    second = FakeMessage("/shop", bot=bot, user_id=BUYER, chat_id=CHAT,
                         message_id=501)
    await panel_handler.open_shop_panel(second)
    assert len(_ephemeral_for(bot, BUYER)) == 1
    edits = [item for item in bot.edited
             if int(item.get("receiver_user_id") or 0) == BUYER]
    assert edits and edits[-1]["ephemeral_message_id"] == \
        owner.ephemeral_message_id
    assert second.answers == []
    # No public group message was created for the personal menu.
    assert all(item.get("ephemeral_message_parameters") is not None
               or int(item.get("chat_id", 0)) > 0 for item in bot.sent)


@pytest.mark.asyncio
async def test_b_navigation_updates_owner_and_observer_in_place():
    _stack, bot = _make()
    admin = 9999
    async def _admins(_chat):
        return [SimpleNamespace(status="administrator", user=SimpleNamespace(
            id=admin, is_bot=False, username="obs", first_name="Obs"))]
    bot.get_chat_administrators = _admins
    await panel_handler.open_shop_panel(
        FakeMessage("/shop", bot=bot, user_id=BUYER, chat_id=CHAT,
                    message_id=500))
    owner = _main_delivery()
    cb = FakeCallback("sp:p:personality", bot=bot, user_id=BUYER,
                      chat_id=CHAT, message=_ephemeral_message(bot, owner),
                      register=False)
    await panel_handler.shop_panel_callback(cb)
    owner_edits = [item for item in bot.edited
                   if int(item.get("receiver_user_id") or 0) == BUYER]
    assert owner_edits and "Личность" in owner_edits[-1]["text"]
    assert owner_edits[-1].get("reply_markup") is not None
    observer_edits = [item for item in bot.edited
                      if int(item.get("receiver_user_id") or 0) == 9999]
    assert observer_edits
    assert all(item.get("reply_markup") is None for item in observer_edits)


@pytest.mark.asyncio
async def test_c_two_users_keep_independent_personal_windows():
    _stack, bot = _make()
    for uid, mid in ((BUYER, 500), (OTHER, 501)):
        await panel_handler.open_shop_panel(
            FakeMessage("/shop", bot=bot, user_id=uid, chat_id=CHAT,
                        message_id=mid))
    buyer = _main_delivery(BUYER)
    other = _main_delivery(OTHER)
    assert buyer and other
    assert buyer.ephemeral_message_id != other.ephemeral_message_id
    assert len(_ephemeral_for(bot, BUYER)) == 1
    assert len(_ephemeral_for(bot, OTHER)) == 1


@pytest.mark.asyncio
async def test_d_foreign_close_and_callback_change_nothing():
    stack, bot = _make()
    await panel_handler.open_shop_panel(
        FakeMessage("/shop", bot=bot, user_id=BUYER, chat_id=CHAT,
                    message_id=500))
    owner = _main_delivery()
    foreign = FakeCallback("sp:close", bot=bot, user_id=OTHER, chat_id=CHAT,
                           message=_ephemeral_message(bot, owner),
                           register=False)
    edited_before, deleted_before = len(bot.edited), len(bot.deleted_ephemeral)
    await panel_handler.shop_panel_callback(foreign)
    assert foreign.answers[-1]["show_alert"] is True
    assert len(bot.edited) == edited_before
    assert len(bot.deleted_ephemeral) == deleted_before
    assert _main_delivery() is not None
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_e_ttl_sweep_removes_personal_copies_but_keeps_draft(tmp_path):
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    stack, bot = _make(store=store)
    try:
        start = FakeCallback("sp:start:personality:3600", bot=bot)
        await panel_handler.shop_panel_callback(start)
        session = panel_handler._sessions.get(CHAT, BUYER)
        assert session is not None
        owner = panel_handler._owner_delivery_for(
            panel_handler._session_logical(session))
        assert owner is not None
        clock[0] = NOW + timedelta(seconds=130)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["retired"] >= 1
        assert any(int(item.get("receiver_user_id") or 0) == BUYER
                   for item in bot.deleted_ephemeral)
        stored = store.by_token_any(session.token)
        assert stored is not None and stored.stage == "awaiting_description"
        assert stack.store.list_by_user(BUYER) == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_f_personal_finance_never_goes_to_public_chat():
    stack, bot = _make()
    message = FakeMessage("", bot=bot, user_id=BUYER, chat_id=CHAT,
                          message_id=610)
    await panel_handler.send_personal_message(
        message, "Ваши покупки: секретная деталь", logical_suffix="mine")
    public_answers = [entry for entry in message.answers
                      if entry[1].get("ephemeral_message_parameters") is None
                      and int(entry[1].get("chat_id", 0)) < 0]
    assert public_answers == []
    personal = [item for item in bot.sent if item.get("text") ==
                "Ваши покупки: секретная деталь"]
    assert personal
    assert all(item.get("ephemeral_message_parameters") is not None
               or int(item.get("chat_id", 0)) > 0 for item in personal)
