"""P0-2 admin boot UI simulation (25.12.2026).

Local static server + real `web/index.html` / `web/app.js`, with Playwright
route stubs for `/api/*`. External Telegram/API behavior is simulated; the
rendered frontend and boot logic are real. Covers desktop + mobile:
  * hanging secondary requests (chat links, extended chat display,
    status summary) do not block the usable shell or scope selector;
  * a hanging mandatory `/api/access/chats` request turns into a concrete
    stage error instead of an endless splash, and the retry button
    re-initializes and opens the shell once the server responds.
"""
from __future__ import annotations

import glob
import json
import os
import socket
import sys
import tempfile
import threading
import time

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

sync_api = pytest.importorskip("playwright.sync_api",
                               reason="playwright не установлен")

VIEWPORTS = [(1280, 900), (390, 844)]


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
        httpd.server_close()


def _launch_browser(p):
    # Long temp paths can make Chromium abort on startup in this container;
    # keep the browser temp dir short when /tmp is writable.
    env = dict(os.environ)
    if os.path.isdir("/tmp") and os.access("/tmp", os.W_OK):
        env["TMPDIR"] = "/tmp"
    try:
        return p.chromium.launch(env=env)
    except Exception as exc:      # noqa: BLE001
        exes = []
        for base in (os.path.join(os.environ.get("XDG_CACHE_HOME", ""),
                                  "ms-playwright"),
                     os.path.expanduser("~/.cache/ms-playwright")):
            if not base:
                continue
            for pat in ("chromium-*/chrome-linux64/chrome",
                        "chromium-*/chrome-linux/chrome"):
                exes.extend(sorted(glob.glob(os.path.join(base, pat)),
                                   reverse=True))
        if os.path.isfile("/usr/bin/chromium"):
            exes.append("/usr/bin/chromium")
        for exe in exes:
            for args in (["--no-sandbox", "--disable-gpu"],
                         ["--no-sandbox"]):
                try:
                    return p.chromium.launch(executable_path=exe,
                                             args=args, env=env)
                except Exception:
                    continue
        pytest.skip("chromium недоступен: %s" % str(exc)[:120])


@pytest.fixture(scope="module")
def browser(stand):
    with sync_api.sync_playwright() as p:
        b = _launch_browser(p)
        yield b
        b.close()


def _open(browser, stand, handler, width, height, hash_route):
    e2e = stand["e2e"]
    mobile = width <= 430
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=2 if mobile else 1,
        is_mobile=mobile, has_touch=mobile)
    ctx.add_init_script(e2e.TMA_STUB)
    ctx.route("**/api/**", handler)
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)[:240]))
    page.on("dialog", lambda d: d.accept())
    page.goto("http://127.0.0.1:%d/web/index.html%s"
              % (stand["port"], hash_route), wait_until="load")
    return ctx, page, errors


def _base_handler(e2e, hang_paths, hits=None):
    """Fulfil GETs from the shared stand; selected paths hang (no response)."""

    def handler(route, request):
        path = request.url.split("?")[0]
        if hits is not None:
            hits.append(request.url)
        for marker in hang_paths:
            if marker.startswith("?"):
                if marker[1:] in request.url:
                    return  # intentionally never fulfil/abort: hung server
            elif path.endswith(marker):
                return
        if request.method != "GET":
            return route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"ok": True}))
        return route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps(e2e._stub_for(request.url), ensure_ascii=False))
    return handler


@pytest.mark.parametrize("width,height", VIEWPORTS)
def test_hanging_secondary_requests_do_not_block_shell(
        browser, stand, width, height):
    e2e = stand["e2e"]
    hits = []
    handler = _base_handler(
        e2e,
        ["/api/access/chat_links", "?display=1", "/api/status/summary"],
        hits=hits)
    ctx, page, errors = _open(browser, stand, handler, width, height,
                              "#/access")
    try:
        page.wait_for_function(
            "document.body.classList.contains('app-ready')", timeout=8000)
        page.wait_for_selector("[data-chat-links-panel]", timeout=8000)
        page.wait_for_timeout(300)  # let pending secondary requests start

        assert not errors, errors
        assert page.evaluate("window.__adminbotBootStage.key") == "shell"
        assert page.locator(".scope-name").first.inner_text() == "Audit Chat"
        # Secondary links request is still pending, but its panel shows the
        # truthful loading state while the rest of the UI works.
        assert page.locator("[data-chat-links-loading]").is_visible()
        assert any(u.split("/api/")[-1].startswith("access/chat_links")
                   for u in hits), hits

        # Real user interaction: open scope selector (triggers access refresh
        # + secondary display=1 enrichment, which is hanging).
        page.locator(".scope-trigger").click()
        page.wait_for_selector("#scope-panel", timeout=3000)
        options = page.locator(".scope-option").all_inner_texts()
        assert any("Audit Chat" in t for t in options), options
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        assert page.locator("[data-chat-links-panel]").is_visible()
        assert any("display=1" in u for u in hits), hits
        assert not errors, errors

        probe = page.evaluate("""() => ({
            sw: document.documentElement.scrollWidth,
            iw: window.innerWidth,
        })""")
        assert probe["sw"] <= probe["iw"] + 1, probe

        if width <= 430:
            # The secondary links panel must eventually report its own
            # bounded failure while the shell stays usable.
            error = page.locator("[data-chat-links-error]")
            error.wait_for(state="visible", timeout=10000)
            assert "сервер не ответил вовремя" in error.inner_text()
            assert "Обновить" in error.inner_text()
            assert page.evaluate(
                "document.body.classList.contains('app-ready')") is True
            assert not errors, errors
    finally:
        ctx.close()


@pytest.mark.parametrize("width,height", VIEWPORTS)
def test_hanging_me_shows_auth_stage_and_retry_recovers(
        browser, stand, width, height):
    e2e = stand["e2e"]
    mode = {"hang": True}

    def handler(route, request):
        path = request.url.split("?")[0]
        if path.endswith("/api/me") and mode["hang"]:
            return  # hung mandatory auth check
        if request.method != "GET":
            return route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"ok": True}))
        return route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps(e2e._stub_for(request.url), ensure_ascii=False))

    started = time.monotonic()
    ctx, page, errors = _open(browser, stand, handler, width, height, "#/")
    try:
        retry_btn = page.get_by_role("button", name="Попробовать снова").first
        retry_btn.wait_for(state="visible", timeout=10000)
        elapsed = time.monotonic() - started
        assert 5.0 <= elapsed < 11.8, elapsed
        text = page.inner_text("body")
        assert "Не удалось проверить вход" in text, text[:400]
        assert "этап: данные пользователя" in text, text[:400]
        assert "сервер не ответил вовремя" in text, text[:400]
        assert page.evaluate("window.__adminbotVm.authLocked") is True
        assert page.evaluate(
            "document.body.classList.contains('app-ready')") is True
        assert not errors, errors

        mode["hang"] = False
        retry_btn.click()
        page.wait_for_function(
            "document.body.classList.contains('app-ready')"
            " && !window.__adminbotVm.authLocked"
            " && window.__adminbotVm.me"
            " && window.__adminbotVm.accessChats.length > 0",
            timeout=8000)
        page.wait_for_selector(".scope-trigger", timeout=5000)
        assert "Попробовать снова" not in page.inner_text("body")
        assert not errors, errors
    finally:
        ctx.close()


@pytest.mark.parametrize("width,height", VIEWPORTS)
def test_hanging_core_access_shows_stage_and_retry_recovers(
        browser, stand, width, height):
    e2e = stand["e2e"]
    mode = {"hang": True}

    def handler(route, request):
        path = request.url.split("?")[0]
        if path.endswith("/api/access/chats") and mode["hang"]:
            return  # hung mandatory request
        if request.method != "GET":
            return route.fulfill(
                status=200, content_type="application/json",
                body=json.dumps({"ok": True}))
        return route.fulfill(
            status=200, content_type="application/json",
            body=json.dumps(e2e._stub_for(request.url), ensure_ascii=False))

    started = time.monotonic()
    ctx, page, errors = _open(browser, stand, handler, width, height, "#/")
    try:
        retry_btn = page.get_by_role("button", name="Попробовать снова").first
        retry_btn.wait_for(state="visible", timeout=10000)
        elapsed = time.monotonic() - started
        # Bounded request timeout (~7s), before the old 12s watchdog.
        assert 5.0 <= elapsed < 11.8, elapsed
        text = page.inner_text("body")
        assert "сервер не ответил вовремя" in text, text[:400]
        assert "этап: список чатов" in text, text[:400]
        assert page.evaluate("window.__adminbotVm.authLocked") is True
        assert page.evaluate(
            "document.body.classList.contains('app-ready')") is True
        assert not errors, errors

        # Server becomes reachable again; the retry button re-runs init in
        # place without reload and the shell opens with verified context.
        mode["hang"] = False
        retry_btn.click()
        page.wait_for_function(
            "document.body.classList.contains('app-ready')"
            " && !window.__adminbotVm.authLocked"
            " && window.__adminbotVm.me"
            " && window.__adminbotVm.accessChats.length > 0",
            timeout=8000)
        page.wait_for_selector(".scope-trigger", timeout=5000)
        assert "Попробовать снова" not in page.inner_text("body")
        assert page.evaluate("window.__adminbotBootStage.key") == "shell"
        assert not errors, errors
    finally:
        ctx.close()
