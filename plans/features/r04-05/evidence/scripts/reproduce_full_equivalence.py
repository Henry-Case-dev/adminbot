#!/usr/bin/env python3
"""Reproduce read-only full-map payload equivalence for R04-05.

Builds the default/full cognitive-map payload with the candidate module and
with a base source module on the same SQLite DB opened ``mode=ro`` (no writes),
normalizes only the volatile ``generated_at`` field, and compares canonical
JSON SHA-256. No chat text/secrets are printed.

Example (host with DB; chat id via env, never committed):
  R0405_EQUIV_DB=/var/www/admin_bot/local_database.db \
  R0405_EQUIV_CHAT_ID='<test chat id>' \
  venv/bin/python plans/features/r04-05/evidence/scripts/reproduce_full_equivalence.py \
    --write /tmp/equivalence.json

By default the base source is read from ``git show <base-ref>:web/api/cognitive_map.py``;
``--base-module-file`` can point to a deployed copy instead. The comparison is
same-time, so it remains valid while live chat data changes.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_BASE_REF = "a93e29ecc123f7a3f92d21eadfc74debe1092e66"


def _normalized_sha(payload: dict) -> str:
    normalized = json.loads(json.dumps(payload, ensure_ascii=False))
    normalized["generated_at"] = 0
    body = json.dumps(normalized, ensure_ascii=False, separators=(",", ":"),
                      sort_keys=True).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


async def _open_ro(db_path: Path):
    import aiosqlite
    from services.database import DatabaseService
    uri = db_path.resolve().as_uri() + "?mode=ro"
    conn = await aiosqlite.connect(uri, uri=True)
    conn.row_factory = aiosqlite.Row
    db = object.__new__(DatabaseService)
    db.db = conn
    db.db_path = str(db_path)
    return db, conn


def _load_base_module(base_ref: str, base_file: str) -> types.ModuleType:
    if base_file:
        source = Path(base_file).read_text(encoding="utf-8")
        label = base_file
    else:
        source = subprocess.check_output(
            ["git", "show", f"{base_ref}:web/api/cognitive_map.py"],
            cwd=str(ROOT), text=True)
        label = f"{base_ref}:web/api/cognitive_map.py"
    module = types.ModuleType("web.api.cognitive_map_base")
    module.__package__ = "web.api"
    module.__file__ = label
    exec(compile(source, label, "exec"), module.__dict__)
    return module


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=os.environ.get("R0405_EQUIV_DB", ""))
    parser.add_argument("--chat-id",
                        default=os.environ.get("R0405_EQUIV_CHAT_ID", ""))
    parser.add_argument("--base-ref", default=DEFAULT_BASE_REF)
    parser.add_argument("--base-module-file", default="")
    parser.add_argument("--expected", default="")
    parser.add_argument("--write", default="")
    args = parser.parse_args()
    if not args.db:
        parser.error("--db or R0405_EQUIV_DB is required")
    db_path = Path(args.db)
    if not db_path.exists():
        parser.error(f"database not found: {db_path}")
    chat = int(args.chat_id) if str(args.chat_id).strip() else None
    from web.api import cognitive_map as cm
    base_cm = _load_base_module(args.base_ref, args.base_module_file)

    result = {
        "checked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "script": "plans/features/r04-05/evidence/scripts/reproduce_full_equivalence.py",
        "db": str(db_path),
        "chat_scope": "redacted" if chat is not None else "none",
        "base_ref": args.base_ref,
        "base_source": args.base_module_file or
        f"{args.base_ref}:web/api/cognitive_map.py",
        "normalization": "generated_at=0; sort_keys=True; compact JSON",
        "scopes": {},
    }
    expected = {}
    if args.expected:
        expected_path = Path(args.expected)
        if expected_path.exists():
            expected = json.loads(expected_path.read_text(encoding="utf-8"))
    expected_before = expected.get("before") or {}
    scopes = [("global", None)]
    if chat is not None:
        scopes.append(("chat", chat))
    db, conn = await _open_ro(db_path)
    try:
        for scope, scope_chat in scopes:
            base_payload = await base_cm.build_cognitive_map(db, scope_chat)
            cur_payload = await cm.build_cognitive_map(db, scope_chat,
                                                       detail="full")
            body = json.dumps(cur_payload, ensure_ascii=False,
                              separators=(",", ":"))
            entry = {
                "base": {
                    "sha256": _normalized_sha(base_payload),
                    "nodes": len(base_payload.get("nodes") or []),
                    "edges": len(base_payload.get("edges") or []),
                    "state": base_payload.get("state"),
                },
                "current": {
                    "sha256": _normalized_sha(cur_payload),
                    "nodes": len(cur_payload.get("nodes") or []),
                    "edges": len(cur_payload.get("edges") or []),
                    "state": cur_payload.get("state"),
                    "has_detail": "detail" in cur_payload,
                    "bytes": len(body.encode("utf-8")),
                },
            }
            if expected_before.get(scope):
                entry["expected_before_sha256"] = \
                    expected_before[scope].get("sha256")
            result["scopes"][scope] = entry
    finally:
        await conn.close()
    result["equal"] = {
        scope: bool(entry["base"]["sha256"] == entry["current"]["sha256"])
        and not entry["current"]["has_detail"]
        for scope, entry in result["scopes"].items()
    }
    if expected_before:
        result["expected_equal"] = {
            scope: bool(entry["current"]["sha256"]
                        == (expected_before.get(scope) or {}).get("sha256"))
            for scope, entry in result["scopes"].items()
        }
    result["all_equal"] = bool(result["equal"]) and all(
        result["equal"].values())
    text = json.dumps(result, ensure_ascii=False, indent=2)
    if args.write:
        Path(args.write).write_text(text + "\n", encoding="utf-8")
    print(text)
    sys.exit(0 if result["all_equal"] else 1)


if __name__ == "__main__":
    asyncio.run(main())
