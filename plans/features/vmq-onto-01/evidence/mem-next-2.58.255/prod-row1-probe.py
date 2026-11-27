"""VMQ-NEXT-01 production observation (read-only) on the deployed build.

Runs on the production host with the stdlib only: one read-only SQLite
connection (`mode=ro` + `PRAGMA query_only=ON`) and one `journalctl` read.
No writes, no restart, no temp files, no provider calls.

Window: everything after the 2.58.243 deploy (2026-11-24T16:07:06Z), which is
the release that landed VMQ-MEM RC1-RC7.
"""
import datetime
import json
import os
import re
import sqlite3
import subprocess
import sys

DB = "/var/www/admin_bot/local_database.db"
REPO = "/var/www/admin_bot"
SINCE = "2026-11-24T16:07:06Z"
SINCE_EPOCH = int(datetime.datetime(
    2026, 11, 24, 16, 7, 6, tzinfo=datetime.timezone.utc).timestamp())


def sh(cmd, timeout=60):
    try:
        return subprocess.check_output(cmd, shell=True, text=True,
                                       timeout=timeout,
                                       stderr=subprocess.DEVNULL).strip()
    except Exception as exc:
        return "ERR:%s" % exc


def iso(ts):
    try:
        return datetime.datetime.fromtimestamp(
            int(ts), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:
        return str(ts)


out = {"window_since": SINCE, "since_epoch": SINCE_EPOCH}
out["host"] = sh("hostname")
out["server_utc"] = sh("date -u +%Y-%m-%dT%H:%M:%SZ")
out["git_head"] = sh("git -C %s rev-parse HEAD" % REPO)
out["git_branch"] = sh("git -C %s rev-parse --abbrev-ref HEAD" % REPO)
out["unit"] = sh("systemctl show admin_bot -p MainPID -p NRestarts "
                 "-p ActiveEnterTimestamp -p ExecMainStartTimestamp")
web_port = sh("grep -m1 '^WEB_PORT=' %s/.env | cut -d= -f2" % REPO)
out["web_port"] = web_port
out["health"] = sh("curl -s -m 5 http://127.0.0.1:%s/healthz" % web_port, 15)
out["db_bytes"] = sh("stat -c %%s %s" % DB)
out["df_tmp"] = sh("df -h /tmp | tail -1")
out["df_root"] = sh("df -h / | tail -1")
out["mem"] = sh("free -m | sed -n '1,2p'")

con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=15)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
cur = con.cursor()
out["sqlite"] = {
    "user_version": cur.execute("PRAGMA user_version").fetchone()[0],
    "tables": cur.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0],
    "mca_events_total": cur.execute("SELECT COUNT(*) FROM mca_events").fetchone()[0],
    "mca_events_max_ts": iso(cur.execute("SELECT MAX(ts) FROM mca_events").fetchone()[0]),
}

# --- turn events in the window -------------------------------------------
cur2 = con.cursor()
cur2.execute(
    "SELECT event_name, COUNT(*) AS n FROM mca_events WHERE ts >= ? "
    "AND (event_name LIKE 'direct_turn%' OR event_name LIKE '%turn%') "
    "GROUP BY event_name ORDER BY n DESC", (SINCE_EPOCH,))
out["turn_event_names"] = [dict(r) for r in cur2.fetchall()]

cur2.execute(
    "SELECT ts, event_name, chat_id, trace_id, outcome, stage, level "
    "FROM mca_events WHERE ts >= ? AND event_name LIKE 'direct_turn%' "
    "ORDER BY ts", (SINCE_EPOCH,))
turns = [dict(r) for r in cur2.fetchall()]
for t in turns:
    t["ts_iso"] = iso(t["ts"])
out["turn_events"] = turns
out["turn_events_n"] = len(turns)
traces = sorted({t["trace_id"] for t in turns if t["trace_id"]})
out["turn_traces"] = traces
out["turn_traces_n"] = len(traces)
by_kind = {}
for t in turns:
    by_kind.setdefault(t["event_name"], []).append(t["ts_iso"])
out["turn_events_by_kind_span"] = {
    k: {"n": len(v), "first": v[0], "last": v[-1]} for k, v in by_kind.items()}

# --- durable period_fill rows -------------------------------------------
cur2.execute(
    "SELECT ts, event_name, component, stage, chat_id, trace_id, outcome, "
    "usage_json FROM mca_events WHERE ts >= ? "
    "AND usage_json LIKE '%\"period_fill\"%' ORDER BY ts", (SINCE_EPOCH,))
pf = []
for r in cur2.fetchall():
    d = dict(r)
    d["ts_iso"] = iso(d["ts"])
    try:
        u = json.loads(d.pop("usage_json") or "{}")
    except Exception:
        u = {}
    d["period_fill"] = u.get("period_fill")
    d["usage_keys"] = sorted(u.keys())
    pf.append(d)
out["period_fill_rows_window"] = pf
out["period_fill_rows_window_n"] = len(pf)

cur2.execute(
    "SELECT ts, event_name, chat_id, trace_id, usage_json FROM mca_events "
    "WHERE usage_json LIKE '%\"period_fill\"%' ORDER BY ts DESC LIMIT 5")
pn = []
for r in cur2.fetchall():
    d = dict(r)
    d["ts_iso"] = iso(d["ts"])
    try:
        u = json.loads(d.pop("usage_json") or "{}")
    except Exception:
        u = {}
    d["period_fill"] = u.get("period_fill")
    pn.append(d)
out["period_fill_last5_alltime"] = pn

for key in ("turn_events", "period_fill_rows_window", "period_fill_last5_alltime"):
    for row in out[key]:
        row.pop("ts", None)
con.close()

# --- journal: one pass over the window ----------------------------------
SINCE_J = "2026-11-24 16:07:06"
code = r'''
import sys, json
rag, rag_absent, not_accepted, unified_failed, block_inserted = [], 0, 0, 0, 0
for line in sys.stdin:
    line = line.rstrip("\n")
    if "direct: rag block |" in line:
        rag.append(line)
    elif "direct: rag block absent" in line:
        rag_absent += 1
    elif "period vector leg not accepted" in line:
        not_accepted += 1
    elif "unified rag retrieval failed" in line:
        unified_failed += 1
    elif "direct: rag block inserted" in line:
        block_inserted += 1
print(json.dumps({"rag_lines_n": len(rag), "rag_absent": rag_absent,
                  "vector_leg_not_accepted": not_accepted,
                  "unified_rag_failed": unified_failed,
                  "block_inserted": block_inserted,
                  "rag_lines": rag[:80]}, ensure_ascii=False))
'''
jid = sh("journalctl -u admin_bot --since '%s' --no-pager -o short-iso 2>/dev/null | "
         "python3 -c %s" % (SINCE_J, json.dumps(code)), 180)
try:
    out["journal"] = json.loads(jid)
except Exception:
    out["journal"] = {"raw": jid[:2000]}

print(json.dumps(out, ensure_ascii=False, indent=1))
