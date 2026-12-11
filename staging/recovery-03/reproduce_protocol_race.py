"""Reproduce the browser-use MCP era race without touching the live OpenCode server.

Starts private `browser-use --cli-mcp` child processes in the lab directory, speaks
newline-delimited JSON-RPC over stdio, and stops them afterwards.
"""
import json, os, select, subprocess, sys, time

BIN = "/scratch/cache/uv/archive-v0/ZMPlIMvlmjTzd6O5/bin/browser-use"
LAB = os.path.dirname(os.path.abspath(__file__))
MODERN = "2026-07-28"
HDR = "io.modelcontextprotocol/"


def start():
    env = dict(os.environ)
    env.pop("OPENCODE", None)
    return subprocess.Popen(
        [BIN, "--cli-mcp"],
        cwd=LAB,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
        env=env,
    )


def send(p, obj):
    p.stdin.write(json.dumps(obj) + "\n")
    p.stdin.flush()


def recv(p, timeout=30):
    end = time.time() + timeout
    while time.time() < end:
        r, _, _ = select.select([p.stdout], [], [], max(0, end - time.time()))
        if not r:
            return None
        line = p.stdout.readline()
        if line.strip():
            try:
                return json.loads(line)
            except json.JSONDecodeError:
                continue
    return None


def stop(p):
    try:
        p.stdin.close()
    except Exception:
        pass
    try:
        p.wait(timeout=8)
    except Exception:
        p.kill()
        p.wait(timeout=5)


def envelope():
    return {
        HDR + "protocolVersion": MODERN,
        HDR + "clientInfo": {"name": "r3-probe", "version": "0"},
        HDR + "clientCapabilities": {},
    }


def discover(id=1):
    return {"jsonrpc": "2.0", "id": id, "method": "server/discover", "params": {"_meta": envelope()}}


def tools_list(id=2):
    return {"jsonrpc": "2.0", "id": id, "method": "tools/list", "params": {"_meta": envelope()}}


def initialize(id=1):
    return {
        "jsonrpc": "2.0",
        "id": id,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-11-25",
            "capabilities": {},
            "clientInfo": {"name": "r3-probe", "version": "0"},
        },
    }


def summarize(label, msg):
    if msg is None:
        print(label, "TIMEOUT/NO-RESPONSE")
        return
    if "error" in msg:
        err = msg["error"]
        print(label, "ERROR", err.get("code"), err.get("message"), "data=", json.dumps(err.get("data"))[:200])
    else:
        res = msg.get("result") or {}
        keys = list(res)
        print(label, "OK keys=", keys, "supportedVersions=", res.get("supportedVersions"),
              "protocolVersion=", res.get("protocolVersion"), "tools=", len(res.get("tools") or []))


print("== case A: modern discover then legacy initialize (expected race) ==")
p = start()
try:
    send(p, discover())
    summarize("discover", recv(p))
    send(p, initialize(2))
    summarize("initialize", recv(p))
finally:
    stop(p)

print("== case B: legacy initialize first (protocol=legacy) ==")
p = start()
try:
    send(p, initialize())
    summarize("initialize", recv(p))
finally:
    stop(p)

print("== case C: pinned modern: discover then modern tools/list ==")
p = start()
try:
    send(p, discover())
    summarize("discover", recv(p))
    send(p, tools_list())
    summarize("tools/list", recv(p))
finally:
    stop(p)
