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
    #: SHOP-UNIVERSAL-SCOPE-01: явная метаданная область/группа для
    #: делегирования в поручениях. Пустое значение — выводится из
    #: category/auth_class; критическая capability не выдаётся областью
    #: поручений (только штатным полномочиям).
    scope_group: str = ""
    critical: bool = False
    handler: Any = None
    enabled: Callable[[], bool] | None = None
    enabled_for_chat: Callable[[Any], Awaitable[bool]] | None = None
    # ── SELF-CAPABILITY-TRUTH-NATURAL-01: declarative contract metadata ──
    # All fields are additive and self-describing.  A new capability therefore
    # becomes fully visible to the runtime self-view by its ordinary
    # ``CapabilityDeclaration`` registration; no phrase table, planner prompt
    # or second catalog is edited.  Empty values are derived from the actual
    # schema/handler/policy by the read-only capability projection.
    purpose: str = ""
    input_forms: tuple[str, ...] = ()
    execution_kinds: tuple[str, ...] = ()
    composable: bool | None = None
    confirmation: str = ""
    payment: str = ""
    result_semantics: str = ""
    cancel_supported: bool | None = None
    modify_supported: bool | None = None
    restore_supported: bool | None = None
    internal: bool = False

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
        for field_name in ("input_forms", "execution_kinds"):
            value = getattr(self, field_name, ()) or ()
            if isinstance(value, str):
                value = (value,)
            object.__setattr__(
                self, field_name,
                tuple(str(item).strip() for item in value
                      if str(item or "").strip()))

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


async def _media_download_enabled_for_chat(chat_id) -> bool:
    """Canonical per-chat gate for the media download capability."""
    try:
        from services import media_download as _md
        return bool(await _md.module_enabled(chat_id))
    except Exception:
        return False


def _browser_enabled() -> bool:
    """Canonical runtime availability of the headless-browser capability."""
    try:
        from services import browser_use as _browser
        return bool(_browser.available())
    except Exception:
        return False


async def _summary_enabled_for_chat(chat_id) -> bool:
    """Canonical per-chat gate for the dry-run summary capability."""
    try:
        from services import summary_scheduler as _sched
        enabled, _source = await _sched.summary_effective_enabled(chat_id)
        return bool(enabled)
    except Exception:
        return False


def _chat_statistics_enabled() -> bool:
    try:
        from services import mca_gates as _gates
        return bool(_gates.chat_statistics_enabled())
    except Exception:
        return False


def _builtin_declarations() -> tuple[CapabilityDeclaration, ...]:
    send_message = CapabilityDeclaration(
        capability_id="send_message",
        tool_name="send_message",
        title="Отправка сообщения",
        label="отправка сообщения",
        schema=_tool_schema(
            "send_message",
            "Send a text message to the current chat, optionally as a reply "
            "to a message in this chat. A foreign target_chat_id is accepted "
            "only with an explicit active directional chat link and transfer "
            "permission; the source chat is always the trusted current chat.",
            {
                "text": {"type": "string",
                         "description": "Message text to send."},
                "reply_to_message_id": {
                    "type": "integer",
                    "description": ("Optional message id in THIS chat to "
                                    "reply to."),
                },
                "target_chat_id": {
                    "type": "integer",
                    "description": ("Explicit linked destination chat; omit "
                                    "for the current chat."),
                },
                "topic_id": {
                    "type": "integer",
                    "description": "Optional destination forum topic id.",
                },
            },
            ["text"]),
        auth_class="chat_write",
        effect="create",
        output_types=("message", "delivery"),
        idempotent=False,
        retryable=False,
        category="external_write",

        purpose=("Отправить текстовое сообщение в текущий чат "
                 "(можно ответом на сообщение)."),
        input_forms=("natural_message", "tool_call", "reply"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="explicit_turn",
        payment="none",
        result_semantics=("Текст доставлен в текущий чат; результат "
                          "содержит подтверждение/ID сообщения."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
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
                "target_chat_id": {
                    "type": "integer",
                    "description": ("Explicit linked destination chat; omit "
                                    "for the current chat."),
                },
                "topic_id": {
                    "type": "integer",
                    "description": "Optional destination forum topic id.",
                },
            },
            []),
        auth_class="chat_write",
        effect="create",
        output_types=("message", "delivery"),
        idempotent=False,
        retryable=False,
        category="external_write",

        purpose=("Отправить медиафайл (картинку, видео, аудио, документ) "
                 "в текущий чат."),
        input_forms=("natural_message", "tool_call", "reply", "link",
                     "artifact"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="explicit_turn",
        payment="none",
        result_semantics=("Медиа доставлено в текущий чат; результат "
                          "содержит подтверждение доставки."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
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
        gates=("flags.download_enabled", "MCA_SAFE_FETCH_ENABLED"),
        enabled_for_chat=_media_download_enabled_for_chat,

        purpose=("Скачать поддерживаемый медиафайл по ссылке или из ответа "
                 "в управляемое хранилище без отправки в чат."),
        input_forms=("natural_message", "tool_call", "reply", "link"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="explicit_turn",
        payment="quota",
        result_semantics=("Создаёт artifact/media-ссылку; сама по себе не "
                          "отправляет файл в чат."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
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

        purpose=("Найти участников чата и проверить имя, алиас, @username "
                 "или Telegram ID."),
        input_forms=("natural_message", "tool_call", "participant",
                     "reply"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="none",
        payment="none",
        result_semantics=("Возвращает найденных участников/кандидатов; "
                          "неоднозначное совпадение не угадывается."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
        handler="services.universal_capabilities:resolve_participants",
    )
    parameters_read = CapabilityDeclaration(
        capability_id="parameters_read",
        tool_name="get_parameters",
        title="Чтение настроек",
        label="чтение настроек",
        schema=_tool_schema(
            "get_parameters",
            "Read canonical bot parameters (settings/features/participant "
            "rules incl. PermSOC) via keys/category/group/query. Find keys "
            "here instead of asking internal names; setting changes are "
            "ordinary Action Router actions, not task checkout. Secrets "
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
                "query": {
                    "type": "string",
                    "description": ("Optional text search over canonical "
                                    "parameter keys, titles, descriptions and "
                                    "groups (for example a feature or "
                                    "participant name)."),
                },
            },
            []),
        auth_class="memory_read",
        effect="read",
        output_types=("text", "evidence"),
        idempotent=True,
        retryable=True,
        category="memory_read",

        purpose=("Прочитать доступные настройки и их значения с учётом "
                 "области чата."),
        input_forms=("natural_message", "tool_call", "query"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="none",
        payment="none",
        result_semantics=("Возвращает канонические параметры и их "
                          "состояние; секреты и скрытые параметры не "
                          "раскрываются."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
        handler="services.universal_capabilities:get_parameters",
    )
    parameters_write = CapabilityDeclaration(
        capability_id="parameters_write",
        tool_name="set_parameter",
        title="Изменение настроек",
        label="изменение настроек",
        schema=_tool_schema(
            "set_parameter",
            "Change the allowed bot parameter/rule matching the user's "
            "requested scope; find the canonical key via get_parameters. "
            "Temporary (durable auto-restoring change): use duration_seconds "
            "for numeric durations, ends_at_local for calendar-relative "
            "boundaries such as weekdays/tomorrow (server resolves exact "
            "chat-local date/time/weekday; do not compute UTC timestamps "
            "yourself), or ends_when for a completion condition; "
            "expires_at is only for an already-exact timestamp; optional "
            "starts_at; obligation_id extends/updates. Default permanent; "
            "ordinary Action Router action, not checkout. Change only the "
            "requested scope (a specific phrase/participant rule must not be "
            "widened to the whole persona/chat unless requested). Server "
            "checks catalog/type/access/scope; prices, rights, keys, prompts, "
            "hidden/critical are refused. The result includes authoritative "
            "human confirmation fields (target_title, change_label, "
            "end_label/ends_at_label, condition_label, duration_label, "
            "restore_label); in the final user-visible answer use those human "
            "words and never print canonical keys, ids, Unix timestamps/raw "
            "seconds or internal terms.",
            {
                "key": {
                    "type": "string",
                    "description": ("Canonical dotted parameter key, for "
                                    "example flags.summary_enabled."),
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
                "starts_at": {
                    "description": ("For a temporary change: optional start "
                                    "ISO-8601 with timezone or Unix seconds; "
                                    "omit for immediate start."),
                },
                "expires_at": {
                    "description": ("For a temporary change: end time "
                                    "ISO-8601 with timezone or Unix seconds; "
                                    "required unless duration_seconds is "
                                    "given. Omit for permanent."),
                },
                "duration_seconds": {
                    "type": "integer",
                    "minimum": 1,
                    "description": ("For a temporary change: duration in "
                                    "seconds (7 days = 604800), alternative "
                                    "to expires_at. Omit for permanent."),
                },
                "obligation_id": {
                    "type": "string",
                    "description": ("To extend/update an existing temporary "
                                    "parameter obligation: its obligation_id "
                                    "from active obligations."),
                },
                "ends_at_local": {
                    "type": "object",
                    "description": ("Structured chat-local calendar boundary "
                                    "for calendar-relative temporary phrases "
                                    "('until Monday', 'tomorrow at 18:00'). "
                                    "Choose exactly one of weekday/date/"
                                    "day_offset, and either local hour/minute "
                                    "or boundary start/end_of_day. The server "
                                    "resolves the exact instant and returns "
                                    "formatted chat-local date/weekday in "
                                    "confirmation; do not calculate UTC "
                                    "dates yourself."),
                    "properties": {
                        "weekday": {
                            "type": "string",
                            "enum": ["monday", "tuesday", "wednesday",
                                     "thursday", "friday", "saturday",
                                     "sunday"],
                            "description": ("Next occurrence of this "
                                            "weekday in the chat timezone."),
                        },
                        "day_offset": {
                            "type": "integer",
                            "description": ("Local calendar day offset from "
                                            "today (0 today, 1 tomorrow)."),
                        },
                        "date": {
                            "type": "string",
                            "description": "Local date YYYY-MM-DD.",
                        },
                        "hour": {
                            "type": "integer",
                            "minimum": 0, "maximum": 23,
                        },
                        "minute": {
                            "type": "integer",
                            "minimum": 0, "maximum": 59,
                        },
                        "boundary": {
                            "type": "string",
                            "enum": ["start", "end_of_day"],
                            "description": ("Whole-day boundary when no "
                                            "explicit hour/minute is given; "
                                            "default end_of_day."),
                        },
                    },
                },
                "ends_when": {
                    "type": "object",
                    "description": ("For a temporary change that ends when a "
                                    "chat event happens (instead of or "
                                    "before expires_at): restore after the "
                                    "first matching event. Use participant "
                                    "or user_id for an author condition; use "
                                    "semantic only for a meaning/topic "
                                    "condition, not to name the author."),
                    "properties": {
                        "event": {
                            "type": "string",
                            "description": ("Event kind: message (default), "
                                            "photo, video, animation, voice, "
                                            "video_note, document, sticker or *."),
                        },
                        "participant": {
                            "type": "string",
                            "description": ("Event author: participant "
                                            "name/alias/@username, 'me' for "
                                            "the requesting user, or 'any'."),
                        },
                        "user_id": {
                            "type": "integer",
                            "description": "Telegram user id of the event author.",
                        },
                        "semantic": {
                            "type": "string",
                            "description": ("Meaning/topic of a message that "
                                            "satisfies the condition; judged "
                                            "by the model."),
                        },
                        "text_contains": {
                            "type": "string",
                            "description": ("Only when the user explicitly "
                                            "asked for a literal substring."),
                        },
                        "reply_to_bot": {"type": "boolean"},
                        "has_media": {"type": "boolean"},
                        "media_kind": {"type": "string"},
                    },
                },
            },
            ["key", "value"]),
        auth_class="config_write",
        effect="transform",
        output_types=("text",),
        idempotent=False,
        retryable=False,
        category="external_write",

        purpose=("Изменить разрешённую настройку с проверкой каталога, прав "
                 "и области; можно временно с авто-восстановлением."),
        input_forms=("natural_message", "tool_call"),
        execution_kinds=("one_shot", "temporary", "conditional",
                         "indefinite"),
        composable=True,
        confirmation="explicit_turn",
        payment="none",
        result_semantics=("Применяет разрешённое изменение и возвращает "
                          "человекочитаемое подтверждение; критические, "
                          "секретные и чужие настройки отклоняются."),
        modify_supported=True, restore_supported=True,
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
            "registry and feature gates. PermSOC participant/persona rules "
            "and other individual settings are parameters, not modules: use "
            "get_parameters when no suitable module is listed.",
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

        purpose=("Показать модули поведения и их действующее состояние "
                 "в чате."),
        input_forms=("natural_message", "tool_call", "query"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="none",
        payment="none",
        result_semantics=("Возвращает канонический список модулей и "
                          "effective-состояние."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
        handler="services.universal_capabilities:get_behavior_modules",
    )
    behavior_modules_write = CapabilityDeclaration(
        capability_id="behavior_modules_write",
        tool_name="set_behavior_module",
        title="Управление модулями поведения",
        label="управление модулями поведения",
        schema=_tool_schema(
            "set_behavior_module",
            "Change behavior module/setting (get_behavior_modules; else "
            "get_parameters+set_parameter). Temporary: use duration_seconds "
            "for numeric durations, ends_at_local for calendar-relative "
            "boundaries such as weekdays/tomorrow (server resolves exact "
            "chat-local date/time/weekday; do not compute UTC timestamps "
            "yourself), or ends_when for a completion condition; expires_at "
            "is only for an already-exact timestamp; obligation_id extends. "
            "Default permanent; supported/critical checks and rights/scope "
            "enforced. The result includes authoritative human confirmation "
            "fields; in the final user-visible answer use their human words "
            "and never print canonical keys, ids, Unix timestamps/raw "
            "seconds or internal terms.",
            {
                "module_id": {
                    "type": "string",
                    "description": ("Module id from the canonical registry, "
                                    "for example summary."),
                },
                "state": {
                    "type": "string",
                    "enum": ["on", "off", "inherit"],
                    "description": "Requested chat state.",
                },
                "starts_at": {
                    "description": ("For a temporary change: optional start "
                                    "ISO-8601 with timezone or Unix seconds."),
                },
                "expires_at": {
                    "description": ("For a temporary change: end time "
                                    "ISO-8601 with timezone or Unix seconds; "
                                    "required unless duration_seconds is "
                                    "given. Omit for permanent."),
                },
                "duration_seconds": {
                    "type": "integer",
                    "minimum": 1,
                    "description": ("For a temporary change: duration in "
                                    "seconds, alternative to expires_at."),
                },
                "obligation_id": {
                    "type": "string",
                    "description": ("To extend/update an existing temporary "
                                    "obligation: its obligation_id from active "
                                    "obligations."),
                },
                "ends_at_local": {
                    "type": "object",
                    "description": ("Structured chat-local calendar boundary "
                                    "for calendar-relative temporary phrases "
                                    "('until Monday', 'tomorrow at 18:00'). "
                                    "Choose exactly one of weekday/date/"
                                    "day_offset, and either local hour/minute "
                                    "or boundary start/end_of_day. The server "
                                    "resolves the exact instant and returns "
                                    "formatted chat-local date/weekday in "
                                    "confirmation; do not calculate UTC "
                                    "dates yourself."),
                    "properties": {
                        "weekday": {
                            "type": "string",
                            "enum": ["monday", "tuesday", "wednesday",
                                     "thursday", "friday", "saturday",
                                     "sunday"],
                            "description": ("Next occurrence of this "
                                            "weekday in the chat timezone."),
                        },
                        "day_offset": {
                            "type": "integer",
                            "description": ("Local calendar day offset from "
                                            "today (0 today, 1 tomorrow)."),
                        },
                        "date": {
                            "type": "string",
                            "description": "Local date YYYY-MM-DD.",
                        },
                        "hour": {
                            "type": "integer",
                            "minimum": 0, "maximum": 23,
                        },
                        "minute": {
                            "type": "integer",
                            "minimum": 0, "maximum": 59,
                        },
                        "boundary": {
                            "type": "string",
                            "enum": ["start", "end_of_day"],
                            "description": ("Whole-day boundary when no "
                                            "explicit hour/minute is given; "
                                            "default end_of_day."),
                        },
                    },
                },
                "ends_when": {
                    "type": "object",
                    "description": ("For a temporary change that ends when a "
                                    "chat event happens (instead of or "
                                    "before expires_at): restore after the "
                                    "first matching event. Use participant "
                                    "or user_id for an author condition; use "
                                    "semantic only for a meaning/topic "
                                    "condition, not to name the author."),
                    "properties": {
                        "event": {
                            "type": "string",
                            "description": ("Event kind: message (default), "
                                            "photo, video, animation, voice, "
                                            "video_note, document, sticker or *."),
                        },
                        "participant": {
                            "type": "string",
                            "description": ("Event author: participant "
                                            "name/alias/@username, 'me' for "
                                            "the requesting user, or 'any'."),
                        },
                        "user_id": {
                            "type": "integer",
                            "description": "Telegram user id of the event author.",
                        },
                        "semantic": {
                            "type": "string",
                            "description": ("Meaning/topic of a message that "
                                            "satisfies the condition; judged "
                                            "by the model."),
                        },
                        "text_contains": {
                            "type": "string",
                            "description": ("Only when the user explicitly "
                                            "asked for a literal substring."),
                        },
                        "reply_to_bot": {"type": "boolean"},
                        "has_media": {"type": "boolean"},
                        "media_kind": {"type": "string"},
                    },
                },
            },
            ["module_id", "state"]),
        auth_class="config_write",
        effect="transform",
        output_types=("text",),
        idempotent=False,
        retryable=False,
        category="external_write",

        purpose=("Включить или выключить модуль поведения в чате с "
                 "проверкой каталога, прав и области; можно временно."),
        input_forms=("natural_message", "tool_call"),
        execution_kinds=("one_shot", "temporary", "conditional",
                         "indefinite"),
        composable=True,
        confirmation="explicit_turn",
        payment="none",
        result_semantics=("Применяет разрешённое изменение модуля и "
                          "возвращает человекочитаемое подтверждение; "
                          "недоступные модули отклоняются."),
        modify_supported=True, restore_supported=True,
        handler="services.universal_capabilities:set_behavior_module",
    )
    chat_analytics = CapabilityDeclaration(
        capability_id="chat_analytics",
        tool_name="get_chat_analytics",
        title="Аналитика чата",
        label="аналитика чата",
        schema=_tool_schema(
            "get_chat_analytics",
            "Measure chat history through the canonical chat_statistics "
            "contract. Counts messages/occurrences/distinct authors for a "
            "phrase/terms, optional author, period and sender filter; returns "
            "the canonical metric result with honesty about coverage/unknown "
            "attribution. Never invents numbers.",
            {
                "phrase": {"type": "string",
                           "description": "Phrase or query terms to measure."},
                "terms": {"type": "array", "items": {"type": "string"},
                          "description": "Optional explicit terms."},
                "metric": {
                    "type": "string",
                    "enum": ["messages", "occurrences", "distinct_authors"],
                    "description": "Metric to compute (default messages).",
                },
                "match_mode": {
                    "type": "string",
                    "enum": ["exact_phrase", "token", "prefix",
                             "all_terms", "any_terms"],
                    "description": "Canonical chat_statistics match mode.",
                },
                "author": {
                    "type": "string",
                    "description": ("Optional author filter: participant "
                                    "name/alias, Telegram user id or 'me'."),
                },
                "time_range": {
                    "type": "string",
                    "enum": ["last_day", "last_week", "last_month", "all"],
                    "description": "Optional relative period.",
                },
                "year_from": {"type": "integer",
                              "description": "Optional start year."},
                "year_to": {"type": "integer",
                            "description": "Optional end year."},
                "sender": {
                    "type": "string",
                    "enum": ["any", "human", "bot", "unknown"],
                    "description": "Optional sender-kind filter.",
                },
                "quote_forward": {
                    "type": "string",
                    "enum": ["include", "exclude", "only"],
                    "description": "Quoted/forwarded message handling.",
                },
            },
            []),
        auth_class="memory_read",
        effect="read",
        output_types=("text", "evidence"),
        idempotent=True,
        retryable=True,
        category="memory_read",
        gates=("MCA_CHAT_STATISTICS_ENABLED",),
        enabled=_chat_statistics_enabled,

        purpose=("Посчитать сообщения, упоминания или авторов по истории "
                 "чата через каноническую статистику."),
        input_forms=("natural_message", "tool_call", "query", "period"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="none",
        payment="none",
        result_semantics=("Возвращает измеренные числа и честное покрытие; "
                          "не выдумывает значения."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
        handler="services.universal_capabilities:get_chat_analytics",
    )
    chat_summary = CapabilityDeclaration(
        capability_id="chat_summary",
        tool_name="summarize_chat",
        title="Сводка чата",
        label="сводка чата",
        schema=_tool_schema(
            "summarize_chat",
            "Build a read-only preview summary of recent chat history with the "
            "existing Summary pipeline (no publication, no memory writes, no "
            "charges). Use when the user asks for a summary/recap of recent "
            "conversation. Requires the canonical summary generator in the "
            "runtime; otherwise reports it as unavailable.",
            {
                "hours": {
                    "type": "integer",
                    "minimum": 1,
                    "description": "Window size in hours (optional).",
                },
            },
            []),
        auth_class="external_read",
        effect="read",
        output_types=("text", "evidence"),
        idempotent=True,
        retryable=True,
        category="external_read",
        gates=("flags.summary_enabled",),
        enabled_for_chat=_summary_enabled_for_chat,

        purpose=("Сделать краткую сводку недавней переписки чата без записи "
                 "в память и без публикации."),
        input_forms=("natural_message", "tool_call", "command"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="none",
        payment="none",
        result_semantics=("Возвращает read-only сводку; при недоступном "
                          "генераторе честно сообщает недоступность."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
        handler="services.universal_capabilities:summarize_chat",
    )
    chart_render = CapabilityDeclaration(
        capability_id="render_chart",
        tool_name="render_chart",
        title="График из данных",
        label="построение графика",
        schema=_tool_schema(
            "render_chart",
            "Render verified numeric rows as a deterministic PNG chart "
            "(bar or line) without generative image cost. Provide typed "
            "series with points; returns a durable artifact ref suitable for "
            "send_media or a following step. All series on one chart must "
            "share the same unit (pass unit once, or identical per-series "
            "units); incompatible units are refused. Use null/missing y to "
            "preserve a gap; nonexistent values are not invented and an "
            "all-missing series returns an honest error.",
            {
                "chart_type": {"type": "string",
                               "enum": ["bar", "line"]},
                "title": {"type": "string"},
                "x_label": {"type": "string"},
                "y_label": {"type": "string"},
                "unit": {"type": "string"},
                "series": {
                    "type": "array",
                    "minItems": 1,
                    "items": {
                        "type": "object",
                        "properties": {
                            "label": {"type": "string"},
                            "unit": {"type": "string"},
                            "points": {
                                "type": "array",
                                "minItems": 1,
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "x": {},
                                        "y": {"type": ["number", "null"]},
                                        "source": {"type": "string"},
                                    },
                                    "required": ["x"],
                                },
                            },
                        },
                        "required": ["points"],
                    },
                },
            },
            ["series"]),
        auth_class="external_read",
        effect="read",
        output_types=("artifact", "media", "text"),
        idempotent=True,
        retryable=True,
        category="external_read",

        purpose=("Построить точный график из проверенных числовых рядов "
                 "без расхода художественной генерации."),
        input_forms=("natural_message", "tool_call", "data", "artifact"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="none",
        payment="none",
        result_semantics=("Возвращает PNG-артефакт и исходные точки; "
                          "не публикует файл сам и не выдумывает значения."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
        handler="services.universal_capabilities:render_chart",
    )
    linked_chat = CapabilityDeclaration(
        capability_id="linked_chat",
        tool_name="linked_chat",
        title="Соседний чат по явной связи",
        label="соседний чат по явной связи",
        schema=_tool_schema(
            "linked_chat",
            "Use an explicitly linked adjacent chat. The current chat is the "
            "source; target_chat_id must be an active directional link with "
            "the exact action/scope permission. Operations: read_recent "
            "(read), observe_events (observe metadata only), analyze "
            "(analyze), transfer_text (transfer), publish_result "
            "(publish_result), transfer_media (transfer or publish_original). "
            "No link means no access; A->B never grants B->A or A->C.",
            {
                "operation": {
                    "type": "string",
                    "enum": ["read_recent", "observe_events", "analyze",
                             "transfer_text", "publish_result",
                             "transfer_media"],
                },
                "target_chat_id": {"type": "integer"},
                "topic_id": {"type": "integer"},
                "data_class": {
                    "type": "string",
                    "enum": ["text", "metadata", "media"],
                },
                "limit": {"type": "integer", "minimum": 1},
                "text": {"type": "string"},
                "media": {"type": "string"},
                "asset_id": {"type": "string"},
                "reply_to_message_id": {"type": "integer"},
                "preserve_original": {"type": "boolean"},
                "caption": {"type": "string"},
            },
            ["operation", "target_chat_id"]),
        auth_class="chat_write",
        effect="create",
        output_types=("text", "artifact", "message", "evidence"),
        idempotent=False,
        retryable=False,
        category="external_write",
        purpose=("Читать, анализировать и передавать разрешённый результат "
                 "в соседний чат только по явной направленной связи."),
        input_forms=("natural_message", "tool_call", "link", "artifact"),
        execution_kinds=("one_shot", "deferred"),
        composable=True,
        confirmation="explicit_turn",
        payment="none",
        result_semantics=("Данные или результат доставлены только в пределах "
                          "согласованной связи; отзыв связи прекращает "
                          "зависимые действия."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
        handler="services.universal_capabilities:linked_chat",
    )
    shop_request = CapabilityDeclaration(
        capability_id="shop_service_request",
        tool_name="shop_service_request",
        title="Запрос услуги магазина или модерации",
        label="запрос услуги магазина или модерации",
        schema=_tool_schema(
            "shop_service_request",
            "Start, continue or cancel a shop/moderation service through the "
            "existing checkout/panel/vote flow. This NEVER applies a moderation "
            "effect, starts a paid order or charges by itself: the canonical "
            "shop handler resolves catalog price, permissions, votes and the "
            "buyer's explicit confirmation in the existing panel flow. Use "
            "service_id moderation for moderation requests and fill the "
            "moderation fields; use personality/task/image_generation/"
            "personality_vote/avatar for other services. The chat and user "
            "are always the trusted current "
            "context; price, totals, order ids, grants and user/chat ids are "
            "not accepted from arguments.",
            {
                "target_chat_id": {
                    "type": "integer",
                    "description": ("Explicit linked target chat for a "
                                    "moderation checkout in that chat; "
                                    "requires the directional moderate link "
                                    "and both-side access."),
                },
                "service_id": {
                    "type": "string",
                    "enum": ["personality", "task", "moderation",
                             "image_generation", "personality_vote",
                             "avatar"],
                    "description": "Canonical shop service id.",
                },
                "service_action": {
                    "type": "string",
                    "enum": ["start", "cancel"],
                    "description": "Start a checkout or cancel an open one.",
                },
                "description": {
                    "type": "string",
                    "description": "Free user request text for the service.",
                },
                "duration_seconds": {
                    "type": "integer",
                    "description": "Requested term in seconds, if any.",
                },
                "action": {
                    "type": "string",
                    "description": ("Moderation capability/action id, e.g. "
                                    "mute, ban, kick, media_restrict, "
                                    "media_allow, unmute, unban, "
                                    "delete_message, warn."),
                },
                "target_username": {
                    "type": "string",
                    "description": "Moderation target @username or name is "
                                   "not trusted as identity by itself; the "
                                   "canonical resolver verifies it.",
                },
                "target_label": {
                    "type": "string",
                    "description": "Visible participant label/name.",
                },
                "target_ref": {
                    "type": "string",
                    "description": "Opaque candidate reference from canonical context.",
                },
                "match_media": {
                    "type": "string",
                    "description": "Optional formal media-kind filter.",
                },
                "indefinite": {
                    "type": "boolean",
                    "description": "Explicit indefinite term where supported.",
                },
                "effect_duration_seconds": {
                    "type": "integer",
                    "description": "Optional moderation effect duration.",
                },
                "schedule": {
                    "type": "object",
                    "description": "Optional canonical moderation schedule.",
                },
                "relation": {
                    "type": "string",
                    "enum": ["new", "continue", "edit"],
                    "description": "Relation to an already open checkout.",
                },
            },
            ["service_id"]),
        auth_class="service_request",
        effect="create",
        output_types=("text", "message", "delivery"),
        idempotent=False,
        retryable=False,
        category="external_write",

        purpose=("Запустить, продолжить или отменить оформление услуги "
                 "магазина или модерации; оплата, голос и действие "
                 "начинаются только после серверного подтверждения."),
        input_forms=("natural_message", "tool_call", "reply", "media",
                     "link", "participant"),
        execution_kinds=("one_shot", "deferred", "periodic", "conditional",
                         "indefinite"),
        composable=False,
        confirmation="preview_and_confirm",
        payment="shop",
        result_semantics=("Создаёт или обновляет черновик/предложение; "
                          "заказ, голос и эффект появляются только после "
                          "подтверждения, оплаты и/или голосования."),
        cancel_supported=True, modify_supported=True,
        handler="services.universal_capabilities:shop_service_request",
    )
    browser_use = CapabilityDeclaration(
        capability_id="browser_use",
        tool_name="browser",
        title="Браузер и скриншоты страниц",
        label="просмотр веб-страниц и скриншоты",
        schema=_tool_schema(
            "browser",
            "Browse an arbitrary PUBLIC HTTP(S) web page in an isolated "
            "headless browser and interact with it. Actions: open (url; "
            "returns session_id, final URL, title and HTTP status); text "
            "(visible page text, optionally inside selector/role+name/"
            "target_text); elements (accessible links, buttons, inputs, "
            "images and other interactive elements with role, name, "
            "selector, href/src and value); scroll (direction up/down/top/"
            "bottom, optional pixels, or scroll a selector into view); "
            "click (selector, role+name, or target_text; follows links and "
            "buttons); fill (target + value); press (key, optional target); "
            "screenshot (scope viewport/full_page/element, format png/jpeg, "
            "optional analyze=true; saves a real page screenshot into chat "
            "media with origin web_screenshot); analyze (runs existing "
            "Vision on the last or explicitly given screenshot artifact); "
            "close. Use execute_web_search for internet search, then open a "
            "found URL here; pass the returned artifact id/token to "
            "send_media to deliver a screenshot. The browser session is "
            "chat-scoped, fresh and isolated (no saved profile, cookies or "
            "logins). Local files, localhost/private/internal networks, "
            "metadata services and non-HTTP(S) schemes are blocked; CAPTCHA, "
            "login walls and paywalls are not bypassed; unavailable or "
            "blocked sources return truthful errors and never substitute "
            "another image.",
            {
                "action": {
                    "type": "string",
                    "enum": ["open", "text", "elements", "scroll", "click",
                             "fill", "press", "screenshot", "analyze",
                             "close"],
                    "description": "Browser operation to perform.",
                },
                "url": {
                    "type": "string",
                    "description": "Public HTTP(S) URL for action=open.",
                },
                "session": {
                    "type": "string",
                    "description": ("Optional session_id returned by open; "
                                    "omit to use the chat's current page."),
                },
                "selector": {
                    "type": "string",
                    "description": ("CSS selector for a page element or "
                                    "region."),
                },
                "role": {
                    "type": "string",
                    "description": ("Accessible ARIA role to locate an "
                                    "element (for example link, button, "
                                    "textbox, img)."),
                },
                "name": {
                    "type": "string",
                    "description": ("Optional accessible name for the "
                                    "given role."),
                },
                "target_text": {
                    "type": "string",
                    "description": ("Visible text used to locate an "
                                    "element."),
                },
                "value": {
                    "type": "string",
                    "description": "Text to enter for action=fill.",
                },
                "key": {
                    "type": "string",
                    "description": ("Key to press for action=press (for "
                                    "example Enter or Tab)."),
                },
                "direction": {
                    "type": "string",
                    "enum": ["up", "down", "top", "bottom"],
                    "description": "Scroll direction for action=scroll.",
                },
                "pixels": {
                    "type": "integer",
                    "minimum": 1,
                    "description": ("Optional scroll distance in pixels "
                                    "(default one viewport)."),
                },
                "scope": {
                    "type": "string",
                    "enum": ["viewport", "full_page", "element"],
                    "description": "Screenshot region for action=screenshot.",
                },
                "format": {
                    "type": "string",
                    "enum": ["png", "jpeg"],
                    "description": "Screenshot image format.",
                },
                "analyze": {
                    "type": "boolean",
                    "description": ("For screenshot: also run existing "
                                    "Vision on the captured image."),
                },
                "artifact": {
                    "type": "string",
                    "description": ("Screenshot artifact id or typed token "
                                    "for action=analyze; omit to analyze "
                                    "the current page's last screenshot."),
                },
                "wait_ms": {
                    "type": "integer",
                    "minimum": 0,
                    "description": ("Optional wait after open/click/press "
                                    "for dynamic JavaScript to settle."),
                },
                "wait_for": {
                    "type": "string",
                    "description": ("Optional CSS selector to wait for "
                                    "after open/click/press."),
                },
            },
            ["action"]),
        auth_class="external_read",
        effect="read",
        output_types=("text", "artifact", "media", "evidence"),
        idempotent=False,
        retryable=False,
        category="external_read",
        gates=("safe_fetch", "chromium"),
        enabled=_browser_enabled,

        purpose=("Открывать публичные веб-страницы, читать видимый текст и "
                 "элементы, прокручивать, переходить по ссылкам, "
                 "взаимодействовать с доступными элементами и делать "
                 "скриншоты страницы или её части."),
        input_forms=("natural_message", "tool_call", "link", "url"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="none",
        payment="none",
        result_semantics=("Возвращает фактические URL, заголовок, видимый "
                          "текст, элементы или PNG/JPEG-артефакт с "
                          "происхождением web_screenshot; скриншот можно "
                          "передать в Vision или отправить через "
                          "send_media; при недоступном или запрещённом "
                          "источнике возвращает честную ошибку без подмены "
                          "изображения."),
        cancel_supported=False, modify_supported=False,
        restore_supported=False,
        handler="services.universal_capabilities:browser",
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
        chat_analytics,
        chat_summary,
        shop_request,
        browser_use,
        # Combined audit 2026-12-23: new tools are appended at the canonical
        # tail ("new tool in the tail"), preserving the existing 32-entry order.
        chart_render,
        linked_chat,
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
    if decl is None:
        return True
    # A declaration without a resolvable handler is not a usable capability:
    # do not announce it to the model as if it executed something.
    if decl.handler is None or get_handler(decl.tool_name) is None:
        return False
    if decl.enabled is None:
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
    # Registration/unregistration changes the answer to "what is ready" even
    # within the registry TTL; drop the loaded capability-state view and the
    # static capability-truth metadata cache so the next planner/writer/
    # self-view read reflects the new registration.
    mod = sys.modules.get("services.capability_registry")
    invalidate = getattr(mod, "invalidate", None) if mod is not None else None
    if callable(invalidate):
        try:
            invalidate()
        except Exception:
            pass
    truth_mod = sys.modules.get("services.self_capability_truth")
    invalidate_truth = (getattr(truth_mod, "invalidate_static_cache", None)
                        if truth_mod is not None else None)
    if callable(invalidate_truth):
        try:
            invalidate_truth()
        except Exception:
            pass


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
