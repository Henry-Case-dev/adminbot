"""Tiny read-only HTTP server for the local simulation viewer.

Only GET is served, only from loopback, and every page is rendered from the
durable run log.  Nothing is written: closing the viewer cannot stop a run, and
starting it cannot re-run a scenario.

Run with ``python -m tools.virtual_sim_viewer serve``.
"""
from __future__ import annotations

import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from .model import (
    available_run_ids,
    evidence_root,
    load_run_summary,
    load_view,
)
from .render import (
    render_events_payload,
    render_index,
    render_run,
)

_RUN_ID = re.compile(r"^[A-Za-z0-9._-]+$")
_DEFAULT_HOST = "127.0.0.1"
_DEFAULT_PORT = 8760


def is_loopback(host: str) -> bool:
    return str(host).strip().lower() in {"127.0.0.1", "localhost", "::1"}


def _valid_run_id(run_id: str, root: Path) -> bool:
    if not run_id or run_id in (".", "..") or not _RUN_ID.match(run_id):
        return False
    base = root.resolve()
    try:
        candidate = (base / run_id).resolve()
    except OSError:
        return False
    return candidate.parent == base and candidate.is_dir()


class ViewerHandler(BaseHTTPRequestHandler):
    server_version = "VtsimViewer/1"
    protocol_version = "HTTP/1.1"

    # -- plumbing -----------------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:  # noqa: A003
        # Keep the console quiet; the viewer is a passive observer.
        return None

    def _send(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline'; connect-src 'self'; "
            "img-src 'self' data:; base-uri 'none'; form-action 'none'")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _html(self, markup: str, status: int = 200) -> None:
        self._send(status, markup.encode("utf-8"),
                   "text/html; charset=utf-8")

    def _json(self, payload: dict[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, default=str)
        self._send(status, body.encode("utf-8"),
                   "application/json; charset=utf-8")

    def _not_found(self, message: str = "Прогон не найден.") -> None:
        markup = (
            '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Не найдено</title></head><body '
            'style="font-family:system-ui;padding:40px">'
            f'<h1>Не найдено</h1><p>{message}</p>'
            '<p><a href="/">← Все прогоны</a></p></body></html>')
        self._html(markup, status=404)

    # -- routing ------------------------------------------------------------
    def do_HEAD(self) -> None:  # noqa: N802
        self._route()

    def do_GET(self) -> None:  # noqa: N802
        self._route()

    def do_POST(self) -> None:  # noqa: N802
        self._send(405, b'{"error":"read-only"}',
                   "application/json; charset=utf-8")

    def do_PUT(self) -> None:  # noqa: N802
        self.do_POST()

    def do_DELETE(self) -> None:  # noqa: N802
        self.do_POST()

    def _route(self) -> None:
        parsed = urlsplit(self.path)
        path = unquote(parsed.path)
        query = parse_qs(parsed.query)
        root = Path(self.server.viewer_root)  # type: ignore[attr-defined]
        base = str(self.server.viewer_base)  # type: ignore[attr-defined]

        if path in ("/", "/index.html"):
            rows = []
            for run_id in available_run_ids(root):
                try:
                    rows.append(load_run_summary(run_id, root=root))
                except Exception:  # noqa: BLE001 - one bad run must not block list
                    continue
            rows.sort(key=lambda row: row.get("started_at_raw") or "",
                      reverse=True)
            rows.sort(key=lambda row: 0 if row.get("running") else 1)
            self._html(render_index(rows, base))
            return

        if path == "/healthz":
            self._json({"ok": True, "root": str(root),
                        "scope": "local-only"})
            return

        if path == "/favicon.ico":
            self._send(204, b"", "image/x-icon")
            return

        if path.startswith("/runs/"):
            rest = path[len("/runs/"):]
            if rest.endswith("/events.json"):
                run_id = rest[: -len("/events.json")].strip("/")
                self._events(run_id, root, query)
                return
            run_id = rest.strip("/")
            if not _valid_run_id(run_id, root):
                self._not_found()
                return
            if not path.endswith("/"):
                self.send_response(302)
                self.send_header("Location", f"/runs/{run_id}/")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            try:
                model = load_view(run_id, root=root)
            except (FileNotFoundError, json.JSONDecodeError):
                self._not_found()
                return
            self._html(render_run(model, base))
            return

        self._not_found("Такой страницы нет.")

    def _events(self, run_id: str, root: Path,
                query: dict[str, list[str]]) -> None:
        if not _valid_run_id(run_id, root):
            self._json({"error": "not_found"}, status=404)
            return
        try:
            after = int((query.get("after") or ["0"])[0])
        except ValueError:
            after = 0
        try:
            model = load_view(run_id, root=root)
        except (FileNotFoundError, json.JSONDecodeError):
            self._json({"error": "not_found"}, status=404)
            return
        items = list(model.get("items") or [])
        stages = list(model.get("stages") or [])
        new_items = [item for item in items if int(item.get("seq") or 0) > after]
        new_stages = [stage for stage in stages
                      if int(stage.get("seq") or 0) > after]
        last_seq = int(items[-1].get("seq") or 0) if items else 0
        model = dict(model)
        model["_last_seq"] = last_seq
        payload = render_events_payload(new_items, new_stages, model)
        payload["last_seq"] = last_seq
        self._json(payload)


def build_server(host: str = _DEFAULT_HOST, port: int = _DEFAULT_PORT,
                 root: Any = None) -> ThreadingHTTPServer:
    """Create (but do not start) the viewer server.  Loopback only."""
    if not is_loopback(host):
        raise ValueError(
            "Просмотрщик доступен только локально (127.0.0.1). "
            f"Отклонён адрес: {host!r}")
    root_path = Path(root) if root is not None else Path(evidence_root())
    server = ThreadingHTTPServer((host, int(port)), ViewerHandler)
    server.daemon_threads = True
    server.viewer_root = root_path  # type: ignore[attr-defined]
    actual_host = "127.0.0.1" if host in ("0.0.0.0", "::") else host
    server.viewer_base = (  # type: ignore[attr-defined]
        f"http://{actual_host}:{server.server_address[1]}")
    return server


def serve(host: str = _DEFAULT_HOST, port: int = _DEFAULT_PORT,
          root: Any = None) -> None:
    server = build_server(host=host, port=port, root=root)
    base = str(server.viewer_base)  # type: ignore[attr-defined]
    print(f"VTSIM_VIEWER_READY {base}/", flush=True)
    print(f"VTSIM_VIEWER_ROOT {server.viewer_root}", flush=True)
    print("Доступно только на этой машине; закройте Ctrl+C, чтобы остановить.",
          flush=True)
    try:
        server.serve_forever(poll_interval=0.3)
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()


__all__ = [
    "ViewerHandler",
    "build_server",
    "is_loopback",
    "serve",
]
