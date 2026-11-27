"""VMQ-NEXT-01 production journal read (read-only) after 2.58.243.

One journalctl pass over the window, parsed in-process. No writes, no temp
files, no provider calls. Prints only the counters this row needs: the
`direct: rag block` lines (period_kept / period_kept_despite_empty /
period_vector_leg / vector_pool_miss / subject_proxy / memory_policy) and
pattern counts.
"""
import datetime
import json
import subprocess

SINCE = "2026-11-24 16:07:06"
PATTERNS = {
    "direct: rag block |": "rag",
    "direct: rag block absent": "absent",
    "direct: rag block inserted": "inserted",
    "period vector leg not accepted": "vector_leg_not_accepted",
    "unified rag retrieval failed": "unified_failed",
    "rag facts failed": "rag_facts_failed",
}

proc = subprocess.Popen(
    ["journalctl", "-u", "admin_bot", "--since", SINCE, "--no-pager",
     "-o", "short-iso"],
    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    encoding="utf-8", errors="replace")
rag, counts = [], {v: 0 for v in PATTERNS.values()}
for line in proc.stdout:
    line = line.rstrip("\n")
    for pat, key in PATTERNS.items():
        if pat in line:
            counts[key] += 1
            if key == "rag":
                rag.append(line)
            break
proc.wait()

out = {"since": SINCE,
       "collected_utc": datetime.datetime.now(
           datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
       "counts": counts, "rag_lines_n": len(rag), "rag_lines": rag}
print(json.dumps(out, ensure_ascii=False, indent=1))
