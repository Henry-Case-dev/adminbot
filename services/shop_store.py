"""EPIC-LIVING-PERSONALITY v0.6 §4 — durable SQLite-хранилище магазина.

Слой интеграции поверх чистого ядра ``shop_orders``/``stars_payments``:

* ``shop_orders`` — заказ, CAS по ``version``, уникальный ``payment_charge_id``
  (глобально и, значит, на заказ), отдельные ``refund_*``/``failure_reason``;
* ``shop_order_events`` — append-only история переходов;
* ``shop_idempotency`` — сохранённый эффект ``(order_id, key)``;
* ``shop_ledger`` — durable ledger + refund-outbox: ``requires_refund`` и
  ``refund_state`` (``pending``/``attention``/``confirmed``), уникальные
  эффекты charge (один payment_credit и один confirmed refund на charge);
* ``shop_refund_tx_bindings`` — одноразовая привязка Stars-транзакции возврата
  к конкретному charge (у транзакции нет charge id, поэтому подтверждение
  ``attention`` возможно только по однозначной привязке).

Миграция — v53 (grants занимают v52), DDL аддитивен и идемпотентен
(``CREATE TABLE IF NOT EXISTS`` + ``CREATE INDEX IF NOT EXISTS``). Существующие
таблицы v52 не меняются.

``SQLiteShopStore`` синхронный, потому что контракт ``OrderStore``/
``PaymentLedger`` синхронный; он открывает собственное WAL-соединение к тому
же файлу SQLite и сериализует записи process-lock'ом. Это позволяет
``verify_successful_payment`` + ``mark_paid`` выполнить в одной транзакции
через ``atomic()`` и не терять связку «ledger credit + платёжный факт».
"""
from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sqlite3
import threading
import time
import uuid
from collections import Counter
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Protocol, Sequence

from services import shop_claims
from services import sqlite_write_gate as _write_gate
from services.shop_catalog import (
    AuthorizationSource,
    Directive,
    PriceState,
    ProductKey,
    ProductScope,
    Quote,
    XTR_CURRENCY,
)
from services.shop_orders import (
    FinancialState,
    IdempotencyConflict,
    IdempotencyRecord,
    InvalidOrderData,
    Order,
    OrderEvent,
    OrderExists,
    OrderNotFound,
    OrderStatus,
    OrderStore,
    OrderVersionConflict,
    PaymentRecord,
    RefundRecord,
)
from services.stars_payments import (
    DuplicateRefundError,
    LedgerConflict,
    LedgerEntry,
    LedgerKind,
    PaymentError,
    PaymentLedger,
    decode_invoice_payload,
    record_refund_result,
)

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Schema (shop durable schema revision 56; global migration step v53)
# ---------------------------------------------------------------------------

#: The shop store's own additive schema revision. It is deliberately separate
#: from the global ``PRAGMA user_version`` (the dynamic migration-runner head):
#: the shop durable step is v53 and every later shop addition is an
#: idempotent ``CREATE ... IF NOT EXISTS`` reconcile through ``SHOP_DDL`` /
#: :func:`ensure_schema`, never a new global step. Bumping this revision marks
#: the new table in release metadata while the runner version stays put.
#: 55: per-order ownership contributions for the moderation price reservation.
#: 56: durable bounded reconciliation cursor + status/order keyset index.
SHOP_SCHEMA_VERSION = 56

SHOP_ORDERS_TABLE = "shop_orders"
SHOP_ORDER_EVENTS_TABLE = "shop_order_events"
SHOP_LEDGER_TABLE = "shop_ledger"
SHOP_IDEMPOTENCY_TABLE = "shop_idempotency"
SHOP_REFUND_TX_TABLE = "shop_refund_tx_bindings"
SHOP_MODERATION_RESERVATION_TABLE = "shop_moderation_pricing_reservations"
SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE = (
    "shop_moderation_pricing_reservation_contributions")
SHOP_RUNTIME_CURSORS_TABLE = "shop_runtime_cursors"

SHOP_ORDERS_DDL = """
CREATE TABLE IF NOT EXISTS shop_orders (
    order_id TEXT PRIMARY KEY,
    product_key TEXT NOT NULL,
    buyer_user_id INTEGER NOT NULL,
    chat_id INTEGER,
    origin_chat_id INTEGER,
    status TEXT NOT NULL,
    financial_state TEXT NOT NULL,
    draft_revision INTEGER NOT NULL DEFAULT 0,
    version INTEGER NOT NULL,
    quote_json TEXT,
    payment_json TEXT,
    payment_charge_id TEXT,
    refund_json TEXT,
    authorization_ref TEXT,
    execution_ref TEXT,
    failure_reason TEXT,
    invoice_link TEXT,
    reservation_until TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
)
"""

SHOP_ORDER_EVENTS_DDL = """
CREATE TABLE IF NOT EXISTS shop_order_events (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    from_status TEXT NOT NULL,
    to_status TEXT NOT NULL,
    at TEXT NOT NULL,
    reason TEXT,
    idempotency_key TEXT
)
"""

SHOP_LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS shop_ledger (
    entry_id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    order_id TEXT NOT NULL,
    charge_id TEXT,
    amount_xtr INTEGER NOT NULL,
    balance_effect_xtr INTEGER NOT NULL,
    idempotency_key TEXT NOT NULL,
    created_at TEXT NOT NULL,
    requires_refund INTEGER NOT NULL DEFAULT 0,
    refund_state TEXT NOT NULL DEFAULT 'none',
    note TEXT,
    payer_user_id INTEGER
)
"""

SHOP_IDEMPOTENCY_DDL = """
CREATE TABLE IF NOT EXISTS shop_idempotency (
    order_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    target_status TEXT NOT NULL,
    result_version INTEGER NOT NULL,
    applied_at TEXT NOT NULL,
    PRIMARY KEY (order_id, idempotency_key)
)
"""

#: Persistent consumption of a Stars refund transaction. A StarTransaction has
#: no ``telegram_payment_charge_id``, so the only safe way to close an
#: ``attention`` refund is to bind one concrete transaction to one charge.
#: The primary key makes a transaction single-use across all rows/workers;
#: ``entry_id`` lets a crashed confirmation resume without guessing again.
SHOP_REFUND_TX_DDL = """
CREATE TABLE IF NOT EXISTS shop_refund_tx_bindings (
    transaction_id TEXT PRIMARY KEY,
    entry_id TEXT NOT NULL,
    charge_id TEXT NOT NULL,
    amount_xtr INTEGER NOT NULL,
    payer_user_id INTEGER,
    bound_at TEXT NOT NULL
)
"""

#: Per-target pricing reservation for moderation accumulation. The native
#: restriction is applied by the asynchronous executor; a concurrent second
#: purchase must nevertheless see every already-owned future term.
#:
#: Ownership is per confirmed order: each order writes an independent
#: contribution to ``shop_moderation_pricing_reservation_contributions`` and
#: the live aggregate is ``MAX(until)`` of the live contributions. The older
#: ``shop_moderation_pricing_reservations`` row is kept as an aggregate cache
#: (and as the compatibility surface for a code-only rollback): old code only
#: reads/writes that one row per resource and never sees the contribution
#: table, so rolling back leaves the new table inert.
#:
#: Additive since shop schema revision 54 (2.58.342); the contribution table
#: lands additively at revision 55. A fresh database gets both from the
#: versioned v53 shop step (``SHOP_DDL``); an existing head gets them from
#: :func:`ensure_schema` on store open, exactly like every prior shop additive
#: table. No global migration step / ``user_version`` bump: old code never
#: reads the contribution table, so a rollback leaves it (ignored) in place.
SHOP_MODERATION_RESERVATION_DDL = """
CREATE TABLE IF NOT EXISTS shop_moderation_pricing_reservations (
    resource_key TEXT PRIMARY KEY,
    until INTEGER NOT NULL,
    order_id TEXT,
    updated_at TEXT NOT NULL
)
"""

#: One row per (resource, order): an order's own contribution never gets
#: overwritten by a later order on the same target. Release/cancel/refund/
#: expiry delete exactly this order's contribution; the aggregate falls back
#: to the remaining live contributions or the resource becomes free.
SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_DDL = """
CREATE TABLE IF NOT EXISTS shop_moderation_pricing_reservation_contributions (
    resource_key TEXT NOT NULL,
    order_id TEXT NOT NULL,
    until INTEGER NOT NULL,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (resource_key, order_id)
)
"""

#: Durable cursor/checkpoint rows for bounded maintenance scans. This is a
#: pure additive support table: old code never reads it, so a code-only
#: rollback leaves it safely ignored; no global migration step is added and
#: ``PRAGMA user_version`` stays unchanged.
SHOP_RUNTIME_CURSORS_DDL = """
CREATE TABLE IF NOT EXISTS shop_runtime_cursors (
    name TEXT PRIMARY KEY,
    cursor TEXT NOT NULL DEFAULT '',
    updated_at TEXT NOT NULL
)
"""

SHOP_INDEX_DDL: tuple[str, ...] = (
    # Один charge — один платёжный факт глобально и один confirmed refund.
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_orders_payment_charge "
    "ON shop_orders(payment_charge_id) WHERE payment_charge_id IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_ledger_confirmed_refund "
    "ON shop_ledger(charge_id) WHERE kind = 'refund_confirmed' "
    "AND charge_id IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_ledger_payment_charge "
    "ON shop_ledger(charge_id) WHERE kind = 'payment_credit' "
    "AND charge_id IS NOT NULL",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_ledger_idempotency "
    "ON shop_ledger(idempotency_key)",
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_order_events_effect "
    "ON shop_order_events(order_id, at, to_status, "
    "IFNULL(idempotency_key, ''))",
    "CREATE INDEX IF NOT EXISTS idx_shop_orders_buyer "
    "ON shop_orders(buyer_user_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_shop_orders_status "
    "ON shop_orders(status, updated_at)",
    "CREATE INDEX IF NOT EXISTS idx_shop_ledger_order "
    "ON shop_ledger(order_id, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_shop_ledger_outbox "
    "ON shop_ledger(requires_refund, refund_state)",
    "CREATE INDEX IF NOT EXISTS idx_shop_refund_tx_entry "
    f"ON {SHOP_REFUND_TX_TABLE}(entry_id)",
    "CREATE INDEX IF NOT EXISTS idx_shop_moderation_reservation_contrib_order "
    "ON shop_moderation_pricing_reservation_contributions(order_id)",
    # Bounded keyset pagination over one order status without scanning/
    # hydrating every delivered/active order on each maintenance tick.
    "CREATE INDEX IF NOT EXISTS idx_shop_orders_status_order "
    "ON shop_orders(status, order_id)",
)

SHOP_DDL: tuple[str, ...] = (
    SHOP_ORDERS_DDL,
    SHOP_ORDER_EVENTS_DDL,
    SHOP_LEDGER_DDL,
    SHOP_IDEMPOTENCY_DDL,
    SHOP_REFUND_TX_DDL,
    SHOP_MODERATION_RESERVATION_DDL,
    SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_DDL,
    SHOP_RUNTIME_CURSORS_DDL,
) + SHOP_INDEX_DDL


def ensure_schema(conn) -> None:
    """Аддитивная идемпотентная схема; безопасно вызывать многократно."""
    for statement in SHOP_DDL:
        conn.execute(statement)
    _ensure_ledger_columns(conn)
    _ensure_order_columns(conn)
    _seed_moderation_reservation_contributions(conn)
    try:
        conn.commit()
    except AttributeError:      # pragma: no cover - raw sqlite3 connection
        pass


def _seed_moderation_reservation_contributions(conn) -> None:
    """Turn every pre-ownership aggregate row into a real owned contribution.

    ``INSERT OR IGNORE`` is idempotent and never overwrites an owner's newer
    contribution. Rows without an order id cannot be attributed to a checkout
    and are left in the compatibility table only. No deletes, no backfill of
    already-lost rows.
    """
    try:
        conn.execute(
            "INSERT OR IGNORE INTO "
            f"{SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE} "
            "(resource_key, order_id, until, updated_at) "
            "SELECT resource_key, order_id, until, updated_at "
            f"FROM {SHOP_MODERATION_RESERVATION_TABLE} "
            "WHERE order_id IS NOT NULL AND order_id <> ''")
    except Exception:      # pragma: no cover - never break store open on seed
        logger.warning("[shop] moderation reservation contribution seed "
                       "failed", exc_info=True)


def _ensure_ledger_columns(conn) -> None:
    """Догоняет additive-колонки на уже существующей v53-таблице.

    ``CREATE TABLE IF NOT EXISTS`` не добавляет новые колонки в БД, созданную
    промежуточным кандидатом. Никаких destructive-операций: только ALTER ADD.
    """
    try:
        rows = conn.execute("PRAGMA table_info(shop_ledger)").fetchall()
    except Exception:      # pragma: no cover - fresh DB / driver difference
        return
    columns = {str(row[1]) for row in rows}
    if "payer_user_id" not in columns:
        conn.execute("ALTER TABLE shop_ledger ADD COLUMN payer_user_id INTEGER")


def _ensure_order_columns(conn) -> None:
    """Additive invoice link column for existing shop_orders tables."""
    try:
        rows = conn.execute("PRAGMA table_info(shop_orders)").fetchall()
    except Exception:      # pragma: no cover - fresh DB / driver difference
        return
    columns = {str(row[1]) for row in rows}
    if columns and "invoice_link" not in columns:
        conn.execute("ALTER TABLE shop_orders ADD COLUMN invoice_link TEXT")


# ---------------------------------------------------------------------------
# Serialization
# ---------------------------------------------------------------------------


def _iso(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat()


def _dt(value: Any) -> datetime | None:
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    parsed = datetime.fromisoformat(str(value))
    return parsed if parsed.tzinfo is not None else parsed.replace(
        tzinfo=timezone.utc)


def quote_to_json(quote: Quote | None) -> str | None:
    if quote is None:
        return None
    return json.dumps({
        "quote_id": quote.quote_id,
        "revision": quote.revision,
        "product_key": quote.product_key.value,
        "scope": quote.scope.value,
        "chat_id": quote.chat_id,
        "origin_chat_id": quote.origin_chat_id,
        "duration_seconds": quote.duration_seconds,
        "directives": [d.value for d in quote.directives],
        "list_price_xtr": quote.list_price_xtr,
        "actual_price_xtr": quote.actual_price_xtr,
        "currency": quote.currency,
        "authorization_source": quote.authorization_source.value,
        "pricing_revision": quote.pricing_revision,
        "nonce": quote.nonce,
        "terms": dict(quote.terms),
        "frozen_at": _iso(quote.frozen_at),
        "tier_label": quote.tier_label,
        # The explicit indefinite term is durable material, not only a
        # formatting hint: a reloaded quote must re-evaluate its own tariff.
        "indefinite": bool(quote.indefinite),
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def quote_from_json(raw: str | None) -> Quote | None:
    if not raw:
        return None
    data = json.loads(raw)
    return Quote(
        quote_id=str(data["quote_id"]),
        revision=int(data["revision"]),
        product_key=ProductKey(data["product_key"]),
        scope=ProductScope(data["scope"]),
        chat_id=data.get("chat_id"),
        origin_chat_id=data.get("origin_chat_id"),
        duration_seconds=int(data["duration_seconds"]),
        directives=tuple(Directive(value) for value in data["directives"]),
        list_price_xtr=int(data["list_price_xtr"]),
        actual_price_xtr=int(data["actual_price_xtr"]),
        currency=str(data["currency"]),
        authorization_source=AuthorizationSource(data["authorization_source"]),
        pricing_revision=str(data["pricing_revision"]),
        nonce=str(data["nonce"]),
        terms=dict(data.get("terms") or {}),
        frozen_at=_dt(data["frozen_at"]),
        tier_label=data.get("tier_label"),
        # Legacy rows have no explicit field; their frozen terms still carry
        # the indefinite fact, so a reload never degrades to a finite term.
        indefinite=bool(data.get("indefinite",
                                 (data.get("terms") or {}).get("indefinite"))),
    )


def payment_to_json(payment: PaymentRecord | None) -> str | None:
    if payment is None:
        return None
    return json.dumps({
        "charge_id": payment.charge_id,
        "amount_xtr": payment.amount_xtr,
        "currency": payment.currency,
        "payer_user_id": payment.payer_user_id,
        "payload_nonce": payment.payload_nonce,
        "paid_at": _iso(payment.paid_at),
        "provider_charge_id": payment.provider_charge_id,
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def payment_from_json(raw: str | None) -> PaymentRecord | None:
    if not raw:
        return None
    data = json.loads(raw)
    return PaymentRecord(
        charge_id=str(data["charge_id"]),
        amount_xtr=int(data["amount_xtr"]),
        currency=str(data["currency"]),
        payer_user_id=int(data["payer_user_id"]),
        payload_nonce=str(data["payload_nonce"]),
        paid_at=_dt(data["paid_at"]),
        provider_charge_id=data.get("provider_charge_id"),
    )


def refund_to_json(refund: RefundRecord | None) -> str | None:
    if refund is None:
        return None
    return json.dumps({
        "refund_id": refund.refund_id,
        "amount_xtr": refund.amount_xtr,
        "reason_code": refund.reason_code,
        "status": refund.status,
        "created_at": _iso(refund.created_at),
        "confirmed_at": _iso(refund.confirmed_at),
    }, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def refund_from_json(raw: str | None) -> RefundRecord | None:
    if not raw:
        return None
    data = json.loads(raw)
    return RefundRecord(
        refund_id=str(data["refund_id"]),
        amount_xtr=int(data["amount_xtr"]),
        reason_code=str(data["reason_code"]),
        status=str(data["status"]),
        created_at=_dt(data["created_at"]),
        confirmed_at=_dt(data.get("confirmed_at")),
    )


_ORDER_COLUMNS = (
    "order_id, product_key, buyer_user_id, chat_id, origin_chat_id, status, "
    "financial_state, draft_revision, version, quote_json, payment_json, "
    "payment_charge_id, refund_json, authorization_ref, execution_ref, "
    "failure_reason, invoice_link, reservation_until, created_at, updated_at"
)


#: Bound for ``IN (...)`` hydration queries. Purely technical SQLite
#: parameter bound (far below SQLITE_MAX_VARIABLE_NUMBER); pagination still
#: exposes every order in bounded batches.
_HYDRATE_CHUNK = 400


class _MeasuredLock:
    """Re-entrant lock that records how long callers wait for the connection.

    The wait time is a maintenance metric (lock contention), not a product
    limit; it never changes lock semantics.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.wait_seconds = 0.0
        self.acquires = 0

    def __enter__(self):
        started = time.perf_counter()
        self._lock.acquire()
        self.wait_seconds += time.perf_counter() - started
        self.acquires += 1
        return self

    def __exit__(self, exc_type, exc, tb):
        self._lock.release()
        return False

    def acquire(self, *args, **kwargs):
        started = time.perf_counter()
        acquired = self._lock.acquire(*args, **kwargs)
        if acquired:
            self.wait_seconds += time.perf_counter() - started
            self.acquires += 1
        return acquired

    def release(self):
        return self._lock.release()


class SQLiteShopStore(OrderStore, PaymentLedger):
    """Durable store+ledger на одном SQLite-соединении (WAL)."""

    def __init__(self, db_path: str, *, timeout: float = 5.0,
                 read_only: bool = False):
        self._path = str(db_path)
        self._lock = _MeasuredLock()
        self._tx_depth = 0
        self._sql_statements = 0
        self._profile_sql = False
        self._recent_sql: list[str] = []
        if read_only:
            # A dry run/inspection must not create tables, indexes, WAL or
            # sidecars.  URI mode=ro plus query_only makes every write fail at
            # the SQLite boundary instead of relying on caller discipline.
            import pathlib
            uri = (pathlib.Path(self._path).resolve().as_uri()
                   + "?mode=ro&immutable=1")
            self._conn = sqlite3.connect(uri, uri=True, timeout=timeout,
                                         check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA query_only=ON")
            self._conn.execute("PRAGMA busy_timeout=5000")
        else:
            self._conn = sqlite3.connect(self._path, timeout=timeout,
                                         check_same_thread=False)
            self._conn.row_factory = sqlite3.Row
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            with _write_gate.sync_write_guard(self._path):
                ensure_schema(self._conn)
                self._conn.commit()

        self._conn.set_trace_callback(self._trace_sql)

    def _trace_sql(self, statement: str) -> None:
        self._sql_statements += 1
        if self._profile_sql:
            if len(self._recent_sql) >= 200:
                self._recent_sql.pop(0)
            self._recent_sql.append(str(statement))

    # --- observability --------------------------------------------------
    @property
    def sql_statement_count(self) -> int:
        return int(self._sql_statements)

    @property
    def lock_wait_seconds(self) -> float:
        return float(self._lock.wait_seconds)

    def set_sql_profiling(self, enabled: bool) -> None:
        self._profile_sql = bool(enabled)
        if not self._profile_sql:
            self._recent_sql = []

    def recent_sql(self) -> list[str]:
        return list(self._recent_sql)

    def metrics(self) -> dict[str, Any]:
        return {
            "sql_statements": self.sql_statement_count,
            "lock_wait_seconds": self.lock_wait_seconds,
            "lock_acquires": int(self._lock.acquires),
        }

    # --- lifecycle/transaction -----------------------------------------
    def close(self) -> None:
        with self._lock:
            self._conn.close()

    async def run_async(self, op: str, *args, **kwargs):
        """Выполнить sync-операцию store в worker-thread (не на event loop)."""
        return await asyncio.to_thread(getattr(self, op), *args, **kwargs)

    @contextlib.contextmanager
    def atomic(self):
        """Явная транзакция для verify+mark_paid; вложенные вызовы — no-op."""
        with _write_gate.sync_write_guard(self._path):
            with self._lock:
                if self._tx_depth:
                    self._tx_depth += 1
                    try:
                        yield self
                    finally:
                        self._tx_depth -= 1
                    return
                try:
                    self._conn.execute("BEGIN IMMEDIATE")
                except sqlite3.OperationalError as exc:
                    if _write_gate.is_locked_error(exc):
                        _write_gate.note_lock_exhausted(
                            "shop_store", "begin_immediate", 1, exc, log=logger)
                    raise
                self._tx_depth = 1
                try:
                    yield self
                except BaseException:
                    self._conn.rollback()
                    raise
                else:
                    self._conn.commit()
                finally:
                    self._tx_depth = 0

    @contextlib.contextmanager
    def _write(self):
        with self.atomic():
            yield self

    # --- OrderStore -----------------------------------------------------
    def create(self, order: Order) -> Order:
        with self._write():
            try:
                self._conn.execute(
                    f"INSERT INTO {SHOP_ORDERS_TABLE} ({_ORDER_COLUMNS}) "
                    "VALUES (" + ",".join("?" * 20) + ")",
                    self._order_values(order))
            except sqlite3.IntegrityError as exc:
                raise OrderExists(order.order_id) from exc
            self._insert_events(order)
            self._insert_idempotency(order)
            return order

    def get(self, order_id: str) -> Order | None:
        with self._lock:
            row = self._conn.execute(
                f"SELECT {_ORDER_COLUMNS} FROM {SHOP_ORDERS_TABLE} "
                "WHERE order_id=?", (str(order_id),)).fetchone()
            if row is None:
                return None
            return self._orders_from_rows_locked([row])[0]

    def transition(self, order_id: str, *, expected_version: int,
                   new_order: Order) -> Order:
        if new_order.order_id != order_id:
            raise InvalidOrderData("transition changed order_id")
        if new_order.version != expected_version + 1:
            raise InvalidOrderData("transition version must increment by one")
        with self._write():
            row = self._conn.execute(
                f"SELECT version, status FROM {SHOP_ORDERS_TABLE} "
                "WHERE order_id=?", (str(order_id),)).fetchone()
            if row is None:
                raise OrderNotFound(order_id)
            if int(row["version"]) != expected_version:
                raise OrderVersionConflict(order_id, expected_version,
                                           int(row["version"]))
            try:
                cursor = self._conn.execute(
                    f"UPDATE {SHOP_ORDERS_TABLE} SET {self._update_set()} "
                    "WHERE order_id=? AND version=?",
                    self._order_values(new_order)[1:] + (order_id,
                                                         expected_version))
            except sqlite3.IntegrityError as exc:
                if "payment_charge_id" in str(exc):
                    raise InvalidOrderData("duplicate_charge_id") from exc
                raise
            if cursor.rowcount != 1:
                current = self._conn.execute(
                    f"SELECT version FROM {SHOP_ORDERS_TABLE} "
                    "WHERE order_id=?", (str(order_id),)).fetchone()
                actual = int(current["version"]) if current is not None else 0
                raise OrderVersionConflict(order_id, expected_version, actual)
            self._insert_events(new_order)
            self._insert_idempotency(new_order)
            return new_order

    def list_by_user(self, buyer_user_id: int, *,
                     product_key: ProductKey | None = None,
                     statuses: Sequence[OrderStatus] | None = None) -> list[Order]:
        sql = (f"SELECT {_ORDER_COLUMNS} FROM {SHOP_ORDERS_TABLE} "
               "WHERE buyer_user_id=?")
        params: list[Any] = [int(buyer_user_id)]
        if product_key is not None:
            sql += " AND product_key=?"
            params.append(product_key.value)
        if statuses is not None:
            values = [s.value if isinstance(s, OrderStatus) else str(s)
                      for s in statuses]
            if not values:
                return []
            sql += " AND status IN (" + ",".join("?" * len(values)) + ")"
            params.extend(values)
        sql += " ORDER BY created_at, order_id"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return self._orders_from_rows_locked(rows)

    def list_all(self, *, limit: int | None = None) -> list[Order]:
        """Durable admin journal: newest first, optional limit."""
        sql = (f"SELECT {_ORDER_COLUMNS} FROM {SHOP_ORDERS_TABLE} "
               "ORDER BY created_at DESC, rowid DESC")
        params: tuple[Any, ...] = ()
        if limit is not None:
            sql += " LIMIT ?"
            params = (max(1, int(limit)),)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return self._orders_from_rows_locked(rows)

    def list_by_chat(self, chat_id: int, *,
                     statuses: Sequence[OrderStatus] | None = None
                     ) -> list[Order]:
        """Orders whose origin/effect chat is ``chat_id`` (panel live state).

        Read-only; no new table or migration.  Both the effect chat and the
        origin chat are matched so a panel opened in the chat where a purchase
        was started sees the same durable order.
        """
        # Parenthesised: the optional status filter applies to both the
        # effect-chat and origin-chat branches, not just the latter by SQL
        # AND/OR precedence.
        sql = (f"SELECT {_ORDER_COLUMNS} FROM {SHOP_ORDERS_TABLE} "
               "WHERE (chat_id=? OR origin_chat_id=?)")
        params: list[Any] = [int(chat_id), int(chat_id)]
        if statuses is not None:
            values = [s.value if isinstance(s, OrderStatus) else str(s)
                      for s in statuses]
            if not values:
                return []
            sql += " AND status IN (" + ",".join("?" * len(values)) + ")"
            params.extend(values)
        sql += " ORDER BY updated_at DESC, rowid DESC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return self._orders_from_rows_locked(rows)

    def active_slot_orders(self, *,
                           hydrate_meta: bool = True) -> list[Order]:
        """Заказы, чей оплаченный срок может занимать продуктовый слот.

        Чтение без DDL: слот магазина — это реальная durable-запись, а не
        RAM-флаг. ``PAID``/``AUTHORIZED_UNPAID`` резервируют слот до старта,
        ``EXECUTING``/``DELIVERED`` — на весь оплаченный срок. History/
        idempotency rows are hydrated in two batched queries (not N+1 per
        order); ``hydrate_meta=False`` is the targeted read-only projection
        for callers that only need the slot facts.
        """
        statuses = (OrderStatus.PAID, OrderStatus.AUTHORIZED_UNPAID,
                    OrderStatus.EXECUTING, OrderStatus.DELIVERED)
        sql = (
            f"SELECT {_ORDER_COLUMNS} FROM {SHOP_ORDERS_TABLE} "
            "WHERE status IN (?,?,?,?) "
            "ORDER BY updated_at DESC, rowid DESC")
        params = tuple(s.value for s in statuses)
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            if hydrate_meta:
                return self._orders_from_rows_locked(rows)
            return [self._order_from_row(row, (), {}) for row in rows]

    def orders_by_statuses(self, statuses: Sequence[OrderStatus], *,
                           limit: int | None = None,
                           after_order_id: str | None = None,
                           hydrate_meta: bool = True) -> list[Order]:
        """Targeted status query with keyset ordering by immutable order_id.

        Used by maintenance scans so an old/indefinite active or delivered
        order is never age-cut, while unrelated statuses are never read or
        hydrated. The additive ``(status, order_id)`` index serves both the
        status filter and the keyset ``order_id > ?`` cursor.
        """
        values = [s.value if isinstance(s, OrderStatus) else str(s)
                  for s in statuses]
        if not values:
            return []
        sql = (f"SELECT {_ORDER_COLUMNS} FROM {SHOP_ORDERS_TABLE} "
               "WHERE status IN (" + ",".join("?" * len(values)) + ")")
        params: list[Any] = list(values)
        if after_order_id:
            sql += " AND order_id > ?"
            params.append(str(after_order_id))
        sql += " ORDER BY order_id"
        if limit is not None:
            sql += " LIMIT ?"
            params.append(max(1, int(limit)))
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            if hydrate_meta:
                return self._orders_from_rows_locked(rows)
            return [self._order_from_row(row, (), {}) for row in rows]

    def executing_orders_page(self, *, limit: int = 20,
                              after_order_id: str | None = None,
                              hydrate_meta: bool = True) -> list[Order]:
        """Bounded keyset page of EXECUTING orders for vote reconciliation."""
        return self.orders_by_statuses(
            (OrderStatus.EXECUTING,), limit=limit,
            after_order_id=after_order_id, hydrate_meta=hydrate_meta)

    # --- durable maintenance cursors -----------------------------------
    def get_runtime_cursor(self, name: str) -> str:
        with self._lock:
            row = self._conn.execute(
                f"SELECT cursor FROM {SHOP_RUNTIME_CURSORS_TABLE} "
                "WHERE name=?", (str(name),)).fetchone()
        return str(row["cursor"] or "") if row is not None else ""

    def set_runtime_cursor(self, name: str, cursor: str) -> None:
        with self._write():
            self._conn.execute(
                f"INSERT INTO {SHOP_RUNTIME_CURSORS_TABLE} "
                "(name, cursor, updated_at) VALUES (?,?,?) "
                "ON CONFLICT(name) DO UPDATE SET cursor=excluded.cursor, "
                "updated_at=excluded.updated_at",
                (str(name), str(cursor or ""), _iso(datetime.now(timezone.utc))))

    def find_by_charge(self, charge_id: str) -> Order | None:
        with self._lock:
            row = self._conn.execute(
                f"SELECT {_ORDER_COLUMNS} FROM {SHOP_ORDERS_TABLE} "
                "WHERE payment_charge_id=?", (str(charge_id),)).fetchone()
            return None if row is None else self._orders_from_rows_locked(
                [row])[0]

    # --- PaymentLedger --------------------------------------------------
    def append(self, entry: LedgerEntry) -> tuple[LedgerEntry, bool]:
        if not isinstance(entry, LedgerEntry):
            raise LedgerConflict("ledger entry must be a LedgerEntry")
        if isinstance(entry.amount_xtr, bool) or not isinstance(
                entry.amount_xtr, int) or entry.amount_xtr < 0:
            raise LedgerConflict("invalid ledger amount")
        with self._write():
            existing = self._ledger_by_key(entry.idempotency_key)
            if existing is not None:
                if (existing.kind is not entry.kind
                        or existing.order_id != entry.order_id
                        or existing.charge_id != entry.charge_id
                        or existing.amount_xtr != entry.amount_xtr):
                    raise LedgerConflict(
                        f"idempotency key {entry.idempotency_key!r} reused")
                return existing, False
            if entry.kind is LedgerKind.REFUND_CONFIRMED and entry.charge_id:
                confirmed = self._conn.execute(
                    f"SELECT idempotency_key FROM {SHOP_LEDGER_TABLE} "
                    "WHERE kind=? AND charge_id=?",
                    (LedgerKind.REFUND_CONFIRMED.value, entry.charge_id)
                ).fetchone()
                if confirmed is not None:
                    raise DuplicateRefundError(entry.charge_id)
            if entry.kind is LedgerKind.PAYMENT_CREDIT and entry.charge_id:
                prior = self._conn.execute(
                    f"SELECT order_id FROM {SHOP_LEDGER_TABLE} "
                    "WHERE kind=? AND charge_id=?",
                    (LedgerKind.PAYMENT_CREDIT.value, entry.charge_id)
                ).fetchone()
                if prior is not None and prior["order_id"] != entry.order_id:
                    raise LedgerConflict("charge already credited to another order")
            requires_refund = 1 if entry.requires_refund else 0
            refund_state = "none"
            if entry.kind is LedgerKind.REFUND_CONFIRMED:
                refund_state = "confirmed"
                requires_refund = 0
            elif entry.kind is LedgerKind.REFUND_ATTENTION:
                # Audit-запись неизвестного исхода; повторять нужно исходный
                # charge-return entry, а не сам audit.
                refund_state = "attention"
                requires_refund = 0
            elif requires_refund:
                refund_state = "pending"
            self._conn.execute(
                f"INSERT INTO {SHOP_LEDGER_TABLE} (entry_id, kind, order_id, "
                "charge_id, amount_xtr, balance_effect_xtr, idempotency_key, "
                "created_at, requires_refund, refund_state, note, "
                "payer_user_id) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (entry.entry_id, entry.kind.value, entry.order_id,
                 entry.charge_id, entry.amount_xtr, entry.balance_effect_xtr,
                 entry.idempotency_key, _iso(entry.created_at),
                 requires_refund, refund_state, entry.note,
                 entry.payer_user_id))
            return entry, True

    def entries_for_order(self, order_id: str) -> list[LedgerEntry]:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_LEDGER_TABLE} WHERE order_id=? "
                "ORDER BY created_at, entry_id", (str(order_id),)).fetchall()
        return [self._ledger_from_row(row) for row in rows]

    def late_payment_refund_state(self, order_id: str) -> str | None:
        """Canonical refund state of an uncredited late/unsolicited charge.

        The order has no payment fact in that case, so its ``financial_state``
        stays ``awaiting_payment``; the truthful money fact lives on the
        ledger + refund outbox. This read-only projection lets the UI show
        «Возвращаю звёзды»/«Звёзды возвращены» from the same canonical source
        instead of a text override or a second money source.
        """
        rows = self.entries_for_order(str(order_id))
        late = [entry for entry in rows
                if entry.kind in (LedgerKind.LATE_PAYMENT_CREDIT,
                                  LedgerKind.UNSOLICITED_PAYMENT)
                and bool(entry.requires_refund)]
        if not late:
            return None
        states = {str(entry.refund_state or "pending") for entry in late}
        if states <= {"confirmed", "done"}:
            return "confirmed"
        if "attention" in states:
            return "attention"
        return "pending"

    def balance_xtr(self) -> int:
        with self._lock:
            row = self._conn.execute(
                f"SELECT COALESCE(SUM(balance_effect_xtr), 0) AS total "
                f"FROM {SHOP_LEDGER_TABLE}").fetchone()
        return int(row["total"] or 0)

    def outbox_entries(self) -> list[LedgerEntry]:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_LEDGER_TABLE} "
                "WHERE requires_refund=1 AND refund_state IN ('pending','attention') "
                "ORDER BY created_at, entry_id").fetchall()
        return [self._ledger_from_row(row) for row in rows]

    def mark_outbox(self, entry_id: str, state: str) -> bool:
        if state not in ("pending", "attention", "confirmed", "done"):
            raise LedgerConflict(f"invalid refund outbox state: {state}")
        with self._write():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_LEDGER_TABLE} SET refund_state=? "
                "WHERE entry_id=?", (state, str(entry_id)))
            return cursor.rowcount > 0

    def convert_pending_refund_to_attention(self, order_id: str,
                                            charge_id: str) -> int:
        """Make an already pending refund row non-processable (attention).

        ``refund_attention`` keeps the money fact for support/audit, but the
        automatic refund outbox must never call ``refundStarPayment`` for it.
        Pending rows are the only rows the outbox processes, so the row keeps
        ``refund_state='attention'`` with ``requires_refund=0`` — the same
        shape ``append`` writes for a fresh ``REFUND_ATTENTION`` entry.
        Returns the number of converted rows (idempotent on replay).
        """
        with self._write():
            cursor = self._conn.execute(
                f"UPDATE {SHOP_LEDGER_TABLE} "
                "SET requires_refund=0, refund_state='attention' "
                "WHERE order_id=? AND charge_id=? AND refund_state='pending'",
                (str(order_id), str(charge_id)))
            return cursor.rowcount

    def resolve_refund_attention(self, order_id: str,
                                 charge_id: str | None = None) -> int:
        """Close provisional attention rows after a proven delivery.

        Moderation marks an unknown external outcome as ``refund_attention``
        while the effect is unverified. Once read-back/reconciliation proves
        the effect applied (or a delivery hold is closed), no manual refund
        review is due: mark exactly those provisional ``attention`` rows for
        this order/charge as ``done`` (still ``requires_refund=0``). Pending
        or confirmed refund rows are never touched.
        """
        with self._write():
            if charge_id:
                cursor = self._conn.execute(
                    f"UPDATE {SHOP_LEDGER_TABLE} "
                    "SET refund_state='done', requires_refund=0 "
                    "WHERE order_id=? AND charge_id=? "
                    "AND refund_state='attention'",
                    (str(order_id), str(charge_id)))
            else:
                cursor = self._conn.execute(
                    f"UPDATE {SHOP_LEDGER_TABLE} "
                    "SET refund_state='done', requires_refund=0 "
                    "WHERE order_id=? AND refund_state='attention'",
                    (str(order_id),))
            return int(cursor.rowcount or 0)

    def confirmed_refund_for(self, charge_id: str) -> LedgerEntry | None:
        with self._lock:
            row = self._conn.execute(
                f"SELECT * FROM {SHOP_LEDGER_TABLE} WHERE kind=? AND charge_id=?",
                (LedgerKind.REFUND_CONFIRMED.value, str(charge_id))).fetchone()
        return None if row is None else self._ledger_from_row(row)

    def charge_entry(self, charge_id: str) -> LedgerEntry | None:
        """Первая учтённая запись charge (для определения полной суммы).

        Возврат разрешён только на полную сумму исходного charge; запись
        ``payment_credit`` приоритетнее audit-записей (``duplicate_charge``
        и т.п.), чтобы сумма не зависела от порядка появления строк.
        """
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_LEDGER_TABLE} WHERE charge_id=? "
                "AND kind IN ('payment_credit','late_payment_credit',"
                "'unsolicited_payment','duplicate_charge') "
                "ORDER BY CASE kind WHEN 'payment_credit' THEN 0 "
                "WHEN 'late_payment_credit' THEN 1 "
                "WHEN 'unsolicited_payment' THEN 2 ELSE 3 END, created_at",
                (str(charge_id),)).fetchall()
        return None if not rows else self._ledger_from_row(rows[0])

    def confirmed_refunds(self) -> list[LedgerEntry]:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_LEDGER_TABLE} WHERE kind=? "
                "ORDER BY created_at, entry_id",
                (LedgerKind.REFUND_CONFIRMED.value,)).fetchall()
        return [self._ledger_from_row(row) for row in rows]

    # --- refund transaction consumption --------------------------------
    def refund_tx_bindings(self) -> list["RefundTransactionBinding"]:
        with self._lock:
            rows = self._conn.execute(
                f"SELECT * FROM {SHOP_REFUND_TX_TABLE} "
                "ORDER BY bound_at, transaction_id").fetchall()
        return [self._refund_tx_from_row(row) for row in rows]

    def refund_tx_binding_for_entry(
            self, entry_id: str) -> "RefundTransactionBinding" | None:
        with self._lock:
            row = self._conn.execute(
                f"SELECT * FROM {SHOP_REFUND_TX_TABLE} WHERE entry_id=? "
                "ORDER BY bound_at, transaction_id LIMIT 1",
                (str(entry_id),)).fetchone()
        return None if row is None else self._refund_tx_from_row(row)

    def bind_refund_transaction(
            self, *, transaction_id: str, entry_id: str, charge_id: str,
            amount_xtr: int, payer_user_id: int | None = None,
            now: datetime | None = None) -> bool:
        """Atomically consume one Stars transaction for one refund row.

        ``INSERT OR IGNORE`` on the ``transaction_id`` primary key makes the
        claim global: two workers (or two different charges) can never bind the
        same transaction. Returns ``True`` only for the caller that won the
        race; a loser must not treat the row as confirmed.
        """
        transaction = str(transaction_id or "").strip()
        if not transaction or not str(entry_id or "") or not str(charge_id or ""):
            return False
        if isinstance(amount_xtr, bool) or not isinstance(amount_xtr, int) \
                or amount_xtr <= 0:
            return False
        with self._write():
            cursor = self._conn.execute(
                f"INSERT OR IGNORE INTO {SHOP_REFUND_TX_TABLE} "
                "(transaction_id, entry_id, charge_id, amount_xtr, "
                "payer_user_id, bound_at) VALUES (?,?,?,?,?,?)",
                (transaction, str(entry_id), str(charge_id), int(amount_xtr),
                 (int(payer_user_id) if payer_user_id is not None else None),
                 _iso(now or datetime.now(timezone.utc))))
            return cursor.rowcount == 1

    @staticmethod
    def _refund_tx_from_row(row: sqlite3.Row) -> "RefundTransactionBinding":
        payer = row["payer_user_id"]
        return RefundTransactionBinding(
            transaction_id=str(row["transaction_id"]),
            entry_id=str(row["entry_id"]),
            charge_id=str(row["charge_id"]),
            amount_xtr=int(row["amount_xtr"]),
            payer_user_id=(int(payer) if payer is not None else None),
            bound_at=_dt(row["bound_at"]),
        )

    # --- serialization helpers -----------------------------------------
    def _order_values(self, order: Order) -> tuple:
        return (
            order.order_id, order.product_key.value, int(order.buyer_user_id),
            order.chat_id, order.origin_chat_id, order.status.value,
            order.financial_state.value, int(order.draft_revision),
            int(order.version), quote_to_json(order.quote),
            payment_to_json(order.payment),
            order.payment.charge_id if order.payment else None,
            refund_to_json(order.refund), order.authorization_ref,
            order.execution_ref, order.failure_reason,
            order.invoice_link,
            _iso(order.reservation_until), _iso(order.created_at),
            _iso(order.updated_at),
        )

    @staticmethod
    def _update_set() -> str:
        columns = [c.strip() for c in _ORDER_COLUMNS.split(",")]
        return ", ".join(f"{name}=?" for name in columns if name != "order_id")

    def _orders_from_rows_locked(
            self, rows: Sequence[sqlite3.Row], *,
            events: Mapping[str, tuple[OrderEvent, ...]] | None = None,
            idempotency: Mapping[str, dict[str, IdempotencyRecord]] | None = None
    ) -> list[Order]:
        """Hydrate many order rows with two batched child queries.

        Caller holds ``self._lock``. Every order retains its full declared
        ``history``/``idempotency_log`` contract, but the query count stays
        O(1) per page instead of 2*N (and each order's complete history /
        idempotency rows are no longer fetched one order at a time).
        """
        if not rows:
            return []
        order_ids = [str(row["order_id"]) for row in rows]
        if events is None:
            events = self._event_rows_many(order_ids)
        if idempotency is None:
            idempotency = self._idempotency_rows_many(order_ids)
        return [
            self._order_from_row(
                row,
                events.get(str(row["order_id"]), ()),
                idempotency.get(str(row["order_id"]), {}))
            for row in rows
        ]

    def _event_rows_many(self, order_ids: Sequence[str]
                         ) -> dict[str, tuple[OrderEvent, ...]]:
        grouped: dict[str, list[OrderEvent]] = {}
        for start in range(0, len(order_ids), _HYDRATE_CHUNK):
            chunk = order_ids[start:start + _HYDRATE_CHUNK]
            placeholders = ",".join("?" * len(chunk))
            rows = self._conn.execute(
                f"SELECT order_id, from_status, to_status, at, reason, "
                f"idempotency_key FROM {SHOP_ORDER_EVENTS_TABLE} "
                f"WHERE order_id IN ({placeholders}) ORDER BY event_id",
                tuple(chunk)).fetchall()
            for row in rows:
                grouped.setdefault(str(row["order_id"]), []).append(OrderEvent(
                    from_status=OrderStatus(row["from_status"]),
                    to_status=OrderStatus(row["to_status"]),
                    at=_dt(row["at"]),
                    reason=row["reason"],
                    idempotency_key=row["idempotency_key"]))
        return {oid: tuple(items) for oid, items in grouped.items()}

    def _idempotency_rows_many(
            self, order_ids: Sequence[str]
    ) -> dict[str, dict[str, IdempotencyRecord]]:
        grouped: dict[str, dict[str, IdempotencyRecord]] = {}
        for start in range(0, len(order_ids), _HYDRATE_CHUNK):
            chunk = order_ids[start:start + _HYDRATE_CHUNK]
            placeholders = ",".join("?" * len(chunk))
            rows = self._conn.execute(
                f"SELECT order_id, idempotency_key, target_status, "
                f"result_version, applied_at FROM {SHOP_IDEMPOTENCY_TABLE} "
                f"WHERE order_id IN ({placeholders})", tuple(chunk)).fetchall()
            for row in rows:
                grouped.setdefault(str(row["order_id"]), {})[
                    str(row["idempotency_key"])] = IdempotencyRecord(
                        target_status=OrderStatus(row["target_status"]),
                        result_version=int(row["result_version"]),
                        applied_at=_dt(row["applied_at"]))
        return grouped

    def _order_from_row(self, row: sqlite3.Row,
                        events: tuple[OrderEvent, ...] | None = None,
                        idempotency: dict[str, IdempotencyRecord] | None = None
                        ) -> Order:
        order_id = str(row["order_id"])
        if events is None:
            events = self._event_rows(order_id)
        if idempotency is None:
            idempotency = self._idempotency_rows(order_id)
        return Order(
            order_id=order_id,
            product_key=ProductKey(row["product_key"]),
            buyer_user_id=int(row["buyer_user_id"]),
            chat_id=row["chat_id"],
            origin_chat_id=row["origin_chat_id"],
            status=OrderStatus(row["status"]),
            quote=quote_from_json(row["quote_json"]),
            draft_revision=int(row["draft_revision"]),
            created_at=_dt(row["created_at"]),
            updated_at=_dt(row["updated_at"]),
            version=int(row["version"]),
            financial_state=FinancialState(row["financial_state"]),
            reservation_until=_dt(row["reservation_until"]),
            payment=payment_from_json(row["payment_json"]),
            authorization_ref=row["authorization_ref"],
            execution_ref=row["execution_ref"],
            failure_reason=row["failure_reason"],
            invoice_link=row["invoice_link"],
            refund=refund_from_json(row["refund_json"]),
            idempotency_log=idempotency,
            history=events,
        )

    def _event_rows(self, order_id: str) -> tuple[OrderEvent, ...]:
        rows = self._conn.execute(
            f"SELECT from_status, to_status, at, reason, idempotency_key "
            f"FROM {SHOP_ORDER_EVENTS_TABLE} WHERE order_id=? "
            "ORDER BY event_id", (order_id,)).fetchall()
        return tuple(OrderEvent(
            from_status=OrderStatus(row["from_status"]),
            to_status=OrderStatus(row["to_status"]),
            at=_dt(row["at"]),
            reason=row["reason"],
            idempotency_key=row["idempotency_key"],
        ) for row in rows)

    def _idempotency_rows(self, order_id: str) -> dict[str, IdempotencyRecord]:
        rows = self._conn.execute(
            f"SELECT idempotency_key, target_status, result_version, applied_at "
            f"FROM {SHOP_IDEMPOTENCY_TABLE} WHERE order_id=?",
            (order_id,)).fetchall()
        return {str(row["idempotency_key"]): IdempotencyRecord(
            target_status=OrderStatus(row["target_status"]),
            result_version=int(row["result_version"]),
            applied_at=_dt(row["applied_at"]),
        ) for row in rows}

    def _insert_events(self, order: Order) -> None:
        # Read the persisted append-only event signatures once and insert
        # only genuinely new rows; the previous per-event INSERT OR IGNORE
        # rewrote the complete history on every transition (O(n^2) churn).
        existing_rows = self._conn.execute(
            f"SELECT from_status, to_status, at, reason, idempotency_key "
            f"FROM {SHOP_ORDER_EVENTS_TABLE} WHERE order_id=?",
            (order.order_id,)).fetchall()
        known = {
            (str(row["from_status"]), str(row["to_status"]),
             str(row["at"] or ""), row["reason"], row["idempotency_key"])
            for row in existing_rows
        }
        missing: list[tuple] = []
        for event in order.history:
            signature = (
                event.from_status.value, event.to_status.value,
                _iso(event.at) or "", event.reason, event.idempotency_key)
            if signature in known:
                continue
            known.add(signature)
            missing.append((
                order.order_id, event.from_status.value,
                event.to_status.value, _iso(event.at), event.reason,
                event.idempotency_key))
        if missing:
            if len(missing) == 1:
                # Common transition: one new append-only event; no need for an
                # explicit existing-row SELECT first (unique index dedupes).
                self._conn.execute(
                    f"INSERT OR IGNORE INTO {SHOP_ORDER_EVENTS_TABLE} "
                    "(order_id, from_status, to_status, at, reason, "
                    "idempotency_key) VALUES (?,?,?,?,?,?)",
                    missing[0])
            else:
                self._conn.executemany(
                    f"INSERT OR IGNORE INTO {SHOP_ORDER_EVENTS_TABLE} "
                    "(order_id, from_status, to_status, at, reason, "
                    "idempotency_key) VALUES (?,?,?,?,?,?)",
                    missing)

    def _insert_idempotency(self, order: Order) -> None:
        # One query for all existing records of this order instead of a
        # SELECT per key on every transition; only missing keys are inserted.
        if len(order.idempotency_log) == 1:
            key, record = next(iter(order.idempotency_log.items()))
            cursor = self._conn.execute(
                f"INSERT OR IGNORE INTO {SHOP_IDEMPOTENCY_TABLE} "
                "(order_id, idempotency_key, target_status, result_version, "
                "applied_at) VALUES (?,?,?,?,?)",
                (order.order_id, str(key), record.target_status.value,
                 int(record.result_version), _iso(record.applied_at)))
            if int(cursor.rowcount or 0) > 0:
                return
            row = self._conn.execute(
                f"SELECT target_status, result_version "
                f"FROM {SHOP_IDEMPOTENCY_TABLE} "
                "WHERE order_id=? AND idempotency_key=?",
                (order.order_id, str(key))).fetchone()
            if row is None:
                raise IdempotencyConflict(order.order_id, key)
            if (str(row["target_status"]) != record.target_status.value
                    or int(row["result_version"])
                    != int(record.result_version)):
                raise IdempotencyConflict(order.order_id, key)
            return
        existing_rows = self._conn.execute(
            f"SELECT idempotency_key, target_status, result_version "
            f"FROM {SHOP_IDEMPOTENCY_TABLE} WHERE order_id=?",
            (order.order_id,)).fetchall()
        existing = {
            str(row["idempotency_key"]): (
                str(row["target_status"]), int(row["result_version"]))
            for row in existing_rows
        }
        missing: list[tuple] = []
        for key, record in order.idempotency_log.items():
            prior = existing.get(str(key))
            if prior is not None:
                if (prior[0] != record.target_status.value
                        or int(prior[1]) != int(record.result_version)):
                    raise IdempotencyConflict(order.order_id, key)
                continue
            missing.append((
                order.order_id, str(key), record.target_status.value,
                int(record.result_version), _iso(record.applied_at)))
        if missing:
            self._conn.executemany(
                f"INSERT INTO {SHOP_IDEMPOTENCY_TABLE} "
                "(order_id, idempotency_key, target_status, result_version, "
                "applied_at) VALUES (?,?,?,?,?)",
                missing)

    def _ledger_by_key(self, key: str) -> LedgerEntry | None:
        row = self._conn.execute(
            f"SELECT * FROM {SHOP_LEDGER_TABLE} WHERE idempotency_key=?",
            (str(key),)).fetchone()
        return None if row is None else self._ledger_from_row(row)

    @staticmethod
    def _ledger_from_row(row: sqlite3.Row) -> LedgerEntry:
        keys = row.keys() if hasattr(row, "keys") else ()
        payer = row["payer_user_id"] if "payer_user_id" in keys else None
        refund_state = row["refund_state"] if "refund_state" in keys else None
        return LedgerEntry(
            entry_id=str(row["entry_id"]),
            kind=LedgerKind(row["kind"]),
            order_id=str(row["order_id"]),
            charge_id=row["charge_id"],
            amount_xtr=int(row["amount_xtr"]),
            balance_effect_xtr=int(row["balance_effect_xtr"]),
            idempotency_key=str(row["idempotency_key"]),
            created_at=_dt(row["created_at"]),
            requires_refund=bool(row["requires_refund"]),
            note=row["note"],
            payer_user_id=(int(payer) if payer is not None else None),
            refund_state=(str(refund_state)
                          if refund_state is not None else None),
        )

    # --- ClaimStore (v59, SHOP-CONFLICT-MODEL-01) -----------------------
    # These methods deliberately live on the SAME sqlite3 connection as the
    # order/ledger DAO.  A claim written on a second connection would not join
    # the `verify_successful_payment` + `mark_paid` transaction and would
    # silently break exactly-once (design risk #1).
    @staticmethod
    def _claim_table_missing(exc: BaseException) -> bool:
        return "no such table" in str(exc).lower()

    def claim_store_state(self) -> str:
        """``present`` | ``missing`` | ``incompatible`` | ``unknown``.

        ``missing`` is only returned when the schema query *succeeded* and the
        table is genuinely absent (a confirmed pre-migration database).
        ``unknown`` (an SQL error during the probe) is never treated as legacy:
        callers must fail closed instead of publishing an unprotected poll.
        """
        with self._lock:
            try:
                row = self._conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' "
                    "AND name=?",
                    (shop_claims.SHOP_SERVICE_CLAIMS_TABLE,)).fetchone()
                if row is None:
                    return "missing"
                columns = {
                    str(info[1]) for info in self._conn.execute(
                        f"PRAGMA table_info("
                        f"{shop_claims.SHOP_SERVICE_CLAIMS_TABLE})").fetchall()}
            except sqlite3.Error:
                return "unknown"
        required = {"resource_key", "holder_order_id", "mode", "state",
                    "protected", "value_json", "revision", "active_until"}
        return "present" if required <= columns else "incompatible"

    def claim_store_available(self) -> bool:
        """Whether the v59 claim table is present and minimally compatible.

        Raises on an unprovable schema (SQL error) instead of silently falling
        back to legacy; ``False`` means a *confirmed* pre-v59 database.
        """
        return self.claim_store_state() == "present"

    def live_claims(self, resource_keys: Sequence[str], *,
                    now: int | None = None) -> tuple[shop_claims.Claim, ...]:
        """Live (pending/held, not expired) claims for the given resources."""
        keys = tuple(dict.fromkeys(str(key) for key in resource_keys if key))
        if not keys:
            return ()
        moment = int(now if now is not None else time.time())
        sql = (
            f"SELECT * FROM {shop_claims.SHOP_SERVICE_CLAIMS_TABLE} "
            "WHERE state IN ('pending','held') "
            "AND (active_until = 0 OR active_until > ?) "
            "AND resource_key IN (" + ",".join("?" * len(keys)) + ") "
            "ORDER BY resource_key, holder_order_id")
        with self._lock:
            try:
                rows = self._conn.execute(sql, (moment, *keys)).fetchall()
            except sqlite3.OperationalError as exc:
                if self._claim_table_missing(exc):
                    # A pre-v59 database (or code-only rollback) has no claim
                    # rows: legacy order-slot semantics stay authoritative.
                    return ()
                raise shop_claims.ClaimStoreUnavailable(str(exc)) from exc
        return tuple(shop_claims.Claim.from_row(row) for row in rows)

    def acquisition_claims(self, *, limit: int = 50
                           ) -> tuple[shop_claims.Claim, ...]:
        """Live transient vote-acquisition guards (``collective_vote``).

        Used by terminal/vote recovery to release an orphaned guard after a
        crash between the terminal state and cleanup, or to retry a deferred
        moderation settlement. Bounded and ordered by creation.
        """
        sql = (f"SELECT * FROM {shop_claims.SHOP_SERVICE_CLAIMS_TABLE} "
               "WHERE state IN ('pending','held') "
               "AND value_json LIKE '%\"collective_vote\"%' "
               "ORDER BY created_at LIMIT ?")
        with self._lock:
            try:
                rows = self._conn.execute(sql, (int(limit),)).fetchall()
            except sqlite3.OperationalError as exc:
                if self._claim_table_missing(exc):
                    return ()
                raise shop_claims.ClaimStoreUnavailable(str(exc)) from exc
        return tuple(shop_claims.Claim.from_row(row) for row in rows)

    def claims_for_order(self, order_id: str) -> tuple[shop_claims.Claim, ...]:
        sql = (f"SELECT * FROM {shop_claims.SHOP_SERVICE_CLAIMS_TABLE} "
               "WHERE holder_order_id=? ORDER BY resource_key")
        with self._lock:
            try:
                rows = self._conn.execute(sql, (str(order_id),)).fetchall()
            except sqlite3.OperationalError as exc:
                if self._claim_table_missing(exc):
                    return ()
                raise shop_claims.ClaimStoreUnavailable(str(exc)) from exc
        return tuple(shop_claims.Claim.from_row(row) for row in rows)

    def insert_claim(self, claim: shop_claims.Claim) -> shop_claims.Claim:
        """Insert a claim on this connection; joins an open ``atomic()``."""
        if not isinstance(claim, shop_claims.Claim):
            raise shop_claims.ClaimConflict("", reason="invalid_claim_object")
        with self._write():
            try:
                self._conn.execute(
                    f"INSERT INTO {shop_claims.SHOP_SERVICE_CLAIMS_TABLE} "
                    "(resource_key, holder_order_id, holder_user_id, mode, "
                    "state, protected, holder_ref, value_json, bid_xtr, "
                    "bid_source, revision, active_until, release_reason, "
                    "created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    claim.to_row())
            except sqlite3.IntegrityError as exc:
                message = str(exc)
                if ("resource_key, shop_service_claims.holder_order_id"
                        in message):
                    raise shop_claims.ClaimAlreadyExists(
                        claim.resource_key, claim.holder_order_id) from exc
                if "resource_key" in message:
                    # The partial unique index rejected a second live
                    # exclusive holder: this is the physical race arbiter.
                    raise shop_claims.ExclusiveClaimHeld(
                        claim.resource_key, claim.holder_order_id) from exc
                raise shop_claims.ClaimConflict(
                    claim.resource_key, reason="claim_insert_conflict") from exc
            except sqlite3.OperationalError as exc:
                if self._claim_table_missing(exc):
                    raise shop_claims.ClaimStoreUnavailable(
                        "shop_service_claims schema is missing") from exc
                raise
        return claim

    def transition_claim(self, resource_key: str, holder_order_id: str, *,
                         expected_revision: int, expected_state: str | None,
                         new_state: str, release_reason: str = "",
                         active_until: int | None = None,
                         holder_ref: str | None = None,
                         bid_xtr: int | None = None,
                         bid_source: str | None = None,
                         protected: bool | None = None,
                         clear_release_reason: bool = False,
                         now: int | None = None) -> shop_claims.Claim:
        """CAS claim transition; exactly one row or a typed conflict.

        All replacements/invalidations in the auction lane must use this
        CAS rather than read-then-write so two concurrent payments cannot both
        observe the old holder.
        """
        moment = int(now if now is not None else time.time())
        changes = ["state=?", "revision=revision+1", "updated_at=?"]
        params: list[Any] = [str(new_state), moment]
        if release_reason:
            changes.append("release_reason=?")
            params.append(str(release_reason))
        elif clear_release_reason:
            changes.append("release_reason=''")
        if active_until is not None:
            changes.append("active_until=?")
            params.append(int(active_until))
        if holder_ref is not None:
            changes.append("holder_ref=?")
            params.append(str(holder_ref))
        if bid_xtr is not None:
            changes.append("bid_xtr=?")
            params.append(int(bid_xtr))
        if bid_source is not None:
            changes.append("bid_source=?")
            params.append(str(bid_source))
        if protected is not None:
            changes.append("protected=?")
            params.append(1 if protected else 0)
        where = ["resource_key=?", "holder_order_id=?", "revision=?"]
        params.extend([str(resource_key), str(holder_order_id),
                       int(expected_revision)])
        if expected_state is not None:
            where.append("state=?")
            params.append(str(expected_state))
        sql = (f"UPDATE {shop_claims.SHOP_SERVICE_CLAIMS_TABLE} SET "
               + ", ".join(changes) + " WHERE " + " AND ".join(where))
        with self._write():
            try:
                cursor = self._conn.execute(sql, params)
            except sqlite3.OperationalError as exc:
                if self._claim_table_missing(exc):
                    raise shop_claims.ClaimStoreUnavailable(
                        "shop_service_claims schema is missing") from exc
                raise
            if cursor.rowcount != 1:
                raise shop_claims.ClaimRevisionConflict(
                    str(resource_key), int(expected_revision))
            row = self._conn.execute(
                f"SELECT * FROM {shop_claims.SHOP_SERVICE_CLAIMS_TABLE} "
                "WHERE resource_key=? AND holder_order_id=?",
                (str(resource_key), str(holder_order_id))).fetchone()
        if row is None:      # pragma: no cover - impossible after rowcount==1
            raise shop_claims.ClaimRevisionConflict(
                str(resource_key), int(expected_revision))
        return shop_claims.Claim.from_row(row)

    def release_claim(self, resource_key: str, holder_order_id: str, *,
                      expected_revision: int, reason: str,
                      now: int | None = None) -> shop_claims.Claim:
        return self.transition_claim(
            resource_key, holder_order_id,
            expected_revision=expected_revision, expected_state="held",
            new_state="released", release_reason=reason, now=now)

    def promote_claim(self, resource_key: str, holder_order_id: str, *,
                      expected_revision: int, expected_state: str,
                      mode: Any, state: Any, protected: bool,
                      value: Any, bid_xtr: int, bid_source: str,
                      active_until: int, holder_ref: str | None = None,
                      now: int | None = None) -> shop_claims.Claim:
        """CAS-update an existing claim row into its authoritative effect row.

        A running collective vote owns one durable ``pending`` row. When the
        paid moderation effect is actually applied, that *same* row becomes
        the settled ``held`` ``moderation_contribution`` — it keeps its
        ``(resource_key, holder_order_id)`` provenance and financial source
        instead of being released and re-inserted (which the PK forbids and
        which would lose the contribution). The transition is one CAS, so a
        retry/restart either sees the already-held contribution (caller skips)
        or retries the same revision without duplicating anything.
        """
        moment = int(now if now is not None else time.time())
        mode_value = str(getattr(mode, "value", mode))
        state_value = str(getattr(state, "value", state))
        value_json = shop_claims.canonical_value(dict(value or {}))
        changes = (
            "mode=?, state=?, protected=?, value_json=?, bid_xtr=?, "
            "bid_source=?, active_until=?, revision=revision+1, "
            "release_reason='', updated_at=?")
        params: list[Any] = [
            mode_value, state_value, 1 if protected else 0, value_json,
            int(bid_xtr), str(bid_source or "stars"), int(active_until),
            moment,
        ]
        if holder_ref is not None:
            changes += ", holder_ref=?"
            params.append(str(holder_ref))
        params.extend([str(resource_key), str(holder_order_id),
                       int(expected_revision), str(expected_state)])
        sql = (f"UPDATE {shop_claims.SHOP_SERVICE_CLAIMS_TABLE} SET {changes} "
               "WHERE resource_key=? AND holder_order_id=? AND revision=? "
               "AND state=?")
        with self._write():
            try:
                cursor = self._conn.execute(sql, params)
            except sqlite3.OperationalError as exc:
                if self._claim_table_missing(exc):
                    raise shop_claims.ClaimStoreUnavailable(
                        "shop_service_claims schema is missing") from exc
                raise
            if cursor.rowcount != 1:
                raise shop_claims.ClaimRevisionConflict(
                    str(resource_key), int(expected_revision))
            row = self._conn.execute(
                f"SELECT * FROM {shop_claims.SHOP_SERVICE_CLAIMS_TABLE} "
                "WHERE resource_key=? AND holder_order_id=?",
                (str(resource_key), str(holder_order_id))).fetchone()
        if row is None:      # pragma: no cover - impossible after rowcount==1
            raise shop_claims.ClaimRevisionConflict(
                str(resource_key), int(expected_revision))
        return shop_claims.Claim.from_row(row)

    def release_expired_claims(self, resource_key: str, *,
                               now: int | None = None) -> int:
        """Release held/pending rows whose term already ended.

        The partial unique index ignores ``active_until``, so an expired row
        still physically blocks a new exclusive holder.  Expiry is the natural
        end of a claim and never produces a refund (owner §18 only refunds a
        *terminated* term), so this is a plain release with an audit reason.
        """
        moment = int(now if now is not None else time.time())
        sql = (f"SELECT * FROM {shop_claims.SHOP_SERVICE_CLAIMS_TABLE} "
               "WHERE resource_key=? AND state IN ('pending','held') "
               "AND active_until > 0 AND active_until <= ?")
        with self._lock:
            try:
                rows = self._conn.execute(sql, (str(resource_key),
                                                 moment)).fetchall()
            except sqlite3.OperationalError as exc:
                if self._claim_table_missing(exc):
                    return 0
                raise shop_claims.ClaimStoreUnavailable(str(exc)) from exc
            claims = [shop_claims.Claim.from_row(row) for row in rows]
        released = 0
        for claim in claims:
            try:
                self.transition_claim(
                    claim.resource_key, claim.holder_order_id,
                    expected_revision=claim.revision,
                    expected_state=claim.state.value,
                    new_state="released", release_reason="expired",
                    now=moment)
            except shop_claims.ClaimRevisionConflict:
                continue        # another writer advanced/closed it first
            released += 1
        return released

    # --- moderation pricing reservations (accumulation serialization) ---
    def moderation_reserved_until(self, resource_key: str, *,
                                  now: int | None = None,
                                  exclude_order_id: str | None = None
                                  ) -> int | None:
        """Live aggregate: ``MAX(until)`` of the resource's contributions.

        Every confirmed order owns its own contribution row; excluding one
        order (a resumed checkout) still sees every other order's live term.
        """
        moment = int(now if now is not None else time.time())
        sql = (
            "SELECT MAX(until) AS until FROM "
            f"{SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE} "
            "WHERE resource_key=? AND until > ?")
        params: list[object] = [str(resource_key), moment]
        if exclude_order_id:
            sql += " AND order_id<>?"
            params.append(str(exclude_order_id))
        with self._lock:
            row = self._conn.execute(sql, params).fetchone()
        value = row["until"] if row is not None else None
        return int(value) if value is not None else None

    def reserve_moderation_restriction(self, resource_key: str, until: int,
                                       *, order_id: str = "",
                                       now: int | None = None
                                       ) -> tuple[bool, int]:
        """Atomically add/update one order's contribution to the resource.

        ``False`` means another confirmed purchase already owns a live term
        that this order's stale quote does not extend: the caller must
        re-present the offer instead of charging a second free term from the
        same stale remaining value. A new longer purchase is accepted and adds
        an independent contribution; repeating the same ``order_id`` updates
        only that order's contribution (never shrinking an owned term).
        """
        moment = int(now if now is not None else time.time())
        key = str(resource_key)
        owner = str(order_id or "")
        end = int(until)
        table = SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE
        with self._write():
            self._conn.execute(
                f"DELETE FROM {table} WHERE resource_key=? AND until <= ?",
                (key, moment))
            own = self._conn.execute(
                f"SELECT until FROM {table} "
                "WHERE resource_key=? AND order_id=?", (key, owner)).fetchone()
            if own is not None:
                effective = max(int(own["until"]), end)
                if effective != int(own["until"]):
                    self._conn.execute(
                        f"UPDATE {table} SET until=?, updated_at=? "
                        "WHERE resource_key=? AND order_id=?",
                        (effective, str(moment), key, owner))
                self._sync_moderation_reservation_aggregate(key, moment)
                return True, effective
            row = self._conn.execute(
                f"SELECT MAX(until) AS until FROM {table} "
                "WHERE resource_key=? AND until > ?", (key, moment)).fetchone()
            live = int(row["until"]) if row is not None \
                and row["until"] is not None else None
            if live is not None and end <= live:
                # The aggregate already reflects the other owner's term; keep
                # the compatibility cache in sync before refusing.
                self._sync_moderation_reservation_aggregate(key, moment)
                return False, live
            self._conn.execute(
                f"INSERT INTO {table} "
                "(resource_key, order_id, until, updated_at) "
                "VALUES (?, ?, ?, ?)", (key, owner, end, str(moment)))
            self._sync_moderation_reservation_aggregate(key, moment)
        return True, end

    def release_moderation_reservation(self, order_id: str, *,
                                       resource_key: str | None = None,
                                       now: int | None = None) -> int:
        """Delete exactly one order's contribution rows.

        ``resource_key`` scopes the delete to the exact resource this call
        reserved: refused/incompatible checkouts can reuse an order id for a
        different target, and the other target's legitimate reservation must
        survive. A different order's contribution on the same resource is
        never touched; the aggregate falls back to the remaining live terms
        or the resource becomes free.
        """
        moment = int(now if now is not None else time.time())
        owner = str(order_id)
        table = SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE
        aggregate = SHOP_MODERATION_RESERVATION_TABLE
        with self._write():
            if resource_key is not None:
                key = str(resource_key)
                keys = [key]
                cur = self._conn.execute(
                    f"DELETE FROM {table} "
                    "WHERE order_id=? AND resource_key=?", (owner, key))
                self._conn.execute(
                    f"DELETE FROM {aggregate} "
                    "WHERE order_id=? AND resource_key=?", (owner, key))
            else:
                rows = self._conn.execute(
                    f"SELECT DISTINCT resource_key FROM {table} "
                    "WHERE order_id=?", (owner,)).fetchall()
                keys = [str(row["resource_key"]) for row in rows]
                cur = self._conn.execute(
                    f"DELETE FROM {table} WHERE order_id=?", (owner,))
                self._conn.execute(
                    f"DELETE FROM {aggregate} WHERE order_id=?", (owner,))
            for key in keys:
                self._sync_moderation_reservation_aggregate(key, moment)
        return int(cur.rowcount or 0)

    def _sync_moderation_reservation_aggregate(self, resource_key: str,
                                               moment: int) -> None:
        """Recompute the one-row compatibility cache from owned contributions.

        Must be called inside the store transaction. The cache row is not an
        ownership source: it is replaced with the current live maximum (and
        deleted when no live contribution remains).
        """
        key = str(resource_key)
        table = SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE
        aggregate = SHOP_MODERATION_RESERVATION_TABLE
        self._conn.execute(
            f"DELETE FROM {table} WHERE resource_key=? AND until <= ?",
            (key, int(moment)))
        row = self._conn.execute(
            f"SELECT order_id, until FROM {table} "
            "WHERE resource_key=? AND until > ? "
            "ORDER BY until DESC, order_id ASC LIMIT 1",
            (key, int(moment))).fetchone()
        self._conn.execute(
            f"DELETE FROM {aggregate} WHERE resource_key=?", (key,))
        if row is None:
            return
        self._conn.execute(
            f"INSERT INTO {aggregate} "
            "(resource_key, until, order_id, updated_at) "
            "VALUES (?, ?, ?, ?)",
            (key, int(row["until"]), str(row["order_id"]), str(int(moment))))

    # --- ReplacementStore (v59, SHOP-AUCTION-01) ------------------------
    # Deliberately on the SAME connection/transaction as the claim and order
    # DAO: the swap, the new payment credit and ``mark_paid`` commit together.
    @staticmethod
    def _replacement_table_missing(exc: BaseException) -> bool:
        return "no such table" in str(exc).lower()

    def insert_replacement(
            self, replacement: "shop_auction.Replacement"
    ) -> "shop_auction.Replacement":
        from services import shop_auction
        if not isinstance(replacement, shop_auction.Replacement):
            raise shop_claims.ClaimConflict(
                replacement.resource_key if hasattr(replacement, "resource_key")
                else "", reason="invalid_replacement_object")
        with self._write():
            try:
                self._conn.execute(
                    f"INSERT INTO {shop_claims.SHOP_REPLACEMENTS_TABLE} "
                    "(replacement_id, resource_key, kind, new_order_id, "
                    "new_user_id, new_bid_xtr, replaced_order_id, "
                    "replaced_user_id, replaced_bid_xtr, replaced_revision, "
                    "factor_millis, refund_required, refund_queued, state, "
                    "snapshot_json, reason, created_at, updated_at) "
                    "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    replacement.to_row())
            except sqlite3.IntegrityError as exc:
                message = str(exc)
                if ("new_order_id, shop_replacements.resource_key" in message
                        or "replaced_order_id, shop_replacements.resource_key"
                        in message or "shop_replacements.replacement_id"
                        in message or "UNIQUE constraint failed: shop_replacements"
                        in message):
                    raise shop_claims.ClaimConflict(
                        replacement.resource_key,
                        reason="replacement_already_exists") from exc
                raise shop_claims.ClaimConflict(
                    replacement.resource_key,
                    reason="replacement_insert_conflict") from exc
            except sqlite3.OperationalError as exc:
                if self._replacement_table_missing(exc):
                    raise shop_claims.ClaimStoreUnavailable(
                        "shop_replacements schema is missing") from exc
                raise
        return replacement

    def _replacement_rows(self, where: str, params: tuple) -> tuple:
        from services import shop_auction
        sql = (f"SELECT * FROM {shop_claims.SHOP_REPLACEMENTS_TABLE} "
               f"{where}")
        with self._lock:
            try:
                rows = self._conn.execute(sql, params).fetchall()
            except sqlite3.OperationalError as exc:
                if self._replacement_table_missing(exc):
                    return ()
                raise shop_claims.ClaimStoreUnavailable(str(exc)) from exc
        return tuple(shop_auction.Replacement.from_row(row) for row in rows)

    def replacement_for_new(self, new_order_id: str, *,
                            resource_key: str | None = None
                            ) -> "shop_auction.Replacement | None":
        if resource_key:
            rows = self._replacement_rows(
                "WHERE new_order_id=? AND resource_key=?",
                (str(new_order_id), str(resource_key)))
        else:
            rows = self._replacement_rows(
                "WHERE new_order_id=? ORDER BY resource_key",
                (str(new_order_id),))
        return rows[0] if rows else None

    def replacements_for_new(self, new_order_id: str) -> tuple:
        return self._replacement_rows(
            "WHERE new_order_id=? ORDER BY resource_key",
            (str(new_order_id),))

    def replacements_for_replaced(self, replaced_order_id: str) -> tuple:
        return self._replacement_rows(
            "WHERE replaced_order_id=? ORDER BY created_at",
            (str(replaced_order_id),))

    def replacements_by_state(self, state: str, *, limit: int = 50) -> tuple:
        bounded = max(1, int(limit))
        return self._replacement_rows(
            "WHERE state=? ORDER BY created_at LIMIT ?",
            (str(state), bounded))

    def list_replacements(self, *, limit: int = 50) -> tuple:
        """Newest replacements first (admin history / audit)."""
        bounded = max(1, int(limit))
        return self._replacement_rows(
            "ORDER BY created_at DESC, replacement_id DESC LIMIT ?",
            (bounded,))

    def transition_replacement(self, replacement_id: str, *,
                               expected_state: str, new_state: str,
                               refund_queued: bool | None = None,
                               reason: str | None = None,
                               now: int | None = None
                               ) -> "shop_auction.Replacement":
        from services import shop_auction
        moment = int(now if now is not None else time.time())
        changes = ["state=?", "updated_at=?"]
        params: list[Any] = [str(new_state), moment]
        if refund_queued is not None:
            changes.append("refund_queued=?")
            params.append(1 if refund_queued else 0)
        if reason is not None:
            changes.append("reason=?")
            params.append(str(reason)[:128])
        sql = (f"UPDATE {shop_claims.SHOP_REPLACEMENTS_TABLE} SET "
               + ", ".join(changes)
               + " WHERE replacement_id=? AND state=?")
        params.extend([str(replacement_id), str(expected_state)])
        with self._write():
            try:
                cursor = self._conn.execute(sql, params)
            except sqlite3.OperationalError as exc:
                if self._replacement_table_missing(exc):
                    raise shop_claims.ClaimStoreUnavailable(
                        "shop_replacements schema is missing") from exc
                raise
            if cursor.rowcount != 1:
                raise shop_claims.ClaimConflict(
                    "", reason="replacement_state_conflict")
            row = self._conn.execute(
                f"SELECT * FROM {shop_claims.SHOP_REPLACEMENTS_TABLE} "
                "WHERE replacement_id=?", (str(replacement_id),)).fetchone()
        if row is None:      # pragma: no cover - impossible after rowcount==1
            raise shop_claims.ClaimConflict(
                "", reason="replacement_state_conflict")
        return shop_auction.Replacement.from_row(row)


# ---------------------------------------------------------------------------
# Refund outbox reconciler
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RefundTransactionBinding:
    """One Stars refund transaction permanently bound to one outbox row."""

    transaction_id: str
    entry_id: str
    charge_id: str
    amount_xtr: int
    payer_user_id: int | None
    bound_at: datetime | None


#: Bounded network calls of the refund worker. A stalled Telegram call must
#: not freeze the whole worker forever; the outbox row stays pending.
REFUND_API_TIMEOUT_SECONDS = 20.0
REFUND_OUTBOX_BATCH = 50


class RefundAPI:
    """Сетевой refund-порт; вызывается ТОЛЬКО для FULL amount>0."""

    async def refund(self, charge_id: str, amount_xtr: int) -> str | None:
        raise NotImplementedError


class TelegramRefundAPI(RefundAPI):
    """``refundStarPayment`` для полного возврата подтверждённого charge.

    Порт намеренно требует ``amount_xtr``, равный полной сумме charge:
    частичный Stars-возврат не поддерживается ни Telegram-контрактом
    магазина, ни §4.3. Неизвестный charge/сумма — отказ без сетевого вызова.
    ``user_id`` берётся из сохранённого платёжного факта (или покупателя
    заказа для позднего charge), а не из аргументов потенциального update.
    """

    def __init__(self, bot, store):
        self._bot = bot
        self._store = store

    async def refund(self, charge_id: str, amount_xtr: int) -> str | None:
        charge = str(charge_id or "")
        if not charge or amount_xtr <= 0:
            return None
        user_id: int | None = None
        full_amount: int | None = None
        owner = self._store.find_by_charge(charge)
        if owner is not None and owner.payment is not None:
            user_id = owner.payment.payer_user_id
            full_amount = owner.payment.amount_xtr
        else:
            entry = self._store.charge_entry(charge)
            if entry is None:
                return None
            full_amount = entry.amount_xtr
            # The actual payer recorded with the financial fact is
            # authoritative: refunding order.buyer for a payer-mismatch or
            # orphan charge would send money to the wrong person.
            if entry.payer_user_id is not None:
                user_id = int(entry.payer_user_id)
            else:
                order = self._store.get(entry.order_id)
                if order is not None:
                    user_id = (order.payment.payer_user_id
                               if order.payment is not None
                               else order.buyer_user_id)
        if user_id is None or full_amount is None or amount_xtr != full_amount:
            return None
        ok = await self._bot.refund_star_payment(
            user_id=int(user_id), telegram_payment_charge_id=charge,
            request_timeout=int(REFUND_API_TIMEOUT_SECONDS))
        if not ok:
            return None
        # Стабильный id: повтор после потери ответа не создаёт второй эффект.
        return f"tg:{charge}"


@contextlib.contextmanager
def _maybe_atomic(store):
    if isinstance(store, SQLiteShopStore):
        with store.atomic():
            yield
    else:
        yield


def reconcile_refunds(store, order_service, refund_api: RefundAPI, *,
                      now: datetime | None = None) -> list[dict]:
    """Синхронная точка входа без сети: только чтение outbox.

    Сетевой worker вызывает ``reconcile_refunds_async``; этот helper полезен
    тестам/диагностике и не делает refund-вызовов.
    """
    del order_service, refund_api, now
    return [{"entry_id": e.entry_id, "order_id": e.order_id,
             "charge_id": e.charge_id, "amount_xtr": e.amount_xtr,
             "requires_refund": e.requires_refund}
            for e in store.outbox_entries()]


def _entry_payer(store, entry: LedgerEntry) -> int | None:
    if entry.payer_user_id is not None:
        return int(entry.payer_user_id)
    order = store.get(entry.order_id)
    if order is None:
        return None
    return (order.payment.payer_user_id if order.payment is not None
            else order.buyer_user_id)


@dataclass(frozen=True)
class _RefundTx:
    """A negative Stars transaction reduced to what refund matching needs."""

    transaction_id: str
    amount_xtr: int          # positive magnitude of the debit
    user_id: int | None
    date: datetime | None


#: Page shape of ``getStarTransactions``. The history is fetched once per
#: worker cycle (not once per attention row) and bounded.
REFUND_TX_PAGE_LIMIT = 100
REFUND_TX_MAX_PAGES = 5
#: A Stars transaction date can precede the local confirmation moment by a
#: little. Used only to *reserve* a transaction for an already-confirmed local
#: refund; confirming an unknown outbox row stays strict.
REFUND_TX_RESERVATION_SKEW = timedelta(minutes=5)


def _tx_date(transaction) -> datetime | None:
    raw = getattr(transaction, "date", None)
    if raw is None:
        return None
    if isinstance(raw, datetime):
        return (raw if raw.tzinfo is not None
                else raw.replace(tzinfo=timezone.utc))
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        try:
            return datetime.fromtimestamp(float(raw), tz=timezone.utc)
        except (OverflowError, OSError, ValueError):
            return None
    try:
        parsed = datetime.fromisoformat(str(raw))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else parsed.replace(
        tzinfo=timezone.utc)


def _tx_not_older_than(tx_date: datetime | None,
                       reference: datetime | None) -> bool:
    """Strict proof that a refund happened at/after the charge request."""
    return (tx_date is not None and reference is not None
            and tx_date >= reference)


async def _refund_transactions(star_port, *, limit: int = REFUND_TX_PAGE_LIMIT,
                               max_pages: int = REFUND_TX_MAX_PAGES
                               ) -> list[_RefundTx] | None:
    """Read negative StarTransactions once per cycle.

    Returns ``None`` when the history cannot be read: an unknown refund
    outcome must then stay ``attention`` instead of being retried blindly.
    """
    if star_port is None:
        return None
    found: list[_RefundTx] = []
    seen: set[str] = set()
    offset = 0
    try:
        for _ in range(max(1, int(max_pages))):
            page = await asyncio.wait_for(
                star_port.get_star_transactions(offset=offset, limit=limit),
                timeout=REFUND_API_TIMEOUT_SECONDS)
            transactions = list(getattr(page, "transactions", None) or [])
            for transaction in transactions:
                amount = int(getattr(transaction, "amount", 0) or 0)
                if amount >= 0:
                    continue
                transaction_id = str(
                    getattr(transaction, "id", "") or "").strip()
                if not transaction_id or transaction_id in seen:
                    # Without a unique id the transaction cannot be consumed
                    # exactly once, so it can never prove a refund.
                    continue
                seen.add(transaction_id)
                user_id, _payload = _transaction_user(transaction)
                found.append(_RefundTx(
                    transaction_id=transaction_id,
                    amount_xtr=-amount,
                    user_id=(int(user_id) if user_id is not None else None),
                    date=_tx_date(transaction)))
            if len(transactions) < limit:
                break
            offset += limit
    except Exception:      # noqa: BLE001 — reconciliation unavailable
        logger.warning("[shop] getStarTransactions unavailable; refund "
                       "outcomes stay attention", exc_info=True)
        return None
    return found


def _reserve_confirmed_refund_transactions(
        store, available: list[_RefundTx], *,
        bound_entry_ids: set[str]) -> set[tuple[int, int | None]]:
    """Reserve visible transactions for already-confirmed local refunds.

    A confirmed refund already took one Stars transaction. If that transaction
    is still visible and free, consume it so it can never "confirm" a different
    charge. Fingerprints whose confirmed refund cannot be matched to any
    visible transaction are returned as *blocked*: an ``attention`` row with
    the same amount/payer must not be auto-confirmed, because the transaction
    it would claim may be the unaccounted one.
    """
    blocked: set[tuple[int, int | None]] = set()
    for refund in store.confirmed_refunds():
        payer = refund.payer_user_id
        if payer is None:
            order = store.get(refund.order_id)
            payer = order.buyer_user_id if order is not None else None
        fingerprint = (int(refund.amount_xtr),
                       int(payer) if payer is not None else None)
        if refund.entry_id in bound_entry_ids:
            continue
        if not refund.charge_id:
            blocked.add(fingerprint)
            continue
        candidates = [
            tx for tx in available
            if tx.amount_xtr == fingerprint[0]
            and tx.user_id == fingerprint[1]
            and tx.date is not None
            and (refund.created_at is None
                 or tx.date >= refund.created_at - REFUND_TX_RESERVATION_SKEW)]
        if not candidates:
            blocked.add(fingerprint)
            continue
        if len(candidates) > 1:
            # More than one visible transaction could be this refund. Binding
            # one greedily could leave the true transaction free for another
            # charge, so keep the whole fingerprint for manual review.
            blocked.add(fingerprint)
            continue
        candidate = candidates[0]
        if store.bind_refund_transaction(
                transaction_id=candidate.transaction_id,
                entry_id=refund.entry_id, charge_id=refund.charge_id,
                amount_xtr=refund.amount_xtr, payer_user_id=payer):
            available.remove(candidate)
            bound_entry_ids.add(refund.entry_id)
        else:
            # Lost a race or the transaction is bound elsewhere. Re-evaluate
            # next cycle; never auto-confirm this fingerprint now.
            blocked.add(fingerprint)
    return blocked


def _ambiguous_attention_fingerprints(
        store, entries: Iterable[LedgerEntry],
        available: Iterable[_RefundTx]) -> set[tuple[int, int | None]]:
    """Fingerprints where more attention rows than transactions compete.

    If two same-amount charges are both awaiting an unknown refund but only
    one matching transaction exists, no row can be attributed safely. Keep
    them all ``attention`` instead of confirming one with the other's refund.
    """
    claims: dict[tuple[int, int | None], tuple[int, datetime | None]] = {}
    for entry in entries:
        if (entry.refund_state != "attention" or not entry.charge_id
                or entry.amount_xtr <= 0):
            continue
        fingerprint = (int(entry.amount_xtr), _entry_payer(store, entry))
        count, earliest = claims.get(fingerprint, (0, entry.created_at))
        if entry.created_at is not None and (
                earliest is None or entry.created_at < earliest):
            earliest = entry.created_at
        claims[fingerprint] = (count + 1, earliest)
    ambiguous: set[tuple[int, int | None]] = set()
    visible = list(available)
    for fingerprint, (count, earliest) in claims.items():
        if count <= 1:
            continue
        usable = sum(
            1 for tx in visible
            if tx.amount_xtr == fingerprint[0]
            and tx.user_id == fingerprint[1]
            and tx.date is not None
            and (earliest is None or tx.date >= earliest))
        if 0 < usable < count:
            ambiguous.add(fingerprint)
    return ambiguous


def _finalize_confirmed_refund(
        store, order_service, entry: LedgerEntry,
        refund_id: str, moment: datetime) -> None:
    """Move the original paid order to ``refunded`` for its own charge.

    A late/duplicate charge must not change the fate of another order, so the
    transition only happens when the outbox charge is the order's payment
    charge. Failures are non-fatal: the ledger refund is the primary fact.
    """
    final_order = None
    for attempt in range(2):
        order = store.get(entry.order_id)
        if (order is None or order.payment is None
                or order.payment.charge_id != entry.charge_id
                or order.status not in (OrderStatus.PAID,
                                        OrderStatus.EXECUTING,
                                        OrderStatus.FAILED,
                                        OrderStatus.DELIVERED)):
            # DELIVERED is included because a successful outbid/displacement
            # early-terminates an already-delivered paid service (§18). The
            # domain ``OrderService.mark_refunded`` already accepts DELIVERED;
            # the generic guard must not leave that order ``delivered`` /
            # ``refund_pending`` after the provider+ledger refund is confirmed.
            return
        # Keep the durable refund reason that the original pending row recorded
        # (e.g. ``superseded_by_bid``) instead of overwriting it with the
        # generic order-failure reason, so panel/web history stays truthful.
        existing_reason = ""
        if order.refund is not None:
            existing_reason = str(order.refund.reason_code or "")
        confirmed = RefundRecord(
            refund_id=str(refund_id), amount_xtr=entry.amount_xtr,
            reason_code=(existing_reason or "system_failure_contract_unmet"),
            status="confirmed", created_at=moment, confirmed_at=moment)
        try:
            order_service.mark_refunded(
                order.order_id, confirmed, expected_version=order.version,
                idempotency_key=f"refund:{refund_id}", now=moment)
        except Exception as exc:      # noqa: BLE001 — ledger is primary
            final_order = final_order or order
            # A concurrent CAS on the order is retried once with the fresh
            # version; any other failure leaves the ledger as the primary fact.
            if (attempt == 0 and exc.__class__.__name__
                    == "OrderVersionConflict"):
                continue
            break
        final_order = order
        break
    if final_order is None:      # pragma: no cover - defensive
        return
    # IMAGE-STARS-CREDITS (N4): a confirmed full XTR refund freezes only the
    # remaining available credits of this lot; in-flight reservations are not
    # revoked and delivered units are never clawed back.
    try:
        from services import image_credits
        conn = getattr(store, "_conn", None)
        if conn is not None:
            image_credits.revoke_order_credits_sync(
                conn, final_order.order_id, reason="refund_confirmed",
                now=moment)
    except Exception:      # noqa: BLE001 — refund fact is primary
        logger.warning("[shop] image credit revoke failed | order=%s",
                       final_order.order_id, exc_info=True)


async def reconcile_refunds_async(store, order_service, refund_api: RefundAPI,
                                  *, now: datetime | None = None,
                                  star_port=None,
                                  max_entries: int = REFUND_OUTBOX_BATCH
                                  ) -> list[dict]:
    """Durable refund-outbox worker: pending -> API -> confirmed/attention.

    Правила §4.3: refund API вызывается только для полного возврата
    (``amount_xtr > 0`` и подтверждённый charge), повтор идемпотентен,
    неизвестный исход оставляет ``attention``, терминальные заказы и
    бесплатные запуски не воскрешаются и не получают фиктивный refund.
    Размер пачки и сетевые вызовы ограничены, чтобы worker не завис.

    An ``attention`` row is confirmed only by a concrete Stars transaction
    that is provably this charge's refund:

    * the history is read once per cycle and only for unknown outcomes;
    * a transaction is consumed at most once, persistently, by id;
    * transactions already explained by another confirmed local refund are
      reserved first, so one refund cannot close two charges;
    * a transaction older than the charge/refund request never matches;
    * several candidate transactions, or an unaccounted confirmed refund with
      the same amount/payer, keep the row ``attention`` — never ``confirmed``;
    * if the history is unavailable the outcome stays unknown instead of being
      retried blindly.
    """
    results: list[dict] = []
    moment = now or datetime.now(timezone.utc)

    async def _store_op(name: str, /, *args, **kwargs):
        return await asyncio.to_thread(getattr(store, name), *args, **kwargs)

    entries = list(await _store_op("outbox_entries"))[:max(
        1, int(max_entries))]
    needs_reconcile = any(
        entry.refund_state == "attention" and entry.charge_id
        and entry.amount_xtr > 0 for entry in entries)
    transactions: list[_RefundTx] | None = (
        await _refund_transactions(star_port) if needs_reconcile else [])
    can_bind = hasattr(store, "bind_refund_transaction")
    bindings = (await _store_op("refund_tx_bindings")
                if hasattr(store, "refund_tx_bindings") else [])
    bound_entry_ids = {binding.entry_id for binding in bindings}
    bound_tx_ids = {binding.transaction_id for binding in bindings}
    available: list[_RefundTx] = (
        [tx for tx in (transactions or [])
         if tx.transaction_id not in bound_tx_ids]
        if transactions is not None else [])
    blocked: set[tuple[int, int | None]] = set()
    ambiguous: set[tuple[int, int | None]] = set()
    if transactions is not None:
        if can_bind:
            blocked = await asyncio.to_thread(
                _reserve_confirmed_refund_transactions,
                store, available, bound_entry_ids=bound_entry_ids)
        ambiguous = await asyncio.to_thread(
            _ambiguous_attention_fingerprints, store, entries, available)
    for entry in entries:
        if not entry.charge_id or entry.amount_xtr <= 0:
            await _store_op("mark_outbox", entry.entry_id, "done")
            results.append({"entry_id": entry.entry_id, "outcome": "skipped"})
            continue
        # Один confirmed refund на charge: повторная/лишняя outbox-запись
        # (например, несколько duplicate update) не вызывает API снова.
        if await _store_op("confirmed_refund_for", entry.charge_id) is not None:
            await _store_op("mark_outbox", entry.entry_id, "done")
            results.append({"entry_id": entry.entry_id,
                            "outcome": "already_refunded"})
            continue
        if entry.refund_state == "attention":
            if transactions is None or not can_bind:
                # No Stars history / no durable consumption primitive: the
                # outcome remains unknown, so it must not be retried blind.
                results.append({"entry_id": entry.entry_id,
                                "outcome": "attention",
                                "reason": "reconciliation_unavailable"})
                continue
            bound = next((binding for binding in bindings
                          if binding.entry_id == entry.entry_id), None)
            matched_id: str | None = bound.transaction_id if bound else None
            if matched_id is None:
                payer = await asyncio.to_thread(_entry_payer, store, entry)
                fingerprint = (int(entry.amount_xtr),
                               int(payer) if payer is not None else None)
                if fingerprint in blocked:
                    # A confirmed refund with this amount/payer has no visible
                    # transaction. Claiming one here could close the wrong
                    # charge, so leave it for manual review.
                    results.append({
                        "entry_id": entry.entry_id, "outcome": "attention",
                        "reason": "confirmed_refund_transaction_unaccounted"})
                    continue
                if fingerprint in ambiguous:
                    results.append({
                        "entry_id": entry.entry_id, "outcome": "attention",
                        "reason": "ambiguous_refund_transaction"})
                    continue
                candidates = [
                    tx for tx in available
                    if tx.amount_xtr == entry.amount_xtr
                    and tx.user_id == fingerprint[1]
                    and _tx_not_older_than(tx.date, entry.created_at)]
                if len(candidates) > 1:
                    results.append({
                        "entry_id": entry.entry_id, "outcome": "attention",
                        "reason": "ambiguous_refund_transaction"})
                    continue
                if len(candidates) == 1:
                    candidate = candidates[0]
                    if not await _store_op(
                            "bind_refund_transaction",
                            transaction_id=candidate.transaction_id,
                            entry_id=entry.entry_id,
                            charge_id=entry.charge_id,
                            amount_xtr=entry.amount_xtr,
                            payer_user_id=payer, now=moment):
                        # Another worker/charge consumed this transaction.
                        results.append({
                            "entry_id": entry.entry_id,
                            "outcome": "attention",
                            "reason": "refund_transaction_already_consumed"})
                        continue
                    available.remove(candidate)
                    matched_id = candidate.transaction_id
                # Zero candidates: reconciliation succeeded and no refund
                # transaction exists, so retrying the API is safe.
            if matched_id is not None:
                refund_id = f"tg-reconcile:{matched_id}"
                def _apply_bound_refund() -> None:
                    with _maybe_atomic(store):
                        record_refund_result(
                            order_id=entry.order_id, refund_id=refund_id,
                            charge_id=entry.charge_id,
                            amount_xtr=entry.amount_xtr, confirmed=True,
                            ledger=store, now=moment,
                            payer_user_id=_entry_payer(store, entry))
                        store.mark_outbox(entry.entry_id, "done")
                        _finalize_confirmed_refund(
                            store, order_service, entry, refund_id, moment)
                try:
                    await asyncio.to_thread(_apply_bound_refund)
                except DuplicateRefundError:
                    await _store_op("mark_outbox", entry.entry_id, "done")
                    results.append({"entry_id": entry.entry_id,
                                    "outcome": "already_refunded"})
                    continue
                except Exception:      # noqa: BLE001 — keep attention
                    await _store_op("mark_outbox", entry.entry_id, "attention")
                    logger.warning("[shop] refund reconcile ledger write "
                                   "failed | order=%s", entry.order_id,
                                   exc_info=True)
                    results.append({"entry_id": entry.entry_id,
                                    "outcome": "attention",
                                    "reason": "ledger_write_failed"})
                    continue
                results.append({"entry_id": entry.entry_id,
                                "outcome": "confirmed",
                                "refund_id": refund_id})
                continue
        # pending фиксируется до вызова; исход обновляется после.
        await _store_op("mark_outbox", entry.entry_id, "pending")
        refund_id: str | None = None
        try:
            refund_id = await asyncio.wait_for(
                refund_api.refund(entry.charge_id, entry.amount_xtr),
                timeout=REFUND_API_TIMEOUT_SECONDS)
        except Exception:      # noqa: BLE001 — unknown outcome => attention
            await _store_op("mark_outbox", entry.entry_id, "attention")
            await asyncio.to_thread(_record_unknown_refund, store, entry, moment)
            results.append({"entry_id": entry.entry_id,
                            "outcome": "attention"})
            continue
        if not refund_id:
            await _store_op("mark_outbox", entry.entry_id, "attention")
            await asyncio.to_thread(_record_unknown_refund, store, entry, moment)
            results.append({"entry_id": entry.entry_id,
                            "outcome": "attention"})
            continue

        def _apply_refund_result() -> None:
            with _maybe_atomic(store):
                record_refund_result(
                    order_id=entry.order_id, refund_id=str(refund_id),
                    charge_id=entry.charge_id, amount_xtr=entry.amount_xtr,
                    confirmed=True, ledger=store, now=moment,
                    payer_user_id=_entry_payer(store, entry))
                store.mark_outbox(entry.entry_id, "done")
                # Оригинальный оплаченный заказ переводим в refunded только
                # если возвращён именно его charge; лишний/поздний charge не
                # меняет судьбу исходного заказа.
                _finalize_confirmed_refund(
                    store, order_service, entry, str(refund_id), moment)
        try:
            await asyncio.to_thread(_apply_refund_result)
        except DuplicateRefundError:
            # Гонка с другим worker/повтором: эффект уже подтверждён.
            await _store_op("mark_outbox", entry.entry_id, "done")
            results.append({"entry_id": entry.entry_id,
                            "outcome": "already_refunded"})
            continue
        except Exception:      # noqa: BLE001 — ledger write failed => retry
            await _store_op("mark_outbox", entry.entry_id, "attention")
            logger.warning("[shop] refund ledger write failed | order=%s",
                           entry.order_id, exc_info=True)
            results.append({"entry_id": entry.entry_id,
                            "outcome": "attention"})
            continue
        results.append({"entry_id": entry.entry_id, "outcome": "confirmed",
                        "refund_id": refund_id})
    return results



def _record_unknown_refund(store, entry: LedgerEntry, moment: datetime) -> None:
    """Фиксирует неизвестный исход; повтор не должен падать на audit-записи."""
    try:
        record_refund_result(
            order_id=entry.order_id,
            refund_id=f"refund:{entry.entry_id}",
            charge_id=entry.charge_id, amount_xtr=entry.amount_xtr,
            confirmed=False, ledger=store, now=moment,
            payer_user_id=_entry_payer(store, entry))
    except Exception:      # noqa: BLE001 — outbox state уже attention
        logger.warning("[shop] refund attention ledger skipped | order=%s",
                       entry.order_id, exc_info=True)


@dataclass(frozen=True)
class StarReconciliationReport:
    """Результат read-only сверки с ``getStarTransactions``.

    Ничего не записывает: расхождение — сигнал для ``/paysupport``/админа,
    а не основание «дописать» оплату без charge_id. Это важно: у StarTransaction
    нет ``telegram_payment_charge_id``, поэтому автоматическое подтверждение
    могло бы создать фиктивный платёжный факт.
    """

    checked: int
    matched_credits: int
    unrecorded_credits: tuple[dict, ...]
    matched_refunds: int
    unmatched_refunds: tuple[dict, ...]
    missing_refunds: tuple[dict, ...]
    unverifiable: tuple[dict, ...]
    truncated: bool = False

    @property
    def ok(self) -> bool:
        return not (self.unrecorded_credits or self.unmatched_refunds
                    or self.missing_refunds or self.unverifiable)

    def summary_text(self) -> str:
        text = (f"Сверка Stars: транзакций {self.checked}, "
                f"подтверждено {self.matched_credits}, "
                f"возвратов {self.matched_refunds}.")
        if self.unrecorded_credits:
            text += f" Без локального факта оплаты: {len(self.unrecorded_credits)}."
        if self.unmatched_refunds:
            text += f" Неучтённых возвратов: {len(self.unmatched_refunds)}."
        if self.missing_refunds:
            text += f" Локальных возвратов без подтверждения: {len(self.missing_refunds)}."
        if self.unverifiable:
            text += f" Непроверяемых payload: {len(self.unverifiable)}."
        if self.truncated:
            text += " Проверена только часть истории (лимит страниц)."
        if self.ok:
            text += " Расхождений нет."
        return text


class StarTransactionsPort(Protocol):
    async def get_star_transactions(self, offset: int | None = None,
                                    limit: int | None = None): ...


def _transaction_user(transaction) -> tuple[int | None, str | None]:
    """Возвращает (user_id, invoice_payload) из source/receiver транзакции."""
    for attr in ("source", "receiver"):
        partner = getattr(transaction, attr, None)
        if partner is None:
            continue
        payload = getattr(partner, "invoice_payload", None)
        user = getattr(partner, "user", None)
        user_id = getattr(user, "id", None)
        if payload or user_id is not None:
            return (int(user_id) if user_id is not None else None, payload)
    return None, None


async def reconcile_star_transactions(store: SQLiteShopStore,
                                      port: StarTransactionsPort, *,
                                      secret: str | bytes,
                                      limit: int = 100,
                                      max_pages: int = 10
                                      ) -> StarReconciliationReport:
    """Сверяет локальные факты с историей ``getStarTransactions``.

    Платёж считается локально подтверждённым, если подписанный payload
    разбирается, заказ существует и его сохранённый payment совпадает по
    сумме. Возврат считается учтённым, если есть confirmed-refund на ту же
    сумму и пользователя. Всё остальное попадает в отчёт; мутаций нет.
    """
    checked = 0
    matched_credits = 0
    matched_refunds = 0
    unrecorded: list[dict] = []
    unmatched_refunds: list[dict] = []
    unverifiable: list[dict] = []
    local_refunds = Counter(
        (entry.amount_xtr,
         entry.payer_user_id if entry.payer_user_id is not None
         else getattr(store.get(entry.order_id), "buyer_user_id", None))
        for entry in store.confirmed_refunds()
    )
    offset = 0
    pages = 0
    truncated = False
    while pages < max_pages:
        page = await port.get_star_transactions(offset=offset, limit=limit)
        transactions = list(getattr(page, "transactions", None) or [])
        checked += len(transactions)
        for transaction in transactions:
            amount = int(getattr(transaction, "amount", 0) or 0)
            transaction_id = str(getattr(transaction, "id", ""))
            user_id, payload = _transaction_user(transaction)
            if amount > 0:
                if not payload:
                    continue
                try:
                    decoded = decode_invoice_payload(str(payload), secret=secret)
                except PaymentError:
                    unverifiable.append({"transaction_id": transaction_id,
                                         "amount_xtr": amount,
                                         "reason": "payload_unverifiable"})
                    continue
                order = store.get(decoded.order_id)
                if (order is not None and order.payment is not None
                        and order.payment.amount_xtr == amount):
                    matched_credits += 1
                else:
                    unrecorded.append({
                        "transaction_id": transaction_id,
                        "order_id": decoded.order_id,
                        "amount_xtr": amount,
                        "reason": ("payment_fact_missing" if order is not None
                                   else "unknown_order"),
                    })
            elif amount < 0:
                key = (-amount, user_id)
                if local_refunds[key] > 0:
                    local_refunds[key] -= 1
                    matched_refunds += 1
                else:
                    unmatched_refunds.append({
                        "transaction_id": transaction_id,
                        "amount_xtr": amount,
                        "user_id": user_id,
                        "reason": "refund_fact_missing",
                    })
        if len(transactions) < limit:
            break
        offset += limit
        pages += 1
    else:
        truncated = True
    missing: list[dict] = []
    if not truncated:
        for (amount, user_id), count in local_refunds.items():
            if count > 0:
                missing.append({"amount_xtr": amount, "user_id": user_id,
                                "count": count,
                                "reason": "local_refund_not_in_telegram"})
    return StarReconciliationReport(
        checked=checked, matched_credits=matched_credits,
        unrecorded_credits=tuple(unrecorded),
        matched_refunds=matched_refunds,
        unmatched_refunds=tuple(unmatched_refunds),
        missing_refunds=tuple(missing),
        unverifiable=tuple(unverifiable), truncated=truncated)


__all__ = [
    "SHOP_DDL",
    "SHOP_INDEX_DDL",
    "SHOP_MODERATION_RESERVATION_CONTRIBUTIONS_TABLE",
    "SHOP_MODERATION_RESERVATION_TABLE",
    "SHOP_RUNTIME_CURSORS_TABLE",
    "SHOP_SCHEMA_VERSION",
    "SQLiteShopStore",
    "RefundAPI",
    "RefundTransactionBinding",
    "StarReconciliationReport",
    "StarTransactionsPort",
    "TelegramRefundAPI",
    "ensure_schema",
    "quote_from_json",
    "quote_to_json",
    "reconcile_refunds",
    "reconcile_refunds_async",
    "reconcile_star_transactions",
]
