"""Runtime render regression for «Модели и подключения» (MODEL-ROUTING-UX-01).

This is a REAL browser check, not a source-presence grep: the real `web/`
assets are served with a minimal API stub, the SPA is mounted in Chromium,
and the page must actually render (role cards, task registry, editors) and
behave (editor opens; task drawer closes after save/reset).

Review evidence that motivated it: review-r2 R2-UI-01 — a computed/method
mismatch made `providerGroupsFor is not a function`, `#app` stayed empty and
every source-string test was still green.

Usage:
    python tools/ui_model_center_matrix.py [--json-out PATH] [--shot-dir DIR]

Exit code 0 = pass, 1 = failure. The JSON summary is always printed.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

ROOT = pathlib.Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
sys.path.insert(0, str(ROOT))

DESKTOP = {"width": 1440, "height": 900}
MOBILE = {"width": 390, "height": 844}

# Faithful backend stub: the real registry/planner of services.model_slots is
# used, so save/reset produce the same snapshot the product returns.
STATE: dict = {
    "models.llm_base_url": "https://answers.example/v1",
    "models.llm_model_name": "answers-main",
    "keys.llm_api_key": "answers-secret",
    "models.llm_fallback_base_url": "https://answers-fb.example/v1",
    "models.llm_fallback_model": "answers-reserve",
    "keys.llm_fallback_api_key": "answers-fb-secret",
    "models.service_primary_base_url": "https://service.example/v1",
    "models.service_primary_model_name": "service-main",
    "keys.service_primary_api_key": "service-secret",
}

ME = {
    "telegram_id": 5885953495,
    "username": "reviewer",
    "first_name": "R",
    "last_name": "",
    "photo_url": None,
    "role_name": "admin",
    "permissions": {"wildcard": True},
    "is_custom": False,
    "is_global_admin": True,
    "ui_flags": {
        "TOKEN_FLOW_NODEFLOW_ENABLED": True,
        "IMAGE_MODULE_CARD_ENABLED": True,
        "PROMPTS_UI_V2_ENABLED": True,
        "BYOK_IMAGE_KEY_ENABLED": True,
        "DOSSIER_LIVE_FEED_ENABLED": True,
        "ALIASES_KEYSVALUE_RENDER_ENABLED": True,
        "IA_V2_ENABLED": True,
        "UI_GLASS_TIER_OVERRIDE": "auto",
        "UI_HEARTBEAT_CANVAS_ENABLED": True,
        "UI_HEADER_COMPACT_V2": True,
        "UI_LENS_MAX_NODES": 80,
        "UI_SHELL_GLASS_V2": True,
        "UI_HEARTBEAT_PREMIUM": True,
        "UI_SHELL_LAYOUT_V2": True,
        "UI_SHELL_V3": True,
        "UI_AURORA_BG_ENABLED": True,
        "UI_SHELL_FLEX_V3": True,
        "UI_SHELL_GRAPHITE_V3": True,
        "UI_LIQUID_GLASS_LIB": True,
        "UI_AURORA_FLOW_V2": True,
        "UI_POLYGON_BG_ENABLED": True,
        "PERMSOC_BLOCK_GATES_ENABLED": True,
        "UI_STATUS_GRID_V2": True,
        "UI_BUDGETS_SPLIT_ENABLED": True,
        "ANALYTICS_CONTEXT_BUDGETS_ENABLED": True,
    },
}

CONTENT_TYPES = {
    ".js": "application/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".woff": "font/woff",
    ".ico": "image/x-icon",
    ".map": "application/json; charset=utf-8",
}


def _slots():
    """Imported lazily so the module stays importable without project deps."""
    from services import model_slots
    return model_slots


def _install_state() -> None:
    slots = _slots()
    slots.hot.get = lambda key, default=None: STATE.get(key, default)


def snapshot() -> dict:
    slots = _slots()
    return {"text_routing": slots.collect_text_routing(),
            "text_tasks": slots.collect_text_task_routing()}


def apply_assignment(task_id: str, payload: dict) -> dict:
    slots = _slots()
    entries = slots.plan_text_task_assignment(task_id, payload)
    for entry in entries:
        STATE[entry["key"]] = entry["value"]
    return snapshot()


def _config_items() -> list:
    """Minimal real-shaped config rows for the two base connections."""
    items = []
    for key, value in STATE.items():
        if not (key.startswith("models.llm_")
                or key.startswith("models.service_")
                or key.startswith("keys.")):
            continue
        secret = key.startswith("keys.")
        items.append({
            "key": key,
            "value": ({"configured": True,
                       "last4": str(value)[-4:]} if secret else value),
            "secret": secret,
            "type": "str",
            "title": key,
            "category": "keys" if secret else "models",
            "group": "models_main",
        })
    return items


class Handler(BaseHTTPRequestHandler):
    server_version = "ModelCenterMatrix/1.0"

    def log_message(self, *_args):        # quiet: matrix output only
        pass

    # ── helpers ───────────────────────────────────────────────────────────
    def _json(self, status: int, payload) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _file(self, path: pathlib.Path) -> None:
        if not path.is_file():
            self.send_error(404)
            return
        body = path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type",
                         CONTENT_TYPES.get(path.suffix.lower(),
                                           "application/octet-stream"))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if not length:
            return {}
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}

    # ── routing ───────────────────────────────────────────────────────────
    def do_GET(self):                     # noqa: N802 (http.server API)
        path = urlparse(self.path).path
        if path in ("/", "/index.html"):
            self._file(WEB / "index.html")
            return
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        if path.startswith("/api/"):
            self._api_get(path)
            return
        if path.startswith("/web/"):
            self._file(WEB / path[len("/web/"):])
            return
        if path.startswith("/static/"):
            self._file(WEB / path.lstrip("/"))
            return
        self.send_error(404)

    def do_PUT(self):                     # noqa: N802
        path = urlparse(self.path).path
        try:
            if path == "/api/model-routing/roles/service":
                slots = _slots()
                payload = self._read_json()
                if str(payload.get("mode") or "").lower() != "inherit":
                    self._json(422, {"detail": "inherit expected"})
                    return
                for entry in slots.plan_text_role_reset("service"):
                    STATE[entry["key"]] = entry["value"]
                self._json(200, snapshot())
                return
            prefix = "/api/model-routing/tasks/"
            if path.startswith(prefix):
                task_id = unquote(path[len(prefix):])
                self._json(200, apply_assignment(task_id,
                                                 self._read_json()))
                return
        except ValueError as exc:
            self._json(422, {"detail": str(exc)})
            return
        self._json(404, {"detail": "unknown"})

    def _api_get(self, path: str) -> None:
        if path == "/api/me":
            self._json(200, ME)
            return
        if path == "/api/config":
            self._json(200, {"items": _config_items(), "groups": []})
            return
        if path == "/api/config/keys/status":
            self._json(200, {"keys": []})
            return
        if path == "/api/access/me":
            self._json(200, {"role_name": "admin", "permissions": {
                "wildcard": True}, "is_global_admin": True,
                "chats": [], "scope": "global"})
            return
        if path == "/api/access/chats":
            self._json(200, {"chats": []})
            return
        if path == "/api/model-routing":
            _install_state()
            self._json(200, snapshot())
            return
        if path == "/api/oversight/summary":
            self._json(200, {})
            return
        self._json(200, {})


def _start_server() -> tuple[ThreadingHTTPServer, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f"http://127.0.0.1:{server.server_address[1]}"


def _collect_errors(page) -> list:
    errors = []

    def on_console(msg):
        if msg.type == "error":
            errors.append("console: " + msg.text)

    def on_page_error(exc):
        errors.append("pageerror: " + str(exc))

    page.on("console", on_console)
    page.on("pageerror", on_page_error)
    return errors


def _wait_ready(page) -> None:
    page.wait_for_selector(".model-center", state="visible", timeout=20000)
    page.wait_for_function(
        "() => { const n = document.querySelectorAll("
        "'[data-model-task]').length; return n >= 5; }", timeout=20000)


def _run_checks(page, shot_dir: pathlib.Path | None, checks: dict) -> None:
    body_text = page.evaluate(
        "() => (document.body.innerText || '')")
    checks["body_text_len"] = len(body_text)
    checks["body_has_models"] = "Модели и подключения" in body_text
    checks["model_center_count"] = page.locator(".model-center").count()
    checks["role_cards"] = page.locator("[data-model-role]").count()
    checks["task_rows"] = page.locator("[data-model-task]").count()
    checks["active_tabs"] = page.locator(
        "[data-model-section-tab].is-active").count()
    checks["section_tabs"] = page.locator("[data-model-section-tab]").count()
    if shot_dir is not None:
        shot_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot_dir / "models_desktop_initial.png"),
                        full_page=False)

    # Both base cards expose their real editor when asked.
    page.click('[data-model-role-settings="answers"]')
    page.wait_for_selector('[data-block="direct"]', state="visible",
                           timeout=10000)
    checks["answers_editor_visible"] = page.locator(
        '[data-block="direct"]').is_visible()
    checks["answers_editor_has_url"] = "Адрес сервера" in page.locator(
        '[data-block="direct"]').inner_text()
    if shot_dir is not None:
        page.locator('[data-block="direct"]').scroll_into_view_if_needed()
        page.screenshot(path=str(shot_dir / "models_desktop_editor.png"),
                        full_page=False)
    page.click('[data-model-role-settings="answers"]')

    # All four sections exist; the shared host renders the active section's
    # groups and cards (no Teleport: one template, real DOM nodes).
    for section in ("media", "embed", "reliability"):
        page.click(f'[data-model-section-tab="{section}"]')
        page.wait_for_function(
            "(section) => document.querySelectorAll("
            "'[data-model-editors] [data-block]').length > 0"
            " && !!document.querySelector('[data-model-section=\"' + section"
            " + '\"]')", arg=section, timeout=10000)
        marker = page.locator(f'[data-model-section="{section}"]')
        blocks = page.locator("[data-model-editors] [data-block]").count()
        checks[f"section_{section}_visible"] = marker.count() == 1
        checks[f"section_{section}_blocks"] = blocks
        checks[f"section_{section}_state"] = page.evaluate(
            "() => window.__adminbotVm.modelCenterSection")
    page.click('[data-model-section-tab="text"]')
    page.wait_for_function(
        "() => window.__adminbotVm.modelCenterSection === 'text'",
        timeout=10000)
    checks["section_text_visible"] = page.evaluate(
        "() => window.__adminbotVm.modelCenterSection === 'text'")

    # Task drawer: own → save → closes and the row shows the new source.
    page.click('[data-model-task="direct.react"] [data-model-task-edit]')
    page.wait_for_selector("[data-model-task-editor]", state="visible",
                           timeout=10000)
    checks["drawer_opened"] = page.locator(
        "[data-model-task-editor]").is_visible()
    page.check('[data-model-task-editor] input[value="own"]')
    select = page.locator('[data-model-task-editor] select').first
    option_values = select.locator("option").evaluate_all(
        "opts => opts.map(o => o.value).filter(Boolean)")
    checks["drawer_choices"] = len(option_values)
    select.select_option(option_values[0])
    page.click("[data-model-task-save]")
    page.wait_for_selector("[data-model-task-editor]", state="detached",
                           timeout=15000)
    checks["drawer_closed_after_save"] = page.locator(
        "[data-model-task-editor]").count() == 0
    saved_source = page.locator(
        '[data-model-task="direct.react"] [data-task-source]').inner_text()
    checks["source_after_save"] = saved_source.strip()

    # Reset to inherit: drawer closes again and the row reports inheritance.
    page.click('[data-model-task="direct.react"] [data-model-task-edit]')
    page.wait_for_selector("[data-model-task-reset]", state="visible",
                           timeout=10000)
    page.click("[data-model-task-reset]")
    page.wait_for_selector("[data-model-task-editor]", state="detached",
                           timeout=15000)
    checks["drawer_closed_after_reset"] = page.locator(
        "[data-model-task-editor]").count() == 0
    reset_source = page.locator(
        '[data-model-task="direct.react"] [data-task-source]').inner_text()
    checks["source_after_reset"] = reset_source.strip()

    if shot_dir is not None:
        shot_dir.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(shot_dir / "models_desktop_1440x900.png"),
                        full_page=False)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--json-out", default="")
    parser.add_argument("--shot-dir", default="")
    args = parser.parse_args(argv)

    _install_state()
    server, base = _start_server()
    checks: dict = {}
    errors: list = []
    crash = ""
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            try:
                # ── desktop ──────────────────────────────────────────────
                context = browser.new_context(viewport=DESKTOP)
                context.add_init_script(
                    "try { sessionStorage.setItem('adminbot.initData',"
                    " 'query_id=matrix&hash=test'); } catch (e) {}")
                page = context.new_page()
                errors.extend(_collect_errors(page))
                page.on("dialog", lambda dialog: dialog.accept())
                page.goto(base + "/#/ai/llm", wait_until="load")
                try:
                    _wait_ready(page)
                except Exception as exc:      # noqa: BLE001 - diagnostics
                    checks["wait_error"] = str(exc).splitlines()[0][:300]
                    checks["console_errors_early"] = list(errors)
                    checks["body_text_early"] = page.evaluate(
                        "() => (document.body.innerText || '').slice(0, 600)")
                    checks["app_children"] = page.evaluate(
                        "() => (document.getElementById('app') || {children: []})"
                        ".children.length")
                    raise
                checks["viewport_desktop"] = DESKTOP
                _run_checks(page,
                            pathlib.Path(args.shot_dir) if args.shot_dir
                            else None, checks)
                checks["console_errors_desktop"] = list(errors)
                context.close()

                # ── mobile ───────────────────────────────────────────────
                errors_mobile: list = []
                mctx = browser.new_context(viewport=MOBILE,
                                           is_mobile=True,
                                           has_touch=True)
                mctx.add_init_script(
                    "try { sessionStorage.setItem('adminbot.initData',"
                    " 'query_id=matrix&hash=test'); } catch (e) {}")
                mp = mctx.new_page()
                errors_mobile.extend(_collect_errors(mp))
                mp.goto(base + "/#/ai/llm", wait_until="load")
                _wait_ready(mp)
                checks["viewport_mobile"] = MOBILE
                checks["model_center_count_mobile"] = mp.locator(
                    ".model-center").count()
                checks["mobile_body_text_len"] = len(mp.evaluate(
                    "() => (document.body.innerText || '')"))
                checks["mobile_role_cards"] = mp.locator(
                    "[data-model-role]").count()
                checks["mobile_task_rows"] = mp.locator(
                    "[data-model-task]").count()
                overflow = mp.evaluate(
                    "() => { const d = document.documentElement;"
                    " return Math.max(0, d.scrollWidth - "
                    "window.innerWidth); }")
                checks["mobile_horizontal_overflow_px"] = overflow
                checks["console_errors_mobile"] = list(errors_mobile)
                if args.shot_dir:
                    shot = pathlib.Path(args.shot_dir)
                    shot.mkdir(parents=True, exist_ok=True)
                    mp.screenshot(
                        path=str(shot / "models_mobile_390x844.png"),
                        full_page=False)
                mctx.close()
            finally:
                browser.close()
    except Exception as exc:              # noqa: BLE001 - report, don't trace
        crash = f"{type(exc).__name__}: {str(exc).splitlines()[0][:300]}"
    finally:
        server.shutdown()
        server.server_close()

    failures = []
    if checks.get("model_center_count") != 1:
        failures.append("desktop: .model-center is not rendered")
    if checks.get("body_text_len", 0) < 200 or not checks.get(
            "body_has_models"):
        failures.append("desktop: empty page body")
    if checks.get("role_cards") != 2:
        failures.append("desktop: two base role cards missing")
    if checks.get("task_rows", 0) < 5:
        failures.append("desktop: task registry not rendered")
    if checks.get("section_tabs") != 4 or checks.get("active_tabs") != 1:
        failures.append("desktop: four section tabs not rendered")
    if not checks.get("answers_editor_visible"):
        failures.append("desktop: Answers editor does not open")
    for section in ("media", "embed", "reliability"):
        if not checks.get(f"section_{section}_visible"):
            failures.append(f"desktop: section {section} not visible")
        if checks.get(f"section_{section}_blocks", 0) < 1:
            failures.append(f"desktop: section {section} has no blocks")
    if not checks.get("drawer_opened"):
        failures.append("desktop: task drawer does not open")
    if not checks.get("drawer_closed_after_save"):
        failures.append("desktop: drawer stays open after save (R2-UI-02)")
    if checks.get("source_after_save") != "Своя модель":
        failures.append("desktop: row does not reflect saved override")
    if not checks.get("drawer_closed_after_reset"):
        failures.append("desktop: drawer stays open after reset (R2-UI-02)")
    if checks.get("source_after_reset") != "Наследует служебную":
        failures.append("desktop: row does not reflect inherited state")
    if checks.get("model_center_count_mobile") != 1:
        failures.append("mobile: .model-center is not rendered")
    if checks.get("mobile_body_text_len", 0) < 200:
        failures.append("mobile: empty page body")
    if checks.get("mobile_role_cards") != 2:
        failures.append("mobile: role cards missing")
    if checks.get("mobile_horizontal_overflow_px", 0) > 8:
        failures.append("mobile: horizontal page overflow")
    for key in ("console_errors_desktop", "console_errors_mobile"):
        for text in checks.get(key) or []:
            if "TypeError" in text or "not a function" in text:
                failures.append(f"{key}: {text}")

    result = {"status": "PASS" if not failures else "FAIL",
              "checks": checks, "failures": failures}
    if crash:
        result["status"] = "FAIL"
        result["crash"] = crash
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.json_out:
        pathlib.Path(args.json_out).write_text(
            json.dumps(result, ensure_ascii=False, indent=2),
            encoding="utf-8")
    return 0 if not failures and not crash else 1


if __name__ == "__main__":
    raise SystemExit(main())
