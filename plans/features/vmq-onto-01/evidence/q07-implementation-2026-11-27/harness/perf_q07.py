"""Measure the Q-07 snapshot cost on the T9 fixture (cold + warm p95)."""
import asyncio
import json
import os
import sys
import time

WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-0049402c"
sys.path.insert(0, WT)
os.chdir(WT)

from services import mca_random_source as mrs  # noqa: E402
from services.database import DatabaseService  # noqa: E402

NOW = int(time.time())


def spread(total, cells):
    base, extra = divmod(total, cells)
    return [base + (1 if i < extra else 0) for i in range(cells)]


def rows(cells, counts, prefix):
    out = []
    for position, (ref, count) in enumerate(zip(cells, counts)):
        for index in range(count):
            out.append({
                "draw_id": "%s-%s-%d" % (prefix, ref, index),
                "created_at": NOW - 600,
                "chat_id": 1, "purpose": "memory_recall", "source": "quantum",
                "provider": "python-random", "batch_id": None,
                "value": float(index),
                "candidates_json": json.dumps(list(cells)),
                "pool_size": len(cells), "probability": None,
                "policy_version": "mca10a-v1",
                "selected_id": str(position), "fallback_reason": None,
                "config_version": "2.58.255",
            })
    return out


async def main():
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                        "perf-q07.sqlite")
    if os.path.exists(path):
        os.remove(path)
    db = DatabaseService(path)
    await db.initialize()
    store = mrs.RandomStore(db)
    journal = []
    for index in range(6):
        cells = tuple("m%d:%03d" % (index, i) for i in range(40))
        journal.extend(rows(cells, spread(400, 40), "g%d" % index))
    journal.extend([{**rows(("a", "b"), (0, 0), "pad")[0]}] if False else [])
    for index in range(2600):
        journal.append({
            "draw_id": "prob-%d" % index, "created_at": NOW - 7200,
            "chat_id": 1, "purpose": "nostalgia_schedule", "source": "quantum",
            "provider": "python-random", "batch_id": None, "value": 0.5,
            "candidates_json": None, "pool_size": None, "probability": 0.3,
            "policy_version": "mca10a-v1", "selected_id": None,
            "fallback_reason": None, "config_version": "2.58.255"})
    await store.journal_many(journal)
    service = mrs.RandomSourceService(db)
    mrs._FIELD_NULL_CACHE.clear()
    started = time.perf_counter()
    snap = await service.field_snapshot()
    cold = time.perf_counter() - started
    durations = []
    for _ in range(20):
        began = time.perf_counter()
        await service.field_snapshot()
        durations.append(time.perf_counter() - began)
    durations.sort()
    out = {"rows": snap["records"]["rows"], "used": snap["records"]["used"],
           "maps": snap["maps"], "cold_seconds": round(cold, 4),
           "warm_p50_seconds": round(durations[9], 4),
           "warm_p95_seconds": round(durations[int(0.95 * 19)], 4)}
    print(json.dumps(out))
    await db.close()
    os.remove(path)


asyncio.run(main())
