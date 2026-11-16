#!/usr/bin/env python3
"""Read-only production probe #6: summary window limits, timezone keys."""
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


print(json.dumps({"sec": "pg_summary_limits", "out": sh(
    "docker exec adminbot-postgres psql -U adminbot -d adminbot -tAc \""
    "select key, value from bot_settings where key in "
    "('limits.summary_window_hours','limits.summary_max_window_messages',"
    "'limits.summary_timezone','limits.chat_timezone',"
    "'limits.summary_max_chars','limits.summary_min_messages') "
    "order by key\" 2>&1")}, ensure_ascii=True))
