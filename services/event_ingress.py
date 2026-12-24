"""Durable minimal ingress for incoming Telegram message/membership updates.

The polling acknowledgement gate withholds the Telegram offset until the
minimal event fact is durably written.  Handlers/LLM/media/sending never run
inside that acknowledgement segment: registered facts are then drained in
registration order through the existing directive event matcher and standing
moderation-rule executor.  A crash after registration is recoverable; a write
failure refuses the acknowledgement instead of silently advancing past data.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, Mapping

logger = logging.getLogger(__name__)

EVENT_INGRESS_TABLE = "telegram_event_ingress"
_INGRESS_DDL = """
CREATE TABLE IF NOT EXISTS telegram_event_ingress (
    ingress_seq  INTEGER PRIMARY KEY AUTOINCREMENT,
    update_id    INTEGER NOT NULL,
    event_key    TEXT NOT NULL,
    event_type   TEXT NOT NULL,
    chat_id      INTEGER,
    user_id      INTEGER,
    message_id   INTEGER,
    event_time   INTEGER NOT NULL DEFAULT 0,
    payload_json TEXT NOT NULL DEFAULT '{}',
    state        TEXT NOT NULL DEFAULT 'pending',
    attempts     INTEGER NOT NULL DEFAULT 0,
    last_error   TEXT NOT NULL DEFAULT '',
    received_at  INTEGER NOT NULL,
    processed_at INTEGER
)
"""
_INGRESS_INDEXES = (
    "CREATE UNIQUE INDEX IF NOT EXISTS idx_event_ingress_update "
    "ON telegram_event_ingress(update_id)",
    "CREATE INDEX IF NOT EXISTS idx_event_ingress_pending "
    "ON telegram_event_ingress(state, ingress_seq)",
    "CREATE INDEX IF NOT EXISTS idx_event_ingress_chat "
    "ON telegram_event_ingress(chat_id, ingress_seq)",
)

_RUNTIME: dict[str, Any] = {
    "configured": False,
    "db": None,
    "llm": None,
    "bot": None,
    "bot_user_id": None,
    "drain_task": None,
}
_SCHEMA_READY: set[int] = set()
_DRAIN_LOCK: asyncio.Lock | None = None


def _conn_of(db):
    if db is None:
        return None
    conn = getattr(db, "db", None)
    if conn is None and hasattr(db, "execute"):
        conn = db
    return conn if hasattr(conn, "execute") else None


async def _write(db, fn, *, op_name: str):
    writer = getattr(db, "write_transaction", None) if db is not None else None
    if callable(writer):
        return await writer(fn, op_name=op_name)
    conn = _conn_of(db)
    if conn is None:
        raise RuntimeError("event_ingress_store_unavailable")
    result = await fn(conn)
    commit = getattr(conn, "commit", None)
    if callable(commit):
        await commit()
    return result


def _row_get(row, key: str, index: int = 0):
    try:
        return row[key]
    except Exception:
        try:
            return row[index]
        except Exception:
            return getattr(row, key, None)


async def ensure_schema(db) -> None:
    conn = _conn_of(db)
    if conn is None:
        return
    key = id(conn)
    if key in _SCHEMA_READY:
        return

    async def op(c):
        await c.execute(_INGRESS_DDL)
        for statement in _INGRESS_INDEXES:
            await c.execute(statement)
        return True
    try:
        await _write(db, op, op_name="event_ingress_schema")
        _SCHEMA_READY.add(key)
    except Exception:
        logger.warning("[event-ingress] schema unavailable", exc_info=True)


def _int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _timestamp(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value)
    ts = getattr(value, "timestamp", None)
    if callable(ts):
        try:
            return int(ts())
        except Exception:
            return None
    return _int(value)


def _media_kind(message) -> str:
    for attr, kind in (("photo", "photo"), ("video", "video"),
                       ("animation", "animation"), ("voice", "voice"),
                       ("audio", "audio"), ("video_note", "video_note"),
                       ("document", "document"), ("sticker", "sticker")):
        if getattr(message, attr, None):
            return kind
    return ""


def _message_text(message) -> str:
    for attr in ("text", "caption"):
        value = getattr(message, attr, None)
        if isinstance(value, str) and value:
            return value
    return ""


def _member_is_member(member) -> bool | None:
    status = str(getattr(getattr(member, "status", ""), "value",
                         getattr(member, "status", "")) or "")
    if status in ("member", "administrator", "creator"):
        return True
    if status in ("left", "kicked", "banned"):
        return False
    if status == "restricted":
        raw = getattr(member, "is_member", None)
        return raw if isinstance(raw, bool) else None
    return None


def _member_presence(state: str, is_member: bool | None) -> str:
    if state in ("member", "administrator", "creator"):
        return "present"
    if state in ("left", "kicked", "banned"):
        return "absent"
    if state == "restricted":
        if isinstance(is_member, bool):
            return "present" if is_member else "absent"
        return "unknown"
    return "unknown"


def _user_fields(user) -> dict:
    if user is None:
        return {}
    out = {
        "username": str(getattr(user, "username", "") or ""),
        "first_name": str(getattr(user, "first_name", "") or ""),
        "last_name": str(getattr(user, "last_name", "") or ""),
        "is_bot": bool(getattr(user, "is_bot", False)),
    }
    return {key: value for key, value in out.items() if value not in ("", False) or key == "is_bot"}


def _extract_update(update, *, now: int) -> dict | None:
    """Convert one aiogram Update into a minimal durable event record."""
    if update is None:
        return None
    update_id = _int(getattr(update, "update_id", None))
    if update_id is None:
        return None
    # Message-like user event (edits are not new publications).
    for attr in ("message",):
        message = getattr(update, attr, None)
        if message is None:
            continue
        chat = getattr(message, "chat", None)
        chat_id = _int(getattr(chat, "id", None))
        if chat_id is None:
            return None
        user = getattr(message, "from_user", None)
        sender_chat = getattr(message, "sender_chat", None)
        user_id = _int(getattr(user, "id", None)) if user is not None else None
        sender_chat_id = _int(getattr(sender_chat, "id", None)) if sender_chat else None
        if user_id is None and sender_chat_id is not None:
            user_id = sender_chat_id
        message_id = _int(getattr(message, "message_id", None))
        event_time = _timestamp(getattr(message, "date", None)) or now
        media_kind = _media_kind(message)
        is_service = bool(
            getattr(message, "new_chat_members", None)
            or getattr(message, "left_chat_member", None)
            or getattr(message, "chat_join_request", None))
        payload = {
            "kind": media_kind or "message",
            "kinds": (["message", media_kind] if media_kind
                      else ["message"]),
            "chat_id": chat_id,
            "user_id": user_id,
            "message_id": message_id,
            "event_at": event_time,
            "thread_id": _int(getattr(message, "message_thread_id", None)),
            "media_group_id": str(getattr(message, "media_group_id", "") or ""),
            "media_kind": media_kind,
            "has_media": bool(media_kind),
            "is_bot": bool(getattr(user, "is_bot", False)
                           or (getattr(user, "id", None) is not None
                               and _int(getattr(user, "id", None))
                               == _int(_RUNTIME.get("bot_user_id")))),
            "source": "service" if is_service else "message",
            "text": _message_text(message),
            "sender_chat_id": sender_chat_id,
            "new_chat_members": [
                _int(getattr(member, "id", None))
                for member in (getattr(message, "new_chat_members", None) or ())
                if _int(getattr(member, "id", None)) is not None],
            "new_chat_member_users": [
                {"id": _int(getattr(member, "id", None)),
                 **_user_fields(member)}
                for member in (getattr(message, "new_chat_members", None) or ())
                if _int(getattr(member, "id", None)) is not None],
            "left_chat_member": _int(getattr(
                getattr(message, "left_chat_member", None), "id", None)),
            "left_chat_member_user": (
                {"id": _int(getattr(
                    getattr(message, "left_chat_member", None), "id", None)),
                 **_user_fields(getattr(message, "left_chat_member", None))}
                if getattr(message, "left_chat_member", None) is not None
                else None),
        }
        reply_to = getattr(message, "reply_to_message", None)
        reply_from = getattr(reply_to, "from_user", None) if reply_to else None
        bot_id = _int(_RUNTIME.get("bot_user_id"))
        if reply_from is not None and bot_id is not None:
            payload["reply_to_bot"] = _int(getattr(reply_from, "id", None)) == bot_id
        try:
            from services import media_references as refs
            media = refs.extract_media_descriptor(message)
            if media:
                payload["media"] = media
        except Exception:
            pass
        event_key = "msg:%s:%s:%s" % (
            chat_id, message_id, media_kind or "message")
        payload["event_key"] = event_key
        return {
            "update_id": update_id,
            "event_key": event_key,
            "event_type": "message",
            "chat_id": chat_id,
            "user_id": user_id,
            "message_id": message_id,
            "event_time": event_time,
            "payload": payload,
        }
    # Chat member transition (excluding changes of the bot itself which the
    # dedicated lifecycle router owns).
    member_update = getattr(update, "chat_member", None)
    if member_update is not None:
        chat = getattr(member_update, "chat", None)
        chat_id = _int(getattr(chat, "id", None))
        if chat_id is None:
            return None
        new_member = getattr(member_update, "new_chat_member", None)
        old_member = getattr(member_update, "old_chat_member", None)
        new_user = getattr(new_member, "user", None)
        user_id = _int(getattr(new_user, "id", None))
        if user_id is None:
            return None
        event_time = _timestamp(getattr(member_update, "date", None)) or now
        bot_id = _int(_RUNTIME.get("bot_user_id"))
        if bot_id is not None and user_id == bot_id:
            return None

        def _status(member):
            raw = getattr(member, "status", "")
            return str(getattr(raw, "value", raw) or "")

        old_status = _status(old_member)
        new_status = _status(new_member)
        old_is_member = _member_is_member(old_member)
        new_is_member = _member_is_member(new_member)
        old_state = _member_presence(old_status, old_is_member)
        new_state = _member_presence(new_status, new_is_member)
        actor = (getattr(member_update, "from_user", None)
                 or getattr(member_update, "from", None))
        payload = {
            "kind": "chat_member",
            "kinds": ["chat_member"],
            "chat_id": chat_id,
            "user_id": user_id,
            "event_at": event_time,
            "source": "membership",
            "old_status": old_status,
            "new_status": new_status,
            "old_is_member": old_is_member,
            "new_is_member": new_is_member,
            "old_state": old_state,
            "new_state": new_state,
            "actor_id": _int(getattr(actor, "id", None)),
            "is_bot": bool(getattr(new_user, "is_bot", False)),
            "is_service": True,
            **_user_fields(new_user),
        }
        event_key = "member:%s:%s:%s:%s:%s" % (
            chat_id, user_id, old_status, new_status, update_id)
        return {
            "update_id": update_id,
            "event_key": event_key,
            "event_type": "chat_member",
            "chat_id": chat_id,
            "user_id": user_id,
            "message_id": None,
            "event_time": event_time,
            "payload": payload,
        }
    join_req = getattr(update, "chat_join_request", None)
    if join_req is not None:
        chat = getattr(join_req, "chat", None)
        chat_id = _int(getattr(chat, "id", None))
        user = getattr(join_req, "from_user", None)
        user_id = _int(getattr(user, "id", None))
        if chat_id is None or user_id is None:
            return None
        event_time = _timestamp(getattr(join_req, "date", None)) or now
        payload = {
            "kind": "chat_join_request", "kinds": ["chat_join_request"],
            "chat_id": chat_id, "user_id": user_id, "event_at": event_time,
            "source": "membership", "is_service": True,
            **_user_fields(user),
        }
        return {
            "update_id": update_id,
            "event_key": "joinreq:%s:%s:%s" % (chat_id, user_id, update_id),
            "event_type": "chat_join_request", "chat_id": chat_id,
            "user_id": user_id, "message_id": None, "event_time": event_time,
            "payload": payload,
        }
    return None


async def register_update(db, update, *, now: int | None = None) -> bool:
    """Durably register one minimal update fact (idempotent per update_id)."""
    if db is None:
        return False
    await ensure_schema(db)
    received = int(now if now is not None else time.time())
    record = _extract_update(update, now=received)
    if record is None:
        return True

    async def op(conn):
        cursor = await conn.execute(
            "INSERT OR IGNORE INTO %s (update_id, event_key, event_type, "
            "chat_id, user_id, message_id, event_time, payload_json, state, "
            "attempts, last_error, received_at, processed_at) "
            "VALUES (?,?,?,?,?,?,?,?,'pending',0,'',?,NULL)" % EVENT_INGRESS_TABLE,
            (record["update_id"], record["event_key"], record["event_type"],
             record["chat_id"], record["user_id"], record["message_id"],
             int(record["event_time"] or received),
             json.dumps(record["payload"], ensure_ascii=False,
                        sort_keys=True),
             received))
        return int(cursor.rowcount or 0)
    await _write(db, op, op_name="event_ingress_register")
    return True


def _payload_user(payload: Mapping) -> Any:
    from types import SimpleNamespace
    uid = _int(payload.get("user_id"))
    if uid is None:
        return None
    return SimpleNamespace(
        id=uid,
        username=str(payload.get("username") or ""),
        first_name=str(payload.get("first_name") or ""),
        last_name=str(payload.get("last_name") or ""),
        is_bot=bool(payload.get("is_bot", False)))


async def _persist_membership_payload(db, payload: Mapping, *,
                                      status: str, is_member: bool | None,
                                      skip_if_obligation: bool = False) -> None:
    """Persist one membership fact through the canonical directory.

    Raises on storage failure so the durable ingress row stays pending and is
    retried, instead of being consumed with no membership effect.
    """
    from services import participant_directory as pdir
    user = _payload_user(payload)
    if user is None:
        return
    chat_id = _int(payload.get("chat_id"))
    if chat_id is None:
        raise RuntimeError("membership_chat_missing")
    event_at = _int(payload.get("event_at")) or None
    if skip_if_obligation and status == "member":
        from services import moderation_deferred
        if await moderation_deferred.active_obligation_exists(
                db, chat_id=int(chat_id), user_id=int(user.id)):
            try:
                await db.upsert_tg_identity(
                    int(user.id), username=str(getattr(user, "username", "") or ""),
                    first_name=str(getattr(user, "first_name", "") or ""),
                    last_name=str(getattr(user, "last_name", "") or ""),
                    is_bot=bool(getattr(user, "is_bot", False)),
                    source=pdir.SOURCE_BOT_EVENT, confidence=0.95,
                    now=event_at)
            except Exception as exc:
                raise RuntimeError("identity_persist_failed") from exc
            return
    try:
        await db.upsert_tg_identity(
            int(user.id), username=str(getattr(user, "username", "") or ""),
            first_name=str(getattr(user, "first_name", "") or ""),
            last_name=str(getattr(user, "last_name", "") or ""),
            is_bot=bool(getattr(user, "is_bot", False)),
            source=pdir.SOURCE_BOT_EVENT, confidence=0.95, now=event_at)
    except Exception as exc:
        raise RuntimeError("identity_persist_failed") from exc
    try:
        applied = await db.upsert_tg_membership(
            int(chat_id), int(user.id), status=str(status or "unknown"),
            is_member=is_member,
            clear_rights=(not bool(is_member) and str(status) not in (
                "administrator", "creator")),
            source=pdir.SOURCE_BOT_EVENT, confidence=0.95, now=event_at)
    except Exception as exc:
        raise RuntimeError("membership_persist_failed") from exc
    if not applied:
        # A live/higher-authority row may legitimately preserve admin status,
        # but the canonical row must exist and carry a real fact.
        row = await db.get_tg_membership(int(chat_id), int(user.id))
        if row is None:
            raise RuntimeError("membership_not_persisted")


async def _trigger_presence(db, *, chat_id: int, user_id: int,
                            event_key: str, now: int) -> None:
    from services import moderation_deferred
    bot = _RUNTIME.get("bot")
    try:
        await moderation_deferred.trigger_deferred_for_target(
            db, bot, chat_id=int(chat_id), user_id=int(user_id),
            event_key=event_key, now=now, strict=True)
    except Exception as exc:
        logger.warning("[event-ingress] presence trigger failed | chat=%s | "
                       "user=%s", chat_id, user_id, exc_info=True)
        raise RuntimeError("presence_trigger_failed") from exc
    try:
        from services.shop_vote_lifecycle import (
            resume_deferred_moderation_continuations,
        )
        await resume_deferred_moderation_continuations(db)
    except Exception:
        logger.warning("[event-ingress] deferred continuation resume failed",
                       exc_info=True)


async def _process_record(db, record: Mapping, *, now: int) -> None:
    payload = record.get("payload") or {}
    event_type = str(record.get("event_type") or "")
    if event_type == "message":
        source = str(payload.get("source") or "message")
        if source == "service":
            # Service membership messages are durable facts too: persist the
            # actual member/left state and trigger the same canonical join
            # path with the same timestamp key as the live handler.
            chat_id = _int(payload.get("chat_id"))
            event_time = int(payload.get("event_at") or now)
            for member in payload.get("new_chat_member_users") or ():
                uid = _int((member or {}).get("id"))
                if chat_id is None or uid is None:
                    continue
                member_payload = dict(payload, user_id=uid, **{
                    key: value for key, value in member.items()
                    if key in ("username", "first_name", "last_name",
                               "is_bot")})
                await _persist_membership_payload(
                    db, member_payload, status="member", is_member=True,
                    skip_if_obligation=True)
                from handlers.shop_votes import get_shop_lifecycle
                lifecycle = get_shop_lifecycle()
                if lifecycle is not None:
                    await lifecycle.record_member_join(
                        chat_id=int(chat_id), user_id=int(uid),
                        at=event_time)
                await _trigger_presence(
                    db, chat_id=int(chat_id), user_id=int(uid),
                    event_key=f"join:{int(chat_id)}:{int(uid)}:{event_time}",
                    now=event_time)
            left = payload.get("left_chat_member")
            if left is not None and chat_id is not None:
                left_payload = dict(payload)
                if isinstance(payload.get("left_chat_member_user"), Mapping):
                    left_payload.update(payload["left_chat_member_user"])
                left_payload["user_id"] = _int(left)
                await _persist_membership_payload(
                    db, left_payload, status="left", is_member=False)
            return
        chat_id = _int(payload.get("chat_id"))
        user_id = _int(payload.get("user_id"))
        message_id = _int(payload.get("message_id"))
        # Deletion priority: apply the standing moderation rule first so its
        # durable deletion intent/outcome is authoritative before directive
        # publication is even scheduled for the same source message.
        if (chat_id is not None and chat_id < 0 and user_id is not None
                and message_id is not None and user_id > 0):
            try:
                from handlers.shop_votes import get_shop_lifecycle
                lifecycle = get_shop_lifecycle()
            except Exception:
                lifecycle = None
            if lifecycle is not None:
                await lifecycle.handle_message(
                    chat_id=int(chat_id), user_id=int(user_id),
                    message_id=int(message_id),
                    media_kind=str(payload.get("media_kind") or "") or None,
                    event_key=str(record.get("event_key") or ""),
                    event_time=int(record.get("event_time") or now),
                    media_group_id=str(payload.get("media_group_id") or ""))
        from services import managed_directives as md
        await md.notify_event(
            db, payload, now=now, semantic_llm=_RUNTIME.get("llm"),
            bot_user_id=_RUNTIME.get("bot_user_id"))
        return
    if event_type == "chat_member":
        chat_id = _int(record.get("chat_id") or payload.get("chat_id"))
        user_id = _int(record.get("user_id") or payload.get("user_id"))
        if chat_id is None or user_id is None:
            return
        event_time = int(record.get("event_time") or now)
        new_status = str(payload.get("new_status") or "")
        old_state = str(payload.get("old_state") or "")
        new_state = str(payload.get("new_state") or "")
        new_is_member = payload.get("new_is_member")
        if not isinstance(new_is_member, bool):
            new_is_member = _member_presence(new_status, None) == "present"
        if new_status == "restricted" and new_state == "unknown":
            new_is_member = None
        await _persist_membership_payload(
            db, payload, status=new_status, is_member=new_is_member)
        # Preserve admin-authored restriction changes through the same path.
        actor_id = _int(payload.get("actor_id"))
        if actor_id is not None and actor_id != user_id \
                and actor_id != _int(_RUNTIME.get("bot_user_id")):
            try:
                from types import SimpleNamespace
                from services import moderation_deferred
                old_member = SimpleNamespace(
                    status=str(payload.get("old_status") or ""),
                    is_member=payload.get("old_is_member"),
                    user=SimpleNamespace(id=user_id))
                new_member = SimpleNamespace(
                    status=new_status, is_member=new_is_member,
                    user=SimpleNamespace(id=user_id))
                await moderation_deferred.observe_external_admin_change(
                    db, chat_id=chat_id, user_id=user_id,
                    actor_user_id=actor_id, old_member=old_member,
                    new_member=new_member, actor_source="telegram_admin",
                    bot=_RUNTIME.get("bot"), now=event_time)
            except Exception as exc:
                logger.warning("[event-ingress] admin change observation "
                               "failed", exc_info=True)
                raise RuntimeError("admin_change_observation_failed") from exc
            try:
                from services.shop_vote_lifecycle import (
                    resume_deferred_moderation_continuations,
                )
                await resume_deferred_moderation_continuations(db)
            except Exception:
                logger.warning("[event-ingress] deferred continuation resume "
                               "failed", exc_info=True)
        if old_state == "absent" and new_state == "present":
            from handlers.shop_votes import get_shop_lifecycle
            lifecycle = get_shop_lifecycle()
            if lifecycle is not None:
                await lifecycle.record_member_join(
                    chat_id=chat_id, user_id=user_id, at=event_time)
            await _trigger_presence(
                db, chat_id=chat_id, user_id=user_id,
                event_key=f"join:{chat_id}:{user_id}:{event_time}",
                now=event_time)
        return
    if event_type == "chat_join_request":
        chat_id = _int(record.get("chat_id") or payload.get("chat_id"))
        user_id = _int(record.get("user_id") or payload.get("user_id"))
        if chat_id is None or user_id is None:
            return
        event_time = int(record.get("event_time") or now)
        from services import participant_directory as pdir
        user = _payload_user(payload)
        if user is not None:
            try:
                await db.upsert_tg_identity(
                    int(user.id),
                    username=str(getattr(user, "username", "") or ""),
                    first_name=str(getattr(user, "first_name", "") or ""),
                    last_name=str(getattr(user, "last_name", "") or ""),
                    is_bot=bool(getattr(user, "is_bot", False)),
                    source=pdir.SOURCE_BOT_EVENT, confidence=0.95,
                    now=event_time)
            except Exception as exc:
                raise RuntimeError("identity_persist_failed") from exc
        await _trigger_presence(
            db, chat_id=chat_id, user_id=user_id,
            event_key=f"joinreq:{chat_id}:{user_id}:{event_time}",
            now=event_time)
        return


async def drain_pending(db, *, now: int | None = None,
                        limit: int | None = None) -> int:
    """Drain registered facts in ingress order and mark each processed."""
    global _DRAIN_LOCK
    if db is None:
        return 0
    await ensure_schema(db)
    if _DRAIN_LOCK is None:
        _DRAIN_LOCK = asyncio.Lock()
    if _DRAIN_LOCK.locked():
        return 0
    processed = 0
    async with _DRAIN_LOCK:
        while True:
            sql = ("SELECT * FROM %s WHERE state='pending' "
                   "ORDER BY ingress_seq ASC" % EVENT_INGRESS_TABLE)
            params: tuple = ()
            if limit is not None:
                sql += " LIMIT ?"
                params = (max(1, int(limit)),)
            conn = _conn_of(db)
            if conn is None:
                break
            try:
                cursor = await conn.execute(sql, params)
                rows = list(await cursor.fetchall())
            except Exception:
                break
            if not rows:
                break
            for row in rows:
                record = {
                    "ingress_seq": _int(_row_get(row, "ingress_seq", 0)),
                    "update_id": _int(_row_get(row, "update_id", 1)),
                    "event_key": str(_row_get(row, "event_key", 2) or ""),
                    "event_type": str(_row_get(row, "event_type", 3) or ""),
                    "chat_id": _int(_row_get(row, "chat_id", 4)),
                    "user_id": _int(_row_get(row, "user_id", 5)),
                    "message_id": _int(_row_get(row, "message_id", 6)),
                    "event_time": _int(_row_get(row, "event_time", 7)) or 0,
                    "payload": json.loads(
                        str(_row_get(row, "payload_json", 8) or "{}")),
                }
                moment = int(now if now is not None
                             else record["event_time"] or time.time())
                try:
                    await _process_record(db, record, now=moment)
                except Exception as exc:
                    logger.warning(
                        "[event-ingress] processing failed | seq=%s | "
                        "type=%s | error=%s", record["ingress_seq"],
                        record["event_type"], type(exc).__name__)
                    async def _fail(c, seq=record["ingress_seq"],
                                    err=type(exc).__name__):
                        await c.execute(
                            "UPDATE %s SET attempts=attempts+1, last_error=? "
                            "WHERE ingress_seq=? AND state='pending'" %
                            EVENT_INGRESS_TABLE,
                            (str(err)[:120], int(seq)))
                    try:
                        await _write(db, _fail, op_name="event_ingress_error")
                    except Exception:
                        pass
                    # Preserve order: never skip a failed fact to process a
                    # newer one for the same stream.
                    return processed
                async def _done(c, seq=record["ingress_seq"]):
                    await c.execute(
                        "UPDATE %s SET state='processed', processed_at=?, "
                        "last_error='' WHERE ingress_seq=? "
                        "AND state='pending'" % EVENT_INGRESS_TABLE,
                        (int(time.time()), int(seq)))
                await _write(db, _done, op_name="event_ingress_done")
                processed += 1
            if limit is not None and processed >= int(limit):
                break
    return processed


async def pending_count(db) -> int:
    conn = _conn_of(db)
    if conn is None:
        return 0
    try:
        await ensure_schema(db)
        cursor = await conn.execute(
            "SELECT COUNT(*) FROM %s WHERE state='pending'" %
            EVENT_INGRESS_TABLE)
        row = await cursor.fetchone()
        return int((row[0] if row is not None else 0) or 0)
    except Exception:
        return 0


def configure(*, db, llm=None, bot=None,
              bot_user_id: int | None = None) -> None:
    _RUNTIME["configured"] = True
    _RUNTIME["db"] = db
    _RUNTIME["llm"] = llm
    _RUNTIME["bot"] = bot
    _RUNTIME["bot_user_id"] = bot_user_id


def configured() -> bool:
    return bool(_RUNTIME.get("configured"))


def is_gate_critical(update) -> bool:
    if not configured():
        return False
    event_type = str(getattr(update, "event_type", "") or "")
    if not event_type:
        if getattr(update, "message", None) is not None:
            event_type = "message"
        elif getattr(update, "chat_member", None) is not None:
            event_type = "chat_member"
        elif getattr(update, "chat_join_request", None) is not None:
            event_type = "chat_join_request"
    return event_type in ("message", "chat_member", "chat_join_request")


def _schedule_drain() -> None:
    if not configured():
        return
    task = _RUNTIME.get("drain_task")
    if task is not None and not task.done():
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return

    async def _run():
        try:
            await drain_pending(_RUNTIME.get("db"))
        except Exception:
            logger.warning("[event-ingress] background drain failed",
                           exc_info=True)
    _RUNTIME["drain_task"] = loop.create_task(
        _run(), name="event-ingress-drain")


async def update_ingress_middleware(handler, event, data):
    """Outer update middleware: persist minimal fact, confirm gate, then go on."""
    update_id = _int(getattr(event, "update_id", None))
    if not configured() or update_id is None:
        return await handler(event, data)
    ok = False
    try:
        ok = await register_update(_RUNTIME.get("db"), event)
    except Exception:
        logger.warning("[event-ingress] durable register failed | update=%s",
                       update_id, exc_info=True)
        ok = False
    try:
        from services import telegram_update_gate as gate
        gate.confirm(update_id, ok=ok)
    except Exception:
        pass
    if not ok:
        raise RuntimeError(
            f"telegram update {update_id} was not durably registered")
    if is_gate_critical(event):
        _schedule_drain()
    return await handler(event, data)


__all__ = [
    "EVENT_INGRESS_TABLE", "configure", "configured", "drain_pending",
    "ensure_schema", "is_gate_critical", "pending_count", "register_update",
    "update_ingress_middleware",
]
