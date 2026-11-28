"""SELF-DIAG-01 live read-only probe on 2.58.274 (2026-11-28).

Read-only: HTTP GET only (HMAC init-data auth), PostgreSQL SELECT for the
settings fingerprint, SQLite opened with mode=ro + PRAGMA query_only,
journalctl read. No writes, no chat messages, no settings changes, no
diagnostic runs started.
"""
import asyncio
import datetime
import hashlib
import hmac
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

APP = "/var/www/admin_bot"
OUT = {}


def utc():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def load_env():
    try:
        for line in open(APP + "/.env", encoding="utf-8", errors="replace"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
    except OSError:
        pass


def http_get(path, uid, *, chat=None):
    import config.settings as cfgmod
    base = "http://127.0.0.1:%d" % int(os.getenv("WEB_PORT", "8000"))
    fields = {"auth_date": str(int(time.time())), "query_id": "AAHlive28",
              "user": json.dumps({"id": int(uid), "first_name": "probe",
                                  "username": "probe"},
                                 separators=(",", ":"), sort_keys=True)}
    dcs = "\n".join("%s=%s" % (k, fields[k]) for k in sorted(fields))
    secret = hmac.new(b"WebAppData", cfgmod.settings.API_TOKEN.encode(),
                      hashlib.sha256).digest()
    digest = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
    qs = urllib.parse.urlencode(dict(fields, hash=digest))
    headers = {"X-Telegram-Init-Data": qs}
    if chat is not None:
        headers["X-Chat-Id"] = str(chat)
    req = urllib.request.Request(base + path, headers=headers)
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, resp.read(), round(time.time() - t0, 2)
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read(), round(time.time() - t0, 2)
    except Exception as exc:
        return None, json.dumps({"client_error": type(exc).__name__}).encode(), None


def pick(src, keys):
    if not isinstance(src, dict):
        return src
    return {k: src.get(k) for k in keys if k in src}


async def pg_fingerprint():
    import asyncpg
    dsn = os.environ.get("POSTGRES_DSN", "")
    if not dsn:
        return {"error": "no_dsn"}
    conn = await asyncpg.connect(dsn, timeout=10)
    try:
        rows = await conn.fetch(
            "SELECT key, value::text AS v, updated_at FROM bot_settings")
    finally:
        await conn.close()
    kv = sorted((r["key"], r["v"], str(r["updated_at"])) for r in rows)
    body = "\n".join("%s=%s" % (k, v) for k, v, _ in kv)
    return {
        "rows": len(kv),
        "md5": hashlib.md5(body.encode()).hexdigest(),
        "max_updated_at": max((u for _, _, u in kv), default="-"),
        "prompt_keys": sum(1 for k, _, _ in kv if k.startswith("prompts.")),
    }


def sqlite_conn():
    con = sqlite3.connect("file:%s/local_database.db?mode=ro" % APP, uri=True)
    con.execute("PRAGMA query_only=ON")
    return con


def main():
    os.chdir(APP)
    sys.path.insert(0, APP)
    load_env()
    import config.settings as cfgmod
    OUT["captured_utc"] = utc()

    def sh(cmd):
        return subprocess.run(cmd, capture_output=True, text=True,
                              timeout=60).stdout.strip()

    ident = {
        "git_head": sh(["git", "rev-parse", "HEAD"]),
        "git_ref": sh(["git", "symbolic-ref", "-q", "HEAD"]),
        "git_tree": sh(["git", "rev-parse", "HEAD:"]),
        "git_dirty_tracked": sh(["git", "status", "--porcelain",
                                 "--untracked-files=no"]),
    }
    try:
        ident["manifest"] = json.load(open(APP + "/.deploy/release.json",
                                           encoding="utf-8"))
    except Exception as exc:
        ident["manifest_error"] = type(exc).__name__
    ident["unit"] = sh(["systemctl", "is-active", "admin_bot"])
    ident["nrestarts"] = sh(["systemctl", "show", "-p", "NRestarts",
                             "--value", "admin_bot"])
    ident["main_pid"] = sh(["systemctl", "show", "-p", "MainPID",
                            "--value", "admin_bot"])
    ident["bot_procs"] = sh(["bash", "-lc",
                             "pgrep -fc 'python.*bot.py' || true"])
    ident["healthz_local"] = sh(["curl", "-s", "--max-time", "5",
                                 "http://127.0.0.1:8000/healthz"])
    ident["healthz_public"] = sh(["curl", "-s", "--max-time", "10",
                                  "https://admin-bot.duckdns.org/healthz"])
    ident["disk"] = sh(["bash", "-lc", "df -h / | tail -1"])
    ident["app_version"] = cfgmod.APP_VERSION
    ident["admin_user_id_is_default"] = (
        int(cfgmod.settings.ADMIN_USER_ID) == 5885953495)
    OUT["identity"] = ident
    admin = int(cfgmod.settings.ADMIN_USER_ID)

    # ---------- settings fingerprint (PostgreSQL) ----------
    fp_before = asyncio.run(pg_fingerprint())
    OUT["settings_before"] = fp_before

    # ---------- GET payloads ----------
    get = {}
    status, body, secs = http_get("/api/status", admin)
    get["status"] = {"http": status, "seconds": secs}
    if status == 200:
        data = json.loads(body)
        get["status"]["bot"] = pick(data.get("bot") or {},
                                    ("version", "pid", "uptime_seconds",
                                     "started_at"))
    status, body, secs = http_get("/api/status/self-diagnosis", admin)
    sd = {"http": status, "seconds": secs, "bytes": len(body)}
    if status == 200:
        data = json.loads(body)
        an = data.get("analytics") or {}
        rt = data.get("runtime") or {}
        sd["available"] = data.get("available")
        sd["runtime"] = pick(rt, ("app_version", "pid", "started_at",
                                  "uptime_seconds", "deployed_sha",
                                  "checkout_sha", "log_backend",
                                  "runtime_type"))
        sd["analytics"] = {
            "window_hours": an.get("window_hours"),
            "incidents": an.get("incidents"),
            "observed_vs_hypothesis": an.get("observed_vs_hypothesis"),
            "golden_eval": an.get("golden_eval"),
            "code_checks": an.get("code_checks"),
            "event_counts": an.get("event_counts"),
            "queue_growth": an.get("queue_growth"),
            "secret_value_disclosures": an.get("secret_value_disclosures"),
        }
        srcs = data.get("sources") or []
        kinds, hist = {}, {}
        for s in srcs:
            fk = s.get("fact_kind")
            kinds[fk] = kinds.get(fk, 0) + 1
            st = s.get("status")
            hist[st] = hist.get(st, 0) + 1
        sd["sources"] = {"count": len(srcs), "fact_kinds": kinds,
                         "status_hist": hist}
        sd["missing_evidence_count"] = (
            (data.get("missing_evidence") or {}).get("count"))
        sd["code_check"] = data.get("code_check")
        sd["jobs_present"] = data.get("jobs") is not None
    else:
        sd["body_head"] = body[:300].decode("utf-8", "replace")
    get["self_diagnosis"] = sd
    OUT["http"] = get

    # ---------- DB read-only inventory (SQLite) ----------
    con = sqlite_conn()
    db_out = {}
    now = int(time.time())
    ev_names = ["checkup_triggered", "inspect_runtime_called",
                "read_source_verified", "code_unavailable",
                "read_source_attempted", "prompt_readback_requested",
                "prompt_readback_allowed", "prompt_readback_denied",
                "self_diag_golden_run"]
    for label, since in (("24h", now - 86400), ("7d", now - 7 * 86400)):
        q = ("SELECT event_name, COUNT(*) FROM mca_events WHERE ts >= ? "
             "AND event_name IN (%s) GROUP BY event_name"
             % ",".join("?" * len(ev_names)))
        db_out["counts_" + label] = dict(con.execute(
            q, [since] + ev_names).fetchall())
    db_out["mca_window"] = {
        "total_24h": con.execute("SELECT COUNT(*) FROM mca_events WHERE ts >= ?",
                                 (now - 86400,)).fetchone()[0],
        "max_ts": con.execute("SELECT MAX(ts) FROM mca_events").fetchone()[0],
    }

    def rows(sql, params=(), limit=8):
        cur = con.execute(sql + " LIMIT %d" % limit, params)
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]

    db_out["last_checkup"] = rows(
        "SELECT id, ts, outcome, status, level, duration_ms, chat_id, "
        "substr(COALESCE(source_ref_json,''),1,400) AS src FROM mca_events "
        "WHERE event_name='checkup_triggered' ORDER BY ts DESC")
    db_out["last_golden"] = rows(
        "SELECT id, ts, outcome, "
        "substr(COALESCE(source_ref_json,''),1,400) AS src FROM mca_events "
        "WHERE event_name='self_diag_golden_run' ORDER BY ts DESC", limit=5)
    db_out["last_reads"] = rows(
        "SELECT id, ts, event_name, outcome, stage, "
        "substr(COALESCE(source_ref_json,''),1,300) AS src FROM mca_events "
        "WHERE event_name IN ('read_source_verified','code_unavailable') "
        "ORDER BY ts DESC", limit=6)
    db_out["last_prompt_readback"] = rows(
        "SELECT id, ts, event_name, outcome, status, chat_id, "
        "substr(COALESCE(source_ref_json,''),1,300) AS src FROM mca_events "
        "WHERE event_name LIKE 'prompt_readback%' ORDER BY ts DESC", limit=6)
    try:
        db_out["throttle_checkup"] = rows(
            "SELECT scope, chat_id, user_id, burst_left, last_ts FROM "
            "throttle_state WHERE scope='checkup' ORDER BY last_ts DESC",
            limit=10)
    except Exception as exc:
        db_out["throttle_checkup"] = {"error": type(exc).__name__}
    db_out["tables"] = sorted(r[0] for r in con.execute(
        "SELECT name FROM sqlite_master WHERE type='table'").fetchall())
    db_out["user_version"] = con.execute("PRAGMA user_version").fetchone()[0]
    con.close()
    OUT["db"] = db_out

    # ---------- journal since deploy ----------
    deployed_at = (ident.get("manifest") or {}).get("deployed_at") or ""
    since = deployed_at.replace("T", " ")[:19] if deployed_at else ""
    j = {"since": since}
    if since:
        raw = subprocess.run(
            ["journalctl", "-u", "admin_bot", "--since", since,
             "--no-pager", "-o", "cat"],
            capture_output=True, text=True, timeout=180).stdout
        lines = raw.splitlines()
        j["lines"] = len(lines)

        def cnt(pat):
            rx = re.compile(pat, re.IGNORECASE)
            return sum(1 for ln in lines if rx.search(ln))

        j["traceback"] = cnt(r"traceback")
        j["critical"] = cnt(r"\bCRITICAL\b")
        j["sql_err"] = cnt(r"sqlite3\.(Operational|Integrity|Database)Error|"
                           r"asyncpg\.|sqlalchemy\.exc|ProgrammingError")
        j["checkup_lines"] = cnt(r"checkup")
        j["prompt_readback_lines"] = cnt(r"prompt_readback|prompt readback")
        j["cooldown_lines"] = cnt(r"cooldown")
        j["analytics_calls"] = cnt(r"self-diagnosis|self_diagnosis")
        samples = {}
        for key, pat in (
                ("checkup", r"checkup"),
                ("cooldown", r"cooldown"),
                ("readback", r"prompt_readback"),
                ("error", r"\bERROR\b")):
            rx = re.compile(pat, re.IGNORECASE)
            hit = [ln for ln in lines if rx.search(ln)]
            samples[key] = {
                "count": len(hit),
                "tail": [ln[:200] for ln in hit[-4:]],
            }
        j["samples"] = samples
    OUT["journal"] = j

    # ---------- post fingerprint ----------
    OUT["settings_after"] = asyncio.run(pg_fingerprint())
    OUT["settings_unchanged"] = OUT["settings_before"] == OUT["settings_after"]
    print(json.dumps(OUT, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
