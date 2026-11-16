#!/usr/bin/env python3
"""Read-only production probe #1 for P0 VMQ/MEM-TIME (2026-11-16).

No writes, no DB copies: SQLite opens with mode=ro. Prints bounded JSON.
"""
import json
import os
import sqlite3
import subprocess
import sys
import time

DB = "/var/www/admin_bot/local_database.db"
CHAT = -1002661910336
APP = "/var/www/admin_bot"


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True,
                              timeout=25).stdout.strip()
    except Exception as exc:  # pragma: no cover
        return "ERR:%s" % exc


def ro():
    conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def cols(conn, table):
    try:
        return [r[1] for r in conn.execute(
            "PRAGMA table_info(%s)" % table).fetchall()]
    except Exception:
        return []


def blk(**kw):
    print(json.dumps(kw, ensure_ascii=True, default=str))


def main():
    blk(sec="env", generated_at_utc=time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                 time.gmtime()),
        hostname=sh("hostname"),
        date_utc=sh("date -u +%Y-%m-%dT%H:%M:%SZ"),
        date_local=sh("date +'%Y-%m-%dT%H:%M:%S %z'"),
        git_head=sh("cd %s && git rev-parse HEAD" % APP),
        git_branch=sh("cd %s && git rev-parse --abbrev-ref HEAD" % APP),
        unit_active=sh("systemctl is-active admin_bot"),
        db_size=os.path.getsize(DB) if os.path.exists(DB) else None)

    conn = ro()
    sc = {"mca_events": cols(conn, "mca_events"),
          "smart_messages": cols(conn, "smart_messages"),
          "chat_settings_tables": [r[0] for r in conn.execute(
              "SELECT name FROM sqlite_master WHERE type='table' AND ("
              "name LIKE '%setting%' OR name LIKE '%config%' OR "
              "name LIKE '%profile%') ORDER BY name").fetchall()]}
    blk(sec="schema", **sc)

    pat_hours = "\u043f\u0430\u0440\u0443 \u0447\u0430\u0441\u043e\u0432"
    pat_last = "\u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0435 " + pat_hours
    pat_what = "\u0447\u0435 \u0431\u044b\u043b\u043e"
    rows = [dict(r) for r in conn.execute(
        "SELECT id, user_id, chat_id, substr(text,1,220) AS text, "
        "reply_to_id, timestamp, media_type, author_name, tg_message_id, "
        "origin_type FROM smart_messages WHERE chat_id = ? AND ("
        "text LIKE ? OR text LIKE ? OR text LIKE ?) "
        "ORDER BY timestamp DESC LIMIT 20",
        (CHAT, "%" + pat_last + "%", "%" + pat_what + "%",
         "%" + pat_hours + "%")).fetchall()]
    blk(sec="messages_match", count=len(rows), rows=rows)

    # typeof() sanity for time columns (decides bound representation)
    def ts_kind(table, col):
        try:
            row = conn.execute(
                "SELECT typeof(%s) FROM %s WHERE %s IS NOT NULL LIMIT 1"
                % (col, table, col)).fetchone()
            return row[0] if row else "empty"
        except Exception as exc:
            return "err:%s" % exc

    tinfo = {"smart_messages.timestamp": ts_kind("smart_messages", "timestamp"),
             "mca_events.ts": ts_kind("mca_events", "ts")}
    blk(sec="ts_typeof", kinds=tinfo)

    ev_cols = sc["mca_events"]
    ev = []
    if "usage_json" in ev_cols and "ts" in ev_cols:
        since, until = "2026-11-16T00:00:00Z", "2026-11-17T00:00:00Z"
        if tinfo["mca_events.ts"] in ("integer", "real"):
            import calendar
            since = calendar.timegm(time.strptime("2026-11-16", "%Y-%m-%d"))
            until = since + 86400
        q = ("SELECT id, ts, event_name, trace_id, outcome, component, stage, "
             "substr(usage_json,1,4000) AS usage FROM mca_events "
             "WHERE chat_id = ? AND ts >= ? AND ts < ? "
             "AND event_name LIKE 'direct_turn%' ORDER BY ts, id LIMIT 120")
        ev = [dict(r) for r in conn.execute(q, (CHAT, since, until)).fetchall()]
    blk(sec="events", count=len(ev), rows=ev)

    cfg = []
    for table in sc["chat_settings_tables"]:
        tcols = cols(conn, table)
        if not any("timezone" in c.lower() for c in tcols):
            continue
        hit = [c for c in tcols if c.lower() in (
            "id", "key", "name", "value", "json", "chat_id", "profile")
            or "timezone" in c.lower()]
        try:
            for r in conn.execute(
                    "SELECT %s FROM %s LIMIT 200" % (", ".join(hit), table)
            ).fetchall():
                cfg.append({"table": table, "row": dict(r)})
        except Exception as exc:
            cfg.append({"table": table, "error": str(exc)})
    blk(sec="config_timezone", count=len(cfg), rows=cfg[:60])

    conn.close()

    blk(sec="journal_probe", head=sh(
        "journalctl -u admin_bot --since '2026-11-16 00:00' "
        "--until '2026-11-17 00:00' --no-pager 2>/dev/null | "
        "grep -c -- '%d'" % CHAT),
        tail=sh(
            "journalctl -u admin_bot --since '2026-11-16 00:00' "
            "--until '2026-11-17 00:00' --no-pager 2>/dev/null | "
            "grep -- '%d' | tail -c 6000" % CHAT))


if __name__ == "__main__":
    main()
