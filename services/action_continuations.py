"""Durable continuation of a composite goal across a lawful checkout/pause.

A multi-step plan may contain a protected action that opens the canonical
shop/vote flow.  The plan's remaining steps are persisted here, paused until
the confirmed action result arrives, and resumed through the same ToolRouter
and typed outputs.  This is a continuation of the existing executor, not a
second planner or scheduler.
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
    updated_at      INTEGER NOT NULL
)
"""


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


def _row(row) -> dict:
    def get(name, index):
        try:
            return row[name]
        except Exception:
            try:
                return row[index]
            except Exception:
                return None
    try:
        remaining = json.loads(get("remaining_json", 8) or "[]")
    except Exception:
        remaining = []
    try:
        results = json.loads(get("results_json", 9) or "{}")
    except Exception:
        results = {}
    try:
        action_result = json.loads(get("action_result_json", 10) or "{}")
    except Exception:
        action_result = {}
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
        "action_result": action_result if isinstance(action_result, dict) else {},
        "link_id": str(get("link_id", 15) or ""),
        "link_action": str(get("link_action", 16) or ""),
        "source_chat_id": get("source_chat_id", 17),
        "target_chat_id": get("target_chat_id", 18),
        "data_class": str(get("data_class", 19) or ""),
        "state": str(get("state", 11) or ""),
        "last_error": str(get("last_error", 12) or ""),
        "created_at": int(get("created_at", 13) or 0),
        "updated_at": int(get("updated_at", 14) or 0),
    }


async def _ensure_columns(conn) -> None:
    await conn.execute(_DDL)
    try:
        cursor = await conn.execute("PRAGMA table_info(%s)" % CONTINUATIONS_TABLE)
        existing = {str(r[1]) for r in await cursor.fetchall()}
        for name, ddl in (
                ("link_id", "TEXT NOT NULL DEFAULT ''"),
                ("link_action", "TEXT NOT NULL DEFAULT ''"),
                ("source_chat_id", "INTEGER"),
                ("target_chat_id", "INTEGER"),
                ("data_class", "TEXT NOT NULL DEFAULT ''")):
            if name not in existing:
                await conn.execute(
                    "ALTER TABLE %s ADD COLUMN %s %s" % (
                        CONTINUATIONS_TABLE, name, ddl))
    except Exception:
        pass


async def register_continuation(db, *, chat_id: int, user_id: int,
                                remaining_steps, goal_text: str = "",
                                pending_tool: str = "", service_id: str = "",
                                order_id: str = "", results: Mapping | None = None,
                                thread_id: int | None = None,
                                link_id: str = "", link_action: str = "",
                                source_chat_id: int | None = None,
                                target_chat_id: int | None = None,
                                data_class: str = "",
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
            "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,'{}',?,?,?,?,?,"
            "'waiting','',?,?)" % CONTINUATIONS_TABLE,
            (cid, int(chat_id), int(user_id),
             int(thread_id) if thread_id else None, str(goal_text or ""),
             str(pending_tool or ""), str(service_id or ""),
             str(order_id or ""), steps_json, results_json,
             str(link_id or ""), str(link_action or ""),
             int(source_chat_id) if source_chat_id is not None else None,
             int(target_chat_id) if target_chat_id is not None else None,
             str(data_class or ""), moment, moment))
        return True
    try:
        await _write(db, op, op_name="continuation_register")
        return cid
    except Exception:
        logger.warning("[continuation] register failed", exc_info=True)
        return ""


async def list_waiting(db, *, chat_id: int, user_id: int,
                       order_id: str = "") -> list[dict]:
    conn = _conn_of(db)
    if conn is None:
        return []
    try:
        sql = ("SELECT * FROM %s WHERE chat_id=? AND user_id=? "
               "AND state='waiting'" % CONTINUATIONS_TABLE)
        params: list[Any] = [int(chat_id), int(user_id)]
        if order_id:
            sql += " AND (order_id='' OR order_id=?)"
            params.append(str(order_id))
        sql += " ORDER BY created_at ASC"
        cursor = await conn.execute(sql, tuple(params))
        return [_row(r) for r in await cursor.fetchall()]
    except Exception:
        return []


def _serialize_outputs(ctx) -> dict:
    outputs = {}
    for step, typed in (getattr(ctx, "step_outputs", None) or {}).items():
        if hasattr(typed, "as_dict"):
            outputs[str(step)] = typed.as_dict()
    return outputs


async def _mark(db, cid: str, state: str, *, error: str = "",
                action_result: Mapping | None = None) -> None:
    async def op(conn):
        await conn.execute(
            "UPDATE %s SET state=?, last_error=?, updated_at=?, "
            "action_result_json=? WHERE continuation_id=?" % CONTINUATIONS_TABLE,
            (str(state), str(error)[:240], int(time.time()),
             json.dumps(dict(action_result or {}), ensure_ascii=False,
                        sort_keys=True), str(cid)))
    try:
        await _write(db, op, op_name="continuation_state")
    except Exception:
        logger.warning("[continuation] state update failed", exc_info=True)


async def resume_for_target(db, *, chat_id: int, user_id: int, router,
                            bot=None, order_id: str = "",
                            action_result: Mapping | None = None,
                            now: int | None = None) -> list[dict]:
    """Execute waiting continuation steps through the existing ToolRouter."""
    from services import action_runtime as _ar
    from services import tool_loop as _tl
    from services.tool_router import ToolContext

    outcomes: list[dict] = []
    rows = await list_waiting(db, chat_id=chat_id, user_id=user_id,
                              order_id=order_id)
    for row in rows:
        cid = row["continuation_id"]
        link_id = str(row.get("link_id") or "")
        if link_id:
            try:
                from services import chat_links as _links
                link_ok, link_reason = await _links.require_dependent_link(
                    db, link_id=link_id,
                    source_chat_id=int(row.get("source_chat_id") or 0),
                    target_chat_id=int(row.get("target_chat_id") or 0),
                    action=str(row.get("link_action") or "transfer"),
                    user_id=int(row.get("user_id") or 0),
                    topic_id=row.get("thread_id"),
                    data_class=str(row.get("data_class") or ""), now=now)
            except Exception:
                link_ok, link_reason = False, "link_unavailable"
            if not link_ok:
                await _mark(db, cid, "cancelled",
                            error=f"link:{link_reason or 'denied'}",
                            action_result=action_result)
                outcomes.append({"continuation_id": cid,
                                 "state": "cancelled",
                                 "reason": link_reason or "link_denied"})
                continue
        await _mark(db, cid, "resuming", action_result=action_result)
        steps = list(row.get("remaining_steps") or [])
        if not steps:
            await _mark(db, cid, "done", action_result=action_result)
            outcomes.append({"continuation_id": cid, "state": "done"})
            continue
        ctx = ToolContext(int(chat_id), str(row.get("goal_text") or ""),
                          bot=bot, user_id=int(user_id),
                          message_thread_id=row.get("thread_id"))
        outputs_by_step: dict[str, Any] = {}
        for sid, raw in (row.get("results") or {}).items():
            typed = _ar.TypedOutputs.from_dict(raw)
            if typed is not None:
                outputs_by_step[str(sid)] = typed
        action_text = ""
        if isinstance(action_result, Mapping):
            action_text = str(action_result.get("text") or
                              action_result.get("ref") or
                              action_result.get("order_id") or "")
        action_outputs = _ar.TypedOutputs(
            step_id="action", text=action_text) if action_text else None
        if action_outputs is not None:
            outputs_by_step["action"] = action_outputs
        step_ids = {str(step.get("step_id") or step.get("id") or "")
                    for step in steps if isinstance(step, Mapping)}
        step_ids.add("action")
        failed = ""
        executed = []
        for step in steps:
            if not isinstance(step, Mapping):
                continue
            name = str(step.get("tool") or step.get("name") or "")
            sid = str(step.get("step_id") or step.get("id") or name)
            if not name:
                failed = "missing_tool"
                break
            reason, arguments = _tl._resolve_step_bind(
                step, outputs_by_step=outputs_by_step,
                step_ids=step_ids, chat_id=int(chat_id))
            if reason:
                failed = reason
                break
            ctx.current_plan_step = sid
            try:
                output = await router.dispatch(name, arguments, ctx)
            except Exception as exc:
                failed = type(exc).__name__
                break
            produced = _ar.take_outputs(ctx, sid)
            if not isinstance(produced, _ar.TypedOutputs):
                _ar.publish_tool_outputs(ctx, name, output, step_id=sid)
                produced = _ar.take_outputs(ctx, sid)
            if isinstance(produced, _ar.TypedOutputs):
                outputs_by_step[sid] = produced
            executed.append({"step": sid, "tool": name,
                             "ok": not str(output or "").startswith("ОШИБКА")})
        if failed:
            await _mark(db, cid, "failed", error=failed,
                        action_result=action_result)
            outcomes.append({"continuation_id": cid, "state": "failed",
                             "reason": failed})
        else:
            await _mark(db, cid, "done", action_result=action_result)
            outcomes.append({"continuation_id": cid, "state": "done",
                             "executed": executed})
    return outcomes


__all__ = [
    "CONTINUATIONS_TABLE", "list_waiting", "register_continuation",
    "resume_for_target",
]
