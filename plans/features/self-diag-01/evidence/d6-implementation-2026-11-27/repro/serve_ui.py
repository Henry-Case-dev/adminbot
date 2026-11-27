"""Serve the candidate UI + API stubs for an independent (Browse) check."""
import asyncio
import json
import os
import sys
from http.server import ThreadingHTTPServer

RUN = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, RUN)
import ui_d6_states as U  # noqa: E402

PAYLOADS = asyncio.run(U._build_payloads())
CURRENT = {"payload": PAYLOADS["with-data"]}


class _Handler(U.M._Handler):
    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path.startswith("/api/"):
            if path.endswith("/api/status/self-diagnosis"):
                body = CURRENT["payload"]
            elif path.endswith("/api/config"):
                body = U.M.CONFIG_STUB
            else:
                body = U.M._stub_for(self.path)
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        super().do_GET()


def main():
    httpd = ThreadingHTTPServer(("127.0.0.1", 8897), _Handler)
    print("serving 8897", flush=True)
    httpd.serve_forever()


if __name__ == "__main__":
    main()
