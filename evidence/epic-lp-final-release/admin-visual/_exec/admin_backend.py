#!/usr/bin/env python3
"""Serve the F6 admin visual stand with real seeded shop state."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from admin_stack import (  # noqa: E402
    build_admin_app, seed_admin_state, CHAT_ID, OWNER_ID, MEMBER_ID,
    TARGET_ID,
)
import server_stack as ss  # noqa: E402


async def main_async(args) -> None:
    import uvicorn
    app, ex = await build_admin_app(Path(args.root))
    seeded = await seed_admin_state(ex)
    meta = {
        "candidate": os.environ.get("EXECUTOR_CANDIDATE", ""),
        "candidate_tree": os.environ.get("EXECUTOR_TREE", ""),
        "chat_id": CHAT_ID, "owner_id": OWNER_ID,
        "member_id": MEMBER_ID, "target_id": TARGET_ID,
        "init_data_owner": ss.make_init_data(OWNER_ID),
        "init_data_member": ss.make_init_data(MEMBER_ID),
        "seeded": seeded, "test_bot_token_is_isolated": True,
    }
    (Path(args.root) / "admin_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")
    print(f"F6_READY http://127.0.0.1:{args.port}", flush=True)
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8832)
    ap.add_argument("--root", required=True)
    args = ap.parse_args()
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
