#!/usr/bin/env python3
"""Isolated representative-volume benchmark for GET /api/memory/cognitive-map.

Creates a synthetic SQLite database (no production data, no chat contents) with
schema from the actual DatabaseService and measures the real build_cognitive_map
plus JSON serialization for global and per-chat scopes, cold/warm.

Usage:
  python bench_cogmap.py --db /tmp/cogmap-bench.db --build --out before.json
  python bench_cogmap.py --db /tmp/cogmap-bench.db --measure --out after.json
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import random
import sqlite3
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

CHATS = [-1001, -1002, -1003, -1004, -1005]
NOW = 1766000000


def build_db(path: Path, scale: float = 1.0) -> dict:
    path.unlink(missing_ok=True)
    for suf in ("-wal", "-shm"):
        Path(str(path) + suf).unlink(missing_ok=True)
    from services.database import DatabaseService

    async def _init():
        svc = DatabaseService(str(path))
        await svc.initialize()
        await svc.close()

    asyncio.run(_init())
    rnd = random.Random(20261220)
    con = sqlite3.connect(str(path))
    con.execute("PRAGMA journal_mode=WAL")
    counts = {}
    t0 = time.perf_counter()
    nodes = []
    for c in CHATS:
        big = c == CHATS[0]
        n = int((8000 if big else 3000) * scale)
        for i in range(n):
            if i % 3 == 0:
                name = f"Пользователь{i}"
            elif i % 3 == 1:
                name = f"Тема {i}"
            else:
                name = f"Событие {c}_{i}"
            nodes.append((c, name, rnd.choice(["user", "topic", "event", "fact"]),
                          "chat_history"))
    con.executemany(
        "INSERT OR IGNORE INTO nodes (chat_id, entity_name, entity_type, origin) "
        "VALUES (?,?,?,?)", nodes)
    con.commit()
    by_chat: dict[int, list[int]] = {}
    for nid, c in con.execute("SELECT id, chat_id FROM nodes").fetchall():
        by_chat.setdefault(c, []).append(nid)
    counts["nodes"] = sum(len(v) for v in by_chat.values())

    facts = []
    for c in CHATS:
        big = c == CHATS[0]
        nf = int((36000 if big else 9000) * scale)
        nb = int((4500 if big else 1000) * scale)
        np = int((600 if big else 150) * scale)
        for i in range(nf):
            facts.append((c, f"Факт {c} {i} " + "x" * 90, "chat_history",
                          NOW - i, "confirmed", rnd.randint(0, 10), 1.0, None,
                          "fact", None))
        for i in range(nb):
            facts.append((c, f"Убеждение {c} {i} " + "y" * 110,
                          "derived_belief", NOW - i, "confirmed",
                          rnd.randint(0, 10), 0.8, None, "belief", None))
        for i in range(np):
            meta = json.dumps({"type": "paradigm"}, separators=(",", ":"))
            facts.append((c, f"Парадигма {c} {i} " + "z" * 110,
                          "derived_belief", NOW - i, "confirmed",
                          rnd.randint(5, 10), 0.9, None, "belief", meta))
    con.executemany(
        "INSERT INTO graph_facts "
        "(chat_id, fact, origin, created_at, status, importance, weight, "
        "supersedes, kind, belief_meta) VALUES (?,?,?,?,?,?,?,?,?,?)", facts)
    con.commit()
    counts["facts"] = len(facts)

    obs = []
    dreams = []
    for c in CHATS:
        big = c == CHATS[0]
        for i in range(int((6000 if big else 1200) * scale)):
            obs.append(("bot", c, "humor", f"Наблюдение {c} {i} " + "o" * 90,
                        None, "self", NOW - i, NOW - i))
        for i in range(int((3000 if big else 700) * scale)):
            dreams.append((c, NOW - i,
                           rnd.choice(["distilled", "resurrect", "decay_run",
                                       "deep_run"]), "ok"))
    con.executemany(
        "INSERT INTO mca_trait_observations (agent_id, chat_id, dimension, "
        "raw_text, source_refs, subject_status, observed_at, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)", obs)
    con.executemany(
        "INSERT INTO memory_dream_log (chat_id, run_at, kind, status) "
        "VALUES (?,?,?,?)", dreams)
    con.commit()
    counts["observations"] = len(obs)
    counts["dreams"] = len(dreams)

    fact_ids: dict[int, list[int]] = {}
    for fid, c in con.execute("SELECT id, chat_id FROM graph_facts").fetchall():
        fact_ids.setdefault(c, []).append(fid)
    edges = []
    seen = set()
    for c in CHATS:
        big = c == CHATS[0]
        ids = by_chat[c]
        target = int((55000 if big else 12000) * scale)
        made = 0
        attempts = 0
        while made < target and attempts < target * 3:
            attempts += 1
            a = rnd.choice(ids)
            b = rnd.choice(ids)
            if a == b:
                continue
            rel = rnd.choice(["обсуждали", "связано", "любит", "работает"])
            key = (a, b, rel)
            if key in seen:
                continue
            seen.add(key)
            fid = rnd.choice(fact_ids[c]) if rnd.random() < 0.7 else None
            edges.append((c, a, b, rel, rnd.randint(1, 5),
                          "2026-12-01 00:00:00", "chat_history", fid))
            made += 1
    con.executemany(
        "INSERT OR IGNORE INTO edges (chat_id, source_id, target_id, "
        "relation_type, weight, last_updated, origin, fact_id) "
        "VALUES (?,?,?,?,?,?,?,?)", edges)
    con.commit()
    counts["edges"] = len(edges)
    con.close()
    counts["db_bytes"] = path.stat().st_size
    counts["build_seconds"] = round(time.perf_counter() - t0, 3)
    counts["scale"] = scale
    return counts


async def measure(path: str, db, runs: int = 2) -> dict:
    from web.api import cognitive_map as cm
    from services import memory_search, mca_gates

    # Instrument the actual database execute path to capture SQL step timings
    # (queries only; no data/chat contents).
    logs: list[dict] = []
    orig_execute = db.db.execute

    async def timed_execute(sql, params=()):
        t = time.perf_counter()
        cur = await orig_execute(sql, params)
        orig_fetchall = cur.fetchall

        async def fetchall():
            rows = await orig_fetchall()
            logs.append({"sql": " ".join(str(sql).split())[:60],
                         "ms": round((time.perf_counter() - t) * 1000, 1),
                         "rows": len(rows)})
            return rows
        cur.fetchall = fetchall
        return cur

    db.db.execute = timed_execute
    scope_results = {}
    for mode, chat in (("global", None), ("chat", CHATS[0])):
        runs_out = []
        for run in range(runs):
            logs.clear()
            t = time.perf_counter()
            payload = await cm.build_cognitive_map(db, chat)
            build_s = time.perf_counter() - t
            t = time.perf_counter()
            body = json.dumps(payload, ensure_ascii=False,
                              separators=(",", ":")).encode("utf-8")
            json_s = time.perf_counter() - t
            runs_out.append({
                "run": run,
                "cold": run == 0,
                "build_ms": round(build_s * 1000, 1),
                "json_ms": round(json_s * 1000, 1),
                "bytes": len(body),
                "nodes": len(payload.get("nodes") or []),
                "edges": len(payload.get("edges") or []),
                "state": payload.get("state"),
                "sql_steps": list(logs),
                "sql_total_ms": round(sum(x["ms"] for x in logs), 1),
                "top_sql": sorted(logs, key=lambda x: -x["ms"])[:5],
            })
        scope_results[mode] = runs_out
    db.db.execute = orig_execute
    return scope_results


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="/tmp/cogmap-bench.db")
    ap.add_argument("--scale", type=float, default=1.0)
    ap.add_argument("--build", action="store_true")
    ap.add_argument("--measure", action="store_true")
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    path = Path(args.db)
    result = {"db": str(path), "root": str(ROOT)}
    if args.build:
        result["volume"] = await asyncio.to_thread(build_db, path, args.scale)
    if args.measure:
        from services.database import DatabaseService
        db = DatabaseService(str(path))
        t = time.perf_counter()
        await db.initialize()
        result["init_ms"] = round((time.perf_counter() - t) * 1000, 1)
        result["scopes"] = await measure(str(path), db, args.runs)
        await db.close()
    if args.out:
        Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
