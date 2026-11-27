"""Worst case: one map, N = 5000 selections (cold + warm p95)."""
import asyncio
import json
import os
import sys
import tempfile
import time

WT = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\vmq-onto-01-3689dd92710d-0049402c"
sys.path.insert(0, WT)
os.chdir(WT)

from services import mca_random_source as mrs  # noqa: E402

cells = tuple("w:%03d" % i for i in range(50))
counts = [100] * 50
observed = dict(zip(cells, counts))
mrs._FIELD_NULL_CACHE.clear()
started = time.perf_counter()
verdict = mrs.classify_field(cells=list(cells), observed=observed)
cold = time.perf_counter() - started
durations = []
for _ in range(5):
    began = time.perf_counter()
    mrs.classify_field(cells=list(cells), observed=observed)
    durations.append(time.perf_counter() - began)
durations.sort()
print(json.dumps({"M": 50, "N": 5000, "cold_seconds": round(cold, 4),
                  "warm_p50_seconds": round(durations[2], 4),
                  "state": verdict["state"],
                  "null_quantile": verdict["null_quantile"]}))
