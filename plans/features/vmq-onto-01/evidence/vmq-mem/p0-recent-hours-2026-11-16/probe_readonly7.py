#!/usr/bin/env python3
"""Read-only production probe #7: composer CONTEXT_* events for the turn."""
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


print(json.dumps({"sec": "journal_context", "out": sh(
    "journalctl -u admin_bot --since '2026-11-16 08:33:50' --until "
    "'2026-11-16 08:34:20' --no-pager 2>/dev/null | grep -E "
    "'CONTEXT_SELECT|CONTEXT_CAPACITY|CONTEXT_PRESSURE|CONTEXT_TAIL|"
    "window_size|speech_projection' | cut -c1-500")}, ensure_ascii=True))
print(json.dumps({"sec": "journal_context2", "out": sh(
    "journalctl -u admin_bot --since '2026-11-16 08:45:40' --until "
    "'2026-11-16 08:46:00' --no-pager 2>/dev/null | grep -E "
    "'CONTEXT_SELECT|CONTEXT_CAPACITY|CONTEXT_PRESSURE|window_size' | "
    "cut -c1-500")}, ensure_ascii=True))
