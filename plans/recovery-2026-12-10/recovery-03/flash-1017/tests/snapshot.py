#!/usr/bin/env python3
"""Read-only process / cgroup snapshot for R3-03 (staging verification).

Reports, per MCP family: count, PSS (sum of smaps_rollup Pss), RSS; and per
working directory; plus cgroup memory/pids and opencode roots.  It never
signals or restarts anything.
"""
from __future__ import annotations

import json
import os
import re
import sys
from collections import defaultdict


def read(path: str) -> str:
    try:
        with open(path, "rb") as fh:
            return fh.read().decode("utf-8", "replace")
    except Exception:
        return ""


def cmdline(pid: int) -> str:
    return read(f"/proc/{pid}/cmdline").replace("\x00", " ").strip()


def pss(pid: int) -> int:
    m = re.search(r"^Pss:\s+(\d+) kB", read(f"/proc/{pid}/smaps_rollup"), re.M)
    return int(m.group(1)) if m else 0


def rss(pid: int) -> int:
    m = re.search(r"^VmRSS:\s+(\d+) kB", read(f"/proc/{pid}/status"), re.M)
    return int(m.group(1)) if m else 0


def cwd(pid: int) -> str:
    try:
        return os.readlink(f"/proc/{pid}/cwd")
    except Exception:
        return "?"


def cls(c: str) -> str | None:
    for needle, name in (
        ("playwright-mcp", "playwright"),
        ("duckduckgo-mcp", "duckduckgo"),
        ("browser-use --cli-mcp", "browseruse"),
        ("mcp-server-memory", "memory"),
        ("mcp-server-filesystem", "filesystem"),
        ("mcp-server-sequential-thinking", "seqthink"),
        ("mcp_modern_facade.py", "facade"),
        ("mcp_lifecycle_wrapper.py", "wrapper"),
    ):
        if needle in c:
            return name
    if c.startswith("/usr/lib/chromium/chromium") or c.startswith("/usr/bin/chromium"):
        return "chromium"
    if c.startswith("chrome_crashpad"):
        return "crashpad"
    if c.startswith("npm exec"):
        return "npm"
    if "/bin/opencode" in c or c.endswith("opencode serve --service"):
        return "opencode"
    return None


def main() -> int:
    pids = [int(x) for x in os.listdir("/proc") if x.isdigit()]
    agg: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    bydir: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for pid in pids:
        c = cmdline(pid)
        if not c:
            continue
        k = cls(c)
        if not k:
            continue
        agg[k][0] += 1
        agg[k][1] += pss(pid)
        agg[k][2] += rss(pid)
        if k not in ("opencode", "npm", "facade", "wrapper"):
            d = cwd(pid)
            bydir[d][0] += 1
            bydir[d][1] += pss(pid)
    cg = {}
    for key in ("memory.current", "memory.peak", "memory.max", "pids.current", "pids.max"):
        cg[key] = read(f"/sys/fs/cgroup/{key}").strip()
    out = {
        "families": {
            k: {"count": v[0], "pss_mb": round(v[1] / 1024, 1), "rss_mb": round(v[2] / 1024, 1)}
            for k, v in sorted(agg.items(), key=lambda x: -x[1][1])
        },
        "total": {
            "count": sum(v[0] for v in agg.values()),
            "pss_mb": round(sum(v[1] for v in agg.values()) / 1024, 1),
        },
        "by_directory": {
            d: {"count": v[0], "pss_mb": round(v[1] / 1024, 1)}
            for d, v in sorted(bydir.items(), key=lambda x: -x[1][1])
        },
        "cgroup": cg,
        "opencode_roots": [pid for pid in pids if "serve" in cmdline(pid) and "opencode" in cmdline(pid)],
    }
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
