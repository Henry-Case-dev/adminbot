#!/usr/bin/env python3
"""Isolated local stand for the Adminbot web admin UI visual verification.

Serves the real candidate `web/index.html`, `web/app.js`, `web/static/*` from
the evidence worktree and returns deterministic synthetic JSON only for the
external API boundary (no DB, no Telegram, no production network). Scenario
selection is fixed per port so Playwright and independent Browser Use exercise
identical fixtures.

Usage:
  python stand_server.py --all --meta <path>
  python stand_server.py --scenario gate_disabled --port 47981
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

import stand_fixtures as F  # noqa: E402


def _json_bytes(payload) -> bytes:
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class Handler(SimpleHTTPRequestHandler):
    scenario_name = "gate_disabled"
    fixture: dict = {}
    request_log_path: Path | None = None
    log_lock = threading.Lock()

    def translate_path(self, path):  # noqa: N802
        p = path.split("?")[0]
        if p.startswith("/static/"):
            rel = "web/static/" + p[len("/static/"):]
        elif p.startswith("/web/"):
            rel = p[1:]
        elif p in ("/", "", "/index.html"):
            rel = "web/index.html"
        else:
            rel = p.lstrip("/")
        return str((REPO / rel).resolve())

    def log_message(self, *args):  # quiet
        pass

    def _record(self, method: str, path: str, status: int):
        if not self.request_log_path:
            return
        try:
            rec = {"t": round(time.time(), 3), "scenario": self.scenario_name,
                   "method": method, "path": path, "status": status}
            with self.log_lock:
                with self.request_log_path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        except Exception:
            pass

    def _send_json(self, payload, status: int = 200, method: str = "GET"):
        body = _json_bytes(payload)
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if method != "HEAD":
            self.wfile.write(body)
        self._record(method, urlparse(self.path).path, status)

    def _api_payload(self, path: str):
        fx = self.fixture
        if path == "/api/me":
            return F.ME_JSON
        if path == "/api/access/me":
            return {"is_local_admin": False, "permissions": {}}
        if path == "/api/access/param_permissions":
            return {"items": {}, "roles": []}
        if path == "/api/access/chats":
            return fx["chats"]
        if path == "/api/admins":
            return {"admins": []}
        if path == "/api/roles":
            return {"roles": [{"role_name": "user", "permissions": {}}]}
        if path == "/api/config":
            return F.CONFIG_STUB
        if path == "/api/status":
            return F.STATUS_STUB
        if path == "/api/status/logs":
            return {"logs": [], "levels": [], "counts": {}, "events": []}
        if path == "/api/status/key-history":
            return {"providers": []}
        if path == "/api/status/self-diagnosis":
            return {"available": False, "reason": "not_configured_in_stand"}
        if path == "/api/info":
            return {"html": "", "updated_at": None, "canon_drift": False}
        if path == "/api/info/guide":
            return {"markdown": "", "updated_at": None}
        if path == "/api/oversight/summary":
            return {"chats": [], "totals": {}}
        if path == "/api/oversight/dossier_feed":
            return {"items": []}
        if path == "/api/oversight/experience/funnel":
            return {}
        if path == "/api/workers/budget":
            return {}
        if path == "/api/analytics/context-budgets":
            return {"summary_coverage": None, "slots": [], "warnings": []}
        if path == "/api/memory/cognition/status":
            return fx["cognition"]
        if path == "/api/memory/stats":
            return F.MEMORY_STATS
        if path == "/api/memory/timeline":
            return fx["timeline"]
        if path == "/api/memory/dream/beliefs":
            return []
        if path == "/api/memory/dream/log":
            return fx["log"]
        if path == "/api/memory/deep-sleep":
            return fx["deep"]
        if path == "/api/memory/health":
            return F.MEMORY_HEALTH
        if path == "/api/memory/expired-overview":
            return F.MEMORY_EXPIRED_OVERVIEW
        if path == "/api/memory/intel-funnels":
            return {}
        if path == "/api/memory/initiative-vitality":
            return {}
        if path == "/api/memory/lessons":
            return {"enabled": False, "state": "off", "count": 0,
                    "lessons": []}
        if path == "/api/persona":
            return fx["persona"]
        if path == "/api/persona/health":
            return {"extractor_status": "ok", "traits_total": 0,
                    "last_review_at": None}
        if path == "/api/experience/pipeline":
            return {}
        if path == "/api/direct/turn-diagnostics":
            return {}
        if path == "/api/analytics/viz/activity":
            return {"hours": [], "days": []}
        if path == "/api/stories":
            return {"items": []}
        # Unknown external boundary endpoints: deterministic empty success.
        return {}

    def do_GET(self):  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path.startswith("/api/"):
            self._send_json(self._api_payload(path))
            return
        if path == "/web/shop":
            target = REPO / "web" / "shop.html"
            if target.exists():
                body = target.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                self._record("GET", path, 200)
                return
        super().do_GET()

    def do_HEAD(self):  # noqa: N802
        if urlparse(self.path).path.startswith("/api/"):
            self._send_json(self._api_payload(urlparse(self.path).path),
                            method="HEAD")
            return
        super().do_HEAD()

    def do_POST(self):  # noqa: N802
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        if length:
            self.rfile.read(length)
        if path.startswith("/api/"):
            self._send_json({"status": "ok", "stub": True})
            return
        self.send_error(404)


def start_server(scenario: str, port: int, fixture: dict,
                 log_path: Path | None = None) -> ThreadingHTTPServer:
    classes = {}
    attrs = {
        "scenario_name": scenario,
        "fixture": fixture,
        "request_log_path": log_path,
        "log_lock": threading.Lock(),
    }
    handler_cls = type("Handler_" + scenario, (Handler,), attrs)
    httpd = ThreadingHTTPServer(("127.0.0.1", port), handler_cls)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario")
    ap.add_argument("--port", type=int)
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--meta", default="")
    ap.add_argument("--log", default="")
    args = ap.parse_args()
    now = int(time.time())
    scenarios = F.build_scenarios(now)
    meta_path = Path(args.meta) if args.meta else None
    log_path = Path(args.log) if args.log else None
    servers = []
    if args.all:
        if log_path:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("", encoding="utf-8")
        for name, fx in scenarios.items():
            srv = start_server(name, int(fx["port"]), fx, log_path)
            servers.append((name, srv))
        meta = {
            "started_at": now,
            "candidate": "9c8c3b0cef549394ef7dd810a56a2fd282f51055",
            "worktree_head": None,
            "scenarios": {
                name: {
                    "port": int(fx["port"]),
                    "url": f"http://127.0.0.1:{int(fx['port'])}/web/index.html",
                }
                for name, fx in scenarios.items()
            },
            "chat_id": F.CHAT_ID,
            "long_chat_title": F.LONG_CHAT_TITLE,
        }
        if meta_path:
            meta_path.parent.mkdir(parents=True, exist_ok=True)
            meta_path.write_text(
                json.dumps(meta, ensure_ascii=False, indent=2),
                encoding="utf-8")
            print("META", meta_path, flush=True)
        for name, srv in servers:
            print(f"READY {name} {srv.server_address}", flush=True)
        try:
            while True:
                time.sleep(3600)
        except KeyboardInterrupt:
            pass
        finally:
            for _, srv in servers:
                srv.shutdown()
        return 0
    if not args.scenario or not args.port:
        ap.error("--scenario and --port are required without --all")
    fx = scenarios[args.scenario]
    srv = start_server(args.scenario, args.port, fx, log_path)
    print(f"READY {args.scenario} {srv.server_address}", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        srv.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
