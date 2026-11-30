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
import os
import pathlib
import sys
import threading
import uuid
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

# MR-COMPLETE-03: arbitrary reusable text connections served by this stub.
# Shapes mirror the real endpoints: ids are ``c`` + 10 hex chars (the backend
# generates ``"c" + uuid4().hex[:10]``), a key is optional and mutations answer
# with the same bodies the product does (single view / delete snapshot).
CONNECTIONS: dict = {}
TASK_CONNECTION_ASSIGNMENTS: dict = {}
GET_ROUTING_COUNT = [0]
# F-3: the backend returns connections sorted by their random id, so the gate
# must not depend on creation order. ``UI_MATRIX_ID_MODE=asc|desc`` deterministically
# forces both sort orders (test infrastructure only); the default stays random.
ID_MODE = (os.environ.get("UI_MATRIX_ID_MODE") or "random").strip().lower()
_ID_COUNTER = [0]


def _new_connection_id() -> str:
    existing = set(CONNECTIONS)
    if ID_MODE in ("asc", "desc"):
        while True:
            _ID_COUNTER[0] += 1
            number = _ID_COUNTER[0]
            if ID_MODE == "desc":
                number = 0xFFFFFFFFFF - number
            candidate = "c" + format(number, "x").rjust(10, "0")
            if candidate not in existing:
                return candidate
    while True:
        candidate = "c" + uuid.uuid4().hex[:10]
        if candidate not in existing:
            return candidate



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


def _provider_from_url(base_url) -> str:
    return urlparse(str(base_url or "")).hostname or ""


def _conn_by_ref(ref):
    text = str(ref or "")
    if not text.startswith("connection:"):
        return None
    return CONNECTIONS.get(text.split(":", 1)[1])


def _conn_profile_view(conn: dict) -> dict:
    return {
        "name": conn["name"],
        "provider": _provider_from_url(conn["base_url"]),
        "model": conn["model"],
        "base_url": conn["base_url"],
        "configured": True,
        "source": "connection",
        "inherited_from": None,
    }


def _public_connection(conn: dict) -> dict:
    ref = f"connection:{conn['id']}"
    users = sorted(
        task_id for task_id, assign in TASK_CONNECTION_ASSIGNMENTS.items()
        if assign.get("primary") == ref or assign.get("reserve") == ref)
    key = str(conn.get("api_key") or "")
    return {
        "id": conn["id"],
        "name": conn["name"],
        "provider": _provider_from_url(conn["base_url"]),
        "model": conn["model"],
        "base_url": conn["base_url"],
        "has_key": bool(key),
        "key_last4": (key[-4:] if key else ""),
        "in_use_by": users,
    }


def _connections_public() -> list:
    return [_public_connection(conn) for conn in
            sorted(CONNECTIONS.values(), key=lambda c: c["id"])]


def _profile_view_from_catalog(profile) -> dict:
    return {
        "name": profile.name,
        "provider": _provider_from_url(profile.base_url),
        "model": profile.model,
        "base_url": profile.base_url,
        "configured": True,
        "source": profile.source,
        "inherited_from": None,
    }


def _assignment_chain(slots, assign: dict) -> list:
    """Resolve a primary/reserve assignment exactly like the real backend.

    ``connection:<id>`` resolves to the connection profile; any other id is a
    role/legacy catalog profile, so mixed assignments are represented too.
    """
    chain = []
    catalog = None
    for slot in ("primary", "reserve"):
        ref = str(assign.get(slot) or "").strip()
        if not ref:
            continue
        conn = _conn_by_ref(ref)
        if conn is not None:
            chain.append(_conn_profile_view(conn))
            continue
        if catalog is None:
            catalog = slots._configured_profile_catalog()
        profile = catalog.get(ref)
        if profile is not None:
            chain.append(_profile_view_from_catalog(profile))
    return chain


def snapshot() -> dict:
    slots = _slots()
    data = {
        "text_routing": slots.collect_text_routing(),
        "text_tasks": slots.collect_text_task_routing(),
        "connections": _connections_public(),
    }
    by_id = {task["id"]: task for task in data["text_tasks"]}
    for task_id, assign in TASK_CONNECTION_ASSIGNMENTS.items():
        task = by_id.get(task_id)
        if task is None:
            continue
        task["source"] = "own"
        task["source_label"] = "Своя модель"
        task["assignment"] = {"primary": assign.get("primary"),
                              "reserve": assign.get("reserve")}
        task["chain"] = _assignment_chain(slots, assign)
    return data



def _clear_task_legacy(slots, task_id: str) -> None:
    try:
        entries = slots.plan_text_task_assignment(task_id, {"mode": "inherit"})
    except ValueError:
        return
    for entry in entries:
        STATE[entry["key"]] = entry["value"]


def apply_assignment(task_id: str, payload: dict) -> dict:
    slots = _slots()
    mode = str(payload.get("mode") or "").lower()
    primary = str(payload.get("primary") or "")
    reserve = str(payload.get("reserve") or "")
    if mode == "inherit":
        TASK_CONNECTION_ASSIGNMENTS.pop(task_id, None)
        _clear_task_legacy(slots, task_id)
        return snapshot()
    if primary.startswith("connection:") or reserve.startswith("connection:"):
        # Mixed assignments are legal: a role/legacy profile may be primary
        # while an arbitrary connection is the reserve (the backend accepts it).
        if not primary:
            raise ValueError("выберите основное подключение")
        catalog = slots._configured_profile_catalog()
        for ref in (primary, reserve):
            if not ref:
                continue
            if ref.startswith("connection:"):
                conn = _conn_by_ref(ref)
                if conn is None:
                    raise ValueError("подключение не найдено")
                if not conn.get("api_key"):
                    # Mirrors the backend: only complete connections are
                    # selectable, a keyless one is rejected with 422.
                    raise ValueError("выберите настроенное подключение")
            elif ref not in catalog:
                raise ValueError("модель не настроена")

        _clear_task_legacy(slots, task_id)
        TASK_CONNECTION_ASSIGNMENTS[task_id] = {
            "primary": primary, "reserve": reserve or None}
        return snapshot()
    TASK_CONNECTION_ASSIGNMENTS.pop(task_id, None)
    entries = slots.plan_text_task_assignment(task_id, payload)
    for entry in entries:
        STATE[entry["key"]] = entry["value"]
    return snapshot()


def create_connection(payload: dict) -> dict:
    name = str(payload.get("name") or "").strip()
    base_url = str(payload.get("base_url") or "").strip()
    model = str(payload.get("model") or "").strip()
    api_key = str(payload.get("api_key") or "").strip()
    if not name:
        raise ValueError("Укажите название подключения")
    if not base_url:
        raise ValueError("Укажите адрес сервера")
    if not base_url.startswith(("http://", "https://")):
        raise ValueError("Адрес сервера должен начинаться с http:// или https://")
    if not model:
        raise ValueError("Укажите модель")
    cid = _new_connection_id()
    CONNECTIONS[cid] = {"id": cid, "name": name, "base_url": base_url,
                        "model": model, "api_key": api_key}
    # Real POST answers 201 with the single credential-free connection view.
    return _public_connection(CONNECTIONS[cid])


def update_connection(cid: str, payload: dict) -> dict:
    conn = CONNECTIONS.get(cid)
    if conn is None:
        raise ValueError("подключение не найдено")
    fields = (("name", "название"), ("base_url", "адрес сервера"),
              ("model", "модель"))
    for field, label in fields:
        if field in payload and payload[field] is not None:
            value = str(payload[field]).strip()
            if not value:
                raise ValueError("Укажите " + label)
            if field == "base_url" and not value.startswith(
                    ("http://", "https://")):
                raise ValueError(
                    "Адрес сервера должен начинаться с http:// или https://")
            conn[field] = value
    key = str(payload.get("api_key") or "").strip()
    if key:                       # empty key keeps the stored secret
        conn["api_key"] = key
    # Real PUT answers 200 with the single credential-free connection view.
    return _public_connection(conn)


def delete_connection(cid: str) -> dict:
    if cid not in CONNECTIONS:
        raise ValueError("подключение не найдено")
    conn = CONNECTIONS.pop(cid)
    ref = f"connection:{cid}"
    affected = []
    for task_id, assign in list(TASK_CONNECTION_ASSIGNMENTS.items()):
        # The backend clears the WHOLE assignment when either slot referenced
        # the deleted connection (plan_connection_delete pops the route).
        if (assign.get("primary") == ref
                or assign.get("reserve") == ref):
            TASK_CONNECTION_ASSIGNMENTS.pop(task_id, None)
            affected.append(task_id)

    # Real DELETE answers 200 with the full snapshot plus deterministic
    # affected ids and the deleted view, so no extra GET is needed.
    data = snapshot()
    data["deleted"] = _public_connection(dict(conn, api_key=""))
    data["affected_tasks"] = sorted(affected)
    data["affected_roles"] = []
    return data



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
            conn_prefix = "/api/model-routing/connections/"
            if path.startswith(conn_prefix):
                cid = unquote(path[len(conn_prefix):])
                self._json(200, update_connection(cid, self._read_json()))
                return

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

    def do_POST(self):                    # noqa: N802
        path = urlparse(self.path).path
        try:
            if path == "/api/model-routing/connections":
                # Real POST answers 201 with the single connection view.
                self._json(201, create_connection(self._read_json()))
                return
        except ValueError as exc:
            self._json(422, {"detail": str(exc)})
            return
        self._json(404, {"detail": "unknown"})

    def do_DELETE(self):                  # noqa: N802
        path = urlparse(self.path).path
        prefix = "/api/model-routing/connections/"
        if path.startswith(prefix):
            try:
                cid = unquote(path[len(prefix):])
                self._json(200, delete_connection(cid))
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
            GET_ROUTING_COUNT[0] += 1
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


def _run_connection_checks(page, shot_dir: pathlib.Path | None,
                           checks: dict, dialogs: list) -> None:
    """MR-COMPLETE-03: create -> primary -> reserve -> delete -> inherit."""
    page.locator("[data-model-connections]").scroll_into_view_if_needed()
    checks["connections_card"] = page.locator("[data-model-connections]").count()
    checks["connections_empty_initial"] = page.locator(
        "[data-model-connections-empty]").count() == 1

    # Required fields are validated by the API; its message stays visible and
    # the modal does not close.
    page.click("[data-model-connection-create]")
    page.wait_for_selector("[data-model-connection-editor]", state="visible",
                           timeout=10000)
    page.click("[data-model-connection-save]")
    page.wait_for_selector("[data-model-connection-error]", state="visible",
                           timeout=10000)
    checks["connection_validation_error"] = (
        "название" in page.locator(
            "[data-model-connection-error]").inner_text().lower())
    page.click("[data-model-connection-cancel]")
    page.wait_for_selector("[data-model-connection-editor]", state="detached",
                           timeout=10000)

    def create_connection(name, url, model, key):
        page.click("[data-model-connection-create]")
        page.wait_for_selector("[data-model-connection-editor]", state="visible",
                               timeout=10000)
        page.fill("[data-model-connection-name]", name)
        page.fill("[data-model-connection-base-url]", url)
        page.fill("[data-model-connection-model]", model)
        if key:
            page.fill("[data-model-connection-key]", key)
        page.click("[data-model-connection-save]")
        page.wait_for_selector("[data-model-connection-editor]", state="detached",
                               timeout=15000)

    # POST answers with a single view, so the UI must reload the snapshot via
    # GET; the row only appears if that fallback actually runs.
    gets_before = GET_ROUTING_COUNT[0]
    create_connection("Основное доп. подключение",
                      "https://conn-a.example/v1", "conn-a-model",
                      "secret-aaaa1234")
    page.wait_for_function(
        "() => document.querySelectorAll('[data-model-connection]').length === 1",
        timeout=15000)
    checks["connection_create_uses_get_fallback"] = (
        GET_ROUTING_COUNT[0] > gets_before)
    row = page.locator("[data-model-connection]").first
    row_text = row.inner_text()
    checks["connection_created"] = True
    checks["connection_name_visible"] = "Основное доп. подключение" in row_text
    checks["connection_model_visible"] = "conn-a-model" in row_text
    checks["connection_endpoint_visible"] = "conn-a.example" in row_text
    checks["connection_key_last4"] = "1234" in row_text
    checks["connection_secret_hidden"] = "secret-aaaa1234" not in row_text
    checks["connection_usage_initially_empty"] = "Не используется" in row_text
    conn_a_id = row.get_attribute("data-model-connection")
    # Real ids are strings `c` + 10 hex chars, never integers.
    checks["connection_id_shape"] = bool(
        isinstance(conn_a_id, str) and len(conn_a_id) == 11
        and conn_a_id[0] == "c"
        and all(ch in "0123456789abcdef" for ch in conn_a_id[1:]))

    # F-1: a keyless connection is a legal card entry but the backend rejects
    # it as an assignment target (422), so it must never be offered in the
    # primary/reserve selects. The configured connection stays selectable.
    create_connection("Без ключа", "https://keyless.example/v1",
                      "keyless-model", "")
    page.wait_for_function(
        "() => document.querySelectorAll('[data-model-connection]').length === 2",
        timeout=15000)
    keyless_row = page.locator("[data-model-connection]",
                               has_text="Без ключа").first
    keyless_text = keyless_row.inner_text()
    keyless_id = keyless_row.get_attribute("data-model-connection")
    checks["keyless_connection_rendered"] = "Ключ не задан" in keyless_text
    checks["keyless_connection_no_secret"] = "Ключ: " not in keyless_text
    checks["key_last4_null_safe"] = page.evaluate(
        "() => window.__adminbotVm.connectionKeyState("
        "{has_key: false, key_last4: null})") == "Ключ не задан"
    checks["key_last4_empty_safe"] = page.evaluate(
        "() => window.__adminbotVm.connectionKeyState("
        "{has_key: false, key_last4: ''})") == "Ключ не задан"
    page.click('[data-model-task="direct.react"] [data-model-task-edit]')
    page.wait_for_selector("[data-model-task-editor]", state="visible",
                           timeout=10000)
    page.check('[data-model-task-editor] input[value="own"]')
    page.wait_for_selector("[data-model-task-primary]", state="visible",
                           timeout=10000)
    opts_primary = page.locator(
        "[data-model-task-primary] option").evaluate_all(
            "opts => opts.map(o => o.value)")
    opts_reserve = page.locator(
        "[data-model-task-reserve] option").evaluate_all(
            "opts => opts.map(o => o.value)")
    checks["configured_connection_assignable"] = (
        "connection:" + conn_a_id) in opts_primary
    checks["keyless_not_in_primary"] = (
        "connection:" + keyless_id) not in opts_primary
    checks["keyless_not_in_reserve"] = (
        "connection:" + keyless_id) not in opts_reserve
    page.click("[data-model-task-cancel]")
    page.wait_for_selector("[data-model-task-editor]", state="detached",
                           timeout=10000)
    page.click(f'[data-model-connection-delete="{keyless_id}"]')
    page.wait_for_function(
        "() => document.querySelectorAll('[data-model-connection]').length === 1",
        timeout=15000)
    checks["keyless_connection_deleted"] = True


    # Edit without a new key: empty api_key must keep the stored secret. The
    # full secret is never echoed back, so only last4 stays visible.
    page.click(f'[data-model-connection-edit="{conn_a_id}"]')
    page.wait_for_selector("[data-model-connection-editor]", state="visible",
                           timeout=10000)
    checks["connection_edit_prefilled"] = page.input_value(
        "[data-model-connection-name]") == "Основное доп. подключение"
    page.fill("[data-model-connection-name]",
              "Основное доп. подключение (изм.)")
    page.fill("[data-model-connection-key]", "")
    gets_before = GET_ROUTING_COUNT[0]
    page.click("[data-model-connection-save]")
    page.wait_for_selector("[data-model-connection-editor]", state="detached",
                           timeout=15000)
    page.wait_for_function(
        "() => { const r = document.querySelector('[data-model-connection]');"
        " return r && r.innerText.includes('(изм.)'); }", timeout=15000)
    checks["connection_update_uses_get_fallback"] = (
        GET_ROUTING_COUNT[0] > gets_before)
    edited_text = page.locator("[data-model-connection]").first.inner_text()
    checks["connection_edit_updated"] = "(изм.)" in edited_text
    checks["connection_edit_key_kept"] = (
        "1234" in edited_text and "secret-aaaa1234" not in edited_text)


    create_connection("Резервное доп. подключение",
                      "https://conn-b.example/v1", "conn-b-model",
                      "secret-bbbb5678")
    page.wait_for_function(
        "() => document.querySelectorAll('[data-model-connection]').length === 2",
        timeout=15000)
    checks["connections_second_created"] = True
    # F-3: locate by a stable semantic marker, never by DOM position. The
    # backend returns connections sorted by (random) id, so nth(1) sometimes
    # pointed at the primary and the reserve select — which excludes the
    # primary by design — then failed to offer the reserve.
    conn_b_row = page.locator("[data-model-connection]",
                              has_text="Резервное доп. подключение").first
    conn_b_id = conn_b_row.get_attribute("data-model-connection")
    conn_a_row = page.locator("[data-model-connection]",
                              has_text="(изм.)").first
    checks["row_lookup_by_marker"] = (
        conn_a_row.get_attribute("data-model-connection") == conn_a_id
        and bool(conn_b_id) and conn_b_id != conn_a_id)
    checks["connection_ids_sorted_ascending"] = (
        [conn_a_id, conn_b_id] == sorted([conn_a_id, conn_b_id]))


    # Assign A as primary and B as reserve on a task that supports reserve.
    page.click('[data-model-task="direct.react"] [data-model-task-edit]')
    page.wait_for_selector("[data-model-task-editor]", state="visible",
                           timeout=10000)
    page.check('[data-model-task-editor] input[value="own"]')
    page.wait_for_selector("[data-model-task-primary]", state="visible",
                           timeout=10000)
    primary_values = page.locator(
        "[data-model-task-primary] option").evaluate_all(
            "opts => opts.map(o => o.value)")
    checks["primary_has_connection"] = (
        "connection:" + conn_a_id) in primary_values
    page.select_option("[data-model-task-primary]", "connection:" + conn_a_id)
    reserve_values = page.locator(
        "[data-model-task-reserve] option").evaluate_all(
            "opts => opts.map(o => o.value)")
    checks["reserve_has_connection"] = (
        "connection:" + conn_b_id) in reserve_values
    page.select_option("[data-model-task-reserve]", "connection:" + conn_b_id)
    page.click("[data-model-task-save]")
    page.wait_for_selector("[data-model-task-editor]", state="detached",
                           timeout=15000)
    page.wait_for_function(
        "() => { const el = document.querySelector('[data-model-task=\"direct.react\"]');"
        " return el && el.innerText.includes('conn-a-model'); }", timeout=15000)
    checks["conn_primary_source"] = page.locator(
        '[data-model-task="direct.react"] [data-task-source]').inner_text().strip()
    checks["conn_chain"] = page.locator(
        '[data-model-task="direct.react"]').inner_text()
    checks["conn_usage_primary"] = "Анализ инструментов" in page.locator(
        f'[data-model-connection-usage="{conn_a_id}"]').inner_text()
    checks["conn_usage_reserve"] = "Анализ инструментов" in page.locator(
        f'[data-model-connection-usage="{conn_b_id}"]').inner_text()
    if shot_dir is not None:
        page.locator("[data-model-connections]").scroll_into_view_if_needed()
        page.screenshot(path=str(shot_dir / "models_desktop_connections.png"),
                        full_page=False)

    # F-2: deleting the RESERVE connection clears the WHOLE assignment (the
    # backend pops the route, it does not just drop the reserve), so the task
    # returns to inherit. The DELETE response is a full snapshot plus affected
    # ids, so it is applied directly without a GET.
    confirms_before = dialogs.count("confirm")
    gets_before = GET_ROUTING_COUNT[0]
    page.click(f'[data-model-connection-delete="{conn_b_id}"]')
    page.wait_for_function(
        "() => document.querySelectorAll('[data-model-connection]').length === 1",
        timeout=15000)
    checks["connection_delete_applies_snapshot"] = (
        GET_ROUTING_COUNT[0] == gets_before)
    checks["connection_delete_confirmed"] = (
        dialogs.count("confirm") > confirms_before)
    page.wait_for_function(
        "() => { const el = document.querySelector('[data-model-task=\"direct.react\"]');"
        " return el && el.innerText.includes('Наследует'); }", timeout=15000)
    checks["reserve_delete_clears_assignment"] = True
    checks["connection_deleted_to_inherit"] = True
    checks["source_after_connection_delete"] = page.locator(
        '[data-model-task="direct.react"] [data-task-source]').inner_text().strip()
    page.click('[data-model-task="direct.react"] [data-model-task-edit]')
    page.wait_for_selector("[data-model-task-inherit-preview]", state="visible",
                           timeout=10000)
    # The primary reference is gone too: this is a full clear, not a reserve drop.
    checks["editor_inherit_after_delete"] = page.locator(
        '[data-model-task-editor] input[value="inherit"]').is_checked()
    page.click("[data-model-task-cancel]")

    # Cleanup the remaining connection: the section returns to its empty state.
    page.click(f'[data-model-connection-delete="{conn_a_id}"]')
    page.wait_for_function(
        "() => document.querySelectorAll('[data-model-connection]').length === 0",
        timeout=15000)
    checks["connections_empty_after_delete"] = page.locator(
        "[data-model-connections-empty]").count() == 1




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
                dialogs: list = []

                def _on_dialog(dialog):
                    dialogs.append(dialog.type)
                    dialog.accept()

                page.on("dialog", _on_dialog)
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
                _run_connection_checks(
                    page,
                    pathlib.Path(args.shot_dir) if args.shot_dir else None,
                    checks, dialogs)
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
                checks["mobile_connections_card"] = mp.locator(
                    "[data-model-connections]").count()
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
    if checks.get("connections_card") != 1:
        failures.append("desktop: connections section not rendered")
    if checks.get("connections_empty_initial") is not True:
        failures.append("desktop: connections empty state missing")
    if not checks.get("connection_validation_error"):
        failures.append("desktop: connection API validation not shown")
    if not checks.get("connection_created"):
        failures.append("desktop: connection was not created")
    if not checks.get("connection_name_visible"):
        failures.append("desktop: connection name not shown")
    if not checks.get("connection_model_visible"):
        failures.append("desktop: connection model not shown")
    if not checks.get("connection_endpoint_visible"):
        failures.append("desktop: connection endpoint not shown")
    if not checks.get("connection_key_last4"):
        failures.append("desktop: connection key last4 not shown")
    if checks.get("connection_secret_hidden") is not True:
        failures.append("desktop: connection secret leaked into the page")
    if checks.get("connection_usage_initially_empty") is not True:
        failures.append("desktop: fresh connection reported as used")
    if checks.get("connection_edit_prefilled") is not True:
        failures.append("desktop: edit form is not prefilled")
    if checks.get("connection_edit_updated") is not True:
        failures.append("desktop: connection edit did not update name")
    if checks.get("connection_edit_key_kept") is not True:
        failures.append("desktop: empty edit key did not keep the stored key")
    if not checks.get("connections_second_created"):
        failures.append("desktop: second connection was not created")
    if not checks.get("primary_has_connection"):
        failures.append("desktop: primary select misses connection:<id>")
    if not checks.get("reserve_has_connection"):
        failures.append("desktop: reserve select misses connection:<id>")
    if checks.get("conn_primary_source") != "Своя модель":
        failures.append("desktop: task does not reflect connection primary")
    if "conn-a-model" not in (checks.get("conn_chain") or ""):
        failures.append("desktop: effective chain misses primary connection")
    if "conn-b-model" not in (checks.get("conn_chain") or ""):
        failures.append("desktop: effective chain misses reserve connection")
    if not checks.get("conn_usage_primary"):
        failures.append("desktop: connection usage does not list the task")
    if not checks.get("conn_usage_reserve"):
        failures.append("desktop: reserve connection usage does not list the task")
    if not checks.get("connection_deleted_to_inherit"):
        failures.append("desktop: deleting a connection does not clear to inherit")
    if not checks.get("connection_delete_confirmed"):
        failures.append("desktop: connection delete has no confirmation")
    if checks.get("source_after_connection_delete") != "Наследует служебную":
        failures.append("desktop: task row not inherited after connection delete")
    if checks.get("editor_inherit_after_delete") is not True:
        failures.append("desktop: editor not consistent after connection delete")
    if checks.get("connections_empty_after_delete") is not True:
        failures.append("desktop: connections empty state not restored")
    if not checks.get("connection_id_shape"):
        failures.append("desktop: connection id is not the real c+hex shape")
    if not checks.get("connection_create_uses_get_fallback"):
        failures.append(
            "desktop: POST create did not trigger the snapshot GET fallback")
    if not checks.get("connection_update_uses_get_fallback"):
        failures.append(
            "desktop: PUT update did not trigger the snapshot GET fallback")
    if checks.get("connection_delete_applies_snapshot") is not True:
        failures.append(
            "desktop: DELETE did not apply the returned snapshot directly")
    if checks.get("keyless_connection_rendered") is not True:
        failures.append("desktop: keyless connection not rendered honestly")
    if checks.get("keyless_connection_no_secret") is not True:
        failures.append("desktop: keyless connection shows a fake key")
    if checks.get("key_last4_null_safe") is not True:
        failures.append("desktop: key_last4=null breaks the key helper")
    if checks.get("key_last4_empty_safe") is not True:
        failures.append("desktop: key_last4='' breaks the key helper")
    if checks.get("keyless_connection_deleted") is not True:
        failures.append("desktop: keyless connection was not deleted")
    if checks.get("configured_connection_assignable") is not True:
        failures.append(
            "desktop: configured connection is not assignable as primary (F-1)")
    if checks.get("keyless_not_in_primary") is not True:
        failures.append(
            "desktop: keyless connection offered as primary (F-1)")
    if checks.get("keyless_not_in_reserve") is not True:
        failures.append(
            "desktop: keyless connection offered as reserve (F-1)")
    if checks.get("reserve_delete_clears_assignment") is not True:
        failures.append(
            "desktop: deleting the reserve did not clear the assignment (F-2)")


    if checks.get("model_center_count_mobile") != 1:
        failures.append("mobile: .model-center is not rendered")
    if checks.get("mobile_body_text_len", 0) < 200:
        failures.append("mobile: empty page body")
    if checks.get("mobile_role_cards") != 2:
        failures.append("mobile: role cards missing")
    if checks.get("mobile_connections_card") != 1:
        failures.append("mobile: connections section missing")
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
