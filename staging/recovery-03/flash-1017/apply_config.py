#!/usr/bin/env python3
"""Stage the R3-03 MCP topology into an existing OpenCode config.

What it changes (only the six local servers; remote servers are untouched):
  * stateless legacy servers (duckduckgo, sequential-thinking, filesystem,
    memory) run behind mcp_modern_facade.py, with a fixed cwd and pool=true, so
    OpenCode V2 shares one 2026-07-28 connection across directories;
  * stateful servers (playwright, browser-use) run behind
    mcp_lifecycle_wrapper.py, with pool=false and no fixed cwd, preserving one
    isolated browser per workspace while guaranteeing process-group teardown.

It never prints or rewrites remote headers/secrets.  It preserves `disabled`,
`codemode`, `timeout`, `environment` and any other existing fields.

Usage:
  apply_config.py --config /etc/opencode/opencode.jsonc --check
  apply_config.py --config /etc/opencode/opencode.jsonc --apply
"""
from __future__ import annotations

import argparse
import json
import os
import stat
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
BIN = os.path.join(ROOT, "bin")
PY = "/usr/bin/python3"
FACADE = os.path.join(BIN, "mcp_modern_facade.py")
WRAPPER = os.path.join(BIN, "mcp_lifecycle_wrapper.py")

# name -> (capabilities advertised before the backend starts)
STATELESS = {
    "duckduckgo": {"tools": {}},
    "sequential-thinking": {"tools": {"listChanged": True}},
    "filesystem": {"tools": {"listChanged": True}},
    "memory": {
        "tools": {"listChanged": True},
        "resources": {"listChanged": True, "subscribe": True},
    },
}
STATEFUL = {
    "playwright": "legacy",
    # Confirmed-safe: browser-use is dual-era; legacy avoids the 5 s auto-probe
    # race. Use "2026-07-28" instead only if modern events/skills are needed.
    "browseruse": "legacy",
}

# npx package -> preinstalled .bin name (for --mcp-bin-prefix)
BIN_MAP = {
    "playwright": ("@playwright/mcp", "playwright-mcp"),
    "duckduckgo": ("duckduckgo-mcp-server", "duckduckgo-mcp-server"),
    "sequential-thinking": (
        "@modelcontextprotocol/server-sequential-thinking",
        "mcp-server-sequential-thinking",
    ),
    "filesystem": ("@modelcontextprotocol/server-filesystem", "mcp-server-filesystem"),
    "memory": ("@modelcontextprotocol/server-memory", "mcp-server-memory"),
}


def resolve_command(name: str, cmd: list[str], prefix: str) -> list[str]:
    """Prefer an already-installed binary to avoid concurrent `npx -y` cache races."""
    if not prefix or name not in BIN_MAP:
        return cmd
    package, binary = BIN_MAP[name]
    path = os.path.join(prefix, "node_modules", ".bin", binary)
    if not os.path.exists(path):
        return cmd
    try:
        at = cmd.index(package)
    except ValueError:
        return cmd
    return [path, *cmd[at + 1 :]]


def strip_jsonc(text: str) -> str:
    out: list[str] = []
    i, n = 0, len(text)
    in_str = esc = False
    while i < n:
        c = text[i]
        if in_str:
            out.append(c)
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            i += 1
            continue
        if c == '"':
            in_str = True
            out.append(c)
            i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "/":
            while i < n and text[i] != "\n":
                i += 1
            continue
        if c == "/" and i + 1 < n and text[i + 1] == "*":
            i += 2
            while i + 1 < n and not (text[i] == "*" and text[i + 1] == "/"):
                i += 1
            i += 2
            continue
        out.append(c)
        i += 1
    return "".join(out)


def load(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as fh:
        raw = fh.read()
    return json.loads(strip_jsonc(raw))


def facade_command(name: str, caps: dict, original: list[str]) -> list[str]:
    return [
        PY,
        FACADE,
        "--name",
        name,
        "--capabilities",
        json.dumps(caps, separators=(",", ":")),
        "--",
        *original,
    ]


def wrapper_command(name: str, original: list[str]) -> list[str]:
    return [PY, WRAPPER, "--name", name, "--", *original]


def plan(cfg: dict, workspace: str, prefix: str = "") -> dict[str, dict]:
    servers = (cfg.get("mcp") or {}).get("servers") or {}
    changes: dict[str, dict] = {}
    for name, caps in STATELESS.items():
        if name not in servers:
            raise SystemExit(f"missing local server in config: {name}")
        cur = servers[name]
        new = dict(cur)
        new["command"] = facade_command(
            name, caps, resolve_command(name, list(cur.get("command") or []), prefix)
        )
        new["cwd"] = workspace
        new["pool"] = True
        new["protocol"] = "auto"
        changes[name] = new
    for name, protocol in STATEFUL.items():
        if name not in servers:
            raise SystemExit(f"missing local server in config: {name}")
        cur = servers[name]
        new = dict(cur)
        new["command"] = wrapper_command(
            name, resolve_command(name, list(cur.get("command") or []), prefix)
        )
        new["pool"] = False
        new["protocol"] = protocol
        changes[name] = new
    return changes


def describe(name: str, old: dict, new: dict) -> str:
    fields = []
    for key in ("cwd", "pool", "protocol"):
        if old.get(key) != new.get(key):
            fields.append(f"{key}={new.get(key)!r}")
    if old.get("command") != new.get("command"):
        fields.append("command=<wrapped>")
    return f"{name}: " + (", ".join(fields) if fields else "unchanged")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="/etc/opencode/opencode.jsonc")
    ap.add_argument("--workspace", default="/workspace")
    ap.add_argument(
        "--mcp-bin-prefix",
        default=os.environ.get("MCP_BIN_PREFIX", ""),
        help="preinstalled npm prefix; replaces npx -y with node_modules/.bin/* "
        "(avoids concurrent npm _npx ENOTEMPTY races)",
    )
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args()
    if not (args.apply or args.check):
        ap.error("pass --check or --apply")

    cfg = load(args.config)
    changes = plan(cfg, args.workspace, args.mcp_bin_prefix)
    servers = cfg.setdefault("mcp", {}).setdefault("servers", {})
    for name, new in changes.items():
        print(describe(name, servers.get(name, {}), new))
    if args.check:
        print("CHECK OK (no files written)")
        return 0

    servers.update(changes)
    payload = json.dumps(cfg, ensure_ascii=False, indent=2) + "\n"
    mode = stat.S_IMODE(os.stat(args.config).st_mode)
    backup = f"{args.config}.bak.R3-03.{time.strftime('%Y%m%d-%H%M%S')}"
    with open(backup, "wb") as fh:
        with open(args.config, "rb") as src:
            fh.write(src.read())
    os.chmod(backup, mode)
    directory = os.path.dirname(os.path.abspath(args.config))
    fd, tmp = tempfile.mkstemp(dir=directory, prefix=".opencode.jsonc.", text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.chmod(tmp, mode)
        os.replace(tmp, args.config)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    print(f"APPLIED; backup={backup}")
    print("Restart is NOT performed by this script.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
