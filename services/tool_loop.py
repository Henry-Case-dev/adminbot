"""Эпик 04.09.2026 (3.3, Часть 2) — цикл обработки tool_calls (Tool Calling).

Формат ролей OpenAI: assistant с tool_calls → роль "tool" по каждому
tool_call_id → повторный вызов generate_chat. При невозможности tool-режима
провайдера (детерминированный не-2xx на 1-м вызове) — один повтор БЕЗ tools
и обычный ответ (FR-15).

SMART-EXECUTION-RELIABILITY-01 (owner input 2026-11-14, этап B) — единая
политика исполнения для всех потребителей (Direct, L1-план, checkup,
inspect_runtime, SourceReader, поиск/fetch, фактчек, retrieval/memory):

* НЕТ фиксированных пределов исследования (4 раунда / 2 вызова за раунд /
  6 суммарных / 2 одинаковых / 4 «платных»): числа 4/2/6/4 больше не
  продуктовые потолки. Все корректно запрошенные вызовы исполняются и
  получают структурный результат; обрезки `tool_calls[:2]` нет.
* Завершение — по прогрессу/модели/реальному лимиту/отмене/безопасности:
  модель не просит инструментов (финальный ответ); два раунда подряд без
  ни одного нового исполнения (`no_progress`); подтверждённый технический
  отказ; явная операторская политика при `flags.budgets_enabled=true`;
  аварийный операторский fuse (`MCA_TOOL_CHAIN_TIMEOUT_SECONDS>0`).
* Дедуп — по нормализованным аргументам/идентичности операции: терминальный
  (`retryable=false`) повтор без изменения условий не исполняется, retryable
  повторяется в пределах `MCA_TOOL_TRANSIENT_RETRIES_MAX`, неидемпотентная
  операция после успеха/`delivery_unknown` не повторяется (safety).
* Каждый вызов даёт envelope с исходным `tool_call_id` и валидной
  последовательностью провайдера: `assistant(tool_calls)` → `tool` на
  КАЖДЫЙ id → `assistant`. Metered/usage — наблюдательные оси.

Все логи — с префиксом [tools]; WARNING на деградацию/лимит; INFO на раунд.

SMART-EXECUTION-RELIABILITY-01 §G (owner 2026-11-14, этап G) — обязательная
финализация исследования в ЭТОМ ЖЕ цикле (не новый агент/клиент/пайплайн):

* два логических состояния: сбор evidence (tool-раунды) и финальный ответ;
* штатный финальный ответ модели — без лишнего повторного LLM-вызова
  (`finalize_mode=""`);
* если исследование остановлено до ответа, но evidence накоплено, ответ
  формирует существующий LLM (`llm.generate`, без tools) по уже собранным
  результатам; остановка по лимитам исследования этому НЕ мешает;
* P0 corrective (owner 2026-11-25, §4): код отвечает за ФАКТ фактического
  выполнения (структурное состояние, статусы, причины), речь — только за
  модель. Недоступен финальный LLM-вызов/пустой ответ → программный
  «частичный отчёт» НЕ публикуется: остаётся последний авторский текст
  модели, иначе ход честно помечается ``no_generative_path`` (или
  ``delivered_artifact``, если инструмент уже доставил результат);
* `retryable=false` терминален для маршрута: идентичный вызов не повторяется
  (дедуп), а разные вызовы к тому же структурно недоступному маршруту
  (host/provider из результата) получают честный `denied` без диспетча.

Раунд 10.20 (БЛОК 1, ADR-1020-6 п.2, T-1887): цикл НЕ меняется — сигнал
режима доставки «Летописца» несёт сам `ctx` (поле ``ToolContext.lore_compiled``,
ставится инструментом compile_lore_story и читается DirectChat после возврата).
`chat_with_tools` лишь проносит ctx в `router.dispatch(..., ctx)`.

Раунд 10.20 (БЛОК 7.1, ADR-1020-7 §1, T-1919): graceful degradation —
исчерпание раундов и `LLMError` на `round_index > 0` больше НЕ роняют ответ
в тишину+🗿. При накопленном evidence ответ формирует финальная фаза §G
(существующий LLM/Writer); если генеративный путь недоступен, остаётся
последний текст модели, иначе ход помечается честным
``no_generative_path`` (публикуемого программного текста нет).
`NoApiKeyForChat` — без изменений.

SMART P0 checkup (16.11.2026, S1/S2/S3 + S7-обёртка) — классификация
`LLMError` без нового клиента/пайплайна:

* «провайдер не умеет tools» — только детерминированный 4xx режима
  инструментов (400/404/422); прежний plain-фолбэк FR-15 сохраняется, но
  результат помечается `not_executed_cause=tools_unavailable`;
* транзиент (`LLMTimeoutError`/`LLMTransportError`/`LLMServerError`/
  `LLMRateLimitError` или транзиентный `cause_class`) НЕ считается
  «нет tools»: при структурно неполном исследовании и новых данных раунд
  продолжается существующей `_continuation_directive` (signature/прогресс-гейт,
  без фиксированного лимита); на первом раунде с evidence — финализация по
  данным, а plain остаётся последним средством только без evidence;
* пустой финальный текст при НЕпустых `tool_results` — деградация
  `empty_final` по накопленным данным, а не `LLMBadResponseError`; без
  evidence контракт FR-14/65.1 (🗿) прежний.
"""
import copy
import hashlib
import json
import logging
import re
import time

from collections.abc import Mapping
from dataclasses import dataclass
from urllib.parse import urlsplit

from config.settings import settings
from services import action_runtime
from services import tool_result
from services.llm_client import (
    LLMBadResponseError,
    LLMContextOverflowError,
    LLMError,
    LLMRateLimitError,
    LLMServerError,
    LLMTimeoutError,
    LLMToolCall,
    LLMTransportError,
    NoApiKeyForChat,
)
from services.reply_postprocess import strip_reasoning_tags
from services.agentic_events import (
    ACTION_BIND_SKIPPED,
    ACTION_BOUND,
    emit_agentic_event,
)

logger = logging.getLogger(__name__)

# ── SMART-EXECUTION-RELIABILITY-01 (owner 2026-11-14 §B1) ───────────────────
# Фиксированных пределов исследования больше нет: 4 раунда / 2 вызова за
# раунд / 6 суммарных / 2 одинаковых / 4 «платных» были продуктовыми
# потолками и обрывали полезное исследование. Завершение — по прогрессу:
# финальный ответ модели, отсутствие новых исполнений (`no_progress`),
# подтверждённый технический предел, отмена, safety-гвард. Явная
# операторская политика (`MCA_TOOL_MAX_*`) действует ТОЛЬКО при effective
# `flags.budgets_enabled=true`; `0` = политика не задана. Аварийный fuse —
# `MCA_TOOL_CHAIN_TIMEOUT_SECONDS>0` (тоже operator-declared; 0 = нет).

# Завершение без нового исполнения инструмента не является «доказательством
# невозможности» по фиксированному числу раундов (owner amendment 2026-12-07
# §7): реальный цикл/отсутствие прогресса определяются существующим
# `_research_state`/`_offer_continuation` (подпись пробелов + доступные
# альтернативы), а не счётчиком.

# Метка «платного»/внешнего вызова (ADR-1026-15 D3). `worker_budget.image_calls`
# внутри `generate_image` НЕ дублируется. Free/local: memory/dig/history/health.
# MCA-19 (ADR-1028-19 §8.6): recognize_image — метричный (vision-вызов);
# cache_hit НЕ тратит vision-токены (D20).
# MCA-20 (ADR-1028-20 §7.5, round 10.44): fact_check — метричный (8→9);
# cache_hit вердикта — 0 LLM-токенов (D12).
METERED_TOOLS = frozenset({
    "execute_web_search", "fetch_article", "summarize_video", "download_media",
    "compile_lore_story", "generate_image", "edit_image", "transcribe_video",
    "recognize_image", "fact_check",
    # EVOL-SRC-READER (W6): инструмент делает сетевую работу (внешние
    # source-эндпоинты), поэтому «метрированный» по факту характера вызова.
    "read_source_code",
})

#: ER-08 (решение владельца 02.11.2026): read-only проверка фактов — счётчик
#: `metered_calls` есть счётчик ИНСТРУМЕНТОВ, а не долларов. Поиск, чтение
#: статьи и фактчек обязаны доезжать до ответа; ограничивать их «финансовой
#: экономией» в счётчике платных операций запрещено. Исследование держат
#: структурированный дедуп/retry-политика, реальные квоты и перегрузка
#: провайдера (tool_router/quota). Счётчики metered/cost — наблюдательные
#: оси (SMART-EXECUTION-RELIABILITY-01 §B1 «Metered calls»).
METERED_EVIDENCE_READ_ONLY = frozenset({
    "execute_web_search", "fetch_article", "fact_check",
    # EVOL-SRC-READER (W6): чтение исходника — такая же read-only проверка
    # (HTTP к source-эндпоинту, 0 LLM-токенов на само чтение): «денежный»
    # счётчик её не режет, anti-loop гварды и SOURCE_READ_MAX_REQUESTS
    # остаются (ER-08).
    "read_source_code",
})

# Canonical capability declarations may mark their tool as metered /
# read-only; synchronize the sets through the single registry.
try:
    from services import capability_catalog as _capability_catalog
    _capability_catalog.sync_tool_loop()
except Exception:  # pragma: no cover - defensive import boundary
    pass


def cost_limited_tool(name: str) -> bool:
    """Попадает ли вызов под «денежный» счётчик платных операций.

    ``metered`` (поле envelope/MCA-20) остаётся фактом о характере вызова;
    лимит применяется только к операциям, которые тратят деньги на
    производство результата (медиа/генерация/длинные media-конвейеры).
    Read-only проверка фактов НЕ режется этим счётчиком (ER-08)."""
    key = str(name or "")
    return key in METERED_TOOLS and key not in METERED_EVIDENCE_READ_ONLY

# Причины мягкой деградации. ``chain_*`` — срабатывание ЯВНОЙ операторской
# политики (или аварийного fuse) при budgets ON; ``no_progress`` — раунды без
# новых исполнений (§B4 п.2); ``round_limit``/``llm_error`` — прежние ветки
# (``round_limit`` больше НЕ производится: лимита раундов нет).
CHAIN_TIMEOUT_REASON = "chain_timeout"
CHAIN_CALL_LIMIT_REASON = "chain_call_limit"
CHAIN_COST_LIMIT_REASON = "chain_cost_limit"
NO_PROGRESS_REASON = "no_progress"
EMPTY_FINAL_REASON = "empty_final"
TOOLS_UNAVAILABLE_REASON = "tools_unavailable"

# ── SMART P0 checkup (16.11.2026): классификация LLMError цикла ─────────────
# Продакшн-трасса: `LLMError` на первом раунде трактовался как «провайдер не
# умеет tools» и превращался в plain-ответ (`degraded=False`), поэтому
# накопленное evidence и продолжение исследования терялись. Здесь — только
# структурная классификация СУЩЕСТВУЮЩИХ классов `llm_client`/`cause_class`/
# `status`; текста ошибки как источника решения нет (кроме статус-кода в
# сообщении, который клиент кладёт в `err.status` для 4xx).
#: HTTP-статусы детерминированного отказа именно от режима tools.
_TOOL_UNSUPPORTED_STATUSES = frozenset({400, 404, 422})
#: `cause_class` httpx, которые клиент уже исчерпал ретраями — транзиент.
_TRANSIENT_CAUSE_CLASSES = frozenset({
    "TimeoutException", "ConnectTimeout", "ReadTimeout", "WriteTimeout",
    "PoolTimeout", "ConnectError", "ReadError", "WriteError",
    "RemoteProtocolError", "ProtocolError", "TransportError", "NetworkError",
})
_HTTP_STATUS_IN_MSG_RE = re.compile(r"\b(?:HTTP\s+|status=)(\d{3})\b")


def _llm_error_status(exc) -> int | None:
    """HTTP-статус причины из атрибута исключения либо его текста."""
    for value in (getattr(exc, "status", None),
                  getattr(exc, "status_code", None)):
        if isinstance(value, int) and 100 <= value < 1000:
            return value
    match = _HTTP_STATUS_IN_MSG_RE.search(str(exc))
    return int(match.group(1)) if match else None


def _is_transient_llm_error(exc) -> bool:
    """Транзиентный отказ провайдера — ПОСЛЕ его собственных ретраев.

    Транспорт уже выполнил свои повторы (`llm_client`), поэтому цикл не
    повторяет тот же запрос слепо: транзиентность здесь означает лишь право
    продолжить исследование директивой либо финализировать по evidence."""
    if isinstance(exc, (LLMTimeoutError, LLMTransportError, LLMServerError,
                        LLMRateLimitError)):
        return True
    return str(getattr(exc, "cause_class", "") or "") \
        in _TRANSIENT_CAUSE_CLASSES


def _is_tool_unsupported(exc) -> bool:
    """Провайдер детерминированно отверг запрос С tools (400/404/422).

    Переполнение контекста — другой класс (не «нет tools»); `NoApiKeyForChat`
    обрабатывается выше. Для остальных 4xx решение прежнее (plain FR-15),
    но без пометки `tools_unavailable`: причина не доказана."""
    if isinstance(exc, (LLMContextOverflowError, NoApiKeyForChat)):
        return False
    if _is_transient_llm_error(exc):
        return False
    return _llm_error_status(exc) in _TOOL_UNSUPPORTED_STATUSES

# ── MCA-23 фаза 2 (§17/§39): multi-tool DAG плана ───────────────────────────
# План строит ResponsePlanner (services/response_extent, 0 LLM); здесь —
# исполнение ПОВЕРХ существующего цикла (НЕ второй агент): все валидные шаги
# в топологическом порядке через существующий router.dispatch + ToolResult
# envelope; затем ОДИН модельный контур (Stage-1 видит результаты блоком
# <tool_plan_results> и синтезирует; может вызвать дополнительные tools).
# Обычные сценарии (micro/chat/один tool) идут прежним путём: tool_plan=None
# → планирование не активируется.
# SMART-EXECUTION-RELIABILITY-01 §B1: нормализованный план больше НЕ
# обрезается (было `PLAN_MAX_STEPS=6`); количество шагов ограничивает только
# сам план и явная операторская политика при budgets ON. Re-plan в этой фазе
# не выполняется — второго планировочного цикла нет.

# §18-I: tools, доставляющие медиа сами (файл уходит пользователю из тулa,
# Writer-регенерация результата бесполезна). Статусы — только канонические.
# ASAP5 §20: edit_image доставляет отредактированный исходник сам.
MEDIA_DELIVERY_TOOLS = frozenset(
    {"download_media", "generate_image", "edit_image"})

# ── ASAP5 §19 (CONTRADICTION, root-cause fix): синхронизация заявления ──────
# возможностей с фактическим результатом. `<capability_notice>` инжектится в
# контекст Writer'а ДО исполнения инструментов (состояние реестра на момент
# планирования), при этом сами инструменты остаются анонсированы и могут
# успешно выполниться позже в этом же ходе. Устаревшая инструкция «объясни
# отказ» рядом с подтверждённой отправкой — наблюдаемый источник
# production-противоречия «не умею рисовать» → изображение отправлено. После
# фактического успеха media-инструмента устаревшие notice этой capability
# ВЫВЕТРИВАЮТСЯ из модельного контекста (deepcopy — оригинал не тронут):
# ToolResult и заявление возможностей больше не противоречат друг другу.
_CLAIM_TOOL_CAPABILITY: dict[str, str] = {
    "generate_image": "image_generation",
    "edit_image": "image_edit",
}


def _strip_stale_capability_notices(payload_messages: list, capability_id: str
                                    ) -> int:
    """Убрать `<capability_notice … capability="X">` из user-сообщений
    payload'а (in-place, копия цикла). Возвращает число удалённых блоков.
    Никогда не бросает."""
    if not capability_id:
        return 0
    import re as _re
    pattern = _re.compile(
        r"<capability_notice\b[^>]*capability=\"%s\"[^>]*>.*?"
        r"</capability_notice>" % _re.escape(capability_id),
        _re.DOTALL)
    removed = 0
    try:
        for msg in payload_messages or ():
            if not isinstance(msg, dict) or msg.get("role") != "user":
                continue
            content = msg.get("content")
            if not isinstance(content, str) or "<capability_notice" not in \
                    content:
                continue
            new_content, n = pattern.subn("", content)
            if n:
                msg["content"] = new_content
                removed += n
    except Exception:      # pragma: no cover - защитная ветка
        return removed
    return removed


def _sync_claim_with_outcome(payload_messages: list, tool_name: str,
                             info) -> int:
    """После УСПЕШНОГО media-инструмента выветрить устаревшие
    capability-notice его capability из контекста (§19). Не-успех → 0.

    COR-03: успех определяется СТРУКТУРНЫМ контрактом результата — статусом
    классификации/envelope (``tool_result.classify_output``/legacy-derivat),
    тем же полем, что идёт в ``tool_results``, а НЕ поиском текстовых
    фрагментов: случайное совпадение подстроки в тексте ошибки/сообщения не
    трактуется как успех; ``delivery_unknown``/empty/error и битый info —
    консервативно (notice остаётся — уведомление не удаляется без
    подтверждённого результата)."""
    capability_id = _CLAIM_TOOL_CAPABILITY.get(str(tool_name or ""))
    if not capability_id or not isinstance(info, dict):
        return 0
    status = str(info.get("status") or "").strip().lower()
    if status != tool_result.STATUS_OK:
        return 0
    return _strip_stale_capability_notices(payload_messages, capability_id)

# P0 corrective (owner 2026-11-25, §4): программный «частичный отчёт» и
# саркастичная заглушка как пользовательский ответ удалены. Внутреннее
# состояние выполнения остаётся в envelope/`research_state`/trace (диагностика,
# инспектор, админ-механизмы), а публикуемый текст формирует только модель.


# ── SMART-EXECUTION-RELIABILITY-01 §G: финальная фаза исследования ──────────
#: Шаг существующего LLM-клиента для финального вызова (наблюдаемость; tools
#: не передаются).
FINALIZE_STEP = "finalize"

#: Причина структурного отказа «маршрут уже терминально недоступен».
ROUTE_TERMINAL_REASON = "route_terminal"

#: Закрытый набор структурных кодов, означающих недоступность МАРШРУТА
#: (провайдер/хост), а не конкретного ресурса: повтор с другими аргументами к
#: тому же маршруту без изменения условий бессмыслен и не диспетчится
#: (owner §G5). Ошибки конкретного ресурса (`source_missing`, `not_found`,
#: `invalid_url`, `unsupported`, `path_denied`, `parse_error`,
#: `extract_failed`) сюда НЕ входят: другой путь/файл на том же хосте может
#: быть доступен.
ROUTE_TERMINAL_CODES = frozenset({
    "destination_blocked", "metadata_endpoint_blocked", "resolve_failed",
    "egress_guard_unavailable", "auth_failed", "provider_unavailable",
    "provider_unconfigured", "provider_stalled", "source_unavailable",
    "disabled", "unknown_tool",
})

#: Инструменты с единственным провайдером: маршрут = сам инструмент (payload
#: не несёт host/provider).
ROUTE_SINGLE_PROVIDER_TOOLS = frozenset({"execute_web_search", "fact_check"})

#: Коды, терминальные для ИНСТРУМЕНТА целиком (не для конкретного host):
#: выключенный инструмент, неизвестное имя, не сконфигурированный провайдер
#: не станут доступны от смены URL/аргументов в том же ходе.
TOOL_SCOPED_TERMINAL_CODES = frozenset({
    "disabled", "unknown_tool", "provider_unconfigured",
})

#: Финальная LLM-инструкция (EVOL-018: объявлена в `prompt_registry`).
TOOL_FINALIZE_PROMPT = (
    "Заверши инструментальное исследование по уже собранным данным.\n"
    "Правила финального ответа:\n"
    "- опирайся на исходный запрос и результаты инструментов в этом диалоге; "
    "не выдумывай факты, которых в них нет;\n"
    "- подтверждённое (есть результат инструмента) отделяй от предположений и "
    "выводов;\n"
    "- назови источники или инструменты, которые отказали или не дали данных, "
    "и какие области остались непроверенными;\n"
    "- дай максимально содержательный ответ по доступным данным; если данных "
    "для ответа недостаточно, назови конкретную техническую причину;\n"
    "- не заявляй, что что-то прочитано или проверено, без подтверждения в "
    "результатах инструментов;\n"
    "- не вызывай инструменты и не предлагай пользователю самому искать "
    "данные, если они уже собраны;\n"
    "- ответь на языке исходного запроса."
)

#: Человекочитаемая причина остановки для финальной фазы (машинные коды
#: остаются в `reason`/телеметрии; это не анализ пользовательского текста).
_STOP_REASON_TEXT = {
    CHAIN_TIMEOUT_REASON: "остановлено по техническому предохранителю времени",
    CHAIN_CALL_LIMIT_REASON: "достигнут явный лимит вызовов, заданный оператором",
    CHAIN_COST_LIMIT_REASON: "достигнут явный лимит платных вызовов оператора",
    NO_PROGRESS_REASON: "новые данные перестали поступать",
    "llm_error": "провайдер модели прервал исследование технической ошибкой",
    EMPTY_FINAL_REASON: "модель вернула пустой финальный ответ, хотя результаты "
                        "инструментов уже собраны",
    TOOLS_UNAVAILABLE_REASON: "провайдер модели не принял работу с "
                              "инструментами, поэтому диагностика не выполнялась",
    ROUTE_TERMINAL_REASON: "маршрут источника терминально недоступен",
    "loop_exhausted": "исследование остановлено без новых данных",
    # Reviewer S7 F1: финальный ответ Writer'а пришёл пустым — причина
    # остановки обязана быть человекочитаемой (было «empty (empty)»).
    "empty": "финальный ответ модели пришёл пустым",
}

#: Поля структурного payload'а, которые безопасно показывать как provenance
#: во внутреннем инвентаре evidence (R17-safe: без URL с секретами/текстов).
_PARTIAL_PROVENANCE_KEYS = ("provider", "host", "commit", "path",
                            "line_range", "verified_url", "source_id")


def _stop_reason_text(reason: str) -> str:
    """Человекочитаемая причина остановки (неизвестный код → сам код)."""
    key = str(reason or "")
    return _STOP_REASON_TEXT.get(key) or key or "причина не зафиксирована"


# ── SMART-CORRECTIVE-01 §4/§6.4: состояние исследования ────────────────────
# Минимальное расширение СУЩЕСТВУЮЩЕГО ToolLoopResult (без второго
# agentic-пайплайна/планировщика/LLM-ревьюера):
# * ``status`` — ``complete | partial | failed``;
# * ``cause`` — машинный код причины (текст — ``research_cause_text``);
# * ``continuation`` — доступность/следующее действие/opaque-токен/варианты;
# * ``evidence_refs`` — refs фактически полученных результатов;
# * ``gaps`` — структурные незакрытые участки (tool+код, без текстов).
# Семантика общая: её может использовать любой потребитель tool-loop, а
# политика «продолжить при неполноте» — явный opt-in
# (``ensure_research_completion``), поэтому обычные диалоги не переисследуют
# уже решённую задачу.

RESEARCH_COMPLETE = "complete"
RESEARCH_PARTIAL = "partial"
RESEARCH_FAILED = "failed"
#: S3/S5: исследование не выполнялось вовсе (нет tool-runtime в этом запуске
#: либо провайдер отверг режим инструментов до первого раунда). Это НЕ
#: ``complete``: доставка такого отчёта не подтверждает полную диагностику.
RESEARCH_NOT_EXECUTED = "not_executed"

#: Причины состояния (машинные коды; пользовательский текст — отдельно).
RESEARCH_CAUSE_NO_RESEARCH = "no_research_needed"
RESEARCH_CAUSE_SUFFICIENT = "evidence_sufficient"
RESEARCH_CAUSE_GAP = "evidence_gap"
RESEARCH_CAUSE_SOURCE_FAILED = "source_failed"
RESEARCH_CAUSE_SOURCE_UNAVAILABLE = "source_unavailable"
RESEARCH_CAUSE_INCOMPLETE = "incomplete_fragment"
RESEARCH_CAUSE_AMBIGUOUS = "ambiguous_source"
RESEARCH_CAUSE_NOT_TAKEN = "continuation_not_taken"
RESEARCH_CAUSE_NO_PROGRESS = "no_progress"
#: F1/F1b (review 16.11.2026): диагностический runtime не собран/непригоден —
#: это НЕ отказ провайдера от режима tools (`tools_unavailable`). Модель
#: инструментов вообще не видела, поэтому и причина обязана быть нейтральной.
RESEARCH_CAUSE_RUNTIME_UNAVAILABLE = "diagnostic_runtime_unavailable"

#: Коды причин, которые уже описаны в ``_STOP_REASON_TEXT`` (остановки).
_RESEARCH_CAUSE_TEXT = {
    RESEARCH_CAUSE_NO_RESEARCH: "готовых данных достаточно, инструменты "
                                "не требовались",
    RESEARCH_CAUSE_SUFFICIENT: "подтверждённых результатов достаточно",
    RESEARCH_CAUSE_GAP: "остались непроверенные участки исследования",
    RESEARCH_CAUSE_SOURCE_FAILED: "источник данных отказал",
    RESEARCH_CAUSE_SOURCE_UNAVAILABLE: "часть источников недоступна",
    RESEARCH_CAUSE_INCOMPLETE: "часть доказательств получена не полностью",
    RESEARCH_CAUSE_AMBIGUOUS: "источник не определён однозначно",
    RESEARCH_CAUSE_NOT_TAKEN: "возможность продолжить исследование "
                              "не была использована",
    RESEARCH_CAUSE_NO_PROGRESS: "продолжение не дало новых данных",
    RESEARCH_CAUSE_RUNTIME_UNAVAILABLE: "диагностический runtime недоступен "
                                        "или не собран в этом запуске",
}

#: Признаки payload'а источника/диагностики, по которым видна неполнота
#: выдачи. Обычные инструменты без таких полей судятся только по статусу.
_SOURCE_PAYLOAD_KEYS = ("outcome", "continuation", "truncation", "verified",
                        "match_material", "source_id")

#: ``empty``-коды, которые уже являются содержательным отрицательным ответом
#: (проверенное отсутствие/неподдерживаемый вид), а не пробелом в данных.
_CONCLUSIVE_EMPTY_CODES = frozenset({"not_found", "unsupported",
                                     "stats_unsupported"})

#: Материал, который сам по себе не подтверждает реализацию.
_NONCONFIRMING_MATERIALS = frozenset({"mention", "other"})

#: ``continuation.options`` — родовые способы продолжения (owner §6.3):
#: ни один не обязателен, направление выбирает модель.
_CONTINUATION_OPTION_TEXT = {
    "refine_query": "уточнить направление поиска или выбрать другой запрос",
    "other_candidates": "изучить другие найденные пути/кандидаты",
    "remaining_fragments": "прочитать оставшиеся фрагменты и страницы",
    "alternate_route": "использовать резервный маршрут/источник, если он есть",
    "untried_tools": "сопоставить данные с другими доступными инструментами",
}

#: Порядок выбора главной причины по видам структурных пробелов.
_GAP_CAUSE_ORDER = (
    ("failed", RESEARCH_CAUSE_SOURCE_FAILED),
    ("incomplete", RESEARCH_CAUSE_INCOMPLETE),
    ("ambiguous", RESEARCH_CAUSE_AMBIGUOUS),
    ("unavailable", RESEARCH_CAUSE_SOURCE_UNAVAILABLE),
    ("unconfirmed", RESEARCH_CAUSE_GAP),
    ("inconclusive", RESEARCH_CAUSE_GAP),
    ("empty", RESEARCH_CAUSE_GAP),
)


def research_cause_text(cause: str) -> str:
    """Пользовательское описание причины состояния исследования."""
    key = str(cause or "")
    if key in _RESEARCH_CAUSE_TEXT:
        return _RESEARCH_CAUSE_TEXT[key]
    return _stop_reason_text(key)


def _is_source_payload(data) -> bool:
    """Payload несёт структурные признаки полноты выдачи источника."""
    return isinstance(data, dict) and any(key in data
                                          for key in _SOURCE_PAYLOAD_KEYS)


def _payload_outcome(data) -> str:
    if not isinstance(data, dict):
        return ""
    value = data.get("outcome")
    if value:
        return str(value)
    return str(data.get("status") or "")


def _payload_continuation(data) -> dict:
    if not isinstance(data, dict):
        return {}
    value = data.get("continuation")
    if isinstance(value, dict):
        return value
    # Some diagnostic tools already expose their paging token as top-level
    # next_cursor / probe_next_cursor (inspect_runtime). Treat those through
    # the same continuation contract so the research loop can offer/follow
    # the next page without inventing a second field in the tool payload.
    for key in ("next_cursor", "probe_next_cursor"):
        token = data.get(key)
        if isinstance(token, str) and token.strip():
            token = token.strip()
            return {"kind": key, "cursor": token, "remaining": True,
                    "reason": "output_budget",
                    "next_arguments": {"cursor": token}}
    return {}


def _payload_remainder_lines(data) -> int:
    """Сколько строк запрошенного фрагмента осталось доступно (0 = нет)."""
    if not isinstance(data, dict):
        return 0
    truncation = data.get("truncation")
    if not isinstance(truncation, dict):
        return 0
    try:
        return max(0, int(truncation.get("retrievable_remainder_lines") or 0))
    except (TypeError, ValueError):
        return 0


def _safe_code(value) -> str:
    """Машинный код/причина в одну строку (R17-safe, без переносов)."""
    return " ".join(str(value or "").split())[:64]


def _safe_token(value, limit: int = 1024) -> str:
    """Opaque continuation token без переносов/управляющих символов.

    Не режется 64-символьным лимитом кодов: подписанный cursor инспектора
    длиннее и обязан передаваться модели целиком, иначе следующий вызов
    получит обрезанный токен и не сможет продолжить страницу.
    """
    return " ".join(str(value or "").split())[:int(limit)]


def _truncation_is_open(data, request) -> bool:
    """Осталась ли запрошенная выдача недополученной (структурно).

    ``over_portion`` — физический предел ОДНОЙ порции: остаток доступен
    продолжением. Для окна наблюдения остаток вне ``line_end`` запроса не
    является незавершённым исследованием: модель получила ровно запрошенный
    диапазон."""
    if not isinstance(data, dict):
        return False
    truncation = data.get("truncation")
    if not isinstance(truncation, dict) or not truncation.get("truncated"):
        return False
    continuation = _payload_continuation(data)
    if _payload_remainder_lines(data) <= 0 \
            and not (continuation.get("cursor")
                     and continuation.get("remaining")):
        return False
    if str(truncation.get("why") or "") == "over_portion":
        return True
    requested_end = 0
    if isinstance(request, dict):
        try:
            requested_end = int(request.get("line_end") or 0)
        except (TypeError, ValueError):
            requested_end = 0
    if requested_end <= 0:
        return True
    delivered = data.get("line_range") or ()
    try:
        delivered_end = int(list(delivered)[-1])
    except (TypeError, ValueError, IndexError):
        delivered_end = 0
    return delivered_end < requested_end


def _item_confirmed(item) -> bool:
    """Доставлены ли этим вызовом структурно подтверждённые данные.

    Для обычных инструментов — любой ok/содержательный empty. Для payload'ов
    источника — только verified-байты либо проверенное отсутствие; «упоминание»
    или неподтверждённая выдача таковыми не считаются."""
    if not isinstance(item, dict):
        return False
    status = str(item.get("status") or "")
    code = str(item.get("error_code") or "")
    if status == tool_result.STATUS_EMPTY:
        return code in _CONCLUSIVE_EMPTY_CODES
    if status != tool_result.STATUS_OK:
        return False
    data = item.get("data") if isinstance(item.get("data"), dict) else {}
    if not _is_source_payload(data):
        return True
    outcome = _payload_outcome(data)
    if outcome in ("ambiguous", "not_found"):
        return outcome == "not_found"
    return data.get("verified") is True


def _research_gaps(items, requests_by_fp=None) -> list[dict]:
    """Структурные пробелы исследования из envelope-журнала прогона.

    Не анализирует пользовательский/модельный текст: только статусы, коды и
    поля результата (verified/outcome/continuation/truncation). Дедуп-выдачи
    не создают новых пробелов. Пробел считается закрытым, если ПОЗЖЕ тот же
    инструмент доставил структурно подтверждённые данные (единичный отказ или
    неполный фрагмент не остаются вечным «незавершённым исследованием»)."""
    entries = [(index, item) for index, item in enumerate(items or ())
               if isinstance(item, dict) and not item.get("duplicate")]
    last_confirmed: dict[str, int] = {}
    for index, item in entries:
        if _item_confirmed(item):
            last_confirmed[str(item.get("tool") or "")] = index
    gaps: list[dict] = []
    seen: set = set()
    for index, item in entries:
        tool = str(item.get("tool") or "")
        status = str(item.get("status") or "")
        code = _safe_code(item.get("error_code") or status or "error")
        data = item.get("data") if isinstance(item.get("data"), dict) else {}
        gap: dict | None = None
        if status in (tool_result.STATUS_ERROR, tool_result.STATUS_TIMEOUT,
                      tool_result.STATUS_CANCELLED):
            gap = {"kind": "failed", "tool": tool, "code": code,
                   "retryable": bool(item.get("retryable")), "token": ""}
        elif item.get("partial"):
            # A partial result is information, not a silent complete success:
            # the research/composition state stays honest (partial), the
            # Writer sees the limitation, and dependants may still use the
            # available portion.
            continuation = _payload_continuation(data)
            item_code = str(item.get("error_code") or "")
            gap_code = (continuation.get("reason") or item_code
                        or ("partial" if item.get("truncated") else "")
                        or code or "partial")
            gap = {"kind": "incomplete", "tool": tool,
                   "code": _safe_code(gap_code), "retryable": False,
                   "token": _safe_token(continuation.get("cursor") or "")}
        elif status == tool_result.STATUS_DENIED:
            gap = {"kind": "unavailable", "tool": tool, "code": code,
                   "retryable": False, "token": ""}
        elif status == tool_result.STATUS_EMPTY:
            if code not in _CONCLUSIVE_EMPTY_CODES:
                gap = {"kind": "empty", "tool": tool, "code": code,
                       "retryable": False, "token": ""}
        elif _is_source_payload(data):
            continuation = _payload_continuation(data)
            token = _safe_token(continuation.get("cursor") or "")
            outcome = _payload_outcome(data)
            request = (requests_by_fp or {}).get(
                str(item.get("args_fingerprint") or ""))
            if _truncation_is_open(data, request):
                gap = {"kind": "incomplete", "tool": tool,
                       "code": _safe_code(continuation.get("reason")
                                          or (data.get("truncation")
                                              or {}).get("why")
                                          or outcome or "incomplete"),
                       "retryable": False, "token": token}
            elif outcome == "ambiguous":
                gap = {"kind": "ambiguous", "tool": tool,
                       "code": _safe_code(outcome),
                       "retryable": False, "token": ""}
            elif outcome != "not_found":
                if data.get("verified") is True:
                    material = str(data.get("match_material") or "")
                    if material in _NONCONFIRMING_MATERIALS \
                            and outcome == "partial":
                        gap = {"kind": "inconclusive", "tool": tool,
                               "code": _safe_code(outcome),
                               "retryable": False, "token": token}
                else:
                    gap = {"kind": "unconfirmed", "tool": tool,
                           "code": _safe_code(data.get("reason") or outcome
                                              or "unverified"),
                           "retryable": False, "token": token}
        if gap is None:
            continue
        if index < last_confirmed.get(tool, -1):
            continue
        key = (str(gap.get("kind") or ""), tool,
               str(gap.get("code") or ""))
        if key in seen:
            continue
        seen.add(key)
        gaps.append(gap)
    return gaps


def _primary_gap_cause(gaps) -> str:
    kinds = {str(gap.get("kind") or "") for gap in gaps or ()}
    for kind, cause in _GAP_CAUSE_ORDER:
        if kind in kinds:
            return cause
    return RESEARCH_CAUSE_GAP


def _continuation_options(gaps, attempts, available_tools,
                          stop_reason: str) -> list[str]:
    """Родовые способы продолжения при структурных пробелах (owner §6.3).

    Без таблиц «ошибка → инструмент/файл»: варианты выводятся из характера
    пробела и фактически доступного набора инструментов."""
    if stop_reason:
        return []
    options: list[str] = []

    def _add(option: str) -> None:
        if option not in options:
            options.append(option)

    kinds = {str(gap.get("kind") or "") for gap in gaps or ()}
    if "failed" in kinds:
        _add("refine_query")
        _add("alternate_route")
    if "incomplete" in kinds:
        _add("remaining_fragments")
        _add("other_candidates")
    if kinds & {"ambiguous", "unconfirmed", "inconclusive", "empty"}:
        _add("refine_query")
        _add("other_candidates")
    attempted = {str(item.get("tool") or "") for item in attempts or ()}
    untried = sorted(name for name in (available_tools or ())
                     if name and name not in attempted)
    if untried:
        _add("untried_tools")
    return options


def _research_state(items, *, stop_reason: str = "", degraded: bool = False,
                    has_text: bool = False, available_tools=(),
                    continuation_passes: int = 0,
                    requests_by_fp=None) -> dict:
    """Состояние исследования по журналу прогона (структурно, без семантики).

    Суффиксы owner §6.2: отсутствие инструментальных попыток означает, что
    готовых данных достаточно (``complete``); подтверждённые результаты без
    структурных пробелов — ``complete``; пробелы — ``partial`` (есть данные)
    или ``failed`` (данных нет вовсе)."""
    attempts = [item for item in (items or ())
                if isinstance(item, dict) and not item.get("duplicate")]
    gaps = _research_gaps(items, requests_by_fp)
    usable = [item for item in attempts
              if str(item.get("status") or "") in (tool_result.STATUS_OK,
                                                   tool_result.STATUS_EMPTY)
              or item.get("partial")]
    confirmed = [item for item in attempts if _item_confirmed(item)]
    evidence_refs: list[str] = []
    for item in attempts:
        for ref in item.get("evidence_refs") or ():
            text = str(ref or "")
            if text and text not in evidence_refs:
                evidence_refs.append(text)
    reason = str(stop_reason or "")
    if reason:
        cause = reason
    elif not attempts:
        cause = RESEARCH_CAUSE_NO_RESEARCH
    elif gaps:
        cause = _primary_gap_cause(gaps)
    else:
        cause = RESEARCH_CAUSE_SUFFICIENT
    if reason or gaps:
        status = RESEARCH_PARTIAL if (usable or has_text) else RESEARCH_FAILED
    else:
        status = RESEARCH_COMPLETE
    options = _continuation_options(gaps, attempts, available_tools, reason)
    # Owner amendment 2026-12-07 §4/§7: a hard failure of the first source is
    # not proof that the goal is unreachable — if the existing gap options
    # offer an alternative way (refine/alternate route/untried tool), the model
    # may continue. The signature gate in `_offer_continuation` still prevents
    # repeating the same state or an endless loop.
    available = (bool(options) and not degraded
                 and status in (RESEARCH_PARTIAL, RESEARCH_FAILED))
    token = ""
    for gap in gaps:
        if gap.get("token"):
            token = str(gap["token"])
            break
    return {
        "status": status,
        "cause": cause,
        "continuation": {
            "available": bool(available),
            "next_action": ("continue_research" if available
                            else ("declare_limitation"
                                  if status == RESEARCH_PARTIAL else "none")),
            "options": list(options),
            "token": token,
        },
        "evidence_refs": evidence_refs[:8],
        "gaps": gaps[:8],
        "confirmed": len(confirmed),
        "failed": len([item for item in attempts
                       if str(item.get("status") or "") not in
                       (tool_result.STATUS_OK, tool_result.STATUS_EMPTY)
                       and not item.get("partial")]),
        "attempts": len(attempts),
        "continuation_passes": int(continuation_passes or 0),
    }


def _research_signature(state) -> tuple:
    """Отпечаток состояния: повтор того же состояния не предлагаем снова.

    Continuation token входит в отпечаток: та же неполная выдача с НОВЫМ
    cursor — это следующий шаг исследования (страница), а не повтор того же
    состояния; повтор с тем же token по-прежнему не предлагается дважды."""
    value = state if isinstance(state, dict) else {}
    gaps = list(value.get("gaps") or ())
    return (str(value.get("status") or ""),
            str(value.get("cause") or ""),
            tuple(sorted((str(gap.get("kind") or ""),
                          str(gap.get("tool") or ""),
                          str(gap.get("code") or ""),
                          str(gap.get("token") or "")) for gap in gaps)))


def _gap_line(gap) -> str:
    """Компактная строка пробела (структурные коды, без текстов/секретов)."""
    tool = str((gap or {}).get("tool") or "источник")
    code = str((gap or {}).get("code") or "")
    kind = str((gap or {}).get("kind") or "")
    text = {
        "failed": f"{tool}: отказ ({code})",
        "unavailable": f"{tool}: недоступен ({code})",
        "incomplete": f"{tool}: результат неполный ({code})",
        "ambiguous": f"{tool}: источник не определён однозначно",
        "unconfirmed": f"{tool}: результат не подтверждён ({code})",
        "inconclusive": f"{tool}: недостаточно подтверждения ({code})",
        "empty": f"{tool}: нет данных ({code})",
    }.get(kind, f"{tool}: {code or 'пробел'}")
    if (gap or {}).get("retryable"):
        text += ", транзиентный отказ"
    return text


def _continuation_directive(state) -> str:
    """Директива продолжения: пробелы + родовые варианты, выбор за моделью.

    Не является вторым пайплайном: это user-сообщение В ТОМ ЖЕ цикле, после
    которого модель либо продолжает исследование, либо честно объявляет
    объективную невозможность с конкретной причиной."""
    continuation = (state or {}).get("continuation") or {}
    lines = ["<research_continuation>",
             "Исследование не завершено: "
             f"{research_cause_text((state or {}).get('cause'))}.",
             "Неподтверждённые участки (по результатам вызовов):"]
    for gap in (state or {}).get("gaps") or ():
        lines.append("- " + _gap_line(gap))
    options = continuation.get("options") or ()
    if options:
        lines.append("Доступные способы продолжения (выбор за тобой; ни один "
                     "не обязателен):")
        for option in options:
            text = _CONTINUATION_OPTION_TEXT.get(str(option), "")
            if text:
                lines.append("- " + text)
    token = str(continuation.get("token") or "")
    if token:
        lines.append("Сохранённое продолжение предыдущего результата "
                     "(тот же вызов с этим cursor): " + token[:1024])
    elif "remaining_fragments" in options:
        lines.append("Продолжение предыдущего результата — в поле "
                     "continuation.next_arguments (передай эти аргументы "
                     "как есть).")
    lines.append("Не повторяй вызов с теми же аргументами — он вернёт тот "
                 "же результат.")
    lines.append("Если продолжение объективно невозможно, ответь окончательно "
                 "и явно назови конкретную техническую причину и оставшуюся "
                 "неопределённость.")
    lines.append("</research_continuation>")
    return "\n".join(lines)


#: Structural prefix of deterministic research notices appended to an
#: authorial answer (kept as one constant so evaluators can separate the
#: server notice from the bot's own prose).
RESEARCH_NOTE_PREFIX = "Примечание:"
RESEARCH_PARTIAL_NOTE_HEADING = RESEARCH_NOTE_PREFIX + \
    " это частичный результат — "
RESEARCH_NOT_EXECUTED_NOTE_HEADING = RESEARCH_NOTE_PREFIX + \
    " инструментальное исследование не выполнялось — "


def research_partial_note(state) -> str:
    """Готовая честная пометка к частичному результату ('' — не нужна).

    Потребитель (например чекап) добавляет её к ответу модели, когда
    исследование завершилось неполно: отчёт не выдаётся за полный."""
    if not isinstance(state, dict) \
            or str(state.get("status") or "") == RESEARCH_COMPLETE:
        return ""
    gaps = state.get("gaps") or ()
    lines = [RESEARCH_PARTIAL_NOTE_HEADING +
             f"{research_cause_text(state.get('cause'))}."]
    if gaps:
        shown = "; ".join(_gap_line(gap) for gap in gaps[:3])
        if len(gaps) > 3:
            shown += "; и др."
        lines.append(f"Неподтверждено: {shown}.")
    return "\n\n" + " ".join(lines)


def research_not_executed_note(cause: str) -> str:
    """Пометка к отчёту, когда ЗАПРОШЕННОЕ исследование не выполнялось.

    Отличается от ``research_partial_note``: это не частичный результат
    исследования, а его отсутствие (runtime не собран/непригоден). Причина —
    нейтральный машинный код, без ложного «провайдер не принял tools»."""
    return ("\n\n" + RESEARCH_NOT_EXECUTED_NOTE_HEADING +
            f"{research_cause_text(cause)}.")


class ToolLoopResult(str):
    """Финальный текст tool-цикла + телеметрия (ADR-1020-7 §1).

    ЯВЛЯЕТСЯ ``str`` → downstream `str(raw).strip()`,
    `send_chunked_reply`/`remember_bot_reply` работают БЕЗ правок.

    * ``rounds_used`` — сколько LLM-раундов реально израсходовано;
    * ``degraded`` — ответ получен деградацией (не штатный финал);
    * ``reason`` — ``"ok" | "round_limit" | "llm_error"``;
    * ``finalize_mode`` — чем сформирован деградировавший ответ (§G):
      ``""`` (штатный финал), ``"llm"`` (финальный LLM по evidence),
      ``"partial_text"`` (последний текст модели) или честное состояние без
      пользовательского текста: ``"delivered_artifact"`` (инструмент уже
      доставил результат) / ``"no_generative_path"`` (генеративного пути нет;
      P0 corrective owner 2026-11-25 §4 — программный partial удалён);
    * ``tool_trace`` — ``[{"round", "tool", "ok", "out_chars"}, …]``;
    * ``tool_context`` — склеенный текст выводов инструментов (нужен F2 для
      допустимых grounding-якорей: id/даты, полученные ИЗ ТУЛОВ; в логи не
      пишется, R17).
    * ``tool_results`` — A2/ADR-1026-15 D1: out-of-band envelope-журнал
      ``[{round, tool, args_fingerprint, status, data, error_code, error_type,
      truncated, metered, duplicate, attempt, out_chars}, …]`` — структурный
      спутник каждого вызова. НЕ сериализуется в модельный ввод; ключи
      ``tool_trace`` сохранены байт-в-байт (совместимость).
      MCA-11 (ADR-1028-13 D1, K1 ON): статусы канонические
      (``ok/empty/error/timeout/cancelled/denied/delivery_unknown``) +
      аддитивные поля ``category/retryable/duration_ms/usage/
      external_operation_id/evidence_refs/partial``; K1 OFF — прежние
      ключи/статусы байт-в-байт (legacy ``ok/error/skipped``).
    * ``research_state`` — SMART-CORRECTIVE-01 §4: структурное состояние
      исследования (``status`` complete|partial|failed, ``cause``,
      ``continuation`` с ``available``/``next_action``/``options``/``token``,
      ``evidence_refs``, ``gaps``). Только по статусам/кодам/полям
      результатов, без анализа текста модели. Общая семантика: потребитель
      сам решает, продолжать ли (opt-in ``ensure_research_completion``).
    * ``continuation_offers`` — сколько продолжений было предложено в этом
      прогоне (прогресс-гейт, без квоты).
    * ``not_executed_cause`` — ``""`` (исследование реально шло) либо причина,
      по которой оно не выполнялось: ``tools_unavailable`` (провайдер отверг
      режим инструментов на первом раунде) / ``llm_error`` (первый раунд
      прерван технической ошибкой без накопленного evidence). В этих случаях
      ``research_state.status == "not_executed"``: доставленный ответ не
      выдаётся за полную диагностику.

    Атрибуты не сериализуются и не влияют на строковое равенство.
    """

    def __new__(cls, text, *, rounds_used=1, degraded=False, reason="ok",
                tool_trace=None, tool_context=None, tool_results=None,
                sent_body=None, finalize_mode="", research_state=None,
                continuation_offers=0, not_executed_cause=""):
        obj = super().__new__(cls, str(text or ""))
        obj.rounds_used = int(rounds_used)
        obj.degraded = bool(degraded)
        obj.reason = str(reason or "ok")
        obj.finalize_mode = str(finalize_mode or "")
        obj.tool_trace = list(tool_trace) if tool_trace else []
        obj.tool_context = str(tool_context or "")
        obj.tool_results = list(tool_results) if tool_results else []
        obj.research_state = (dict(research_state)
                              if isinstance(research_state, dict) else {})
        obj.continuation_offers = int(continuation_offers or 0)
        obj.not_executed_cause = str(not_executed_cause or "")
        #: UR-F шаг 1 (delivery snapshot, Q1): фактически отправленный body
        #: ФИНАЛЬНОГО ответообразующего раунда (только in-process); None —
        #: доставка не доказана. Дополнительные раунды второй снимок не дают.
        obj.sent_body = sent_body if isinstance(sent_body, dict) else None
        return obj


def _log_degraded(reason: str, rounds_used: int, tool_trace: list,
                  text: str, *, limits=None, finalize_mode: str = "") -> None:
    """R17: только причина/числа/длины/имена тулов — без текстов и аргументов."""
    tools = ",".join(
        sorted({str(entry.get("tool") or "") for entry in tool_trace
                if entry.get("tool")})) or "-"
    logger.warning(
        "[tools] degraded | reason=%s | rounds_used=%d | calls=%d | "
        "budgets_on=%s | tools=%s | partial_chars=%d | finalize=%s",
        reason, int(rounds_used), len(tool_trace or ()),
        (getattr(limits, "budgets_enabled", True) if limits is not None
         else "unknown"), tools, len(text or ""),
        finalize_mode or "-")


def _chain_limits_enabled() -> bool:
    """env-only kill-switch ``TOOL_CHAIN_LIMITS_ENABLED`` (A2; default ON).

    OFF → явная операторская политика объёма (cap/расходы/same-call) НЕ
    применяется. Safety/дедуп/точные отказы от него не зависят, envelope
    остаётся out-of-band. При effective budgets OFF политика не действует
    независимо от этого флага (OFF нельзя вернуть внутренним переключателем)."""
    return bool(getattr(settings, "TOOL_CHAIN_LIMITS_ENABLED", True))


def _int_setting(name: str, default: int = 0) -> int:
    """Явная операторская политика: ``0``/отсутствие = политика не задана."""
    try:
        value = int(getattr(settings, name, default))
    except (TypeError, ValueError):
        return default
    return value if value >= 0 else 0


def _max_total_calls() -> int:
    """``MCA_TOOL_MAX_TOTAL_CALLS`` (0 = политика не задана, cap отсутствует)."""
    return _int_setting("MCA_TOOL_MAX_TOTAL_CALLS")


def _max_metered_calls() -> int:
    """``MCA_TOOL_MAX_METERED_CALLS`` (0 = политика не задана)."""
    return _int_setting("MCA_TOOL_MAX_METERED_CALLS")


def _max_same_call() -> int:
    """``MCA_TOOL_MAX_SAME_CALL`` (0 = политика не задана: дедуп по условиям)."""
    return _int_setting("MCA_TOOL_MAX_SAME_CALL")


def _chain_fuse_seconds() -> float:
    """Аварийный операторский fuse (``MCA_TOOL_CHAIN_TIMEOUT_SECONDS``).

    ``0`` (заводское значение) = fuse не задан: универсального продуктового
    дедлайна исследования нет. ``>0`` — явная техническая страховка
    оператора: проверяется на границах раундов (in-flight не отменяется),
    накопленные результаты сохраняются, причина остановки честная."""
    try:
        value = float(getattr(settings, "MCA_TOOL_CHAIN_TIMEOUT_SECONDS", 0.0)
                      or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return value if value > 0 else 0.0


def _chain_timeout_seconds() -> float:
    """Совместимое имя: секунды аварийного fuse (``0`` = fuse выключен).

    Используется историческими потребителями (история-сегменты, оркестратор);
    это НЕ продуктовый дедлайн исследования."""
    return _chain_fuse_seconds()


@dataclass(frozen=True)
class ChainLimits:
    """Эффективная политика исполнения цепочки (одна точка для всех путей).

    ``budgets_enabled`` — master `flags.budgets_enabled` (effective, chat→
    global→factory); ``kill_switch`` — env ``TOOL_CHAIN_LIMITS_ENABLED``.
    Объёмные потолки применяются только при ``enforce``; fuse — независимая
    техническая страховка оператора (``0`` = нет)."""

    budgets_enabled: bool = True
    kill_switch: bool = True
    max_total_calls: int = 0
    max_metered_calls: int = 0
    max_same_call: int = 0
    fuse_seconds: float = 0.0

    @property
    def enforce(self) -> bool:
        """Применяется ли явная операторская политика объёма."""
        return bool(self.budgets_enabled and self.kill_switch)

    def as_meta(self) -> dict:
        """R17-safe наблюдаемые оси политики (для chain_meta/логов)."""
        return {
            "budgets_enabled": bool(self.budgets_enabled),
            "limits_enforced": bool(self.enforce),
            "max_total_calls": int(self.max_total_calls),
            "max_metered_calls": int(self.max_metered_calls),
            "max_same_call": int(self.max_same_call),
            "fuse_seconds": float(self.fuse_seconds),
        }


def resolve_chain_limits(*, budgets_enabled: bool | None = None) -> ChainLimits:
    """Собрать политику. ``budgets_enabled=None`` — достоверного значения нет
    (вызывающий не резолвил): считаем бюджеты включёнными, но объёмных квот
    нет по заводским значениям ``MCA_TOOL_MAX_*=0``; fuse тоже 0."""
    budgets_on = True if budgets_enabled is None else bool(budgets_enabled)
    return ChainLimits(
        budgets_enabled=budgets_on,
        kill_switch=_chain_limits_enabled(),
        max_total_calls=_max_total_calls(),
        max_metered_calls=_max_metered_calls(),
        max_same_call=_max_same_call(),
        fuse_seconds=_chain_fuse_seconds())


async def _resolve_chain_limits(chat_id: int | None) -> ChainLimits:
    """Effective-политика для конкретного чата (никогда не бросает).

    Единственная точка чтения master-рубильника в tool-loop: ошибка резолва
    не превращается в enforcement — бюджеты считаются выключенными."""
    from services import budget_gate
    try:
        budgets_on = bool(await budget_gate.budgets_enabled(chat_id))
    except Exception:       # pragma: no cover - защитная ветка
        logger.warning("[tools] budget gate resolve failed — enforcement off | "
                       "chat=%s", chat_id, exc_info=True)
        budgets_on = False
    return resolve_chain_limits(budgets_enabled=budgets_on)


def _reuse_reason(name: str, fp: str, *, same_calls: dict,
                  last_by_fp: dict, last_info_by_fp: dict,
                  limits: ChainLimits, guard_on: bool = True) -> str:
    """Причина НЕ диспетчить повтор ('' = исполняем).

    * ``side_effect`` — неидемпотентная операция уже дала ok/delivery_unknown:
      слепой повтор запрещён (safety/idempotency, не бюджет; K2-gated);
    * ``same_call`` — явная операторская политика ``MCA_TOOL_MAX_SAME_CALL>0``
      при budgets ON;
    * ``terminal_repeat`` — та же операция уже вернула терминальный
      (``retryable=false``) отказ: повтор без изменения условий запрещён;
    * ``retry_exhausted`` — retryable-отказ повторился
      ``MCA_TOOL_TRANSIENT_RETRIES_MAX`` раз: дальше без изменения условий
      повтор бессмысленен (политика ретраев, а не квота объёма).
    """
    info = last_info_by_fp.get(fp)
    if not isinstance(info, dict):
        return ""
    attempts = int(same_calls.get(fp, 0) or 0)
    if limits.enforce and limits.max_same_call > 0 \
            and attempts >= limits.max_same_call:
        return "same_call"
    status = str(info.get("status") or "")
    if not info.get("retryable"):
        if (guard_on and not tool_result.is_idempotent(name)
                and status in (tool_result.STATUS_OK,
                               tool_result.STATUS_DELIVERY_UNKNOWN)):
            return "side_effect"
        return "terminal_repeat"
    if attempts >= tool_result.transient_retries_max() + 1:
        return "retry_exhausted"
    return ""


def _volume_skip(limits: ChainLimits, *, total_calls: int, cost_calls: int,
                 cost_limited: bool) -> tuple[str, str, int | None]:
    """Явная операторская политика объёма (только при ``limits.enforce``).

    → ``(reason, limit_kind, limit_value)``; пустая причина = не ограничено."""
    if not limits.enforce:
        return "", "", None
    if limits.max_total_calls and total_calls >= limits.max_total_calls:
        return (CHAIN_CALL_LIMIT_REASON, "tool_calls", total_calls)
    if (cost_limited and limits.max_metered_calls
            and cost_calls >= limits.max_metered_calls):
        return (CHAIN_COST_LIMIT_REASON, "tool_metered_calls", cost_calls)
    return "", "", None


def _denied_result_content(name: str, reason: str, limit: dict | None) -> str:
    """Модельно-видимый структурный отказ (валидная последовательность + смысл).

    JSON-конверт распознаётся существующим ``tool_result.classify_output``
    (``status:denied`` → канонический статус ``denied``); модель видит
    честную причину вместо потерянного ``tool_call_id``."""
    payload: dict = {
        "status": "denied",
        "tool": str(name or ""),
        "reason": str(reason or "denied"),
        "note": "вызов не исполнен: ограничение политики исполнения",
    }
    if isinstance(limit, dict) and limit:
        payload["limit"] = limit
    return json.dumps(payload, ensure_ascii=False)


# ── SMART-EXECUTION-RELIABILITY-01 §G: маршрут/финализация ──────────────────

def _url_host(value) -> str:
    """hostname из структурного URL-поля (никогда не бросает)."""
    try:
        return (urlsplit(str(value or "")).hostname or "").strip().lower()
    except Exception:       # pragma: no cover - защитная ветка
        return ""


def _route_host_from_info(info) -> str:
    """Маршрут из структурного payload результата (host → url/verified_url → provider)."""
    data = info.get("data") if isinstance(info, dict) else None
    if not isinstance(data, dict):
        return ""
    host = str(data.get("host") or "").strip().lower()
    if host:
        return host
    host = _url_host(data.get("url")) or _url_host(data.get("verified_url"))
    if host:
        return host
    return str(data.get("provider") or "").strip().lower()


def _route_key(name: str, *, info=None, arguments=None) -> str:
    """Идентичность МАРШРУТА вызова: ``tool|host`` ('' — маршрут неизвестен).

    Host берётся из структурного результата, иначе из аргумента ``url``;
    для инструментов с единственным провайдером маршрут = сам инструмент
    (payload-поле ``provider`` не создаёт второй идентичности: запись и
    подавление обязаны сойтись). Неизвестный маршрут НЕ подавляется (иначе
    можно заблокировать альтернативный источник, например локальный snapshot
    после GitHub-сбоя)."""
    key = str(name or "")
    if key in ROUTE_SINGLE_PROVIDER_TOOLS:
        return f"{key}|-"
    host = _route_host_from_info(info)
    if not host and isinstance(arguments, dict):
        host = _url_host(arguments.get("url"))
    return f"{key}|{host}" if host else ""


def _terminal_route_of(name: str, info) -> str:
    """Маршрут терминально недоступен по СТРУКТУРНОМУ коду ('' = нет).

    Ошибка ресурса (`source_missing`/`not_found`/`invalid_url`) маршрут не
    закрывает: другой путь на том же хосте может быть доступен.
    ``retryable=true`` (провайдер временно недоступен) маршрут НЕ закрывает:
    транзиентный отказ повторяется в пределах политики ретраев (§G5)."""
    if not isinstance(info, dict):
        return ""
    if info.get("retryable"):
        return ""
    status = str(info.get("status") or "")
    if status not in (tool_result.STATUS_ERROR, tool_result.STATUS_TIMEOUT,
                      tool_result.STATUS_DENIED):
        return ""
    code = str(info.get("error_code") or "").strip()
    if code not in ROUTE_TERMINAL_CODES:
        return ""
    if code in TOOL_SCOPED_TERMINAL_CODES:
        return f"{name}|-"
    return _route_key(name, info=info)


def _route_terminal_content(name: str, route: str, code: str) -> str:
    """Модельно-видимый отказ «маршрут уже недоступен» (id не теряется)."""
    return json.dumps({
        "status": "denied",
        "tool": str(name or ""),
        "reason": ROUTE_TERMINAL_REASON,
        "route": str(route or ""),
        "code": str(code or ""),
        "note": ("этот маршрут уже вернул терминальный инфраструктурный отказ; "
                 "повтор без изменения условий не выполняется. Используй "
                 "альтернативный источник, если он доступен, иначе опирайся "
                 "на уже собранные данные."),
    }, ensure_ascii=False)


def _route_suppression(name: str, arguments, terminal_routes) -> tuple[str, str]:
    """``(route, code)`` если маршрут уже терминально недоступен, иначе ``("", "")``.

    Идентичные аргументы обрабатываются дедупом ``_reuse_reason``; здесь —
    ДРУГИЕ аргументы к тому же структурно недоступному маршруту. Для
    tool-scoped кодов (`disabled`/`unknown_tool`/`provider_unconfigured`)
    проверяется ключ инструмента целиком."""
    if not isinstance(terminal_routes, dict):
        return "", ""
    tool_route = f"{name}|-"
    if tool_route in terminal_routes:
        return tool_route, str(terminal_routes.get(tool_route) or "")
    route = _route_key(name, arguments=arguments)
    if route and route in terminal_routes:
        return route, str(terminal_routes.get(route) or "")
    return "", ""



def _evidence_inventory(tool_results, outputs) -> list[dict]:
    """Структурный инвентарь evidence прогона для финальной фазы.

    Собирается ИЗ envelope-журнала (статусы/коды/provenance) и параллельного
    списка фактических выводов инструментов (тот же порядок записи)."""
    results = list(tool_results or ())
    texts = list(outputs or ())
    items: list[dict] = []
    for index, env in enumerate(results):
        if not isinstance(env, dict):
            continue
        # §G3: журнал прогона важнее выравнивания — envelope без текста
        # (например отказ политики) не выпадает из финальной инвентаризации.
        text = str(texts[index] or "") if index < len(texts) else ""
        data = env.get("data") if isinstance(env.get("data"), dict) else {}
        provenance: dict = {}
        for key in _PARTIAL_PROVENANCE_KEYS:
            value = data.get(key)
            if value not in (None, "", [], {}):
                provenance[key] = value
        items.append({
            "tool": str(env.get("tool") or ""),
            "status": str(env.get("status") or ""),
            "error_code": str(env.get("error_code") or ""),
            "retryable": bool(env.get("retryable")),
            "partial": bool(env.get("partial")),
            "duplicate": bool(env.get("duplicate")),
            "attempt": int(env.get("attempt") or 0),
            "evidence_refs": [str(ref) for ref in
                              (env.get("evidence_refs") or ())],
            "provenance": provenance,
            "data": data,
            "output": text,
            "out_chars": int(env.get("out_chars") or len(text)),
        })
    return items


def _usable_evidence(items) -> list[dict]:
    """Результаты с данными: ok/empty либо явная частичность."""
    return [item for item in (items or ())
            if item.get("status") in (tool_result.STATUS_OK,
                                      tool_result.STATUS_EMPTY)
            or item.get("partial")]


def _failed_evidence(items) -> list[dict]:
    """Структурные отказы (ошибки/таймауты/отказы policy/пустые без partial)."""
    usable_ids = {id(item) for item in _usable_evidence(items)}
    return [item for item in (items or ()) if id(item) not in usable_ids]


def _failure_lines(items) -> list[str]:
    """Компактные строки отказов (tool + структурный код/статус)."""
    lines: list[str] = []
    seen: set = set()
    for item in items or ():
        key = (item.get("tool"), item.get("status"), item.get("error_code"))
        if key in seen:
            continue
        seen.add(key)
        code = str(item.get("error_code") or item.get("status") or "error")
        suffix = ", повторно" if item.get("duplicate") else ""
        lines.append(f"- {item.get('tool') or 'tool'}: {code}{suffix}")
    return lines


def _unchecked_text(items, stop_reason: str) -> str:
    """Непроверенные области по структурным отказам + причина остановки."""
    failed = _failed_evidence(items)
    if failed:
        names = sorted({str(item.get("tool") or "tool")
                        for item in failed})
        return ("не получены данные от: " + ", ".join(names)
                + f"; исследование остановлено: {_stop_reason_text(stop_reason)}")
    return ("явных отказов источников нет; полнота ограничена причиной "
            f"остановки: {_stop_reason_text(stop_reason)}")


def _finalize_directive(stop_reason: str, items) -> str:
    """User-сообщение финальной фазы: инструкция + структурный контекст."""
    usable = _usable_evidence(items)
    failed = _failed_evidence(items)
    lines = [TOOL_FINALIZE_PROMPT, "", "<finalize_context>",
             f"Причина остановки исследования: "
             f"{_stop_reason_text(stop_reason)} ({stop_reason}).",
             f"Результатов с данными: {len(usable)}; "
             f"отказов/пустых: {len(failed)}."]
    if failed:
        lines.append("Отказавшие источники/инструменты:")
        lines.extend(_failure_lines(failed))
    lines.append("Непроверенные области: " + _unchecked_text(items, stop_reason))
    lines.append("</finalize_context>")
    return "\n".join(lines)


def failure_state(stop_reason: str, items=None, *, finalize_error: str = "",
                  delivered: bool = False) -> dict:
    """Структурное состояние незавершённого хода — БЕЗ пользовательского текста.

    P0 corrective (owner 2026-11-25, §4): внутренние технические данные
    (коды, статусы, причины, счётчики) остаются доступными диагностике,
    инспектору и админ-механизмам, но больше не превращаются в готовый
    разговорный ответ. Публикуемый текст формирует модель; когда генеративный
    путь недоступен, ход честно помечается этим состоянием.

    ``delivered`` — инструмент уже доставил пользователю результат в этом
    ходе (артефакт и есть ответ, повторная доставка/текст не нужны).
    Никогда не бросает."""
    usable = _usable_evidence(items)
    failed = _failed_evidence(items)
    return {
        "status": "delivered_artifact" if delivered else "no_generative_path",
        "stop_reason": str(stop_reason or ""),
        "stop_reason_text": _stop_reason_text(stop_reason),
        "finalize_error": str(finalize_error or ""),
        "usable": len(usable),
        "failed": len(failed),
        "calls": len(list(items or ())),
        "failed_tools": sorted({str(item.get("tool") or "")
                                for item in failed if item.get("tool")}),
    }


def _supports_kwarg(callable_obj, name: str) -> bool:
    """Принимает ли callable kwarg (или ``**kwargs``). Тест-двойники — узкие."""
    try:
        import inspect
        parameters = inspect.signature(callable_obj).parameters
    except (TypeError, ValueError):      # pragma: no cover - защитная ветка
        return False
    if name in parameters:
        return True
    return any(p.kind is p.VAR_KEYWORD for p in parameters.values())


async def _finalize_from_evidence(llm, payload_messages, *, stop_reason,
                                  items, temperature, chat_id, module,
                                  correlation_id, fallback_payload_adapter,
                                  max_output_tokens,
                                  role: str | None = None,
                                  profiles_override=None) -> tuple[str, str]:
    """Финальный LLM-вызов по накопленным данным (существующий Writer-путь).

    → ``(text, error)``: пустой ``text`` = вызов недоступен/пуст — вызывающий
    оставляет честное состояние без пользовательского текста. Инструменты не
    передаются."""
    messages = copy.deepcopy(payload_messages)
    messages.append({"role": "user",
                     "content": _finalize_directive(stop_reason, items)})
    extra = {}
    if profiles_override and _supports_kwarg(llm.generate, "profiles_override"):
        extra["profiles_override"] = tuple(profiles_override)
    try:
        raw = await llm.generate(
            messages, temperature=temperature, chat_id=chat_id,
            module=module, step=FINALIZE_STEP, correlation_id=correlation_id,
            fallback_payload_adapter=fallback_payload_adapter,
            max_output_tokens=max_output_tokens, role=role, **extra)
    except NoApiKeyForChat as exc:
        logger.warning("[tools] finalize llm unavailable | reason=%s | "
                       "error=%s", stop_reason, type(exc).__name__)
        return "", type(exc).__name__
    except Exception as exc:        # LLMError/транспорт/двойник без Writer
        logger.warning("[tools] finalize llm failed | reason=%s | error=%s",
                       stop_reason, type(exc).__name__)
        return "", type(exc).__name__
    text = strip_reasoning_tags(str(raw or "")).strip()
    if not text:
        logger.warning("[tools] finalize llm empty | reason=%s", stop_reason)
        return "", "empty"
    return text, ""



# ── MCA-23 фаза 2 (§17/§38): нормализация и исполнение плана ────────────────

def _plan_announced_tools(tools) -> set:
    """Имена инструментов, АНОНСИРОВАННЫХ LLM (runtime candidate set).

    Из схем active_tools (``{"function": {"name": ...}}``); мусор молча
    пропускается. Никогда не бросает."""
    names: set = set()
    for schema in tools or []:
        try:
            name = str(((schema or {}).get("function") or {}).get("name") or "")
        except Exception:
            continue
        if name:
            names.add(name)
    return names


def _normalize_plan_bind(raw_bind) -> dict:
    """AR-C2: нормализовать ``{arg_path: {from_step, output, type?}}``.

    Мягко: невалидная запись сохраняется с пустыми полями, чтобы исполнитель
    сообщил причину и НЕ диспетчил шаг — «тихого drop» и пустого аргумента
    нет. Сам план не исполняется здесь.
    """
    if not isinstance(raw_bind, Mapping):
        return {}
    result: dict = {}
    for path, spec in raw_bind.items():
        key = str(path or "").strip()
        if not key:
            continue
        if isinstance(spec, Mapping):
            result[key] = {
                "from_step": str(spec.get("from_step") or "").strip(),
                "output": str(spec.get("output") or "").strip(),
                "type": str(spec.get("type") or "").strip(),
            }
        else:
            result[key] = {"from_step": "", "output": "", "type": ""}
    return result


def normalize_tool_plan(raw_plan, *, announced=None) -> list:
    """Валидация плана (§38; никогда не бросает).

    * шаг = dict с непустым ``tool``; неизвестный/неанонсированный tool →
      шаг ВЫБРАСЫВАЕТСЯ (не исполняется);
    * ``arguments`` — dict (иначе {});
    * ``depends_on`` — только id валидных шагов (неизвестные отбрасываются);
    * ``failure_policy`` — ``required`` | ``optional`` (иное → ``optional``);
    * ``bind`` (AR-C2) — ``{arg_path: {from_step, output, type?}}``; записи
      нормализуются, но НЕ применяются (применение — при исполнении);
    * SMART-EXECUTION-RELIABILITY-01 §B1: нормализованный план НЕ обрезается
      по числу шагов (прежний ``PLAN_MAX_STEPS=6`` удалён); каждый валидный
      шаг исполняется, объём ограничивает явная политика при budgets ON."""
    if not isinstance(raw_plan, (list, tuple)):
        return []
    seen: set = set()
    steps: list = []
    for item in list(raw_plan):
        if not isinstance(item, dict):
            continue
        tool = str(item.get("tool") or "").strip()
        if not tool:
            continue
        if announced is not None and tool not in announced:
            continue
        step_id = str(item.get("step_id") or "").strip() or f"step_{len(steps) + 1}"
        if step_id in seen:
            continue
        seen.add(step_id)
        arguments = item.get("arguments")
        if not isinstance(arguments, dict):
            arguments = {}
        policy = str(item.get("failure_policy") or "").strip().lower()
        if policy not in ("required", "optional"):
            policy = "optional"
        raw_deps = item.get("depends_on")
        deps = ([str(d).strip() for d in raw_deps]
                if isinstance(raw_deps, (list, tuple)) else [])
        steps.append({"step_id": step_id, "tool": tool,
                      "arguments": dict(arguments),
                      "depends_on": deps, "failure_policy": policy,
                      "bind": _normalize_plan_bind(item.get("bind"))})
    valid_ids = {s["step_id"] for s in steps}
    for step in steps:
        step["depends_on"] = [d for d in step["depends_on"]
                              if d and d in valid_ids]
    return steps


# ── AR-C2 (PLAN-BINDING): типизированные зависимости шага ────────────────────
#: Исполнитель кладёт id текущего шага на ctx перед dispatch: производитель
#: (handler/тест-стаб) читает его, чтобы опубликовать TypedOutputs шага.
CURRENT_PLAN_STEP_ATTR = "current_plan_step"
#: Причина «зависимый шаг снят из-за required-провала предка» (текст
#: limitation; не входит в закрытый набор REASON_CODES AR-C1).
REASON_REQUIRED_DEPENDENCY = "required_dependency"


def _step_bind_map(step) -> dict:
    bind = step.get("bind") if isinstance(step, dict) else None
    return bind if isinstance(bind, dict) else {}


def _step_input_deps(step, valid_ids) -> list:
    """Входы шага: ordering (``depends_on``) + data (``bind.from_step``).

    Учитываются только известные id: неизвестный ``from_step`` не меняет
    топологию и получает ``invalid_dependency`` при исполнении, а не тихо
    превращает шаг в участника цикла.
    """
    deps: list = []
    for dep in step.get("depends_on") or ():
        if dep in valid_ids and dep not in deps:
            deps.append(dep)
    for spec in _step_bind_map(step).values():
        if not isinstance(spec, Mapping):
            continue
        dep = str(spec.get("from_step") or "").strip()
        if dep in valid_ids and dep not in deps:
            deps.append(dep)
    return deps


def _topo_order(steps: list) -> list:
    """Топологический порядок (Kahn): родители раньше детей; участники
    цикла отбрасываются (bounded, детерминированно по порядку плана).

    AR-C2: рёбра данных (``bind.from_step``) — тоже зависимости порядка."""
    remaining = list(steps)
    ordered: list = []
    done: set = set()
    valid_ids = {str(s.get("step_id")) for s in steps
                 if isinstance(s, dict)}
    while remaining:
        progressed = False
        for step in list(remaining):
            if all(dep in done for dep in _step_input_deps(step, valid_ids)):
                ordered.append(step)
                done.add(step["step_id"])
                remaining.remove(step)
                progressed = True
        if not progressed:      # цикл → зависшие шаги не исполняются
            break
    return ordered


def _split_arg_path(path) -> list:
    """Путь атрибута → сегменты (``target.message_id``, ``a[0].b``)."""
    text = str(path or "").strip().replace("[", ".").replace("]", ".")
    return [part for part in text.split(".") if part]


def _set_arg(arguments: dict, path, value) -> bool:
    """Установить значение по пути; ``False`` — путь пуст/неприменим."""
    parts = _split_arg_path(path)
    if not parts or not isinstance(arguments, dict):
        return False
    node = arguments
    for part in parts[:-1]:
        nxt = node.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            node[part] = nxt
        node = nxt
    node[parts[-1]] = value
    return True


def _plan_chat_id(ctx) -> int | None:
    try:
        cid = getattr(ctx, "chat_id", None)
        return int(cid) if isinstance(cid, int) and not isinstance(cid, bool) \
            else None
    except Exception:      # pragma: no cover - защитная ветка
        return None


def _expected_bind_kind(want_type: str, output_kind: str) -> str:
    """Нормализовать ``type`` записи bind (алиасы str/string → text)."""
    text = str(want_type or "").strip().lower()
    if text in ("", output_kind):
        return output_kind
    if text in ("str", "string", "text"):
        return action_runtime.OUTPUT_TEXT
    return text


def _resolve_step_bind(step, *, outputs_by_step, step_ids,
                       chat_id) -> tuple[str, "dict | None"]:
    """Разрешить ``bind`` шага из типизированных выходов предков.

    → ``("", arguments)`` либо ``(reason_code, None)``. При любой ошибке шаг
    НЕ исполняется: пустой аргумент не подставляется. Ссылочные выходы
    кладутся в аргумент непрозрачным токеном (``encode_ref_token``), текст —
    строкой.
    """
    bind = _step_bind_map(step)
    arguments = dict(step.get("arguments") or {})
    if not bind:
        return "", arguments
    denial = action_runtime.validate_bind_map(bind)
    if not denial.get("allowed"):
        return action_runtime.REASON_INVALID_DEPENDENCY, None
    step_id = str(step.get("step_id") or "")
    for path, spec in bind.items():
        if not isinstance(spec, Mapping):
            return action_runtime.REASON_INVALID_DEPENDENCY, None
        from_step = str(spec.get("from_step") or "").strip()
        if not from_step or from_step not in step_ids:
            return action_runtime.REASON_INVALID_DEPENDENCY, None
        if from_step == step_id:
            return action_runtime.REASON_CYCLE, None
        output_kind = str(spec.get("output") or "").strip()
        if output_kind not in action_runtime.OUTPUT_KINDS:
            return action_runtime.REASON_TYPE_MISMATCH, None
        if _expected_bind_kind(str(spec.get("type") or ""), output_kind) \
                != output_kind:
            return action_runtime.REASON_TYPE_MISMATCH, None
        selector_index = spec.get("index")
        selector_ref_id = spec.get("ref_id")
        want_all = bool(spec.get("all") is True)
        if want_all:
            reason, values = action_runtime.resolve_outputs(
                outputs_by_step.get(from_step), output_kind,
                chat_id=chat_id, allow_text=True,
                index=selector_index, ref_id=selector_ref_id)
        else:
            reason, value = action_runtime.resolve_output(
                outputs_by_step.get(from_step), output_kind,
                chat_id=chat_id, allow_text=True,
                index=selector_index, ref_id=selector_ref_id)
            values = () if reason else (value,)
        if reason:
            return reason, None
        encoded: list = []
        for value in values:
            if value is None or (isinstance(value, str) and not value):
                return action_runtime.REASON_MISSING_OUTPUT, None
            if isinstance(value, action_runtime.TypedRef):
                value = action_runtime.encode_ref_token(value)
            encoded.append(value)
        if not encoded:
            return action_runtime.REASON_MISSING_OUTPUT, None
        resolved_value = encoded if want_all else encoded[0]
        if not _set_arg(arguments, path, resolved_value):
            return action_runtime.REASON_INVALID_DEPENDENCY, None
    return "", arguments


def _emit_bind_provenance(*, ctx, correlation_id, chat_id, step, tool,
                          outputs_by_step, chat_id_scope) -> None:
    """AR-C6: аддитивно опубликовать resolved bind-входы (fail-open).

    Для каждого ``bind``-пути: фактический source step, вид выхода, тип,
    ref kind/id/producer/origin. Только коды/id; значение (текст/URL) не
    передаётся. Ошибка/недоступность → молча пропуск (исполнение уже решено).
    """
    try:
        bind = _step_bind_map(step)
        if not bind:
            return
        step_id = str(step.get("step_id") or "")
        for path, spec in bind.items():
            if not isinstance(spec, Mapping):
                continue
            from_step = str(spec.get("from_step") or "").strip()
            output_kind = str(spec.get("output") or "").strip()
            declared_type = str(spec.get("type") or "").strip()
            reason, value = action_runtime.resolve_output(
                outputs_by_step.get(from_step), output_kind,
                chat_id=chat_id_scope, allow_text=True,
                index=spec.get("index"), ref_id=spec.get("ref_id"))
            if reason:
                continue
            ref_kind = ref_id = producer = origin = ""
            if isinstance(value, action_runtime.TypedRef):
                ref_kind = str(value.kind)
                ref_id = str(value.ref_id)
                producer = str(value.producer or "")
                origin = str(value.origin or "")
            emit_agentic_event(
                ACTION_BOUND, run_id=correlation_id, chat_id=chat_id,
                step=str(step_id), tool=str(tool),
                arg=action_runtime.normalize_bind_path(path),
                from_step=from_step, output=output_kind,
                type=(declared_type or output_kind),
                ref_kind=ref_kind, ref_id=ref_id, producer=producer,
                origin=origin)
    except Exception:      # pragma: no cover - наблюдаемость не рвёт план
        return


def media_delivered(result) -> bool:
    """§18-I: в envelopes прогона есть УСПЕШНЫЙ media-инструмент.

    Принимает ``ToolLoopResult``-подобный объект ИЛИ сам журнал envelopes
    (внутренний degraded-путь хранит список): статус — только канонический
    ``ok`` (тул сам доставил файл пользователю). Никогда не бросает; без
    envelopes/атрибута → False."""
    if isinstance(result, (list, tuple)):
        envelopes = list(result)
    else:
        try:
            envelopes = getattr(result, "tool_results", None) or []
        except Exception:
            return False
    for env in envelopes:
        try:
            if (str(env.get("tool") or "") in MEDIA_DELIVERY_TOOLS
                    and str(env.get("status") or "") == "ok"):
                return True
        except Exception:
            continue
    return False


def _render_plan_block(parts: list, limitations: list) -> str:
    """Модельно-видимый блок результатов плана (§17 synthesis; в логи не
    пишется). limitations — честные пометки о несостоявшихся шагах (§19)."""
    lines = ["<tool_plan_results>"]
    lines.extend(parts)
    if limitations:
        lines.append("ОГРАНИЧЕНИЯ: " + "; ".join(limitations)
                     + ". Недостающие данные НЕ выдумывай — ответь честно, "
                       "что эта часть недоступна.")
    lines.append("</tool_plan_results>")
    return "\n\n".join(lines)


def _append_plan_block(payload_messages: list, block: str) -> None:
    """Аддитивный user-блок (прецедент <dig_result>/<image_result>) — в
    ПОСЛЕДНЕЕ user-сообщение; если его нет/контент не str — отдельным
    user-сообщением. Мутирует только локальную копию payload (вход не
    меняется)."""
    for index in range(len(payload_messages) - 1, -1, -1):
        message = payload_messages[index]
        try:
            if message.get("role") == "user" \
                    and isinstance(message.get("content"), str):
                message["content"] = message["content"].rstrip() \
                    + "\n\n" + block
                return
        except Exception:
            break
    payload_messages.append({"role": "user", "content": block})


# ── MCA-11 (ADR-1028-13 D2): env-only числа политики (см. resolve_chain_limits).
# Заводские значения `MCA_TOOL_MAX_*=0` = политика не задана; enforcement —
# только при effective budgets ON (SMART-EXECUTION-RELIABILITY-01 §A/B).
def _contract_on() -> bool:
    """K1 ``MCA_TOOL_RESULT_ENABLED``: канонический envelope либо legacy."""
    return tool_result.enabled()


def _guard_on() -> bool:
    """K2 ``MCA_TOOL_DELIVERY_GUARD_ENABLED`` (вместе с K1 — контракт)."""
    return _contract_on() and tool_result.delivery_guard_enabled()


def _classify(name: str, output, signal: dict | None = None) -> dict:
    """Деривация ToolResult: K1 ON → каноническая; OFF → legacy байт-в-байт."""
    if _contract_on():
        return tool_result.classify_output(name, output, signal=signal)
    return _classify_output(name, output)


def _envelope(round_index: int, name: str, fingerprint: str, info: dict, *,
              metered: bool, duplicate: bool, attempt: int, out_chars: int,
              duration_ms: int = 0) -> dict:
    """Envelope-запись: K1 ON → канонические ключи; OFF → legacy байт-в-байт."""
    if _contract_on():
        return tool_result.make_envelope(
            round_index, name, fingerprint, info, metered=metered,
            duplicate=duplicate, attempt=attempt, out_chars=out_chars,
            duration_ms=duration_ms)
    return _make_envelope(round_index, name, fingerprint, info,
                          metered=metered, duplicate=duplicate,
                          attempt=attempt, out_chars=out_chars)


def _args_fingerprint(name: str, arguments) -> str:
    """R17-safe отпечаток вызова = имя + канонические аргументы.

    ``json.dumps(sort_keys=True)`` — канон сравнения одинаковых вызовов
    (ADR-1026-15 D3). Возвращается короткий хэш: аргументы в открытом виде
    никогда не логируются/не хранятся в envelope."""
    try:
        canon = json.dumps(arguments, sort_keys=True, ensure_ascii=False,
                           default=str)
    except Exception:
        canon = repr(type(arguments).__name__)
    return hashlib.sha256(f"{name}\x00{canon}".encode("utf-8")).hexdigest()[:16]


def _classify_output(name: str, output) -> dict:
    """Структурная классификация модельно-видимого вывода (ADR-1026-15 D1/D2).

    Модельно-видимый ``output`` НЕ меняется; возвращаются производные поля
    envelope: ``status`` (ok/error), ``error_code``/``error_type``, ``data``
    (структурный JSON-payload, если вывод — JSON-объект), ``truncated``.
    Ничего не бросает."""
    text = str(output or "")
    info = {"status": "ok", "error_code": "", "error_type": "",
            "data": None, "truncated": False}
    stripped = text.strip()
    if stripped.startswith("{"):
        try:
            payload = json.loads(stripped)
        except Exception:
            payload = None
        if isinstance(payload, dict):
            info["data"] = payload
            if payload.get("truncated"):
                info["truncated"] = True
            pstatus = str(payload.get("status") or "").strip().lower()
            if pstatus == "error":
                info["status"] = "error"
                reason = str(payload.get("error") or payload.get("reason")
                             or "tool_error")
                info["error_code"] = reason[:64]
                info["error_type"] = reason[:120]
            elif pstatus == "not_found":
                info["error_code"] = "not_found"
    if info["status"] == "ok" and text.startswith("ОШИБКА"):
        info["status"] = "error"
        if "неизвестный инструмент" in text:
            info["error_code"] = "unknown_tool"
        elif "timeout" in text.lower():
            info["error_code"] = "timeout"
        else:
            info["error_code"] = "tool_error"
        match = re.match(r"ОШИБКА[^:]*:\s*(.+)$", stripped)
        info["error_type"] = (match.group(1).strip() if match else "error")[:120]
    if not info["truncated"] and stripped.endswith("…"):
        info["truncated"] = True
    return info


def _record(ctx, tool_results: list, envelope: dict,
            tool_call_id: str | None = None) -> None:
    """Записать envelope в журнал прогона (локальный + ``ctx.tool_results``).

    ``ctx`` может быть произвольным объектом (тесты передают MagicMock/object)
    → запись в контекст best-effort, сбой не роняет цикл.
    SMART-EXECUTION-RELIABILITY-01 §B1: в КАНОНИЧЕСКИЙ envelope добавляется
    исходный ``tool_call_id`` — структурный результат каждого запрошенного
    вызова однозначно сопоставим с провайдерским сообщением (K1 OFF —
    legacy-набор ключей байт-в-байт, без аддитивного поля)."""
    if (tool_call_id and isinstance(envelope, dict)
            and tool_result.enabled()):
        envelope["tool_call_id"] = str(tool_call_id)
    tool_results.append(envelope)
    try:
        bucket = getattr(ctx, "tool_results", None)
        if isinstance(bucket, list):
            bucket.append(envelope)
    except Exception:
        pass


def _make_envelope(round_index: int, name: str, fingerprint: str, info: dict,
                   *, metered: bool, duplicate: bool, attempt: int,
                   out_chars: int) -> dict:
    """Envelope-запись вызова (ADR-1026-15 D1): out-of-band, R17-safe.

    ``data`` — структурный результат (JSON-payload), если применимо;
    ``args_fingerprint`` — короткий хэш, без сырых аргументов."""
    return {
        "round": int(round_index) + 1,
        "tool": str(name),
        "args_fingerprint": str(fingerprint),
        "status": str(info.get("status") or "ok"),
        "data": info.get("data"),
        "error_code": str(info.get("error_code") or ""),
        "error_type": str(info.get("error_type") or ""),
        "truncated": bool(info.get("truncated")),
        "metered": bool(metered),
        "duplicate": bool(duplicate),
        "attempt": int(attempt),
        "out_chars": int(out_chars),
    }


async def chat_with_tools(llm, messages: list[dict], *,
                          tools: list[dict], router, ctx,
                          temperature: float | None = None,
                          chat_id: int | None = None,
                          module: str | None = None,
                          correlation_id: str | None = None,
                          fallback_payload_adapter=None,
                          max_output_tokens: int | None = None,
                          tool_plan: list[dict] | None = None,
                          ensure_research_completion: bool = False,
                          role: str | None = None,
                          profiles_override=None
                          ) -> "ToolLoopResult":
    """→ ``ToolLoopResult`` (str) — финальный текст + телеметрия.

    Единая политика исполнения (SMART-EXECUTION-RELIABILITY-01 §B): все
    корректно запрошенные вызовы исполняются и получают структурный
    результат; фиксированных пределов раундов/вызовов/«платных» нет.
    Завершение: финальный ответ модели; ``no_progress`` (два раунда подряд
    без единого нового исполнения); подтверждённый технический отказ;
    отмена; явная операторская политика при effective
    ``flags.budgets_enabled=true`` (``MCA_TOOL_MAX_*``); аварийный fuse
    (``MCA_TOOL_CHAIN_TIMEOUT_SECONDS>0``). Деградация возвращает последний
    авторский текст модели либо пустой ответ с честным состоянием
    (``degraded=True``), НЕ
    исключение (ADR-1020-7 §1). Провайдер-reject на 1-м раунде —
    plain-фолбэк без tools (FR-15); ``NoApiKeyForChat`` — проброс; пустой
    финал БЕЗ evidence — прежний ``LLMBadResponseError`` (FR-14/65.1), а с
    накопленными результатами — деградация ``empty_final``.

    S1/S2/S3 (SMART P0 checkup): ``LLMError`` классифицируется по
    существующим классам/``cause_class``/``status``, а не по факту «первый
    раунд». Детерминированный 4xx режима инструментов (400/404/422) —
    прежний plain-фолбэк с ``not_executed_cause=tools_unavailable``;
    транзиентный отказ при неполном исследовании и новых данных продолжает
    цикл той же ``_continuation_directive`` (сигнатура/прогресс, без
    фиксированного лимита), при evidence на первом раунде — финализация по
    данным; повторных transport-ретраев и повторного исполнения side
    effects здесь нет.

    A2 (ADR-1026-15 D1/D3): на каждый вызов строится out-of-band envelope
    (``tool_results`` + ``ctx.tool_results``); модельно-видимый канал
    (``role:"tool"`` / ``tool_context``) не меняется (гибрид D1).
    ``metered``/``usage`` — наблюдательные оси, enforcement — отдельно.

    SMART-EXECUTION-RELIABILITY-01 §G: остановка исследования до финального
    ответа (no_progress/llm_error/fuse/явная политика) не возвращает
    последний промежуточный текст при наличии данных. Ответ формирует
    финальная фаза: существующий LLM-клиент (``generate``, без tools) по
    накопленным результатам; недоступен — последний авторский текст модели
    либо честное состояние без текста (P0 corrective owner 2026-11-25 §4:
    программный «частичный отчёт» не публикуется). Штатный финальный ответ
    модели повторного вызова не делает. ``ToolLoopResult.finalize_mode``
    сообщает, чем сформирован деградировавший ответ.

    ASAP-3.2 (ADR-1028-5 D10, §44): ``fallback_payload_adapter`` — тот же
    контракт, что у ``generate()``/``generate_chat()``; прокидывается в
    КАЖДЫЙ вызов цикла (Stage-1 и tool-раунды) и в FR-15 plain-фолбэк —
    фоллбэк на меньшую модель НЕ получает payload, собранный под большее
    primary-окно (tool schemas учитываются адаптером, §45).

    MCA-23 фаза 2 (§Model slots): ``max_output_tokens`` — модельный слот
    длины (longform-планы); None → ключ ``max_tokens`` в payload НЕ
    добавляется (байт-паритет прежних tool-вызовов). Прокидывается в каждый
    вызов цикла и в FR-15 plain-фолбэк; ключ переживает recompose.

    MCA-23 фаза 2 (§17): ``tool_plan`` — ЯВНЫЙ мульти-шаговый план
    (ResponsePlanner, services/response_extent). None/пустой → обычный
    model-driven путь. Непустой план: ВСЕ валидные шаги исполняются ДО
    модельных раундов в топологическом порядке через существующий
    ``router.dispatch`` (ToolResult envelope); результаты — одним аддитивным
    user-блоком ``<tool_plan_results>`` в Stage-1 (синтез + limitations);
    failure_policy=optional → limitation, required → честная деградация
    (§19); ``round=0`` в trace/envelope отличает плановые шаги от
    модельных раундов. Re-plan в этой фазе не выполняется.

    SMART-CORRECTIVE-01 §4/§6.4: ``ensure_research_completion`` — явная
    политика ПОТРЕБИТЕЛЯ (чекап), а не новое поведение всех диалогов. Если
    модель сама остановилась текстом, а структурное состояние исследования
    ``partial`` с доступными способами продолжения (незакрытый пробел,
    частичная выдача, единичный отказ, доступные неиспробованные
    инструменты), в ЭТОТ ЖЕ цикл добавляется одна директива продолжения
    (пробелы + родовые варианты, выбор за моделью). Повторные предложения
    ограничены ПРОГРЕССОМ: новый отпечаток пробелов и новые записи журнала;
    отсутствие новых данных/повтор того же отпечатка завершает исследование
    честным partial с причиной. Без этой политики (default) поведение
    байт-в-байт прежнее, но ``research_state`` доступен потребителю.
    """
    announced_tools = _plan_announced_tools(tools)
    completion_enabled = bool(ensure_research_completion)
    continuation_signatures: set = set()
    continuation_offers = 0
    last_offer_journal = -1
    #: Аргументы запрошенных вызовов по отпечатку (нужны структурной оценке
    #: полноты выдачи: запрошенный диапазон против доставленного).
    #: Не логируются.
    requests_by_fp: dict[str, dict] = {}
    limits = await _resolve_chain_limits(chat_id)
    payload_messages = copy.deepcopy(messages)
    tool_trace: list[dict] = []
    tool_results: list[dict] = []
    tool_context_parts: list[str] = []
    partial_text = ""
    # Аварийный операторский fuse (0 = не задан): проверка ТОЛЬКО на
    # границах раундов/перед диспетчем — in-flight вызов не отменяется,
    # накопленные результаты не уничтожаются.
    deadline = (time.monotonic() + limits.fuse_seconds
                if limits.fuse_seconds > 0 else None)
    total_calls = 0
    metered_calls = 0
    # ER-08: отдельный счётчик «денежных» операций (лимит применяется ТОЛЬКО
    # к нему). `metered_calls` остаётся наблюдаемой осью (сколько было
    # метричных вызовов вообще), а не тормозом проверки фактов.
    cost_calls = 0
    same_calls: dict[str, int] = {}
    last_by_fp: dict[str, str] = {}
    # MCA-11 D3: последний канонический/legacy-результат по отпечатку —
    # запрет слепого повтора side effect после успеха/delivery_unknown.
    last_info_by_fp: dict[str, dict] = {}
    # §G5: маршруты, уже вернувшие терминальный инфраструктурный отказ
    # (`tool|host` → структурный код). Повтор ДРУГИХ запросов к тому же
    # недоступному маршруту не диспетчится; успешный вызов маршрут снимает.
    terminal_routes: dict[str, str] = {}
    degrade_reason = ""
    # F7 (ADR-1023-7 D4): имена инструментов, исполненных ПЕРЕД текущим
    # LLM-вызовом — для телеметрии `step='tool'` (`tool_name`). На первом
    # (Stage-1) раунде пусто; далее — из tool_calls предыдущего раунда.
    pending_tool_name = ""
    # ── MCA-23 фаза 2 (§17): bounded multi-tool DAG ────────────────────────
    # Активируется ТОЛЬКО непустым tool_plan; обычные сценарии идут прежним
    # путём байт-в-байт. Шаги исполняются через СУЩЕСТВУЮЩИЙ dispatch/
    # envelope; §17-бюджеты (total/metered/deadline/dedup/side-effect) общие
    # с модельными раундами ниже. Граф не активируется без явного плана.
    plan_steps = normalize_tool_plan(
        tool_plan, announced=announced_tools) if tool_plan else []
    plan_parts: list[str] = []
    plan_limitations: list[str] = []

    # ── SMART-EXECUTION-RELIABILITY-01 §G: общие помощники финализации ─────
    def _wrap(text, *, degraded: bool = False, reason: str = "ok",
              finalize_mode: str = "", sent_body=None,
              rounds: int | None = None,
              not_executed_cause: str = "") -> "ToolLoopResult":
        """Единая сборка результата + структурное состояние исследования."""
        stop = "" if str(reason or "ok") in ("", "ok") else str(reason)
        state = _research_state(
            tool_results, stop_reason=stop, degraded=degraded,
            has_text=bool(str(text or "").strip()),
            available_tools=announced_tools,
            continuation_passes=continuation_offers,
            requests_by_fp=requests_by_fp)
        if not_executed_cause:
            # S3: ответ получен plain-фолбэком без исследования — это не
            # «complete/no_research_needed»: диагностика не выполнялась.
            state = dict(state, status=RESEARCH_NOT_EXECUTED,
                         cause=str(not_executed_cause),
                         continuation={"available": False,
                                       "next_action": "none",
                                       "options": [], "token": ""})
        if (not degraded and not stop and continuation_signatures
                and state.get("status") == RESEARCH_PARTIAL
                and (state.get("continuation") or {}).get("available")):
            # Продолжение уже предлагалось, но модель всё равно завершила
            # ответ: причиной partial становится фактическое поведение
            # (новые данные без закрытия пробела / отказ от продолжения), а
            # не исходный пробел. Автоматического продолжения больше нет.
            state["cause"] = (RESEARCH_CAUSE_NO_PROGRESS
                              if len(tool_results) > last_offer_journal
                              else RESEARCH_CAUSE_NOT_TAKEN)
            state["continuation"] = dict(state.get("continuation") or {},
                                         available=False,
                                         next_action="declare_limitation")
        return ToolLoopResult(
            text, rounds_used=(llm_rounds if rounds is None else rounds),
            degraded=degraded, reason=reason,
            tool_trace=tool_trace,
            tool_context="\n".join(tool_context_parts),
            tool_results=tool_results, sent_body=sent_body,
            finalize_mode=finalize_mode, research_state=state,
            continuation_offers=continuation_offers,
            not_executed_cause=not_executed_cause)

    def _remember_terminal(name: str, info: dict) -> None:
        """Запомнить/снять терминальный маршрут по структурному результату.

        ``retryable=true`` — транзиентный отказ: маршрут не закрывается (§G5),
        повтор без изменения условий держит существующий retry/dedup.
        Tool-scoped коды закрывают инструмент целиком, а не конкретный host."""
        status = str((info or {}).get("status") or "")
        if status in (tool_result.STATUS_OK, tool_result.STATUS_EMPTY):
            route = _route_key(name, info=info)
            if route:
                terminal_routes.pop(route, None)
            terminal_routes.pop(f"{name}|-", None)
            return
        terminal = _terminal_route_of(name, info)
        if not terminal:
            return
        code = str((info or {}).get("error_code") or "")
        terminal_routes[terminal] = code
        logger.warning(
            "[tools] route terminal | tool=%s | route=%s | code=%s",
            name, terminal, code)

    def _deny_route(name: str, fp: str, route: str, code: str, *,
                    round_index: int, tool_call_id: str | None = None,
                    metered: bool = False) -> str:
        """Структурный отказ «маршрут уже недоступен» + envelope/trace."""
        content = _route_terminal_content(name, route, code)
        info = {"status": (tool_result.STATUS_DENIED if _contract_on()
                           else "skipped"),
                "error_code": ROUTE_TERMINAL_REASON, "error_type": "",
                "data": ({"route": route, "code": code,
                          "reason": ROUTE_TERMINAL_REASON}
                         if _contract_on() else None),
                "truncated": False, "retryable": False, "partial": False,
                "usage": {}, "evidence_refs": [],
                "external_operation_id": None}
        _record(ctx, tool_results, _envelope(
            round_index, name, fp, info, metered=metered, duplicate=False,
            attempt=same_calls.get(fp, 0), out_chars=len(content)),
            tool_call_id)
        tool_result.emit_tool_chain_events(
            tool=name, status="denied", chat_id=chat_id,
            correlation_id=correlation_id, args_fingerprint=fp,
            attempt=same_calls.get(fp, 0),
            chain_limit_code=ROUTE_TERMINAL_REASON)
        emit_agentic_event(
            "TOOL_CALL_FAILED", run_id=correlation_id, chat_id=chat_id,
            tool=name, round=round_index + 1,
            status=("denied" if _contract_on() else "skipped"),
            error_code=ROUTE_TERMINAL_REASON)
        tool_context_parts.append(content)
        tool_trace.append({"round": round_index + 1, "tool": name,
                           "ok": False, "out_chars": len(content)})
        return content

    async def _finish_degraded(reason: str, *, allow_llm: bool = True
                               ) -> "ToolLoopResult":
        """Единый финал остановленного исследования (§G2–§G4).

        Наличие данных → финальный LLM по evidence (существующий Writer-путь);
        недоступен → остаётся последний авторский текст модели, иначе пустой
        ответ с честным состоянием. Лимиты исследования сюда не применяются.
        ``allow_llm=False`` — финальный LLM уже доказанно недоступен в этом
        ходе (не делаем третью попытку).

        P0 corrective (owner 2026-11-25, §4): программный «частичный отчёт»
        и саркастичная заглушка больше не публикуются. ``finalize_mode``
        честно называет исход: ``llm`` | ``partial_text`` |
        ``delivered_artifact`` | ``no_generative_path``; факты остаются в
        ``research_state``/envelope для диагностики."""
        items = _evidence_inventory(tool_results, tool_context_parts)
        text = ""
        mode = ""
        delivered = media_delivered(tool_results)
        if items and allow_llm:
            text, _finalize_error = await _finalize_from_evidence(
                llm, payload_messages, stop_reason=reason, items=items,
                temperature=temperature, chat_id=chat_id, module=module,
                correlation_id=correlation_id,
                fallback_payload_adapter=fallback_payload_adapter,
                max_output_tokens=max_output_tokens,
                role="answers" if role is None else role,
                profiles_override=profiles_override)
            if text:
                mode = "llm"
        if not text:
            text = strip_reasoning_tags(partial_text)
            mode = "partial_text" if text else ""
        if not text:
            mode = "delivered_artifact" if delivered else "no_generative_path"
        _log_degraded(reason, llm_rounds, tool_trace, text, limits=limits,
                      finalize_mode=mode)
        return _wrap(text, degraded=True, reason=reason, finalize_mode=mode)

    def _offer_continuation(state, *, assistant_text: str | None = None,
                            require_policy: bool = True) -> bool:
        """Продолжить исследование в ТОМ ЖЕ цикле (единый механизм).

        Условия — структурные и прогрессные: состояние ``partial``/``failed``
        с доступным продолжением, отпечаток пробелов новый, в журнале
        появились новые записи. Фиксированного числа продолжений нет:
        границей служит прогресс/отпечаток (§6.4).

        ``require_policy=False`` — реальный цикл (раунд без единого нового
        исполнения): альтернативы предлагаются независимо от opt-in
        потребителя, потому что это не «повторное исследование обычного
        диалога», а уже случившийся повтор. Сам отпечаток/прогресс-гейт
        остаётся тем же.
        """
        nonlocal continuation_offers, last_offer_journal
        if require_policy and not completion_enabled:
            return False
        if str((state or {}).get("status") or "") not in (
                RESEARCH_PARTIAL, RESEARCH_FAILED):
            return False
        if not ((state or {}).get("continuation") or {}).get("available"):
            return False
        signature = _research_signature(state)
        if signature in continuation_signatures:
            return False
        if len(tool_results) <= last_offer_journal:
            return False
        continuation_signatures.add(signature)
        continuation_offers += 1
        last_offer_journal = len(tool_results)
        if assistant_text:
            payload_messages.append({"role": "assistant",
                                     "content": assistant_text})
        payload_messages.append({
            "role": "user",
            "content": _continuation_directive(state)})
        logger.info(
            "[tools] research continuation | round=%d | cause=%s | "
            "gaps=%d | options=%s | attempts=%d",
            round_index + 1, state.get("cause"),
            len(state.get("gaps") or ()),
            ",".join((state.get("continuation") or {})
                     .get("options") or ()) or "-",
            int(state.get("attempts") or 0))
        return True

    if plan_steps:
        # A9: план ДО исполнения (постфактум-сигнал модельных tool_calls
        # не дублируется: плановые шаги помечены round=0).
        emit_agentic_event(
            "TOOL_PLAN_CREATED", run_id=correlation_id, chat_id=chat_id,
            tools=[s["tool"] for s in plan_steps], round=0)
        # ── AR-C2 (PLAN-BINDING): граф + причины, без «тихого drop» ────────
        _plan_ids = {str(s["step_id"]) for s in plan_steps}
        _ordered = _topo_order(plan_steps)
        _ordered_ids = {str(s["step_id"]) for s in _ordered}
        _plan_chat = _plan_chat_id(ctx)
        _blocked: dict[str, str] = {}
        for _s in plan_steps:
            _sid = str(_s["step_id"])
            if _sid not in _ordered_ids:
                # Участники цикла (и всё, что от них зависит) не
                # исполняются, но получают явную причину — не молчание.
                _blocked[_sid] = action_runtime.REASON_CYCLE
                plan_limitations.append(
                    f"шаг {_sid} не выполнен "
                    f"({action_runtime.REASON_CYCLE})")
                emit_agentic_event(
                    ACTION_BIND_SKIPPED, run_id=correlation_id,
                    chat_id=chat_id, step=_sid, tool=str(_s["tool"]),
                    reason=action_runtime.REASON_CYCLE, round=0)
        _dependents: dict[str, list] = {}
        for _s in plan_steps:
            _sid = str(_s["step_id"])
            for _dep in _step_input_deps(_s, _plan_ids):
                _dependents.setdefault(_dep, []).append(_sid)
        _outputs_by_step: dict[str, object] = {}
        _outputs_by_fp: dict[str, object] = {}

        def _block_downstream(failed_id: str, reason: str) -> None:
            """Снять только транзитивных зависимых (независимые ветки живы)."""
            stack = [failed_id]
            while stack:
                cur = stack.pop()
                for nxt in _dependents.get(cur, ()):
                    if nxt in _blocked:
                        continue
                    _blocked[nxt] = reason
                    plan_limitations.append(
                        f"шаг {nxt} не выполнен ({reason}: {cur})")
                    emit_agentic_event(
                        ACTION_BIND_SKIPPED, run_id=correlation_id,
                        chat_id=chat_id, step=nxt,
                        tool=next((str(_s["tool"]) for _s in plan_steps
                                   if str(_s["step_id"]) == nxt), "blocked"),
                        reason=reason, from_step=cur, round=0)
                    stack.append(nxt)

        for step in _ordered:
            sid = str(step["step_id"])
            name = step["tool"]
            # (0) зависимый/циклический шаг: dispatch не вызывается.
            if sid in _blocked:
                tool_trace.append({"round": 0, "tool": name, "ok": False,
                                   "out_chars": 0, "reason": _blocked[sid]})
                continue
            # (0b) AR-C2: аргументы из типизированных выходов предков.
            _bind_reason, _bound = _resolve_step_bind(
                step, outputs_by_step=_outputs_by_step,
                step_ids=_plan_ids, chat_id=_plan_chat)
            if _bind_reason:
                _blocked[sid] = _bind_reason
                plan_limitations.append(
                    f"шаг {sid} не выполнен ({_bind_reason})")
                _failed_from = ""
                for _spec in _step_bind_map(step).values():
                    if isinstance(_spec, Mapping) and _spec.get("from_step"):
                        _failed_from = str(_spec.get("from_step"))
                        break
                emit_agentic_event(
                    ACTION_BIND_SKIPPED, run_id=correlation_id,
                    chat_id=chat_id, step=sid, tool=name,
                    reason=_bind_reason, from_step=_failed_from, round=0)
                tool_trace.append({"round": 0, "tool": name, "ok": False,
                                   "out_chars": 0, "reason": _bind_reason})
                _block_downstream(sid, _bind_reason)
                continue
            arguments = _bound
            _emit_bind_provenance(
                ctx=ctx, correlation_id=correlation_id, chat_id=chat_id,
                step=step, tool=name, outputs_by_step=_outputs_by_step,
                chat_id_scope=_plan_chat)
            metered = name in METERED_TOOLS
            fp = _args_fingerprint(name, arguments)
            requests_by_fp.setdefault(fp, dict(arguments)
                                      if isinstance(arguments, dict) else {})
            # (а) дедуп по нормализованным аргументам + safety-гард side
            # effects — тот же контракт, что в модельных раундах.
            cached_reason = _reuse_reason(
                name, fp, same_calls=same_calls, last_by_fp=last_by_fp,
                last_info_by_fp=last_info_by_fp, limits=limits,
                guard_on=_guard_on())
            if not cached_reason:
                # (а2) §G5: другие запросы к уже терминально недоступному
                # маршруту не диспетчатся (альтернатива/накопленные данные).
                route, route_code = _route_suppression(
                    name, arguments, terminal_routes)
                if route:
                    _deny_route(name, fp, route, route_code, round_index=-1,
                                metered=metered)
                    plan_limitations.append(
                        f"шаг {step['step_id']} не выполнен "
                        f"({ROUTE_TERMINAL_REASON})")
                    if step["failure_policy"] == "required":
                        _block_downstream(sid, REASON_REQUIRED_DEPENDENCY)
                    continue
                # (б) явная операторская политика объёма / аварийный fuse.
                skip_code, limit_kind, limit_value = _volume_skip(
                    limits, total_calls=total_calls, cost_calls=cost_calls,
                    cost_limited=cost_limited_tool(name))
                if deadline is not None and time.monotonic() > deadline:
                    skip_code = CHAIN_TIMEOUT_REASON
                    limit_kind = "tool_chain_deadline"
                    limit_value = None
                if skip_code:
                    # §19: partial failure не роняет run — шаг в honest
                    # limitation, остальные шаги/цикл продолжаются.
                    limit = tool_result.limit_record(
                        limit_kind, limit_value, skip_code)
                    info = {"status": ("denied" if _contract_on()
                                       else "skipped"),
                            "error_code": skip_code, "error_type": "",
                            "data": (limit if _contract_on() else None),
                            "truncated": False, "retryable": False,
                            "partial": False, "usage": {},
                            "evidence_refs": [],
                            "external_operation_id": None}
                    # §G3: отказ политики тоже часть журнала прогона — его
                    # текст попадает в tool_context (1:1 с envelope), иначе
                    # финальная фаза теряет причину частичности плана.
                    denied = _denied_result_content(name, skip_code, limit)
                    _record(ctx, tool_results, _envelope(
                        -1, name, fp, info, metered=metered,
                        duplicate=False, attempt=same_calls.get(fp, 0),
                        out_chars=len(denied)))
                    tool_result.emit_tool_chain_events(
                        tool=name, status="denied", chat_id=chat_id,
                        correlation_id=correlation_id,
                        args_fingerprint=fp,
                        attempt=same_calls.get(fp, 0),
                        chain_limit_code=skip_code)
                    emit_agentic_event(
                        "TOOL_CALL_FAILED", run_id=correlation_id,
                        chat_id=chat_id, tool=name, round=0, step=sid,
                        status="denied", error_code=skip_code)
                    tool_context_parts.append(denied)
                    plan_limitations.append(
                        f"шаг {step['step_id']} не выполнен "
                        f"({skip_code})")
                    if step["failure_policy"] == "required":
                        _block_downstream(sid, REASON_REQUIRED_DEPENDENCY)
                    continue
                # (в) исполнение (существующий механизм; ошибка — структурный
                # текст; R17: только класс исключения).
                emit_agentic_event(
                    "TOOL_CALL_START", run_id=correlation_id,
                    chat_id=chat_id, tool=name, round=0, step=sid)
                started = time.monotonic()
                _typed = None
                try:
                    # AR-C2: id шага доступен производителю TypedOutputs.
                    try:
                        setattr(ctx, CURRENT_PLAN_STEP_ATTR, sid)
                        ordered_index = _ordered.index(step)
                        setattr(ctx, "remaining_plan_steps",
                                [dict(item) for item in
                                 _ordered[ordered_index + 1:]
                                 if isinstance(item, Mapping)])
                    except Exception:
                        pass
                    output = await router.dispatch(name, arguments, ctx)
                    if getattr(ctx, "goal_continuation_pending", False):
                        try:
                            setattr(ctx, "goal_continuation_pending", False)
                        except Exception:
                            pass
                        plan_limitations.append(
                            "остальные шаги ждут подтверждения действия")
                        break
                    _typed = action_runtime.take_outputs(ctx, sid)
                    if isinstance(_typed, action_runtime.TypedOutputs):
                        _outputs_by_step[sid] = _typed
                        _outputs_by_fp[fp] = _typed
                except Exception as exc:
                    logger.warning(
                        "[tools] plan step failed | tool=%s | error=%s",
                        name, f"{type(exc).__name__}: {exc}")
                    output = f"ОШИБКА {name}: {type(exc).__name__}"
                duration_ms = int((time.monotonic() - started) * 1000)
                signal = tool_result.take_signal(ctx)
                total_calls += 1
                if metered:
                    metered_calls += 1
                if cost_limited_tool(name):
                    cost_calls += 1
                attempt = same_calls.get(fp, 0) + 1
                same_calls[fp] = attempt
                last_by_fp[fp] = output
                info = _classify(name, output, signal)
                last_info_by_fp[fp] = info
                _remember_terminal(name, info)
                # §19: успешный media-инструмент выветривает устаревший
                # capability-notice из контекста (заявление = фактический
                # результат; «не умею» после реальной отправки исключено).
                # COR-03: решение — по структурному статусу классификации.
                _sync_claim_with_outcome(payload_messages, name, info)
                _record(ctx, tool_results, _envelope(
                    -1, name, fp, info, metered=metered, duplicate=False,
                    attempt=attempt, out_chars=len(output),
                    duration_ms=duration_ms))
                tool_result.emit_tool_chain_events(
                    tool=name, status=str(info.get("status") or ""),
                    chat_id=chat_id, correlation_id=correlation_id,
                    args_fingerprint=fp, duration_ms=duration_ms,
                    attempt=attempt, usage=info.get("usage"),
                    error_code=str(info.get("error_code") or ""))
                status = str(info.get("status") or "")
                _refs = 0
                if isinstance(_typed, action_runtime.TypedOutputs):
                    _refs = (len(_typed.media) + len(_typed.artifacts)
                             + len(_typed.evidence) + len(_typed.messages))
                if status in (tool_result.STATUS_OK, tool_result.STATUS_EMPTY):
                    emit_agentic_event(
                        "TOOL_CALL_COMPLETE", run_id=correlation_id,
                        chat_id=chat_id, tool=name, round=0, step=sid,
                        status=status, refs=_refs,
                        out_chars=len(output or ""))
                else:
                    emit_agentic_event(
                        "TOOL_CALL_FAILED", run_id=correlation_id,
                        chat_id=chat_id, tool=name, round=0, step=sid,
                        refs=_refs,
                        status=("failed" if not _contract_on() else status),
                        error_code=str(info.get("error_code") or "tool_error"))
                # (г) failure_policy (§19 + AR-C2): optional → limitation;
                # required → limitation + блокировка ТОЛЬКО транзитивных
                # зависимых (независимые ветки сохраняют результаты).
                if info.get("partial"):
                    plan_limitations.append(
                        f"шаг {step['step_id']} выполнен частично")
                if status not in (tool_result.STATUS_OK,
                                  tool_result.STATUS_EMPTY):
                    err = str(info.get("error_code")
                              or info.get("error_type") or "error")[:64]
                    if step["failure_policy"] == "required":
                        plan_limitations.append(
                            f"обязательный шаг {step['step_id']} "
                            f"не выполнился ({err})")
                        _block_downstream(sid, REASON_REQUIRED_DEPENDENCY)
                    else:
                        plan_limitations.append(
                            f"шаг {step['step_id']} не выполнился ({err})")
            else:
                output = last_by_fp[fp]
                status = str((last_info_by_fp.get(fp) or {}).get("status")
                             or "ok")
                info = dict(last_info_by_fp.get(fp)
                            or _classify(name, output))
                # AR-C2: дубликат наследует типизированные выходы первого
                # исполнения (зависимый шаг не остаётся без данных).
                if fp in _outputs_by_fp:
                    _outputs_by_step[sid] = _outputs_by_fp[fp]
                # envelope дедуп-выдачи — тот же контракт, что в раундах.
                _record(ctx, tool_results, _envelope(
                    -1, name, fp, info, metered=metered, duplicate=True,
                    attempt=same_calls.get(fp, 0) + 1, out_chars=len(output)))
                same_calls[fp] = same_calls.get(fp, 0) + 1
                emit_agentic_event(
                    "TOOL_CALL_COMPLETE", run_id=correlation_id,
                    chat_id=chat_id, tool=name, round=0, step=sid,
                    status=(str(info.get("status") or "ok")
                            if _contract_on() else "ok"),
                    out_chars=len(output or ""))
                logger.info(
                    "[tools] plan duplicate skipped | tool=%s | step=%s | "
                    "reason=%s", name, step["step_id"], cached_reason)
                # AR-C2: required-провал, унаследованный из кэша, тоже
                # блокирует зависимых (иначе required-семантика дырявая).
                if (status not in (tool_result.STATUS_OK,
                                   tool_result.STATUS_EMPTY)
                        and step["failure_policy"] == "required"):
                    err = str(info.get("error_code")
                              or info.get("error_type") or "error")[:64]
                    plan_limitations.append(
                        f"обязательный шаг {step['step_id']} "
                        f"не выполнился ({err})")
                    _block_downstream(sid, REASON_REQUIRED_DEPENDENCY)
            tool_trace.append({"round": 0, "tool": name,
                               "ok": (True if cached_reason
                                      else status in (tool_result.STATUS_OK,
                                                      tool_result.STATUS_EMPTY)),
                               "out_chars": len(output or "")})
            tool_context_parts.append(output)
            plan_parts.append(f"[{step['step_id']} | {name}]\n{output}")
        if plan_parts or plan_limitations:
            _append_plan_block(
                payload_messages,
                _render_plan_block(plan_parts, plan_limitations))
            logger.info(
                "[tools] plan executed | steps=%d | ok=%d | limitations=%d "
                "| total_calls=%d",
                len(plan_steps),
                sum(1 for entry in tool_trace if entry.get("round") == 0
                    and entry.get("ok")),
                len(plan_limitations), total_calls)
        # AR-C2: не оставляем id планового шага на ctx для модельных раундов.
        try:
            setattr(ctx, CURRENT_PLAN_STEP_ATTR, None)
        except Exception:
            pass
    round_index = 0
    llm_rounds = 0
    while True:
        # Аварийный операторский fuse: только граница раунда (in-flight не
        # отменяем; уже полученный результат не рушим).
        if (deadline is not None and round_index > 0
                and time.monotonic() > deadline):
            return await _finish_degraded(CHAIN_TIMEOUT_REASON)
        try:
            _chat_extra = {}
            if profiles_override and _supports_kwarg(
                    llm.generate_chat, "profiles_override"):
                _chat_extra["profiles_override"] = tuple(profiles_override)
            result = await llm.generate_chat(
                payload_messages, temperature=temperature,
                tools=tools, tool_choice="auto", chat_id=chat_id,
                module=module,
                # Первый раунд — это Stage-1 (Синтезатор с тулами);
                # последующие — tool-раунды (ADR-1023-7 D4).
                step=("stage1" if round_index == 0 else "tool"),
                correlation_id=correlation_id,
                tool_name=(pending_tool_name if round_index > 0 else ""),
                fallback_payload_adapter=fallback_payload_adapter,
                max_output_tokens=max_output_tokens,
                role="service" if role is None else role,
                **_chat_extra)
        except NoApiKeyForChat:
            raise
        except LLMError as exc:                 # провайдер/транспорт прервал раунд
            transient = _is_transient_llm_error(exc)
            if transient:
                # Транспорт уже исчерпал СВОИ ретраи (`llm_client`), поэтому
                # цикл не повторяет тот же запрос слепо. Если исследование
                # структурно неполно и в журнале появились новые данные —
                # продолжаем его существующей директивой (§6.4).
                state = _research_state(
                    tool_results, available_tools=announced_tools,
                    continuation_passes=continuation_offers,
                    requests_by_fp=requests_by_fp)
                if _offer_continuation(state):
                    round_index += 1
                    continue
            if round_index == 0:
                # S1: «провайдер не умеет tools» — только ДЕТЕРМИНИРОВАННЫЙ
                # 4xx режима инструментов, а не любой LLMError первого раунда.
                unsupported = _is_tool_unsupported(exc)
                not_executed = (TOOLS_UNAVAILABLE_REASON if unsupported
                                else "llm_error")
                if transient and tool_results:
                    # Есть накопленное evidence: plain-фолбэк потерял бы его и
                    # выдал бы ответ за полный. Финализация — по данным.
                    logger.warning(
                        "[tools] transient LLM error with evidence — research "
                        "finalization instead of plain | error=%s | "
                        "cause_class=%s", type(exc).__name__,
                        getattr(exc, "cause_class", "") or "-")
                    return await _finish_degraded("llm_error")
                if unsupported:
                    logger.warning(
                        "[tools] provider rejected tools — plain answer | "
                        "status=%s | error=%s", _llm_error_status(exc), exc)
                elif transient:
                    logger.warning(
                        "[tools] transient LLM error before research — plain "
                        "answer as last resort | error=%s | cause_class=%s",
                        type(exc).__name__,
                        getattr(exc, "cause_class", "") or "-")
                else:
                    logger.warning(
                        "[tools] provider rejected request — plain answer | "
                        "error=%s", exc)
                # degrade: 1 обычный вызов БЕЗ tools (FR-15, AC-2.5);
                # ADR-1028-5 D10: recompose-адаптер прокидывается и сюда —
                # plain-фолбэк тоже под бюджетом fallback-окна.
                # MCA-23 фаза 2: payload_messages (а не messages) — без
                # плана контент идентичен (deepcopy), с планом сохраняет
                # уже исполненные шаги <tool_plan_results> (результаты
                # честно попадают в plain-ответ).
                # UR-F шаг 1 (Q1): plain-фолбэк обязан вернуть receipt —
                # у `generate()` его нет, поэтому идём metadata-вариантом.
                _plain_meta = getattr(llm, "generate_with_metadata", None)
                _plain_extra = {}
                try:
                    if callable(_plain_meta):
                        if profiles_override and _supports_kwarg(
                                _plain_meta, "profiles_override"):
                            _plain_extra["profiles_override"] = tuple(
                                profiles_override)
                        _plain_completion = await _plain_meta(
                            payload_messages, temperature=temperature,
                            chat_id=chat_id, module=module, step="single",
                            correlation_id=correlation_id,
                            fallback_payload_adapter=fallback_payload_adapter,
                            max_output_tokens=max_output_tokens,
                            role="answers" if role is None else role,
                            **_plain_extra)
                        return _wrap(
                            str(getattr(_plain_completion, "text", "") or ""),
                            sent_body=getattr(_plain_completion, "sent_body",
                                              None), rounds=1,
                            not_executed_cause=not_executed)
                    if profiles_override and _supports_kwarg(
                            llm.generate, "profiles_override"):
                        _plain_extra["profiles_override"] = tuple(
                            profiles_override)
                    plain = await llm.generate(
                        payload_messages, temperature=temperature,
                        chat_id=chat_id, module=module, step="single",
                        correlation_id=correlation_id,
                        fallback_payload_adapter=fallback_payload_adapter,
                        max_output_tokens=max_output_tokens,
                        role="answers" if role is None else role,
                        **_plain_extra)
                    return _wrap(plain, rounds=1,
                                 not_executed_cause=not_executed)
                except NoApiKeyForChat:
                    raise
                except LLMError as plain_exc:
                    # §G4: финальный LLM недоступен, но шаги плана уже дали
                    # данные → безопасный partial; без данных — прежний проброс
                    # (не подменяем контракт ошибки провайдера).
                    if not tool_results:
                        raise
                    logger.warning(
                        "[tools] plain fallback failed with evidence | "
                        "error=%s", type(plain_exc).__name__)
                    return await _finish_degraded("llm_error",
                                                  allow_llm=False)
            # БЛОК 7.1: поздний раунд — не пробрасываем (не теряем ответ).
            return await _finish_degraded("llm_error")
        llm_rounds += 1
        if result.content and str(result.content).strip():
            partial_text = str(result.content).strip()
        if not result.tool_calls:
            text = (result.content or "").strip()
            if text:
                state = _research_state(
                    tool_results, has_text=True,
                    available_tools=announced_tools,
                    continuation_passes=continuation_offers,
                    requests_by_fp=requests_by_fp)
                if _offer_continuation(state, assistant_text=text):
                    # §4/§6.4: продолжение в ТОМ ЖЕ цикле. Пробелы и родовые
                    # варианты — данные, направление выбирает модель;
                    # повторные предложения ограничены прогрессом.
                    round_index += 1
                    continue
                logger.info(
                    "[tools] final round | round=%d | out_chars=%d | "
                    "research=%s | cause=%s",
                    round_index + 1, len(text),
                    state.get("status"), state.get("cause") or "-")
                # The tool-capable round is the stage-1 synthesizer. Its
                # successful text is already the logical Writer result and
                # must not trigger a second paid generation.
                text = strip_reasoning_tags(text)
                # БЛОК 7.2b (T-1921): страховка tool-пути (idempotent).
                return _wrap(text,
                             sent_body=getattr(result, "sent_body", None))
            if tool_results:
                # S1: пустой финальный текст при уже собранных результатах —
                # не «битый ответ провайдера» (FR-14/65.1), а деградация с
                # сохранением evidence. Без evidence прежний контракт 🗿.
                logger.warning(
                    "[tools] empty final answer with evidence — degraded | "
                    "round=%d | journal=%d", round_index + 1,
                    len(tool_results))
                return await _finish_degraded(EMPTY_FINAL_REASON)
            raise LLMBadResponseError("tool loop: empty final answer")
        # SMART-EXECUTION-RELIABILITY-01 §B1: список вызовов НЕ обрезается —
        # все корректно запрошенные вызовы исполняются и получают результат.
        tool_calls: list[LLMToolCall] = list(result.tool_calls)
        # Имена фактически запрошенных тулов — станут `tool_name` события
        # СЛЕДУЮЩЕГО (tool-)раунда.
        pending_tool_name = ",".join(
            tc.name for tc in tool_calls if tc.name)
        # A9 (ADR-1026-22 D5): TOOL_PLAN_CREATED — запрошенные инструменты.
        emit_agentic_event(
            "TOOL_PLAN_CREATED", run_id=correlation_id, chat_id=chat_id,
            tools=[tc.name for tc in tool_calls if tc.name],
            round=round_index + 1)
        assistant_message = {"role": "assistant",
                             "content": result.content or None,
                             "tool_calls": [tc.as_openai_dict()
                                            for tc in tool_calls]}
        payload_messages.append(assistant_message)
        limit_hit = False
        dispatched_this_round = 0
        for tc in tool_calls:
            metered = tc.name in METERED_TOOLS
            # (а) аргументы: кривой JSON/тип → структурный tool-error (как было).
            try:
                arguments = json.loads(tc.arguments) \
                    if (tc.arguments or "").strip() else {}
                if not isinstance(arguments, dict):
                    raise ValueError("arguments not object")
            except Exception as exc:
                logger.warning("[tools] exec failed | tool=%s | error=%s",
                               tc.name, f"{type(exc).__name__}: {exc}")
                output = f"ОШИБКА {tc.name}: {type(exc).__name__}"
                # A9 (D5): кривые аргументы → TOOL_CALL_FAILED (invalid_args).
                emit_agentic_event(
                    "TOOL_CALL_FAILED", run_id=correlation_id, chat_id=chat_id,
                    tool=tc.name, round=round_index + 1, status="failed",
                    error_code="invalid_args")
                fp = _args_fingerprint(tc.name, tc.arguments or "")
                attempt = same_calls.get(fp, 0) + 1
                same_calls[fp] = attempt
                total_calls += 1
                if metered:
                    metered_calls += 1
                info = _classify(tc.name, output)
                last_info_by_fp[fp] = info
                _record(ctx, tool_results, _envelope(
                    round_index, tc.name, fp, info, metered=metered,
                    duplicate=False, attempt=attempt, out_chars=len(output)),
                    tc.id)
                # D6: notable-терминал стадии execute (invalid-args → error).
                tool_result.emit_tool_chain_events(
                    tool=tc.name, status=str(info.get("status") or ""),
                    chat_id=chat_id, correlation_id=correlation_id,
                    args_fingerprint=fp, attempt=attempt,
                    error_code=str(info.get("error_code") or ""))
                payload_messages.append({"role": "tool",
                                         "tool_call_id": tc.id,
                                         "content": output})
                tool_context_parts.append(output)
                tool_trace.append({"round": round_index + 1, "tool": tc.name,
                                   "ok": False, "out_chars": len(output or "")})
                logger.info("[tools] round=%d | tool=%s | out_chars=%d",
                            round_index + 1, tc.name, len(output))
                continue
            fp = _args_fingerprint(tc.name, arguments)
            requests_by_fp.setdefault(fp, dict(arguments))

            # (б) дедуп по нормализованным аргументам/идентичности операции +
            # safety-гард side effects. Повтор без изменения условий не
            # диспетчится и получает прежний структурный результат; retryable
            # отказ повторяется в пределах MCA_TOOL_TRANSIENT_RETRIES_MAX.
            cached_reason = _reuse_reason(
                tc.name, fp, same_calls=same_calls, last_by_fp=last_by_fp,
                last_info_by_fp=last_info_by_fp, limits=limits,
                guard_on=_guard_on())
            if cached_reason:
                output = last_by_fp[fp]
                attempt = same_calls[fp] + 1
                same_calls[fp] = attempt
                info = dict(last_info_by_fp.get(fp)
                            or _classify(tc.name, output))
                _record(ctx, tool_results, _envelope(
                    round_index, tc.name, fp, info, metered=metered,
                    duplicate=True, attempt=attempt, out_chars=len(output)),
                    tc.id)
                payload_messages.append({"role": "tool",
                                         "tool_call_id": tc.id,
                                         "content": output})
                tool_context_parts.append(output)
                cached_ok = str(info.get("status")) in (tool_result.STATUS_OK,
                                                        tool_result.STATUS_EMPTY)
                tool_trace.append({"round": round_index + 1, "tool": tc.name,
                                   "ok": cached_ok, "out_chars": len(output or "")})
                logger.info(
                    "[tools] duplicate call skipped | tool=%s | round=%d | "
                    "attempt=%d | reason=%s", tc.name, round_index + 1,
                    attempt, cached_reason)
                # A9 (D5): результат отдан из кэша (K1 OFF — прежний status ok).
                emit_agentic_event(
                    "TOOL_CALL_COMPLETE", run_id=correlation_id, chat_id=chat_id,
                    tool=tc.name, round=round_index + 1,
                    status=(str(info.get("status") or "ok")
                            if _contract_on() else "ok"),
                    out_chars=len(output or ""))
                continue

            # (б2) §G5: та же операция/маршрут уже терминально недоступна —
            # другие аргументы к тому же маршруту не диспетчатся.
            route, route_code = _route_suppression(
                tc.name, arguments, terminal_routes)
            if route:
                denied = _deny_route(tc.name, fp, route, route_code,
                                     round_index=round_index,
                                     tool_call_id=tc.id, metered=metered)
                payload_messages.append({"role": "tool",
                                         "tool_call_id": tc.id,
                                         "content": denied})
                continue

            # (в) явная операторская политика объёма / аварийный fuse.
            skip_code, limit_kind, limit_value = _volume_skip(
                limits, total_calls=total_calls, cost_calls=cost_calls,
                cost_limited=cost_limited_tool(tc.name))
            if deadline is not None and time.monotonic() > deadline:
                skip_code = CHAIN_TIMEOUT_REASON
                limit_kind = "tool_chain_deadline"
                limit_value = None
            if skip_code:
                # MCA-11 D1/D4: legacy `skipped` → канонический `denied`;
                # единицы/область/значение/причина — в data (K1 ON).
                limit = tool_result.limit_record(limit_kind, limit_value,
                                                 skip_code)
                info = {"status": ("denied" if _contract_on()
                                   else "skipped"),
                        "error_code": skip_code, "error_type": "",
                        "data": (limit if _contract_on() else None),
                        "truncated": False, "retryable": False,
                        "partial": False, "usage": {},
                        "evidence_refs": [],
                        "external_operation_id": None}
                denied = _denied_result_content(tc.name, skip_code, limit)
                _record(ctx, tool_results, _envelope(
                    round_index, tc.name, fp, info, metered=metered,
                    duplicate=False, attempt=same_calls.get(fp, 0),
                    out_chars=len(denied)), tc.id)
                # D6: notable-отказ стадии execute (chain-лимит) — код из
                # единого словаря (chain_* → существующий mapped-код);
                # событие — канонический статус `denied` независимо от K1.
                tool_result.emit_tool_chain_events(
                    tool=tc.name, status="denied",
                    chat_id=chat_id, correlation_id=correlation_id,
                    args_fingerprint=fp,
                    attempt=same_calls.get(fp, 0),
                    chain_limit_code=skip_code)
                if _contract_on():
                    logger.warning(
                        "[tools] chain limit | reason=%s | unit=%s | "
                        "scope=%s | value=%s | tool=%s | round=%d | "
                        "total_calls=%d | metered_calls=%d",
                        skip_code, limit["unit"], limit["scope"],
                        limit.get("value"), tc.name, round_index + 1,
                        total_calls, metered_calls)
                else:
                    logger.warning(
                        "[tools] chain limit | reason=%s | tool=%s | round=%d "
                        "| total_calls=%d | metered_calls=%d",
                        skip_code, tc.name, round_index + 1, total_calls,
                        metered_calls)
                # A9 (D5): chain-skip (fuse/call-limit/cost-limit).
                emit_agentic_event(
                    "TOOL_CALL_FAILED", run_id=correlation_id,
                    chat_id=chat_id, tool=tc.name,
                    round=round_index + 1,
                    status=("denied" if _contract_on() else "skipped"),
                    error_code=skip_code)
                # Отказ получает СВОБОДНЫЙ tool-результат с исходным id:
                # последовательность assistant(tool_calls) → tool(each id)
                # остаётся валидной, tool_call_id не теряется (§B1).
                denied = _denied_result_content(tc.name, skip_code, limit)
                payload_messages.append({"role": "tool",
                                         "tool_call_id": tc.id,
                                         "content": denied})
                tool_context_parts.append(denied)
                tool_trace.append({"round": round_index + 1, "tool": tc.name,
                                   "ok": False, "out_chars": len(denied)})
                degrade_reason = skip_code
                limit_hit = True
                continue

            # (г) исполнение (существующий путь; ошибка — структурный текст).
            ok = True
            # A9 (D5): TOOL_CALL_START — перед фактическим dispatch.
            emit_agentic_event(
                "TOOL_CALL_START", run_id=correlation_id, chat_id=chat_id,
                tool=tc.name, round=round_index + 1)
            started = time.monotonic()
            try:
                output = await router.dispatch(tc.name, arguments, ctx)
            except Exception as exc:              # инструмент упал — модель видит текст
                ok = False
                logger.warning("[tools] exec failed | tool=%s | error=%s",
                               tc.name, f"{type(exc).__name__}: {exc}")
                output = f"ОШИБКА {tc.name}: {type(exc).__name__}"
            duration_ms = int((time.monotonic() - started) * 1000)
            dispatched_this_round += 1
            # MCA-11 D1/D3: out-of-band сигнал обвязки (SafeFetcher stage/
            # delivery_unknown) — одноразово, в модельный ввод не попадает.
            signal = tool_result.take_signal(ctx)
            total_calls += 1
            if metered:
                metered_calls += 1
            if cost_limited_tool(tc.name):
                cost_calls += 1
            attempt = same_calls.get(fp, 0) + 1
            same_calls[fp] = attempt
            last_by_fp[fp] = output
            info = _classify(tc.name, output, signal)
            last_info_by_fp[fp] = info
            _remember_terminal(tc.name, info)
            # §19: успешный media-инструмент выветривает устаревший
            # capability-notice из контекста (заявление = фактический
            # результат; «не умею» после реальной отправки исключено).
            # COR-03: решение — по структурному статусу классификации.
            _sync_claim_with_outcome(payload_messages, tc.name, info)
            _record(ctx, tool_results, _envelope(
                round_index, tc.name, fp, info, metered=metered,
                duplicate=False, attempt=attempt, out_chars=len(output),
                duration_ms=duration_ms), tc.id)
            # D6: стадии tools.chain v2 — execute (notable-терминал),
            # deliver (`delivery_unknown`), account (usage/unknown ≠ 0).
            tool_result.emit_tool_chain_events(
                tool=tc.name, status=str(info.get("status") or ""),
                chat_id=chat_id, correlation_id=correlation_id,
                args_fingerprint=fp, duration_ms=duration_ms,
                attempt=attempt, usage=info.get("usage"),
                error_code=str(info.get("error_code") or ""))
            payload_messages.append({"role": "tool", "tool_call_id": tc.id,
                                     "content": output})
            tool_context_parts.append(output)
            tool_trace.append({"round": round_index + 1, "tool": tc.name,
                               "ok": ok, "out_chars": len(output or "")})
            logger.info("[tools] round=%d | tool=%s | out_chars=%d",
                        round_index + 1, tc.name, len(output))
            # A9 (D5): исход вызова — COMPLETE (ok) или FAILED (исключение).
            if ok:
                emit_agentic_event(
                    "TOOL_CALL_COMPLETE", run_id=correlation_id,
                    chat_id=chat_id, tool=tc.name, round=round_index + 1,
                    status=str(info.get("status") or "ok"),
                    out_chars=len(output or ""))
            else:
                emit_agentic_event(
                    "TOOL_CALL_FAILED", run_id=correlation_id, chat_id=chat_id,
                    tool=tc.name, round=round_index + 1, status="failed",
                    error_code=str(info.get("error_code") or "tool_error"))
        if limit_hit:
            break
        round_index += 1
        if dispatched_this_round:
            continue
        # Раунд без единого нового исполнения (все вызовы — повтор/отказ/
        # пропуск). Это реальный сигнал цикла, но не «фиксированное число
        # раундов = невозможно». Даём существующий механизм продолжения один
        # раз на НОВОЕ структурное состояние (пробелы + доступные альтернативы,
        # включая неиспробованные инструменты); повтор того же состояния
        # завершается честным частичным результатом с причиной.
        state = _research_state(
            tool_results, available_tools=announced_tools,
            continuation_passes=continuation_offers,
            requests_by_fp=requests_by_fp)
        if _offer_continuation(state, require_policy=False):
            continue
        degrade_reason = NO_PROGRESS_REASON
        break
    # Мягкая деградация: ответ формирует финальная фаза §G по накопленным
    # данным (а не последний промежуточный текст модели/заглушка).
    if degrade_reason:
        return await _finish_degraded(degrade_reason)
    # Недостижимо: цикл завершается только возвратом/деградацией выше.
    return await _finish_degraded("loop_exhausted")
