"""R04-05 live-373 regression: early versioned vis-network preload.

Real Chromium rendering of the candidate `web/` against the isolated local
fixture. Models the production failure: full `/api/status` is delayed 20 s and
the vis-network asset is delayed 15 s if it is requested only after full
status has started. The early preload must fetch the fingerprint URL before
that window so the cold Status map core is ready within the existing 8 s
budget; a failed vis asset must stay an honest no-canvas state.
"""
from __future__ import annotations

import json
import os
import re
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("playwright", reason="Playwright не установлен")
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = (ROOT / "plans" / "features" / "r04-05" / "evidence" / "scripts" /
           "fixture_server.py")


def _free_port() -> int:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    return port


def _launch_browser(pw):
    try:
        return pw.chromium.launch(args=[
            "--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"])
    except Exception:
        chromium = "/usr/bin/chromium"
        if not Path(chromium).exists():
            pytest.skip("Chromium недоступен")
        return pw.chromium.launch(executable_path=chromium, args=[
            "--no-sandbox", "--use-gl=angle", "--use-angle=swiftshader",
            "--enable-unsafe-swiftshader", "--disable-dev-shm-usage"])


def _post(api: str, path: str, body: dict) -> None:
    req = urllib.request.Request(
        api + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=10) as resp:
        resp.read()


def _state(api: str) -> dict:
    with urllib.request.urlopen(api + "/__test/state", timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


@pytest.fixture(scope="module")
def fixture_server():
    if not FIXTURE.exists():
        pytest.skip("R04-05 fixture_server.py отсутствует")
    port = _free_port()
    env = dict(os.environ)
    env.pop("R0405_COG_PAYLOAD_DIR", None)
    proc = subprocess.Popen(
        [sys.executable, str(FIXTURE), "--port", str(port),
         "--root", str(ROOT)],
        stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT, env=env)
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 15
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base + "/web/", timeout=1) as resp:
                if resp.status == 200:
                    break
        except Exception:
            time.sleep(0.1)
    else:
        proc.terminate()
        pytest.fail("fixture server did not start")
    try:
        yield base
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except Exception:
            proc.kill()


def _chromium_available():
    try:
        with sync_playwright() as pw:
            browser = _launch_browser(pw)
            browser.close()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"Chromium недоступен: {type(exc).__name__}")
    return True


def test_cold_map_ready_under_delayed_full_status(fixture_server):
    _chromium_available()
    base = fixture_server
    _post(base, "/__test/reset", {})
    _post(base, "/__test/fault", {
        "status_delay_ms": 20000,
        "vis_delay_after_status_ms": 15000,
    })
    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.goto(base + "/web/", wait_until="domcontentloaded")
        page.wait_for_function("""() => {
          const sc = document.querySelector('[data-cog-map]');
          return !!(sc && sc.getAttribute('data-cog-state') === 'ready'
            && sc.querySelector('.cognition-graph canvas'));
        }""", timeout=8000)
        ready_ms = page.evaluate("() => +performance.now().toFixed(1)")
        info = page.evaluate("""() => {
          const pre = document.querySelector(
            'link[rel="preload"][as="script"][href*="/static/vendor/vis-network/vis-network.min.js"]');
          const scripts = [...document.querySelectorAll(
            'script[src*="/static/vendor/vis-network/vis-network.min.js"]')]
            .map(x => x.getAttribute('src'));
          const res = performance.getEntriesByType('resource')
            .filter(e => /vis-network\\.min\\.js/.test(e.name))
            .map(e => ({start: Math.round(e.startTime),
                        end: Math.round(e.responseEnd || 0),
                        status: e.responseStatus || null}));
          const vm = window.__adminbotVm || {};
          return {
            preload: pre ? pre.getAttribute('href') : null,
            scripts: scripts,
            resources: res,
            mapDetail: vm._cogGraphLoadedDetail || null,
            vis: !!(window.vis && window.vis.Network),
          };
        }""")
        ctx.close()
        browser.close()
    assert ready_ms <= 8000, f"cold map ready {ready_ms} ms > 8000 ms"
    assert info["vis"] is True
    assert info["preload"] and re.search(
        r"/static/vendor/vis-network/vis-network\.min\.js\?v=[^&]+&h=[0-9a-f]{12}",
        info["preload"]), info
    assert info["scripts"] == [info["preload"]], info
    assert info["resources"] and info["resources"][0]["end"] <= 8000, info
    assert info["mapDetail"] == "core"
    state = _state(base)
    map_reqs = [x for x in state["api_log"]
                if x.get("path") == "/api/memory/cognitive-map"]
    assert len(map_reqs) == 1
    assert "detail=core" in map_reqs[0].get("query", "")
    vis_log = state.get("vis_log") or []
    assert vis_log and vis_log[0]["status_already_started"] is False, vis_log


def test_vis_failure_is_honest_no_canvas(fixture_server):
    _chromium_available()
    base = fixture_server
    _post(base, "/__test/reset", {})
    _post(base, "/__test/fault", {"vis_http": 500})
    with sync_playwright() as pw:
        browser = _launch_browser(pw)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.goto(base + "/web/", wait_until="domcontentloaded")
        page.wait_for_function("""() => {
          const sc = document.querySelector('[data-cog-map]');
          const vm = window.__adminbotVm || {};
          return !!(vm.cognitionMapVisMissing === true && sc
            && sc.getAttribute('data-cog-state') === 'renderer_failed');
        }""", timeout=10000)
        state = page.evaluate("""() => {
          const sc = document.querySelector('[data-cog-map]');
          return {
            canvases: sc.querySelectorAll('.cognition-graph canvas').length,
            text: (sc.innerText || '').trim(),
            state: sc.getAttribute('data-cog-state'),
          };
        }""")
        ctx.close()
        browser.close()
    assert state["canvases"] == 0
    assert state["state"] == "renderer_failed"
    assert state["text"], "honest visible message expected when vis fails"
