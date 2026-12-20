#!/usr/bin/env python3
"""Read-only production profiling for R04-05 (run on VPS via SSH stdin).

Opens local_database.db with mode=ro (no writes), uses the repository code in
the current working directory, and prints timings/counts/hashes/query plans
only — never chat/fact text or secrets.
"""
from __future__ import annotations

import asyncio
import hashlib
import inspect
import json
import os
import sqlite3
import time
import types
from pathlib import Path

import aiosqlite

DB_PATH = "/var/www/admin_bot/local_database.db"
# Production chat id is supplied by the executor via env and never committed;
# only counts/timings/hashes/plans are printed.
_CHAT_RAW = os.environ.get("R0405_PROFILE_CHAT_ID", "").strip()
CHAT = int(_CHAT_RAW) if _CHAT_RAW else None


def _ro_uri() -> str:
    return Path(DB_PATH).resolve().as_uri() + "?mode=ro"


async def _clone_db():
    from services.database import DatabaseService
    conn = await aiosqlite.connect(_ro_uri(), uri=True)
    conn.row_factory = aiosqlite.Row
    db = object.__new__(DatabaseService)
    db.db = conn
    db.db_path = DB_PATH
    return db, conn


async def _build_timed(db, chat, detail: str | None = None):
    from web.api import cognitive_map as cm
    logs = []
    orig_exec = db.db.execute

    async def timed_exec(sql, params=()):
        t = time.perf_counter()
        cur = await orig_exec(sql, params)
        orig_fetch = cur.fetchall

        async def fetchall():
            rows = await orig_fetch()
            logs.append({
                "ms": round((time.perf_counter() - t) * 1000, 1),
                "rows": len(rows),
                "sql": " ".join(str(sql).split())[:70],
            })
            return rows
        cur.fetchall = fetchall
        return cur

    db.db.execute = timed_exec
    params = inspect.signature(cm.build_cognitive_map).parameters
    t = time.perf_counter()
    if detail is not None and "detail" in params:
        payload = await cm.build_cognitive_map(db, chat, detail=detail)
    else:
        payload = await cm.build_cognitive_map(db, chat)
    build_ms = round((time.perf_counter() - t) * 1000, 1)
    body = json.dumps(payload, ensure_ascii=False,
                      separators=(",", ":")).encode("utf-8")
    out = {
        "build_ms": build_ms,
        "json_ms": round((time.perf_counter() - t) * 1000 - build_ms, 1),
        "bytes": len(body),
        "sha256": hashlib.sha256(body).hexdigest(),
        "nodes": len(payload.get("nodes") or []),
        "edges": len(payload.get("edges") or []),
        "state": payload.get("state"),
        "truncated": payload.get("truncated"),
        "detail": payload.get("detail"),
        "caps": payload.get("caps"),
        "top_sql": sorted(logs, key=lambda x: -x["ms"])[:8],
        "sql_total_ms": round(sum(x["ms"] for x in logs), 1),
    }
    db.db.execute = orig_exec
    return out


async def _endpoint_call(base_db, chat, detail, fresh):
    from web.api import cognitive_map as cm
    cm._require_global_admin = lambda *a, **k: None
    cm._db_or_503 = lambda: base_db
    user = types.SimpleNamespace(id=5885953495)
    params = inspect.signature(cm.memory_cognitive_map).parameters
    kwargs = {"request": None, "user": user, "chat_id": chat, "fresh": fresh}
    if "detail" in params:
        kwargs["detail"] = detail
    t = time.perf_counter()
    try:
        res = await cm.memory_cognitive_map(**kwargs)
        return {"ms": round((time.perf_counter() - t) * 1000, 2),
                "state": res.get("state"), "nodes": len(res.get("nodes") or []),
                "edges": len(res.get("edges") or []),
                "bytes": len(json.dumps(res, ensure_ascii=False,
                                        separators=(",", ":")).encode()),
                "detail": res.get("detail")}
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {str(exc)[:120]}",
                "ms": round((time.perf_counter() - t) * 1000, 2)}


def _sync_volume_and_plans():
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    out = {"db_bytes": Path(DB_PATH).stat().st_size}
    for tbl in ("nodes", "edges", "graph_facts", "mca_trait_observations",
                "memory_dream_log", "mca_community_builds"):
        try:
            out[tbl] = con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0]
        except Exception as exc:
            out[tbl] = f"ERR {type(exc).__name__}"
    out["user_version"] = con.execute("PRAGMA user_version").fetchone()[0]
    out["journal_mode"] = con.execute("PRAGMA journal_mode").fetchone()[0]
    out["page_size"] = con.execute("PRAGMA page_size").fetchone()[0]
    out["page_count"] = con.execute("PRAGMA page_count").fetchone()[0]
    plans = {}
    # score query (global) equivalent to graph_snapshot
    score = (
        "WITH re AS ("
        " SELECT e.source_id AS nid, e.target_id AS oid, COALESCE(f.importance, e.weight) AS eimp"
        " FROM edges e LEFT JOIN graph_facts f ON f.id = e.fact_id WHERE e.origin != 'bot_direct_reply'"
        " UNION ALL"
        " SELECT e.target_id AS nid, e.source_id AS oid, COALESCE(f.importance, e.weight) AS eimp"
        " FROM edges e LEFT JOIN graph_facts f ON f.id = e.fact_id WHERE e.origin != 'bot_direct_reply'),"
        " deg AS (SELECT nid, COUNT(*) AS degree, SUM(eimp) AS s FROM re GROUP BY nid)"
        " SELECT n.id AS id, n.entity_name AS label, d.degree AS degree, d.s AS score"
        " FROM deg d JOIN nodes n ON n.id = d.nid WHERE n.entity_name IS NOT NULL AND n.entity_name != ''"
        " ORDER BY d.s DESC, d.degree DESC, n.id ASC LIMIT ?")
    plan_cases = [
        ("score_global", score, (2000,)),
        ("facts_global", "SELECT id, chat_id, fact, kind, status, origin, importance, weight, created_at, message_timestamp, last_confirmed_at, tg_message_id, forward_from, supersedes, source_ids, belief_meta, COUNT(*) OVER() AS total_all FROM graph_facts WHERE kind = 'fact' ORDER BY importance DESC, created_at DESC, id DESC LIMIT ?", (151,)),
    ]
    if CHAT is not None:
        plan_cases.append((
            "classes_chat_fact",
            "SELECT id, chat_id, fact, kind, status, origin, importance, weight, created_at, message_timestamp, last_confirmed_at, tg_message_id, forward_from, supersedes, source_ids, belief_meta, COUNT(*) OVER() AS total_all FROM graph_facts WHERE kind = 'fact' AND chat_id = ? ORDER BY importance DESC, created_at DESC, id DESC LIMIT ?",
            (CHAT, 151)))
    for label, sql, params in plan_cases:
        plans[label] = [tuple(r) for r in con.execute("EXPLAIN QUERY PLAN " + sql, params)]
    out["plans"] = plans
    con.close()
    return out


async def main():
    result = {"db": str(DB_PATH),
              "chat_scope": "redacted" if CHAT is not None else "none",
              "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    result["volume"] = _sync_volume_and_plans()
    result["builds"] = {}
    scopes = [("global", None)]
    if CHAT is not None:
        scopes.append(("chat", CHAT))
    for scope, chat in scopes:
        db, conn = await _clone_db()
        try:
            result["builds"][f"{scope}_full_cold"] = await _build_timed(db, chat, "full")
            result["builds"][f"{scope}_full_warm"] = await _build_timed(db, chat, "full")
            from web.api import cognitive_map as cm
            if "detail" in inspect.signature(cm.build_cognitive_map).parameters:
                result["builds"][f"{scope}_core_cold"] = await _build_timed(db, chat, "core")
                result["builds"][f"{scope}_core_warm"] = await _build_timed(db, chat, "core")
        finally:
            await conn.close()
    result["endpoint"] = {}
    from web.api import cognitive_map as cm
    if hasattr(cm, "_MAP_CACHE"):
        cm._MAP_CACHE.clear()
    if hasattr(cm, "_MAP_INFLIGHT"):
        cm._MAP_INFLIGHT.clear()
    for scope, chat in scopes:
        db, conn = await _clone_db()
        try:
            result["endpoint"][f"{scope}_full_fresh"] = await _endpoint_call(db, chat, "full", True)
            result["endpoint"][f"{scope}_full_warm"] = await _endpoint_call(db, chat, "full", False)
            from web.api import cognitive_map as cm
            if "detail" in inspect.signature(cm.memory_cognitive_map).parameters:
                result["endpoint"][f"{scope}_core_fresh"] = await _endpoint_call(db, chat, "core", True)
                result["endpoint"][f"{scope}_core_warm"] = await _endpoint_call(db, chat, "core", False)
        finally:
            await conn.close()
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
