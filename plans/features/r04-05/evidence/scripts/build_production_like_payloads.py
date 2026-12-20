#!/usr/bin/env python3
"""Build an isolated synthetic DB with production-like graph volumes and write
real build_cognitive_map payloads (core/full, global/test chat) for the
rendered probe. No production or chat data is used.
"""
from __future__ import annotations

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

CHAT_SMALL = -1001
CHAT_BIG = -1002
NOW = 1766000000


def build_db(path: Path) -> dict:
    path.unlink(missing_ok=True)
    for suf in ("-wal", "-shm"):
        Path(str(path) + suf).unlink(missing_ok=True)
    from services.database import DatabaseService

    async def _init():
        svc = DatabaseService(str(path))
        await svc.initialize()
        await svc.close()

    asyncio.run(_init())
    con = sqlite3.connect(str(path))
    con.execute("PRAGMA journal_mode=WAL")
    rnd = random.Random(405)
    t0 = time.perf_counter()
    # Nodes: 5 for small test chat + 500 hub nodes + 50,383 ordinary nodes.
    nodes = []
    for i in range(1, 6):
        nodes.append((i, CHAT_SMALL, f"Тестовая сущность {i}",
                      "user" if i < 4 else "topic", "chat_history"))
    total_nodes = 50888
    for nid in range(6, total_nodes + 1):
        if nid < 506:
            name = f"Хаб {nid}"
            etype = ["user", "topic", "event", "fact"][nid % 4]
        else:
            name = f"Сущность {nid}"
            etype = ["user", "topic", "event", "fact"][nid % 4]
        nodes.append((nid, CHAT_BIG, name, etype, "chat_history"))
    con.executemany(
        "INSERT INTO nodes (id, chat_id, entity_name, entity_type, origin) "
        "VALUES (?,?,?,?,?)", nodes)
    con.commit()

    facts = []
    # small chat: 200 facts; 6 edges among its 5 nodes.
    for i in range(200):
        facts.append((CHAT_SMALL, f"Факт тестовой области {i} " + "x" * 40,
                      "chat_history", NOW - i, "confirmed",
                      10 - (i % 10), 1.0, None, "fact", None))
    # big chat: 69,000 facts, 2,282 beliefs, 500 paradigms.
    for i in range(69000):
        facts.append((CHAT_BIG, f"Факт большой области {i} " + "y" * 40,
                      "chat_history", NOW - i, "confirmed",
                      10 - (i % 10), 1.0, None, "fact", None))
    for i in range(2282):
        facts.append((CHAT_BIG, f"Убеждение {i} " + "z" * 50,
                      "derived_belief", NOW - i, "confirmed",
                      rnd.randint(0, 10), 0.8, None, "belief", None))
    for i in range(500):
        facts.append((CHAT_BIG, f"Парадигма {i} " + "w" * 50,
                      "derived_belief", NOW - i, "confirmed",
                      rnd.randint(5, 10), 0.9, None, "belief",
                      json.dumps({"type": "paradigm"}, separators=(",", ":"))))
    con.executemany(
        "INSERT INTO graph_facts (chat_id, fact, origin, created_at, status, "
        "importance, weight, supersedes, kind, belief_meta) "
        "VALUES (?,?,?,?,?,?,?,?,?,?)", facts)
    con.commit()
    fact_ids = {}
    for fid, c in con.execute("SELECT id, chat_id FROM graph_facts").fetchall():
        fact_ids.setdefault(c, []).append(fid)
    obs = [("bot", CHAT_BIG, "humor", f"Наблюдение {i} " + "o" * 40,
            None, "self", NOW - i, NOW - i) for i in range(808)]
    con.executemany(
        "INSERT INTO mca_trait_observations (agent_id, chat_id, dimension, "
        "raw_text, source_refs, subject_status, observed_at, created_at) "
        "VALUES (?,?,?,?,?,?,?,?)", obs)
    dreams = [(CHAT_BIG, NOW - i,
               rnd.choice(["distilled", "resurrect", "decay_run", "deep_run"]),
               "ok") for i in range(4645)]
    con.executemany(
        "INSERT INTO memory_dream_log (chat_id, run_at, kind, status) "
        "VALUES (?,?,?,?)", dreams)
    con.commit()

    edges = []
    seen = set()
    # small chat: 6 edges among 5 nodes.
    for i in range(6):
        a = 1 + (i % 5)
        b = 1 + ((i + 1) % 5)
        rel = f"связь{i}"
        seen.add((a, b, rel))
        edges.append((CHAT_SMALL, a, b, rel, 1, "2026-12-01 00:00:00",
                      "chat_history", None))
    # big chat: 111,559 dense unique edges among 500 hubs.
    hubs = list(range(6, 506))
    big_fid = fact_ids[CHAT_BIG]
    target = 111559
    attempts = 0
    while len(edges) < 6 + target and attempts < target * 5:
        attempts += 1
        a = rnd.choice(hubs)
        b = rnd.choice(hubs)
        if a == b:
            continue
        rel = rnd.choice(["обсуждали", "связано", "любит", "работает"])
        key = (a, b, rel)
        if key in seen:
            continue
        seen.add(key)
        fid = rnd.choice(big_fid) if rnd.random() < 0.7 else None
        edges.append((CHAT_BIG, a, b, rel, rnd.randint(1, 5),
                      "2026-12-01 00:00:00", "chat_history", fid))
    con.executemany(
        "INSERT OR IGNORE INTO edges (chat_id, source_id, target_id, "
        "relation_type, weight, last_updated, origin, fact_id) "
        "VALUES (?,?,?,?,?,?,?,?)", edges)
    con.commit()
    volume = {"nodes": total_nodes, "graph_facts": len(facts),
              "edges": len(edges), "observations": len(obs),
              "dreams": len(dreams), "db_bytes": path.stat().st_size,
              "build_seconds": round(time.perf_counter() - t0, 3)}
    con.close()
    return volume


async def main():
    out_dir = Path(os.environ.get("R0405_PRODLIKE_DIR",
                                  "/tmp/opencode/prodlike_payloads"))
    out_dir.mkdir(parents=True, exist_ok=True)
    db_path = Path("/tmp/opencode/prodlike_volume.db")
    volume = await asyncio.to_thread(build_db, db_path)
    from services.database import DatabaseService
    from web.api import cognitive_map as cm
    db = DatabaseService(str(db_path))
    await db.initialize()
    summary = {"volume": volume, "payloads": {}, "subset_invariant": {},
               "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    built = {}
    try:
        for name, chat in (("global", None), ("chat_-1001", CHAT_SMALL),
                           ("chat_-1002", CHAT_BIG)):
            for detail in ("core", "full"):
                t = time.perf_counter()
                p = await cm.build_cognitive_map(db, chat, detail=detail)
                dt = round((time.perf_counter() - t) * 1000, 1)
                body = json.dumps(p, ensure_ascii=False,
                                  separators=(",", ":")).encode()
                suffix = "_core" if detail == "core" else ""
                (out_dir / f"{name}{suffix}.json").write_bytes(body)
                built[(name, detail)] = p
                summary["payloads"][f"{name}_{detail}"] = {
                    "build_ms": dt, "bytes": len(body),
                    "nodes": len(p["nodes"]), "edges": len(p["edges"]),
                    "state": p.get("state"),
                    "detail": p.get("detail"),
                    "caps": p.get("caps"),
                    "shown_of": p.get("shown_of"),
                    "truncated": p.get("truncated"),
                }
    finally:
        await db.close()
    for name in ("global", "chat_-1001", "chat_-1002"):
        core = built[(name, "core")]
        full = built[(name, "full")]
        core_nodes = {n["id"]: n for n in core["nodes"]}
        full_nodes = {n["id"]: n for n in full["nodes"]}
        core_edges = {e["id"]: e for e in core["edges"]}
        full_edges = {e["id"]: e for e in full["edges"]}
        missing_nodes = sorted(set(core_nodes) - set(full_nodes))
        missing_edges = sorted(set(core_edges) - set(full_edges))
        missing_by_kind = {}
        for nid in missing_nodes:
            kind = str(core_nodes[nid].get("kind") or "unknown")
            missing_by_kind[kind] = missing_by_kind.get(kind, 0) + 1
        core_totals = (core.get("shown_of") or {}).get("totals") or {}
        full_totals = (full.get("shown_of") or {}).get("totals") or {}
        detail = core.get("detail") or {}
        adds_only = (not missing_nodes and not missing_edges
                     and len(core["nodes"]) <= len(full["nodes"])
                     and len(core["edges"]) <= len(full["edges"]))
        honest_more = bool(detail.get("full_available")) == (
            len(core["nodes"]) < len(full["nodes"])
            or len(core["edges"]) < len(full["edges"]))
        summary["subset_invariant"][name] = {
            "core_nodes": len(core["nodes"]),
            "core_edges": len(core["edges"]),
            "full_nodes": len(full["nodes"]),
            "full_edges": len(full["edges"]),
            "core_nodes_missing_from_full": len(missing_nodes),
            "core_nodes_missing_by_kind": missing_by_kind,
            "core_edges_missing_from_full": len(missing_edges),
            "core_counters": core_totals,
            "full_counters": full_totals,
            "counters_equal": core_totals == full_totals,
            "core_detail": detail,
            "core_truncated_nodes": (core.get("truncated") or {}).get("nodes"),
            "core_truncated_edges": (core.get("truncated") or {}).get("edges"),
            "full_available_honest": honest_more,
            "load_more_adds_only": bool(adds_only),
            "subset_ok": bool(adds_only and honest_more),
        }
    summary["all_subset_ok"] = all(
        v.get("subset_ok") for v in summary["subset_invariant"].values())
    out_text = json.dumps(summary, ensure_ascii=False, indent=2)
    summary_file = os.environ.get("R0405_PRODLIKE_SUMMARY", "").strip()
    if summary_file:
        Path(summary_file).write_text(out_text + "\n", encoding="utf-8")
    print(out_text)


if __name__ == "__main__":
    asyncio.run(main())
