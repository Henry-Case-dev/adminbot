"""EPIC-SHOP-01 — durable store, Telegram adapter и free/admin пути.

Оффлайн: SQLite tmp-файл, fake Telegram bot, fake execution queue, fake
grants. Реальные Stars/Telegram не используются.
"""
from __future__ import annotations

import asyncio
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services.database import DatabaseService
from services.param_catalog import get_by_pg_key
from services.shop_catalog import (
    AuthorizationSource,
    MappingSettings,
    OfferContext,
    OfferUnavailable,
    ProductKey,
    UnavailableReason,
    ShopCatalog,
    ViewerContext,
)
from services.shop_grants import ActionGrantsPort
from services.shop_orders import (
    DuplicatePaymentError,
    FinancialState,
    OrderService,
    OrderStatus,
    OrderVersionConflict,
)
from services.shop_service import (
    AdminRequired,
    MIN_PAYLOAD_SECRET_BYTES,
    NoInvoiceRequired,
    ShopPaymentService,
    resolve_payload_secret,
)
from services.shop_store import (
    SHOP_SCHEMA_VERSION,
    SQLiteShopStore,
)
from services.stars_payments import (
    DuplicateRefundError,
    LedgerKind,
    PaymentConfigError,
    PriceChangedError,
    decode_invoice_payload,
    encode_invoice_payload,
    record_refund_result,
)

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
BUYER = 7001
SECRET = b"durable-shop-secret-0123456789"
XTR = "XTR"


def values() -> dict:
    return {
        "shop.products.personality.price_xtr": 100,
        "shop.products.task.price_xtr": 50,
        "shop.products.moderation.price_xtr": 75,
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.avatar.price_xtr": 80,
    }


class FakeBot:
    def __init__(self):
        self.invoices = []
        self.precheckout_answers = []
        self.messages = []
        self.refunds = []
        self.star_pages = []

    async def create_invoice_link(self, **kwargs):
        self.invoices.append({"mode": "link", **kwargs})
        return "https://t.me/invoice/test"

    async def send_invoice(self, **kwargs):
        self.invoices.append({"mode": "send", **kwargs})
        return {"invoice_id": "fake"}

    async def answer_pre_checkout_query(self, query_id, **kwargs):
        self.precheckout_answers.append({"query_id": query_id, **kwargs})

    async def refund_star_payment(self, *, user_id, telegram_payment_charge_id,
                                  request_timeout=None):
        self.refunds.append((int(user_id), str(telegram_payment_charge_id)))
        return True

    async def get_star_transactions(self, offset=0, limit=100,
                                    request_timeout=None):
        from types import SimpleNamespace
        index = int(offset or 0) // max(1, int(limit or 1))
        pages = self.star_pages or [[]]
        transactions = pages[index] if index < len(pages) else []
        return SimpleNamespace(transactions=list(transactions))


class FakeGrants:
    def __init__(self, *, admin=True, fail=False):
        self.admin = admin
        self.fail = fail
        self.issued = []
        self.managed = []

    async def is_global_admin(self, user_id, chat_id):
        return self.admin

    async def issue_for_order(self, order):
        if self.fail:
            return None
        grant_id = f"grant:{order.order_id}"
        self.issued.append((order.order_id, grant_id))
        return grant_id

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        self.managed.append((action_ref, grant_id, scope_key))
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        return True, ""


class FakeQueue:
    def __init__(self, *, fail=False):
        self.fail = fail
        self.orders = []

    async def enqueue(self, order, grant_id):
        if self.fail or not grant_id:
            return None
        job_id = f"job:{order.order_id}"
        self.orders.append((order.order_id, grant_id, job_id))
        return job_id


def make_stack(tmp_path, *, settings_values=None, secret=SECRET,
               grants=None, queue=None):
    store = SQLiteShopStore(str(tmp_path / "shop.db"))
    catalog = ShopCatalog(settings=MappingSettings(
        settings_values if settings_values is not None else values()))
    orders = OrderService(store, catalog, reservation_ttl=timedelta(minutes=15))
    bot = FakeBot()
    grants = grants or FakeGrants()
    queue = queue or FakeQueue()
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=bot,
        execution_queue=queue, grant_port=grants, secret=secret,
        now_fn=lambda: NOW)
    return store, catalog, orders, service, bot, grants, queue


def quote_order(orders, catalog, *, product=ProductKey.PERSONALITY,
                duration=None, chat=CHAT, viewer=None, context=None, now=NOW):
    draft = orders.create_draft(buyer_user_id=BUYER, product_key=product,
                                chat_id=chat, now=now)
    return orders.freeze_quote(
        draft.order_id,
        context=context or OfferContext(chat_id=chat, viewer=viewer),
        expected_version=draft.version, idempotency_key="quote",
        duration_seconds=duration, directives=(), now=now)


def awaiting_order(orders, catalog, **kwargs):
    quoted = quote_order(orders, catalog, **kwargs)
    return orders.begin_checkout(
        quoted.order_id, expected_version=quoted.version,
        idempotency_key="checkout", now=NOW)


def payload_for(order):
    quote = order.quote
    return encode_invoice_payload(order_id=order.order_id, nonce=quote.nonce,
                                  amount_xtr=quote.actual_price_xtr,
                                  secret=SECRET)


def buy(service, order, *, charge="charge-1"):
    quote = order.quote
    return service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=CHAT, currency=XTR,
        total_amount=quote.actual_price_xtr,
        invoice_payload=payload_for(order), charge_id=charge,
        paid_at=NOW + timedelta(minutes=1), now=NOW + timedelta(minutes=1))


# ---------------------------------------------------------------------------
# Migration v53
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_migration_v53_additive_and_idempotent(tmp_path):
    db = DatabaseService(str(tmp_path / "v53.db"))
    await db.initialize()
    try:
        # The fresh database must land exactly on the current head; v53 is the
        # shop step's own version, later additive steps may follow it.
        head = max(step.version for step in DatabaseService.migration_steps())
        cursor = await db.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] == head
        assert SHOP_SCHEMA_VERSION == 56
        cursor = await db.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('shop_orders','shop_order_events','shop_ledger',"
            "'shop_idempotency','shop_refund_tx_bindings',"
            "'shop_moderation_pricing_reservations',"
            "'shop_moderation_pricing_reservation_contributions') "
            "ORDER BY name")
        assert [row["name"] for row in await cursor.fetchall()] == [
            "shop_idempotency", "shop_ledger",
            "shop_moderation_pricing_reservation_contributions",
            "shop_moderation_pricing_reservations", "shop_order_events",
            "shop_orders", "shop_refund_tx_bindings"]
        cursor = await db.db.execute(
            "SELECT name FROM sqlite_master WHERE type='index' AND name LIKE "
            "'idx_shop_%' ORDER BY name")
        indexes = {row["name"] for row in await cursor.fetchall()}
        assert "idx_shop_orders_payment_charge" in indexes
        assert "idx_shop_ledger_confirmed_refund" in indexes
        assert "idx_shop_ledger_outbox" in indexes
        assert "idx_shop_refund_tx_entry" in indexes
        steps = {step.version: step.name
                 for step in DatabaseService.migration_steps()}
        assert steps[53] == "shop_durable_v53"

        # Повтор шага и раннера — no-op; книга миграций без дублей.
        await db._migrate_shop_v53()
        await db._migrate_shop_v53()
        await db._run_migrations()
        cursor = await db.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] == head
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version=53")
        assert (await cursor.fetchone())["c"] == 1
    finally:
        await db.close()


def test_grants_release_must_register_v52_before_shop_v53():
    """B7 assembly guard: grants present in the build => v52 must be a step."""
    import services.database as database_module

    if not database_module._action_grants_module_available():
        pytest.skip("grants v52 is merged by release assembly")
    steps = {step.version: step
             for step in DatabaseService.migration_steps()}
    assert 52 in steps
    assert 53 in steps
    assert steps[52].version < steps[53].version


@pytest.mark.asyncio
async def test_v53_head_without_grants_schema_fails_when_grants_merged(
        tmp_path, monkeypatch):
    """B7 guard: a shop-only v53 head must not silently skip v52 forever.

    The dangerous state is simulated explicitly (v53 ``user_version`` with no
    ``action_grants`` table), so the assertion does not depend on whether this
    checkout happens to contain the grants module.
    """
    import services.database as database_module

    path = tmp_path / "v53-no-grants.db"
    db = DatabaseService(str(path))
    await db.initialize()
    # Reproduce the shop-only v53 head regardless of what this build applied.
    await db.db.execute("DROP TABLE IF EXISTS action_grants")
    await db.db.execute("PRAGMA user_version = 53")
    await db.db.commit()
    await db.close()

    # Guard active (grants schema expected in this build): refuse to start.
    monkeypatch.setattr(database_module, "_action_grants_module_available",
                        lambda: True)
    reopened = DatabaseService(str(path))
    try:
        with pytest.raises(RuntimeError, match="v52"):
            await reopened.initialize()
    finally:
        await reopened.close()

    # Guard inactive (shop-only deployment without the grants module): the
    # same database is a legitimate shop-only head and must start.
    monkeypatch.setattr(database_module, "_action_grants_module_available",
                        lambda: False)
    shop_only = DatabaseService(str(path))
    try:
        await shop_only.initialize()
        head = max(step.version
                   for step in DatabaseService.migration_steps())
        cursor = await shop_only.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] == head
    finally:
        await shop_only.close()


@pytest.mark.asyncio
async def test_v53_existing_head_gains_refund_binding_table_additively(tmp_path):
    """The new refund-binding table is additive within v53 and idempotent."""
    from services.shop_store import SHOP_REFUND_TX_TABLE, SQLiteShopStore

    db_path = str(tmp_path / "v53-prior.db")
    db = DatabaseService(db_path)
    await db.initialize()
    # Simulate a database created by the previous v53 candidate: same
    # user_version, no refund-binding table.
    await db.db.execute(f"DROP TABLE IF EXISTS {SHOP_REFUND_TX_TABLE}")
    await db.db.execute("PRAGMA user_version = 53")
    await db.db.commit()
    await db.close()

    for _ in range(2):      # every open is a no-op, never a version bump
        store = SQLiteShopStore(db_path)      # ensure_schema runs on open
        try:
            assert store.refund_tx_bindings() == []
        finally:
            store.close()
        conn = sqlite3.connect(db_path)
        try:
            table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (SHOP_REFUND_TX_TABLE,)).fetchone()
            assert table is not None
            assert conn.execute("PRAGMA user_version").fetchone()[0] == 53
        finally:
            conn.close()


@pytest.mark.asyncio
async def test_shop_schema_v55_reservation_ownership_additive_and_idempotent(
        tmp_path):
    """Shop schema revision 55 adds per-order ownership additively.

    Simulates the actual 2.58.345 production state: global migrations are
    complete (``PRAGMA user_version`` equals the dynamic migration head)
    and neither reservation table exists. Opening the store must create both
    through the same additive reconcile path as every prior shop addition,
    without inventing a migration step or moving the global ``user_version``.
    """
    from services.shop_store import (
        SHOP_MODERATION_RESERVATION_DDL,
        SHOP_SCHEMA_VERSION as shop_schema_version,
        SQLiteShopStore,
    )

    table_name = "shop_moderation_pricing_reservations"
    contributions_table = (
        "shop_moderation_pricing_reservation_contributions")
    assert "CREATE TABLE IF NOT EXISTS " + table_name in \
        SHOP_MODERATION_RESERVATION_DDL
    assert shop_schema_version == 56

    db_path = str(tmp_path / "v54-shop.db")
    db = DatabaseService(db_path)
    await db.initialize()
    head = max(step.version for step in DatabaseService.migration_steps())
    try:
        # A 2.58.341/2.58.345 head has all global steps applied and no
        # reservation tables.
        await db.db.execute(f"DROP TABLE IF EXISTS {table_name}")
        await db.db.execute(f"DROP TABLE IF EXISTS {contributions_table}")
        await db.db.execute(f"PRAGMA user_version = {head}")
        await db.db.commit()
    finally:
        await db.close()

    for attempt in range(2):      # every open reconciles, never bumps the head
        key = f"moderation.pricing:chat:10:target:{20 + attempt}"
        base = 2_000_000_000
        until = base + 3_600
        store = SQLiteShopStore(db_path)
        try:
            assert store.moderation_reserved_until(key, now=base) is None
            store.reserve_moderation_restriction(
                key, until, order_id=f"order-v54-{attempt}", now=base)
            assert store.moderation_reserved_until(
                key, now=base) == until
            assert store.release_moderation_reservation(
                f"order-v54-{attempt}", resource_key=key, now=base) == 1
        finally:
            store.close()
        conn = sqlite3.connect(db_path)
        try:
            table = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (table_name,)).fetchone()
            assert table is not None
            assert conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                (contributions_table,)).fetchone() is not None
            assert conn.execute("PRAGMA user_version").fetchone()[0] == head
            # Additive reconcile creates no fake migration-book row.
            assert conn.execute(
                "SELECT COUNT(*) FROM schema_migrations WHERE version=?",
                (head,)).fetchone()[0] == 1
        finally:
            conn.close()


@pytest.mark.asyncio
async def test_v51_db_upgrades_to_v53_without_grant_tables(tmp_path):
    db = DatabaseService(str(tmp_path / "v53-upgrade.db"))
    await db.initialize()
    try:
        # Эмулируем состояние до shop-шага: v52 grants в этой ветке не
        # применён, но shop-схема уже создана; повторный раннер — no-op.
        await db.db.execute("PRAGMA user_version = 51")
        await db.db.commit()
        await db._run_migrations()
        cursor = await db.db.execute("PRAGMA user_version")
        assert (await cursor.fetchone())[0] == max(
            step.version for step in DatabaseService.migration_steps())
        # The shop step really ran: its tables and ledger row are present.
        cursor = await db.db.execute(
            "SELECT COUNT(*) AS c FROM schema_migrations WHERE version=53")
        assert (await cursor.fetchone())["c"] == 1
    finally:
        await db.close()


# ---------------------------------------------------------------------------
# Durable store: CAS, restart, unique charge
# ---------------------------------------------------------------------------


def test_durable_store_cas_restart_and_unique_charge(tmp_path):
    from dataclasses import replace

    from services.shop_orders import PaymentRecord

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        # неверная версия -> конфликт, заказ не меняется
        with pytest.raises(OrderVersionConflict):
            store.transition(
                awaiting.order_id, expected_version=0,
                new_order=replace(awaiting, version=1))
        paid = orders.mark_paid(
            awaiting.order_id,
            PaymentRecord(charge_id="ch-1", amount_xtr=100, currency=XTR,
                          payer_user_id=BUYER,
                          payload_nonce=awaiting.quote.nonce,
                          paid_at=NOW + timedelta(minutes=1)),
            now=NOW + timedelta(minutes=1))
        assert paid.status is OrderStatus.PAID
    finally:
        store.close()

    reopened = SQLiteShopStore(str(tmp_path / "shop.db"))
    try:
        loaded = reopened.get(paid.order_id)
        assert loaded is not None
        assert loaded.status is OrderStatus.PAID
        assert loaded.payment is not None
        assert loaded.payment.charge_id == "ch-1"
        assert loaded.version == paid.version
        assert loaded.idempotency_log
        assert loaded.history[-1].to_status is OrderStatus.PAID
        assert reopened.find_by_charge("ch-1").order_id == paid.order_id

        # Тот же charge на другом заказе запрещён durable-уникальностью.
        reopened.close()
        reopened = SQLiteShopStore(str(tmp_path / "shop.db"))
        catalog2 = ShopCatalog(settings=MappingSettings(values()))
        orders2 = OrderService(reopened, catalog2)
        other = awaiting_order(orders2, catalog2)
        with pytest.raises(Exception):
            orders2.mark_paid(
                other.order_id,
                PaymentRecord(charge_id="ch-1", amount_xtr=100,
                              currency=XTR, payer_user_id=BUYER,
                              payload_nonce=other.quote.nonce,
                              paid_at=NOW + timedelta(minutes=1)),
                now=NOW + timedelta(minutes=1))
    finally:
        reopened.close()


def test_durable_ledger_idempotency_and_outbox(tmp_path):
    store, _, _, _, _, _, _ = make_stack(tmp_path)
    try:
        from services.stars_payments import LedgerEntry
        entry = LedgerEntry(
            entry_id="e1", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id="o1", charge_id="ch-late", amount_xtr=50,
            balance_effect_xtr=50, idempotency_key="late:o1:ch-late",
            created_at=NOW, requires_refund=True)
        first, created = store.append(entry)
        again, created_again = store.append(entry)
        assert created is True and created_again is False
        assert first.entry_id == again.entry_id
        assert store.balance_xtr() == 50
        assert [e.entry_id for e in store.outbox_entries()] == ["e1"]

        record_refund_result(order_id="o1", refund_id="rf-1",
                             charge_id="ch-late", amount_xtr=50,
                             confirmed=True, ledger=store, now=NOW)
        store.mark_outbox("e1", "done")
        assert store.outbox_entries() == []
        assert store.balance_xtr() == 0
        # Повтор не создаёт второй refund-эффект.
        record_refund_result(order_id="o1", refund_id="rf-1",
                             charge_id="ch-late", amount_xtr=50,
                             confirmed=True, ledger=store, now=NOW)
        assert store.balance_xtr() == 0
        with pytest.raises(DuplicateRefundError):
            record_refund_result(order_id="o1", refund_id="rf-2",
                                 charge_id="ch-late", amount_xtr=50,
                                 confirmed=True, ledger=store, now=NOW)
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Invoice + pre-checkout
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_invoice_creation_payload_and_no_invoice_for_unavailable(tmp_path):
    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        quoted = quote_order(orders, catalog)
        result = await service.create_invoice(
            quoted.order_id, context=OfferContext(chat_id=CHAT),
            expected_version=quoted.version, idempotency_key="checkout")
        assert result.invoice == "https://t.me/invoice/test"
        assert result.amount_xtr == 100
        call = bot.invoices[0]
        assert call["currency"] == "XTR"
        assert call["provider_token"] == ""
        assert call["prices"][0].amount == 100
        assert len(call["payload"].encode("utf-8")) <= 128
        decoded = decode_invoice_payload(call["payload"], secret=SECRET)
        assert decoded.order_id == result.order.order_id
        assert decoded.nonce == result.order.quote.nonce
        assert decoded.amount_xtr == 100

        # disabled после quote -> invoice не создаётся
        values_dict = values()
        values_dict["shop.products.personality.enabled"] = False
        disabled_catalog = ShopCatalog(settings=MappingSettings(values_dict))
        store2 = SQLiteShopStore(str(tmp_path / "shop2.db"))
        try:
            orders2 = OrderService(store2, disabled_catalog)
            with pytest.raises(OfferUnavailable):
                quote_order(orders2, disabled_catalog)
            assert bot.invoices == [call]
        finally:
            store2.close()

        # price 0 -> NoInvoiceRequired
        free_values = values()
        free_values["shop.products.personality.price_xtr"] = 0
        free_catalog = ShopCatalog(settings=MappingSettings(free_values))
        store3 = SQLiteShopStore(str(tmp_path / "shop3.db"))
        try:
            free_orders = OrderService(store3, free_catalog)
            free_service = ShopPaymentService(
                order_service=free_orders, catalog=free_catalog, ledger=store3,
                bot=bot, execution_queue=FakeQueue(),
                grant_port=FakeGrants(), secret=SECRET)
            free_quote = quote_order(free_orders, free_catalog)
            with pytest.raises(NoInvoiceRequired):
                await free_service.create_invoice(
                    free_quote.order_id, context=OfferContext(chat_id=CHAT),
                    expected_version=free_quote.version,
                    idempotency_key="checkout")
        finally:
            store3.close()
    finally:
        store.close()


@pytest.mark.asyncio
async def test_invoice_send_mode_uses_chat_and_xtr(tmp_path):
    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        quoted = quote_order(orders, catalog)
        result = await service.create_invoice(
            quoted.order_id, context=OfferContext(chat_id=CHAT),
            expected_version=quoted.version, idempotency_key="checkout",
            send=True)
        assert result.sent is True
        call = bot.invoices[-1]
        assert call["mode"] == "send"
        assert call["chat_id"] == BUYER
        assert call["currency"] == "XTR"
        assert call["provider_token"] == ""
        assert call["prices"][0].amount == 100
    finally:
        store.close()


@pytest.mark.asyncio
async def test_precheckout_accept_reject_amount_currency_price_and_expiry(tmp_path):
    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        quote = awaiting.quote
        # An explicit real context is required for paid pre-checkout; the
        # production handler must supply it from a real provider (R2-3).
        ok_context = OfferContext(chat_id=CHAT)
        ok = await service.handle_pre_checkout(
            query_id="q1", payer_user_id=BUYER, currency=XTR,
            total_amount=quote.actual_price_xtr,
            invoice_payload=payload_for(awaiting), context=ok_context)
        assert ok.approved is True
        assert bot.precheckout_answers[-1]["ok"] is True

        bad_amount = await service.handle_pre_checkout(
            query_id="q2", payer_user_id=BUYER, currency=XTR,
            total_amount=99, invoice_payload=payload_for(awaiting),
            context=ok_context)
        assert bad_amount.approved is False
        assert bot.precheckout_answers[-1]["ok"] is False

        bad_currency = await service.handle_pre_checkout(
            query_id="q3", payer_user_id=BUYER, currency="USD",
            total_amount=quote.actual_price_xtr,
            invoice_payload=payload_for(awaiting), context=ok_context)
        assert bad_currency.approved is False

        # price change after quote -> reject, not silently charge old price
        catalog._settings.values["shop.products.personality.price_xtr"] = 120
        changed = await service.handle_pre_checkout(
            query_id="q4", payer_user_id=BUYER, currency=XTR,
            total_amount=quote.actual_price_xtr,
            invoice_payload=payload_for(awaiting), context=ok_context)
        assert changed.approved is False
        assert changed.reason == "PriceChangedError"

        # expired reservation -> reject
        catalog._settings.values["shop.products.personality.price_xtr"] = 100
        expired = await service.handle_pre_checkout(
            query_id="q5", payer_user_id=BUYER, currency=XTR,
            total_amount=quote.actual_price_xtr,
            invoice_payload=payload_for(awaiting),
            context=ok_context,
            now=NOW + timedelta(minutes=16))
        assert expired.approved is False
        assert bot.precheckout_answers[-1]["ok"] is False
    finally:
        store.close()


@pytest.mark.asyncio
async def test_invoice_and_precheckout_reject_false_availability(tmp_path):
    """B6: slot/permission/vote/target/executor block money movement."""
    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        quoted = quote_order(orders, catalog)
        blocked = OfferContext(
            chat_id=CHAT, slot_available=False, user_allowed=False,
            executor_available=False)
        with pytest.raises(OfferUnavailable) as exc:
            await service.create_invoice(
                quoted.order_id, context=blocked,
                expected_version=quoted.version,
                idempotency_key="blocked-checkout")
        assert UnavailableReason.SLOT_OCCUPIED in exc.value.reasons
        assert UnavailableReason.NOT_PERMITTED in exc.value.reasons
        assert UnavailableReason.EXECUTOR_UNAVAILABLE in exc.value.reasons
        assert bot.invoices == []
        assert store.get(quoted.order_id).status is OrderStatus.QUOTED

        awaiting = awaiting_order(orders, catalog)
        rejected = await service.handle_pre_checkout(
            query_id="q-blocked", payer_user_id=BUYER, currency=XTR,
            total_amount=100, invoice_payload=payload_for(awaiting),
            context=OfferContext(
                chat_id=CHAT, slot_available=False, user_allowed=False,
                executor_available=False))
        assert rejected.approved is False
        assert bot.precheckout_answers[-1]["ok"] is False

        # Vote-required product: target present, vote unavailable -> reject.
        target = {"chat_id": CHAT, "message_id": 77, "action": "approve"}
        vote_order = awaiting_order(
            orders, catalog, product=ProductKey.PERSONALITY_VOTE,
            context=OfferContext(chat_id=CHAT, target=target))
        vote_rejected = await service.handle_pre_checkout(
            query_id="q-vote", payer_user_id=BUYER, currency=XTR,
            total_amount=150, invoice_payload=payload_for(vote_order),
            context=OfferContext(
                chat_id=CHAT, target=target, vote_available=False))
        assert vote_rejected.approved is False
        assert bot.precheckout_answers[-1]["ok"] is False
    finally:
        store.close()


# ---------------------------------------------------------------------------
# successful_payment: idempotency, duplicate, atomicity, enqueue only after paid
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_successful_payment_idempotency_and_duplicate_charge(tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        first = await buy(service, awaiting, charge="charge-1")
        assert first.outcome == "credited"
        assert first.enqueued is True
        assert len(queue.orders) == 1
        assert len(grants.issued) == 1
        paid = store.get(awaiting.order_id)
        assert paid.status is OrderStatus.PAID
        assert paid.payment.charge_id == "charge-1"
        assert paid.execution_ref
        assert store.balance_xtr() == 100
        assert len([e for e in paid.history
                    if e.from_status is OrderStatus.AWAITING_PAYMENT
                    and e.to_status is OrderStatus.PAID]) == 1

        replay = await buy(service, awaiting, charge="charge-1")
        assert replay.outcome == "replayed"
        assert len(queue.orders) == 1  # execution_ref уже durable
        assert store.balance_xtr() == 100
        paid = store.get(awaiting.order_id)
        assert len([e for e in paid.history
                    if e.from_status is OrderStatus.AWAITING_PAYMENT
                    and e.to_status is OrderStatus.PAID]) == 1

        duplicate = await buy(service, awaiting, charge="charge-2")
        assert duplicate.outcome == "duplicate_charge"
        assert duplicate.enqueued is False
        assert len(queue.orders) == 1
        assert store.balance_xtr() == 100
        outbox = store.outbox_entries()
        assert len(outbox) == 1 and outbox[0].charge_id == "charge-2"
        assert outbox[0].requires_refund is True
        paid = store.get(awaiting.order_id)
        assert paid.payment.charge_id == "charge-1"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_late_payment_is_recorded_and_not_enqueued(tmp_path):
    store, catalog, orders, service, _, _, queue = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        orders.expire_if_due(awaiting.order_id, now=NOW + timedelta(minutes=20))
        late = await buy(service, awaiting, charge="late-1")
        assert late.outcome == "late_payment"
        assert late.enqueued is False
        assert queue.orders == []
        assert store.balance_xtr() == 100
        assert store.outbox_entries()[0].charge_id == "late-1"
        assert store.get(awaiting.order_id).status is OrderStatus.CANCELLED
    finally:
        store.close()


@pytest.mark.asyncio
async def test_verify_and_mark_paid_are_atomic(tmp_path, monkeypatch):
    store, catalog, orders, service, _, _, queue = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)

        def _fail(*args, **kwargs):
            raise RuntimeError("forced store failure")

        monkeypatch.setattr(orders, "mark_paid", _fail)
        result = await buy(service, awaiting, charge="charge-atomic")
        # The credit + mark_paid transaction rolled back atomically, but the
        # confirmed Telegram charge is NOT lost: a durable late/unsolicited
        # fact + refund outbox row is written in a separate transaction.
        assert result.outcome == "late_payment"
        assert result.durable is True
        assert result.refund_pending is True
        assert store.balance_xtr() == 100
        assert store.get(awaiting.order_id).payment is None
        outbox = store.outbox_entries()
        assert [entry.charge_id for entry in outbox] == ["charge-atomic"]
        assert queue.orders == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_requote_old_payload_persists_payment_and_refund(tmp_path):
    """B1: re-quote/nonce change must not lose a confirmed charge."""
    store, catalog, orders, service, _, _, queue = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        stale_payload = payload_for(awaiting)
        requoted = orders.freeze_quote(
            awaiting.order_id, context=OfferContext(chat_id=CHAT),
            expected_version=awaiting.version,
            idempotency_key="requote", now=NOW)
        assert requoted.status is OrderStatus.QUOTED
        assert requoted.quote.nonce != awaiting.quote.nonce

        result = await service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=CHAT, currency=XTR,
            total_amount=100, invoice_payload=stale_payload,
            charge_id="requote-charge", paid_at=NOW + timedelta(minutes=1),
            now=NOW + timedelta(minutes=1))
        assert result.outcome == "late_payment"
        assert result.durable is True
        assert result.refund_pending is True
        assert result.refund_decision.amount_xtr == 100
        assert queue.orders == []
        assert store.get(awaiting.order_id).status is OrderStatus.QUOTED
        assert store.get(awaiting.order_id).payment is None
        assert store.balance_xtr() == 100
        entry = store.charge_entry("requote-charge")
        assert entry.kind is LedgerKind.LATE_PAYMENT_CREDIT
        assert entry.payer_user_id == BUYER
        assert [row.charge_id for row in store.outbox_entries()] == [
            "requote-charge"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_invalid_payload_or_secret_persists_orphan_charge(tmp_path):
    """B1: an unverifiable payload must not drop confirmed money."""
    from services.shop_store import TelegramRefundAPI

    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        good = payload_for(awaiting)
        tampered = encode_invoice_payload(
            order_id=awaiting.order_id, nonce=awaiting.quote.nonce,
            amount_xtr=100, secret=b"another-shop-secret-0123456789")
        assert tampered != good
        result = await service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=CHAT, currency=XTR,
            total_amount=100, invoice_payload=tampered,
            charge_id="tampered-charge", paid_at=NOW + timedelta(minutes=1),
            now=NOW + timedelta(minutes=1))
        assert result.outcome == "unsolicited_payment"
        assert result.durable is True and result.refund_pending is True
        entry = store.charge_entry("tampered-charge")
        assert entry.kind is LedgerKind.UNSOLICITED_PAYMENT
        assert entry.order_id.startswith("unknown:")
        assert entry.payer_user_id == BUYER
        assert store.outbox_entries()[0].charge_id == "tampered-charge"
        # The real Telegram refund port can refund the orphan by payer.
        api = TelegramRefundAPI(bot, store)
        assert await api.refund("tampered-charge", 100) == "tg:tampered-charge"
        assert bot.refunds == [(BUYER, "tampered-charge")]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_payer_and_amount_mismatch_refund_the_actual_payer(tmp_path):
    """B1/B2: refund the real payer and the actually charged amount."""
    from services.shop_store import TelegramRefundAPI, reconcile_refunds_async

    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        wrong_payer = await service.handle_successful_payment(
            payer_user_id=999, chat_id=CHAT, currency=XTR,
            total_amount=100, invoice_payload=payload_for(awaiting),
            charge_id="payer-charge", paid_at=NOW + timedelta(minutes=1),
            now=NOW + timedelta(minutes=1))
        assert wrong_payer.outcome == "late_payment"
        assert wrong_payer.refund_pending is True
        entry = store.charge_entry("payer-charge")
        assert entry.payer_user_id == 999
        # R2-6: confirmed money must not be reported as "not confirmed".
        pre_text = await service.paysupport_text(
            order_id=awaiting.order_id, requesting_user_id=BUYER)
        assert "Подтверждено Stars: 100 ★" in pre_text
        assert "Оплата ещё не подтверждена" not in pre_text
        await reconcile_refunds_async(
            store, orders, TelegramRefundAPI(bot, store), now=NOW)
        assert bot.refunds == [(999, "payer-charge")]
        payer_text = await service.paysupport_text(
            order_id=awaiting.order_id, requesting_user_id=999)
        assert "Возврат звёзд подтверждён" in payer_text

        second = awaiting_order(orders, catalog, product=ProductKey.AVATAR)
        wrong_amount = await service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=CHAT, currency=XTR,
            total_amount=79, invoice_payload=payload_for(second),
            charge_id="amount-charge", paid_at=NOW + timedelta(minutes=1),
            now=NOW + timedelta(minutes=1))
        assert wrong_amount.outcome == "late_payment"
        assert wrong_amount.refund_pending is True
        entry = store.charge_entry("amount-charge")
        assert entry.amount_xtr == 79
        await reconcile_refunds_async(
            store, orders, TelegramRefundAPI(bot, store), now=NOW)
        assert (BUYER, "amount-charge") in bot.refunds
    finally:
        store.close()


@pytest.mark.asyncio
async def test_cas_conflict_and_unknown_order_persist_financial_fact(
        tmp_path, monkeypatch):
    """B1: CAS conflict / valid payload for a missing order is not lost."""
    from services.shop_store import TelegramRefundAPI

    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)

        def _conflict(*args, **kwargs):
            raise OrderVersionConflict(awaiting.order_id,
                                       awaiting.version,
                                       awaiting.version + 1)

        monkeypatch.setattr(orders, "mark_paid", _conflict)
        result = await buy(service, awaiting, charge="cas-charge")
        assert result.outcome == "late_payment"
        assert result.durable is True and result.refund_pending is True
        assert store.outbox_entries()[0].charge_id == "cas-charge"
        assert store.get(awaiting.order_id).payment is None
        monkeypatch.undo()

        ghost_payload = encode_invoice_payload(
            order_id="ghost-order", nonce="ghost-nonce", amount_xtr=42,
            secret=SECRET)
        ghost = await service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=CHAT, currency=XTR,
            total_amount=42, invoice_payload=ghost_payload,
            charge_id="ghost-charge", paid_at=NOW + timedelta(minutes=1),
            now=NOW + timedelta(minutes=1))
        assert ghost.outcome == "unsolicited_payment"
        assert ghost.durable is True and ghost.refund_pending is True
        entry = store.charge_entry("ghost-charge")
        assert entry.order_id == "unknown:ghost-charge"
        api = TelegramRefundAPI(bot, store)
        assert await api.refund("ghost-charge", 42) == "tg:ghost-charge"
        assert bot.refunds[-1] == (BUYER, "ghost-charge")
    finally:
        store.close()


@pytest.mark.asyncio
async def test_execution_enqueue_requires_grant_and_paid_state(tmp_path):
    store, catalog, orders, _, bot, _, _ = make_stack(
        tmp_path, grants=FakeGrants(fail=True))
    try:
        awaiting = awaiting_order(orders, catalog)
        service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=FakeQueue(), grant_port=FakeGrants(fail=True),
            secret=SECRET, now_fn=lambda: NOW)
        result = await buy(service, awaiting, charge="charge-x")
        assert result.outcome == "credited"
        assert result.enqueued is False
        assert result.reason == "grant_unavailable"
        assert store.get(awaiting.order_id).status is OrderStatus.PAID
    finally:
        store.close()


@pytest.mark.asyncio
async def test_managed_action_registration_failure_cancels_job(tmp_path):
    from services.database import DatabaseService
    from services.shop_runtime import TaskJobExecutionQueue

    class NoRegisterGrants(FakeGrants):
        async def register_managed_action(self, action_ref, grant_id, scope_key):
            return False

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)
    db = DatabaseService(str(tmp_path / "jobs.db"))
    await db.initialize()
    try:
        order = awaiting_order(orders, catalog)
        queue = TaskJobExecutionQueue(db, NoRegisterGrants())
        job_id = await queue.enqueue(order, "grant-x")
        assert job_id is None
        cursor = await db.db.execute(
            "SELECT status, reason_code FROM task_jobs "
            "WHERE coalesce_key=?", (f"shop_order:{order.order_id}",))
        row = await cursor.fetchone()
        assert row is not None
        assert row["status"] == "cancelled"
        assert row["reason_code"] == "managed_action_unavailable"
    finally:
        await db.close()
        store.close()


# ---------------------------------------------------------------------------
# Free / admin paths
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_zero_price_executes_without_invoice(tmp_path):
    free_values = values()
    free_values["shop.products.personality.price_xtr"] = 0
    store, catalog, orders, service, bot, grants, queue = make_stack(
        tmp_path, settings_values=free_values)
    try:
        result = await service.start_free_user(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            duration_seconds=3600)
        assert result.outcome == "authorized_unpaid"
        assert result.enqueued is True
        assert result.order.status is OrderStatus.AUTHORIZED_UNPAID
        assert result.order.financial_state is FinancialState.ZERO_PRICE
        assert result.order.payment is None
        assert bot.invoices == []
        assert len(queue.orders) == 1
        assert len(grants.issued) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_admin_free_requires_acl_and_issues_verified_grant(tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    try:
        result = await service.admin_execute(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            duration_seconds=3600)
        assert result.outcome == "authorized_unpaid"
        assert result.enqueued is True
        assert result.order.status is OrderStatus.AUTHORIZED_UNPAID
        assert result.order.financial_state is FinancialState.ADMIN_BYPASS
        assert result.order.payment is None
        assert result.order.quote.authorization_source is \
            AuthorizationSource.ADMIN_BYPASS
        assert bot.invoices == []
        assert len(grants.issued) == 1
        assert len(queue.orders) == 1

        denied_grants = FakeGrants(admin=False)
        denied_service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=FakeQueue(), grant_port=denied_grants,
            secret=SECRET, now_fn=lambda: NOW)
        with pytest.raises(AdminRequired):
            await denied_service.admin_execute(
                ProductKey.PERSONALITY, user_id=999, chat_id=CHAT)
        assert denied_grants.issued == []
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Settings, secret, refund worker
# ---------------------------------------------------------------------------


def test_shop_params_registered_without_fake_defaults():
    price = get_by_pg_key("shop.products.personality.price_xtr")
    tiers = get_by_pg_key("shop.products.personality.tiers")
    enabled = get_by_pg_key("shop.products.personality.enabled")
    assert price is not None and price.type == "int"
    assert tiers is not None and tiers.type == "json"
    assert enabled is not None and enabled.type == "bool"
    # SHOP-PRICE-FREE-SEMANTICS-01: отсутствие цены = бесплатно (0), не
    # выдуманная ненулевая цена и не неявная заводская лестница.
    catalog = ShopCatalog(settings=MappingSettings({}))
    task = catalog.effective(ProductKey.TASK)
    assert task.price_state.value == "configured"
    assert task.price_xtr == 0
    assert task.enabled is True
    personality = catalog.effective(ProductKey.PERSONALITY)
    assert personality.price_state.value == "configured"
    assert personality.price_xtr == 0
    assert personality.has_tiers is False


def test_payload_secret_fails_closed_and_never_leaks(tmp_path, monkeypatch):
    import asyncio

    from types import SimpleNamespace

    import services.shop_service as shop_service_module

    with pytest.raises(PaymentConfigError):
        resolve_payload_secret("")
    with pytest.raises(PaymentConfigError):
        resolve_payload_secret(b"short")
    with pytest.raises(PaymentConfigError):
        resolve_payload_secret(b"x" * (MIN_PAYLOAD_SECRET_BYTES - 1))

    monkeypatch.setattr(shop_service_module, "settings",
                        SimpleNamespace(SHOP_PAYLOAD_SECRET=""))
    store, catalog, orders, _, bot, _, _ = make_stack(
        tmp_path=tmp_path, secret=None)
    try:
        service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=FakeQueue(), grant_port=FakeGrants())
        with pytest.raises(PaymentConfigError):
            asyncio.run(service.create_invoice(
                "order-x", context=OfferContext(chat_id=CHAT),
                expected_version=0, idempotency_key="x"))
        # Missing secret at successful_payment time still preserves the
        # confirmed charge as an orphan refund fact.
        payload = encode_invoice_payload(
            order_id="secret-lost-order", nonce="n", amount_xtr=33,
            secret=SECRET)
        result = asyncio.run(service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=CHAT, currency=XTR,
            total_amount=33, invoice_payload=payload,
            charge_id="secret-lost-charge", paid_at=NOW, now=NOW))
        assert result.outcome == "unsolicited_payment"
        assert result.durable is True and result.refund_pending is True
        assert store.charge_entry("secret-lost-charge").payer_user_id == BUYER
    finally:
        store.close()


@pytest.mark.asyncio
async def test_refund_outbox_worker_confirms_once_and_attention_on_failure(tmp_path):
    from services.shop_orders import OrderService as _OrderService
    from services.shop_runtime import NullExecutionQueue
    from services.shop_store import reconcile_refunds_async
    from services.stars_payments import LedgerEntry

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)
    try:
        entry = LedgerEntry(
            entry_id="out-1", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id="order-late", charge_id="charge-late", amount_xtr=70,
            balance_effect_xtr=70,
            idempotency_key="late:order-late:charge-late",
            created_at=NOW, requires_refund=True)
        store.append(entry)

        calls = []

        class RefundAPI:
            def __init__(self, fail=False):
                self.fail = fail

            async def refund(self, charge_id, amount_xtr):
                calls.append((charge_id, amount_xtr))
                if self.fail:
                    raise RuntimeError("network")
                return "rf-live"

        results = await reconcile_refunds_async(
            store, orders, RefundAPI(), now=NOW)
        assert results[0]["outcome"] == "confirmed"
        assert calls == [("charge-late", 70)]
        assert store.outbox_entries() == []
        assert store.balance_xtr() == 0
        assert store.confirmed_refund_for("charge-late") is not None

        # Второй прогон ничего не делает (outbox пуст).
        assert await reconcile_refunds_async(
            store, orders, RefundAPI(), now=NOW) == []

        # Неизвестный исход -> attention, outbox остаётся.
        store.append(LedgerEntry(
            entry_id="out-2", kind=LedgerKind.UNSOLICITED_PAYMENT,
            order_id="order-late", charge_id="charge-late-2", amount_xtr=30,
            balance_effect_xtr=30,
            idempotency_key="unsolicited:order-late:charge-late-2",
            created_at=NOW, requires_refund=True))
        results = await reconcile_refunds_async(
            store, orders, RefundAPI(fail=True), now=NOW)
        assert results[0]["outcome"] == "attention"
        outbox = store.outbox_entries()
        assert len(outbox) == 1 and outbox[0].charge_id == "charge-late-2"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_convert_pending_refund_to_attention_is_non_processable(tmp_path):
    """F2: an older pending row converted to attention leaves the outbox."""
    from services.stars_payments import LedgerEntry

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)
    try:
        entry = LedgerEntry(
            entry_id="f2-pending", kind=LedgerKind.ADJUSTMENT,
            order_id="order-f2", charge_id="charge-f2", amount_xtr=30,
            balance_effect_xtr=0,
            idempotency_key="adjustment:order-f2:charge-f2",
            created_at=NOW, requires_refund=True)
        store.append(entry)
        assert [row.entry_id for row in store.outbox_entries()] == ["f2-pending"]
        assert store.convert_pending_refund_to_attention(
            "order-f2", "charge-f2") == 1
        assert store.outbox_entries() == []
        fresh = store.entries_for_order("order-f2")[0]
        assert fresh.requires_refund is False
        assert fresh.refund_state == "attention"
        # Idempotent replay: nothing left to convert.
        assert store.convert_pending_refund_to_attention(
            "order-f2", "charge-f2") == 0
    finally:
        store.close()


@pytest.mark.asyncio
async def test_precheckout_and_invoice_fail_closed_without_real_context(
        tmp_path):
    """R2-3: no context provider and no explicit context => refuse.

    The all-available ``OfferContext`` default must never be used to open a
    paid checkout: without a real slot/permission/target source the service
    has to fail closed with an honest reason.
    """
    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        quoted = quote_order(orders, catalog)
        with pytest.raises(PaymentConfigError):
            await service.create_invoice(
                quoted.order_id, context=None,
                expected_version=quoted.version,
                idempotency_key="no-context")
        assert bot.invoices == []
        assert store.get(quoted.order_id).status is OrderStatus.QUOTED

        awaiting = awaiting_order(orders, catalog)
        rejected = await service.handle_pre_checkout(
            query_id="q-no-context", payer_user_id=BUYER, currency=XTR,
            total_amount=100, invoice_payload=payload_for(awaiting))
        assert rejected.approved is False
        assert bot.precheckout_answers[-1]["ok"] is False
        assert "временно недоступна" in bot.precheckout_answers[-1][
            "error_message"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_reconcile_binds_refund_transaction_to_its_charge_only(tmp_path):
    """R2-1: one same-amount refund cannot confirm a second charge."""
    from types import SimpleNamespace

    from services.shop_store import reconcile_refunds_async
    from services.stars_payments import LedgerEntry

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)
    try:
        for entry_id, charge in (("att-a", "charge-A"), ("att-b", "charge-B")):
            store.append(LedgerEntry(
                entry_id=entry_id, kind=LedgerKind.LATE_PAYMENT_CREDIT,
                order_id=f"order-{charge}", charge_id=charge, amount_xtr=70,
                balance_effect_xtr=70, idempotency_key=f"late:{charge}",
                created_at=NOW, requires_refund=True, payer_user_id=BUYER))
            store.mark_outbox(entry_id, "attention")
        # Charge A was already refunded through the live API.
        record_refund_result(
            order_id="order-charge-A", refund_id="tg:charge-A",
            charge_id="charge-A", amount_xtr=70, confirmed=True,
            ledger=store, now=NOW, payer_user_id=BUYER)

        class StarPort:
            async def get_star_transactions(self, offset=0, limit=100):
                # A's refund transaction, same amount and payer as B.
                return SimpleNamespace(transactions=[SimpleNamespace(
                    id="tx-A", amount=-70, date=NOW + timedelta(seconds=10),
                    receiver=SimpleNamespace(
                        user=SimpleNamespace(id=BUYER)))])

        calls = []

        class RefundAPI:
            async def refund(self, charge_id, amount_xtr):
                calls.append(charge_id)
                return None

        results = await reconcile_refunds_async(
            store, orders, RefundAPI(), star_port=StarPort(), now=NOW)
        outcomes = {result["entry_id"]: result["outcome"]
                    for result in results}
        assert store.confirmed_refund_for("charge-A") is not None
        assert store.confirmed_refund_for("charge-B") is None
        assert outcomes["att-b"] == "attention"
        # The transaction is permanently consumed by charge A, not B.
        bindings = store.refund_tx_bindings()
        assert [(b.transaction_id, b.charge_id) for b in bindings] == [
            ("tx-A", "charge-A")]
        # B is only retried because no visible refund exists for it.
        assert calls == ["charge-B"]
        assert [entry.charge_id for entry in store.outbox_entries()] == [
            "charge-B"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_reconcile_ignores_old_transaction_of_same_amount(tmp_path):
    """R2-1: an old same-amount refund never proves a new charge's refund."""
    from types import SimpleNamespace

    from services.shop_store import reconcile_refunds_async
    from services.stars_payments import LedgerEntry

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)
    try:
        store.append(LedgerEntry(
            entry_id="att-old", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id="order-old", charge_id="charge-old", amount_xtr=70,
            balance_effect_xtr=70, idempotency_key="late:old",
            created_at=NOW, requires_refund=True, payer_user_id=BUYER))
        store.mark_outbox("att-old", "attention")

        class StarPort:
            async def get_star_transactions(self, offset=0, limit=100):
                return SimpleNamespace(transactions=[SimpleNamespace(
                    id="tx-ancient", amount=-70,
                    date=NOW - timedelta(days=3),
                    receiver=SimpleNamespace(
                        user=SimpleNamespace(id=BUYER)))])

        calls = []

        class RefundAPI:
            async def refund(self, charge_id, amount_xtr):
                calls.append(charge_id)
                return None

        results = await reconcile_refunds_async(
            store, orders, RefundAPI(), star_port=StarPort(), now=NOW)
        assert results[0]["outcome"] == "attention"
        assert store.confirmed_refund_for("charge-old") is None
        assert store.refund_tx_bindings() == []
        # The refund was never repeated blindly from the old transaction, but
        # a fresh attempt is safe because no refund of this charge is visible.
        assert calls == ["charge-old"]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_reconcile_keeps_competing_same_amount_refunds_attention(
        tmp_path):
    """R2-1: two charges competing for one transaction stay ambiguous."""
    from types import SimpleNamespace

    from services.shop_store import reconcile_refunds_async
    from services.stars_payments import LedgerEntry

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)
    try:
        for entry_id, charge in (("cmp-a", "cmp-A"), ("cmp-b", "cmp-B")):
            store.append(LedgerEntry(
                entry_id=entry_id, kind=LedgerKind.UNSOLICITED_PAYMENT,
                order_id=f"unknown:{charge}", charge_id=charge,
                amount_xtr=70, balance_effect_xtr=70,
                idempotency_key=f"unsolicited:{charge}", created_at=NOW,
                requires_refund=True, payer_user_id=BUYER))
            store.mark_outbox(entry_id, "attention")

        class StarPort:
            async def get_star_transactions(self, offset=0, limit=100):
                return SimpleNamespace(transactions=[SimpleNamespace(
                    id="tx-one", amount=-70, date=NOW + timedelta(seconds=1),
                    receiver=SimpleNamespace(
                        user=SimpleNamespace(id=BUYER)))])

        calls = []

        class RefundAPI:
            async def refund(self, charge_id, amount_xtr):
                calls.append(charge_id)
                return "rf-new"

        results = await reconcile_refunds_async(
            store, orders, RefundAPI(), star_port=StarPort(), now=NOW)
        assert {result["outcome"] for result in results} == {"attention"}
        assert calls == []      # never guess which charge the refund closed
        assert store.confirmed_refund_for("cmp-A") is None
        assert store.confirmed_refund_for("cmp-B") is None
        assert store.refund_tx_bindings() == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_reconcile_consumes_a_transaction_at_most_once(tmp_path):
    """R2-1: a consumed transaction is never reused by a later row."""
    from types import SimpleNamespace

    from services.shop_store import reconcile_refunds_async
    from services.stars_payments import LedgerEntry

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)

    class StarPort:
        async def get_star_transactions(self, offset=0, limit=100):
            await asyncio.sleep(0)
            return SimpleNamespace(transactions=[SimpleNamespace(
                id="tx-once", amount=-70, date=NOW + timedelta(seconds=5),
                receiver=SimpleNamespace(user=SimpleNamespace(id=BUYER)))])

    class NullRefundAPI:
        async def refund(self, charge_id, amount_xtr):
            return None

    try:
        store.append(LedgerEntry(
            entry_id="once-a", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id="order-once-a", charge_id="charge-once-a",
            amount_xtr=70, balance_effect_xtr=70,
            idempotency_key="late:once-a", created_at=NOW,
            requires_refund=True, payer_user_id=BUYER))
        store.mark_outbox("once-a", "attention")
        first = await reconcile_refunds_async(
            store, orders, NullRefundAPI(), star_port=StarPort(), now=NOW)
        assert first[0]["outcome"] == "confirmed"
        assert len(store.refund_tx_bindings()) == 1

        store.append(LedgerEntry(
            entry_id="once-b", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id="order-once-b", charge_id="charge-once-b",
            amount_xtr=70, balance_effect_xtr=70,
            idempotency_key="late:once-b", created_at=NOW,
            requires_refund=True, payer_user_id=BUYER))
        store.mark_outbox("once-b", "attention")
        second = await reconcile_refunds_async(
            store, orders, NullRefundAPI(), star_port=StarPort(), now=NOW)
        assert second[0]["outcome"] == "attention"
        assert store.confirmed_refund_for("charge-once-b") is None
        assert len(store.refund_tx_bindings()) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_concurrent_refund_workers_cannot_consume_twice(tmp_path):
    """R2-1: two workers on the same DB never bind one transaction twice."""
    from types import SimpleNamespace

    from services.shop_store import reconcile_refunds_async
    from services.stars_payments import LedgerEntry

    db_path = str(tmp_path / "shop-concurrent.db")
    store_a = SQLiteShopStore(db_path)
    store_b = SQLiteShopStore(db_path)
    catalog = ShopCatalog(settings=MappingSettings(values()))
    orders_a = OrderService(store_a, catalog)
    orders_b = OrderService(store_b, catalog)

    # The transaction claim is atomic across connections.
    assert store_a.bind_refund_transaction(
        transaction_id="tx-claim", entry_id="claim-a", charge_id="charge-a",
        amount_xtr=70, payer_user_id=BUYER) is True
    assert store_b.bind_refund_transaction(
        transaction_id="tx-claim", entry_id="claim-b", charge_id="charge-b",
        amount_xtr=70, payer_user_id=BUYER) is False

    class StarPort:
        async def get_star_transactions(self, offset=0, limit=100):
            await asyncio.sleep(0)
            return SimpleNamespace(transactions=[SimpleNamespace(
                id="tx-race", amount=-70, date=NOW + timedelta(seconds=5),
                receiver=SimpleNamespace(user=SimpleNamespace(id=BUYER)))])

    class NullRefundAPI:
        async def refund(self, charge_id, amount_xtr):
            return None

    try:
        store_a.append(LedgerEntry(
            entry_id="race-1", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id="order-race", charge_id="charge-race", amount_xtr=70,
            balance_effect_xtr=70, idempotency_key="late:race",
            created_at=NOW, requires_refund=True, payer_user_id=BUYER))
        store_a.mark_outbox("race-1", "attention")
        results = await asyncio.gather(
            reconcile_refunds_async(
                store_a, orders_a, NullRefundAPI(), star_port=StarPort(),
                now=NOW),
            reconcile_refunds_async(
                store_b, orders_b, NullRefundAPI(), star_port=StarPort(),
                now=NOW))
        outcomes = [item["outcome"] for batch in results for item in batch]
        assert outcomes.count("confirmed") == 1
        assert len(store_a.confirmed_refunds()) == 1
        race_bindings = [binding for binding in store_a.refund_tx_bindings()
                         if binding.transaction_id == "tx-race"]
        assert len(race_bindings) == 1
    finally:
        store_a.close()
        store_b.close()


@pytest.mark.asyncio
async def test_reconcile_matched_refund_marks_paid_order_refunded(tmp_path):
    """R2-4: the matched branch also moves the original paid order."""
    from types import SimpleNamespace

    from services.shop_store import reconcile_refunds_async
    from services.stars_payments import LedgerEntry

    store, catalog, orders, service, _, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        paid = await buy(service, awaiting, charge="ch-match")
        assert paid.outcome == "credited"
        order = store.get(awaiting.order_id)
        assert order.status is OrderStatus.PAID

        store.append(LedgerEntry(
            entry_id="att-paid", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id=order.order_id, charge_id="ch-match", amount_xtr=100,
            balance_effect_xtr=0, idempotency_key="att-paid",
            created_at=NOW, requires_refund=True, payer_user_id=BUYER))
        store.mark_outbox("att-paid", "attention")

        class StarPort:
            async def get_star_transactions(self, offset=0, limit=100):
                return SimpleNamespace(transactions=[SimpleNamespace(
                    id="tx-match", amount=-100,
                    date=NOW + timedelta(seconds=10),
                    receiver=SimpleNamespace(
                        user=SimpleNamespace(id=BUYER)))])

        class NullRefundAPI:
            async def refund(self, charge_id, amount_xtr):
                return None

        results = await reconcile_refunds_async(
            store, orders, NullRefundAPI(), star_port=StarPort(), now=NOW)
        assert results[0]["outcome"] == "confirmed"
        refunded = store.get(order.order_id)
        assert refunded.status is OrderStatus.REFUNDED
        assert refunded.financial_state is FinancialState.REFUNDED
        assert refunded.refund is not None
        assert refunded.refund.amount_xtr == 100
    finally:
        store.close()


@pytest.mark.asyncio
async def test_reconcile_unavailable_keeps_attention_without_blind_retry(
        tmp_path):
    """R2-5: an unreadable Stars history is never retried blind."""
    from services.shop_store import reconcile_refunds_async
    from services.stars_payments import LedgerEntry

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)

    calls = []

    class RefundAPI:
        async def refund(self, charge_id, amount_xtr):
            calls.append(charge_id)
            return "rf-should-not-happen"

    class BrokenStarPort:
        async def get_star_transactions(self, offset=0, limit=100):
            raise RuntimeError("stars api down")

    try:
        store.append(LedgerEntry(
            entry_id="att-down", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id="order-down", charge_id="charge-down", amount_xtr=70,
            balance_effect_xtr=70, idempotency_key="late:down",
            created_at=NOW, requires_refund=True, payer_user_id=BUYER))
        store.mark_outbox("att-down", "attention")

        results = await reconcile_refunds_async(
            store, orders, RefundAPI(), star_port=BrokenStarPort(), now=NOW)
        assert results[0]["outcome"] == "attention"
        assert results[0]["reason"] == "reconciliation_unavailable"
        assert calls == []
        outbox = store.outbox_entries()
        assert len(outbox) == 1 and outbox[0].refund_state == "attention"

        # No port configured at all: same honest, non-retrying outcome.
        results = await reconcile_refunds_async(
            store, orders, RefundAPI(), star_port=None, now=NOW)
        assert results[0]["outcome"] == "attention"
        assert calls == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_refund_worker_reconciles_attention_before_retry(tmp_path):
    """B2: an unknown refund outcome is checked in Stars, not retried blind."""
    from types import SimpleNamespace

    from services.shop_store import reconcile_refunds_async
    from services.stars_payments import LedgerEntry

    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)
    try:
        entry = LedgerEntry(
            entry_id="att-1", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id="order-att", charge_id="charge-att", amount_xtr=70,
            balance_effect_xtr=70,
            idempotency_key="late:order-att:charge-att", created_at=NOW,
            requires_refund=True, payer_user_id=BUYER)
        store.append(entry)
        store.mark_outbox("att-1", "attention")

        calls = []

        class RefundAPI:
            async def refund(self, charge_id, amount_xtr):
                calls.append((charge_id, amount_xtr))
                return None

        class StarPort:
            async def get_star_transactions(self, offset=0, limit=100):
                tx = SimpleNamespace(
                    id="tx-refund-att", amount=-70,
                    date=NOW + timedelta(seconds=30),
                    receiver=SimpleNamespace(
                        user=SimpleNamespace(id=BUYER)))
                return SimpleNamespace(transactions=[tx])

        results = await reconcile_refunds_async(
            store, orders, RefundAPI(), star_port=StarPort(), now=NOW)
        assert results[0]["outcome"] == "confirmed"
        assert calls == []      # no blind retry of the network refund
        assert store.outbox_entries() == []
        assert store.confirmed_refund_for("charge-att") is not None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_shop_moderation_grant_union_with_real_action_grants(tmp_path):
    """B4 union: shop catalog + real grants module accept typed moderation.

    The grants candidate (v52) is merged by release assembly in a separate
    branch. This test skips only while that module is absent; after the merge
    it runs against the real ``ActionGrantsPort``/``action_grants`` and fails
    on any scope-contract drift.
    """
    import json
    from dataclasses import replace

    import aiosqlite

    action_grants = pytest.importorskip(
        "services.action_grants",
        reason="grants v52 is merged by release assembly")
    from services.shop_grants import (
        SENSITIVE_GRANT_AUTH_CLASSES,
        ActionGrantsPort,
    )
    from tests.support.grant_clock import grant_clock

    assert SENSITIVE_GRANT_AUTH_CLASSES <= set(
        action_grants.SENSITIVE_SCOPE_KINDS)
    store, catalog, orders, _, _, _, _ = make_stack(tmp_path)
    conn = None
    try:
        target = {"chat_id": CHAT, "message_id": 77, "action": "delete_message"}
        order = awaiting_order(
            orders, catalog, product=ProductKey.MODERATION,
            context=OfferContext(chat_id=CHAT, target=target))
        order = store.get(order.order_id)
        conn = await aiosqlite.connect(":memory:")
        conn.row_factory = aiosqlite.Row
        await action_grants.init_schema(conn)
        port = ActionGrantsPort(conn)
        with grant_clock(NOW):
            grant_id = await port.issue_for_order(order)
            assert grant_id
            cursor = await conn.execute(
                "SELECT kind, scope_json FROM action_grants WHERE grant_id=?",
                (grant_id,))
            row = await cursor.fetchone()
            assert row["kind"] == "moderation"
            assert json.loads(row["scope_json"])["params"] == target

            # Same order without typed params is refused before any grant.
            bad = replace(order, quote=replace(order.quote, terms={}))
            assert await port.issue_for_order(bad) is None
    finally:
        if conn is not None:
            await conn.close()
        store.close()


# ---------------------------------------------------------------------------
# Telegram refund adapter + getStarTransactions reconciliation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_telegram_refund_api_requires_full_charge_amount(tmp_path):
    from services.shop_store import TelegramRefundAPI

    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        await buy(service, awaiting, charge="ch-full")
        api = TelegramRefundAPI(bot, store)

        assert await api.refund("ch-full", 0) is None
        assert await api.refund("ch-full", 50) is None
        assert await api.refund("unknown-charge", 100) is None
        assert bot.refunds == []

        from services.stars_payments import LedgerEntry
        store.append(LedgerEntry(
            entry_id="ghost-attention", kind=LedgerKind.REFUND_ATTENTION,
            order_id=awaiting.order_id, charge_id="ghost-charge",
            amount_xtr=50, balance_effect_xtr=0,
            idempotency_key="ghost:attention", created_at=NOW))
        assert await api.refund("ghost-charge", 50) is None
        assert bot.refunds == []

        assert await api.refund("ch-full", 100) == "tg:ch-full"
        assert bot.refunds == [(BUYER, "ch-full")]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_telegram_refund_api_refunds_orphan_charge_by_saved_payer(tmp_path):
    from services.shop_store import TelegramRefundAPI
    from services.stars_payments import LedgerEntry

    store, _, _, _, bot, _, _ = make_stack(tmp_path)
    try:
        store.append(LedgerEntry(
            entry_id="orphan-1", kind=LedgerKind.UNSOLICITED_PAYMENT,
            order_id="unknown:orphan-charge", charge_id="orphan-charge",
            amount_xtr=77, balance_effect_xtr=77,
            idempotency_key="unsolicited:unknown:orphan-charge",
            created_at=NOW, requires_refund=True, payer_user_id=BUYER + 1))
        api = TelegramRefundAPI(bot, store)
        assert await api.refund("orphan-charge", 77) == "tg:orphan-charge"
        assert bot.refunds == [(BUYER + 1, "orphan-charge")]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_telegram_refund_api_late_charge_uses_order_buyer(tmp_path):
    from services.shop_store import TelegramRefundAPI

    store, catalog, orders, _, bot, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        orders.expire_if_due(awaiting.order_id, now=NOW + timedelta(minutes=20))
        # late ledger entry без payment-факта на заказе
        from services.stars_payments import LedgerEntry
        store.append(LedgerEntry(
            entry_id="late-refund-1", kind=LedgerKind.LATE_PAYMENT_CREDIT,
            order_id=awaiting.order_id, charge_id="late-charge",
            amount_xtr=100, balance_effect_xtr=100,
            idempotency_key="late:refund", created_at=NOW,
            requires_refund=True))
        api = TelegramRefundAPI(bot, store)
        assert await api.refund("late-charge", 99) is None
        assert bot.refunds == []
        assert await api.refund("late-charge", 100) == "tg:late-charge"
        assert bot.refunds == [(BUYER, "late-charge")]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_refund_worker_never_refunds_same_charge_twice(tmp_path):
    from services.shop_store import (
        TelegramRefundAPI,
        reconcile_refunds_async,
    )
    from services.stars_payments import LedgerEntry

    store, catalog, orders, _, bot, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        orders.expire_if_due(awaiting.order_id, now=NOW + timedelta(minutes=20))
        for entry_id, key in (("out-a", "late:a"), ("out-b", "late:b")):
            store.append(LedgerEntry(
                entry_id=entry_id, kind=LedgerKind.LATE_PAYMENT_CREDIT,
                order_id=awaiting.order_id, charge_id="late-dup",
                amount_xtr=100, balance_effect_xtr=(100 if entry_id == "out-a" else 0),
                idempotency_key=key, created_at=NOW, requires_refund=True))
        results = await reconcile_refunds_async(
            store, orders, TelegramRefundAPI(bot, store), now=NOW)
        assert [r["outcome"] for r in results] == ["confirmed",
                                                    "already_refunded"]
        assert bot.refunds == [(BUYER, "late-dup")]
        assert store.outbox_entries() == []
        assert store.confirmed_refund_for("late-dup") is not None
        assert len(store.confirmed_refunds()) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_star_transactions_reconciliation_reports_discrepancies(tmp_path):
    from types import SimpleNamespace

    from aiogram.types import (
        StarTransaction,
        TransactionPartnerOther,
        TransactionPartnerUser,
        User,
    )

    from services.shop_store import reconcile_star_transactions
    from services.stars_payments import record_refund_result

    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        paid_awaiting = awaiting_order(orders, catalog)
        await buy(service, paid_awaiting, charge="recon-paid")
        paid = store.get(paid_awaiting.order_id)
        unpaid = awaiting_order(orders, catalog, product=ProductKey.AVATAR)
        good_payload = encode_invoice_payload(
            order_id=paid.order_id, nonce=paid.quote.nonce,
            amount_xtr=paid.quote.actual_price_xtr, secret=SECRET)
        unpaid_payload = payload_for(unpaid)
        user = User(id=BUYER, is_bot=False, first_name="B")
        payer = TransactionPartnerUser(
            type="user", transaction_type="invoice_payment", user=user,
            invoice_payload=good_payload)
        unpaid_partner = TransactionPartnerUser(
            type="user", transaction_type="invoice_payment", user=user,
            invoice_payload=unpaid_payload)
        bad_partner = TransactionPartnerUser(
            type="user", transaction_type="invoice_payment", user=user,
            invoice_payload="garbage")
        refund_partner = TransactionPartnerUser(
            type="user", transaction_type="invoice_payment", user=user)
        bot.star_pages = [[
            StarTransaction(id="tx-paid", amount=100, date=NOW, source=payer),
            StarTransaction(id="tx-unpaid", amount=80, date=NOW,
                            source=unpaid_partner),
            StarTransaction(id="tx-bad", amount=10, date=NOW,
                            source=bad_partner),
            StarTransaction(id="tx-refund", amount=-100, date=NOW,
                            source=TransactionPartnerOther(type="other"),
                            receiver=refund_partner),
        ]]
        # Локальный подтверждённый возврат той же суммы/пользователя.
        record_refund_result(order_id=paid.order_id, refund_id="rf-recon",
                             charge_id="ch-recon-refund", amount_xtr=100,
                             confirmed=True, ledger=store, now=NOW)
        report = await reconcile_star_transactions(
            store, bot, secret=SECRET)
        assert report.checked == 4
        assert report.matched_credits == 1
        assert report.matched_refunds == 1
        assert [item["transaction_id"] for item in report.unrecorded_credits] \
            == ["tx-unpaid"]
        assert [item["transaction_id"] for item in report.unverifiable] \
            == ["tx-bad"]
        assert report.unmatched_refunds == ()
        assert report.missing_refunds == ()
        assert report.ok is False
        assert "Без локального факта" in report.summary_text()

        # Локальный confirmed refund без следа в Telegram — отдельный сигнал.
        record_refund_result(order_id=paid.order_id, refund_id="rf-local-only",
                             charge_id="ch-local-only", amount_xtr=100,
                             confirmed=True, ledger=store, now=NOW)
        report = await reconcile_star_transactions(store, bot, secret=SECRET)
        assert len(report.missing_refunds) == 1
        assert "Локальных возвратов без подтверждения" in report.summary_text()
    finally:
        store.close()


@pytest.mark.asyncio
async def test_star_transactions_reconciliation_paginates_and_flags_truncation(tmp_path):
    from aiogram.types import StarTransaction, TransactionPartnerOther

    from services.shop_store import reconcile_star_transactions

    store, _, _, _, bot, _, _ = make_stack(tmp_path)
    try:
        foreign = StarTransaction(
            id="tx-foreign", amount=5, date=NOW,
            source=TransactionPartnerOther(type="other"))
        bot.star_pages = [[foreign], [foreign]]
        report = await reconcile_star_transactions(
            store, bot, secret=SECRET, limit=1, max_pages=1)
        assert report.checked == 1
        assert report.truncated is True
        assert "часть истории" in report.summary_text()
    finally:
        store.close()


@pytest.mark.asyncio
async def test_charge_bound_to_another_order_is_replay_not_refund(tmp_path):
    """Один charge на два заказа — повтор update, а не второй платёж/возврат."""
    store, catalog, orders, service, _, _, _ = make_stack(tmp_path)
    try:
        first = awaiting_order(orders, catalog)
        await buy(service, first, charge="shared-charge")
        second = awaiting_order(orders, catalog, product=ProductKey.AVATAR)
        result = await service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=CHAT, currency=XTR,
            total_amount=second.quote.actual_price_xtr,
            invoice_payload=payload_for(second), charge_id="shared-charge",
            paid_at=NOW + timedelta(minutes=1),
            now=NOW + timedelta(minutes=1))
        assert result.outcome == "duplicate_replay"
        assert result.refund_decision is None
        assert store.get(second.order_id).status is OrderStatus.AWAITING_PAYMENT
        assert store.get(first.order_id).status is OrderStatus.PAID
        # Возврат уже действующего charge не запускается автоматически.
        assert store.outbox_entries() == []
        entry = [e for e in store.entries_for_order(second.order_id)
                 if e.kind is LedgerKind.DUPLICATE_CHARGE][0]
        assert entry.requires_refund is False
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Handler entrypoints (fake aiogram updates, real service)
# ---------------------------------------------------------------------------


class FakeQuery:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.answers = []

    async def answer(self, **kwargs):
        self.answers.append(kwargs)


class FakeMessage:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)
        self.replies = []
        if not hasattr(self, "bot"):
            message = self

            class _Bot:
                id = 4242

                async def get_chat_member(self, chat, uid):
                    return SimpleNamespace(status="member", is_member=True)

                async def send_message(self, **kw):
                    message.replies.append(str(kw.get("text") or ""))
                    return SimpleNamespace(message_id=len(message.replies))

                async def me(self):
                    return SimpleNamespace(id=self.id, username="test_bot",
                                           first_name="Бот")

            self.bot = _Bot()

    async def answer(self, text, **kwargs):
        self.replies.append(text)


@pytest.mark.asyncio
async def test_paysupport_text_reports_refund_state(tmp_path):
    from services.shop_store import (
        TelegramRefundAPI,
        reconcile_refunds_async,
    )

    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        awaiting = awaiting_order(orders, catalog)
        orders.expire_if_due(awaiting.order_id, now=NOW + timedelta(minutes=20))
        late = await buy(service, awaiting, charge="support-late")
        assert late.outcome == "late_payment"
        text = await service.paysupport_text(
            order_id=awaiting.order_id, requesting_user_id=BUYER)
        assert "100 ★" in text
        assert "возврат Stars ожидает выполнения" in text

        await reconcile_refunds_async(
            store, orders, TelegramRefundAPI(bot, store), now=NOW)
        text = await service.paysupport_text(
            order_id=awaiting.order_id, requesting_user_id=BUYER)
        assert "Возврат звёзд подтверждён" in text
        # A UUID holder who is not the buyer and not a global admin sees no
        # amount/status at all.
        denied_service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=FakeQueue(), grant_port=FakeGrants(admin=False),
            secret=SECRET, now_fn=lambda: NOW)
        hidden = await denied_service.paysupport_text(
            order_id=awaiting.order_id, requesting_user_id=999)
        assert awaiting.order_id not in hidden
        assert "★" not in hidden
    finally:
        store.close()


@pytest.mark.asyncio
async def test_handler_precheckout_and_successful_payment_entrypoints(tmp_path):
    from types import SimpleNamespace

    from handlers.shop import (
        setup_shop,
        shop_pre_checkout,
        shop_successful_payment,
    )

    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    try:
        service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=queue, grant_port=grants, secret=SECRET,
            now_fn=lambda: NOW,
            context_provider=lambda order: OfferContext(chat_id=order.chat_id))
        setup_shop(service)
        awaiting = awaiting_order(orders, catalog)
        payload = payload_for(awaiting)
        query = FakeQuery(
            id="q-entry", from_user=SimpleNamespace(id=BUYER),
            currency=XTR, total_amount=100, invoice_payload=payload)
        await shop_pre_checkout(query)
        assert bot.precheckout_answers[-1]["ok"] is True

        message = FakeMessage(
            successful_payment=SimpleNamespace(
                currency=XTR, total_amount=100, invoice_payload=payload,
                telegram_payment_charge_id="entry-charge",
                provider_payment_charge_id=None),
            from_user=SimpleNamespace(id=BUYER),
            chat=SimpleNamespace(id=CHAT),
            date=NOW + timedelta(minutes=1))
        await shop_successful_payment(message)
        assert message.replies == ["Оплата получена. Запускаю заказ."]
        paid = store.get(awaiting.order_id)
        assert paid.status is OrderStatus.PAID
        assert paid.payment.charge_id == "entry-charge"
        assert len(queue.orders) == 1
        assert len(grants.issued) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_handler_precheckout_uses_real_context_provider(tmp_path):
    from types import SimpleNamespace

    from handlers.shop import setup_shop, shop_pre_checkout

    store, catalog, orders, _, bot, _, _ = make_stack(tmp_path)
    try:
        service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=FakeQueue(), grant_port=FakeGrants(),
            secret=SECRET, now_fn=lambda: NOW,
            context_provider=lambda order: OfferContext(
                chat_id=order.chat_id, slot_available=False))
        setup_shop(service)
        awaiting = awaiting_order(orders, catalog)
        query = FakeQuery(
            id="q-provider", from_user=SimpleNamespace(id=BUYER),
            currency=XTR, total_amount=100,
            invoice_payload=payload_for(awaiting))
        await shop_pre_checkout(query)
        assert bot.precheckout_answers[-1]["ok"] is False
    finally:
        store.close()


@pytest.mark.asyncio
async def test_paid_sales_fail_closed_without_managed_grants(tmp_path):
    from services.stars_payments import PaymentConfigError

    class UnavailableGrants(FakeGrants):
        available = False

    store, catalog, orders, _, bot, _, _ = make_stack(tmp_path)
    try:
        service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=FakeQueue(), grant_port=UnavailableGrants(),
            secret=SECRET, now_fn=lambda: NOW)
        quoted = quote_order(orders, catalog)
        with pytest.raises(PaymentConfigError):
            await service.create_invoice(
                quoted.order_id, context=OfferContext(chat_id=CHAT),
                expected_version=quoted.version,
                idempotency_key="no-grants")
        awaiting = awaiting_order(orders, catalog)
        result = await service.handle_pre_checkout(
            query_id="q-no-grants", payer_user_id=BUYER, currency=XTR,
            total_amount=100, invoice_payload=payload_for(awaiting))
        assert result.approved is False
        assert bot.invoices == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_handler_reports_durable_refund_and_dedups_replayed_update(
        tmp_path):
    from types import SimpleNamespace

    from handlers.shop import (
        setup_shop,
        shop_successful_payment,
    )

    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        setup_shop(service)
        awaiting = awaiting_order(orders, catalog)
        payload = payload_for(awaiting)
        orphan_payload = encode_invoice_payload(
            order_id="handler-orphan-order", nonce="orphan-nonce",
            amount_xtr=100, secret=SECRET)
        orphan = FakeMessage(
            successful_payment=SimpleNamespace(
                currency=XTR, total_amount=100,
                invoice_payload=orphan_payload,
                telegram_payment_charge_id="handler-orphan",
                provider_payment_charge_id=None),
            from_user=SimpleNamespace(id=BUYER),
            chat=SimpleNamespace(id=CHAT),
            date=NOW + timedelta(minutes=1))
        await shop_successful_payment(orphan)
        assert "Возврат звёзд поставлен в очередь" in orphan.replies[0]
        assert store.outbox_entries()[0].charge_id == "handler-orphan"

        message = FakeMessage(
            successful_payment=SimpleNamespace(
                currency=XTR, total_amount=100, invoice_payload=payload,
                telegram_payment_charge_id="handler-charge",
                provider_payment_charge_id=None),
            from_user=SimpleNamespace(id=BUYER),
            chat=SimpleNamespace(id=CHAT),
            date=NOW + timedelta(minutes=2))
        await shop_successful_payment(message)
        assert message.replies == ["Оплата получена. Запускаю заказ."]
        # Telegram retries the same update: no second user-visible reply.
        await shop_successful_payment(message)
        assert message.replies == ["Оплата получена. Запускаю заказ."]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_handler_paysupport_and_free_admin_denial(tmp_path):
    from types import SimpleNamespace

    from handlers.shop import (
        setup_shop,
        shop_admin_free,
        shop_paysupport,
    )

    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        setup_shop(service)
        awaiting = awaiting_order(orders, catalog)
        message = FakeMessage(
            text=f"/paysupport {awaiting.order_id}",
            from_user=SimpleNamespace(id=BUYER),
            chat=SimpleNamespace(id=CHAT))
        await shop_paysupport(message)
        assert awaiting.order_id in message.replies[-1]
        assert "Оплата ещё не подтверждена" in message.replies[-1]

        denied_service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=FakeQueue(), grant_port=FakeGrants(admin=False),
            secret=SECRET, now_fn=lambda: NOW)
        setup_shop(denied_service)
        admin_message = FakeMessage(
            text="/shop_admin personality 1",
            from_user=SimpleNamespace(id=999),
            chat=SimpleNamespace(id=CHAT))
        await shop_admin_free(admin_message)
        assert admin_message.replies == [
            "Недоступно: нужен глобальный администратор."]
        assert bot.invoices == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_handler_reconcile_is_admin_only_and_read_only(tmp_path):
    from types import SimpleNamespace

    from handlers.shop import setup_shop, shop_reconcile

    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    try:
        denied_service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=FakeQueue(), grant_port=FakeGrants(admin=False),
            secret=SECRET, now_fn=lambda: NOW)
        setup_shop(denied_service)
        denied = FakeMessage(
            from_user=SimpleNamespace(id=999), chat=SimpleNamespace(id=CHAT))
        await shop_reconcile(denied)
        assert denied.replies == [
            "Недоступно: нужен глобальный администратор."]

        setup_shop(ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store, bot=bot,
            execution_queue=FakeQueue(), grant_port=FakeGrants(admin=True),
            secret=SECRET, now_fn=lambda: NOW))
        allowed = FakeMessage(
            from_user=SimpleNamespace(id=BUYER), chat=SimpleNamespace(id=CHAT))
        await shop_reconcile(allowed)
        assert "Расхождений нет" in allowed.replies[-1]
        assert "secret" not in allowed.replies[-1].lower()
    finally:
        store.close()
