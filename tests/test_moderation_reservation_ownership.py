"""MODERATION-RESERVATION-OWNERSHIP-01.

The per-target moderation pricing reservation must be owned by *each*
confirmed order.  Before this fix the aggregate table kept a single row per
``resource_key`` and a longer later purchase overwrote the earlier order's
``order_id``; releasing the later order then deleted the whole row and the
earlier paid term silently disappeared.

These are real-SQLite store tests (no mocks): contributions are asserted
against the durable table itself, independently of the aggregate cache.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone

from services.shop_catalog import (
    MappingSettings,
    ProductKey,
    ShopCatalog,
    moderation_pricing_resource_key,
)
from services.shop_orders import (
    FinancialState,
    Order,
    OrderService,
    OrderStatus,
)
from services.shop_store import (
    SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE,
    SHOP_MODERATION_RESERVATION_TABLE,
    SQLiteShopStore,
)

CHAT = -100_900_000_001
TARGET = 20
BASE = 2_000_000_000  # 2033-05-18, safely after any real clock in tests
KEY = moderation_pricing_resource_key(CHAT, TARGET, "temp_ban")


def _open(tmp_path) -> SQLiteShopStore:
    return SQLiteShopStore(str(tmp_path / "shop.db"))


def _contributions(tmp_path, key: str = KEY) -> dict[str, int]:
    """Read the real ownership rows; the aggregate is not the oracle."""
    conn = sqlite3.connect(str(tmp_path / "shop.db"))
    try:
        rows = conn.execute(
            f"SELECT order_id, until FROM "
            f"{SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE} "
            "WHERE resource_key=? ORDER BY order_id", (key,)).fetchall()
    finally:
        conn.close()
    return {str(order_id): int(until) for order_id, until in rows}


def _catalog() -> ShopCatalog:
    return ShopCatalog(settings=MappingSettings({}))


def _orders(store: SQLiteShopStore) -> OrderService:
    return OrderService(store, _catalog())


def test_release_latest_order_keeps_earlier_contribution(tmp_path):
    """(A until=100 -> B until=101 -> release B) keeps A alive."""
    store = _open(tmp_path)
    try:
        assert store.reserve_moderation_restriction(
            KEY, BASE + 100, order_id="order-A", now=BASE) == (True, BASE + 100)
        assert store.reserve_moderation_restriction(
            KEY, BASE + 101, order_id="order-B", now=BASE) == (True, BASE + 101)
        assert store.moderation_reserved_until(KEY, now=BASE) == BASE + 101
        assert store.release_moderation_reservation(
            "order-B", resource_key=KEY, now=BASE) == 1

        # BUG on the unfixed base: the whole aggregate row was owned by B, so
        # releasing B drops A's already-paid term as well.
        assert store.moderation_reserved_until(KEY, now=BASE) == BASE + 100
        assert _contributions(tmp_path) == {"order-A": BASE + 100}
    finally:
        store.close()


def test_release_earlier_order_keeps_later_contribution(tmp_path):
    store = _open(tmp_path)
    try:
        store.reserve_moderation_restriction(
            KEY, BASE + 100, order_id="order-A", now=BASE)
        store.reserve_moderation_restriction(
            KEY, BASE + 101, order_id="order-B", now=BASE)
        assert store.release_moderation_reservation(
            "order-A", resource_key=KEY, now=BASE) == 1
        assert store.moderation_reserved_until(KEY, now=BASE) == BASE + 101
        assert _contributions(tmp_path) == {"order-B": BASE + 101}
    finally:
        store.close()


def test_repeat_reservation_same_order_updates_its_contribution(tmp_path):
    store = _open(tmp_path)
    try:
        store.reserve_moderation_restriction(
            KEY, BASE + 100, order_id="order-A", now=BASE)
        store.reserve_moderation_restriction(
            KEY, BASE + 101, order_id="order-B", now=BASE)
        # The same order reserving again owns one contribution, not a second
        # row; a longer re-quote extends exactly that order's term.
        assert store.reserve_moderation_restriction(
            KEY, BASE + 201, order_id="order-B", now=BASE) == (
                True, BASE + 201)
        assert store.moderation_reserved_until(KEY, now=BASE) == BASE + 201
        assert _contributions(tmp_path) == {
            "order-A": BASE + 100, "order-B": BASE + 201}

        store.release_moderation_reservation("order-B", resource_key=KEY, now=BASE)
        assert store.moderation_reserved_until(KEY, now=BASE) == BASE + 100
    finally:
        store.close()


def test_cancel_of_one_order_keeps_other_contribution(tmp_path):
    store = _open(tmp_path)
    service = _orders(store)
    now = datetime.fromtimestamp(BASE, timezone.utc)
    try:
        first = service.create_draft(
            buyer_user_id=1, product_key=ProductKey.MODERATION,
            chat_id=CHAT, order_id="order-A", now=now)
        second = service.create_draft(
            buyer_user_id=1, product_key=ProductKey.MODERATION,
            chat_id=CHAT, order_id="order-B", now=now)
        store.reserve_moderation_restriction(
            KEY, BASE + 100, order_id=first.order_id, now=BASE)
        store.reserve_moderation_restriction(
            KEY, BASE + 101, order_id=second.order_id, now=BASE)

        service.cancel(first.order_id, expected_version=first.version,
                       idempotency_key="cancel-A", reason="test_cancel",
                       now=now)

        assert store.moderation_reserved_until(KEY, now=BASE) == BASE + 101
        assert _contributions(tmp_path) == {"order-B": BASE + 101}
    finally:
        store.close()


def test_expiry_of_one_order_keeps_other_contribution(tmp_path):
    """``expire_if_due`` removes only the expiring order's contribution."""
    store = _open(tmp_path)
    service = _orders(store)
    now = datetime.fromtimestamp(BASE, timezone.utc)
    expired = Order(
        order_id="order-A", product_key=ProductKey.MODERATION,
        buyer_user_id=1, chat_id=CHAT, origin_chat_id=CHAT,
        status=OrderStatus.AWAITING_PAYMENT, quote=None, draft_revision=0,
        created_at=now, updated_at=now, version=0,
        financial_state=FinancialState.AWAITING_PAYMENT,
        reservation_until=now - timedelta(minutes=1))
    try:
        store.create(expired)
        store.reserve_moderation_restriction(
            KEY, BASE + 100, order_id="order-A", now=BASE)
        store.reserve_moderation_restriction(
            KEY, BASE + 101, order_id="order-B", now=BASE)

        service.expire_if_due("order-A", now=now)

        assert store.moderation_reserved_until(KEY, now=BASE) == BASE + 101
        assert _contributions(tmp_path) == {"order-B": BASE + 101}
    finally:
        store.close()


def test_refund_path_release_of_one_order_keeps_other_contribution(tmp_path):
    """The refund/failure paths call the same order-scoped store release."""
    store = _open(tmp_path)
    try:
        store.reserve_moderation_restriction(
            KEY, BASE + 100, order_id="order-A", now=BASE)
        store.reserve_moderation_restriction(
            KEY, BASE + 101, order_id="order-B", now=BASE)
        # Refund/reject/execution-failure paths release by order id only.
        assert store.release_moderation_reservation("order-A", now=BASE) == 1
        assert store.moderation_reserved_until(KEY, now=BASE) == BASE + 101
        assert _contributions(tmp_path) == {"order-B": BASE + 101}
    finally:
        store.close()


def test_release_only_touches_the_requested_resource_key(tmp_path):
    other_key = moderation_pricing_resource_key(CHAT, TARGET, "mute")
    store = _open(tmp_path)
    try:
        store.reserve_moderation_restriction(
            KEY, BASE + 100, order_id="order-A", now=BASE)
        store.reserve_moderation_restriction(
            other_key, BASE + 200, order_id="order-A", now=BASE)
        assert store.release_moderation_reservation(
            "order-A", resource_key=KEY, now=BASE) == 1
        assert store.moderation_reserved_until(KEY, now=BASE) is None
        assert store.moderation_reserved_until(
            other_key, now=BASE) == BASE + 200
    finally:
        store.close()


def test_reopen_same_database_keeps_contributions_and_aggregate(tmp_path):
    store = _open(tmp_path)
    try:
        store.reserve_moderation_restriction(
            KEY, BASE + 100, order_id="order-A", now=BASE)
        store.reserve_moderation_restriction(
            KEY, BASE + 101, order_id="order-B", now=BASE)
    finally:
        store.close()

    reopened = _open(tmp_path)
    try:
        assert reopened.moderation_reserved_until(KEY, now=BASE) == BASE + 101
        assert _contributions(tmp_path) == {
            "order-A": BASE + 100, "order-B": BASE + 101}
        assert reopened.release_moderation_reservation("order-B", now=BASE) == 1
        assert reopened.moderation_reserved_until(KEY, now=BASE) == BASE + 100
    finally:
        reopened.close()


def test_legacy_aggregate_row_is_seeded_into_contributions(tmp_path):
    """An existing 2.58.345 aggregate row becomes a real owned contribution."""
    store = _open(tmp_path)
    store.close()

    db_path = str(tmp_path / "shop.db")
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(
            f"DELETE FROM {SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE}")
        conn.execute(
            f"INSERT INTO {SHOP_MODERATION_RESERVATION_TABLE} "
            "(resource_key, until, order_id, updated_at) VALUES (?, ?, ?, ?)",
            (KEY, BASE + 100, "legacy-order", str(BASE)))
        conn.commit()
    finally:
        conn.close()

    reopened = _open(tmp_path)
    try:
        assert reopened.moderation_reserved_until(KEY, now=BASE) == BASE + 100
        assert _contributions(tmp_path) == {"legacy-order": BASE + 100}
        assert reopened.release_moderation_reservation("legacy-order", now=BASE) == 1
        assert reopened.moderation_reserved_until(KEY, now=BASE) is None
    finally:
        reopened.close()


def test_expired_contribution_is_not_live_and_does_not_block(tmp_path):
    store = _open(tmp_path)
    try:
        store.reserve_moderation_restriction(
            KEY, BASE - 1, order_id="order-old", now=BASE - 10)
        assert store.moderation_reserved_until(KEY, now=BASE) is None
        # A later purchase after the old term expired is not refused.
        assert store.reserve_moderation_restriction(
            KEY, BASE + 100, order_id="order-new", now=BASE) == (
                True, BASE + 100)
        assert store.moderation_reserved_until(KEY, now=BASE) == BASE + 100
    finally:
        store.close()
