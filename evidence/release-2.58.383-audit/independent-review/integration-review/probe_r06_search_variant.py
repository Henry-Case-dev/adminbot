#!/usr/bin/env python3
"""Independent R06/combined route variant: simple search command through real
Dispatcher -> Direct semantic L1 -> fast SearchService with active role."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

ROOT = Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-COMBINED-INTEGRATE-2-58--1ba1ec8cd8bd-555026be')
sys.path.insert(0, str(ROOT))

from tests.support.r06_real_world import RealR06World, CHAT_X
from tests.support.r06_personality_sim import BUYERS, ROLES, ACTIVE_ROLE_IDS


async def main():
    out = {}
    async with RealR06World() as w:
        await w.reset()
        doc = await w.activate("A", buyer=BUYERS["igor"], duration=3600,
                               chat_id=CHAT_X)
        w.llm.search_summary_text = "Курс валюты на завтра: 77,77 рубля."
        r = await w.search_turn("Бот, найди курс валюты на завтра")
        calls = [c for c in (r.get("calls") or [])
                 if str((c.get("kwargs") or {}).get("module") or "")
                 == "search_service"
                 and str((c.get("kwargs") or {}).get("step") or "") != "rerank"]
        system = w.system_text(calls[-1]) if calls else ""
        role_text = ROLES["A"]
        out["search_variant"] = {
            "role_active": bool(doc and doc.get("core_text") == role_text),
            "delivered": r.get("delivered"),
            "summary_delivered": "77,77" in "".join(r.get("delivered") or []),
            "search_service_calls": len(calls),
            "role_exact_once": (system.count(role_text) == 1
                                and all(ROLES[x] not in system
                                        for x in ACTIVE_ROLE_IDS
                                        if x != "A")),
            "foreign_roles": [x for x in ACTIVE_ROLE_IDS
                              if x != "A" and ROLES[x] in system],
            "delivered_count": len(r.get("delivered") or []),
        }
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))


if __name__ == "__main__":
    asyncio.run(main())
