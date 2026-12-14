#!/usr/bin/env python3
"""Read-only MCP era probe (staging verification).

For one stdio server command, opens a fresh process per era and reports:
  modern  -> server/discover (2026-07-28 envelope) result / error
  legacy  -> initialize (2025-11-25) result / error
Also records non-JSON stdout emitted before the reply (protocol corruption).

Usage:
  probe_era.py --name seqthink --cwd /workspace -- npx -y @modelcontextprotocol/server-sequential-thinking
"""
from __future__ import annotations

import argparse
import json
import os
import select
import signal
import subprocess
import sys
import time

MODERN = {
    "jsonrpc": "2.0",
    "id": "server-discover-probe-1",
    "method": "server/discover",
    "params": {"_meta": {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "opencode", "version": "2.5.0"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }},
}
LEGACY = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {"protocolVersion": "2025-11-25", "capabilities": {},
               "clientInfo": {"name": "opencode", "version": "2.5.0"}},
}


def run_once(label: str, argv: list[str], cwd: str, req: dict, wait: float) -> dict:
    p = subprocess.Popen(argv, cwd=cwd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                         stderr=subprocess.PIPE, start_new_session=True)
    raw = b""
    noise: list[str] = []
    result: dict = {"label": label, "sent": req.get("id"), "response": None, "noise": noise}
    try:
        p.stdin.write((json.dumps(req) + "\n").encode())
        p.stdin.flush()
        end = time.time() + wait
        while time.time() < end:
            r, _, _ = select.select([p.stdout], [], [], max(0.05, end - time.time()))
            if not r:
                break
            chunk = os.read(p.stdout.fileno(), 65536)
            if not chunk:
                result["closed"] = True
                break
            raw += chunk
            while b"\n" in raw:
                line, raw = raw.split(b"\n", 1)
                try:
                    msg = json.loads(line)
                except Exception:
                    if line.strip() and len(noise) < 5:
                        noise.append(line[:200].decode("utf-8", "replace"))
                    continue
                if msg.get("id") in (req["id"], str(req["id"])) or "error" in msg:
                    result["response"] = msg
                    end = 0
                    break
            if result["response"] is not None:
                break
        if result["response"] is None:
            result["timeout"] = True
    finally:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except Exception:
            pass
        try:
            p.wait(timeout=4)
        except Exception:
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except Exception:
                pass
    return result


def classify(res: dict) -> str:
    r = res.get("response") or {}
    if "error" in r:
        return f"legacy/error({r['error'].get('code')})"
    out = r.get("result") or {}
    if out.get("supportedVersions"):
        return "modern" if "2026-07-28" in out["supportedVersions"] else "legacy-versions"
    if out.get("protocolVersion"):
        return f"legacy({out['protocolVersion']})"
    return "unknown"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--cwd", default=os.getcwd())
    ap.add_argument("--wait", type=float, default=15.0)
    ap.add_argument("cmd", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    argv = args.cmd[1:] if args.cmd and args.cmd[0] == "--" else args.cmd
    if not argv:
        ap.error("pass the server command after --")
    out = {
        "name": args.name,
        "modern": run_once("modern", argv, args.cwd, MODERN, args.wait),
        "legacy": run_once("legacy", argv, args.cwd, LEGACY, args.wait),
    }
    out["modern_era"] = classify(out["modern"])
    out["legacy_era"] = classify(out["legacy"])
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
