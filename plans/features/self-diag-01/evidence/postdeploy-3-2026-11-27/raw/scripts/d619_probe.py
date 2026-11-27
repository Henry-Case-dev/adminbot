"""SELF-DIAG-01 D6-19 residual: one standard golden-eval run on 2.58.257.

Runs the EXISTING `scripts.record_self_diag_golden` module (no new script, no
config change), records rc/stdout/duration, then reads the affected analytics
block (golden_eval / observed_vs_hypothesis / code_checks) back from the live
process over loopback. Also reports exactly which mca_events rows were created.

Read-only except the one standard diagnostic event the script itself writes.
"""
import base64
import datetime
import hashlib
import hmac
import json
import os
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = os.getenv("SD3_ROOT", "/var/www/admin_bot")
EXPECTED_SHA = "9516c912554bb1062f62a63b6689f418c1cb5425"


def now_iso():
    return datetime.datetime.now(datetime.timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def main():
    os.chdir(ROOT)
    sys.path.insert(0, ROOT)
    from config.settings import settings

    out = {"captured_utc": now_iso(), "expected_sha": EXPECTED_SHA}
    db_path = getattr(settings, "DB_PATH", "local_database.db")
    if not os.path.isabs(db_path):
        db_path = os.path.join(ROOT, db_path)

    def git(*args):
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True,
                              text=True, timeout=30).stdout.strip()

    out["identity"] = {
        "git_head": git("rev-parse", "HEAD"),
        "git_dirty_tracked": git("status", "--porcelain", "--untracked-files=no"),
        "version": getattr(settings, "APP_VERSION", None),
        "db_path_basename": os.path.basename(db_path),
    }
    out["identity"]["sha_ok"] = out["identity"]["git_head"] == EXPECTED_SHA
    out["pytest_cache_before"] = os.path.isdir(
        os.path.join(ROOT, ".pytest_cache"))
    out["pycache_before"] = sorted(
        name for name in (".pytest_cache", "tests/__pycache__", "__pycache__")
        if os.path.isdir(os.path.join(ROOT, name)))

    def ro_conn():
        uri = "file:%s?mode=ro" % db_path.replace("\\", "/")
        conn = sqlite3.connect(uri, uri=True, timeout=10)
        conn.row_factory = sqlite3.Row
        return conn

    def event_counts():
        conn = ro_conn()
        try:
            row = conn.execute(
                "SELECT COUNT(*) AS c, MAX(id) AS m FROM mca_events"
            ).fetchone()
            golden = conn.execute(
                "SELECT COUNT(*) AS c FROM mca_events "
                "WHERE event_name = 'self_diag_golden_run'").fetchone()
            return {"total": row["c"], "max_id": row["m"] or 0,
                    "golden_events": golden["c"]}
        finally:
            conn.close()

    before = event_counts()
    out["mca_events_before"] = before

    started = time.monotonic()
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-m", "scripts.record_self_diag_golden"],
        cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
        errors="replace", timeout=900, env=env)
    elapsed = round(time.monotonic() - started, 1)
    out["golden_run"] = {
        "command": "%s -m scripts.record_self_diag_golden" % sys.executable,
        "rc": proc.returncode,
        "seconds": elapsed,
        "stdout": proc.stdout.strip()[:1200],
        "stderr": proc.stderr.strip()[:1200],
    }

    after = event_counts()
    out["mca_events_after"] = after
    created = []
    if after["max_id"] > before["max_id"]:
        conn = ro_conn()
        try:
            rows = conn.execute(
                "SELECT id, ts, event_name, component, stage, level, outcome, "
                "duration_ms, source_ref_json FROM mca_events "
                "WHERE id > ? ORDER BY id", (before["max_id"],)).fetchall()
            for row in rows:
                item = {k: row[k] for k in row.keys()
                        if k != "source_ref_json"}
                try:
                    payload = json.loads(row["source_ref_json"] or "{}")
                except Exception:
                    payload = {"unparsable": True}
                item["payload"] = {k: payload.get(k) for k in
                                   ("schema", "case_total", "passed", "failed",
                                    "skipped", "error", "false_diagnosis",
                                    "code_sha", "dirty", "runner")}
                created.append(item)
        finally:
            conn.close()
    out["mca_events_created"] = created
    out["mca_events_created_count"] = len(created)

    # ---- live analytics read-back (loopback, admin) ----------------------
    base = "http://127.0.0.1:%d" % int(os.getenv("WEB_PORT", "8000"))
    admin = int(os.environ["ADMIN_USER_ID"])

    def init_data(uid):
        fields = {"auth_date": str(int(time.time())), "query_id": "AAHgolden",
                  "user": json.dumps({"id": int(uid), "first_name": "probe",
                                      "username": "probe"},
                                     separators=(",", ":"), sort_keys=True)}
        dcs = "\n".join("%s=%s" % (k, fields[k]) for k in sorted(fields))
        secret = hmac.new(b"WebAppData", settings.API_TOKEN.encode(),
                          hashlib.sha256).digest()
        digest = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
        return urllib.parse.urlencode(dict(fields, hash=digest))

    def analytics_snapshot():
        req = urllib.request.Request(
            base + "/api/status/self-diagnosis",
            headers={"X-Telegram-Init-Data": init_data(admin)})
        try:
            with urllib.request.urlopen(req, timeout=240) as resp:
                data = json.loads(resp.read())
        except urllib.error.HTTPError as exc:
            return {"status": exc.code, "detail": exc.read()[:200].decode(
                "utf-8", "replace")}
        except Exception as exc:
            return {"status": None, "error": type(exc).__name__}
        an = data.get("analytics") or {}
        golden = an.get("golden_eval") or {}
        observed = an.get("observed_vs_hypothesis") or {}
        checks = an.get("code_checks") or {}
        return {
            "generated_at": data.get("generated_at"),
            "window": data.get("window"),
            "golden_eval": golden,
            "golden_code_matches_deployed": golden.get("code_sha") == EXPECTED_SHA,
            "observed_vs_hypothesis": observed,
            "code_checks": checks,
            "incidents_measured": (an.get("incidents") or {}).get("measured"),
            "db_growth_measured": (an.get("db_growth") or {}).get("measured"),
        }

    # the endpoint caches for 30 s: wait it out so the read is post-run
    time.sleep(31)
    out["analytics_after_run"] = analytics_snapshot()
    out["captured_utc_end"] = now_iso()
    print(json.dumps(out, ensure_ascii=False))


if __name__ == "__main__":
    main()
