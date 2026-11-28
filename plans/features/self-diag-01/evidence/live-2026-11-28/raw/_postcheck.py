"""SELF-DIAG-01 live read-only probe #3 (2026-11-28): post-pass no-side-effect
check after both read-only probes. SELECT only, no writes.
"""
import asyncio
import hashlib
import json
import os
import sqlite3
import subprocess

APP = "/var/www/admin_bot"
OUT = {}


def load_env():
    for line in open(APP + "/.env", encoding="utf-8", errors="replace"):
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True,
                          timeout=60).stdout.strip()


async def pg():
    import asyncpg
    dsn = os.environ.get("POSTGRES_DSN", "")
    conn = await asyncpg.connect(dsn, timeout=10)
    try:
        rows = await conn.fetch(
            "SELECT key, value::text AS v, updated_at FROM bot_settings")
    finally:
        await conn.close()
    kv = sorted((r["key"], r["v"], str(r["updated_at"])) for r in rows)
    body = "\n".join("%s=%s" % (k, v) for k, v, _ in kv)
    return {"rows": len(kv),
            "md5": hashlib.md5(body.encode()).hexdigest(),
            "max_updated_at": max((u for _, _, u in kv), default="-"),
            "prompt_keys": sum(1 for k, _, _ in kv if k.startswith("prompts."))}


def main():
    os.chdir(APP)
    load_env()
    import config.settings as cfgmod
    OUT["app_version"] = cfgmod.APP_VERSION
    OUT["git_head"] = sh(["git", "rev-parse", "HEAD"])
    OUT["git_ref"] = sh(["git", "symbolic-ref", "-q", "HEAD"])
    OUT["git_dirty_tracked"] = sh(["git", "status", "--porcelain",
                                   "--untracked-files=no"])
    OUT["unit"] = sh(["systemctl", "is-active", "admin_bot"])
    OUT["nrestarts"] = sh(["systemctl", "show", "-p", "NRestarts",
                           "--value", "admin_bot"])
    OUT["healthz_local"] = sh(["curl", "-s", "--max-time", "5",
                               "http://127.0.0.1:8000/healthz"])
    OUT["healthz_public"] = sh(["curl", "-s", "--max-time", "10",
                                "https://admin-bot.duckdns.org/healthz"])
    OUT["disk"] = sh(["bash", "-lc", "df -h / | tail -1"])
    OUT["settings"] = asyncio.run(pg())
    con = sqlite3.connect("file:%s/local_database.db?mode=ro" % APP, uri=True)
    con.execute("PRAGMA query_only=ON")
    OUT["sqlite_user_version"] = con.execute(
        "PRAGMA user_version").fetchone()[0]
    OUT["mca_max_id"] = con.execute("SELECT MAX(id) FROM mca_events").fetchone()[0]
    OUT["mca_max_ts"] = con.execute("SELECT MAX(ts) FROM mca_events").fetchone()[0]
    OUT["mca_total"] = con.execute("SELECT COUNT(*) FROM mca_events").fetchone()[0]
    for name in ("checkup_triggered", "inspect_runtime_called",
                 "read_source_verified", "prompt_readback_requested",
                 "self_diag_golden_run"):
        OUT["count_" + name] = con.execute(
            "SELECT COUNT(*) FROM mca_events WHERE event_name=?",
            (name,)).fetchone()[0]
    con.close()
    OUT["journal_since_11_00"] = {
        "traceback": int(sh(["bash", "-lc",
                             "journalctl -u admin_bot --since '2026-11-28 11:00:00' "
                             "--no-pager | grep -ci traceback || true"]) or 0),
        "critical": int(sh(["bash", "-lc",
                            "journalctl -u admin_bot --since '2026-11-28 11:00:00' "
                            "--no-pager | grep -c CRITICAL || true"]) or 0),
        "lines": int(sh(["bash", "-lc",
                         "journalctl -u admin_bot --since '2026-11-28 11:00:00' "
                         "--no-pager | wc -l"]) or 0),
    }
    OUT["tmp_leftovers"] = sh(["bash", "-lc",
                               "ls -d /tmp/_sd1live* /tmp/wt_rb274* 2>/dev/null | wc -l"])
    print(json.dumps(OUT, ensure_ascii=False, indent=1, default=str))


if __name__ == "__main__":
    main()
