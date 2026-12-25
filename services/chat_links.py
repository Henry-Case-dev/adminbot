"""Explicit directional links between chats (opt-in shared context).

Presence of the bot in two chats never links them.  A link is created through
the existing access-control/admin boundary for an exact source -> target
direction with separate permissions for reading, event observation, analysis,
result transfer, publishing the original and moderation.  Revocation/expiry
stops dependent actions immediately; reverse and transitive directions are
never implied.
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from typing import Any, Mapping

logger = logging.getLogger(__name__)

# Bounded Telegram admin probe: link list/create/revoke must not hang when the
# Bot API is slow or unreachable; failure stays fail-closed (False).
TELEGRAM_ADMIN_CHECK_TIMEOUT_SECONDS = 4.0

CHAT_LINKS_TABLE = "chat_context_links"
_LINKS_DDL = """
CREATE TABLE IF NOT EXISTS chat_context_links (
    link_id          TEXT PRIMARY KEY,
    source_chat_id   INTEGER NOT NULL,
    target_chat_id   INTEGER NOT NULL,
    permissions_json TEXT NOT NULL DEFAULT '{}',
    topics_json      TEXT NOT NULL DEFAULT '[]',
    initiators_json  TEXT NOT NULL DEFAULT '[]',
    data_classes_json TEXT NOT NULL DEFAULT '[]',
    actions_json     TEXT NOT NULL DEFAULT '[]',
    created_by       INTEGER NOT NULL,
    created_at       INTEGER NOT NULL,
    expires_at       INTEGER,
    revoked_at       INTEGER,
    revoked_by       INTEGER,
    revoke_reason    TEXT NOT NULL DEFAULT ''
)
"""
_LINKS_INDEXES = (
    "CREATE INDEX IF NOT EXISTS idx_chat_links_direction "
    "ON chat_context_links(source_chat_id, target_chat_id, revoked_at)",
)
_PERMISSIONS = frozenset({
    "read", "observe", "analyze", "transfer", "publish_original",
    "moderate", "publish_result",
})
_ACTIONS = frozenset({
    "read", "observe", "analyze", "transfer", "publish_original",
    "publish_result", "moderate",
})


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
        raise RuntimeError("chat_links_store_unavailable")
    result = await fn(conn)
    if hasattr(conn, "commit"):
        await conn.commit()
    return result


#: Explicit tool -> link action declarations for cross-chat arguments.  A tool
#: absent here is not allowed to target another chat even with a grant; the
#: link is always an additional server-side requirement.
TOOL_LINK_ACTIONS: dict[str, str] = {
    "send_message": "transfer",
    "send_media": "transfer",
    "shop_service_request": "moderate",
}
LINKED_CHAT_OPERATIONS: dict[str, tuple[str, str]] = {
    "read_recent": ("read", "text"),
    "observe_events": ("observe", "metadata"),
    "analyze": ("analyze", "text"),
    "transfer_text": ("transfer", "text"),
    "publish_result": ("publish_result", "text"),
    "transfer_media": ("transfer", "media"),
}


def required_link_action(tool_name: str, arguments: Mapping | None = None
                         ) -> tuple[str, str, str]:
    """Return ``(action, data_class_default, error)`` for one foreign call."""
    name = str(tool_name or "")
    args = arguments if isinstance(arguments, Mapping) else {}
    if name == "linked_chat":
        operation = str(args.get("operation") or "").strip().lower()
        entry = LINKED_CHAT_OPERATIONS.get(operation)
        if entry is None:
            return "", "", "unknown_link_operation"
        action, default_class = entry
        if operation == "transfer_media" and bool(args.get("preserve_original")):
            action = "publish_original"
        return action, default_class, ""
    action = TOOL_LINK_ACTIONS.get(name, "")
    if not action:
        return "", "", "cross_chat_tool_unsupported"
    default_class = "media" if name == "send_media" else "text"
    return action, default_class, ""


async def authorize_tool_call(db, *, source_chat_id: int, tool_name: str,
                              arguments: Mapping | None, user_id: int | None,
                              bot=None) -> tuple[bool, str, dict | None,
                                                 str, str, int | None]:
    """Authorize a foreign ``target_chat_id`` argument for one tool call.

    Returns ``(ok, reason, link, action, data_class, topic_id)``.  The current
    chat is the implicit source; A->A is local and needs no link.  Any foreign
    target requires an explicit active directional link with matching action,
    initiator, topic/data class scope and a live bot in the target chat.
    """
    args = arguments if isinstance(arguments, Mapping) else {}
    target_raw = args.get("target_chat_id")
    if target_raw is None:
        return True, "", None, "", "", None
    target = _int(target_raw)
    source = _int(source_chat_id)
    if target is None or target == 0:
        return False, "invalid_target_chat", None, "", "", None
    if source is not None and target == source:
        return True, "", None, "", "", None
    action, default_class, err = required_link_action(tool_name, args)
    if err:
        return False, err, None, "", "", None
    data_class = str(args.get("data_class") or default_class or "").strip()
    topic_id = _int(args.get("topic_id") or args.get("thread_id")
                    or args.get("message_thread_id"))
    if source is None:
        return False, "source_chat_missing", None, action, data_class, topic_id
    ok, reason, link = await authorize(
        db, source_chat_id=source, target_chat_id=target, action=action,
        user_id=user_id, topic_id=topic_id, data_class=data_class)
    if not ok:
        return False, reason, link, action, data_class, topic_id
    bot_ok, bot_reason = await bot_is_member(bot, target)
    if not bot_ok:
        return (False, bot_reason or "bot_not_in_target_chat", link, action,
                data_class, topic_id)
    return True, "", link, action, data_class, topic_id


async def ensure_schema(db) -> None:
    async def op(conn):
        await conn.execute(_LINKS_DDL)
        for stmt in _LINKS_INDEXES:
            await conn.execute(stmt)
        return True
    try:
        await _write(db, op, op_name="chat_links_schema")
    except Exception:
        logger.warning("[chat-links] schema unavailable", exc_info=True)


def _row_get(row, key, index=0):
    try:
        return row[key]
    except Exception:
        try:
            return row[index]
        except Exception:
            return getattr(row, key, None)


def _int(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _json_list(value) -> list:
    if value is None:
        return []
    if isinstance(value, (str, int, float)) and not isinstance(value, bool):
        return [value]
    return list(value)


def _from_row(row) -> dict:
    def _load(name):
        try:
            return json.loads(_row_get(row, name, 0) or "[]")
        except Exception:
            return []
    data = {
        "link_id": str(_row_get(row, "link_id", 0) or ""),
        "source_chat_id": _int(_row_get(row, "source_chat_id", 1)),
        "target_chat_id": _int(_row_get(row, "target_chat_id", 2)),
    }
    try:
        perms = json.loads(_row_get(row, "permissions_json", 3) or "{}")
    except Exception:
        perms = {}
    data["permissions"] = {str(k): bool(v) for k, v in perms.items()
                           if isinstance(v, bool)}
    for key, pos in (("topics", 4), ("initiators", 5),
                     ("data_classes", 6), ("actions", 7)):
        raw = _row_get(row, key + "_json", pos)
        try:
            data[key] = json.loads(raw or "[]")
        except Exception:
            data[key] = []
    data["created_by"] = _int(_row_get(row, "created_by", 8))
    data["created_at"] = _int(_row_get(row, "created_at", 9)) or 0
    data["expires_at"] = _int(_row_get(row, "expires_at", 10))
    data["revoked_at"] = _int(_row_get(row, "revoked_at", 11))
    data["revoked_by"] = _int(_row_get(row, "revoked_by", 12))
    data["revoke_reason"] = str(_row_get(row, "revoke_reason", 13) or "")
    return data


async def is_chat_admin(bot, chat_id: int, user_id: int) -> bool:
    if bot is None:
        return False
    try:
        member = await asyncio.wait_for(
            bot.get_chat_member(chat_id=int(chat_id),
                                user_id=int(user_id)),
            timeout=TELEGRAM_ADMIN_CHECK_TIMEOUT_SECONDS)
    except Exception:
        return False
    status = getattr(member, "status", "")
    status = str(getattr(status, "value", status) or "")
    return status in ("administrator", "creator")


async def create_link(db, *, actor_user_id: int, source_chat_id: int,
                      target_chat_id: int, permissions: Mapping[str, bool],
                      topics=None, initiators=None, data_classes=None,
                      actions=None, expires_at: int | None = None, bot=None,
                      now: int | None = None
                      ) -> tuple[dict | None, str]:
    """Create one explicit directional link or return a refusal reason.

    Both group administrators (within their own scope) must authorize the
    link; a normal participant or admin of only one side cannot link chats.
    Source and target are never inferred or made symmetric.
    """
    if _int(source_chat_id) is None or _int(target_chat_id) is None:
        return None, "chat_scope_invalid"
    source = int(source_chat_id)
    target = int(target_chat_id)
    if source == target:
        return None, "same_chat_not_a_link"
    if _int(actor_user_id) is None:
        return None, "actor_required"
    perms = {str(k): bool(v) for k, v in (permissions or {}).items()
             if str(k) in _PERMISSIONS}
    if not perms:
        return None, "permissions_required"
    if not await is_chat_admin(bot, source, int(actor_user_id)) \
            or not await is_chat_admin(bot, target, int(actor_user_id)):
        return None, "both_chat_admins_required"
    expires = _int(expires_at)
    if expires_at is not None and (expires is None or expires <= 0):
        return None, "expires_invalid"
    moment = int(now if now is not None else time.time())
    if expires is not None and expires <= moment:
        return None, "expires_in_past"
    link_id = "cl1_" + uuid.uuid4().hex
    topics_list = [_int(item) for item in _json_list(topics)
                   if _int(item) is not None]
    initiators_list = [_int(item) for item in _json_list(initiators)
                       if _int(item) is not None]
    data_classes_list = [str(item).strip() for item in _json_list(data_classes)
                         if str(item).strip()]
    actions_list = [str(item).strip() for item in _json_list(actions)
                    if str(item).strip() in _ACTIONS]
    if actions_list and not set(actions_list).issubset(set(perms)):
        # Explicit action list may not exceed granted permissions.
        actions_list = [a for a in actions_list if perms.get(a)]
    else:
        actions_list = list(perms.keys()) if not actions_list else actions_list

    async def op(conn):
        await conn.execute(_LINKS_DDL)
        await conn.execute(
            "INSERT INTO %s (link_id, source_chat_id, target_chat_id, "
            "permissions_json, topics_json, initiators_json, data_classes_json, "
            "actions_json, created_by, created_at, expires_at, revoked_at, "
            "revoked_by, revoke_reason) VALUES (?,?,?,?,?,?,?,?,?,?,?,NULL,"
            "NULL,'')" % CHAT_LINKS_TABLE,
            (link_id, source, target, json.dumps(perms, sort_keys=True),
             json.dumps(topics_list), json.dumps(initiators_list),
             json.dumps(data_classes_list), json.dumps(actions_list),
             int(actor_user_id), moment, expires))
        return True
    try:
        await _write(db, op, op_name="chat_link_create")
    except Exception:
        return None, "link_store_unavailable"
    link = await get_link(db, link_id)
    return link, "" if link is not None else "link_store_unavailable"


async def get_link(db, link_id: str, *, include_revoked: bool = True
                   ) -> dict | None:
    conn = _conn_of(db)
    if conn is None:
        return None
    try:
        cursor = await conn.execute(
            "SELECT * FROM %s WHERE link_id=?" % CHAT_LINKS_TABLE,
            (str(link_id),))
        row = await cursor.fetchone()
    except Exception:
        return None
    if row is None:
        return None
    link = _from_row(row)
    if not include_revoked and link["revoked_at"] is not None:
        return None
    return link


async def authorize(db, *, source_chat_id: int, target_chat_id: int,
                    action: str, user_id: int | None = None,
                    topic_id: int | None = None, data_class: str = "",
                    now: int | None = None
                    ) -> tuple[bool, str, dict | None]:
    """Check one exact directed action against active links; fail closed."""
    action = str(action or "").strip().lower()
    if action not in _ACTIONS:
        return False, "unknown_link_action", None
    await ensure_schema(db)
    conn = _conn_of(db)
    if conn is None:
        return False, "link_store_unavailable", None
    moment = int(now if now is not None else time.time())
    try:
        cursor = await conn.execute(
            "SELECT * FROM %s WHERE source_chat_id=? AND target_chat_id=? "
            "AND revoked_at IS NULL ORDER BY created_at ASC" % CHAT_LINKS_TABLE,
            (int(source_chat_id), int(target_chat_id)))
        rows = list(await cursor.fetchall())
    except Exception:
        return False, "link_store_unavailable", None
    last_reason = "no_link"
    for row in rows:
        link = _from_row(row)
        perms = link.get("permissions") or {}
        if not perms.get(action):
            last_reason = "action_not_linked"
            continue
        actions = link.get("actions") or []
        if actions and action not in actions:
            last_reason = "action_not_linked"
            continue
        expires = link.get("expires_at")
        if expires is not None and int(expires) <= moment:
            last_reason = "link_expired"
            continue
        initiators = link.get("initiators") or []
        if initiators and (user_id is None
                           or int(user_id) not in {int(i) for i in initiators}):
            last_reason = "initiator_not_allowed"
            continue
        topics = link.get("topics") or []
        if topics and (topic_id is None
                       or int(topic_id) not in {int(t) for t in topics}):
            last_reason = "topic_not_allowed"
            continue
        classes = link.get("data_classes") or []
        if classes and (not str(data_class or "").strip()
                        or str(data_class) not in {str(c) for c in classes}):
            last_reason = "data_class_not_allowed"
            continue
        return True, "", link
    return False, last_reason, None


async def revoke_link(db, link_id: str, *, actor_user_id: int,
                      reason: str = "", now: int | None = None) -> bool:
    moment = int(now if now is not None else time.time())
    conn = _conn_of(db)
    if conn is None:
        return False
    link = await get_link(db, link_id)
    if link is None or link.get("revoked_at") is not None:
        return False

    async def op(c):
        cursor = await c.execute(
            "UPDATE %s SET revoked_at=?, revoked_by=?, revoke_reason=? "
            "WHERE link_id=? AND revoked_at IS NULL" % CHAT_LINKS_TABLE,
            (moment, int(actor_user_id), str(reason)[:200], str(link_id)))
        changed = int(cursor.rowcount or 0) > 0
        if changed:
            try:
                await c.execute(
                    "UPDATE action_goal_continuations SET state='cancelled', "
                    "last_error='link:link_revoked', updated_at=? "
                    "WHERE link_id=? AND state IN ('waiting','resuming')",
                    (moment, str(link_id)))
            except Exception:
                pass
        return changed
    try:
        return bool(await _write(db, op, op_name="chat_link_revoke"))
    except Exception:
        return False


async def list_links(db, *, chat_id: int, include_revoked: bool = False,
                     accessible_chat_ids: set[int] | None = None
                     ) -> list[dict]:
    """Links visible to one chat; inaccessible chat ids never leak."""
    conn = _conn_of(db)
    if conn is None:
        return []
    try:
        cursor = await conn.execute(
            "SELECT * FROM %s WHERE source_chat_id=? OR target_chat_id=? "
            "ORDER BY created_at ASC" % CHAT_LINKS_TABLE,
            (int(chat_id), int(chat_id)))
        rows = list(await cursor.fetchall())
    except Exception:
        return []
    out = []
    for row in rows:
        link = _from_row(row)
        if not include_revoked and link.get("revoked_at") is not None:
            continue
        if accessible_chat_ids is not None and (
                link["source_chat_id"] not in accessible_chat_ids
                or link["target_chat_id"] not in accessible_chat_ids):
            continue
        out.append(link)
    return out


async def require_dependent_link(db, *, link_id: str, source_chat_id: int,
                                 target_chat_id: int, action: str,
                                 user_id: int | None = None,
                                 topic_id: int | None = None,
                                 data_class: str = "",
                                 now: int | None = None
                                 ) -> tuple[bool, str]:
    link = await get_link(db, link_id)
    if link is None:
        return False, "link_missing"
    if link.get("revoked_at") is not None:
        return False, "link_revoked"
    if int(link["source_chat_id"]) != int(source_chat_id) \
            or int(link["target_chat_id"]) != int(target_chat_id):
        return False, "link_direction_mismatch"
    ok, reason, _active = await authorize(
        db, source_chat_id=source_chat_id, target_chat_id=target_chat_id,
        action=action, user_id=user_id, topic_id=topic_id,
        data_class=data_class, now=now)
    return ok, reason


async def describe_link_consequences(db, link: dict) -> dict:
    """Read-only UI/status description incl. dependent actions and direction."""
    return {
        "link_id": link.get("link_id"),
        "direction": f"{link.get('source_chat_id')} -> "
                     f"{link.get('target_chat_id')}",
        "permissions": dict(link.get("permissions") or {}),
        "topics": list(link.get("topics") or []),
        "data_classes": list(link.get("data_classes") or []),
        "expires_at": link.get("expires_at"),
        "active": link.get("revoked_at") is None,
        "dependent_action": "revoking stops all future/queued/retrying "
                            "actions in this direction; independent tasks "
                            "and reverse/no-link chats remain untouched",
    }


async def list_all_links(db, *, include_revoked: bool = False,
                         accessible_chat_ids: set[int] | None = None
                         ) -> list[dict]:
    """All links for global management, filtered to accessible chats only."""
    await ensure_schema(db)
    conn = _conn_of(db)
    if conn is None:
        return []
    try:
        cursor = await conn.execute(
            "SELECT * FROM %s ORDER BY created_at ASC" % CHAT_LINKS_TABLE)
        rows = list(await cursor.fetchall())
    except Exception:
        return []
    out = []
    for row in rows:
        link = _from_row(row)
        if not include_revoked and link.get("revoked_at") is not None:
            continue
        if accessible_chat_ids is not None and (
                link["source_chat_id"] not in accessible_chat_ids
                or link["target_chat_id"] not in accessible_chat_ids):
            continue
        out.append(link)
    return out


async def list_link_dependents(db, link_id: str) -> list[dict]:
    """Dependent continuations/jobs bound to one link (read-only status)."""
    conn = _conn_of(db)
    if conn is None:
        return []
    try:
        cursor = await conn.execute(
            "SELECT continuation_id, chat_id, user_id, state, pending_tool, "
            "source_chat_id, target_chat_id, link_action, updated_at "
            "FROM action_goal_continuations WHERE link_id=? "
            "ORDER BY created_at ASC", (str(link_id),))
        rows = list(await cursor.fetchall())
    except Exception:
        return []
    out = []
    for row in rows:
        def g(key, idx):
            try:
                return row[key]
            except Exception:
                try:
                    return row[idx]
                except Exception:
                    return None
        out.append({
            "continuation_id": str(g("continuation_id", 0) or ""),
            "state": str(g("state", 3) or ""),
            "pending_tool": str(g("pending_tool", 4) or ""),
            "source_chat_id": _int(g("source_chat_id", 5)),
            "target_chat_id": _int(g("target_chat_id", 6)),
            "link_action": str(g("link_action", 7) or ""),
            "updated_at": _int(g("updated_at", 8)),
        })
    return out


async def bot_is_member(bot, chat_id: int) -> tuple[bool, str]:
    """Verify the bot still belongs to the target chat (fail closed if read
    is possible and fails; missing test seam method is not proof of access)."""
    if bot is None:
        return False, "bot_unavailable"
    getter = getattr(bot, "get_chat_member", None)
    if not callable(getter):
        return False, "bot_membership_unavailable"
    bot_id = _int(getattr(bot, "id", None))
    if bot_id is None:
        return False, "bot_unavailable"
    try:
        member = await getter(chat_id=int(chat_id), user_id=int(bot_id))
    except Exception:
        return False, "target_unavailable"
    if member is None:
        return False, "target_unavailable"
    status = getattr(member, "status", "")
    status = str(getattr(status, "value", status) or "")
    if status not in ("member", "administrator", "creator"):
        return False, "bot_not_in_target_chat"
    return True, ""


async def ensure_bot_target_access(bot, chat_id: int) -> tuple[bool, str]:
    return await bot_is_member(bot, chat_id)


__all__ = [
    "CHAT_LINKS_TABLE", "LINKED_CHAT_OPERATIONS", "TOOL_LINK_ACTIONS",
    "authorize", "authorize_tool_call", "bot_is_member", "create_link",
    "describe_link_consequences", "ensure_bot_target_access", "ensure_schema",
    "get_link", "is_chat_admin", "list_all_links", "list_link_dependents",
    "list_links",
    "require_dependent_link", "required_link_action", "revoke_link",
]
