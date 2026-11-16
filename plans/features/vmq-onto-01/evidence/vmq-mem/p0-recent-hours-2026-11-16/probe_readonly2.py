#!/usr/bin/env python3
"""Read-only production probe #2 for P0 VMQ/MEM-TIME (2026-11-16).

Target turn: trace a90a065e (owner msg tg 1219924, 2026-11-16T08:33:51Z).
No writes, no DB copies (mode=ro).
"""
import json
import sqlite3
import subprocess
import sys

DB = "/var/www/admin_bot/local_database.db"
CHAT = -1002661910336
TRACE_PREFIX = "a90a065e"
OWNER_TS = 1794818031


def sh(cmd):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True,
                           timeout=40)
        return (r.stdout or "") + (("\n[stderr] " + r.stderr[:400])
                                   if r.stderr else "")
    except Exception as exc:
        return "ERR:%s" % exc


def ro():
    conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def blk(**kw):
    print(json.dumps(kw, ensure_ascii=True, default=str))


def main():
    conn = ro()

    # 1. Full trace payloads for the target trace.
    rows = [dict(r) for r in conn.execute(
        "SELECT id, ts, event_name, outcome, trace_id, usage_json "
        "FROM mca_events WHERE trace_id LIKE ? ORDER BY id",
        (TRACE_PREFIX + "%",)).fetchall()]
    for r in rows:
        try:
            r["usage_json"] = json.loads(r["usage_json"] or "{}")
        except Exception:
            pass
    blk(sec="trace_events", count=len(rows), rows=rows)

    # 2. Chat messages around the incident (bot reply + owner follow-up).
    msgs = [dict(r) for r in conn.execute(
        "SELECT id, tg_message_id, timestamp, user_id, author_name, "
        "substr(text,1,600) AS text, reply_to_id, media_type, message_state, "
        "source_kind, namespace, is_forward FROM smart_messages "
        "WHERE chat_id = ? AND tg_message_id BETWEEN 1219900 AND 1220010 "
        "ORDER BY timestamp", (CHAT,)).fetchall()]
    blk(sec="messages_around", count=len(msgs), rows=msgs)

    # 3. Real 2h inventory before the owner request.
    since = OWNER_TS - 7200
    tot = conn.execute(
        "SELECT count(*) FROM smart_messages WHERE chat_id=? AND "
        "timestamp>=? AND timestamp<?", (CHAT, since, OWNER_TS)).fetchone()[0]
    by_kind = [dict(r) for r in conn.execute(
        "SELECT user_id, author_name, count(*) n FROM smart_messages "
        "WHERE chat_id=? AND timestamp>=? AND timestamp<? "
        "GROUP BY 1,2 ORDER BY n DESC", (CHAT, since, OWNER_TS)).fetchall()]
    buckets = [dict(r) for r in conn.execute(
        "SELECT (timestamp-?)/600 AS bucket, count(*) n, min(timestamp) a, "
        "max(timestamp) b FROM smart_messages WHERE chat_id=? AND "
        "timestamp>=? AND timestamp<? GROUP BY bucket ORDER BY bucket",
        (since, CHAT, since, OWNER_TS)).fetchall()]
    timeline = [dict(r) for r in conn.execute(
        "SELECT tg_message_id, timestamp, user_id, author_name, "
        "substr(text,1,70) t FROM smart_messages WHERE chat_id=? AND "
        "timestamp>=? AND timestamp<? ORDER BY timestamp",
        (CHAT, since, OWNER_TS)).fetchall()]
    blk(sec="window_2h", since=since, until=OWNER_TS, total=tot,
        by_kind=by_kind, buckets=buckets, timeline=timeline)

    # 4. Same window split: only human messages / only non-empty text.
    split = [dict(r) for r in conn.execute(
        "SELECT sum(case when user_id=5885953495 then 1 else 0 end) owner, "
        "sum(case when length(coalesce(text,''))>0 then 1 else 0 end) nonempty "
        "FROM smart_messages WHERE chat_id=? AND timestamp>=? AND timestamp<?",
        (CHAT, since, OWNER_TS)).fetchall()]
    blk(sec="window_2h_split", rows=split)

    # 5. Window used by the turn trace: how many rows in 06:33..08:34 UTC.
    conn.close()

    # 6. Effective timezone config (env + postgres settings if reachable).
    blk(sec="env_tz", out=sh(
        "cd /var/www/admin_bot && grep -nE '^(SUMMARY_TIMEZONE|CHAT_TIMEZONE|"
        "GOODMORNING_TZ)=' .env 2>/dev/null || echo 'no-tz-keys-in-env'"))
    blk(sec="pg_settings", out=sh(
        "docker exec adminbot-postgres psql -U adminbot -d adminbot -tAc "
        "\"select key, value from bot_settings where key like "
        "'%timezone%' order by key\" 2>&1 | head -20"))

    # 7. Journal lines for the trace (full payloads) + l1/decision lines near.
    blk(sec="journal_trace", out=sh(
        "journalctl -u admin_bot --since '2026-11-16 08:30' --until "
        "'2026-11-16 08:40' --no-pager 2>/dev/null | grep -E "
        "'a90a065e' | tail -c 26000"))
    blk(sec="journal_l1_window", out=sh(
        "journalctl -u admin_bot --since '2026-11-16 08:33' --until "
        "'2026-11-16 08:36' --no-pager 2>/dev/null | grep -E "
        "'\\[direct\\]|\\[decision\\]|l1 |tool' | tail -c 9000"))


if __name__ == "__main__":
    main()
