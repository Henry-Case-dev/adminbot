#!/usr/bin/env python3
"""Read-only production probe #3 for P0 VMQ/MEM-TIME (2026-11-16).

Focus: where the 2-hour period was lost, FTS reconstruction, second attempt.
No writes, no DB copies (mode=ro).
"""
import json
import sqlite3
import subprocess
import time

DB = "/var/www/admin_bot/local_database.db"
CHAT = -1002661910336
OWNER_TS = 1794818031
FOLLOWUP_TS = 1794818741


def ro():
    conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def blk(**kw):
    print(json.dumps(kw, ensure_ascii=True, default=str))


def main():
    conn = ro()
    blk(sec="tables", names=[r[0] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND ("
        "name LIKE '%tool%' OR name LIKE '%output%' OR name LIKE '%history%'"
        " OR name LIKE '%bot%') ORDER BY name").fetchall()])

    # 1. Can the delivered bot text be recovered?
    out_cols = [r[1] for r in conn.execute(
        "PRAGMA table_info(mca_bot_outputs)").fetchall()]
    blk(sec="mca_bot_outputs_cols", cols=out_cols)
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM mca_bot_outputs WHERE tg_message_id = ? OR "
            "message_id = ? ORDER BY rowid DESC LIMIT 5",
            (1219929, 1219929)).fetchall()]
        for r in rows:
            for k in list(r):
                if isinstance(r[k], str) and len(r[k]) > 700:
                    r[k] = r[k][:700] + "..."
        blk(sec="bot_output_row", rows=rows)
    except Exception as exc:
        blk(sec="bot_output_row", error=str(exc))

    # 2. Episode source + follow-up texts.
    rows = [dict(r) for r in conn.execute(
        "SELECT id, tg_message_id, timestamp, user_id, author_name, "
        "substr(text,1,200) AS text FROM smart_messages WHERE chat_id=? AND "
        "tg_message_id IN (1167126, 1219924, 1219964, 1219966)",
        (CHAT,)).fetchall()]
    blk(sec="key_messages", rows=rows)

    # 3. Counts: 2h before request, 1h before follow-up, 2h before follow-up.
    def cnt(a, b):
        return conn.execute(
            "SELECT count(*) FROM smart_messages WHERE chat_id=? AND "
            "timestamp>=? AND timestamp<?", (CHAT, a, b)).fetchone()[0]

    blk(sec="counts",
        h2_before_request=cnt(OWNER_TS - 7200, OWNER_TS),
        h1_before_request=cnt(OWNER_TS - 3600, OWNER_TS),
        h1_before_followup=cnt(FOLLOWUP_TS - 3600, FOLLOWUP_TS),
        h2_before_followup=cnt(FOLLOWUP_TS - 7200, FOLLOWUP_TS),
        last_10min_before_request=cnt(OWNER_TS - 600, OWNER_TS),
        after_request_until_now=cnt(OWNER_TS, int(time.time())))

    # 4. Second attempt trace (08:45:41 request, trace f8e78f5e).
    rows = [dict(r) for r in conn.execute(
        "SELECT id, ts, event_name, outcome, substr(usage_json,1,2600) AS usage "
        "FROM mca_events WHERE trace_id LIKE 'f8e78f5e%' ORDER BY id").fetchall()]
    for r in rows:
        try:
            u = json.loads(r["usage"])
            if r["event_name"] == "direct_turn_context":
                r["usage"] = {k: u.get(k) for k in (
                    "trigger", "source_message_id", "clock_timezone",
                    "clock_timezone_source", "clock_as_of_utc", "l1",
                    "tool_rounds", "tool_degraded", "tools", "llm_calls")}
            elif r["event_name"] == "direct_turn_selection":
                r["usage"] = {"counts": u.get("counts"),
                              "blocks": [{k: b.get(k) for k in
                                          ("kind", "tokens", "source_ids")}
                                         for b in (u.get("blocks") or [])]}
        except Exception:
            pass
    blk(sec="trace2", rows=rows)

    # 5. FTS reconstruction (approximation: exact tool args are not logged).
    since = OWNER_TS - 12 * 3600
    fts_sql = (
        "SELECT sm.id, sm.tg_message_id, sm.timestamp, sm.author_name, "
        "substr(sm.text,1,90) t, bm25(smart_messages_fts) rank "
        "FROM smart_messages_fts JOIN smart_messages sm "
        "ON sm.id = smart_messages_fts.rowid "
        "WHERE smart_messages_fts MATCH ? AND sm.chat_id = ? ORDER BY rank "
        "LIMIT 80")
    variants = {
        "owner_text": ["\u0431\u043e\u0442", "\u0447\u0435",
                       "\u0431\u044b\u043b\u043e", "\u0437\u0430",
                       "\u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0435",
                       "\u043f\u0430\u0440\u0443", "\u0447\u0430\u0441\u043e\u0432"],
        "period_only": ["\u043f\u043e\u0441\u043b\u0435\u0434\u043d\u0438\u0435",
                        "\u043f\u0430\u0440\u0443", "\u0447\u0430\u0441\u043e\u0432"],
        "what_happened": ["\u0447\u0442\u043e", "\u0431\u044b\u043b\u043e",
                          "\u043f\u0440\u043e\u0438\u0441\u0445\u043e\u0434\u0438\u043b\u043e",
                          "\u0447\u0430\u0442\u0435", "\u0447\u0430\u0441\u043e\u0432"],
    }
    out = {}
    for name, kws in variants.items():
        expr = " OR ".join('"%s"*' % k for k in kws)
        try:
            rows = [dict(r) for r in conn.execute(
                fts_sql, (expr, CHAT)).fetchall()]
            recent = [r for r in rows if int(r["timestamp"] or 0) >= since]
            out[name] = {"expr": expr, "top80": len(rows),
                         "in_12h": len(recent),
                         "rows": recent[:6],
                         "top3_any": rows[:3]}
        except Exception as exc:
            out[name] = {"expr": expr, "error": str(exc)}
    blk(sec="fts_reconstruction", since=since, data=out)
    conn.close()


if __name__ == "__main__":
    main()
