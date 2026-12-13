#!/usr/bin/env python3
"""Serve the frozen candidate's real web/Mini App for executor acceptance.

Usage:
  python real_backend.py --port 8831 --root /scratch/temp/.../backend
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import server_stack  # noqa: E402  (sets the isolated API token)


async def main_async(args) -> None:
    import uvicorn

    app, executor = await server_stack.build_app(Path(args.root))
    state_path = Path(args.root) / "executor_meta.json"
    state_path.write_text(json.dumps({
        "candidate_head": os.environ.get("EXECUTOR_CANDIDATE", ""),
        "candidate_tree": os.environ.get("EXECUTOR_TREE", ""),
        "chat_id": server_stack.CHAT_ID,
        "owner_id": server_stack.OWNER_ID,
        "member_id": server_stack.MEMBER_ID,
        "target_id": server_stack.TARGET_ID,
        "test_bot_token_is_isolated": True,
        "init_data_owner": server_stack.make_init_data(
            server_stack.OWNER_ID),
        "init_data_member": server_stack.make_init_data(
            server_stack.MEMBER_ID),
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"EXECUTOR_READY http://127.0.0.1:{args.port}", flush=True)
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    await server.serve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8831)
    ap.add_argument("--root", required=True)
    args = ap.parse_args()
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
