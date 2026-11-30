"""S3 round1026 (ADR-1026-5 D1/D2/D4/D5) — L1 «Кластеризатор» (§92–§95).

ASAP-2.1 (ADR-1028-1 D1/D2): вход §92 строится из ПОЛНОГО окна (heuristic
prefilter S1 удалён из live-пути); ``build_l1_payload`` перенесён сюда из
распущенного S2-модуля (единственный живой символ того
модуля). Технические примитивы нарезки/оценки объёма — из
``summary_hybrid_budget`` (нейтральный модуль бюджета Hybrid).

**Автономный модуль** (живой путь — ``summary_generator._run_hybrid_l2``):
вход §92 (``build_l1_payload``) → упаковка §93-фрагментов в **один** вход →
**ровно 1 LLM-вызов** L1 → парсер → валидатор §95 (``summary_l1_contract``)
→ fail-closed ``L1Result``.

Инварианты (ADR-1026-5 + ADR-1028-1):
  * **ровно 1 вызов L1-слоя** (целевой пайплайн = 2: L1+L2; третий вызов —
    блокер). Фрагменты §93 (``estimate_and_split``, overlap=1) упаковываются
    в один вход (ASC, дедуп, маркеры границ); при нехватке бюджета —
    детерминированный ``truncated`` + ``skipped_ids`` + WARN («не резать
    молча», последние сообщения сохраняются всегда). Мультивызовый chunk-merge
    — **BLOCKED**;
  * **пространства ID явные** (D5): ``Fragment.message_ids`` — DB ``id``;
    для L1 они конвертируются через **таблицу соответствия строк окна**
    (``id`` ↔ ``tg_message_id``); пропуск/неоднозначность → ``invalid``
    ``id_space_mismatch`` (без «конвертации на глаз» и фабрикации id);
  * **L1 не пишет саммари** (§94): только темы/факты/ID строгого JSON §95;
  * **слот §82 — env-only** (D4): ``SUMMARY_L1_BASE_URL``/``SUMMARY_L1_MODEL_NAME``
    /``SUMMARY_L1_API_KEY`` (ClassVar, Δ каталога=0), hot-first резолв,
    пусто → глобальная основная модель (наследование ≠ аварийное
    резервирование);
  * **eviction чисто технический** (ADR-1028-1 D1): ключ
    ``(reply_protected, timestamp, db_id)`` — БЕЗ весового члена S1;
  * **логи §108/§109 аддитивны и R17-safe**: ``L1_START``/``L1_COMPLETE``/
    ``L1_ERROR`` — только числа/коды/id (без ключей, текстов и сырого ответа);
    узлы ExecutionGraph НЕ эмитятся (их эмитит S8).
"""
from __future__ import annotations

import dataclasses
import json
import logging
import time

from config.settings import settings
from services.llm_client import LLMBadResponseError, LLMError
from services.prompt_style_blocks import resolve_prompt
# UR-C-CLOCK: единственный источник времени чата (UR-26.5).
from services import chat_clock as _cclock
from services.summary_hybrid_budget import (
    estimate_and_split,
    hybrid_input_budget,
    hybrid_output_reserve_tokens,
    resolve_hybrid_context_budget,
)
# ── ASAP-3.1 (round 1028, ADR-1028-3 D3): Auto-бюджет + lossless chunking ──
from services import auto_budget as _auto_budget
from services import model_capacity as _model_capacity
from services.summary_budget_auto import (
    BUDGET_MODE_AUTO,
    BUDGET_MODE_LEGACY_STATIC,
    BUDGET_MODE_MANUAL_CAP,
    resolve_l1_effective_budget,
)
from services.summary_l1_contract import (
    REASON_BAD_SCHEMA_VERSION,
    REASON_BAD_TYPE,
    REASON_EMPTY_RESPONSE,
    REASON_ID_SPACE_MISMATCH,
    REASON_INTERNAL_ERROR,
    REASON_INVALID_FACT,
    REASON_INVALID_JSON,
    REASON_INVALID_THREAD_ID,
    REASON_INVALID_TOPIC,
    REASON_L1_USELESS_AFTER_REPAIR,
    REASON_LLM_ERROR,
    REASON_LLM_TIMEOUT,
    REASON_OK,
    REASON_UNKNOWN_FIELD,
    REASON_UNKNOWN_MESSAGE_ID,
    STATUS_EMPTY,
    STATUS_ERROR,
    STATUS_INVALID,
    STATUS_OK,
    STATUS_TRUNCATED,
    IdSpace,
    L1Result,
    build_id_space,
    empty_result,
    error_result,
    invalid_result,
    parse_l1_response,
    _make_result,
    validate_l1_response,
)
# ── ASAP-4 волна C (T-4422, spec §3 C.1): capacity guard — planning
# estimate (§52) + deterministic repair переполнения (§51).
from services.summary_l1_capacity import (
    CAPACITY_REASONS,
    capacity_guard_enabled,
    estimate_expected_facts,
    log_capacity_plan,
    log_capacity_repair,
    plan_required_chunks,
    repair_capacity_overflow,
    repartition_by_count,
)
from services.summary_l1_repair import repair_l1, repair_semantic_map
from services.summary_prompts import (
    SUMMARY_L1_ANCHORS_SYSTEM_PROMPT,
    SUMMARY_L1_CLUSTERIZER_SYSTEM_PROMPT,
)
# ── ASAP 4.2 D1 (AM-1; spec §1; ADR-1028-10): self-validating source anchors.
from services.summary_source_anchors import (
    SourceAnchorMap,
    anchor_space_item,
    anchors_enabled as _anchors_enabled,
    build_anchor_map,
    l1_anchor_repair_enabled as _l1_anchor_repair_enabled,
)
# S7 (ADR-1026-9 D6/SC-07): §109-детали ошибки — http_status/attempts.
from services.summary_run_log import attempts_of, http_status_of
from services import summary_stage_events as _stage_events_mod
from services.token_counter import count_tokens, resolve_chat_limit
# ── ASAP 4.1 волна 2 (эпик asap-4-1-durable-whole-window-summary, T-4604–
# T-4606; spec §1 A.2/A.3; ADR-1028-8 D2): capacity engine + CoverageLedger.
from services.summary_coverage_ledger import (
    CoverageLedger,
    stable_message_id,
)
# ── ASAP 4.1 волна 3 (T-4607/T-4608, spec §2 B.1/B.2; ADR-1028-8 D3):
# semantic map v1 — выходной контракт L1 без source payload.
from services.summary_l1_semantic_map import (
    REASON_MAP_DEGRADED,
    REASON_MAP_OK,
    REASON_SEMANTIC_MAP_UNAVAILABLE,
    RETRYABLE_MAP_REASONS,
    anchor_map_correction_block,
    compact_semantic_map,
    collect_unknown_map_ids as _collect_map_unknown_ids,
    map_correction_block,
    map_result_invalid,
    merge_map_payloads,
    minimal_map_for_rows,
    parse_map_response,
    semantic_map_enabled,
    validate_semantic_map,
    validate_semantic_map_v2,
)

logger = logging.getLogger(__name__)

MODULE = "summary"
STEP = "l1_clusterizer"
PROMPT_PG_KEY = "prompts.summary_l1_clusterizer_system_prompt"

# ASAP-2 §11 (контракт (g)): бюджет входа L1 — ТОЛЬКО hybrid-ключи
# `limits.summary_hybrid_context_*` (единая точка
# `summary_hybrid_budget.resolve_hybrid_context_budget`; legacy
# `limits.summary_max_context_*` в Hybrid не читаются). Константы ниже —
# исторический паритет дефолтов (30000 токенов ==
# `_SUMMARY_CONTEXT_TOKEN_DEFAULT` summary_generator; масштаб hybrid-ключа
# тот же), потребителями бюджета больше не являются.
L1_CONTEXT_TOKEN_DEFAULT = 30000
CHARS_ENV = "SUMMARY_MAX_CONTEXT_CHARS"

# Маркер границы §93-фрагмента в ЕДИНОМ входе L1 (не отдельный вызов).
CHUNK_MARKER_TEMPLATE = "=== ЧАСТЬ {index}/{total} ==="

# Оценка накладных расходов маркеров при упаковке (детерминированно).
_MARKER_OVERHEAD_TOKENS = count_tokens(CHUNK_MARKER_TEMPLATE.format(
    index=999, total=999))

# ── ASAP-2 round1027 (контракт (c)/§15): correction retry ПОСЛЕ repair ─────
# Retryable-набор — причины ПОСЛЕ deterministic repair + validate: классы
# формата/структуры/ссылок ответа модели и «useless после ремонта». Жёсткие
# лимиты контракта (too_many_*) — переполнение, НЕ retryable (→ LEVEL-2);
# транспорт (LLMError/LLMTimeoutError) — error_result без ретрая;
# id_space_mismatch/internal_error — наши баги, ретрай бессмысленен.
# `message_in_multiple_threads` в v2 НЕ СУЩЕСТВУЕТ (пересечение — норма).
_RETRYABLE_REASONS: frozenset[str] = frozenset({
    REASON_INVALID_JSON,
    REASON_EMPTY_RESPONSE,
    REASON_BAD_TYPE,
    REASON_UNKNOWN_FIELD,
    REASON_BAD_SCHEMA_VERSION,
    REASON_INVALID_THREAD_ID,
    REASON_INVALID_TOPIC,
    REASON_INVALID_FACT,
    REASON_L1_USELESS_AFTER_REPAIR,
    REASON_UNKNOWN_MESSAGE_ID,   # defense: repair должен был спасти
})

# Максимум id в correction-тексте (§15:2496–2499; списки id — ТОЛЬКО в
# промпт второй попытки, в логи уходят счётчики — R17).
_CORRECTION_ID_CAP = 20


def _hot_flag(key: str, env_default) -> bool:
    """Hot-first резолв recovery-тумблера (паттерн `_hybrid_l2_enabled`:
    PG-ключ каталога → env ClassVar-дефолт; fail-open к env)."""
    try:
        from services import hot_config as hot
        return bool(hot.get(key, env_default))
    except Exception:  # pragma: no cover - защитная ветка
        return bool(env_default)


def _repair_enabled() -> bool:
    return _hot_flag("flags.summary_hybrid_l1_repair_enabled",
                     bool(getattr(settings, "SUMMARY_L1_REPAIR_ENABLED", True)))


def _retry_enabled() -> bool:
    return _hot_flag("flags.summary_hybrid_l1_retry_enabled",
                     bool(getattr(settings, "SUMMARY_L1_RETRY_ENABLED", True)))


def _collect_unknown_ids(data, id_space, cap=_CORRECTION_ID_CAP) -> list:
    """Числовые message_id, выдуманные моделью (для correction-текста;
    только id, без контента — R17-safe в промпте, в логи НЕ пишутся)."""
    unknown: list = []
    try:
        for thread in (data or {}).get("threads") or []:
            if not isinstance(thread, dict):
                continue
            collections = [thread.get("message_ids") or []]
            for fact in thread.get("facts") or []:
                if isinstance(fact, dict):
                    collections.append(fact.get("evidence_message_ids") or [])
            for collection in collections:
                for mid in collection:
                    value = mid if isinstance(mid, int) and not isinstance(
                        mid, bool) else None
                    if value is not None and not id_space.contains(value) \
                            and value not in unknown:
                        unknown.append(value)
        for mid in (data or {}).get("unassigned_message_ids") or []:
            value = mid if isinstance(mid, int) and not isinstance(
                mid, bool) else None
            if value is not None and not id_space.contains(value) \
                    and value not in unknown:
                unknown.append(value)
    except Exception:  # pragma: no cover - защитная ветка
        return unknown[:cap]
    return unknown[:cap]


def _correction_block(reason: str, *, unknown_ids: list,
                      useless_reason: str = "") -> str:
    """Correction-блок второй попытки (текст контракта (c)): append к
    исходному user-контенту; system-канон не дублируется; §15:2496–2499."""
    lines = [f"ПРЕДЫДУЩИЙ ОТВЕТ ОТКЛОНЁН: {reason}."]
    if reason in (REASON_UNKNOWN_MESSAGE_ID, REASON_L1_USELESS_AFTER_REPAIR) \
            and useless_reason == "mass_unknown_ids":
        lines.append(
            "неизвестные message_id ["
            + ", ".join(str(value) for value in unknown_ids)
            + "]. Используй ТОЛЬКО message_id из входных данных. "
              "Не выдумывай идентификаторы. Do not invent message ids.")
    if reason == REASON_L1_USELESS_AFTER_REPAIR:
        lines.append(
            "после ремонта не осталось пригодных тем/фактов (причина: "
            f"{useless_reason or '-'}). Верни структуру, опирающуюся только "
            "на реальные message_id. Не выдумывай идентификаторы. "
            "Do not invent message ids.")
    elif reason == REASON_UNKNOWN_MESSAGE_ID:
        lines.append(
            "неизвестные message_id ["
            + ", ".join(str(value) for value in unknown_ids)
            + "]. Используй ТОЛЬКО message_id из входных данных. "
              "Не выдумывай идентификаторы. Do not invent message ids.")
    elif reason in (REASON_INVALID_JSON, REASON_EMPTY_RESPONSE,
                    REASON_BAD_SCHEMA_VERSION, REASON_BAD_TYPE,
                    REASON_UNKNOWN_FIELD):
        lines.append(
            "верни СТРОГО валидный JSON-объект по схеме (schema_version: 2), "
            "без текста вокруг.")
    else:
        # invalid_thread_id / invalid_topic / invalid_fact — структура цела,
        # нарушены текстовые/ссылочные требования схемы.
        lines.append(
            "верни строго валидный JSON-объект по схеме (schema_version: 2): "
            "thread_id вида thread_NNN; topic — одна строка ≤200 символов; "
            "каждый fact — атомарный ≤500 символов с ≥1 evidence_message_ids "
            "из входных данных, без системных тегов и markdown-заголовков.")
    lines.append("Верни исправленный JSON.")
    return "\n".join(lines)


def _build_correction_messages(messages, reason: str, *, unknown_ids: list,
                               useless_reason: str = "") -> list:
    """Сообщения второй попытки: system + исходный user + correction-блок
    (append; system-канон НЕ дублируется — контракт (c))."""
    corrected = [dict(messages[0])]
    user = dict(messages[1])
    user["content"] = (str(user.get("content") or "")
                       + "\n\n" + _correction_block(
                           reason, unknown_ids=unknown_ids,
                           useless_reason=useless_reason))
    corrected.append(user)
    return corrected


class IdSpaceMismatch(ValueError):
    """DB ``id`` ↔ TG ``message_id``: пропуск/неоднозначность (§5.2, D5)."""


@dataclasses.dataclass(frozen=True)
class L1Slot:
    """Резолв слота summary L1 §82 (env-only, D4)."""

    base_url: str
    model: str
    api_key: str
    dedicated: bool
    # A reference assignment from the text-task registry: the slot carries the
    # assigned primary for capacity/log labels, while the role transport runs
    # the full primary → reserve → shared chain.
    task_managed: bool = False


@dataclasses.dataclass(frozen=True)
class PackResult:
    """Результат упаковки §92/§93 в один вход L1."""

    payload: list                 # §92-элементы (ASC, дедуп)
    chunk_count: int
    chunk_starts: tuple           # TG id первых сообщений фрагментов 2..N
    skipped_ids: tuple            # DB id (пространство S1/S2)
    skipped_tg_ids: tuple         # TG message_id (пространство §95)
    truncated: bool
    estimated_tokens: int
    kind: str
    limit: int
    source_count: int


# ── Доступ к полям строки окна (dict | sqlite3.Row | объект) ───────────────

def _row_get(row, name):
    if row is None:
        return None
    try:
        return row[name]
    except (KeyError, IndexError, TypeError):
        return getattr(row, name, None)


def _row_id(row):
    return _row_get(row, "id")


def _row_tg(row):
    return _row_get(row, "tg_message_id")


def _row_ts(row):
    try:
        return int(_row_get(row, "timestamp") or 0)
    except (TypeError, ValueError):
        return 0


def _source_window_bounds(rows, source_window=None):
    """(start_epoch, end_epoch) окна источников (UR-27.2).

    Приоритет — durable SummarySourceWindow (window_from/to), иначе min/max
    фактических timestamp строк. Нулевые/битые метки не создают окно.
    Возвращает None, если окно неизвестно (не выдумываем границы)."""
    start = getattr(source_window, "window_from", None)
    end = getattr(source_window, "window_to", None)
    if start is None or end is None:
        stamps = [ts for ts in (_row_ts(r) for r in (rows or [])) if ts > 0]
        if not stamps:
            return None
        start, end = min(stamps), max(stamps)
    try:
        return int(start), int(end)
    except (TypeError, ValueError):
        return None


def _row_text(row):
    value = _row_get(row, "text")
    return "" if value is None else str(value)


def _id_key(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _sort_rows(rows):
    """ASC-хронология с тай-брейком ``(timestamp, DB id)`` (§90/§93)."""
    return sorted(rows or [], key=lambda r: (_row_ts(r), _id_key(_row_id(r))))


def _payload_item(row, chat_id) -> dict:
    """Один §92-элемент (тот же канон, что ``build_l1_payload``) — для
    serialized-оценки бюджета упаковки (Q5)."""
    return build_l1_payload([row], chat_id)[0]


def _serialized_len(item, kind: str) -> int:
    """Оценка ЭЛЕМЕНТА §92 по реальному serialized JSON (ASAP-2 Q5/контракт
    (k): serialized_chars/serialized_tokens честные): имена полей/типы
    учитываются (раньше — только text, ~15–20 токенов/сообщение терялось)."""
    text = json.dumps(item, ensure_ascii=False, separators=(",", ":"))
    return count_tokens(text) if kind == "tokens" else len(text)


def _row_reply_to(row):
    value = _row_get(row, "reply_to_id")
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


# ── ASAP-2.1 (ADR-1028-1 D1, контракт (a)): ЧИСТО ТЕХНИЧЕСКИЙ eviction ─────
# Весовой член S1 УДАЛЁН: модуль больше не решает,
# «какие сообщения кажутся важными». Ключ вытеснения —
# (reply_protected, timestamp, db_id): reply-цепочки (физическая связность
# пакета) вытесняются последними, внутри приоритета — старые раньше свежих.

def _eviction_key(row, *, kept_tg: set, children_by_tg: dict):
    """Ключ вытеснения ASC ``(reply_protected, timestamp, db_id)``:
    reply-защита — целостность reply-цепочек внутри пакета (физическая
    связность, НЕ «важность»); дальше — старый контекст вытесняется первым."""
    tg = _row_tg(row)
    reply = _row_reply_to(row)
    protected = 1 if ((reply is not None and reply in kept_tg)
                      or (tg is not None and children_by_tg.get(tg, 0) > 0)) \
        else 0
    return (protected, _row_ts(row), _id_key(_row_id(row)))


# ── §92: структурированный вход L1 (ASAP-2.1: перенос из распущенного
#    S2-модуля, сигнатура без изменений) ──────────

_L1_FIELDS = (
    "message_id",
    "chat_id",
    "timestamp",
    "author_id",
    "display_name",
    "text",
    "reply_to_id",
    "message_type",
)


def build_l1_payload(rows, chat_id, *, visual_evidence=None) -> list:
    """Структурированные сообщения §92 для L1-кластеризатора.

    Используются **только фактически доступные** поля строки окна:
    ``message_id ← tg_message_id``, ``author_id ← user_id``,
    ``display_name ← author_name``, ``message_type ← media_type``,
    ``reply_to_id``, ``timestamp``, ``text``; ``chat_id`` — из контекста
    запуска. Отсутствующие метаданные не выдумываются: ``mentions`` (поля в
    окне нет) в элемент не попадает вовсе.

    ASAP-VISION-SYNC-01 (review-fix3, §4/§9.3): ``visual_evidence`` —
    ``{tg_message_id: строка}`` визуального свидетельства окна
    (:func:`services.summary_memory.visual_evidence_lines`: готовый OCR/
    описание со ссылками msg/asset/анализ vN, а для нераспознанного —
    честный статус). Строка добавляется к ``text`` того же сообщения, поэтому
    Writer статьи (и любой потребитель §92-элемента) видит содержимое
    картинки вместо потери на captioned-фото. ``None``/пусто → элемент
    байт-в-байт прежний (паритет всех существующих вызовов без медиа).
    """
    payload: list = []
    evidence = visual_evidence or {}
    for row in rows or []:
        item = {
            "message_id": _row_tg(row),
            "chat_id": chat_id,
            "timestamp": _row_get(row, "timestamp"),
            "author_id": _row_get(row, "user_id"),
            "display_name": _row_get(row, "author_name"),
            "text": _row_get(row, "text"),
            "reply_to_id": _row_get(row, "reply_to_id"),
            "message_type": _row_get(row, "media_type"),
        }
        if evidence:
            # Ключ — TG id (§92-пространство); чужая/нечисловая строка окна
            # свидетельства не получает (ничего не выдумываем).
            try:
                visual = str(evidence.get(int(item["message_id"] or 0))
                             or "").strip()
            except (TypeError, ValueError):
                visual = ""
            if visual:
                caption = str(item.get("text") or "").strip()
                item["text"] = f"{caption} {visual}".strip()
        mentions = _row_get(row, "mentions")
        if mentions is not None:
            item["mentions"] = mentions
        # ASAP-4 волна D (T-4429, §50.9/Q35): forward-метаданные больше не
        # теряются до L2 — в §92-элемент попадают ТОЛЬКО при наличии в строке
        # окна (синтетические/старые rows без полей → элемент байт-в-бит
        # прежний; relation kind выводит упаковщик пакета).
        if _row_get(row, "is_forward"):
            item["is_forward"] = True
            source = _row_get(row, "forward_source")
            if source:
                item["forward_source"] = str(source)
        payload.append(item)
    return payload


# ── §93: упаковка фрагментов в один вход (без второго вызова) ──────────────

def build_db_tg_map(rows) -> dict:
    """Явная таблица соответствия DB ``id`` → TG ``message_id`` (§5.2).

    Неоднозначность (один DB ``id`` с разными TG id) или отсутствие любого
    из полей → :class:`IdSpaceMismatch` (fail-closed; «на глаз» запрещено).
    """
    mapping: dict = {}
    for row in rows or []:
        db_id = _row_id(row)
        tg_id = _row_tg(row)
        if db_id is None or tg_id is None:
            raise IdSpaceMismatch(
                f"row without id/tg_message_id: db={db_id!r} tg={tg_id!r}")
        if db_id in mapping and mapping[db_id] != tg_id:
            raise IdSpaceMismatch(
                f"ambiguous db id {db_id!r}: "
                f"{mapping[db_id]!r} vs {tg_id!r}")
        mapping[db_id] = tg_id
    return mapping


def pack_l1_input(rows, chat_id, *, token_limit=None, char_limit=None,
                  marker_overhead: bool = True) -> PackResult:
    """§92/§93: собрать **один** вход L1 из восстановленного окна.

    Оценка объёма — существующий ``estimate_and_split`` (overlap=1, последний
    фрагмент всегда заканчивается последним сообщением); фрагменты
    объединяются в один вход (дедуп DB id, ASC, маркеры границ).     Итоговый
    бюджет-тест — по РЕАЛЬНОМУ serialized §92-элементу (ASAP-2 Q5:
    ``count_tokens(json.dumps(item))``, имена полей учтены), а не по голому
    тексту. Если итог не влезает — ЧИСТО ТЕХНИЧЕСКИЙ eviction (ASAP-2.1
    ADR-1028-1 D1): victim = min ASC ``(reply_protected, timestamp, id)`` —
    сначала старый контекст без reply-связей; reply-цепочки вытесняются
    последними; ПОСЛЕДНЕЕ сообщение сохраняется всегда (§93); любое
    вытеснение → ``truncated=True`` + ``skipped_ids`` + WARN («не резать
    молча»). DB id → TG message_id — только через :func:`build_db_tg_map`.
    """
    rows_sorted = _sort_rows(list(rows or []))
    fragments, budget = estimate_and_split(
        rows_sorted, token_limit=token_limit, char_limit=char_limit)
    kind = str(budget.get("kind") or "tokens")
    limit = int(budget.get("limit") or 0)

    if fragments is None:
        used = list(rows_sorted)
        chunk_count = 1 if rows_sorted else 0
        chunk_starts: tuple = ()
    else:
        db_tg = build_db_tg_map(rows_sorted)
        used_ids: set = set()
        starts: list = []
        for index, fragment in enumerate(fragments):
            for db_id in fragment.message_ids:
                if db_id not in db_tg:
                    raise IdSpaceMismatch(
                        f"fragment id {db_id!r} absent in window rows")
                used_ids.add(db_id)
            if index > 0 and fragment.message_ids:
                starts.append(db_tg[fragment.message_ids[0]])
        used = [row for row in rows_sorted if _row_id(row) in used_ids]
        chunk_count = len(fragments)
        chunk_starts = tuple(starts)

    unit = lambda row: _serialized_len(  # noqa: E731 - локальный алиас
        _payload_item(row, chat_id), kind)  # serialized-учёт §92-элемента (Q5)
    units = [unit(row) for row in used]
    overhead = _MARKER_OVERHEAD_TOKENS * max(0, chunk_count - 1) \
        if (marker_overhead and kind == "tokens") else 0
    if marker_overhead and kind != "tokens":
        overhead = len(CHUNK_MARKER_TEMPLATE.format(index=99, total=99)) \
            * max(0, chunk_count - 1)
    total = sum(units) + overhead

    truncated = False
    skipped_rows: list = []
    if limit and total > limit:
        # ASAP-2.1 (ADR-1028-1 D1): eviction чисто технический —
        # victim = min ASC (reply_protected, timestamp, id);
        # последнее сообщение сохраняется всегда (§93); любое вытеснение →
        # truncated + skipped_ids + WARN (без молчаливого среза).
        truncated = True
        while len(used) > 1 and total > limit:
            kept_tg = {_row_tg(r) for r in used if _row_tg(r) is not None}
            children: dict = {}
            for r in used:
                reply = _row_reply_to(r)
                if reply is not None:
                    children[reply] = children.get(reply, 0) + 1
            best_key = None
            best_index = 0
            # последнее сообщение (индекс len-1) — неприкосновенно (§93).
            for index in range(len(used) - 1):
                key = _eviction_key(used[index], kept_tg=kept_tg,
                                    children_by_tg=children)
                if best_key is None or key < best_key:
                    best_key = key
                    best_index = index
            removed = used.pop(best_index)
            units.pop(best_index)
            total -= _serialized_len(_payload_item(removed, chat_id), kind)
            skipped_rows.append(removed)

    skipped_ids = tuple(_row_id(r) for r in skipped_rows)
    skipped_tg = tuple(_row_tg(r) for r in skipped_rows)
    payload = build_l1_payload(used, chat_id)
    return PackResult(
        payload=payload, chunk_count=chunk_count, chunk_starts=chunk_starts,
        skipped_ids=skipped_ids, skipped_tg_ids=skipped_tg,
        truncated=truncated, estimated_tokens=total, kind=kind, limit=limit,
        source_count=len(rows_sorted))


def _anchor_space_item(item, anchor_map: SourceAnchorMap) -> dict:
    """Совместимость-обёртка: делегирует в ``anchor_space_item``."""
    return anchor_space_item(item, anchor_map)


def resolve_anchor_map(source_window, *, run_id=None, chat_id=None):
    """Построить ``SourceAnchorMap`` из immutable ``SummarySourceWindow``.

    ASAP 4.2 D1 (AM-1): mapping строит только код поверх write-once окна;
    fingerprint берётся из идентичности САМОГО окна (run_id/chat_id окна),
    иначе anchors, сгенерированные кодом, не сойдутся с checksum. ``None`` —
    anchors недоступны (fail-open к v1). Никогда не бросает."""
    if source_window is None:
        return None
    try:
        return build_anchor_map(source_window)
    except Exception:      # pragma: no cover - защитная ветка
        logger.warning("L1 anchors: build_anchor_map failed", exc_info=True)
        return None


def build_l1_user_content(payload_items, chunk_count=1,
                          chunk_starts: tuple = (), *,
                          anchor_map: SourceAnchorMap | None = None) -> str:
    """Детерминированный user-контент L1: ASC-строки §92 + маркеры границ.

    Каждое сообщение — компактный JSON-объект (поля §92, порядок фиксирован
    ``build_l1_payload``); маркеры ``=== ЧАСТЬ k/N ===`` — только границы
    исходных §93-фрагментов (не темы, не отдельные вызовы).

    ASAP 4.2 D1 (AM-1): ``anchor_map`` → сообщения подаются в anchor-space
    (``source_anchor`` вместо raw ``message_id``; spec §1 инвариант 7)."""
    items = list(payload_items or [])
    if anchor_map is not None:
        lines = [f"СООБЩЕНИЯ ЧАТА (хронология ASC; source_anchor — короткий "
                 f"якорь сообщения), всего {len(items)}:"]
    else:
        lines = [f"СООБЩЕНИЯ ЧАТА (хронология ASC; message_id — Telegram id), "
                 f"всего {len(items)}:"]
    total = max(1, int(chunk_count or 1))
    pending_starts = [mid for mid in (chunk_starts or ())]
    part = 1
    for item in items:
        mid = item.get("message_id") if isinstance(item, dict) else None
        if part < total and pending_starts and mid == pending_starts[0]:
            pending_starts.pop(0)
            part += 1
            lines.append(CHUNK_MARKER_TEMPLATE.format(index=part, total=total))
        out_item = _anchor_space_item(item, anchor_map) \
            if anchor_map is not None and isinstance(item, dict) else item
        lines.append(json.dumps(out_item, ensure_ascii=False,
                                separators=(",", ":")))
    return "\n".join(lines)


# ── Слот §82 (env-only, D4) ────────────────────────────────────────────────

def resolve_l1_slot(*, hot_get=None, settings_obj=None) -> L1Slot:
    """Согласованная пара (``base_url``, ``model``) + ключ слоя summary L1.

    Приоритет рантайма — hot-first (forward-compatible с будущими PG-ключами
    ``models.summary_l1_*``/``keys.summary_l1_api_key``, S5), дефолты —
    env-only ClassVars ``SUMMARY_L1_*`` (Δ каталога = 0). Пустое поле пары
    добирается из глобальной основной модели; ``dedicated=True``, если задан
    хотя бы один из трёх env-ключей слоя. Секрет не логируется (R17).
    """
    if hot_get is None:
        from services import hot_config as hot
        hot_get = hot.get
    st = settings_obj or settings

    def _read(key: str, field: str) -> str:
        return str(hot_get(key, getattr(st, field, "")) or "").strip()

    raw_base = _read("models.summary_l1_base_url", "SUMMARY_L1_BASE_URL")
    raw_model = _read("models.summary_l1_model_name", "SUMMARY_L1_MODEL_NAME")
    raw_key = _read("keys.summary_l1_api_key", "SUMMARY_L1_API_KEY")
    global_base = _read("models.llm_base_url", "LLM_BASE_URL")
    global_model = _read("models.llm_model_name", "LLM_MODEL_NAME")
    global_key = str(hot_get("keys.llm_api_key",
                             getattr(st, "LLM_API_KEY", "")) or "").strip()
    dedicated = bool(raw_base or raw_model or raw_key)
    if not dedicated:
        # A reference assignment of the semantic "summary.l1" task is the
        # individual primary; the existing role transport then consumes the
        # whole primary → reserve → shared chain. Legacy saved summary keys
        # keep their prior priority above this reference.
        try:
            from services import model_slots as _slots
            assignment = _slots._task_routes(
                _slots._make_reader(hot_get, settings_obj)).get("summary.l1")
            if assignment is not None:
                primary = _slots._configured_profile_catalog(
                    hot_get=hot_get, settings_obj=settings_obj).get(
                        assignment["primary"])
                if primary is not None:
                    return L1Slot(
                        base_url=primary.base_url, model=primary.model,
                        api_key=primary.api_key, dedicated=False,
                        task_managed=True)
        except Exception:      # pragma: no cover - защитная ветка
            pass
    return L1Slot(
        base_url=raw_base or global_base,
        model=raw_model or global_model,
        api_key=raw_key or global_key,
        dedicated=dedicated)


def resolve_l1_budget(*, hot_get=None, settings_obj=None) -> tuple[str, int]:
    """Бюджет входа L1 — hybrid-ключи ``limits.summary_hybrid_context_*``
    (ASAP-2 §11/контракт (g): полная separация Legacy/Hybrid; единая точка
    ``resolve_hybrid_context_budget``). Токенный приоритет + аварийный
    chars-fallback — штатная семантика ``resolve_chat_limit``;
    per-chat-резолв — при врезке в генераторе (ctx-слой `_chat_limit`).

    ASAP-3.1: live-путь run_l1 идёт через ``resolve_l1_effective_budget``
    (Auto/manual-cap/static); функция сохранена для совместимости/тестов.
    """
    return resolve_hybrid_context_budget(hot_get=hot_get,
                                         settings_obj=settings_obj)


# ── ASAP-3.1 (ADR-1028-3 D3, §118–§146): lossless chunking + coverage ──────

def summary_coverage_chunking_enabled() -> bool:
    """Kill-switch `SUMMARY_COVERAGE_CHUNKING_ENABLED` (env-only, default ON;
    резолв per-call; никогда не бросает). OFF → прежний single-pass pack
    (семантика «L1 truncated … skipped=…») байт-в-байт."""
    try:
        return bool(getattr(settings, "SUMMARY_COVERAGE_CHUNKING_ENABLED",
                            True))
    except Exception:      # pragma: no cover - защитная ветка
        return True


# Coverage последнего прогона (process-local, §127/§135; R17 — числа/enum).
# НЕ вторая система usage — read-side витрина для Analytics/Summary UI (§24).
_LAST_RUN_COVERAGE: dict | None = None


def last_run_coverage() -> dict | None:
    """Снапшот покрытия последнего L1-прогона (или None)."""
    return dict(_LAST_RUN_COVERAGE) if _LAST_RUN_COVERAGE else None


def _record_run_coverage(*, source_total: int, processed: int, chunks: int,
                         unprocessed: int, budget_mode: str,
                         coverage_percent: float, window_start=None,
                         window_end=None, reason: str | None = None,
                         duplicate_overlap: int = 0) -> None:
    global _LAST_RUN_COVERAGE
    try:
        _LAST_RUN_COVERAGE = {
            "source_window_start": window_start,
            "source_window_end": window_end,
            "source_messages_total": int(source_total),
            "source_messages_processed": int(processed),
            "source_messages_unprocessed": int(unprocessed),
            "l1_chunks": int(chunks),
            # §127 (M-ASAP31-1 rework): фактическое число overlap-дубликатов
            # (сообщений, попавших в >1 chunk по reply-continuity).
            "duplicate_overlap_messages": int(duplicate_overlap),
            "coverage_percent": round(float(coverage_percent), 2),
            "budget_mode": str(budget_mode),
            "reason": reason,
        }
    except Exception:      # pragma: no cover - защитная ветка
        pass


def _emit_chunked(source_total: int, processed: int, chunks: int,
                  coverage_percent: float) -> None:
    try:
        from services.agentic_events import SUMMARY_L1_CHUNKED, \
            emit_agentic_event
        emit_agentic_event(
            SUMMARY_L1_CHUNKED, source_messages=int(source_total),
            processed_messages=int(processed), chunks=int(chunks),
            coverage=round(float(coverage_percent), 2))
    except Exception:      # fail-open
        pass


def _emit_coverage_degraded(source_total: int, processed: int,
                            unprocessed: int, chunks: int,
                            coverage_percent: float, reason: str) -> None:
    try:
        from services.agentic_events import SUMMARY_COVERAGE_DEGRADED, \
            emit_agentic_event
        emit_agentic_event(
            SUMMARY_COVERAGE_DEGRADED, source_messages=int(source_total),
            processed_messages=int(processed),
            unprocessed_messages=int(unprocessed), chunks=int(chunks),
            coverage=round(float(coverage_percent), 2), reason=str(reason))
    except Exception:      # fail-open
        pass
    logger.warning(
        "SUMMARY_COVERAGE_DEGRADED | source_messages=%d | processed=%d | "
        "unprocessed=%d | chunks=%d | coverage=%.2f | reason=%s",
        source_total, processed, unprocessed, chunks, coverage_percent,
        reason)


def _emit_chunked_stage_event(*, ctx, llm, slot, ctx_started: float,
                              status: str, reason_code: str | None,
                              finish_reason: str, decision: str,
                              merged_payload: dict | None, merged,
                              source_total: int) -> None:
    """UR-26.5 (b): итоговое ``l1_plan``-событие chunked-прогона (§120/§125).

    Те же поля payload-матрицы, что у single-pass (model/provider,
    finish/usage/chars/text_digest/clock/decision), с честной пометкой
    сборки из чанков (``finish_reason="chunked_merge"`` / variant). usage —
    сумма по l1_plan-событиям сегментов (best-effort); clock — метка
    последнего сегментного payload'а (фресший chunk); digest/chars — по
    merged-плану (артефакт стадии, уходящий в L2). Только числа/коды/
    digest (R17); ошибка события не рвёт прогон."""
    try:
        model = _effective_model(llm, slot) if llm is not None else slot.model
        usage_in = usage_out = 0
        has_usage = False
        last_clock = None
        for ev in (getattr(ctx, "stage_events", None) or []):
            if not isinstance(ev, dict) \
                    or ev.get("stage") != _stage_events_mod.STAGE_L1_PLAN:
                continue
            usage = ev.get("usage")
            if isinstance(usage, dict):
                has_usage = True
                usage_in += int(usage.get("input_tokens") or 0)
                usage_out += int(usage.get("output_tokens") or 0)
            clock = ev.get("clock")
            if isinstance(clock, dict) and clock.get("clock_included"):
                last_clock = clock
        raw = None
        if isinstance(merged_payload, dict):
            try:
                raw = json.dumps(merged_payload, ensure_ascii=False)
            except Exception:      # pragma: no cover - digest не рвёт
                raw = None
        output_count = None
        if merged is not None:
            output_count = int(getattr(merged, "threads_count", 0) or 0) or None
        _stage_events_mod.record(ctx, _stage_events_mod.build_event(
            _stage_events_mod.STAGE_L1_PLAN, attempt=1, status=str(status),
            reason_code=(str(reason_code)[:200] if reason_code else None),
            started=ctx_started, model=model,
            provider=_stage_events_mod.provider_host(slot.base_url),
            finish_reason=finish_reason,
            usage=({"input_tokens": usage_in, "output_tokens": usage_out}
                   if has_usage else None),
            chars=(len(raw) if raw is not None else None),
            text_digest=(_stage_events_mod.text_digest(raw)
                         if raw is not None else None),
            clock=last_clock, decision=decision,
            input_count=int(source_total), output_count=output_count))
    except Exception:      # pragma: no cover - наблюдаемость не рвёт прогон
        pass


def merge_l1_payloads(payloads: list[dict]) -> dict:
    """Детерминированный merge §95-v2 payload'ов нескольких chunk-прогонов
    (§124/§126, без дополнительного LLM-вызова):

      * темы с пересечением ``message_ids`` (overlap-свидетельства) → одна
        связная тема (union message_ids, дедуп фактов по тексту + union
        evidence — stable-ID дедупликация §121);
      * темы без пересечений остаются раздельными (не «склеиваем» разное);
      * перенумерация ``thread_id``, ASC-порядок по первому сообщению;
      * ``unassigned_message_ids`` = union − упомянутые в темах.

    Никогда не бросает; пустой вход → ``{}``."""
    threads: list[dict] = []
    for payload in payloads or []:
        if not isinstance(payload, dict):
            continue
        for thread in payload.get("threads") or []:
            if isinstance(thread, dict) and thread.get("topic"):
                threads.append(thread)
    # ── Темы с пересечением ID → union (cross-chunk theme merge, §124) ──
    merged: list[dict] = []
    for thread in threads:
        ids = {mid for mid in (thread.get("message_ids") or [])
               if isinstance(mid, int)}
        target = None
        for candidate in merged:
            if ids & {mid for mid in candidate["message_ids"]}:
                target = candidate
                break
        if target is None:
            merged.append({
                "topic": str(thread.get("topic") or ""),
                "message_ids": list(ids),
                "facts": [dict(f) for f in (thread.get("facts") or [])],
            })
            continue
        target["message_ids"] = sorted(set(target["message_ids"]) | ids)
        existing_keys = {str(f.get("text") or "") for f in target["facts"]}
        for fact in thread.get("facts") or []:
            key = str(fact.get("text") or "")
            if key in existing_keys:
                for old in target["facts"]:
                    if str(old.get("text") or "") == key:
                        for eid in (fact.get("evidence_message_ids") or []):
                            if eid not in old["evidence_message_ids"]:
                                old["evidence_message_ids"].append(eid)
                        break
            else:
                target["facts"].append(dict(fact))
                existing_keys.add(key)
    if not merged:
        # Нет тем — объединяем только unassigned (все id в один payload).
        unassigned: list[int] = []
        for payload in payloads or []:
            if not isinstance(payload, dict):
                continue
            for mid in payload.get("unassigned_message_ids") or []:
                if isinstance(mid, int) and mid not in unassigned:
                    unassigned.append(mid)
        return {"schema_version": 2, "threads": [],
                "unassigned_message_ids": sorted(unassigned)}
    # ── Канонизация: сортировка ASC по числовому id, перенумерация ──
    for thread in merged:
        thread["message_ids"] = sorted(
            thread["message_ids"],
            key=lambda mid: (mid if isinstance(mid, int) else 0))
        thread["facts"] = [
            {"text": f.get("text"),
             "evidence_message_ids": sorted(
                 {eid for eid in (f.get("evidence_message_ids") or [])
                  if isinstance(eid, int)})}
            for f in thread["facts"] if f.get("text")]
    merged.sort(key=lambda t: (t["message_ids"][0] if t["message_ids"]
                               else 0))
    mentioned: set[int] = set()
    for thread in merged:
        mentioned.update(thread["message_ids"])
        for fact in thread["facts"]:
            mentioned.update(fact["evidence_message_ids"])
    unassigned: list[int] = []
    for payload in payloads or []:
        if not isinstance(payload, dict):
            continue
        for mid in payload.get("unassigned_message_ids") or []:
            if isinstance(mid, int) and mid not in mentioned \
                    and mid not in unassigned:
                unassigned.append(mid)
    threads_out = []
    for number, thread in enumerate(merged, start=1):
        threads_out.append({
            "thread_id": "T%d" % number,
            "topic": thread["topic"],
            "message_ids": thread["message_ids"],
            "facts": thread["facts"],
        })
    payload = {
        "schema_version": 2,
        "threads": threads_out,
        "unassigned_message_ids": sorted(unassigned),
    }
    # Служебные поля (response_mode/cover_prompt) — из первого payload'а,
    # где есть (изоляция L2-контента не меняется).
    for key in ("response_mode", "cover_prompt"):
        for raw in payloads or []:
            if isinstance(raw, dict) and raw.get(key):
                payload[key] = raw[key]
                break
    return payload


async def _run_l1_lossless(*, llm, rows: list, chat_id, correlation_id,
                           kind: str, limit: int, system_prompt: str,
                           llm_call, focus_block, budget_mode: str,
                           started: float, slot,
                           partitions: list | None = None,
                           overlap_count: int = 0,
                           ledger: CoverageLedger | None = None,
                           segment_restore: bool = False,
                           _budget_label: str | None = None,
                           _map_mode: bool = False,
                           ctx=None, window=None) -> L1Result:
    """Overflow-путь §120/§125: полный source set → lossless partition →
    L1 по каждому фрагменту → детерминированный merge → L2 (вызывает
    вызывающий контур). Каждый source ID ≥1 primary chunk (§121);
    overlap соседних фрагментов (1 сообщение, §121/§122 reply-continuity)
    дедуплицируется merge'ем по stable ID; oversized-одиночное сообщение →
    свой chunk (verbatim, без text[:N]; §123 — полное сообщение не режется).

    Партиционирование — по РЕАЛЬНОМУ serialized §92-размеру (тот же учёт,
    что в pack_l1_input), поэтому каждый chunk гарантированно помещается в
    бюджет и рекурсивный прогон НЕ эвоо-труncatится. Число LLM-вызовов
    определяется физикой (§125) и планировщиком кардинальности волны C
    (§52 — ``partitions`` могут быть нарезаны заранее плотнее физических),
    НЕ искусственным бюджетом. После merge — deterministic capacity repair
    (§51: дедуп фактов/подсмыслы), т.к. merge-union может поднять тред выше
    структурного капа. Любой провал chunk-прогона → ``error_result``
    (LEVEL-2 fallback-пакет строится вызывающим контуром из ПОЛНОГО набора
    — §140/§141 chronology-инвариант).

    ASAP 4.1 волна 2 (T-4606; spec §1 A.3; ADR-1028-8 D2.4) — аддитивно,
    только при ``ledger is not None``: CoverageLedger (register_segment /
    mark_processed / mark_fallback), restore-попытка каждого провалившегося
    сегмента (ровно одна, до Writer), события SUMMARY_SEGMENT_RESULT /
    SUMMARY_SEGMENT_LEDGER (честный degraded: missing>0 → уровень WARN,
    ``status=degraded``) и опциональный ``_budget_label`` для
    coverage-снапшота (сохранение контракта ``last_run_coverage``)."""
    source_rows = _sort_rows(list(rows or []))
    source_total = len(source_rows)
    # §127 (M-ASAP31-1 rework): окно прогона и overlap-дубликаты —
    # реальные значения (не заглушки).
    window_start = getattr(window, "window_from", None) \
        if not isinstance(window, tuple) else window[0]
    window_end = getattr(window, "window_to", None) \
        if not isinstance(window, tuple) else window[1]
    if window_start is None or window_end is None:
        window_start = min((_row_ts(r) for r in source_rows), default=None)
        window_end = max((_row_ts(r) for r in source_rows), default=None)
    run_window = (int(window_start), int(window_end)) \
        if window_start is not None and window_end is not None else None
    if partitions is None:
        partitions, overlap_count = _partition_lossless(source_rows, chat_id,
                                                        limit, kind)
    if len(partitions) <= 1:
        # Не должен случиться (вызов только после truncated), но fail-open
        # к одному проходу без дробления (§125: happy path не дробится).
        return await run_l1(llm=llm, rows=rows, chat_id=chat_id,
                            correlation_id=correlation_id,
                            budget=(kind, limit),
                            system_prompt=system_prompt, llm_call=llm_call,
                            focus_block=focus_block, _allow_chunking=False,
                            _map_mode=_map_mode, ctx=ctx,
                            _window=run_window)
    results: list = []
    processed_ids: set = set()
    minimal_maps_used = 0
    for seg_index, partition in enumerate(partitions, start=1):
        if ledger is not None:
            ledger.register_segment(
                f"segment_{seg_index}",
                [stable_message_id(row) for row in partition])
        result = await run_l1(
            llm=llm, rows=partition, chat_id=chat_id,
            correlation_id=correlation_id, budget=(kind, limit),
            system_prompt=system_prompt, llm_call=llm_call,
            focus_block=focus_block, _allow_chunking=False,
            _map_mode=_map_mode, ctx=ctx, _window=run_window)
        if segment_restore and not result.usable:
            # A.3: восстановление сегмента — re-run ТОЛЬКО проблемного,
            # ровно одна restore-попытка (последовательный сегментный
            # контур чей; параллельного рестарта всего run'а нет).
            logger.warning(
                "SUMMARY_SEGMENT_RESTORE | run_id=%s | chat_id=%s | "
                "segment=%d/%d | failed_reason=%s",
                correlation_id or "none", chat_id, seg_index,
                len(partitions), result.invalid_reason or "-")
            retried = await run_l1(
                llm=llm, rows=partition, chat_id=chat_id,
                correlation_id=correlation_id, budget=(kind, limit),
                system_prompt=system_prompt, llm_call=llm_call,
                focus_block=focus_block, _allow_chunking=False,
                _map_mode=_map_mode, ctx=ctx, _window=run_window)
            if retried.usable:
                result = retried
        seg_failed = not result.usable
        if seg_failed:
            try:
                from services import pipeline_events
                pipeline_events.segment_result(
                    correlation_id, chat_id=chat_id, segment=seg_index,
                    usable=False,
                    reason_code=str(result.invalid_reason
                                    or REASON_LLM_ERROR)
                    if result.invalid_reason else "segment_failed_after_restore",
                    counts={"segments": len(partitions)})
            except Exception:      # pragma: no cover - эмиссия не рвёт
                pass
        if seg_failed and _map_mode and ledger is not None:
            # T-4608 (spec §2 B.2; ADR-1028-8 D3.4): partial success —
            # успешные maps сохраняются, проблемный сегмент получает
            # deterministic minimal map (структурная заготовка из ledger:
            # хронология/участники БЕЗ LLM; полный набор message_ids
            # сохраняется — никогда не превращать 3/4 success в 0/839).
            # Честный failed-событие сегмента выше НЕ маскируется ok.
            minimal = minimal_map_for_rows(
                [_payload_item(row, chat_id) for row in partition],
                seg_index=seg_index)
            if minimal is not None:
                minimal_maps_used += 1
                result = _make_result(
                    STATUS_OK, payload=minimal, threads=1, facts=0,
                    auto_unassigned=0, map_degraded=True,
                    map_reason=REASON_MAP_DEGRADED,
                    duration_ms=(time.perf_counter() - started) * 1000.0)
                logger.warning(
                    "SUMMARY_SEGMENT_MINIMAL_MAP | run_id=%s | chat_id=%s | "
                    "segment=%d/%d | messages=%d — deterministic minimal "
                    "map (не 0/%d)",
                    correlation_id or "none", chat_id, seg_index,
                    len(partitions), len(partition), len(partition))
        if not result.usable and ledger is not None:
            # Честная фиксация падения сегмента (фрагмент остался
            # непокрытым после restore — осознанный degraded, не «success»).
            ledger.mark_fallback(
                [stable_message_id(row) for row in partition])
        results.append(result)
        if result.usable:
            payload = result.payload or {}
            # map v1: темы лежат в "topics"; §95-v2 — в "threads".
            for thread in (payload.get("topics")
                           or payload.get("threads")) or []:
                processed_ids.update(thread.get("message_ids") or [])
            processed_ids.update(
                payload.get("unassigned_message_ids") or [])
    usable_results = [r for r in results if r.usable]
    chunks_total = len(partitions)
    duration = (time.perf_counter() - started) * 1000.0
    if not usable_results:
        # §139: timeout ≠ drop; §140/§141: fallback — ПОЛНЫЙ source set
        # (LEVEL-2 у вызывающего). Явный degraded, не тихий успех.
        _record_run_coverage(
            source_total=source_total,
            processed=len(processed_ids),
            chunks=chunks_total,
            unprocessed=max(0, source_total - len(processed_ids)),
            budget_mode=_budget_label or budget_mode, coverage_percent=0.0,
            window_start=window_start, window_end=window_end,
            reason="chunk_run_failed",
            duplicate_overlap=overlap_count)
        _emit_coverage_degraded(
            source_total, len(processed_ids),
            max(0, source_total - len(processed_ids)), chunks_total, 0.0,
            "chunk_run_failed")
        if ledger is not None:
            # T-4606: честный degraded-инвентарь Ledger (missing>0).
            status = ledger.verify()
            try:
                from services import pipeline_events
                pipeline_events.segment_ledger(
                    correlation_id, chat_id=chat_id, status=status)
            except Exception:      # pragma: no cover
                pass
            logger.warning(
                "SUMMARY_SEGMENT_LEDGER | run_id=%s | chat_id=%s | "
                "processed=%d | fallback=%d | missing=%d | lossless=%s — "
                "честный degraded (не success)",
                correlation_id or "none", chat_id, status["processed"],
                status["fallback"], status["missing"],
                status["assignment_lossless"])
        first = results[0] if results else None
        reason = (first.invalid_reason if first is not None else None) \
            or REASON_LLM_ERROR
        # UR-26.5 (b): честный итог chunked-стадии при тотальном провале
        # сегментов — явное событие, не молчаливый fallback.
        _emit_chunked_stage_event(ctx=ctx, llm=llm, slot=slot, ctx_started=started,
                                  status="error", reason_code=reason,
                                  finish_reason="chunked_all_failed",
                                  decision="l1_error_chunked",
                                  merged_payload=None, merged=None,
                                  source_total=source_total)
        return error_result(reason, duration_ms=duration)
    map_degraded_any = any(bool(getattr(r, "map_degraded", False))
                           for r in usable_results)
    if _map_mode:
        # T-4607/T-4608: map-режим — merge semantic maps (детерминированно;
        # compaction бюджетов, честный map_degraded; никогда не invalid).
        merged_payload = merge_map_payloads(
            [r.payload for r in usable_results])
        if merged_payload is None:
            return error_result(REASON_LLM_ERROR, duration_ms=duration)
        stats: dict = {}
        map_degraded = map_degraded_any
        compacted, compact_stats, compact_degraded = compact_semantic_map(
            merged_payload, id_space=build_id_space(
                build_l1_payload(source_rows, chat_id)),
            budgets=None)
        if compacted is not None and (compact_degraded or compact_stats):
            merged_payload = compacted
            stats = compact_stats
            map_degraded = map_degraded or compact_degraded
        unassigned_count = len(
            merged_payload.get("unassigned_message_ids") or [])
        topics_out = merged_payload.get("topics") or []
        merged = _make_result(
            STATUS_OK, payload=merged_payload, threads=len(topics_out),
            facts=0, auto_unassigned=unassigned_count,
            duration_ms=duration, skipped_ids=(), skipped_tg_ids=(),
            truncated=False, chunk_count=chunks_total,
            map_degraded=map_degraded,
            map_reason=REASON_MAP_DEGRADED if map_degraded else REASON_MAP_OK,
            map_stats=dict(stats) if stats else None)
    else:
        merged_payload = merge_l1_payloads(
            [r.payload for r in usable_results])
        # ── Волна C (T-4422, §51): merge-union может поднять тред выше
        # структурного капа (две половины широкой темы объединились) —
        # deterministic capacity repair (дедуп фактов/подсмыслы/бюджет) БЕЗ
        # invalid. OFF-паритет: guard OFF → merge-результат прежний.
        if capacity_guard_enabled():
            repaired_payload, cap_stats = repair_capacity_overflow(
                merged_payload)
            if repaired_payload is not None:
                merged_payload = repaired_payload
            if any((cap_stats.get(k) or 0) for k in
                   ("duplicates_merged", "topics_deduped", "threads_split",
                    "facts_dropped_budget")):
                log_capacity_repair(run_id=correlation_id, chat_id=chat_id,
                                    stage="merge", stats=cap_stats)
        unassigned_count = len(
            merged_payload.get("unassigned_message_ids") or [])
        threads_out = merged_payload.get("threads") or []
        facts_count = sum(len(t.get("facts") or []) for t in threads_out)
        merged = _make_result(
            STATUS_OK, payload=merged_payload, threads=len(threads_out),
            facts=facts_count, auto_unassigned=unassigned_count,
            duration_ms=duration, skipped_ids=(), skipped_tg_ids=(),
            truncated=False, chunk_count=chunks_total)
    coverage = 100.0 if source_total == 0 else \
        min(100.0, 100.0 * len(processed_ids) / max(1, source_total))
    _record_run_coverage(
        source_total=source_total, processed=len(processed_ids),
        chunks=chunks_total,
        unprocessed=max(0, source_total - len(processed_ids)),
        budget_mode=_budget_label or budget_mode, coverage_percent=coverage,
        window_start=window_start, window_end=window_end,
        reason=None if coverage >= 100.0 else "chunk_merge_partial",
        duplicate_overlap=overlap_count)
    # §128: успешный chunked-run = `SUMMARY_L1_CHUNKED`, НЕ «skipped».
    _emit_chunked(source_total, len(processed_ids), chunks_total, coverage)
    if ledger is not None:
        # T-4606 (spec §1 A.3; ADR-1028-8 D2.4): Ledger-снапшот ПЕРЕД Writer.
        # coverage == 100 % обязателен; иначе — честный degraded (НЕ
        # «success»): missing>0 (unaccounted) ИЛИ fallback>0 (сегмент остался
        # непокрытым после restore) → error_result (existing LEVEL-2 ladder
        # достраивает честный fallback из ПОЛНОГО набора — §140/§141;
        # partial-success minimal maps — зона B/T-4608, wave 2 не
        # переопределяет).
        ledger.mark_processed(processed_ids)
        status = ledger.verify()
        try:
            from services import pipeline_events
            pipeline_events.segment_ledger(
                correlation_id, chat_id=chat_id, status=status)
        except Exception:      # pragma: no cover - эмиссия не рвёт
            pass
        if status["missing"] > 0 or status["fallback"] > 0 \
                or not status["assignment_lossless"]:
            logger.warning(
                "SUMMARY_SEGMENT_LEDGER | run_id=%s | chat_id=%s | "
                "processed=%d | fallback=%d | missing=%d | lossless=%s — "
                "честный degraded (не success)",
                correlation_id or "none", chat_id, status["processed"],
                status["fallback"], status["missing"],
                status["assignment_lossless"])
            # UR-26.5 (b): merge собран, но ledger-проверка не сошлась —
            # честный error-итог chunked-стадии в событии.
            _emit_chunked_stage_event(
                ctx=ctx, llm=llm, slot=slot, ctx_started=started,
                status="error", reason_code="chunk_run_failed",
                finish_reason="chunked_merge",
                decision="l1_error_chunked", merged_payload=merged_payload,
                merged=merged, source_total=source_total)
            return error_result("chunk_run_failed", duration_ms=duration)
    logger.info(
        "SUMMARY_L1_CHUNKED | run_id=%s | chat_id=%s | source_messages=%d | "
        "processed_messages=%d | chunks=%d | coverage=%.2f%% | "
        "budget_mode=%s",
        correlation_id or "none", chat_id, source_total,
        len(processed_ids), chunks_total, coverage, budget_mode)
    # UR-26.5 (b): l1_plan-наблюдаемость chunked-пути — то же событие, что
    # у single-pass (model/provider/finish/usage/chars/digest/clock), с
    # честной пометкой, что план собран из чанков (finish_reason=
    # chunked_merge, decision=l1_ok_chunked). Мутация «не эмитить на
    # overflow» красная (тест TestChunkedL1OverflowPlanEvent).
    _emit_chunked_stage_event(
        ctx=ctx, llm=llm, slot=slot, ctx_started=started,
        status=str(getattr(merged, "status", "") or "ok"), reason_code=None,
        finish_reason="chunked_merge", decision="l1_ok_chunked",
        merged_payload=merged_payload, merged=merged,
        source_total=source_total)
    return merged


def _partition_lossless(rows: list, chat_id, limit: int, kind: str
                        ) -> tuple[list, int]:
    """Lossless-партиция полного source set по serialized §92-размеру
    (§120/§121). Хронологический ASC; каждое сообщение ≥1 primary chunk;
    overlap = 1 сообщение (reply-continuity §122, дедуп на merge);
    oversized-одиночное сообщение → свой chunk БЕЗ text[:N] (§123:
    «нельзя просто обрезать» — verbatim целиком; физически невлезающее
    одиночное сообщение ловится на стороне chunk-прогона как overflow).

    Возвращает ``(partitions, overlap_count)`` — §127 (M-ASAP31-1 rework):
    overlap_count = число сообщений, попавших в >1 chunk (дубликаты
    overlap'а, дедуплицируемые merge'ем по stable ID)."""
    partitions: list[list] = []
    current: list = []
    acc = 0
    overlap_count = 0
    for row in rows:
        try:
            size = _serialized_len(_payload_item(row, chat_id), kind)
        except Exception:      # pragma: no cover - защитная ветка
            size = limit + 1
        if current and acc + size > limit:
            # Закрыть партицию; overlap: последнее сообщение уходит в
            # следующую (reply-continuity, дедуп по stable ID на merge).
            overlap_row = current[-1]
            partitions.append(current)
            current = [overlap_row]
            overlap_count += 1
            try:
                acc = _serialized_len(_payload_item(overlap_row, chat_id),
                                      kind)
            except Exception:      # pragma: no cover
                acc = limit + 1
        current.append(row)
        acc += size
    if current:
        partitions.append(current)
    return partitions, overlap_count


def provider_host(base_url: str) -> str:
    """R17-safe провайдер для логов: только host (без пути/ключа/query)."""
    try:
        from urllib.parse import urlsplit
        parts = urlsplit(str(base_url or ""))
        return parts.hostname or ""
    except Exception:  # pragma: no cover - защитная ветка
        return ""


# ── Вызов LLM: ровно один, через слот или глобальную модель ────────────────

def _extract_usage(value):
    """(in, out) токены из usage-словаря провайдера; иначе (None, None)."""
    if not isinstance(value, dict):
        return None, None
    try:
        prompt = int(value.get("prompt_tokens"))
    except (TypeError, ValueError):
        prompt = None
    try:
        completion = int(value.get("completion_tokens"))
    except (TypeError, ValueError):
        completion = None
    return prompt, completion


def _normalise_call_result(value):
    """Контракт кастомного ``llm_call``: ``str`` либо ``(str, usage|None)``."""
    if isinstance(value, tuple) and len(value) == 2:
        return str(value[0] or ""), value[1]
    return str(value or ""), None


async def _dedicated_generate(llm, messages, slot: L1Slot, *,
                              chat_id=None) -> tuple[str, dict]:
    """Выделенный слот §82 через существующий транзитный канал LLMClient.

    Контракт S3: ``llm_client`` не переписывается (T-3266 — «только чтение
    контракта»), поэтому per-call ``base_url``/``model``/``api_key`` идут
    через тот же retry/fallback-канал, что ``generate_worker``/``generate``:
    ошибка dedicated уходит в **существующую политику** ``LLM_FALLBACK_*``
    (``_fallback_with_retries``), БЕЗ подмены на глобальную модель. Публичный
    метод клиента — кандидат на S5 (врезка) отдельной санкцией.
    """
    payload = {"model": slot.model, "messages": messages}
    # UR-26.7: dedicated-нога идёт мимо `generate` — явный часовой лог на
    # транспортном шве (R17-safe; chat_id из контекста прогона).
    from services import chat_clock as _cclock
    _cclock.log_clock_call(
        module=MODULE, step=STEP, chat_id=chat_id, messages=messages,
        channel="dedicated",
        skip_reason=("no_chat_id" if chat_id is None else "no_time_block"))
    try:
        response = await llm._post(  # noqa: SLF001 - документированный мост S3
            "/chat/completions", payload, api_key=slot.api_key,
            base_url=slot.base_url)
    except LLMError as exc:
        fallback = getattr(llm, "_fallback_with_retries", None)
        active = bool(getattr(llm, "_fallback_active", False))
        if fallback is None or not active or isinstance(exc, LLMBadResponseError):
            raise
        response = await fallback(payload)
        if response is None:
            raise exc from None
    try:
        data = response.json()
    except ValueError as exc:
        raise LLMBadResponseError("L1 dedicated: invalid JSON response") from exc
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise LLMBadResponseError(
            "L1 dedicated: no choices[0].message.content") from exc
    if not isinstance(content, str) or not content.strip():
        raise LLMBadResponseError("L1 dedicated: empty content")
    return content, (data.get("usage") if isinstance(data, dict) else None)


def _make_llm_call(llm, slot: L1Slot, correlation_id, *, chat_id=None):
    """Собрать async-callable L1 (ровно один вызов на запуск).

    ASAP 4.1 волна 4 (T-4612, spec §4 D.1/D.2, ADR-1028-8 D5): при
    Supervisor ON — РОВНО один orchestration-owner: attempt-потолок ≤4
    HTTP на логический вызов (1 primary + ≤1 primary transport retry +
    ≤1 fallback-provider + ≤1 fallback transport-retry), нижний слой —
    только transport (max_retries=1, retry_statuses=()), внутренний
    fallback-каскад llm_client для Summary-канала выключен, provider-
    fallback с capacity re-plan решает Supervisor. Kill-switch OFF →
    прежний канал байт-в-бит 2.58.46."""
    wrapped = _supervise_call(llm, slot, correlation_id, operation="l1",
                              module=MODULE, step=STEP, chat_id=chat_id,
                              task_id="summary.l1")
    if wrapped is not None:
        return wrapped
    if not slot.dedicated:
        from services.model_slots import task_call_kwargs
        _task_kwargs = task_call_kwargs("summary.l1")

        async def _call(messages):
            return await llm.generate(messages, module=MODULE, step=STEP,
                                      correlation_id=correlation_id,
                                      **_task_kwargs)
        return _call

    async def _call_dedicated(messages):
        return await _dedicated_generate(llm, messages, slot, chat_id=chat_id)
    return _call_dedicated


def _effective_model(llm, slot: L1Slot) -> str:
    if slot.dedicated or getattr(slot, "task_managed", False):
        return slot.model
    return str(getattr(llm, "_chat_model", "") or slot.model)


def _supervise_call(llm, slot, correlation_id, *, operation: str,
                    module: str | None = None, step: str | None = None,
                    chat_id=None, task_id: str | None = None):
    """Точка врезки LLMExecutionSupervisor (ADR-1028-8 D5; kill-switch
    OFF → None = прежний канал байт-в-бит)."""
    try:
        from services import model_slots as _slots
        from services import summary_llm_supervisor as _sup
        profiles = (_slots.resolve_task_override_profiles(task_id)
                    if task_id else None)
        return _sup.make_wrapped(llm, slot, correlation_id,
                                 operation=operation, module=module,
                                 step=step, chat_id=chat_id,
                                 profiles=profiles)
    except Exception:      # pragma: no cover - врезка не рвёт канал
        logger.warning(
            "summary supervisor: wrap failed — legacy channel (байт-в-бит)",
            exc_info=True)
        return None


def _effective_base_url(llm, slot: L1Slot) -> str:
    if slot.dedicated or getattr(slot, "task_managed", False):
        return slot.base_url
    return str(getattr(llm, "_base_url", "") or slot.base_url)


# ── §109: логи (аддитивные, R17-safe) ──────────────────────────────────────

def _log_start(*, correlation_id, chat_id, source_count, estimated_tokens,
               chunk_count, model, base_url, dedicated) -> None:
    logger.info(
        "L1_START | run_id=%s | chat_id=%s | messages=%d | tokens_est=%d | "
        "chunks=%d | model=%s | provider=%s | dedicated=%s",
        correlation_id or "none", chat_id, source_count, estimated_tokens,
        chunk_count, model or "-", provider_host(base_url) or "-",
        bool(dedicated))


def _log_complete(*, correlation_id, chat_id, result: L1Result, model,
                  base_url, tokens_in, tokens_out, tokens_estimated,
                  chunk_count, attempts: int = 1) -> None:
    # ASAP-2 hotfix round1027: аддитивное поле attempts (1 — single-shot,
    # 2 — была повторная попытка; R17-safe число). Волна 3 (T-4607):
    # map_degraded — честный флаг compaction/minimal-map (аддитивно).
    logger.info(
        "L1_COMPLETE | run_id=%s | chat_id=%s | provider=%s | model=%s | "
        "tokens_in=%s | tokens_out=%s | tokens_estimated=%s | threads=%d | "
        "facts=%d | chunks=%d | auto_unassigned=%d | skipped=%d | "
        "truncated=%s | attempts=%d | status=%s | invalid_reason=%s | "
        "duration_ms=%.0f | map_degraded=%s",
        correlation_id or "none", chat_id, provider_host(base_url) or "-",
        model or "-", tokens_in if tokens_in is not None else "-",
        tokens_out if tokens_out is not None else "-", bool(tokens_estimated),
        result.threads_count, result.facts_count, chunk_count,
        result.auto_unassigned_count, len(result.skipped_ids),
        bool(result.truncated), max(int(attempts), 1), result.status,
        result.invalid_reason or "-", result.duration_ms,
        bool(getattr(result, "map_degraded", False)))


def _log_error(*, correlation_id, chat_id, model, base_url, reason, error_type,
               duration_ms, http_status=None, attempts=None) -> None:
    logger.warning(
        "L1_ERROR | run_id=%s | chat_id=%s | provider=%s | model=%s | "
        "error=%s | reason=%s | http_status=%s | attempts=%s | duration_ms=%.0f",
        correlation_id or "none", chat_id, provider_host(base_url) or "-",
        model or "-", error_type or "-", reason or "-",
        http_status if http_status is not None else "-",
        attempts if attempts is not None else "-", duration_ms)


# ── ASAP 4.1 волна 2 (spec §1 A.2/A.3, §11.1; ADR-1028-8 D2) — kill-switches
# зоны A (env-only, default ON; резолв per-call; никогда не бросают). ────────

def whole_window_first_enabled() -> bool:
    """Kill-switch ``SUMMARY_WHOLE_WINDOW_FIRST_ENABLED`` (master зоны A).
    OFF → текущий контур 2.58.46 (planning-estimate sharding волны C +
    статические бюджеты) байт-в-бит."""
    try:
        return bool(getattr(settings, "SUMMARY_WHOLE_WINDOW_FIRST_ENABLED",
                            True))
    except Exception:      # pragma: no cover - защитная ветка
        return True


def capacity_overflow_ledger_enabled() -> bool:
    """Kill-switch ``SUMMARY_CAPACITY_OVERFLOW_LEDGER_ENABLED`` (A.3).
    OFF → прежний lossless-chunking БЕЗ ledger-семантики (байт-в-бит)."""
    try:
        return bool(getattr(settings,
                            "SUMMARY_CAPACITY_OVERFLOW_LEDGER_ENABLED", True))
    except Exception:      # pragma: no cover - защитная ветка
        return True


# Снапшот capacity-плана последнего прогона (Inspector-поля R6-G-002; T-4622
# позже читает structured state; process-local, R17 — только числа/enum).
_LAST_CAPACITY_PLAN: dict | None = None


def _capacity_plan_snapshot() -> dict | None:
    return dict(_LAST_CAPACITY_PLAN) if _LAST_CAPACITY_PLAN else None


def _store_capacity_snapshot(*, mode: str, reason: str, window_source: str,
                             provider: str, model: str,
                             effective_window: int, required_tokens: int,
                             reserve_tokens: int, margin: int,
                             budget_mode: str, segments: int | None) -> None:
    global _LAST_CAPACITY_PLAN
    try:
        _LAST_CAPACITY_PLAN = {
            "mode": str(mode or ""),
            "reason": str(reason or ""),
            "window_source": str(window_source or ""),
            "provider": str(provider or ""),
            "model": str(model or ""),
            "effective_context_window": int(effective_window or 0),
            "required_input_tokens": int(required_tokens or 0),
            "reserved_output_tokens": int(reserve_tokens or 0),
            "safety_margin_tokens": int(margin or 0),
            "budget_mode": str(budget_mode or ""),
            "segments": int(segments) if segments is not None else None,
        }
    except Exception:      # pragma: no cover - защитная ветка
        pass


def _emit_capacity_events(*, correlation_id, chat_id, provider, model, plan,
                          margin: int, budget_mode: str,
                          segments: int | None) -> None:
    """SUMMARY_CAPACITY_RESOLVED + SUMMARY_EXECUTION_MODE_SELECTED (T-4604/
    T-4605; spec §7.3). Fail-open; R17 — provider host/model/числа/enum."""
    try:
        from services import pipeline_events
        pipeline_events.capacity_resolved(
            correlation_id, chat_id=chat_id, provider=provider_host(provider)
            or provider_host(getattr(plan, "provider", "")) or None,
            model=model or None,
            counts={
                "effective_context_window": int(
                    getattr(plan, "effective_context_window", 0) or 0),
                "required_input_tokens": int(
                    getattr(plan, "required_input_tokens", 0) or 0),
                "reserved_output_tokens": int(
                    getattr(plan, "reserved_output_tokens", 0) or 0),
                "safety_margin_tokens": int(margin or 0),
                "window_source": str(getattr(plan, "window_source", "") or ""),
                "confidence": str(getattr(plan, "confidence", "") or ""),
                "fallback_used": bool(getattr(plan, "fallback_used", False)),
                "mode": str(getattr(plan, "mode", "") or ""),
                "reason": str(getattr(plan, "reason", "") or ""),
                "budget_mode": str(budget_mode or ""),
                "segments": int(segments) if segments is not None else None,
            })
        pipeline_events.execution_mode_selected(
            correlation_id, chat_id=chat_id,
            mode=str(getattr(plan, "mode", "") or ""),
            reason=str(getattr(plan, "reason", "") or ""),
            counts={"budget_mode": str(budget_mode or "")})
    except Exception:      # pragma: no cover - эмиссия не рвёт пайплайн
        pass


# ── ASAP 4.1 волна 3 (T-4607, spec §2 B.1): MapResult → L1Result ──────────

def _map_result_to_l1(map_res, base_kwargs: dict) -> L1Result:
    """Канонизированная semantic map → fail-closed ``L1Result`` (единый
    контракт нижестоящих стадий). ``map_degraded``/``map_reason``/``map_stats`` —
    аддитивно (compaction/minimal-map честно, не ok-маска)."""
    kwargs = dict(base_kwargs)
    kwargs.pop("duration_ms", None)
    duration = float(map_res.duration_ms or 0.0)
    if map_res.status == STATUS_INVALID:
        return invalid_result(map_res.reason or REASON_INTERNAL_ERROR,
                              duration_ms=duration, **kwargs)
    if map_res.status == STATUS_EMPTY:
        return empty_result(duration_ms=duration, **kwargs)
    if map_res.status == STATUS_ERROR:
        return error_result(map_res.reason or REASON_INTERNAL_ERROR,
                            duration_ms=duration, **kwargs)
    payload = map_res.payload or {}
    stats = dict(map_res.stats or {})
    # ASAP 4.2 D1 (AM-5/D6): anchor-space Inspector-счётчики аддитивно.
    _anchors_generated = int(getattr(map_res, "anchors_generated", 0) or 0)
    _anchors_repaired = int(getattr(map_res, "anchors_repaired", 0) or 0)
    _anchors_dropped = int(getattr(map_res, "anchors_dropped", 0) or 0)
    if _anchors_generated or _anchors_repaired or _anchors_dropped \
            or getattr(map_res, "anchor_map_unavailable", False):
        stats["anchors_generated"] = _anchors_generated
        stats["anchors_repaired"] = _anchors_repaired
        stats["anchors_dropped"] = _anchors_dropped
    return _make_result(
        map_res.status, payload=payload, threads=map_res.topics_count,
        facts=0, auto_unassigned=map_res.unassigned_count,
        duration_ms=duration,
        map_degraded=bool(map_res.degraded),
        map_reason=REASON_MAP_DEGRADED if map_res.degraded
        else (map_res.reason or REASON_MAP_OK),
        map_stats=stats or None,
        **kwargs)


# ── Whole-window-first: capacity-first ядро (T-4604/T-4605/T-4606) ─────────

async def run_l1_capacity_first(*, llm, rows: list, chat_id,
                                correlation_id, system_prompt=None,
                                llm_call=None, focus_block=None,
                                source_window=None, ctx=None) -> L1Result:
    """Whole-window-first ветка spec §1 A.2/A.3 (kill-switch master ON).

    Решение режима входа — по ФАКТИЧЕСКОМУ serialized prompt всего окна:
      * allowance ресолвится существующей единой точкой
        ``resolve_l1_effective_budget`` (Auto/manual-cap/static семантика
        §78 сохранены: manual cap = размер ОДНОГО L1-запроса §137; static —
        аварийный путь тоже партиционируется);
      * окно меряется serialized §92-элементами (тот же учёт, что
        ``pack_l1_input``/``_serialized_len`` — имена полей/типы учтены,
        оценка «только message.text» запрещена, fixture-контрпример --
        покрыт тестом);
      * fits → **WHOLE_WINDOW**: РОВНО один L1-запрос со всем serialized
        окном, никакой pack-эвикции/нарезки (никаких messages[:N]);
      * не fits → **CAPACITY_OVERFLOW**: иерархический lossless (§A.3) —
        full SourceWindow → ``_partition_lossless`` → L1 на каждый
        сегмент → merge → CoverageLedger (XOR-покрытие, restore
        сегмента, честный degraded).

    Никогда не бросает (fail-open к прежнему контуру 2.58.46 при сбое
    резолва). События SUMMARY_CAPACITY_RESOLVED /
    SUMMARY_EXECUTION_MODE_SELECTED — Inspector-поля сразу (R6-G-002)."""
    started = time.perf_counter()
    if llm_call is None and llm is None:
        return error_result(REASON_INTERNAL_ERROR, duration_ms=0.0)
    slot = resolve_l1_slot()
    model = _effective_model(llm, slot) if llm is not None else slot.model
    base_url = _effective_base_url(llm, slot) if llm is not None \
        else slot.base_url
    system = system_prompt or resolve_prompt(
        PROMPT_PG_KEY, SUMMARY_L1_CLUSTERIZER_SYSTEM_PROMPT)
    source_rows = _sort_rows(list(rows or []))
    try:
        kind, limit, budget_mode = await resolve_l1_effective_budget(
            system, slot)
        cap = await _model_capacity.resolve_capacity(
            base_url, model, slot="summary.l1")
    except Exception:      # fail-open: резолв не рвёт прогон
        logger.warning(
            "summary capacity-first: resolve failed — legacy path "
            "(байт-в-бит)", exc_info=True)
        return await run_l1(
            llm=llm, rows=source_rows, chat_id=chat_id,
            correlation_id=correlation_id, budget=None,
            system_prompt=system_prompt, llm_call=llm_call,
            focus_block=focus_block, _allow_chunking=True,
            _legacy_fallback=True, ctx=ctx)
    if kind != "tokens":
        # chars-аварийный путь (§77) — прежняя однопроходная семантика
        # (разделение Hybrid/Legacy не переопределяется волной 2);
        # бюджет перересолвится исходным контуром идентично.
        return await run_l1(
            llm=llm, rows=source_rows, chat_id=chat_id,
            correlation_id=correlation_id, budget=None,
            system_prompt=system_prompt, llm_call=llm_call,
            focus_block=focus_block, _allow_chunking=True,
            _legacy_fallback=True, ctx=ctx)
    # ── Фактический serialized payload ПОЛНОГО окна (§6 ТЗ) ────────────────
    items = build_l1_payload(source_rows, chat_id)
    window_tokens = sum(_serialized_len(item, "tokens") for item in items)
    system_tokens = count_tokens(system or "")
    target_reserve = hybrid_output_reserve_tokens(kind="l1",
                                                  settings_obj=settings)
    if _model_capacity.capability_reserve_enabled() and cap is not None:
        # T-4809: capability-aware reserve (live `max_output`), fallback на
        # ratio-floor при unknown max_output.
        reserve = _model_capacity.reserve_for_capacity(
            cap, target_output=target_reserve)
    else:
        reserve = target_reserve
    allowance = max(1, int(limit or 0))
    margin = allowance - window_tokens
    fit = margin >= 0
    if cap is not None:
        plan = _model_capacity.decide_summary_mode(
            provider=cap.provider, model=model,
            effective_context_window=cap.effective_context_window,
            required_input_tokens=system_tokens + window_tokens,
            reserved_output_tokens=reserve, window_source=cap.source,
            confidence=cap.confidence, fallback_used=cap.fallback_used)
    else:
        plan = _model_capacity.decide_summary_mode(
            provider=_model_capacity.detect_provider_class(base_url),
            model=model, effective_context_window=0,
            required_input_tokens=system_tokens + window_tokens,
            reserved_output_tokens=reserve,
            window_source=_model_capacity.SOURCE_FALLBACK,
            confidence="fallback", fallback_used=True)
    if fit != (plan.mode == _model_capacity.MODE_WHOLE_WINDOW):
        # Allowance (budget-семантика §78) суверенен: margin определяет
        # решение; reason плана адаптируется честно (Inspector-карта).
        plan = _model_capacity.SummaryCapacityPlan(
            mode=_model_capacity.MODE_WHOLE_WINDOW if fit
            else _model_capacity.MODE_CAPACITY_OVERFLOW,
            reason="fits_effective_context" if fit
            else "serialized_payload_exceeds_effective_context",
            provider=plan.provider, model=plan.model,
            effective_context_window=plan.effective_context_window,
            required_input_tokens=plan.required_input_tokens,
            reserved_output_tokens=plan.reserved_output_tokens,
            safety_margin_tokens=plan.safety_margin_tokens,
            window_source=plan.window_source, confidence=plan.confidence,
            fallback_used=plan.fallback_used)
    if fit:
        segments = None
    else:
        _partitions_preview, _overlap = _partition_lossless(
            source_rows, chat_id, allowance, "tokens")
        segments = len(_partitions_preview)
    _store_capacity_snapshot(
        mode=plan.mode, reason=plan.reason,
        window_source=plan.window_source, provider=plan.provider,
        model=plan.model, effective_window=plan.effective_context_window,
        required_tokens=plan.required_input_tokens,
        reserve_tokens=plan.reserved_output_tokens,
        margin=margin, budget_mode=budget_mode, segments=segments)
    _emit_capacity_events(
        correlation_id=correlation_id, chat_id=chat_id, provider=base_url,
        model=model, plan=plan, margin=margin, budget_mode=budget_mode,
        segments=segments)
    logger.info(
        "SUMMARY_CAPACITY_MODE | run_id=%s | chat_id=%s | mode=%s | "
        "source_messages=%d | required_input=%d | allowance=%d | margin=%d | "
        "budget_mode=%s | window_source=%s | segments=%s",
        correlation_id or "none", chat_id, plan.mode, len(source_rows),
        system_tokens + window_tokens, allowance, margin, budget_mode,
        plan.window_source, segments)
    if fit:
        # WHOLE_WINDOW: ровно один запрос со всем serialized окном
        # (никаких messages[:N]/эвикций — spec §1/§3: 22463–22478).
        return await run_l1(
            llm=llm, rows=source_rows, chat_id=chat_id,
            correlation_id=correlation_id, budget=("tokens", allowance),
            system_prompt=system_prompt, llm_call=llm_call,
            focus_block=focus_block, _allow_chunking=False,
            _budget_label=budget_mode, _map_mode=semantic_map_enabled(),
            source_window=source_window, ctx=ctx)
    # CAPACITY_OVERFLOW (§A.3): единственный легитимный chunking-режим.
    _map_mode = semantic_map_enabled()
    if not capacity_overflow_ledger_enabled():
        # OFF → прежний lossless-chunking контур (байт-в-бит).
        return await _run_l1_lossless(
            llm=llm, rows=source_rows, chat_id=chat_id,
            correlation_id=correlation_id, kind="tokens", limit=allowance,
            system_prompt=system, llm_call=llm_call, focus_block=focus_block,
            budget_mode=budget_mode, started=started, slot=slot,
            partitions=_partitions_preview, overlap_count=_overlap,
            _budget_label=budget_mode, _map_mode=_map_mode, ctx=ctx)
    ledger = CoverageLedger(source_message_ids=tuple(
        stable_id for stable_id in
        (stable_message_id(row) for row in source_rows)
        if stable_id is not None))
    try:
        from services import pipeline_events
        pipeline_events.segment_plan(
            correlation_id, chat_id=chat_id, segments=segments,
            counts={"source_messages": len(source_rows),
                    "budget_mode": str(budget_mode or "")})
    except Exception:      # pragma: no cover - эмиссия не рвёт пайплайн
        pass
    return await _run_l1_lossless(
        llm=llm, rows=source_rows, chat_id=chat_id,
        correlation_id=correlation_id, kind="tokens", limit=allowance,
        system_prompt=system, llm_call=llm_call, focus_block=focus_block,
        budget_mode=budget_mode, started=started, slot=slot,
        partitions=_partitions_preview, overlap_count=_overlap,
        ledger=ledger, segment_restore=True, _budget_label=budget_mode,
        _map_mode=_map_mode, ctx=ctx)


# ── Ядро запуска L1 (без врезки в живой путь) ──────────────────────────────

async def run_l1(llm=None, rows=None, chat_id=None, *, correlation_id=None,
                 budget=None, system_prompt=None, llm_call=None,
                 focus_block=None, _allow_chunking: bool = True,
                 _budget_label: str | None = None,
                 _legacy_fallback: bool = False,
                 _map_mode: bool = False,
                 source_window=None, ctx=None, _window=None) -> L1Result:
    """Один прогон L1: §92-вход → §93-упаковка → LLM-вызов(ы) → §95-v2.

    ``llm`` — LLMClient (или совместимый мок); ``llm_call`` — инъекция канала
    (S5/тесты). ``budget`` — ``(kind, limit)``; ``None`` → ASAP-3.1
    Auto-семантика: capacity слота ``summary.l1`` через общий Auto Budget
    Resolver (``services/summary_budget_auto``; manual cap > 0 = размер
    ОДНОГО L1-запроса §137; kill-switch OFF → прежний static hybrid-путь
    байт-в-байт). ``focus_block`` — необязательный префикс
    user-контента (S5/§80: focus «/summary про X» на ON-пути — как в legacy;
    ``None``/пусто → вход байт-в-байт прежний). Fail-closed: любое
    исключение/``LLMError`` → ``error``/``invalid`` с кодом причины,
    ``payload=None`` (в L2 не передаётся).

    ASAP-2 round1027 (§15/§16, контракты (b)/(c)): порядок строго
    ``call → parse → [deterministic repair → validate]``; при retryable-
    причине ПОСЛЕ ремонта — РОВНО одна исправляющая повторная попытка
    (second messages = system + исходный user + correction-блок с текстом
    причины; kill-switch'и hot-first: ``flags.summary_hybrid_l1_repair_enabled``
    / ``flags.summary_hybrid_l1_retry_enabled``). Транспорт
    (LLMError/LLMTimeoutError) и переполнение контракта (too_many_*) не
    ретраятся; L1-провал (после repair/retry) НЕ терминален — вызывающий
    контур уходит в LEVEL-2 fallback-пакет (§8/ADR-1027-10 D3/D4).

    ASAP-3.1 (ADR-1028-3 D3, §118–§146): при физическом переполнении и
    ``SUMMARY_COVERAGE_CHUNKING_ENABLED`` (default ON) — **lossless
    chunking** вместо eviction: полный source set нарезается на
    хронологические фрагменты, L1 по каждому, детерминированный merge
    (overlap дедуп по stable ID, темы через границу объединяются), coverage
    100%. ``_allow_chunking=False`` — внутренний рекурсивный прогон одного
    фрагмента (chunk-per-request). OFF флага → прежний single-pass pack
    (семантика «L1 truncated … skipped=…») байт-в-байт.

    ASAP 4.1 волна 2 (T-4604; spec §1 A.2, ADR-1028-8 D2): при master
    ``SUMMARY_WHOLE_WINDOW_FIRST_ENABLED`` (default ON) и неявном ``budget``
    решение режима входа принимает capacity-first ветка
    (:func:`run_l1_capacity_first`) — WHOLE_WINDOW | CAPACITY_OVERFLOW по
    фактическому serialized окну. ``_budget_label`` — аддитивная метка
    budget-семантики для coverage-снапшота (auto/manual_cap/legacy_static,
    сохранение контракта ``last_run_coverage.budget_mode``);
    ``_legacy_fallback=True`` — аварийный проход строго по прежнему контуру
    (fail-open to legacy strategy). OFF master → всё ниже байт-в-байт
    2.58.46.
    """
    started = time.perf_counter()
    if (budget is None and _allow_chunking and not _legacy_fallback
            and whole_window_first_enabled()):
        return await run_l1_capacity_first(
            llm=llm, rows=rows, chat_id=chat_id,
            correlation_id=correlation_id, system_prompt=system_prompt,
            llm_call=llm_call, focus_block=focus_block,
            source_window=source_window, ctx=ctx)
    slot = resolve_l1_slot()
    source_rows = list(rows or [])
    run_window = _window if _window is not None \
        else _source_window_bounds(source_rows, source_window)
    chunk_count = 0
    if llm_call is None and llm is None:
        return error_result(REASON_INTERNAL_ERROR, duration_ms=0.0)

    # ── ASAP 4.2 D1 (AM-1; spec §1; ADR-1028-10): anchor-space L1.
    # Anchor-режим активируется ТОЛЬКО при переданном immutable
    # SummarySourceWindow (mapping строит код поверх write-once окна).
    # OFF `SUMMARY_SOURCE_ANCHORS_ENABLED` ИЛИ отсутствие окна → прежний
    # v1/message_ids контур байт-в-бит 2.58.47.
    anchor_map = None
    if _map_mode and _anchors_enabled():
        anchor_map = resolve_anchor_map(source_window,
                                        run_id=correlation_id,
                                        chat_id=chat_id)
    anchor_mode = anchor_map is not None

    # System-канон резолвится ДО упаковки: по формуле Q5 его токены вычитаются
    # из входного бюджета (маркер-оверхед учитывает сам pack_l1_input).
    system = system_prompt or resolve_prompt(
        PROMPT_PG_KEY,
        SUMMARY_L1_ANCHORS_SYSTEM_PROMPT if anchor_mode
        else SUMMARY_L1_CLUSTERIZER_SYSTEM_PROMPT)
    budget_mode = "explicit" if budget else BUDGET_MODE_LEGACY_STATIC
    if _budget_label:
        # ASAP 4.1: метка бюджет-семантики capacity-first ветки — аддитивно:
        # coverage-контракт ``last_run_coverage.budget_mode`` остаётся
        # auto/manual_cap/legacy_static; блок planning ниже судит по той же
        # семантике (не «explicit»).
        budget_mode = _budget_label
    try:
        if budget:
            kind, limit = budget
        else:
            # ASAP-3.1 (T-4069): Auto/manual-cap/static — единая точка.
            kind, limit, budget_mode = await resolve_l1_effective_budget(
                system, slot)
        token_limit = limit if kind == "tokens" else None
        char_limit = limit if kind == "chars" else None
        pack = pack_l1_input(source_rows, chat_id, token_limit=token_limit,
                             char_limit=char_limit)
        chunk_count = pack.chunk_count
        # ── Волна C (T-4422, §52): planning estimate ДО model call —
        # expected topics/facts от source size + reply density → при высокой
        # плотности ЗАРАНЕЕ больше L1-чанков (semantic sharding). Прод-кейс
        # Q17: chunks=1 на 688 сообщений обязан был стать >1. Физические
        # партиции (по input-бюджету) — минимум; планировщик может добавить.
        # Конверт ASAP-3.1 сохранён (spec §0.2 — OFF-паритет чужих флагов):
        # planning действует только там, где разрешён lossless chunking
        # (auto/manual_cap; legacy_static и SUMMARY_COVERAGE_CHUNKING_
        # ENABLED=false — бит-в-бит прежний single-pass).
        if (_allow_chunking and capacity_guard_enabled()
                and summary_coverage_chunking_enabled()
                and budget_mode != BUDGET_MODE_LEGACY_STATIC
                and pack.payload):
            expected_facts = estimate_expected_facts(source_rows)
            required = plan_required_chunks(expected_facts)
            physical, physical_overlap = _partition_lossless(
                source_rows, chat_id, limit, kind)
            if required > len(physical):
                partitions = repartition_by_count(
                    source_rows, required,
                    size_fn=lambda row: _serialized_len(
                        _payload_item(row, chat_id), kind),
                    limit=limit)
                overlap = max(0, len(partitions) - 1)
            else:
                partitions, overlap = physical, physical_overlap
            if len(partitions) > 1:
                log_capacity_plan(
                    run_id=correlation_id, chat_id=chat_id,
                    source_messages=len(source_rows),
                    expected_facts=expected_facts,
                    physical_chunks=len(physical),
                    planned_chunks=len(partitions))
                return await _run_l1_lossless(
                    llm=llm, rows=source_rows, chat_id=chat_id,
                    correlation_id=correlation_id, kind=kind, limit=limit,
                    system_prompt=system, llm_call=llm_call,
                    focus_block=focus_block, budget_mode=budget_mode,
                    started=started, slot=slot, partitions=partitions,
                    overlap_count=overlap, ctx=ctx, window=run_window)
        # ── ASAP-3.1 §120/§128: переполнение → lossless chunking, НЕ drop.
        # Semantics «skipped=N из-за budget» как normal behavior не
        # существует: место «L1 truncated input» занимает chunked-статус.
        # OFF-паритет: legacy_static бюджет (kill-switch AUTO OFF) идёт по
        # прежнему single-pass пути байт-в-байт.
        if pack.truncated and _allow_chunking \
                and summary_coverage_chunking_enabled() \
                and budget_mode != BUDGET_MODE_LEGACY_STATIC:
            return await _run_l1_lossless(
                llm=llm, rows=source_rows, chat_id=chat_id,
                correlation_id=correlation_id, kind=kind, limit=limit,
                system_prompt=system, llm_call=llm_call,
                focus_block=focus_block, budget_mode=budget_mode,
                started=started, slot=slot, ctx=ctx, window=run_window)
        # ASAP-2.1 (T-3986, раздел 4 spec): L1_CONTEXT_PACK после pack_l1_input
        # (замещает FILTER_*; R17 — только числа/id; текстов нет).
        # ASAP-3.1: +budget_mode (auto/manual_cap/legacy_static, §78).
        logger.info(
            "L1_CONTEXT_PACK | run_id=%s | chat_id=%s | source_messages=%d | "
            "packed_messages=%d | serialized_tokens=%d | physical_budget=%d | "
            "overflow=%d | skipped=%d | kind=%s | budget_mode=%s",
            correlation_id or "none", chat_id, pack.source_count,
            len(pack.payload), pack.estimated_tokens, pack.limit,
            1 if pack.truncated else 0, len(pack.skipped_ids), pack.kind,
            budget_mode)
        if pack.truncated:
            # §93/§4.2: «не резать молча» — вытесненные бюджетом сообщения
            # видны WARN-логом (R17: только числа/id, без текстов).
            # ASAP-3.1: на ON-пути chunking сюда не доходим (см. выше) —
            # семантика «skipped» остаётся только на OFF-пути флага.
            logger.warning(
                "L1 truncated input | run_id=%s | chat_id=%s | skipped=%d | "
                "kept=%d | chunks=%d | limit=%d (%s)",
                correlation_id or "none", chat_id, len(pack.skipped_ids),
                len(pack.payload), pack.chunk_count, pack.limit, pack.kind)
    except IdSpaceMismatch as exc:
        duration = (time.perf_counter() - started) * 1000.0
        _log_error(correlation_id=correlation_id, chat_id=chat_id,
                   model=slot.model, base_url=slot.base_url,
                   reason=REASON_ID_SPACE_MISMATCH,
                   error_type=type(exc).__name__, duration_ms=duration,
                   http_status=http_status_of(exc), attempts=attempts_of(exc))
        return invalid_result(REASON_ID_SPACE_MISMATCH, duration_ms=duration)
    except Exception as exc:  # pragma: no cover - защитная ветка
        duration = (time.perf_counter() - started) * 1000.0
        _log_error(correlation_id=correlation_id, chat_id=chat_id,
                   model=slot.model, base_url=slot.base_url,
                   reason=REASON_INTERNAL_ERROR, error_type=type(exc).__name__,
                   duration_ms=duration,
                   http_status=http_status_of(exc), attempts=attempts_of(exc))
        return error_result(REASON_INTERNAL_ERROR, duration_ms=duration)

    model = _effective_model(llm, slot) if llm is not None else slot.model
    base_url = _effective_base_url(llm, slot) if llm is not None else slot.base_url
    base_kwargs = dict(duration_ms=0.0, skipped_ids=pack.skipped_ids,
                       skipped_tg_ids=pack.skipped_tg_ids,
                       truncated=pack.truncated, chunk_count=pack.chunk_count)

    if not pack.payload:
        # Пустой вход: LLM не дёргаем (пустое не публикуется, §106).
        duration = (time.perf_counter() - started) * 1000.0
        result = empty_result(**dict(base_kwargs, duration_ms=duration))
        # UR-26.5/UR-30.4: стадия l1_plan завершена без LLM-вызова — честный
        # код отсутствия payload'а (нет вызова — нет clock-блока).
        _stage_events_mod.record(ctx, _stage_events_mod.build_event(
            _stage_events_mod.STAGE_L1_PLAN, attempt=1, status="empty",
            reason_code="empty_payload", started=started, model=model,
            provider=_stage_events_mod.provider_host(base_url),
            finish_reason="no_llm_call", usage=None, chars=0, text_digest=None,
            clock={"clock_included": False, "skip_reason": "no_llm_call"},
            decision="empty_payload"))
        _log_complete(correlation_id=correlation_id, chat_id=chat_id,
                      result=result, model=model, base_url=base_url,
                      tokens_in=0, tokens_out=0, tokens_estimated=True,
                      chunk_count=chunk_count)
        return result

    _log_start(correlation_id=correlation_id, chat_id=chat_id,
               source_count=pack.source_count,
               estimated_tokens=pack.estimated_tokens,
               chunk_count=pack.chunk_count, model=model, base_url=base_url,
               dedicated=slot.dedicated)
    call = llm_call or _make_llm_call(llm, slot, correlation_id,
                                      chat_id=chat_id)
    user_content = build_l1_user_content(
        pack.payload, chunk_count=pack.chunk_count,
        chunk_starts=pack.chunk_starts, anchor_map=anchor_map)
    if focus_block:
        # S5/§80: focus «/summary про X» — как в legacy-пути (`_apply_focus`),
        # блок в НАЧАЛО user-контента; system-канон не тронут.
        user_content = focus_block + user_content
    messages = [
        {"role": "system", "content": system},
        {"role": "user", "content": user_content},
    ]
    # UR-C-CLOCK (UR-26.5): один план-снапшот ChatClock на L1-стадию прогона
    # (вход для «сегодня/вчера» в кластеризации); идемпотентно, без блока —
    # только если часы недоступны (честный skip_reason в логе).
    try:
        if chat_id is not None:
            _s1_snap = await _cclock.snapshot(chat_id)
            messages = _cclock.attach_time_context(
                messages, _s1_snap, phase=_cclock.PHASE_PLAN,
                window=run_window)
    except Exception:      # pragma: no cover - fail-open honest
        logger.warning("[chat_clock] L1 time block skipped | chat=%s",
                       chat_id, exc_info=True)

    # ── ASAP-2 (контракт (b)/(c)/§15): call → parse → repair → validate →
    #    (ровно одна correction-повторная попытка, если причина всё ещё
    #    retryable ПОСЛЕ ремонта). Транспортные ошибки (LLMError/
    #    LLMTimeoutError) и переполнение контракта (too_many_*) — без ретрая.
    #    Kill-switch'и hot-first: flags.summary_hybrid_l1_repair_enabled /
    #    flags.summary_hybrid_l1_retry_enabled (env-слой — ClassVar'ы).
    repair_on = _repair_enabled()
    retry_enabled = _retry_enabled()
    max_attempts = 2 if retry_enabled else 1
    attempts = 1
    tokens_in = None
    tokens_out = None
    tokens_estimated = True
    result: L1Result | None = None
    base_kwargs.pop("duration_ms", None)
    for attempt in range(1, max_attempts + 1):
        attempts = attempt
        try:
            raw_value = await call(messages)
            raw, usage = _normalise_call_result(raw_value)
            tokens_in, tokens_out = _extract_usage(usage)
            if tokens_in is None:
                tokens_in = pack.estimated_tokens
            if tokens_out is None:
                tokens_out = count_tokens(raw)
                tokens_estimated = True
            else:
                tokens_estimated = False
        except LLMError as exc:
            duration = (time.perf_counter() - started) * 1000.0
            reason = (REASON_LLM_TIMEOUT
                      if type(exc).__name__ == "LLMTimeoutError"
                      else REASON_LLM_ERROR)
            _log_error(correlation_id=correlation_id, chat_id=chat_id,
                       model=model, base_url=base_url, reason=reason,
                       error_type=type(exc).__name__, duration_ms=duration,
                       http_status=http_status_of(exc),
                       attempts=attempts_of(exc))
            # UR-26.5/UR-30.4: ошибка стадии — явное событие (transport-код).
            _stage_events_mod.record(ctx, _stage_events_mod.build_event(
                _stage_events_mod.STAGE_L1_PLAN, attempt=int(attempts or 1),
                status="error", reason_code=reason, started=started,
                model=model, provider=_stage_events_mod.provider_host(base_url),
                finish_reason=f"llm_{type(exc).__name__}",
                clock=_stage_events_mod.clock_meta(messages, chat_id=chat_id),
                decision="l1_transport_error"))
            return error_result(reason, duration_ms=duration, **base_kwargs)
        except Exception as exc:
            duration = (time.perf_counter() - started) * 1000.0
            _log_error(correlation_id=correlation_id, chat_id=chat_id,
                       model=model, base_url=base_url, reason=REASON_LLM_ERROR,
                       error_type=type(exc).__name__, duration_ms=duration,
                       http_status=http_status_of(exc),
                       attempts=attempts_of(exc))
            return error_result(REASON_LLM_ERROR, duration_ms=duration,
                                **base_kwargs)

        space: IdSpace = build_id_space(pack.payload)
        # useless_reason map/v2-веток (correction-блок retry); заполняется
        # соответствующей веткой ниже.
        useless_reason = ""
        if _map_mode:
            # ── T-4607 (spec §2 B.1; ADR-1028-8 D3): semantic map v1 —
            # парсер/валидатор карты (строгие структура/id-space, БЕЗ
            # too_many_facts — измерение снято); переполнение бюджетов →
            # deterministic compaction + map_degraded (никогда не invalid).
            # ASAP 4.2 D1 (AM-1): anchor_mode → v2 (AnchorSpace), local
            # anchor repair, unassigned считает код; v1-компакция не
            # применяется (v2-валидатор канонизирует сортировкой).
            data, parse_reason = parse_map_response(raw)
            duration = (time.perf_counter() - started) * 1000.0
            logger.info(
                "L1_PARSE | run_id=%s | chat_id=%s | attempt=%d | "
                "parse_status=%s | raw_chars=%d",
                correlation_id or "none", chat_id, attempt,
                (parse_reason if data is None else "ok"), len(raw or ""))
            if anchor_mode:
                unknown_ids = []
                if data is None:
                    if parse_reason == REASON_OK:  # pragma: no cover
                        parse_reason = REASON_INTERNAL_ERROR
                    result = invalid_result(parse_reason, duration_ms=duration,
                                            **base_kwargs)
                else:
                    map_res = validate_semantic_map_v2(
                        data, anchor_map,
                        repair=_l1_anchor_repair_enabled(),
                        duration_ms=duration)
                    if map_res.usable and pack.truncated:
                        map_res = dataclasses.replace(map_res,
                                                      status=STATUS_TRUNCATED)
                    result = _map_result_to_l1(map_res, base_kwargs)
            else:
                unknown_ids = (_collect_map_unknown_ids(data, space)
                               if data is not None else [])
                if data is None:
                    if parse_reason == REASON_OK:  # pragma: no cover - defensive
                        parse_reason = REASON_INTERNAL_ERROR
                    result = invalid_result(parse_reason, duration_ms=duration,
                                            **base_kwargs)
                else:
                    # ── ASAP 8 F2 (ТЗ §3.4): deterministic remover map v1
                    # (anchor_mode=False — путь dry-run/fail-open). Небольшой
                    # мусор (unknown refs) удаляется; полезная карта
                    # выживает; useless → существующий РОВНО ОДИН correction
                    # retry (REASON_L1_USELESS_AFTER_REPAIR теперь в
                    # RETRYABLE_MAP_REASONS) → fail-closed. Invented refs
                    # НИКОГДА не резолвятся (ТЗ §28.4) — unknown id только
                    # удаляются. Kill-switch тот же
                    # (flags.summary_hybrid_l1_repair_enabled); OFF →
                    # прежняя строгость (fail-closed на первом unknown id).
                    map_repair_report = None
                    repair_rejected = False
                    if repair_on:
                        data, map_repair_report = repair_semantic_map(data,
                                                                      space)
                        logger.info(
                            "L1_MAP_REPAIR | run_id=%s | chat_id=%s | "
                            "attempt=%d | unknown_refs_count=%d | "
                            "removed_unknown_refs=%d | "
                            "map_useful_after_repair=%d | topics_removed=%d | "
                            "events_removed=%d | relationships_removed=%d | "
                            "useless_reason=%s",
                            correlation_id or "none", chat_id, attempt,
                            map_repair_report.unknown_refs_count,
                            map_repair_report.removed_unknown_refs,
                            1 if map_repair_report.map_useful_after_repair
                            else 0,
                            map_repair_report.topics_removed,
                            map_repair_report.events_removed,
                            map_repair_report.relationships_removed,
                            map_repair_report.useless_reason or "-")
                        if not map_repair_report.map_useful_after_repair:
                            useless_reason = \
                                map_repair_report.useless_reason
                            result = invalid_result(
                                REASON_L1_USELESS_AFTER_REPAIR,
                                duration_ms=duration,
                                map_stats=map_repair_report.as_log_fields(),
                                **base_kwargs)
                            repair_rejected = True
                    if not repair_rejected:
                        map_res = validate_semantic_map(
                            data, space, duration_ms=duration)
                        if map_repair_report is not None:
                            # Телеметрия repair — аддитивно в stats
                            # (R17-числа/коды; доедет до SUMMARY_L1_STAGE).
                            map_res = dataclasses.replace(
                                map_res,
                                stats={**map_repair_report.as_log_fields(),
                                       **(map_res.stats or {})})
                        if map_res.usable:
                            compacted, compact_stats, compact_degraded = \
                                compact_semantic_map(map_res.payload, id_space=space)
                            if compacted is not None and (compact_degraded
                                                          or compact_stats):
                                map_res = dataclasses.replace(
                                    map_res, payload=compacted,
                                    degraded=compact_degraded or map_res.degraded,
                                    stats={**(map_res.stats or {}),
                                           **(compact_stats or {})})
                        if map_res.usable and pack.truncated:
                            map_res = dataclasses.replace(map_res,
                                                          status=STATUS_TRUNCATED)
                        result = _map_result_to_l1(map_res, base_kwargs)
        else:
            data, parse_reason = parse_l1_response(raw)
            duration = (time.perf_counter() - started) * 1000.0
            # §18 (контракт (k)): L1_PARSE — attempt/parse_status/raw_chars
            # (только числа/коды, R17).
            logger.info(
                "L1_PARSE | run_id=%s | chat_id=%s | attempt=%d | "
                "parse_status=%s"
                " | raw_chars=%d",
                correlation_id or "none", chat_id, attempt,
                (parse_reason if data is None else "ok"), len(raw or ""))
        if _map_mode:
            # Unknown-id список карты собран выше (correction-блок; в ЛОГИ
            # не уходит — R17). useless_reason map-ветки (useless после
            # deterministic repair — ASAP 8 F2) выставлен выше и здесь
            # НЕ сбрасывается: он нужен correction-блоку retry.
            pass
        else:
            # Unknown-id список собирается ВСЕГДА (в т.ч. repair OFF): он нужен
            # correction-блоку; в ЛОГИ не уходит никогда (R17 — только счётчики).
            unknown_ids = (_collect_unknown_ids(data, space)
                           if data is not None else [])
            if data is None:
                if parse_reason == REASON_OK:  # pragma: no cover - защитная ветка
                    parse_reason = REASON_INTERNAL_ERROR
                result = invalid_result(parse_reason, duration_ms=duration,
                                        **base_kwargs)
            else:
                # repair МЕЖДУ parse и validate (kill-switch OFF → пропускается:
                # прежняя строгость валидатора v2 минус partition-правила).
                if repair_on:
                    data, report = repair_l1(data, space)
                    logger.info(
                        "L1_REPAIR | run_id=%s | chat_id=%s | attempt=%d | "
                        "overlapping_topic_memberships=%d | unknown_ids_removed=%d"
                        " | facts_removed=%d | topics_removed=%d | "
                        "evidence_membership_added=%d | "
                        "unassigned_conflicts_resolved=%d | topics_before=%d | "
                        "topics_after=%d | facts_before=%d | facts_after=%d | "
                        "useless=%d | useless_reason=%s",
                        correlation_id or "none", chat_id, attempt,
                        report.overlapping_topic_memberships,
                        report.unknown_ids_removed, report.facts_removed,
                        report.topics_removed, report.evidence_membership_added,
                        report.unassigned_conflicts_resolved,
                        report.topics_before, report.topics_after,
                        report.facts_before, report.facts_after,
                        1 if report.useless else 0,
                        report.useless_reason or "-")
                    if report.useless:
                        useless_reason = report.useless_reason
                        result = invalid_result(REASON_L1_USELESS_AFTER_REPAIR,
                                                duration_ms=duration,
                                                **base_kwargs)
                    else:
                        result = validate_l1_response(
                            data, space, duration_ms=duration,
                            skipped_ids=pack.skipped_ids,
                            skipped_tg_ids=pack.skipped_tg_ids,
                            truncated=pack.truncated,
                            chunk_count=pack.chunk_count)
                        if result.status == STATUS_OK and pack.truncated:
                            result = dataclasses.replace(
                                result, status=STATUS_TRUNCATED, truncated=True)
                else:
                    # Kill-switch repair OFF → валидатор v2 без ремонта (прежняя
                    # строгость минус partition-правила).
                    result = validate_l1_response(
                        data, space, duration_ms=duration,
                        skipped_ids=pack.skipped_ids,
                        skipped_tg_ids=pack.skipped_tg_ids,
                        truncated=pack.truncated, chunk_count=pack.chunk_count)
                    if result.status == STATUS_OK and pack.truncated:
                        result = dataclasses.replace(
                            result, status=STATUS_TRUNCATED, truncated=True)

        # ── Волна C (T-4422, §51): переполнение контракта (too_many_*) при
        # ON-guard — deterministic repair БЕЗ нового LLM-вызова (reduce
        # duplicates → split subthread → allocate budget), потом revalidate.
        # Потолки 30/1000 остаются структурными, но нормальный плотный чат
        # больше НЕ invalid (§50.36). OFF → прежний invalid → fallback.
        # T-4607: map-режим пропускает §95-кап-ремонт (too_many_facts-
        # класс невозможен по построению; бюджет снимает compaction).
        if (not _map_mode and result.status == STATUS_INVALID
                and result.invalid_reason in CAPACITY_REASONS
                and data is not None and capacity_guard_enabled()):
            repaired_data, cap_stats = repair_capacity_overflow(data)
            if repaired_data is not None:
                log_capacity_repair(run_id=correlation_id, chat_id=chat_id,
                                    stage="pre_validate", stats=cap_stats)
                fixed = validate_l1_response(
                    repaired_data, space, duration_ms=duration,
                    skipped_ids=pack.skipped_ids,
                    skipped_tg_ids=pack.skipped_tg_ids,
                    truncated=pack.truncated,
                    chunk_count=pack.chunk_count)
                if fixed.usable:
                    if fixed.status == STATUS_OK and pack.truncated:
                        fixed = dataclasses.replace(
                            fixed, status=STATUS_TRUNCATED, truncated=True)
                    result = fixed

        # Ровно одна исправляющая повторная попытка:retryable-причина ПОСЛЕ
        # repair+validate; вторая попытка = system + исходный user +
        # correction-блок (id-списки — только в промпт, в лог — код/числа).
        # T-4607: map-режим — свои retryable-причины и map-коррекция.
        _retryable = RETRYABLE_MAP_REASONS if _map_mode else _RETRYABLE_REASONS
        if (attempt < max_attempts and result.status == STATUS_INVALID
                and result.invalid_reason in _retryable):
            logger.warning(
                "L1_CORRECTION_RETRY | run_id=%s | chat_id=%s | "
                "attempt=%d/%d | reason=%s",
                correlation_id or "none", chat_id, attempt, max_attempts,
                result.invalid_reason or "-")
            if _map_mode:
                if anchor_mode:
                    # v2 (AnchorSpace): reason валидатора — в модель;
                    # broken-anchor-only сюда не доходит (локальный repair).
                    block = anchor_map_correction_block(
                        result.invalid_reason or REASON_INVALID_JSON)
                else:
                    block = map_correction_block(
                        result.invalid_reason or REASON_INVALID_JSON,
                        unknown_ids=unknown_ids,
                        useless_reason=useless_reason)
            else:
                block = _correction_block(
                    result.invalid_reason or REASON_INVALID_JSON,
                    unknown_ids=unknown_ids,
                    useless_reason=useless_reason)
            corrected = [dict(messages[0])]
            user = dict(messages[1])
            user["content"] = (str(user.get("content") or "") + "\n\n"
                               + block)
            corrected.append(user)
            messages = corrected
            continue
        break

    # ── ASAP 8 F2 (ТЗ §3.4): телеметрия map-потока — retry_used /
    #    anchor_mode / source_window_present — аддитивно в map_stats
    #    (числа/bool, R17); генератор доносит их до SUMMARY_L1_STAGE.
    if _map_mode and result is not None:
        try:
            _map_stats = dict(result.map_stats or {})
            _map_stats.setdefault("anchor_mode", bool(anchor_mode))
            _map_stats.setdefault("source_window_present",
                                  source_window is not None)
            _map_stats["retry_used"] = bool(attempts > 1)
            result = dataclasses.replace(result, map_stats=_map_stats)
        except Exception:      # pragma: no cover - телеметрия не рвёт прогон
            pass

    if result.status in (STATUS_INVALID,):
        logger.warning(
            "L1 invalid response | run_id=%s | chat_id=%s | reason=%s",
            correlation_id or "none", chat_id, result.invalid_reason or "-")

    # ── ASAP-3.1 §127/§128: coverage каждого прогона (single-pass path;
    # chunked-путь ведёт учёт в _run_l1_lossless) ───────────────────────────
    try:
        source_total = int(getattr(pack, "source_count", 0) or 0)
        packed = len(getattr(pack, "payload", ()) or ())
        unprocessed = len(getattr(pack, "skipped_ids", ()) or ())
        processed = max(0, source_total - unprocessed) if source_total \
            else packed
        coverage = 100.0 if source_total == 0 else \
            min(100.0, 100.0 * processed / max(1, source_total))
        chunks_single = int(getattr(pack, "chunk_count", 0) or 0) or 1
        # §127 (M-ASAP31-1 rework): окно прогона — реальные timestamps;
        # overlap в single-pass отсутствует (0).
        _run_window_start = min((_row_ts(r) for r in source_rows),
                                default=None)
        _run_window_end = max((_row_ts(r) for r in source_rows),
                              default=None)
        _record_run_coverage(
            source_total=source_total, processed=processed,
            chunks=chunks_single, unprocessed=unprocessed,
            budget_mode=budget_mode, coverage_percent=coverage,
            window_start=_run_window_start, window_end=_run_window_end,
            reason=None if unprocessed == 0 else "budget_truncation")
        if unprocessed > 0:
            # §127/§128: coverage<100% — явный degraded (OFF-путь chunking).
            _emit_coverage_degraded(
                source_total, processed, unprocessed, chunks_single,
                coverage, "budget_truncation")
        # §12: observed-слот для Analytics (числа прогона, R17-safe).
        _auto_budget.record_slot_observation(
            "summary.l1", int(tokens_in) if tokens_in is not None else packed)
    except Exception:      # fail-open: наблюдаемость не рвёт результат
        pass

    # ── UR-26.5/UR-30.4: payload-наблюдаемость stage1 (l1_plan) ──
    # Явное событие: модель/провайдер, finish/usage/chars, digest сырого
    # ответа плана, наличие ChatClock-блока в исходящем payload'е. Без
    # сырых текстов (R17).
    _l1_status = str(getattr(result, "status", "") or "invalid")
    _l1_reason = (str(getattr(result, "invalid_reason", None) or "")
                  or None) if _l1_status == STATUS_INVALID else None
    _stage_events_mod.record(ctx, _stage_events_mod.build_event(
        _stage_events_mod.STAGE_L1_PLAN, attempt=int(attempts or 1),
        status=_l1_status,
        reason_code=_l1_reason, started=started, model=model,
        provider=_stage_events_mod.provider_host(base_url),
        finish_reason=("parsed" if _l1_status != STATUS_INVALID
                       else "parse_invalid"),
        usage={"input_tokens": tokens_in, "output_tokens": tokens_out},
        chars=len(str(raw or "")),
        text_digest=_stage_events_mod.text_digest(raw),
        clock=_stage_events_mod.clock_meta(messages, chat_id=chat_id),
        decision=f"l1_{_l1_status}",
        output_count=int(getattr(result, "threads_count", 0) or 0) or None))

    _log_complete(correlation_id=correlation_id, chat_id=chat_id,
                  result=result, model=model, base_url=base_url,
                  tokens_in=tokens_in, tokens_out=tokens_out,
                  tokens_estimated=tokens_estimated, chunk_count=chunk_count,
                  attempts=attempts)
    return result
