"""SELF-CAPABILITY-TRUTH-NATURAL-01 — runtime capability self-awareness.

One read-only projection over the registries that ALREADY own each fact:

* ``services.capability_catalog`` — capability declarations, schemas,
  handlers, execution/confirmation/composability contracts;
* ``services.tool_schemas`` + ``services.tool_router`` — legacy tool schemas
  and the real dispatch table (actual registered handler);
* ``services.direct_capabilities`` / ``services.direct_l1`` — capability
  allowlist, announce set and capability→command registry links;
* ``services.capability_registry`` — live availability readiness
  (module/key/quota/provider/outcome), with no network probes;
* ``services.action_policy`` / ``services.diagnostic_policy`` — effect,
  authorization class and private-diagnostic visibility;
* ``services.shop_catalog`` + ``services.shop_context`` +
  ``services.shop_commercial_display`` — product and moderation-action
  contracts, effective configured prices, payment modes, per-viewer owner
  privilege, real executor/cancel registration;
* ``services.shop_moderation_intent`` — moderation action capabilities and
  reverse/restore directions;
* ``services.current_state`` — the SAME active-vote summary read by the turn;
* ``services.bot_commands`` + ``services.command_registry`` — user-facing
  command entrypoints.

There is no second registry, no static capability table and no authorial
prompt text here.  New ``CapabilityDeclaration`` registrations appear in the
self-view immediately; unregistered/disabled declarations disappear or turn
unavailable.  The projection only renders role-sized DATA blocks:

* planner — compact index/status plus the question-vs-action contract;
* writer — compact truth index plus detailed contracts for the mechanisms the
  L1 plan/active state actually references;
* detail lookup — the existing ``get_current_state`` read-only tool supports
  ``scope="capabilities"`` for full machine-readable contracts on demand.

Final authorization, price, vote and execution checks remain in the existing
server execution layers; this module never mutates state, buys, votes, applies
moderation or calls a provider.
"""
from __future__ import annotations

import dataclasses
import inspect
import json
import logging
import re
from contextvars import ContextVar
from typing import Any, Iterable, Mapping

logger = logging.getLogger(__name__)

# Static registration metadata cache (schemas, declarations, tool→cap maps and
# parsed tool contracts). Invalidated whenever capability_catalog syncs
# registrations; a cheap signature also guards direct registry changes.
_STATIC_CACHE: dict[str, Any] = {}
_TURN_TRUTH: ContextVar[Any] = ContextVar(
    "self_capability_turn_truth", default=None)

TAG_OPEN = "<Self_Capability_Truth>"
TAG_CLOSE = "</Self_Capability_Truth>"

STATUS_READY = "ready"
STATUS_DISABLED = "disabled"
STATUS_UNSUPPORTED = "unsupported"
STATUS_UNKNOWN = "unknown"
STATUS_NOT_CONFIGURED = "not_configured"
STATUS_UNAVAILABLE = "unavailable"
STATUS_TEMPORARILY = "temporarily_unavailable"
STATUS_QUOTA = "quota_exhausted"

_STATUS_LABELS = {
    STATUS_READY: "доступно",
    STATUS_DISABLED: "сейчас отключено",
    STATUS_UNSUPPORTED: "не поддерживается",
    STATUS_UNKNOWN: "нужна проверка (состояние неизвестно)",
    STATUS_NOT_CONFIGURED: "не настроено",
    STATUS_UNAVAILABLE: "недоступно",
    STATUS_TEMPORARILY: "временно недоступно",
    STATUS_QUOTA: "лимит исчерпан",
}

def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _first_sentence(value: Any) -> str:
    text = _clean(value)
    if not text:
        return ""
    match = re.search(r"(?<=[.!?])\s+", text)
    return (text[:match.start()] if match else text).strip()


def _status_label(status: str) -> str:
    return _STATUS_LABELS.get(str(status or ""), str(status or "неизвестно"))


def _viewer_is_admin(user_id: int | None) -> bool:
    if user_id is None:
        return False
    try:
        from services import chat_access, hot_config
        cache = hot_config.get_config_cache()
        return bool(chat_access.is_admin_with_cache(int(user_id), cache))
    except Exception:      # noqa: BLE001 - identity check must not break turn
        try:
            from config.settings import settings
            return int(user_id) == int(settings.ADMIN_USER_ID)
        except Exception:
            return False


def _resolve_shop_service():
    try:
        from handlers import shop_panel as _panel
        service = _panel.get_shop_panel_service()
        if service is not None:
            return service
    except Exception:      # noqa: BLE001
        pass
    try:
        from handlers import shop as _shop
        return _shop.get_shop_service()
    except Exception:      # noqa: BLE001
        return None


async def _resolve_catalog(chat_id, catalog=None):
    if catalog is not None:
        return catalog
    service = _resolve_shop_service()
    if service is not None:
        try:
            getter = getattr(service, "catalog_for", None)
            if callable(getter):
                value = getter(chat_id)
                if hasattr(value, "__await__"):
                    value = await value
                if value is not None:
                    return value
            value = getattr(service, "catalog", None)
            if value is not None and getattr(value, "products", None):
                return value
        except Exception:      # noqa: BLE001
            logger.info("[self-capability] panel catalog unavailable",
                        exc_info=True)
    try:
        from services import shop_config
        resolver = shop_config.get_shop_config_resolver()
        if resolver is not None:
            return await resolver.catalog(chat_id)
    except Exception:      # noqa: BLE001
        logger.info("[self-capability] resolver catalog unavailable",
                    exc_info=True)
    return None


def _schema_by_tool() -> dict[str, dict]:
    out: dict[str, dict] = {}
    try:
        from services import tool_schemas
        for entry in getattr(tool_schemas, "TOOL_CALLING_TOOLS", ()) or ():
            if not isinstance(entry, Mapping):
                continue
            fn = entry.get("function") or {}
            if not isinstance(fn, Mapping):
                continue
            name = str(fn.get("name") or "").strip()
            if name:
                out[name] = dict(entry)
    except Exception:      # noqa: BLE001
        pass
    return out


def _schema_params(schema: Mapping | None) -> dict[str, Any]:
    if not isinstance(schema, Mapping):
        return {"properties": {}, "required": [], "all": {}}
    fn = schema.get("function") or {}
    params = fn.get("parameters") or {} if isinstance(fn, Mapping) else {}
    if not isinstance(params, Mapping):
        params = {}
    props = params.get("properties") or {}
    if not isinstance(props, Mapping):
        props = {}
    required = tuple(str(x) for x in (params.get("required") or ())
                     if str(x or "").strip())
    out_props: dict[str, dict] = {}
    for name, spec in props.items():
        if not isinstance(spec, Mapping):
            spec = {"type": str(spec)}
        info = {
            "type": spec.get("type") or "",
            "required": str(name) in required,
            "description": _clean(spec.get("description")),
        }
        for key in ("enum", "default", "minimum", "maximum", "items"):
            if key in spec:
                value = spec.get(key)
                info[key] = (list(value) if isinstance(value, tuple)
                             else value)
        if isinstance(spec.get("properties"), Mapping):
            info["properties"] = spec.get("properties")
        out_props[str(name)] = info
    return {
        "properties": out_props,
        "required": list(required),
        "optional": [name for name in out_props if name not in required],
        "all": dict(params),
    }


def _tool_input_forms(schema: Mapping | None, explicit=()) -> tuple[str, ...]:
    if explicit:
        return tuple(dict.fromkeys(str(x) for x in explicit if str(x).strip()))
    text_parts: list[str] = []
    props: dict = {}
    if isinstance(schema, Mapping):
        fn = schema.get("function") or {}
        if isinstance(fn, Mapping):
            text_parts.append(str(fn.get("description") or ""))
        params = fn.get("parameters") or {} if isinstance(fn, Mapping) else {}
        props = params.get("properties") or {} if isinstance(params, Mapping) else {}
        if isinstance(props, Mapping):
            for name, spec in props.items():
                text_parts.append(str(name))
                if isinstance(spec, Mapping):
                    text_parts.append(str(spec.get("description") or ""))
                    text_parts.append(str(spec.get("enum") or ""))
    text = " ".join(text_parts).lower()
    forms: list[str] = ["natural_message"]
    if re.search(r"\b(prompt|description|query|text|claim)\b", text):
        forms.append("text_description")
    if re.search(r"\b(reply|replied|reply_to_message_id|message_id)\b", text):
        forms.append("reply")
    if re.search(r"\b(link|url|http|https)\b", text):
        forms.append("link")
    if re.search(r"\b(image|photo|picture)\b", text):
        forms.extend(["image", "media"])
    if re.search(r"\b(video|clip)\b", text):
        forms.extend(["video", "media"])
    if re.search(r"\b(audio|voice)\b", text):
        forms.extend(["audio", "media"])
    if re.search(r"\b(media|file|document|attachment|asset)\b", text):
        forms.append("media")
    if re.search(r"\b(participant|username|alias|person|author)\b", text):
        forms.append("participant")
    return tuple(dict.fromkeys(forms))


def _tool_execution_kinds(decl, *, default=("one_shot",)) -> tuple[str, ...]:
    if decl is not None and getattr(decl, "execution_kinds", ()):
        return tuple(decl.execution_kinds)
    return tuple(default)


def _extract_tool_contract(name: str, schema: Mapping | None) -> dict[str, Any]:
    params = _schema_params(schema)
    fn = (schema or {}).get("function") or {}
    return {
        "name": name,
        "description": _clean(fn.get("description")),
        "parameters": params,
        "schema": dict(schema) if isinstance(schema, Mapping) else {},
    }


def invalidate_static_cache() -> None:
    """Drop cached registration metadata after catalog/tool-registry changes."""
    _STATIC_CACHE.clear()


def _static_signature():
    try:
        from services import capability_catalog, tool_schemas
        from services import direct_capabilities as dc
        from services import diagnostic_policy as dp
        schemas = tuple(
            (str(((e or {}).get("function") or {}).get("name") or ""),
             id(e))
            for e in (getattr(tool_schemas, "TOOL_CALLING_TOOLS", ()) or ())
            if isinstance(e, Mapping))
        decls = tuple(
            (str(getattr(d, "capability_id", "") or ""),
             str(getattr(d, "tool_name", "") or ""), id(d))
            for d in capability_catalog.declarations())
        cap_tools = tuple(
            (str(k), tuple(str(x) for x in (v or ())))
            for k, v in sorted(
                (getattr(dc, "CAPABILITY_TOOLS", {}) or {}).items()))
        diag_tools = tuple(
            (str(k), str(v)) for k, v in sorted(
                (getattr(dp, "TOOL_CAPABILITIES", {}) or {}).items()))
        return (schemas, decls, cap_tools, diag_tools)
    except Exception:      # noqa: BLE001
        return ()


def _static_metadata() -> dict[str, Any]:
    """Registration-lifetime metadata derived from canonical registries.

    Only static registration/contract facts live here.  Dynamic configuration,
    gates, availability, prices and votes are re-read on every build from the
    canonical owners' own caches.
    """
    sig = _static_signature()
    cached = _STATIC_CACHE.get("metadata")
    if cached is not None and cached.get("signature") == sig:
        return cached["data"]
    from services import diagnostic_policy as dp
    from services import direct_capabilities as dc
    schema_by = _schema_by_tool()
    tool_to_cap: dict[str, str] = dict(
        getattr(dc, "TOOL_CAPABILITY", {}) or {})
    try:
        tool_to_diag = dict(
            getattr(dp, "TOOL_CAPABILITIES", {}) or {})
    except Exception:      # noqa: BLE001
        tool_to_diag = {}
    try:
        declarations = list(capability_catalog_declarations())
    except Exception:      # noqa: BLE001
        declarations = []
    ordered: list[str] = []
    declarations_by_cap: dict[str, list] = {}
    declarations_by_tool: dict[str, Any] = {}
    for decl in declarations:
        cap = str(getattr(decl, "capability_id", "") or "")
        if cap and cap not in ordered:
            ordered.append(cap)
        declarations_by_cap.setdefault(cap, []).append(decl)
        tool = str(getattr(decl, "tool_name", "") or "")
        if tool:
            declarations_by_tool[tool] = decl
    for cap in getattr(dc, "CAPABILITY_TOOLS", {}) or {}:
        if cap not in ordered:
            ordered.append(cap)
    for tool in schema_by:
        cap = tool_to_cap.get(tool)
        if not cap:
            cap = tool_to_diag.get(tool, tool)
        tool_to_cap[tool] = cap
        if cap not in ordered:
            ordered.append(cap)
    tools_by_cap: dict[str, list[str]] = {}
    for tool, cap in tool_to_cap.items():
        tools_by_cap.setdefault(cap, []).append(tool)
    for decl in declarations:
        cap = str(decl.capability_id)
        tool = str(decl.tool_name)
        tools_by_cap.setdefault(cap, [])
        if tool not in tools_by_cap[cap]:
            tools_by_cap[cap].append(tool)
    contracts_by_tool = {
        tool: _extract_tool_contract(tool, schema)
        for tool, schema in schema_by.items()
    }
    data = {
        "schema_by": schema_by,
        "tool_to_cap": tool_to_cap,
        "ordered_caps": tuple(ordered),
        "declarations": tuple(declarations),
        "declarations_by_cap": declarations_by_cap,
        "declarations_by_tool": declarations_by_tool,
        "tools_by_cap": tools_by_cap,
        "contracts_by_tool": contracts_by_tool,
    }
    _STATIC_CACHE["metadata"] = {"signature": sig, "data": data}
    return data


def _legacy_tool_maps():
    meta = _static_metadata()
    return (meta["schema_by"], meta["tool_to_cap"],
            meta["ordered_caps"], meta["declarations"])


def capability_catalog_declarations():
    from services import capability_catalog
    return capability_catalog.declarations()


def _tool_handler_info(cap: str, tools: Iterable[str], decls_by_tool: Mapping) -> dict:
    refs: list[str] = []
    registered_all = bool(list(tools) or decls_by_tool)
    for tool in tools:
        decl = decls_by_tool.get(tool)
        if decl is not None:
            handler = None
            try:
                from services import capability_catalog
                handler = capability_catalog.get_handler(tool)
            except Exception:      # noqa: BLE001
                handler = None
            ok = handler is not None and getattr(decl, "handler", None) is not None
            if ok:
                raw = getattr(decl, "handler", None)
                refs.append(raw if isinstance(raw, str)
                            else f"callable:{type(raw).__name__}")
            else:
                registered_all = False
            continue
        try:
            from services import tool_router
            ok = bool(tool_router.registered_tool_handler(tool))
            if ok:
                method = tool_router.TOOL_DISPATCH_METHODS.get(tool, "")
                refs.append(f"services.tool_router:{method}")
            else:
                registered_all = False
        except Exception:      # noqa: BLE001
            registered_all = False
    return {"registered": registered_all,
            "references": tuple(dict.fromkeys(refs))}


def _diagnostic_capability_info(capability_id: str,
                                tools: Iterable[str]) -> tuple[str, str]:
    """(diagnostic data_class, diagnostic capability id) for a tool/cap."""
    try:
        from services import diagnostic_policy as dp
        for tool in tools:
            cap = dp.TOOL_CAPABILITIES.get(tool)
            if cap:
                info = dp.CAPABILITY_MAP.get(cap)
                if info is not None:
                    return str(info.data_class), str(cap)
    except Exception:      # noqa: BLE001
        pass
    return "", ""


def _is_private_data_class(data_class: str) -> bool:
    return str(data_class or "") in ("PROMPT_CONTENT", "OTHER_CHAT_DATA",
                                     "SECRET_VALUE")


async def _make_tool_view(cap: str, *, declarations: list, tools: list[str],
                          schema_by: Mapping[str, Mapping], chat_id,
                          viewer_is_admin: bool,
                          active_tool_names: set[str] | None,
                          contracts_by_tool: Mapping[str, dict] | None = None
                          ) -> "CapabilityView | None":
    from services import action_policy
    from services import capability_catalog
    from services import capability_registry
    from services import direct_capabilities as dc

    decls_by_tool: dict[str, Any] = {}
    for decl in declarations:
        decls_by_tool[str(decl.tool_name)] = decl
    # All declared tools plus legacy tools mapped to this capability.
    all_tools: list[str] = []
    for decl in declarations:
        tool = str(getattr(decl, "tool_name", "") or "")
        if tool and tool not in all_tools:
            all_tools.append(tool)
    for tool in tools:
        if tool and tool not in all_tools:
            all_tools.append(tool)
    if not all_tools and not declarations:
        return None

    title = ""
    purpose = ""
    input_forms_decl: tuple[str, ...] = ()
    execution_decl: tuple[str, ...] = ()
    composable_decl = None
    confirmation_decl = ""
    payment_decl = ""
    result_semantics = ""
    cancel_decl = modify_decl = restore_decl = None
    internal = False
    for decl in declarations:
        title = title or _clean(getattr(decl, "title", "")
                               or getattr(decl, "label", ""))
        purpose = purpose or _clean(getattr(decl, "purpose", ""))
        input_forms_decl = input_forms_decl or tuple(
            getattr(decl, "input_forms", ()) or ())
        execution_decl = execution_decl or tuple(
            getattr(decl, "execution_kinds", ()) or ())
        if composable_decl is None:
            composable_decl = getattr(decl, "composable", None)
        confirmation_decl = confirmation_decl or _clean(
            getattr(decl, "confirmation", ""))
        payment_decl = payment_decl or _clean(getattr(decl, "payment", ""))
        result_semantics = result_semantics or _clean(
            getattr(decl, "result_semantics", ""))
        if cancel_decl is None:
            cancel_decl = getattr(decl, "cancel_supported", None)
        if modify_decl is None:
            modify_decl = getattr(decl, "modify_supported", None)
        if restore_decl is None:
            restore_decl = getattr(decl, "restore_supported", None)
        internal = bool(internal or getattr(decl, "internal", False))

    # Diagnostic privacy: prompt/other-chat/secret capabilities are not
    # advertised to ordinary members.
    diag_class, diag_cap = _diagnostic_capability_info(cap, all_tools)
    if diag_class and _is_private_data_class(diag_class) and not viewer_is_admin:
        return None
    if internal and not viewer_is_admin:
        return None

    contracts = [
        (contracts_by_tool or {}).get(t)
        or _extract_tool_contract(t, schema_by.get(t))
        for t in all_tools]
    if not title:
        title = _clean(dc.CAPABILITY_LABELS.get(cap, "")) \
            or _clean(capability_registry.CAPABILITY_METADATA.get(cap, {}).get(
                "title", "")) or cap
    if not purpose:
        purpose = _first_sentence(
            " ".join(c["description"] for c in contracts if c["description"]))
    if not purpose:
        purpose = title
    input_forms = input_forms_decl or _tool_input_forms(
        schema_by.get(all_tools[0]) if all_tools else None)
    execution_kinds = _tool_execution_kinds(
        declarations[0] if declarations else None)

    # Resolve readiness through the canonical registry.  Quota/paid-media
    # capabilities are projected from the canonical turn announcement set
    # instead of live resolve: resolve would consult quotas or provider
    # discovery on every ordinary turn, which the P0-A contract forbids.
    # Their final availability/payment checks stay in the server execution
    # layer.  Other capabilities keep their live registry state.
    meta_auth = str(capability_registry.CAPABILITY_METADATA.get(
        cap, {}).get("auth_class", "") or "")
    quota_sensitive = bool(
        meta_auth == capability_registry.AUTH_PAID_MEDIA
        or any(str(getattr(decl, "auth_class", "") or "")
               == capability_registry.AUTH_PAID_MEDIA
               or bool(getattr(decl, "metered", False))
               for decl in declarations))
    state = None
    if diag_cap and diag_cap not in getattr(dc, "CAPABILITY_TOOLS", {}):
        # Diagnostic-only capability (e.g. prompt readback) has no separate
        # capability registry builder; its real existence is schema+handler+
        # announce set (the execution policy still guards every request).
        tool = all_tools[0] if all_tools else ""
        declared = bool(tool and await _is_tool_active_for_chat(tool, chat_id))
        state = capability_registry.CapabilityState(
            capability_id=cap, title=title,
            actions=tuple(all_tools), executor="services.tool_router",
            tool_name=tool if declared else "",
            inputs=tuple((schema_by.get(tool) or {}).get("function", {})
                         .get("parameters", {}).get("properties", {}).keys()),
            status=(capability_registry.STATUS_READY if declared
                    else capability_registry.STATUS_DISABLED),
            reason_code=("announced" if declared else "tool_not_active"),
            source="runtime", declared=declared, tryable=declared)
    elif quota_sensitive:
        # Never derive readiness from tool announcement alone: reuse a fresh
        # canonical cached state or the canonical cheap config/unknown preview
        # (no quota query / provider discovery on an ordinary turn).
        try:
            state = await capability_registry.preview(cap, chat_id)
        except Exception:      # noqa: BLE001
            logger.info("[self-capability] preview failed | %s", cap,
                        exc_info=True)
            state = None
    else:
        try:
            state = await capability_registry.resolve(cap, chat_id)
        except Exception:      # noqa: BLE001
            logger.info("[self-capability] registry resolve failed | %s",
                        cap, exc_info=True)
            state = None
    status = str(getattr(state, "status", "") or STATUS_UNKNOWN)
    reason = str(getattr(state, "reason_code", "") or "")
    detail = str(getattr(state, "detail", "") or "")
    gates = tuple(getattr(state, "gates", ()) or ())
    output_types = tuple(getattr(state, "output_types", ()) or ())
    source = "capability_registry"
    if state is None:
        status = STATUS_UNKNOWN
        reason = "registry_unavailable"
    handler = _tool_handler_info(cap, all_tools, decls_by_tool)
    if not handler.get("registered"):
        status = STATUS_UNSUPPORTED
        reason = "handler_missing"
        detail = "handler_unresolved"
        source = "tool_router+capability_catalog"
    if (active_tool_names is not None and all_tools
            and status == STATUS_READY
            and not any(t in active_tool_names for t in all_tools)):
        status = STATUS_DISABLED
        reason = "tool_not_active"
        detail = "not_announced_turn"
    if declarations:
        source = "services.capability_catalog"
    elif all_tools:
        source = "services.tool_schemas+services.action_policy"

    auth_class = ""
    for decl in declarations:
        auth_class = str(getattr(decl, "auth_class", "") or "")
        if auth_class:
            break
    if not auth_class:
        try:
            for tool in all_tools:
                cls = action_policy.classify_tool(tool)
                if getattr(cls, "auth_class", ""):
                    auth_class = str(cls.auth_class)
                    break
        except Exception:      # noqa: BLE001
            auth_class = ""
    if not auth_class:
        auth_class = str(capability_registry.CAPABILITY_METADATA.get(
            cap, {}).get("auth_class", "") or "")
    auth_requirement = ""
    try:
        auth_requirement = str(
            action_policy.AUTH_CLASS_REQUIREMENT.get(auth_class, "") or "")
    except Exception:      # noqa: BLE001
        pass
    requires_privilege = bool(
        auth_class == "admin"
        or (diag_class and _is_private_data_class(diag_class)))
    try:
        grant_classes = set(action_policy.GRANT_AUTH_CLASSES)
    except Exception:      # noqa: BLE001
        grant_classes = set()
    if auth_class in grant_classes:
        auth_requirement = auth_requirement or "grant"

    effect = ""
    for decl in declarations:
        effect = str(getattr(decl, "effect", "") or "")
        if effect:
            break
    if not effect:
        effect = str(capability_registry.CAPABILITY_METADATA.get(
            cap, {}).get("effect", "") or "")
    output_types = output_types or tuple(
        getattr(declarations[0], "output_types", ()) if declarations else ())
    if not result_semantics:
        result_semantics = " ".join(
            c["description"] for c in contracts if c["description"])[:800]
    if not result_semantics:
        result_semantics = purpose

    if composable_decl is None:
        composable = bool(
            not internal
            and auth_class not in ("admin",)
            and auth_class not in grant_classes
            and not any(getattr(d, "critical", False)
                        for d in declarations))
    else:
        composable = bool(composable_decl)

    if effect in ("read", "download", "diagnose"):
        cancel_decl = False if cancel_decl is None else cancel_decl
        modify_decl = False if modify_decl is None else modify_decl
        restore_decl = False if restore_decl is None else restore_decl

    payment_mode = payment_decl or (
        "quota" if (getattr(state, "auth_class", "") == "paid_media"
                    or capability_registry.CAPABILITY_METADATA.get(
                        cap, {}).get("auth_class") == "paid_media"
                    or any(getattr(d, "metered", False)
                           for d in declarations))
        else "none")
    payment = {
        "mode": payment_mode,
        "required": bool(payment_mode in ("paid_media", "quota", "shop")),
        "note": ("стоимость/квота проверяются сервером при исполнении"
                 if payment_mode not in ("none",) else ""),
    }

    state_dict = (state.as_dict() if hasattr(state, "as_dict") else {})
    view = CapabilityView(
        id=cap,
        title=title,
        kind="tool",
        source=source,
        purpose=purpose,
        short_purpose=_first_sentence(purpose),
        status=status,
        available=(status == STATUS_READY and bool(handler.get("registered"))),
        reason_code=reason,
        detail=detail,
        registered=True,
        handler=handler,
        invocation={
            "description": purpose,
            "how_to": "",
            "tools": contracts,
            "input_forms": input_forms,
            "entrypoints": {"natural_message": True, "tool_call": True,
                            "commands": []},
        },
        execution={
            "kinds": execution_kinds,
            "effect": effect,
            "mode": "model_tool_call",
            "semantics": result_semantics,
        },
        composability={
            "in_task": composable,
            "note": ("может входить в составное поручение, если это "
                     "разрешает действующая политика поручений"
                     if composable else
                     "не заявляется как шаг свободного составного поручения"),
        },
        authorization={
            "auth_class": auth_class,
            "requirement": auth_requirement,
            "requires_privilege": requires_privilege,
            "viewer_allowed": (viewer_is_admin if requires_privilege
                               else True),
            "final_check": "server action/diagnostic policy",
            "diagnostic_class": diag_class,
        },
        payment=payment,
        vote={"required": False},
        confirmation={
            "required": bool(confirmation_decl not in (
                "", "none", "explicit_turn")),
            "mode": confirmation_decl or "server_policy",
        },
        limits={
            "gates": gates,
            "inputs": tuple(getattr(state, "inputs", ()) or ()),
            "last_result": str(getattr(state, "last_result", "") or ""),
            "last_result_code": str(getattr(state, "last_result_code", "") or ""),
        },
        result={
            "kinds": output_types or ("text",),
            "semantics": result_semantics,
        },
        lifecycle={
            "cancel": cancel_decl,
            "modify": modify_decl,
            "restore": restore_decl,
        },
        inputs=tuple(getattr(state, "inputs", ()) or ()),
        input_forms=input_forms,
        execution_kinds=execution_kinds,
        active_facts={"registry_state": state_dict},
    )
    return view


async def _is_tool_active_for_chat(tool_name: str, chat_id) -> bool:
    try:
        from services import capability_catalog as cc
        if cc.declaration_for_tool(tool_name) is not None:
            if not await cc.is_tool_enabled_for_chat(tool_name, chat_id):
                return False
        from services import tool_schemas
        return any(
            str(((t or {}).get("function") or {}).get("name") or "") ==
            tool_name for t in await tool_schemas.active_tools_for_chat(chat_id)
        )
    except Exception:      # noqa: BLE001
        return False


@dataclasses.dataclass(frozen=True)
class CapabilityView:
    id: str
    title: str
    kind: str
    source: str
    purpose: str
    short_purpose: str
    status: str
    available: bool
    reason_code: str = ""
    detail: str = ""
    registered: bool = True
    handler: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    invocation: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    execution: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    composability: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    authorization: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    payment: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    vote: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    confirmation: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    limits: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    result: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    lifecycle: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    inputs: tuple[str, ...] = ()
    input_forms: tuple[str, ...] = ()
    execution_kinds: tuple[str, ...] = ()
    active_facts: Mapping[str, Any] = dataclasses.field(default_factory=dict)
    details: Mapping[str, Any] = dataclasses.field(default_factory=dict)

    @property
    def status_label(self) -> str:
        return _status_label(self.status)

    def as_dict(self) -> dict[str, Any]:
        def _jsonable(value):
            if isinstance(value, tuple):
                return [_jsonable(v) for v in value]
            if isinstance(value, Mapping):
                return {str(k): _jsonable(v) for k, v in value.items()}
            if isinstance(value, list):
                return [_jsonable(v) for v in value]
            return value
        return {
            "id": self.id,
            "title": self.title,
            "kind": self.kind,
            "source": self.source,
            "purpose": self.purpose,
            "short_purpose": self.short_purpose,
            "status": self.status,
            "status_label": self.status_label,
            "available": bool(self.available),
            "reason_code": self.reason_code,
            "detail": self.detail,
            "registered": bool(self.registered),
            "handler": _jsonable(self.handler),
            "invocation": _jsonable(self.invocation),
            "execution": _jsonable(self.execution),
            "composability": _jsonable(self.composability),
            "authorization": _jsonable(self.authorization),
            "payment": _jsonable(self.payment),
            "vote": _jsonable(self.vote),
            "confirmation": _jsonable(self.confirmation),
            "limits": _jsonable(self.limits),
            "result": _jsonable(self.result),
            "lifecycle": _jsonable(self.lifecycle),
            "inputs": list(self.inputs),
            "input_forms": list(self.input_forms),
            "execution_kinds": list(self.execution_kinds),
            "active_facts": _jsonable(self.active_facts),
            "details": _jsonable(self.details),
        }


def _price_labels_for_effective(effective, spec, *, owner_privilege: bool) -> dict:
    from services.shop_commercial_display import (
        duration_text_short, product_privilege_label,
    )
    if effective is None:
        return {
            "state": "unavailable", "mode": "unavailable",
            "required": False, "public_label": "Недоступно",
            "payable_label": "Недоступно", "privilege_label": "",
            "public_xtr": None, "payable_xtr": None,
            "payment_mode": "", "pricing_mode": "", "tiers": [],
        }
    from services.shop_catalog import PriceState, PricingMode
    enabled = bool(getattr(effective, "enabled", False))
    price_state = str(getattr(getattr(effective, "price_state", None),
                              "value", getattr(effective, "price_state", ""))
                      or "")
    pricing_mode = str(getattr(getattr(effective, "pricing_mode", None),
                               "value", getattr(effective, "pricing_mode", ""))
                       or "")
    payment_mode = str(getattr(effective, "payment_mode", "")
                       or ("paid" if pricing_mode != "free" else "free"))
    issue = _clean(getattr(effective, "pricing_issue", ""))
    tiers_out: list[dict] = []
    public_values: list[int] = []
    public_parts: list[str] = []
    can_purchase = bool(enabled and price_state == "configured"
                        and not issue)
    if can_purchase and getattr(effective, "tiers", None):
        for tier in effective.tiers:
            try:
                supported = bool(effective.tier_supported(tier))
                price = tier.tier_effective_price(
                    tier, active_restriction_seconds=0,
                    active_indefinite=False) if hasattr(
                        tier, "tier_effective_price") else None
            except Exception:      # noqa: BLE001
                supported, price = False, None
            label = _clean(getattr(tier, "display_name", "")
                           or getattr(tier, "label", ""))
            if not label:
                if bool(getattr(tier, "indefinite", False)):
                    label = "бессрочно"
                else:
                    label = duration_text_short(getattr(tier, "duration_seconds",
                                                        None))
            if price is None:
                price_label = "цена не указана"
            elif int(price) == 0:
                price_label = "Бесплатно"
            else:
                price_label = f"{int(price)} ★"
            if supported:
                if isinstance(price, int):
                    public_values.append(int(price))
                if label:
                    public_parts.append(f"{label} — {price_label}")
                else:
                    public_parts.append(price_label)
            tiers_out.append({
                "label": label, "price_xtr": (None if price is None
                                              else int(price)),
                "price_label": price_label, "supported": supported,
                "indefinite": bool(getattr(tier, "indefinite", False)),
            })
        if not public_parts:
            can_purchase = False
    elif can_purchase:
        price = getattr(effective, "price_xtr", None)
        if price is None:
            can_purchase = False
        else:
            public_values.append(int(price))
            public_parts.append("Бесплатно" if int(price) == 0
                                else f"{int(price)} ★")
    if pricing_mode == "free" or payment_mode == "free":
        # Free mode makes every enabled service free without touching saved
        # tariffs; price display still respects missing/invalid config.
        if enabled and price_state == "configured" and not issue:
            public_parts = ["Бесплатно"]
            public_values = [0]
            can_purchase = True
        else:
            can_purchase = False
    if not enabled:
        public_label = "Недоступно"
    elif price_state != "configured" or issue:
        public_label = "Недоступно"
    elif pricing_mode == "free" or payment_mode == "free":
        public_label = "Бесплатно"
    else:
        if tiers_out:
            public_label = "; ".join(public_parts) if public_parts else "Недоступно"
        elif public_values:
            public_label = ("Бесплатно" if public_values[0] == 0
                            else f"{public_values[0]} ★")
        else:
            public_label = "Недоступно"
    positive_public = any(v > 0 for v in public_values)
    free_for_everyone = bool(
        pricing_mode == "free" or payment_mode == "free"
        or (public_values and all(v == 0 for v in public_values)))
    privilege_label = (
        product_privilege_label(effective,
                                owner_privilege=owner_privilege)
        if (can_purchase and owner_privilege and positive_public
            and not free_for_everyone) else "")
    privilege = bool(privilege_label)
    if not can_purchase:
        state = "unavailable"
        payable_label = "Недоступно"
        payable_value = None
        required = False
    elif free_for_everyone:
        state = "free"
        payable_label = "Бесплатно"
        payable_value = 0
        required = False
    elif privilege:
        state = "privilege_free"
        payable_label = "Бесплатно"
        payable_value = 0
        required = True
    else:
        state = "paid"
        payable_label = public_label
        payable_value = (public_values[0] if len(public_values) == 1
                         else (public_values[0] if public_values else None))
        required = True
    mode = ("free" if state == "free" else
            "privilege_free" if state == "privilege_free" else
            "paid" if state == "paid" else "unavailable")
    return {
        "state": state,
        "mode": mode,
        "required": required,
        "public_label": public_label,
        "payable_label": payable_label,
        "privilege_label": privilege_label,
        "public_xtr": (public_values[0] if len(public_values) == 1 else None),
        "payable_xtr": payable_value,
        "payment_mode": payment_mode,
        "pricing_mode": pricing_mode,
        "payment_source": str(getattr(effective, "payment_source", "") or ""),
        "pricing_source": str(getattr(effective, "pricing_source", "") or ""),
        "price_state": price_state,
        "issue": issue,
        "tiers": tiers_out,
        "pack_size": getattr(effective, "pack_size", None),
        "owner_privilege": bool(owner_privilege),
        "enabled": enabled,
    }


def _action_row_price(row: Mapping | None, *, owner_privilege: bool) -> dict:
    if not row:
        return {
            "state": "unavailable", "mode": "unavailable",
            "required": False, "public_label": "Недоступно",
            "payable_label": "Недоступно", "privilege_label": "",
            "public_xtr": None, "payable_xtr": None,
            "pricing_mode": "", "tiers": [], "owner_privilege": bool(owner_privilege),
        }
    pricing_mode = _clean(row.get("pricing_mode") or row.get("mode"))
    condition = _clean(row.get("condition_label")
                       or row.get("price_label") or "")
    tiers: list[dict] = []
    for item in row.get("tiers") or ():
        if not isinstance(item, Mapping):
            continue
        label = _clean(item.get("label") or item.get("name") or "")
        price_label = _clean(item.get("price_label") or "")
        value = item.get("effective_price_xtr", item.get("price_xtr"))
        if not price_label and value is not None:
            price_label = "Бесплатно" if int(value) == 0 else f"{int(value)} ★"
        tiers.append({
            "label": label,
            "price_xtr": (None if value is None else int(value)),
            "price_label": price_label or "цена не указана",
            "indefinite": bool(item.get("indefinite", False)),
        })
    payable = row.get("payable_price_xtr")
    price = row.get("effective_price_xtr", row.get("price_xtr"))
    public_label = condition or ("Недоступно" if not row.get("available")
                                 else "Бесплатно" if price in (0, None)
                                 and row.get("available") else
                                 (f"{int(price)} ★" if price is not None
                                  else "Недоступно"))
    if not row.get("available"):
        return {
            "state": "unavailable", "mode": "unavailable",
            "required": False, "public_label": "Недоступно",
            "payable_label": "Недоступно", "privilege_label": "",
            "public_xtr": None, "payable_xtr": None,
            "pricing_mode": pricing_mode, "tiers": [],
            "owner_privilege": bool(owner_privilege),
        }
    privilege_label = _clean(row.get("privilege_label") or "")
    if tiers:
        public_label = condition or "; ".join(
            f"{t['label']} — {t['price_label']}" if t["label"]
            else t["price_label"] for t in tiers)
        paid = any(int(t["price_xtr"] or 0) > 0 for t in tiers)
        public_payable = bool(paid)
    else:
        value = None
        if price is not None:
            try:
                value = int(price)
            except (TypeError, ValueError):
                value = None
        public_payable = bool(value and value > 0)
    if privilege_label and public_payable:
        mode = "privilege_free"
        payable_label = "Бесплатно"
        required = True
        payable_xtr = 0
    elif not public_payable:
        mode = "free"
        payable_label = "Бесплатно" if condition == "Бесплатно" or not price \
            else public_label
        required = False
        payable_xtr = 0 if not price else int(price) if price is not None else 0
    else:
        mode = "paid"
        required = True
        payable_xtr = (None if payable is None else int(payable))
        payable_label = (f"{int(payable)} ★" if payable is not None
                         else public_label)
        if privilege_label:
            mode = "privilege_free"
            payable_xtr = 0
            payable_label = "Бесплатно"
    return {
        "state": mode,
        "mode": mode,
        "required": bool(required),
        "public_label": public_label,
        "payable_label": payable_label,
        "privilege_label": privilege_label,
        "public_xtr": (int(price) if isinstance(price, int) else None),
        "payable_xtr": payable_xtr,
        "pricing_mode": pricing_mode,
        "tiers": tiers,
        "owner_privilege": bool(owner_privilege),
    }


def _product_effective(catalog, spec):
    if catalog is None:
        return None
    try:
        return catalog.effective(spec.key)
    except Exception:      # noqa: BLE001
        return None


def _service_executor_info(service, product_key) -> tuple[bool | None, bool | None]:
    """(executor_registered, cancel_registered); None = source unknown."""
    provider = getattr(service, "context_provider", None) if service else None
    if provider is None:
        return None, None
    exec_method = getattr(provider, "executor_registered", None)
    cancel_method = getattr(provider, "cancel_registered", None)
    executor = None
    cancel = None
    try:
        if callable(exec_method):
            executor = bool(exec_method(product_key))
        else:
            avail = getattr(provider, "_executor_available", None)
            if callable(avail):
                executor = bool(avail(product_key))
    except Exception:      # noqa: BLE001
        executor = None
    try:
        if callable(cancel_method):
            cancel = bool(cancel_method(product_key))
    except Exception:      # noqa: BLE001
        cancel = None
    return executor, cancel


async def _product_status(spec, effective, service, chat_id,
                          action_key: str | None = None) -> tuple[str, str, str]:
    if effective is None:
        return STATUS_UNKNOWN, "catalog_unavailable", "catalog_unavailable"
    if not bool(getattr(effective, "enabled", False)):
        return STATUS_DISABLED, "product_disabled", "product_disabled"
    price_state = str(getattr(getattr(effective, "price_state", None),
                              "value", getattr(effective, "price_state", ""))
                      or "")
    issue = _clean(getattr(effective, "pricing_issue", ""))
    if issue or price_state not in ("configured", "", "missing"):
        # missing in legacy unset config stays free per catalog semantics;
        # evaluate actual pricing mode below.
        if price_state == "invalid" or issue:
            return STATUS_DISABLED, "invalid_price", issue or "invalid_price"
    executor, _cancel = _service_executor_info(service, spec.key)
    if executor is False:
        return STATUS_UNSUPPORTED, "executor_missing", "executor_not_registered"
    if spec.key.value == "image_generation":
        try:
            from services import capability_registry as _caps
            cap_state = await _caps.preview("image_generation", chat_id)
            cap_status = str(getattr(cap_state, "status", "") or "")
            if cap_status and cap_status != STATUS_READY:
                return (cap_status,
                        str(getattr(cap_state, "reason_code", "") or
                            "capability_not_ready"),
                        str(getattr(cap_state, "detail", "") or ""))
        except Exception:      # noqa: BLE001
            return STATUS_UNKNOWN, "capability_preview_unavailable", ""
    if executor is None:
        return STATUS_UNKNOWN, "executor_unknown", "executor_state_unknown"
    return STATUS_READY, "", ""


def _moderation_execution_kinds(cap, spec) -> tuple[str, ...]:
    kinds: list[str] = []
    if not bool(getattr(cap, "needs_duration", False)):
        kinds.append("one_shot")
    else:
        kinds.append("temporary")
        if bool(getattr(cap, "allows_indefinite", False)) \
                and spec is not None and bool(getattr(spec, "supports_indefinite",
                                                     False)):
            kinds.append("indefinite")
    if bool(getattr(cap, "allows_cadence", False)):
        kinds.append("periodic")
    if bool(getattr(cap, "allows_media_filter", False)):
        kinds.append("conditional")
    return tuple(dict.fromkeys(kinds)) or ("one_shot",)


def _moderation_input_forms(cap, spec) -> tuple[str, ...]:
    forms = ["natural_message"]
    if bool(getattr(cap, "needs_target_user", False)):
        forms.extend(["participant", "reply"])
    if bool(getattr(cap, "needs_reply_message", False)):
        forms.extend(["reply", "link"])
    if bool(getattr(cap, "allows_media_filter", False)):
        forms.append("media_filter")
    if bool(getattr(cap, "allows_cadence", False)):
        forms.append("cadence")
    if bool(getattr(cap, "needs_duration", False)):
        forms.extend(["duration", "indefinite"])
    return tuple(dict.fromkeys(forms))


async def _build_product_views(catalog, service, chat_id, *, viewer_is_admin: bool):
    from services.shop_catalog import (
        MODERATION_CAPABILITY_ACTION, PRODUCT_SPECS, ProductKey, PricingMode,
    )
    from services.shop_commercial_display import moderation_action_views
    from services import shop_moderation_intent as moderation
    try:
        from services import moderation_interaction as mi
        reverse = dict(getattr(mi, "REVERSE_ACTIONS", {}) or {})
    except Exception:      # noqa: BLE001
        reverse = {}

    owner_privilege = bool(viewer_is_admin)
    product_views: dict[str, CapabilityView] = {}
    specs = []
    if catalog is not None:
        try:
            specs = list(catalog.products)
        except Exception:      # noqa: BLE001
            specs = []
    if not specs:
        specs = list(PRODUCT_SPECS.values())
    action_rows_by_key: dict[str, Mapping] = {}
    if catalog is not None:
        try:
            for row in moderation_action_views(
                    catalog, owner_privilege=owner_privilege):
                key = str(row.get("key") or "").strip()
                if key:
                    action_rows_by_key[key] = row
        except Exception:      # noqa: BLE001
            action_rows_by_key = {}

    for spec in specs:
        if not hasattr(spec, "key"):
            continue
        try:
            effective = (catalog.effective(spec.key) if catalog is not None
                         else None)
        except Exception:      # noqa: BLE001
            effective = None
        status, reason, detail = await _product_status(
            spec, effective, service, chat_id)
        executor, cancel_reg = _service_executor_info(service, spec.key)
        if spec.key is ProductKey.MODERATION:
            # Moderation has no single product-level price: each canonical
            # action owns its own price/free rule.  The base product's
            # "tiers_empty" issue must not mask the action-level rows.
            if effective is None:
                status, reason, detail = (STATUS_UNKNOWN,
                                          "catalog_unavailable",
                                          "catalog_unavailable")
            elif not bool(getattr(effective, "enabled", False)):
                status, reason, detail = (STATUS_DISABLED, "product_disabled",
                                          "product_disabled")
            elif executor is False:
                status, reason, detail = (STATUS_UNSUPPORTED,
                                          "executor_missing",
                                          "executor_not_registered")
            elif executor is None:
                status, reason, detail = (STATUS_UNKNOWN,
                                          "executor_unknown",
                                          "executor_state_unknown")
            else:
                status, reason, detail = STATUS_READY, "", ""
        payment = _price_labels_for_effective(
            effective, spec, owner_privilege=owner_privilege)
        payment["scope"] = str(getattr(spec.scope, "value", spec.scope) or "")
        payment["requires_vote"] = bool(getattr(spec, "requires_vote", False))
        if getattr(spec, "requires_vote", False) and service is not None:
            try:
                ready = await service.vote_ready(chat_id)
            except Exception:      # noqa: BLE001
                ready = None
            vote_ready = None if ready is None else bool(ready)
        else:
            vote_ready = None if getattr(spec, "requires_vote", False) else True
        cancel_supported = getattr(spec, "cancel_supported", None)
        if cancel_reg is not None:
            # The executable product cancel handler is the actual fact.
            cancel_supported = bool(cancel_reg)
        event_set = {
            "product_key": spec.key.value,
            "scope": str(getattr(spec.scope, "value", spec.scope) or ""),
            "slot": str(getattr(spec.slot, "value", spec.slot) or ""),
            "requires_vote": bool(getattr(spec, "requires_vote", False)),
            "requires_prompt": bool(getattr(spec, "requires_prompt", False)),
            "supports_indefinite": bool(getattr(spec, "supports_indefinite",
                                                False)),
            "tiers_supported": bool(getattr(spec, "tiers_supported", True)),
            "min_duration_seconds": getattr(spec, "min_duration_seconds", None),
            "max_duration_seconds": getattr(spec, "max_duration_seconds", None),
            "default_duration_seconds": getattr(
                spec, "default_duration_seconds", None),
            "executor_registered": executor,
            "cancel_registered": cancel_reg,
            "effective_revision": getattr(effective, "revision", None),
            "payment_mode": payment.get("payment_mode", ""),
            "pricing_mode": payment.get("pricing_mode", ""),
        }
        if spec.key is ProductKey.MODERATION:
            # Parent moderation view + one truthful row per canonical action.
            dirs = {}
            for action_key, cap in moderation.MODERATION_CAPABILITIES.items():
                commercial = MODERATION_CAPABILITY_ACTION.get(
                    action_key, action_key)
                row = action_rows_by_key.get(commercial) or \
                    action_rows_by_key.get(action_key)
                row_price = _action_row_price(row, owner_privilege=owner_privilege)
                # Product-level disabled/executor failure closes all actions.
                if status != STATUS_READY:
                    action_status = status
                    action_reason = reason
                    action_detail = detail
                elif row is None:
                    action_status = STATUS_DISABLED
                    action_reason = "action_unavailable"
                    action_detail = "action_not_configured_or_disabled"
                else:
                    action_status = STATUS_READY
                    action_reason = ""
                    action_detail = ""
                if row is None or action_status != STATUS_READY:
                    row_price = dict(row_price)
                    row_price["state"] = "unavailable"
                    row_price["mode"] = "unavailable"
                    row_price["required"] = False
                    row_price["public_label"] = "Недоступно"
                    row_price["payable_label"] = "Недоступно"
                    row_price["privilege_label"] = ""
                    row_price["payable_xtr"] = None
                restore_actions = tuple(
                    f"moderation.{lift}" for lift, restricted in reverse.items()
                    if restricted == action_key)
                kinds = _moderation_execution_kinds(cap, spec)
                forms = _moderation_input_forms(cap, spec)
                action_id = f"moderation.{action_key}"
                dirs[action_id] = {
                    "title": _clean(cap.title) or action_key,
                    "kind": kinds,
                    "requires_duration": bool(cap.needs_duration),
                    "requires_reply_message": bool(cap.needs_reply_message),
                    "needs_target_user": bool(cap.needs_target_user),
                    "allows_cadence": bool(cap.allows_cadence),
                    "allows_media_filter": bool(cap.allows_media_filter),
                    "allows_indefinite": bool(cap.allows_indefinite),
                    "restore_actions": list(restore_actions),
                    "payment": row_price,
                }
                action_view = CapabilityView(
                    id=action_id,
                    title=_clean(cap.title) or action_key,
                    kind="moderation_action",
                    source=("services.shop_moderation_intent+"
                            "services.shop_catalog"),
                    purpose=_clean(cap.description),
                    short_purpose=_first_sentence(cap.description),
                    status=action_status,
                    available=(action_status == STATUS_READY),
                    reason_code=action_reason,
                    detail=action_detail,
                    registered=True,
                    invocation={
                        "description": _clean(cap.description),
                        "how_to": _clean(getattr(spec, "how_to", "")),
                        "action_key": action_key,
                        "input_forms": forms,
                        "entrypoints": {"natural_message": True,
                                        "tool_call": False,
                                        "commands": []},
                    },
                    execution={
                        "kinds": kinds,
                        "effect": "moderation",
                        "mode": "shop_vote_flow",
                        "semantics": ("Предложение и нативное голосование; "
                                      "эффект применяется после одобрения."),
                    },
                    composability={
                        "in_task": False,
                        "note": ("платное/голосуемое действие не входит в "
                                 "свободное составное поручение"),
                    },
                    authorization={
                        "auth_class": "moderation",
                        "requirement": "grant_or_vote",
                        "requires_privilege": False,
                        "viewer_allowed": True,
                        "final_check": "shop vote/price/ACL/target verification",
                    },
                    payment=row_price,
                    vote={"required": True, "available": vote_ready,
                          "options": []},
                    confirmation={"required": True,
                                  "mode": "preview_vote_confirm"},
                    limits={
                        "min_duration_seconds": getattr(
                            spec, "min_duration_seconds", None),
                        "max_duration_seconds": getattr(
                            spec, "max_duration_seconds", None),
                        "max_term_seconds": getattr(
                            spec, "max_term_seconds", None),
                        "allows_cadence": bool(cap.allows_cadence),
                        "allows_media_filter": bool(cap.allows_media_filter),
                        "allows_indefinite": bool(cap.allows_indefinite),
                        "requires_reply_message": bool(cap.needs_reply_message),
                    },
                    result={
                        "kinds": ("moderation_effect", "poll", "delivery"),
                        "semantics": ("Действие применяется сервером после "
                                      "одобрения голосованием и оплаты; "
                                      "обратимость — через обратное действие, "
                                      "если оно предусмотрено."),
                    },
                    lifecycle={
                        "cancel": cancel_supported,
                        "modify": getattr(spec, "modify_supported", None),
                        "restore": bool(restore_actions),
                        "restore_actions": restore_actions,
                    },
                    inputs=("action", "target", "duration",
                            "media_filter") if cap.needs_target_user else (
                        "action", "reply_message", "duration"),
                    input_forms=forms,
                    execution_kinds=kinds,
                    active_facts={
                        "action_key": action_key,
                        "owner_privilege": owner_privilege,
                        "executor_registered": executor,
                    },
                    details={"moderation": dirs[action_id]},
                )
                product_views[action_id] = action_view
            parent_id = "moderation"
            payment_parent = {
                "mode": "varies_by_action",
                "required": True,
                "public_label": "зависит от действия",
                "payable_label": "зависит от действия",
                "privilege_label": "",
                "owner_privilege": owner_privilege,
                "payment_mode": str(getattr(effective, "payment_mode", "")
                                    or "paid") if effective is not None else "",
                "pricing_mode": "",
                "requires_vote": True,
            }
            executed = executor is not None
            if executor is None and service is not None:
                executed = False
            parent_status = status
            parent_reason = reason
            parent_detail = detail
            if parent_status == STATUS_READY and not any(
                    v.kind == "moderation_action" and v.available
                    for v in product_views.values()):
                parent_status = STATUS_DISABLED
                parent_reason = "no_available_actions"
                parent_detail = "all_actions_disabled_or_unconfigured"
            p_view = CapabilityView(
                id=parent_id,
                title=_clean(getattr(spec, "title", "")) or "Модерация",
                kind="shop_product",
                source="services.shop_catalog+services.shop_moderation_intent",
                purpose=_clean(getattr(spec, "explainer", "")
                               or getattr(spec, "summary", "")),
                short_purpose=_first_sentence(
                    getattr(spec, "explainer", "")
                    or getattr(spec, "summary", "")),
                status=parent_status,
                available=(parent_status == STATUS_READY),
                reason_code=parent_reason,
                detail=parent_detail,
                registered=True,
                invocation={
                    "description": _clean(getattr(spec, "explainer", "")),
                    "how_to": _clean(getattr(spec, "how_to", "")),
                    "examples": list(getattr(spec, "examples", ()) or ()),
                    "input_forms": tuple(getattr(spec, "input_forms", ()) or ()),
                    "entrypoints": {"natural_message": True,
                                    "tool_call": False,
                                    "panel": True, "commands": []},
                },
                execution={
                    "kinds": tuple(getattr(spec, "execution_kinds", ()) or ()),
                    "effect": "moderation",
                    "mode": "action_vote",
                    "semantics": _clean(getattr(spec, "result_semantics", "")),
                },
                composability={
                    "in_task": bool(getattr(spec, "composable", False)),
                    "note": "платное/голосуемое действие оформляется отдельно",
                },
                authorization={
                    "auth_class": "moderation",
                    "requirement": "grant_or_vote",
                    "requires_privilege": False,
                    "viewer_allowed": True,
                    "final_check": "shop vote/price/ACL/target verification",
                },
                payment=payment_parent,
                vote={"required": True, "available": vote_ready,
                      "options": []},
                confirmation={"required": True,
                              "mode": "preview_vote_confirm"},
                limits={
                    "min_duration_seconds": getattr(
                        spec, "min_duration_seconds", None),
                    "max_duration_seconds": getattr(
                        spec, "max_duration_seconds", None),
                    "max_term_seconds": getattr(spec, "max_term_seconds", None),
                },
                result={
                    "kinds": ("moderation_effect", "poll", "delivery"),
                    "semantics": _clean(getattr(spec, "result_semantics", "")),
                },
                lifecycle={
                    "cancel": cancel_supported,
                    "modify": getattr(spec, "modify_supported", None),
                    "restore": bool(getattr(spec, "restore_supported", False)),
                },
                inputs=("action", "target", "duration"),
                input_forms=tuple(getattr(spec, "input_forms", ()) or ()),
                execution_kinds=tuple(getattr(spec, "execution_kinds", ()) or ()),
                active_facts={
                    "actions": [f"moderation.{a}" for a in
                                moderation.MODERATION_CAPABILITIES],
                    "executor_registered": executor,
                    "owner_privilege": owner_privilege,
                },
                details={"product": event_set,
                         "moderation": {"actions": dirs}},
            )
            product_views[parent_id] = p_view
            continue

        # Ordinary non-moderation product view.
        product_id = spec.key.value
        entry = {
            "natural_message": True,
            "tool_call": False,
            "panel": True,
            "commands": [],
        }
        view = CapabilityView(
            id=product_id,
            title=_clean(getattr(spec, "title", "")) or product_id,
            kind="shop_product",
            source="services.shop_catalog",
            purpose=_clean(getattr(spec, "explainer", "")
                           or getattr(spec, "summary", "")),
            short_purpose=_first_sentence(
                getattr(spec, "explainer", "")
                or getattr(spec, "summary", "")),
            status=status,
            available=(status == STATUS_READY),
            reason_code=reason,
            detail=detail,
            registered=True,
            invocation={
                "description": _clean(getattr(spec, "explainer", "")
                                      or getattr(spec, "summary", "")),
                "how_to": _clean(getattr(spec, "how_to", "")),
                "examples": list(getattr(spec, "examples", ()) or ()),
                "input_forms": tuple(getattr(spec, "input_forms", ()) or ()),
                "entrypoints": entry,
            },
            execution={
                "kinds": tuple(getattr(spec, "execution_kinds", ()) or ()),
                "effect": _product_effect(spec),
                "mode": "shop_checkout",
                "semantics": _clean(getattr(spec, "result_semantics", "")),
            },
            composability={
                "in_task": bool(getattr(spec, "composable", False)),
                "note": ("может использоваться как механизм в составном "
                         "поручении" if getattr(spec, "composable", False)
                         else "оформляется отдельной услугой"),
            },
            authorization={
                "auth_class": "service_request",
                "requirement": "user_turn",
                "requires_privilege": False,
                "viewer_allowed": True,
                "final_check": "shop checkout/preflight/ACL",
            },
            payment=payment,
            vote={"required": bool(getattr(spec, "requires_vote", False)),
                  "available": vote_ready, "options": []},
            confirmation={
                "required": True,
                "mode": _clean(getattr(spec, "confirmation", "")
                               or "preview_and_confirm"),
            },
            limits={
                "min_duration_seconds": getattr(
                    spec, "min_duration_seconds", None),
                "max_duration_seconds": getattr(
                    spec, "max_duration_seconds", None),
                "max_term_seconds": getattr(spec, "max_term_seconds", None),
                "default_duration_seconds": getattr(
                    spec, "default_duration_seconds", None),
                "requires_vote": bool(getattr(spec, "requires_vote", False)),
                "requires_prompt": bool(getattr(spec, "requires_prompt", False)),
                "supports_indefinite": bool(getattr(spec, "supports_indefinite",
                                                    False)),
                "tiers_supported": bool(getattr(spec, "tiers_supported", True)),
            },
            result={
                "kinds": ("delivery", "service_effect"),
                "semantics": _clean(getattr(spec, "result_semantics", "")),
                "directives": [
                    str(getattr(d, "value", d))
                    for d in (getattr(spec, "allowed_directives", ()) or ())
                ],
            },
            lifecycle={
                "cancel": cancel_supported,
                "modify": getattr(spec, "modify_supported", None),
                "restore": getattr(spec, "restore_supported", None),
            },
            inputs=("description",),
            input_forms=tuple(getattr(spec, "input_forms", ()) or ()),
            execution_kinds=tuple(getattr(spec, "execution_kinds", ()) or ()),
            active_facts={
                "args" if False else "owner_privilege": owner_privilege,
                "executor_registered": executor,
                "payment_state": payment.get("state"),
            },
            details={"product": event_set},
        )
        product_views[product_id] = view
    return product_views


def _product_effect(spec) -> str:
    directives = tuple(str(getattr(d, "value", d))
                       for d in (getattr(spec, "allowed_directives", ()) or ()))
    if any("vote" in d for d in directives):
        return "vote"
    if any("moderation" in d for d in directives):
        return "moderation"
    return "service"


async def _build_vote_view(chat_id, *, active_votes, votes_source: str) -> CapabilityView:
    from services.shop_vote_integrity import VOTE_OPTIONS
    from services.current_state import format_clock
    options = [str(x) for x in (VOTE_OPTIONS or ())]
    if active_votes is None or str(votes_source or "") != "ok":
        vote_entries: list[dict] = []
        vote_state_unknown = True
    else:
        vote_state_unknown = False
        vote_entries = []
        for vote in active_votes:
            try:
                closes = getattr(vote, "closes_at", None)
                end = dict(getattr(vote, "end", {}) or {})
                if not end and closes is not None:
                    from services import current_state as cs
                    end = cs.end_fact(closes, indefinite=False)
                item = {
                    "vote_id": str(getattr(vote, "vote_id", "") or ""),
                    "kind": str(getattr(vote, "kind", "") or ""),
                    "state": str(getattr(vote, "state", "") or ""),
                    "question": str(getattr(vote, "question", "") or ""),
                    "closes_at": closes,
                    "end_label": str(end.get("end_label") or ""),
                    "remaining_label": str(end.get("remaining_label") or ""),
                }
            except Exception:      # noqa: BLE001
                continue
            vote_entries.append(item)
    if vote_state_unknown:
        purpose = ("Наличие активных голосований сейчас недоступно для "
                   "проверки: источник недоступен. "
                   + ("Варианты опроса: " + "/".join(options) + "."
                      if options else ""))
        how_to = ("Не утверждай, что активных голосований нет: состояние "
                  "источника сейчас неизвестно.")
        status = STATUS_UNKNOWN
        reason = "votes_source_unavailable"
        detail = "current_state_votes_unavailable"
    elif vote_entries:
        titles = "; ".join(
            "«%s»" % (v["question"] or v["kind"] or "голосование")
            for v in vote_entries)
        purpose = ("Сейчас идёт голосование: " + titles +
                   ". Голосовать можно прямо в его нативном опросе "
                   "(варианты " + ", ".join(options) + "); отдельного меню "
                   "для голосования нет. Новое голосование запускается "
                   "отдельным запросом через модерацию или голосование по "
                   "личности.")
        how_to = ("Участвовать в активном голосовании — нажать вариант "
                  "в его опросе или ответить на опрос.")
        status = STATUS_READY
        reason = ""
        detail = ""
    else:
        purpose = ("Активных голосований сейчас нет; голосовать сейчас "
                   "не в чем. Новое голосование запускается только "
                   "отдельным запросом через модерацию или голосование по "
                   "личности, если это доступно.")
        how_to = ("Активных опросов сейчас нет. Когда появится новый опрос, "
                  "голосовать нужно в нём нажатием варианта.")
        status = STATUS_READY
        reason = ""
        detail = ""
    return CapabilityView(
        id="vote",
        title="Голосование",
        kind="vote",
        source="services.shop_vote_integrity+services.current_state",
        purpose=purpose,
        short_purpose=purpose,
        status=status,
        available=(status == STATUS_READY),
        reason_code=reason,
        detail=detail,
        registered=True,
        invocation={
            "description": purpose,
            "how_to": how_to,
            "input_forms": ("active_poll", "poll_vote"),
            "entrypoints": {"natural_message": False, "poll": True,
                            "commands": []},
        },
        execution={
            "kinds": ("one_shot",),
            "effect": "vote",
            "mode": "native_poll",
            "semantics": ("Голос учитывается в конкретном открытом опросе; "
                          "исход и допустимость варианта проверяет "
                          "server vote lifecycle."),
        },
        composability={"in_task": False,
                       "note": "голосование не является шагом свободного поручения"},
        authorization={"auth_class": "vote", "requirement": "native_poll_voter",
                       "requires_privilege": False, "viewer_allowed": True,
                       "final_check": "shop_vote_integrity"},
        payment={"mode": "none", "required": False, "note": ""},
        vote={"required": False, "options": options,
              "active": vote_entries,
              "state_known": not vote_state_unknown},
        confirmation={"required": False, "mode": "poll_answer"},
        limits={"options": options},
        result={"kinds": ("ballot",),
                "semantics": "Голос учтён; счётчики и итог определяет vote lifecycle."},
        lifecycle={"cancel": False, "modify": False, "restore": False},
        inputs=("poll_id", "option"),
        input_forms=("active_poll", "poll_vote"),
        execution_kinds=("one_shot",),
        active_facts={"active_votes": vote_entries,
                      "votes_source": str(votes_source or ""),
                      "state_known": not vote_state_unknown},
    )


def _command_group_entries() -> dict[str, tuple[str, ...]]:
    """Capability id → command tokens from the canonical command registry."""
    out: dict[str, list[str]] = {}
    try:
        from services import command_registry, direct_capabilities as dc
        group_cap = dict(getattr(dc, "COMMAND_GROUP_CAPABILITY", {}) or {})
        for group, tokens in getattr(command_registry, "FUNCTIONAL_COMMANDS",
                                     {}).items():
            cap = group_cap.get(group)
            if not cap:
                continue
            out.setdefault(cap, []).extend(str(t) for t in tokens)
        bare_cap = dict(getattr(dc, "BARE_COMMAND_CAPABILITY", {}) or {})
        for token in getattr(command_registry, "BARE_COMMANDS", ()):
            cap = bare_cap.get(str(token))
            if cap:
                out.setdefault(cap, []).append(str(token))
    except Exception:      # noqa: BLE001
        pass
    return {cap: tuple(dict.fromkeys(tokens))
            for cap, tokens in out.items()}


def _menu_command_entries() -> tuple[dict, ...]:
    try:
        from services import bot_commands
        getter = getattr(bot_commands, "declared_menu_commands", None)
        if callable(getter):
            return tuple(getter())
        return tuple(
            {"command": str(c.command), "description": str(c.description)}
            for c in getattr(bot_commands, "_COMMANDS", ()) or ())
    except Exception:      # noqa: BLE001
        return ()


def _resolve_dotted_callable(ref: str):
    """Resolve a canonical ``module:attr`` handler/gate reference lazily."""
    text = _clean(ref)
    module_name, sep, attr = text.partition(":")
    if not sep or not module_name or not attr:
        return None
    try:
        import importlib
        obj = importlib.import_module(module_name)
        for part in attr.split("."):
            obj = getattr(obj, part)
        return obj if callable(obj) else None
    except Exception:      # noqa: BLE001
        return None


async def _build_command_views(chat_id,
                               viewer_user_id: int | None = None
                               ) -> list[CapabilityView]:
    """User-facing menu commands derived from canonical command metadata.

    ``services.bot_commands`` owns each command description plus the real
    handler/gate module references; this builder only invokes that gate and
    resolves that handler.  No command→tool mapping or status is hardcoded
    here, and every command remains a distinct slash entrypoint.
    """
    from services import bot_commands

    out: list[CapabilityView] = []
    for item in _menu_command_entries():
        cmd = _clean(item.get("command"))
        if not cmd:
            continue
        desc = _clean(item.get("description"))
        contract = bot_commands.command_contract(cmd)
        if not contract:
            contract = {
                "handler": _clean(item.get("handler")),
                "gate": _clean(item.get("gate")),
                "source": _clean(item.get("source")),
            }
        handler_ref = _clean(contract.get("handler"))
        gate_ref = _clean(contract.get("gate"))
        handler_fn = _resolve_dotted_callable(handler_ref)
        handler_registered = callable(handler_fn)
        status = STATUS_UNKNOWN
        reason = "handler_state_unknown"
        detail = ""
        if not handler_registered:
            status = STATUS_UNSUPPORTED
            reason = "handler_missing"
            detail = "handler_unresolved"
        elif not gate_ref:
            status = STATUS_UNKNOWN
            reason = "gate_unavailable"
            detail = "gate_metadata_absent"
        else:
            gate_fn = _resolve_dotted_callable(gate_ref)
            if gate_fn is None:
                status = STATUS_UNKNOWN
                reason = "gate_unavailable"
                detail = "gate_unresolved"
            else:
                try:
                    result = gate_fn(chat_id, viewer_user_id)
                    if inspect.isawaitable(result):
                        result = await result
                    if isinstance(result, tuple):
                        ok = bool(result[0]) if result else False
                        gate_reason = str(result[1] if len(result) > 1 else "")
                        gate_detail = str(result[2] if len(result) > 2 else "")
                    else:
                        ok = bool(result)
                        gate_reason = ""
                        gate_detail = ""
                    if ok:
                        status = STATUS_READY
                        reason = ""
                        detail = ""
                    else:
                        status = STATUS_DISABLED
                        reason = gate_reason or "command_unavailable"
                        detail = gate_detail
                except Exception as exc:      # noqa: BLE001
                    status = STATUS_UNKNOWN
                    reason = "gate_error"
                    detail = type(exc).__name__
        source = "services.bot_commands"
        contract_source = _clean(contract.get("source"))
        if contract_source:
            source = f"{source}+{contract_source}"
        view = CapabilityView(
            id=f"command.{cmd}",
            title=f"/{cmd}",
            kind="command",
            source=source,
            purpose=desc or f"Команда /{cmd}",
            short_purpose=desc or f"команда /{cmd}",
            status=status,
            available=(status == STATUS_READY),
            reason_code=reason,
            detail=detail,
            registered=bool(handler_registered),
            handler={
                "registered": bool(handler_registered),
                "references": ((handler_ref,) if handler_registered else ()),
            },
            invocation={
                "description": desc,
                "how_to": f"Отправить /{cmd}",
                "input_forms": ("command",),
                "entrypoints": {"natural_message": False, "command": True,
                                "commands": [f"/{cmd}"]},
            },
            execution={"kinds": ("one_shot",), "effect": "read",
                       "mode": "slash_command", "semantics": desc},
            composability={"in_task": False,
                           "note": "команда — альтернативная точка входа"},
            authorization={"auth_class": "public_command",
                           "requirement": "none",
                           "requires_privilege": False,
                           "viewer_allowed": bool(status == STATUS_READY),
                           "final_check": gate_ref or "handler"},
            payment={"mode": "none", "required": False, "note": ""},
            vote={"required": False},
            confirmation={"required": False, "mode": "none"},
            limits={"gate": gate_ref},
            result={"kinds": ("text",), "semantics": desc},
            lifecycle={"cancel": False, "modify": False, "restore": False},
            inputs=("command",), input_forms=("command",),
            execution_kinds=("one_shot",),
        )
        out.append(view)
    return out


def _merge_products(views: list[CapabilityView],
                    product_views: Mapping[str, CapabilityView]) -> list[CapabilityView]:
    """Merge product metadata into same-id tool views (e.g. image_generation)."""
    by_id = {v.id: v for v in views}
    merged: list[CapabilityView] = []
    for view in views:
        product = product_views.get(view.id)
        if product is None:
            merged.append(view)
            continue
        # Keep tool readiness as the execution side; expose product purchase
        # price/payment/contract as a separate factual aspect of same id.
        payment = dict(product.payment)
        payment["note"] = (
            "цена/пакет относятся к покупке услуги; исполнение генерации "
            "дополнительно проверяет модуль, модель, квоту и баланс"
            if view.id == "image_generation" else
            payment.get("note", ""))
        invocation = dict(view.invocation)
        invocation["how_to"] = (product.invocation.get("how_to")
                                or invocation.get("how_to", ""))
        invocation["examples"] = list(
            product.invocation.get("examples") or ())
        invocation["product_description"] = product.purpose
        invocation["description"] = (
            (invocation.get("description") or "") +
            ("; " + product.purpose if product.purpose else ""))
        details = dict(view.details)
        details["product"] = product.as_dict()
        merged.append(dataclasses.replace(
            view,
            title=(product.title or view.title),
            purpose=(product.purpose or view.purpose),
            short_purpose=(product.short_purpose or view.short_purpose),
            payment=payment,
            invocation=invocation,
            result={"kinds": tuple(view.result.get("kinds", ())),
                    "semantics": (view.result.get("semantics")
                                  or product.result.get("semantics", ""))},
            lifecycle=dict(product.lifecycle),
            active_facts={**dict(view.active_facts),
                          "product_available": product.available,
                          "product_status": product.status,
                          "product_reason_code": product.reason_code},
            details=details,
        ))
    # Products without an existing tool view (except moderation children
    # already in map) append in registry order.
    existing = {v.id for v in merged}
    tool_merged_ids = {v.id for v in views}
    for pid, product in product_views.items():
        if pid in existing:
            continue
        if pid.startswith("moderation."):
            # action children were already included from product_views map
            merged.append(product)
        else:
            merged.append(product)
        existing.add(pid)
    return merged


async def build_truth(*, chat_id, viewer_user_id: int | None = None,
                      active_tool_names: Iterable[str] | None = None,
                      active_votes=None, votes_source: str = "",
                      catalog=None) -> "SelfCapabilityTruth":
    """Build the one read-only runtime capability truth for this turn."""
    viewer_is_admin = _viewer_is_admin(viewer_user_id)
    active_names = (None if active_tool_names is None else {
        str(t or "").strip() for t in active_tool_names if str(t or "").strip()})
    meta = _static_metadata()
    schema_by = meta["schema_by"]
    ordered_caps = meta["ordered_caps"]
    declarations_by_cap = meta["declarations_by_cap"]
    tools_by_cap = meta["tools_by_cap"]
    contracts_by_tool = meta["contracts_by_tool"]
    views: list[CapabilityView] = []
    for cap in ordered_caps:
        decls = declarations_by_cap.get(cap, [])
        tools = tools_by_cap.get(cap, [])
        if not tools and not decls:
            continue
        view = await _make_tool_view(
            cap, declarations=decls, tools=tools, schema_by=schema_by,
            chat_id=chat_id, viewer_is_admin=viewer_is_admin,
            active_tool_names=active_names,
            contracts_by_tool=contracts_by_tool)
        if view is not None:
            views.append(view)

    catalog_resolved = await _resolve_catalog(chat_id, catalog)
    service = _resolve_shop_service()
    product_views = await _build_product_views(
        catalog_resolved, service, chat_id, viewer_is_admin=viewer_is_admin)
    views = _merge_products(views, product_views)
    views.append(await _build_vote_view(
        chat_id, active_votes=active_votes, votes_source=votes_source))
    views.extend(await _build_command_views(
        chat_id, viewer_user_id=viewer_user_id))

    # Attach functional command triggers from the existing command registry
    # links; menu commands are standalone command.* views above and are not
    # force-mapped onto unrelated tool capabilities.
    command_entries = _command_group_entries()
    updated: list[CapabilityView] = []
    for view in views:
        tokens = command_entries.get(view.id)
        if not tokens:
            updated.append(view)
            continue
        entry = dict(view.invocation)
        eps = dict(entry.get("entrypoints") or {})
        eps["commands"] = list(tokens)
        entry["entrypoints"] = eps
        updated.append(dataclasses.replace(view, invocation=entry))
    # Deduplicate by id preserving order.
    final_by_id = {}
    for view in updated:
        final_by_id[view.id] = view
    truth = SelfCapabilityTruth(
        chat_id=chat_id, viewer_user_id=viewer_user_id,
        viewer_is_admin=viewer_is_admin,
        views=tuple(final_by_id.values()),
        active_votes=tuple(active_votes) if active_votes is not None else None,
        votes_source=str(votes_source or ""),
        catalog=catalog_resolved, service=service)
    return truth


@dataclasses.dataclass(frozen=True)
class SelfCapabilityTruth:
    chat_id: int
    viewer_user_id: int | None
    viewer_is_admin: bool
    views: tuple[CapabilityView, ...]
    active_votes: tuple | None = None
    votes_source: str = ""
    catalog: Any = None
    service: Any = None

    def view(self, cap_id: str) -> CapabilityView | None:
        key = str(cap_id or "").strip()
        for item in self.views:
            if item.id == key:
                return item
        return None

    def _visible(self) -> list[CapabilityView]:
        return [v for v in self.views
                if not (v.authorization.get("requires_privilege")
                        and not self.viewer_is_admin)]

    def _price_fragment(self, view: CapabilityView) -> str:
        pay = view.payment or {}
        mode = str(pay.get("mode") or "")
        if mode in ("none", ""):
            return ""
        if mode == "unavailable":
            return "; цена/доступность: Недоступно"
        if mode == "shop":
            return "; оформление и оплата — по серверному предложению"
        if mode == "paid":
            label = _clean(pay.get("public_label"))
            if pay.get("privilege_label"):
                return (f"; цена: {label} ({_clean(pay.get('privilege_label'))})")
            return f"; цена: {label}" if label else ""
        if mode == "privilege_free":
            public = _clean(pay.get("public_label"))
            return (f"; для тебя бесплатно, оплата не требуется "
                    f"(публичная цена: {public})"
                    if public else
                    "; для тебя бесплатно, оплата не требуется")
        if mode == "free":
            return "; бесплатно"
        if mode == "quota":
            return "; расходует квоту/баланс"
        return ""

    def _compact_line(self, view: CapabilityView) -> str:
        status = _status_label(view.status)
        if not view.available and view.reason_code:
            status += f" ({view.reason_code})"
        price = self._price_fragment(view)
        usage = view.short_purpose or view.purpose
        how_to = _clean(((view.invocation or {}).get("how_to")) or "")
        if (view.available and how_to
                and how_to.casefold() not in usage.casefold()):
            usage = f"{usage} Как: {how_to}"
        return f"- {view.title} ({view.id}) — {status}{price}: {usage}"

    def _planner_tool_line(self, view: CapabilityView) -> str:
        if view.kind != "tool":
            return ""
        label = view.title or view.id
        status = view.status if view.status == STATUS_READY else \
            f"{view.status}/{view.reason_code or 'no_reason'}"
        price = ""
        if "product" in (view.details or {}) or str(
                (view.payment or {}).get("mode") or "") in (
                    "paid", "privilege_free", "free"):
            price = self._price_fragment(view)
        return f"{view.id}={label}[{status}]{price}"

    def render_planner(self) -> str:
        lines: list[str] = [
            "Эти факты собраны на текущий ход и важнее любых прежних "
            "ответов бота (включая историю диалога) и «памяти» о "
            "доступности, цене или состоянии; цены и доступность ниже — "
            "для автора текущего сообщения.",
            "Обычное сообщение прямо в этот чат — основной способ "
            "пользоваться возможностями бота; /shop — лишь необязательная "
            "витрина, отдельные меню/команды/обращение к администратору не "
            "нужны.",
            "Информационный или гипотетический вопрос (как/можно ли/сколько "
            "стоит/какие условия/доступно ли/что умеешь/если бы) — это "
            "request_kind=\"ordinary\", capabilities_needed=[]: отвечай "
            "текстом, НЕ вызывай инструменты, НЕ выбирай "
            "managed_service/admin_action, не заполняй service_id/"
            "service_params и не открывай оформление. managed_service/"
            "admin_action — только когда человек прямо просит выполнить "
            "действие сейчас; capabilities_needed — только инструменты, "
            "реально вызываемые на этом ходу для данных или исполнения. "
            "Вопрос о цене, стоимости или условиях — всегда "
            "request_kind=\"ordinary\" и никогда managed_service/admin_action, "
            "даже если в нём названо действие (кик/бан/личность/генерация): "
            "не запускай оформление, чтобы узнать цену. Вопросы «как "
            "проголосовать/как воспользоваться/как это сделать/можно ли» — "
            "тоже информационные: не запускай голосование, модерацию или "
            "оформление и не заполняй action/target/service_params. Если в "
            "сообщении явно указан @username, переноси его в "
            "service_params.target_username и не подменяй цель другим "
            "участником или выдуманным target_ref.",
            "Используй только перечисленные ниже доступные механизмы и их "
            "фактическое состояние; недоступное/отключённое не обещай и не "
            "исполняй. Если человек прямо просит конкретную недоступную или "
            "отключённую возможность, не подменяй её другой доступной: укажи "
            "её id в capabilities_needed (либо оставь capabilities_needed "
            "пустым для текстового объяснения), а сервер честно откажет. "
            "Цены, сроки, голоса и полномочия проверяет сервер при "
            "исполнении.",
        ]
        # Shop/service facts: prices/payment/availability are dynamic.
        product_lines: list[str] = []
        for view in self._visible():
            if view.kind not in ("shop_product", "moderation_action",
                                 "tool", "deterministic_intent", "vote",
                                 "command"):
                continue
            if view.kind in ("tool", "command", "deterministic_intent"):
                continue
            status = _status_label(view.status)
            if not view.available and view.reason_code:
                status += f"/{view.reason_code}"
            price = self._price_fragment(view).lstrip("; ")
            suffix = f" — {price}" if price else ""
            if view.kind == "vote":
                active = view.active_facts.get("active_votes")
                if view.active_facts.get("state_known") and not active:
                    product_lines.append(
                        "Голосование: активных голосований сейчас нет; новый "
                        "опрос запускается через модерацию или голосование по "
                        "личности.")
                elif view.active_facts.get("state_known") and active:
                    titles = "; ".join(
                        f"«{a.get('question') or a.get('kind')}»"
                        for a in active if isinstance(a, Mapping))
                    product_lines.append(
                        "Голосование: сейчас идёт " + titles +
                        " — голосовать прямо в этом опросе.")
                else:
                    product_lines.append(
                        "Голосование: наличие активных опросов сейчас "
                        "недоступно для проверки.")
                continue
            if view.kind == "shop_product" and view.id == "moderation":
                product_lines.append(
                    f"{view.id}={view.title}[{status}]: "
                    + _first_sentence(view.short_purpose or view.purpose))
                continue
            if view.kind == "moderation_action":
                product_lines.append(
                    f"{view.id}={view.title}[{status}]{suffix}")
                continue
            product_lines.append(
                f"{view.id}={view.title}[{status}]{suffix}: "
                + _first_sentence(view.short_purpose or view.purpose))
        if product_lines:
            lines.append("Услуги/действия/голосование: "
                         + "; ".join(product_lines))
        tool_parts = [self._planner_tool_line(v) for v in self._visible()
                      if v.kind in ("tool", "deterministic_intent")
                      and v.id not in ("vote", "shop_service_request")]
        if tool_parts:
            lines.append("Доступные инструменты/возможности: "
                         + "; ".join(p for p in tool_parts if p))
        lines.append(
            "Оформление услуг: используй request_kind=managed_service или "
            "admin_action с service_id/service_params по контракту услуг; "
            "не выбирай shop_service_request в capabilities_needed для "
            "информационных вопросов и не запускай оформление без прямого "
            "запроса действия.")
        # Command aliases (only real registry entries).
        cmds = []
        for view in self._visible():
            eps = (view.invocation or {}).get("entrypoints") or {}
            tokens = [str(t) for t in (eps.get("commands") or ()) if str(t)]
            if tokens:
                cmds.append(f"{'/'.join(tokens)}→{view.id}")
        if cmds:
            lines.append("Команды-синонимы (если работают по реальному "
                         "состоянию): " + ", ".join(cmds))
        return ("<Self_Capability_Truth mode=\"planner\">\n"
                + "\n".join(lines) + "\n</Self_Capability_Truth>")

    def _detail_ids_from_plan(self, plan) -> list[str]:
        ids: list[str] = []
        if plan is not None:
            for attr in ("capabilities_needed",):
                for cap in getattr(plan, attr, ()) or ():
                    cap = str(cap or "").strip()
                    if cap:
                        ids.append(cap)
            for key in (getattr(plan, "capability_arguments", {}) or {}):
                key = str(key or "").strip()
                if key:
                    ids.append(key)
                    if key not in ("moderation",):
                        ids.append(f"moderation.{key}")
            free = getattr(plan, "free_task", None)
            if free is not None:
                for cap in getattr(free, "capabilities", ()) or ():
                    if str(cap or "").strip():
                        ids.append(str(cap).strip())
            diag = getattr(plan, "diagnostic_research", None)
            if diag is not None:
                for cap in getattr(diag, "capabilities", ()) or ():
                    if str(cap or "").strip():
                        ids.append(str(cap).strip())
            service_id = str(getattr(plan, "service_id", "") or "").strip()
            if service_id:
                ids.append(service_id)
            params = getattr(plan, "service_params", None)
            if params is not None:
                action = str(getattr(params, "action", "") or "").strip()
                if action:
                    ids.append(f"moderation.{action}")
        return ids

    def _detail_lines(self, view: CapabilityView) -> list[str]:
        lines = [f"### {view.title} ({view.id}) — {_status_label(view.status)}"]
        if view.reason_code or view.detail:
            lines.append(
                "state: " + "/".join(x for x in (view.reason_code, view.detail) if x))
        if view.purpose:
            lines.append("Назначение: " + view.purpose)
        inv = view.invocation or {}
        if inv.get("how_to"):
            lines.append("Как использовать: " + str(inv["how_to"]))
        forms = [str(x) for x in (view.input_forms or ()) if str(x)]
        if forms:
            lines.append("Входы: " + ", ".join(forms))
        tools = inv.get("tools") or ()
        for tool in tools:
            if not isinstance(tool, Mapping):
                continue
            lines.append("Инструмент: " + str(tool.get("name") or ""))
            if tool.get("description"):
                lines.append("Контракт: " + str(tool.get("description")))
            params = tool.get("parameters") or {}
            props = params.get("properties") or {}
            if props:
                req = set(params.get("required") or ())
                p_bits = []
                for name, info in props.items():
                    if not isinstance(info, Mapping):
                        continue
                    desc = _clean(info.get("description"))
                    flag = "обяз." if name in req else "опц."
                    p_bits.append(f"{name} ({info.get('type') or 'any'}, {flag})"
                                  + (": " + desc if desc else ""))
                lines.append("Параметры: " + "; ".join(p_bits))
        exec_info = view.execution or {}
        if exec_info.get("kinds"):
            lines.append("Режим исполнения: " + ", ".join(
                str(x) for x in exec_info.get("kinds", ())))
        if exec_info.get("semantics"):
            lines.append("Семантика: " + str(exec_info["semantics"]))
        pay = view.payment or {}
        if pay.get("mode") not in ("", "none", None):
            bits = [f"режим {pay.get('mode')}"]
            for key in ("public_label", "payable_label", "privilege_label",
                        "payment_mode", "pricing_mode"):
                if pay.get(key):
                    bits.append(f"{key}={pay.get(key)}")
            lines.append("Оплата: " + "; ".join(bits))
        if (view.vote or {}).get("required"):
            lines.append("Голосование: требуется"
                         + (", готовность опроса="
                            + str(view.vote.get("available"))
                            if view.vote.get("available") is not None else ""))
        conf = view.confirmation or {}
        if conf.get("required"):
            lines.append("Подтверждение: " + str(conf.get("mode") or "требуется"))
        auth = view.authorization or {}
        if auth:
            lines.append("Полномочия: " + ", ".join(
                f"{k}={v}" for k, v in auth.items()
                if k in ("auth_class", "requirement", "requires_privilege",
                         "viewer_allowed") and v not in ("", None)))
        life = view.lifecycle or {}
        if any(k in life for k in ("cancel", "modify", "restore")):
            lines.append("Отмена/изменение/восстановление: "
                         + ", ".join(f"{k}={life.get(k)}"
                                     for k in ("cancel", "modify", "restore")))
        active = view.active_facts or {}
        if active.get("active_votes") is not None:
            av = active.get("active_votes") or []
            if active.get("state_known") and av:
                for item in av:
                    if not isinstance(item, Mapping):
                        continue
                    lines.append(
                        f"Активное голосование: «{item.get('question')}» "
                        f"({item.get('kind')}), до {item.get('end_label') or item.get('remaining_label') or ''}")
            elif active.get("state_known"):
                lines.append("Активных голосований сейчас нет.")
            else:
                lines.append("Наличие активных голосований сейчас недоступно.")
        children = (view.details or {}).get("moderation", {}).get("actions")
        if isinstance(children, Mapping):
            lines.append(
                "Действия: " + ", ".join(sorted(children)))
        return lines

    def render_writer(self, plan=None) -> str:
        lines = [
            "Эти факты собраны на текущий ход и являются единственным "
            "источником доступности, цен, условий и полномочий для этого "
            "ответа; история диалога, прежние ответы бота и «память» — не "
            "источник текущего состояния. Если прежний ответ бота или "
            "сообщение в чате противоречит этому блоку (раньше было "
            "отключено, а сейчас доступно, или наоборот; названа цена или "
            "льгота другому участнику) — верен только этот блок. Цены, "
            "доступность и полномочия ниже рассчитаны для автора текущего "
            "сообщения: не переноси на него чужие ответы и не ссылайся на "
            "«в чате сказали»; не называй и не пересказывай прежние цены "
            "или условия из истории, которых нет в этом блоке. Если ранее "
            "в этом диалоге бот назвал другую цену или режим — не цитируй и "
            "не оправдывай старую цифру отдельным действием, отвечай сразу "
            "по текущему блоку.",
            "Правила достоверности возможностей: обычное сообщение в этот "
            "чат — основной способ; /shop — лишь необязательная витрина. "
            "Говори только то, что следует из этих фактов; не выдумывай "
            "меню, команды, права, цены, сроки, лимиты, способы и "
            "результат. Информационный/гипотетический вопрос — объясняй без "
            "исполнения. Недоступное и отключённое называй недоступным; "
            "неизвестное — честно неизвестным. Для вопроса о доступности, "
            "цене или условиях называй состояние строго из Индекса этого "
            "хода: «доступно» — можно, «отключено/недоступно» — нельзя, без "
            "оговорок из прошлых ответов. Если у возможности указано "
            "«для тебя бесплатно, оплата не требуется» — так и скажи, что "
            "тебе это бесплатно (публичную цену можно назвать отдельно), а "
            "не отвечай только публичной ценой. Цены и итог проверяет "
            "сервер.",
        ]
        visible = self._visible()
        lines.append("Индекс возможностей (фактическое состояние):")
        for view in visible:
            lines.append(self._compact_line(view))
        # Active vote specific facts (not an arbitrary poll).
        vote = self.view("vote")
        if vote is not None:
            lines.append("Голосования сейчас: "
                         + _clean(vote.purpose))
        # Detailed contracts only for mechanisms relevant to this turn
        # (selected by the L1 plan) or active vote; compact index above
        # remains the progressive-disclosure overview for everything else.
        detail_ids = self._detail_ids_from_plan(plan)
        if self.active_votes is not None and str(self.votes_source) == "ok":
            if self.active_votes:
                detail_ids.append("vote")
        elif self.votes_source:
            detail_ids.append("vote")
        seen: set[str] = set()
        detail_views: list[CapabilityView] = []
        for cap in detail_ids:
            key = str(cap or "").strip()
            if not key or key in seen:
                continue
            view = self.view(key)
            if view is None:
                # Plan may name a bare moderation action or a tool alias.
                view = self.view(f"moderation.{key}")
            if view is None:
                continue
            if view.authorization.get("requires_privilege") \
                    and not self.viewer_is_admin:
                continue
            seen.add(key)
            detail_views.append(view)
        # If the user asks an informational question the plan may not select
        # any capability; include detailed contracts for products/moderation
        # only when there is a single clearly relevant action?  Avoid lexical
        # guessing: keep the canonical compact lines rich enough (products
        # carry explainer/how_to; tools carry purpose+inputs).
        if detail_views:
            lines.append("Подробные контракты выбранных механизмов:")
            for view in detail_views:
                lines.extend(self._detail_lines(view))
        lines.append(
            "Напоминание: прежние ответы бота или сообщения в чате с другой "
            "ценой, режимом или доступностью устарели; не цитируй их даже для "
            "сравнения или объяснения другого пути — ответ строится только по "
            "этому блоку.")
        return (TAG_OPEN + "\n" + "\n".join(lines) + "\n" + TAG_CLOSE)

    def detail_payload(self, capability_id: str | None = None) -> dict:
        visible = self._visible()
        if capability_id:
            view = self.view(capability_id)
            if view is None or (view.authorization.get("requires_privilege")
                                and not self.viewer_is_admin):
                return {"status": "error", "error": "unknown_capability",
                        "capability_id": str(capability_id),
                        "chat_id": self.chat_id,
                        "viewer_user_id": self.viewer_user_id}
            return {"status": "ok", "chat_id": self.chat_id,
                    "viewer_user_id": self.viewer_user_id,
                    "capability": view.as_dict()}
        return {
            "status": "ok",
            "chat_id": self.chat_id,
            "viewer_user_id": self.viewer_user_id,
            "count": len(visible),
            "capabilities": [v.as_dict() for v in visible],
        }

    def availability_summary(self) -> dict:
        """Compact status projection shared with existing SelfModel."""
        available = []
        unavailable = []
        for view in self._visible():
            if view.available:
                available.append(view.id)
            else:
                unavailable.append(view.id)
        return {
            "available": tuple(available),
            "unavailable": tuple(unavailable),
            "count": len(available) + len(unavailable),
        }


async def context_blocks(*, chat_id, viewer_user_id=None,
                         active_tool_names=None, active_votes=None,
                         votes_source: str = "", now=None, tz_name: str = "",
                         catalog=None) -> tuple[str, str]:
    """Compatibility helper: (writer compact block, planner block)."""
    truth = await build_truth(
        chat_id=chat_id, viewer_user_id=viewer_user_id,
        active_tool_names=active_tool_names, active_votes=active_votes,
        votes_source=votes_source, catalog=catalog)
    return truth.render_writer(), truth.render_planner()


async def context_block(*, chat_id, viewer_user_id=None,
                        active_tool_names=None, active_votes=None,
                        votes_source: str = "", now=None, tz_name: str = "",
                        catalog=None) -> str:
    truth = await build_truth(
        chat_id=chat_id, viewer_user_id=viewer_user_id,
        active_tool_names=active_tool_names, active_votes=active_votes,
        votes_source=votes_source, catalog=catalog)
    return truth.render_writer()


def bind_turn_truth(truth: "SelfCapabilityTruth | None"):
    """Bind the current turn's single projection for same-turn consumers."""
    return _TURN_TRUTH.set(truth)


def reset_turn_truth(token) -> None:
    if token is not None:
        _TURN_TRUTH.reset(token)


def current_turn_truth(chat_id=None) -> "SelfCapabilityTruth | None":
    truth = _TURN_TRUTH.get()
    if truth is None:
        return None
    if chat_id is not None:
        try:
            if int(truth.chat_id) != int(chat_id):
                return None
        except Exception:      # noqa: BLE001
            return None
    return truth


async def availability_summary(*, chat_id, viewer_user_id=None,
                               catalog=None, active_votes=None,
                               votes_source: str = "") -> dict:
    turn = current_turn_truth(chat_id)
    if turn is not None and (viewer_user_id is None
                             or turn.viewer_user_id == viewer_user_id):
        return turn.availability_summary()
    truth = await build_truth(
        chat_id=chat_id, viewer_user_id=viewer_user_id,
        active_votes=active_votes, votes_source=votes_source,
        catalog=catalog)
    return truth.availability_summary()


__all__ = [
    "TAG_OPEN", "TAG_CLOSE", "CapabilityView", "SelfCapabilityTruth",
    "build_truth", "context_blocks", "context_block",
    "availability_summary", "capability_catalog_declarations",
    "invalidate_static_cache", "bind_turn_truth", "reset_turn_truth",
    "current_turn_truth",
]
