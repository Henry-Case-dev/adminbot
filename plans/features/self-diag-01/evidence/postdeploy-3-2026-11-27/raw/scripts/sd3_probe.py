"""SELF-DIAG-01 postdeploy-3 read-only probe (deployed 2.58.257).

Runs INSIDE the production checkout as root, imports only the deployed code,
performs loopback HTTP reads against the live process and read-only SQL.
Writes nothing: no settings, no prompts, no mca_events, no files under the repo.
Secrets are never printed: only counts, lengths, sha12 prefixes.
"""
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
OUT = {}
NOW = datetime.datetime.now(datetime.timezone.utc)


def iso(dt=None):
    return (dt or datetime.datetime.now(datetime.timezone.utc)).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def sha12(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]


def sh(cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           timeout=timeout, cwd=ROOT)
        return {"rc": p.returncode, "out": p.stdout.strip()[:600],
                "err": p.stderr.strip()[:300]}
    except Exception as exc:  # pragma: no cover
        return {"rc": None, "out": "", "err": type(exc).__name__}


def main():
    os.chdir(ROOT)
    sys.path.insert(0, ROOT)
    from config.settings import settings

    port = int(os.getenv("WEB_PORT", "8000"))
    base = "http://127.0.0.1:%d" % port
    OUT["captured_utc"] = iso()
    OUT["probe"] = "sd3-readonly"
    OUT["host_root"] = ROOT

    # ---------- identity -------------------------------------------------
    ident = {}
    try:
        with open(os.path.join(ROOT, ".deploy/release.json"),
                  encoding="utf-8") as fh:
            rel = json.load(fh)
        ident["release_json"] = {
            "deployed_sha": rel.get("deployed_sha"),
            "version": rel.get("version"),
            "previous_sha": rel.get("previous_sha"),
            "previous_version": rel.get("previous_version"),
            "deployed_at": rel.get("deployed_at"),
            "effect": rel.get("effect"),
            "dirty_tracked": rel.get("dirty_tracked"),
        }
    except Exception as exc:
        ident["release_json"] = {"error": type(exc).__name__}
    g_head = sh(["git", "rev-parse", "HEAD"])
    g_tree = sh(["git", "rev-parse", "HEAD^{tree}"])
    g_dirty = sh(["git", "status", "--porcelain", "-uno"])
    ident["git_head"] = g_head["out"]
    ident["git_tree"] = g_tree["out"]
    ident["git_dirty_tracked"] = g_dirty["out"]
    ident["app_version_constant"] = getattr(settings, "APP_VERSION", None)
    ident["web_port"] = port
    svc = sh(["systemctl", "show", "admin_bot", "-p",
              "ActiveState,SubState,NRestarts,ExecMainStatus,MainPID,"
              "ActiveEnterTimestamp"])
    ident["service"] = dict(
        line.split("=", 1) for line in svc["out"].splitlines() if "=" in line)
    ident["healthz_local"] = {"pending": True}
    # carrier bytes vs the git object of the checkout HEAD
    carriers = [
        "web/api/routes.py", "web/api/prompt_access.py",
        "services/status_service.py", "services/diagnostic_collector.py",
        "services/output_projection.py", "services/diagnostic_policy.py",
        "services/prompt_readback.py", "services/checkup_prompts.py",
        "services/evidence_bundle.py", "services/runtime_probes.py",
        "services/source_reader.py", "services/deploy_identity.py",
        "services/self_diag_samples.py", "services/memory_maintenance.py",
        "handlers/checkup.py", "web/app.js", "web/index.html",
        "scripts/record_self_diag_golden.py",
        "tests/test_selfdiag_ac11_config_uptime.py",
        "tests/test_self_diag_samples.py",
        "tests/test_self_diag_analytics_sources.py",
    ]
    carrier_report = []
    for rel_path in carriers:
        abs_path = os.path.join(ROOT, rel_path)
        try:
            with open(abs_path, "rb") as fh:
                raw = fh.read()
            disk_sha256 = hashlib.sha256(raw).hexdigest()
            disk_bytes = len(raw)
        except Exception:
            carrier_report.append({"path": rel_path, "missing": True})
            continue
        # binary-safe byte identity: blob sha1 of the file on disk vs the
        # blob sha1 recorded for that path in the checkout HEAD
        disk_blob = sh(["git", "hash-object", rel_path])
        head_blob = sh(["git", "rev-parse", "HEAD:" + rel_path])
        carrier_report.append({
            "path": rel_path, "bytes": disk_bytes,
            "disk_sha256": disk_sha256,
            "disk_blob": disk_blob["out"], "head_blob": head_blob["out"],
            "byte_identical": (disk_blob["out"] != ""
                               and disk_blob["out"] == head_blob["out"]),
        })
    ident["carrier_files"] = carrier_report
    OUT["identity"] = ident
    deployed_sha = (ident.get("release_json") or {}).get("deployed_sha") or ""
    version = (ident.get("release_json") or {}).get("version") or ""
    deployed_at = (ident.get("release_json") or {}).get("deployed_at") or ""

    # ---------- auth / roles --------------------------------------------
    def user_json(uid):
        return json.dumps({"id": int(uid), "first_name": "probe",
                           "username": "probe", "language_code": "ru"},
                          separators=(",", ":"), sort_keys=True)

    def init_data(uid, *, age_s=0, tamper=False):
        fields = {"auth_date": str(int(time.time()) - int(age_s)),
                  "query_id": "AAHprobe", "user": user_json(uid)}
        dcs = "\n".join("%s=%s" % (k, fields[k]) for k in sorted(fields))
        secret = hmac.new(b"WebAppData", settings.API_TOKEN.encode(),
                          hashlib.sha256).digest()
        digest = hmac.new(secret, dcs.encode(), hashlib.sha256).hexdigest()
        if tamper:
            digest = ("0" if digest[0] != "0" else "1") + digest[1:]
        return urllib.parse.urlencode(dict(fields, hash=digest))

    def http(url, headers=None, timeout=25):
        req = urllib.request.Request(url, headers=headers or {})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
                return {"status": resp.status, "bytes": len(body),
                        "body": body}
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            return {"status": exc.code, "bytes": len(body), "body": body}
        except Exception as exc:
            return {"status": None, "error": type(exc).__name__ + ": "
                    + str(exc)[:120]}

    def call(path, uid=None, *, chat=None, init=None, extra=None):
        headers = {}
        if init is not None:
            headers["X-Telegram-Init-Data"] = init
        elif uid is not None:
            headers["X-Telegram-Init-Data"] = init_data(uid)
        if chat is not None:
            headers["X-Chat-Id"] = str(chat)
        if extra:
            headers.update(extra)
        return http(base + path, headers=headers)

    try:
        ident["healthz_local"] = http(base + "/healthz", timeout=10)
    except Exception as exc:      # pragma: no cover - defensive
        ident["healthz_local"] = {"error": type(exc).__name__}

    candidates = {}
    for key in ("ADMIN_USER_ID", "ALAN_USER_ID"):
        raw = os.getenv(key)
        if raw and raw.strip().isdigit():
            candidates[key] = int(raw.strip())
    for key in ("MIMIC_VICTIM_USER_IDS", "ADMIN_CHAT_ID", "OWNER_USER_ID"):
        raw = os.getenv(key) or ""
        first = raw.split(",")[0].strip()
        if first.isdigit():
            candidates[key] = int(first)
    # ids observed in the previous read-only pass on this deployment family
    candidates["prior_moderator"] = 134812796
    candidates["prior_local_admin"] = 1313107079
    candidates["prior_plain_user"] = 999000001

    roles = {}
    for label, uid in candidates.items():
        resp = call("/api/me", uid)
        entry = {"status": resp["status"], "role_name": None,
                 "is_global_admin": None}
        if resp["status"] == 200:
            try:
                data = json.loads(resp["body"])
                entry["role_name"] = data.get("role_name")
                entry["is_global_admin"] = data.get("is_global_admin")
                if entry["is_global_admin"]:
                    entry["resolved"] = "global_admin"
            except Exception:
                entry["error"] = "unparsable"
        else:
            try:
                entry["detail"] = json.loads(
                    resp.get("body") or "{}").get("detail")
            except Exception:
                entry["detail"] = (resp.get("body") or resp.get("error")
                                   or "")[:80]
        roles[label] = entry
    by_role = {}
    for label, entry in roles.items():
        if entry.get("is_global_admin"):
            by_role.setdefault("admin", label)
        elif entry.get("role_name") == "moderator":
            by_role.setdefault("moderator", label)
        elif entry.get("role_name") == "local_admin":
            by_role.setdefault("local_admin", label)
        elif entry.get("role_name") == "user":
            by_role.setdefault("user", label)
    OUT["roles"] = {"labels": roles, "selected": by_role}
    ids = {role: candidates[label] for role, label in by_role.items()}

    # ---------- auth negative legs --------------------------------------
    auth = {}
    if ids.get("admin"):
        auth["no_init_data"] = summarise(call("/api/status/self-diagnosis"))
        auth["bad_hash"] = summarise(call(
            "/api/status/self-diagnosis",
            init=init_data(ids["admin"], tamper=True)))
        auth["expired"] = summarise(call(
            "/api/status/self-diagnosis",
            init=init_data(ids["admin"], age_s=172800)))
    OUT["auth_legs"] = auth

    # ---------- /api/config: global and chat scope -----------------------
    subject = "prompts.checkup_system_prompt"
    prompt_key_prefixes = ("prompts.", "character.", "style.")

    def config_report(resp, label):
        rep = {"label": label, "status": resp.get("status"),
               "http_bytes": resp.get("bytes")}
        if resp.get("status") != 200:
            rep["detail"] = _detail(resp.get("body") or resp.get("error"))
            return rep, ""
        try:
            data = json.loads(resp["body"])
        except Exception:
            rep["error"] = "unparsable"
            return rep, ""
        items = data.get("items") or []
        prompt_items = [i for i in items
                        if str(i.get("key") or "").startswith(prompt_key_prefixes)]
        subject_item = next((i for i in items
                             if i.get("key") == subject), None)
        rep.update({
            "items": len(items),
            "prompt_text_items": len(prompt_items),
            "prompt_text_keys": sorted(str(i.get("key")) for i in prompt_items),
            "subject_present": subject_item is not None,
            "subject_chars": (len(str(subject_item.get("value"))) if subject_item
                              else 0),
            "subject_sha12": (sha12(str(subject_item.get("value")))
                              if subject_item else None),
            "limit_item_present": any(
                i.get("key") == "limits.checkup_max_symbols" for i in items),
            "modules_present": bool(data.get("modules")),
        })
        return rep, resp["body"]

    config_global = {}
    config_bodies = []
    for role in ("admin", "local_admin", "moderator", "user"):
        uid = ids.get(role)
        if not uid:
            config_global[role] = {"label": role, "status": None,
                                   "note": "no candidate identity"}
            continue
        rep, body = config_report(call("/api/config", uid), role)
        config_global[role] = rep
        if body:
            config_bodies.append(body)
    OUT["config_global"] = config_global
    mods = {}
    for role in ("admin", "user"):
        if not ids.get(role):
            continue
        resp = call("/api/config", ids[role])
        if resp["status"] == 200:
            data = json.loads(resp["body"])
            modules = data.get("modules") or {}
            state = None
            if isinstance(modules, dict):
                state = modules.get("checkup") or modules.get("checkup_module")
                if state is None and isinstance(modules.get("states"), dict):
                    state = modules["states"].get("checkup")
            mods[role] = {"found": state is not None,
                          "state": _pick(state, ("desired", "source",
                                                 "effective_runtime",
                                                 "emergency_block",
                                                 "pending_restart",
                                                 "global_value",
                                                 "global_source"))}
    OUT["module_state"] = mods

    config_chat = {}
    chat_id = None
    for cand in ("-1002661910336",):
        if cand.lstrip("-").isdigit():
            chat_id = int(cand)
            break
    if chat_id is not None:
        for role in ("local_admin", "moderator", "user"):
            uid = ids.get(role)
            if not uid:
                continue
            rep, _ = config_report(call("/api/config", uid, chat=chat_id),
                                   role)
            config_chat[role] = rep
    OUT["config_chat"] = config_chat

    # ---------- self-diagnosis payload ----------------------------------
    admin = ids.get("admin")
    diag_text = ""
    if admin:
        resp = call("/api/status/self-diagnosis", admin)
        diag = {"status": resp["status"], "bytes": resp["bytes"]}
        if resp["status"] == 200:
            diag_text = resp["body"]
            data = json.loads(resp["body"])
            rt = data.get("runtime") or {}
            an = data.get("analytics") or {}
            samples = ((data.get("resources") or {}).get("samples") or [])
            diag.update({
                "available": data.get("available"),
                "runtime": {
                    "app_version": rt.get("app_version"),
                    "pid": rt.get("pid"),
                    "started_at": rt.get("started_at"),
                    "uptime_seconds": rt.get("uptime_seconds"),
                    "uptime_type": type(rt.get("uptime_seconds")).__name__,
                    "runtime_type": rt.get("runtime_type"),
                    "deployed_sha": rt.get("deployed_sha"),
                    "repo_origin": rt.get("repo_origin"),
                    "log_backend": rt.get("log_backend"),
                },
                "sources": {
                    "count": len(data.get("sources") or []),
                    "status_hist": _hist(
                        [s.get("status") for s in (data.get("sources") or [])]),
                    "declared_count": sum(
                        1 for s in (data.get("sources") or [])
                        if s.get("fact_kind") == "declared"),
                    "observed_count": sum(
                        1 for s in (data.get("sources") or [])
                        if s.get("fact_kind") == "observed"),
                },
                "missing_evidence_count": (
                    (data.get("missing_evidence") or {}).get("count")),
                "code_check": data.get("code_check"),
                "resources": {
                    "available": (data.get("resources") or {}).get("available"),
                    "samples": len(samples),
                    "process_segments": (
                        data.get("resources") or {}).get("process_segments"),
                    "samples_last_ts": (samples[-1].get("ts") if samples else
                                        None),
                    "db": _pick((data.get("resources") or {}).get("db"),
                                ("db_bytes", "wal_bytes", "shm_bytes",
                                 "free_bytes", "disk_used_pct")),
                },
                "jobs_present": data.get("jobs") is not None,
                "storage_text_present": bool(data.get("storage_text")),
                "analytics": {
                    "window_hours": an.get("window_hours"),
                    "incidents": _pick(
                        an.get("incidents"),
                        ("available", "measured", "reason", "scope", "active",
                         "unacknowledged", "in_window")),
                    "incident_subsystems": len(
                        (an.get("incidents") or {}).get("by_subsystem") or []),
                    "observed_vs_hypothesis": _pick(
                        an.get("observed_vs_hypothesis"),
                        ("available", "measured", "reason", "runs",
                         "observed", "correlated", "not_checked",
                         "observed_share", "hypothesis_available",
                         "hypothesis_share")),
                    "golden_eval": _pick(
                        an.get("golden_eval"),
                        ("available", "measured", "reason", "run_ts",
                         "case_total", "passed", "failed", "false_diagnosis",
                         "code_sha", "schema")),
                    "code_checks": _pick(
                        an.get("code_checks"),
                        ("available", "measured", "reason", "window_hours",
                         "reads", "sha_verified_reads", "sha_unproven_reads",
                         "wrong_sha_reads")),
                    "db_growth": _pick(
                        an.get("db_growth"),
                        ("available", "measured", "reason", "sample_count",
                         "segments", "db_bytes_now", "wal_bytes_now",
                         "db_growth_bytes", "wal_growth_bytes",
                         "free_delta_bytes", "source", "db_scope")),
                    "queue_growth": _pick(
                        an.get("queue_growth"),
                        ("available", "measured", "reason", "sample_count",
                         "segments", "peak_depth", "delta_depth")),
                    "event_counts": _pick(
                        an.get("event_counts"),
                        ("checkup_triggered", "inspect_runtime_called",
                         "read_source_verified", "code_unavailable",
                         "prompt_readback_denied", "prompt_readback_requested")),
                    "secret_value_disclosures": _pick(
                        an.get("secret_value_disclosures"),
                        ("value", "measured", "reason", "scope")),
                },
            })
        else:
            diag["detail"] = _detail(resp["body"])
        OUT["self_diag"] = diag
    # /api/status for the uptime cross-check
    if admin:
        st = call("/api/status", admin)
        st_rep = {"status": st["status"]}
        if st["status"] == 200:
            body = json.loads(st["body"])
            st_rep["uptime_seconds"] = ((body.get("bot") or {})
                                        .get("uptime_seconds"))
            st_rep["started_at"] = ((body.get("bot") or {}).get("started_at"))
            st_rep["version"] = (body.get("bot") or {}).get("version")
        OUT["status_api"] = st_rep

    # ---------- prompt history (D6-03) ----------------------------------
    prompt = {"key": subject}
    if admin:
        resp = call("/api/prompts/%s/versions" % subject, admin)
        prompt["status"] = resp["status"]
        if resp["status"] == 200:
            data = json.loads(resp["body"])
            revs = data.get("revisions") or []
            acts = data.get("activations") or []
            times = sorted(str(r.get("created_at") or "") for r in revs)
            prompt.update({
                "revision_rows_page": len(revs),
                "activation_rows_page": len(acts),
                "newest_revision_at": times[-1] if times else None,
                "active": _pick(data.get("active"),
                                ("revision_id", "origin", "sha256_12",
                                 "chars", "created_at", "source")),
                "effective_origin": data.get("effective_origin"),
                "effective_status": data.get("effective_status"),
                "effective_content_hash": (str(
                    data.get("effective_content_hash") or "")[:12] or None),
                "journal_available": data.get("journal_available"),
                "revisions_after_deploy": sum(
                    1 for t in times if deployed_at and t > deployed_at),
            })
    OUT["prompt"] = prompt
    # factory constant from the deployed bytes (local compute, no live call)
    try:
        sys.path.insert(0, ROOT)
        from services import checkup_prompts as cp
        factory = cp.CHECKUP_SYSTEM_PROMPT
        prompt["factory_chars"] = len(factory)
        prompt["factory_sha12"] = sha12(factory)
        prompt["factory_sha256"] = hashlib.sha256(
            factory.encode("utf-8")).hexdigest()
    except Exception as exc:
        prompt["factory_error"] = type(exc).__name__

    # ---------- access matrix (D2-32 / AMX-01 / GRAL-04) ----------------
    access = {}
    policy_text = ""
    for role in ("admin", "moderator", "user"):
        uid = ids.get(role)
        if not uid:
            continue
        resp = call("/api/access/diagnostic_policy", uid)
        entry = {"status": resp["status"], "bytes": resp["bytes"]}
        if resp["status"] == 200:
            policy_text = resp["body"]
            data = json.loads(resp["body"])
            entry["top_keys"] = sorted(data.keys())[:20]
            entry["categories"] = len(
                (data.get("capabilities") or data.get("matrix") or {}) or {})
            entry["effective_state"] = _pick(
                data.get("effective_state"),
                ("enabled", "source", "updated_at", "mode"))
            entry["has_roles"] = "roles" in data or "role_domain" in data
            entry["has_actions"] = any(
                "action" in k for k in data.keys())
            entry["has_secret_policy"] = "secret_policy" in data
            entry["toggles"] = _count_toggles(data)
        else:
            entry["detail"] = _detail(resp["body"])
        access[role] = entry
    # explain leg: why a class is allowed for the owner
    if admin:
        resp = call(
            "/api/access/diagnostic_policy/explain?telegram_id=%d"
            "&capability=bot_server_state" % admin, admin)
        entry = {"status": resp["status"]}
        if resp["status"] == 200:
            data = json.loads(resp["body"])
            entry["keys"] = sorted(data.keys())[:15]
            entry["allowed"] = data.get("allowed")
            entry["reason_code"] = data.get("reason_code")
            entry["verification"] = data.get("verification")
            entry["message_chars"] = len(str(data.get("message") or ""))
        access["explain"] = entry
    OUT["access_matrix"] = access

    # ---------- prompt history denial legs ------------------------------
    legs = {}
    if ids.get("admin") and ids.get("moderator"):
        a = call("/api/prompts/%s/versions" % subject, ids["admin"])
        m = call("/api/prompts/%s/versions" % subject, ids["moderator"])
        legs["prompt_versions"] = {
            "admin_status": a["status"],
            "moderator_status": m["status"],
            "moderator_detail": _detail(m["body"])}
        sa = call("/api/speech/block/factcheck.base.single", ids["admin"])
        sm = call("/api/speech/block/factcheck.base.single", ids["moderator"])
        legs["speech_block"] = {
            "admin_status": sa["status"],
            "moderator_status": sm["status"],
            "moderator_detail": _detail(sm["body"])}
    OUT["denial_legs"] = legs

    # ---------- secret scan of the real payloads ------------------------
    scan = {}
    try:
        from services import output_projection as op
        snap = op.known_secret_values()
        raw_values = getattr(snap, "values", None) or {}
        values = [v for v in raw_values.values()
                  if isinstance(v, str) and len(v) >= 8]
        complete = bool(getattr(snap, "complete", False))
        scan.update({"snapshot_complete": complete,
                     "snapshot_count": len(values),
                     "missing_sources": list(
                         getattr(snap, "missing", None) or [])[:5]})
        haystacks = {"self_diagnosis": diag_text,
                     "diagnostic_policy": policy_text}
        hits = {}
        for name, text in haystacks.items():
            hits[name] = sum(1 for v in values if v in text)
        scan["hits"] = hits
        if values:
            probe_val = values[0]
            scan["positive_control"] = ("found"
                                        if probe_val in ("x" + diag_text)
                                        else "MISS")
            mutated = probe_val[:-2] + ("ZZ" if probe_val[-2:] != "ZZ" else "YY")
            scan["near_miss_control"] = ("not_found"
                                         if mutated not in diag_text
                                         else "FALSE_POSITIVE")
            report = op.sanitize("token sk-live-ABC1234567890 probe")
            scan["sanitizer_pattern_control"] = {
                "redacted": getattr(report, "redacted", None),
                "kinds": list(getattr(report, "kinds", ()) or [])}
    except Exception as exc:
        scan["error"] = type(exc).__name__ + ": " + str(exc)[:120]
    OUT["secret_scan"] = scan

    # ---------- samples store (D6-20), read-only SQL --------------------
    samples = {}
    db_path = getattr(settings, "DB_PATH", "local_database.db")
    if not os.path.isabs(db_path):
        db_path = os.path.join(ROOT, db_path)
    try:
        uri = "file:%s?mode=ro" % db_path.replace("\\", "/")
        conn = sqlite3.connect(uri, uri=True, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            cur = conn.execute("SELECT COUNT(*) AS c FROM self_diag_samples")
            samples["rows"] = cur.fetchone()["c"]
            cur = conn.execute(
                "SELECT MIN(ts) AS a, MAX(ts) AS b FROM self_diag_samples")
            row = cur.fetchone()
            samples["first_ts"] = row["a"]
            samples["last_ts"] = row["b"]
            samples["age_s"] = (int(time.time()) - int(row["b"])
                                if row["b"] else None)
            cur = conn.execute(
                "SELECT COUNT(*) AS c FROM self_diag_samples "
                "WHERE ts >= ?", (int(time.time()) - 86400,))
            samples["rows_24h"] = cur.fetchone()["c"]
            cur = conn.execute(
                "SELECT pid, COUNT(*) AS c FROM self_diag_samples "
                "GROUP BY pid ORDER BY c DESC LIMIT 5")
            pids = [dict(r) for r in cur.fetchall()]
            samples["pids"] = pids
            samples["main_pid"] = (ident.get("service") or {}).get("MainPID")
            cur = conn.execute(
                "SELECT ts, pid, app_version, db_bytes, wal_bytes, "
                "disk_free_bytes, queue_depth, process_started_at "
                "FROM self_diag_samples ORDER BY ts DESC LIMIT 1")
            last = cur.fetchone()
            samples["last_row"] = dict(last) if last else None
            cur = conn.execute(
                "SELECT ts FROM self_diag_samples ORDER BY ts DESC LIMIT 8")
            ts = [r["ts"] for r in cur.fetchall()]
            if len(ts) >= 2:
                gaps = [ts[i] - ts[i + 1] for i in range(len(ts) - 1)]
                samples["recent_gaps_s"] = gaps
            cur = conn.execute("PRAGMA user_version")
            samples["user_version"] = cur.fetchone()[0]
        finally:
            conn.close()
    except Exception as exc:
        samples["error"] = type(exc).__name__ + ": " + str(exc)[:160]
    OUT["samples_store"] = samples

    # ---------- identity assertion --------------------------------------
    checks = {}
    rt_sha = ((OUT.get("self_diag") or {}).get("runtime") or {}).get(
        "deployed_sha")
    hz = (ident.get("healthz_local") or {})
    hz_body = {}
    try:
        hz_body = json.loads(hz.get("body") or "{}")
    except Exception:
        hz_body = {}
    checks["release_sha_equals_git_head"] = bool(
        deployed_sha and deployed_sha == ident.get("git_head"))
    checks["dirty_tracked_empty"] = (ident.get("git_dirty_tracked") == "")
    checks["runtime_sha_equals_deployed"] = bool(
        rt_sha and deployed_sha and rt_sha == deployed_sha)
    checks["healthz_version_equals_release"] = bool(
        hz_body.get("version") and hz_body.get("version") == version)
    checks["service_active"] = (ident.get("service") or {}).get(
        "ActiveState") == "active"
    checks["pid_matches_service"] = str(
        ((OUT.get("self_diag") or {}).get("runtime") or {}).get("pid")) == str(
        (ident.get("service") or {}).get("MainPID"))
    # discriminating control: a tampered copy must fail the identity check
    tampered = dict(checks)
    tampered_sha = ("0" * 40) if deployed_sha != "0" * 40 else "1" * 40
    tampered["runtime_sha_equals_deployed"] = bool(
        rt_sha and tampered_sha and rt_sha == tampered_sha)
    checks["selftest_tampered_sha_breaks"] = (
        checks["runtime_sha_equals_deployed"]
        and not tampered["runtime_sha_equals_deployed"])
    OUT["identity_checks"] = checks
    OUT["deployed_version"] = version
    OUT["deployed_sha"] = deployed_sha
    print(json.dumps(OUT, ensure_ascii=False, indent=1))


def _detail(body):
    try:
        return json.loads(body).get("detail")
    except Exception:
        return (body or "")[:120]


def _pick(obj, keys):
    if not isinstance(obj, dict):
        return obj
    return {k: obj.get(k) for k in keys if k in obj}


def _hist(values):
    out = {}
    for v in values:
        out[str(v)] = out.get(str(v), 0) + 1
    return out


def _count_toggles(data):
    total = 0
    def walk(node):
        nonlocal total
        if isinstance(node, dict):
            if ("view_roles" in node or "run_roles" in node
                    or "edit_roles" in node):
                total += 1
            for v in node.values():
                walk(v)
        elif isinstance(node, list):
            for v in node:
                walk(v)
    walk(data)
    return total


def summarise(resp):
    entry = {"status": resp.get("status"), "bytes": resp.get("bytes")}
    try:
        entry["detail"] = json.loads(resp.get("body") or "{}").get("detail")
    except Exception:
        entry["detail"] = (resp.get("body") or "")[:80]
    return entry


if __name__ == "__main__":
    main()
