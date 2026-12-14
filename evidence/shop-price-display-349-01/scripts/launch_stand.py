#!/usr/bin/env python3
"""Isolated local Web/Mini App stand for SHOP-PRICE-DISPLAY-349-01 visuals.

Reuses the committed evidence stand
``evidence/epic-lp-final-release/rendered/_exec/server_stack.py``: real
``web.app.create_app``, real shop routers, real ``ShopPaymentService`` /
``ShopModerationIntake`` / ``OrderService`` / SQLite stores.  Only external
boundaries (Telegram bot/membership, Stars, effect queue/grants, chat_params
storage) are simulated.  The catalog values are synthetic test values for
this evidence run (not product defaults); every value is returned by the real
scoped catalog and rendered by the real web template/app.js.

Usage:
  python launch_stand.py --worktree <candidate> --root <dir> --port 47961
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


def catalog_values() -> dict:
    return {
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "p1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 200},
            {"tier_id": "p2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 500},
        ],
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 500,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.tiers": [
            {"tier_id": "s1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 111},
            {"tier_id": "s2", "name": "День", "duration_seconds": 86400,
             "price_xtr": 555},
            {"tier_id": "s3", "name": "Неделя", "duration_seconds": 604800,
             "price_xtr": 777},
            {"tier_id": "s4", "name": "Бессрочно", "indefinite": True,
             "price_xtr": 3333},
        ],
        "shop.moderation.actions.mute.pricing_mode": "free_upto",
        "shop.moderation.actions.mute.free_upto_seconds": 86400,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
        "shop.moderation.actions.media_restrict.free_upto_seconds": 259200,
        "shop.moderation.actions.unmute.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 321,
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.delete_message.enabled": False,
        "shop.moderation.actions.delete_message.price_xtr": 0,
        "shop.products.personality_vote.enabled": False,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.avatar.enabled": True,
        "shop.products.avatar.pricing_mode": "tiers",
        "shop.products.avatar.tiers": [
            {"tier_id": "a1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 150},
            {"tier_id": "a2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 350},
        ],
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "billing.image_stars_enabled": True,
        "billing.image_paid_pack_size": 5,
        "billing.image_pack_price_xtr": 750,
        "shop.votes.poll_seconds": 600,
    }


async def main_async(args) -> None:
    worktree = Path(args.worktree).resolve()
    stand = worktree / "evidence/epic-lp-final-release/rendered/_exec"
    for path in (str(stand), str(worktree)):
        if path not in sys.path:
            sys.path.insert(0, path)
    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    os.environ["IMAGE_ARTIFACT_DIR"] = str(root / "image_artifacts")

    import server_stack  # noqa: E402
    import uvicorn  # noqa: E402

    server_stack.catalog_values = catalog_values
    app, state = await server_stack.build_app(root)
    cache = state.get("cache") if isinstance(state, dict) else None
    if cache is not None and not hasattr(cache, "get_all"):
        cache.get_all = lambda: dict(getattr(cache, "values", {}) or {})
    meta = {
        "candidate": __import__("subprocess").check_output(
            ["git", "-C", str(worktree), "rev-parse", "HEAD"], text=True).strip(),
        "worktree": str(worktree),
        "port": int(args.port),
        "chat_id": server_stack.CHAT_ID,
        "owner_id": server_stack.OWNER_ID,
        "member_id": server_stack.MEMBER_ID,
        "init_data_owner": server_stack.make_init_data(server_stack.OWNER_ID),
        "init_data_member": server_stack.make_init_data(
            server_stack.OTHER_MEMBER),
        "catalog": catalog_values(),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "stand_kind": "local served Web/Mini App stand (real app code; "
                      "external Telegram/Stars/chat_params simulated)",
    }
    (root / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"SHOP_PRICE_STAND_READY http://127.0.0.1:{args.port}", flush=True)
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--port", default=47961, type=int)
    args = ap.parse_args()
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
