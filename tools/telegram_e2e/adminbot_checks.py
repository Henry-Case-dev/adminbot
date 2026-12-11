"""Read-only correlation helpers for Adminbot's own durable records.

These helpers answer "what did Adminbot record for this Telegram message?"
without writing anything.  They intentionally return compact records and omit
message bodies and provider file ids unless the caller asks for text.
"""
from __future__ import annotations

import os
import sqlite3
from datetime import date, datetime
from pathlib import Path
from typing import Any

from tools.telegram_e2e.errors import ChecksUnavailable
from tools.telegram_e2e.safety import TEST_CHAT_ID

__all__ = [
    "read_bot_outputs",
    "read_media_assets",
    "read_worker_budget",
    "worker_budget_sql",
]


def _default_db_path() -> Path:
    try:
        from config.settings import settings

        raw = getattr(settings, "DB_PATH", "local_database.db")
    except Exception:
        raw = "local_database.db"
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = Path.cwd() / path
    return path.resolve()


def _connect_read_only(db_path: str | os.PathLike[str] | None) -> sqlite3.Connection:
    path = Path(db_path).expanduser() if db_path else _default_db_path()
    path = path.resolve()
    if not path.is_file():
        raise ChecksUnavailable("SQLite database not found")
    try:
        conn = sqlite3.connect(
            f"file:{path.as_posix()}?mode=ro",
            uri=True,
            timeout=5.0,
        )
    except sqlite3.Error as exc:
        raise ChecksUnavailable(
            f"SQLite database is not readable: {type(exc).__name__}"
        ) from exc
    conn.row_factory = sqlite3.Row
    return conn


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def _limit(value: int, maximum: int = 500) -> int:
    try:
        numeric = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("limit must be an integer") from exc
    if numeric <= 0 or numeric > maximum:
        raise ValueError(f"limit must be between 1 and {maximum}")
    return numeric


def read_bot_outputs(
    *,
    db_path: str | os.PathLike[str] | None = None,
    chat_id: int = TEST_CHAT_ID,
    correlation_id: str | None = None,
    tg_message_id: int | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Read ``mca_bot_outputs`` rows for the test chat, newest first."""
    conn = _connect_read_only(db_path)
    try:
        if not _table_exists(conn, "mca_bot_outputs"):
            return []
        sql = (
            "SELECT output_id, chat_id, tg_message_id, revision_no, sent_at, "
            "output_kind, content_hash, correlation_id, source_feature, "
            "delivery_status "
            "FROM mca_bot_outputs WHERE chat_id = ?"
        )
        params: list[Any] = [int(chat_id)]
        if correlation_id is not None:
            sql += " AND correlation_id = ?"
            params.append(str(correlation_id))
        if tg_message_id is not None:
            sql += " AND tg_message_id = ?"
            params.append(int(tg_message_id))
        sql += " ORDER BY output_id DESC LIMIT ?"
        params.append(_limit(limit))
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def read_media_assets(
    *,
    db_path: str | os.PathLike[str] | None = None,
    chat_id: int = TEST_CHAT_ID,
    tg_message_id: int | None = None,
    content_hash: str | None = None,
    limit: int = 20,
) -> list[dict[str, Any]]:
    """Read ``mca_media_assets`` rows for the test chat, newest first."""
    conn = _connect_read_only(db_path)
    try:
        if not _table_exists(conn, "mca_media_assets"):
            return []
        sql = (
            "SELECT asset_id, message_key, chat_id, tg_message_id, asset_kind, "
            "file_unique_id, size_variant, content_hash, mime, byte_size, "
            "width, height, media_group_id, revision, created_at, updated_at "
            "FROM mca_media_assets WHERE chat_id = ?"
        )
        params: list[Any] = [int(chat_id)]
        if tg_message_id is not None:
            sql += " AND tg_message_id = ?"
            params.append(int(tg_message_id))
        if content_hash is not None:
            sql += " AND content_hash = ?"
            params.append(str(content_hash))
        sql += " ORDER BY created_at DESC, asset_id DESC LIMIT ?"
        params.append(_limit(limit))
        return [dict(row) for row in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def worker_budget_sql(
    *,
    day: str | date | None = None,
    scope: str | None = None,
    metric: str | None = None,
    limit: int = 100,
) -> tuple[str, list[Any]]:
    """Build the read-only ``worker_budget`` SELECT used by the helper."""
    conditions: list[str] = []
    params: list[Any] = []
    if day is not None:
        params.append(day)
        conditions.append(f"day = ${len(params)}::date")
    if scope is not None:
        params.append(scope)
        conditions.append(f"scope = ${len(params)}")
    if metric is not None:
        params.append(metric)
        conditions.append(f"metric = ${len(params)}")
    sql = "SELECT day, scope, metric, used, updated_at FROM worker_budget"
    if conditions:
        sql += " WHERE " + " AND ".join(conditions)
    params.append(_limit(limit, maximum=1000))
    sql += f" ORDER BY day DESC, scope, metric LIMIT ${len(params)}"
    return sql, params


async def read_worker_budget(
    *,
    day: str | date | None = None,
    scope: str | None = None,
    metric: str | None = None,
    limit: int = 100,
    dsn: str | None = None,
) -> list[dict[str, Any]]:
    """Read ``worker_budget`` from PostgreSQL (read-only, no writes)."""
    try:
        import asyncpg
    except ImportError as exc:
        raise ChecksUnavailable("asyncpg is not installed") from exc

    resolved_dsn = dsn if dsn is not None else os.getenv("POSTGRES_DSN")
    if not resolved_dsn:
        raise ChecksUnavailable("POSTGRES_DSN is not configured")
    sql, params = worker_budget_sql(
        day=day, scope=scope, metric=metric, limit=limit
    )
    try:
        conn = await asyncpg.connect(resolved_dsn, timeout=5)
    except Exception as exc:
        raise ChecksUnavailable(
            f"PostgreSQL is not reachable: {type(exc).__name__}"
        ) from exc
    try:
        rows = await conn.fetch(sql, *params)
    except Exception as exc:
        raise ChecksUnavailable(
            f"worker_budget read failed: {type(exc).__name__}"
        ) from exc
    finally:
        try:
            await conn.close()
        except Exception:
            pass

    result: list[dict[str, Any]] = []
    for row in rows:
        day_value = row["day"]
        updated_value = row["updated_at"]
        result.append({
            "day": day_value.isoformat() if isinstance(day_value, date) else day_value,
            "scope": row["scope"],
            "metric": row["metric"],
            "used": row["used"],
            "updated_at": (
                updated_value.isoformat()
                if isinstance(updated_value, datetime)
                else updated_value
            ),
        })
    return result
