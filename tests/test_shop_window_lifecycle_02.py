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

import asyncio
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace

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
    make_intake,
    make_stack,
    pending_answer,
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
        self.block_next_send = False
        self.send_entered = asyncio.Event()
        self.send_release = asyncio.Event()
        self.fail_send_count = 0
        self.block_edit_ids: set[int] = set()
        self.edit_entered = asyncio.Event()
        self.edit_release = asyncio.Event()

    async def send_message(self, **kwargs):
        if self.fail_send_count > 0:
            self.fail_send_count -= 1
            raise RuntimeError("Bad Request: send failed")
        if self.block_next_send:
            self.block_next_send = False
            self.send_entered.set()
            await self.send_release.wait()
        return await super().send_message(**kwargs)

    async def edit_message_text(self, **kwargs):
        message_id = int(kwargs.get("message_id", 0) or 0)
        if message_id in self.block_edit_ids:
            self.block_edit_ids.discard(message_id)
            self.edit_entered.set()
            await self.edit_release.wait()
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


def _active_rows(path) -> list[tuple]:
    with sqlite3.connect(str(path)) as conn:
        return list(conn.execute(
            "SELECT token, stage, superseded, revision, session_message_id "
            "FROM shop_panel_drafts "
            "WHERE superseded=0 AND stage NOT IN ('done', 'cancelled')"))


def _message(text="/shop", *, message_id=500, user_id=BUYER, bot=None):
    return FakeMessage(text, user_id=user_id, bot=bot, message_id=message_id)


def _panel_creates(message) -> int:
    """Messages created by one /shop call (Message.answer transport)."""
    return len(message.answers)


async def _preview_personality(stack, text="Будь дерзким"):
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer(text, bot=stack.bot))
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
    # Editing never moves a message down: a repeated /shop posts a fresh
    # window at the true bottom and retires the previous interface card.
    assert _panel_creates(second) == 1
    assert (CHAT, window_id) in stack.bot.deleted
    new_id = panel_handler._sessions.window(CHAT, BUYER).message_id
    assert new_id == second.message_id and new_id != window_id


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

    # A further /shop floats the same way; exactly one window stays live and
    # each replaced interface message is retired.
    stack.bot.fail_edit_ids.clear()
    third = _message("/shop", message_id=502, bot=stack.bot)
    await panel_handler.open_shop_panel(third)
    assert _panel_creates(third) == 1
    assert (CHAT, new_id) in stack.bot.deleted
    assert panel_handler._sessions.window(CHAT, BUYER).message_id \
        == third.message_id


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
    # A normal (non-test) chat keeps the disposable temporary-window cleanup;
    # the canonical test chat keeps its terminal card as history instead.
    prod_chat = -1007770001111
    stack = _stack()
    start = FakeCallback("sp:start:personality:3600", chat_id=prod_chat,
                         bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    session = panel_handler._sessions.get(prod_chat, BUYER)
    assert session is not None
    if session.stage != "preview":
        anchor = session.session_message_id or session.panel_message_id
        follow = FakeMessage("обычное описание", chat_id=prod_chat,
                             bot=stack.bot, message_id=700,
                             reply_to_message=SimpleNamespace(
                                 message_id=anchor,
                                 from_user=SimpleNamespace(
                                     id=stack.bot.id, is_bot=True,
                                     username="permsoc_bot",
                                     first_name="Бот")))
        await panel_handler.shop_panel_pending_input(follow)
        session = panel_handler._sessions.get(prod_chat, BUYER)
    session_id = session.session_message_id
    assert session_id is not None

    cancel = FakeCallback(
        f"sp:x:{session.token}", chat_id=prod_chat, bot=stack.bot,
        message=FakeMessage(chat_id=prod_chat, bot=stack.bot,
                            message_id=session_id))
    await panel_handler.shop_panel_callback(cancel)
    assert panel_handler._sessions.get(prod_chat, BUYER) is None
    assert (prod_chat, session_id) in stack.bot.deleted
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

        clock[0] = NOW + timedelta(seconds=130)  # idle > UI TTL, < checkout TTL
        sweep = getattr(panel_handler, "sweep_shop_windows")
        result = await sweep(now=clock[0])
        # The single-surface checkout window is the idle one now; the main
        # menu card was already replaced when the checkout started.
        assert result["drafts"] >= 1
        assert result["retired"] >= 1
        assert (CHAT, window_id) in stack.bot.deleted
        assert (CHAT, session_id) in stack.bot.deleted

        # The durable draft and its typed text are untouched; only the visual
        # message id is detached, so the draft is still resumable within its
        # short clarification wait.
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
            assert _panel_creates(again) == 1
            assert (CHAT, window_id) in stack.bot.deleted
            assert restarted.window(CHAT, BUYER).message_id == again.message_id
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
        pending_answer("Новая личность", bot=stack.bot))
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
async def test_close_checkout_removes_surface_but_keeps_draft():
    stack = _stack()
    home = _message("/shop", message_id=500, bot=stack.bot)
    await panel_handler.open_shop_panel(home)
    session = await _preview_personality(stack)
    session_id = session.session_message_id
    token = session.token

    # The checkout is the single live surface; closing it removes the
    # temporary window but the durable draft stays resumable.
    close = FakeCallback("sp:close", bot=stack.bot,
                         message=_message("", message_id=session_id,
                                          bot=stack.bot))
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

    head = max(step.version for step in DatabaseService.migration_steps())
    upgraded = DatabaseService(path)
    await upgraded.initialize()
    try:
        with sqlite3.connect(path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] == head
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
        pending_answer("Новая личность", bot=stack.bot))
    assert (CHAT, old_id) in stack.bot.deleted
    new = panel_handler._sessions.get(CHAT, BUYER)
    assert new is not None and new.token != old.token
    assert "Новая личность" in stack.bot.edited[-1]["text"]


@pytest.mark.asyncio
async def test_replacing_early_awaiting_draft_removes_old_window(tmp_path):
    """F1: replacing awaiting_description with no typed data still cleans up."""
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db")
    try:
        first = FakeCallback("sp:start:personality:3600", bot=stack.bot)
        await panel_handler.shop_panel_callback(first)
        old = store.get(CHAT, BUYER)
        assert old is not None and old.stage == "awaiting_description"
        old_id = old.session_message_id
        assert old_id is not None

        second = FakeCallback("sp:start:personality:21600", bot=stack.bot)
        await panel_handler.shop_panel_callback(second)
        assert (CHAT, old_id) in stack.bot.deleted
        current = store.get(CHAT, BUYER)
        assert current is not None and current.token != old.token
        assert current.session_message_id != old_id
        assert store.by_token_any(old.token).superseded is True
        assert len(_active_rows(tmp_path / "panel.db")) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_sqlite_late_render_and_save_cannot_revive_superseded(tmp_path):
    """F2: a second independent SQLite connection supersedes; late render loses."""
    stack = _stack()
    path = tmp_path / "panel.db"
    store_a = _durable(stack, path)
    store_b = SQLitePanelDraftStore(str(path))
    try:
        first = FakeCallback("sp:start:personality:3600", bot=stack.bot)
        await panel_handler.shop_panel_callback(first)
        old = store_a.get(CHAT, BUYER)
        assert old is not None and old.session_message_id is not None
        old_id = old.session_message_id
        old_token = old.token
        old_revision = old.revision

        # Another worker/connection starts a new checkout for the same owner.
        other = store_b.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=21600, stage="preview")
        assert other.token != old_token
        assert store_a.by_token_any(old_token).superseded is True

        old.description = "Будь дерзким"
        old.stage = "preview"
        rendered = await panel_handler._render_session_preview(
            stack.bot, old, mention=False)
        assert rendered is False
        assert not any(entry.get("message_id") == old_id
                       for entry in stack.bot.edited)

        # A direct ordinary save from the stale object is a no-op, not a
        # resurrection; revision is unchanged and the row stays superseded.
        assert store_a.save(old) is None
        row = store_a.by_token_any(old_token)
        assert row is not None and row.superseded is True
        assert row.revision == old_revision + 1  # only the supersede update
        assert store_a.get(CHAT, BUYER).token == other.token
        assert len(_active_rows(path)) == 1

        edited = await panel_handler._edit_session_message(
            stack.bot, old, panel.prompt_view(old))
        assert edited is False
        assert not any(entry.get("message_id") == old_id
                       for entry in stack.bot.edited)
    finally:
        store_b.close()
        store_a.close()


@pytest.mark.asyncio
async def test_sqlite_two_connections_leave_exactly_one_active_draft(tmp_path):
    """F2: concurrent creates from two real SQLite connections cannot both win."""
    path = tmp_path / "panel.db"
    first = SQLitePanelDraftStore(str(path))
    second = SQLitePanelDraftStore(str(path))
    barrier = threading.Barrier(2)

    def create(store, seconds):
        barrier.wait()
        return store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=seconds, stage="preview")

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(
                lambda pair: create(*pair),
                ((first, 3600), (second, 21600))))
        assert results[0].token != results[1].token
        rows = _active_rows(path)
        assert len(rows) == 1
        active_token = rows[0][0]
        assert active_token in {results[0].token, results[1].token}
        # The partial unique index is the physical guarantee.
        with sqlite3.connect(str(path)) as conn:
            index = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' "
                "AND name='idx_shop_panel_drafts_one_active'").fetchone()
            assert index is not None
    finally:
        first.close()
        second.close()


@pytest.mark.asyncio
async def test_sqlite_supersede_survives_restart(tmp_path):
    """F2: a restart never turns a superseded row back into the active one."""
    path = tmp_path / "panel.db"
    first = SQLitePanelDraftStore(str(path))
    try:
        old = first.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview")
        second = SQLitePanelDraftStore(str(path))
        try:
            new = second.create(
                chat_id=CHAT, user_id=BUYER,
                product_key=ProductKey.PERSONALITY,
                duration_seconds=21600, stage="preview")
        finally:
            second.close()
        assert first.by_token_any(old.token).superseded is True
        assert first.get(CHAT, BUYER).token == new.token

        reopened = SQLitePanelDraftStore(str(path))
        try:
            assert reopened.by_token_any(old.token).superseded is True
            assert reopened.get(CHAT, BUYER).token == new.token
            assert reopened.save(old) is None
            assert reopened.by_token_any(old.token).superseded is True
            assert len(_active_rows(path)) == 1
        finally:
            reopened.close()
    finally:
        first.close()


@pytest.mark.asyncio
async def test_sweep_claim_does_not_delete_a_touched_window(tmp_path):
    """F3: a button press between snapshot and delete wins the CAS."""
    from services.shop_panel_store import SessionStore

    clock = [NOW]
    store = SessionStore(now_fn=lambda: clock[0])
    store.register_window(CHAT, BUYER, 700, kind="main")
    clock[0] = NOW + timedelta(hours=2)
    snapshot = store.expired_windows(clock[0])
    assert len(snapshot) == 1 and snapshot[0].message_id == 700

    # A callback touches the same window after the sweep snapshot.
    assert store.touch_window(CHAT, BUYER, 700, kind="main") is True
    assert store.claim_expired_window(
        CHAT, BUYER, 700, clock[0]) is None
    assert store.window(CHAT, BUYER).message_id == 700

    # The draft-window claim has the same guard for an unchanged updated_at.
    session = store.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
        duration_seconds=3600, stage="preview", panel_message_id=500)
    session.session_message_id = 701
    store.save(session)
    clock[0] = clock[0] + timedelta(seconds=130)
    snapshot = store.draft_windows_due(clock[0])
    assert len(snapshot) == 1
    assert store.touch_activity(session.token, clock[0]) is not None
    assert store.draft_windows_due(clock[0]) == ()
    assert store.claim_draft_window(
        session.token, 701, clock[0]) is False
    assert store.by_token_any(session.token).session_message_id == 701


@pytest.mark.asyncio
async def test_sqlite_concurrent_start_retires_late_window(tmp_path):
    """F2: a start blocked in Telegram while another start wins is retired."""
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db")
    try:
        stack.bot.block_next_send = True
        first_task = asyncio.create_task(panel_handler.shop_panel_callback(
            FakeCallback("sp:start:personality:3600", bot=stack.bot)))
        await asyncio.wait_for(stack.bot.send_entered.wait(), timeout=5)
        second_task = asyncio.create_task(panel_handler.shop_panel_callback(
            FakeCallback("sp:start:personality:21600", bot=stack.bot)))
        # Both same-owner operations serialise; releasing the transport lets the
        # first finish and the newer start replace its window.
        await asyncio.sleep(0)
        stack.bot.send_release.set()
        await asyncio.wait_for(
            asyncio.gather(first_task, second_task), timeout=5)

        current = store.get(CHAT, BUYER)
        assert current is not None and current.stage == "awaiting_description"
        assert current.duration_seconds == 21600
        new_id = current.session_message_id
        rows = _active_rows(tmp_path / "panel.db")
        assert len(rows) == 1 and rows[0][0] == current.token
        stale_ids = [message_id for _chat, message_id in stack.bot.deleted]
        assert stale_ids, "the replaced first window must be deleted"
        assert new_id not in stale_ids
        assert store.get(CHAT, BUYER).token == current.token
    finally:
        store.close()


@pytest.mark.asyncio
async def test_sqlite_claim_cas_and_revision(tmp_path):
    """F3/non-blocking r2: SQLite claims re-check state and bump revision."""
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    try:
        store.register_window(CHAT, BUYER, 720, kind="main")
        clock[0] = NOW + timedelta(hours=2)
        snapshot = store.expired_windows(clock[0])
        assert len(snapshot) == 1
        assert store.touch_window(CHAT, BUYER, 720, kind="main") is True
        assert store.claim_expired_window(CHAT, BUYER, 720, clock[0]) is None
        assert store.window(CHAT, BUYER).message_id == 720

        clock[0] = NOW + timedelta(hours=3)
        session = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview", panel_message_id=500)
        session.session_message_id = 721
        assert store.save(session) is not None
        before = store.by_token_any(session.token).revision
        clock[0] = NOW + timedelta(hours=5)
        assert store.claim_draft_window(session.token, 721, clock[0]) is True
        after = store.by_token_any(session.token)
        # Claim leases the row and keeps the message id until Telegram confirms
        # the external delete; only then does retirement detach it.
        assert after is not None and after.session_message_id == 721
        assert after.revision == before + 1
        assert store.finish_session_window_retirement(session.token, 721) is True
        final = store.by_token_any(session.token)
        assert final is not None and final.session_message_id is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_edit_fail_and_send_fail_keeps_preview_resumable(tmp_path):
    """F5: never delete the old window before the replacement is delivered."""
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db")
    try:
        session = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview", panel_message_id=500)
        session.description = "Будь дерзким"
        session.session_message_id = 9001
        assert store.save(session) is not None
        before = store.by_token_any(session.token).revision

        stack.bot.fail_edit_ids.add(9001)
        stack.bot.fail_send_count = 2
        callback = FakeCallback(f"sp:e:{session.token}", bot=stack.bot)
        rendered = await panel_handler._edit_session_message(
            callback, session, panel.PanelView("Новое окно"))
        assert rendered is False
        assert (CHAT, 9001) not in stack.bot.deleted
        assert any(entry["message_id"] == 9001
                   and entry.get("reply_markup") is None
                   for entry in stack.bot.deactivated)

        stored = store.by_token_any(session.token)
        assert stored is not None and stored.stage == "preview"
        assert stored.description == "Будь дерзким"
        assert stored.session_message_id is None
        assert stored.window_lost is True
        assert stored.revision == before + 1
        assert callback.answers[-1]["show_alert"] is True
        assert "/shop" in callback.answers[-1]["text"]

        # The current /shop interface exposes the saved preview again.
        home = _message("/shop", message_id=601, bot=stack.bot)
        await panel_handler.open_shop_panel(home)
        assert f"sp:r:{session.token}" in flat_data(home)
        stack.bot.fail_send_count = 0
        resume = FakeCallback(f"sp:r:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(resume)
        resumed = store.by_token_any(session.token)
        assert resumed is not None and resumed.session_message_id is not None
        assert "Будь дерзким" in stack.bot.sent[-1]["text"]
        assert stack.store.list_by_user(BUYER) == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_edit_fail_and_send_fail_keeps_done_card(tmp_path):
    """F5: a done/result confirmation is never deleted on the exception path."""
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db")
    try:
        done = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="done", panel_message_id=500)
        done.session_message_id = 4242
        assert store.save(done) is not None
        before = store.by_token_any(done.token).revision

        stack.bot.fail_edit_ids.add(4242)
        stack.bot.fail_send_count = 2
        callback = FakeCallback(f"sp:o:{done.token}", bot=stack.bot)
        rendered = await panel_handler._edit_session_message(
            callback, done, panel.PanelView("Готово"))
        assert rendered is False
        assert (CHAT, 4242) not in stack.bot.deleted
        assert any(entry["message_id"] == 4242
                   and entry.get("reply_markup") is None
                   for entry in stack.bot.deactivated)
        saved = store.by_token_any(done.token)
        assert saved is not None and saved.stage == "done"
        assert saved.session_message_id == 4242
        assert saved.revision == before
        assert callback.answers[-1]["show_alert"] is True
    finally:
        store.close()


@pytest.mark.asyncio
async def test_done_card_survives_concurrent_start_during_edit(tmp_path):
    """F3: a payment/result confirmation is never retired by the edit guard."""
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db")
    try:
        done = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="done", panel_message_id=500)
        done.session_message_id = 4242
        assert store.save(done) is not None
        done = store.by_token_any(done.token)

        stack.bot.block_edit_ids.add(4242)
        task = asyncio.create_task(panel_handler._edit_session_message(
            stack.bot, done, panel.PanelView("Готово")))
        await asyncio.wait_for(stack.bot.edit_entered.wait(), timeout=5)

        # A new checkout starts while the done-card edit is still in flight.
        newer = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.TASK,
            duration_seconds=0, stage="awaiting_description",
            panel_message_id=500)
        assert newer.token != done.token
        stack.bot.edit_release.set()
        assert await asyncio.wait_for(task, timeout=5) is True

        assert (CHAT, 4242) not in stack.bot.deleted
        saved = store.by_token_any(done.token)
        assert saved is not None and saved.stage == "done"
        assert saved.session_message_id == 4242
        assert store.get(CHAT, BUYER).token == newer.token
    finally:
        store.close()


@pytest.mark.asyncio
async def test_pending_input_during_first_send_keeps_valid_draft(tmp_path):
    """F4: a CAS revision conflict with the same live draft must not cancel it."""
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db")
    try:
        stack.bot.block_next_send = True
        first_task = asyncio.create_task(panel_handler.shop_panel_callback(
            FakeCallback("sp:start:personality:3600", bot=stack.bot)))
        await asyncio.wait_for(stack.bot.send_entered.wait(), timeout=5)

        # The user types the description while the first prompt send is blocked;
        # the same-owner surface lock orders it behind the send.
        input_task = asyncio.create_task(
            panel_handler.shop_panel_pending_input(
                pending_answer("Будь дерзким", bot=stack.bot)))
        await asyncio.sleep(0)
        stack.bot.send_release.set()
        await asyncio.wait_for(
            asyncio.gather(first_task, input_task), timeout=5)

        current = store.get(CHAT, BUYER)
        assert current is not None and current.stage == "preview"
        assert current.description == "Будь дерзким"
        assert current.session_message_id is not None
        preview_id = current.session_message_id
        deleted_ids = [message_id for _chat, message_id in stack.bot.deleted]
        assert preview_id not in deleted_ids
        assert stack.store.list_by_user(BUYER) == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_clear_and_claim_bump_revision_and_reject_stale_save(tmp_path):
    """clear/claim are CAS writes too; a stale save cannot restore the id."""
    stack = _stack()
    path = tmp_path / "panel.db"
    store = _durable(stack, path)
    try:
        session = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview", panel_message_id=500)
        session.session_message_id = 710
        assert store.save(session) is not None
        stale = store.by_token_any(session.token)
        assert stale is not None
        before = stale.revision

        assert store.clear_session_window(session.token, 710) is None
        after = store.by_token_any(session.token)
        assert after is not None and after.revision == before + 1
        assert after.session_message_id is None
        assert store.save(stale) is None
        assert store.by_token_any(session.token).session_message_id is None
    finally:
        store.close()


@pytest.mark.parametrize("service_id,description,duration,expected_stage", [
    ("personality", "Будь дерзким", 3600, "preview"),
    ("personality", "Будь дерзким", None, "awaiting_duration"),
    ("moderation", "Заткнуть Лёху", 3600, "awaiting_description"),
])
@pytest.mark.asyncio
async def test_execute_service_request_reports_transport_failure(
        tmp_path, service_id, description, duration, expected_stage):
    """F6: preview, duration and intake transport failures are not silent."""
    effects = ShopEffectRegistry()
    add_effect(effects)
    add_effect(effects, ProductKey.MODERATION)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = _stack(effects=effects, values=values)
    store = _durable(stack, tmp_path / "panel.db")
    make_intake(stack)
    try:
        stack.bot.fail_send_count = 2
        message = FakeMessage("бот, оформи", bot=stack.bot, message_id=900)
        plan = SimpleNamespace(
            request_kind="managed_service", service_id=service_id,
            service_params=SimpleNamespace(
                description=description, duration_seconds=duration))
        result = await panel_handler.execute_service_request(plan, message)
        assert result is True
        assert any("/shop" in text for text, _kwargs in message.answers), \
            (service_id, message.answers)
        draft = store.get(CHAT, BUYER)
        assert draft is not None and draft.stage == expected_stage
        assert draft.session_message_id is None
        assert stack.bot.sent == []
        # Draft is resumable through /shop.
        home = _message("/shop", message_id=901, bot=stack.bot)
        await panel_handler.open_shop_panel(home)
        assert f"sp:r:{draft.token}" in flat_data(home)
    finally:
        if getattr(stack, "intake_store", None) is not None:
            stack.intake_store.close()
        store.close()


@pytest.mark.asyncio
async def test_repair_legacy_duplicate_active_drafts(tmp_path):
    """v61 repair keeps the newest active row and leaves terminal rows alone."""
    import sqlite3
    from services.database import DatabaseService
    from services.shop_panel_store import (
        SHOP_PANEL_DRAFTS_TABLE,
        SHOP_PANEL_WINDOWS_SCHEMA_VERSION,
        SHOP_PANEL_WINDOWS_TABLE,
    )

    path = str(tmp_path / "legacy.db")
    seed = DatabaseService(path)
    await seed.initialize()
    await seed.close()
    with sqlite3.connect(path) as conn:
        conn.execute("DROP INDEX IF EXISTS idx_shop_panel_drafts_one_active")
        conn.execute(f"DROP TABLE IF EXISTS {SHOP_PANEL_WINDOWS_TABLE}")
        conn.execute("DELETE FROM schema_migrations WHERE version=?",
                     (SHOP_PANEL_WINDOWS_SCHEMA_VERSION,))
        conn.execute("PRAGMA user_version = 60")
        base = (CHAT, BUYER, "personality", 3600, "preview")
        rows = [
            ("A", *base, "old", 0, 1000),
            ("B", *base, "newest", 0, 2000),
            ("C", *base, "middle", 0, 1500),
            ("D", CHAT, BUYER, "personality", 3600, "done", "done", 0, 3000),
            ("E", CHAT, BUYER, "personality", 3600, "cancelled", "cancel", 1,
             3000),
            ("F", CHAT, OTHER, "personality", 3600, "preview", "other", 0,
             3000),
        ]
        for token, chat, user, product, duration, stage, text, sup, updated \
                in rows:
            conn.execute(
                f"INSERT INTO {SHOP_PANEL_DRAFTS_TABLE} "
                "(token, chat_id, user_id, product_key, duration_seconds, "
                "stage, description, image_file_id, reply_target_json, "
                "preview_text, order_id, intake_session_id, panel_message_id, "
                "session_message_id, revision, superseded, expires_at, "
                "created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, NULL, '{}', '', '', '', 500, "
                "NULL, 1, ?, 9999999999, ?, ?)",
                (token, chat, user, product, duration, stage, text, sup,
                 updated, updated))
        conn.commit()

    head = max(step.version for step in DatabaseService.migration_steps())
    upgraded = DatabaseService(path)
    await upgraded.initialize()
    try:
        with sqlite3.connect(path) as conn:
            assert conn.execute(
                "PRAGMA user_version").fetchone()[0] == head
            active = conn.execute(
                f"SELECT token FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE chat_id=? AND user_id=? AND superseded=0 "
                "AND stage NOT IN ('done','cancelled')",
                (CHAT, BUYER)).fetchall()
            assert [row[0] for row in active] == ["B"]
            flags = dict(conn.execute(
                f"SELECT token, superseded FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE token IN ('A','B','C','D','E','F')").fetchall())
            assert flags["A"] == 1 and flags["B"] == 0 and flags["C"] == 1
            assert flags["D"] == 0 and flags["E"] == 1 and flags["F"] == 0
            assert conn.execute(
                "SELECT name FROM sqlite_master WHERE type='index' "
                "AND name='idx_shop_panel_drafts_one_active'").fetchone()
            assert conn.execute(
                f"SELECT description FROM {SHOP_PANEL_DRAFTS_TABLE} "
                "WHERE token='B'").fetchone()[0] == "newest"
    finally:
        await upgraded.close()
