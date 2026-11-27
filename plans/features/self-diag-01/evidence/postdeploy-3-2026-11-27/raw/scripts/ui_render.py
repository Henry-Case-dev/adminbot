"""Playwright render of the deployed 2.58.257 UI with the REAL live payloads.

Static files come from the byte-identical deployed tree (web/index.html,
web/app.js, web/static/**); API responses are the captured production payloads.
The only stub is the Telegram WebApp shim (the Mini App client), because the
agent machine has no Telegram client; auth itself is proven separately by the
live HTTP matrix.

Renders:
  * «Статус»  (#/)        — self-diagnosis block (D6-12/19/20)
  * «Доступы» (#/access)  — self-diagnosis matrix subsection (D2-32/AMX-01)
at 1440x900 and 390x844, collects console/page errors and all POST attempts.
"""
import json
import pathlib
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from playwright.sync_api import sync_playwright

BASE = pathlib.Path(__file__).parent
TREE = BASE / "tree"
PAYLOADS = BASE / "payloads"
WEB = TREE / "web"

ROUTES = {
    "/api/me": PAYLOADS / "me_admin.json",
    "/api/config": PAYLOADS / "config_admin.json",
    "/api/status": PAYLOADS / "status_admin.json",
    "/api/status/self-diagnosis": PAYLOADS / "selfdiag_admin.json",
    "/api/access/diagnostic_policy": PAYLOADS / "policy_admin.json",
    "/api/access/diagnostic_policy/explain": PAYLOADS / "policy_explain_admin.json",
}

class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in ROUTES:
            body = ROUTES[path].read_bytes()
            self._send(200, body, "application/json; charset=utf-8")
            return
        if path.startswith("/api/"):
            self._send(200, b"{}", "application/json; charset=utf-8")
            return
        rel = "index.html" if path in ("/", "") else path.lstrip("/")
        if rel.startswith("web/"):
            rel = rel[len("web/"):]
        target = (WEB / rel).resolve()
        if not str(target).startswith(str(WEB.resolve())) or not target.exists():
            self._send(404, b"not found", "text/plain")
            return
        ctype = {
            ".html": "text/html; charset=utf-8",
            ".js": "application/javascript; charset=utf-8",
            ".css": "text/css; charset=utf-8",
            ".png": "image/png", ".svg": "image/svg+xml",
            ".woff2": "font/woff2", ".json": "application/json",
        }.get(target.suffix, "application/octet-stream")
        body = target.read_bytes()
        if target.suffix == ".html":
            # the app substitutes the version at serve time; the file on disk
            # keeps the placeholder (18 pins in the production index)
            body = body.replace(b"__APP_VERSION__", b"2.58.257")
            # the Mini App client is not available on the agent machine: set a
            # syntactically valid initData right after the official SDK loads
            # (the SDK overwrites any init script). Auth itself is proven by
            # the live HTTP matrix, not by this render.
            marker = b'<script src="/static/vendor/telegram-web-app.js"></script>'
            if marker in body:
                body = body.replace(marker, marker + INJECT_AFTER_SDK)
        self._send(200, body, ctype)

    def do_POST(self):
        Handler.posts.append(self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        self._send(200, b"{}", "application/json; charset=utf-8")

    def do_PUT(self):
        Handler.posts.append("PUT " + self.path)
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        self._send(200, b"{}", "application/json; charset=utf-8")

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


Handler.posts = []

INJECT_AFTER_SDK = b"""<script>
(function(){
  try {
    var user = {id: 5885953495, first_name: 'probe', username: 'probe',
                language_code: 'ru'};
    var data = 'auth_date=' + Math.floor(Date.now()/1000)
      + '&query_id=AAHstub&user=' + encodeURIComponent(JSON.stringify(user))
      + '&hash=' + Array(65).join('a');
    Telegram.WebApp.initData = data;
    Telegram.WebApp.initDataUnsafe = {
      user: user, auth_date: Math.floor(Date.now()/1000)};
    // the SDK exposes initData through a non-configurable getter, so the
    // app's own sessionStorage fallback (getInitData) is the reliable path
    sessionStorage.setItem('adminbot.initData', data);
  } catch (e) { window.__stubError = String(e); }
})();
</script>"""


def collect(page, selector):
    try:
        return page.inner_text(selector)
    except Exception:
        return None


def run():
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = "http://127.0.0.1:%d" % port
    report = {"port": port, "runs": []}
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        for label, width, height in (("1440", 1440, 900), ("390", 390, 844)):
            ctx = browser.new_context(viewport={"width": width,
                                                "height": height})
            page = ctx.new_page()
            console_errors, page_errors, failed = [], [], []
            page.on("console", lambda m: console_errors.append(m.text)
                    if m.type == "error" else None)
            page.on("pageerror", lambda e: page_errors.append(str(e)))
            page.on("requestfailed", lambda r: failed.append(r.url[:120]))
            Handler.posts.clear()

            # ---- Статус / self-diagnosis -------------------------------
            page.goto(base + "/#/", wait_until="networkidle", timeout=90000)
            page.wait_for_selector("[data-self-diagnosis]",
                                   state="visible", timeout=60000)
            page.click("[data-self-diagnosis-refresh]")
            page.wait_for_function(
                "() => { const el = document.querySelector("
                "'[data-self-diagnosis-runtime]');"
                " return el && /uptime:\\s*\\d/.test(el.innerText); }",
                timeout=60000)
            page.wait_for_timeout(1500)
            status_text = collect(page, "[data-self-diagnosis]")
            runtime_text = collect(page, "[data-self-diagnosis-runtime]")
            analytics_text = collect(page,
                                     "[data-self-diagnosis-analytics]")
            sources_text = collect(page, "[data-self-diagnosis-sources]")
            page.screenshot(path=str(BASE / ("ui-status-%s.png" % label)),
                            full_page=False)

            # ---- Доступы / self-diagnosis matrix -----------------------
            page.goto(base + "/#/access", wait_until="networkidle",
                      timeout=90000)
            page.wait_for_selector("[data-self-diag-access]",
                                   state="visible", timeout=60000)
            page.click("[data-self-diag-access-toggle]")
            page.wait_for_timeout(1200)
            access_text = collect(page, "[data-self-diag-access]")
            toggles = page.eval_on_selector_all(
                "[data-self-diag-cap]", "els => els.length")
            caps = page.eval_on_selector_all(
                "[data-self-diag-cap]",
                "els => els.map(e => e.getAttribute('data-self-diag-cap'))")
            action_labels = page.eval_on_selector_all(
                "[data-self-diag-action]",
                "els => els.map(e => e.innerText.trim())")
            overflow = page.evaluate(
                "() => document.documentElement.scrollWidth - "
                "document.documentElement.clientWidth")
            body_html = page.content()
            page.screenshot(path=str(BASE / ("ui-access-%s.png" % label)),
                            full_page=False)

            report["runs"].append({
                "viewport": "%dx%d" % (width, height),
                "runtime_text": runtime_text,
                "analytics_text": analytics_text,
                "sources_text": (sources_text or "")[:400],
                "status_len": len(status_text or ""),
                "access_len": len(access_text or ""),
                "access_caps": caps,
                "access_toggles": toggles,
                "access_action_labels": (sorted(set(action_labels))
                                         if action_labels else []),
                "access_action_count": len(action_labels or []),
                "horizontal_overflow": overflow,
                "access_text_head": (access_text or "")[:1200],
                "console_errors": console_errors[:10],
                "page_errors": page_errors[:10],
                "failed_requests": failed[:10],
                "posts": list(Handler.posts),
                "secret_markers": {
                    marker: body_html.count(marker) for marker in
                    ("postgresql://", "Bearer ", "sk-", "BEGIN PRIVATE",
                     "api.telegram.org/bot", "checkup-p0-24-10")
                },
            })
            ctx.close()
        browser.close()
    server.shutdown()
    (BASE / "ui-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    for r in report["runs"]:
        print("== viewport", r["viewport"])
        print("runtime:", (r["runtime_text"] or "").replace("\n", " | ")[:300])
        print("analytics:", (r["analytics_text"] or "").replace("\n", " | ")[:900])
        print("toggles:", r["access_toggles"], "caps:", r["access_caps"])
        print("console_errors:", r["console_errors"],
              "page_errors:", r["page_errors"],
              "failed:", r["failed_requests"], "posts:", r["posts"][:5])
        print("secret_markers:", r["secret_markers"])


if __name__ == "__main__":
    run()
