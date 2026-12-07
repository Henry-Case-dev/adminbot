"""SHOP-INTERFACE-LIFECYCLE-01 — durable panel drafts (schema v58).

These tests reproduce the production "dead confirm": a visible preview must
survive ``/shop`` reopen, another product, and a handler/store restart, and a
stale/expired callback must be recoverable instead of a dead alert.  They also
cover idempotent confirmation and per-user isolation.
"""
from __future__ import annotations

import asyncio
import sqlite3
from datetime import timedelta

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.database import DatabaseService
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_orders import OrderStatus
from services.shop_panel_store import (
    SHOP_PANEL_DRAFTS_MIGRATION_STEP_NAME,
    SHOP_PANEL_DRAFTS_SCHEMA_VERSION,
    SHOP_PANEL_DRAFTS_TABLE,
    SQLitePanelDraftStore,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    OTHER,
    FakeCallback,
    FakeMessage,
    add_effect,
    flat_labels,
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


def _durable(stack, path, *, now_fn=None):
    store = SQLitePanelDraftStore(str(path), now_fn=now_fn)
    panel_handler.setup_shop_panel(stack.service, store=store)
    return store


def _hold_write_lock(path):
    conn = sqlite3.connect(str(path), timeout=0)
    conn.execute("PRAGMA busy_timeout=0")
    conn.execute("BEGIN IMMEDIATE")
    return conn


def test_panel_read_path_does_not_require_write_lock(tmp_path):
    """A read must not UPDATE/COMMIT: with a concurrent writer it used to
    raise ``database is locked`` and drop message routing."""
    path = tmp_path / "panel.db"
    store = SQLitePanelDraftStore(str(path))
    try:
        session = store.create(
            chat_id=CHAT, user_id=BUYER,
            product_key=ProductKey.MODERATION, duration_seconds=3600,
            stage="awaiting_description")
        store._conn.execute("PRAGMA busy_timeout=50")
        other = _hold_write_lock(path)
        try:
            assert store.get(CHAT, BUYER) is not None
            assert store.peek(CHAT, BUYER) is not None
            assert store.by_token_any(session.token) is not None
            assert store.by_token(session.token, CHAT, BUYER) is not None
        finally:
            other.rollback()
            other.close()
    finally:
        store.close()


@pytest.mark.asyncio
async def test_open_draft_does_not_swallow_ordinary_turn_under_lock(tmp_path):
    """An open ``awaiting_description`` draft is state, not a text mode; a
    concurrent writer must not make the router filter raise and lose the
    ordinary message."""
    stack = make_stack(effects=ShopEffectRegistry())
    path = tmp_path / "panel.db"
    store = _durable(stack, path)
    try:
        session = store.create(
            chat_id=CHAT, user_id=BUYER,
            product_key=ProductKey.MODERATION, duration_seconds=3600,
            stage="awaiting_description")
        message = FakeMessage("Да не парься, как сам вообще?")
        store._conn.execute("PRAGMA busy_timeout=50")
        other = _hold_write_lock(path)
        try:
            # The real aiogram-like filter and the pre-L1 hook must both return
            # False (normal L1 owns this turn), not raise and not consume.
            assert panel_handler._has_pending_session(message) is False
            assert await panel_handler.try_pending_session(
                None, message, message.text) is False
        finally:
            other.rollback()
            other.close()
        current = store.by_token_any(session.token)
        assert current is not None
        assert current.stage == "awaiting_description"
        assert current.description == ""
    finally:
        store.close()


async def _preview_personality(stack):
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь дерзким", bot=stack.bot))
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    return session


@pytest.mark.asyncio
async def test_preview_survives_reopen_shop_then_confirms_once(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    store = _durable(stack, tmp_path / "panel.db")
    try:
        session = await _preview_personality(stack)
        token = session.token
        # Opening /shop again must not invalidate the visible preview.
        await panel_handler.open_shop_panel(FakeMessage("/shop", bot=stack.bot))
        confirm = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert len(stack.bot.invoices) == 1
        assert len(stack.store.list_by_user(BUYER)) == 1
        assert "Ожидаю оплату" in stack.bot.edited[-1]["text"]
        # The draft is completed, not deleted; a repeated confirm is honest.
        again = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(again)
        assert len(stack.bot.invoices) == 1
        assert "уже оформлен" in again.answers[-1]["text"].lower()
    finally:
        store.close()


@pytest.mark.asyncio
async def test_free_task_preview_survives_reopen_then_confirm(tmp_path):
    """Exact production scenario: free task preview, /shop reopen, confirm."""
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = make_stack(effects=effects, values=values)
    store = _durable(stack, tmp_path / "panel.db")
    try:
        start = FakeCallback("sp:start:task:0", bot=stack.bot)
        await panel_handler.shop_panel_callback(start)
        await panel_handler.shop_panel_pending_input(
            pending_answer("Поручение: считай до десяти", bot=stack.bot))
        session = panel_handler._sessions.get(CHAT, BUYER)
        assert session is not None and session.stage == "preview"
        token = session.token
        await panel_handler.open_shop_panel(FakeMessage("/shop", bot=stack.bot))
        confirm = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.AUTHORIZED_UNPAID
        assert stack.bot.invoices == []
        assert "Поручение принято" in stack.bot.edited[-1]["text"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_preview_survives_restart_and_new_store_instance(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    path = tmp_path / "panel.db"
    store = _durable(stack, path)
    try:
        session = await _preview_personality(stack)
        token = session.token
        persisted = store.by_token_any(token)
        assert persisted is not None and persisted.session_message_id
        session_message_id = persisted.session_message_id
        store.close()
        # Simulate a bot restart: a new store/handler instance on the same DB.
        restarted = _durable(stack, path)
        try:
            confirm = FakeCallback(f"sp:c:{token}", bot=stack.bot)
            await panel_handler.shop_panel_callback(confirm)
            assert len(stack.bot.invoices) == 1
            assert len(stack.store.list_by_user(BUYER)) == 1
            # The same registered panel message is edited, not a new one.
            assert stack.bot.edited[-1]["message_id"] == session_message_id
        finally:
            restarted.close()
    finally:
        try:
            store.close()
        except Exception:
            pass


@pytest.mark.asyncio
async def test_edit_and_cancel_resolve_by_token_after_restart(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    path = tmp_path / "panel.db"
    store = _durable(stack, path)
    try:
        session = await _preview_personality(stack)
        token = session.token
        store.close()
        restarted = _durable(stack, path)
        try:
            edit = FakeCallback(f"sp:e:{token}", bot=stack.bot)
            await panel_handler.shop_panel_callback(edit)
            assert "Текущее описание" in stack.bot.edited[-1]["text"]
            assert restarted.by_token_any(token).stage == "awaiting_description"
            cancel = FakeCallback(f"sp:x:{token}", bot=stack.bot)
            await panel_handler.shop_panel_callback(cancel)
            assert "Оформление отменено" in stack.bot.edited[-1]["text"]
            assert restarted.by_token_any(token).stage == "cancelled"
            assert stack.store.list_by_user(BUYER) == []
        finally:
            restarted.close()
    finally:
        try:
            store.close()
        except Exception:
            pass


@pytest.mark.asyncio
async def test_other_product_supersedes_but_old_preview_is_recoverable(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects)
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = make_stack(effects=effects, values=values)
    store = _durable(stack, tmp_path / "panel.db")
    try:
        old = await _preview_personality(stack)
        old_token = old.token
        # Start another product; the old preview must not become a dead button.
        start = FakeCallback("sp:start:task:0", bot=stack.bot)
        await panel_handler.shop_panel_callback(start)
        stale = FakeCallback(f"sp:c:{old_token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(stale)
        assert stack.bot.invoices == []
        assert "сохранено" in stale.message.edited[-1][0]
        assert "Продолжить" in flat_labels(stale.message)
        assert "Будь дерзким" in stale.message.edited[-1][0]
        # Resume restores the old typed draft and its confirm works.
        resume = FakeCallback(f"sp:r:{old_token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(resume)
        assert "Будь дерзким" in stack.bot.edited[-1]["text"]
        confirm = FakeCallback(f"sp:c:{old_token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert len(stack.bot.invoices) == 1
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].product_key is ProductKey.PERSONALITY
    finally:
        store.close()


@pytest.mark.asyncio
async def test_double_and_concurrent_confirm_create_at_most_one_order(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    store = _durable(stack, tmp_path / "panel.db")
    try:
        session = await _preview_personality(stack)
        token = session.token
        first = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        second = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await asyncio.gather(
            panel_handler.shop_panel_callback(first),
            panel_handler.shop_panel_callback(second))
        assert len(stack.bot.invoices) == 1
        assert len(stack.store.list_by_user(BUYER)) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_foreign_user_cannot_confirm_cancel_or_resume(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    store = _durable(stack, tmp_path / "panel.db")
    try:
        session = await _preview_personality(stack)
        token = session.token
        for data in (f"sp:c:{token}", f"sp:x:{token}", f"sp:r:{token}"):
            foreign = FakeCallback(data, user_id=OTHER, bot=stack.bot)
            await panel_handler.shop_panel_callback(foreign)
            assert foreign.answers[-1]["show_alert"] is True
            assert "другого участника" in foreign.answers[-1]["text"]
        assert stack.bot.invoices == []
        owner_view = panel_handler._sessions.get(CHAT, BUYER)
        assert owner_view is not None and owner_view.stage == "preview"
        owner = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(owner)
        assert len(stack.bot.invoices) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_expired_draft_is_not_deleted_and_refreshes(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    clock = [NOW]
    store = _durable(stack, tmp_path / "panel.db", now_fn=lambda: clock[0])
    try:
        session = await _preview_personality(stack)
        token = session.token
        clock[0] = NOW + timedelta(days=2)
        stale = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(stale)
        assert stack.bot.invoices == []
        text = stale.message.edited[-1][0]
        assert "устарело" in text.lower()
        assert "Обновить" in flat_labels(stale.message)
        assert "Будь дерзким" in text
        # Expiry changed only transient UI; the durable row/text still exist.
        row = store.by_token_any(token)
        assert row is not None and row.description == "Будь дерзким"
        refresh = FakeCallback(f"sp:rf:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(refresh)
        refreshed = stack.bot.edited[-1]
        assert "Будь дерзким" in refreshed["text"]
        assert "Подтвердить и оплатить" in [
            button.text for row in refreshed["reply_markup"].inline_keyboard
            for button in row]
        confirm = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert len(stack.bot.invoices) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_free_task_copy_and_same_message_status_refresh(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = make_stack(effects=effects, values=values)
    store = _durable(stack, tmp_path / "panel.db")
    try:
        card = FakeCallback("sp:p:task", bot=stack.bot)
        await panel_handler.shop_panel_callback(card)
        card_text = card.message.edited[-1][0]
        assert "Запустить поручение" in flat_labels(card.message)
        assert "Получить бесплатно" not in flat_labels(card.message)
        assert "Оплата звёздами Telegram" not in card_text

        start = FakeCallback("sp:start:task:0", bot=stack.bot)
        await panel_handler.shop_panel_callback(start)
        await panel_handler.shop_panel_pending_input(
            pending_answer("Полить цветы", bot=stack.bot))
        session = panel_handler._sessions.get(CHAT, BUYER)
        preview_edit = stack.bot.edited[-1]
        preview_text = preview_edit["text"]
        assert "Оплата звёздами Telegram" not in preview_text
        preview_labels = [
            button.text for row in preview_edit["reply_markup"].inline_keyboard
            for button in row]
        assert "Запустить поручение" in preview_labels
        confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        accepted_edit = stack.bot.edited[-1]
        accepted = accepted_edit["text"]
        assert "Поручение принято" in accepted
        assert "Бесплатный запуск" in accepted
        order = stack.store.list_by_user(BUYER)[0]
        assert order.status is OrderStatus.AUTHORIZED_UNPAID
        refresh_data = [
            button.callback_data
            for row in accepted_edit["reply_markup"].inline_keyboard
            for button in row if button.callback_data]
        assert f"sp:o:{order.order_id}" in refresh_data

        # Read-only status refresh edits the same message; no new order.
        executing = stack.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="lifecycle-exec", now=NOW)
        refresh = FakeCallback(f"sp:o:{order.order_id}", bot=stack.bot)
        await panel_handler.shop_panel_callback(refresh)
        assert "Выполняю поручение" in refresh.message.edited[-1][0]
        delivered = stack.orders.mark_delivered(
            executing.order_id, expected_version=executing.version,
            idempotency_key="lifecycle-delivered", execution_ref="done-1",
            now=NOW)
        done = FakeCallback(f"sp:o:{delivered.order_id}", bot=stack.bot)
        await panel_handler.shop_panel_callback(done)
        assert "Выполнено" in done.message.edited[-1][0]
        assert len(stack.store.list_by_user(BUYER)) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_same_chat_users_have_independent_drafts(tmp_path):
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    store = _durable(stack, tmp_path / "panel.db")
    try:
        first = await _preview_personality(stack)
        other_start = FakeCallback(
            "sp:start:personality:3600", user_id=OTHER, bot=stack.bot)
        await panel_handler.shop_panel_callback(other_start)
        await panel_handler.shop_panel_pending_input(
            pending_answer("Будь добрее", user_id=OTHER, bot=stack.bot))
        second = panel_handler._sessions.get(CHAT, OTHER)
        assert second is not None and second.token != first.token
        assert panel_handler._sessions.get(CHAT, BUYER).description == "Будь дерзким"
        buyer = FakeCallback(f"sp:c:{first.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(buyer)
        assert len(stack.bot.invoices) == 1
        assert stack.store.list_by_user(BUYER)
        assert stack.store.list_by_user(OTHER) == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_schema_v58_applies_and_drafts_table_exists(tmp_path):
    service = DatabaseService(str(tmp_path / "migration.db"))
    await service.initialize()
    try:
        cursor = await service.db.execute("PRAGMA user_version")
        row = await cursor.fetchone()
        assert int(row[0]) >= SHOP_PANEL_DRAFTS_SCHEMA_VERSION
        cursor = await service.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")
        names = {str(item["name"]) for item in await cursor.fetchall()}
        assert SHOP_PANEL_DRAFTS_TABLE in names
        cursor = await service.db.execute(
            "SELECT name FROM schema_migrations WHERE version=?",
            (SHOP_PANEL_DRAFTS_SCHEMA_VERSION,))
        applied = await cursor.fetchone()
        assert applied is not None
        assert applied["name"] == SHOP_PANEL_DRAFTS_MIGRATION_STEP_NAME
        cursor = await service.db.execute(
            f"PRAGMA table_info({SHOP_PANEL_DRAFTS_TABLE})")
        columns = {str(item["name"]) for item in await cursor.fetchall()}
        assert {
            "token", "chat_id", "user_id", "product_key", "duration_seconds",
            "description", "image_file_id", "preview_text", "order_id",
            "stage", "expires_at", "revision", "panel_message_id",
            "session_message_id",
        } <= columns
        # Re-running the migration head is a no-op, not a duplicate.
        await service.initialize()
        cursor = await service.db.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version=?",
            (SHOP_PANEL_DRAFTS_SCHEMA_VERSION,))
        assert (await cursor.fetchone())[0] == 1
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_v57_copy_upgrades_to_v58_without_touching_orders(tmp_path):
    """Production 2.58.297 is v57; a copy upgrades additively to the head.

    SHOP-CONFLICT-MODEL-01 adds v59 after v58, so a natural v57 copy now lands
    on 59 in one run; v58's table/data/order rows are still untouched and both
    v58 and v59 are recorded once.
    """
    path = str(tmp_path / "v57-copy.db")
    seed = DatabaseService(path)
    await seed.initialize()
    await seed.close()
    import sqlite3

    with sqlite3.connect(path) as conn:
        conn.execute(f"DROP TABLE IF EXISTS {SHOP_PANEL_DRAFTS_TABLE}")
        conn.execute("DELETE FROM schema_migrations WHERE version=?",
                     (SHOP_PANEL_DRAFTS_SCHEMA_VERSION,))
        conn.execute("DROP TABLE IF EXISTS shop_replacements")
        conn.execute("DROP TABLE IF EXISTS shop_service_claims")
        conn.execute("DELETE FROM schema_migrations WHERE version=59")
        conn.execute("CREATE TABLE release_marker (value TEXT)")
        conn.execute("INSERT INTO release_marker VALUES ('keep-me')")
        conn.execute("PRAGMA user_version = 57")
        conn.commit()

    upgraded = DatabaseService(path)
    await upgraded.initialize()
    try:
        with sqlite3.connect(path) as conn:
            assert conn.execute("PRAGMA user_version").fetchone()[0] >= 58
            assert conn.execute(
                "SELECT value FROM release_marker").fetchone()[0] == "keep-me"
            names = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            assert SHOP_PANEL_DRAFTS_TABLE in names
            assert {"shop_orders", "shop_checkout_sessions"} <= names
            assert {"shop_service_claims", "shop_replacements"} <= names
            assert conn.execute(
                "SELECT COUNT(*) FROM schema_migrations WHERE version=58"
            ).fetchone()[0] == 1
    finally:
        await upgraded.close()
