"""IMAGE-STARS-CREDITS-20261107 — durable кредитный ledger генераций.

Модуль владеет ТОЛЬКО продуктовой проекцией «кредиты генераций»: он не
создаёт второй платёжный контур, не вызывает Telegram-провайдера и не
заменяет ``worker_budget`` (shared-потолок провайдера остаётся там).

Контракт:

* бесплатная персональная суточная квота ``(chat_id, user_id)``;
  ``0`` — безлимит; день — календарный день чата (``worker_budget``);
* платные кредиты — накопительные пакеты, привязанные к order/charge,
  не сгорают по полуночи, персональны для чата покупки;
* резерв атомарен и всегда предшествует дорогому вызову; списание
  (``commit``) происходит только после подтверждённой доставки;
* ``release`` возвращает ровно тот резерв, который был взят (включая
  случай перехода через полночь); двойной release/commit невозможен;
* отсутствие БД/ошибка — честный отказ, а не «кредит из памяти процесса».

DDL — аддитивная миграция v56 (после shop v53). Имена/статусы — внутренние.
"""
from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any

from services import hot_config

logger = logging.getLogger(__name__)

IMAGE_CREDITS_SCHEMA_VERSION = 56
IMAGE_CREDITS_MIGRATION_STEP_NAME = "image_credits_v56"

LOTS_TABLE = "image_credit_lots"
RESERVATIONS_TABLE = "image_credit_reservations"
FREE_USAGE_TABLE = "image_free_usage"

PACK_SIZE_KEY = "billing.image_paid_pack_size"
PACK_PRICE_KEY = "billing.image_pack_price_xtr"
FREE_DAILY_KEY = "limits.image_free_per_user_per_chat_daily"
STARS_ENABLED_KEY = "billing.image_stars_enabled"
RESUME_KEY = "billing.image_resume_pending_request"

DEFAULT_PACK_SIZE = 3
#: Историческое предлагавшееся значение; runtime больше НЕ подставляет цену.
#: SHOP-PRICE-FREE-SEMANTICS-01: отсутствие цены = бесплатно.
DEFAULT_PACK_PRICE_XTR = 25
DEFAULT_FREE_DAILY = 1

SOURCE_FREE = "free"
SOURCE_FREE_UNLIMITED = "free_unlimited"
SOURCE_PAID = "paid"

STATUS_RESERVED = "reserved"
STATUS_COMMITTED = "committed"
STATUS_RELEASED = "released"
STATUS_DENIED = "denied"

_MISSING = object()


IMAGE_CREDITS_DDL: tuple[str, ...] = (
    f"""
    CREATE TABLE IF NOT EXISTS {LOTS_TABLE} (
        lot_id      TEXT PRIMARY KEY,
        order_id    TEXT NOT NULL UNIQUE,
        charge_id   TEXT,
        chat_id     INTEGER NOT NULL,
        user_id     INTEGER NOT NULL,
        quantity    INTEGER NOT NULL CHECK (quantity > 0),
        consumed    INTEGER NOT NULL DEFAULT 0,
        reserved    INTEGER NOT NULL DEFAULT 0,
        revoked     INTEGER NOT NULL DEFAULT 0,
        frozen      INTEGER NOT NULL DEFAULT 0,
        source      TEXT NOT NULL,
        created_at  TEXT NOT NULL,
        updated_at  TEXT NOT NULL
    )
    """,
    f"""
    CREATE INDEX IF NOT EXISTS idx_{LOTS_TABLE}_owner
        ON {LOTS_TABLE} (chat_id, user_id, created_at)
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {RESERVATIONS_TABLE} (
        reservation_id TEXT PRIMARY KEY,
        idem_key       TEXT NOT NULL UNIQUE,
        chat_id        INTEGER NOT NULL,
        user_id        INTEGER NOT NULL,
        lot_id         TEXT,
        source         TEXT NOT NULL,
        day            TEXT NOT NULL,
        status         TEXT NOT NULL,
        error_code     TEXT NOT NULL DEFAULT '',
        created_at     TEXT NOT NULL,
        updated_at     TEXT NOT NULL
    )
    """,
    f"""
    CREATE INDEX IF NOT EXISTS idx_{RESERVATIONS_TABLE}_owner
        ON {RESERVATIONS_TABLE} (chat_id, user_id, status)
    """,
    f"""
    CREATE TABLE IF NOT EXISTS {FREE_USAGE_TABLE} (
        chat_id INTEGER NOT NULL,
        user_id INTEGER NOT NULL,
        day     TEXT NOT NULL,
        used    INTEGER NOT NULL DEFAULT 0,
        PRIMARY KEY (chat_id, user_id, day)
    )
    """,
)


# ---------------------------------------------------------------------------
# Конфигурация (единые hot-ключи контракта; invalid → безопасный дефолт)
# ---------------------------------------------------------------------------

def _parse_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        value = raw.strip()
        if value.lstrip("+-").isdigit():
            return int(value)
    return None


def _parse_bool(raw: Any) -> bool | None:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int) and raw in (0, 1):
        return bool(raw)
    if isinstance(raw, str):
        value = raw.strip().lower()
        if value in {"1", "true", "on", "yes", "да", "вкл"}:
            return True
        if value in {"0", "false", "off", "no", "нет", "выкл"}:
            return False
    return None


def _setting_int(key: str, default: int, *, minimum: int) -> int:
    try:
        raw = hot_config.get(key, _MISSING)
    except Exception:       # pragma: no cover — кэш не должен рвать генерацию
        return default
    if raw is _MISSING or raw is None or raw == "":
        return default
    parsed = _parse_int(raw)
    if parsed is None or parsed < minimum:
        logger.warning("[image-credits] invalid setting | key=%s", key)
        return default
    return parsed


def pack_size() -> int:
    """Размер пакета (целое > 0); заводское значение 3."""
    return _setting_int(PACK_SIZE_KEY, DEFAULT_PACK_SIZE, minimum=1)


def free_daily_limit() -> int:
    """Бесплатных генераций в сутки на (chat,user); 0 — безлимит."""
    return _setting_int(FREE_DAILY_KEY, DEFAULT_FREE_DAILY, minimum=0)


def pack_price_state() -> tuple[str, int | None]:
    """``("configured", price)`` / ``("missing", None)`` / ``("invalid", None)``.

    SHOP-PRICE-FREE-SEMANTICS-01: отсутствие ключа = бесплатно (price 0 at
    the catalog layer), а не скрытая заводская цена. Явный невалидный ввод
    не превращается в 0.
    """
    try:
        raw = hot_config.get(PACK_PRICE_KEY, _MISSING)
    except Exception:       # pragma: no cover
        return "missing", None
    if raw is _MISSING or raw is None or raw == "":
        return "missing", None
    parsed = _parse_int(raw)
    if parsed is None or parsed < 0:
        logger.warning("[image-credits] invalid pack price")
        return "invalid", None
    return "configured", parsed


def stars_enabled() -> bool:
    """Приём НОВЫХ пакетов. Выключение не блокирует расход купленного."""
    try:
        raw = hot_config.get(STARS_ENABLED_KEY, True)
    except Exception:       # pragma: no cover
        return True
    parsed = _parse_bool(raw)
    if parsed is None:
        logger.warning("[image-credits] invalid sales switch — closed")
        return False
    return parsed


async def scoped_settings(chat_id: int | None):
    """Chat-scoped image commercial settings through the shop resolver.

    Returns ``None`` when no resolver is wired (isolated unit tests); callers
    then keep the legacy global functions. Production bot wires the resolver
    before any image request.
    """
    from services.shop_config import get_shop_config_resolver

    resolver = get_shop_config_resolver()
    if resolver is None:
        return None
    return await resolver.image_settings(chat_id)


def resume_pending_request() -> bool:
    """Продолжать исходный запрос после начисления пакета (default ON)."""
    try:
        raw = hot_config.get(RESUME_KEY, True)
    except Exception:       # pragma: no cover
        return True
    parsed = _parse_bool(raw)
    if parsed is None:
        logger.warning("[image-credits] invalid resume switch — off")
        return False
    return parsed


# ---------------------------------------------------------------------------
# Ошибки
# ---------------------------------------------------------------------------

class ImageCreditError(RuntimeError):
    """Ledger недоступен/данные некорректны; денег и прав не выдаём."""


def _now_iso(now: datetime | None = None) -> str:
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.isoformat()


def _day_str(day: date | str) -> str:
    if isinstance(day, date):
        return day.isoformat()
    return str(day)


def _require_int(value: Any, name: str, *, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ImageCreditError(f"invalid {name}")
    return int(value)


def _require_chat(value: Any) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value == 0:
        raise ImageCreditError("invalid chat_id")
    return int(value)


def _row_to_dict(row) -> dict[str, Any]:
    return {key: row[key] for key in row.keys()}


# ---------------------------------------------------------------------------
# Запись/чтение ledger
# ---------------------------------------------------------------------------

async def grant_pack(db, *, order_id: str, chat_id: int, user_id: int,
                     quantity: int, charge_id: str | None = None,
                     source: str = "stars_payment",
                     now: datetime | None = None) -> dict[str, Any]:
    """Идемпотентно начислить пакет; ровно один lot на order_id."""
    db = _require_db(db)
    order = str(order_id or "").strip()
    if not order:
        raise ImageCreditError("order_id required")
    chat = _require_chat(chat_id)
    user = _require_int(user_id, "user_id", minimum=1)
    count = _require_int(quantity, "quantity", minimum=1)
    moment = _now_iso(now)

    async def op(conn):
        await conn.execute(
            f"INSERT INTO {LOTS_TABLE} (lot_id, order_id, charge_id, chat_id,"
            " user_id, quantity, source, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(order_id) DO NOTHING",
            (uuid.uuid4().hex, order, str(charge_id or "") or None, chat,
             user, count, str(source or "stars_payment")[:32], moment, moment))
        cur = await conn.execute(
            f"SELECT * FROM {LOTS_TABLE} WHERE order_id = ?", (order,))
        row = await cur.fetchone()
        if row is None:
            raise ImageCreditError("grant failed")
        return _row_to_dict(row)

    try:
        return await db.write_transaction(op, op_name="image_credit_grant")
    except ImageCreditError:
        raise
    except Exception as exc:        # noqa: BLE001 — surface as honest failure
        raise ImageCreditError("image credit ledger unavailable") from exc


async def lot_for_order(db, order_id: str) -> dict[str, Any] | None:
    db = _require_db(db)
    try:
        cur = await db.db.execute(
            f"SELECT * FROM {LOTS_TABLE} WHERE order_id = ?",
            (str(order_id or ""),))
        row = await cur.fetchone()
        await cur.close()
    except Exception:           # noqa: BLE001 — отсутствие = нет lot
        return None
    return _row_to_dict(row) if row is not None else None


async def reserve_credit(db, *, chat_id: int, user_id: int, idem_key: str,
                         day: date | str, free_limit: int,
                         paid_only: bool = False,
                         now: datetime | None = None) -> dict[str, Any]:
    """Атомарно зарезервировать free/paid право (ровно одна единица).

    Возвращает dict с ``action`` ∈ ``reserve|already|deny`` (плюс
    ``none`` при ``paid_only`` и отсутствии купленного лота), ``source``,
    ``reservation_id``, ``reason``. ``day`` — календарный день чата.

    ``paid_only`` — бюджетный режим выключен (legacy): бесплатная суточная
    квота им не управляется, поэтому пробуется ТОЛЬКО купленный лот.
    Отсутствие лота не пишет отказ в журнал (будет обычный legacy-ход), а
    возвращает ``action='none'``.
    """
    db = _require_db(db)
    chat = _require_chat(chat_id)
    user = _require_int(user_id, "user_id", minimum=1)
    key = str(idem_key or "").strip()
    if not key:
        raise ImageCreditError("idem_key required")
    day_value = _day_str(day)
    limit = _require_int(free_limit, "free_limit", minimum=0)
    moment = _now_iso(now)

    async def op(conn):
        cur = await conn.execute(
            f"SELECT * FROM {RESERVATIONS_TABLE} WHERE idem_key = ?",
            (key,))
        existing = await cur.fetchone()
        if existing is not None:
            record = _row_to_dict(existing)
            status = record["status"]
            if status in (STATUS_RESERVED, STATUS_COMMITTED):
                return {"action": "already", "source": record["source"],
                        "reservation_id": record["reservation_id"],
                        "status": status, "reason": "already"}
            return {"action": "deny", "source": record["source"],
                    "reservation_id": record["reservation_id"],
                    "status": status,
                    "reason": record["error_code"] or "quota_exhausted"}

        if not paid_only:
            free_ok = False
            free_source = SOURCE_FREE
            if limit == 0:
                await conn.execute(
                    f"INSERT INTO {FREE_USAGE_TABLE} (chat_id, user_id, day,"
                    " used) VALUES (?, ?, ?, 1) "
                    "ON CONFLICT(chat_id, user_id, day) DO UPDATE "
                    "SET used = used + 1",
                    (chat, user, day_value))
                free_ok = True
                free_source = SOURCE_FREE_UNLIMITED
            else:
                await conn.execute(
                    f"INSERT INTO {FREE_USAGE_TABLE} (chat_id, user_id, day,"
                    " used) VALUES (?, ?, ?, 0) "
                    "ON CONFLICT(chat_id, user_id, day) DO NOTHING",
                    (chat, user, day_value))
                free = await conn.execute(
                    f"UPDATE {FREE_USAGE_TABLE} SET used = used + 1 "
                    "WHERE chat_id = ? AND user_id = ? AND day = ? "
                    "AND used < ?",
                    (chat, user, day_value, limit))
                free_ok = bool(free.rowcount)

            if free_ok:
                reservation_id = uuid.uuid4().hex
                await conn.execute(
                    f"INSERT INTO {RESERVATIONS_TABLE} (reservation_id,"
                    " idem_key, chat_id, user_id, lot_id, source, day,"
                    " status, created_at, updated_at) "
                    "VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?)",
                    (reservation_id, key, chat, user, free_source, day_value,
                     STATUS_RESERVED, moment, moment))
                return {"action": "reserve", "source": free_source,
                        "reservation_id": reservation_id,
                        "status": STATUS_RESERVED, "reason": "ok"}

        # Бесплатной квоты нет (или legacy paid-only) → paid lots (FIFO).
        cur = await conn.execute(
            f"SELECT lot_id FROM {LOTS_TABLE} "
            "WHERE chat_id = ? AND user_id = ? "
            "AND (quantity - consumed - reserved - revoked - frozen) > 0 "
            "ORDER BY created_at, lot_id",
            (chat, user))
        candidates = await cur.fetchall()
        lot_id = None
        for candidate in candidates:
            claimed = await conn.execute(
                f"UPDATE {LOTS_TABLE} SET reserved = reserved + 1, "
                "updated_at = ? WHERE lot_id = ? "
                "AND (quantity - consumed - reserved - revoked - frozen) > 0",
                (moment, candidate["lot_id"]))
            if claimed.rowcount:
                lot_id = candidate["lot_id"]
                break
        if lot_id is None:
            if paid_only:
                # Legacy-режим: бесплатной суточной квоты здесь нет, а лота
                # не осталось — это обычный legacy-ход, не отказ покупки.
                # Журнал отказа не пишем (idem-ключ остаётся свободным).
                return {"action": "none", "source": SOURCE_PAID,
                        "reservation_id": "", "status": "",
                        "reason": "no_paid_credit"}
            reservation_id = uuid.uuid4().hex
            await conn.execute(
                f"INSERT INTO {RESERVATIONS_TABLE} (reservation_id, idem_key,"
                " chat_id, user_id, lot_id, source, day, status, error_code,"
                " created_at, updated_at) "
                "VALUES (?, ?, ?, ?, NULL, ?, ?, ?, ?, ?, ?)",
                (reservation_id, key, chat, user, SOURCE_PAID, day_value,
                 STATUS_DENIED, "quota_exhausted", moment, moment))
            return {"action": "deny", "source": SOURCE_PAID,
                    "reservation_id": reservation_id,
                    "status": STATUS_DENIED, "reason": "quota_exhausted"}

        reservation_id = uuid.uuid4().hex
        await conn.execute(
            f"INSERT INTO {RESERVATIONS_TABLE} (reservation_id, idem_key,"
            " chat_id, user_id, lot_id, source, day, status, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (reservation_id, key, chat, user, lot_id, SOURCE_PAID, day_value,
             STATUS_RESERVED, moment, moment))
        return {"action": "reserve", "source": SOURCE_PAID,
                "reservation_id": reservation_id,
                "status": STATUS_RESERVED, "reason": "ok"}

    try:
        return await db.write_transaction(op, op_name="image_credit_reserve")
    except ImageCreditError:
        raise
    except Exception as exc:        # noqa: BLE001
        raise ImageCreditError("image credit reserve unavailable") from exc


async def commit_credit(db, reservation_id: str, *,
                        now: datetime | None = None) -> bool:
    """Закрыть резерв успехом: ровно один debit после подтверждённой доставки."""
    db = _require_db(db)
    rid = str(reservation_id or "")
    if not rid:
        return False
    moment = _now_iso(now)

    async def op(conn):
        cur = await conn.execute(
            f"SELECT * FROM {RESERVATIONS_TABLE} WHERE reservation_id = ?",
            (rid,))
        row = await cur.fetchone()
        if row is None:
            return False
        record = _row_to_dict(row)
        if record["status"] == STATUS_COMMITTED:
            return True
        if record["status"] != STATUS_RESERVED:
            return False
        claimed = await conn.execute(
            f"UPDATE {RESERVATIONS_TABLE} SET status = ?, updated_at = ? "
            "WHERE reservation_id = ? AND status = ?",
            (STATUS_COMMITTED, moment, rid, STATUS_RESERVED))
        if not claimed.rowcount:
            return False
        lot_id = record.get("lot_id")
        if lot_id:
            await conn.execute(
                f"UPDATE {LOTS_TABLE} SET reserved = MAX(reserved - 1, 0), "
                "consumed = consumed + 1, updated_at = ? WHERE lot_id = ?",
                (moment, lot_id))
        return True

    try:
        return bool(await db.write_transaction(
            op, op_name="image_credit_commit"))
    except Exception:       # noqa: BLE001 — вызывающий решает, что делать
        logger.warning("[image-credits] commit failed | reservation=%s", rid)
        return False


async def release_credit(db, reservation_id: str, *,
                         error_code: str = "",
                         now: datetime | None = None) -> bool:
    """Освободить резерв при неудаче/недоставке; идемпотентно."""
    db = _require_db(db)
    rid = str(reservation_id or "")
    if not rid:
        return False
    moment = _now_iso(now)

    async def op(conn):
        cur = await conn.execute(
            f"SELECT * FROM {RESERVATIONS_TABLE} WHERE reservation_id = ?",
            (rid,))
        row = await cur.fetchone()
        if row is None:
            return False
        record = _row_to_dict(row)
        if record["status"] != STATUS_RESERVED:
            return False
        claimed = await conn.execute(
            f"UPDATE {RESERVATIONS_TABLE} SET status = ?, error_code = ?, "
            "updated_at = ? WHERE reservation_id = ? AND status = ?",
            (STATUS_RELEASED, str(error_code or "")[:64], moment, rid,
             STATUS_RESERVED))
        if not claimed.rowcount:
            return False
        lot_id = record.get("lot_id")
        if lot_id:
            await conn.execute(
                f"UPDATE {LOTS_TABLE} SET reserved = MAX(reserved - 1, 0), "
                "updated_at = ? WHERE lot_id = ?", (moment, lot_id))
        elif record.get("source") in (SOURCE_FREE, SOURCE_FREE_UNLIMITED):
            await conn.execute(
                f"UPDATE {FREE_USAGE_TABLE} SET used = MAX(used - 1, 0) "
                "WHERE chat_id = ? AND user_id = ? AND day = ?",
                (record["chat_id"], record["user_id"], record["day"]))
        return True

    try:
        return bool(await db.write_transaction(
            op, op_name="image_credit_release"))
    except Exception:       # noqa: BLE001
        logger.warning("[image-credits] release failed | reservation=%s", rid)
        return False


async def balance(db, *, chat_id: int, user_id: int,
                  day: date | str, free_limit: int | None = None
                  ) -> dict[str, Any]:
    """Текущий баланс пользователя в чате (read-only, честный при ошибке)."""
    db = _require_db(db)
    chat = _require_chat(chat_id)
    user = _require_int(user_id, "user_id", minimum=1)
    day_value = _day_str(day)
    limit = (free_daily_limit() if free_limit is None
             else _require_int(free_limit, "free_limit", minimum=0))
    try:
        cur = await db.db.execute(
            "SELECT COALESCE(SUM(quantity - consumed - reserved - revoked "
            f"- frozen), 0) AS available FROM {LOTS_TABLE} "
            "WHERE chat_id = ? AND user_id = ?", (chat, user))
        row = await cur.fetchone()
        paid_available = int(row["available"] if row is not None else 0)
        await cur.close()
        cur = await db.db.execute(
            f"SELECT used FROM {FREE_USAGE_TABLE} "
            "WHERE chat_id = ? AND user_id = ? AND day = ?",
            (chat, user, day_value))
        row = await cur.fetchone()
        free_used = int(row["used"] if row is not None else 0)
        await cur.close()
    except Exception as exc:        # noqa: BLE001
        raise ImageCreditError("image credit balance unavailable") from exc
    if limit == 0:
        free_remaining: int | None = None
    else:
        free_remaining = max(limit - free_used, 0)
    return {
        "free_limit": limit,
        "free_used": free_used,
        "free_remaining": free_remaining,
        "paid_available": max(paid_available, 0),
        "pack_size": pack_size(),
        "available": True,
    }


async def revoke_order_credits(db, order_id: str, *,
                               reason: str = "refund",
                               now: datetime | None = None) -> int:
    """Заморозить оставшиеся доступные кредиты lot'а (полный возврат).

    Уже зарезервированные единицы не отзываются: они могут завершиться
    доставкой; замороженными становятся только фактически доступные.
    Возвращает число замороженных кредитов. Повтор — 0 (идемпотентно).
    """
    db = _require_db(db)
    order = str(order_id or "")
    if not order:
        return 0
    moment = _now_iso(now)

    async def op(conn):
        cur = await conn.execute(
            f"SELECT * FROM {LOTS_TABLE} WHERE order_id = ?", (order,))
        row = await cur.fetchone()
        if row is None:
            return 0
        target = (int(row["quantity"]) - int(row["consumed"])
                  - int(row["revoked"]))
        if target <= int(row["frozen"]):
            return 0
        freeze_now = target - int(row["frozen"])
        await conn.execute(
            f"UPDATE {LOTS_TABLE} SET frozen = ?, updated_at = ? "
            "WHERE order_id = ?", (target, moment, order))
        return freeze_now

    try:
        return int(await db.write_transaction(
            op, op_name="image_credit_revoke"))
    except Exception:       # noqa: BLE001
        logger.warning("[image-credits] revoke failed | order=%s | reason=%s",
                       order, str(reason or "")[:32])
        return 0


def revoke_order_credits_sync(conn, order_id: str, *,
                              reason: str = "refund",
                              now: datetime | None = None) -> int:
    """Sync-вариант для refund-worker (SQLiteShopStore connection).

    Тот же ledger, без второго учёта: замораживает только фактически
    доступные кредиты lot'а, не трогая in-flight резервы. Идемпотентно.
    """
    order = str(order_id or "")
    if not order:
        return 0
    moment = _now_iso(now)
    try:
        row = conn.execute(
            f"SELECT * FROM {LOTS_TABLE} WHERE order_id = ?", (order,)
        ).fetchone()
        if row is None:
            return 0
        target = (int(row["quantity"]) - int(row["consumed"])
                  - int(row["revoked"]))
        if target <= int(row["frozen"]):
            return 0
        freeze_now = target - int(row["frozen"])
        conn.execute(
            f"UPDATE {LOTS_TABLE} SET frozen = ?, updated_at = ? "
            "WHERE order_id = ?", (target, moment, order))
        conn.commit()
        logger.info("[image-credits] refund revoked available credits | "
                    "order=%s | count=%s | reason=%s", order, freeze_now,
                    str(reason or "")[:32])
        return freeze_now
    except Exception:       # noqa: BLE001 — ledger отсутствует/ошибка
        logger.warning("[image-credits] sync revoke failed | order=%s",
                       order)
        return 0


async def reconcile_stale_reservations(db, *,
                                       older_than_seconds: int = 3600,
                                       now: datetime | None = None) -> int:
    """Освободить зависшие ``reserved`` старше порога.

    Не создаёт второй debit: если доставка не подтверждена, возвращается
    ровно взятый резерв (free usage или paid unit). Вызывается штатной
    сверкой/административно; второго планировщика не вводит.
    """
    db = _require_db(db)
    threshold = int(max(1, older_than_seconds))
    moment = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    cutoff = (moment - timedelta(seconds=threshold)).isoformat()
    try:
        cur = await db.db.execute(
            f"SELECT reservation_id FROM {RESERVATIONS_TABLE} "
            "WHERE status = ? AND created_at < ?",
            (STATUS_RESERVED, cutoff))
        rows = await cur.fetchall()
        await cur.close()
    except Exception:       # noqa: BLE001
        return 0
    released = 0
    for row in rows:
        if await release_credit(db, row["reservation_id"],
                                error_code="reconciliation_timeout",
                                now=moment):
            released += 1
    if released:
        logger.info("[image-credits] stale reservations released | count=%s",
                    released)
    return released


def _require_db(db):
    if db is None or not callable(getattr(db, "write_transaction", None)):
        raise ImageCreditError("image credit ledger is not available")
    return db


__all__ = [
    "DEFAULT_FREE_DAILY",
    "DEFAULT_PACK_PRICE_XTR",
    "DEFAULT_PACK_SIZE",
    "FREE_DAILY_KEY",
    "IMAGE_CREDITS_DDL",
    "IMAGE_CREDITS_MIGRATION_STEP_NAME",
    "IMAGE_CREDITS_SCHEMA_VERSION",
    "ImageCreditError",
    "PACK_PRICE_KEY",
    "PACK_SIZE_KEY",
    "RESUME_KEY",
    "STARS_ENABLED_KEY",
    "balance",
    "commit_credit",
    "free_daily_limit",
    "grant_pack",
    "lot_for_order",
    "pack_price_state",
    "pack_size",
    "release_credit",
    "reserve_credit",
    "resume_pending_request",
    "revoke_order_credits",
    "revoke_order_credits_sync",
    "reconcile_stale_reservations",
    "stars_enabled",
]
