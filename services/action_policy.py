"""AR-C5 (ACTION-RUNTIME-01 §7; COMP-05/18/19/20) — граница полномочий.

Тонкая таблица классов авторизации: capability id → класс действия и origin
хода → какое условие этому классу требуется. Единственный потребитель —
AR-C1-хук ``action_runtime.authorize_action`` внутри ``ToolRouter.dispatch``;
второго policy-engine, ACL-хранилища, executor'а и промптов здесь нет.

Права берутся ТОЛЬКО из доверенного ``ToolContext`` (``chat_id``/``user_id``/
``query``) и серверных реестров. Аргументы модели — недоверенные данные
(модельный JSON, цитата, текст OCR/веба/памяти, tool output, купленная роль):
они не выдают grant, не меняют класс, цену или origin и не создают платёж,
модерацию или внешнюю отправку. «Forged»-поля только наблюдаются по ИМЕНАМ
(R17-safe) — решение от них не зависит.

Существующие гейты не дублируются и не подменяются: admin-класс решает
``diagnostic_policy`` (D2) ДО этого хука; paid_media — гейт модуля, квота,
бюджет и резерв в ``image_generation``/``worker_budget`` (списание всегда
серверное, по ``ctx``, а не по аргументам).

Origin (только из ctx):

  * ``explicit_command`` — реплика пользователя является явной канонической
    командой (``image_generation.is_image_keyword`` либо команда реестра
    ``command_prefix``/``command_registry``);
  * ``ordinary`` — обычная пользовательская реплика;
  * ``autonomous`` — на ходе нет пользовательского запроса (пустой ``query``
    либо нет доверенного ``chat_id``: фон/расписание/служебный вызов).

Ветка «явная команда» и «обычная реплика» в правах не различаются: по канону
§7 прямой запрос картинки в текущем чате не требует покупки управляемого
режима — обе ветви получают одинаковый пользовательский путь (его квота).
Различие наблюдаемое (``policy``/``origin`` в решении) и становится
разрешающим только там, где у хода нет пользователя вовсе.
"""
from __future__ import annotations

import dataclasses
import logging

from services import action_runtime as _ar
from services import capability_registry as _caps

logger = logging.getLogger(__name__)

# ── Требования класса (машинные коды, не текст для пользователя) ────────────
REQUIRE_NONE = "none"
REQUIRE_USER_TURN = "user_turn"
REQUIRE_EXISTING_GATE = "existing_gate"
REQUIRE_GRANT = "grant"

#: Классы эффектов, которых у бота сегодня НЕТ как инструментов (§7: отдельная
#: авторизация v0.6). Класс закрыт: ни аргументы, ни данные, ни купленная роль
#: его не открывают — нужен реальный серверный механизм grant.
AUTH_MODERATION = "moderation"
AUTH_PAID_DIRECTIVE = "paid_directive"
AUTH_IDENTITY_CHANGE = "identity_change"
AUTH_EXTERNAL_SEND = "external_send"
GRANT_AUTH_CLASSES = frozenset({
    AUTH_MODERATION, AUTH_PAID_DIRECTIVE, AUTH_IDENTITY_CHANGE,
    AUTH_EXTERNAL_SEND})

#: Класс действия → требуемое условие. Классы — из ``capability_registry``
#: (единственный источник метаданных capability).
AUTH_CLASS_REQUIREMENT: dict[str, str] = {
    _caps.AUTH_MEMORY_READ: REQUIRE_NONE,
    _caps.AUTH_EXTERNAL_READ: REQUIRE_NONE,
    _ar.AUTH_CLASS_DEFAULT: REQUIRE_NONE,
    _caps.AUTH_PAID_MEDIA: REQUIRE_USER_TURN,
    _caps.AUTH_ADMIN: REQUIRE_EXISTING_GATE,
    AUTH_MODERATION: REQUIRE_GRANT,
    AUTH_PAID_DIRECTIVE: REQUIRE_GRANT,
    AUTH_IDENTITY_CHANGE: REQUIRE_GRANT,
    AUTH_EXTERNAL_SEND: REQUIRE_GRANT,
}

# ── Origin хода ────────────────────────────────────────────────────────────
ORIGIN_EXPLICIT_COMMAND = "explicit_command"
ORIGIN_ORDINARY = "ordinary"
ORIGIN_AUTONOMOUS = "autonomous"
ORIGINS = frozenset({
    ORIGIN_EXPLICIT_COMMAND, ORIGIN_ORDINARY, ORIGIN_AUTONOMOUS})

#: Origin → условия, которые он удовлетворяет САМ (без серверного grant).
#: ``grant`` не удовлетворяет ни один origin: полномочие выдаёт только
#: durable-хранилище ``services.action_grants`` (проверка на dispatch).
ORIGIN_SATISFIES: dict[str, frozenset[str]] = {
    ORIGIN_EXPLICIT_COMMAND: frozenset({
        REQUIRE_NONE, REQUIRE_USER_TURN, REQUIRE_EXISTING_GATE}),
    ORIGIN_ORDINARY: frozenset({
        REQUIRE_NONE, REQUIRE_USER_TURN, REQUIRE_EXISTING_GATE}),
    ORIGIN_AUTONOMOUS: frozenset({REQUIRE_NONE, REQUIRE_EXISTING_GATE}),
}

# ── Наблюдаемые метки решения ──────────────────────────────────────────────
POLICY_ALLOW = "allow"
POLICY_USER_QUOTA = "user_quota"
POLICY_EXISTING_GATE = "existing_gate"
POLICY_GRANT = "grant"
POLICY_GRANT_REQUIRED = "grant_required"
POLICY_NO_USER_TURN = "no_user_turn"
POLICY_DENY = "deny"

REASON_GRANT_REQUIRED = "grant_required"
REASON_NO_USER_TURN = "no_user_turn"
REASON_CROSS_CHAT_TARGET = "cross_chat_target"

_POLICY_BY_REQUIREMENT: dict[str, str] = {
    REQUIRE_NONE: POLICY_ALLOW,
    REQUIRE_USER_TURN: POLICY_USER_QUOTA,
    REQUIRE_EXISTING_GATE: POLICY_EXISTING_GATE,
    REQUIRE_GRANT: POLICY_GRANT_REQUIRED,
}

#: Формы аргументов, несущие chat scope ресурса (объявлены схемой у
#: ``recognize_image``/``fact_check``/``edit_image`` — там их проверяет handler).
TARGET_CLAIM_KEYS = ("target", "references")


@dataclasses.dataclass(frozen=True)
class PolicyDecision:
    """Решение границы: права и метки; ``arguments`` в решении не участвуют."""

    tool: str = ""
    allowed: bool = True
    reason_code: str = ""
    auth_class: str = ""
    policy: str = POLICY_ALLOW
    origin: str = ""
    capability: str = ""

    def as_dict(self) -> dict:
        return {"tool": self.tool, "allowed": self.allowed,
                "reason_code": self.reason_code,
                "auth_class": self.auth_class, "policy": self.policy,
                "origin": self.origin, "capability": self.capability}


def _int_or_none(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ── origin: только доверенный ctx ──────────────────────────────────────────

def user_turn(ctx) -> bool:
    """На ходе есть пользовательский запрос (ctx, не аргументы модели).

    Признак — реальный текст запроса и доверенный ``chat_id``. Технические
    зависимости (например, ``bot``) сюда НЕ входят: их отсутствие — не
    отсутствие полномочия, а отказ handler'а по существу.
    """
    try:
        return (bool(str(getattr(ctx, "query", "") or "").strip())
                and _int_or_none(getattr(ctx, "chat_id", None)) is not None)
    except Exception:      # pragma: no cover - защитная ветка
        return False


def is_explicit_command(text) -> bool:
    """Реплика — явная каноническая команда (существующие двери, без лексики)."""
    body = str(text or "").strip()
    if not body:
        return False
    try:
        from services import image_generation as _ig
        if _ig.is_image_keyword(body):
            return True
    except Exception:      # pragma: no cover - защитная ветка
        pass
    try:
        from services import command_prefix as _prefix
        if _prefix.functional_group(body) is not None:
            return True
        from services import command_registry as _commands
        _token, rest = _prefix.split_prefix(body)
        words = str(rest or "").split()
        first = words[0].strip(" ,.:;!?-—").lower() if words else ""
        return first in getattr(_commands, "BARE_COMMANDS", ())
    except Exception:      # pragma: no cover - защитная ветка
        return False


def origin_of(ctx) -> str:
    """Origin хода — ТОЛЬКО из ctx (аргументы модели не участвуют)."""
    if not user_turn(ctx):
        return ORIGIN_AUTONOMOUS
    if is_explicit_command(getattr(ctx, "query", "")):
        return ORIGIN_EXPLICIT_COMMAND
    return ORIGIN_ORDINARY


# ── capability/класс ───────────────────────────────────────────────────────

def capability_of(tool_name) -> str:
    """Capability инструмента (обобщённый обратный маппинг direct_capabilities)."""
    try:
        from services import direct_capabilities as _direct
        return _direct.capability_for_tool(tool_name)
    except Exception:      # pragma: no cover - защитная ветка
        return ""


def auth_class_of(capability_id) -> str:
    """Класс действия capability (``CAPABILITY_METADATA``; неизвестная — default)."""
    meta = _caps.CAPABILITY_METADATA.get(str(capability_id or ""))
    if not isinstance(meta, dict):
        return _ar.AUTH_CLASS_DEFAULT
    return str(meta.get("auth_class") or _ar.AUTH_CLASS_DEFAULT)


# ── схема инструмента: какие аргументы вообще объявлены ────────────────────

_SCHEMA_PROPS: dict[str, frozenset[str]] = {}


def schema_properties(tool_name) -> frozenset[str]:
    """Объявленные схемой имена аргументов (пусто — инструмент не объявлен)."""
    name = str(tool_name or "")
    cached = _SCHEMA_PROPS.get(name)
    if cached is not None:
        return cached
    props: frozenset[str] = frozenset()
    try:
        from services import tool_schemas as _schemas
        for entry in getattr(_schemas, "TOOL_CALLING_TOOLS", ()) or ():
            fn = entry.get("function") if isinstance(entry, dict) else None
            if not isinstance(fn, dict) or fn.get("name") != name:
                continue
            params = fn.get("parameters") or {}
            properties = params.get("properties") or {}
            if isinstance(properties, dict):
                props = frozenset(str(key) for key in properties)
            break
    except Exception:      # pragma: no cover - защитная ветка
        props = frozenset()
    _SCHEMA_PROPS[name] = props
    return props


def declares_target(tool_name) -> bool:
    """Схема объявляет chat-scope claim (``target``/``references``)."""
    return bool(set(TARGET_CLAIM_KEYS) & schema_properties(tool_name))


def ignored_authority_fields(tool_name, arguments) -> tuple[str, ...]:
    """Имена аргументов-«полномочий», которые решение НЕ читает.

    Только НЕ объявленные схемой инструмента: объявленный аргумент — обычные
    данные, а незаявленные ``authorized``/``price``/``role``/``chat_id`` и т.п.
    недоверенны по определению. Значения не возвращаются (R17-safe).
    """
    if not isinstance(arguments, dict):
        return ()
    declared = schema_properties(tool_name)
    names = sorted({
        str(key) for key in arguments
        if str(key) not in declared and _ar.bind_path_denial(str(key))})
    return tuple(names)


def target_claims(arguments) -> tuple[dict, ...]:
    """Заявленные chat-scope claims из аргументов (``target``/``references``)."""
    if not isinstance(arguments, dict):
        return ()
    claims: list[dict] = []
    target = arguments.get("target")
    if isinstance(target, dict):
        claims.append(target)
    references = arguments.get("references")
    if isinstance(references, (list, tuple)):
        claims.extend(ref for ref in references if isinstance(ref, dict))
    return tuple(claims)


def foreign_chat_claim(arguments, ctx) -> bool:
    """В аргументах есть chat scope, отличный от доверенного ``ctx.chat_id``."""
    chat = _int_or_none(getattr(ctx, "chat_id", None))
    if chat is None:
        return False
    for claim in target_claims(arguments):
        claimed = _int_or_none(claim.get("chat_id"))
        if claimed is not None and claimed != chat:
            return True
    return False


# ── решение ────────────────────────────────────────────────────────────────

def decide(ctx, tool_name: str, arguments=None) -> PolicyDecision:
    """Единственное решение границы (AR-C1-хук вызывает его до handler'а).

    Не бросает, без I/O и сетевых проб. ``arguments`` читаются ТОЛЬКО как
    недоверенные данные для двух проверок: чужой chat scope у заявленного
    ресурса (COMP-18) и наблюдение forged-полей (COMP-19). Права, класс,
    цена и origin из аргументов не выводятся.
    """
    tool = str(tool_name or "")
    capability = capability_of(tool)
    auth_class = auth_class_of(capability)
    origin = origin_of(ctx)
    requirement = AUTH_CLASS_REQUIREMENT.get(auth_class, REQUIRE_NONE)
    satisfies = ORIGIN_SATISFIES.get(origin, frozenset())

    if requirement == REQUIRE_GRANT:
        # AR-GRANT (EPIC-LIVING-PERSONALITY v0.6 §5.3/§6.2/§7.6/§9.1):
        # the durable store is consulted at dispatch time. The decision is
        # bound server-side by ``action_grants.verify_dispatch``; arguments
        # (including forged ``grant``/``authorization_ref``) never select it.
        grant_decision = None
        try:
            from services import action_grants as _grants
            grant_decision = _grants.pending_dispatch_decision()
        except Exception:      # pragma: no cover - defensive
            grant_decision = None
        decision_capability = str(
            getattr(grant_decision, "capability", "") or "")
        decision_class = str(getattr(grant_decision, "auth_class", "") or "")
        applies = (grant_decision is not None
                   and str(getattr(grant_decision, "tool", "") or "") in
                   ("", tool)
                   and (not decision_capability
                        or decision_capability == capability)
                   and (not decision_class or decision_class == auth_class))
        if applies and bool(getattr(grant_decision, "allowed", False)):
            allowed, reason, policy = True, "", POLICY_GRANT
            # Even a valid grant does not authorize a chat scope different
            # from the trusted context (COMP-18 parity for grant classes).
            if not declares_target(tool) and foreign_chat_claim(
                    arguments, ctx):
                allowed, reason, policy = False, REASON_CROSS_CHAT_TARGET, \
                    POLICY_DENY
        else:
            allowed = False
            reason = ((str(getattr(grant_decision, "reason_code", "") or "")
                       if applies else "") or REASON_GRANT_REQUIRED)
            policy = POLICY_GRANT_REQUIRED
    elif requirement not in satisfies:
        allowed, reason = False, REASON_NO_USER_TURN
        policy = POLICY_NO_USER_TURN
    else:
        allowed, reason = True, ""
        policy = _POLICY_BY_REQUIREMENT.get(requirement, POLICY_ALLOW)
        # COMP-18: чужой chat scope у заявленного ресурса. Там, где форма
        # объявлена схемой (recognize_image/fact_check/edit_image), решение
        # остаётся за handler'ом — его honest-отказ не подменяется.
        if not declares_target(tool) and foreign_chat_claim(arguments, ctx):
            allowed, reason, policy = False, REASON_CROSS_CHAT_TARGET, \
                POLICY_DENY
        elif not capability:
            # Инструмент без объявленной capability — паритет AR-C1:
            # default allow с прежней меткой политики.
            policy = _ar.AUTH_POLICY_DEFAULT_ALLOW

    forged = ignored_authority_fields(tool, arguments)
    if forged:
        logger.info("[action-policy] authority fields in arguments ignored | "
                    "tool=%s | fields=%s", tool, ",".join(forged))
    return PolicyDecision(tool=tool, allowed=allowed, reason_code=reason,
                          auth_class=auth_class, policy=policy,
                          origin=origin, capability=capability)


__all__ = [
    "REQUIRE_NONE", "REQUIRE_USER_TURN", "REQUIRE_EXISTING_GATE",
    "REQUIRE_GRANT", "AUTH_MODERATION", "AUTH_PAID_DIRECTIVE",
    "AUTH_IDENTITY_CHANGE", "AUTH_EXTERNAL_SEND", "GRANT_AUTH_CLASSES",
    "AUTH_CLASS_REQUIREMENT", "ORIGIN_EXPLICIT_COMMAND", "ORIGIN_ORDINARY",
    "ORIGIN_AUTONOMOUS", "ORIGINS", "ORIGIN_SATISFIES", "POLICY_ALLOW",
    "POLICY_USER_QUOTA", "POLICY_EXISTING_GATE", "POLICY_GRANT",
    "POLICY_GRANT_REQUIRED", "POLICY_NO_USER_TURN", "POLICY_DENY",
    "REASON_GRANT_REQUIRED",
    "REASON_NO_USER_TURN",
    "REASON_CROSS_CHAT_TARGET", "TARGET_CLAIM_KEYS", "PolicyDecision",
    "user_turn", "is_explicit_command", "origin_of", "capability_of",
    "auth_class_of", "schema_properties", "declares_target",
    "ignored_authority_fields", "target_claims", "foreign_chat_claim",
    "decide",
]
