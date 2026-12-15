#!/usr/bin/env python3
"""Isolated local served Web/Mini App stand for independent visual evidence
for SHOP-UNIVERSAL-SCOPE-01 F1 follow-up visual re-verification (non-authoring executor; candidate 91b0a412).

Reuses the committed `evidence/epic-lp-final-release/rendered/_exec/server_stack.py`
from this candidate worktree (real FastAPI app, templates, app.js, shop
routers, catalog/order/ledger stores). Only external boundaries are simulated
and labelled: Telegram Bot API/Stars/effect queue/grants, external
chat_params storage (in-memory through the canonical
`services.chat_params.set_chat_params` seam), external L1 intent model, and
the bot_settings global config store (`IsolatedCache`).
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def catalog_values() -> dict:
    return {
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "fixed",
        "shop.products.personality.price_xtr": 200,
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 500,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.tiers": [
            {"tier_id": "s1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 111},
        ],
        "shop.products.personality_vote.enabled": False,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.avatar.enabled": True,
        "shop.products.avatar.pricing_mode": "fixed",
        "shop.products.avatar.price_xtr": 150,
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": 750,
        "billing.image_stars_enabled": True,
        "billing.image_paid_pack_size": 5,
        "billing.image_pack_price_xtr": 750,
        "shop.votes.poll_seconds": 600,
    }


class InMemoryChatParamsCache:
    """External chat_params storage boundary (no PostgreSQL in this stand)."""

    def __init__(self) -> None:
        self.docs: dict[int, dict] = {}
        self.updated: dict[int, str] = {}
        self._counter = 0

    def _root(self, chat_id: int) -> dict:
        return copy.deepcopy(self.docs.get(int(chat_id), {"overrides": {}}))

    def _stamp(self) -> str:
        self._counter += 1
        return (datetime.now(timezone.utc).isoformat()
                + f"-{self._counter:04d}")

    async def get_chat_params(self, chat_id):
        return self._root(chat_id)

    async def get_chat_params_full(self, chat_id):
        return self._root(chat_id), self.updated.get(int(chat_id))

    async def get_chat_params_full_checked(self, chat_id):
        return self._root(chat_id), self.updated.get(int(chat_id)), True

    async def invalidate_chat(self, chat_id):
        return None

    def peek_chat_params(self, chat_id):
        return self._root(chat_id)

    def write(self, chat_id, patch, *, expected_updated_at=None):
        from services.chat_params import ChatParamsConflict

        key = int(chat_id)
        current_updated = self.updated.get(key)
        if expected_updated_at is not None \
                and str(expected_updated_at) != str(current_updated or ""):
            raise ChatParamsConflict(key, current_updated)
        root = self._root(key)
        for ns in ("overrides", "gates", "keys", "perm_overrides"):
            if ns in patch and isinstance(patch[ns], dict):
                root[ns] = copy.deepcopy(patch[ns])
        for name, value in (patch or {}).items():
            if name not in ("overrides", "gates", "keys", "perm_overrides"):
                root[name] = copy.deepcopy(value)
        self.docs[key] = root
        self.updated[key] = self._stamp()
        return {"ok": True, "updated_at": self.updated[key]}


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
    from fastapi import Body  # noqa: E402

    server_stack.catalog_values = catalog_values
    app, state = await server_stack.build_app(root)
    cache = state.get("cache") if isinstance(state, dict) else None
    if cache is not None and not hasattr(cache, "get_all"):
        cache.get_all = lambda: dict(getattr(cache, "values", {}) or {})

    from services import chat_params as chat_params_mod
    chat_cache = InMemoryChatParamsCache()
    chat_params_mod.set_chat_params_cache(chat_cache)

    async def _fake_set_chat_params(chat_id, patch, *, changed_by=None,
                                    pg=None, expected_updated_at=None,
                                    **_kwargs):
        return chat_cache.write(
            chat_id, patch, expected_updated_at=expected_updated_at)

    chat_params_mod.set_chat_params = _fake_set_chat_params
    resolver = state["resolver"]

    async def _reader(chat_id):
        return await chat_cache.get_chat_params_full_checked(int(chat_id))

    resolver._reader = _reader
    state["params_cache"] = chat_cache

    class _StandIntentLLM:
        async def generate_background(self, messages, *, purpose, deadline,
                                      max_attempts):
            return server_stack.MODERATION_INTENT

    state["intake"]._llm = _StandIntentLLM()

    from services.shop_context import RestrictionState

    class _FreshRestrictionPort:
        async def remaining(self, **_kwargs):
            return RestrictionState(
                indefinite=False, remaining_seconds=0, revision=0)

    state["service"].context_provider._moderation_state_port = \
        _FreshRestrictionPort()

    @app.post("/__visual__/config")
    async def visual_config(body: dict = Body(default_factory=dict)):
        values = cache.values
        for key in body.get("delete") or []:
            values.pop(str(key), None)
        for key, value in (body.get("set") or {}).items():
            values[str(key)] = value
        await resolver.invalidate(None)
        return {"ok": True, "values": dict(values),
                "chat_overrides": copy.deepcopy(chat_cache.docs)}

    @app.get("/__visual__/state")
    async def visual_state():
        return {
            "ok": True,
            "candidate_head": state.get("head"),
            "values": dict(cache.values),
            "chat_overrides": copy.deepcopy(chat_cache.docs),
            "chat_updated_at": dict(chat_cache.updated),
        }

    def _git(*cmd: str) -> str:
        try:
            return subprocess.check_output(
                ["git", "-C", str(worktree), *cmd], text=True).strip()
        except Exception:  # noqa: BLE001
            return ""

    product_candidate = "91b0a412ed3d2770dcc5226f8896b3d53ada78e5"
    product_tree = _git("rev-parse", product_candidate + "^{tree}")
    ui_files = [
        "web/index.html", "web/app.js", "web/static/app.css",
        "web/shop.html", "web/api/shop.py", "services/task_scope.py",
        "services/shop_catalog.py", "services/shop_commercial_display.py",
        "services/shop_panel.py", "services/shop_moderation_intake.py",
        "services/universal_capabilities.py", "handlers/shop.py",
    ]
    ui_hashes = {}
    for rel in ui_files:
        try:
            ui_hashes[rel] = _git("rev-parse", product_candidate + ":" + rel)
        except Exception:  # noqa: BLE001
            ui_hashes[rel] = ""
    meta = {
        "surface": "local served Web/Mini App stand (real app code; external "
                   "Telegram/Stars/chat_params/L1-intent/bot_settings "
                   "simulated at the boundary); NOT official Telegram client",
        "not_official_client": True,
        "evidence_base_head": _git("rev-parse", "HEAD"),
        "evidence_base_tree": _git("rev-parse", "HEAD^{tree}"),
        "product_candidate": product_candidate,
        "product_candidate_tree": product_tree,
        "ui_file_blobs_at_candidate": ui_hashes,
        "worktree_head": _git("rev-parse", "HEAD"),
        "worktree_head_tree": _git("rev-parse", "HEAD^{tree}"),
        "head_commit": product_candidate,
        "head_tree": product_tree,
        "worktree": str(worktree),
        "port": int(args.port),
        "chat_id": server_stack.CHAT_ID,
        "owner_id": server_stack.OWNER_ID,
        "member_id": server_stack.OTHER_MEMBER,
        "target_id": server_stack.TARGET_ID,
        "init_data_owner": server_stack.make_init_data(
            server_stack.OWNER_ID),
        "init_data_member": server_stack.make_init_data(
            server_stack.OTHER_MEMBER),
        "catalog": catalog_values(),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    (root / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"SHOP_SCOPE_STAND_READY http://127.0.0.1:{args.port}", flush=True)
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--root", required=True)
    ap.add_argument("--port", default=47981, type=int)
    args = ap.parse_args()
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
