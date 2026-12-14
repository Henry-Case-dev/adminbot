#!/usr/bin/env python3
"""Read-only verification of the hybrid MCP topology (run inside the container).

Checks the effective config fields and the actual process population. It never
prints secret values and never starts/stops MCP servers.

Usage (inside the container, after restart):
  python3 /workspace/adminbot/plans/recovery-2026-12-10/recovery-03/apply-mcp-hybrid/verify_mcp_hybrid.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
from collections import Counter

CONFIG = "/etc/opencode/opencode.jsonc"
PATTERNS = {
    "wrapper": "mcp_lifecycle_wrapper.py",
    "facade": "mcp_modern_facade.py",
    "filesystem": "mcp-server-filesystem",
    "memory": "mcp-server-memory",
    "seq": "mcp-server-sequential-thinking",
    "duckduckgo": "duckduckgo-mcp-server",
    "playwright": "playwright-mcp",
    "browseruse": "browser-use",
    "chromium": "/usr/lib/chromium",
    "npx_playwright": "npx -y @playwright/mcp",
}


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


def config_summary() -> list[str]:
    try:
        cfg = json.loads(strip_jsonc(open(CONFIG, encoding="utf-8").read()))
    except Exception as exc:
        return [f"config: ERROR {type(exc).__name__}: {exc}"]
    rows = []
    servers = ((cfg.get("mcp") or {}).get("servers") or {})
    for name in ("playwright", "browseruse", "duckduckgo", "sequential-thinking",
                 "filesystem", "memory", "context7", "exa", "openviking"):
        s = servers.get(name) or {}
        cmd = s.get("command")
        first = cmd[0] if isinstance(cmd, list) and cmd else ("<remote>" if s.get("type") == "remote" else "?")
        rows.append(f"{name}: type={s.get('type')} protocol={s.get('protocol')} "
                    f"pool={s.get('pool')} cwd={s.get('cwd')} first={first}")
    rows.append("experimental.location_idle_timeout="
                f"{((cfg.get('experimental') or {}).get('location_idle_timeout'))}")
    return rows


def proc_rows() -> list[tuple[int, int, str]]:
    out = subprocess.run(
        ["ps", "-eo", "pid=,ppid=,args="], capture_output=True, text=True,
        check=False).stdout.splitlines()
    rows = []
    for line in out:
        line = line.strip()
        if not line:
            continue
        parts = line.split(None, 2)
        if len(parts) != 3:
            continue
        try:
            rows.append((int(parts[0]), int(parts[1]), parts[2]))
        except ValueError:
            continue
    return rows


def main() -> int:
    print("== effective config")
    for row in config_summary():
        print("  " + row)

    rows = proc_rows()
    counts = Counter()
    for pid, ppid, args in rows:
        for key, needle in PATTERNS.items():
            if needle in args:
                counts[key] += 1
    print("== process counts")
    for key in ("wrapper", "facade", "filesystem", "memory", "seq",
                "duckduckgo", "playwright", "browseruse", "chromium",
                "npx_playwright"):
        print(f"  {key}: {counts[key]}")

    orphans = [f"{pid} {args[:150]}" for pid, ppid, args in rows
               if ppid == 1 and any(n in args for n in (
                   "playwright-mcp", "browser-use", "mcp-server-filesystem",
                   "mcp-server-memory", "mcp-server-sequential-thinking",
                   "duckduckgo-mcp-server"))]
    print(f"  orphan_mcp_ppid1: {len(orphans)}")
    for row in orphans[:8]:
        print("    " + row)

    print("== cgroup")
    for name in ("memory.current", "memory.peak", "pids.current"):
        try:
            value = int(open(f"/sys/fs/cgroup/{name}", encoding="utf-8").read().strip())
            print(f"  {name}: {value / (1024**3):.2f} GiB" if "memory." in name
                  else f"  {name}: {value}")
        except Exception as exc:
            print(f"  {name}: unavailable ({exc})")

    print("== expected")
    print("  native filesystem/memory/seq <= 2 each (two runtimes at most)")
    print("  wrapper >= 1 when a browser Location is active; npx_playwright = 0")
    print("  facade = 0 (not used in the hybrid topology)")
    print("  duckduckgo = number of active Locations (legacy, not pooled)")
    print("  orphan_mcp_ppid1 = 0 after idle locations unload")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
