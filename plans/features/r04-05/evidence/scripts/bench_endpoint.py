#!/usr/bin/env python3
"""Measure real cognitive-map endpoint handler incl. scope/rights cache.

Uses the isolated representative DB; no production data. Cold = fresh=True
(bypass cache), warm = same user+scope (cached projection).
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT))

from services.database import DatabaseService
from web.api import cognitive_map as cm


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="/tmp/opencode/cogmap_prod_bench.db")
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    cm._MAP_CACHE.clear()
    cm._require_global_admin = lambda *a, **k: None
    db = DatabaseService(args.db)
    await db.initialize()
    cm._db_or_503 = lambda: db
    user = types.SimpleNamespace(id=5885953495)
    out = {"db": args.db, "ttl_s": cm._MAP_CACHE_TTL_S}
    for name, chat in (("global", None), ("chat_-1001", -1001)):
        # cold actual endpoint (bypass cache)
        t = time.perf_counter()
        cold = await cm.memory_cognitive_map(request=None, user=user,
                                             chat_id=chat, fresh=True)
        cold_ms = (time.perf_counter() - t) * 1000
        t = time.perf_counter()
        body = json.dumps(cold, ensure_ascii=False,
                          separators=(",", ":")).encode()
        json_ms = (time.perf_counter() - t) * 1000
        # warm cached endpoint
        t = time.perf_counter()
        warm = await cm.memory_cognitive_map(request=None, user=user,
                                             chat_id=chat, fresh=False)
        warm_ms = (time.perf_counter() - t) * 1000
        # another user must not share cache entry (rights-aware key)
        other = types.SimpleNamespace(id=5885953496)
        t = time.perf_counter()
        other_payload = await cm.memory_cognitive_map(
            request=None, user=other, chat_id=chat, fresh=False)
        other_ms = (time.perf_counter() - t) * 1000
        out[name] = {
            "cold_ms": round(cold_ms, 1),
            "cold_json_ms": round(json_ms, 1),
            "cold_bytes": len(body),
            "warm_ms": round(warm_ms, 2),
            "warm_same_object": warm is cold,
            "other_user_ms": round(other_ms, 1),
            "other_user_built": other_payload is not cold,
            "nodes": len(cold.get("nodes") or []),
            "edges": len(cold.get("edges") or []),
            "state": cold.get("state"),
        }
    await db.close()
    if args.out:
        Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2))
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
