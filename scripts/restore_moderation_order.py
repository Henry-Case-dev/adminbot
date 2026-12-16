#!/usr/bin/env python3
"""Restore one existing approved moderation order (operator/CLI entry point).

Usage (run on the target host with the real DB; identifiers are provided only
at invocation time and are never embedded in product code):

    python scripts/restore_moderation_order.py --order-id <order_id> [--dry-run]

The action is idempotent and audited: failed/cancelled history is preserved,
no new order/vote/charge/ballot is created, an already-applied Telegram ban is
reconciled without a second ban call, otherwise the normal executor applies it
or creates a durable deferred obligation, and one truthful clarification is
sent through the existing Telegram/ledger seam.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

if __package__ in (None, ""):
    # Allow `python scripts/restore_moderation_order.py ...` from the repo
    # root; the module-mode invocation additionally works unchanged.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from aiogram import Bot

from config.settings import settings
from services import shop_grants
from services.database import DatabaseService
from services.moderation_restoration import restore_approved_moderation_order
from services.shop_catalog import MappingSettings, ShopCatalog
from services.shop_orders import OrderService
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import ActionGrantsVotePort, ShopVoteLifecycle
from services.shop_votes import ShopVoteStore

logger = logging.getLogger("restore_moderation_order")


async def _run(args) -> int:
    db_path = args.db or settings.DB_PATH
    token = args.token or settings.API_TOKEN
    if not token:
        # Even a dry run must prove the current Telegram state through the
        # real read-only getChatMember call; a sentinel bot would report
        # membership_unverified instead of a useful plan.
        print(json.dumps({"ok": False, "reason": "bot_token_missing"},
                         ensure_ascii=False))
        return 2
    db = DatabaseService(db_path)
    store = None
    vote_store = None
    bot = None
    try:
        if args.dry_run:
            # Strict read-only path: URI mode=ro + query_only, no DDL, WAL,
            # seed INSERT or commit.  The constructors must not call
            # ensure_schema.
            await db.initialize_readonly()
            store = SQLiteShopStore(db_path, read_only=True)
            vote_store = ShopVoteStore(db_path, read_only=True)
        else:
            await db.initialize()
            shop_grants.install_shop_capabilities()
            store = SQLiteShopStore(db_path)
            vote_store = ShopVoteStore(db_path)
        bot = Bot(token)
        catalog = ShopCatalog(settings=MappingSettings({}))
        orders = OrderService(store, catalog)
        lifecycle = ShopVoteLifecycle(
            store=vote_store, orders=orders, bot=bot,
            grants=ActionGrantsVotePort(db), db=db)
        result = await restore_approved_moderation_order(
            lifecycle, args.order_id, actor_source="cli_restore",
            dry_run=bool(args.dry_run),
            send_clarification=not bool(args.no_clarification))
        print(json.dumps(result.as_dict(), ensure_ascii=False, sort_keys=True))
        return 0 if result.ok else 1
    finally:
        if vote_store is not None:
            try:
                vote_store.close()
            except Exception:
                pass
        if store is not None:
            try:
                store.close()
            except Exception:
                pass
        try:
            await db.close()
        except Exception:
            pass
        if bot is not None:
            try:
                await bot.session.close()
            except Exception:
                pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--order-id", required=True)
    parser.add_argument("--db", default="")
    parser.add_argument("--token", default="")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-clarification", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    try:
        return asyncio.run(_run(args))
    except Exception as exc:      # noqa: BLE001 — operator gets typed failure
        logger.warning("restore failed", exc_info=True)
        print(json.dumps({"ok": False,
                          "reason": f"error:{exc.__class__.__name__}"},
                         ensure_ascii=False))
        return 2


if __name__ == "__main__":
    sys.exit(main())
