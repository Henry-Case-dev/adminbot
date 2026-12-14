"""Canonical capability declarations and registration for Action Router tools.

A capability is declared once as a :class:`CapabilityDeclaration` (schema,
handler, capability id, auth class, effect, output kinds, idempotency, gates).
The declaration is the canonical source for:

* the JSON tool schema (`services.tool_schemas`);
* the capability→tool allowlist (`services.direct_capabilities`);
* runtime capability metadata/state (`services.capability_registry`);
* the server-side authorization classification (`services.action_policy`);
* ToolResult category/idempotency (`services.tool_result`), metered sets
  (`services.tool_loop`) and ToolRouter handler lookup.

The legacy tables stay in place for backward compatibility; registered
declarations synchronize into them in place (and are removed again when a
non-builtin declaration is unregistered). A new suitable bot capability is
therefore added by declaring it in one place, without per-phrase handlers or
editing every registry separately.

This module imports no project modules at import time: synchronization touches
modules that are already loaded (`sys.modules`) so there is no import cycle.
"""
from __future__ import annotations

import copy
import dataclasses
import importlib
import logging
import re
import sys
from typing import Any, Awaitable, Callable, Mapping

logger = logging.getLogger(__name__)

_ID_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
_TOOL_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


@dataclasses.dataclass(frozen=True)
class CapabilityDeclaration:
    """One canonical capability/tool declaration.

    ``handler`` is either a callable ``(router, arguments, ctx) -> str`` or a
    dotted reference ``"module:function"`` resolved lazily at dispatch time.
    ``enabled`` (sync) / ``enabled_for_chat`` (async) are optional runtime gates
    evaluated by ``tool_schemas.active_tools*``; ``gates`` documents the named
    config keys the capability depends on.
    """

    capability_id: str
    schema: Mapping[str, Any]
    tool_name: str = ""
    title: str = ""
    label: str = ""
    actions: tuple[str, ...] = ()
    executor: str = "services.tool_router"
    inputs: tuple[str, ...] = ()
    auth_class: str = "external_read"
    effect: str = "read"
    output_types: tuple[str, ...] = ("text",)
    idempotent: bool = True
    retryable: bool = True
    category: str = ""
    metered: bool = False
    evidence_read_only: bool = False
    gates: tuple[str, ...] = ()
    handler: Any = None
    enabled: Callable[[], bool] | None = None
    enabled_for_chat: Callable[[Any], Awaitable[bool]] | None = None

    def __post_init__(self) -> None:
        cap = str(self.capability_id or "").strip()
        if not _ID_RE.match(cap):
            raise ValueError(f"invalid capability_id: {self.capability_id!r}")
        tool = str(self.tool_name or cap).strip()
        if not _TOOL_RE.match(tool):
            raise ValueError(f"invalid tool_name: {tool!r}")
        object.__setattr__(self, "capability_id", cap)
        object.__setattr__(self, "tool_name", tool)
        schema = copy.deepcopy(dict(self.schema or {}))
        fn = schema.get("function") if isinstance(schema, dict) else None
        if not isinstance(fn, dict):
            raise ValueError(f"{cap}: schema must have a function object")
        if str(fn.get("name") or "") != tool:
            raise ValueError(
                f"{cap}: schema function name must equal tool_name {tool!r}")
        params = fn.get("parameters")
        if not isinstance(params, dict) or params.get("type") != "object":
            raise ValueError(f"{cap}: schema parameters must be an object")
        object.__setattr__(self, "schema", schema)
        object.__setattr__(
            self, "actions",
            tuple(str(a) for a in (self.actions or (tool,))))
        object.__setattr__(self, "output_types",
                           tuple(str(o) for o in (self.output_types or
                                                  ("text",))))
        object.__setattr__(self, "gates",
                           tuple(str(g) for g in (self.gates or ())))
        object.__setattr__(self, "inputs",
                           tuple(str(i) for i in (self.inputs or ())))

    @property
    def schema_properties(self) -> frozenset[str]:
        fn = self.schema.get("function") or {}
        params = fn.get("parameters") or {}
        props = params.get("properties") or {}
        return frozenset(str(k) for k in props) if isinstance(props, dict) else frozenset()

    @property
    def schema_required(self) -> tuple[str, ...]:
        fn = self.schema.get("function") or {}
        params = fn.get("parameters") or {}
        req = params.get("required") or ()
        return tuple(str(k) for k in req) if isinstance(req, (list, tuple)) else ()

    @property
    def declared_inputs(self) -> tuple[str, ...]:
        if self.inputs:
            return self.inputs
        required = self.schema_required
        if required:
            return required
        fn = self.schema.get("function") or {}
        params = fn.get("parameters") or {}
        props = params.get("properties") or {}
        return tuple(str(k) for k in props) if isinstance(props, dict) else ()

    def metadata(self) -> dict:
        return {
            "output_types": tuple(self.output_types),
            "effect": self.effect,
            "idempotent": bool(self.idempotent),
            "retryable": bool(self.retryable),
            "auth_class": self.auth_class,
        }


_DECLARATIONS: dict[str, CapabilityDeclaration] = {}
_TOOL_INDEX: dict[str, str] = {}
_BUILTIN_IDS: set[str] = set()
_HANDLER_CACHE: dict[tuple[str, int], Callable] = {}
_SYNC_STATE: dict[str, Any] = {
    "tool_schemas_legacy": None,
    "direct_added_caps": set(),
    "registry_added_meta": set(),
    "registry_base_view": None,
    "result_added_tools": set(),
    "metered_added": set(),
    "evidence_read_only_added": set(),
}


def _schema(fn_schema: dict) -> dict:
    return fn_schema


def _tool_schema(name: str, description: str, properties: dict,
                 required: list[str] | None = None) -> dict:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": list(required or []),
                "additionalProperties": False,
            },
        },
    }


def _message_ref_schema() -> dict:
    return {
        "type": "object",
        "properties": {
            "chat_id": {"type": "integer",
                        "description": "Telegram chat id."},
            "message_id": {"type": "integer",
                           "description": "Telegram message id."},
        },
        "required": ["chat_id", "message_id"],
        "additionalProperties": False,
    }


def _builtin_declarations() -> tuple[CapabilityDeclaration, ...]:
    send_message = CapabilityDeclaration(
        capability_id="send_message",
        tool_name="send_message",
        title="Отправка сообщения",
        label="отправка сообщения",
        schema=_tool_schema(
            "send_message",
            "Send a text message to the current chat, optionally as a reply "
            "to a message in this chat. Use when the user explicitly asks to "
            "send, post or reply with a message. The chat is always the "
            "trusted current chat; never pass another chat id.",
            {
                "text": {"type": "string",
                         "description": "Message text to send."},
                "reply_to_message_id": {
                    "type": "integer",
                    "description": ("Optional message id in THIS chat to "
                                    "reply to."),
                },
            },
            ["text"]),
        auth_class="chat_write",
        effect="create",
        output_types=("message", "delivery"),
        idempotent=False,
        retryable=False,
        category="external_write",
        handler="services.universal_capabilities:send_message",
    )
    send_media = CapabilityDeclaration(
        capability_id="send_media",
        tool_name="send_media",
        title="Отправка медиа",
        label="отправка медиа",
        schema=_tool_schema(
            "send_media",
            "Send a supported media file (image, video, audio, document) to "
            "the current chat. The source may be a link, the replied media, "
            "or an artifact id/token returned by fetch_media. Use after "
            "fetch_media to send a downloaded file. The chat is always the "
            "trusted current chat.",
            {
                "media": {
                    "type": "string",
                    "description": ("Media source: http(s) link, artifact id, "
                                    "or opaque typed token returned by a "
                                    "previous tool."),
                },
                "asset_id": {
                    "type": "string",
                    "description": "Optional artifact id returned by fetch_media.",
                },
                "source": {
                    "type": "string",
                    "enum": ["auto", "link", "reply", "artifact"],
                    "description": ("Where the media comes from. 'auto' "
                                    "detects link/token/artifact id; 'reply' "
                                    "uses the replied media."),
                },
                "caption": {"type": "string",
                            "description": "Optional caption."},
                "reply_to_message_id": {
                    "type": "integer",
                    "description": ("Optional message id in THIS chat to "
                                    "reply to."),
                },
            },
            []),
        auth_class="chat_write",
        effect="create",
        output_types=("message", "delivery"),
        idempotent=False,
        retryable=False,
        category="external_write",
        handler="services.universal_capabilities:send_media",
    )
    fetch_media = CapabilityDeclaration(
        capability_id="media_fetch",
        tool_name="fetch_media",
        title="Загрузка медиа",
        label="загрузка медиа",
        schema=_tool_schema(
            "fetch_media",
            "Download a supported media file (image, video, audio, document) "
            "from a link or from the replied Telegram message into the "
            "managed media store WITHOUT sending it. Returns an artifact "
            "reference/id; pass it to send_media or another tool. The source "
            "chat is always the trusted current chat.",
            {
                "url": {"type": "string",
                        "description": "HTTP(S) media link."},
                "source": {
                    "type": "string",
                    "enum": ["link", "reply"],
                    "description": ("'link' uses url; 'reply' uses the "
                                    "media of the replied message."),
                },
            },
            []),
        auth_class="external_read",
        effect="download",
        output_types=("artifact", "media"),
        idempotent=True,
        retryable=True,
        category="external_read",
        metered=True,
        handler="services.universal_capabilities:fetch_media",
    )
    participants = CapabilityDeclaration(
        capability_id="participants",
        tool_name="resolve_participants",
        title="Участники и алиасы",
        label="участники и алиасы",
        schema=_tool_schema(
            "resolve_participants",
            "Resolve chat participants, aliases, usernames and membership "
            "through the canonical chat directory. Use to find who is meant "
            "by a name/alias/@username/id or to inspect participants and "
            "their available aliases in the current chat. The chat scope is "
            "always the trusted current chat; ambiguous matches are reported "
            "as ambiguous, never guessed.",
            {
                "query": {
                    "type": "string",
                    "description": ("Name, alias or @username to resolve "
                                    "(exact identity lookup)."),
                },
                "user_id": {
                    "type": "integer",
                    "description": "Optional Telegram user id to look up.",
                },
            },
            []),
        auth_class="memory_read",
        effect="read",
        output_types=("text", "evidence"),
        idempotent=True,
        retryable=True,
        category="memory_read",
        handler="services.universal_capabilities:resolve_participants",
    )
    parameters_read = CapabilityDeclaration(
        capability_id="parameters_read",
        tool_name="get_parameters",
        title="Чтение настроек",
        label="чтение настроек",
        schema=_tool_schema(
            "get_parameters",
            "Read allowed bot parameters through the canonical parameter "
            "catalog (metadata, scope and effective values). Provide canonical "
            "PG keys or filter by category/group; without filters returns "
            "the catalog categories/groups. Secret/protected values are "
            "never returned.",
            {
                "keys": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": ("Canonical dotted parameter keys, for "
                                    "example flags.summary_enabled."),
                },
                "category": {
                    "type": "string",
                    "description": "Canonical catalog category.",
                },
                "group": {
                    "type": "string",
                    "description": "Canonical catalog group id.",
                },
            },
            []),
        auth_class="memory_read",
        effect="read",
        output_types=("text", "evidence"),
        idempotent=True,
        retryable=True,
        category="memory_read",
        handler="services.universal_capabilities:get_parameters",
    )
    parameters_write = CapabilityDeclaration(
        capability_id="parameters_write",
        tool_name="set_parameter",
        title="Изменение настроек",
        label="изменение настроек",
        schema=_tool_schema(
            "set_parameter",
            "Change one allowed bot parameter through the canonical "
            "configuration contract. The server checks the canonical "
            "parameter catalog, current access rights, scope and value type. "
            "Prices, permissions, owner rights, credentials/provider keys, "
            "prompts and hidden/critical settings are refused.",
            {
                "key": {
                    "type": "string",
                    "description": "Canonical dotted parameter key.",
                },
                "value": {
                    "description": ("New value (JSON-compatible; type is "
                                    "normalized by the canonical catalog)."),
                },
                "scope": {
                    "type": "string",
                    "enum": ["chat", "global"],
                    "description": ("Scope to change: current chat override or "
                                    "global default."),
                },
            },
            ["key", "value"]),
        auth_class="config_write",
        effect="transform",
        output_types=("text",),
        idempotent=False,
        retryable=False,
        category="external_write",
        handler="services.universal_capabilities:set_parameter",
    )
    behavior_modules_read = CapabilityDeclaration(
        capability_id="behavior_modules_read",
        tool_name="get_behavior_modules",
        title="Модули поведения",
        label="модули поведения",
        schema=_tool_schema(
            "get_behavior_modules",
            "List or inspect canonical product/behavior modules and their "
            "effective state in the current chat through the existing module "
            "registry and feature gates.",
            {
                "action": {"type": "string",
                           "enum": ["list", "get"],
                           "description": "list all modules or get one."},
                "module_id": {
                    "type": "string",
                    "description": "Module id from the registry (for get).",
                },
            },
            []),
        auth_class="external_read",
        effect="read",
        output_types=("text", "evidence"),
        idempotent=True,
        retryable=True,
        category="external_read",
        handler="services.universal_capabilities:get_behavior_modules",
    )
    behavior_modules_write = CapabilityDeclaration(
        capability_id="behavior_modules_write",
        tool_name="set_behavior_module",
        title="Управление модулями поведения",
        label="управление модулями поведения",
        schema=_tool_schema(
            "set_behavior_module",
            "Change an allowed behavior module in the current chat through "
            "its canonical gate/parameter contract. The server checks access "
            "rights and uses the existing feature gate or parameter storage; "
            "unsupported/critical modules are refused.",
            {
                "module_id": {
                    "type": "string",
                    "description": "Module id from the canonical registry.",
                },
                "state": {
                    "type": "string",
                    "enum": ["on", "off", "inherit"],
                    "description": "Requested chat state.",
                },
            },
            ["module_id", "state"]),
        auth_class="config_write",
        effect="transform",
        output_types=("text",),
        idempotent=False,
        retryable=False,
        category="external_write",
        handler="services.universal_capabilities:set_behavior_module",
    )
    return (
        send_message,
        send_media,
        fetch_media,
        participants,
        parameters_read,
        parameters_write,
        behavior_modules_read,
        behavior_modules_write,
    )


def _store_builtin(decl: CapabilityDeclaration) -> None:
    _DECLARATIONS[decl.capability_id] = decl
    _TOOL_INDEX[decl.tool_name] = decl.capability_id
    _BUILTIN_IDS.add(decl.capability_id)


for _builtin in _builtin_declarations():
    _store_builtin(_builtin)


def declaration_for(capability_id) -> CapabilityDeclaration | None:
    return _DECLARATIONS.get(str(capability_id or "").strip())


def declaration_for_tool(tool_name) -> CapabilityDeclaration | None:
    cap = _TOOL_INDEX.get(str(tool_name or "").strip())
    return _DECLARATIONS.get(cap) if cap else None


def declarations() -> tuple[CapabilityDeclaration, ...]:
    return tuple(_DECLARATIONS.values())


def register_capability(declaration: CapabilityDeclaration, *,
                        replace: bool = False, builtin: bool = False
                        ) -> CapabilityDeclaration:
    """Register a capability declaration and synchronize loaded registries."""
    if not isinstance(declaration, CapabilityDeclaration):
        raise TypeError("register_capability expects CapabilityDeclaration")
    cap = declaration.capability_id
    tool = declaration.tool_name
    if cap in _DECLARATIONS and not replace:
        raise ValueError(f"capability already registered: {cap}")
    existing_tool_cap = _TOOL_INDEX.get(tool)
    if existing_tool_cap is not None and existing_tool_cap != cap:
        raise ValueError(
            f"tool {tool!r} already belongs to capability "
            f"{existing_tool_cap!r}")
    old = _DECLARATIONS.get(cap)
    if old is not None:
        _TOOL_INDEX.pop(old.tool_name, None)
        _HANDLER_CACHE.pop((old.tool_name, id(old)), None)
    _DECLARATIONS[cap] = declaration
    _TOOL_INDEX[tool] = cap
    if replace or builtin:
        if builtin:
            _BUILTIN_IDS.add(cap)
    _sync_loaded_views(touched_tools={tool, *( [old.tool_name] if old else [])})
    return declaration


def unregister_capability(capability_id: str, *, force: bool = False) -> bool:
    """Remove a dynamically registered capability (builtins require force)."""
    cap = str(capability_id or "").strip()
    decl = _DECLARATIONS.get(cap)
    if decl is None:
        return False
    if cap in _BUILTIN_IDS and not force:
        raise ValueError(f"cannot unregister builtin capability: {cap}")
    del _DECLARATIONS[cap]
    _TOOL_INDEX.pop(decl.tool_name, None)
    _HANDLER_CACHE.pop((decl.tool_name, id(decl)), None)
    if force:
        _BUILTIN_IDS.discard(cap)
    _sync_loaded_views(touched_tools={decl.tool_name})
    return True


def get_handler(tool_name) -> Callable | None:
    decl = declaration_for_tool(tool_name)
    if decl is None or decl.handler is None:
        return None
    handler = decl.handler
    if callable(handler):
        return handler
    text = str(handler)
    module_name, sep, attr = text.partition(":")
    if not sep or not module_name or not attr:
        logger.warning("[capability] invalid handler reference | tool=%s",
                       decl.tool_name)
        return None
    key = (decl.tool_name, id(decl))
    cached = _HANDLER_CACHE.get(key)
    if cached is not None:
        return cached
    try:
        module = importlib.import_module(module_name)
        fn = getattr(module, attr)
        if not callable(fn):
            raise TypeError(attr)
    except Exception:
        logger.warning("[capability] handler import failed | tool=%s",
                       decl.tool_name, exc_info=True)
        return None
    _HANDLER_CACHE[key] = fn
    return fn


def is_tool_enabled(tool_name) -> bool:
    decl = declaration_for_tool(tool_name)
    if decl is None or decl.enabled is None:
        return True
    try:
        return bool(decl.enabled())
    except Exception:
        logger.warning("[capability] enabled check failed | tool=%s",
                       tool_name, exc_info=True)
        return False


async def is_tool_enabled_for_chat(tool_name, chat_id) -> bool:
    if not is_tool_enabled(tool_name):
        return False
    decl = declaration_for_tool(tool_name)
    if decl is None or decl.enabled_for_chat is None:
        return True
    try:
        return bool(await decl.enabled_for_chat(chat_id))
    except Exception:
        logger.warning("[capability] chat enabled check failed | tool=%s | "
                       "chat=%s", tool_name, chat_id, exc_info=True)
        return False


def metered_tool_names() -> frozenset[str]:
    return frozenset(d.tool_name for d in _DECLARATIONS.values() if d.metered)


def evidence_read_only_tool_names() -> frozenset[str]:
    return frozenset(
        d.tool_name for d in _DECLARATIONS.values() if d.evidence_read_only)


def category_for_tool(tool_name) -> str:
    decl = declaration_for_tool(tool_name)
    if decl is None:
        return ""
    if decl.category:
        return decl.category
    return {
        "memory_read": "memory_read",
        "external_read": "external_read",
        "paid_media": "paid_media",
        "admin": "admin",
    }.get(decl.auth_class, "external_read")


# ── synchronization of the legacy registries ────────────────────────────────

def _tool_name_of_schema(entry) -> str:
    try:
        return str(((entry or {}).get("function") or {}).get("name") or "")
    except Exception:
        return ""


def sync_tool_schemas() -> None:
    mod = sys.modules.get("services.tool_schemas")
    if mod is None or not hasattr(mod, "TOOL_CALLING_TOOLS"):
        return
    existing = mod.TOOL_CALLING_TOOLS
    legacy = _SYNC_STATE.get("tool_schemas_legacy")
    if legacy is None:
        legacy = {_tool_name_of_schema(e) for e in existing}
        legacy.discard("")
        _SYNC_STATE["tool_schemas_legacy"] = legacy
    current_by_tool = {d.tool_name: d for d in _DECLARATIONS.values()}
    # Drop previously appended catalog entries that are no longer declared.
    kept = [e for e in existing
            if _tool_name_of_schema(e) in legacy
            or _tool_name_of_schema(e) in current_by_tool]
    present = {_tool_name_of_schema(e) for e in kept}
    for decl in _DECLARATIONS.values():
        if decl.tool_name in legacy:
            # An explicitly replaced schema for an existing legacy tool keeps
            # the object in place but updates its content in place.
            for index, entry in enumerate(kept):
                if _tool_name_of_schema(entry) == decl.tool_name:
                    kept[index] = copy.deepcopy(decl.schema)
                    break
            continue
        if decl.tool_name not in present:
            kept.append(copy.deepcopy(decl.schema))
            present.add(decl.tool_name)
    existing[:] = kept


def sync_direct_capabilities() -> None:
    mod = sys.modules.get("services.direct_capabilities")
    if mod is None or not hasattr(mod, "CAPABILITY_TOOLS"):
        return
    grouped: dict[str, list[CapabilityDeclaration]] = {}
    for decl in _DECLARATIONS.values():
        grouped.setdefault(decl.capability_id, []).append(decl)
    added = _SYNC_STATE.setdefault("direct_added_caps", set())
    for cap in list(added):
        if cap not in grouped:
            mod.CAPABILITY_TOOLS.pop(cap, None)
            mod.CAPABILITY_LABELS.pop(cap, None)
            added.discard(cap)
    for cap, decls in grouped.items():
        if cap in mod.CAPABILITY_TOOLS and cap not in added:
            # Existing legacy capability: only extend its tool tuple when the
            # catalog declares an additional tool for it.
            old = tuple(mod.CAPABILITY_TOOLS.get(cap) or ())
            tools = old + tuple(d.tool_name for d in decls
                                if d.tool_name not in old)
            mod.CAPABILITY_TOOLS[cap] = tools
        else:
            mod.CAPABILITY_TOOLS[cap] = tuple(d.tool_name for d in decls)
            added.add(cap)
        label = next((d.label for d in decls if d.label), "") \
            or next((d.title.lower() for d in decls if d.title), "")
        if label:
            mod.CAPABILITY_LABELS[cap] = label
    # TOOL_CAPABILITY is the authoritative reverse map of CAPABILITY_TOOLS.
    if hasattr(mod, "TOOL_CAPABILITY"):
        rebuilt = {tool: cap
                   for cap, tools in mod.CAPABILITY_TOOLS.items()
                   for tool in tools}
        mod.TOOL_CAPABILITY.clear()
        mod.TOOL_CAPABILITY.update(rebuilt)


def sync_capability_registry() -> None:
    mod = sys.modules.get("services.capability_registry")
    if mod is None or not hasattr(mod, "CAPABILITY_METADATA"):
        return
    current_caps = {d.capability_id for d in _DECLARATIONS.values()}
    added = _SYNC_STATE.setdefault("registry_added_meta", set())
    for cap in list(added):
        if cap not in current_caps:
            mod.CAPABILITY_METADATA.pop(cap, None)
            added.discard(cap)
    for decl in _DECLARATIONS.values():
        meta = decl.metadata()
        old = mod.CAPABILITY_METADATA.get(decl.capability_id)
        if old is not None and decl.capability_id not in added:
            # Do not rewrite an existing legacy capability's metadata.
            continue
        mod.CAPABILITY_METADATA[decl.capability_id] = meta
        added.add(decl.capability_id)
    if hasattr(mod, "_DEFAULT_VIEW_IDS"):
        base = _SYNC_STATE.get("registry_base_view")
        if base is None:
            base = tuple(mod._DEFAULT_VIEW_IDS)
            _SYNC_STATE["registry_base_view"] = base
        desired = list(base)
        for decl in _DECLARATIONS.values():
            if decl.capability_id not in desired:
                desired.append(decl.capability_id)
        mod._DEFAULT_VIEW_IDS = tuple(desired)


def sync_tool_result() -> None:
    mod = sys.modules.get("services.tool_result")
    if mod is None or not hasattr(mod, "TOOL_CATEGORIES"):
        return
    added = _SYNC_STATE.setdefault("result_added_tools", set())
    current_tools = {d.tool_name: d for d in _DECLARATIONS.values()}
    for tool in list(added):
        if tool not in current_tools:
            mod.TOOL_CATEGORIES.pop(tool, None)
            added.discard(tool)
    for tool, decl in current_tools.items():
        if tool in mod.TOOL_CATEGORIES and tool not in added:
            continue
        mod.TOOL_CATEGORIES[tool] = category_for_tool(tool)
        added.add(tool)


def sync_tool_loop() -> None:
    mod = sys.modules.get("services.tool_loop")
    if mod is None or not hasattr(mod, "METERED_TOOLS"):
        return
    if not hasattr(mod, "METERED_TOOLS"):
        return
    metered_added = _SYNC_STATE.setdefault("metered_added", set())
    base = set(getattr(mod, "METERED_TOOLS", ())) - metered_added
    new_metered = metered_tool_names()
    mod.METERED_TOOLS = frozenset(base | set(new_metered))
    _SYNC_STATE["metered_added"] = set(new_metered)
    if hasattr(mod, "METERED_EVIDENCE_READ_ONLY"):
        ev_added = _SYNC_STATE.setdefault("evidence_read_only_added", set())
        ev_base = set(getattr(mod, "METERED_EVIDENCE_READ_ONLY", ())) - ev_added
        new_ev = evidence_read_only_tool_names()
        mod.METERED_EVIDENCE_READ_ONLY = frozenset(ev_base | set(new_ev))
        _SYNC_STATE["evidence_read_only_added"] = set(new_ev)


def sync_action_policy() -> None:
    mod = sys.modules.get("services.action_policy")
    if mod is None:
        return
    cache = getattr(mod, "_SCHEMA_PROPS", None)
    if isinstance(cache, dict):
        cache.clear()


def _sync_loaded_views(*, touched_tools=()) -> None:
    sync_tool_schemas()
    sync_direct_capabilities()
    sync_capability_registry()
    sync_tool_result()
    sync_tool_loop()
    sync_action_policy()


def sync_loaded_views() -> None:
    """Public idempotent sync for modules loaded after a declaration."""
    _sync_loaded_views()


__all__ = [
    "CapabilityDeclaration", "declaration_for", "declaration_for_tool",
    "declarations", "register_capability", "unregister_capability",
    "get_handler", "is_tool_enabled", "is_tool_enabled_for_chat",
    "metered_tool_names", "evidence_read_only_tool_names",
    "category_for_tool", "sync_loaded_views", "sync_tool_schemas",
    "sync_direct_capabilities", "sync_capability_registry",
    "sync_tool_result", "sync_tool_loop", "sync_action_policy",
]
