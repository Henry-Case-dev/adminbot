"""A9 round1026 (`agentic-events-graph-round1026`, ADR-1026-22 D2/D5/D11) —
единая R17-safe точка эмиссии диагностических событий §49 (+ F0.3
``ANTI_CLICHE_*``) поверх **существующего** structured-logger и in-memory
реестра ``RunSnapshotStore`` (ExecutionGraph).

Границы (D2/D5/D11/D14):
  * это НЕ система аналитики и НЕ второй event-store: тонкая **синхронная**
    обёртка ``emit_agentic_event`` (без ``await``/``create_task``, без
    блокирующего ввода-вывода), которая логирует R17-safe строку
    ``event=<TYPE> | k=v`` и аддитивно пишет событие в существующий
    ``execution_graph_source`` (прецедент F0.3 ``_event``);
  * **kill-switch** ``AGENTIC_EVENTS_ENABLED`` (env-only, default ON) резолвится
    per-call; OFF → 0 событий/узлов, паритет baseline;
  * **закрытый enum** ``AGENTIC_EVENT_TYPES`` = 12 §49-типов + 8
    ``ANTI_CLICHE_*`` = 20; событие вне enum не эмитится;
  * **R17-whitelist**: пропускаются только id/числа/enum-коды/имена
    инструментов/``reason_code``; значения-строки валидируются по строгому
    паттерну **без пробелов** (текст сообщений/досье/промпты в событие не
    попадают). Ключи вне whitelist отбрасываются;
  * **fail-open**: любая ошибка эмиссии/валидации → ``return`` без эффекта;
    основной поток (решение/инструмент/изображение) не меняется.
"""
from __future__ import annotations

import logging
import re
import time

from config.settings import settings

logger = logging.getLogger(__name__)

SCHEMA_VERSION = "1"

# ── закрытый enum типов событий (D5/D11) ────────────────────────────────────
# 12 §49-типов (диагностика решений).
DECISION_START = "DECISION_START"
DECISION_COMPLETE = "DECISION_COMPLETE"
TOOL_PLAN_CREATED = "TOOL_PLAN_CREATED"
TOOL_CALL_START = "TOOL_CALL_START"
TOOL_CALL_COMPLETE = "TOOL_CALL_COMPLETE"
TOOL_CALL_FAILED = "TOOL_CALL_FAILED"
REACTION_SENT = "REACTION_SENT"
MESSAGE_IGNORED = "MESSAGE_IGNORED"
IMAGE_CONTEXT_RESOLVED = "IMAGE_CONTEXT_RESOLVED"
IMAGE_GENERATION_START = "IMAGE_GENERATION_START"
IMAGE_GENERATION_COMPLETE = "IMAGE_GENERATION_COMPLETE"
IMAGE_GENERATION_FAILED = "IMAGE_GENERATION_FAILED"
# IMG-SIM-01: per-call observability of the isolated external image provider
# simulator (R17-safe: scenario/id/hash/model/size only, never prompt/bytes).
IMAGE_PROVIDER_SIMULATED = "IMAGE_PROVIDER_SIMULATED"

# 8 F0.3 ANTI_CLICHE_*-событий (воркер; в чат-граф не форсируются, D11).
ANTI_CLICHE_UPDATE_START = "ANTI_CLICHE_UPDATE_START"
ANTI_CLICHE_MODEL_REQUEST = "ANTI_CLICHE_MODEL_REQUEST"
ANTI_CLICHE_MODEL_RESPONSE = "ANTI_CLICHE_MODEL_RESPONSE"
ANTI_CLICHE_PARSE_ERROR = "ANTI_CLICHE_PARSE_ERROR"
ANTI_CLICHE_DEDUP_COMPLETE = "ANTI_CLICHE_DEDUP_COMPLETE"
ANTI_CLICHE_SAVE_COMPLETE = "ANTI_CLICHE_SAVE_COMPLETE"
ANTI_CLICHE_UPDATE_COMPLETE = "ANTI_CLICHE_UPDATE_COMPLETE"
ANTI_CLICHE_UPDATE_FAILED = "ANTI_CLICHE_UPDATE_FAILED"

# ── ASAP-3 (round 1028, ADR-1028-2 D15): +7 DIRECT_/CONTEXT_-событий ────────
# Аддитивно к закрытому enum A9 (§30–§33 ТЗ): trigger/decision-наблюдаемость
# direct-чата и context-composer телеметрия. R17-safe: только id/enum/числа —
# raw user text/промпты/ответы LLM запрещены (проверка тестами).
DIRECT_TRIGGER = "DIRECT_TRIGGER"
DIRECT_SILENT_ACK = "DIRECT_SILENT_ACK"
DIRECT_SILENT_ACK_FAILED = "DIRECT_SILENT_ACK_FAILED"
CONTEXT_CAPACITY = "CONTEXT_CAPACITY"
CONTEXT_SELECT = "CONTEXT_SELECT"
CONTEXT_PRESSURE = "CONTEXT_PRESSURE"
CONTEXT_PHYSICAL_OVERFLOW = "CONTEXT_PHYSICAL_OVERFLOW"
# Rework round 1 (H2/D6): пол fresh tail engaged — давление срезало tail до
# минимума CHAT_FRESH_TAIL_MIN_MESSAGES (ниже — только CONTEXT_PHYSICAL_
# OVERFLOW). Аддитивно к enum A9 (27→28).
CONTEXT_TAIL_FLOOR_CLAMPED = "CONTEXT_TAIL_FLOOR_CLAMPED"

# ── ASAP-3.1 (round 1028, ADR-1028-3, §49): +5 событий бюджетов/реакций ─────
# Аддитивно к закрытому enum (28→33); коллизий с DIRECT_*/DECISION_*/CONTEXT_*
# нет. R17-safe: только id/enum/числа — raw user text/промпты запрещены.
MODEL_CAPACITY_RESOLVED = "MODEL_CAPACITY_RESOLVED"
AUTO_CONTEXT_BUDGET = "AUTO_CONTEXT_BUDGET"
DIRECT_REACT = "DIRECT_REACT"
SUMMARY_L1_CHUNKED = "SUMMARY_L1_CHUNKED"
SUMMARY_COVERAGE_DEGRADED = "SUMMARY_COVERAGE_DEGRADED"

# ── ASAP 7 (F1, §1.4/§1.5 architecture.md): +2 события Direct L1 Planner ────
# Аддитивно к закрытому enum (33→35). R17-safe: enum/числа/имена capabilities
# — raw user text/промпты/план-текст запрещены.
L1_PLAN = "L1_PLAN"
L1_CAPABILITY_REJECTED = "L1_CAPABILITY_REJECTED"

# ── AR-C6 (ACTION-RUNTIME-COMPOSITION-01, COMP-25): +3 события action-слоя ────
# Аддитивно к закрытому enum (35→38). Аддитивные R17-safe имена для
# производства/доставки/bind-skip; читаются inspector'ом через
# `execution_graph_source.build_action_view`. Эмиттеры — существующие швы
# runtime (publish_outputs/deliver/tool_loop bind-skip); имён инструментов и
# текстов событие не несёт.
ACTION_PRODUCED = "ACTION_PRODUCED"
ACTION_DELIVERED = "ACTION_DELIVERED"
ACTION_BIND_SKIPPED = "ACTION_BIND_SKIPPED"
#: AR-C6 extension: разрешённый bind (resolved input) и per-call policy
#: decision. Отдельные имена, потому что это не produce/deliver и они не
#: должны раздувать event-кап: граф хранит их в отдельных bounded-списках.
ACTION_BOUND = "ACTION_BOUND"
ACTION_POLICY = "ACTION_POLICY"

CORE_EVENT_TYPES = frozenset({
    DECISION_START, DECISION_COMPLETE, TOOL_PLAN_CREATED, TOOL_CALL_START,
    TOOL_CALL_COMPLETE, TOOL_CALL_FAILED, REACTION_SENT, MESSAGE_IGNORED,
    IMAGE_CONTEXT_RESOLVED, IMAGE_GENERATION_START, IMAGE_GENERATION_COMPLETE,
    IMAGE_GENERATION_FAILED,
})
ANTI_CLICHE_EVENT_TYPES = frozenset({
    ANTI_CLICHE_UPDATE_START, ANTI_CLICHE_MODEL_REQUEST,
    ANTI_CLICHE_MODEL_RESPONSE, ANTI_CLICHE_PARSE_ERROR,
    ANTI_CLICHE_DEDUP_COMPLETE, ANTI_CLICHE_SAVE_COMPLETE,
    ANTI_CLICHE_UPDATE_COMPLETE, ANTI_CLICHE_UPDATE_FAILED,
})
# ASAP-3 (D15): +7 — direct decision-matrix и context-composer события.
DIRECT_EVENT_TYPES = frozenset({
    DIRECT_TRIGGER, DIRECT_SILENT_ACK, DIRECT_SILENT_ACK_FAILED,
    CONTEXT_CAPACITY, CONTEXT_SELECT, CONTEXT_PRESSURE,
    CONTEXT_PHYSICAL_OVERFLOW, CONTEXT_TAIL_FLOOR_CLAMPED,
})
# ASAP-3.1 (ADR-1028-3): +5 — model capacity / auto budget / LLM react /
# Summary coverage события (28→33).
BUDGET_EVENT_TYPES = frozenset({
    MODEL_CAPACITY_RESOLVED, AUTO_CONTEXT_BUDGET, DIRECT_REACT,
    SUMMARY_L1_CHUNKED, SUMMARY_COVERAGE_DEGRADED,
})
# ASAP 7 (F1, §1.4/§1.5): Direct L1 Planner (аддитивно, 33→35).
DIRECT_L1_EVENT_TYPES = frozenset({L1_PLAN, L1_CAPABILITY_REJECTED})
# AR-C6 (COMP-25): action-слой inspector'а (аддитивно, 35→40).
ACTION_EVENT_TYPES = frozenset({
    ACTION_PRODUCED, ACTION_DELIVERED, ACTION_BIND_SKIPPED, ACTION_BOUND,
    ACTION_POLICY})
# IMG-SIM-01: аддитивное событие изолированного симулятора изображений
# (40→41). R17-safe поля: сценарий/id/хеш/модель/размер.
SIM_EVENT_TYPES = frozenset({IMAGE_PROVIDER_SIMULATED})
AGENTIC_EVENT_TYPES = frozenset(
    CORE_EVENT_TYPES | ANTI_CLICHE_EVENT_TYPES | DIRECT_EVENT_TYPES
    | BUDGET_EVENT_TYPES | DIRECT_L1_EVENT_TYPES | ACTION_EVENT_TYPES
    | SIM_EVENT_TYPES)

# ── R17-whitelist полей (D5) ────────────────────────────────────────────────
# Общие R17-safe поля, допустимые у любого события.
_COMMON_FIELDS = frozenset({
    "schema_version", "event", "run_id", "chat_id", "message_id",
    "action", "tools", "reason", "duration_ms", "errors", "ts",
})
# Дополнительные (per-event) R17-safe поля.
_TOOL_FIELDS = frozenset({"tool", "round", "status", "error_code", "out_chars",
                          # AR-C6: plan-step id + число typed-ссылок.
                          "step", "refs"})
_AGENTIC_EXTRA = frozenset({
    "target", "reaction", "outcome", "resolution", "sources", "facts",
    "slice", "prompt_chars", "latency_ms", "chars", "source", "reason_class",
})
_ANTI_CLICHE_EXTRA = frozenset({
    "capacity", "per_run", "initial_count", "final_count", "candidates",
    "duplicates", "saved", "rounds", "round", "raw_len", "applied_limit",
    "version", "status", "reason", "model", "error_code", "mode", "source",
})

EVENT_FIELDS = {
    DECISION_START: frozenset(),
    # ASAP-3 (D15): аддитивные поля адресации/класса (контракт §31).
    DECISION_COMPLETE: frozenset({
        "trigger_type", "message_class"}),
    TOOL_PLAN_CREATED: frozenset(),
    TOOL_CALL_START: _TOOL_FIELDS,
    TOOL_CALL_COMPLETE: _TOOL_FIELDS,
    TOOL_CALL_FAILED: _TOOL_FIELDS,
    REACTION_SENT: frozenset({"outcome", "reaction", "reason"}),
    MESSAGE_IGNORED: frozenset({"action", "reason", "target"}),
    IMAGE_CONTEXT_RESOLVED: frozenset({
        "resolution", "sources", "facts", "slice", "prompt_chars",
        "latency_ms"}),
    IMAGE_GENERATION_START: frozenset({"source", "prompt_chars"}),
    IMAGE_GENERATION_COMPLETE: frozenset({"source", "duration_ms"}),
    IMAGE_GENERATION_FAILED: frozenset({"source", "reason_class"}),
    # IMG-SIM-01: R17-safe provider-call facts (no prompt/bytes/URL).
    IMAGE_PROVIDER_SIMULATED: frozenset({
        "operation", "scenario", "provider_call_id", "prompt_sha256",
        "model", "references", "response_form", "width", "height",
        "image_format", "source"}),
    ANTI_CLICHE_UPDATE_START: _ANTI_CLICHE_EXTRA,
    ANTI_CLICHE_MODEL_REQUEST: _ANTI_CLICHE_EXTRA,
    ANTI_CLICHE_MODEL_RESPONSE: _ANTI_CLICHE_EXTRA,
    ANTI_CLICHE_PARSE_ERROR: _ANTI_CLICHE_EXTRA,
    ANTI_CLICHE_DEDUP_COMPLETE: _ANTI_CLICHE_EXTRA,
    ANTI_CLICHE_SAVE_COMPLETE: _ANTI_CLICHE_EXTRA,
    ANTI_CLICHE_UPDATE_COMPLETE: _ANTI_CLICHE_EXTRA,
    ANTI_CLICHE_UPDATE_FAILED: _ANTI_CLICHE_EXTRA,
    # ── ASAP-3 (D15): whitelist новых событий (R17-safe поля) ──────────────
    DIRECT_TRIGGER: frozenset({
        "trigger_type", "reply_to_bot", "is_private", "addressed"}),
    DIRECT_SILENT_ACK: frozenset({
        "reaction", "success", "target", "reason"}),
    DIRECT_SILENT_ACK_FAILED: frozenset({
        "error_code", "target", "reason"}),
    CONTEXT_CAPACITY: frozenset({
        "model", "window", "window_source", "external_tokens",
        "output_reserve", "available_context", "budget", "policy_mode",
        "summary_revision", "summary_watermark", "summary_lag_messages",
        "summary_age", "estimation_method",
        # UR-21.18/UR-RES-03: происхождение резерва и антицикл-окно
        # (R17-safe числа/энумы, без текста сообщений).
        "output_reserve_source", "model_max_output_tokens",
        "reserve_target_tokens", "repetition_window", "repetition_cap",
        "repetition_ttl_seconds", "repetition_ngram_n", "repetition_source"}),
    CONTEXT_SELECT: frozenset({
        "recent_verbatim_messages", "recent_verbatim_tokens",
        "reply_thread_messages", "old_episode_count", "old_episode_messages",
        "old_episode_tokens", "middle_selected_messages",
        "compressed_background_tokens", "rag_tokens"}),
    CONTEXT_PRESSURE: frozenset({
        "excluded_low_priority", "compressed_or_dropped",
        "physical_overflow", "unsummarized_tail_messages",
        "unsummarized_tail_tokens", "pressure"}),
    CONTEXT_PHYSICAL_OVERFLOW: frozenset({
        "preserved_kinds", "available", "needed"}),
    CONTEXT_TAIL_FLOOR_CLAMPED: frozenset({
        "final_messages", "floor_messages"}),
    # ── ASAP-3.1 (ADR-1028-3 §49): whitelist новых событий (R17-safe) ──────
    MODEL_CAPACITY_RESOLVED: frozenset({
        "slot", "provider", "model", "effective_window", "declared_window",
        "runtime_window", "source", "fallback_used", "reason"}),
    AUTO_CONTEXT_BUDGET: frozenset({
        "slot", "model", "context_window", "mandatory_tokens",
        "output_reserve", "safety_reserve", "auto_input_budget",
        "effective_input_budget", "manual_cap", "policy_mode", "source",
        # UR-21.18: источник резерва (энум) и физический предел модели.
        "output_reserve_source", "model_max_output_tokens",
        "reserve_target_tokens"}),
    DIRECT_REACT: frozenset({
        "reaction", "trigger_type", "source", "reason"}),
    SUMMARY_L1_CHUNKED: frozenset({
        "source_messages", "processed_messages", "chunks", "coverage",
        "run_id"}),
    SUMMARY_COVERAGE_DEGRADED: frozenset({
        "source_messages", "processed_messages", "unprocessed_messages",
        "chunks", "coverage", "reason", "run_id"}),
    # ── ASAP 7 (F1, §1.4/§1.5): whitelist событий Direct L1 Planner ────────
    L1_PLAN: frozenset({
        "response_act", "extent", "tone", "bucket", "capabilities",
        "inherited", "fallback", "latency_ms", "input_chars", "confidence",
        "source",
        # P0 L1 (2026-11-17): исход попытки/действующий транспорт. R17:
        # коды/enum/числа — ни prompt, ни ответа, ни reasoning, ни ключей.
        "failure_mode", "finish_reason", "output_limit", "output_field",
        "timeout_seconds", "deadline_seconds", "attempts", "model",
        "correlation_id", "window_source", "window_estimated",
        # N4 (review): провайдер/endpoint-хост/слот ключа — те же R17-safe
        # поля, что видит Inspector; endpoint — только host (без URL/токена).
        "provider", "endpoint_host", "key_slot"}),
    L1_CAPABILITY_REJECTED: frozenset({"capability", "reason"}),
    # ── AR-C6 (COMP-25): action-слой inspector'а (R17-safe) ────────────────
    ACTION_PRODUCED: frozenset({
        "step", "tool", "status", "output_types", "asset_id", "asset_kind",
        "sha256", "refs", "out_chars", "model", "provider", "source",
        "input_kinds", "input_ids", "provenance", "source_message_id"}),
    ACTION_DELIVERED: frozenset({
        "step", "tool", "status", "asset_id", "outcome", "source",
        "output_kind", "source_message_id"}),
    ACTION_BIND_SKIPPED: frozenset({
        "step", "tool", "reason", "round", "status", "from_step"}),
    ACTION_BOUND: frozenset({
        "step", "tool", "arg", "from_step", "output", "type", "ref_kind",
        "ref_id", "producer", "origin"}),
    ACTION_POLICY: frozenset({
        "step", "tool", "status", "allowed", "reason", "auth_class",
        "policy", "origin", "capability"}),
}

# ── валидация значений (R17: строки без пробелов = не текст) ───────────────
_ID_FIELDS = frozenset({"run_id", "chat_id", "message_id", "target",
                        "source_message_id"})
_NUM_FIELDS = frozenset({
    "duration_ms", "latency_ms", "chars", "prompt_chars", "facts", "slice",
    "out_chars", "round", "rounds", "capacity", "per_run", "initial_count",
    "final_count", "candidates", "duplicates", "saved", "raw_len",
    "applied_limit", "version", "counts", "ts",
    # ASAP-3.1 (ADR-1028-3): числовые поля бюджетов/покрытия.
    "effective_window", "declared_window", "runtime_window",
    "context_window", "mandatory_tokens", "output_reserve",
    "safety_reserve", "auto_input_budget", "effective_input_budget",
    "manual_cap", "chunks", "coverage", "source_messages",
    "processed_messages", "unprocessed_messages",
    # UR-21.18/UR-RES-03: reserve provenance + антицикл-окно.
    "model_max_output_tokens", "reserve_target_tokens",
    "repetition_window", "repetition_cap", "repetition_ttl_seconds",
    "repetition_ngram_n",
    # ASAP 7 (F1, §1.5): числовые поля L1_PLAN.
    "input_chars", "confidence",
    # AR-C6 (COMP-25): число опорных ссылок action-шага.
    "refs",
})
_MODEL_FIELDS = frozenset({"model"})
# Короткие непустые строки без пробелов (эмодзи-реакция R17-safe).
_SHORT_STR_FIELDS = frozenset({"reaction"})
_LIST_FIELDS = frozenset({"tools", "sources", "errors", "preserved_kinds",
                          "capabilities",
                          # AR-C6: виды typed-выходов / входные refs / provenance.
                          "output_types", "input_kinds", "input_ids",
                          "provenance"})

# Строгая «идентификаторная» форма: буквы/цифры/``_``/``-``/``:``/``.`` и БЕЗ
# пробелов → свободный пользовательский текст (досье/промпт/сообщение) не
# проходит. Длина ограничена.
_IDENT_RE = re.compile(r"^[A-Za-z0-9_\-:.]{0,64}$")
_MODEL_RE = re.compile(r"^[A-Za-z0-9_\-./:]{0,64}$")
_SHORT_RE = re.compile(r"^[^\s]{0,8}$")


def agentic_events_enabled() -> bool:
    """A9 kill-switch ``AGENTIC_EVENTS_ENABLED`` (env-only, default ON; D3).

    Резолв per-call; никогда не бросает (fail-safe ON). OFF → эмиссия no-op."""
    try:
        return bool(getattr(settings, "AGENTIC_EVENTS_ENABLED", True))
    except Exception:      # pragma: no cover - защитная ветка
        return True


def _safe_value(key: str, value):
    """R17-safe нормализация одного поля; небезопасное → ``None`` (drop)."""
    if value is None:
        return None
    if key in _ID_FIELDS:
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, str):
            return value if _IDENT_RE.match(value) else None
        return None
    if key in _NUM_FIELDS:
        if isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            return value
        return None
    if key in _MODEL_FIELDS:
        return value if (isinstance(value, str)
                         and _MODEL_RE.match(value)) else None
    if key in _SHORT_STR_FIELDS:
        return value if (isinstance(value, str)
                         and _SHORT_RE.match(value)) else None
    if key in _LIST_FIELDS:
        if isinstance(value, (list, tuple, set)):
            items = [str(v) for v in value
                     if isinstance(v, str) and _IDENT_RE.match(str(v))]
            return ",".join(items) if items else None
        if isinstance(value, str) and _IDENT_RE.match(value):
            return value
        return None
    # enum/код: строка без пробелов.
    if isinstance(value, str):
        return value if _IDENT_RE.match(value) else None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value
    return None


def filter_event_fields(event: str, fields: dict) -> dict:
    """Отфильтровать поля события по R17-whitelist (D5). Неизвестные ключи и
    небезопасные значения отбрасываются; ``None``-значения не сохраняются."""
    allowed = _COMMON_FIELDS | EVENT_FIELDS.get(event, frozenset())
    safe: dict = {}
    if not isinstance(fields, dict):
        return safe
    for key, value in fields.items():
        if key not in allowed:
            continue
        clean = _safe_value(key, value)
        if clean is None:
            continue
        safe[key] = clean
    return safe


def _kv(fields: dict) -> str:
    parts = [f"{key}={value}" for key, value in fields.items()
             if key not in ("event", "schema_version") and value is not None]
    return " | ".join(parts) if parts else "-"


def emit_agentic_event(event: str, **fields) -> None:
    """Единая fail-open точка эмиссии (D2): kill-switch → whitelist →
    structured-log → аддитивная запись в существующий ``RunSnapshotStore``.

    Синхронная, без ``await``/``create_task``/блокирующего ввода-вывода;
    **никогда не бросает** — ошибка эмиссии не влияет на основной поток."""
    try:
        if not agentic_events_enabled():
            return
        if event not in AGENTIC_EVENT_TYPES:
            return
        safe = filter_event_fields(event, fields)
        safe["event"] = event
        safe.setdefault("schema_version", SCHEMA_VERSION)
        safe.setdefault("ts", round(time.time(), 3))
        logger.info("event=%s | %s", event, _kv(safe))
        from services import execution_graph_source
        # `event` передаётся позиционно; из kwargs исключаем, чтобы не дублировать.
        graph_fields = {k: v for k, v in safe.items() if k != "event"}
        execution_graph_source.record_agentic_event(event, **graph_fields)
    except Exception:      # fail-open: поток НЕ рвём
        return
