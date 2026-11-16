#!/usr/bin/env python3
"""Read-only production probe #8: FTS rag_hits for both turns."""
import json
import subprocess


def sh(cmd):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           timeout=30)
        return ((r.stdout or "") + (("\n[stderr] " + r.stderr[:300])
                                   if r.stderr else "")).strip()
    except Exception as exc:
        return "ERR:%s" % exc


print(json.dumps({"sec": "rag_hits", "out": sh(
    "journalctl -u admin_bot --since '2026-11-16 08:33:55' --until "
    "'2026-11-16 08:46:00' --no-pager 2>/dev/null | grep -E "
    "'rag_hits|get_recent_history' | cut -c1-320")}, ensure_ascii=True))
