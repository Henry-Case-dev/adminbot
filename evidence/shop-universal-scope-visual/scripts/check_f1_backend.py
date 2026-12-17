#!/usr/bin/env python3
"""Real backend task/API checks for F1 chat parameter-group write scope."""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

CHAT = -1001234567890
OTHER_CHAT = -1009999999999
ADMIN = 1
BUYER = 777
KEY = "shop.task_scope.policy"


class _CfgCache:
    pg_available = True
    pg = None

    def __init__(self):
        self.values = {}
        self.set_calls = []

    def get(self, key, default=None):
        return self.values.get(key, default)

    def roles(self):
        return {"global_admin": {"role_type": "global_admin"},
                "user": {"role_type": "user"}}

    def get_role(self, uid):
        return "global_admin" if int(uid) == ADMIN else "user"

    def get_permissions_by_telegram_id(self, uid):
        from services.permissions import Permissions
        if int(uid) == ADMIN:
            return Permissions.from_dict({"wildcard": True})
        return Permissions.from_dict({})

    async def set(self, key, value, category):
        self.set_calls.append((key, value, category))
        self.values[key] = value

    async def set_many(self, items, **kwargs):
        entries = list(items)
        self.set_calls.extend(entries)
        for key, value, _category in entries:
            self.values[key] = value


class _ChatParamsCache:
    def __init__(self):
        self.roots = {}

    async def get_chat_params(self, chat_id):
        return copy.deepcopy(self.roots.get(int(chat_id), {}))

    def set_policy(self, chat_id, policy, *, mode="set"):
        root = self.roots.setdefault(int(chat_id), {"overrides": {}, "meta": {}})
        overrides = root.setdefault("overrides", {})
        if mode == "inherit":
            overrides.pop(KEY, None)
        else:
            overrides[KEY] = copy.deepcopy(policy)


async def run(worktree: Path, out: Path, raw: Path) -> int:
    sys.path.insert(0, str(worktree))
    from services import (capability_catalog as catalog, capability_registry as caps,
                          chat_params, hot_config as hot, param_catalog as pc,
                          task_scope)
    from services.tool_router import ToolContext, ToolDeps, ToolRouter

    checks = []

    def check(name, cond, detail=None):
        ok = bool(cond)
        checks.append({"check": name, "ok": ok, "detail": None if ok else detail})
        if not ok:
            print("FAIL", name, str(detail)[:400], flush=True)
        return ok

    old_hot = hot.get_config_cache()
    old_cp = chat_params.get_chat_params_cache()
    cache = _CfgCache()
    cp = _ChatParamsCache()
    hot.set_config_cache(cache)
    chat_params.set_chat_params_cache(cp)
    caps.reset_cache()
    captured = []

    async def fake_get_all(chat_id, pg=None):
        return {"overrides": {}, "meta": {}}

    async def fake_set_chat_params(chat_id, patch, **kwargs):
        captured.append((int(chat_id), copy.deepcopy(patch)))
        return {"overrides": dict(patch.get("overrides") or {}),
                "meta": dict(patch.get("meta") or {})}

    chat_params.get_all_chat_params = fake_get_all
    chat_params.set_chat_params = fake_set_chat_params

    def router():
        return ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(), db=None))

    def task_ctx(*, user_id=BUYER, owner_user_id=BUYER, chat_id=CHAT):
        ctx = ToolContext(chat_id, "выполни поручение", user_id=user_id)
        directive_ctx = SimpleNamespace(
            directive_id="md1_f1", order_id="order_f1",
            owner_user_id=owner_user_id, chat_id=chat_id,
            grant_id="", free_task=False,
            targets={"kind": "shop_task"})
        assert task_scope.attach_directive_context(ctx, directive_ctx)
        return ctx

    try:
        models = pc.get_by_pg_key("models.llm_model_name")
        random_primary = pc.get_by_pg_key("random.primary_provider")
        memory_chat = pc.get_by_pg_key("memory.random_uses_conversation_variant")
        check("f1-spec-groups",
              models.group == "models_main"
              and random_primary.group == "memory_random"
              and memory_chat.group == "memory_random"
              and models.per_chat is False
              and random_primary.global_only is True
              and memory_chat.per_chat is True,
              {"models": (models.group, models.per_chat, models.global_only),
               "random": (random_primary.group, random_primary.per_chat,
                          random_primary.global_only),
               "memory": (memory_chat.group, memory_chat.per_chat,
                          memory_chat.global_only)})
        cp.set_policy(CHAT, {
            "param_groups_write": {"models_main": "allow",
                                   "memory_random": "allow"}})
        res = await task_scope.resolve(CHAT)
        models_write = res.param_decision(models, "write")
        random_write = res.param_decision(random_primary, "write")
        memory_write = res.param_decision(memory_chat, "write")
        check("f1-resolve-chat-global-only-denied",
              not models_write.allowed
              and models_write.reason_code == "not_per_chat"
              and not random_write.allowed
              and random_write.reason_code == "not_per_chat",
              {"models": (models_write.allowed, models_write.reason_code),
               "random": (random_write.allowed, random_write.reason_code)})
        check("f1-resolve-chat-mixed-member-allowed",
              memory_write.allowed, (memory_write.allowed, memory_write.reason_code))
        global_res = await task_scope.resolve(None)
        check("f1-resolve-global-unaffected",
              not global_res.param_decision(models, "write").allowed,
              global_res.param_decision(models, "write").__dict__)
        payload = await task_scope.admin_payload(CHAT)
        params = {p["key"]: p for p in payload["catalog"]["params"]}
        groups = {g["id"]: g for g in payload["catalog"]["param_groups"]}
        check("f1-admin-payload-param-effective",
              params["models.llm_model_name"]["effective_write"] == "deny"
              and params["models.llm_model_name"]["effective_write_reason"] == "not_per_chat"
              and params["random.primary_provider"]["effective_write"] == "deny"
              and params["random.primary_provider"]["effective_write_reason"] == "not_per_chat"
              and params["memory.random_uses_conversation_variant"]["effective_write"] == "allow",
              {k: params.get(k) for k in (
                  "models.llm_model_name", "random.primary_provider",
                  "memory.random_uses_conversation_variant")})
        check("f1-admin-payload-group-metadata",
              groups["models_main"]["available_write"] is True
              and groups["models_main"]["chat_write_available"] is False
              and groups["models_main"]["chat_write_mixed"] is False
              and groups["models_main"]["effective_write"] == "deny"
              and groups["memory_random"]["chat_write_available"] is True
              and groups["memory_random"]["chat_write_mixed"] is True
              and groups["memory_random"]["effective_write"] == "mixed"
              and groups["flags_module_summary"]["chat_write_mixed"] is False,
              {k: groups.get(k) for k in (
                  "models_main", "memory_random", "flags_module_summary")})

        rt = router()
        denied_models = json.loads(await rt.dispatch(
            "set_parameter",
            {"key": "models.llm_model_name", "value": "x", "scope": "chat"},
            task_ctx()))
        check("f1-task-write-models-denied",
              denied_models.get("status") in ("denied", "error")
              and denied_models.get("reason") == "not_per_chat"
              and captured == [], denied_models)
        denied_random = json.loads(await rt.dispatch(
            "set_parameter",
            {"key": "random.primary_provider", "value": "anu", "scope": "chat"},
            task_ctx()))
        check("f1-task-write-random-denied",
              denied_random.get("status") in ("denied", "error")
              and denied_random.get("reason") == "not_per_chat"
              and captured == [], denied_random)
        ok_memory = json.loads(await rt.dispatch(
            "set_parameter",
            {"key": "memory.random_uses_conversation_variant",
             "value": False, "scope": "chat"}, task_ctx()))
        check("f1-task-write-perchat-allowed",
              ok_memory.get("status") == "success"
              and len(captured) == 1
              and captured[0][0] == CHAT
              and captured[0][1]["overrides"].get(
                  "memory.random_uses_conversation_variant") is False,
              {"result": ok_memory, "captured": captured})

        owner_ctx = task_ctx(user_id=ADMIN, owner_user_id=ADMIN)
        before_global = copy.deepcopy(cache.values)
        leak_models = json.loads(await rt.dispatch(
            "set_parameter",
            {"key": "models.llm_model_name", "value": "x", "scope": "global"},
            owner_ctx))
        leak_random = json.loads(await rt.dispatch(
            "set_parameter",
            {"key": "random.primary_provider", "value": "anu", "scope": "global"},
            owner_ctx))
        check("f1-global-owner-chat-override-no-leak",
              leak_models.get("status") == "denied"
              and leak_models.get("reason") in ("parameter_not_delegable", "not_per_chat")
              and leak_random.get("status") == "denied"
              and cache.values == before_global
              and "models.llm_model_name" not in cache.values,
              {"models": leak_models, "random": leak_random,
               "cache": cache.values})

        cache.values[KEY] = {"param_groups_write": {"models_main": "allow"}}
        res_global_allow = await task_scope.resolve(CHAT)
        check("f1-chat-target-still-denied-with-global-group-allow",
              not res_global_allow.param_decision(models, "write").allowed
              and res_global_allow.param_decision(models, "write").reason_code
              == "not_per_chat",
              res_global_allow.param_decision(models, "write").__dict__)
        gpayload = await task_scope.admin_payload(None)
        gparams = {p["key"]: p for p in gpayload["catalog"]["params"]}
        ggroups = {g["id"]: g for g in gpayload["catalog"]["param_groups"]}
        check("f1-global-scope-payload-group-allow",
              gparams["models.llm_model_name"]["effective_write"] == "allow"
              and ggroups["models_main"]["effective_write"] == "allow",
              {"param": gparams.get("models.llm_model_name"),
               "group": ggroups.get("models_main")})
        ok_global = json.loads(await rt.dispatch(
            "set_parameter",
            {"key": "models.llm_model_name", "value": "model-x",
             "scope": "global"}, owner_ctx))
        check("f1-global-owner-explicit-global-allow-works",
              ok_global.get("status") == "success"
              and cache.values.get("models.llm_model_name") == "model-x",
              {"result": ok_global, "cache": cache.values})

        cp.set_policy(CHAT, {}, mode="inherit")
        res_reset = await task_scope.resolve(CHAT)
        check("f1-reset-inherit",
              res_reset.has_chat_override is False
              and not res_reset.param_decision(models, "write").allowed
              and res_reset.param_decision(memory_chat, "write").allowed,
              {"has_chat_override": res_reset.has_chat_override,
               "models": res_reset.param_decision(models, "write").__dict__,
               "memory": res_reset.param_decision(memory_chat, "write").__dict__})
    finally:
        hot.set_config_cache(old_hot)
        chat_params.set_chat_params_cache(old_cp)
        caps.reset_cache()

    result = {
        "driver": "real backend task/tool router (isolated in-memory caches, real task_scope/universal_capabilities/ToolRouter)",
        "candidate_product": "91b0a412ed3d2770dcc5226f8896b3d53ada78e5",
        "checks_total": len(checks),
        "checks_passed": sum(1 for c in checks if c["ok"]),
        "checks_failed": sum(1 for c in checks if not c["ok"]),
        "checks": checks,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    raw.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    raw.write_text("\n".join(
        f"{c['check']}: {'PASS' if c['ok'] else 'FAIL'} {'' if c['ok'] else str(c['detail'])[:300]}"
        for c in checks) + "\n", encoding="utf-8")
    print(json.dumps({"total": result["checks_total"],
                      "passed": result["checks_passed"],
                      "failed": result["checks_failed"]}, ensure_ascii=False))
    return 0 if result["checks_failed"] == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    worktree = Path(args.worktree).resolve()
    out = Path(args.out).resolve()
    return asyncio.run(run(worktree, out, out.parent.parent / "raw" / "f1-backend-log.txt"))


if __name__ == "__main__":
    raise SystemExit(main())
