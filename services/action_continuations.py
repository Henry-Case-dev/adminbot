"""Durable continuation of a composite goal across a lawful checkout/pause.

A multi-step plan may contain a protected action that opens the canonical
shop/vote flow.  The plan's remaining steps are persisted here, paused until
the confirmed action result arrives, and resumed through the same ToolRouter
and typed outputs.  This is a continuation of the existing executor, not a
second planner or scheduler.

A continuation belongs to one concrete checkout (and later its concrete
order).  Chat+buyer identity alone is never a resumption target: two orders of
the same buyer in the same chat must never run each other's follow-up steps.
"""
from __future__ import annotations

import json
import logging
import time
import uuid
from typing import Any, Mapping

logger = logging.getLogger(__name__)

CONTINUATIONS_TABLE = "action_goal_continuations"
_DDL = """
CREATE TABLE IF NOT EXISTS action_goal_continuations (
    continuation_id TEXT PRIMARY KEY,
    chat_id         INTEGER NOT NULL,
    user_id         INTEGER NOT NULL,
    thread_id       INTEGER,
    goal_text       TEXT NOT NULL DEFAULT '',
    pending_tool    TEXT NOT NULL DEFAULT '',
    service_id      TEXT NOT NULL DEFAULT '',
    order_id        TEXT NOT NULL DEFAULT '',
    remaining_json  TEXT NOT NULL DEFAULT '[]',
    results_json    TEXT NOT NULL DEFAULT '{}',
    action_result_json TEXT NOT NULL DEFAULT '{}',
    link_id         TEXT NOT NULL DEFAULT '',
    link_action     TEXT NOT NULL DEFAULT '',
    source_chat_id  INTEGER,
    target_chat_id  INTEGER,
    data_class      TEXT NOT NULL DEFAULT '',
    state           TEXT NOT NULL DEFAULT 'waiting',
    last_error      TEXT NOT NULL DEFAULT '',
    created_at      INTEGER NOT NULL,
    updated_at      INTEGER NOT NULL,
    checkout_kind   TEXT NOT NULL DEFAULT '',
    checkout_id     TEXT NOT NULL DEFAULT '',
    checkout_revision INTEGER,
    checkout_chat_id INTEGER,
    checkout_action TEXT NOT NULL DEFAULT '',
    order_intent_id TEXT NOT NULL DEFAULT '',
    claim_token     TEXT NOT NULL DEFAULT '',
    executed_json   TEXT NOT NULL DEFAULT '[]',
    inflight_json   TEXT NOT NULL DEFAULT '',
    link_topic_id   INTEGER,
    forum_topic_id  INTEGER
)
"""

_NEW_COLUMNS = (
    ("checkout_kind", "TEXT NOT NULL DEFAULT ''"),
    ("checkout_id", "TEXT NOT NULL DEFAULT ''"),
    ("checkout_revision", "INTEGER"),
    ("checkout_chat_id", "INTEGER"),
    ("checkout_action", "TEXT NOT NULL DEFAULT ''"),
    ("order_intent_id", "TEXT NOT NULL DEFAULT ''"),
    ("claim_token", "TEXT NOT NULL DEFAULT ''"),
    ("executed_json", "TEXT NOT NULL DEFAULT '[]'"),
    ("inflight_json", "TEXT NOT NULL DEFAULT ''"),
    ("link_topic_id", "INTEGER"),
    ("forum_topic_id", "INTEGER"),
)

#: Process-local liveness of claimed continuations.  Durable state + token
#: remain authoritative; this set only distinguishes a live same-process
#: resume from an abandoned row left by a process restart.
_ACTIVE_CLAIMS: set[str] = set()

_ACTION_SUCCESS = frozenset({
    "success", "ok", "confirmed", "done", "executed", "completed", "applied",
    "handled",
})
_ACTION_FAILED = frozenset({
    "error", "failed", "failure", "delivery_unknown", "timeout", "unknown",
    "empty", "skipped", "unavailable", "not_found",
})
_ACTION_CANCELLED = frozenset({
    "cancelled", "canceled", "refused", "denied", "rejected",
})
_ACTION_PENDING = frozenset({"pending", "waiting", "processing", "in_progress"})
_UNSET = object()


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
        raise RuntimeError("continuation_store_unavailable")
    result = await fn(conn)
    if hasattr(conn, "commit"):
        await conn.commit()
    return result


def _json_load(value, default):
    try:
        parsed = json.loads(value or "")
    except Exception:
        return default
    return parsed if isinstance(parsed, type(default)) else default


def _row(row) -> dict:
    def get(name, index):
        try:
            return row[name]
        except Exception:
            if index is None:
                return None
            try:
                return row[index]
            except Exception:
                return None

    remaining = _json_load(get("remaining_json", 8) or "[]", [])
    results = _json_load(get("results_json", 9) or "{}", {})
    action_result = _json_load(get("action_result_json", 10) or "{}", {})
    executed = _json_load(get("executed_json", None) or "[]", [])
    inflight_raw = get("inflight_json", None)
    inflight = _json_load(inflight_raw or "{}", {})
    try:
        checkout_revision = get("checkout_revision", None)
        checkout_revision = (int(checkout_revision)
                             if checkout_revision is not None else None)
    except (TypeError, ValueError):
        checkout_revision = None
    try:
        checkout_chat_id = get("checkout_chat_id", None)
        checkout_chat_id = (int(checkout_chat_id)
                            if checkout_chat_id is not None else None)
    except (TypeError, ValueError):
        checkout_chat_id = None
    try:
        link_topic_id = get("link_topic_id", None)
        link_topic_id = (int(link_topic_id)
                         if link_topic_id is not None else None)
    except (TypeError, ValueError):
        link_topic_id = None
    return {
        "continuation_id": str(get("continuation_id", 0) or ""),
        "chat_id": int(get("chat_id", 1) or 0),
        "user_id": int(get("user_id", 2) or 0),
        "thread_id": get("thread_id", 3),
        "goal_text": str(get("goal_text", 4) or ""),
        "pending_tool": str(get("pending_tool", 5) or ""),
        "service_id": str(get("service_id", 6) or ""),
        "order_id": str(get("order_id", 7) or ""),
        "remaining_steps": remaining if isinstance(remaining, list) else [],
        "results": results if isinstance(results, dict) else {},
        "action_result": action_result if isinstance(action_result, dict)
        else {},
        "link_id": str(get("link_id", 15) or ""),
        "link_action": str(get("link_action", 16) or ""),
        "source_chat_id": get("source_chat_id", 17),
        "target_chat_id": get("target_chat_id", 18),
        "data_class": str(get("data_class", 19) or ""),
        "link_topic_id": link_topic_id,
        "forum_topic_id": get("forum_topic_id", None),
        "state": str(get("state", 11) or ""),
        "last_error": str(get("last_error", 12) or ""),
        "created_at": int(get("created_at", 13) or 0),
        "updated_at": int(get("updated_at", 14) or 0),
        "checkout_kind": str(get("checkout_kind", None) or ""),
        "checkout_id": str(get("checkout_id", None) or ""),
        "checkout_revision": checkout_revision,
        "checkout_chat_id": checkout_chat_id,
        "checkout_action": str(get("checkout_action", None) or ""),
        "order_intent_id": str(get("order_intent_id", None) or ""),
        "claim_token": str(get("claim_token", None) or ""),
        "executed": executed if isinstance(executed, list) else [],
        "inflight": inflight if isinstance(inflight, dict) else {},
    }


async def _ensure_columns(conn) -> None:
    await conn.execute(_DDL)
    try:
        cursor = await conn.execute("PRAGMA table_info(%s)" % CONTINUATIONS_TABLE)
        existing = {str(r[1]) for r in await cursor.fetchall()}
        for name, ddl in _NEW_COLUMNS:
            if name not in existing:
                await conn.execute(
                    "ALTER TABLE %s ADD COLUMN %s %s" % (
                        CONTINUATIONS_TABLE, name, ddl))
    except Exception:
        pass


async def _ensure_schema(db) -> None:
    if db is None:
        return
    try:
        await _write(db, _ensure_columns, op_name="continuation_schema")
    except Exception:
        logger.warning("[continuation] schema ensure failed", exc_info=True)


async def register_continuation(db, *, chat_id: int, user_id: int,
                                remaining_steps, goal_text: str = "",
                                pending_tool: str = "", service_id: str = "",
                                order_id: str = "", results: Mapping | None = None,
                                thread_id: int | None = None,
                                link_id: str = "", link_action: str = "",
                                source_chat_id: int | None = None,
                                target_chat_id: int | None = None,
                                data_class: str = "",
                                link_topic_id: int | None = None,
                                forum_topic_id: int | None = None,
                                order_intent_id: str = "",
                                checkout_kind: str = "",
                                checkout_id: str = "",
                                checkout_revision: int | None = None,
                                checkout_chat_id: int | None = None,
                                checkout_action: str = "",
                                now: int | None = None) -> str:
    if db is None or not remaining_steps:
        return ""
    moment = int(now if now is not None else time.time())
    cid = "gc1_" + uuid.uuid4().hex
    steps_json = json.dumps(list(remaining_steps), ensure_ascii=False,
                            sort_keys=True)
    results_json = json.dumps(dict(results or {}), ensure_ascii=False,
                              sort_keys=True)

    async def op(conn):
        await _ensure_columns(conn)
        await conn.execute(
            "INSERT INTO %s (continuation_id, chat_id, user_id, thread_id, "
            "goal_text, pending_tool, service_id, order_id, remaining_json, "
            "results_json, action_result_json, link_id, link_action, "
            "source_chat_id, target_chat_id, data_class, state, last_error, "
            "created_at, updated_at, checkout_kind, checkout_id, "
            "checkout_revision, checkout_chat_id, checkout_action, "
            "order_intent_id, claim_token, executed_json, inflight_json, "
            "link_topic_id, forum_topic_id) VALUES "
            "(?,?,?,?,?,?,?,?,?,?,'{}',?,?,?,?,?,'waiting','',?,?,"
            "?,?,?,?,?,?,'','[]','',?,?)" % CONTINUATIONS_TABLE,
            (cid, int(chat_id), int(user_id),
             int(thread_id) if thread_id else None, str(goal_text or ""),
             str(pending_tool or ""), str(service_id or ""),
             str(order_id or ""), steps_json, results_json,
             str(link_id or ""), str(link_action or ""),
             int(source_chat_id) if source_chat_id is not None else None,
             int(target_chat_id) if target_chat_id is not None else None,
             str(data_class or ""), moment, moment,
             str(checkout_kind or ""), str(checkout_id or ""),
             int(checkout_revision) if checkout_revision is not None else None,
             int(checkout_chat_id) if checkout_chat_id is not None else None,
             str(checkout_action or ""), str(order_intent_id or ""),
             int(link_topic_id) if link_topic_id is not None else None,
             int(forum_topic_id) if forum_topic_id is not None else None))
        return True
    try:
        await _write(db, op, op_name="continuation_register")
        return cid
    except Exception:
        logger.warning("[continuation] register failed", exc_info=True)
        return ""


async def _select_rows(db, *, chat_id: int, user_id: int,
                       order_id: str = "", order_checkout_id: str = "",
                       continuation_id: str = "",
                       states: tuple[str, ...] | None = None):
    """Select continuations by concrete target, never by chat+buyer alone."""
    if not continuation_id and not order_id and not order_checkout_id:
        return []
    conn = _conn_of(db)
    if conn is None:
        return []
    try:
        clauses = ["user_id=?"]
        params: list[Any] = [int(user_id)]
        if continuation_id:
            clauses.append("continuation_id=?")
            params.append(str(continuation_id))
        else:
            bind_parts: list[str] = []
            if order_id:
                bind_parts.append("(order_id <> '' AND order_id=?)")
                params.append(str(order_id))
                bind_parts.append(
                    "(order_id='' AND order_intent_id <> '' "
                    "AND order_intent_id=?)")
                params.append(str(order_id))
            if order_checkout_id:
                bind_parts.append(
                    "(order_id='' AND checkout_id <> '' AND checkout_id=?)")
                params.append(str(order_checkout_id))
            clauses.append("(" + " OR ".join(bind_parts) + ")")
        # The action belongs to the chat where its checkout/order lives.
        # A cross-chat continuation keeps chat_id=source for its own steps,
        # but is resumed by the order completed in its checkout chat.
        clauses.append(
            "((checkout_chat_id IS NOT NULL AND checkout_chat_id=?) "
            "OR (checkout_chat_id IS NULL AND ("
            "(chat_id=? AND (target_chat_id IS NULL "
            "OR target_chat_id=chat_id)) "
            "OR target_chat_id=?)))")
        params.extend([int(chat_id), int(chat_id), int(chat_id)])
        if states is not None:
            placeholders = ",".join("?" for _ in states)
            clauses.append("state IN (%s)" % placeholders)
            params.extend(states)
        sql = ("SELECT * FROM %s WHERE %s ORDER BY created_at ASC, "
               "continuation_id ASC" % (CONTINUATIONS_TABLE,
                                        " AND ".join(clauses)))
        cursor = await conn.execute(sql, tuple(params))
        return [_row(r) for r in await cursor.fetchall()]
    except Exception:
        return []


async def list_waiting(db, *, chat_id: int, user_id: int,
                       order_id: str = "", order_checkout_id: str = "",
                       continuation_id: str = "") -> list[dict]:
    """List waiting continuations for an explicit continuation/order target.

    A chat+buyer pair is not a target: without a concrete continuation or
    order binding there is no safe row to return.  Order targeting only
    matches the exact order or its durable checkout/order-intent identity;
    legacy unbound rows are never adopted by the nearest order.
    """
    await _ensure_schema(db)
    return await _select_rows(
        db, chat_id=chat_id, user_id=user_id, order_id=order_id,
        order_checkout_id=order_checkout_id,
        continuation_id=continuation_id, states=("waiting",))


async def list_pending_rows(db, *,
                            states: tuple[str, ...] = ("waiting",
                                                       "resuming")
                            ) -> list[dict]:
    """List non-terminal continuations for recovery scans only.

    These rows are never addressed by chat+buyer alone: callers resolve their
    concrete stored order/checkout identity before attempting a resume.
    """
    if db is None:
        return []
    # Read-only scan: a hot handler path (join/admin event) must not schedule
    # DDL writes under an external SQLite write lock. Continuation rows exist
    # only after register_continuation created the schema, so an absent table
    # simply means there is nothing pending.
    conn = _conn_of(db)
    if conn is None:
        return []
    try:
        values = tuple(str(state) for state in states)
        if not values:
            return []
        cursor = await conn.execute(
            "SELECT * FROM %s WHERE state IN (%s) ORDER BY created_at ASC, "
            "continuation_id ASC" % (CONTINUATIONS_TABLE,
                                     ",".join("?" for _ in values)),
            values)
        return [_row(r) for r in await cursor.fetchall()]
    except Exception:
        return []


async def _claim(db, row: dict, token: str, now: int, *,
                 bind_order_id: str = "") -> bool:
    cid = row["continuation_id"]
    state = row["state"]
    old_token = str(row.get("claim_token") or "")
    order_guard = "(order_id='' OR order_id=?)"
    order_params: tuple = (str(bind_order_id),) if bind_order_id else ("",)

    async def op(conn):
        if state == "waiting":
            sql = (
                "UPDATE %s SET state='resuming', claim_token=?, "
                "updated_at=?, last_error='', "
                "order_id=CASE WHEN order_id='' AND ?<>'' THEN ? "
                "ELSE order_id END WHERE continuation_id=? "
                "AND state='waiting' AND %s" % (
                    CONTINUATIONS_TABLE, order_guard))
            params = (token, int(now), str(bind_order_id or ""),
                      str(bind_order_id or ""), cid,
                      str(bind_order_id or ""))
            if not bind_order_id:
                params = (token, int(now), "", "", cid, "")
        else:
            sql = (
                "UPDATE %s SET state='resuming', claim_token=?, "
                "updated_at=?, last_error='', "
                "order_id=CASE WHEN order_id='' AND ?<>'' THEN ? "
                "ELSE order_id END WHERE continuation_id=? "
                "AND state='resuming' AND claim_token=? AND %s" % (
                    CONTINUATIONS_TABLE, order_guard))
            params = (token, int(now), str(bind_order_id or ""),
                      str(bind_order_id or ""), cid, old_token,
                      str(bind_order_id or ""))
            if not bind_order_id:
                params = (token, int(now), "", "", cid, old_token, "")
        cursor = await conn.execute(sql, tuple(params))
        return int(getattr(cursor, "rowcount", 0) or 0) > 0
    try:
        return bool(await _write(db, op, op_name="continuation_claim"))
    except Exception:
        logger.warning("[continuation] claim failed | id=%s", cid,
                       exc_info=True)
        return False


async def _update_claimed(db, cid: str, token: str, *, now: int,
                          state: str | None = None,
                          remaining: list | None = None,
                          results: Mapping | None = None,
                          executed: list | None = None,
                          action_result: Any = _UNSET,
                          error: str | None = None,
                          inflight: Any = _UNSET,
                          clear_claim: bool = False) -> bool:
    sets: list[str] = ["updated_at=?"]
    params: list[Any] = [int(now)]
    if state is not None:
        sets.append("state=?")
        params.append(str(state))
    if remaining is not None:
        sets.append("remaining_json=?")
        params.append(json.dumps(list(remaining), ensure_ascii=False,
                                 sort_keys=True))
    if results is not None:
        sets.append("results_json=?")
        params.append(json.dumps(dict(results), ensure_ascii=False,
                                 sort_keys=True))
    if executed is not None:
        sets.append("executed_json=?")
        params.append(json.dumps(list(executed), ensure_ascii=False,
                                 sort_keys=True))
    if action_result is not _UNSET:
        sets.append("action_result_json=?")
        params.append(json.dumps(dict(action_result or {}),
                                 ensure_ascii=False, sort_keys=True))
    if error is not None:
        sets.append("last_error=?")
        params.append(str(error)[:240])
    if inflight is not _UNSET:
        sets.append("inflight_json=?")
        if inflight in (None, {}, ""):
            params.append("")
        else:
            params.append(json.dumps(dict(inflight), ensure_ascii=False,
                                     sort_keys=True))
    if clear_claim:
        sets.append("claim_token=''")
    where = "continuation_id=? AND claim_token=? AND state='resuming'"
    params.extend([str(cid), str(token)])

    async def op(conn):
        cursor = await conn.execute(
            "UPDATE %s SET %s WHERE %s" % (CONTINUATIONS_TABLE,
                                           ", ".join(sets), where),
            tuple(params))
        return int(getattr(cursor, "rowcount", 0) or 0) > 0
    try:
        return bool(await _write(db, op, op_name="continuation_progress"))
    except Exception:
        logger.warning("[continuation] progress update failed | id=%s", cid,
                       exc_info=True)
        return False


async def cancel_for_checkout(db, *, checkout_id: str = "",
                              order_intent_id: str = "",
                              order_id: str = "",
                              reason: str = "checkout_cancelled",
                              now: int | None = None) -> int:
    """Cancel waiting continuations owned by one concrete checkout."""
    if db is None or not (checkout_id or order_intent_id or order_id):
        return 0
    moment = int(now if now is not None else time.time())
    parts: list[str] = []
    params: list[Any] = []
    if checkout_id:
        parts.append("checkout_id=?")
        params.append(str(checkout_id))
    if order_intent_id:
        parts.append("order_intent_id=?")
        params.append(str(order_intent_id))
    if order_id:
        parts.append("order_id=?")
        params.append(str(order_id))

    async def op(conn):
        await _ensure_columns(conn)
        cursor = await conn.execute(
            "UPDATE %s SET state='cancelled', last_error=?, updated_at=?, "
            "claim_token='', inflight_json='' WHERE state='waiting' AND (%s)"
            % (CONTINUATIONS_TABLE, " OR ".join(parts)),
            (str(reason)[:240], moment, *params))
        return int(getattr(cursor, "rowcount", 0) or 0)
    try:
        return int(await _write(db, op, op_name="continuation_cancel") or 0)
    except Exception:
        logger.warning("[continuation] cancel failed", exc_info=True)
        return 0


def _action_result_state(action_result) -> tuple[str, str]:
    """Classify the confirmed action result through the tool-result contract.

    Returns ``(status, reason)`` with status one of ``confirmed``, ``failed``,
    ``cancelled`` or ``pending``.
    """
    from services import tool_result as _tr

    if action_result is None:
        return "pending", "missing_action_result"
    payload: Mapping | None = None
    if isinstance(action_result, Mapping):
        payload = action_result
    else:
        raw = str(action_result or "").strip()
        info = _tr.classify_output("action", raw)
        if info.get("status") == _tr.STATUS_OK:
            data = info.get("data")
            if isinstance(data, Mapping):
                payload = data
            elif not raw:
                return "pending", "empty_action_result"
            else:
                return "confirmed", ""
        else:
            status = str(info.get("status") or "error")
            return ("cancelled" if status == _tr.STATUS_CANCELLED
                    else "failed"), str(info.get("error_code") or status)
    if payload is not None:
        status = str(payload.get("status") or "").strip().lower()
        reason = str(payload.get("reason") or payload.get("error") or "").strip()
        if status in _ACTION_CANCELLED:
            return "cancelled", reason or status
        if status in _ACTION_FAILED:
            return "failed", reason or status
        if status in _ACTION_PENDING:
            return "pending", reason or status
        if status in _ACTION_SUCCESS:
            text = (payload.get("text") or payload.get("ref")
                    or payload.get("order_id"))
            if status == "handled" and payload.get("error"):
                return "failed", reason or "action_error"
            if payload.get("error"):
                return "failed", reason or "action_error"
            if status in _ACTION_SUCCESS and text not in (None, ""):
                return "confirmed", ""
            if status in _ACTION_SUCCESS:
                # A confirmed action with no output fact is still confirmed;
                # dependent steps wait for the specific fact they bind to.
                if reason and reason in _ACTION_CANCELLED:
                    return "cancelled", reason
                if reason and reason in _ACTION_FAILED:
                    return "failed", reason
                return "confirmed", ""
        # No/unknown status: a concrete confirmed reference is success, an
        # explicit error/reason alone is failure, anything else waits.
        if payload.get("error"):
            return "failed", reason or "action_error"
        text = (payload.get("text") or payload.get("ref")
                or payload.get("order_id"))
        if text not in (None, ""):
            return "confirmed", ""
        if reason:
            return "failed", reason
        return "pending", "missing_action_result"
    return "pending", "missing_action_result"


def _action_result_text(action_result) -> str:
    if isinstance(action_result, Mapping):
        return str(action_result.get("text")
                   or action_result.get("ref")
                   or action_result.get("order_id") or "")
    if isinstance(action_result, str):
        try:
            parsed = json.loads(action_result)
        except Exception:
            parsed = None
        if isinstance(parsed, Mapping):
            return _action_result_text(parsed)
        return action_result
    return ""


def _declaration(name: str):
    try:
        from services import capability_catalog as _catalog
        return _catalog.declaration_for_tool(name)
    except Exception:
        return None


def _step_requires_delivery(name: str) -> bool:
    decl = _declaration(name)
    return bool(decl is not None and "delivery" in (
        getattr(decl, "output_types", ()) or ()))


def _step_idempotent(name: str) -> bool:
    """Whether a resumed/inflight step may be repeated after a crash.

    A capability declaration's ``idempotent`` flag is authoritative.  Unknown
    tools, missing declarations and any failure to read them fail closed
    (non-idempotent) so a restart never repeats an external effect blindly.
    """
    tool = str(name or "").strip()
    if not tool:
        return False
    try:
        from services import capability_catalog as _catalog
        decl = _catalog.declaration_for_tool(tool)
    except Exception:
        return False
    if decl is not None:
        try:
            return bool(getattr(decl, "idempotent", False))
        except Exception:
            return False
    try:
        from services import tool_result as _tr
        categories = getattr(_tr, "TOOL_CATEGORIES", None)
        if not isinstance(categories, Mapping) or tool not in categories:
            return False
        idempotent_categories = set(
            getattr(_tr, "IDEMPOTENT_CATEGORIES", ()) or ())
        return str(categories.get(tool)) in idempotent_categories
    except Exception:
        return False


def _classify_step_output(name: str, output, ctx, produced) -> tuple[bool, str, str]:
    """Standard tool-result parsing plus delivery confirmation."""
    from services import tool_result as _tr

    signal = _tr.take_signal(ctx)
    info = _tr.classify_output(name, output, signal=signal)
    status = str(info.get("status") or _tr.STATUS_ERROR)
    reason = str(info.get("error_code") or info.get("error_type") or "")
    payload = info.get("data")
    if isinstance(payload, Mapping):
        pstatus = str(payload.get("status") or "").strip().lower()
        if status == _tr.STATUS_OK and pstatus in (
                "delivery_unknown", "pending", "waiting"):
            status = pstatus
            reason = str(payload.get("reason") or pstatus)
        elif status == _tr.STATUS_OK and pstatus in (
                "error", "failed", "failure", "cancelled", "canceled",
                "refused", "denied", "rejected"):
            status = "cancelled" if pstatus in _ACTION_CANCELLED else "error"
            reason = str(payload.get("reason") or payload.get("error")
                         or pstatus)
    if status == _tr.STATUS_OK and _step_requires_delivery(name):
        delivered = False
        try:
            if produced is not None and getattr(produced, "messages", ()):
                delivered = True
        except Exception:
            delivered = False
        if isinstance(payload, Mapping):
            try:
                if int(payload.get("message_id") or 0) > 0:
                    delivered = True
            except (TypeError, ValueError):
                pass
        receipt = getattr(ctx, "action_delivery_receipt", None)
        if isinstance(receipt, Mapping):
            try:
                if int(receipt.get("tg_message_id") or 0) > 0:
                    delivered = True
            except (TypeError, ValueError):
                pass
        if not delivered:
            status = "delivery_unknown" if status == "delivery_unknown" \
                else "error"
            reason = "delivery_unconfirmed"
    return status == _tr.STATUS_OK, status, reason


def _canonical_checkout_action(value) -> str:
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    try:
        from services import shop_moderation_intent as _intent
        return str(_intent.canonical_checkout_action(raw) or raw)
    except Exception:
        return raw


def _checkout_bound(row: Mapping) -> bool:
    return bool(
        str(row.get("pending_tool") or "") == "shop_service_request"
        or row.get("checkout_kind")
        or row.get("checkout_id")
        or row.get("order_intent_id")
        or row.get("checkout_chat_id") is not None
        or row.get("checkout_action")
        or row.get("checkout_revision") is not None
        or row.get("order_id")
    )


async def _read_order_confirmation(db, order_id: str
                                   ) -> tuple[dict | None, str]:
    """Read the durable confirmed card revision/action of one order."""
    oid = str(order_id or "").strip()
    if not oid:
        return None, "order_missing"
    conn = _conn_of(db)
    if conn is None:
        return None, "order_store_unavailable"
    try:
        cursor = await conn.execute(
            "SELECT quote_json FROM shop_orders WHERE order_id=?", (oid,))
        row = await cursor.fetchone()
    except Exception:
        return None, "order_store_unavailable"
    if row is None:
        return None, "order_not_found"
    try:
        raw = row[0]
    except Exception:
        raw = None
    if not raw:
        return None, "quote_missing"
    try:
        payload = json.loads(raw)
    except Exception:
        return None, "quote_unreadable"
    terms = payload.get("terms") if isinstance(payload, Mapping) else None
    confirmation = (terms.get("checkout_confirmation")
                    if isinstance(terms, Mapping) else None)
    if not isinstance(confirmation, Mapping):
        return None, "confirmation_missing"
    try:
        revision = int(confirmation.get("revision"))
    except (TypeError, ValueError):
        return None, "confirmation_incomplete"
    action = _canonical_checkout_action(confirmation.get("action"))
    if not action:
        return None, "confirmation_incomplete"
    return {"revision": revision, "action": action, "order_id": oid}, ""


async def _verify_checkout_state(db, row: Mapping, *, order_id: str,
                                 confirmed_revision: int | None = None,
                                 confirmed_action: str = ""
                                 ) -> tuple[bool, str, str]:
    """Verify this continuation still belongs to the confirmed checkout card.

    Returns ``(ok, state, reason)``.  A mismatch or an unverifiable bound row
    is terminal: no follow-up external action may be dispatched for a checkout
    whose confirmed revision/action no longer matches the card this plan
    paused on.
    """
    if not _checkout_bound(row):
        return True, "", ""
    row_revision = row.get("checkout_revision")
    row_action = _canonical_checkout_action(row.get("checkout_action"))
    if row_revision is None or not row_action:
        return False, "failed", "checkout_unverified"
    explicit = None
    if confirmed_revision is not None or str(confirmed_action or ""):
        try:
            exp_revision = (int(confirmed_revision)
                            if confirmed_revision is not None else None)
        except (TypeError, ValueError):
            exp_revision = None
        exp_action = _canonical_checkout_action(confirmed_action)
        if exp_revision is None or not exp_action:
            return False, "failed", "checkout_unverified"
        explicit = {"revision": exp_revision, "action": exp_action}
    lookup_id = str(order_id or "")
    if not lookup_id:
        lookup_id = str(row.get("order_id") or row.get("order_intent_id") or "")
    durable, durable_reason = await _read_order_confirmation(db, lookup_id)
    if durable is None:
        if explicit is None:
            logger.info("[continuation] checkout unverified | id=%s | "
                        "order=%s | reason=%s",
                        row.get("continuation_id"), lookup_id or "-",
                        durable_reason or "order_missing")
            return False, "failed", "checkout_unverified"
        authoritative = explicit
    else:
        if explicit is not None and (
                int(explicit["revision"]) != int(durable["revision"])
                or explicit["action"] != durable["action"]):
            return False, "failed", "checkout_unverified"
        authoritative = durable
    if row_action != authoritative["action"]:
        return False, "failed", "checkout_changed"
    if int(row_revision) != int(authoritative["revision"]):
        return False, "failed", "revision_mismatch"
    return True, "", ""


def _apply_link_context(ctx, row: Mapping, arguments: Mapping | None) -> None:
    """Restore the exact saved chat-link context for one resumed step.

    The saved link is already validated; the foreign target is only exposed
    on this step's context when the step actually addresses that saved target,
    so a step meant for the source chat is never redirected to the linked
    chat.
    """
    link_id = str(row.get("link_id") or "")
    if not link_id:
        return
    source = int(row.get("source_chat_id") or row.get("chat_id") or 0)
    saved_target = row.get("target_chat_id")
    target = int(saved_target) if saved_target is not None else None
    requested = None
    if isinstance(arguments, Mapping):
        raw_target = arguments.get("target_chat_id")
        if raw_target is not None:
            try:
                requested = int(raw_target)
            except (TypeError, ValueError):
                requested = None
    ctx.link_id = link_id
    ctx.link_action = str(row.get("link_action") or "transfer")
    ctx.link_data_class = str(row.get("data_class") or "")
    ctx.link_topic_id = row.get("link_topic_id")
    ctx.link_source_chat_id = source
    ctx.link_target_chat_id = target
    ctx.authorized_target_chat_id = (
        target if (target is not None and requested is not None
                   and requested != source and requested == target) else None)


async def _resume_row(db, row: dict, *, token: str, router, bot,
                      order_id: str, action_result: Mapping | None,
                      now: int, confirmed_revision: int | None = None,
                      confirmed_action: str = "") -> dict:
    from services import action_runtime as _ar
    from services import tool_loop as _tl
    from services import tool_result as _tr
    from services.tool_router import ToolContext

    cid = row["continuation_id"]
    rows_executed = list(row.get("executed") or [])
    results = dict(row.get("results") or {})
    steps_all = [step for step in (row.get("remaining_steps") or [])
                 if isinstance(step, Mapping)]
    remaining = list(steps_all)

    inflight = row.get("inflight") or {}
    if inflight:
        inflight_tool = str(inflight.get("tool") or "")
        inflight_step = str(inflight.get("step_id") or "")
        if not bool(inflight.get("idempotent", False)):
            # The process stopped around a non-idempotent external action.
            # Repeating it blindly could duplicate a delivered effect.
            err = "interrupted_after_effect"
            wrote = await _update_claimed(
                db, cid, token, now=now, state="failed", error=err,
                action_result=action_result, inflight=None,
                clear_claim=True)
            if wrote:
                return {"continuation_id": cid, "state": "failed",
                        "reason": err, "executed": rows_executed}
        else:
            logger.info("[continuation] retry idempotent inflight step | "
                        "id=%s | tool=%s | step=%s", cid, inflight_tool,
                        inflight_step)
            await _update_claimed(db, cid, token, now=now, inflight=None)

    link_id = str(row.get("link_id") or "")
    if link_id:
        try:
            from services import chat_links as _links
            link_ok, link_reason = await _links.require_dependent_link(
                db, link_id=link_id,
                source_chat_id=int(row.get("source_chat_id")
                                   or row.get("chat_id") or 0),
                target_chat_id=int(row.get("target_chat_id") or 0),
                action=str(row.get("link_action") or "transfer"),
                user_id=int(row.get("user_id") or 0),
                topic_id=row.get("link_topic_id"),
                data_class=str(row.get("data_class") or ""), now=now)
        except Exception:
            link_ok, link_reason = False, "link_unavailable"
        if not link_ok:
            reason = link_reason or "link_denied"
            await _update_claimed(
                db, cid, token, now=now, state="cancelled",
                error=f"link:{reason}", action_result=action_result,
                remaining=remaining, results=results,
                executed=rows_executed, inflight=None, clear_claim=True)
            return {"continuation_id": cid, "state": "cancelled",
                    "reason": reason}

    action_state, action_reason = _action_result_state(action_result)
    if action_state == "pending":
        await _update_claimed(
            db, cid, token, now=now, state="waiting", error=action_reason,
            action_result=action_result, remaining=remaining, results=results,
            executed=rows_executed, inflight=None, clear_claim=True)
        return {"continuation_id": cid, "state": "waiting",
                "reason": action_reason}
    if action_state == "cancelled":
        reason = action_reason or "action_cancelled"
        await _update_claimed(
            db, cid, token, now=now, state="cancelled", error=reason,
            action_result=action_result, remaining=remaining, results=results,
            executed=rows_executed, inflight=None, clear_claim=True)
        return {"continuation_id": cid, "state": "cancelled",
                "reason": reason}

    verified, verify_state, verify_reason = await _verify_checkout_state(
        db, row, order_id=order_id,
        confirmed_revision=confirmed_revision,
        confirmed_action=confirmed_action)
    if not verified:
        await _update_claimed(
            db, cid, token, now=now, state=verify_state or "failed",
            error=verify_reason or "checkout_unverified",
            action_result=action_result, remaining=remaining, results=results,
            executed=rows_executed, inflight=None, clear_claim=True)
        return {"continuation_id": cid,
                "state": verify_state or "failed",
                "reason": verify_reason or "checkout_unverified"}

    ctx = ToolContext(int(row["chat_id"]), str(row.get("goal_text") or ""),
                      bot=bot, user_id=int(row.get("user_id") or 0),
                      message_thread_id=row.get("thread_id"),
                      forum_topic_id=row.get("forum_topic_id"))
    _apply_link_context(ctx, row, None)
    outputs_by_step: dict[str, Any] = {}
    for sid, raw in results.items():
        typed = _ar.TypedOutputs.from_dict(raw)
        if typed is not None:
            outputs_by_step[str(sid)] = typed
    action_text = (_action_result_text(action_result)
                   if action_state == "confirmed" else "")
    if action_text:
        outputs_by_step["action"] = _ar.TypedOutputs(
            step_id="action", text=action_text)

    valid_ids = {str(step.get("step_id") or step.get("id")
                     or step.get("tool") or step.get("name") or "")
                 for step in remaining}
    valid_ids.add("action")
    try:
        ordered = _tl._topo_order(remaining)
        if len(ordered) == len(remaining):
            remaining_order = ordered
        else:
            remaining_order = remaining
    except Exception:
        remaining_order = remaining

    failed_ids: set[str] = set()
    deferred_ids: set[str] = set()
    dropped_ids: set[str] = set()
    any_failure = False
    failure_reason = ""
    waiting_reason = ""
    action_blocked = action_state in ("failed", "cancelled")
    if action_blocked:
        failed_ids.add("action")
        any_failure = True
        failure_reason = action_reason or action_state

    for step in remaining_order:
        name = str(step.get("tool") or step.get("name") or "")
        sid = str(step.get("step_id") or step.get("id") or name)
        if not name:
            rows_executed.append({"step": sid, "tool": "",
                                  "ok": False, "reason": "missing_tool"})
            failed_ids.add(sid)
            dropped_ids.add(sid)
            any_failure = True
            failure_reason = failure_reason or "missing_tool"
            continue
        try:
            deps = _tl._step_input_deps(step, valid_ids)
        except Exception:
            deps = []
        if action_blocked and (
                "action" in deps or _bind_from_action(step)):
            rows_executed.append({
                "step": sid, "tool": name, "ok": False,
                "reason": f"action_{action_state}"})
            failed_ids.add(sid)
            dropped_ids.add(sid)
            any_failure = True
            failure_reason = failure_reason or f"action_{action_state}"
            continue
        failed_dep = next((d for d in deps if d in failed_ids), "")
        if failed_dep:
            rows_executed.append({
                "step": sid, "tool": name, "ok": False,
                "reason": "dependency_failed"})
            failed_ids.add(sid)
            dropped_ids.add(sid)
            any_failure = True
            failure_reason = failure_reason or "dependency_failed"
            continue
        deferred_dep = next((d for d in deps if d in deferred_ids), "")
        if deferred_dep:
            deferred_ids.add(sid)
            waiting_reason = waiting_reason or "missing_output"
            continue
        reason, arguments = _tl._resolve_step_bind(
            step, outputs_by_step=outputs_by_step,
            step_ids=valid_ids, chat_id=int(row["chat_id"]))
        if reason:
            bind_map = (step.get("bind")
                        if isinstance(step.get("bind"), Mapping) else {})
            from_action = any(
                isinstance(spec, Mapping)
                and str(spec.get("from_step") or "") == "action"
                for spec in bind_map.values())
            if reason == _ar.REASON_MISSING_OUTPUT and (
                    deferred_dep or (from_action
                                     and action_state == "confirmed")):
                deferred_ids.add(sid)
                waiting_reason = waiting_reason or reason
                continue
            rows_executed.append({
                "step": sid, "tool": name, "ok": False,
                "status": "error", "reason": reason})
            failed_ids.add(sid)
            dropped_ids.add(sid)
            any_failure = True
            failure_reason = failure_reason or reason
            continue

        # Persist the in-flight marker before any external effect.
        idempotent = _step_idempotent(name)
        current_remaining = [s for s in remaining
                             if _step_key(s) not in dropped_ids]
        wrote = await _update_claimed(
            db, cid, token, now=now, remaining=current_remaining,
            results=results, executed=rows_executed,
            inflight={"step_id": sid, "tool": name,
                      "idempotent": idempotent})
        if not wrote:
            return {"continuation_id": cid, "state": "resuming",
                    "reason": "claim_lost"}
        ctx.current_plan_step = sid
        try:
            setattr(ctx, "action_delivery_receipt", None)
        except Exception:
            pass
        _apply_link_context(ctx, row, arguments)
        try:
            output = await router.dispatch(name, arguments, ctx)
        except Exception as exc:
            output = f"ОШИБКА {name}: {type(exc).__name__}"
        produced = _ar.take_outputs(ctx, sid)
        if not isinstance(produced, _ar.TypedOutputs):
            _ar.publish_tool_outputs(ctx, name, output, step_id=sid)
            produced = _ar.take_outputs(ctx, sid)
        ok, status, reason = _classify_step_output(
            name, output, ctx, produced)
        row_result = {"step": sid, "tool": name, "ok": bool(ok),
                      "status": status}
        if reason:
            row_result["reason"] = reason
        rows_executed.append(row_result)
        if ok:
            if isinstance(produced, _ar.TypedOutputs):
                outputs_by_step[sid] = produced
                results[sid] = produced.as_dict()
            dropped_ids.add(sid)
            remaining = [s for s in remaining
                         if _step_key(s) not in dropped_ids]
            await _update_claimed(
                db, cid, token, now=now, remaining=remaining,
                results=results, executed=rows_executed, inflight=None)
        else:
            failed_ids.add(sid)
            dropped_ids.add(sid)
            any_failure = True
            failure_reason = failure_reason or reason or status
            remaining = [s for s in remaining
                         if _step_key(s) not in dropped_ids]
            await _update_claimed(
                db, cid, token, now=now, remaining=remaining,
                results=results, executed=rows_executed, inflight=None)

    final_remaining = [s for s in steps_all if _step_key(s) not in dropped_ids]
    if action_state == "cancelled":
        final_state = "cancelled"
        final_error = action_reason or "action_cancelled"
    elif action_state == "failed":
        final_state = "failed"
        final_error = action_reason or "action_failed"
    elif any_failure:
        final_state = "failed"
        final_error = failure_reason or "step_failed"
    elif final_remaining or waiting_reason:
        final_state = "waiting"
        final_error = waiting_reason or "waiting_for_fact"
    else:
        final_state = "done"
        final_error = ""
    await _update_claimed(
        db, cid, token, now=now, state=final_state, error=final_error,
        action_result=action_result, remaining=final_remaining,
        results=results, executed=rows_executed, inflight=None,
        clear_claim=True)
    return {"continuation_id": cid, "state": final_state,
            "reason": final_error, "executed": rows_executed}


def _step_key(step) -> str:
    if not isinstance(step, Mapping):
        return ""
    return str(step.get("step_id") or step.get("id")
               or step.get("tool") or step.get("name") or "")


def _bind_from_action(step) -> bool:
    bind = step.get("bind") if isinstance(step, Mapping) else None
    if not isinstance(bind, Mapping):
        return False
    return any(isinstance(spec, Mapping)
               and str(spec.get("from_step") or "") == "action"
               for spec in bind.values())


async def resume_for_target(db, *, chat_id: int, user_id: int, router,
                            bot=None, order_id: str = "",
                            order_checkout_id: str = "",
                            action_result: Mapping | None = None,
                            now: int | None = None,
                            continuation_id: str = "",
                            confirmed_revision: int | None = None,
                            confirmed_action: str = "") -> list[dict]:
    """Execute waiting continuation steps through the existing ToolRouter.

    The target is a concrete continuation or concrete order/checkout identity;
    matching by chat+buyer is intentionally impossible.  Claiming is atomic,
    terminal confirmations are idempotent, and per-step progress is durable so
    a restart after an external action never repeats it blindly.

    ``confirmed_revision``/``confirmed_action`` let a trusted caller supply
    the confirmed card revision/action from its own durable order/task record;
    it is cross-checked against the order quote when present and compared
    exactly with the continuation's stored checkout identity.  A bound
    continuation whose checkout cannot be verified fails closed before any
    external step.
    """
    await _ensure_schema(db)
    moment = int(now if now is not None else time.time())
    outcomes: list[dict] = []
    try:
        rows = await _select_rows(
            db, chat_id=chat_id, user_id=user_id, order_id=order_id,
            order_checkout_id=order_checkout_id,
            continuation_id=continuation_id)
    except Exception:
        return outcomes
    for row in rows:
        cid = row["continuation_id"]
        state = row["state"]
        if state in ("done", "failed", "cancelled"):
            outcomes.append({"continuation_id": cid, "state": state,
                             "duplicate": True,
                             "reason": row.get("last_error") or "",
                             "executed": row.get("executed") or []})
            continue
        if state == "resuming":
            old_token = str(row.get("claim_token") or "")
            if old_token and old_token in _ACTIVE_CLAIMS:
                continue
        token = "rc1_" + uuid.uuid4().hex
        bind_order_id = ""
        if order_id and (not row.get("order_id")
                         or row.get("order_id") == str(order_id)):
            bind_order_id = str(order_id)
        _ACTIVE_CLAIMS.add(token)
        claimed = await _claim(db, row, token, moment,
                               bind_order_id=bind_order_id)
        if not claimed:
            _ACTIVE_CLAIMS.discard(token)
            continue
        try:
            outcomes.append(await _resume_row(
                db, row, token=token, router=router, bot=bot,
                order_id=str(order_id or ""),
                action_result=action_result, now=moment,
                confirmed_revision=confirmed_revision,
                confirmed_action=confirmed_action))
        finally:
            _ACTIVE_CLAIMS.discard(token)
    return outcomes


__all__ = [
    "CONTINUATIONS_TABLE", "cancel_for_checkout", "list_pending_rows",
    "list_waiting", "register_continuation", "resume_for_target",
]
