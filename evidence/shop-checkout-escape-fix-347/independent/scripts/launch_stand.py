#!/usr/bin/env python3
"""Isolated rendered web-shop stand for SHOP-EXACT70-WEB-BU-01 r347.

Evidence tooling only, non-authoring. It reuses the *committed* existing
project stand ``evidence/epic-lp-final-release/rendered/_exec/server_stack.py``
of the exact candidate worktree (real ``web.app.create_app``, real shop
routers, real ``ShopPaymentService`` / ``OrderService`` / ``SQLiteShopStore``
etc.).  Only the external Telegram/Stars boundary is simulated.

The candidate is checked exactly as checked out (no product file modified).
All state lives under ``--root`` (throw-away SQLite DBs / artifacts).

Usage:
  python scripts/launch_stand.py --worktree <candidate> --root <dir> --port 47951
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASELINE = HERE.parent / "fixtures" / "avatar.png"


class _StaticProfile:
    """Telegram profile boundary: fixed baseline, no real setMyProfilePhoto."""

    def __init__(self, content: bytes) -> None:
        self.content = content

    async def current_photo(self, *, with_bytes: bool = True):
        from services.shop_avatar import ProfilePhoto

        return ProfilePhoto(
            file_unique_id="exec-stand-base", file_id="fid:exec-stand-base",
            content=(self.content if with_bytes else b""), mime="image/png")

    async def set_photo(self, content, mime):      # pragma: no cover - effect
        return True

    async def remove_photo(self):                  # pragma: no cover - effect
        return True


def _git(worktree: Path, *args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(worktree), *args], text=True).strip()
    except Exception:
        return ""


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
    from services.shop_avatar import AvatarAssetStore, SQLiteAvatarStore  # noqa: E402
    from services.shop_avatar_effect import AvatarPurchaseService  # noqa: E402

    app, exec_state = await server_stack.build_app(root)
    service = exec_state["service"]
    database = exec_state["database"]

    # ── External settings-store boundary (isolated, in-memory) ───────────
    # The 2.58.347 admin save path persists a chat-scoped pricing unit through
    # the canonical chat_params store and re-reads it through the resolver.
    # This stand has no production PG; that *external storage* is simulated
    # here (real route validation/planning/CAS/re-read stays product code).
    # Also supply the ConfigCache.get_all() the owner key-status read expects.
    cache = exec_state["cache"]
    cache.get_all = lambda: dict(cache.values)
    store: dict[int, dict] = {}

    async def _chat_params_reader(chat_id: int):
        row = store.get(int(chat_id))
        if row is None:
            return {"overrides": {}}, None, True
        return {"overrides": dict(row["overrides"])}, row["updated_at"], True

    resolver = exec_state.get("resolver")
    if resolver is not None:
        resolver._reader = _chat_params_reader

    import services.chat_params as _chat_params  # noqa: E402

    async def _isolated_set_chat_params(chat_id, params, *,
                                        changed_by=None, pg=None,
                                        expected_updated_at=None,
                                        ensure_profile=False, dm=False):
        key = int(chat_id)
        row = store.get(key)
        if expected_updated_at is not None:
            current = row["updated_at"] if row else None
            if current != expected_updated_at:
                raise _chat_params.ChatParamsConflict(key, current)
        overrides = dict((row or {}).get("overrides") or {})
        incoming = dict((params or {}).get("overrides") or {})
        overrides.update(incoming)
        store[key] = {
            "overrides": overrides,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        return {"overrides": overrides, "updated_at": store[key]["updated_at"]}

    _chat_params.set_chat_params = _isolated_set_chat_params

    avatar_store = SQLiteAvatarStore(str(root / "avatar-web.db"))
    avatar_store.ensure_schema()
    import services.image_generation as _image_generation  # noqa: E402

    asset_dir = _image_generation.artifact_dir() / "avatars"
    purchase = AvatarPurchaseService(
        shop=service, store=avatar_store, assets=AvatarAssetStore(),
        profile=_StaticProfile(BASELINE.read_bytes()))
    service.set_checkout_preflight(purchase.preflight_order)
    if hasattr(service, "set_checkout_target_validator"):
        service.set_checkout_target_validator(purchase.validate_target)
    if hasattr(service, "set_checkout_abort"):
        service.set_checkout_abort(purchase.abandon_checkout)

    # Independent oracle: the stand's own identity directory (external fact).
    membership = {}
    for uid in (server_stack.OWNER_ID, server_stack.MEMBER_ID,
                server_stack.TARGET_ID, server_stack.OTHER_MEMBER):
        row = None
        try:
            cur = await database.db.execute(
                "SELECT chat_id, user_id, status, is_member "
                "FROM tg_chat_membership WHERE chat_id=? AND user_id=?",
                (server_stack.CHAT_ID, int(uid)))
            row = await cur.fetchone()
            await cur.close()
        except Exception as exc:      # noqa: BLE001 - evidence only
            row = ("error", type(exc).__name__)
        membership[str(uid)] = None if row is None else list(row)

    meta = {
        "candidate": _git(worktree, "rev-parse", "HEAD"),
        "candidate_tree": _git(worktree, "rev-parse", "HEAD^{tree}"),
        "fix_commit": "ec74be9dba162c6e4adab0d2d8b2d309e8238bbd",
        "fix_tree": _git(worktree, "rev-parse",
                         "ec74be9dba162c6e4adab0d2d8b2d309e8238bbd^{tree}"),
        "base_commit": "e190000bc0ab459788bec7780d1e787c75f63ad5",
        "base_tree": _git(worktree, "rev-parse",
                          "e190000bc0ab459788bec7780d1e787c75f63ad5^{tree}"),
        "subject": _git(worktree, "log", "-1", "--format=%s"),
        "dirty": _git(worktree, "status", "--porcelain"),
        "app_version": __import__(
            "config.settings", fromlist=["APP_VERSION"]).APP_VERSION,
        "chat_id": server_stack.CHAT_ID,
        "owner_id": server_stack.OWNER_ID,
        "member_id": server_stack.MEMBER_ID,
        "member_identity": server_stack.OTHER_MEMBER,
        "member2_identity": server_stack.TARGET_ID,
        "init_data_owner": server_stack.make_init_data(server_stack.OWNER_ID),
        "init_data_member": server_stack.make_init_data(
            server_stack.OTHER_MEMBER),
        "init_data_member2": server_stack.make_init_data(
            server_stack.TARGET_ID),
        "init_data_member_fixture_7001": server_stack.make_init_data(
            server_stack.MEMBER_ID),
        "membership": membership,
        "avatar_asset_dir": str(asset_dir),
        "image_artifact_dir_env": os.environ.get("IMAGE_ARTIFACT_DIR", ""),
        "avatar_wiring": ("real preflight"
                          + (" + pre-draft target validator" if hasattr(
                              service, "set_checkout_target_validator") else "")
                          + (" + checkout abort" if hasattr(
                              service, "set_checkout_abort") else "")),
        "catalog": {
            "personality": "tiers 10/25/50 XTR",
            "avatar": "tiers 5/15 XTR",
            "task": "free",
            "moderation": "tiers 25/100 XTR",
            "personality_vote": "fixed 25 XTR",
            "image_generation": "pack 5 / 100 XTR",
        },
        "port": int(args.port),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    (root / "executor_meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"EXECUTOR_READY http://127.0.0.1:{args.port}", flush=True)
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--port", default=47951, type=int)
    args = ap.parse_args()
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
