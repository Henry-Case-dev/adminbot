#!/usr/bin/env python3
"""Rendered-check server for the SHOP-EXEC-AVATAR-01 corrective candidate.

Reuses the existing isolated stand (real ``web.app.create_app``, real
``ShopPaymentService``/``OrderService``/SQLite stores, fake Telegram/Stars
boundary) and adds the *production* avatar purchase wiring that the candidate
now requires at the web boundary:

* ``AvatarPurchaseService.preflight_order`` (post-quote baseline/media check);
* ``AvatarPurchaseService.validate_target`` (pre-draft media resolution).

Only the Telegram profile port and invoice transport are faked.  The avatar
session/asset stores and the web/API code are real.  One unfinished ``quoted``
avatar order is seeded so the rendered purchases/active tabs can be checked
against real state.

No product file is modified by this script; the seeded row lives in a
throw-away SQLite DB under ``--root``.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKTREE = Path("/scratch/worktrees/b09e23f3a1543f6e/"
                "EPIC-LIVING-PERSONALITY-2ef6a0d1792c-659721a2")
STAND = WORKTREE / "evidence/epic-lp-final-release/rendered/_exec"
sys.path.insert(0, str(STAND))
sys.path.insert(0, str(WORKTREE))

import server_stack  # noqa: E402

BASELINE = HERE.parent / "fixtures" / "avatar.png"


class _StaticProfile:
    """Telegram profile boundary: a fixed baseline, no real setMyProfilePhoto."""

    def __init__(self, content: bytes) -> None:
        self.content = content

    async def current_photo(self, *, with_bytes: bool = True):
        from services.shop_avatar import ProfilePhoto

        return ProfilePhoto(
            file_unique_id="exec-base", file_id="fid:exec-base",
            content=(self.content if with_bytes else b""), mime="image/png")

    async def set_photo(self, content, mime):      # pragma: no cover - effect
        return True

    async def remove_photo(self):                  # pragma: no cover - effect
        return True


async def main_async(args) -> None:
    import uvicorn
    from services.shop_avatar import AvatarAssetStore, SQLiteAvatarStore
    from services.shop_avatar_effect import AvatarPurchaseService
    from services.shop_catalog import OfferContext, ProductKey, ViewerContext

    root = Path(args.root)
    app, _executor = await server_stack.build_app(root)
    exec_state = app.state.executor
    service = exec_state["service"]

    avatar_store = SQLiteAvatarStore(str(root / "avatar-web.db"))
    avatar_store.ensure_schema()
    purchase = AvatarPurchaseService(
        shop=service, store=avatar_store, assets=AvatarAssetStore(),
        profile=_StaticProfile(BASELINE.read_bytes()))
    service.set_checkout_preflight(purchase.preflight_order)
    service.set_checkout_target_validator(purchase.validate_target)
    # Production wiring parity: the same product owner releases an
    # unconfirmed invoice/free checkout (avatar slot + source/baseline).
    service.set_checkout_abort(purchase.abandon_checkout)

    # Real order state setup (isolated DB): an unfinished quote must not be
    # shown as a purchase nor counted as an active action.
    orders = service.orders
    draft = orders.create_draft(
        buyer_user_id=server_stack.MEMBER_ID,
        product_key=ProductKey.AVATAR,
        chat_id=server_stack.CHAT_ID,
        now=datetime(2026, 12, 13, 9, 1, tzinfo=timezone.utc))
    orders.freeze_quote(
        draft.order_id,
        context=OfferContext(
            chat_id=server_stack.CHAT_ID,
            viewer=ViewerContext(user_id=server_stack.MEMBER_ID)),
        expected_version=draft.version,
        idempotency_key=f"exec-quote:{draft.order_id}",
        duration_seconds=3600,
        now=datetime(2026, 12, 13, 9, 1, tzinfo=timezone.utc))

    meta = {
        "chat_id": server_stack.CHAT_ID,
        "owner_id": server_stack.OWNER_ID,
        "member_id": server_stack.MEMBER_ID,
        "seeded_quoted_order_id": draft.order_id,
        "init_data_owner": server_stack.make_init_data(
            server_stack.OWNER_ID),
        "init_data_member": server_stack.make_init_data(
            server_stack.MEMBER_ID),
        "avatar_wiring": ("real preflight + pre-draft target validator "
                             "+ checkout abort seam"),
    }
    (root / "executor_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"EXECUTOR_READY http://127.0.0.1:{args.port}", flush=True)
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", default=8853, type=int)
    ap.add_argument("--root", required=True)
    args = ap.parse_args()
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
