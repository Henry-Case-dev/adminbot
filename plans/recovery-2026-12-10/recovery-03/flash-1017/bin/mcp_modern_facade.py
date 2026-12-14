#!/usr/bin/env python3
"""Modern-era (2026-07-28) MCP stdio facade for *stateless* legacy servers.

Problem it solves
-----------------
OpenCode V2 only shares (pools) an MCP connection when the server negotiates
the 2026-07-28 per-request-envelope era.  duckduckgo-mcp-server,
@modelcontextprotocol/server-{sequential-thinking,filesystem,memory} and
@playwright/mcp answer -32601 to `server/discover` and only speak the legacy
`initialize` handshake (<= 2025-11-25), so OpenCode starts one process per
workspace directory ("legacy never shares").

This facade is configured as a *local* MCP server with `pool: true` and a
fixed `cwd`.  It speaks 2026-07-28 to OpenCode (so one connection is pooled
across directories) while keeping exactly one legacy backend process alive.

It must NOT wrap stateful servers (playwright / browser-use): those need one
isolated browser per connection and are handled by mcp_lifecycle_wrapper.py
with `pool: false`.

Protocol notes
--------------
* Modern `server/discover` -> result with supportedVersions ["2026-07-28"],
  capabilities, ttlMs/cacheScope/resultType.
* Modern list results (tools/prompts/resources) MUST carry
  ttlMs/cacheScope/resultType; the legacy backend does not, so we add them.
* The reserved `_meta` envelope is stripped before forwarding to the legacy
  backend; non-reserved `_meta` (e.g. progressToken, session id) is preserved.
* If the client falls back to the legacy handshake, the facade answers
  `initialize` itself and passes requests through unchanged.

All diagnostics go to stderr.  stdout is the JSON-RPC stream only.
"""
from __future__ import annotations

import ctypes
import json
import os
import signal
import subprocess
import sys
import threading

RESERVED_PREFIX = "io.modelcontextprotocol/"
RESERVED_KEYS = {"inputResponses", "requestState"}
LIST_METHODS = {
    "tools/list",
    "prompts/list",
    "resources/list",
    "resources/templates/list",
}
MODERN_VERSION = "2026-07-28"
LEGACY_VERSION = "2025-11-25"


def log(*args: object) -> None:
    print("[mcp-facade]", *args, file=sys.stderr, flush=True)


def _pdeathsig() -> None:
    """Ask the kernel to SIGTERM the child if the facade dies (Linux)."""
    try:
        libc = ctypes.CDLL("libc.so.6", use_errno=True)
        libc.prctl(1, signal.SIGTERM)  # PR_SET_PDEATHSIG
    except Exception:
        pass


def strip_envelope(params: object) -> object:
    if not isinstance(params, dict):
        return params
    meta = params.get("_meta")
    if not isinstance(meta, dict):
        return params
    clean = {
        k: v
        for k, v in meta.items()
        if not (isinstance(k, str) and k.startswith(RESERVED_PREFIX))
        and k not in RESERVED_KEYS
    }
    out = dict(params)
    if clean:
        out["_meta"] = clean
    else:
        out.pop("_meta", None)
    return out


class Backend:
    def __init__(self, argv: list[str], cwd: str | None) -> None:
        self.argv = argv
        self.proc = subprocess.Popen(
            argv,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=None,
            bufsize=0,
            start_new_session=True,
            preexec_fn=_pdeathsig,
        )
        self.write_lock = threading.Lock()
        self.next_id = 1_000_000
        self.pending: dict[int, tuple[object, str]] = {}
        self.init_result: dict | None = None
        self.init_event = threading.Event()
        threading.Thread(target=self._read, daemon=True).start()

    def _write(self, obj: dict) -> None:
        data = (
            json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n"
        ).encode()
        with self.write_lock:
            assert self.proc.stdin is not None
            self.proc.stdin.write(data)
            self.proc.stdin.flush()

    def initialize(self) -> dict:
        self._write(
            {
                "jsonrpc": "2.0",
                "id": 0,
                "method": "initialize",
                "params": {
                    "protocolVersion": LEGACY_VERSION,
                    "capabilities": {},
                    "clientInfo": {"name": "opencode-mcp-facade", "version": "1.0"},
                },
            }
        )
        if not self.init_event.wait(20):
            raise RuntimeError("backend initialize timed out")
        if self.init_result is None or "result" not in self.init_result:
            raise RuntimeError(f"backend initialize failed: {self.init_result}")
        self._write({"jsonrpc": "2.0", "method": "notifications/initialized", "params": {}})
        return self.init_result["result"]

    def request(self, method: str, params: object, parent_id: object) -> None:
        with self.write_lock:
            bid = self.next_id
            self.next_id += 1
            self.pending[bid] = (parent_id, method)
        self._write(
            {
                "jsonrpc": "2.0",
                "id": bid,
                "method": method,
                "params": strip_envelope(params),
            }
        )

    def notify(self, method: str, params: object) -> None:
        self._write(
            {"jsonrpc": "2.0", "method": method, "params": strip_envelope(params)}
        )

    def _read(self) -> None:
        assert self.proc.stdout is not None
        for raw in self.proc.stdout:
            raw = raw.strip()
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except Exception:
                log("backend emitted non-JSON:", raw[:200])
                continue
            mid = msg.get("id")
            if mid == 0 and not self.init_event.is_set():
                self.init_result = msg
                self.init_event.set()
                continue
            if mid is not None and mid in self.pending:
                parent_id, method = self.pending.pop(mid)
                msg["id"] = parent_id
                if "result" in msg:
                    msg["result"] = augment(method, msg["result"])
                write_parent(msg)
            elif mid is None:
                name = msg.get("method", "")
                if (
                    name.endswith("_changed")
                    or name.endswith("resources/updated")
                    or name == "notifications/progress"
                ):
                    write_parent(msg)
            else:
                # backend -> client request (sampling/roots); not supported here.
                self._write(
                    {
                        "jsonrpc": "2.0",
                        "id": mid,
                        "error": {
                            "code": -32601,
                            "message": "client request not supported by facade",
                        },
                    }
                )
        self.init_event.set()

    def close(self) -> None:
        try:
            if self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass
        try:
            os.killpg(os.getpgid(self.proc.pid), signal.SIGTERM)
        except Exception:
            pass
        try:
            self.proc.wait(timeout=3)
        except Exception:
            try:
                os.killpg(os.getpgid(self.proc.pid), signal.SIGKILL)
            except Exception:
                pass


_parent_lock = threading.Lock()


def write_parent(obj: dict) -> None:
    data = (json.dumps(obj, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
    with _parent_lock:
        sys.stdout.buffer.write(data)
        sys.stdout.buffer.flush()


def augment(method: str, result: object) -> object:
    if not isinstance(result, dict):
        return result
    if method in LIST_METHODS:
        result.setdefault("ttlMs", 0)
        result.setdefault("cacheScope", "private")
        result.setdefault("resultType", "complete")
    elif method == "tools/call":
        result.setdefault("resultType", "complete")
    return result


def discover_result(request_id: object, name: str, caps: dict, server_info: object) -> dict:
    capabilities = caps if isinstance(caps, dict) and caps else {"tools": {}}
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {
            "supportedVersions": [MODERN_VERSION],
            "capabilities": capabilities,
            "instructions": None,
            "ttlMs": 0,
            "cacheScope": "private",
            "resultType": "complete",
            "_meta": {"io.modelcontextprotocol/serverInfo": server_info},
        },
    }


def legacy_init_result(request_id: object, caps: dict, server_info: object) -> dict:
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {
            "protocolVersion": LEGACY_VERSION,
            "capabilities": caps,
            "serverInfo": server_info,
        },
    }


def main() -> int:
    _pdeathsig()  # follow the OpenCode process lifetime
    argv = sys.argv[1:]
    cwd = None
    name = "facade"
    caps: dict = {"tools": {}}
    if "--name" in argv:
        i = argv.index("--name")
        name = argv[i + 1]
        del argv[i : i + 2]
    if "--cwd" in argv:
        i = argv.index("--cwd")
        cwd = argv[i + 1]
        del argv[i : i + 2]
    if "--capabilities" in argv:
        i = argv.index("--capabilities")
        try:
            caps = json.loads(argv[i + 1])
        except Exception:
            log("invalid --capabilities JSON; using tools only")
            caps = {"tools": {}}
        del argv[i : i + 2]
    if "--" in argv:
        argv = argv[argv.index("--") + 1 :]
    if not argv:
        log("usage: mcp_modern_facade.py --name NAME [--cwd DIR] [--capabilities JSON] -- COMMAND...")
        return 2

    state: dict = {"backend": None, "caps": caps, "info": {"name": name, "version": "facade"}}
    lock = threading.Lock()

    def ensure_backend() -> Backend:
        with lock:
            if state["backend"] is not None:
                return state["backend"]
            backend = Backend(argv, cwd)
            try:
                init = backend.initialize()
            except Exception:
                backend.close()
                raise
            state["backend"] = backend
            state["caps"] = init.get("capabilities") or caps
            state["info"] = init.get("serverInfo") or state["info"]
            return backend

    def shutdown(_signum: int | None = None, _frame: object = None) -> None:
        b = state["backend"]
        if b is not None:
            b.close()
        os._exit(0)

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    assert sys.stdin is not None
    for raw in sys.stdin.buffer:
        raw = raw.strip()
        if not raw:
            continue
        try:
            msg = json.loads(raw)
        except Exception:
            log("client emitted non-JSON:", raw[:200])
            continue
        method = msg.get("method")
        request_id = msg.get("id")
        if method == "server/discover":
            # Answer without starting the backend: OpenCode's disposable
            # negotiation sibling probes and is discarded.
            write_parent(discover_result(request_id, name, caps, state["info"]))
            continue
        try:
            backend = ensure_backend()
        except Exception as exc:
            log("backend unavailable:", exc)
            if request_id is not None:
                write_parent(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {"code": -32603, "message": f"facade: backend unavailable: {exc}"},
                    }
                )
            continue
        if method == "initialize":
            # Legacy fallback path: the backend is already initialized.
            write_parent(legacy_init_result(request_id, state["caps"], state["info"]))
            continue
        if method in ("notifications/initialized",):
            continue
        try:
            if request_id is not None:
                backend.request(method, msg.get("params"), request_id)
            else:
                backend.notify(method, msg.get("params"))
        except Exception as exc:
            log("forward failed:", exc)
            if request_id is not None:
                write_parent(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {"code": -32603, "message": f"facade: {exc}"},
                    }
                )
    b = state["backend"]
    if b is not None:
        b.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
