"""SHOP-WINDOW-CLEANUP-03 — terminal/superseded legacy window cleanup.

Acceptance of 2.58.311 on production left old cancelled checkout windows and a
stale offer pinned in the test chat: the existing sweep only looked at expired
main windows and non-terminal drafts, so a cancelled draft with a registered
``session_message_id`` (and its inline buttons) could stay forever.  These
tests exercise the real SQLite draft store, the real sweep entrypoint and the
existing fake Telegram transport.

Contract:
  * a stale cancelled checkout window is deactivated (buttons first) and
    deleted; its terminal draft row survives as evidence;
  * a stale superseded checkout window is removed the same way;
  * a ``done`` purchase/result confirmation is NEVER deleted — at most its
    stale keyboard is removed, the message text stays;
  * the user's own message (``panel_message_id``) is never touched;
  * cleanup is scoped per owner/chat: another user's fresh window is untouched;
  * a second sweep is a no-op (the registry row is detached once);
  * Telegram Bad Request / missing-message errors never abort the whole pass;
  * a stale «Продолжить оформление» on the live main window returns the home
    surface instead of replacing it with the terminal cancel text.
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import DeleteMessage, EditMessageReplyMarkup

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_panel_store import SQLitePanelDraftStore
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    OTHER,
    FakeBot,
    FakeCallback,
    FakeMessage,
    add_effect,
    make_stack,
)


class RecordingBot(FakeBot):
    """Existing fake transport with controllable delete/deactivate failures."""

    def __init__(self):
        super().__init__()
        self.deactivated: list[dict] = []
        self.fail_delete_ids: set[int] = set()
        self.fail_deactivate_ids: set[int] = set()

    async def edit_message_reply_markup(self, **kwargs):
        message_id = int(kwargs.get("message_id", 0) or 0)
        if message_id in self.fail_deactivate_ids:
            raise TelegramBadRequest(
                EditMessageReplyMarkup(chat_id=int(kwargs.get("chat_id", 0)),
                                       message_id=message_id),
                "Bad Request: message to edit not found")
        self.deactivated.append(dict(kwargs))
        return True

    async def delete_message(self, *, chat_id, message_id):
        if int(message_id) in self.fail_delete_ids:
            raise TelegramBadRequest(
                DeleteMessage(chat_id=chat_id, message_id=message_id),
                "Bad Request: message can't be deleted")
        return await super().delete_message(
            chat_id=chat_id, message_id=message_id)


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()


def _stack():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    bot = RecordingBot()
    stack.bot = bot
    stack.service.bot = bot
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _durable(stack, path, clock):
    store = SQLitePanelDraftStore(str(path), now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    return store


def _draft(store, *, stage="preview", message_id=None, panel_message_id=500,
           user_id=BUYER, product_key=ProductKey.PERSONALITY):
    session = store.create(
        chat_id=CHAT, user_id=user_id, product_key=product_key,
        duration_seconds=3600, stage=stage,
        panel_message_id=panel_message_id)
    if message_id is not None:
        session.session_message_id = int(message_id)
        assert store.save(session) is not None
    return session


@pytest.mark.asyncio
async def test_sweep_removes_stale_cancelled_window(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        session = _draft(store, message_id=442)
        store.cancel(session.token)
        clock[0] = NOW + timedelta(hours=2)

        result = await panel_handler.sweep_shop_windows(now=clock[0])

        # Buttons are removed first, then the bot-owned message is deleted.
        assert any(entry["message_id"] == 442
                   and entry.get("reply_markup") is None
                   for entry in stack.bot.deactivated)
        assert (CHAT, 442) in stack.bot.deleted
        assert result["stale"] >= 1 and result["retired"] >= 1

        # The terminal row survives as durable evidence; only its window id is
        # detached so a repeated sweep is a no-op.
        row = store.by_token_any(session.token)
        assert row is not None and row.stage == "cancelled"
        assert row.session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_sweep_removes_stale_superseded_window(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        old = _draft(store, message_id=451, panel_message_id=500)
        # A new checkout supersedes the old draft without owning its window.
        _draft(store, message_id=452, panel_message_id=500)
        assert store.by_token_any(old.token).superseded is True
        clock[0] = NOW + timedelta(hours=2)

        await panel_handler.sweep_shop_windows(now=clock[0])

        assert (CHAT, 451) in stack.bot.deleted
        row = store.by_token_any(old.token)
        assert row is not None and row.superseded is True
        assert row.session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_sweep_removes_legacy_stale_offer_panel(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        # A checkout started from a bot offer card: ``panel_message_id`` is
        # that shop-owned offer message.  The live main window moved on to
        # 500, so 449 is an orphaned legacy offer with stale inline buttons.
        offer = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview",
            panel_message_id=449, panel_message_from_bot=True)
        offer.session_message_id = 448
        assert store.save(offer) is not None
        store.cancel(offer.token)
        clock[0] = NOW + timedelta(hours=2)
        # The live main window is fresh at sweep time; the offer card is the
        # orphaned one.
        store.register_window(CHAT, BUYER, 500, kind="main")

        result = await panel_handler.sweep_shop_windows(now=clock[0])

        assert (CHAT, 449) in stack.bot.deleted
        assert (CHAT, 500) not in stack.bot.deleted
        assert result["panels"] >= 1
        row = store.by_token_any(offer.token)
        assert row is not None and row.stage == "cancelled"
        assert row.panel_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_legacy_offer_cleaned_when_current_main_also_expires(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        offer = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview",
            panel_message_id=449, panel_message_from_bot=True)
        store.cancel(offer.token)
        store.register_window(CHAT, BUYER, 500, kind="main")
        clock[0] = NOW + timedelta(hours=2)

        # The panel pass runs before expired-main deletion, so the registry is
        # still available to prove 449 is not the live window.
        await panel_handler.sweep_shop_windows(now=clock[0])

        assert (CHAT, 449) in stack.bot.deleted
        assert (CHAT, 500) in stack.bot.deleted
    finally:
        store.close()


@pytest.mark.asyncio
async def test_sweep_keeps_done_confirmation_but_strips_keyboard(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        done = _draft(store, stage="done", message_id=4242)
        done = store.by_token_any(done.token)
        assert done is not None and done.stage == "done"
        clock[0] = NOW + timedelta(hours=2)

        result = await panel_handler.sweep_shop_windows(now=clock[0])

        # The purchase/result confirmation text is never deleted.
        assert (CHAT, 4242) not in stack.bot.deleted
        assert any(entry["message_id"] == 4242
                   and entry.get("reply_markup") is None
                   for entry in stack.bot.deactivated)
        assert result["done"] >= 1

        row = store.by_token_any(done.token)
        assert row is not None and row.stage == "done"
        assert row.session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_sweep_never_touches_the_user_own_message(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        session = _draft(store, message_id=444, panel_message_id=777)
        store.cancel(session.token)
        clock[0] = NOW + timedelta(hours=2)

        await panel_handler.sweep_shop_windows(now=clock[0])

        assert (CHAT, 444) in stack.bot.deleted
        assert (CHAT, 777) not in stack.bot.deleted
        assert not any(entry["message_id"] == 777
                       for entry in stack.bot.deactivated)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_sweep_is_scoped_per_owner_and_window_age(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        buyer = _draft(store, message_id=442)
        store.cancel(buyer.token)
        clock[0] = NOW + timedelta(hours=2)

        # Another user's window is cancelled now, so it is still fresh and
        # must survive this pass; the buyer's stale window is cleaned.
        other = _draft(store, message_id=552, user_id=OTHER)
        store.cancel(other.token)

        await panel_handler.sweep_shop_windows(now=clock[0])

        assert (CHAT, 442) in stack.bot.deleted
        assert (CHAT, 552) not in stack.bot.deleted
        assert store.by_token_any(other.token).session_message_id == 552
    finally:
        store.close()


@pytest.mark.asyncio
async def test_repeated_sweep_does_not_reprocess_legacy_windows(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        cancelled = _draft(store, message_id=442)
        store.cancel(cancelled.token)
        done = _draft(store, stage="done", message_id=4243)
        clock[0] = NOW + timedelta(hours=2)

        first = await panel_handler.sweep_shop_windows(now=clock[0])
        assert first["stale"] >= 1 and first["done"] >= 1
        deleted_after_first = list(stack.bot.deleted)
        deactivated_after_first = list(stack.bot.deactivated)

        second = await panel_handler.sweep_shop_windows(now=clock[0])
        assert second["stale"] == 0 and second["done"] == 0
        assert stack.bot.deleted == deleted_after_first
        assert stack.bot.deactivated == deactivated_after_first
        assert store.by_token_any(done.token).stage == "done"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_bad_request_on_one_window_does_not_abort_the_pass(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        broken = _draft(store, message_id=442)
        store.cancel(broken.token)
        healthy = _draft(store, message_id=443)
        store.cancel(healthy.token)
        stack.bot.fail_delete_ids.add(442)
        stack.bot.fail_deactivate_ids.add(442)
        clock[0] = NOW + timedelta(hours=2)

        result = await panel_handler.sweep_shop_windows(now=clock[0])

        # The failing call is tolerated; the next row is still cleaned.
        assert (CHAT, 443) in stack.bot.deleted
        assert (CHAT, 442) not in stack.bot.deleted
        assert result["stale"] >= 2 and result["retired"] >= 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_stale_resume_on_main_returns_home(tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        store.register_window(CHAT, BUYER, 500, kind="main")
        cancelled = _draft(store, message_id=442)
        store.cancel(cancelled.token)

        message = FakeMessage("", user_id=BUYER, bot=stack.bot,
                              message_id=500)
        callback = FakeCallback(f"sp:r:{cancelled.token}", bot=stack.bot,
                                message=message)
        await panel_handler.shop_panel_callback(callback)

        # The live main window is re-rendered as home, not overwritten with the
        # terminal «Оформление отменено» text.
        assert message.edited, "the main window must be re-rendered"
        text = message.edited[-1][0]
        assert "Оформление отменено" not in text
        assert "Выбери услугу, с оформлением я помогу." in text
        assert store.by_token_any(cancelled.token).stage == "cancelled"
    finally:
        store.close()


def test_resume_button_label_matches_the_actual_telegram_text():
    view = panel.with_resume(panel.PanelView("Главная"), "tok")
    assert view.rows[0][0].text == "Продолжить оформление"
