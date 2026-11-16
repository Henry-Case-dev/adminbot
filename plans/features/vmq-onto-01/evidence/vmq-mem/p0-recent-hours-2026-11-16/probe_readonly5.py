#!/usr/bin/env python3
"""Read-only production probe #5: effective window/timezone settings."""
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


def blk(**kw):
    print(json.dumps(kw, ensure_ascii=True, default=str))


blk(sec="pg_limits", out=sh(
    "docker exec adminbot-postgres psql -U adminbot -d adminbot -tAc \""
    "select key, value from bot_settings where key like 'limits.%' "
    "order by key\" 2>&1 | head -40"))
blk(sec="env_keys", out=sh(
    "cd /var/www/admin_bot && grep -nE '^(CHAT_FRESH_TAIL_MIN_MESSAGES|"
    "SUMMARY_WINDOW_HOURS|SUMMARY_MAX_WINDOW_MESSAGES|"
    "CHAT_CONTEXT_BUDGET_TOKENS|CHAT_CONTEXT_FILL_RATIO)=' .env 2>/dev/null "
    "|| echo 'none-of-listed-in-env'"))
blk(sec="chat_params", out=sh(
    "docker exec adminbot-postgres psql -U adminbot -d adminbot -tAc \""
    "select chat_id, key, value from chat_params where chat_id = "
    "-1002661910336 and key like '%timezone%'\" 2>&1 | head -10"))
