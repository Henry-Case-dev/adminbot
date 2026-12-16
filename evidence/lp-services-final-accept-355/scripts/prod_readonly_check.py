#!/usr/bin/env python3
"""Read-only production verification for LP-FINAL-ACCEPT-355-RECHECK-01 (2.58.355).

Runs on the authorized production host from /var/www/admin_bot using the
deployed virtualenv.  It never writes to the database, filesystem, systemd or
Telegram: SQLite is opened with mode=ro/query_only, PostgreSQL uses a
read-only session, Telegram calls are getChat/getChatMember only, and no
credential value is printed or stored.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path("/var/www/admin_bot")
DB = ROOT / "local_database.db"
CHAT_ID = -1002661910336
TARGET_USER_ID = 479167456
VOTE_ID = "235506abaff844579b648dc51417decb"
ORDER_ID = "ad403a76eb6b7b47a2e2425df4504098"
EFFECT_KEY = f"restoration:{VOTE_ID}:moderation:-1:-1"
DIRECTIVE_ID = "md1_aa77ae9b6f3f415bb5e0c403f7ad3ac5"
GRANT_ID = "ag1_6c83de8559a340239259d6f0d2496ae9"
OLD_BALLOTS_HASH = "518c3b84f3dc18fd7b6f5bf9b6d9fa40331ea50687a4cae47325d57c467b1e9b"


def _safe_json(obj):
    return json.loads(json.dumps(obj, ensure_ascii=False, default=str))


def _run(cmd, cwd=ROOT, timeout=15):
    p = subprocess.run(cmd, cwd=str(cwd), capture_output=True, text=True,
                       timeout=timeout)
    return p.returncode, p.stdout.strip(), p.stderr.strip()


def _dict_rows(conn, sql, args=()):
    cur = conn.execute(sql, args)
    cols = [d[0] for d in cur.description] if cur.description else []
    return [dict(zip(cols, row)) for row in cur.fetchall()]


def _parse_json(s):
    if not s:
        return None
    try:
        return json.loads(s)
    except Exception:
        return None


def _ballots_probe(conn):
    all_rows = _dict_rows(
        conn,
        "SELECT vote_id, user_id, option_ids, update_order, updated_at, "
        "first_cast_at FROM shop_vote_ballots WHERE vote_id=? "
        "ORDER BY user_id", (VOTE_ID,))
    rows = [{k: r[k] for k in ("user_id", "option_ids", "update_order",
                               "updated_at", "first_cast_at")}
            for r in all_rows]
    counts = {}
    for r in all_rows:
        oid = str(r.get("option_ids") or "[]")
        try:
            key = str(list(json.loads(oid)))
        except Exception:
            key = oid
        counts[key] = counts.get(key, 0) + 1
    target = OLD_BALLOTS_HASH
    candidates = set()
    variants = [
        rows, all_rows,
        [list(r.values()) for r in rows],
        [list(r.values()) for r in all_rows],
        [[r["user_id"], r["option_ids"]] for r in rows],
        [[r["user_id"], r["option_ids"], r["updated_at"]] for r in rows],
        [[r["vote_id"], r["user_id"], r["option_ids"], r["update_order"],
          r["updated_at"], r["first_cast_at"]] for r in all_rows],
    ]
    for data in variants:
        for sort_keys in (False, True):
            for ensure_ascii in (False, True):
                for seps in ((",", ":"), (", ", ": "), None):
                    try:
                        txt = json.dumps(data, sort_keys=sort_keys,
                                         ensure_ascii=ensure_ascii,
                                         separators=seps)
                        candidates.add(hashlib.sha256(
                            txt.encode("utf-8")).hexdigest())
                    except Exception:
                        pass
    for sep in ("\n", "|", ","):
        for data in variants:
            txt = sep.join(json.dumps(x, sort_keys=True, ensure_ascii=False,
                                      separators=(",", ":")) for x in data)
            candidates.add(hashlib.sha256(txt.encode("utf-8")).hexdigest())
    for data in variants:
        candidates.add(hashlib.sha256(repr(data).encode("utf-8")).hexdigest())
        candidates.add(hashlib.sha256(str(data).encode("utf-8")).hexdigest())
    return {
        "total": len(all_rows),
        "by_option_ids": counts,
        "max_updated_at": max((int(r["updated_at"] or 0)
                               for r in all_rows), default=None),
        "old_expected_sha256": target,
        "old_hash_reproduced_by_candidate_serialization": target in candidates,
        "candidate_hash_count": len(candidates),
        "current_hash_reproduced": sorted(candidates)[:1][0] if candidates else None,
    }


def _backup_probe():
    out = {}
    bdir = ROOT / "backups"
    db_path = bdir / "local_database_current.db"
    manifest_path = bdir / "local_database_current.manifest.json"
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except Exception as exc:
        return {"ok": False, "manifest_error_type": type(exc).__name__}
    st = db_path.stat()
    sha = str(manifest.get("sha256") or manifest.get("uncompressed_sha256") or "")
    sqlite_meta = manifest.get("sqlite") or {}
    out.update({
        "manifest_filename": manifest.get("filename"),
        "manifest_status": manifest.get("status"),
        "manifest_created_at": manifest.get("created_at"),
        "manifest_sha256": sha,
        "manifest_sha_prefix": sha[:8],
        "manifest_size_bytes": manifest.get("size_bytes"),
        "manifest_integrity_check": sqlite_meta.get("integrity_check"),
        "manifest_user_version": sqlite_meta.get("user_version"),
        "path": str(db_path),
        "size_bytes": st.st_size,
        "size_matches_manifest": int(st.st_size) == int(manifest.get("size_bytes") or -1),
    })
    try:
        h = hashlib.sha256()
        with open(db_path, "rb") as f:
            for chunk in iter(lambda: f.read(8 * 1024 * 1024), b""):
                h.update(chunk)
        digest = h.hexdigest()
        out["computed_sha256"] = digest
        out["computed_sha_prefix"] = digest[:8]
        out["sha_matches_manifest"] = (digest == sha)
    except Exception as exc:
        out["hash_error_type"] = type(exc).__name__
    entries = []
    try:
        for item in sorted(bdir.iterdir()):
            if item.is_file():
                entries.append({"name": item.name, "size_bytes": item.stat().st_size})
    except Exception as exc:
        out["entries_error_type"] = type(exc).__name__
    out["entries"] = entries
    full = [e["name"] for e in entries if e["name"].endswith(".db") and int(e["size_bytes"]) > 1000000000]
    out["full_db_copies"] = full
    out["full_db_copy_count"] = len(full)
    try:
        sv = os.statvfs("/")
        total = sv.f_blocks * sv.f_frsize
        avail = sv.f_bavail * sv.f_frsize
        used = total - sv.f_bfree * sv.f_frsize
        out["disk"] = {
            "total_bytes": total, "used_bytes": used, "available_bytes": avail,
            "available_gib": round(avail / (1024 ** 3), 2),
            "used_percent": round(100.0 * used / total, 1) if total else None,
        }
    except Exception as exc:
        out["disk_error_type"] = type(exc).__name__
    out["ok"] = bool(
        manifest.get("filename") == "local_database_current.db"
        and manifest.get("status") == "verified"
        and sqlite_meta.get("integrity_check") == "ok"
        and int(sqlite_meta.get("user_version") or 0) == 65
        and out.get("size_matches_manifest") is True
        and out.get("sha_matches_manifest") is True
        and out.get("sha_matches_manifest") is not None
    )
    return out


def _journal_probe():
    since = "2026-12-16 14:22:31 UTC"
    try:
        rc, stdout, _ = _run(
            ["journalctl", "-u", "admin_bot", "--since", since, "--no-pager"],
            timeout=45)
        lines = stdout.splitlines()
        needles = (
            "SyncGateEventLoopBlockedError",
            "loop_lag | lag_ms",
            "database is locked",
            "window cleanup failed",
            "APINet",
        )
        counts = {k: sum(1 for line in lines if k in line) for k in needles}
        counts["loop_lag_watchdog_started_info"] = sum(
            1 for line in lines if "[loop_lag] watchdog started" in line)
        counts["ERROR"] = sum(1 for line in lines if " ERROR " in line)
        counts["anticliche_source_error"] = sum(
            1 for line in lines
            if "services.anticliche_worker - ERROR" in line)
        return {
            "since": "2026-12-16T14:22:31Z",
            "rc": rc,
            "total_lines": len(lines),
            "counts": counts,
            "all_deadlock_keywords_zero": all(counts[k] == 0 for k in needles),
        }
    except Exception as exc:
        return {"since": "2026-12-16T14:22:31Z", "ok": False,
                "error_type": type(exc).__name__}


def main_sync():
    os.chdir(ROOT)
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    out = {"captured_at_utc": datetime.now(timezone.utc).isoformat(),
           "target": {"host": "192.255.209.205", "workdir": str(ROOT),
                      "read_only_only": True}}

    # 1. local/public health (read-only GET; web port from product .env)
    health_urls = []
    try:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
    except Exception:
        pass
    web_port = os.getenv("WEB_PORT", "8000")
    for url in (f"http://127.0.0.1:{web_port}/healthz",
                "http://127.0.0.1:8000/healthz",
                "https://admin-bot.duckdns.org/healthz"):
        try:
            with urllib.request.urlopen(url, timeout=12) as resp:
                body = resp.read().decode("utf-8", "replace")[:500]
                health_urls.append({"url": url,
                                    "http_status": int(resp.status),
                                    "body": _parse_json(body) or body[:200]})
                out["health"] = health_urls[-1]
                break
        except Exception as exc:
            health_urls.append({"url": url, "ok": False,
                                "error_type": type(exc).__name__})
    out["health_attempts"] = health_urls
    if "health" not in out:
        out["health"] = {"ok": False}
    try:
        rc, ss_out, _ = _run(["ss", "-ltn"], timeout=8)
        ports = []
        for line in ss_out.splitlines():
            parts = line.split()
            if len(parts) >= 4 and ":" in parts[3]:
                port = parts[3].rsplit(":", 1)[-1]
                if port.isdigit():
                    ports.append(int(port))
        out["listening_ports"] = sorted(set(ports))
    except Exception as exc:
        out["listening_ports_error_type"] = type(exc).__name__

    # 2. systemd + processes
    try:
        rc, stdout, _ = _run(["systemctl", "show", "admin_bot", "-p",
            "MainPID,ActiveState,SubState,ActiveEnterTimestamp,"
            "ExecMainStatus,NRestarts"])
        sd = {}
        for line in stdout.splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                sd[k] = v
        out["systemd"] = {"rc": rc, **sd}
    except Exception as exc:
        out["systemd"] = {"error_type": type(exc).__name__}
    procs = []
    try:
        for pid_dir in Path("/proc").iterdir():
            if not pid_dir.name.isdigit():
                continue
            pid = int(pid_dir.name)
            if pid == os.getpid():
                continue
            try:
                cmd = (pid_dir / "cmdline").read_bytes().replace(b"\x00", b" ")
                cmd = cmd.decode("utf-8", "replace").strip()
            except Exception:
                continue
            if "/var/www/admin_bot/bot.py" in cmd and "python" in cmd:
                procs.append({"pid": pid, "cmd": cmd[:300]})
    except Exception as exc:
        procs.append({"error_type": type(exc).__name__})
    out["bot_processes"] = procs

    # 3. git + manifest
    git = {}
    for name, args in (
            ("head", ["git", "rev-parse", "HEAD"]),
            ("branch", ["git", "branch", "--show-current"]),
            ("tree", ["git", "rev-parse", "HEAD^{tree}"]),
            ("status_lines", ["git", "status", "--porcelain"]),
    ):
        rc, stdout, _ = _run(args)
        git[name] = (stdout.splitlines() if name == "status_lines"
                     else stdout if rc == 0 else f"rc={rc}")
    git["tracked_dirty"] = [l for l in git.get("status_lines", [])
                            if l and not l.startswith("?? ")]
    out["git"] = git
    try:
        out["manifest"] = _safe_json(json.loads(
            (ROOT / ".deploy/release.json").read_text(encoding="utf-8")))
    except Exception as exc:
        out["manifest"] = {"error_type": type(exc).__name__}

    # 4. static identity/import (deployed venv)
    try:
        import config.settings as settings_mod
        import services.database as dbmod
        import services.shop_store as shop_store
        import services.shop_votes as shop_votes
        import services.prompt_registry as pr
        from services.telegram_update_gate import DurableUpdateDispatcher
        import handlers.moderation_join as mj
        bot_src = (ROOT / "bot.py").read_text(encoding="utf-8")
        static = {
            "APP_VERSION": str(getattr(settings_mod, "APP_VERSION", "")),
            "SHOP_SCHEMA_VERSION": int(shop_store.SHOP_SCHEMA_VERSION),
            "SHOP_VOTES_SCHEMA_VERSION": int(
                getattr(shop_votes, "SHOP_VOTES_SCHEMA_VERSION", 0)),
            "FACTORY_SET_SHA256_12": str(pr.FACTORY_SET_SHA256_12),
            "seal_integrity": pr.seal_integrity(),
            "moderation_seals": {
                k: list(pr.FACTORY_REVISION_SEALS.get(k, ()))
                for k in ("shop.moderation.intent",
                          "shop.moderation.edit_intent")
            },
            "DurableUpdateDispatcher": DurableUpdateDispatcher.__name__,
            "bot_py_uses_durable_dispatcher": (
                "DurableUpdateDispatcher" in bot_src
                and "dp = DurableUpdateDispatcher" in bot_src),
            "moderation_join_router": hasattr(mj, "moderation_join_router"),
            "moderation_join_setup": hasattr(mj, "setup_moderation_join"),
            "has_SyncGateEventLoopBlockedError": bool(
                __import__("services.sqlite_write_gate", fromlist=["*"])
                .__dict__.get("SyncGateEventLoopBlockedError") is not None),
            "sweep_uses_asyncio_to_thread": "asyncio.to_thread" in (
                (ROOT / "handlers/shop_panel.py").read_text(encoding="utf-8")),
            "sweep_uses_sessions_call": "_sessions_call(" in (
                (ROOT / "handlers/shop_panel.py").read_text(encoding="utf-8")),
            "migration_v65_step": int(
                getattr(dbmod, "_SCHEMA_VERSION_INCIDENT_JOB_EVIDENCE", 0)),
            "migration_v65_func": hasattr(
                dbmod.DatabaseService,
                "_migrate_incident_job_evidence_v65") or any(
                "incident_job_evidence" in a for a in dir(
                    dbmod.DatabaseService)),
        }
        try:
            root = ROOT
            files = sum(len(list((root / sub).glob("*.py")))
                        for sub in pr._AUDIT_SCAN_MODULES)
            every = pr.audit_unregistered_prompt_constants(
                root, blocks=[], allowlist={})
            after = pr.audit_unregistered_prompt_constants(
                root, blocks=[], allowlist=pr.PROMPT_AUDIT_ALLOWLIST)
            outside = pr.audit_unregistered_prompt_constants(root)
            static["prompt_audit"] = {
                "files": files, "candidates": len(every),
                "closed_code_source": len(after),
                "allowlist": len(every) - len(after),
                "outside": len(outside)}
        except Exception as exc:
            static["prompt_audit"] = {"error_type": type(exc).__name__}
        out["static_identity"] = static
    except Exception as exc:
        out["static_identity"] = {"error_type": type(exc).__name__}

    # 5. SQLite read-only state
    conn = None
    try:
        conn = sqlite3.connect(f"file:{DB}?mode=ro", uri=True, timeout=4)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA query_only=ON")
        conn.execute("PRAGMA busy_timeout=3000")
        schema = {}
        schema["user_version"] = conn.execute("PRAGMA user_version").fetchone()[0]
        schema["objects"] = {
            t: conn.execute(
                "SELECT count(*) FROM sqlite_master WHERE type=?", (t,)
            ).fetchone()[0] for t in ("table", "index", "trigger")}
        schema["migrations"] = {
            "count": conn.execute(
                "SELECT count(*) FROM schema_migrations").fetchone()[0],
            "max": conn.execute(
                "SELECT max(version) FROM schema_migrations").fetchone()[0]}
        cols = [r[1] for r in conn.execute("PRAGMA table_info(mca_incidents)")]
        schema["mca_incidents_columns"] = len(cols)
        schema["job_evidence_json_present"] = "job_evidence_json" in cols
        schema["shop_runtime_cursors_present"] = bool(conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' "
            "AND name='shop_runtime_cursors'").fetchone())
        try:
            schema["tg_chat_membership_rows"] = conn.execute(
                "SELECT count(*) FROM tg_chat_membership").fetchone()[0]
        except Exception:
            schema["tg_chat_membership_rows"] = None
        out["schema"] = schema

        vote_rows = _dict_rows(
            conn, "SELECT * FROM shop_votes WHERE vote_id=?", (VOTE_ID,))
        vote = vote_rows[0] if vote_rows else None
        vote_out = None
        if vote:
            res = _parse_json(vote.get("result_json")) or {}
            keep = ("approved", "effect_state", "effect_ref",
                    "effect_applied_at", "cleanup", "tally_source",
                    "closed_source", "late_excluded", "deferred_directive_id",
                    "deferred_reason", "public_result", "execution_failed")
            vote_out = {
                "vote_id": vote.get("vote_id"),
                "kind": vote.get("kind"),
                "order_id": vote.get("order_id"),
                "state": vote.get("state"),
                "execution_ref": vote.get("execution_ref"),
                "failure_reason": vote.get("failure_reason"),
                "updated_at": vote.get("updated_at"),
                "result_selected": {k: res.get(k) for k in keep if k in res},
                "result_keys": sorted(res.keys()),
            }
        order_rows = _dict_rows(
            conn, "SELECT * FROM shop_orders WHERE order_id=?", (ORDER_ID,))
        order = order_rows[0] if order_rows else None
        order_out = None
        if order:
            quote = _parse_json(order.get("quote_json")) or {}
            order_out = {
                "order_id": order.get("order_id"),
                "product_key": order.get("product_key"),
                "status": order.get("status"),
                "financial_state": order.get("financial_state"),
                "version": order.get("version"),
                "execution_ref": order.get("execution_ref"),
                "failure_reason": order.get("failure_reason"),
                "payment_json_none": order.get("payment_json") is None,
                "payment_charge_id_none": order.get("payment_charge_id") is None,
                "authorization_source": quote.get("authorization_source"),
                "actual_price_xtr": quote.get("actual_price_xtr"),
                "list_price_xtr": quote.get("list_price_xtr"),
                "updated_at": order.get("updated_at"),
            }
        effect_rows = _dict_rows(
            conn, "SELECT * FROM obligation_effects WHERE effect_key=?",
            (EFFECT_KEY,))
        eff = effect_rows[0] if effect_rows else None
        effect_out = None
        if eff:
            observed = _parse_json(eff.get("observed_json")) or {}
            desired = _parse_json(eff.get("desired_json")) or {}
            effect_out = {
                "effect_key": eff.get("effect_key"),
                "effect_kind": eff.get("effect_kind"),
                "state": eff.get("state"),
                "provider_receipt": eff.get("provider_receipt"),
                "applied_at": eff.get("applied_at"),
                "resource_key": eff.get("resource_key"),
                "obligation_id": eff.get("obligation_id"),
                "observed_ref": observed.get("ref"),
                "desired_capability": desired.get("capability"),
                "desired_indefinite": desired.get("indefinite"),
            }
        directive_rows = _dict_rows(
            conn, "SELECT * FROM action_directives WHERE directive_id=?",
            (DIRECTIVE_ID,))
        d = directive_rows[0] if directive_rows else None
        directive_out = None
        if d:
            trig = _parse_json(d.get("trigger_json")) or {}
            tgt = _parse_json(d.get("targets_json")) or {}
            directive_out = {
                "directive_id": d.get("directive_id"),
                "state": d.get("state"),
                "source_kind": d.get("source_kind"),
                "order_id": d.get("order_id"),
                "chat_id": d.get("chat_id"),
                "owner_user_id": d.get("owner_user_id"),
                "grant_id": d.get("grant_id"),
                "obligation_id": d.get("obligation_id"),
                "indefinite": d.get("indefinite"),
                "run_count": d.get("run_count"),
                "last_error": d.get("last_error"),
                "trigger": trig,
                "targets_selected": {k: tgt.get(k) for k in (
                    "kind", "capability", "target_user_id", "chat_id",
                    "indefinite", "order_id", "vote_id", "deferred_reason",
                    "target_label", "target_username") if k in tgt},
                "created_at": d.get("created_at"),
                "updated_at": d.get("updated_at"),
                "idempotency_key": d.get("idempotency_key"),
            }
        out["state"] = {
            "vote": vote_out, "order": order_out, "effect": effect_out,
            "directive": directive_out,
        }

        # grants and usages
        try:
            grants = _dict_rows(
                conn, "SELECT * FROM action_grants WHERE grant_id=?",
                (GRANT_ID,))
        except Exception:
            try:
                grants = _dict_rows(
                    conn, "SELECT * FROM grants WHERE grant_id=?", (GRANT_ID,))
            except Exception:
                grants = []
        out["state"]["grants_matching"] = [
            {k: g.get(k) for k in ("grant_id", "kind", "owner_user_id",
                                   "chat_id", "scope_key", "capabilities",
                                   "state", "generation", "created_at")}
            for g in grants]
        usage = []
        for table in ("grant_usages", "action_grant_usages"):
            try:
                usage = _dict_rows(
                    conn, f"SELECT * FROM {table} WHERE grant_id=?",
                    (GRANT_ID,))
                break
            except Exception:
                usage = []
        out["state"]["grant_usages"] = [
            {k: u.get(k) for k in ("grant_id", "action_key", "used_at",
                                   "result")} for u in usage]

        # ballots, events, outputs
        out["state"]["ballots"] = _ballots_probe(conn)
        out["state"]["vote_events_count"] = conn.execute(
            "SELECT count(*) FROM shop_vote_events WHERE vote_id=?",
            (VOTE_ID,)).fetchone()[0]
        out["state"]["vote_events_max_id"] = conn.execute(
            "SELECT max(event_id) FROM shop_vote_events WHERE vote_id=?",
            (VOTE_ID,)).fetchone()[0]

        def _output_row(row):
            txt = str(row.get("content_text") or "")
            return {
                "output_id": row.get("output_id"),
                "tg_message_id": row.get("tg_message_id"),
                "output_kind": row.get("output_kind"),
                "delivery_status": row.get("delivery_status"),
                "source_feature": row.get("source_feature"),
                "correlation_id": row.get("correlation_id"),
                "content_len": len(txt),
                "content_sha256_12": hashlib.sha256(
                    txt.encode("utf-8")).hexdigest()[:12],
                "says_action_applied": ("Действие выполнено" in txt
                                        or "решение о бане принято" in txt),
                "says_stale_waiting": ("ждём исполнения" in txt
                                       or "ожидает применения" in txt),
            }
        outs = _dict_rows(
            conn,
            "SELECT * FROM mca_bot_outputs WHERE chat_id=? AND "
            "(tg_message_id=? OR tg_message_id=? OR correlation_id=?)",
            (CHAT_ID, 1284361, 1284945,
             f"shop-vote-restoration:{VOTE_ID}"))
        out["state"]["outputs"] = [_output_row(r) for r in outs]
        out["state"]["clarification_msg_1284945_total_outputs"] = conn.execute(
            "SELECT count(*) FROM mca_bot_outputs WHERE tg_message_id=1284945"
        ).fetchone()[0]
        out["state"]["vote_restoration_correlation_count"] = conn.execute(
            "SELECT count(*) FROM mca_bot_outputs WHERE correlation_id=?",
            (f"shop-vote-restoration:{VOTE_ID}",)).fetchone()[0]

        # global counts / preservation
        def grouped(table, col):
            return [{"value": r[0], "n": r[1]} for r in conn.execute(
                f"SELECT {col}, count(*) FROM {table} GROUP BY {col}")]
        counts = {
            "orders_total": conn.execute(
                "SELECT count(*) FROM shop_orders").fetchone()[0],
            "orders_status": grouped("shop_orders", "status"),
            "orders_fin": grouped("shop_orders", "financial_state"),
            "votes_total": conn.execute(
                "SELECT count(*) FROM shop_votes").fetchone()[0],
            "ballots_total": conn.execute(
                "SELECT count(*) FROM shop_vote_ballots").fetchone()[0],
            "task_jobs_status": grouped("task_jobs", "status"),
        }
        try:
            counts["notifications_total"] = conn.execute(
                "SELECT count(*) FROM shop_vote_notifications").fetchone()[0]
        except Exception:
            counts["notifications_total"] = None
        try:
            counts["moderation_rules"] = conn.execute(
                "SELECT count(*) FROM shop_moderation_rules").fetchone()[0]
        except Exception:
            counts["moderation_rules"] = None
        try:
            counts["paused_jobs"] = [
                {k: r.get(k) for k in ("job_id", "owner", "kind", "status",
                                       "reason_code", "attempt",
                                       "max_attempts")}
                for r in _dict_rows(
                    conn, "SELECT * FROM task_jobs WHERE status='paused' "
                    "ORDER BY job_id")]
        except Exception:
            counts["paused_jobs"] = []
        out["state"]["counts"] = counts
        out["state"]["active_directives"] = [
            {k: r.get(k) for k in ("directive_id", "state", "source_kind",
                                   "order_id", "chat_id", "owner_user_id",
                                   "indefinite", "run_count")}
            for r in _dict_rows(
                conn, "SELECT * FROM action_directives "
                "WHERE state='active' ORDER BY directive_id")]
        out["state"]["directive_states"] = grouped("action_directives", "state")
        out["state"]["effects_counts"] = [
            {"effect_kind": r[0], "state": r[1], "n": r[2]}
            for r in conn.execute(
                "SELECT effect_kind, state, count(*) FROM obligation_effects "
                "GROUP BY effect_kind, state ORDER BY effect_kind, state")]
        try:
            out["state"]["claims_counts"] = grouped(
                "shop_service_claims", "state")
        except Exception:
            out["state"]["claims_counts"] = []
        ledger = {
            "total": conn.execute(
                "SELECT count(*) FROM shop_ledger").fetchone()[0],
            "rows_order": [
                {k: r.get(k) for k in ("entry_id", "kind", "order_id",
                                       "charge_id", "amount_xtr",
                                       "requires_refund", "refund_state")}
                for r in _dict_rows(
                    conn, "SELECT * FROM shop_ledger WHERE order_id=?",
                    (ORDER_ID,))],
            "max_created_at": conn.execute(
                "SELECT max(created_at) FROM shop_ledger").fetchone()[0],
        }
        out["state"]["shop_ledger"] = ledger
        other = {}
        for key, table in (("slot_claims_count", "slot_claims"),
                           ("chat_publish_claim_count",
                            "chat_publish_claim")):
            try:
                other[key] = conn.execute(
                    f"SELECT count(*) FROM {table}").fetchone()[0]
            except Exception:
                other[key] = None
        try:
            steps = _dict_rows(
                conn, "SELECT directive_id, step_index, state, count(*) n "
                "FROM action_directive_steps GROUP BY directive_id, "
                "step_index, state ORDER BY directive_id, step_index")
            other["directive_steps_total"] = len(steps)
            other["directive_steps_nonterminal_count"] = sum(
                int(s.get("n") or 0) for s in steps
                if str(s.get("state")) in ("pending", "running"))
        except Exception:
            other["directive_steps_total"] = None
        out["state"]["other_obligations"] = other

        # Compare against approved deploy postflight reference values
        expected = {
            "user_version": 65,
            "migrations_count": 54,
            "migrations_max": 65,
            "mca_incidents_columns": 23,
            "schema_objects": {"table": 171, "index": 308, "trigger": 6},
            "tg_chat_membership_rows": 86,
            "orders_total": 87,
            "orders_status": {"cancelled": 38, "delivered": 49},
            "orders_fin": {"admin_bypass": 43, "zero_price": 44},
            "votes_total": 47,
            "ballots_total": 98,
            "notifications_total": 6,
            "moderation_rules": 0,
            "active_directives_count": 2,
            "claims_held": 3,
            "claims_released": 9,
            "shop_ledger_total": 0,
            "paused_jobs_ids": sorted([
                "038f3909db54473c80de5165dbe864ac",
                "18d6491386ce4b2bb2ba890c33f1d350",
                "1fc94effedd64b1e9eef9163c358e1bc",
                "20ffb43e2f0e41e683ad52c58498e8b4",
                "8ac570546ceb49fa8e2b3d80a2b43517",
                "9bd6afc13a9145c3aac85e4ba019ce52",
                "afaf93e7f1a741399221fc7cb9b9c349",
                "e26382a908d64ddab78d3c1f139b697b",
                "f610837c50a9430680b62a9a5468a1d8"]),
        }
        st = lambda items: {str(x.get("value") or x.get("status")
                                 or x.get("financial_state")): x.get("n")
                            for x in items}
        checks = {
            "schema65": schema["user_version"] == expected["user_version"],
            "migrations_54_max65":
                schema["migrations"]["count"] == expected["migrations_count"]
                and schema["migrations"]["max"] == expected["migrations_max"],
            "mca_incidents_23_job_evidence":
                schema["mca_incidents_columns"]
                == expected["mca_incidents_columns"]
                and schema["job_evidence_json_present"],
            "schema_objects_171_308_6":
                schema["objects"] == expected["schema_objects"],
            "tg_chat_membership_rows_86":
                schema["tg_chat_membership_rows"]
                == expected["tg_chat_membership_rows"],
            "orders_total_87":
                counts["orders_total"] == expected["orders_total"],
            "orders_status_38_cancelled_49_delivered":
                st(counts["orders_status"]) == expected["orders_status"],
            "orders_fin_43_admin_bypass_44_zero_price":
                st(counts["orders_fin"]) == expected["orders_fin"],
            "votes_total_47": counts["votes_total"] == expected["votes_total"],
            "ballots_total_98":
                counts["ballots_total"] == expected["ballots_total"],
            "moderation_rules_0":
                counts["moderation_rules"] == expected["moderation_rules"],
            "active_directives_2":
                len(out["state"]["active_directives"])
                == expected["active_directives_count"],
            "claims_held_3_released_9":
                st(out["state"]["claims_counts"]) == {
                    "held": expected["claims_held"],
                    "released": expected["claims_released"]},
            "shop_ledger_total_0":
                ledger["total"] == expected["shop_ledger_total"],
            "paused_jobs_9_ids_preserved":
                sorted(str(x.get("job_id"))
                       for x in counts["paused_jobs"])
                == expected["paused_jobs_ids"],
            "slot_claims_not_below_210":
                (other.get("slot_claims_count") or 0) >= 210,
            "chat_publish_claims_3":
                other.get("chat_publish_claim_count") == 3,
            "ballots_old_hash_reproduced":
                out["state"]["ballots"].get(
                    "old_hash_reproduced_by_candidate_serialization") is True,
            "vote_executed_reconciled":
                bool(vote_out)
                and vote_out["state"] == "executed"
                and vote_out["failure_reason"] == ""
                and vote_out["execution_ref"]
                    == f"reconciled:ban:{TARGET_USER_ID}",
            "order_delivered_v9_no_charge":
                bool(order_out)
                and order_out["status"] == "delivered"
                and order_out["version"] == 9
                and order_out["financial_state"] == "admin_bypass"
                and order_out["execution_ref"]
                    == f"reconciled:ban:{TARGET_USER_ID}"
                and order_out["failure_reason"] is None
                and order_out["payment_json_none"]
                and order_out["payment_charge_id_none"]
                and order_out["actual_price_xtr"] == 0,
            "effect_ban_applied_reconciled":
                bool(effect_out)
                and effect_out["effect_kind"] == "ban"
                and effect_out["state"] == "applied"
                and effect_out["provider_receipt"]
                    == f"reconciled:ban:{TARGET_USER_ID}"
                and effect_out["applied_at"] is not None,
            "directive_active_guard_target_join":
                bool(directive_out)
                and directive_out["state"] == "active"
                and directive_out["source_kind"] == "shop_order"
                and directive_out["indefinite"] == 1
                and directive_out["targets_selected"].get("kind")
                    == "moderation_deferred"
                and directive_out["targets_selected"].get("capability")
                    == "ban"
                and int(directive_out["targets_selected"].get(
                    "target_user_id") or 0) == TARGET_USER_ID
                and directive_out["trigger"].get("event")
                    == "moderation_target_join"
                and int(directive_out["trigger"].get("user_id") or 0)
                    == TARGET_USER_ID,
            "clarification_1284945_once":
                out["state"]["clarification_msg_1284945_total_outputs"] == 1
                and out["state"]["vote_restoration_correlation_count"] == 1,
            "public_result_marker_applied_once":
                bool(vote_out)
                and (vote_out.get("result_selected", {}).get("public_result", {})
                     or {}).get("state") == "sent"
                and (vote_out.get("result_selected", {}).get("public_result", {})
                     or {}).get("presented_effect_state") == "applied"
                and (vote_out.get("result_selected", {}).get("public_result", {})
                     or {}).get("presented_effect_ref")
                     == f"reconciled:ban:{TARGET_USER_ID}",
            "ballots_23_12_10_1":
                out["state"]["ballots"]["total"] == 23
                and out["state"]["ballots"]["by_option_ids"] == {
                    "[0]": 12, "[1]": 10, "[]": 1}
                and out["state"]["ballots"]["max_updated_at"] == 1797379012,
        }
        out["production_checks"] = checks
        out["production_checks_all_passed"] = all(checks.values())
    except Exception as exc:
        out["sqlite_error"] = {"type": type(exc).__name__,
                               "message": str(exc)[:200]}
    finally:
        if conn is not None:
            conn.close()

    # 5b. Backup + log checks (all read-only)
    out["backup"] = _backup_probe()
    out["journal"] = _journal_probe()

    # 6. Settings read-only PG count (no writes; read-only transaction)
    try:
        import asyncpg
        from config.settings import settings as st_settings
        dsn = getattr(st_settings, "POSTGRES_DSN", None) or os.getenv("POSTGRES_DSN")
        if not dsn:
            out["pg_settings"] = {"ok": False, "reason": "dsn_absent"}
        else:
            async def _pg():
                conn = await asyncpg.connect(
                    dsn, timeout=5,
                    server_settings={"default_transaction_read_only": "on"})
                try:
                    res = {}
                    for name, sql in (
                        ("bot_settings_count",
                         "SELECT count(*)::int FROM bot_settings"),
                        ("chat_profiles_count",
                         "SELECT count(*)::int FROM chat_profiles"),
                        ("chat_profiles_with_params",
                         "SELECT count(*)::int FROM chat_profiles "
                         "WHERE chat_params IS NOT NULL AND chat_params <> '{}'::jsonb"),
                        ("param_permissions_count",
                         "SELECT count(*)::int FROM param_permissions"),
                        ("bot_settings_max_updated_at",
                         "SELECT max(updated_at)::text FROM bot_settings"),
                    ):
                        try:
                            v = await conn.fetchval(sql)
                            res[name] = v
                        except Exception as exc:
                            res[name + "_error_type"] = type(exc).__name__
                    return res
                finally:
                    await conn.close()
            out["pg_settings"] = {"ok": True,
                                  **asyncio.run(_pg())}
    except Exception as exc:
        out["pg_settings"] = {"ok": False, "error_type": type(exc).__name__}

    # 7. Raw Telegram read-only getChat/getChatMember (no mutating calls)
    try:
        import aiogram
        from config.settings import settings as tg_settings
        async def _tg():
            bot = aiogram.Bot(token=tg_settings.API_TOKEN)
            try:
                chat = await bot.get_chat(CHAT_ID)
                member = await bot.get_chat_member(CHAT_ID, TARGET_USER_ID)
                until = getattr(member, "until_date", None)
                return {
                    "ok": True,
                    "chat_id": int(chat.id),
                    "chat_type": str(chat.type),
                    "title_present": bool(getattr(chat, "title", None)),
                    "user_id": int(TARGET_USER_ID),
                    "member_raw_type": type(member).__name__,
                    "status": str(getattr(member, "status", "")),
                    "is_member": getattr(member, "is_member", None),
                    "until_date_utc": (until.astimezone(timezone.utc).isoformat()
                                       if until else None),
                    "until_date_epoch": (int(until.timestamp()) if until else None),
                }
            except Exception as exc:
                return {"ok": False, "error_type": type(exc).__name__}
            finally:
                try:
                    await bot.session.close()
                except Exception:
                    pass
        out["telegram_readonly"] = asyncio.run(_tg())
    except Exception as exc:
        out["telegram_readonly"] = {"ok": False,
                                    "error_type": type(exc).__name__}

    try:
        si = out.get("static_identity") or {}
        hl = out.get("health") or {}
        tg = out.get("telegram_readonly") or {}
        bk = out.get("backup") or {}
        jr = out.get("journal") or {}
        gt = out.get("git") or {}
        mf = out.get("manifest") or {}
        sd = out.get("systemd") or {}
        procs = out.get("bot_processes") or []
        out["production_checks"].update({
            "health_200_version_2_58_355":
                int(hl.get("http_status") or 0) == 200
                and (hl.get("body") or {}).get("version") == "2.58.355",
            "deployed_head_exact":
                gt.get("head") == "d41a2922981147a808890fb1bec5e9128fe4cc87",
            "deployed_tree_exact":
                gt.get("tree") == "7972f2d4295a0cf2f50b2ca35feaa1155051e1d0",
            "deployed_branch_exact":
                gt.get("branch") == "hotfix/2.58.355-shop-writegate-offload",
            "manifest_version_2_58_355":
                mf.get("version") == "2.58.355"
                and mf.get("deployed_sha") == "d41a2922981147a808890fb1bec5e9128fe4cc87",
            "systemd_active_nrestarts0_pid615488":
                sd.get("ActiveState") == "active"
                and sd.get("SubState") == "running"
                and str(sd.get("NRestarts")) == "0"
                and str(sd.get("ExecMainStatus")) == "0"
                and str(sd.get("MainPID")) == "615488",
            "single_bot_worker":
                len(procs) == 1 and procs[0].get("pid") == 615488,
            "static_version_2_58_355":
                si.get("APP_VERSION") == "2.58.355",
            "static_shop56_votes55":
                si.get("SHOP_SCHEMA_VERSION") == 56
                and si.get("SHOP_VOTES_SCHEMA_VERSION") == 55,
            "static_factory_and_empty_seal":
                si.get("FACTORY_SET_SHA256_12") == "1ade908a92cc"
                and si.get("seal_integrity") == {},
            "static_moderation_seals":
                si.get("moderation_seals") == {
                    "shop.moderation.intent":
                        ["shop-moderation-intent-10", "6191ccca6d9b"],
                    "shop.moderation.edit_intent":
                        ["shop-moderation-edit-intent-06", "200455ab1dd4"]},
            "static_prompt_audit_405_96_94_2_0":
                si.get("prompt_audit") == {
                    "files": 405, "candidates": 96,
                    "closed_code_source": 94, "allowlist": 2,
                    "outside": 0},
            "static_durable_dispatcher_and_join":
                si.get("DurableUpdateDispatcher") == "DurableUpdateDispatcher"
                and si.get("bot_py_uses_durable_dispatcher") is True
                and si.get("moderation_join_router") is True
                and si.get("moderation_join_setup") is True,
            "static_writegate_guard_and_sweep_offload":
                si.get("has_SyncGateEventLoopBlockedError") is True
                and si.get("sweep_uses_asyncio_to_thread") is True
                and si.get("sweep_uses_sessions_call") is True,
            "raw_telegram_target_kicked_until_0":
                tg.get("ok") is True
                and tg.get("member_raw_type") == "ChatMemberBanned"
                and tg.get("status") == "kicked"
                and tg.get("until_date_epoch") == 0,
            "backup_sha_size_integrity_verified":
                bk.get("ok") is True
                and str(bk.get("manifest_sha256") or "").startswith("6a1d77de")
                and bk.get("manifest_status") == "verified"
                and bk.get("manifest_integrity_check") == "ok"
                and bk.get("manifest_user_version") == 65,
            "backup_single_full_copy":
                bk.get("full_db_copy_count") == 1
                and bk.get("full_db_copies") == ["local_database_current.db"],
            "disk_free_about_54gib":
                (bk.get("disk") or {}).get("available_bytes", 0) >= 50 * (1024 ** 3),
            "logs_zero_syncgate_looplag_lock_window_apinet":
                jr.get("all_deadlock_keywords_zero") is True
                and jr.get("total_lines", 0) > 0,
        })
        out["production_checks_all_passed"] = all(
            out["production_checks"].values())
    except Exception as exc:
        out["final_checks_error_type"] = type(exc).__name__
    return out


def main():
    result = main_sync()
    print(json.dumps(_safe_json(result), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
