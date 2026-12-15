#!/usr/bin/env python3
"""Isolated local served Web/Mini App stand for EPIC-LP-RELEASE-350 visual evidence.

Release candidate 960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d (code candidate
8046e01ad2fad570649790e4c6afbca259930318, tree 4fb3ff72...).

Reuses the committed evidence stand
``evidence/epic-lp-final-release/rendered/_exec/server_stack.py`` from the
exact candidate worktree: real ``web.app.create_app``, real shop routers, real
``ShopPaymentService`` / ``ShopModerationIntake`` / ``OrderService`` / SQLite
stores / real template and ``app.js``.  Only external boundaries are simulated
in this process and labelled in evidence:

* Telegram Bot API / membership / Stars result / effect queue & grants;
* external ``chat_params`` storage (in-memory root per chat, writes through
  the canonical ``services.chat_params.set_chat_params`` seam);
* the external L1 intent model (deterministic fixture; a stand-only control
  endpoint selects the JSON intent the model boundary would return);
* external bot_settings/global config store (in-memory ``IsolatedCache``;
  a stand-only control endpoint exposes direct config mutation for the
  invalid/missing admin visual state).

No product file is modified.  The database lives under a throw-away run root.

Usage:
  python launch_stand.py --worktree <candidate> --root <dir> --port 47961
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
        "shop.products.image_generation.pack_size": 5,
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


class _StandIntentLLM:
    """Deterministic external model boundary for L1 intent parsing only."""

    def __init__(self, moderation_payload, vote_payload) -> None:
        self.moderation_payload = moderation_payload
        self.vote_payload = vote_payload
        self.calls: list[str] = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        text = " ".join(
            str(m.get("content", "")) if isinstance(m, dict) else str(m)
            for m in (messages or []))
        self.calls.append(text[:200])
        if "личн" in text.lower() and "предлож" in text.lower():
            return self.vote_payload
        return self.moderation_payload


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

    # ── External chat_params storage boundary (in-memory) ────────────────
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

    # ── Deterministic model boundary for L1 intent ───────────────────────
    intent_llm = _StandIntentLLM(
        moderation_payload=server_stack.MODERATION_INTENT,
        vote_payload=server_stack.VOTE_INTENT,
    )
    state["intake"]._llm = intent_llm
    state["intent_llm"] = intent_llm

    # ── External Telegram moderation-restriction state boundary ──────────
    # The synthetic target has no active Telegram restriction in this stand;
    # free-upto pricing therefore evaluates from remaining=0 (same contract
    # the product's own tests use for a fresh target).
    from services.shop_context import RestrictionState

    class _FreshRestrictionPort:
        async def remaining(self, **_kwargs):
            return RestrictionState(
                indefinite=False, remaining_seconds=0, revision=0)

    state["service"].context_provider._moderation_state_port = \
        _FreshRestrictionPort()

    # ── Stand-only control endpoints (not product routes) ────────────────
    @app.post("/__visual__/intent")
    async def visual_intent(body: dict = Body(default_factory=dict)):
        payload = body.get("payload")
        if isinstance(payload, (dict, list)):
            intent_llm.moderation_payload = json.dumps(
                payload, ensure_ascii=False)
        elif isinstance(payload, str):
            intent_llm.moderation_payload = payload
        else:
            intent_llm.moderation_payload = server_stack.MODERATION_INTENT
        return {"ok": True,
                "moderation_payload": intent_llm.moderation_payload,
                "vote_payload": intent_llm.vote_payload}

    @app.post("/__visual__/config")
    async def visual_config(body: dict = Body(default_factory=dict)):
        values = cache.values
        for key in body.get("delete") or []:
            values.pop(str(key), None)
        for key, value in (body.get("set") or {}).items():
            values[str(key)] = value
        # Invalidate resolver scopes like a config change would.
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
            "intent_calls": len(intent_llm.calls),
        }

    def _git(*cmd: str) -> str:
        try:
            return subprocess.check_output(
                ["git", "-C", str(worktree), *cmd], text=True).strip()
        except Exception:  # noqa: BLE001
            return ""

    meta = {
        "surface": "local served Web/Mini App stand (real app code; "
                   "external Telegram/Stars/chat_params/L1-intent/bot_settings "
                   "simulated at the boundary)",
        "not_official_client": True,
        "release_candidate": "960994a0fb644d9ddc4b6ac8933ccc6e446f7f2d",
        "release_candidate_tree":
            "c885277d53b03e629f66026a45f2de7ae50046b2",
        "product_candidate":
            "8046e01ad2fad570649790e4c6afbca259930318",
        "product_candidate_tree":
            "4fb3ff7243f0623f17539c45dd32cf70ed1d3d28",
        "head_commit": _git("rev-parse", "HEAD"),
        "head_tree": _git("rev-parse", "HEAD^{tree}"),
        "worktree": str(worktree),
        "port": int(args.port),
        "chat_id": server_stack.CHAT_ID,
        "owner_id": server_stack.OWNER_ID,
        "member_id": server_stack.OTHER_MEMBER,
        "member_init_id": server_stack.OTHER_MEMBER,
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
    print(f"EPIC_LP_350_VISUAL_STAND_READY http://127.0.0.1:{args.port}", flush=True)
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
