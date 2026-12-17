#!/usr/bin/env python3
"""Isolated local Web/Mini App stand for SHOP-UNIVERSAL-PARAMS-01 visual checks.

Reuses the committed executor bootstrap
``evidence/epic-lp-final-release/rendered/_exec/server_stack.py`` from the
evaluated worktree (real FastAPI app, templates, app.js/app.css, routers,
shop services and SQLite stores).  Only external boundaries are simulated and
labelled in ``meta.json``:

* Telegram Bot API / Stars / effect queue / grants / L1-intent model;
* external ``chat_params`` storage (in-memory through the canonical
  ``services.chat_params`` seam);
* external ``bot_settings`` global store (``IsolatedCache`` seeded from the
  real parameter catalog and Settings defaults, mirroring the production
  ``pg_db._seed_settings_into`` behaviour).

Re-verification package for SHOP-UNIVERSAL-PARAMS-01 candidate
``6a361b5a7af315ca217dd63d2ce9698789f29a47`` (tree ``ae5bfbdd``).

The executor bootstrap's original ``/api/config`` empty-shell shim is removed
so the real ``GET /api/config`` handler runs against the isolated catalog
snapshot.  Stand-only ``/__visual__/*`` routes are evidence tooling; they call
real product read/write paths (``ToolRouter.dispatch('set_parameter')``,
``obligations_admin.list_obligations``, ``current_state``) and never replace
product logic.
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
    from fastapi import Body, Request  # noqa: E402
    from fastapi.responses import HTMLResponse, JSONResponse  # noqa: E402
    from starlette.middleware.base import BaseHTTPMiddleware  # noqa: E402

    app, state = await server_stack.build_app(root)

    # The shared bootstrap replaces GET /api/config with an empty shell for
    # shop-only checks.  This run needs the real settings response, so remove
    # only that shim middleware and re-add the access-directory shim below.
    kept = []
    for middleware in app.user_middleware:
        dispatch = None
        try:
            dispatch = (middleware.kwargs or {}).get("dispatch")
        except Exception:
            dispatch = None
        code = getattr(dispatch, "__code__", None)
        if code is not None and code.co_name == "_executor_boot_shim":
            continue
        kept.append(middleware)
    app.user_middleware[:] = kept
    app.middleware_stack = None

    cache = state["cache"]
    # Real seeded role permissions from pg_db.DEFAULT_ROLES (global admin
    # wildcard, ordinary user empty, moderator limited).
    cache.roles = lambda: {
        "admin": {"permissions": {"wildcard": True}, "is_custom": False,
                  "role_type": "global_admin"},
        "moderator": {
            "permissions": {
                "sections": ["limits"],
                "actions": ["control.restart", "control.stop",
                            "control.start"]},
            "is_custom": False, "role_type": "moderator"},
        "user": {"permissions": {}, "is_custom": False,
                 "role_type": "user"},
    }
    cache.get_role = (lambda uid: "admin"
                      if int(uid) == server_stack.OWNER_ID else "user")
    cache.get_permissions = lambda role_name: cache._roles.get(role_name)
    cache.get_permissions_by_telegram_id = (
        lambda uid: cache._roles["admin"
                                 if int(uid) == server_stack.OWNER_ID
                                 else "user"])

    # Mirrors production starter bot_settings seeding (pg_db._seed_settings_into)
    # plus ConfigCache.get_all synthetic defaults; the catalog metadata
    # (title/description) itself comes from the real param_catalog.
    from services.param_catalog import REGISTRY  # noqa: E402
    from services import chat_params as chat_params_mod  # noqa: E402
    from config.settings import settings as product_settings  # noqa: E402
    from services.pg_db import (  # noqa: E402
        SEED_CATEGORIES, coerce_catalog_value, resolve_code_source)
    from services.config_cache import ConfigCache  # noqa: E402

    def build_settings_snapshot() -> dict:
        values = dict(cache.values)
        for spec in REGISTRY.values():
            if spec.category is None or spec.category not in SEED_CATEGORIES:
                continue
            if spec.pg_key in values:
                continue
            if spec.code_source is not None:
                try:
                    values[spec.pg_key] = resolve_code_source(
                        spec.code_source)
                except Exception:
                    pass
                continue
            if spec.settings_field is not None and not spec.secret:
                try:
                    values[spec.pg_key] = coerce_catalog_value(
                        spec, getattr(product_settings,
                                      spec.settings_field))
                except Exception:
                    pass
        return values

    cache._settings = build_settings_snapshot()
    cache.values = cache._settings
    cache._settings_updated_at = {}
    cache._synthetic_group_items = (
        ConfigCache._synthetic_group_items.__get__(cache, type(cache)))
    cache.get_all = lambda: ConfigCache.get_all(cache)
    cache.get_updated_at = lambda key: cache._settings_updated_at.get(key)
    cache.is_initialized = True
    cache.pg_available = True

    chat_cache = InMemoryChatParamsCache()
    chat_cache.docs[server_stack.CHAT_ID] = {
        "v": 1,
        "overrides": {
            "flags.download_enabled": True,
            "flags.summary_enabled": True,
            "flags.slavik_catchall_enabled": True,
        },
        "gates": {"permsoc": True},
        "keys": {},
        "perm_overrides": {},
        "meta": {},
    }
    chat_cache.updated[server_stack.CHAT_ID] = datetime.now(
        timezone.utc).isoformat()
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

    from services.shop_context import RestrictionState  # noqa: E402

    class _FreshRestrictionPort:
        async def remaining(self, **_kwargs):
            return RestrictionState(
                indefinite=False, remaining_seconds=0, revision=0)

    state["service"].context_provider._moderation_state_port = \
        _FreshRestrictionPort()

    # Real isolated SQLite database also backs the admin active-actions view.
    from services import action_grants as grants_mod  # noqa: E402
    grants_mod.set_control_db(state["database"])

    # Access-directory shim (same external-boundary shim as the shared stand).
    from services import chat_access  # noqa: E402
    TEST_BOT_TOKEN = server_stack.TEST_BOT_TOKEN
    CHAT_ID = server_stack.CHAT_ID

    class AccessShim(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next):
            path = request.url.path
            if path in ("/api/access/me", "/api/access/chats"):
                init_data = request.headers.get("x-telegram-init-data") or ""
                user_id = 0
                try:
                    from aiogram.utils.web_app import (
                        safe_parse_webapp_init_data)
                    parsed = safe_parse_webapp_init_data(
                        token=TEST_BOT_TOKEN, init_data=init_data)
                    user_id = int(parsed.user.id) if parsed.user else 0
                except Exception:
                    user_id = 0
                is_admin = bool(user_id and chat_access.is_admin_with_cache(
                    user_id, cache))
                payload = ({
                    "role_global": "global_admin" if is_admin else "user",
                    "role_chat": None,
                    "is_global_admin": is_admin,
                    "is_local_admin": False,
                    "rank": 4 if is_admin else 1,
                    "chats": [
                        {"chat_id": CHAT_ID,
                         "role": "global_admin" if is_admin else "member"},
                        {"chat_id": user_id, "role": "dm"},
                    ],
                } if path == "/api/access/me" else [{
                    "chat_id": CHAT_ID,
                    "title": "Тестовая (isolated params visual stand)",
                    "photo_file_id": None,
                    "is_active": True,
                    "access": "global_admin" if is_admin else "member",
                }, {
                    "chat_id": user_id,
                    "title": "Личные сообщения",
                    "photo_file_id": None,
                    "is_active": True,
                    "access": "dm",
                    "is_dm": True,
                }])
                return JSONResponse(payload)
            return await call_next(request)

    app.add_middleware(AccessShim)

    @app.post("/__visual__/config")
    async def visual_config(body: dict = Body(default_factory=dict)):
        for key in body.get("delete") or []:
            cache.values.pop(str(key), None)
        for key, value in (body.get("set") or {}).items():
            cache.values[str(key)] = value
        await resolver.invalidate(None)
        return {"ok": True, "values": dict(cache.values),
                "chat_overrides": copy.deepcopy(chat_cache.docs)}

    @app.get("/__visual__/state")
    async def visual_state():
        return {
            "ok": True,
            "values": dict(cache.values),
            "chat_overrides": copy.deepcopy(chat_cache.docs),
            "chat_updated_at": dict(chat_cache.updated),
        }

    @app.get("/__visual__/obligations")
    async def visual_obligations():
        import time as _time
        from services import obligations_admin as _oa
        from services import current_state as _cs

        db = state["database"]
        now = int(_time.time())
        entries, note = await _oa.list_obligations(
            db, chat_id=CHAT_ID, now=now)
        active, src = await _cs.read_active_obligations(
            db, chat_id=CHAT_ID, now=now)
        summary = await _cs.read_summary(
            db, chat_id=CHAT_ID, now=now, viewer_user_id=server_stack.OWNER_ID)
        history, hsrc = await _cs.read_obligation_history(
            db, chat_id=CHAT_ID, now=now)
        return {
            "ok": True,
            "now": now,
            "list_note": note,
            "entries": [e.as_payload() for e in entries],
            "active_source": src,
            "active": [a.as_dict() for a in active],
            "render_block": _cs.render_block(summary),
            "summary": summary.as_dict(),
            "history_source": hsrc,
            "history": history,
        }

    @app.post("/__visual__/seed_param_obligation")
    async def visual_seed_param_obligation(
            body: dict = Body(default_factory=dict)):
        import json as _json
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        from services import managed_directives as _md
        from services import task_scope as _ts
        from services.tool_router import ToolContext, ToolDeps, ToolRouter

        db = state["database"]
        args = dict(body.get("args") or {})
        user_id = int(body.get("user_id") or server_stack.MEMBER_ID)
        query = str(body.get("query") or "временная настройка")
        router = ToolRouter(ToolDeps(
            search=MagicMock(), memory=MagicMock(), db=db, llm=None))
        ctx = ToolContext(CHAT_ID, query, bot=state["bot"], user_id=user_id)
        directive_ctx = SimpleNamespace(
            directive_id="md_parent", order_id="order_parent",
            owner_user_id=user_id, chat_id=CHAT_ID, grant_id="",
            free_task=True, targets={"kind": "free_task"})
        attached = _ts.attach_directive_context(ctx, directive_ctx)
        out = await router.dispatch("set_parameter", args, ctx)
        parsed = _json.loads(out)
        details = None
        if parsed.get("directive_id"):
            directive = await _md.get_directive(db, parsed["directive_id"])
            if directive is not None:
                details = {
                    "directive_id": directive.directive_id,
                    "state": directive.state,
                    "targets": directive.targets,
                    "trigger": directive.trigger,
                    "expires_at": directive.expires_at,
                    "source_text": directive.source_text,
                }
        return {"attached": attached, "result": parsed,
                "directive": details}

    @app.get("/__visual__/telegram.html")
    async def visual_telegram_html():
        path = root / "telegram-render.html"
        if not path.exists():
            return HTMLResponse("no telegram render", status_code=404)
        return HTMLResponse(path.read_text(encoding="utf-8"))

    def _git(*cmd: str) -> str:
        try:
            return subprocess.check_output(
                ["git", "-C", str(worktree), *cmd], text=True).strip()
        except Exception:
            return ""

    candidate_commit = "6a361b5a7af315ca217dd63d2ce9698789f29a47"
    candidate_tree = "ae5bfbdd7efbfa93e8621c905f943b0c082c0e7a"
    base_commit = "696d182f13dce7a87554431ad029bcf3511f70ce"
    product_scope = ["services", "web", "handlers", "config", "scripts",
                     "tests"]
    product_diff = _git("diff", "--name-only", candidate_commit, "HEAD",
                        "--", *product_scope).splitlines()
    meta = {
        "surface": (
            "local served Web/Mini App stand (real app code; external "
            "Telegram/Stars/chat_params/bot_settings/L1-intent boundaries "
            "simulated; not official Telegram client)"),
        "not_official_client": True,
        "executed_head_commit": _git("rev-parse", "HEAD"),
        "executed_head_tree": _git("rev-parse", "HEAD^{tree}"),
        "candidate_commit": candidate_commit,
        "candidate_tree": candidate_tree,
        "base_commit": base_commit,
        "product_paths_diff_vs_candidate": product_diff,
        "worktree": str(worktree),
        "port": int(args.port),
        "chat_id": server_stack.CHAT_ID,
        "owner_id": server_stack.OWNER_ID,
        "member_id": server_stack.MEMBER_ID,
        "stand_config_keys": sorted(catalog_values().keys()),
        "started_at": datetime.now(timezone.utc).isoformat(),
        "telegram_html_present": (root / "telegram-render.html").exists(),
    }
    (root / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"SHOP_PARAMS_STAND_READY http://127.0.0.1:{args.port}", flush=True)
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--worktree", required=True)
    parser.add_argument("--root", required=True)
    parser.add_argument("--port", default=47982, type=int)
    args = parser.parse_args()
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
