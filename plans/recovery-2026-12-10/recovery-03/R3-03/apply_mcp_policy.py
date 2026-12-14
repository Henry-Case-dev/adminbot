#!/usr/bin/env python3
"""Apply the R3-03 MCP policy patch to an OpenCode config (JSONC) safely.

Staging tool: dry-run by default. It never prints secret values (keys whose
name looks like a secret, or values inside headers/environment objects are
masked). `--apply` creates a timestamped backup next to the target first.

It does NOT touch the product, /etc/opencode, the running service or any
process unless the operator explicitly runs it with --apply after the owner
authorises the staging change.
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

SECRET_HINTS = ("key", "token", "secret", "password", "authorization", "cookie", "credential")
STRUCTURAL = {"headers", "environment", "env"}


def strip_jsonc(text: str) -> str:
    """Remove // and /* */ comments and trailing commas, preserving strings."""
    out: list[str] = []
    i, n = 0, len(text)
    in_str = False
    esc = False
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
    cleaned = "".join(out)
    # remove trailing commas before } or ]
    res: list[str] = []
    in_str = False
    esc = False
    j, m = 0, len(cleaned)
    while j < m:
        c = cleaned[j]
        if in_str:
            res.append(c)
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                in_str = False
            j += 1
            continue
        if c == '"':
            in_str = True
            res.append(c)
            j += 1
            continue
        if c == ",":
            k = j + 1
            while k < m and cleaned[k] in " \t\r\n":
                k += 1
            if k < m and cleaned[k] in "}]":
                j += 1
                continue
        res.append(c)
        j += 1
    return "".join(res)


def deep_merge(base: Any, patch: Any) -> Any:
    if not isinstance(base, dict) or not isinstance(patch, dict):
        return copy.deepcopy(patch)
    out = copy.deepcopy(base)
    for k, v in patch.items():
        out[k] = deep_merge(out.get(k), v) if isinstance(v, dict) else copy.deepcopy(v)
    return out


def is_secret(path: str) -> bool:
    parts = [p.lower() for p in path.split(".")]
    if any(p in STRUCTURAL for p in parts):
        return True
    return any(h in parts[-1] for h in SECRET_HINTS)


def redact(path: str, value: Any) -> Any:
    if is_secret(path):
        return "<redacted>"
    return value


def changed_paths(old: Any, new: Any, prefix: str = "") -> list[tuple[str, Any, Any]]:
    rows: list[tuple[str, Any, Any]] = []
    if isinstance(old, dict) and isinstance(new, dict):
        for k in sorted(set(old) | set(new)):
            p = f"{prefix}.{k}" if prefix else k
            if k not in old:
                rows.append((p, "<absent>", redact(p, new[k])))
            elif k not in new:
                rows.append((p, redact(p, old[k]), "<absent>"))
            elif old[k] != new[k]:
                rows.extend(changed_paths(old[k], new[k], p))
    elif old != new:
        rows.append((prefix, redact(prefix, old), redact(prefix, new)))
    return rows


def validate_policy(cfg: dict, patch: dict) -> list[str]:
    errs: list[str] = []
    servers = ((patch.get("mcp") or {}).get("servers") or {})
    allowed = {"auto", "legacy", "2026-07-28"}
    stateful = {"playwright", "browseruse"}
    for name, spec in servers.items():
        if not isinstance(spec, dict):
            continue
        proto = spec.get("protocol")
        if proto is not None and proto not in allowed:
            errs.append(f"{name}: protocol must be one of {sorted(allowed)}, got {proto!r}")
        if name in stateful and spec.get("pool") is True:
            errs.append(f"{name}: stateful server must not be pooled")
        if spec.get("pool") is True and spec.get("cwd") is not None and not os.path.isdir(spec["cwd"]):
            errs.append(f"{name}: cwd does not exist: {spec['cwd']}")
        if name not in (((cfg.get("mcp") or {}).get("servers")) or {}):
            errs.append(f"{name}: server is not present in the target config")
    idle = (patch.get("experimental") or {}).get("location_idle_timeout")
    if idle is not None and idle is not False and not isinstance(idle, str):
        errs.append("experimental.location_idle_timeout must be a duration string or false")
    return errs


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="/etc/opencode/opencode.jsonc")
    ap.add_argument("--patch", default=os.path.join(os.path.dirname(__file__), "mcp-policy.patch.json"))
    ap.add_argument("--out", default="", help="write merged JSON here instead of replacing the config")
    ap.add_argument("--apply", action="store_true", help="actually write (default: dry-run)")
    args = ap.parse_args()

    with open(args.config, "r", encoding="utf-8") as f:
        raw = f.read()
    with open(args.patch, "r", encoding="utf-8") as f:
        patch = json.load(f)

    try:
        cfg = json.loads(strip_jsonc(raw))
    except Exception as e:
        print(f"ERROR: cannot parse {args.config}: {e}", file=sys.stderr)
        return 2

    errs = validate_policy(cfg, patch)
    if errs:
        print("POLICY VALIDATION FAILED:", file=sys.stderr)
        for e in errs:
            print(" -", e, file=sys.stderr)
        return 3

    merged = deep_merge(cfg, patch)
    rows = changed_paths(cfg, merged)
    print(f"target: {args.config}")
    print(f"patch : {args.patch}")
    print(f"changes: {len(rows)} (secret values masked)")
    for p, old, new in rows:
        print(f"  {p}: {old!r} -> {new!r}")

    text = json.dumps(merged, ensure_ascii=False, indent=2) + "\n"
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            f.write(text)
        print(f"wrote merged config to {args.out}")
        return 0
    if not args.apply:
        print("dry-run only; pass --apply (after owner authorisation) to write")
        return 0

    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = f"{args.config}.bak.{stamp}"
    shutil.copy2(args.config, backup)
    tmp = f"{args.config}.tmp.{stamp}"
    with open(tmp, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, args.config)
    print(f"applied; backup: {backup}")
    print("NOTE: JSONC comments in the target are normalised away by this writer.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
