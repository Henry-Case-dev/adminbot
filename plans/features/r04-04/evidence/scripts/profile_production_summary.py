#!/usr/bin/env python3
"""Read-only production profiler for R04-04 /api/status/summary stalls.

No production writes. Measures SQLite query plans/timings on a separate
read-only connection (mode=ro, query_only) and optionally repeated authenticated
GET /api/status/summary timings from localhost. Never prints tokens/initData or
private chat content.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import hashlib
import hmac
import json
import pathlib
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request


OLD_CHECKS_SQL = (
    "SELECT ts, provider, event_name, outcome, reason_code, stage, entity_ids "
    "FROM mca_events WHERE event_name = 'random_check' "
    "ORDER BY ts DESC, id DESC LIMIT 40")
NEW_CHECKS_SQL = (
    "SELECT ts, provider, event_name, outcome, reason_code, stage, entity_ids "
    "FROM mca_events WHERE chat_id IS NULL AND component = 'random' "
    "AND event_name = 'random_check' ORDER BY ts DESC, id DESC LIMIT 40")
CORE_QUERIES = [
    ("checks_new", NEW_CHECKS_SQL, ()),
    ("state", "SELECT scope, key_fingerprint, activation_batch_id, "
     "activated_at, last_fallback_reason, last_fallback_at, updated_at "
     "FROM mca_random_state WHERE scope = 'anu'", ()),
    ("last_batch", "SELECT batch_id, provider, data_type, length, "
     "reserved_upto, consumed_upto, created_at, config_fingerprint, "
     "external_ref FROM mca_random_batches "
     "ORDER BY created_at DESC, batch_id DESC LIMIT 1", ()),
    ("journal_stats", "SELECT source, COUNT(*) AS c FROM mca_random_draws "
     "GROUP BY source", ()),
    ("quota", "SELECT * FROM mca_random_quota_state WHERE account_key = ?",
     ("anu:trial",)),
    ("provider_stock", "SELECT provider, "
     "COALESCE(SUM(length - reserved_upto), 0) AS r "
     "FROM mca_random_batches WHERE reserved_upto < length GROUP BY provider",
     ()),
    ("last_refills", "SELECT batch_id, provider, length, created_at "
     "FROM mca_random_batches ORDER BY created_at DESC, batch_id DESC "
     "LIMIT 128", ()),
    ("last_use", "SELECT draw_id, created_at, source, provider, "
     "fallback_reason, purpose FROM mca_random_draws "
     "ORDER BY created_at DESC, rowid DESC LIMIT 1", ()),
    ("recent_draws", "SELECT * FROM mca_random_draws "
     "ORDER BY created_at DESC, draw_id DESC LIMIT 8", ()),
    ("ibm_jobs", "SELECT * FROM task_jobs WHERE kind = 'random.ibm_job' "
     "ORDER BY created_at DESC, job_id DESC LIMIT 8", ()),
]


def _open_ro(db_path: str) -> sqlite3.Connection:
    p = pathlib.Path(db_path).resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(p, uri=True, timeout=2.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    con.execute("PRAGMA busy_timeout = 1500")
    return con


def _timed_query(db_path: str, sql: str, params=(), limit_s: float = 30.0):
    con = _open_ro(db_path)
    t0 = time.monotonic()
    timed_out = False

    def prog():
        nonlocal timed_out
        if time.monotonic() - t0 > limit_s:
            timed_out = True
            return 1
        return 0

    con.set_progress_handler(prog, 10000)
    try:
        plan = " | ".join(
            str(tuple(r)) for r in con.execute(
                "EXPLAIN QUERY PLAN " + sql, params).fetchall())
        t1 = time.monotonic()
        rows = con.execute(sql, params).fetchall()
        return {
            "ms": round((time.monotonic() - t1) * 1000.0, 2),
            "rows": len(rows),
            "plan": plan[:500],
        }
    except Exception as exc:
        return {
            "ms": round((time.monotonic() - t0) * 1000.0, 2),
            "error": type(exc).__name__ + (": timeout" if timed_out else ""),
            "plan": plan if "plan" in locals() else "",
        }
    finally:
        con.close()


def _core_bundle(db_path: str):
    con = _open_ro(db_path)
    t0 = time.monotonic()
    out = {}
    try:
        for name, sql, params in CORE_QUERIES:
            q0 = time.monotonic()
            rows = con.execute(sql, params).fetchall()
            out[name] = {"ms": round((time.monotonic() - q0) * 1000.0, 2),
                         "rows": len(rows)}
        out["total_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
    except Exception as exc:
        out["error"] = type(exc).__name__
        out["total_ms"] = round((time.monotonic() - t0) * 1000.0, 2)
    finally:
        con.close()
    return out


def _init_data(api_token: str, user_id: int) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHr0404prof",
        "user": json.dumps({"id": user_id, "first_name": "Preview",
                            "username": "preview_admin"},
                           separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", api_token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc}"


def _headers(api_token: str, user_id: int,
             chat_id: int | None) -> dict:
    headers = {"X-Telegram-Init-Data": _init_data(api_token, user_id)}
    if chat_id is not None:
        headers["X-Chat-Id"] = str(int(chat_id))
    return headers


def _http_summary(url: str, api_token: str, user_id: int,
                  chat_id: int | None, timeout_s: float):
    headers = _headers(api_token, user_id, chat_id)
    req = urllib.request.Request(url, headers=headers, method="GET")
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read()
            ms = round((time.monotonic() - t0) * 1000.0, 1)
            data = json.loads(raw.decode("utf-8"))
        rnd = data.get("random") if isinstance(data, dict) else None
        return {
            "status": resp.status,
            "ms": ms,
            "bytes": len(raw),
            "projection": data.get("projection") if isinstance(data, dict) else None,
            "has_random": isinstance(rnd, dict),
            "random_available": rnd.get("available") if isinstance(rnd, dict) else None,
            "selected_source": rnd.get("selected_source") if isinstance(rnd, dict) else None,
            "effective_source": rnd.get("effective_source") if isinstance(rnd, dict) else None,
            "blocker": rnd.get("blocker") if isinstance(rnd, dict) else None,
            "recent_draws_scope": rnd.get("recent_draws_scope") if isinstance(rnd, dict) else None,
            "field_state": ((rnd.get("field") or {}).get("state")
                            if isinstance(rnd, dict) else None),
            "uses_deferred": ((rnd.get("uses") or {}).get("deferred")
                              if isinstance(rnd, dict) else None),
            "error": None,
        }
    except urllib.error.HTTPError as exc:
        return {"status": exc.code, "ms": round((time.monotonic() - t0) * 1000.0, 1),
                "error": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"status": None,
                "ms": round((time.monotonic() - t0) * 1000.0, 1),
                "error": type(exc).__name__ + (": timeout" if "timed out" in str(exc) else "")}


def _http_full(url: str, api_token: str, user_id: int,
               chat_id: int | None, timeout_s: float):
    req = urllib.request.Request(
        url, headers=_headers(api_token, user_id, chat_id), method="GET")
    t0 = time.monotonic()
    try:
        with urllib.request.urlopen(req, timeout=timeout_s) as resp:
            raw = resp.read()
            ms = round((time.monotonic() - t0) * 1000.0, 1)
            data = json.loads(raw.decode("utf-8"))
        rnd = data.get("random") if isinstance(data, dict) else None
        field = (rnd.get("field") or {}) if isinstance(rnd, dict) else {}
        uses = (rnd.get("uses") or {}) if isinstance(rnd, dict) else {}
        return {
            "status": resp.status,
            "ms": ms,
            "bytes": len(raw),
            "projection": data.get("projection") if isinstance(data, dict) else None,
            "has_random": isinstance(rnd, dict),
            "field_ready": field.get("ready"),
            "field_state": field.get("state"),
            "field_scope": field.get("scope"),
            "uses_enabled": uses.get("enabled"),
            "uses_scope": uses.get("scope"),
            "recent_draws_scope": rnd.get("recent_draws_scope") if isinstance(rnd, dict) else None,
            "error": None,
        }
    except urllib.error.HTTPError as exc:
        return {"status": exc.code,
                "ms": round((time.monotonic() - t0) * 1000.0, 1),
                "error": f"HTTP {exc.code}"}
    except Exception as exc:
        return {"status": None,
                "ms": round((time.monotonic() - t0) * 1000.0, 1),
                "error": type(exc).__name__ + (": timeout" if "timed out" in str(exc) else "")}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default="/var/www/admin_bot/local_database.db")
    ap.add_argument("--http-url", default="http://127.0.0.1:8000/api/status/summary")
    ap.add_argument("--http-full-url", default="http://127.0.0.1:8000/api/status")
    ap.add_argument("--http-samples", type=int, default=0)
    ap.add_argument("--http-parallel", type=int, default=1)
    ap.add_argument("--http-timeout", type=float, default=8.0)
    ap.add_argument("--http-chat-id", type=int, default=None)
    ap.add_argument("--http-user-id", type=int, default=0)
    ap.add_argument("--http-interval", type=float, default=0.0)
    ap.add_argument("--full-status", action="store_true",
                    help="read-only GET /api/status to verify field/uses contract")
    ap.add_argument("--old-samples", type=int, default=1)
    ap.add_argument("--bundle-samples", type=int, default=6)
    ap.add_argument("--settings-module", default="config.settings")
    args = ap.parse_args()

    report = {
        "db": pathlib.Path(args.db).name,
        "read_only": True,
        "mutations": 0,
        "http_method": "GET",
        "http_scope": ("chat" if args.http_chat_id is not None else "global"),
        "http_chat_id": args.http_chat_id,
        "old_checks_query": [],
        "new_checks_query": [],
        "core_bundle": [],
        "http_summary": [],
        "http_parallel": [],
        "interleaved": [],
    }
    report["old_checks_query"].append(_timed_query(args.db, OLD_CHECKS_SQL, limit_s=25.0))
    for _ in range(max(1, args.old_samples - 1)):
        report["old_checks_query"].append(_timed_query(args.db, OLD_CHECKS_SQL, limit_s=25.0))
    report["new_checks_query"].append(_timed_query(args.db, NEW_CHECKS_SQL))
    for _ in range(max(1, args.bundle_samples)):
        report["core_bundle"].append(_core_bundle(args.db))

    if args.http_samples > 0:
        token = ""
        user_id = int(args.http_user_id or 0)
        try:
            mod = __import__(args.settings_module, fromlist=["settings"])
            token = str(getattr(mod.settings, "API_TOKEN", "") or "")
            if not user_id:
                user_id = int(getattr(mod.settings, "ADMIN_USER_ID", 0) or 0)
        except Exception as exc:
            report["http_note"] = "settings unavailable: " + type(exc).__name__
        if token and user_id:
            for idx in range(args.http_samples):
                if idx and args.http_interval > 0:
                    time.sleep(args.http_interval)
                bundle = _core_bundle(args.db)
                http = _http_summary(args.http_url, token, user_id,
                                     args.http_chat_id, args.http_timeout)
                report["interleaved"].append({"bundle": bundle, "http": http})
                report["http_summary"].append(http)
            if args.http_parallel > 1:
                n = max(2, int(args.http_parallel))
                with concurrent.futures.ThreadPoolExecutor(max_workers=n) as ex:
                    futs = [
                        ex.submit(_http_summary, args.http_url, token, user_id,
                                  args.http_chat_id, args.http_timeout)
                        for _ in range(n)
                    ]
                    report["http_parallel"] = [f.result() for f in futs]
            if args.full_status:
                report["http_full_status"] = _http_full(
                    args.http_full_url, token, user_id,
                    args.http_chat_id, max(30.0, args.http_timeout))
            durations = [h["ms"] for h in report["http_summary"]
                         if isinstance(h.get("ms"), (int, float))]
            report["http_stats"] = {
                "samples": len(report["http_summary"]),
                "ok": sum(1 for h in report["http_summary"]
                          if h.get("status") == 200 and not h.get("error")),
                "errors": sum(1 for h in report["http_summary"]
                              if h.get("error") or h.get("status") != 200),
                "min_ms": min(durations) if durations else None,
                "max_ms": max(durations) if durations else None,
                "bundle_ms": [b.get("total_ms")
                              for b in report["core_bundle"]],
            }
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
