#!/usr/bin/env python3
"""Apply the hybrid MCP topology to an OpenCode JSONC config (host-side WSL).

Run this on the WSL host against the file that is mounted read-only into the
container as /etc/opencode/opencode.jsonc (normally
/home/main/private-config/opencode.jsonc). It never prints secret values and
preserves remote headers, environment, timeout, disabled, providers,
permissions and all unrelated keys.

Topology:
  * native modern pool: filesystem, memory, sequential-thinking (pinned 2.x
    packages installed in /home/node/.local/share/opencode/mcp), protocol
    2026-07-28, pool true, fixed cwd /workspace;
  * lifecycle wrapper: playwright and browseruse (stateful, pool false,
    isolated per Location), guaranteed process-group teardown;
  * preinstalled binaries for duckduckgo (legacy, not pooled) to avoid
    concurrent npx cache races;
  * remote servers are untouched except explicit protocol/pool hints:
    context7 pool true, exa/openviking legacy + pool false.

Usage:
  python3 apply_mcp_hybrid_wsl.py --config /home/main/private-config/opencode.jsonc --check
  python3 apply_mcp_hybrid_wsl.py --config /home/main/private-config/opencode.jsonc --apply
Rollback: restore the printed .bak.mcp-hybrid.<timestamp> file and restart OpenCode.
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import shutil
import sys
import time
from typing import Any

MCP_HOME = "/home/node/.local/share/opencode/mcp"
BIN = MCP_HOME + "/node_modules/.bin"
WRAPPER = MCP_HOME + "/bin/mcp_lifecycle_wrapper.py"
PY = "/usr/bin/python3"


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
            while i < n and text[i] not in "\r\n":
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
        return json.loads(strip_jsonc(fh.read().lstrip("\ufeff")))


def original_command(server: dict) -> list[str]:
    cmd = server.get("command")
    if not isinstance(cmd, list) or not cmd:
        raise SystemExit("server command is not a non-empty array")
    return [str(x) for x in cmd]


def wrap(server: dict, name: str) -> None:
    cmd = original_command(server)
    # Avoid double-wrapping if this config was already patched.
    if cmd[:1] == [PY] and len(cmd) > 1 and cmd[1] == WRAPPER:
        return
    server["command"] = [PY, WRAPPER, "--name", name, "--", *cmd]


def set_static(server: dict, *, command: list[str], protocol: str,
               pool: bool, cwd: str | None) -> None:
    server["command"] = command
    server["protocol"] = protocol
    server["pool"] = pool
    if cwd is None:
        server.pop("cwd", None)
    else:
        server["cwd"] = cwd


def apply(cfg: dict) -> dict:
    out = copy.deepcopy(cfg)
    servers = ((out.get("mcp") or {}).get("servers") or {})
    required = {
        "playwright", "browseruse", "duckduckgo", "sequential-thinking",
        "filesystem", "memory", "context7", "exa", "openviking",
    }
    missing = sorted(required - set(servers))
    if missing:
        raise SystemExit("missing MCP servers: " + ", ".join(missing))

    # --- stateful: wrapper + strict isolation --------------------------------
    for name, protocol in (("playwright", "legacy"),
                           ("browseruse", "2026-07-28")):
        srv = servers[name]
        cmd = original_command(srv)
        if name == "playwright" and cmd[:1] == ["npx"] and "@playwright/mcp" in cmd:
            i = cmd.index("@playwright/mcp")
            cmd = [BIN + "/playwright-mcp", *cmd[i + 1:]]
            srv["command"] = cmd
        wrap(srv, name)
        srv["protocol"] = protocol
        srv["pool"] = False
        srv.pop("cwd", None)
        # Keep the existing timeout (browseruse) untouched.

    # --- stateless modern: native pool --------------------------------------
    set_static(servers["filesystem"],
               command=[BIN + "/mcp-server-filesystem", "/workspace"],
               protocol="2026-07-28", pool=True, cwd="/workspace")
    set_static(servers["memory"],
               command=[BIN + "/mcp-server-memory"],
               protocol="2026-07-28", pool=True, cwd="/workspace")
    set_static(servers["sequential-thinking"],
               command=[BIN + "/mcp-server-sequential-thinking"],
               protocol="2026-07-28", pool=True, cwd="/workspace")

    # --- duckduckgo: legacy, no native pool; preinstalled to avoid npx race --
    set_static(servers["duckduckgo"],
               command=[BIN + "/duckduckgo-mcp-server"],
               protocol="legacy", pool=False, cwd="/workspace")

    # --- remote: explicit, no child processes --------------------------------
    c7 = servers["context7"]
    c7["pool"] = True
    c7.pop("cwd", None)
    for name in ("exa", "openviking"):
        srv = servers[name]
        srv["protocol"] = "legacy"
        srv["pool"] = False
        srv.pop("cwd", None)

    exp = out.setdefault("experimental", {})
    exp["location_idle_timeout"] = "20 minutes"
    return out


def summary(cfg: dict) -> list[str]:
    rows = []
    servers = ((cfg.get("mcp") or {}).get("servers") or {})
    for name in ("playwright", "browseruse", "duckduckgo", "sequential-thinking",
                 "filesystem", "memory", "context7", "exa", "openviking"):
        s = servers.get(name) or {}
        cmd = s.get("command")
        first = cmd[0] if isinstance(cmd, list) and cmd else ("<remote>" if s.get("type") == "remote" else "?")
        rows.append(f"{name}: type={s.get('type')} protocol={s.get('protocol')} "
                    f"pool={s.get('pool')} cwd={s.get('cwd')} first={first}")
    rows.append(f"experimental.location_idle_timeout={((cfg.get('experimental') or {}).get('location_idle_timeout'))}")
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", required=True)
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()
    if not (args.check or args.apply) or (args.check and args.apply):
        ap.error("choose exactly one of --check or --apply")

    cfg = load(args.config)
    patched = apply(cfg)
    print("== target:", args.config)
    for row in summary(patched):
        print("  " + row)
    if args.check:
        print("== check only; no file written")
        return 0

    ts = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    backup = f"{args.config}.bak.mcp-hybrid.{ts}"
    shutil.copy2(args.config, backup)
    tmp = args.config + ".tmp.mcp-hybrid"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(patched, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    os.replace(tmp, args.config)
    print("== applied; backup:", backup)
    print("== restart OpenCode via your normal WSL launcher, then run verify_mcp_hybrid.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
