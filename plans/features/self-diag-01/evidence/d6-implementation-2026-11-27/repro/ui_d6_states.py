"""D6-19/20 UI evidence harness (run-scoped, not product code).

Renders the REAL worktree web/index.html + web/app.js in Chromium with
deterministic API stubs. The self-diagnosis payloads are produced by the REAL
builders from this candidate (empty DB / seeded DB / db=None), so the three UI
states are not hand-written fiction.
"""

import asyncio
import json
import os
import sys
import threading
import time
from http.server import ThreadingHTTPServer

REPO = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\self-diag-01-0ccfa8fbf52b-fbaf7c20"
RUN = r"C:\Users\main\.config\opencode\WorkspaceData\runs\c742e4de9e92c489\self-diag-01-0ccfa8fbf52b\probe-c7d6368302"
sys.path.insert(0, REPO)
sys.path.insert(0, os.path.join(REPO, "tools"))
os.chdir(REPO)

import ui_round1025_matrix as M  # generic stubs/TMA/server (reuse)

from services.database import DatabaseService
from web.api import routes

NOW = int(time.time())
SINCE = NOW - 86400


async def _extras(db):
    samples = await routes._self_diag_samples_block(db, SINCE)
    extras = await routes._self_diag_extras(db, SINCE, samples_block=samples)
    return extras, samples


async def _seed(db):
    async def _body(conn):
        for index, (incident_id, subsystem, severity, repeat, last_ts,
                    ack) in enumerate([
                        ("i1", "watchdog.jobs", "ERROR", 3, NOW - 120, None),
                        ("i2", "watchdog.jobs", "WARN", 2, NOW - 300, None),
                        ("i3", "archive", "INFO", 1, NOW - 600, NOW - 500),
                    ]):
            await conn.execute(
                "INSERT INTO mca_incidents (incident_id, fingerprint, "
                "process_id, pipeline_type, severity, title, first_ts, "
                "last_ts, repeat_count, acknowledged_at, created_at, "
                "updated_at) VALUES (?, ?, 'watchdog.jobs', ?, ?, 't', ?, ?, "
                "?, ?, ?, ?)",
                (incident_id, incident_id, subsystem, severity, last_ts,
                 last_ts, repeat, ack, last_ts, last_ts))
        await conn.execute(
            "INSERT INTO mca_events (ts, level, event_name, outcome, "
            "component, source_ref_json) VALUES (?, 'ERROR', 'x', 'success', "
            "'db', NULL)", (NOW - 60,))
        await conn.execute(
            "INSERT INTO mca_events (ts, level, event_name, outcome, "
            "component, source_ref_json) VALUES (?, 'INFO', "
            "'checkup_triggered', 'success', 'checkup', ?)",
            (NOW - 90, json.dumps({"claims": {"observed": 7,
                                              "correlated": 2,
                                              "not_checked": 1,
                                              "unknown": 0}})))
        await conn.execute(
            "INSERT INTO mca_events (ts, level, event_name, outcome, "
            "component, source_ref_json) VALUES (?, 'INFO', "
            "'inspect_runtime_called', 'success', 'self_diag', ?)",
            (NOW - 120, json.dumps({"claims": {"observed": 3,
                                               "correlated": 0,
                                               "not_checked": 2,
                                               "unknown": 0}})))
        await conn.execute(
            "INSERT INTO mca_events (ts, level, event_name, outcome, "
            "source_ref_json) VALUES (?, 'INFO', 'self_diag_golden_run', "
            "'success', ?)",
            (NOW - 400, json.dumps({
                "schema": 1, "case_total": 37, "passed": 36, "failed": 1,
                "false_diagnosis": 1, "false_diagnosis_ids": ["G02b"],
                "by_category": {"negative": 2}, "code_sha": "a" * 40})))
        identities = [
            {"deployed_sha": "a" * 40, "checkout_sha": "b" * 40,
             "sha_match": False, "revision_kind": "checkout",
             "version_verified": False, "reason": None},
            {"deployed_sha": "c" * 40, "checkout_sha": "c" * 40,
             "sha_match": True, "revision_kind": "checkout",
             "version_verified": True, "reason": None},
            {"deployed_sha": None, "checkout_sha": None, "sha_match": None,
             "revision_kind": "deployed_files", "version_verified": False,
             "reason": None},
        ]
        for index, identity in enumerate(identities):
            await conn.execute(
                "INSERT INTO mca_events (ts, level, event_name, outcome, "
                "source_ref_json) VALUES (?, 'INFO', 'read_source_verified', "
                "'success', ?)",
                (NOW - 200 - index, json.dumps({"check": "source_identity",
                                                **identity})))
        for index in range(6):
            ts = NOW - 86400 + index * 3600
            await conn.execute(
                "INSERT INTO self_diag_samples (ts, pid, process_started_at, "
                "app_version, cpu_percent, mem_percent, rss_mb, "
                "disk_total_bytes, disk_used_bytes, disk_free_bytes, "
                "db_bytes, wal_bytes, queue_depth, queue_age_seconds, "
                "active_jobs, sample_source) VALUES (?, 4321, ?, '2.58.254', "
                "?, 41.0, 210.0, 1000000000, 400000000, ?, ?, ?, ?, 30, 1, "
                "'maintenance_tick')",
                (ts, NOW - 9000, 10.0 + index, 600000000 - index * 1000000,
                 48000000 + index * 200000, 3000000 + index * 50000,
                 index))
    await db.write_transaction(_body, op_name="ui_evidence_seed")


def _payload(extras, samples, *, available_resources=True):
    return {
        "available": True,
        "generated_at": "2026-11-27T10:00:00+00:00",
        "chat_id": None,
        "runtime": {
            "app_version": "2.58.254", "pid": 4321,
            "started_at": "2026-11-27T00:00:00+00:00",
            "uptime_seconds": 36000, "runtime_type": "python",
            "python": "3.12.0", "platform": "Linux",
            "deployed_sha": "a" * 40, "checkout_sha": "a" * 40,
            "branch": "master", "dirty": False,
            "repo_origin": "example/self-diag", "identity_source": "git",
            "commits_since_deploy": 0,
            "local_source_verification": "verified_deployed",
        },
        "sources": [],
        "missing_evidence": {"count": 0, "items": []},
        "resources": {
            "available": available_resources, "source": "psutil",
            "cpu_percent": 11.5, "cpu_count": 4,
            "memory": {"total": 2000000000, "used": 800000000,
                       "percent": 40.0},
            "disk": {"total": 1000000000, "used": 400000000,
                     "percent": 40.0},
            "process": {"pid": 4321, "rss_mb": 210.0, "threads": 12,
                        "cpu": 4.0},
            "loadavg": [0.12, 0.2, 0.3],
            "samples": samples["samples"],
            "process_segments": samples["process_segments"],
            "db": None, "known_missing": None,
        },
        "jobs": {"tasks": {"queue_depth": 3, "active": 1}, "archive": {},
                 "lock": {}},
        "integrations": {},
        "code_check": {"source_read_enabled": True,
                       "provider": "local_snapshot",
                       "repo_origin": "example/self-diag"},
        "storage_text": None,
        "analytics": {
            "window_hours": 24,
            "generated_at": "2026-11-27T10:00:00+00:00",
            "inspect_runtime": {"triggered": 3, "calls": 3, "partial": 0,
                                "complete": 3, "skipped": 0,
                                "partial_share": 0.0, "p50_ms": 120.0,
                                "p95_ms": 240.0, "by_stage": [],
                                "last_success_ts": NOW - 120,
                                "measured": True},
            "checkup": {"triggered": 1, "calls": 1, "partial": 0,
                        "complete": 1, "skipped": 0, "partial_share": 0.0,
                        "p50_ms": 900.0, "p95_ms": 900.0, "by_stage": [],
                        "last_success_ts": NOW - 90, "measured": True},
            "get_bot_health": {"triggered": 0, "calls": 0, "partial": 0,
                               "complete": 0, "skipped": 0,
                               "partial_share": None, "p50_ms": None,
                               "p95_ms": None, "by_stage": [],
                               "last_success_ts": None, "measured": False},
            "event_counts": {"checkup_triggered": 1,
                             "inspect_runtime_called": 3,
                             "read_source_verified": 3,
                             "read_source_attempted": 3},
            "secret_value_disclosures": {
                "value": None, "measured": False,
                "reason": "no_deliveries_in_window"},
            "retries": {"value": None, "measured": False},
            "cache_hits": {"value": None, "measured": False},
            "stale_reads": {"value": None, "measured": False},
            **extras,
        },
        "window": {"since": SINCE, "until": NOW},
    }


async def _build_payloads():
    empty_db = DatabaseService(":memory:")
    await empty_db.initialize()
    empty_extras, empty_samples = await _extras(empty_db)
    await empty_db.close()

    seeded_db = DatabaseService(":memory:")
    await seeded_db.initialize()
    await _seed(seeded_db)
    seeded_extras, seeded_samples = await _extras(seeded_db)
    await seeded_db.close()

    none_extras, none_samples = await _extras(None)

    return {
        "no-history": _payload(empty_extras, empty_samples),
        "with-data": _payload(seeded_extras, seeded_samples),
        "unavailable": _payload(none_extras, none_samples,
                                available_resources=False),
    }


def main() -> int:
    from playwright.sync_api import sync_playwright

    os.makedirs(RUN, exist_ok=True)
    payloads = asyncio.run(_build_payloads())
    for name, payload in payloads.items():
        with open(os.path.join(RUN, "payload-%s.json" % name), "w",
                  encoding="utf-8") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=1)

    M.API_STUBS.insert(0, ("/api/status/self-diagnosis", {}))
    httpd = ThreadingHTTPServer(("127.0.0.1", 8896), M._Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    report = {"viewports": {}, "console": [], "post_requests": 0,
              "screenshots": [], "failures": []}
    viewports = [(1440, 900), (390, 844)]
    checks = {
        "with-data": ["Рост за 24 ч:", "false diagnosis:", "доля observed:",
                      "против неправильного SHA:", "активных",
                      "подтверждённый SHA:"],
        "no-history": ["записей нет", "прогонов не записано",
                       "Проверок кода в окне нет",
                       "История начнёт копиться после выкладки",
                       "Доля observed не измерена"],
        "unavailable": ["источник недоступен"],
    }
    with sync_playwright() as p:
        try:
            # «Реальный Chrome»: установленный Google Chrome, а не бандл.
            browser = p.chromium.launch(channel="chrome")
            report["browser_channel"] = "chrome"
        except Exception as exc:      # pragma: no cover - fallback окружения
            browser = p.chromium.launch()
            report["browser_channel"] = "chromium-fallback:%s" % type(
                exc).__name__
        for width, height in viewports:
            for state, expected in checks.items():
                current = {"payload": payloads[state]}
                ctx = browser.new_context(
                    viewport={"width": width, "height": height})
                ctx.add_init_script(M.TMA_STUB)
                posts = {"count": 0}

                def _route(route, _request=None):
                    request = route.request
                    url = request.url.split("?")[0]
                    if request.method != "GET":
                        posts["count"] += 1
                    if url.endswith("/api/status/self-diagnosis"):
                        body = current["payload"]
                    elif url.endswith("/api/config"):
                        body = M.CONFIG_STUB
                    else:
                        body = M._stub_for(request.url)
                    route.fulfill(status=200,
                                  content_type="application/json",
                                  body=json.dumps(body))
                ctx.route("**/api/**", _route)
                page = ctx.new_page()
                errors = []
                page.on("console", lambda m, b=errors: (
                    b.append("%s: %s" % (m.type, m.text[:200]))
                    if m.type == "error" else None))
                page.on("pageerror", lambda e, b=errors: b.append(
                    "pageerror: " + str(e)[:300]))
                page.goto("http://127.0.0.1:8896/web/index.html#/status",
                          wait_until="load")
                page.wait_for_selector(".app-shell", timeout=10000)
                page.wait_for_timeout(700)
                page.click("[data-self-diagnosis-refresh]", timeout=8000)
                page.wait_for_selector("[data-self-diagnosis-analytics]",
                                       timeout=8000)
                page.wait_for_timeout(400)
                block = page.locator("[data-self-diagnosis]")
                block.scroll_into_view_if_needed()
                text = block.inner_text()
                missing = [item for item in expected if item not in text]
                if missing:
                    report["failures"].append(
                        "%dx%d %s: missing text %s" % (width, height, state,
                                                       missing))
                if state == "unavailable" and text.count(
                        "источник недоступен") < 5:
                    report["failures"].append(
                        "%dx%d %s: unavailable texts < 5" % (width, height,
                                                             state))
                overflow = page.evaluate(
                    "() => document.documentElement.scrollWidth - "
                    "window.innerWidth")
                if overflow > 1:
                    report["failures"].append(
                        "%dx%d %s: horizontal overflow %s" % (width, height,
                                                              state, overflow))
                if errors:
                    report["console"].extend(errors)
                    report["failures"].append(
                        "%dx%d %s: console errors %s" % (width, height, state,
                                                         errors))
                if posts["count"]:
                    report["post_requests"] += posts["count"]
                    report["failures"].append(
                        "%dx%d %s: POST on read-only page" % (width, height,
                                                              state))
                name = "ui-%d-%s.png" % (width, state)
                path = os.path.join(RUN, name)
                # Мобильный блок выше одного экрана 390x844: сохраняем ширину
                # 390 (проверяемый контракт), увеличивая высоту, чтобы в кадр
                # попали все три состояния строк, а не только верх блока.
                if width < 768:
                    page.set_viewport_size({"width": width,
                                            "height": max(height, 2200)})
                    page.wait_for_timeout(300)
                block.screenshot(path=path)
                report["screenshots"].append(name)
                report["viewports"]["%dx%d-%s" % (width, height, state)] = {
                    "text_chars": len(text),
                    "overflow": overflow,
                    "console_errors": len(errors),
                }
                ctx.close()
        browser.close()
    httpd.shutdown()
    with open(os.path.join(RUN, "ui-report.json"), "w",
              encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"failures": report["failures"],
                      "screenshots": report["screenshots"],
                      "console": report["console"]}, ensure_ascii=False,
                     indent=1))
    return 1 if report["failures"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
