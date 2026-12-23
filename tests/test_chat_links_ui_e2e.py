"""Rendered access-hub UI check for explicit adjacent-chat links.

Uses the real `web/index.html` + `web/app.js` on a local HTTP server with
Playwright route stubs for `/api/*` (same stand as existing access/module UI
tests).  Covers desktop and mobile rendering, scope/consequences copy,
create form submission and revocation; no production calls.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

sync_api = pytest.importorskip("playwright.sync_api",
                               reason="playwright не установлен")

ACTIVE_LINK = {
    "link_id": "cl1_test",
    "source_chat_id": -100111,
    "target_chat_id": -100222,
    "direction": "Чат -100111 → Чат -100222",
    "permissions": {"read": True, "transfer": True},
    "topics": [5],
    "initiators": [501],
    "data_classes": ["text"],
    "actions": ["read", "transfer"],
    "active": True,
    "created_at": 1700000000,
    "expires_at": None,
    "revoked_at": None,
    "revoked_by": None,
    "revoke_reason": "",
    "dependent_tasks": [{
        "continuation_id": "c1", "state": "waiting",
        "pending_tool": "send_message", "link_action": "transfer",
    }],
    "consequences": (
        "Отключение остановит будущие, ожидающие и повторные действия по "
        "этой связи; независимые задачи и обратное направление не "
        "затрагиваются."),
}


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


@pytest.fixture(scope="module")
def stand():
    import tools.ui_mod_acl_m4_catalog_e2e as e2e
    port = _free_port()
    e2e.PORT = port
    httpd = e2e._start_server()
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield {"port": port, "e2e": e2e}
    finally:
        httpd.shutdown()


@pytest.fixture(scope="module")
def browser(stand):
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as exc:      # noqa: BLE001
            exe = "/usr/bin/chromium"
            if os.path.isfile(exe):
                tries = ({"executable_path": exe, "args": ["--no-sandbox"]},
                         {"executable_path": exe})
                b = None
                for opts in tries:
                    try:
                        b = p.chromium.launch(**opts)
                        break
                    except Exception:
                        b = None
                if b is None:
                    pytest.skip("chromium недоступен: %s" % str(exc)[:120])
            else:
                pytest.skip("chromium недоступен: %s" % str(exc)[:120])
        yield b
        b.close()


class _Harness:
    def __init__(self, e2e, *, links_visible=True):
        self.e2e = e2e
        self.links = [dict(ACTIVE_LINK,
                           permissions=dict(ACTIVE_LINK["permissions"]),
                           topics=list(ACTIVE_LINK["topics"]),
                           initiators=list(ACTIVE_LINK["initiators"]),
                           data_classes=list(ACTIVE_LINK["data_classes"]),
                           actions=list(ACTIVE_LINK["actions"]),
                           dependent_tasks=list(
                               ACTIVE_LINK["dependent_tasks"]))]
        self.visible = links_visible
        self.posts = []
        self.errors = []

    def handler(self, route, request):
        path = request.url.split("?")[0]
        if path.endswith("/api/access/chat_links"):
            if request.method == "POST":
                body = json.loads(request.post_data or "{}")
                self.posts.append(("create", body))
                link = dict(ACTIVE_LINK,
                            link_id="cl1_created",
                            source_chat_id=int(body["source_chat_id"]),
                            target_chat_id=int(body["target_chat_id"]),
                            direction=(f"Чат {body['source_chat_id']} → "
                                       f"Чат {body['target_chat_id']}"),
                            permissions=dict(body.get("permissions") or {}),
                            topics=list(body.get("topics") or []),
                            initiators=list(body.get("initiators") or []),
                            data_classes=list(body.get("data_classes") or []),
                            active=True, dependent_tasks=[])
                if self.visible:
                    self.links.append(link)
                return route.fulfill(
                    status=200, content_type="application/json",
                    body=json.dumps(link, ensure_ascii=False))
            if self.visible:
                return route.fulfill(
                    status=200, content_type="application/json",
                    body=json.dumps({"links": self.links,
                                     "is_global_admin": True},
                                    ensure_ascii=False))
            return route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"links": [], "is_global_admin": False}))
        if "/api/access/chat_links/" in path and path.endswith("/revoke"):
            link_id = path.split("/api/access/chat_links/", 1)[1].rsplit(
                "/revoke", 1)[0]
            self.posts.append(("revoke", link_id))
            for link in self.links:
                if link["link_id"] == link_id:
                    link["active"] = False
                    link["revoke_reason"] = "revoked_by_admin"
                    link["revoked_at"] = 1700000010
                    return route.fulfill(
                        status=200, content_type="application/json",
                        body=json.dumps(link, ensure_ascii=False))
            return route.fulfill(status=404, content_type="application/json",
                                 body=json.dumps({"detail": "not found"}))
        if request.method != "GET":
            return route.fulfill(status=200, content_type="application/json",
                                 body=json.dumps({"ok": True}))
        return route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps(self.e2e._stub_for(request.url),
                            ensure_ascii=False))


def _open(browser, stand, harness, width, height):
    e2e = stand["e2e"]
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2 if width <= 430 else 1,
        is_mobile=width <= 430, has_touch=width <= 430)
    ctx.add_init_script(e2e.TMA_STUB)
    ctx.route("**/api/**", harness.handler)
    page = ctx.new_page()
    page.on("pageerror", lambda exc: harness.errors.append(str(exc)[:200]))
    page.on("dialog", lambda d: d.accept())
    page.goto("http://127.0.0.1:%d/web/index.html#/access" % stand["port"],
              wait_until="load")
    page.wait_for_selector("[data-chat-links-panel]", timeout=20000)
    page.wait_for_timeout(400)
    return ctx, page


@pytest.mark.parametrize("width,height", [(1280, 900), (390, 844),
                                          (320, 568)])
def test_chat_links_panel_renders_status_and_responsive(
        browser, stand, width, height):
    harness = _Harness(stand["e2e"])
    ctx, page = _open(browser, stand, harness, width, height)
    try:
        panel = page.locator("[data-chat-links-panel]")
        assert panel.is_visible()
        shots = os.environ.get("CHAT_LINKS_UI_SHOTS", "")
        if shots:
            os.makedirs(shots, exist_ok=True)
            panel.scroll_into_view_if_needed()
            page.wait_for_timeout(100)
            panel.screenshot(path=os.path.join(
                shots, "chat_links_ui_%s.png" % width))
        text = panel.inner_text()
        assert "Связи чатов" in text
        assert "Чат -100111 → Чат -100222" in text
        assert "Чтение" in text and "Передача" in text
        assert "read" not in text.lower() or "передача" in text.lower()
        assert "Отключение остановит будущие" in text
        assert "c1" in text and "ожидает" in text
        assert page.locator("[data-chat-link-row]").count() == 1
        # no accidental horizontal scroll from the panel/form on narrow screens
        probe = page.evaluate("""() => ({
            sw: document.documentElement.scrollWidth,
            iw: window.innerWidth,
            panelRight: document.querySelector('[data-chat-links-panel]')
              .getBoundingClientRect().right,
        })""")
        assert probe["sw"] <= probe["iw"] + 1, probe
        assert probe["panelRight"] <= probe["iw"] + 1, probe
        # Visible form is usable and submits the exact admin scope fields.
        page.locator("[data-chat-link-new]").click()
        page.locator("[data-chat-link-source]").fill("-100333")
        page.locator("[data-chat-link-target]").fill("-100444")
        page.locator("[data-chat-link-topics]").fill("7")
        page.locator("[data-chat-link-initiators]").fill("501")
        page.locator('[data-chat-link-data-class="metadata"]').check()
        page.locator("[data-chat-link-create]").click()
        page.wait_for_timeout(300)
        assert harness.posts and harness.posts[0][0] == "create"
        body = harness.posts[0][1]
        assert body["source_chat_id"] == -100333
        assert body["target_chat_id"] == -100444
        assert body["permissions"].get("read") is True
        assert body["permissions"].get("transfer") is True
        assert body["topics"] == [7]
        assert body["initiators"] == [501]
        assert body["data_classes"] == ["text", "metadata"]
        assert page.locator("[data-chat-links-notice]").count() == 1
        # Revoke action posts once and UI shows the disabled state.
        page.locator("[data-chat-link-revoke]").first.click()
        page.wait_for_timeout(300)
        assert ("revoke", "cl1_test") in harness.posts
        page.wait_for_selector(
            '[data-chat-link-id="cl1_test"][data-chat-link-active="0"]',
            timeout=5000)
        assert not harness.errors, harness.errors
    finally:
        ctx.close()


def test_chat_links_panel_empty_and_errors_are_truthful(browser, stand):
    harness = _Harness(stand["e2e"], links_visible=False)
    ctx, page = _open(browser, stand, harness, 390, 844)
    try:
        assert page.locator("[data-chat-links-empty]").is_visible()
        assert "Действующих связей нет" in page.locator(
            "[data-chat-links-empty]").inner_text()
        assert page.locator("[data-chat-link-row]").count() == 0
        assert not harness.errors, harness.errors
    finally:
        ctx.close()
