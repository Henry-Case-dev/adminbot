"""SHOP-UNIVERSAL-SCOPE-01 — dynamic delegation scope for universal tasks.

This module is the single server-side owner of the task-service visibility
and delegation policy.  It does not introduce a second tool or parameter
catalog: every available tool, group, parameter, parameter group, module and
behavior area is derived live from the canonical registries:

* ``services.capability_catalog`` + ``services.tool_schemas`` +
  ``services.action_policy`` — tools/groups/effects/auth classes;
* ``services.param_catalog`` — parameters, groups and explicit safety/
  delegation metadata;
* ``services.module_registry`` — behavior modules and their catalog areas.

Configuration uses the existing multi-chat configuration contracts:

* global default — ``bot_settings`` key ``shop.task_scope.policy`` via
  ``ConfigCache``/``hot_config``;
* per-chat override — ``chat_params.overrides`` under the same key via
  ``services.chat_params`` (absent = inherit the global layer item by item).

Policy shape (all fields optional; only explicit allow/deny decisions are
stored, so omitted items inherit and cannot silently widen the parent)::

    {
      "read_access": "allow" | "deny",
      "write_access": "allow" | "deny",
      "tools": {"<tool>": "allow" | "deny"},
      "tool_groups": {"<group>": "allow" | "deny"},
      "params_read": {"<pg_key>": "allow" | "deny"},
      "params_write": {"<pg_key>": "allow" | "deny"},
      "param_groups_read": {"<group>": "allow" | "deny"},
      "param_groups_write": {"<group>": "allow" | "deny"},
      "modules_read": {"<module_id>": "allow" | "deny"},
      "modules_write": {"<module_id>": "allow" | "deny"},
      "module_areas_read": {"<area>": "allow" | "deny"},
      "module_areas_write": {"<area>": "allow" | "deny"}
    }

Resolution/precedence for one item is deterministic:

1. chat item override;
2. chat group override;
3. global item override;
4. global group override;
5. canonical default derived from the owning declaration metadata.

A chat-scope parameter write grant (item or group) applies only to parameters
that are ``per_chat`` and not ``global_only``; global-only parameters stay
write-denied in chat scope with ``not_per_chat``. Global-scope writes evaluate
only the global policy layer and never acquire authority from a chat override.

**Canonical defaults (scope unset).**  Ordinary chat/direct behavior outside
task delegation is never affected by this module.  For task execution an
unset policy uses safe defaults, explicitly marked as source ``"default"``:

* tools: all classified non-admin, non-grant tools are allowed; admin-class
  tools and critical declarations are denied by default (existing ACL gates
  still apply unchanged to whatever is enabled);
* parameters: non-protected visible parameters are readable; only per-chat,
  non-critical parameters are writable; secrets/prompts/keys, hidden and
  explicitly ``task_delegation="forbidden"``/``"read_only"`` parameters stay
  protected even if a policy tries to allow them;
* behavior modules: visible product modules are readable and writable;
  infrastructure/maintenance/hidden/system modules are never writable from a
  task; ``write_access``/``read_access`` gates default to allow.

A malformed/unreadable configured policy fails closed for task execution
(``scope_invalid`` / ``scope_unavailable``); it never falls back to an
unrestricted mode.  Chat overrides are read fresh from the durable profile
before task execution/dispatch so a revoked capability/parameter takes effect
for deferred and long-running obligations without trusting a stale plan.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import logging
from typing import Any, Mapping

logger = logging.getLogger(__name__)

#: Canonical setting key (global bot_settings + chat_params.overrides).
SETTING_KEY = "shop.task_scope.policy"

ALLOW = "allow"
DENY = "deny"
DECISIONS = frozenset({ALLOW, DENY})

FIELD_TOOLS = "tools"
FIELD_TOOL_GROUPS = "tool_groups"
FIELD_PARAMS_READ = "params_read"
FIELD_PARAMS_WRITE = "params_write"
FIELD_PARAM_GROUPS_READ = "param_groups_read"
FIELD_PARAM_GROUPS_WRITE = "param_groups_write"
FIELD_MODULES_READ = "modules_read"
FIELD_MODULES_WRITE = "modules_write"
FIELD_MODULE_AREAS_READ = "module_areas_read"
FIELD_MODULE_AREAS_WRITE = "module_areas_write"

MAP_FIELDS: tuple[str, ...] = (
    FIELD_TOOLS, FIELD_TOOL_GROUPS,
    FIELD_PARAMS_READ, FIELD_PARAMS_WRITE,
    FIELD_PARAM_GROUPS_READ, FIELD_PARAM_GROUPS_WRITE,
    FIELD_MODULES_READ, FIELD_MODULES_WRITE,
    FIELD_MODULE_AREAS_READ, FIELD_MODULE_AREAS_WRITE,
)
GATE_FIELDS: tuple[str, ...] = ("read_access", "write_access")
ALLOWED_POLICY_KEYS = frozenset(MAP_FIELDS) | frozenset(GATE_FIELDS) | {
    "version"}

_FIELD_REASON = {
    FIELD_TOOLS: "tool_denied",
    FIELD_TOOL_GROUPS: "tool_group_denied",
    FIELD_PARAMS_READ: "param_read_denied",
    FIELD_PARAMS_WRITE: "param_write_denied",
    FIELD_PARAM_GROUPS_READ: "param_group_read_denied",
    FIELD_PARAM_GROUPS_WRITE: "param_group_write_denied",
    FIELD_MODULES_READ: "module_read_denied",
    FIELD_MODULES_WRITE: "module_write_denied",
    FIELD_MODULE_AREAS_READ: "module_area_read_denied",
    FIELD_MODULE_AREAS_WRITE: "module_area_write_denied",
}

TOOL_GROUP_TITLES = {
    "external_read": "Внешнее чтение и медиа",
    "memory_read": "Память и участники",
    "external_write": "Отправка и изменение",
    "paid_media": "Генерация и платные действия",
    "admin": "Администрирование и диагностика",
    "chat_write": "Отправка сообщений",
    "config_write": "Изменение настроек",
    "service_request": "Услуги магазина",
    "moderation": "Модерация",
    "other": "Прочее",
}
_TOOL_GROUP_ORDER = tuple(TOOL_GROUP_TITLES)

MODULE_AREA_TITLES = {
    "communication": "Общение",
    "memory": "Память",
    "autonomy": "Автономность",
    "media": "Медиа",
    "system": "Система",
    "other": "Прочее",
}
_PARAM_CATEGORY_TITLES = {
    "prompts": "Промпты",
    "models": "Модели",
    "keys": "Ключи",
    "limits": "Лимиты",
    "flags": "Флаги",
    "reactions": "Реакции",
    "content": "Контент",
    "memory": "Память",
    "temporal": "Временные",
}

_MISSING = object()


class ScopeConfigError(ValueError):
    """A configured scope policy has an unsupported shape/value."""

    def __init__(self, code: str, message: str = "") -> None:
        super().__init__(message or code)
        self.code = str(code or "scope_invalid")


# ── policy validation/normalization ─────────────────────────────────────────

def _as_decision(value: Any) -> str | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        return ALLOW if value else DENY
    text = str(value).strip().lower()
    if text in DECISIONS:
        return text
    if text in ("", "inherit", "default", "none"):
        return None
    raise ScopeConfigError("invalid_decision",
                           f"unsupported decision: {value!r}")


def _coerce_policy_object(raw: Any) -> dict:
    if raw is None or raw == "":
        return {}
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return {}
        try:
            raw = json.loads(text)
        except ValueError as exc:
            raise ScopeConfigError("invalid_json") from exc
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        raise ScopeConfigError("invalid_policy", "policy must be an object")
    return dict(raw)


def normalize_policy(raw: Any, *, strict: bool = True) -> dict:
    """Validate and return the canonical explicit-only policy object.

    Empty maps and inherit-ish values are removed.  Unknown keys fail closed
    when ``strict`` (write path) and are ignored only when explicitly reading
    an older tolerant layer; the runtime read path uses strict validation so
    a typo never silently widens the policy.
    """
    data = _coerce_policy_object(raw)
    if not data:
        return {}
    result: dict[str, Any] = {}
    unknown = sorted(key for key in data if key not in ALLOWED_POLICY_KEYS)
    if unknown:
        if strict:
            raise ScopeConfigError("unknown_field",
                                   f"unknown field: {unknown[0]}")
        for key in unknown:
            data.pop(key, None)
    version = data.get("version")
    if version not in (None, 1):
        raise ScopeConfigError("invalid_version", "unsupported policy version")
    for field in GATE_FIELDS:
        if field in data:
            decision = _as_decision(data.get(field))
            if decision in DECISIONS:
                result[field] = decision
    for field in MAP_FIELDS:
        if field not in data:
            continue
        raw_map = data.get(field)
        if raw_map in (None, ""):
            continue
        if not isinstance(raw_map, Mapping):
            raise ScopeConfigError("invalid_map",
                                   f"{field} must be an object")
        cleaned: dict[str, str] = {}
        for raw_key, raw_value in raw_map.items():
            key = str(raw_key or "").strip()
            if not key:
                raise ScopeConfigError("invalid_item",
                                       f"empty item in {field}")
            decision = _as_decision(raw_value)
            if decision in DECISIONS:
                cleaned[key] = decision
            elif strict and raw_value not in (None, "", "inherit", "default"):
                raise ScopeConfigError("invalid_decision",
                                       f"{field}.{key}: invalid decision")
        if cleaned:
            result[field] = cleaned
    if not result:
        return {}
    result["version"] = 1
    return result


def policy_is_empty(policy: Any) -> bool:
    try:
        normalized = normalize_policy(policy)
    except ScopeConfigError:
        return False
    return not any(key in normalized for key in (*MAP_FIELDS, *GATE_FIELDS))


# ── canonical metadata helpers ──────────────────────────────────────────────

def _catalog_module():
    from services import capability_catalog
    return capability_catalog


def _policy_module():
    from services import action_policy
    return action_policy


def _registry_module():
    from services import capability_registry
    return capability_registry


def _declaration_for_tool(tool_name):
    try:
        return _catalog_module().declaration_for_tool(tool_name)
    except Exception:
        return None


def _tool_schema_names() -> tuple[str, ...]:
    names: list[str] = []
    try:
        from services import tool_schemas
        for entry in getattr(tool_schemas, "TOOL_CALLING_TOOLS", ()) or ():
            fn = entry.get("function") if isinstance(entry, Mapping) else None
            name = str((fn or {}).get("name") or "").strip()
            if name and name not in names:
                names.append(name)
    except Exception:
        pass
    try:
        for decl in _catalog_module().declarations():
            if decl.tool_name and decl.tool_name not in names:
                names.append(decl.tool_name)
    except Exception:
        pass
    return tuple(names)


def tool_is_write(tool_name: str, declaration=None,
                  classification=None) -> bool:
    """True for a mutating/external-effect tool (write gate applies)."""
    name = str(tool_name or "").strip()
    decl = declaration if declaration is not None \
        else _declaration_for_tool(name)
    if decl is not None:
        effect = str(getattr(decl, "effect", "") or "")
        auth_class = str(getattr(decl, "auth_class", "") or "")
    else:
        try:
            cls = classification or _policy_module().classify_tool(name)
        except Exception:
            cls = None
        cap = str(getattr(cls, "capability", "") or "")
        auth_class = str(getattr(cls, "auth_class", "") or "")
        effect = ""
        try:
            meta = _registry_module().CAPABILITY_METADATA.get(cap) or {}
            effect = str(meta.get("effect") or "")
        except Exception:
            meta = {}
    if effect in ("create", "transform"):
        return True
    if effect in ("read", "diagnose", "download"):
        return False
    return auth_class in (
        "chat_write", "config_write", "service_request", "paid_directive",
        "moderation", "identity_change", "external_send")


def tool_scope_group(tool_name: str) -> str:
    """Canonical permission group for a tool (dynamic metadata-derived)."""
    name = str(tool_name or "").strip()
    decl = _declaration_for_tool(name)
    if decl is not None:
        if decl.scope_group:
            return str(decl.scope_group)
        if decl.category:
            return str(decl.category)
        if decl.auth_class:
            return str(decl.auth_class)
    try:
        from services import tool_result
        category = getattr(tool_result, "TOOL_CATEGORIES", {}).get(name)
        if category:
            return str(category)
    except Exception:
        pass
    try:
        cls = _policy_module().classify_tool(name)
        if cls.auth_class:
            return str(cls.auth_class)
    except Exception:
        pass
    return "other"


def tool_group_title(group: str) -> str:
    return TOOL_GROUP_TITLES.get(str(group or ""), str(group or "other"))


def _param_delegation_mode(spec) -> str:
    """Resolved delegation mode: allowed | read_only | forbidden."""
    from services import param_catalog as pc
    if spec is None or getattr(spec, "category", None) is None:
        return pc.TASK_DELEGATION_FORBIDDEN
    if getattr(spec, "hidden", False) or getattr(spec, "is_protected", False):
        return pc.TASK_DELEGATION_FORBIDDEN
    if getattr(spec, "category", "") in (pc.CATEGORY_KEYS, pc.CATEGORY_PROMPTS):
        return pc.TASK_DELEGATION_FORBIDDEN
    if getattr(spec, "is_secret_value", False) or getattr(spec, "secret", False):
        return pc.TASK_DELEGATION_FORBIDDEN
    explicit = str(getattr(spec, "task_delegation", "") or "")
    if explicit == pc.TASK_DELEGATION_FORBIDDEN:
        return pc.TASK_DELEGATION_FORBIDDEN
    if explicit == pc.TASK_DELEGATION_READ_ONLY:
        return pc.TASK_DELEGATION_READ_ONLY
    return pc.TASK_DELEGATION_ALLOWED


def param_readable(spec) -> bool:
    from services import param_catalog as pc
    return _param_delegation_mode(spec) != pc.TASK_DELEGATION_FORBIDDEN


def param_writable(spec) -> bool:
    from services import param_catalog as pc
    return _param_delegation_mode(spec) == pc.TASK_DELEGATION_ALLOWED


def _param_chat_writable(spec) -> bool:
    """Whether this parameter can be written in a single-chat scope.

    Global-only / non-per-chat parameters can never be changed by a chat task
    or a chat-scope group grant; the canonical writer rejects them as
    ``not_per_chat``. Keeping this predicate in task scope makes the admin
    catalog, effective state and execution agree.
    """
    return (bool(getattr(spec, "per_chat", False))
            and not bool(getattr(spec, "global_only", False)))


def _param_hard_reason(spec, mode: str) -> str:
    from services import param_catalog as pc
    resolved = _param_delegation_mode(spec)
    if resolved == pc.TASK_DELEGATION_FORBIDDEN:
        return "parameter_forbidden"
    if mode == "write" and resolved == pc.TASK_DELEGATION_READ_ONLY:
        return "parameter_forbidden"
    return ""


def _param_default(spec, mode: str) -> str:
    if not _param_hard_reason(spec, mode):
        if mode == "read":
            return ALLOW
        return ALLOW if bool(getattr(spec, "per_chat", False)) \
            and not bool(getattr(spec, "global_only", False)) else DENY
    return DENY


def param_group(spec) -> str:
    group = str(getattr(spec, "group", "") or "").strip()
    return group or str(getattr(spec, "category", "") or "other")


def _module_hard_reason(spec, mode: str) -> str:
    if spec is None:
        return "module_forbidden"
    if str(getattr(spec, "visibility", "") or "") == "hidden":
        return "module_forbidden"
    if mode == "write":
        classification = str(getattr(spec, "classification", "") or "")
        area = str(getattr(spec, "catalog_group", "") or "")
        if classification in ("infrastructure", "maintenance") \
                or area == "system":
            return "module_forbidden"
    return ""


def _module_default(spec, mode: str) -> str:
    if _module_hard_reason(spec, mode):
        return DENY
    if mode == "read":
        return ALLOW
    classification = str(getattr(spec, "classification", "") or "")
    if classification in ("product_module", "submodule") \
            and str(getattr(spec, "visibility", "") or "") != "hidden":
        return ALLOW
    return DENY


def module_area(spec) -> str:
    area = str(getattr(spec, "catalog_group", "") or "").strip()
    return area or "other"


def _module_lookup(module_id: str):
    try:
        from services import module_registry as mr
        return mr.MODULE_REGISTRY.get(str(module_id or "").strip())
    except Exception:
        return None


# ── resolution ──────────────────────────────────────────────────────────────

@dataclasses.dataclass(frozen=True)
class ScopeDecision:
    allowed: bool = False
    reason_code: str = ""
    source: str = ""
    field: str = ""
    item: str = ""
    state: str = DENY

    def as_dict(self) -> dict:
        return {
            "allowed": bool(self.allowed),
            "reason": self.reason_code,
            "source": self.source,
            "field": self.field,
            "item": self.item,
            "state": self.state,
        }


@dataclasses.dataclass(frozen=True)
class ScopeResolution:
    chat_id: int | None = None
    global_policy: Mapping[str, Any] = dataclasses.field(
        default_factory=dict)
    chat_policy: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    has_global_override: bool = False
    has_chat_override: bool = False
    source: str = "default"
    available: bool = True
    error: str = ""

    def _layers(self):
        if self.chat_id is not None and self.chat_policy:
            yield "chat", self.chat_policy
        if self.global_policy:
            yield "global", self.global_policy

    def _gate(self, gate: str) -> ScopeDecision:
        if not self.available:
            return ScopeDecision(False, self.error or "scope_unavailable",
                                 "error", gate, gate, DENY)
        for layer_name, policy in self._layers():
            value = policy.get(gate)
            if value in DECISIONS:
                if value == ALLOW:
                    return ScopeDecision(True, "", layer_name, gate, gate,
                                         ALLOW)
                return ScopeDecision(False, f"{gate}_denied", layer_name,
                                     gate, gate, DENY)
        return ScopeDecision(True, "", "default", gate, gate, ALLOW)

    def _decide(self, field: str, item: str, *, group_field: str = "",
                group: str = "", default: str = DENY,
                default_reason: str = "") -> ScopeDecision:
        if not self.available:
            return ScopeDecision(False, self.error or "scope_unavailable",
                                 "error", field, item, DENY)
        for layer_name, policy in self._layers():
            item_map = policy.get(field)
            if isinstance(item_map, Mapping):
                value = item_map.get(item)
                if value in DECISIONS:
                    if value == ALLOW:
                        return ScopeDecision(True, "", layer_name, field,
                                             item, ALLOW)
                    return ScopeDecision(False, _FIELD_REASON.get(
                        field, "scope_denied"), layer_name, field, item, DENY)
            if group_field and group:
                group_map = policy.get(group_field)
                if isinstance(group_map, Mapping):
                    value = group_map.get(group)
                    if value in DECISIONS:
                        if value == ALLOW:
                            return ScopeDecision(True, "", layer_name,
                                                 group_field, group, ALLOW)
                        return ScopeDecision(False, _FIELD_REASON.get(
                            group_field, "scope_denied"), layer_name,
                            group_field, group, DENY)
        if default == ALLOW:
            return ScopeDecision(True, "", "default", field, item, ALLOW)
        return ScopeDecision(False, default_reason or _FIELD_REASON.get(
            field, "scope_denied"), "default", field, item, DENY)

    # -- tools ------------------------------------------------------------
    def tool_decision(self, tool_name: str) -> ScopeDecision:
        name = str(tool_name or "").strip()
        if not self.available:
            return ScopeDecision(False, self.error or "scope_unavailable",
                                 "error", FIELD_TOOLS, name, DENY)
        if not name:
            return ScopeDecision(False, "unknown_tool", "default",
                                 FIELD_TOOLS, name, DENY)
        decl = _declaration_for_tool(name)
        try:
            classification = _policy_module().classify_tool(name)
        except Exception:
            classification = None
        if decl is None and (classification is None
                             or not classification.known):
            return ScopeDecision(False, "unknown_tool", "default",
                                 FIELD_TOOLS, name, DENY)
        if decl is not None and bool(getattr(decl, "critical", False)):
            return ScopeDecision(False, "capability_forbidden", "metadata",
                                 FIELD_TOOLS, name, DENY)
        write = tool_is_write(name, decl, classification)
        gate = self._gate("write_access" if write else "read_access")
        if not gate.allowed:
            return ScopeDecision(False, gate.reason_code, gate.source,
                                 FIELD_TOOLS, name, DENY)
        group = tool_scope_group(name)
        default = ALLOW
        default_reason = ""
        if decl is None and classification is not None:
            auth_class = str(getattr(classification, "auth_class", "") or "")
            try:
                grant_classes = set(_policy_module().GRANT_AUTH_CLASSES)
            except Exception:
                grant_classes = set()
            if auth_class == "admin" or auth_class in grant_classes:
                default = DENY
                default_reason = "tool_not_delegable"
        if decl is not None:
            auth_class = str(getattr(decl, "auth_class", "") or "")
            if auth_class == "admin":
                default = DENY
                default_reason = "tool_not_delegable"
        return self._decide(
            FIELD_TOOLS, name, group_field=FIELD_TOOL_GROUPS, group=group,
            default=default, default_reason=default_reason)

    # -- parameters -------------------------------------------------------
    def param_decision(self, spec, mode: str, *,
                       target_scope: str | None = None) -> ScopeDecision:
        operation = "read" if str(mode or "").lower() == "read" else "write"
        field = (FIELD_PARAMS_READ if operation == "read"
                 else FIELD_PARAMS_WRITE)
        group_field = (FIELD_PARAM_GROUPS_READ if operation == "read"
                       else FIELD_PARAM_GROUPS_WRITE)
        target = str(target_scope or "").strip().lower()
        if target not in ("chat", "global"):
            target = "chat" if self.chat_id is not None else "global"
        key = str(getattr(spec, "pg_key", "") or "")
        if not self.available:
            return ScopeDecision(False, self.error or "scope_unavailable",
                                 "error", field, key, DENY)
        gate = self._gate("read_access" if operation == "read"
                          else "write_access")
        if not gate.allowed:
            return ScopeDecision(False, gate.reason_code, gate.source,
                                 field, key, DENY)
        hard = _param_hard_reason(spec, operation)
        if hard:
            return ScopeDecision(False, hard, "metadata", field, key, DENY)
        if operation == "write":
            # A chat-scope write (including a group grant) only applies to
            # parameters that the canonical writer can actually change in a
            # chat. Global-only/non-per-chat parameters stay locked even if a
            # group or item allow was stored in the chat layer.
            if target == "chat" and not _param_chat_writable(spec):
                return ScopeDecision(False, "not_per_chat", "metadata",
                                     field, key, DENY)
            if target == "global" and self.chat_id is not None:
                # Chat override maps must never grant a global-scope write.
                # Evaluate the item/group decision against the global policy
                # only; both gates (chat+global and global) must allow so a
                # chat deny still blocks and a chat allow cannot bypass a
                # global deny.
                global_res = ScopeResolution(
                    chat_id=None, global_policy=self.global_policy,
                    chat_policy={},
                    has_global_override=self.has_global_override,
                    available=self.available, error=self.error)
                global_gate = global_res._gate("write_access")
                if not global_gate.allowed:
                    return global_gate
                default = _param_default(spec, operation)
                return global_res._decide(
                    field, key, group_field=group_field,
                    group=param_group(spec), default=default,
                    default_reason="parameter_not_delegable")
        default = _param_default(spec, operation)
        return self._decide(
            field, key, group_field=group_field, group=param_group(spec),
            default=default, default_reason="parameter_not_delegable")

    # -- behavior modules -------------------------------------------------
    def module_decision(self, spec, mode: str) -> ScopeDecision:
        operation = "read" if str(mode or "").lower() == "read" else "write"
        field = (FIELD_MODULES_READ if operation == "read"
                 else FIELD_MODULES_WRITE)
        group_field = (FIELD_MODULE_AREAS_READ if operation == "read"
                       else FIELD_MODULE_AREAS_WRITE)
        module_id = str(getattr(spec, "id", "") or "")
        if not self.available:
            return ScopeDecision(False, self.error or "scope_unavailable",
                                 "error", field, module_id, DENY)
        gate = self._gate("read_access" if operation == "read"
                          else "write_access")
        if not gate.allowed:
            return ScopeDecision(False, gate.reason_code, gate.source,
                                 field, module_id, DENY)
        hard = _module_hard_reason(spec, operation)
        if hard:
            return ScopeDecision(False, hard, "metadata", field, module_id,
                                 DENY)
        default = _module_default(spec, operation)
        return self._decide(
            field, module_id, group_field=group_field,
            group=module_area(spec), default=default,
            default_reason="module_not_delegable")

    def module_decision_by_id(self, module_id: str, mode: str
                              ) -> ScopeDecision:
        spec = _module_lookup(module_id)
        if spec is None:
            if not self.available:
                return ScopeDecision(False, self.error or "scope_unavailable",
                                     "error", FIELD_MODULES_WRITE,
                                     str(module_id), DENY)
            return ScopeDecision(False, "module_forbidden", "metadata",
                                 FIELD_MODULES_WRITE, str(module_id), DENY)
        return self.module_decision(spec, mode)


# ── config storage (canonical bot_settings + chat_params) ───────────────────

async def _read_global_raw() -> tuple[Any, bool, str]:
    """(raw value, available, error). Missing key is a valid absent layer."""
    try:
        from services import hot_config as hot
        raw = hot.get(SETTING_KEY, _MISSING)
    except Exception:
        return None, False, "scope_unavailable"
    if raw is _MISSING or raw is None:
        return None, True, ""
    return raw, True, ""


async def _read_chat_raw(chat_id: int | None
                         ) -> tuple[Any, bool, str]:
    """Fresh per-chat override read (bypasses TTL for revocation safety)."""
    if chat_id is None:
        return None, True, ""
    try:
        from services import chat_params
        cache = chat_params.get_chat_params_cache()
    except Exception:
        return None, True, ""
    if cache is None:
        return None, True, ""
    fresh = getattr(cache, "get_chat_params_fresh", None)
    if callable(fresh):
        try:
            root, _updated, ok = await fresh(int(chat_id))
        except Exception:
            root, ok = {}, False
        if ok:
            overrides = (root or {}).get("overrides") or {}
            if SETTING_KEY in overrides:
                return overrides.get(SETTING_KEY), True, ""
            return None, True, ""
        # A real cache with a configured pool could not read the profile.
        # Do not fall back to a stale layer: the caller fails closed.
        pool_probe = getattr(cache, "_pool", None)
        if callable(pool_probe):
            try:
                if pool_probe() is not None:
                    return None, False, "scope_unavailable"
            except Exception:
                return None, False, "scope_unavailable"
        # No PG pool (unit environment / cache-only double): fall through to
        # the cache's own read path below.
    try:
        getter = getattr(cache, "get_chat_params", None)
        if not callable(getter):
            return None, True, ""
        root = await getter(int(chat_id))
    except Exception:
        return None, False, "scope_unavailable"
    overrides = (root or {}).get("overrides") or {}
    if SETTING_KEY not in overrides:
        return None, True, ""
    return overrides.get(SETTING_KEY), True, ""


async def resolve(chat_id: int | None) -> ScopeResolution:
    """Resolve the effective policy layers for a chat (global + override)."""
    global_raw, global_ok, global_err = await _read_global_raw()
    if not global_ok:
        return ScopeResolution(chat_id=chat_id, available=False,
                               error=global_err or "scope_unavailable",
                               source="error")
    try:
        global_policy = (normalize_policy(global_raw, strict=True)
                         if global_raw is not None else {})
    except ScopeConfigError:
        return ScopeResolution(chat_id=chat_id, available=False,
                               error="scope_invalid", source="error")
    chat_raw, chat_ok, chat_err = await _read_chat_raw(chat_id)
    if not chat_ok:
        return ScopeResolution(chat_id=chat_id, global_policy=global_policy,
                               has_global_override=bool(global_policy),
                               available=False,
                               error=chat_err or "scope_unavailable",
                               source="error")
    chat_policy: dict[str, Any] = {}
    has_chat = False
    if chat_raw is not None:
        try:
            parsed = normalize_policy(chat_raw, strict=True)
        except ScopeConfigError:
            return ScopeResolution(chat_id=chat_id,
                                   global_policy=global_policy,
                                   has_global_override=bool(global_policy),
                                   available=False, error="scope_invalid",
                                   source="error")
        # An empty explicit override equals "inherit all".
        if any(key in parsed for key in (*MAP_FIELDS, *GATE_FIELDS)):
            chat_policy = parsed
            has_chat = True
    source = ("chat" if has_chat
              else ("global" if global_policy else "default"))
    return ScopeResolution(
        chat_id=chat_id,
        global_policy=global_policy,
        chat_policy=chat_policy,
        has_global_override=bool(
            any(key in global_policy for key in (*MAP_FIELDS, *GATE_FIELDS))),
        has_chat_override=has_chat,
        source=source,
        available=True,
    )


# ── execution context / authorization ───────────────────────────────────────

@dataclasses.dataclass(frozen=True)
class TaskExecutionContext:
    directive_id: str = ""
    order_id: str = ""
    owner_user_id: int | None = None
    chat_id: int | None = None
    grant_id: str = ""
    free_task: bool = False
    invalid_reason: str = ""


def is_task_directive_context(directive_ctx) -> bool:
    """True for universal task/free-task directives (not other products)."""
    if directive_ctx is None:
        return False
    if bool(getattr(directive_ctx, "free_task", False)):
        return True
    targets = getattr(directive_ctx, "targets", None)
    if isinstance(targets, Mapping):
        kind = str(targets.get("kind") or "")
        if kind in ("shop_task", "task"):
            return True
    return False


def _opt_int(value) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        return None
    return parsed if parsed != 0 else None


def attach_directive_context(tool_ctx, directive_ctx) -> bool:
    """Attach the server-trusted task context to a ToolContext.

    Only called by the directive executor for task/free-task directives; a
    direct-chat ToolContext never carries this attribute and is therefore not
    constrained by the task-service scope.  Model arguments cannot set it.
    """
    if tool_ctx is None or not is_task_directive_context(directive_ctx):
        return False
    marker = {
        "kind": "directive",
        "directive_id": str(getattr(directive_ctx, "directive_id", "") or ""),
        "order_id": str(getattr(directive_ctx, "order_id", "") or ""),
        "owner_user_id": _opt_int(
            getattr(directive_ctx, "owner_user_id", None)),
        "chat_id": _opt_int(getattr(directive_ctx, "chat_id", None)),
        "grant_id": str(getattr(directive_ctx, "grant_id", "") or ""),
        "free_task": bool(getattr(directive_ctx, "free_task", False)),
    }
    try:
        setattr(tool_ctx, "task_scope_context", marker)
    except Exception:
        return False
    return True


def context_of(ctx) -> dict | None:
    data = getattr(ctx, "task_scope_context", None) if ctx is not None else None
    return data if isinstance(data, dict) else None


def execution_context(ctx) -> TaskExecutionContext | None:
    """Validate the trusted marker against the actual dispatch identity."""
    data = context_of(ctx)
    if data is None:
        return None
    owner = _opt_int(data.get("owner_user_id"))
    chat = _opt_int(data.get("chat_id"))
    marker_chat_present = data.get("chat_id") is not None
    ctx_user = _opt_int(getattr(ctx, "user_id", None))
    ctx_chat = _opt_int(getattr(ctx, "chat_id", None))
    grant = str(data.get("grant_id") or "")
    auth_ref = getattr(ctx, "authorization_ref", None)
    invalid = ""
    if owner is None:
        invalid = "owner_missing"
    elif ctx_user is None or int(ctx_user) != int(owner):
        invalid = "owner_mismatch"
    if not invalid and marker_chat_present:
        if ctx_chat is None or int(ctx_chat) != int(chat):
            invalid = "chat_mismatch"
    if not invalid and not marker_chat_present and ctx_chat is not None:
        invalid = "chat_mismatch"
    if not invalid and grant and auth_ref:
        if str(auth_ref) != grant:
            invalid = "grant_mismatch"
    if not invalid and not grant and auth_ref:
        invalid = "grant_mismatch"
    return TaskExecutionContext(
        directive_id=str(data.get("directive_id") or ""),
        order_id=str(data.get("order_id") or ""),
        owner_user_id=owner,
        chat_id=chat,
        grant_id=grant,
        free_task=bool(data.get("free_task", False)),
        invalid_reason=invalid,
    )


def resolution_for_execution(exec_ctx: TaskExecutionContext,
                             resolution: ScopeResolution) -> ScopeDecision | None:
    if exec_ctx.invalid_reason:
        return ScopeDecision(False, exec_ctx.invalid_reason, "context",
                             "", "", DENY)
    if not resolution.available:
        return ScopeDecision(False, resolution.error or "scope_unavailable",
                             "error", "", "", DENY)
    return None


async def execution_scope(ctx) -> tuple[TaskExecutionContext | None,
                                        ScopeResolution | None]:
    """Load current scope for a dispatch; ``(None, None)`` for direct chats."""
    exec_ctx = execution_context(ctx)
    if exec_ctx is None:
        return None, None
    resolution = await resolve(exec_ctx.chat_id)
    return exec_ctx, resolution


async def authorize_tool(ctx, tool_name: str, arguments=None
                         ) -> ScopeDecision:
    """Execution-time tool authorization for a task dispatch."""
    del arguments  # untrusted model data never selects scope/permissions
    exec_ctx, resolution = await execution_scope(ctx)
    if exec_ctx is None:
        return ScopeDecision(True, "", "unscoped", FIELD_TOOLS,
                             str(tool_name or ""), ALLOW)
    if resolution is None:
        return ScopeDecision(False, "scope_unavailable", "error",
                             FIELD_TOOLS, str(tool_name or ""), DENY)
    error = resolution_for_execution(exec_ctx, resolution)
    if error is not None:
        return error
    return resolution.tool_decision(tool_name)


async def authorize_directive_step(directive_ctx, action: str,
                                   step=None) -> ScopeDecision:
    """Task-scope gate for non-tool directive step effects.

    ``deliver`` sends a chat message and maps to the canonical
    ``send_message`` tool permission (tool + write gate).  ``behavior`` is a
    live mutation and is covered by the write gate.  Other actions keep their
    existing grant/authority contract unchanged.
    """
    if not is_task_directive_context(directive_ctx):
        return ScopeDecision(True, "", "unscoped", "", str(action or ""),
                             ALLOW)
    # Reuse the exact same context validation as tool dispatch.
    probe = type("_Probe", (), {})()
    setattr(probe, "chat_id", getattr(directive_ctx, "chat_id", None))
    setattr(probe, "user_id", getattr(directive_ctx, "owner_user_id", None))
    setattr(probe, "authorization_ref",
            getattr(directive_ctx, "grant_id", None) or None)
    attach_directive_context(probe, directive_ctx)
    exec_ctx = execution_context(probe)
    if exec_ctx is None:
        return ScopeDecision(True, "", "unscoped", "", str(action or ""),
                             ALLOW)
    resolution = await resolve(exec_ctx.chat_id)
    error = resolution_for_execution(exec_ctx, resolution)
    if error is not None:
        return error
    act = str(action or "").strip()
    if act == "deliver":
        return resolution.tool_decision("send_message")
    if act == "behavior":
        gate = resolution._gate("write_access")
        if not gate.allowed:
            return gate
        return resolution._decide(
            FIELD_MODULES_WRITE, "character",
            group_field=FIELD_MODULE_AREAS_WRITE, group="memory",
            default=ALLOW)
    if act == "moderation":
        gate = resolution._gate("write_access")
        if not gate.allowed:
            return gate
        return ScopeDecision(True, "", "default", "", "moderation", ALLOW)
    if act == "parameter" and isinstance(step, Mapping):
        from services import module_registry as mr
        from services import param_catalog as pc
        domain = str(step.get("domain") or "override")
        key = str(step.get("key") or "").strip()
        target_scope = str(step.get("parameter_scope") or "chat")
        if domain == "gate":
            module_id = str(step.get("module_id") or "").strip()
            spec = mr.MODULE_REGISTRY.get(module_id) if module_id else None
            if spec is None or str(spec.gate_feature or "") != key:
                for candidate in mr.MODULE_REGISTRY.values():
                    if str(candidate.gate_feature or "") == key:
                        spec = candidate
                        break
            if spec is None:
                return ScopeDecision(False, "module_forbidden", "metadata",
                                     FIELD_MODULES_WRITE, key, DENY)
            return resolution.module_decision(spec, "write")
        if domain == "override":
            module_id = str(step.get("module_id") or "").strip()
            if module_id:
                mspec = mr.MODULE_REGISTRY.get(module_id)
                if mspec is not None:
                    mdecision = resolution.module_decision(mspec, "write")
                    if not mdecision.allowed:
                        return mdecision
            spec = pc.get_by_pg_key(key)
            return resolution.param_decision(
                spec, "write", target_scope=target_scope)
    return ScopeDecision(True, "", "default", "", act, ALLOW)


async def filter_tool_schemas(chat_id: int | None, schemas
                              ) -> list[dict]:
    """Filter a tool catalogue by the task-service scope for a chat.

    Used when building the task plan so the planner does not offer tools the
    current scope forbids.  Execution-time authorization remains authoritative
    and re-checks the fresh policy at every dispatch.
    """
    resolution = await resolve(chat_id)
    if not resolution.available:
        return []
    out: list[dict] = []
    for entry in schemas or ():
        fn = entry.get("function") if isinstance(entry, Mapping) else None
        name = str((fn or {}).get("name") or "").strip()
        if not name:
            continue
        if resolution.tool_decision(name).allowed:
            out.append(entry)
    return out


# ── catalog & admin payload ─────────────────────────────────────────────────

def _display_title(value: str) -> str:
    text = str(value or "").replace("_", " ").strip()
    return text[:1].upper() + text[1:] if text else ""


def build_catalog() -> dict:
    """Dynamic admin catalog derived from canonical registries/catalog."""
    from services import param_catalog as pc
    from services import module_registry as mr

    default_res = ScopeResolution(chat_id=None, available=True)
    tools: list[dict] = []
    seen_tools: set[str] = set()
    for name in _tool_schema_names():
        if name in seen_tools:
            continue
        seen_tools.add(name)
        decl = _declaration_for_tool(name)
        try:
            cls = _policy_module().classify_tool(name)
        except Exception:
            cls = None
        cap = str(getattr(cls, "capability", "") or
                  (decl.capability_id if decl is not None else ""))
        if decl is not None and decl.title:
            title = decl.title
        else:
            try:
                from services import direct_capabilities
                title = _display_title(
                    direct_capabilities.CAPABILITY_LABELS.get(cap, name))
            except Exception:
                title = _display_title(name)
        group = tool_scope_group(name)
        decision = default_res.tool_decision(name)
        auth_class = str(getattr(cls, "auth_class", "") or
                         (decl.auth_class if decl is not None else ""))
        effect = ""
        if decl is not None:
            effect = str(decl.effect or "")
        else:
            try:
                effect = str((_registry_module().CAPABILITY_METADATA.get(
                    cap) or {}).get("effect") or "")
            except Exception:
                effect = ""
        tools.append({
            "name": name,
            "title": title,
            "capability": cap,
            "group": group,
            "group_title": tool_group_title(group),
            "auth_class": auth_class,
            "effect": effect,
            "read_only": not tool_is_write(name, decl, cls),
            "critical": bool(getattr(decl, "critical", False))
            if decl is not None else False,
            "requires_admin": auth_class == "admin",
            "default_state": ALLOW if decision.allowed else DENY,
            "available": True,
        })
    group_counts: dict[str, int] = {}
    for tool in tools:
        group_counts[tool["group"]] = group_counts.get(tool["group"], 0) + 1
    tool_groups = [
        {"id": gid, "title": tool_group_title(gid),
         "count": group_counts[gid]}
        for gid in sorted(
            group_counts,
            key=lambda gid: (_TOOL_GROUP_ORDER.index(gid)
                             if gid in _TOOL_GROUP_ORDER else 999, gid))
    ]

    params: list[dict] = []
    for spec in sorted(pc.REGISTRY.values(),
                       key=lambda s: (pc.group_order(s.group),
                                      s.category or "", s.pg_key)):
        if spec.category is None or spec.hidden:
            continue
        mode = _param_delegation_mode(spec)
        default_read = _param_default(spec, "read")
        default_write = _param_default(spec, "write")
        capability_read = param_readable(spec)
        capability_write = param_writable(spec)
        params.append({
            "key": spec.pg_key,
            "title": spec.title_ru,
            "category": spec.category,
            "category_title": _PARAM_CATEGORY_TITLES.get(
                spec.category, _display_title(spec.category)),
            "group": param_group(spec),
            "group_title": (pc.get_group(param_group(spec)).title_ru
                            if pc.get_group(param_group(spec)) is not None
                            else _display_title(param_group(spec))),
            "type": spec.type,
            "description": spec.description,
            "per_chat": bool(spec.per_chat),
            "global_only": bool(spec.global_only),
            "protected": bool(spec.is_protected),
            "secret": bool(spec.secret or spec.is_secret_value),
            "task_delegation": mode,
            "critical": mode == pc.TASK_DELEGATION_FORBIDDEN,
            "available_read": bool(capability_read),
            "available_write": bool(capability_write),
            "default_read": default_read,
            "default_write": default_write,
        })
    params_by_group: dict[str, list[dict]] = {}
    for item in params:
        params_by_group.setdefault(item["group"], []).append(item)
    param_groups: list[dict] = []
    seen_groups: set[str] = set()
    for group in pc.GROUPS:
        members = params_by_group.get(group.id)
        if not members:
            continue
        seen_groups.add(group.id)
        chat_writable = [
            m for m in members
            if m["available_write"] and m["per_chat"]
            and not m["global_only"]
        ]
        param_groups.append({
            "id": group.id,
            "category": group.category,
            "category_title": _PARAM_CATEGORY_TITLES.get(
                group.category, _display_title(group.category)),
            "title": group.title_ru,
            "description": group.description,
            "order": group.order,
            "count": len(members),
            "available_read": any(m["available_read"] for m in members),
            "available_write": any(m["available_write"] for m in members),
            "chat_write_available": bool(chat_writable),
            "chat_write_mixed": bool(
                chat_writable and len(chat_writable) < len(members)),
            "chat_write_locked_count": len(members) - len(chat_writable),
            "default_read": _aggregate_default(
                m["default_read"] for m in members),
            "default_write": _aggregate_default(
                m["default_write"] for m in members),
        })
    for gid in sorted(set(params_by_group) - seen_groups):
        members = params_by_group[gid]
        chat_writable = [
            m for m in members
            if m["available_write"] and m["per_chat"]
            and not m["global_only"]
        ]
        param_groups.append({
            "id": gid,
            "category": members[0]["category"],
            "category_title": members[0]["category_title"],
            "title": members[0]["group_title"],
            "description": "",
            "order": 999,
            "count": len(members),
            "available_read": any(m["available_read"] for m in members),
            "available_write": any(m["available_write"] for m in members),
            "chat_write_available": bool(chat_writable),
            "chat_write_mixed": bool(
                chat_writable and len(chat_writable) < len(members)),
            "chat_write_locked_count": len(members) - len(chat_writable),
            "default_read": _aggregate_default(
                m["default_read"] for m in members),
            "default_write": _aggregate_default(
                m["default_write"] for m in members),
        })

    modules: list[dict] = []
    for spec in sorted(mr.MODULE_REGISTRY.values(),
                       key=lambda s: (s.catalog_order or 10_000, s.id)):
        if spec.visibility == "hidden":
            continue
        area = module_area(spec)
        hard_write = _module_hard_reason(spec, "write")
        hard_read = _module_hard_reason(spec, "read")
        modules.append({
            "id": spec.id,
            "title": spec.title,
            "description": spec.description,
            "parent_id": spec.parent_id,
            "classification": spec.classification,
            "visibility": spec.visibility,
            "area": area,
            "area_title": MODULE_AREA_TITLES.get(
                area, _display_title(area)),
            "master_param": spec.master_param,
            "gate_feature": spec.gate_feature,
            "critical": bool(hard_write or hard_read),
            "available_read": not hard_read,
            "available_write": not hard_write,
            "default_read": _module_default(spec, "read"),
            "default_write": _module_default(spec, "write"),
        })
    area_counts: dict[str, int] = {}
    for module in modules:
        area_counts[module["area"]] = area_counts.get(module["area"], 0) + 1
    module_areas = [
        {"id": area, "title": MODULE_AREA_TITLES.get(
            area, _display_title(area)), "count": area_counts[area],
         "available_read": any(m["available_read"] for m in modules
                               if m["area"] == area),
         "available_write": any(m["available_write"] for m in modules
                                if m["area"] == area)}
        for area in sorted(area_counts)
    ]
    return {
        "version": 1,
        "tools": tools,
        "tool_groups": tool_groups,
        "params": params,
        "param_groups": param_groups,
        "modules": modules,
        "module_areas": module_areas,
    }


def _aggregate_default(values) -> str:
    unique = {value for value in values}
    if unique == {ALLOW}:
        return ALLOW
    if unique == {DENY}:
        return DENY
    return "mixed"


def _annotate_admin_catalog(catalog: dict, res: ScopeResolution) -> dict:
    """Attach resolved/global/chat states for UI tri-state controls."""
    global_res = ScopeResolution(
        chat_id=None, global_policy=res.global_policy,
        chat_policy={}, has_global_override=res.has_global_override,
        available=res.available, error=res.error)

    def chat_map(field: str) -> Mapping:
        value = res.chat_policy.get(field) if res.chat_policy else None
        return value if isinstance(value, Mapping) else {}

    for item in catalog["tools"]:
        name = item["name"]
        eff = res.tool_decision(name)
        glob = global_res.tool_decision(name)
        item["effective_state"] = ALLOW if eff.allowed else DENY
        item["effective_reason"] = eff.reason_code
        item["global_state"] = ALLOW if glob.allowed else DENY
        item["chat_state"] = chat_map(FIELD_TOOLS).get(name)
    for item in catalog["tool_groups"]:
        gid = item["id"]
        members = [t for t in catalog["tools"] if t["group"] == gid]
        item["effective_state"] = _aggregate_default(
            t["effective_state"] for t in members)
        item["global_state"] = _aggregate_default(
            t["global_state"] for t in members)
        item["chat_state"] = chat_map(FIELD_TOOL_GROUPS).get(gid)
        item["default_state"] = _aggregate_default(
            t["default_state"] for t in members)
    for item in catalog["params"]:
        key = item["key"]
        spec = None
        try:
            from services import param_catalog as pc
            spec = pc.get_by_pg_key(key)
        except Exception:
            spec = None
        for mode in ("read", "write"):
            eff = res.param_decision(spec, mode)
            glob = global_res.param_decision(spec, mode)
            field = FIELD_PARAMS_READ if mode == "read" else FIELD_PARAMS_WRITE
            item[f"effective_{mode}"] = ALLOW if eff.allowed else DENY
            item[f"effective_{mode}_reason"] = eff.reason_code
            item[f"global_{mode}"] = ALLOW if glob.allowed else DENY
            item[f"chat_{mode}"] = chat_map(field).get(key)
    for item in catalog["param_groups"]:
        gid = item["id"]
        members = [p for p in catalog["params"] if p["group"] == gid]
        for mode in ("read", "write"):
            field = (FIELD_PARAM_GROUPS_READ if mode == "read"
                     else FIELD_PARAM_GROUPS_WRITE)
            item[f"effective_{mode}"] = _aggregate_default(
                p[f"effective_{mode}"] for p in members)
            item[f"global_{mode}"] = _aggregate_default(
                p[f"global_{mode}"] for p in members)
            item[f"chat_{mode}"] = chat_map(field).get(gid)
    for item in catalog["modules"]:
        mid = item["id"]
        spec = _module_lookup(mid)
        for mode in ("read", "write"):
            eff = res.module_decision(spec, mode)
            glob = global_res.module_decision(spec, mode)
            field = (FIELD_MODULES_READ if mode == "read"
                     else FIELD_MODULES_WRITE)
            item[f"effective_{mode}"] = ALLOW if eff.allowed else DENY
            item[f"global_{mode}"] = ALLOW if glob.allowed else DENY
            item[f"chat_{mode}"] = chat_map(field).get(mid)
    for item in catalog["module_areas"]:
        aid = item["id"]
        members = [m for m in catalog["modules"] if m["area"] == aid]
        for mode in ("read", "write"):
            field = (FIELD_MODULE_AREAS_READ if mode == "read"
                     else FIELD_MODULE_AREAS_WRITE)
            item[f"effective_{mode}"] = _aggregate_default(
                m[f"effective_{mode}"] for m in members)
            item[f"global_{mode}"] = _aggregate_default(
                m[f"global_{mode}"] for m in members)
            item[f"chat_{mode}"] = chat_map(field).get(aid)
    return catalog


async def admin_payload(chat_id: int | None) -> dict:
    """Scope catalog + global/override/effective state for the admin UI."""
    res = await resolve(chat_id)
    catalog = _annotate_admin_catalog(build_catalog(), res)
    gates = {}
    global_res = ScopeResolution(
        chat_id=None, global_policy=res.global_policy, chat_policy={},
        has_global_override=res.has_global_override, available=res.available,
        error=res.error)
    for gate in GATE_FIELDS:
        eff = res._gate(gate)
        glob = global_res._gate(gate)
        gates[gate] = {
            "effective": ALLOW if eff.allowed else DENY,
            "global": ALLOW if glob.allowed else DENY,
            "chat": (res.chat_policy.get(gate)
                     if res.chat_policy else None),
        }
    return {
        "ok": True,
        "setting_key": SETTING_KEY,
        "scope": {
            "kind": "chat" if chat_id is not None else "global",
            "chat_id": chat_id,
            "source": res.source,
            "available": bool(res.available),
            "error": res.error,
            "has_global_override": bool(res.has_global_override),
            "has_chat_override": bool(res.has_chat_override),
        },
        "policy": {
            "global": copy.deepcopy(dict(res.global_policy)),
            "chat_override": (copy.deepcopy(dict(res.chat_policy))
                              if res.has_chat_override else {}),
            "gates": gates,
        },
        "catalog": catalog,
    }


__all__ = [
    "SETTING_KEY", "ALLOW", "DENY", "DECISIONS",
    "FIELD_TOOLS", "FIELD_TOOL_GROUPS", "FIELD_PARAMS_READ",
    "FIELD_PARAMS_WRITE", "FIELD_PARAM_GROUPS_READ",
    "FIELD_PARAM_GROUPS_WRITE", "FIELD_MODULES_READ", "FIELD_MODULES_WRITE",
    "FIELD_MODULE_AREAS_READ", "FIELD_MODULE_AREAS_WRITE", "MAP_FIELDS",
    "GATE_FIELDS", "ScopeConfigError", "normalize_policy", "policy_is_empty",
    "tool_is_write", "tool_scope_group", "tool_group_title",
    "param_readable", "param_writable", "param_group", "module_area",
    "ScopeDecision", "ScopeResolution", "TaskExecutionContext", "resolve",
    "is_task_directive_context", "attach_directive_context", "context_of",
    "execution_context", "execution_scope", "resolution_for_execution",
    "authorize_tool", "authorize_directive_step", "filter_tool_schemas",
    "build_catalog", "admin_payload",
]
