#!/usr/bin/env python3
"""Isolated loopback fixture server for R04-01 Particle Scroll evidence.

Serves the candidate/base worktree web/ files and the evidence test page
(real neural.css/card classes + fixed contrasting pattern + transparent gaps)
without production, Telegram, network or user data.
"""
from __future__ import annotations
import argparse
import http.server
import pathlib
import socketserver
import sys
import urllib.parse

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[4]
WEB = ROOT / "web"
PAGE = HERE.parent / "fixture" / "test_page.html"
TEXT = {".js": "application/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
        ".html": "text/html; charset=utf-8", ".png": "image/png", ".svg": "image/svg+xml",
        ".woff2": "font/woff2", ".txt": "text/plain; charset=utf-8"}

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass
    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        fp = PAGE if path in ("/", "/test_page.html") else (WEB / path.lstrip("/"))
        try:
            fp = fp.resolve()
            if path not in ("/", "/test_page.html") and WEB.resolve() not in fp.parents:
                fp = WEB / "__forbidden__"
            data = fp.read_bytes()
        except OSError:
            self.send_response(404); self.send_header("Content-Length", "0"); self.end_headers(); return
        ctype = TEXT.get(fp.suffix.lower(), "application/octet-stream")
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    allow_reuse_address = True
    daemon_threads = True

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9590)
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--root", default=None)
    args = ap.parse_args()
    global ROOT, WEB
    if args.root:
        ROOT = pathlib.Path(args.root).resolve()
        WEB = ROOT / "web"
    if not (WEB / "static/neural/neural-scene.js").exists():
        sys.exit("web/static/neural/neural-scene.js not found under %s" % ROOT)
    print("R04-01 fixture: http://%s:%d/test_page.html" % (args.host, args.port), flush=True)
    Server((args.host, args.port), Handler).serve_forever()

if __name__ == "__main__":
    main()
