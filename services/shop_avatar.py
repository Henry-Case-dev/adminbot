"""EPIC-LIVING-PERSONALITY §8.2-8.3 — durable avatar session storage.

The avatar product is deliberately different from a personality session:
Bot API changes the bot profile photo **globally** (``setMyProfilePhoto`` /
``removeMyProfilePhoto``), not per chat.  This module owns only the durable
facts and the Telegram profile-photo adapter:

* one global avatar slot: a session records the source image, the baseline
  profile photo captured before payment, the applied photo identity, the
  active window and the restoration state;
* source and baseline images live in the existing managed image-artifact
  directory (``IMAGE_ARTIFACT_DIR``) and the existing ``mca_media_assets``
  registry — no second binary store;
* the source image is represented as the existing Action Runtime
  ``MediaRef`` so the same typed source works for a sent photo, a reply photo
  or an allowed image from chat context;
* migration is additive (``shop_avatar_sessions`` + ``shop_avatar_events``)
  and does not touch the shop/grants tables.

No second executor or scheduler is introduced here.  The execution slice
registers one handler through ``services.shop_execution.register_effect`` and
the existing shop maintenance cycle drives expiry restoration.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterable, Mapping, Protocol, Sequence

from services import action_runtime as action_refs
from services import image_generation
from services import sqlite_write_gate as _write_gate

logger = logging.getLogger(__name__)

#: Migration step version.  The release assembler renumbers this step so it
#: runs after the personality/directive candidates (v54/v55).  The DDL itself
#: Assembled release 2.58.297: standalone v56 was renumbered to v57.
AVATAR_SCHEMA_VERSION = 57

SHOP_AVATAR_SESSIONS_TABLE = "shop_avatar_sessions"
SHOP_AVATAR_EVENTS_TABLE = "shop_avatar_events"

SHOP_AVATAR_SESSIONS_DDL = f"""
CREATE TABLE IF NOT EXISTS {SHOP_AVATAR_SESSIONS_TABLE} (
    order_id TEXT PRIMARY KEY,
    slot_key TEXT NOT NULL DEFAULT 'global',
    buyer_user_id INTEGER NOT NULL,
    chat_id INTEGER,
    status TEXT NOT NULL,
    purchase_mode TEXT NOT NULL DEFAULT 'user',
    source_asset_id TEXT NOT NULL,
    source_sha256 TEXT,
    source_mime TEXT,
    source_origin TEXT NOT NULL DEFAULT 'sent',
    source_ref_json TEXT,
    source_message_id INTEGER,
    baseline_asset_id TEXT NOT NULL,
    baseline_file_unique_id TEXT,
    applied_file_unique_id TEXT,
    applied_at REAL,
    preview_expires_at REAL,
    expires_at REAL,
    duration_seconds INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL DEFAULT 1,
    last_error TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
)
"""

SHOP_AVATAR_EVENTS_DDL = f"""
CREATE TABLE IF NOT EXISTS {SHOP_AVATAR_EVENTS_TABLE} (
    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id TEXT NOT NULL,
    event TEXT NOT NULL,
    detail TEXT,
    created_at REAL NOT NULL
)
"""

SHOP_AVATAR_INDEX_DDL = (
    f"CREATE INDEX IF NOT EXISTS idx_shop_avatar_sessions_status_expires "
    f"ON {SHOP_AVATAR_SESSIONS_TABLE} (status, expires_at)",
    f"CREATE INDEX IF NOT EXISTS idx_shop_avatar_events_order "
    f"ON {SHOP_AVATAR_EVENTS_TABLE} (order_id, event_id)",
    # One global avatar slot.  Open/uncertain states are unique per slot; a
    # cancelled/failed/restored session releases the slot.  restore_attention
    # and restore_conflict deliberately do not keep the slot occupied: the
    # maintenance recovery has already stopped applying, and admin resolution
    # (F4) owns the remaining uncertainty.
    f"CREATE UNIQUE INDEX IF NOT EXISTS idx_shop_avatar_single_open "
    f"ON {SHOP_AVATAR_SESSIONS_TABLE} (slot_key) "
    "WHERE status IN ('previewed','checkout','authorized','applying',"
    "'applied','restoring')",
)

SHOP_AVATAR_DDL = (
    (SHOP_AVATAR_SESSIONS_DDL, SHOP_AVATAR_EVENTS_DDL)
    + SHOP_AVATAR_INDEX_DDL
)


class AvatarSessionStatus:
    PREVIEWED = "previewed"
    CHECKOUT = "checkout"
    AUTHORIZED = "authorized"
    APPLYING = "applying"
    APPLIED = "applied"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RESTORING = "restoring"
    RESTORED = "restored"
    RESTORE_ATTENTION = "restore_attention"
    RESTORE_CONFLICT = "restore_conflict"
    SUPERSEDED = "superseded"


TERMINAL_STATUSES = frozenset({
    AvatarSessionStatus.CANCELLED,
    AvatarSessionStatus.FAILED,
    AvatarSessionStatus.RESTORED,
    AvatarSessionStatus.RESTORE_CONFLICT,
    AvatarSessionStatus.SUPERSEDED,
})

ACTIVE_STATUSES = frozenset({
    AvatarSessionStatus.APPLYING,
    AvatarSessionStatus.APPLIED,
    AvatarSessionStatus.RESTORING,
})


class AvatarError(Exception):
    pass


class AvatarSessionExists(AvatarError):
    pass


class AvatarSessionMissing(AvatarError):
    pass


class AvatarSessionConflict(AvatarError):
    pass


class AvatarImageInvalid(AvatarError):
    def __init__(self, reason: str = "invalid_image"):
        super().__init__(reason)
        self.reason = str(reason or "invalid_image")[:128]


class AvatarProfileError(AvatarError):
    def __init__(self, reason: str = "profile_error"):
        super().__init__(reason)
        self.reason = str(reason or "profile_error")[:128]


@dataclass(frozen=True)
class AvatarSession:
    order_id: str
    buyer_user_id: int
    chat_id: int | None
    status: str
    slot_key: str = "global"
    purchase_mode: str = "user"
    source_asset_id: str = ""
    source_sha256: str = ""
    source_mime: str = ""
    source_origin: str = "sent"
    source_ref_json: str = ""
    source_message_id: int | None = None
    baseline_asset_id: str = ""
    baseline_file_unique_id: str = ""
    applied_file_unique_id: str = ""
    applied_at: float | None = None
    preview_expires_at: float | None = None
    expires_at: float | None = None
    duration_seconds: int = 0
    revision: int = 1
    last_error: str = ""
    created_at: float = 0.0
    updated_at: float = 0.0

    @property
    def source_ref(self) -> action_refs.TypedRef | None:
        if not self.source_ref_json:
            return None
        try:
            import json

            return action_refs.ref_from_dict(json.loads(self.source_ref_json))
        except (TypeError, ValueError):
            return None

    @property
    def is_terminal(self) -> bool:
        return self.status in TERMINAL_STATUSES


def _as_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _as_int(value: Any) -> int | None:
    if value is None or value == "":
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _row_to_session(row: Mapping[str, Any]) -> AvatarSession:
    return AvatarSession(
        order_id=str(row["order_id"]),
        buyer_user_id=int(row["buyer_user_id"]),
        chat_id=_as_int(row.get("chat_id")),
        status=str(row["status"]),
        slot_key=str(row.get("slot_key") or "global"),
        purchase_mode=str(row.get("purchase_mode") or "user"),
        source_asset_id=str(row.get("source_asset_id") or ""),
        source_sha256=str(row.get("source_sha256") or ""),
        source_mime=str(row.get("source_mime") or ""),
        source_origin=str(row.get("source_origin") or "sent"),
        source_ref_json=str(row.get("source_ref_json") or ""),
        source_message_id=_as_int(row.get("source_message_id")),
        baseline_asset_id=str(row.get("baseline_asset_id") or ""),
        baseline_file_unique_id=str(
            row.get("baseline_file_unique_id") or ""),
        applied_file_unique_id=str(row.get("applied_file_unique_id") or ""),
        applied_at=_as_float(row.get("applied_at")),
        preview_expires_at=_as_float(row.get("preview_expires_at")),
        expires_at=_as_float(row.get("expires_at")),
        duration_seconds=int(row.get("duration_seconds") or 0),
        revision=int(row.get("revision") or 1),
        last_error=str(row.get("last_error") or ""),
        created_at=float(row.get("created_at") or 0.0),
        updated_at=float(row.get("updated_at") or 0.0),
    )


class AvatarStore(Protocol):
    async def create(self, session: AvatarSession) -> AvatarSession: ...
    async def get(self, order_id: str) -> AvatarSession | None: ...
    async def update(self, order_id: str, *, expected_revision: int,
                     changes: Mapping[str, Any]) -> AvatarSession: ...
    async def list_active(self, *, now: float) -> list[AvatarSession]: ...
    async def list_expired(self, *, now: float) -> list[AvatarSession]: ...
    async def list_stale_previews(self, *, before: float) -> list[AvatarSession]: ...
    async def list_attention(self) -> list[AvatarSession]: ...
    async def list_in_progress(self) -> list[AvatarSession]: ...
    async def append_event(self, order_id: str, event: str,
                           detail: str = "") -> None: ...
    async def list_events(self, order_id: str) -> list[dict]: ...
    def close(self) -> None: ...


class InMemoryAvatarStore:
    """Reference store for tests; durable production uses SQLiteAvatarStore."""

    def __init__(self) -> None:
        self._sessions: dict[str, AvatarSession] = {}
        self._events: dict[str, list[dict]] = {}
        self._lock = threading.Lock()
        self._event_seq = 0

    async def create(self, session: AvatarSession) -> AvatarSession:
        with self._lock:
            if session.order_id in self._sessions:
                raise AvatarSessionExists(session.order_id)
            self._sessions[session.order_id] = session
            return session

    async def get(self, order_id: str) -> AvatarSession | None:
        with self._lock:
            return self._sessions.get(str(order_id))

    async def update(self, order_id: str, *, expected_revision: int,
                     changes: Mapping[str, Any]) -> AvatarSession:
        with self._lock:
            current = self._sessions.get(str(order_id))
            if current is None:
                raise AvatarSessionMissing(order_id)
            if current.revision != int(expected_revision):
                raise AvatarSessionConflict(order_id)
            data = current.__dict__.copy()
            data.update(dict(changes))
            data["revision"] = current.revision + 1
            data["updated_at"] = float(dict(changes).get(
                "updated_at", time.time()))
            updated = AvatarSession(**data)
            self._sessions[updated.order_id] = updated
            return updated

    async def list_active(self, *, now: float) -> list[AvatarSession]:
        with self._lock:
            return [
                s for s in self._sessions.values()
                if s.status == AvatarSessionStatus.APPLIED
                and (s.expires_at is None or float(s.expires_at) > float(now))
            ]

    async def list_expired(self, *, now: float) -> list[AvatarSession]:
        with self._lock:
            return [
                s for s in self._sessions.values()
                if s.status == AvatarSessionStatus.APPLIED
                and s.expires_at is not None
                and float(s.expires_at) <= float(now)
            ]

    async def list_stale_previews(self, *, before: float) -> list[AvatarSession]:
        with self._lock:
            return [
                s for s in self._sessions.values()
                if s.status in (AvatarSessionStatus.PREVIEWED,
                                AvatarSessionStatus.CHECKOUT)
                and float(s.created_at or 0) <= float(before)
            ]

    async def list_attention(self) -> list[AvatarSession]:
        with self._lock:
            return [
                s for s in self._sessions.values()
                if s.status == AvatarSessionStatus.RESTORE_ATTENTION
            ]

    async def list_in_progress(self) -> list[AvatarSession]:
        with self._lock:
            return [
                s for s in self._sessions.values()
                if s.status in (AvatarSessionStatus.APPLYING,
                                AvatarSessionStatus.RESTORING)
            ]

    async def append_event(self, order_id: str, event: str,
                           detail: str = "") -> None:
        with self._lock:
            self._event_seq += 1
            self._events.setdefault(str(order_id), []).append({
                "event_id": self._event_seq,
                "order_id": str(order_id),
                "event": str(event),
                "detail": str(detail or ""),
                "created_at": time.time(),
            })

    async def list_events(self, order_id: str) -> list[dict]:
        with self._lock:
            return list(self._events.get(str(order_id), ()))

    def close(self) -> None:
        return None


class SQLiteAvatarStore:
    """Durable SQLite store on the same file as the shop/grants schema."""

    def __init__(self, path: str | os.PathLike[str]) -> None:
        self._path = str(path)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self._path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        try:
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
        except sqlite3.DatabaseError:
            pass

    def ensure_schema(self) -> None:
        """Idempotent additive DDL (canonical path is migration v56)."""

        def _attempt() -> None:
            with self._lock:
                self._conn.execute(SHOP_AVATAR_SESSIONS_DDL)
                columns = {
                    str(row[1]) for row in
                    self._conn.execute(
                        f"PRAGMA table_info({SHOP_AVATAR_SESSIONS_TABLE})")
                }
                if "slot_key" not in columns:
                    self._conn.execute(
                        f"ALTER TABLE {SHOP_AVATAR_SESSIONS_TABLE} "
                        "ADD COLUMN slot_key TEXT NOT NULL DEFAULT 'global'")
                self._conn.execute(SHOP_AVATAR_EVENTS_DDL)
                self._conn.execute(
                    "DROP INDEX IF EXISTS idx_shop_avatar_single_open")
                for statement in SHOP_AVATAR_INDEX_DDL:
                    self._conn.execute(statement)
                self._conn.commit()

        _write_gate.sync_retry_write(
            self._path, _attempt, subsystem="shop_avatar",
            op_name="ensure_schema", attempts=1, log=logger)

    async def create(self, session: AvatarSession) -> AvatarSession:
        def _attempt() -> AvatarSession:
            with self._lock:
                try:
                    self._conn.execute(
                        f"INSERT INTO {SHOP_AVATAR_SESSIONS_TABLE} ("
                        "order_id, slot_key, buyer_user_id, chat_id, status, "
                        "purchase_mode, "
                        "source_asset_id, source_sha256, source_mime, "
                        "source_origin, source_ref_json, source_message_id, "
                        "baseline_asset_id, baseline_file_unique_id, "
                        "applied_file_unique_id, applied_at, "
                        "preview_expires_at, expires_at, duration_seconds, "
                        "revision, last_error, created_at, updated_at) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (
                            session.order_id, session.slot_key,
                            session.buyer_user_id,
                            session.chat_id, session.status,
                            session.purchase_mode,
                            session.source_asset_id, session.source_sha256,
                            session.source_mime, session.source_origin,
                            session.source_ref_json, session.source_message_id,
                            session.baseline_asset_id,
                            session.baseline_file_unique_id,
                            session.applied_file_unique_id, session.applied_at,
                            session.preview_expires_at, session.expires_at,
                            session.duration_seconds, session.revision,
                            session.last_error, session.created_at,
                            session.updated_at,
                        ))
                    self._conn.commit()
                except sqlite3.IntegrityError as exc:
                    try:
                        self._conn.rollback()
                    except sqlite3.Error:
                        pass
                    raise AvatarSessionExists(session.order_id) from exc
                except BaseException:
                    try:
                        self._conn.rollback()
                    except sqlite3.Error:
                        pass
                    raise
            return session

        return await asyncio.to_thread(
            lambda: _write_gate.sync_retry_write(
                self._path, _attempt, subsystem="shop_avatar",
                op_name="avatar_create", attempts=1, log=logger))

    async def get(self, order_id: str) -> AvatarSession | None:
        def _read() -> AvatarSession | None:
            with self._lock:
                row = self._conn.execute(
                    f"SELECT * FROM {SHOP_AVATAR_SESSIONS_TABLE} "
                    "WHERE order_id=?", (str(order_id),)).fetchone()
            return None if row is None else _row_to_session(dict(row))

        return await asyncio.to_thread(_read)

    async def update(self, order_id: str, *, expected_revision: int,
                     changes: Mapping[str, Any]) -> AvatarSession:
        allowed = {
            "status", "purchase_mode", "applied_file_unique_id", "applied_at",
            "preview_expires_at", "expires_at", "duration_seconds",
            "last_error", "updated_at", "source_ref_json",
        }
        payload = {key: value for key, value in dict(changes).items()
                   if key in allowed}
        if not payload:
            raise AvatarSessionConflict(order_id)
        payload["updated_at"] = float(payload.get("updated_at", time.time()))
        assignments = ", ".join(f"{key}=?" for key in payload)
        values = list(payload.values()) + [
            str(order_id), int(expected_revision)]

        def _attempt() -> AvatarSession:
            with self._lock:
                try:
                    cursor = self._conn.execute(
                        f"UPDATE {SHOP_AVATAR_SESSIONS_TABLE} SET "
                        f"{assignments}, revision=revision+1 "
                        "WHERE order_id=? AND revision=?", values)
                except sqlite3.IntegrityError as exc:
                    try:
                        self._conn.rollback()
                    except sqlite3.Error:
                        pass
                    raise AvatarSessionConflict(order_id) from exc
                except BaseException:
                    try:
                        self._conn.rollback()
                    except sqlite3.Error:
                        pass
                    raise
                self._conn.commit()
                if cursor.rowcount != 1:
                    if self._conn.execute(
                            f"SELECT 1 FROM {SHOP_AVATAR_SESSIONS_TABLE} "
                            "WHERE order_id=?", (str(order_id),)
                    ).fetchone() is None:
                        raise AvatarSessionMissing(order_id)
                    raise AvatarSessionConflict(order_id)
                row = self._conn.execute(
                    f"SELECT * FROM {SHOP_AVATAR_SESSIONS_TABLE} "
                    "WHERE order_id=?", (str(order_id),)).fetchone()
            if row is None:                     # pragma: no cover - defensive
                raise AvatarSessionMissing(order_id)
            return _row_to_session(dict(row))

        return await asyncio.to_thread(
            lambda: _write_gate.sync_retry_write(
                self._path, _attempt, subsystem="shop_avatar",
                op_name="avatar_update", attempts=1, log=logger))

    @staticmethod
    def _rows_to_sessions(rows) -> list[AvatarSession]:
        return [_row_to_session(dict(row)) for row in rows]

    async def list_active(self, *, now: float) -> list[AvatarSession]:
        def _read():
            with self._lock:
                return self._conn.execute(
                    f"SELECT * FROM {SHOP_AVATAR_SESSIONS_TABLE} "
                    "WHERE status=? AND (expires_at IS NULL OR expires_at > ?)",
                    (AvatarSessionStatus.APPLIED, float(now))).fetchall()
        return self._rows_to_sessions(await asyncio.to_thread(_read))

    async def list_expired(self, *, now: float) -> list[AvatarSession]:
        def _read():
            with self._lock:
                return self._conn.execute(
                    f"SELECT * FROM {SHOP_AVATAR_SESSIONS_TABLE} "
                    "WHERE status=? AND expires_at IS NOT NULL "
                    "AND expires_at <= ?",
                    (AvatarSessionStatus.APPLIED, float(now))).fetchall()
        return self._rows_to_sessions(await asyncio.to_thread(_read))

    async def list_stale_previews(self, *, before: float) -> list[AvatarSession]:
        def _read():
            with self._lock:
                return self._conn.execute(
                    f"SELECT * FROM {SHOP_AVATAR_SESSIONS_TABLE} "
                    "WHERE status IN (?,?) AND created_at <= ?",
                    (AvatarSessionStatus.PREVIEWED,
                     AvatarSessionStatus.CHECKOUT, float(before))).fetchall()
        return self._rows_to_sessions(await asyncio.to_thread(_read))

    async def list_attention(self) -> list[AvatarSession]:
        def _read():
            with self._lock:
                return self._conn.execute(
                    f"SELECT * FROM {SHOP_AVATAR_SESSIONS_TABLE} "
                    "WHERE status=?",
                    (AvatarSessionStatus.RESTORE_ATTENTION,)).fetchall()
        return self._rows_to_sessions(await asyncio.to_thread(_read))

    async def list_in_progress(self) -> list[AvatarSession]:
        def _read():
            with self._lock:
                return self._conn.execute(
                    f"SELECT * FROM {SHOP_AVATAR_SESSIONS_TABLE} "
                    "WHERE status IN (?,?)",
                    (AvatarSessionStatus.APPLYING,
                     AvatarSessionStatus.RESTORING)).fetchall()
        return self._rows_to_sessions(await asyncio.to_thread(_read))

    async def append_event(self, order_id: str, event: str,
                           detail: str = "") -> None:
        def _attempt() -> None:
            with self._lock:
                try:
                    self._conn.execute(
                        f"INSERT INTO {SHOP_AVATAR_EVENTS_TABLE} "
                        "(order_id, event, detail, created_at) "
                        "VALUES (?,?,?,?)",
                        (str(order_id), str(event), str(detail or ""),
                         time.time()))
                    self._conn.commit()
                except BaseException:
                    try:
                        self._conn.rollback()
                    except sqlite3.Error:
                        pass
                    raise
        await asyncio.to_thread(
            lambda: _write_gate.sync_retry_write(
                self._path, _attempt, subsystem="shop_avatar",
                op_name="avatar_event", attempts=1, log=logger))

    async def list_events(self, order_id: str) -> list[dict]:
        def _read():
            with self._lock:
                return self._conn.execute(
                    f"SELECT * FROM {SHOP_AVATAR_EVENTS_TABLE} "
                    "WHERE order_id=? ORDER BY event_id", (str(order_id),)
                ).fetchall()
        return [dict(row) for row in await asyncio.to_thread(_read)]

    def close(self) -> None:
        with self._lock:
            try:
                self._conn.close()
            except sqlite3.Error:
                pass


# ---------------------------------------------------------------------------
# Image assets (existing managed artifact dir + mca_media_assets registry)
# ---------------------------------------------------------------------------

AVATAR_ASSET_SUBDIR = "avatar"
AVATAR_SOURCE_KIND = "avatar_source"
AVATAR_BASELINE_KIND = "avatar_baseline"
AVATAR_MAX_BYTES = 8 * 1024 * 1024
AVATAR_ALLOWED_MIME = frozenset({"image/jpeg", "image/png"})
_ASSET_ID_RE = re.compile(r"^avat_[A-Za-z0-9_-]{8,64}$")


@dataclass(frozen=True)
class AvatarAsset:
    asset_id: str
    sha256: str
    mime: str
    byte_size: int
    filename: str
    kind: str


def avatar_asset_dir() -> Path:
    return image_generation.artifact_dir() / AVATAR_ASSET_SUBDIR


def _suffix_for_mime(mime: str) -> str:
    return ".png" if mime == "image/png" else ".jpg"


def validate_avatar_image(content: bytes | None, *, mime: str = "") -> str:
    """Validate/prepare a user image before any invoice is created.

    Only a real static JPEG/PNG is accepted.  The bytes are never truncated
    or re-encoded: the existing Telegram profile API receives exactly what the
    user approved in the preview.
    """
    blob = bytes(content or b"")
    if not blob:
        raise AvatarImageInvalid("image_missing")
    if len(blob) > AVATAR_MAX_BYTES:
        raise AvatarImageInvalid("image_too_large")
    detected = image_generation.sniff_image_mime(blob)
    chosen = str(mime or "").strip().lower()
    if chosen not in AVATAR_ALLOWED_MIME:
        chosen = detected
    if chosen not in AVATAR_ALLOWED_MIME or detected != chosen:
        raise AvatarImageInvalid("image_format_unsupported")
    return chosen


class AvatarAssetStore:
    """Store source/baseline bytes in the existing managed artifact directory."""

    def __init__(self, *, directory: Path | None = None) -> None:
        self._directory = Path(directory) if directory is not None \
            else avatar_asset_dir()

    @property
    def directory(self) -> Path:
        return self._directory

    async def save(self, db, *, chat_id: int | None, content: bytes,
                   mime: str, kind: str, key: str) -> AvatarAsset:
        blob = bytes(content or b"")
        chosen = validate_avatar_image(blob, mime=mime)
        digest = hashlib.sha256(blob).hexdigest()
        # Per-order/kind identity: a shared content hash must never let one
        # session's cleanup delete another session's baseline/source bytes.
        seed = "|".join((str(kind or ""), str(key or ""), digest))
        asset_id = "avat_" + hashlib.sha256(
            seed.encode("utf-8")).hexdigest()[:32]
        suffix = _suffix_for_mime(chosen)
        filename = f"{asset_id}{suffix}"
        try:
            self._directory.mkdir(parents=True, exist_ok=True)
            target = self._directory / filename
            if not target.exists():
                target.write_bytes(blob)
        except OSError as exc:
            raise AvatarImageInvalid("image_store_failed") from exc
        if db is not None and hasattr(db, "upsert_media_asset"):
            try:
                await db.upsert_media_asset({
                    "asset_id": asset_id,
                    "message_key": f"avatar:{kind}:{key}",
                    "chat_id": int(chat_id) if chat_id is not None else None,
                    "tg_message_id": None,
                    "asset_kind": kind,
                    "file_id": None,
                    "file_unique_id": None,
                    "size_variant": "avatar",
                    "mime": chosen,
                    "byte_size": len(blob),
                    "width": None,
                    "height": None,
                    "media_group_id": None,
                    "revision": 1,
                })
                if hasattr(db, "set_media_asset_content_hash"):
                    await db.set_media_asset_content_hash(asset_id, digest)
            except Exception:      # noqa: BLE001 - file is the durable fact
                logger.warning("[avatar] asset metadata write failed | "
                               "asset=%s", asset_id, exc_info=False)
        return AvatarAsset(asset_id=asset_id, sha256=digest, mime=chosen,
                           byte_size=len(blob), filename=filename, kind=kind)

    def load(self, asset_id: str) -> bytes | None:
        raw = str(asset_id or "").strip()
        if not _ASSET_ID_RE.match(raw):
            return None
        try:
            matches = sorted(self._directory.glob(f"{raw}.*"))
        except OSError:
            return None
        for path in matches:
            try:
                blob = path.read_bytes()
            except OSError:
                continue
            if blob:
                return blob
        return None

    def delete(self, asset_id: str) -> None:
        raw = str(asset_id or "").strip()
        if not _ASSET_ID_RE.match(raw):
            return
        try:
            for path in self._directory.glob(f"{raw}.*"):
                try:
                    path.unlink()
                except OSError:
                    pass
        except OSError:
            pass


# ---------------------------------------------------------------------------
# Telegram profile-photo adapter
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ProfilePhoto:
    file_unique_id: str
    file_id: str = ""
    content: bytes = b""
    mime: str = ""


class AvatarProfilePort(Protocol):
    async def current_photo(self, *, with_bytes: bool = True) -> ProfilePhoto | None: ...
    async def set_photo(self, content: bytes, mime: str) -> bool: ...
    async def remove_photo(self) -> bool: ...


class TelegramAvatarProfile:
    """Real Bot API profile-photo path (global, not chat photo)."""

    def __init__(self, bot) -> None:
        self._bot = bot

    @property
    def bot_user_id(self) -> int:
        try:
            return int(getattr(self._bot, "id", 0) or 0)
        except (TypeError, ValueError):
            return 0

    async def current_photo(self, *, with_bytes: bool = True) -> ProfilePhoto | None:
        user_id = self.bot_user_id
        if user_id <= 0:
            raise AvatarProfileError("profile_unavailable")
        try:
            photos = await self._bot.get_user_profile_photos(
                user_id=user_id, limit=1)
        except Exception as exc:      # noqa: BLE001 - map to typed failure
            raise AvatarProfileError("profile_read_failed") from exc
        rows = getattr(photos, "photos", None) or []
        if not rows or not rows[0]:
            return None
        sizes = list(rows[0])
        best = max(sizes, key=lambda item: (
            int(getattr(item, "width", 0) or 0)
            * int(getattr(item, "height", 0) or 0)))
        content = b""
        mime = ""
        if with_bytes:
            try:
                file = await self._bot.get_file(best.file_id)
                stream = await self._bot.download_file(file.file_path)
                content = (stream.getvalue()
                           if hasattr(stream, "getvalue")
                           else bytes(stream.read()))
                mime = image_generation.sniff_image_mime(content)
            except Exception as exc:      # noqa: BLE001
                raise AvatarProfileError("profile_download_failed") from exc
        return ProfilePhoto(
            file_unique_id=str(getattr(best, "file_unique_id", "") or ""),
            file_id=str(getattr(best, "file_id", "") or ""),
            content=content, mime=mime or "image/jpeg")

    async def set_photo(self, content: bytes, mime: str) -> bool:
        from aiogram.types import BufferedInputFile, InputProfilePhotoStatic

        chosen = validate_avatar_image(content, mime=mime)
        suffix = _suffix_for_mime(chosen)
        file = BufferedInputFile(bytes(content), filename=f"avatar{suffix}")
        photo = InputProfilePhotoStatic(photo=file)
        try:
            return bool(await self._bot.set_my_profile_photo(photo))
        except Exception as exc:      # noqa: BLE001
            raise AvatarProfileError("profile_update_failed") from exc

    async def remove_photo(self) -> bool:
        try:
            return bool(await self._bot.remove_my_profile_photo())
        except Exception as exc:      # noqa: BLE001
            raise AvatarProfileError("profile_remove_failed") from exc


# ---------------------------------------------------------------------------
# Preview/status text (Russian, no technical ids or reason codes)
# ---------------------------------------------------------------------------

def duration_label(seconds: int | None) -> str:
    value = int(seconds or 0)
    if value <= 0:
        return "до отмены"
    if value % 86400 == 0 and value >= 86400:
        days = value // 86400
        return f"{days} дн."
    hours = max(1, value // 3600)
    return f"{hours} ч."


def scope_warning() -> str:
    return ("Аватар изменится во всех чатах, где работает бот, "
            "а не только в этой группе.")


def price_label(quote, *, admin_mode: bool = False) -> str:
    """Purchase-time price snapshot for the avatar preview/confirmation.

    Uses the one canonical purchase snapshot projection.  For an actual
    free checkout — including a verified owner/admin bypass over a non-zero
    public price — the preview shows a simple «Бесплатно» instead of the
    ordinary public price and a duplicate privilege note (owner 2026-12-16).
    The frozen quote amount is never recalculated from the current catalog.
    """
    del admin_mode
    if quote is None:
        return "Бесплатно"
    from services.shop_commercial_display import order_price_display
    display = order_price_display(
        SimpleNamespace(quote=quote, payment=None))
    if (display.state in ("privilege_free", "free")
            or int(display.payable_price_xtr or 0) == 0):
        return "Бесплатно"
    return display.display_label


def failure_text(free: bool) -> str:
    """Avatar failure alert; a free run has no charge to mention."""
    return "Не получилось." if free else "Не получилось. Звёзды не списаны"


def order_is_free(order) -> bool:
    """The accepted avatar order's real payable amount is zero."""
    quote = getattr(order, "quote", None)
    if quote is None:
        return False
    try:
        return int(getattr(quote, "actual_price_xtr", 1) or 0) == 0
    except (TypeError, ValueError):
        return False


def status_text(order_status: str, *, session: AvatarSession | None = None,
                financial_state: str | None = None, free: bool = False,
                now: datetime | None = None) -> str:
    """User-facing financial/execution status (contract §11)."""
    status = str(order_status or "")
    if session is not None and session.status == AvatarSessionStatus.APPLIED:
        moment = now or datetime.now(timezone.utc)
        expires = session.expires_at
        if expires is not None:
            try:
                until = datetime.fromtimestamp(float(expires), timezone.utc)
            except (OverflowError, OSError, ValueError):
                until = None
            if until is not None:
                return f"Действует до {until.strftime('%d.%m.%Y %H:%M UTC')}"
        return "Действует"
    financial = str(financial_state or "")
    if status == "failed":
        if financial == "refund_pending":
            return "Возвращаю звёзды"
        if financial == "refund_attention":
            return "Проверяю состояние платежа"
        if financial == "refunded":
            return "Звёзды возвращены"
        # A free avatar run has no charge to describe.
        return "Не получилось." if free else "Не получилось. Звёзды не списаны"
    return {
        "draft": "Ожидает подтверждения",
        "quoted": "Ожидает подтверждения",
        "previewed": "Ожидает подтверждения",
        "awaiting_payment": "Ожидаю оплату",
        "authorized_unpaid": "Запущено",
        "paid": "Оплачено",
        "executing": "Выполняю",
        "delivered": "Выполнено",
        "failed": "Не получилось. Звёзды не списаны",
        "cancelled": "Отменено",
        "refunded": "Звёзды возвращены",
        "refund_pending": "Возвращаю звёзды",
        "refund_attention": "Проверяю состояние платежа",
    }.get(status, "Проверяю состояние")


__all__ = [
    "ACTIVE_STATUSES", "AVATAR_ALLOWED_MIME", "AVATAR_ASSET_SUBDIR",
    "AVATAR_BASELINE_KIND", "AVATAR_MAX_BYTES", "AVATAR_SCHEMA_VERSION",
    "AVATAR_SOURCE_KIND", "AvatarAsset", "AvatarAssetStore", "AvatarError",
    "AvatarImageInvalid", "AvatarProfileError", "AvatarProfilePort",
    "AvatarSession", "AvatarSessionConflict", "AvatarSessionExists",
    "AvatarSessionMissing", "AvatarSessionStatus", "AvatarStore",
    "InMemoryAvatarStore", "ProfilePhoto", "SHOP_AVATAR_DDL",
    "SHOP_AVATAR_EVENTS_DDL", "SHOP_AVATAR_EVENTS_TABLE",
    "SHOP_AVATAR_INDEX_DDL", "SHOP_AVATAR_SESSIONS_DDL",
    "SHOP_AVATAR_SESSIONS_TABLE", "SQLiteAvatarStore",
    "TelegramAvatarProfile", "TERMINAL_STATUSES", "avatar_asset_dir",
    "duration_label", "price_label", "scope_warning", "status_text",
    "validate_avatar_image",
]
