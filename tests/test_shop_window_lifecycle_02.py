"""SHOP-WINDOW-LIFECYCLE-02 — visual window lifecycle (owner 2026-12-05).

These tests exercise the real panel entrypoints against the real service,
catalog, draft store and callback grammar. Only the Telegram transport is a
fake, and it counts created / edited / deleted messages so "the chat stays
clean" is an observable outcome, not an internal-state assertion.

Covered contract:
  * repeated /shop edits the existing window instead of posting another one;
  * an edit failure retires the old window and registers the replacement;
  * when Telegram cannot delete, the old window loses its keyboard;
  * cancellation removes the abandoned checkout window (no lingering buttons);
  * an edit failure on a checkout message replaces and registers it;
  * an idle window is cleaned up while the durable draft survives and can be
    resumed from the current /shop interface;
  * the window registry survives a process restart;
  * two users keep independent windows; a foreign callback changes nothing;
  * a late render for a superseded draft cannot revive its old window.
"""
from __future__ import annotations

from datetime import timedelta

import pytest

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
    flat_data,
    make_stack,
    settings_values,
)


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()


class ControlledBot(FakeBot):
    """FakeBot with controllable edit/delete failures and deactivation."""

    def __init__(self):
        super().__init__()
        self.fail_edit_ids: set[int] = set()
        self.fail_edit_all = False
        self.fail_delete_ids: set[int] = set()
        self.deactivated: list[dict] = []

    async def edit_message_text(self, **kwargs):
        message_id = int(kwargs.get("message_id", 0) or 0)
        if self.fail_edit_all or message_id in self.fail_edit_ids:
            raise RuntimeError("Bad Request: message can't be edited")
        return await super().edit_message_text(**kwargs)

    async def edit_message_reply_markup(self, **kwargs):
        self.deactivated.append(dict(kwargs))
        return True

    async def delete_message(self, *, chat_id, message_id):
        if int(message_id) in self.fail_delete_ids:
            raise RuntimeError("Bad Request: message can't be deleted")
        return await super().delete_message(
            chat_id=chat_id, message_id=message_id)


def _stack(values=None, *, effects=None):
    values = values if values is not None else settings_values()
    effects = effects if effects is not None else ShopEffectRegistry()
    if not effects.available(ProductKey.PERSONALITY):
        add_effect(effects)
    stack = make_stack(effects=effects, values=values)
    bot = ControlledBot()
    stack.bot = bot
    stack.service.bot = bot
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _durable(stack, path, *, now_fn=None):
    store = SQLitePanelDraftStore(str(path), now_fn=now_fn)
    panel_handler.setup_shop_panel(stack.service, store=store)
    return store


def _message(text="/shop", *, message_id=500, user_id=BUYER, bot=None):
    return FakeMessage(text, user_id=user_id, bot=bot, message_id=message_id)


def _panel_creates(message) -> int:
    """Messages created by one /shop call (Message.answer transport)."""
    return len(message.answers)


async def _preview_personality(stack, text="Будь дерзким"):
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        FakeMessage(text, bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    return session


@pytest.mark.asyncio
async def test_repeated_shop_edits_the_same_window():
    stack = _stack()
    first = _message("/shop", message_id=500, bot=stack.bot)
    await panel_handler.open_shop_panel(first)
    assert _panel_creates(first) == 1
    window_id = panel_handler._sessions.window(CHAT, BUYER).message_id
    assert window_id == 500

    second = _message("/shop", message_id=501, bot=stack.bot)
    await panel_handler.open_shop_panel(second)
    # No second panel message: the registered window was edited in place.
    assert _panel_creates(second) == 0
    assert stack.bot.edited[-1]["message_id"] == window_id
    assert panel_handler._sessions.window(CHAT, BUYER).message_id == window_id


@pytest.mark.asyncio
async def test_edit_failure_retires_old_window_and_registers_replacement():
    stack = _stack()
    first = _message("/shop", message_id=500, bot=stack.bot)
    await panel_handler.open_shop_panel(first)
    old_id = panel_handler._sessions.window(CHAT, BUYER).message_id

    stack.bot.fail_edit_ids.add(old_id)
    second = _message("/shop", message_id=501, bot=stack.bot)
    await panel_handler.open_shop_panel(second)
    assert _panel_creates(second) == 1
    assert (CHAT, old_id) in stack.bot.deleted
    new_id = panel_handler._sessions.window(CHAT, BUYER).message_id
    assert new_id == second.message_id and new_id != old_id

    # The replacement is registered: a third /shop edits it, not a new post.
    stack.bot.fail_edit_ids.clear()
    third = _message("/shop", message_id=502, bot=stack.bot)
    await panel_handler.open_shop_panel(third)
    assert _panel_creates(third) == 0
    assert stack.bot.edited[-1]["message_id"] == new_id


@pytest.mark.asyncio
async def test_undeletable_old_window_is_deactivated():
    stack = _stack()
    first = _message("/shop", message_id=500, bot=stack.bot)
    await panel_handler.open_shop_panel(first)
    old_id = panel_handler._sessions.window(CHAT, BUYER).message_id

    stack.bot.fail_edit_ids.add(old_id)
    stack.bot.fail_delete_ids.add(old_id)
    second = _message("/shop", message_id=501, bot=stack.bot)
    await panel_handler.open_shop_panel(second)
    assert _panel_creates(second) == 1
    # Old message could not be deleted, so its keyboard was removed and the
    # new window was registered.
    assert any(entry["message_id"] == old_id
               and entry.get("reply_markup") is None
               for entry in stack.bot.deactivated)
    assert panel_handler._sessions.window(CHAT, BUYER).message_id \
        == second.message_id


@pytest.mark.asyncio
async def test_cancel_removes_checkout_window_and_its_keyboard():
    stack = _stack()
    session = await _preview_personality(stack)
    session_id = session.session_message_id
    assert session_id is not None

    cancel = FakeCallback(f"sp:x:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(cancel)
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    assert (CHAT, session_id) in stack.bot.deleted
    edited = stack.bot.edited[-1]
    assert edited["message_id"] == session_id
    assert "Оформление отменено" in edited["text"]
    assert edited.get("reply_markup") is None
    assert stack.bot.invoices == []


@pytest.mark.asyncio
async def test_checkout_edit_failure_replaces_and_registers_window():
    stack = _stack()
    session = await _preview_personality(stack)
    old_id = session.session_message_id
    assert old_id is not None

    stack.bot.fail_edit_ids.add(old_id)
    edit = FakeCallback(f"sp:e:{session.token}", bot=stack.bot)
    await panel_handler.shop_panel_callback(edit)
    assert (CHAT, old_id) in stack.bot.deleted
    stored = panel_handler._sessions.by_token_any(session.token)
    assert stored is not None and stored.session_message_id != old_id
    # The replacement carries the same prompt; no second draft/order.
    assert "Текущее описание" in stack.bot.sent[-1]["text"]
    assert panel_handler._sessions.by_token(session.token, CHAT, BUYER) \
        is not None
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_idle_window_is_cleaned_but_draft_survives_and_resumes(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = _stack(effects=effects)
    clock = [NOW]
    store = _durable(stack, tmp_path / "panel.db", now_fn=lambda: clock[0])
    try:
        first = _message("/shop", message_id=500, bot=stack.bot)
        await panel_handler.open_shop_panel(first)
        window_id = store.window(CHAT, BUYER).message_id
        session = await _preview_personality(stack)
        session_id = session.session_message_id
        assert session_id is not None

        clock[0] = NOW + timedelta(hours=2)   # idle > UI TTL, << 24h draft TTL
        sweep = getattr(panel_handler, "sweep_shop_windows")
        result = await sweep(now=clock[0])
        assert result["windows"] >= 1 and result["drafts"] >= 1
        assert (CHAT, window_id) in stack.bot.deleted
        assert (CHAT, session_id) in stack.bot.deleted

        # The durable draft and its typed text are untouched; only the visual
        # message id is detached, so the draft is still resumable.
        stored = store.by_token_any(session.token)
        assert stored is not None
        assert stored.stage == "preview"
        assert stored.description == "Будь дерзким"
        assert stored.session_message_id is None
        assert stored.expires_at is not None and stored.expires_at > clock[0]

        # The current /shop interface exposes the saved draft and resumes it.
        home = _message("/shop", message_id=601, bot=stack.bot)
        await panel_handler.open_shop_panel(home)
        assert f"sp:r:{session.token}" in flat_data(home)
        resume = FakeCallback(f"sp:r:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(resume)
        resumed = store.by_token_any(session.token)
        assert resumed is not None and resumed.session_message_id is not None
        assert "Будь дерзким" in stack.bot.sent[-1]["text"]
        assert stack.store.list_by_user(BUYER) == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_window_registry_survives_restart(tmp_path):
    stack = _stack()
    path = tmp_path / "panel.db"
    store = _durable(stack, path)
    try:
        first = _message("/shop", message_id=500, bot=stack.bot)
        await panel_handler.open_shop_panel(first)
        window_id = store.window(CHAT, BUYER).message_id
        store.close()

        restarted = _durable(stack, path)
        try:
            again = _message("/shop", message_id=501, bot=stack.bot)
            await panel_handler.open_shop_panel(again)
            assert _panel_creates(again) == 0
            assert stack.bot.edited[-1]["message_id"] == window_id
            assert restarted.window(CHAT, BUYER).message_id == window_id
        finally:
            restarted.close()
    finally:
        try:
            store.close()
        except Exception:
            pass


@pytest.mark.asyncio
async def test_two_users_have_independent_windows_and_foreign_cannot_cancel():
    stack = _stack()
    buyer = _message("/shop", message_id=500, user_id=BUYER, bot=stack.bot)
    await panel_handler.open_shop_panel(buyer)
    other = _message("/shop", message_id=501, user_id=OTHER, bot=stack.bot)
    await panel_handler.open_shop_panel(other)
    buyer_window = panel_handler._sessions.window(CHAT, BUYER).message_id
    other_window = panel_handler._sessions.window(CHAT, OTHER).message_id
    assert buyer_window != other_window
    assert stack.bot.deleted == []

    # Re-opening one user's shop never touches the other user's window.
    buyer_again = _message("/shop", message_id=502, user_id=BUYER,
                           bot=stack.bot)
    await panel_handler.open_shop_panel(buyer_again)
    assert (CHAT, other_window) not in stack.bot.deleted
    assert panel_handler._sessions.window(CHAT, OTHER).message_id \
        == other_window

    session = await _preview_personality(stack)
    foreign = FakeCallback(f"sp:x:{session.token}", user_id=OTHER,
                           bot=stack.bot)
    await panel_handler.shop_panel_callback(foreign)
    assert foreign.answers[-1]["show_alert"] is True
    assert "другого участника" in foreign.answers[-1]["text"]
    owner = panel_handler._sessions.get(CHAT, BUYER)
    assert owner is not None and owner.stage == "preview"
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_late_render_cannot_revive_superseded_window():
    stack = _stack()
    old = await _preview_personality(stack, "Старое оформление")
    old_id = old.session_message_id
    assert old_id is not None

    # A new checkout supersedes the old draft and retires its window.
    new_start = FakeCallback("sp:start:personality:21600", bot=stack.bot)
    await panel_handler.shop_panel_callback(new_start)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Новая личность", bot=stack.bot))
    new = panel_handler._sessions.get(CHAT, BUYER)
    assert new is not None and new.token != old.token
    assert (CHAT, old_id) in stack.bot.deleted
    new_id = new.session_message_id
    sent_before = len(stack.bot.sent)
    edited_before = len(stack.bot.edited)

    # A delayed render for the superseded draft must not recreate or overwrite
    # the new window.
    rendered = await panel_handler._edit_session_message(
        stack.bot, old, panel.prompt_view(old))
    assert rendered is False
    assert len(stack.bot.sent) == sent_before
    assert len(stack.bot.edited) == edited_before
    assert panel_handler._sessions.get(CHAT, BUYER).session_message_id == new_id


@pytest.mark.asyncio
async def test_close_shop_removes_parallel_checkout_but_keeps_draft():
    stack = _stack()
    home = _message("/shop", message_id=500, bot=stack.bot)
    await panel_handler.open_shop_panel(home)
    session = await _preview_personality(stack)
    session_id = session.session_message_id
    token = session.token

    close = FakeCallback("sp:close", bot=stack.bot,
                         message=_message("", message_id=500, bot=stack.bot))
    await panel_handler.shop_panel_callback(close)
    assert (CHAT, session_id) in stack.bot.deleted
    stored = panel_handler._sessions.by_token_any(token)
    assert stored is not None and stored.session_message_id is None
    # The draft (typed text/state) is not cancelled by closing the interface.
    assert stored.description == "Будь дерзким"
    assert stored.stage == "preview"
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_schema_v61_registers_the_window_table(tmp_path):
    from services.database import DatabaseService
    from services.shop_panel_store import (
        SHOP_PANEL_WINDOWS_MIGRATION_STEP_NAME,
        SHOP_PANEL_WINDOWS_SCHEMA_VERSION,
        SHOP_PANEL_WINDOWS_TABLE,
    )

    db = DatabaseService(str(tmp_path / "mig.db"))
    await db.initialize()
    try:
        cursor = await db.db.execute("PRAGMA user_version")
        assert int((await cursor.fetchone())[0]) >= \
            SHOP_PANEL_WINDOWS_SCHEMA_VERSION
        cursor = await db.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
            (SHOP_PANEL_WINDOWS_TABLE,))
        assert (await cursor.fetchone()) is not None
        cursor = await db.db.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version=? AND name=?",
            (SHOP_PANEL_WINDOWS_SCHEMA_VERSION,
             SHOP_PANEL_WINDOWS_MIGRATION_STEP_NAME))
        assert int((await cursor.fetchone())[0]) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_v60_copy_upgrades_to_v61_without_touching_drafts(tmp_path):
    import sqlite3
    from services.database import DatabaseService
    from services.shop_panel_store import (
        SHOP_PANEL_DRAFTS_TABLE,
        SHOP_PANEL_WINDOWS_MIGRATION_STEP_NAME,
        SHOP_PANEL_WINDOWS_SCHEMA_VERSION,
        SHOP_PANEL_WINDOWS_TABLE,
    )

    path = str(tmp_path / "v60.db")
    seed = DatabaseService(path)
    await seed.initialize()
    await seed.close()
    with sqlite3.connect(path) as conn:
        conn.execute(f"DROP TABLE IF EXISTS {SHOP_PANEL_WINDOWS_TABLE}")
        conn.execute("DELETE FROM schema_migrations WHERE version=?",
                     (SHOP_PANEL_WINDOWS_SCHEMA_VERSION,))
        conn.execute("CREATE TABLE release_marker (value TEXT)")
        conn.execute("INSERT INTO release_marker VALUES ('keep-me')")
        conn.execute("PRAGMA user_version = 60")
        conn.commit()

    upgraded = DatabaseService(path)
    await upgraded.initialize()
    try:
        with sqlite3.connect(path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] >= 61
            assert conn.execute(
                "SELECT value FROM release_marker").fetchone()[0] == "keep-me"
            names = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            assert {SHOP_PANEL_WINDOWS_TABLE, SHOP_PANEL_DRAFTS_TABLE} <= names
            row = conn.execute(
                "SELECT name FROM schema_migrations WHERE version=?",
                (SHOP_PANEL_WINDOWS_SCHEMA_VERSION,)).fetchone()
            assert row is not None and row[0] == \
                SHOP_PANEL_WINDOWS_MIGRATION_STEP_NAME
    finally:
        await upgraded.close()


@pytest.mark.asyncio
async def test_starting_new_checkout_retires_previous_window():
    stack = _stack()
    old = await _preview_personality(stack, "Старое оформление")
    old_id = old.session_message_id

    start = FakeCallback("sp:start:personality:21600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        FakeMessage("Новая личность", bot=stack.bot))
    assert (CHAT, old_id) in stack.bot.deleted
    new = panel_handler._sessions.get(CHAT, BUYER)
    assert new is not None and new.token != old.token
    assert "Новая личность" in stack.bot.edited[-1]["text"]
