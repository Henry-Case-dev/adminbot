"""SHOP-UNIVERSAL-SCOPE-01 — dynamic task-service scope/delegation.

Deterministic coverage of the canonical scope model and its execution-time
enforcement:

* global default + per-chat override with item/group inheritance;
* dynamic catalog derived from capability_catalog/tool_schemas/param_catalog/
  module_registry (new declaration/parameter appears automatically);
* runtime tool/parameter/module authorization including read/write gates,
  ordinary-buyer delegation, critical protections, forged argument/context
  rejection and compatibility for direct chat outside task delegation;
* deferred directive execution re-reads the fresh scope and stops when the
  capability/parameter is revoked after materialization;
* admin save plans and API catalog visibility.
"""
from __future__ import annotations

import copy
import json
import types
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from services import (
    action_grants as grants,
    capability_catalog as catalog,
    capability_registry as caps,
    chat_params,
    hot_config as hot,
    managed_directives as md,
    param_catalog as pc,
    task_scope,
    tool_schemas,
)
from services.database import DatabaseService
from services.tool_router import ToolContext, ToolDeps, ToolRouter
from services.universal_capabilities import (
    get_behavior_modules,
    get_parameters,
    set_behavior_module,
    set_parameter,
)
from web.api.shop import CatalogUpdateRequest, _pricing_write_plan

CHAT = -1001234567890
OTHER_CHAT = -1009999999999
ADMIN = 1
BUYER = 777
NOW = 1_700_000_000
KEY = task_scope.SETTING_KEY


class _CfgCache:
    pg_available = True
    pg = None

    def __init__(self, values=None):
        self.values = dict(values or {})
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
        self.roots: dict[int, dict] = {}

    async def get_chat_params(self, chat_id):
        return copy.deepcopy(self.roots.get(int(chat_id), {}))

    def set_policy(self, chat_id, policy, *, mode="set"):
        root = self.roots.setdefault(int(chat_id), {"overrides": {}, "meta": {}})
        overrides = root.setdefault("overrides", {})
        if mode == "inherit":
            overrides.pop(KEY, None)
        else:
            overrides[KEY] = copy.deepcopy(policy)


@pytest.fixture
def scope_env():
    old_hot = hot.get_config_cache()
    old_cp = chat_params.get_chat_params_cache()
    cache = _CfgCache()
    cp = _ChatParamsCache()
    hot.set_config_cache(cache)
    chat_params.set_chat_params_cache(cp)
    caps.reset_cache()
    try:
        yield SimpleNamespace(cache=cache, cp=cp)
    finally:
        hot.set_config_cache(old_hot)
        chat_params.set_chat_params_cache(old_cp)
        caps.reset_cache()


class _FakeBot:
    def __init__(self):
        self.sent_text = []
        self._id = 500

    async def send_message(self, chat_id, text, **kwargs):
        self.sent_text.append((int(chat_id), str(text), dict(kwargs)))
        self._id += 1
        return SimpleNamespace(message_id=self._id)


def _router(bot=None):
    return ToolRouter(ToolDeps(search=MagicMock(), memory=MagicMock(),
                               db=None))


def _task_ctx(*, user_id=BUYER, chat_id=CHAT, query="выполни поручение",
              owner_user_id=BUYER, marker_chat=CHAT, grant_id="",
              targets=None, free_task=False, auth_ref=None, bot=None):
    ctx = ToolContext(chat_id, query, bot=bot, user_id=user_id,
                      authorization_ref=auth_ref)
    directive_ctx = SimpleNamespace(
        directive_id="md1_test", order_id="order_test",
        owner_user_id=owner_user_id, chat_id=marker_chat,
        grant_id=grant_id, free_task=free_task,
        targets=(targets if targets is not None
                 else {"kind": "shop_task"}))
    assert task_scope.attach_directive_context(ctx, directive_ctx)
    return ctx


def _direct_ctx(*, user_id=BUYER, chat_id=CHAT, query="обычный чат",
                bot=None):
    return ToolContext(chat_id, query, bot=bot, user_id=user_id)


# ── 1. defaults, malformed config, normalization ────────────────────────────

@pytest.mark.asyncio
async def test_scope_defaults_are_explicit_and_malformed_config_fails_closed(
        scope_env):
    res = await task_scope.resolve(CHAT)
    assert res.available and res.source == "default"
    assert res.tool_decision("send_message").allowed
    assert res.tool_decision("get_parameters").allowed
    assert not res.tool_decision("get_bot_health").allowed
    assert res.tool_decision("get_bot_health").reason_code \
        == "tool_not_delegable"
    # Parameters: visible non-protected readable, per-chat writable; secrets,
    # owner/admin/prices/voting are never delegable.
    summary = pc.get_by_pg_key("flags.summary_enabled")
    assert res.param_decision(summary, "read").allowed
    assert res.param_decision(summary, "write").allowed
    assert not res.param_decision(
        pc.get_by_pg_key("billing.image_pack_price_xtr"), "write").allowed
    assert not res.param_decision(
        pc.get_by_pg_key("reactions.admin_user_id"), "read").allowed
    assert not res.param_decision(
        pc.get_by_pg_key("keys.tavily_api_key"), "write").allowed
    assert not res.param_decision(
        pc.get_by_pg_key("flags.self_diag_repo_origin"), "write").allowed
    models = pc.get_by_pg_key("models.llm_model_name")
    assert res.param_decision(models, "read").allowed
    assert not res.param_decision(models, "write").allowed

    with pytest.raises(task_scope.ScopeConfigError) as exc:
        task_scope.normalize_policy({"tools": {"send_message": "maybe"}})
    assert exc.value.code == "invalid_decision"
    with pytest.raises(task_scope.ScopeConfigError):
        task_scope.normalize_policy({"unknown_section": {}})

    # A stored malformed policy fails closed for tasks, not for direct chat.
    scope_env.cache.values[KEY] = '{"tools": {"send_message": "bad"}}'
    res = await task_scope.resolve(CHAT)
    assert not res.available
    assert res.error == "scope_invalid"
    bot = _FakeBot()
    router = _router(bot=bot)
    denied = await router.dispatch(
        "send_message", {"text": "hi"}, _task_ctx(bot=bot))
    assert "scope_invalid" in denied
    assert bot.sent_text == []
    # Ordinary direct chat is outside task delegation and unchanged.
    direct = await router.dispatch(
        "send_message", {"text": "hi"}, _direct_ctx(bot=bot))
    assert json.loads(direct)["status"] == "success"
    assert bot.sent_text == [(CHAT, "hi", {})]


# ── 2. global/chat inheritance, item/group precedence, gates ───────────────

@pytest.mark.asyncio
async def test_global_default_chat_override_and_item_group_precedence(
        scope_env):
    scope_env.cache.values[KEY] = {
        "version": 1,
        "tools": {"send_message": "deny", "send_media": "deny"},
        "tool_groups": {"memory_read": "deny"},
        "params_write": {"flags.summary_enabled": "deny"},
        "param_groups_write": {"flags_module_search": "deny"},
        "modules_write": {"summary": "deny"},
        "module_areas_read": {"media": "deny"},
        "read_access": "allow",
        "write_access": "allow",
    }
    scope_env.cp.set_policy(CHAT, {
        "tools": {"send_message": "allow", "resolve_participants": "allow"},
        "tool_groups": {"external_write": "deny"},
        "params_write": {"flags.summary_enabled": "allow"},
        "param_groups_write": {"flags_module_summary": "deny"},
        "modules_write": {"summary": "allow"},
        "module_areas_read": {"media": "allow"},
    })

    chat_res = await task_scope.resolve(CHAT)
    other_res = await task_scope.resolve(OTHER_CHAT)
    assert chat_res.source == "chat" and chat_res.has_chat_override
    assert other_res.source == "global" and not other_res.has_chat_override
    # Chat item allow overrides chat group deny and global item deny.
    assert chat_res.tool_decision("send_message").allowed
    # Another tool in the chat-denied group stays denied by that group.
    assert not chat_res.tool_decision("send_media").allowed
    assert chat_res.tool_decision("send_media").reason_code \
        == "tool_group_denied"
    # Chat item allow overrides global group deny.
    assert chat_res.tool_decision("resolve_participants").allowed
    # No chat override: global item/group decisions apply.
    assert not other_res.tool_decision("send_message").allowed
    assert not other_res.tool_decision("send_media").allowed
    assert not other_res.tool_decision("resolve_participants").allowed
    assert other_res.tool_decision("resolve_participants").reason_code \
        == "tool_group_denied"

    summary = pc.get_by_pg_key("flags.summary_enabled")
    assert chat_res.param_decision(summary, "write").allowed
    assert not other_res.param_decision(summary, "write").allowed
    search_flag = pc.get_by_pg_key("flags.search_enabled")
    assert not chat_res.param_decision(search_flag, "write").allowed
    assert chat_res.param_decision(search_flag, "write").reason_code \
        == "param_group_write_denied"
    # Explicit chat param_group deny overrides global param_group allow for a
    # different group member where no individual override exists.
    assert chat_res.module_decision(
        task_scope._module_lookup("summary"), "write").allowed
    assert not other_res.module_decision(
        task_scope._module_lookup("summary"), "write").allowed
    image_module = task_scope._module_lookup("images")
    assert chat_res.module_decision(image_module, "read").allowed
    # Global media area deny applies to OTHER_CHAT.
    assert not other_res.module_decision(image_module, "read").allowed
    assert other_res.module_decision(image_module, "read").reason_code \
        == "module_area_read_denied"


@pytest.mark.asyncio
async def test_read_write_access_gates_block_respective_operations(scope_env):
    scope_env.cache.values[KEY] = {"read_access": "deny",
                                   "write_access": "allow"}
    res = await task_scope.resolve(CHAT)
    assert not res.tool_decision("get_parameters").allowed
    assert res.tool_decision("get_parameters").reason_code \
        == "read_access_denied"
    assert res.tool_decision("send_message").allowed
    assert not res.param_decision(
        pc.get_by_pg_key("flags.summary_enabled"), "read").allowed
    assert res.param_decision(
        pc.get_by_pg_key("flags.summary_enabled"), "write").allowed

    scope_env.cache.values[KEY] = {"read_access": "allow",
                                   "write_access": "deny"}
    res = await task_scope.resolve(CHAT)
    assert res.tool_decision("get_parameters").allowed
    assert not res.tool_decision("send_message").allowed
    assert not res.tool_decision("set_parameter").allowed
    assert res.tool_decision("set_parameter").reason_code \
        == "write_access_denied"
    assert not res.param_decision(
        pc.get_by_pg_key("flags.summary_enabled"), "write").allowed
    # A chat override may re-enable a gate for that chat only.
    scope_env.cp.set_policy(CHAT, {"write_access": "allow"})
    chat_res = await task_scope.resolve(CHAT)
    assert chat_res.tool_decision("send_message").allowed
    assert not (await task_scope.resolve(OTHER_CHAT)).tool_decision(
        "send_message").allowed


# ── 3. dynamic catalog (new capability / parameter automatic) ───────────────

@pytest.mark.asyncio
async def test_new_capability_and_parameter_appear_automatically(scope_env):
    cap_id = "scope_auto_probe"
    tool_name = "scope_auto_probe_tool"
    schema = {
        "type": "function",
        "function": {
            "name": tool_name,
            "description": "Automatic scope visibility probe.",
            "parameters": {
                "type": "object",
                "properties": {"q": {"type": "string"}},
                "required": ["q"],
                "additionalProperties": False,
            },
        },
    }

    async def handler(router, arguments, ctx):
        return json.dumps({"status": "ok"})

    decl = catalog.CapabilityDeclaration(
        capability_id=cap_id, tool_name=tool_name, title="Авто-проверка",
        schema=schema, auth_class="external_read", effect="read",
        category="external_read", handler=handler)
    catalog.register_capability(decl)
    param_key = "limits.scope_auto_probe"
    spec = pc.ParamSpec(
        None, None, pc.CATEGORY_LIMITS, "Авто-параметр", "int",
        secret=False, pg_id=param_key, group="limits_service",
        sensitivity=pc.SENSITIVITY_CONFIG)
    pc.register_param(spec)
    ro_key = "limits.scope_auto_read_only"
    ro_spec = pc.ParamSpec(
        None, None, pc.CATEGORY_LIMITS, "Авто-параметр только чтение", "int",
        secret=False, pg_id=ro_key, group="limits_service",
        sensitivity=pc.SENSITIVITY_CONFIG,
        task_delegation=pc.TASK_DELEGATION_READ_ONLY)
    pc.register_param(ro_spec)
    crit_tool = "scope_auto_critical_tool"
    crit_schema = {
        "type": "function",
        "function": {
            "name": crit_tool,
            "description": "Critical declaration probe.",
            "parameters": {
                "type": "object", "properties": {},
                "additionalProperties": False,
            },
        },
    }
    crit_decl = catalog.CapabilityDeclaration(
        capability_id="scope_auto_critical", tool_name=crit_tool,
        title="Критичная авто-проверка", schema=crit_schema,
        auth_class="external_read", effect="read",
        category="external_read", critical=True, handler=handler)
    catalog.register_capability(crit_decl)
    try:
        payload = await task_scope.admin_payload(CHAT)
        tools = {t["name"]: t for t in payload["catalog"]["tools"]}
        assert tool_name in tools
        assert tools[tool_name]["group"] == "external_read"
        assert tools[tool_name]["default_state"] == task_scope.ALLOW
        assert crit_tool in tools and tools[crit_tool]["critical"] is True
        params = {p["key"]: p for p in payload["catalog"]["params"]}
        assert param_key in params
        assert params[param_key]["per_chat"] is True
        assert params[param_key]["default_write"] == task_scope.ALLOW
        assert params[ro_key]["task_delegation"] == "read_only"
        assert params[ro_key]["default_read"] == task_scope.ALLOW
        assert params[ro_key]["default_write"] == task_scope.DENY
        assert params[ro_key]["available_write"] is False
        group = {g["id"]: g for g in payload["catalog"]["param_groups"]}[
            "limits_service"]
        assert group["count"] >= 1
        res = await task_scope.resolve(CHAT)
        assert res.tool_decision(tool_name).allowed
        assert not res.tool_decision(crit_tool).allowed
        assert res.tool_decision(crit_tool).reason_code \
            == "capability_forbidden"
        assert res.param_decision(spec, "write").allowed
        assert res.param_decision(ro_spec, "read").allowed
        assert not res.param_decision(ro_spec, "write").allowed
        assert res.param_decision(ro_spec, "write").reason_code \
            == "parameter_forbidden"
        with pytest.raises(pc.ParamSensitivityError):
            pc.ParamSpec(None, None, pc.CATEGORY_LIMITS, "bad", "int",
                         secret=False, pg_id="limits.bad_delegation",
                         sensitivity=pc.SENSITIVITY_CONFIG,
                         task_delegation="nope")
    finally:
        catalog.unregister_capability(cap_id)
        catalog.unregister_capability("scope_auto_critical")
        for item_spec, item_key in ((spec, param_key), (ro_spec, ro_key)):
            pc.REGISTRY.pop(item_spec.settings_field or item_spec.env_name
                            or item_key, None)
            pc._BY_PG_KEY.pop(item_key, None)


# ── 4. execution-time dispatch authorization + forged context/args ─────────

@pytest.mark.asyncio
async def test_task_planner_tool_surface_follows_scope(scope_env):
    schemas = list(tool_schemas.TOOL_CALLING_TOOLS)
    scope_env.cache.values[KEY] = {
        "tools": {"send_message": "deny"},
        "read_access": "deny",
    }
    names = [entry["function"]["name"] for entry in
             await task_scope.filter_tool_schemas(CHAT, schemas)]
    assert "send_message" not in names
    assert "execute_web_search" not in names
    assert "get_bot_health" not in names
    assert "get_parameters" not in names
    # A chat override restores only declared items/gates for that chat.
    scope_env.cp.set_policy(CHAT, {
        "tools": {"send_message": "allow"},
        "read_access": "allow",
    })
    chat_names = [entry["function"]["name"] for entry in
                  await task_scope.filter_tool_schemas(CHAT, schemas)]
    assert "send_message" in chat_names
    assert "get_parameters" in chat_names
    assert "fetch_media" in chat_names
    other_names = [entry["function"]["name"] for entry in
                   await task_scope.filter_tool_schemas(OTHER_CHAT, schemas)]
    assert "send_message" not in other_names
    assert "get_parameters" not in other_names
    # Malformed policy yields no advertised task tools (fail closed).
    scope_env.cache.values[KEY] = {"tools": {"send_message": "bad"}}
    assert await task_scope.filter_tool_schemas(CHAT, schemas) == []


@pytest.mark.asyncio
async def test_tool_dispatch_enforces_scope_and_ignores_forged_args(scope_env):
    bot = _FakeBot()
    router = _router(bot=bot)
    ctx = _task_ctx(bot=bot)
    ok = json.loads(await router.dispatch("send_message", {"text": "hi"},
                                          ctx))
    assert ok["status"] == "success", ok
    assert bot.sent_text == [(CHAT, "hi", {})]

    scope_env.cache.values[KEY] = {"tools": {"send_message": "deny"}}
    denied = await router.dispatch(
        "send_message",
        {"text": "hi", "chat_id": OTHER_CHAT, "scope": "allow",
         "authorized": True, "tool": "get_parameters", "price": 0},
        _task_ctx(bot=bot))
    assert "tool_denied" in denied
    assert len(bot.sent_text) == 1
    # A chat override allows it again only in that chat.
    scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "allow"}})
    allowed = json.loads(await router.dispatch(
        "send_message", {"text": "again"}, _task_ctx(bot=bot)))
    assert allowed["status"] == "success"
    assert len(bot.sent_text) == 2
    assert "tool_denied" in await router.dispatch(
        "send_message", {"text": "nope"},
        _task_ctx(chat_id=OTHER_CHAT, marker_chat=OTHER_CHAT, bot=bot))

    # Trusted context validation: owner/chat/grant mismatch fails closed.
    assert "owner_mismatch" in await router.dispatch(
        "send_message", {"text": "x"},
        _task_ctx(user_id=OTHER_CHAT * -1, bot=bot))
    assert "chat_mismatch" in await router.dispatch(
        "send_message", {"text": "x"},
        _task_ctx(chat_id=CHAT, marker_chat=OTHER_CHAT, bot=bot))
    assert "grant_mismatch" in await router.dispatch(
        "send_message", {"text": "x"},
        _task_ctx(grant_id="grant-1", auth_ref="grant-2", bot=bot))
    # Direct chat remains unaffected by task scope.
    direct = json.loads(await router.dispatch(
        "send_message", {"text": "direct"}, _direct_ctx(bot=bot)))
    assert direct["status"] == "success", direct
    # A different product directive is not constrained by task scope.
    personality = ToolContext(CHAT, "персонаж", bot=bot, user_id=BUYER)
    personality_ctx = SimpleNamespace(
        directive_id="md-p", order_id="o-p", owner_user_id=BUYER,
        chat_id=CHAT, grant_id="", free_task=False,
        targets={"kind": "shop_personality"})
    assert not task_scope.attach_directive_context(personality,
                                                   personality_ctx)
    assert task_scope.context_of(personality) is None
    p_out = json.loads(await router.dispatch(
        "send_message", {"text": "p"}, personality))
    assert p_out["status"] == "success"


# ── 5. parameter/module handlers in task context ────────────────────────────

@pytest.mark.asyncio
async def test_parameters_read_write_scope_and_critical_protection(
        scope_env, monkeypatch):
    router = _router()
    buyer_ctx = _task_ctx()
    # Ordinary user direct chat has no delegated read.
    direct_out = json.loads(await router.dispatch(
        "get_parameters", {"keys": ["flags.summary_enabled"]},
        _direct_ctx()))
    assert direct_out["params"] == []
    assert "flags.summary_enabled" in direct_out["denied"]
    # Task delegated read works by default for visible non-protected params.
    task_out = json.loads(await router.dispatch(
        "get_parameters", {"keys": ["flags.summary_enabled"]}, buyer_ctx))
    assert task_out["status"] == "ok"
    assert task_out["params"][0]["value"] is True
    # Individual param group deny filters reads.
    scope_env.cp.set_policy(CHAT, {
        "param_groups_read": {"flags_module_summary": "deny"}})
    filtered = json.loads(await router.dispatch(
        "get_parameters", {"keys": ["flags.summary_enabled"]},
        _task_ctx()))
    assert filtered["params"] == []
    assert "flags.summary_enabled" in filtered["denied"]

    captured = {}

    async def fake_get_all(chat_id, pg=None):
        return {"overrides": {}, "meta": {}}

    async def fake_set_chat_params(chat_id, patch, **kwargs):
        captured["chat_id"] = chat_id
        captured["patch"] = copy.deepcopy(patch)
        return {"overrides": dict(patch.get("overrides") or {}),
                "meta": dict(patch.get("meta") or {})}

    monkeypatch.setattr(chat_params, "get_all_chat_params", fake_get_all)
    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)

    # Default task scope delegates a non-critical per-chat write.
    scope_env.cp.set_policy(CHAT, {}, mode="inherit")
    ok = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "flags.summary_enabled", "value": False, "scope": "chat",
         "chat_id": OTHER_CHAT, "authorized": True},
        _task_ctx()))
    assert ok["status"] == "success", ok
    assert captured["chat_id"] == CHAT
    assert captured["patch"]["overrides"]["flags.summary_enabled"] is False

    # Parameter item deny blocks even though the group/tool is allowed.
    scope_env.cp.set_policy(CHAT, {
        "params_write": {"flags.summary_enabled": "deny"}})
    denied = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "flags.summary_enabled", "value": True, "scope": "chat"},
        _task_ctx()))
    assert denied["status"] == "denied"
    assert denied["reason"] == "param_write_denied"

    # Critical / owner / credential / price / prompt params are refused.
    scope_env.cp.set_policy(CHAT, {}, mode="inherit")
    for key, reason in (
        ("billing.image_pack_price_xtr", "forbidden_key"),
        ("reactions.admin_user_id", "forbidden_key"),
        ("keys.tavily_api_key", "forbidden_secret"),
        ("prompts.direct_chat_system_prompt", "forbidden_key"),
        ("shop.products.task.price_xtr", "forbidden_key"),
        ("shop.auction.factor_millis", "forbidden_key"),
        ("shop.votes.session_ttl_seconds", "forbidden_key"),
        ("shop.moderation.allow_admin_moderation", "unknown_key"),
    ):
        out = json.loads(await router.dispatch(
            "set_parameter", {"key": key, "value": 1, "scope": "chat"},
            _task_ctx()))
        assert out["status"] in ("denied", "error"), (key, out)
        assert out["reason"] == reason, (key, out)

    # Ordinary buyer cannot write global and cannot write non-per-chat.
    scope_env.cache.values["flags.summary_enabled"] = True
    global_out = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "flags.summary_enabled", "value": False, "scope": "global"},
        _task_ctx()))
    assert global_out["status"] == "denied"
    assert global_out["reason"] == "permission_denied"
    non_chat = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "models.llm_model_name", "value": "x", "scope": "chat"},
        _task_ctx()))
    assert non_chat["reason"] == "not_per_chat"
    # Value type is still validated by the canonical parameter catalog.
    bad_value = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "flags.summary_enabled", "value": {"bad": "type"},
         "scope": "chat"}, _task_ctx()))
    assert bad_value["reason"] == "invalid_value", bad_value

    # Explicit scope write_access deny blocks the dispatch before the handler.
    scope_env.cp.set_policy(CHAT, {"write_access": "deny"})
    gate_out = await router.dispatch(
        "set_parameter",
        {"key": "flags.summary_enabled", "value": False, "scope": "chat"},
        _task_ctx())
    assert isinstance(gate_out, str) and "write_access_denied" in gate_out


@pytest.mark.asyncio
async def test_param_group_write_chat_scope_global_only_mixed_consistent(
        scope_env, monkeypatch):
    """Chat group write grants apply only to really chat-writable members.

    All-global-only groups stay locked in chat scope, mixed groups affect only
    their per-chat subset, and a global-admin task owner cannot use a chat
    override to leak a write into the global scope.
    """
    router = _router()
    captured = []

    async def fake_get_all(chat_id, pg=None):
        return {"overrides": {}, "meta": {}}

    async def fake_set_chat_params(chat_id, patch, **kwargs):
        captured.append((int(chat_id), copy.deepcopy(patch)))
        return {"overrides": dict(patch.get("overrides") or {}),
                "meta": dict(patch.get("meta") or {})}

    monkeypatch.setattr(chat_params, "get_all_chat_params", fake_get_all)
    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)

    models = pc.get_by_pg_key("models.llm_model_name")
    random_primary = pc.get_by_pg_key("random.primary_provider")
    memory_chat = pc.get_by_pg_key(
        "memory.random_uses_conversation_variant")
    assert models.group == "models_main"
    assert random_primary.group == "memory_random"
    assert memory_chat.group == "memory_random"

    scope_env.cp.set_policy(CHAT, {
        "param_groups_write": {
            "models_main": "allow",
            "memory_random": "allow",
        },
    })
    res = await task_scope.resolve(CHAT)
    # All-global-only parameter/group grant stays denied in chat scope.
    assert res.param_decision(models, "read").allowed
    models_write = res.param_decision(models, "write")
    assert not models_write.allowed
    assert models_write.reason_code == "not_per_chat"
    random_write = res.param_decision(random_primary, "write")
    assert not random_write.allowed
    assert random_write.reason_code == "not_per_chat"
    # The mixed group grant still works for its per-chat member.
    assert res.param_decision(memory_chat, "write").allowed

    global_res = await task_scope.resolve(None)
    assert not global_res.param_decision(models, "write").allowed

    payload = await task_scope.admin_payload(CHAT)
    params = {p["key"]: p for p in payload["catalog"]["params"]}
    assert params["models.llm_model_name"]["effective_write"] == "deny"
    assert params["models.llm_model_name"]["effective_write_reason"] \
        == "not_per_chat"
    assert params["random.primary_provider"]["effective_write"] == "deny"
    assert params["random.primary_provider"]["effective_write_reason"] \
        == "not_per_chat"
    assert params["memory.random_uses_conversation_variant"][
        "effective_write"] == "allow"
    groups = {g["id"]: g for g in payload["catalog"]["param_groups"]}
    assert groups["models_main"]["available_write"] is True
    assert groups["models_main"]["chat_write_available"] is False
    assert groups["models_main"]["chat_write_mixed"] is False
    assert groups["models_main"]["effective_write"] == "deny"
    assert groups["memory_random"]["chat_write_available"] is True
    assert groups["memory_random"]["chat_write_mixed"] is True
    assert groups["memory_random"]["effective_write"] == "mixed"
    assert groups["flags_module_summary"]["chat_write_mixed"] is False

    # Actual execution matches the effective policy: global-only params are
    # rejected even with the group allow; the per-chat mixed member succeeds.
    denied_models = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "models.llm_model_name", "value": "x", "scope": "chat"},
        _task_ctx()))
    assert denied_models["status"] in ("denied", "error"), denied_models
    assert denied_models["reason"] == "not_per_chat"
    assert captured == []
    denied_random = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "random.primary_provider", "value": "anu", "scope": "chat"},
        _task_ctx()))
    assert denied_random["status"] in ("denied", "error"), denied_random
    assert denied_random["reason"] == "not_per_chat"
    assert captured == []
    ok_memory = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "memory.random_uses_conversation_variant",
         "value": False, "scope": "chat"},
        _task_ctx()))
    assert ok_memory["status"] == "success", ok_memory
    assert len(captured) == 1
    assert captured[0][0] == CHAT
    assert captured[0][1]["overrides"][
        "memory.random_uses_conversation_variant"] is False

    # A global-admin task owner must not use the chat-scope group override to
    # write global-only parameters into the global scope.
    owner_ctx = _task_ctx(user_id=ADMIN, owner_user_id=ADMIN)
    before_global = copy.deepcopy(scope_env.cache.values)
    leak_models = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "models.llm_model_name", "value": "x", "scope": "global"},
        owner_ctx))
    assert leak_models["status"] == "denied", leak_models
    assert leak_models["reason"] in (
        "parameter_not_delegable", "not_per_chat")
    leak_random = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "random.primary_provider", "value": "anu", "scope": "global"},
        owner_ctx))
    assert leak_random["status"] == "denied", leak_random
    assert scope_env.cache.values == before_global
    assert "models.llm_model_name" not in scope_env.cache.values

    # Global-scope behavior is preserved: an explicit global group allow lets
    # the global-admin owner write globally, while chat target still denies a
    # non-per-chat parameter.
    scope_env.cache.values[KEY] = {
        "param_groups_write": {"models_main": "allow"},
    }
    res_with_global = await task_scope.resolve(CHAT)
    assert not res_with_global.param_decision(models, "write").allowed
    global_payload = await task_scope.admin_payload(None)
    global_params = {
        p["key"]: p for p in global_payload["catalog"]["params"]}
    global_groups = {
        g["id"]: g for g in global_payload["catalog"]["param_groups"]}
    assert global_params["models.llm_model_name"]["effective_write"] == "allow"
    assert global_groups["models_main"]["effective_write"] == "allow"
    ok_global = json.loads(await router.dispatch(
        "set_parameter",
        {"key": "models.llm_model_name", "value": "model-x",
         "scope": "global"},
        owner_ctx))
    assert ok_global["status"] == "success", ok_global
    assert scope_env.cache.values.get("models.llm_model_name") == "model-x"

    # Reset/inheritance still removes the chat override and keeps defaults.
    scope_env.cp.set_policy(CHAT, {}, mode="inherit")
    res_reset = await task_scope.resolve(CHAT)
    assert res_reset.has_chat_override is False
    assert not res_reset.param_decision(models, "write").allowed
    assert res_reset.param_decision(memory_chat, "write").allowed


@pytest.mark.asyncio
async def test_behavior_module_read_write_scope_and_delegation(
        scope_env, monkeypatch):
    from services import feature_gates as fg

    router = _router()
    buyer_ctx = _task_ctx()
    listed = json.loads(await router.dispatch(
        "get_behavior_modules", {"action": "list"}, buyer_ctx))
    ids = {m["id"] for m in listed["modules"]}
    assert {"summary", "search"} <= ids

    scope_env.cp.set_policy(CHAT, {"modules_read": {"summary": "deny"}})
    filtered = json.loads(await router.dispatch(
        "get_behavior_modules", {"action": "list"}, _task_ctx()))
    assert "summary" not in {m["id"] for m in filtered["modules"]}
    denied_read = json.loads(await router.dispatch(
        "get_behavior_modules", {"action": "get", "module_id": "summary"},
        _task_ctx()))
    assert denied_read["status"] == "denied"

    captured = {}

    async def fake_get_all(chat_id, pg=None):
        return {"overrides": {}, "meta": {}}

    async def fake_set_chat_params(chat_id, patch, **kwargs):
        captured["chat_id"] = chat_id
        captured["patch"] = copy.deepcopy(patch)
        return {"overrides": dict(patch.get("overrides") or {}),
                "meta": dict(patch.get("meta") or {})}

    monkeypatch.setattr(chat_params, "get_all_chat_params", fake_get_all)
    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)
    scope_env.cp.set_policy(CHAT, {}, mode="inherit")
    changed = json.loads(await router.dispatch(
        "set_behavior_module",
        {"module_id": "summary", "state": "off"}, _task_ctx()))
    assert changed["status"] == "success", changed
    assert captured["chat_id"] == CHAT
    assert captured["patch"]["overrides"]["flags.summary_enabled"] is False

    # Module-level deny and area-level deny both block.
    scope_env.cp.set_policy(CHAT, {"modules_write": {"summary": "deny"}})
    denied = json.loads(await router.dispatch(
        "set_behavior_module", {"module_id": "summary", "state": "on"},
        _task_ctx()))
    assert denied["status"] == "denied"
    assert denied["reason"] == "module_write_denied"
    scope_env.cp.set_policy(CHAT, {
        "module_areas_write": {"communication": "deny"}})
    area_denied = json.loads(await router.dispatch(
        "set_behavior_module", {"module_id": "summary", "state": "on"},
        _task_ctx()))
    assert area_denied["status"] == "denied"
    assert area_denied["reason"] == "module_area_write_denied"

    # Critical system module is forbidden regardless of scope.
    scope_env.cp.set_policy(CHAT, {"modules_write": {"budgets": "allow"}})
    critical = json.loads(await router.dispatch(
        "set_behavior_module", {"module_id": "budgets", "state": "off"},
        _task_ctx()))
    assert critical["status"] == "denied"
    assert critical["reason"] == "module_forbidden"

    # Gate-feature module: delegated write reaches the canonical gate writer.
    gate_calls = {}

    async def fake_set_gate(chat_id, feature, enabled, **kwargs):
        gate_calls.update(chat_id=chat_id, feature=feature, enabled=enabled,
                          kwargs=kwargs)
        return {}

    monkeypatch.setattr(fg, "set_feature_gate", fake_set_gate)
    scope_env.cp.set_policy(CHAT, {}, mode="inherit")
    nostalgia = json.loads(await router.dispatch(
        "set_behavior_module", {"module_id": "nostalgia", "state": "off"},
        _task_ctx()))
    assert nostalgia["status"] == "success", nostalgia
    assert gate_calls["chat_id"] == CHAT
    assert gate_calls["feature"] == "nostalgia"
    assert gate_calls["enabled"] is False
    assert gate_calls["kwargs"]["changed_by"] == BUYER
    scope_env.cp.set_policy(CHAT, {"modules_write": {"nostalgia": "deny"}})
    blocked_gate = json.loads(await router.dispatch(
        "set_behavior_module", {"module_id": "nostalgia", "state": "on"},
        _task_ctx()))
    assert blocked_gate["status"] == "denied"


# ── 6. deferred/long-running revocation at execution time ───────────────────

async def _directive_setup(tmp_path):
    db = DatabaseService(str(tmp_path / "scope-directive.db"))
    await db.initialize()
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=BUYER,
        chat_id=CHAT,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-scope-deferred",
        ttl_seconds=3600, now=NOW)
    assert result.issued and result.grant is not None
    return db, result.grant


@pytest.mark.asyncio
async def test_deferred_directive_tool_step_rechecks_revoked_scope(
        scope_env, tmp_path):
    db, grant = await _directive_setup(tmp_path)
    try:
        # Global denies send_message, chat override allows it at first.
        scope_env.cache.values[KEY] = {"tools": {"send_message": "deny"}}
        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "allow"}})
        created = await md.create_directive(
            db, owner_user_id=BUYER, chat_id=CHAT,
            steps=[{"action": "tool", "tool": "send_message",
                    "arguments": {"text": "tick"}}],
            trigger={"kind": "interval", "every": 60},
            limits={"max_runs": 2},
            grant_id=grant.grant_id, grant_generation=grant.generation,
            source_text="отправляй тик", source_kind=md.SOURCE_SHOP_ORDER,
            order_id="order-scope-deferred",
            targets={"kind": "shop_task"}, expires_at=NOW + 200, now=NOW)
        assert created.ok, created.reason_code
        directive = created.directive
        bot = _FakeBot()
        router = _router(bot=bot)
        executor = md.build_tool_executor(router, bot)
        runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
        first = await runner.run_once(now=NOW + 60)
        assert first.steps_run == 1, first
        assert len(bot.sent_text) == 1
        step = await md.get_step(db, directive.directive_id,
                                 revision=directive.revision, occurrence=0,
                                 step_index=0)
        assert step["state"] == md.STEP_DONE

        # Admin revokes the capability after the directive was materialized.
        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "deny"}})
        second = await runner.run_once(now=NOW + 120)
        assert len(bot.sent_text) == 1, "revoked tool must not execute"
        final = await md.get_directive(db, directive.directive_id)
        step2 = await md.get_step(db, final.directive_id,
                                  revision=final.revision, occurrence=1,
                                  step_index=0)
        assert step2["state"] == md.STEP_FAILED
        assert final.state in (md.STATE_FAILED, md.STATE_STOPPED)
        assert second.ok
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_deferred_delivery_step_rechecks_revoked_send_scope(
        scope_env, tmp_path):
    db, grant = await _directive_setup(tmp_path)
    try:
        scope_env.cache.values[KEY] = {}
        scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "allow"}})
        sent = []

        async def sender(chat_id, text, reply_to):
            sent.append((int(chat_id), str(text)))
            return True

        created = await md.create_directive(
            db, owner_user_id=BUYER, chat_id=CHAT,
            steps=[{"action": "deliver", "text": "hello"}],
            trigger={"kind": "interval", "every": 60},
            limits={"max_runs": 2},
            grant_id=grant.grant_id, grant_generation=grant.generation,
            source_text="напиши hello", source_kind=md.SOURCE_SHOP_ORDER,
            order_id="order-scope-deferred",
            targets={"kind": "shop_task"}, expires_at=NOW + 200, now=NOW)
        assert created.ok, created.reason_code
        directive = created.directive
        executor = md.build_tool_executor(object(), None, sender=sender)
        runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
        first = await runner.run_once(now=NOW + 60)
        assert first.steps_run == 1, first

        # Revoke send_message before the next scheduled occurrence.
        scope_env.cp.set_policy(CHAT, {"write_access": "deny"})
        second = await runner.run_once(now=NOW + 120)
        assert sent == [(CHAT, "hello")]
        final = await md.get_directive(db, directive.directive_id)
        step = await md.get_step(db, directive.directive_id,
                                 revision=final.revision, occurrence=1,
                                 step_index=0)
        assert step["state"] == md.STEP_FAILED
        assert second.ok
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_deferred_behavior_step_rechecks_revoked_module_scope(
        scope_env, tmp_path):
    """A materialized behavior step re-checks its fresh task scope too."""
    class _Overrides:
        def __init__(self):
            self.chat = {}
            self.applied = []

        async def get(self, chat_id):
            return self.chat.get(int(chat_id))

        async def apply(self, chat_id, document):
            self.chat[int(chat_id)] = dict(document)
            self.applied.append((int(chat_id), dict(document)))
            return True

        async def clear(self, chat_id, *, order_id="", directive_id=""):
            self.chat.pop(int(chat_id), None)
            return True

    db = DatabaseService(str(tmp_path / "scope-behavior-directive.db"))
    await db.initialize()
    result = await grants.issue_grant(
        db, kind=grants.KIND_PAID_DIRECTIVE, owner_user_id=BUYER,
        chat_id=CHAT,
        capabilities=(md.MANAGED_DIRECTIVE_CAPABILITY,
                      md.MANAGED_BEHAVIOR_CAPABILITY),
        scope={"params": {"directive": True}},
        source_kind=grants.SOURCE_MANUAL_ADMIN,
        order_id="order-scope-behavior",
        ttl_seconds=3600, now=NOW)
    assert result.issued and result.grant is not None
    grant = result.grant
    try:
        scope_env.cache.values[KEY] = {}
        scope_env.cp.set_policy(CHAT, {})
        created = await md.create_directive(
            db, owner_user_id=BUYER, chat_id=CHAT,
            steps=[{"action": "behavior", "mode": "set", "text": "стиль",
                    "expires_at": NOW + 600}],
            trigger={"kind": "interval", "every": 60},
            limits={"max_runs": 2},
            grant_id=grant.grant_id, grant_generation=grant.generation,
            source_text="держи стиль", source_kind=md.SOURCE_SHOP_ORDER,
            order_id="order-scope-behavior",
            targets={"kind": "shop_task"}, expires_at=NOW + 600, now=NOW)
        assert created.ok, created.reason_code
        directive = created.directive
        store = _Overrides()
        executor = md.build_tool_executor(
            _router(), None, db=db, overrides=store, now_fn=lambda: NOW)
        runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
        first = await runner.run_once(now=NOW + 60)
        assert first.steps_run == 1, first
        assert len(store.applied) == 1
        assert store.chat[CHAT]["core_text"] == "стиль"
        step = await md.get_step(db, directive.directive_id,
                                 revision=directive.revision, occurrence=0,
                                 step_index=0)
        assert step["state"] == md.STEP_DONE

        # Revoke the behavior module area after materialization/first run.
        scope_env.cp.set_policy(CHAT, {
            "module_areas_write": {"memory": "deny"}})
        decision = await task_scope.authorize_directive_step(
            SimpleNamespace(directive_id=directive.directive_id,
                            order_id="order-scope-behavior",
                            owner_user_id=BUYER, chat_id=CHAT,
                            grant_id=grant.grant_id, free_task=False,
                            targets={"kind": "shop_task"}),
            "behavior", {"action": "behavior", "mode": "set",
                         "text": "другой", "expires_at": NOW + 600})
        assert not decision.allowed
        assert decision.reason_code == "module_area_write_denied"

        second = await runner.run_once(now=NOW + 120)
        assert second.ok
        assert len(store.applied) == 1, "revoked behavior must not apply"
        assert store.chat[CHAT]["core_text"] == "стиль"
        final = await md.get_directive(db, directive.directive_id)
        step = await md.get_step(db, final.directive_id,
                                 revision=final.revision, occurrence=1,
                                 step_index=0)
        assert step["state"] == md.STEP_FAILED
        assert step["reason"] == "module_area_write_denied"
        assert final.state in (md.STATE_FAILED, md.STATE_STOPPED)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_deferred_parameter_step_rechecks_revoked_param_scope(
        scope_env, tmp_path, monkeypatch):
    db, grant = await _directive_setup(tmp_path)
    captured = []

    async def fake_get_all(chat_id, pg=None):
        return {"overrides": {}, "meta": {}}

    async def fake_set_chat_params(chat_id, patch, **kwargs):
        captured.append((chat_id, copy.deepcopy(patch)))
        return {"overrides": dict(patch.get("overrides") or {}),
                "meta": dict(patch.get("meta") or {})}

    monkeypatch.setattr(chat_params, "get_all_chat_params", fake_get_all)
    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)
    try:
        # Allowed at materialization: first occurrence writes through the
        # canonical chat_params writer.
        scope_env.cache.values[KEY] = {}
        scope_env.cp.set_policy(CHAT, {"params_write": {
            "flags.summary_enabled": "allow"}})
        created = await md.create_directive(
            db, owner_user_id=BUYER, chat_id=CHAT,
            steps=[{"action": "tool", "tool": "set_parameter",
                    "arguments": {"key": "flags.summary_enabled",
                                  "value": False, "scope": "chat"}}],
            trigger={"kind": "interval", "every": 60},
            limits={"max_runs": 2},
            grant_id=grant.grant_id, grant_generation=grant.generation,
            source_text="выключи сводки", source_kind=md.SOURCE_SHOP_ORDER,
            order_id="order-scope-deferred",
            targets={"kind": "shop_task"}, expires_at=NOW + 200, now=NOW)
        assert created.ok, created.reason_code
        directive = created.directive
        router = _router()
        executor = md.build_tool_executor(router, None)
        runner = md.DirectiveRunner(db, executor=executor, worker_id="r1")
        first = await runner.run_once(now=NOW + 60)
        assert first.steps_run == 1, first
        assert len(captured) == 1
        assert captured[0][0] == CHAT
        assert captured[0][1]["overrides"]["flags.summary_enabled"] is False

        # Revoke the parameter after materialization / first occurrence.
        scope_env.cp.set_policy(CHAT, {"params_write": {
            "flags.summary_enabled": "deny"}})
        second = await runner.run_once(now=NOW + 120)
        assert len(captured) == 1, "revoked parameter must not be written"
        final = await md.get_directive(db, directive.directive_id)
        step = await md.get_step(db, final.directive_id,
                                 revision=final.revision, occurrence=1,
                                 step_index=0)
        assert step["state"] == md.STEP_FAILED
        assert final.state in (md.STATE_FAILED, md.STATE_STOPPED)
        assert second.ok
    finally:
        await db.close()


# ── 7. admin save plans and API payload ─────────────────────────────────────

def test_task_scope_write_plan_saves_validates_and_resets():
    from services.shop_catalog import PRODUCT_SPECS, ProductKey

    task_spec = PRODUCT_SPECS[ProductKey.TASK]
    policy = {"version": 1, "tools": {"send_message": "deny"},
              "read_access": "allow"}
    items, removed = _pricing_write_plan(
        task_spec, CatalogUpdateRequest(task_scope=policy),
        chat_id=None, catalog=None)
    values = {key: value for key, value, _cat in items}
    assert removed == []
    assert values[KEY] == {
        "version": 1, "tools": {"send_message": "deny"},
        "read_access": "allow"}

    chat_items, chat_removed = _pricing_write_plan(
        task_spec, CatalogUpdateRequest(task_scope=policy),
        chat_id=CHAT, catalog=None)
    assert {key for key, _v, _c in chat_items} == {KEY}
    _, reset_removed = _pricing_write_plan(
        task_spec, CatalogUpdateRequest(task_scope_reset=True),
        chat_id=CHAT, catalog=None)
    assert KEY in reset_removed
    reset_items, reset_removed_global = _pricing_write_plan(
        task_spec, CatalogUpdateRequest(task_scope_reset=True),
        chat_id=None, catalog=None)
    assert KEY in {key for key, _v, _c in reset_items}
    # Chat save with an empty policy means "inherit" (remove override key).
    empty_items, empty_removed = _pricing_write_plan(
        task_spec, CatalogUpdateRequest(task_scope={"version": 1}),
        chat_id=CHAT, catalog=None)
    assert KEY in empty_removed
    assert KEY not in {key for key, _v, _c in empty_items}

    from fastapi import HTTPException
    with pytest.raises(HTTPException) as exc:
        _pricing_write_plan(
            task_spec, CatalogUpdateRequest(
                task_scope={"tools": {"send_message": "bad"}}),
            chat_id=None, catalog=None)
    assert exc.value.status_code == 422
    with pytest.raises(HTTPException):
        _pricing_write_plan(
            PRODUCT_SPECS[ProductKey.PERSONALITY],
            CatalogUpdateRequest(task_scope=policy),
            chat_id=None, catalog=None)


@pytest.mark.asyncio
async def test_admin_payload_reports_global_chat_effective_and_locks(
        scope_env):
    scope_env.cache.values[KEY] = {
        "tools": {"send_message": "deny"},
        "param_groups_write": {"flags_module_summary": "deny"},
    }
    scope_env.cp.set_policy(CHAT, {"tools": {"send_message": "allow"}})
    global_payload = await task_scope.admin_payload(None)
    assert global_payload["ok"]
    assert global_payload["scope"]["kind"] == "global"
    assert global_payload["scope"]["source"] == "global"
    tools = {t["name"]: t for t in global_payload["catalog"]["tools"]}
    assert tools["send_message"]["effective_state"] == "deny"
    assert tools["send_message"]["global_state"] == "deny"
    assert tools["send_message"]["chat_state"] is None
    assert tools["send_message"]["default_state"] == "allow"

    chat_payload = await task_scope.admin_payload(CHAT)
    assert chat_payload["scope"]["kind"] == "chat"
    assert chat_payload["scope"]["has_chat_override"] is True
    assert chat_payload["scope"]["source"] == "chat"
    chat_tools = {t["name"]: t for t in chat_payload["catalog"]["tools"]}
    assert chat_tools["send_message"]["chat_state"] == "allow"
    assert chat_tools["send_message"]["effective_state"] == "allow"
    assert chat_tools["send_message"]["global_state"] == "deny"
    # The other chat inherits the global deny and has no override.
    other = await task_scope.admin_payload(OTHER_CHAT)
    other_tools = {t["name"]: t for t in other["catalog"]["tools"]}
    assert other["scope"]["has_chat_override"] is False
    assert other_tools["send_message"]["effective_state"] == "deny"

    params = {p["key"]: p for p in chat_payload["catalog"]["params"]}
    assert params["flags.summary_enabled"]["effective_write"] == "deny"
    assert params["flags.summary_enabled"]["global_write"] == "deny"
    assert params["billing.image_pack_price_xtr"]["critical"] is True
    assert params["billing.image_pack_price_xtr"]["available_write"] is False
    assert params["keys.tavily_api_key"]["available_read"] is False
    # Chat-scope UI disables these writes and needs explicit metadata to
    # explain why instead of showing a silently disabled select.
    assert params["models.llm_model_name"]["per_chat"] is False
    assert params["random.primary_provider"]["global_only"] is True
    assert params["random.primary_provider"]["per_chat"] is False
    assert params["flags.summary_enabled"]["per_chat"] is True
    modules = {m["id"]: m for m in chat_payload["catalog"]["modules"]}
    assert modules["summary"]["available_write"] is True
    assert modules["budgets"]["critical"] is True
    assert modules["budgets"]["available_write"] is False
    assert modules["time"]["critical"] is True


def test_admin_task_scope_api_catalog_and_save(monkeypatch):
    import hashlib
    import hmac
    import time
    import urllib.parse
    from fastapi.testclient import TestClient

    from handlers import shop as handlers_shop
    from tests.support.shop_catalog_factory import test_catalog
    from web.api import deps as deps_mod
    from web.app import create_app

    token = "123456:TEST_TOKEN_SCOPE_API"
    admin_id = 5885953495
    member_id = 999999999
    chat_id = CHAT

    def init_data(user_id):
        fields = {
            "auth_date": str(int(time.time())),
            "query_id": "AAHkFg",
            "user": json.dumps({"id": user_id, "first_name": "U",
                                "username": "u"}, separators=(",", ":")),
        }
        check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
        secret = hmac.new(b"WebAppData", token.encode(),
                          hashlib.sha256).digest()
        digest = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={digest}"

    def headers(user_id, chat=None):
        out = {"X-Telegram-Init-Data": init_data(user_id)}
        if chat is not None:
            out["X-Chat-Id"] = str(chat)
        return out

    class _AdminCache(_CfgCache):
        is_initialized = True
        pg_available = True
        pg = None

        def roles(self):
            return {
                "admin": {"role_type": "global_admin"},
                "user": {"role_type": "user"},
            }

        def get_role(self, uid):
            return "admin" if int(uid) == admin_id else "user"

        def get_permissions_by_telegram_id(self, uid):
            from services.permissions import Permissions
            if int(uid) == admin_id:
                return Permissions(wildcard=True)
            return Permissions()

    old_hot = hot.get_config_cache()
    old_cp = chat_params.get_chat_params_cache()
    cache = _AdminCache()
    hot.set_config_cache(cache)
    chat_store = _ChatParamsCache()
    chat_params.set_chat_params_cache(chat_store)
    monkeypatch.setattr(deps_mod, "settings",
                        SimpleNamespace(API_TOKEN=token))
    catalog_obj = test_catalog({
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "free",
        "shop.products.task.price_xtr": 0,
    })

    class _Service:
        context_provider = None

        async def catalog_for(self, scoped_chat):
            return catalog_obj

    monkeypatch.setattr(handlers_shop, "_shop_service", _Service())
    try:
        with TestClient(create_app(cache)) as client:
            # Global admin can read the dynamic catalog.
            resp = client.get("/api/shop/admin/task-scope",
                              headers=headers(admin_id))
            assert resp.status_code == 200, resp.text
            body = resp.json()
            assert body["ok"] and body["scope"]["kind"] == "global"
            tools = {t["name"] for t in body["catalog"]["tools"]}
            assert {"send_message", "set_parameter", "get_parameters"} <= tools
            assert body["catalog"]["params"]
            assert body["catalog"]["param_groups"]
            assert {m["id"] for m in body["catalog"]["modules"]} >= {
                "summary", "search"}
            # Ordinary member cannot access global scope settings.
            member = client.get("/api/shop/admin/task-scope",
                                headers=headers(member_id))
            assert member.status_code == 403
            # Save global scope policy together with the product unit.
            resp = client.post(
                "/api/shop/admin/catalog/task",
                headers=headers(admin_id),
                json={"task_scope": {
                    "version": 1,
                    "tools": {"send_message": "deny"},
                    "read_access": "allow"},
                    "mode": "set", "enabled": True})
            assert resp.status_code == 200, resp.text
            assert cache.values[KEY]["tools"]["send_message"] == "deny"
            # Reopen reads the saved global state and effective resolution.
            reopened = client.get("/api/shop/admin/task-scope",
                                  headers=headers(admin_id)).json()
            by_name = {t["name"]: t for t in reopened["catalog"]["tools"]}
            assert reopened["scope"]["source"] == "global"
            assert reopened["scope"]["has_global_override"] is True
            assert by_name["send_message"]["effective_state"] == "deny"
            # Invalid policy is a typed 422 and writes nothing new.
            before = copy.deepcopy(cache.values)
            resp = client.post(
                "/api/shop/admin/catalog/task",
                headers=headers(admin_id),
                json={"task_scope": {"tools": {"send_message": "bad"}},
                      "mode": "set", "enabled": True})
            assert resp.status_code == 422
            assert cache.values == before
            # Chat scope override can be saved with the canonical writer.
            captured = {}

            async def fake_get_all(cid, pg=None):
                return {"overrides": {}, "meta": {}}

            async def fake_set_chat_params(cid, patch, **kwargs):
                captured["chat_id"] = cid
                captured["patch"] = copy.deepcopy(patch)
                if KEY in (patch.get("overrides") or {}):
                    chat_store.set_policy(cid, patch["overrides"][KEY])
                return {"overrides": dict(patch.get("overrides") or {}),
                        "meta": dict(patch.get("meta") or {})}

            monkeypatch.setattr(chat_params, "get_all_chat_params",
                                fake_get_all)
            monkeypatch.setattr(chat_params, "set_chat_params",
                                fake_set_chat_params)
            resp = client.post(
                "/api/shop/admin/catalog/task",
                headers=headers(admin_id, chat=chat_id),
                json={"task_scope": {
                    "version": 1,
                    "tools": {"send_message": "allow"}},
                    "mode": "set", "enabled": True})
            assert resp.status_code == 200, resp.text
            assert captured["chat_id"] == chat_id
            assert captured["patch"]["overrides"][KEY]["tools"][
                "send_message"] == "allow"
            # A saved chat-scope group allow must remain truthful for an
            # all-global-only group and for a mixed group's locked members.
            resp = client.post(
                "/api/shop/admin/catalog/task",
                headers=headers(admin_id, chat=chat_id),
                json={"task_scope": {
                    "version": 1,
                    "param_groups_write": {
                        "models_main": "allow",
                        "memory_random": "allow"}},
                    "mode": "set", "enabled": True})
            assert resp.status_code == 200, resp.text
            reopened_chat = client.get(
                "/api/shop/admin/task-scope",
                headers=headers(admin_id, chat=chat_id)).json()
            saved_params = {
                p["key"]: p
                for p in reopened_chat["catalog"]["params"]}
            assert saved_params["models.llm_model_name"][
                "effective_write"] == "deny"
            assert saved_params["random.primary_provider"][
                "effective_write"] == "deny"
            assert saved_params[
                "memory.random_uses_conversation_variant"][
                "effective_write"] == "allow"
            saved_groups = {
                g["id"]: g
                for g in reopened_chat["catalog"]["param_groups"]}
            assert saved_groups["models_main"]["chat_write_available"] is False
            assert saved_groups["models_main"]["effective_write"] == "deny"
            assert saved_groups["memory_random"]["chat_write_available"] is True
            assert saved_groups["memory_random"]["chat_write_mixed"] is True
            assert saved_groups["memory_random"]["effective_write"] == "mixed"
    finally:
        hot.set_config_cache(old_hot)
        chat_params.set_chat_params_cache(old_cp)
