"""Epic 33/46 — FactCheckService: пайплайн фактчека (R33-3, Sections 42.6/55.5).

check_claim: SearchAggregator.search → FACTCHECK_SYSTEM_PROMPT (подстановка
{max_symbols} через .replace) → build_user_content → LLMClient.generate →
cleanup_llm_text (R33-7, ВСЕГДА). Ошибки поиска/LLM пробрасываются в хендлер
(AllSearchEnginesFailedException / LLMError) — фразы выбирает хендлер.

Epic 46 (55.5): hybrid RAG context is read as chat context; raw search
results are never written to graph memory as confirmed facts (the legacy
search_fact hook is removed by WEB-SEARCH-QUALITY-01). memory=None /
chat_id=None → old behavior without RAG.

Раунд 10.20 (БЛОК 6.2, ADR-1020-5 п.1, T-1907): Full Tool Access — аддитивный
kwarg `tool_router` (DI из bot.py, только kwargs). Если роутер задан и есть
`chat_id`, вердикт считается существующим циклом `tool_loop.chat_with_tools`
(tool-сет `dig_into_lore` + `compile_lore_story` + `execute_web_search`), а не
одиночным `llm.generate`. Пайплайн «claim → вердикт» сохраняется: tool-loop —
обёртка ВОКРУГ `llm.generate`, второго синтеза нет. Роутер не задан
(старые вызовы/тесты) → ровно прежний одиночный вызов (R16-аддитивность).
"""
import dataclasses
import datetime
import hashlib
import json
import logging
import re
import time
import unicodedata
from urllib.parse import urlsplit

from config.settings import settings
from services import hot_config as hot
# UR-C-CLOCK: единственный источник времени чата (оценка фактчека).
from services import chat_clock as _cclock
from services.factcheck_semantics import SemanticError
from services.factcheck_prompts import (
    FACTCHECK_ANALYST_SYSTEM_PROMPT,
    FACTCHECK_SYSTEM_PROMPT,
    FACTCHECK_VERBALIZER_SYSTEM_PROMPT,
    PREV_FACTCHECK_VERBALIZER_VOICE01,
    CRITIQUE_POLICY_FORBIDDEN,
    build_critique_section_block,
    critique_policy_for_findings,
    critique_policy_for_verdict,
    resolve_critique_directive,
)
from services.grounding_validator import (
    collect_allowed_anchors,
    strip_phantom_tags,
)
from services.llm_client import LLMBadResponseError, LLMClient, LLMError
from services.media_group_buffer import (
    get_media_group_caption,
    get_media_group_ids,
)
from services import anticliche_cache
from services import mca_gates
from services import usage_events
from services.prompt_composer import compose_speech_system
from services.negative_constraints import (
    channel_enabled_rules,
    verbalize_validated,
)
from services.prompt_style_blocks import resolve_prompt
from services.reply_postprocess import strip_reasoning_tags
from services.search_aggregator import (
    SearchAggregator,
    AllSearchEnginesFailedException,
    search_text_via_typed,
)
from services import temporal_factcheck as tf
from services.summary_cleanup import cleanup_llm_text
from services.summary_memory import MemoryManager
from services.summary_xml import escape_xml_text
from services.smartmodule_utils import strip_lore_html
from services.system2_handoff import (
    normalize_response_mode,
    parse_factcheck_analysis,
    stage2_payload,
)
from services.tool_loop import chat_with_tools
from services.tool_router import ToolContext, resolve_lore_compiler_flag
from services.tool_schemas import factcheck_tools
# UR-26.4: payload-наблюдаемость стадий фактчека (stage1/stage2/temporal).
from services import turn_payload_events as _tpe

logger = logging.getLogger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
# EVOL §5 (W5) — настройка «Критический разнос» (service-level)
# ═══════════════════════════════════════════════════════════════════════════

#: Горячий ключ настройки раздела «Критический разнос» публичного фактчека.
#: Это НЕ дубль мастер-тумблера модуля (``flags.factcheck_enabled``):
#: раздел живёт только внутри уже включённого фактчека и по умолчанию ON.
#: Наследование — существующий механизм настроек: chat-override → global
#: (hot/PG) → заводской дефолт. Ключ каталога/UI заводит отдельный лейн
#: настроек; рантайм читает его уже сейчас (без UI-зависимости).
CRITIQUE_SECTION_KEY = "flags.factcheck_critique_section_enabled"


def critique_section_default() -> bool:
    """Заводской дефолт настройки (ON; §5.2 «default ON внутри фактчека»)."""
    return bool(getattr(settings, "FACTCHECK_CRITIQUE_SECTION_ENABLED", True))


async def resolve_critique_section(chat_id: int | None) -> tuple[bool, str]:
    """``(включён, источник)`` настройки раздела «Критический разнос».

    ``source`` — ``chat`` (override этого чата) | ``global`` (общий слой) |
    ``factory`` (заводской дефолт): тот же словарь, что у остальных
    per-chat параметров (CFG-01 §01.1). ``chat_id=None`` → глобальный слой.
    Никогда не бросает: сбой резолва → заводской дефолт (fail-open).
    """
    default = critique_section_default()
    if chat_id is None:
        try:
            return bool(hot.get(CRITIQUE_SECTION_KEY, default)), "global"
        except Exception:      # pragma: no cover — hot-слой не роняет ответ
            return default, "factory"
    try:
        from services.chat_params import get_chat_param_sourced
        value, source = await get_chat_param_sourced(
            int(chat_id), CRITIQUE_SECTION_KEY, default)
        return bool(value), str(source or "factory")
    except Exception:          # pragma: no cover — PG down → глобальный слой
        try:
            return bool(hot.get(CRITIQUE_SECTION_KEY, default)), "global"
        except Exception:
            return default, "factory"


async def _critique_section_block(chat_id: int | None, policy: str) -> str:
    """Блок инструкции раздела для публичной Writer-фазы.

    Настройка OFF или политика ``forbidden`` → ``""`` (раздела нет; факты,
    источники и оговорки остаются). Директива — активная редакция из единого
    EVOL-реестра (``resolve_critique_directive``), не вторая копия текста.
    """
    if str(policy or "") == CRITIQUE_POLICY_FORBIDDEN:
        return ""
    enabled, _source = await resolve_critique_section(chat_id)
    if not enabled:
        return ""
    return build_critique_section_block(policy,
                                        directive=resolve_critique_directive())


async def _compose_genre_speech(chat_id: int | None, *, writer: str,
                                base_prompt: str, run_id: str | None = None):
    """ЕДИНАЯ сборка речевого system публичного жанра фактчека.

    ASAP-FC-VOICE-01 / A (§3 контракта): все точки сборки фактчека
    (одиночный путь, двухвызовный Stage-2, временной вербализатор и короткая
    персона-реплика) получают слои владельца из ОДНОГО владельца сборки —
    ``prompt_composer.compose_speech_system``. Ручная склейка
    ``system + "\\n\\n" + speech_owner_block`` удалена: Core/Expression
    попадают в payload ровно один раз конструктивно, а причина пропуска
    каждого слоя видна в манифесте.

    Профиль/канал: ``speech_plain`` + ``plain`` (фактчек публикуется текстом
    с экранированием), режимный блок НЕ подключается — он задавал фактчеку
    «как у Direct» длину и запрет структуры, что противоречит канону подачи.
    ``include_speech_base`` — явное сохранение прежнего слоя ``<Speech_Base>``
    (до правки его добавлял ``speech_owner_block``).

    Никогда не бросает: сбой сборки → готовый жанровый канон без слоёв
    владельца (``compose_speech_system`` возвращает базу и ``None``).
    """
    system, _manifest = await compose_speech_system(
        chat_id=chat_id, writer=writer, run_id=run_id,
        base_prompt=base_prompt,
        base_source="code", profile="speech_plain", channel="plain",
        html_safe=False, include_mode_block=False,
        identity_text="", identity_skipped="duplicate_of_persona",
        plan_skip="no_l1_plan_in_genre", humor_skip="genre_argued_analysis",
        include_speech_base=True)
    return system


def _with_critique_block(base: str, block: str) -> str:
    """Дописать блок раздела к жанровому канону (пустой блок → байт-паритет)."""
    if not block:
        return base
    return f"{base}\n\n{block}"


def _metatext_retry_reason():
    """CFG-07D.5: callable причины смысловой метаречи для bounded retry
    Вербализатора — ТОЛЬКО в контуре pipeline v2 (тот же рубильник, что
    диспетчеризует handler/оркестратор: hot ``flags.factcheck_pipeline_v2``
    → env). OFF (default) → ``None``: контракт не активен, поведение
    байт-в-байт прежнее (OFF-паритет). Никогда не бросает."""
    try:
        from services.factcheck_orchestrator import pipeline_v2_enabled
        if not pipeline_v2_enabled():
            return None
    except Exception:      # pragma: no cover — fail-soft OFF
        return None
    try:
        from services.public_speech_guard import metatext_retry_reason
        return metatext_retry_reason
    except Exception:      # pragma: no cover — guard не роняет Writer
        return None


def _emit_factcheck(outcome: str, *, level: str = "INFO", **fields):
    """MCA-17 (`factcheck.run`): fail-open эмиссия (REUSE mca-13).

    Это событие ВЕРДИКТ-пайплайна (`check_claim`, process `factcheck.run`);
    события mca-20 temporal-пайплайна (`factcheck_temporal`,
    `check_claim_envelope`) — отдельный контур и здесь НЕ дублируются.
    R17: только chat_id/коды/длительность — claim-текст не переносится."""
    try:
        from services.mca_events import emit_mca_event
        emit_mca_event("factcheck_run", outcome=outcome, level=level,
                       component="factcheck", **fields)
    except Exception:      # контракт не рвёт вердикт
        pass


def _temporal_max_evidence() -> int:
    """mca-20: потолок evidence-строк прогона (env-лимит gates, D16).

    S15-FC-EVIDENCE: на unified/envelope-пути этот «потолок числа строк» больше
    НЕ ограничивает доставку evidence — размер порции считает единый capacity
    resolver (см. `_evidence_delivery`). Helper сохранён для прежних вызовов и
    как аварийный degrade, когда ёмкость маршрута неизвестна.
    """
    try:
        from services import mca_gates
        return mca_gates.temporal_max_evidence_per_run()
    except Exception:      # pragma: no cover
        return 20


# ── S15-FC-EVIDENCE: доставка evidence по фактической ёмкости маршрута ──────
# Owner §7.1–7.5 (14.11.2026): 100 000 символов — размер ПОРЦИИ, а не потолок
# исследования; 20 строк/1200 символов — прежние скрытые caps, которые нельзя
# сохранять как универсальный бюджет. Размер доставки считает ЕДИНЫЙ capacity
# resolver родительского эпика (`services.model_capacity`, S4): фактическая
# модель и endpoint маршрута, proven limit → кэш каталога → unknown 1M.
# Отдельного окна 16384 в фактчеке нет. Если ёмкость маршрута неизвестна,
# доставка честно деградирует к прежней порции (gates), а не «угадывает» окно.

#: Сколько символов одной выдержки достаточно, чтобы включить её усечённой,
#: когда весь support не помещается в остаток ёмкости. Это НЕ бюджет доставки:
#: порция целиком определяется ёмкостью; константа лишь не даёт вставлять
#: обрывок в 3 символа. Остаток документа сохраняется указателем (URL+ev-id).
_EVIDENCE_MIN_TRUNCATED_CHARS = 200


@dataclasses.dataclass(frozen=True)
class RouteCapacity:
    """Ёмкость ОДНОГО фактического маршрута (модель+endpoint) для evidence.

    ``input_chars`` — сколько символов evidence допускает окно этой модели под
    merge-долю, которую родительский контракт отводит одному tool-результату.
    ``output_reserve`` — токены вывода, посчитанные ОТДЕЛЬНО (D2): они не
    превращаются в evidence-бюджет и не занижают полезный контекст. ``None``
    в ``input_chars`` означает «ёмкость неизвестна» (аварийный degrade), а не
    «нулевой бюджет».
    """

    channel: str
    model: str
    base_url: str
    window_tokens: int
    window_source: str
    input_chars: int | None
    output_reserve: int

    def as_meta(self) -> dict:
        """R17-safe снимок (без ключей/URL-путей; только host-free имя модели)."""
        return {
            "channel": self.channel,
            "model": self.model[:64],
            "window_tokens": int(self.window_tokens or 0),
            "window_source": str(self.window_source or ""),
            "evidence_budget_chars": self.input_chars,
            "output_reserve_tokens": int(self.output_reserve or 0),
        }


@dataclasses.dataclass(frozen=True)
class EvidenceDelivery:
    """Результат упаковки evidence: доставленные строки + честная граница."""

    rows: tuple[dict, ...]
    route: RouteCapacity | None
    budget_chars: int | None
    total_rows: int
    total_chars: int
    delivered_chars: int
    truncated_ids: tuple[str, ...] = ()
    remainder_ids: tuple[str, ...] = ()
    remainder_urls: tuple[tuple[str, str], ...] = ()
    #: Полные (неусечённые) строки до упаковки — для recompose под ёмкость
    #: фактически вызванного fallback-маршрута (owner §7.4). Не попадают в
    #: payload сами по себе.
    all_rows: tuple[dict, ...] = ()
    #: Ёмкость маршрута неизвестна (resolver упал) — доставка честно
    #: деградировала к прежней порции gates AND говорит об этом в payload.
    degraded: bool = False

    @property
    def limited(self) -> bool:
        return bool(self.truncated_ids or self.remainder_ids or self.degraded)

    def as_meta(self) -> dict:
        """R17-safe метаданные доставки (числа/enum/ID; без текстов чата)."""
        meta = {
            "total_rows": int(self.total_rows),
            "delivered_rows": len(self.rows),
            "total_chars": int(self.total_chars),
            "delivered_chars": int(self.delivered_chars),
            "budget_chars": self.budget_chars,
            "limited": self.limited,
            "degraded_capacity": bool(self.degraded),
            "truncated": len(self.truncated_ids),
            "remainder": len(self.remainder_ids),
        }
        if self.route is not None:
            meta["route"] = self.route.as_meta()
        return meta

    def payload_block(self) -> str:
        """`<evidence_delivery>` — машинная граница доставки для analyst/validator.

        Появляется ТОЛЬКО когда evidence реально ограничен ёмкостью маршрута:
        аналитик обязан видеть, что материалов больше, чем доставлено, и не
        выводить «доказательств нет» из искусственного предела. Текст
        источников здесь не дублируется — только ID/URL остатка."""
        if not self.limited:
            return ""
        payload = {
            "delivered": len(self.rows),
            "total": int(self.total_rows),
            "delivered_chars": int(self.delivered_chars),
            "total_chars": int(self.total_chars),
            "budget_chars": self.budget_chars,
            "capacity_unknown": bool(self.degraded),
            "truncated_ids": list(self.truncated_ids),
            "remainder_ids": [rid for rid, _url in self.remainder_urls],
            "remainder_urls": [url for _rid, url in self.remainder_urls
                               if url],
        }
        return ("<evidence_delivery>" + escape_xml_text(
            json.dumps(payload, ensure_ascii=False)) + "</evidence_delivery>")


def _client_route(llm, kind: str) -> tuple[str, str]:
    """Фактический маршрут клиента: ``(model, base_url)`` для primary/fallback.

    ``LLMClient.generate`` отправляет именно `_chat_model`/`_base_url`, а при
    fallback — `_fallback_model`/`_fallback_base_url`; поэтому ёмкость читается
    с ЭТИХ полей, а не с «главной модели» настроек. Тест-двойники без полей →
    hot/settings-значения (тот же порядок, что у клиента при инициализации)."""
    if kind == "fallback":
        model = (getattr(llm, "_fallback_model", "")
                 or hot.get("models.llm_fallback_model",
                            getattr(settings, "LLM_FALLBACK_MODEL", "")))
        base = (getattr(llm, "_fallback_base_url", "")
                or hot.get("models.llm_fallback_base_url",
                           getattr(settings, "LLM_FALLBACK_BASE_URL", "")))
    else:
        model = (getattr(llm, "_chat_model", "")
                 or hot.get("models.llm_model_name",
                            getattr(settings, "LLM_MODEL_NAME", "")))
        base = (getattr(llm, "_base_url", "")
                or hot.get("models.llm_base_url",
                           getattr(settings, "LLM_BASE_URL", "")))
    return str(model or "").strip(), str(base or "").strip()


def _route_capacity(llm, kind: str = "primary") -> RouteCapacity | None:
    """Ёмкость фактического маршрута через ЕДИНЫЙ resolver (S4), никогда не бросает.

    Окно и допустимый output считаются ОТДЕЛЬНО: окно → evidence-бюджет,
    `output_reserve_tokens` → резерв вывода (в бюджет evidence не входит).
    Модель без подтверждённого окна получает planning-оценку 1M от resolver'а
    (`unknown_fallback`), а не 16384."""
    try:
        from services import model_capacity as mc
        model, base = _client_route(llm, kind)
        window, source = mc.resolve_evidence_window_tokens(model, base)
        window = int(window or 0)
        if window <= 0:
            return RouteCapacity(kind, model, base, 0, str(source or ""),
                                 None, 0)
        budget = int(mc.evidence_window_for_tokens(window))
        reserve = int(mc.output_reserve_tokens(window))
        return RouteCapacity(kind, model, base, window, str(source or ""),
                             max(0, budget), reserve)
    except Exception:      # pragma: no cover — capacity не рвёт фактчек
        logger.warning("[factcheck] capacity resolve failed — legacy portion",
                       exc_info=True)
        return None


def _accepts_kwarg(fn, name: str) -> bool:
    """Принимает ли callable kwarg ``name`` (тест-двойники/старые клиенты).

    Нужен, чтобы S15-adept ``fallback_payload_adapter`` не ломал существующие
    подмены LLM: отсутствие параметра → прежний вызов без него."""
    try:
        import inspect
        params = inspect.signature(fn).parameters
    except (TypeError, ValueError):      # pragma: no cover — C-объекты
        return True
    if name in params:
        return True
    return any(p.kind == inspect.Parameter.VAR_KEYWORD
               for p in params.values())


def _evidence_opening_index(retrieval) -> dict[str, bool]:
    """``evidence_id → opened`` из claim coverage и фактически открытых
    документов прогона (FC-03.2): snippet без открытия — не то же
    доказательство, что прочитанный документ; аналитик видит provenance.
    Документ считается открытым и тогда, когда семантическая оценка не
    построила claim-связь (иначе успешный fetch выглядел бы opened=no)."""
    opened: dict[str, bool] = {}
    for claim in tuple(getattr(retrieval, "claims", ()) or ()):
        for item in tuple(getattr(claim, "evidence", ()) or ()):
            eid = str(getattr(item, "evidence_id", "") or "")
            if not eid:
                continue
            opened[eid] = bool(opened.get(eid)) or bool(
                getattr(item, "opened", False))
    doc_opened = {
        str(getattr(d, "url", "") or ""): bool(getattr(d, "opened", False))
        for d in tuple(getattr(retrieval, "documents", ()) or ())
        if str(getattr(d, "url", "") or "")
    }
    emap = getattr(retrieval, "evidence_map", None)
    for ref in tuple(getattr(emap, "refs", ()) or ()):
        eid = str(getattr(ref, "evidence_id", "") or "")
        url = str(getattr(ref, "url", "") or "")
        if eid and url in doc_opened and doc_opened[url]:
            opened[eid] = True
    return opened


def _pack_evidence(rows, *, budget_chars: int | None,
                   route: RouteCapacity | None = None,
                   degrade_rows: int | None = None) -> EvidenceDelivery:
    """Упаковать evidence-строки в ёмкость маршрута БЕЗ скрытых caps.

    ``budget_chars=None`` — ёмкость неизвестна: отдаём строки как есть
    (аварийная деградация к прежней порции вызывающего; не «нулевой» бюджет).
    Порядок строк не меняется (он уже отражает силу привязки к claim'ам).
    Строка, не помещающаяся целиком, включается усечённой (>= минимума) с
    сохранением остатка указателем; всё, что после неё, — честно в remainder.
    """
    rows = tuple(rows or ())
    total_chars = sum(len(str(r.get("support") or "")) for r in rows)
    if budget_chars is None:
        limit = (max(1, int(degrade_rows)) if degrade_rows
                 else len(rows))
        delivered = rows[:limit]
        remainder = [(str(r.get("evidence_id") or ""),
                      str(r.get("url") or "")) for r in rows[limit:]]
        return EvidenceDelivery(
            rows=delivered, route=route, budget_chars=None,
            total_rows=len(rows), total_chars=total_chars,
            delivered_chars=sum(len(str(r.get("support") or ""))
                                for r in delivered),
            remainder_ids=tuple(rid for rid, _u in remainder if rid),
            remainder_urls=tuple(remainder), all_rows=rows,
            degraded=len(remainder) > 0)
    budget = max(0, int(budget_chars))
    delivered: list[dict] = []
    used = 0
    truncated: list[str] = []
    remainder: list[tuple[str, str]] = []
    cutting = False
    for row in rows:
        support = str(row.get("support") or "")
        eid = str(row.get("evidence_id") or "")
        url = str(row.get("url") or "")
        if not cutting:
            # overhead — заголовок строки ([ev-N] claim= published: …)
            cost = len(support) + 64
            if used + cost <= budget:
                delivered.append(row)
                used += cost
                continue
            room = budget - used - 64
            if room >= _EVIDENCE_MIN_TRUNCATED_CHARS:
                delivered.append({**row, "support": support[:room],
                                  "support_full": support,
                                  "support_truncated": True,
                                  "support_total_chars": len(support)})
                used = budget
                truncated.append(eid)
            else:
                # места не хватило даже на осмысленный обрывок — документ
                # целиком остаётся в remainder (не исчезает).
                remainder.append((eid, url))
            cutting = True
            continue
        remainder.append((eid, url))
    return EvidenceDelivery(
        rows=tuple(delivered), route=route, budget_chars=budget,
        total_rows=len(rows), total_chars=total_chars,
        delivered_chars=sum(len(str(r.get("support") or ""))
                            for r in delivered),
        truncated_ids=tuple(t for t in truncated if t),
        remainder_ids=tuple(rid for rid, _u in remainder if rid),
        remainder_urls=tuple(remainder), all_rows=rows)


def _evidence_delivery(retrieval, *, route: RouteCapacity | None,
                       fallback_results: str | None = None,
                       refs_only: bool = False) -> EvidenceDelivery:
    """Собрать evidence-строки unified-контура и доставить их по ёмкости.

    Строки строятся из СТРУКТУРНЫХ refs (FC-UNIFY: evidence только из
    проверяемых ссылок), затем:
    * support восстанавливается до полного текста ref — `temporal_factcheck`
      исторически резал его до 1200 символов, что при увеличенном
      `limits.factcheck_excerpt_chars` молча уничтожало выдержку (owner §7.3);
    * строка получает provenance (`opened`, `source_kind`, `strength`) —
      заголовок/сниппет не выдаются за прочитанный документ (owner §8.2);
    * упаковка идёт по ёмкости ФАКТИЧЕСКОГО маршрута, без потолка 20 строк.
    """
    from services import temporal_factcheck as tf
    refs = tuple(getattr(getattr(retrieval, "evidence_map", None), "refs", ())
                 or ())
    budget = route.input_chars if route is not None else None
    if budget is not None and budget <= 0:
        # Нулевая/отрицательная оценка — это отсутствие данных о ёмкости,
        # а не «evidence запрещён»: честная деградация к порции gates.
        budget = None
    max_rows = len(refs) if refs else _temporal_max_evidence()
    if not refs and refs_only:
        # F2 (review r1): веб-прогон unified-контура даёт evidence ТОЛЬКО из
        # структурных refs; повторный разбор `search_text` не возвращается.
        return _pack_evidence((), budget_chars=budget, route=route)
    if not refs:
        rows = tf.evidence_rows_from_results(
            fallback_results or "", max_rows=max_rows)
        # FCT-221 corrective (F2): сырые блоки `search_text` — это НЕ
        # evidence. Они остаются контекстом для аналитика, но помечаются,
        # чтобы `_downgrade_unbacked_positive`/merge не принимали их за
        # проверенный пассаж и не удерживали положительный вердикт.
        rows = tuple({**row, "raw_search_text": True} for row in rows)
        return _pack_evidence(rows, budget_chars=budget, route=route,
                              degrade_rows=_temporal_max_evidence())
    rows = tf.evidence_rows_from_refs(
        refs, fallback_results=fallback_results, max_rows=max_rows)
    # Если ни у одного структурного ref нет выдержки, `evidence_rows_from_refs`
    # деградирует к повторному разбору `search_text`. Такие строки тоже не
    # доказательство — помечаем их raw (см. F2 выше).
    structural_refs = [ref for ref in refs
                       if str(getattr(ref, "support", "") or "").strip()]
    raw_fallback = not structural_refs
    full_support = {str(getattr(ref, "evidence_id", "")):
                    str(getattr(ref, "support", "") or "") for ref in refs}
    opened = _evidence_opening_index(retrieval)
    strength = {}
    relation = {}
    provenance: dict[str, dict] = {}
    for claim in tuple(getattr(retrieval, "claims", ()) or ()):
        for item in tuple(getattr(claim, "evidence", ()) or ()):
            eid = str(getattr(item, "evidence_id", "") or "")
            if eid and getattr(item, "strength", ""):
                strength[eid] = str(item.strength)
            if eid and getattr(item, "role", ""):
                # FCT-S6 U1: роль evidence сохраняется в durable-записи
                # (колонка `relation` v33 до этого оставалась NULL).
                relation[eid] = str(item.role)
            if eid and eid not in provenance:
                provenance[eid] = {
                    "material_role": str(getattr(item, "material_role", "")
                                         or "unknown"),
                    "publication_kind": str(getattr(item, "publication_kind", "")
                                            or "unknown"),
                    "publication_kind_basis": str(getattr(
                        item, "publication_kind_basis", "") or ""),
                    "independence_group": str(getattr(
                        item, "independence_group", "") or ""),
                    "independent": bool(getattr(item, "independent", True)),
                    "origin_chain": str(getattr(item, "origin_chain", "") or ""),
                }
    enriched = []
    for row in rows:
        eid = str(row.get("evidence_id") or "")
        support = full_support.get(eid) or str(row.get("support") or "")
        prov = provenance.get(eid, {})
        enriched.append({
            **row,
            "support": support,
            "raw_search_text": bool(raw_fallback),
            "opened": bool(opened.get(eid, False)),
            "strength": strength.get(eid, ""),
            "relation": relation.get(eid) or row.get("relation"),
            "material_role": prov.get("material_role",
                                      row.get("material_role", "unknown")),
            "publication_kind": prov.get("publication_kind",
                                         row.get("publication_kind", "unknown")),
            "publication_kind_basis": prov.get(
                "publication_kind_basis",
                row.get("publication_kind_basis", "")),
            "independence_group": prov.get("independence_group", ""),
            "independent": prov.get("independent", True),
            "origin_chain": prov.get("origin_chain",
                                     row.get("origin_chain", "")),
        })
    return _pack_evidence(enriched, budget_chars=budget, route=route,
                          degrade_rows=_temporal_max_evidence())


def _evidence_context_note(retrieval, evidence) -> str:
    """`<analysis_context>`-факт о границе поиска для analyst'а (owner §8.2).

    Если поиск остановлен бюджетом/deadline ДО рассмотрения доступных
    источников, вывод «доказательств не существует» запрещён — даже когда
    evidence непустой. Это тот же существующий контракт `_RETRIEVAL_CAVEAT`,
    но он обязан дойти до аналитика ДО вердикта, а не только в uncertainty."""
    if retrieval is None or not evidence:
        return ""
    exhausted = bool(getattr(retrieval, "budget_exhausted", False))
    skipped = int(getattr(retrieval, "fetch_skipped_budget", 0) or 0) \
        + int(getattr(retrieval, "fetch_skipped_deadline", 0) or 0)
    if not exhausted and skipped <= 0:
        return ""
    return (
        "<analysis_context>\n"
        "Поиск остановлен ограничением бюджета/времени: часть доступных "
        "релевантных источников не проверена"
        + (f" (не открыто кандидатов: {skipped})" if skipped > 0 else "")
        + ". Это ограничение ПОИСКА, а не доказательство отсутствия фактов; "
          "не делай вывод «доказательств нет» и не выдавай первое совпадение "
          "за окончательный вердикт.\n"
          "</analysis_context>")


def _fmt_evidence_date(published_at) -> str:
    """D10/§18G.5: unix ts → ISO-дата для evidence-секции; None →
    'unknown' (честно; never now())."""
    if not published_at:
        return "unknown"
    try:
        return datetime.datetime.fromtimestamp(
            int(published_at), datetime.timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OSError, OverflowError):
        return "unknown"


# ── CFG-06 W5: человекочитаемый дайджест вердикта для вербализатора ─────────
# (06A.5: enum-статусы/precision/as_of больше не попадают в payload
# вербализатора — только человеческие формулировки; «unknown» → слова).

_HUMAN_FACTUAL_VERDICT = {
    "supported": "утверждение подтверждается доступными данными",
    "refuted": "доступные данные утверждение не подтверждают",
    "mixed": "данные противоречивы — утверждение верно лишь частично",
}


def _human_factual_verdict(factual: str | None) -> str:
    return _HUMAN_FACTUAL_VERDICT.get(
        str(factual or ""), "данных недостаточно для уверенного вывода")


_HUMAN_TEMPORAL_STATUS = {
    "current": "данные актуальны",
    "outdated": "данные устарели",
    "old_but_valid": "данные старые, но к утверждению остаются применимы",
    "misleading_reuse": "старые данные поданы как свежие",
}


def _human_temporal_status(status: str | None) -> str:
    return _HUMAN_TEMPORAL_STATUS.get(
        str(status or ""), "свежесть данных определить не удалось")


def _human_evaluated_period(period: dict | None) -> str:
    """Даты периода проверки по-человечески; дат нет → '' (ключ в payload
    не попадает, никакого «unknown»/precision в тексте)."""
    def _fmt(ts):
        if not ts:
            return None
        try:
            return datetime.datetime.fromtimestamp(
                int(ts), datetime.timezone.utc).strftime("%d.%m.%Y")
        except (TypeError, ValueError, OSError, OverflowError):
            return None

    p = period or {}
    p_from, p_to = _fmt(p.get("from")), _fmt(p.get("to"))
    if p_from and p_to and p_from != p_to:
        return f"с {p_from} по {p_to}"
    if p_from:
        return f"на {p_from}"
    return ""


# ── FCT-801 (S5 U1): даты публикации/фактические даты доказательств ─────────
# Writer видит РЕАЛЬНЫЕ даты из уже существующих полей evidence (U1:
# published_at_source/claim_valid_*/retrieved_at/original_posted_at/timezone/
# timestamp_source/confidence). Никаких новых запросов, никаких подстановок
# now(): неизвестная дата просто не попадает в payload (честный unknown).

_WRITER_DATE_SOURCE_HUMAN = {
    "page": "со страницы",
    "html_meta": "из метаданных страницы",
    "json_ld": "из разметки страницы",
    "url_path": "из адреса страницы",
    "provider": "из поисковой выдачи",
    "planner_fetch": "из открытой страницы",
}
_WRITER_DATE_CONFIDENCE_HUMAN = {
    "high": "высокая",
    "medium": "средняя",
    "low": "низкая",
}


def _fmt_writer_date(ts) -> str:
    """unix ts → «ДД.ММ.ГГГГ» (формат существующего `period`); нет даты → ''.

    `None`/пусто/битое значение — не дата, а не «сегодня»: подстановки now()
    здесь нет по построению."""
    if ts is None or ts == "":
        return ""
    try:
        value = int(ts)
    except (TypeError, ValueError, OverflowError):
        return ""
    if value <= 0:
        return ""
    try:
        return datetime.datetime.fromtimestamp(
            value, datetime.timezone.utc).strftime("%d.%m.%Y")
    except (OSError, OverflowError, ValueError):
        return ""


def _writer_dates_payload(evidence, env) -> dict:
    """FCT-801 (S5 U1): компактный блок дат для Writer payload.

    * ``original_publication`` — дата публикации оригинала (из evidence
      ``original_posted_at``, иначе из уже установленного envelope);
    * ``evidence[]`` — по каждому доказательству с URL: реальная дата
      публикации/оригинала, период действия тезиса, момент получения и
      происхождение/надёжность даты — ТОЛЬКО известные значения.

    Пустой блок → ``{}`` (ключ ``dates`` в payload не появляется)."""
    rows = [row for row in (evidence or ()) if isinstance(row, dict)]
    original = ""
    for row in rows:
        if not str(row.get("url") or "").strip():
            # Без URL строка не проверяемое доказательство — её дата не
            # выдаётся за дату публикации оригинала.
            continue
        original = _fmt_writer_date(row.get("original_posted_at"))
        if original:
            break
    if not original:
        original = _fmt_writer_date(
            getattr(env, "original_published_at", None))
    info: dict = {}
    if original:
        info["original_publication"] = original
    items: list[dict] = []
    seen: set[str] = set()
    for row in rows:
        url = str(row.get("url") or "").strip()
        if not url:
            # Без URL строка не доказательство (её нельзя проверить).
            continue
        evidence_id = str(row.get("evidence_id") or "")
        if evidence_id and evidence_id in seen:
            continue
        item: dict = {}
        if evidence_id:
            item["evidence_id"] = evidence_id
        published_at = _fmt_writer_date(row.get("published_at"))
        if published_at:
            item["published_at"] = published_at
        original_posted = _fmt_writer_date(row.get("original_posted_at"))
        if original_posted:
            item["original_posted_at"] = original_posted
        claim_period = _human_evaluated_period({
            "from": row.get("claim_valid_from"),
            "to": row.get("claim_valid_to")})
        if claim_period:
            item["claim_period"] = claim_period
        retrieved_at = _fmt_writer_date(row.get("retrieved_at"))
        if retrieved_at:
            item["retrieved_at"] = retrieved_at
        timezone_value = str(row.get("timezone") or "").strip()
        if timezone_value:
            item["timezone"] = timezone_value
        source = str(row.get("published_at_source")
                     or row.get("timestamp_source") or "").strip()
        if source and source not in ("unknown", "date_parse_failed"):
            source_human = _WRITER_DATE_SOURCE_HUMAN.get(source)
            if source_human:
                item["date_source"] = source_human
        confidence = str(row.get("timestamp_confidence") or "").strip()
        confidence_human = _WRITER_DATE_CONFIDENCE_HUMAN.get(confidence)
        if confidence_human:
            item["date_confidence"] = confidence_human
        if len(item) > (1 if evidence_id else 0):
            items.append(item)
            if evidence_id:
                seen.add(evidence_id)
    if items:
        info["evidence"] = items
    return info


# ── P0-FACTCHECK (owner 24.10.2026 §3.3/§3.5/§3.6): материал изображения ──────
# Текст с картинки приходит в анализ ЧЕРЕЗ СУЩЕСТВУЮЩИЙ Vision-контур
# (`mca_vision.render_media_context_async`: OCR + визуальное описание уже
# сохранённого анализа). Новый OCR/vision-пайплайн не создаётся; если анализ
# ещё не готов — честная пометка `image_not_analyzed`, подпись сохраняется.

@dataclasses.dataclass(frozen=True)
class ClaimMediaMaterial:
    """Что дали изображения публикации (для анализа и честности)."""
    text_suffix: str = ""             # блок для claim/envelope (пусто — нет)
    image_present: bool = False
    image_analyzed: bool = False
    image_not_analyzed: bool = False
    ocr_chars: int = 0
    caption: str = ""
    # P0-FACTCHECK media (owner 25.10.2026 §3/§4/§5/§7): альбом — несколько
    # изображений одной публикации; недоступность — технический факт, а не
    # «нет содержимого».
    vision_failed: bool = False       # чтение Vision-контура не удалось
    image_count: int = 0              # элементов с реально найденными активами
    pending_count: int = 0            # из них распознавание ещё не готово
    visual_descriptions: tuple[str, ...] = ()
    # Review fix (25.10.2026): описания — контекст, не тезис. В ``text_suffix``
    # они попадают только вместе с OCR; иначе идут отдельным блоком контекста.
    description_suffix: str = ""
    truncated: bool = False           # материал изображения обрезан по лимиту
    # ASAP-VISION-SYNC-01 §4: терминальный отказ распознавания — содержимое
    # картинки НЕ проверено (отличается от «файл недоступен» и от «нет
    # текста»); причина нормализована, а не пустая.
    image_unchecked: bool = False
    unchecked_reason: str = ""
    #: FCT-701 (TP4): материал КАЖДОГО элемента публикации в порядке
    #: сообщений — `(tg_message_id, kind, block)`, где `block` — ровно тот
    #: кусок, который вошёл в ``text_suffix`` (метка + (обрезанное) тело).
    #: Нужен, чтобы claim-сегмент имел честный анкор элемента-носителя, а не
    #: приписывался первому сообщению цели. Только OCR: визуальное описание —
    #: материал, но не тезис.
    element_segments: tuple[tuple[int, str, str], ...] = ()
    #: R05-FC (FC-02): провенанс каждого элемента публикации:
    #: {"element_id", "kind", "text", "range_start", "range_end",
    #:  "read_state"}; подпись доступна независимо от OCR (read_state=read).
    element_states: tuple[dict, ...] = ()

    def notice(self) -> str:
        """Человеческое ограничение (никогда не выдумывает распознавание)."""
        parts: list[str] = []
        if self.image_unchecked:
            reason = ""
            try:
                from services import media_readiness
                reason = media_readiness.reason_text(self.unchecked_reason)
            except Exception:
                reason = self.unchecked_reason or "технический сбой"
            if self.image_count:
                parts.append("Часть изображений публикации распознать не "
                             f"удалось ({reason}) — их содержимое НЕ проверено, "
                             "проверено то, что доступно.")
            else:
                parts.append("Изображение распознать не удалось "
                             f"({reason}) — содержимое картинки НЕ проверено, "
                             "проверен только текст публикации.")
        if self.vision_failed:
            if self.image_count:
                parts.append("Не все изображения публикации удалось прочитать "
                             "(технический сбой) — проверено то, что доступно.")
            else:
                parts.append("Изображение не удалось прочитать (технический "
                             "сбой) — проверен только текст публикации.")
        if self.truncated:
            parts.append("Текст части изображений обрезан по лимиту — "
                         "проверено то, что вошло в материал.")
        if self.image_not_analyzed:
            if self.pending_count and self.pending_count < self.image_count:
                parts.append("Часть изображений публикации ещё не распознана — "
                             "учтено то, что уже прочитано.")
            else:
                parts.append("На изображении мог быть текст, но распознавание "
                             "ещё не готово — проверен только текст публикации.")
        return " ".join(parts)


_IMAGE_MEDIA_TYPES = frozenset({"photo", "sticker"})
_MAX_ALBUM_ELEMENTS = 10          # Telegram: media group ≤ 10 элементов


def _row_value(row, key):
    """Значение колонки из ``aiosqlite.Row``/dict/тестового двойника."""
    if row is None:
        return None
    if isinstance(row, dict):
        return row.get(key)
    try:
        return row[key]
    except (KeyError, IndexError, TypeError):
        return None


def _row_is_image(row) -> bool:
    """Строка ``smart_messages`` — изображение для существующего Vision."""
    return str(_row_value(row, "media_type") or "") in _IMAGE_MEDIA_TYPES


def _message_image_hint(message) -> bool:
    """Есть ли в TG-сообщении изображение, пригодное Vision-контуру.

    Проверяются ТОЛЬКО реальные aiogram-атрибуты (``list[PhotoSize]``,
    документ с image-mime, статический стикер): тестовые MagicMock-двойники
    не должны притворяться фотографией, а анимации/видео — вне image-контура
    (D18, mca_vision)."""
    photo = getattr(message, "photo", None)
    if isinstance(photo, (list, tuple)):
        return bool(photo)
    document = getattr(message, "document", None)
    if document is not None:
        mime = getattr(document, "mime_type", None)
        if isinstance(mime, str) and mime.startswith("image/"):
            return True
    sticker = getattr(message, "sticker", None)
    if sticker is not None:
        return not (bool(getattr(sticker, "is_animated", False))
                    or bool(getattr(sticker, "is_video", False)))
    return False


def _descriptions_from_lines(lines) -> list[str]:
    """Визуальные описания из готового рендера (совместимость со старыми
    структурами без аддитивного ключа ``visual_descriptions``)."""
    prefix = "Визуальное описание (результат модели):"
    result: list[str] = []
    for line in lines or ():
        value = str(line or "")
        if value.startswith(prefix):
            text = value[len(prefix):].strip()
            if text:
                result.append(text)
    return result


def _labelled_block(prefix: str, index: int, multi: bool, tail: str,
                    body: str) -> str:
    number = f" {index}" if multi else ""
    return f"{prefix}{number}{tail}:\n{body}"


async def load_claim_media(db, chat_id: int | None,
                           tg_message_id: int | None, *,
                           render_async=None,
                           max_chars: int = 2000,
                           message_ids=None,
                           expected_images: int = 0,
                           media_wait_seconds: float | None = None,
                           ) -> ClaimMediaMaterial:
    """OCR/визуальное описание изображений публикации (REUSE mca_vision).

    ``message_ids`` (P0-FACTCHECK media §3) — элементы альбома: читаются ВСЕ,
    поэтому тезис получает текст каждого изображения, а не только целевого.
    ``expected_images`` — сколько элементов заведомо являются изображениями
    (TG-атрибут/``media_type``): расхождение с реально найденными активами —
    честная ТЕХНИЧЕСКАЯ недоступность (``vision_failed``), а не «нет
    изображения». Возвращает контракт «что попало в анализ»: ``text_suffix``
    уходит в claim/envelope (=> в поисковые запросы и в промпт аналитика),
    ``notice()`` — честная оговорка для ответа.

    Fail-open: любая ошибка чтения → пустой материал (прежнее поведение без
    изображения), но сам факт сбоя при наличии ожидаемого изображения
    помечается ``vision_failed``."""
    if db is None or not chat_id:
        return ClaimMediaMaterial(image_present=False,
                                  vision_failed=bool(expected_images))
    if render_async is None:
        try:
            from services import mca_vision
            render_async = mca_vision.render_media_context_async
        except Exception:          # pragma: no cover — vision выключен
            return ClaimMediaMaterial(image_present=False,
                                      vision_failed=bool(expected_images))
    ids: list[int] = []
    for value in (message_ids if message_ids is not None
                  else [tg_message_id]):
        try:
            mid = int(value)
        except (TypeError, ValueError):
            continue
        if mid and mid not in ids:
            ids.append(mid)
    rendered: list[dict] = []
    rendered_ids: list[int] = []
    # ASAP-VISION-SYNC-01 §4 («Фактчек — специальное обязательное правило»):
    # ДО извлечения тезиса и до suitability-gate связанные изображения
    # доводятся до фактического анализа (bounded; reuse durable jobs, без
    # новых LLM-вызовов). Пока анализ идёт, «нечего проверять» запрещено:
    # ниже это честно помечается как pending, а терминальный отказ даёт
    # явную оговорку «содержимое картинки не проверено».
    readiness_by_message: dict = {}
    if ids:
        try:
            from services import media_readiness
            readiness_by_message = await media_readiness.prepare_images_ready(
                db, chat_id=int(chat_id), message_ids=ids,
                consumer="factcheck",
                wait_seconds=(media_wait_seconds
                              if media_wait_seconds is not None else None))
        except Exception:
            logger.warning("[factcheck] media readiness failed — прежний "
                           "путь | chat=%s", chat_id, exc_info=True)
            readiness_by_message = {}
    failed = 0
    for mid in ids[:_MAX_ALBUM_ELEMENTS]:
        try:
            media = await render_async(db, chat_id=int(chat_id),
                                       tg_message_id=int(mid))
        except Exception:
            failed += 1
            logger.warning("[factcheck] media context read failed — caption "
                           "only | chat=%s | tg=%s", chat_id, mid,
                           exc_info=True)
            continue
        if media:
            rendered.append(media)
            rendered_ids.append(int(mid))
    expected = max(0, int(expected_images or 0))
    if not rendered:
        # Изображения ожидались, но ни одного не прочитали — техническая
        # недоступность (а не «изображения нет»). Без ожидания — материала нет.
        return ClaimMediaMaterial(image_present=False,
                                  vision_failed=expected > 0)
    captions: list[str] = []
    ocr_blocks: list[str] = []
    desc_blocks: list[str] = []
    raw_descriptions: list[str] = []
    ocr_chars = 0
    pending = False
    pending_count = 0
    truncated = False
    multi = len(rendered) > 1
    # Review fix (25.10.2026): лимит — НА ОДИН элемент (не на всю публикацию).
    # 10 фото по ~400 симв. OCR помещаются полностью; тихой обрезки всех
    # изображений одним общим бюджетом больше нет. При превышении лимита
    # элемента — честный флаг truncated (=> оговорка в ответе).
    element_budget = max(200, int(max_chars or 2000))
    unchecked = False
    unchecked_reason = ""
    element_segments: list[tuple[int, str, str]] = []
    element_states: list[dict] = []
    for index, (element_id, media) in enumerate(
            zip(rendered_ids, rendered), start=1):
        caption = str(media.get("caption") or "").strip()
        if caption and caption not in captions:
            captions.append(caption)
        lines = [str(line) for line in (media.get("lines") or ())]
        # F6 (review r1): «распознавание не готово» ≠ «на изображении нет
        # текста». Готовый анализ без текста — честный `analyzed` без ложной
        # оговорки; pending только когда строка ожидания Vision реально есть.
        if any("содержание ещё не распознано" in line for line in lines):
            pending = True
            pending_count += 1
        texts = [str(t).strip() for t in (media.get("untrusted_ocr_texts")
                                          or ()) if str(t or "").strip()]
        element_ocr: list[str] = []
        for text in texts:
            ocr_chars += len(text)
            element_ocr.append(_labelled_block(
                "Текст с изображения", index, multi,
                " (OCR, не слова автора)", text))
        element_desc: list[str] = []
        descs = [str(d).strip()
                 for d in (media.get("visual_descriptions") or ())
                 if str(d or "").strip()]
        if not descs:
            descs = _descriptions_from_lines(lines)
        for desc in descs:
            raw_descriptions.append(desc)
            element_desc.append(_labelled_block(
                "Визуальное описание изображения", index, multi,
                " (результат модели; не доказывает подлинность, дату или "
                "место)", desc))
        ocr_part = "\n\n".join(element_ocr)
        desc_part = "\n\n".join(element_desc)
        if len(ocr_part) > element_budget:
            ocr_part = ocr_part[:element_budget].rstrip()
            truncated = True
            desc_part = ""
        elif ocr_part and len(ocr_part) + len(desc_part) > element_budget:
            desc_part = desc_part[:max(0, element_budget - len(ocr_part))].rstrip()
            truncated = True
        elif not ocr_part and len(desc_part) > element_budget:
            desc_part = desc_part[:element_budget].rstrip()
            truncated = True
        if ocr_part:
            ocr_blocks.append(ocr_part)
            # FCT-701: ровно те OCR-блоки этого элемента, что вошли в
            # ``text_suffix`` (после возможной обрезки по лимиту) — с его
            # собственным tg id, чтобы анкор тезиса указывал на носителя.
            offset = 0
            for block in element_ocr:
                if offset >= len(ocr_part):
                    break
                end = offset + len(block)
                if end <= len(ocr_part):
                    element_segments.append((element_id, "ocr_block", block))
                else:
                    head = ocr_part[offset:]
                    if head.strip():
                        element_segments.append(
                            (element_id, "ocr_block", head))
                offset = end + 2
        if desc_part:
            desc_blocks.append(desc_part)
        # R05-FC: состояние чтения и диапазон каждого элемента
        state_obj = (readiness_by_message or {}).get(int(element_id))
        if state_obj is not None and getattr(state_obj, "ready", False):
            read_state = "read"
        elif state_obj is not None and getattr(state_obj, "pending", False):
            read_state = "pending"
        elif state_obj is not None and getattr(state_obj, "failed", False):
            read_state = "failed"
        else:
            read_state = "read" if (ocr_part or desc_part) else "unread"
        # R05-FC: подпись — самостоятельный доступный фрагмент элемента
        # (read_state=read), даже если у элемента есть OCR/описание; текст
        # подписи не зависит от Vision и не помечается непроверенным.
        if caption:
            element_states.append({
                "element_id": int(element_id),
                "kind": "caption",
                "text": caption,
                "range_start": 0,
                "range_end": len(caption),
                "read_state": "read",
            })
        element_body = ocr_part or desc_part
        if element_body:
            kind = "ocr_block" if ocr_part else "vision_block"
            element_states.append({
                "element_id": int(element_id),
                "kind": kind,
                "text": element_body,
                "range_start": 0,
                "range_end": len(element_body),
                "read_state": read_state,
            })
    ocr_suffix = "\n\n".join(ocr_blocks).strip()
    desc_suffix = "\n\n".join(desc_blocks).strip()
    # ASAP-VISION-SYNC-01: фактическое состояние каждого изображения (не вывод
    # из текста рендера): pending — анализ идёт, failed — терминальный отказ
    # (содержимое картинки НЕ проверено, об этом говорит ответ).
    for state in (readiness_by_message or {}).values():
        if getattr(state, "ready", False):
            continue
        if getattr(state, "pending", False):
            if not pending:
                pending = True
                pending_count = max(pending_count, 1)
            continue
        if getattr(state, "failed", False) and not unchecked:
            unchecked = True
            unchecked_reason = str(getattr(state, "reason_code", "") or "")
    if unchecked:
        # Честная оговорка «картинку не проверили» покрывает и недоступность
        # файла — не дублируем её вторым предложением.
        vision_failed = False
    # Review fix: описание — КОНТЕКСТ, а не тезис. В claim/envelope оно идёт
    # только когда есть OCR (материал тезиса); без OCR остаётся в
    # description_suffix и передаётся модели отдельным non-evidence блоком.
    suffix = ocr_suffix
    if ocr_suffix and desc_suffix:
        suffix = f"{ocr_suffix}\n\n{desc_suffix}"
    unavailable = expected > len(rendered)
    return ClaimMediaMaterial(text_suffix=suffix, image_present=True,
                              image_analyzed=not pending,
                              image_not_analyzed=pending,
                              ocr_chars=ocr_chars,
                              caption="\n\n".join(captions),
                              vision_failed=False if unchecked else
                              (unavailable
                               or (bool(failed) and expected > 0)),
                              image_count=len(rendered),
                              pending_count=pending_count,
                              visual_descriptions=tuple(raw_descriptions),
                              description_suffix=desc_suffix,
                              truncated=truncated,
                              image_unchecked=unchecked,
                              unchecked_reason=unchecked_reason,
                              element_segments=tuple(element_segments),
                              element_states=tuple(element_states))


@dataclasses.dataclass(frozen=True)
class ClaimPublication:
    """Что удалось восстановить о публикации до фактчека (P0 media §3).

    ``text`` — тезис для пайплайна (подпись/текст публикации + материал
    изображений), ``caption_text`` — только текст публикации (без материала;
    для повторного резолва в оркестраторе v2). ``augmented`` — текст собран
    сверх целевой строки (caption другого элемента альбома или изображения):
    только тогда он передаётся в envelope как claim_text."""
    text: str = ""
    caption_text: str = ""
    media: ClaimMediaMaterial = dataclasses.field(
        default_factory=ClaimMediaMaterial)
    message_ids: tuple[int, ...] = ()
    media_group_id: str | None = None
    has_image: bool = False
    augmented: bool = False
    album_incomplete: bool = False
    forward_source: str | None = None
    reply_to_tg_id: int | None = None     # цель отвечает на это сообщение
    # ASAP-VISION-SYNC-01 F2 (review): слабая связь с изображением —
    # `media_linked_adjacent` (найдено фото рядом по автору/ветке) и
    # `media_ambiguous` (кандидатов ≥2 или чужое фото без структурной связи:
    # нужен короткий вопрос-уточнение, а не «нечего проверять»).
    media_linked_adjacent: bool = False
    media_ambiguous: bool = False
    # ── EVOL-REPLY-CONTEXT-INTEGRITY-01 §1.5 (M1/M7), §10.3: одна правда о
    # цели, происхождении тезиса и медиа-зависимости. Поля аддитивные; пустое
    # значение = «резолвер этого не устанавливал» (никаких выдуманных флагов).
    target_chat_id: int | None = None
    target_tg_message_id: int | None = None
    #: explicit_reply|stored_reply|forward|album|media|command_text|contextual|tool
    target_source: str = ""
    #: target_text|target_caption|target_media|target_transcript|command_text|
    #: context_window|adjacent_media|tool_claim|external_claim
    claim_origin: str = ""
    claim_anchor_tg_message_id: int | None = None
    claim_anchor_author: str | None = None
    claim_anchor_source: str = "literal"   # literal|reply_to|topic|quote|media
    #: у публикации есть самостоятельный проверяемый текст (§10.2)
    text_sufficient: bool = False
    association_attempted: bool = False
    association_status: str = ""      # resolved|ambiguous|missing|not_attempted
    association_reason: str = ""
    association_candidates: tuple[int, ...] = ()
    # ── FCT-S2-TARGET (fc-trust-01): одна правда о тезисе, его носителе и
    # происхождении. Всё аддитивно; пустая строка/None = «резолвер не
    # установил», а не правдоподобный флаг (TP8).
    #: Один сегмент = один уникальный нормализованный текст (TP4/§4).
    #: ``{"anchor_tg_message_id", "member_tg_message_ids", "text", "source"}``;
    #: анкор — минимальный tg id среди носителей, members — все носители по
    #: возрастанию.
    claim_segments: tuple[dict, ...] = ()
    #: per-element provenance альбома: минимальные коды/ID без текстов.
    target_elements: tuple[dict, ...] = ()
    #: ``user``|``hidden_user``|``chat``|``channel`` (пусто = не пересылка).
    forward_origin_type: str = ""
    forward_sender_user_id: int | None = None
    forward_chat_id: int | None = None
    forward_message_id: int | None = None
    #: Только отображение источника; персоной/идентичностью не является.
    forward_display_name: str = ""
    #: chat_participant|public_user|public_chat|hidden_name|unknown
    author_identity_kind: str = "unknown"
    author_user_id: int | None = None
    #: structural|topic|tiebreak|ambiguous|none — чем разрешён намёк (TP2/TP5).
    hint_resolution: str = "none"

    def _claim_anchor_ids(self) -> tuple[int, ...]:
        """Все носители сегментов, по возрастанию tg id (FCT-701, §4/§6/§7).

        Трасса `factcheck_target` — единственная поверхность приёмки среза,
        поэтому она обязана различать «один тезис на трёх носителях» и «один
        носитель»: §7 требует для caption#2 + OCR#1/#3 с одним текстом
        ``claim_count=1`` и ``claim_anchor_ids=(71,72,73)``. Отсюда — все
        ``member_tg_message_ids`` схлопнутых сегментов (а не по одному анкору
        на сегмент), отсортированные по возрастанию (TP4: порядок — по
        возрастанию ``tg_message_id``). При анти-переслиянии у каждого
        сегмента ровно один носитель, поэтому тот же контракт даёт «по одному
        анкору на сегмент».

        Без сегментов, но с тезисом — один анкор: сегментного учёта не было
        (одиночный материал), и выдумывать второй анкор запрещено."""
        anchors: list[int] = []
        for segment in self.claim_segments or ():
            try:
                members = tuple(segment.get("member_tg_message_ids") or ())
            except (TypeError, AttributeError):
                members = ()
            if not members:
                members = (segment.get("anchor_tg_message_id"),)
            for value in members:
                try:
                    carrier = int(value)
                except (TypeError, ValueError):
                    continue
                if carrier and carrier not in anchors:
                    anchors.append(carrier)
        if not anchors and self.claim_anchor_tg_message_id not in (None, "", 0):
            try:
                anchors.append(int(self.claim_anchor_tg_message_id))
            except (TypeError, ValueError):
                pass
        return tuple(sorted(anchors))

    def _claim_count(self) -> int:
        if self.claim_segments:
            return len(self.claim_segments)
        return 1 if str(self.text or "").strip() else 0

    def _notice_parts(self) -> list[tuple[str, str]]:
        """(typed reason, текст) — единственный источник оговорок входа.

        §10.3/§11.3: медиа-оговорка привязана к ФАКТИЧЕСКОЙ зависимости этой
        проверки. `text_sufficient` — вторая стена к гейту `M9`: даже если
        неоднозначность как-то выставлена, при достаточном тексте картинку у
        пользователя не переспрашивают."""
        parts: list[tuple[str, str]] = []
        if self.media_ambiguous and not self.text_sufficient:
            parts.append((
                "ambiguous_no_text_claim",
                "Не понял, какое изображение проверять: рядом несколько "
                "подходящих (или чужое фото без ответа на него) — ответь на "
                "нужное фото или пришли его сюда."))
        if self.album_incomplete:
            parts.append((
                "album_incomplete",
                "Элементы альбома прочитаны не полностью — проверено то, что "
                "сохранилось."))
        media_notice = self.media.notice()
        if media_notice:
            parts.append((self._media_notice_reason(), media_notice))
        return parts

    def _media_notice_reason(self) -> str:
        """Причина медиа-оговорки из фактического состояния материала."""
        if self.media.image_unchecked:
            return "vision_unchecked"
        if self.media.vision_failed:
            return "vision_failed"
        if self.media.truncated:
            return "media_truncated"
        if self.media.image_not_analyzed:
            return "vision_pending"
        return "media_other"

    def notice(self) -> str:
        return " ".join(text for _reason, text in self._notice_parts())

    def notice_reason(self) -> str:
        """Первая фактическая причина оговорки ('' = оговорки нет)."""
        parts = self._notice_parts()
        return parts[0][0] if parts else ""

    def media_dependency_source(self) -> str:
        """Почему проверка зависит/не зависит от медиа (§10.2/§10.3).

        Значения — из фактического состояния публикации, а не из фразы
        команды: ``explicit_reply_media``, ``album``, ``linked_media``,
        ``adjacent_media_candidate``, ``text_claim_only``, ``unresolved``."""
        if self.media_group_id:
            return "linked_media" if self.media_linked_adjacent else "album"
        if self.has_image or self.media.image_present:
            return "explicit_reply_media"
        if self.association_attempted:
            return "adjacent_media_candidate"
        if self.text_sufficient:
            return "text_claim_only"
        return "unresolved"

    def target_kind(self) -> str:
        """text|media|mixed|unresolved — по фактическому состоянию входа."""
        has_media = bool(self.has_image or self.media.image_present
                         or self.media.image_unchecked
                         or self.association_status == "resolved")
        has_text = bool(str(self.text or "").strip()) and self.text_sufficient
        if has_text and has_media:
            return "mixed"
        if has_text:
            return "text"
        if has_media:
            return "media"
        return "unresolved"

    def trace_fields(self) -> dict:
        """§10.3: типизированная трасса входа — только коды/ID, без текстов."""
        url_count = 0
        try:
            from services.smartmodule_urls import extract_urls
            url_count = len(extract_urls(str(self.text or "")))
        except Exception:      # pragma: no cover — счётчик не рвёт трассу
            url_count = 0
        return {
            "target_source": str(self.target_source or ""),
            "target_kind": self.target_kind(),
            "target_chat_id": self.target_chat_id,
            "target_tg_message_id": self.target_tg_message_id,
            "reply_to_tg_id": self.reply_to_tg_id,
            "media_group_id": str(self.media_group_id or ""),
            "claim_origin": str(self.claim_origin or ""),
            "claim_anchor_tg_message_id": self.claim_anchor_tg_message_id,
            "claim_anchor_source": str(self.claim_anchor_source or ""),
            "claim_count": self._claim_count(),
            "claim_anchor_ids": list(self._claim_anchor_ids()),
            "target_elements": [dict(element)
                                for element in (self.target_elements or ())],
            "forward_origin_type": str(self.forward_origin_type or "none"),
            "forward_sender_user_id": self.forward_sender_user_id,
            "forward_chat_id": self.forward_chat_id,
            "forward_message_id": self.forward_message_id,
            "forward_display_name": str(self.forward_display_name or ""),
            "author_identity_kind": str(self.author_identity_kind or "unknown"),
            "author_user_id": self.author_user_id,
            "url_count": url_count,
            "hint_resolution": str(self.hint_resolution or "none"),
            "text_claim_resolved": bool(self.text_sufficient),
            "media_expected": bool(self.has_image
                                   or self.media_group_id
                                   or self.association_attempted),
            "media_dependency": self.media_dependency(),
            "media_dependency_source": self.media_dependency_source(),
            "association_attempted": bool(self.association_attempted),
            "association_status": str(self.association_status or ""),
            "association_reason": str(self.association_reason or ""),
            "association_candidates": len(self.association_candidates),
            "linked_media_ids": (list(self.message_ids)
                                 if (self.has_image or self.media_group_id
                                     or self.association_status == "resolved")
                                 else []),

            "media_notice_emitted": bool(self.notice_reason()),
            "media_notice_reason": self.notice_reason(),
        }


    # ASAP-VISION-SYNC-01 §4: единая точка правды о медиа-зависимости для
    # обоих маршрутов фактчека (handler и v2-оркестратор). Пока анализ
    # изображения `pending`, предварительный `no_claim` запрещён: пустая
    # подпись ≠ отсутствие проверяемого тезиса.
    @property
    def media_pending(self) -> bool:
        return bool(self.media.image_not_analyzed)

    @property
    def media_unchecked(self) -> bool:
        return bool(self.media.image_unchecked)

    def media_dependency(self) -> str:
        """`ready` | `pending` | `unchecked` | `none` (нормализованно)."""
        if self.media_pending:
            return "pending"
        if self.media_unchecked:
            return "unchecked"
        if self.has_image or self.media.image_present:
            return "ready"
        return "none"

    def admission_blocked_by_pending_media(self) -> bool:
        """True — допуск обязан отложиться (pending OCR), а не дать no_claim."""
        return self.media_pending

    def material_context(self) -> str:
        """Визуальные описания как non-evidence контекст (review fix).

        Если OCR есть, описания уже вошли в ``text`` (материал тезиса) —
        второй раз не дублируем. Если OCR нет, описание — только контекст
        изображения (результат модели, не доказательство) и в тезис не
        попадает."""
        descriptions = self.media.description_suffix
        if not self.has_image or not descriptions or self.media.text_suffix:
            return ""
        return ('<chat_context note="визуальные описания изображений — '
                'результат модели, НЕ доказательства и НЕ утверждения '
                'автора">\n' + descriptions + "\n</chat_context>")


async def resolve_claim_publication(
        db, chat_id: int | None, tg_message_id: int | None, *,
        base_text: str | None = None,
        target=None,
        use_stored_target_text: bool = True,
        render_async=None,
        max_chars: int = 2000,
        media_wait_seconds: float | None = None,
        trigger_tg_message_id: int | None = None,
        requester_user_id: int | None = None,
        requester_name: str = "",
        target_source: str | None = None,
        allow_adjacent: bool = True) -> ClaimPublication:
    """Восстановить публикацию: durable элементы альбома + изображения.

    P0-FACTCHECK media (owner 25.10.2026 §3): ответ на ЛЮБОЙ элемент
    media group обязан дать всю публикацию — все элементы и ВСЕ подписи
    (Telegram кладёт caption только на один элемент), все изображения.
    Durable источник — ``smart_messages.media_group_id``; in-memory
    ``media_group_buffer`` используется только как fast-path, когда строк
    ещё нет (рестарт/TTL/сбой записи). Соседние сообщения вне группы не
    подмешиваются: запрос строго по ``media_group_id`` в том же чате.

    ``target`` — aiogram ``Message`` (handler-путь): даёт прямой текст, признак
    изображения и ``media_group_id`` без ожидания записи. Без него (путь
    оркестратора v2) всё берётся из сохранённой строки.

    Fail-open: сбой чтения строки/группы не роняет фактчек; неполнота альбома
    помечается честно (``album_incomplete``), а не выдаётся за полный вход."""
    base = str(base_text or "").strip()
    try:
        tg_id = (int(tg_message_id)
                 if tg_message_id not in (None, "", 0) else None)
    except (TypeError, ValueError):
        tg_id = None
    target_row = None
    if db is not None and chat_id is not None and tg_id is not None:
        try:
            target_row = await db.get_smart_message_by_tg_id(
                int(chat_id), int(tg_id))
        except Exception:
            logger.warning("[factcheck] target row read failed — text only | "
                           "chat=%s | tg=%s", chat_id, tg_id, exc_info=True)
    media_group_id = None
    if target is not None:
        raw = getattr(target, "media_group_id", None)
        if isinstance(raw, str) and raw.strip():
            media_group_id = raw.strip()
    if media_group_id is None:
        raw = _row_value(target_row, "media_group_id")
        if isinstance(raw, str) and raw.strip():
            media_group_id = raw.strip()
    hint_image = _message_image_hint(target) if target is not None else False
    # Уточнение владельца 25.10.2026: ответ на ТЕКСТОВУЮ часть поста даёт тот
    # же охват, что ответ на фото. Альбом, прикреплённый ответом к этому
    # сообщению, находится по структурной связи `reply_to_id` (не по
    # соседству). Связь неоднозначна (>1 группы) → не угадываем.
    attached_via_reply = False
    if (media_group_id is None and not hint_image and db is not None
            and chat_id is not None and tg_id is not None):
        try:
            attached = list(await db.get_smart_messages_reply_to(
                int(chat_id), int(tg_id), media_only=True) or [])
        except Exception:
            attached = []
            logger.warning("[factcheck] attached album lookup failed — text "
                           "only | chat=%s | tg=%s", chat_id, tg_id,
                           exc_info=True)
        groups = {str(_row_value(row, "media_group_id") or "").strip()
                  for row in attached}
        groups.discard("")
        if len(groups) == 1:
            media_group_id = groups.pop()
            attached_via_reply = True
    album_rows: list = []
    album_incomplete = False
    known_ids: tuple[int, ...] | None = None
    if media_group_id:
        try:
            known_ids = get_media_group_ids(str(media_group_id))
        except Exception:          # pragma: no cover — буфер не бросает
            known_ids = None
    if media_group_id and db is not None and chat_id is not None:
        try:
            album_rows = list(
                await db.get_smart_messages_by_media_group(
                    int(chat_id), str(media_group_id)) or [])
        except Exception:
            album_incomplete = True
            logger.warning("[factcheck] media group read failed — partial | "
                           "chat=%s | group=%s", chat_id, media_group_id,
                           exc_info=True)
    by_id: dict[int, object] = {}
    for row in album_rows:
        try:
            row_id = int(_row_value(row, "tg_message_id"))
        except (TypeError, ValueError):
            continue
        by_id[row_id] = row
    album_rows = [by_id[key] for key in sorted(by_id)][:_MAX_ALBUM_ELEMENTS]
    # Review fix (25.10.2026): неполнота альбома — не только исключение чтения.
    # Признаки (детерминированно, без угадывания числа): цель-элемент не
    # сохранён; durable-строк меньше двух (media group в Telegram — ≥2);
    # известные из same-turn буфера id отсутствуют в durable-строках;
    # разрыв в последовательности tg_message_id (альбом отправляется пачкой,
    # id соседние; удалённый/потерянный элемент даёт разрыв). Любой признак →
    # честная оговорка, а не «полная публикация».
    durable_ids = set(by_id)
    if media_group_id and db is not None and chat_id is not None:
        if not attached_via_reply:
            # Цель — элемент группы: он обязан быть среди durable-строк.
            if tg_id is not None and tg_id not in durable_ids:
                album_incomplete = True
            if len(durable_ids) < 2:
                album_incomplete = True
        if known_ids is not None and not set(known_ids) <= durable_ids:
            album_incomplete = True
        if len(durable_ids) >= 2 and (
                max(durable_ids) - min(durable_ids) + 1 > len(durable_ids)):
            album_incomplete = True
    element_rows = list(album_rows)
    if target_row is not None and tg_id is not None and tg_id not in by_id:
        element_rows.append(target_row)
    # FCT-S2-TARGET §3/§4 (TP1/TP4/TP7): каждый кусок текста публикации
    # хранится ВМЕСТЕ с элементом-носителем. Иначе повторённый тезис нельзя ни
    # схлопнуть (один сегмент на нормализованный текст), ни привязать к тому
    # элементу альбома, который его реально несёт.
    carriers: list[tuple[int | None, str, str]] = []
    # Review-fix F1/B1: `base_text` может прийти из same-turn буфера альбома
    # (caption лежит на ДРУГОМ элементе группы). Тогда адрес Reply не является
    # носителем тезиса — его нельзя объявлять анкором/членом сегмента.
    buffered_caption = None
    if media_group_id:
        try:
            buffered_caption = get_media_group_caption(str(media_group_id))
        except Exception:      # pragma: no cover — буфер не бросает
            buffered_caption = None
    buffered_caption = str(buffered_caption or "").strip() or None
    target_own_text = ""
    if target_row is not None:
        target_own_text = (str(_row_value(target_row, "caption") or "").strip()
                           or str(_row_value(target_row, "text") or "").strip())
    if base:
        base_carrier = tg_id
        if (buffered_caption is not None and str(base).strip() ==
                buffered_caption and target_own_text != str(base).strip()):
            # Текст не принадлежит адресату Reply: носитель — элемент, чья
            # сохранённая строка несёт ровно этот текст; если durable-строки
            # ещё нет (истинно same-turn), носитель честно неизвестен.
            base_carrier = None
            for row in element_rows:
                row_value = (str(_row_value(row, "caption") or "").strip()
                             or str(_row_value(row, "text") or "").strip())
                if row_value and row_value == str(base).strip():
                    try:
                        base_carrier = int(_row_value(row, "tg_message_id"))
                    except (TypeError, ValueError):
                        base_carrier = None
                    break
        carriers.append((base_carrier, "text", base))
    for row in element_rows:
        row_id = _row_value(row, "tg_message_id")
        try:
            row_id = int(row_id)
        except (TypeError, ValueError):
            row_id = None
        if row_id == tg_id and (base or not use_stored_target_text):
            # Прямой текст цели авторитетнее сохранённой копии (правки),
            # дубль в тезис не тянем. Репост-вариант (D121): caption самого
            # триггера — это команда «фактчек», а не публикация.
            continue
        row_caption = str(_row_value(row, "caption") or "").strip()
        row_text = str(_row_value(row, "text") or "").strip()
        if row_caption:
            carriers.append((row_id, "caption", row_caption))
        elif row_text:
            carriers.append((row_id, "text", row_text))
    if not carriers and media_group_id:
        if buffered_caption:
            # Носитель в буфере неизвестен — анкор не выдумывается (None).
            carriers.append((None, "caption", buffered_caption))
    # Текст поста отдельным сообщением (уточнение 25.10): подключается по
    # структурной связи reply_to — альбом отвечает на текст публикации.
    # Это НЕ соседнее сообщение (§3.8): связь явная и одношаговая; чужие
    # подписи/тексты рядом не подмешиваются.
    parent_id = None
    for row in ([target_row] if target_row is not None else []) + element_rows:
        try:
            value = int(_row_value(row, "reply_to_id"))
        except (TypeError, ValueError):
            continue
        if value and value != tg_id:
            parent_id = value
            break
    if (parent_id is not None and media_group_id and not attached_via_reply
            and db is not None and chat_id is not None):
        try:
            parent = await db.get_smart_message_by_tg_id(
                int(chat_id), int(parent_id))
        except Exception:
            parent = None
            logger.warning("[factcheck] post text read failed — caption "
                           "only | chat=%s | tg=%s", chat_id, parent_id,
                           exc_info=True)
        if parent is not None and not _row_is_image(parent):
            parent_text = (str(_row_value(parent, "text") or "").strip()
                           or str(_row_value(parent, "caption") or "").strip())
            if parent_text:
                carriers.insert(0, (int(parent_id), "text", parent_text))
    # §4: claim-идентичность — уникальный нормализованный текст сегмента.
    # Нормализация детерминированная (без LLM): casefold, схлопывание
    # пробелов, снятие обрамляющей пунктуации и служебных меток OCR/vision.
    # Перефразировка намеренно НЕ угадывается — semantic merge это S4.
    def _norm_claim(value: str) -> str:
        raw = str(value or "")
        raw = re.sub(
            r"^(?:Текст с изображения(?:\s+\d+)? \(OCR, не слова автора\)|"
            r"Визуальное описание изображения(?:\s+\d+)? "
            r"\([^)]*\))\s*:\s*", "", raw, flags=re.IGNORECASE)
        raw = re.sub(r"\s+", " ", raw).strip()
        raw = raw.strip("\"'«»“”„`.,;:!?—–…()[]{}")
        return raw.casefold().strip()

    caption_values: list[str] = []
    claim_segments: list[dict] = []
    seen_claims: dict[str, dict] = {}

    def _segment_of(value: str, source: str,
                    element_id) -> tuple[dict, bool]:
        """Сегмент для тезиса: (запись, впервые ли встретился)."""
        key = _norm_claim(value)
        if key and key in seen_claims:
            return seen_claims[key], False
        segment = {"anchor_tg_message_id": element_id,
                   "member_tg_message_ids": (),
                   "text": value,
                   "source": source}
        if key:
            seen_claims[key] = segment
        claim_segments.append(segment)
        return segment, True

    def _add_member(segment: dict, element_id) -> None:
        try:
            carrier = int(element_id)
        except (TypeError, ValueError):
            return
        if not carrier:
            return
        members = tuple(segment["member_tg_message_ids"]) + (carrier,)
        segment["member_tg_message_ids"] = tuple(sorted(set(members)))
        anchor = segment["anchor_tg_message_id"]
        try:
            anchor_value = int(anchor)
        except (TypeError, ValueError):
            anchor_value = None
        if not anchor_value or carrier < anchor_value:
            segment["anchor_tg_message_id"] = carrier

    for element_id, source, value in carriers:
        value = str(value or "").strip()
        if not value:
            continue
        segment, first = _segment_of(value, source, element_id)
        if first:
            caption_values.append(value)
        _add_member(segment, element_id)
    caption_text = "\n\n".join(value for value in caption_values if value)
    expected_ids: set[int] = set()
    if hint_image and tg_id is not None:
        expected_ids.add(int(tg_id))
    for row in element_rows:
        if not _row_is_image(row):
            continue
        try:
            expected_ids.add(int(_row_value(row, "tg_message_id")))
        except (TypeError, ValueError):
            continue
    image_ids: list[int] = []
    for row in element_rows:
        try:
            row_id = int(_row_value(row, "tg_message_id"))
        except (TypeError, ValueError):
            continue
        if row_id not in image_ids:
            image_ids.append(row_id)
    if tg_id is not None and tg_id not in image_ids:
        image_ids.append(tg_id)
    image_ids.sort()
    # ASAP-VISION-SYNC-01 F2 (review): «фото, затем отдельное „фактчек“».
    # Если у цели НЕТ собственных изображений, ищем слабую связь тем же
    # резолвером, что и остальные потребители: единственное фото ТОГО ЖЕ
    # автора рядом (чужое фото без структурной связи → честная
    # неоднозначность, а не приписывание).
    #
    # FC-MEDIA-OPTIONAL-01 §10.2 (M8): один предикат достаточности текста на
    # все маршруты. Считается один раз по тексту самой публикации (до
    # материала изображений) и используется и гейтом ниже, и трассой.
    from services.factcheck_suitability import text_target_sufficient
    text_sufficient = text_target_sufficient(caption_text or base)
    adjacent_ids: list[int] = []
    media_ambiguous = False
    association_attempted = False
    association_status = "not_attempted"
    association_reason = ""
    association_candidates: tuple[int, ...] = ()
    if (allow_adjacent and db is not None and chat_id is not None
            and not expected_ids and not hint_image):
        if text_sufficient:
            association_reason = "text_claim_sufficient"
        else:
            association_attempted = True
            anchor_id = tg_id if tg_id is not None else trigger_tg_message_id
            if anchor_id:
                try:
                    from services import media_readiness
                    resolved = await media_readiness.resolve_target_media(
                        db, chat_id=int(chat_id), message_id=int(anchor_id),
                        allow_adjacent=True,
                        author_user_id=requester_user_id,
                        author_name=str(requester_name or ""))
                except Exception:
                    resolved = {}
                    logger.warning("[factcheck] adjacent media resolve failed | "
                                   "chat=%s", chat_id, exc_info=True)
                association_status = str(
                    resolved.get("association_status") or "missing")
                association_reason = str(
                    resolved.get("association_reason")
                    or resolved.get("association_kind") or "")
                association_candidates = tuple(
                    int(v) for v in (resolved.get("source_message_ids") or ())
                    if v)[:_MAX_ALBUM_ELEMENTS]
                if association_status == "resolved":
                    adjacent_ids = list(association_candidates)
                elif association_status == "ambiguous":
                    media_ambiguous = True
                    logger.info("[factcheck] adjacent media ambiguous | "
                                "chat=%s | candidates=%s", chat_id,
                                len(association_candidates))
    if adjacent_ids:
        for extra_id in adjacent_ids:
            if extra_id not in image_ids:
                image_ids.append(extra_id)
        image_ids.sort()
        # Подпись найденного фото — часть публикации (иначе тезис потеряется).
        for extra_id in adjacent_ids:
            try:
                extra_row = await db.get_smart_message_by_tg_id(
                    int(chat_id), int(extra_id))
            except Exception:
                extra_row = None
            value = (str(_row_value(extra_row, "caption") or "").strip()
                     or str(_row_value(extra_row, "text") or "").strip())
            if value:
                segment, first = _segment_of(value, "caption", extra_id)
                if first:
                    caption_values.append(value)
                _add_member(segment, extra_id)
        if caption_values:
            caption_text = "\n\n".join(v for v in caption_values if v)
    media = await load_claim_media(
        db, chat_id, tg_id, render_async=render_async, max_chars=max_chars,
        message_ids=image_ids or None, expected_images=len(expected_ids),
        media_wait_seconds=media_wait_seconds)
    has_image = hint_image or bool(expected_ids) or media.image_present
    if expected_ids and not media.image_present and not media.vision_failed:
        media = dataclasses.replace(media, vision_failed=True)
    # §4 (FCT-701): OCR-блок каждого элемента — отдельный носитель тезиса.
    # Повторённый после нормализации текст схлопывается: блок НЕ попадает в
    # текст второй раз, а элемент остаётся членом того же сегмента. При
    # отсутствии повторов склейка блоков байт-в-байт равна ``text_suffix``.
    kept_ocr: list[str] = []
    for element_id, kind, block in (media.element_segments or ()):
        if kind != "ocr_block":
            continue
        segment, first = _segment_of(block, "ocr_block", element_id)
        _add_member(segment, element_id)
        if first:
            kept_ocr.append(block)
    media_suffix = media.text_suffix
    ocr_blocks_present = [block for _element, kind, block
                          in (media.element_segments or ())
                          if kind == "ocr_block"]
    if ocr_blocks_present:
        # Сборка из фактических блоков: без повторов она байт-в-байт равна
        # ``text_suffix``, при повторе — тезис остаётся один раз.
        media_suffix = "\n\n".join(kept_ocr).strip()
        if media.description_suffix:
            media_suffix = (f"{media_suffix}\n\n{media.description_suffix}"
                            .strip() if media_suffix
                            else media.description_suffix)
    text = caption_text
    if media_suffix:
        text = (f"{caption_text}\n\n{media_suffix}".strip()
                if caption_text else media_suffix)
    # TP3/TP8: происхождение пересылки — ТОЛЬКО структурное (`forward_origin`
    # либо сохранённые origin-колонки). Строка display-name — отображение, а
    # не идентичность: персону по имени не устанавливаем.
    origin_type = ""
    origin_sender_uid = None
    forward_chat_id = None
    forward_message_id = None
    forward_display_name = ""
    origin = (getattr(target, "forward_origin", None)
              if target is not None else None)
    if origin is not None:
        sender_user = getattr(origin, "sender_user", None)
        sender_chat = getattr(origin, "sender_chat", None)
        hidden_name = getattr(origin, "sender_user_name", None)
        origin_chat = getattr(origin, "chat", None)
        if sender_user is not None:
            origin_type = "user"
            origin_sender_uid = getattr(sender_user, "id", None)
            forward_display_name = " ".join(
                part for part in (
                    str(getattr(sender_user, "first_name", "") or ""),
                    str(getattr(sender_user, "last_name", "") or ""))
                if part).strip()
        elif isinstance(hidden_name, str) and hidden_name.strip():
            origin_type = "hidden_user"
            forward_display_name = hidden_name.strip()
        elif sender_chat is not None:
            origin_type = "chat"
            forward_chat_id = getattr(sender_chat, "id", None)
            forward_display_name = str(getattr(sender_chat, "title", "") or "")
        elif origin_chat is not None:
            origin_type = "channel"
            forward_chat_id = getattr(origin_chat, "id", None)
            forward_message_id = getattr(origin, "message_id", None)
            forward_display_name = str(getattr(origin_chat, "title", "") or "")
    if not origin_type:
        for row in ([target_row] if target_row is not None else []) + \
                element_rows:
            value = str(_row_value(row, "origin_type") or "").strip()
            if value in ("user", "hidden_user", "chat", "channel"):
                origin_type = value
                origin_sender_uid = _row_value(row, "origin_sender_user_id")
                forward_chat_id = _row_value(row, "origin_chat_id")
                forward_message_id = _row_value(row, "origin_message_id")
                forward_display_name = str(
                    _row_value(row, "origin_display_name") or "")
                break
    if origin_type == "user":
        identity_kind = "public_user"
        identity_uid = origin_sender_uid
    elif origin_type in ("chat", "channel"):
        identity_kind = "public_chat"
        identity_uid = None
    elif origin_type == "hidden_user":
        identity_kind = "hidden_name"
        identity_uid = None
    else:
        # Не пересылка: автор материала — участник чата, сопоставляемый по
        # user_id. Display-name идентичностью не является (FCT-106).
        participant_uid = None
        sender_user_obj = (getattr(target, "from_user", None)
                           if target is not None else None)
        if sender_user_obj is not None:
            participant_uid = getattr(sender_user_obj, "id", None)
        if participant_uid in (None, "", 0):
            for row in [target_row] + element_rows:
                value = _row_value(row, "user_id")
                if value not in (None, "", 0):
                    participant_uid = value
                    break
        if participant_uid in (None, "", 0):
            identity_kind = "unknown"
            identity_uid = None
        else:
            identity_kind = "chat_participant"
            identity_uid = int(participant_uid)
    try:
        identity_uid = (int(identity_uid)
                        if identity_uid not in (None, "", 0) else None)
    except (TypeError, ValueError):
        identity_uid = None
    forward_source = None
    for row in ([target_row] if target_row is not None else []) + element_rows:
        source = str(_row_value(row, "forward_source") or "").strip()
        if not source:
            source = str(_row_value(row, "origin_display_name") or "").strip()
        if source:
            forward_source = source
            break
    # Per-element provenance (FCT-101): порядок — по возрастанию tg id.
    target_elements: list[dict] = []
    seen_element_ids: list[int] = []
    for row in list(album_rows) + (
            [target_row] if target_row is not None
            and tg_id is not None and tg_id not in by_id else []):
        try:
            row_tg = int(_row_value(row, "tg_message_id"))
        except (TypeError, ValueError):
            continue
        if row_tg in seen_element_ids:
            continue
        seen_element_ids.append(row_tg)
        target_elements.append({
            "tg_message_id": row_tg,
            "material": ("image" if _row_is_image(row)
                         else ("caption" if str(_row_value(
                             row, "caption") or "").strip() else "text")),
            "media_group_id": str(_row_value(row, "media_group_id") or ""),
            "origin_type": str(_row_value(row, "origin_type") or ""),
            "origin_sender_user_id": _row_value(
                row, "origin_sender_user_id"),
            "author_user_id": _row_value(row, "user_id"),
        })
    target_elements.sort(key=lambda element: element["tg_message_id"])
    primary_anchor = None
    for segment in claim_segments:
        value = segment.get("anchor_tg_message_id")
        if value not in (None, "", 0):
            try:
                primary_anchor = int(value)
            except (TypeError, ValueError):
                primary_anchor = None
            break
    reply_to_tg_id = None
    reply_obj = (getattr(target, "reply_to_message", None)
                 if target is not None else None)
    reply_value = (getattr(reply_obj, "message_id", None)
                   if reply_obj is not None else None)
    if isinstance(reply_value, int) and not isinstance(reply_value, bool):
        reply_to_tg_id = reply_value
    if reply_to_tg_id is None:
        try:
            reply_to_tg_id = int(_row_value(target_row, "reply_to_id"))
        except (TypeError, ValueError):
            reply_to_tg_id = None
    # M1/M7: цель и происхождение тезиса фиксируются из фактических данных
    # резолвера (а не пересказа). `target_source` может прийти от вызывающего
    # (handler знает вид триггера); иначе — структурный факт публикации.
    resolved_source = str(target_source or "").strip()
    if not resolved_source:
        if media_group_id:
            resolved_source = "linked_media" if attached_via_reply else "album"
        elif has_image:
            resolved_source = "media"
        elif forward_source:
            resolved_source = "forward"
        else:
            resolved_source = "explicit_reply"
    if has_image and not caption_text:
        resolved_origin = "target_media"
    elif caption_text and base:
        resolved_origin = "target_caption" if caption_text != base else "target_text"
    elif caption_text:
        resolved_origin = "target_caption"
    elif media.text_suffix:
        resolved_origin = "target_media"
    else:
        resolved_origin = ""
    return ClaimPublication(
        text=text, caption_text=caption_text, media=media,
        message_ids=tuple(image_ids), media_group_id=media_group_id,
        has_image=has_image, augmented=bool(text) and text != base,
        album_incomplete=album_incomplete, forward_source=forward_source,
        reply_to_tg_id=reply_to_tg_id,
        media_ambiguous=media_ambiguous,
        media_linked_adjacent=bool(adjacent_ids),
        target_chat_id=(int(chat_id) if chat_id not in (None, "", 0) else None),
        target_tg_message_id=tg_id,
        target_source=resolved_source,
        claim_origin=resolved_origin,
        claim_anchor_tg_message_id=(primary_anchor or tg_id),
        claim_anchor_author=str(requester_name or "") or None,
        text_sufficient=text_sufficient,
        association_attempted=association_attempted,
        association_status=association_status,
        association_reason=association_reason,
        association_candidates=association_candidates,
        claim_segments=tuple(claim_segments),
        target_elements=tuple(target_elements),
        forward_origin_type=origin_type,
        forward_sender_user_id=origin_sender_uid,
        forward_chat_id=forward_chat_id,
        forward_message_id=forward_message_id,
        forward_display_name=forward_display_name,
        author_identity_kind=identity_kind,
        author_user_id=identity_uid)


# ── P0-FACTCHECK (§3.6): классы исхода retrieval — сбой ≠ «нет данных» ───────

RETRIEVAL_OK = "ok"
RETRIEVAL_NOT_RUN = "not_run"
RETRIEVAL_BUDGET = "budget_exhausted"
#: FCT-301 (S3→run): продуктовый лимит объёма (запросы/фетчи) — НЕ то же
#: самое, что wall-clock дедлайн: пользовательская оговорка называет предел,
#: который реально сработал, а не «время».
RETRIEVAL_RESOURCE_LIMIT = "resource_limited"
#: FCT-301 (S3→run): 429/квота провайдера — отдельный класс, иначе сбой
#: провайдера читался бы как «поиск ответил, материалов нет».
RETRIEVAL_RATE_LIMIT = "rate_limited"
#: FCT-301 (S3→run): прогон остановлен внешней отменой/остановкой — не
#: отказ провайдеров и не отсутствие материалов.
RETRIEVAL_CANCELLED = "cancelled"
RETRIEVAL_SEARCH_FAILED = "search_failed"
RETRIEVAL_PROCESSING_FAILED = "processing_failed"
RETRIEVAL_INSUFFICIENT = "insufficient_evidence"
# P0-FACTCHECK-CORRECTIVE (§5.1/§5.2): провайдеры ОТВЕТИЛИ, но пригодных
# материалов нет (пустая и/или нерелевантная выдача) — это НЕ «поисковики
# недоступны» и не «самых фактов нет».
RETRIEVAL_NO_RESULTS = "no_usable_results"

#: Класс → существующий reason-код реестра (новые коды не выдумываются:
#: `verdict_from_payload` пропускает только REASON_CODES). `cancelled` в
#: реестре reasons нет: остановка не выдаётся за техническую причину
#: вердикта, её формулирует оговорка (`_RETRIEVAL_CAVEAT`).
_RETRIEVAL_REASON = {
    RETRIEVAL_BUDGET: "deadline_exceeded",
    RETRIEVAL_RESOURCE_LIMIT: "deadline_exceeded",
    RETRIEVAL_RATE_LIMIT: "provider_unavailable",
    RETRIEVAL_SEARCH_FAILED: "provider_unavailable",
    RETRIEVAL_PROCESSING_FAILED: "source_missing",
    RETRIEVAL_INSUFFICIENT: "insufficient_evidence",
    RETRIEVAL_NO_RESULTS: "insufficient_evidence",
}

#: Класс → человеческая оговорка (в uncertainty; НЕ выдуманный вердикт).
_RETRIEVAL_CAVEAT = {
    RETRIEVAL_BUDGET: ("поиск прерван по лимиту времени — проверены не все "
                       "запросы"),
    RETRIEVAL_RESOURCE_LIMIT: ("поиск остановлен по лимиту объёма (число "
                               "запросов/материалов) — проверены не все "
                               "запросы"),
    RETRIEVAL_RATE_LIMIT: ("провайдер ограничил частоту запросов (429) — "
                           "проверены не все запросы"),
    RETRIEVAL_CANCELLED: ("проверка остановлена до завершения — результат "
                          "неполный"),
    RETRIEVAL_SEARCH_FAILED: ("поисковые сервисы не ответили — это "
                              "технический сбой, а не отсутствие фактов"),
    RETRIEVAL_PROCESSING_FAILED: ("поиск дал материалы, но пригодных для "
                                  "проверки выдержек из них не получено"),
    RETRIEVAL_NO_RESULTS: ("поиск ответил, но подходящих для проверки "
                           "материалов не дал — другие подходящие источники "
                           "могли просто не попасть в выдачу"),
}

#: Класс → что честно сказать вербализатору (о состоянии ПОИСКА, не «вся
#: проверка не состоялась» — анализ без поиска продолжается, §2.4).
_RETRIEVAL_SITUATION = {
    RETRIEVAL_BUDGET: ("внешний поиск прерван по лимиту времени — проверены "
                       "не все запросы"),
    RETRIEVAL_RESOURCE_LIMIT: ("внешний поиск остановлен по лимиту объёма — "
                               "проверены не все запросы"),
    RETRIEVAL_RATE_LIMIT: ("провайдер ограничил частоту запросов (429) — "
                           "проверены не все запросы"),
    RETRIEVAL_CANCELLED: ("внешний поиск остановлен до завершения — "
                          "проверены не все запросы"),
    RETRIEVAL_SEARCH_FAILED: ("внешний поиск не удался: поисковые сервисы "
                              "не ответили"),
    RETRIEVAL_PROCESSING_FAILED: ("поиск дал материалы, но пригодных для "
                                  "проверки выдержек из них не получилось"),
    RETRIEVAL_NO_RESULTS: ("поиск ответил, но подходящих материалов не дал"),
}

#: P0-FACTCHECK-CORRECTIVE (§5.1): причина поиска для analyst-payload, когда
#: внешний evidence пуст (человекочитаемо, в <analysis_context>).
_RETRIEVAL_SEARCH_NOTE = {
    RETRIEVAL_BUDGET: "внешний поиск прерван по лимиту времени",
    RETRIEVAL_RESOURCE_LIMIT: "внешний поиск остановлен по лимиту объёма",
    RETRIEVAL_RATE_LIMIT: "провайдер ограничил частоту запросов (429)",
    RETRIEVAL_CANCELLED: "внешний поиск остановлен до завершения",
    RETRIEVAL_SEARCH_FAILED: "поисковые сервисы не ответили (технический "
                             "сбой)",
    RETRIEVAL_PROCESSING_FAILED: "материалы найдены, но пригодных для "
                                 "проверки выдержек из них не получилось",
    RETRIEVAL_NO_RESULTS: "провайдеры ответили, но подходящих материалов не "
                          "дали (пустая или нерелевантная выдача)",
    RETRIEVAL_NOT_RUN: "внешний поиск в этом прогоне не выполнялся",
    RETRIEVAL_INSUFFICIENT: "подходящих внешних материалов не найдено",
}

#: Технические reason-коды retrieval (заголовок «проверка не завершена» в
#: renderer). Содержательный вывод без поиска этот заголовок не получает.
_TECHNICAL_RETRIEVAL_REASONS = frozenset({
    "deadline_exceeded", "provider_unavailable", "source_missing",
})


def _stop_reason_class(stop_reason: str) -> str | None:
    """FCT-301 (S3→run): закрытый код остановки планировщика → публичный класс.

    Единственный источник правды о причине — `RetrievalOutcome.stop_reason`
    (S3 уже различил `cancelled`/`resource_limit`/`global_deadline`/
    `rate_limit`/`provider_timeout`/`providers_unavailable`). Сервис не
    пересчитывает причину своим порядком счётчиков: иначе 429/таймаут с
    соседней пустой попыткой превращались в «провайдеры ответили, материалов
    нет». Пусто/неизвестно → ``None`` (ниже — совместимый разбор счётчиков).
    """
    try:
        from services import factcheck_planner as fsp
        mapping = {
            fsp.STOP_CANCELLED: RETRIEVAL_CANCELLED,
            fsp.STOP_RESOURCE_LIMIT: RETRIEVAL_RESOURCE_LIMIT,
            fsp.STOP_GLOBAL_DEADLINE: RETRIEVAL_BUDGET,
            fsp.STOP_RATE_LIMIT: RETRIEVAL_RATE_LIMIT,
            fsp.STOP_PROVIDER_TIMEOUT: RETRIEVAL_SEARCH_FAILED,
            fsp.STOP_PROVIDERS_UNAVAILABLE: RETRIEVAL_SEARCH_FAILED,
        }
        return mapping.get(str(stop_reason or ""))
    except Exception:          # pragma: no cover — метрики не рвут вердикт
        return None


def classify_retrieval(retrieval) -> str:
    """RetrievalOutcome → класс исхода (§11.2, FC-EVIDENCE-STATUS-01).

    Порядок условий заморожен контрактом (§3.3): технический статус
    объявляется ТОЛЬКО по фактическому сбою стадии, а не по отсутствию
    ссылок/релевантности.

    ``None`` → not_run (внутренний поиск ветки, прежний контракт). Есть
    evidence → ok. Дальше — по фактическим счётчикам стадии:

    FCT-301 (S3→run): при наличии ``stop_reason`` (реальный прогон
    планировщика) класс берётся из закрытого кода остановки — отмена,
    продуктовый лимит объёма, wall-clock дедлайн, 429, таймаут и недоступность
    различимы. Счётчики остаются совместимым путём для контрактов, которые
    `stop_reason` не заполняют (внутренний поиск ветки, тестовые исходы);
    там технический отказ проверяется ДО пустой/нерелевантной выдачи, чтобы
    подтверждённый 429/таймаут не читался как «материалов нет».

    Детали (сколько пустых попыток было рядом) не теряются — они остаются в
    `evidence_diagnostics`, а класс называет материальную причину.

    Бюджет без единого результата → лимит; провайдеры ответили пустой или
    нерелевантной выдачей → «нет подходящих материалов» (НЕ «недоступны»,
    §11.2 п.4/5); запросы упали/не выполнены → «поиск недоступен» (§11.2 п.1);
    материалы были, но извлечение реально сломалось (``fetch_errors>0``) →
    технический класс чтения источника (§11.2 п.3); материалы прочитаны, но
    цитировать нечего → «недостаточно данных» + честная оговорка о
    цитируемости (§11.2 п.6). Детерминированно, без новых вызовов."""
    if retrieval is None:
        return RETRIEVAL_NOT_RUN
    try:
        search_status = str(getattr(retrieval, "search_status", "") or "")
        if bool(getattr(retrieval, "search_blocked", False)):
            return RETRIEVAL_INSUFFICIENT
        refs = tuple(getattr(getattr(retrieval, "evidence_map", None), "refs", ()) or ())
        claims_cov = tuple(getattr(retrieval, "claims", ()) or ())
        any_opened = any(
            bool(getattr(e, "opened", False))
            for cov in claims_cov
            for e in (getattr(cov, "evidence", ()) or ()))
        if refs and (any_opened or search_status not in
                     ("source_unreadable", "source_extract_failed")):
            return RETRIEVAL_OK
        if refs and search_status in ("source_unreadable",
                                      "source_extract_failed"):
            return RETRIEVAL_PROCESSING_FAILED
        attempted = int(getattr(retrieval, "queries_attempted", 0) or 0)
        used = int(getattr(retrieval, "queries_used", 0) or 0)
        failures = int(getattr(retrieval, "provider_failures", 0) or 0)
        empties = int(getattr(retrieval, "empty_results", 0) or 0)
        irrelevant = int(getattr(retrieval, "irrelevant_results", 0) or 0)
        fetch_errors = int(getattr(retrieval, "fetch_errors", 0) or 0)
        timeouts = int(getattr(retrieval, "provider_timeouts", 0) or 0)
        rate_limits = int(getattr(retrieval, "rate_limits", 0) or 0)
        cancelled = bool(getattr(retrieval, "cancelled", False))
        if cancelled:
            return RETRIEVAL_CANCELLED
        # FCT-301: реальный прогон различает причину сам. Пределы (лимит
        # объёма/дедлайн) и отказы провайдера классифицируются только когда
        # пригодных результатов нет: частичный успех остаётся прежним
        # (evidence → ok, материалы без ссылок → ограничение цитируемости).
        if used == 0:
            mapped = _stop_reason_class(
                str(getattr(retrieval, "stop_reason", "") or ""))
            if mapped is not None:
                return mapped
        if getattr(retrieval, "budget_exhausted", False) and used == 0:
            return RETRIEVAL_BUDGET
        if used == 0 and failures > 0:
            # Технический отказ материальнее соседней пустой выдачи: 429 без
            # таймаутов → отдельный класс; таймаут/общий отказ → недоступность.
            if rate_limits and not timeouts:
                return RETRIEVAL_RATE_LIMIT
            return RETRIEVAL_SEARCH_FAILED
        if used == 0 and (empties > 0 or irrelevant > 0):
            # §11.2 п.4/5: провайдеры ОТВЕТИЛИ — техсбоя нет
            return RETRIEVAL_NO_RESULTS
        if used == 0 and (attempted > 0 or failures > 0):
            return RETRIEVAL_SEARCH_FAILED
        if used > 0 and fetch_errors > 0:
            # §11.2 п.3: единственный законный повод сказать «материалы не
            # удалось разобрать» — реальная ошибка извлечения/парсинга.
            return RETRIEVAL_PROCESSING_FAILED
        if used > 0:
            # §11.2 п.6: материалы прочитаны, проверяемых ссылок нет.
            return RETRIEVAL_NO_RESULTS
    except Exception:          # pragma: no cover — метрики не рвут вердикт
        return RETRIEVAL_NOT_RUN
    return RETRIEVAL_INSUFFICIENT


#: §11.3: неизвестное значение не изображается нулём.
_DIAG_UNKNOWN = "н/д"


def _diag_count(value) -> int | str:
    """Счётчик из реального значения; отсутствующее — «нет данных»."""
    if value is None:
        return _DIAG_UNKNOWN
    try:
        return int(value)
    except (TypeError, ValueError):
        return _DIAG_UNKNOWN


def evidence_diagnostics(*, retrieval, retrieval_state: str,
                         evidence, verdict, delivery=None) -> dict:
    """§11.3: диагностика ОДНОГО прогона из фактических значений.

    Ничего не вычисляется «по аналогии»: если счётчика в этой ветке нет —
    пишется «нет данных», а не 0. Текстов тезиса/чатов здесь нет (§7)."""
    claims = tuple(getattr(retrieval, "claims", ()) or ())
    known = retrieval is not None
    fetch_errors = (int(getattr(retrieval, "fetch_errors", 0) or 0)
                    if known else None)
    opened = (sum(int(getattr(c, "opened", 0) or 0) for c in claims)
              if known else None)
    extract_attempts = (opened + (fetch_errors or 0)
                        if opened is not None else None)
    # Реальные счётчики стадии: один элемент `provider_status` = одна попытка
    # провайдера; `candidates` = сколько строк выдачи было получено.
    provider_attempts = (sum(len(tuple(getattr(c, "provider_status", ()) or ()))
                             for c in claims) if known else None)
    documents = (sum(int(getattr(c, "candidates", 0) or 0) for c in claims)
                 if known else None)
    citable = len([r for r in (evidence or ()) if r.get("url")])
    delivery_meta = delivery.as_meta() if delivery is not None else {}
    return {
        "source_query_count": _diag_count(
            getattr(retrieval, "queries_attempted", None) if known else None),
        "provider_attempts": _diag_count(provider_attempts),
        "provider_failures": _diag_count(
            getattr(retrieval, "provider_failures", None) if known else None),
        "documents_retrieved": _diag_count(documents),
        "queries_with_results": _diag_count(
            getattr(retrieval, "queries_used", None) if known else None),
        "extract_attempts": _diag_count(extract_attempts),
        "extract_successes": _diag_count(opened),
        "extract_failures": _diag_count(fetch_errors),
        "empty_results": _diag_count(
            getattr(retrieval, "empty_results", None) if known else None),
        "irrelevant_results": _diag_count(
            getattr(retrieval, "irrelevant_results", None) if known else None),
        # FCT-301 (S3→run): технические исходы различимы и в диагностике
        # прогона, а не только в coverage частей. Только счётчики/флаг.
        "provider_timeouts": _diag_count(
            getattr(retrieval, "provider_timeouts", None) if known else None),
        "rate_limits": _diag_count(
            getattr(retrieval, "rate_limits", None) if known else None),
        "cancelled": (bool(getattr(retrieval, "cancelled", False))
                      if known else _DIAG_UNKNOWN),
        "source_unreadable": _diag_count(
            getattr(retrieval, "source_unreadable", None) if known else None),
        "source_extract_failed": _diag_count(
            getattr(retrieval, "source_extract_failed", None)
            if known else None),
        "off_topic_sources_dropped": _diag_count(
            getattr(retrieval, "off_topic_sources_dropped", None)
            if known else None),
        "relevant_evidence_count": _diag_count(
            getattr(retrieval, "refs_collected", None) if known else None),
        "citable_evidence_count": citable,
        "budget_exhausted": (bool(getattr(retrieval, "budget_exhausted", False))
                             if known else _DIAG_UNKNOWN),
        "fetch_skipped_deadline": _diag_count(
            getattr(retrieval, "fetch_skipped_deadline", None)
            if known else None),
        # S15: точка остановки поиска и пропущенные из-за бюджета операции —
        # durable-след прогона (прод-случай tfr-d4f381867a884cbd: поиск был
        # прерван лимитом, но stage_trace показывал "success").
        "stop_reason": (str(getattr(retrieval, "stop_reason", "") or "")
                        if known else _DIAG_UNKNOWN),
        "fetch_skipped_budget": _diag_count(
            getattr(retrieval, "fetch_skipped_budget", None)
            if known else None),
        "retrieval_class": str(retrieval_state or ""),
        "technical_reason": str(getattr(verdict, "reason", "") or ""),
        # FC-07.1 (corrective 05.11.2026): все attempted queries прогона —
        # в приватной диагностике под correlation_id события (emit_evidence_
        # diagnostics); это деперсонализированные поисковые строки, а не
        # текст приватного чата. Причины отказа кандидатов — счётчиками
        # off_topic/stale/irrelevant выше; цепочка claim_id → evidence_id →
        # verdict живёт в coverage/parts прогона (record_temporal_run).
        "attempted_queries": [
            str(q)[:160] for q in
            (tuple(getattr(retrieval, "attempted_queries", ()) or ())
             if known else ())][:16],
        # S15-FC-EVIDENCE: фактическая доставка evidence в модель — числа и
        # маршрут (R17: без текстов и ключей). divergence БД↔payload виден как
        # delivered_rows vs citable_evidence_count.
        "evidence_delivery": delivery_meta,
        "search_status": (str(getattr(retrieval, "search_status", "") or "")
                          if known else _DIAG_UNKNOWN),
        "search_blocked": (bool(getattr(retrieval, "search_blocked", False))
                           if known else _DIAG_UNKNOWN),
        "search_block_reason": (str(getattr(retrieval, "search_block_reason",
                                               "") or "") if known else _DIAG_UNKNOWN),
        "provider_calls": [
            {"provider": str(c.get("provider") or ""),
             "outcome": str(c.get("outcome") or ""),
             "reason": str(c.get("reason") or ""),
             "query": str(c.get("query") or "")[:160]}
            for c in tuple(getattr(retrieval, "provider_calls", ()) or ())
            if isinstance(c, dict)
        ] if known else _DIAG_UNKNOWN,
    }


def emit_evidence_diagnostics(*, chat_id: int | None, retrieval,
                              retrieval_state: str, evidence, verdict,
                              pipeline_run_id: str | None = None,
                              delivery=None) -> dict:
    """§11.3: одно событие диагностики на прогон (fail-open)."""
    fields = evidence_diagnostics(retrieval=retrieval,
                                  retrieval_state=retrieval_state,
                                  evidence=evidence, verdict=verdict,
                                  delivery=delivery)
    try:
        from services import mca_events
        mca_events.emit_mca_event(
            "factcheck_diagnostics",
            outcome="success" if evidence else "skipped", level="INFO",
            component="factcheck.evidence", chat_id=chat_id,
            pipeline_run_id=str(pipeline_run_id or "") or None,
            entity_ids=fields)
    except Exception:      # pragma: no cover — событие не рвёт вердикт
        logger.debug("[factcheck] diagnostics event failed", exc_info=True)
    return fields


def envelope_retrieval_state(*, evidence, retrieval, results_text: str,
                             internal_failure_cause: str | None) -> str:
    """Класс исхода retrieval на envelope-пути (единая точка, §11.2).

    Порядок заморожен контрактом §3.3: существует документированная
    evidence-карта → ok; иначе — по фактическим метрикам стадии. Отдельно
    (ES-2): «внутренний поиск что-то нашёл, ссылок нет» — это ограничение
    цитируемости, а НЕ доказанный сбой парсинга."""
    if evidence:
        return RETRIEVAL_OK
    if retrieval is not None:
        return classify_retrieval(retrieval)
    if str(results_text or "").strip():
        return RETRIEVAL_NO_RESULTS
    # FCT-301: причина внутреннего поиска ветки (`AllSearchEnginesFailedException
    # .reason`) уже различима в агрегаторе — лимит/429/таймаут не выдаются за
    # недоступность провайдеров. Пустая/нерелевантная выдача — по-прежнему
    # «провайдеры ответили, материалов нет».
    cause = str(internal_failure_cause or "")
    if cause in ("empty_results", "irrelevant_results"):
        return RETRIEVAL_NO_RESULTS
    if cause == "budget":
        return RETRIEVAL_BUDGET
    if cause == "rate_limit":
        return RETRIEVAL_RATE_LIMIT
    if cause:
        return RETRIEVAL_SEARCH_FAILED
    return RETRIEVAL_NOT_RUN


def emit_target_trace(publication, *, chat_id=None, trigger_tg_message_id=None,
                      delivery_reply_to=None, envelope=None,
                      extra: dict | None = None, route: str = "",
                      component: str = "factcheck.target") -> dict:
    """§10.3/§11.3: трасса цели/медиа/claim из фактического состояния.

    Только коды и ID; текстов реплик, снимков и base64 здесь нет. Пустое
    значение означает «резолвер этого не устанавливал» — не подставляем
    правдоподобный флаг."""
    fields: dict = {}
    if publication is not None:
        try:
            fields.update(publication.trace_fields())
        except Exception:      # pragma: no cover — трасса не рвёт ответ
            logger.debug("[factcheck] trace fields failed", exc_info=True)
    fields.update({
        "route": str(route),
        "trigger_tg_message_id": trigger_tg_message_id,
        "delivery_reply_to": delivery_reply_to,
    })
    if envelope is not None and publication is not None:
        # I3 (§1.5): вердикт и поиск читают РОВНО текст публикации.
        fields["envelope_claim_matches_publication"] = bool(
            str(getattr(envelope, "claim_text", "")) == str(publication.text))
        fields["envelope_target_matches_publication"] = bool(
            getattr(envelope, "target_tg_message_id", None)
            == publication.target_tg_message_id)
        fields["claim_anchor_tg_message_id"] = getattr(
            envelope, "claim_anchor_tg_message_id", None)
    if extra:
        fields.update(extra)
    try:
        logger.info("[factcheck_target] %s | chat=%s | %s", route or "-",
                    chat_id, " | ".join(f"{key}={fields[key]}"
                                        for key in sorted(fields)))
    except Exception:          # pragma: no cover
        pass
    try:
        from services import mca_events
        mca_events.emit_mca_event(
            "factcheck_target", outcome="success", level="INFO",
            component=component, chat_id=chat_id, entity_ids=fields)
    except Exception:          # pragma: no cover — событие не рвёт ответ
        logger.debug("[factcheck] target trace event failed", exc_info=True)
    return fields


def _server_parts(envelope, evidence) -> tuple:
    """Formal parts from the server decomposition when model parts are absent.

    No term-overlap scoring: only claim text/ID and honest insufficient
    verdict; evidence links are assigned by model assessments/coverage, never
    by keyword matching here.
    """
    try:
        from services import temporal_factcheck as tf
        parts = list(tf.decompose_claim(envelope))
    except Exception:
        return ()
    if len(parts) < 2:
        return ()
    return tuple({
        "part_id": part.part_id,
        "text": part.text,
        "factual_verdict": "insufficient_evidence",
        "evidence_refs": [],
    } for part in parts)
def _verdict_is_substantive(verdict) -> bool:
    """Содержательный вывод: положительный enum на верхнем уровне или хотя
    бы в одной части (§7.2: содержательный анализ и его отсутствие —
    разные ситуации вербализации)."""
    try:
        if verdict.factual_verdict in ("supported", "refuted", "mixed"):
            return True
        return any(isinstance(p, dict) and p.get("factual_verdict")
                   in ("supported", "refuted", "mixed")
                   for p in (verdict.parts or ()))
    except Exception:          # pragma: no cover — метаданные не рвут вердикт
        return False


# ── S16-FC-FINALIZE: ответ по предмету, честный частичный результат ─────────
#
# Owner §9.1-9.4 (FACTCHECK-REQUEST-INTEGRITY v2). Здесь НЕТ нового жанра,
# третьей LLM-стадии или markdown-шаблона: те же данные вердикта получают
# честные поля для СУЩЕСТВУЮЩИХ стадий (аналитик/валидатор/вербализатор), а
# детерминированная деградация (вербализатор недоступен) перестаёт быть
# заглушкой, когда материалы уже собраны.

#: Статусы части, при которых часть ТЕХНИЧЕСКИ не проверена (не «нет данных»).
#: Единственный владелец формулировок — существующий `CLAIM_STATUS_HUMAN`.
_PART_TECHNICAL_STATUSES = frozenset({
    "source_extract_failed", "provider_error", "deadline_exceeded",
    "search_not_started", "claim_unidentified",
})


def _distinct_text(text, *others) -> str:
    """Непустой текст, если он не дублирует уже переданные поля (без обрезки)."""
    value = " ".join(str(text or "").split())
    if not value:
        return ""
    norm = value.casefold()
    for other in others:
        if norm == " ".join(str(other or "").split()).casefold():
            return ""
    return value


def _search_boundary_situation(retrieval, evidence) -> str:
    """Остановка поиска бюджетом/дедлайном при НЕПУСТОМ evidence (owner §9.3).

    ``classify_retrieval`` законно возвращает ``ok`` при любом evidence, поэтому
    техническая граница поиска иначе не доходит до финализации: пользователь
    видит обычный вердикт или «недостаточно данных», но не «часть источников
    не проверена». Тот же факт уже передаётся аналитику
    (``_evidence_context_note``); здесь — человеческая формулировка для
    вербализатора и детерминированного частичного ответа.
    """
    if retrieval is None or not evidence:
        return ""
    exhausted = bool(getattr(retrieval, "budget_exhausted", False))
    skipped = int(getattr(retrieval, "fetch_skipped_budget", 0) or 0) \
        + int(getattr(retrieval, "fetch_skipped_deadline", 0) or 0)
    if not exhausted and skipped <= 0:
        return ""
    return ("внешний поиск остановлен ограничением бюджета/времени — часть "
            "доступных источников не проверена")


def _part_text(part: dict) -> str:
    return " ".join(str(part.get("text") or part.get("note") or "").split())


def _host_of(url: str) -> str:
    try:
        return str(urlsplit(str(url or "")).hostname or "").removeprefix("www.")
    except Exception:      # pragma: no cover — URL не рвёт частичный ответ
        return ""


def partial_inventory(verdict, evidence=(), *, search_boundary: str = "",
                      max_collected: int = 3) -> dict:
    """Честное разделение уже полученного результата (owner §9.3).

    Классы: подтверждённое / опровергнутое / подтверждённое частично /
    недостаточно подтверждённое / технически непроверенное. Часть без
    содержательного вердикта НЕ получает придуманный статус: она честно
    относится к технически непроверенным. Когда разбора частей нет, но
    материалы уже собраны, перечисляются только ФАКТИЧЕСКИ полученные
    выдержки (не выводы). Ничего не выдумывается.
    """
    buckets: dict[str, list[str]] = {
        "confirmed": [], "refuted": [], "partial": [],
        "insufficient": [], "technical": [],
    }
    collected: list[dict] = []
    seen_texts: set[str] = set()
    for part in tuple(getattr(verdict, "parts", ()) or ()):
        if not isinstance(part, dict):
            continue
        text = _part_text(part)
        if not text:
            continue
        norm_key = " ".join(text.casefold().split())
        if norm_key in seen_texts:
            continue
        seen_texts.add(norm_key)
        status = str(part.get("status_detail") or "")
        factual = str(part.get("factual_verdict") or "")
        if status in _PART_TECHNICAL_STATUSES:
            buckets["technical"].append(text)
        elif factual in ("supported", "refuted", "mixed"):
            buckets[{"supported": "confirmed", "refuted": "refuted",
                     "mixed": "partial"}[factual]].append(text)
        elif factual == "insufficient_evidence":
            buckets["insufficient"].append(text)
        else:
            buckets["technical"].append(text)
    if not any(buckets.values()):
        for row in tuple(evidence or ())[:max(1, int(max_collected))]:
            if not isinstance(row, dict):
                continue
            support = " ".join(str(row.get("support") or "").split())
            if not support:
                continue
            collected.append({
                "host": _host_of(str(row.get("url") or "")),
                "text": support[:160].rstrip() + ("…" if len(support) > 160
                                                  else ""),
            })
    if search_boundary:
        buckets["technical"].append(search_boundary)
    return {
        "confirmed": buckets["confirmed"],
        "refuted": buckets["refuted"],
        "partial": buckets["partial"],
        "insufficient": buckets["insufficient"],
        "technical": buckets["technical"],
        "collected": collected,
    }


def partial_inventory_has_content(inventory: dict) -> bool:
    """Есть ли в инвентаре содержательный частичный результат.

    Перечисление одних лишь «недостаточно подтверждённых» частей без evidence
    и без технической границы — это НЕ частичный результат: там остаётся
    существующая короткая честная граница (``limit_note``), а не список
    пунктов ради объёма (owner §9.3).
    """
    return any(inventory.get(key) for key in
               ("confirmed", "refuted", "partial", "technical", "collected"))


_PARTIAL_LABELS = (
    ("confirmed", "Подтверждено"),
    ("refuted", "Опровергнуто"),
    ("partial", "Подтверждено частично"),
    ("insufficient", "Недостаточно подтверждено"),
    ("technical", "Технически не проверено"),
)


def partial_inventory_lines(inventory: dict, *, search_boundary: str = ""
                            ) -> list[str]:
    """Человеческие строки частичного результата (без нового шаблона).

    Граница поиска не повторяется второй раз, если уже названа в открывающей
    фразе (тот же принцип «ограничение один раз», что у renderer'а §7.3).
    """
    lines: list[str] = []
    for key, label in _PARTIAL_LABELS:
        rows = list(inventory.get(key) or ())
        if key == "technical" and search_boundary \
                and rows == [search_boundary]:
            continue
        if not rows:
            continue
        lines.append(label + ": " + rows[0])
        for row in rows[1:]:
            lines.append(f"• {row}")
    collected = inventory.get("collected") or []
    if collected:
        rows = []
        for row in collected:
            host = str(row.get("host") or "")
            text = str(row.get("text") or "")
            rows.append(f"• {text}" + (f" ({host})" if host else ""))
        lines.append("Уже собрано:\n" + "\n".join(rows))
    return lines


# ── Служебные метки и идентификаторы НЕ выходят в пользовательскую речь ──────
# S16-FC-FINALIZE / SFC-10-06 (owner §10.6): служебные enum, внутренние схемы,
# технические идентификаторы и сырые контейнеры (OCR-контекст) не должны
# заменять нормальный ответ. Чистка — на границе пользовательской речи; факты
# не меняются.

_SERVICE_FIELD_RE = re.compile(
    r"\b(?:factual_verdict|temporal_status|reason_code|evidence_refs|"
    r"claim_id|part_id|plan_version|gate_version|subject_version|"
    r"resolved_by|evidence_id|support_truncated|as_of|uncertainty)\s*[=:]\s*"
    r"[\"']?[\w./:%+\-]+[\"']?", re.IGNORECASE)
_SERVICE_ENUM_RE = re.compile(
    r"\b(?:insufficient_evidence|old_but_valid|misleading_reuse|"
    r"source_extract_failed|provider_unavailable|deadline_exceeded|"
    r"search_not_started|claim_unidentified|validator_suppressed|"
    r"evidence_insufficient_for_exact_number|evidence_conflicting|"
    r"no_relevant_sources|source_missing|not_run)\b")
_SERVICE_ID_RE = re.compile(r"\b(?:ev-\d+|claim[_-][A-Za-z0-9_-]+|"
                            r"part[_-]p?\d+|p\d+|c\d+)\b")
#: Service labels are removed only together with an adjacent service ID
#: ("claim c1", "part p2"); standalone words like "claim" may be real content.
_SERVICE_LABEL_ID_RE = re.compile(
    r"\b(?:claim|claims|part|parts)\s+(?:ev-\d+|claim[_-][A-Za-z0-9_-]+|"
    r"part[_-]p?\d+|p\d+|c\d+)\b", re.IGNORECASE)
_SERVICE_OCR_RE = re.compile(r"\bOCR\b", re.IGNORECASE)

#: Единый список служебных/сырых контейнеров. Имена — внутренние блоки
#: пайплайна и источники сырых дампов (OCR/vision/tool/debug), которые не
#: являются пользовательской речью. Контейнер удаляется ВМЕСТЕ с содержимым:
#: вырезать только теги недостаточно (S16 ревью: сырой OCR-текст оставался).
_SERVICE_CONTAINER_NAMES = (
    "chat_context|analysis_context|claim_coverage|evidence_delivery|"
    "temporal_context|claim_parts|evidence|bot_knowledge|reply_chains|"
    "user_hint|search_results|verdict_draft|original_material|user_request|"
    "form_request|chat_time_context|raw|ocr|ocr_text|vision|image_context|"
    "media_context|tool_context|service_context|internal|debug|trace|"
    "diagnostics|payload|schema"
)
_SERVICE_BLOCK_RE = re.compile(
    rf"<\s*(?P<tag>{_SERVICE_CONTAINER_NAMES})\b[^>]*>.*?"
    rf"<\s*/\s*(?P=tag)\s*>",
    re.IGNORECASE | re.DOTALL)
#: Незакрытый служебный контейнер: его содержимое нельзя публиковать, поэтому
#: вырезается до конца абзаца/текста (закрывающий тег потерян/обрезан).
_SERVICE_OPEN_RE = re.compile(
    rf"<\s*(?:{_SERVICE_CONTAINER_NAMES})\b[^>]*>", re.IGNORECASE)
_SERVICE_TAG_RE = re.compile(
    rf"</?\s*(?:{_SERVICE_CONTAINER_NAMES})\b[^>]*>", re.IGNORECASE)


def _drop_unclosed_service_containers(text: str) -> str:
    """Удалить незакрытые служебные контейнеры вместе с их содержимым.

    Вызывается ПОСЛЕ удаления закрытых блоков: остаток открывающего тега
    означает потерянный/обрезанный close-tag. Содержимое такого блока —
    внутренние данные, а не ответ; удаляем до пустой строки (конец абзаца) или
    до конца текста. Обычная речь, где имя тега упомянуто без ``<``, не
    затрагивается.
    """
    while True:
        match = _SERVICE_OPEN_RE.search(text)
        if match is None:
            return text
        tail = text[match.end():]
        boundary = re.search(r"\n\s*\n", tail)
        end = match.end() + (boundary.end() if boundary else len(tail))
        text = text[:match.start()] + " " + text[end:]


def strip_service_tokens(text: str) -> str:
    """Убрать служебные метки/идентификаторы/контейнеры из пользовательской речи.

    Применяется к тексту, который готовится к публикации (вербализатор и
    legacy-финализация), ДО проверки чисел: иначе идентификатор ``ev-1``
    выглядел «непроверенным числом» и заменял живой ответ формализованным
    отчётом. Обычная русская речь, цифры фактов и ссылки не затрагиваются;
    чистка идемпотентна и не бросает.
    """
    out = str(text or "")
    if not out:
        return out
    cleaned = _SERVICE_BLOCK_RE.sub(" ", out)
    cleaned = _drop_unclosed_service_containers(cleaned)
    cleaned = _SERVICE_TAG_RE.sub(" ", cleaned)
    cleaned = _SERVICE_FIELD_RE.sub(" ", cleaned)
    cleaned = _SERVICE_ENUM_RE.sub(" ", cleaned)
    cleaned = _SERVICE_LABEL_ID_RE.sub(" ", cleaned)
    cleaned = _SERVICE_ID_RE.sub(" ", cleaned)
    cleaned = _SERVICE_OCR_RE.sub(" ", cleaned)
    if cleaned == out:
        return out
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([;,.!?])", r"\1", cleaned)
    cleaned = re.sub(r"[;:,]{2,}", ";", cleaned)
    cleaned = re.sub(r"(?m)^[\s;,]+$", "", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    cleaned = re.sub(r"^[\s;,:.]+", "", cleaned)
    cleaned = re.sub(r"[\s;,]+$", "", cleaned)
    normalized_in = " ".join(out.split())
    cleaned_norm = " ".join(cleaned.split())
    from services.factcheck_semantics import is_formatting_separator
    if normalized_in and (not cleaned_norm
                          or is_formatting_separator(cleaned_norm)):
        # После удаления служебных меток не осталось содержимого (только
        # разделители/пусто) — служебный дамп не публикуется. Алфавит текста
        # не проверяется: любой реальный язык/письменность сохраняются.
        logger.info("[factcheck] service-only answer rejected | chars=%d",
                    len(normalized_in))
        return ""
    logger.info("[factcheck] service tokens stripped | chars=%d->%d",
                len(normalized_in), len(cleaned_norm))
    return cleaned.strip()


# ── ASAP-FC-EVIDENCE-STYLE-02 §3/§4: покрытие ПО КАЖДОМУ claim ──────────────
# Сервер не выдумывает подтверждение: роль/итог берутся из retrieval-слоя
# (claim → привязанные EvidenceRef с ролью), модель сохраняет право не
# подтверждать часть. Задача этой стадии — не потерять подтверждённые части
# и дать КАЖДОМУ пробелу конкретную причину вместо общего «данных
# недостаточно».

#: §4: детализированный исход → человеческая формулировка (публичная речь
#: различает технический сбой, отсутствие источников и недоказанное число).
CLAIM_STATUS_HUMAN = {
    "verified": "источник подтверждает",
    "refuted": "источники утверждают обратное",
    "partial": "подтверждено частично",
    "evidence_conflicting": "источники расходятся",
    "evidence_insufficient_for_exact_number":
        "конкретное число/сумма не подтверждены",
    "no_relevant_sources": "подходящих источников не нашлось",
    "source_extract_failed": "источник не удалось открыть (технический исход)",
    "provider_error": "поиск не ответил — технический сбой",
    "deadline_exceeded": "поиск прерван по лимиту времени",
    "search_not_started": "пункт не проверялся",
    "claim_unidentified": "проверяемая часть не опознана",
}

_CLAIM_POSITIVE = ("supported", "refuted", "mixed")


def _part_text_key(text) -> str:
    """Нормализованный ключ текста части (для сопоставления с claim)."""
    return re.sub(r"\s+", " ", str(text or "").strip().lower())[:80]


def _claim_part_match(part: dict, claim) -> bool:
    """P0-R05-FC: match ONLY by server-assigned claim/part ID.

    No text/prefix/number similarity: reordered, paraphrased or extra model
    parts cannot transfer verdicts between claims.
    """
    part_id = str(part.get("part_id") or part.get("claim_id") or "")
    claim_id = str(getattr(claim, "claim_id", "") or "")
    return bool(part_id and claim_id and part_id == claim_id)



def _claim_assertion_unresolved(claim) -> bool:
    """FCT-113: тип утверждения ВАЖЕН, но не установлен.

    `assertion_signal` выставляется планировщиком только для структурных
    маршрутов, где тип влияет на смысл вывода (цитата без атрибуции). Обычный
    факт (source=literal) unknown-типом не блокируется: его проверяет evidence,
    а не тип утверждения."""
    try:
        from services.factcheck_planner import ASSERTION_KIND_UNKNOWN
        kind = str(getattr(claim, "assertion_kind", "")
                   or ASSERTION_KIND_UNKNOWN)
        if kind != ASSERTION_KIND_UNKNOWN:
            return False
        marker = getattr(claim, "assertion_sensitive", None)
        return bool(marker()) if callable(marker) else False
    except Exception:          # pragma: no cover — метаданные не рвут вердикт
        return False


def claim_payload_rows(coverage) -> list[dict]:
    """Компактные строки покрытия для payload вербализатора (§5: подача)."""
    rows: list[dict] = []
    for cov in coverage or ():
        claim = getattr(cov, "claim", None)
        rows.append({
            "claim_id": str(getattr(claim, "claim_id", "") or ""),
            "text": str(getattr(claim, "text", "") or ""),
            "outcome": str(getattr(cov, "outcome", "") or ""),
            "search_status": str(getattr(cov, "search_status", "") or ""),
            "status": CLAIM_STATUS_HUMAN.get(
                str(getattr(cov, "status_detail", "") or ""), ""),
            "gap": str(getattr(cov, "gap_note", "") or ""),
            "sources": len([e for e in (getattr(cov, "evidence", ()) or ())
                            if getattr(e, "role", "") in
                            ("supports", "contradicts", "qualifies")]),
        })
    return rows


def _coverage_has_direct_support(cov) -> bool:
    """True when coverage contains an opened supporting role that is not
    marked indirect. FC-04.7 still downgrades partial coverage with only
    indirect/qualifies evidence even when the model supplied bound refs."""
    for ev in getattr(cov, "evidence", ()) or ():
        role = str(getattr(ev, "role", "") or "")
        strength = str(getattr(ev, "strength", "") or "")
        if role in ("supports", "qualifies") and strength != "indirect":
            return True
    return False


def _independent_support_chain_count(evidence) -> int:
    """Count distinct independent chains/groups among supporting evidence.

    Same independence_group (or same URL/ID when grouped) is one chain; rows
    marked independent=False never add a chain. Server-owned formal count, no
    text/phrase heuristics.
    """
    chains: set[str] = set()
    for ev in evidence or ():
        if str(getattr(ev, "role", "") or "") != "supports":
            continue
        if not bool(getattr(ev, "independent", True)):
            continue
        # Independence is counted only from model-declared origin groups;
        # different URLs or missing provenance markup do not establish it.
        group = str(getattr(ev, "independence_group", "") or "").strip()
        if group:
            chains.add(group)
    return len(chains)


def _claim_independence_requirement(claim) -> int | None:
    """Model-marked requirement: number of distinct independent chains needed.

    Returns None when the claim does not assert independence. Model supplies
    the flag/count structurally; server enforces it without phrase lists.
    """
    requires = False
    for name in ("requires_independent_sources", "independence_claim"):
        val = getattr(claim, name, False)
        if isinstance(val, bool):
            requires = requires or val
        elif isinstance(val, (int, float)) and not isinstance(val, bool) \
                and int(val) > 0:
            requires = True
    if not requires:
        return None
    for name in ("required_independent_sources",
                 "independence_required_count"):
        val = getattr(claim, name, None)
        if isinstance(val, (int, float)) and not isinstance(val, bool) \
                and int(val) > 0:
            return int(val)
    # No concrete number asserted by the model -> no imposed threshold.
    return None


def _basis_marked(uncertainty, known_claim_ids=None) -> bool:
    """Validated structured formal-basis marker (free-text basis ignored)."""
    from services.factcheck_semantics import structured_basis_marked
    return structured_basis_marked(
        uncertainty, known_claim_ids=known_claim_ids)


def merge_claim_coverage(verdict: tf.TemporalVerdict, coverage, evidence
                         ) -> tf.TemporalVerdict:
    """Merge model verdict with server claim coverage strictly by IDs.

    Server semantic assessments produce coverage outcomes/roles; this merge is
    authoritative for per-claim verdicts, links and gaps.  Model parts are
    matched only by server claim_id; extra/reordered/foreign parts cannot
    transfer verdicts.  No lexical quote/metric gates live here: quote/IDs/
    numeric integrity are validated earlier by the semantic contract.

    Precedence preserved:
    * validator-downgraded part/top is never re-escalated by coverage;
    * model analytical/basis parts with no server evidence remain intact;
    * an assertion-kind-sensitive claim whose type is structurally unresolved
      cannot produce a positive verdict (FCT-113/FCT-192).
    """
    from services.factcheck_planner import (
        CLAIM_OUTCOME_CONFIRMED, CLAIM_OUTCOME_REFUTED,
        CLAIM_OUTCOME_CONFLICTING, CLAIM_OUTCOME_PARTIAL,
        CLAIM_OUTCOME_TO_VERDICT,
    )
    cov_list = tuple(coverage or ())
    if not cov_list:
        return verdict
    uncertainty = dict(verdict.uncertainty or {})
    model_factual = str(verdict.factual_verdict or "")
    model_parts = [dict(p) for p in (verdict.parts or ())
                   if isinstance(p, dict)]
    model_positive = model_factual in _CLAIM_POSITIVE or any(
        str(p.get("factual_verdict") or "") in _CLAIM_POSITIVE
        for p in model_parts)
    existing = {}
    for part in model_parts:
        pid = str(part.get("claim_id") or part.get("part_id") or "")
        if pid and pid not in existing:
            existing[pid] = part
    cov_claim_ids = {
        str(getattr(getattr(cov, "claim", None), "claim_id", "") or "")
        for cov in cov_list}
    cov_claim_ids.discard("")
    from services.factcheck_semantics import structured_basis_claim_ids
    basis_ids = structured_basis_claim_ids(
        uncertainty, known_claim_ids=(cov_claim_ids | set(existing)) or None)
    extra_evidence = tuple(evidence or ())
    no_server_evidence = (
        not any(getattr(cov, "evidence", ()) for cov in cov_list)
        and not extra_evidence)
    has_contrary_coverage = any(
        str(getattr(cov, "outcome", "") or "") in (
            CLAIM_OUTCOME_REFUTED, CLAIM_OUTCOME_CONFLICTING)
        for cov in cov_list)
    unresolved = False
    merged_parts: list[dict] = []
    basis_external: dict[str, bool] = {}

    def _row_linked_to_claim(row, cid: str) -> bool:
        if not isinstance(row, dict):
            return False
        raw_ids = row.get("claim_ids")
        if isinstance(raw_ids, (list, tuple)) and cid in {
                str(x) for x in raw_ids}:
            return True
        raw_part = row.get("claim_part")
        if isinstance(raw_part, str) and raw_part:
            if raw_part.startswith("["):
                try:
                    parsed = json.loads(raw_part)
                    if isinstance(parsed, list) and cid in {
                            str(x) for x in parsed}:
                        return True
                except Exception:
                    pass
            elif raw_part == cid:
                return True
        return False

    def _has_external_evidence(cov, base_part: dict, bound_ids) -> bool:
        if getattr(cov, "evidence", ()) or bound_ids:
            return True
        if base_part.get("evidence_refs") or base_part.get("evidence_quotes"):
            return True
        if str(getattr(cov, "outcome", "") or "") in (
                CLAIM_OUTCOME_CONFIRMED, CLAIM_OUTCOME_REFUTED,
                CLAIM_OUTCOME_CONFLICTING, CLAIM_OUTCOME_PARTIAL):
            return True
        cid = str(getattr(getattr(cov, "claim", None), "claim_id", "") or "")
        if any(_row_linked_to_claim(row, cid) for row in extra_evidence):
            return True
        return False

    for cov in cov_list:
        claim = getattr(cov, "claim", None)
        if claim is None:
            continue
        cid = str(getattr(claim, "claim_id", "") or "")
        if not cid:
            continue
        outcome = str(getattr(cov, "outcome", "") or "")
        if outcome == CLAIM_OUTCOME_CONFIRMED:
            part_verdict = "supported"
        elif outcome == CLAIM_OUTCOME_REFUTED:
            part_verdict = "refuted"
        elif outcome == CLAIM_OUTCOME_CONFLICTING:
            part_verdict = "mixed"
        else:
            part_verdict = "insufficient_evidence"
        bound = [str(x) for x in (getattr(cov, "citation_ids", ()) or ())
                 if str(x)]
        detail = str(getattr(cov, "status_detail", "") or "")
        gap = str(getattr(cov, "gap_note", "") or "")
        base = existing.get(cid, {})
        _claim_external = _has_external_evidence(cov, base, bound)
        basis_external[cid] = _claim_external
        preserve_claim = cid in basis_ids and not _claim_external
        claim_unresolved = _claim_assertion_unresolved(claim)
        if claim_unresolved:
            unresolved = True
            part_verdict = "insufficient_evidence"
        coverage_verdict = part_verdict
        validator_verdict = str(base.get("validator_verdict") or "").strip()
        if validator_verdict in ("supported", "refuted", "mixed",
                                 "insufficient_evidence"):
            # Validator may downgrade or agree with coverage; a positive
            # correction requires an already-positive coverage verdict and a
            # bound evidence link (no manufactured support).
            if validator_verdict == "insufficient_evidence" or \
                    validator_verdict == coverage_verdict:
                part_verdict = validator_verdict
            elif validator_verdict in ("supported", "refuted", "mixed") \
                    and coverage_verdict in ("supported", "refuted", "mixed") \
                    and bound:
                if {validator_verdict, coverage_verdict} == {
                        "supported", "refuted"}:
                    part_verdict = "insufficient_evidence"
                else:
                    part_verdict = validator_verdict
        _model_part_verdict = str(base.get("factual_verdict") or "")
        model_preserved = False
        conflict_gap = ""
        # Resolve per claim from structural coverage + bound evidence +
        # per-claim validator correction only. Free-text caveats/notes never
        # change the verdict; cautious conclusions are never auto-upgraded and
        # confirmation is not replaced by refutation because a field was filled.
        model_has_bound_inputs = bool(
            base.get("evidence_refs") or base.get("evidence_quotes"))
        if (not validator_verdict and _model_part_verdict in (
                "supported", "refuted", "mixed", "insufficient_evidence")
                and not preserve_claim):
            if coverage_verdict == "supported":
                if _model_part_verdict == "insufficient_evidence":
                    part_verdict = "insufficient_evidence"
                    model_preserved = True
                elif _model_part_verdict == "mixed":
                    part_verdict = "mixed"
                    model_preserved = True
                elif _model_part_verdict == "refuted":
                    # Confirmation vs contrary analyst conclusion: unresolved
                    # conflict limits the disputed claim, never turns support
                    # into refutation via a filled caveat/evidence field.
                    part_verdict = "insufficient_evidence"
                    model_preserved = True
                    conflict_gap = ("подтверждение и опровержение расходятся — "
                                    "вывод по тезису ограничен")
            elif coverage_verdict == "refuted":
                if _model_part_verdict == "insufficient_evidence":
                    part_verdict = "insufficient_evidence"
                    model_preserved = True
                # A mixed analyst part does not override structural refuting
                # coverage; only the cautious insufficient limit is preserved.
            elif coverage_verdict == "mixed":
                if _model_part_verdict == "insufficient_evidence":
                    part_verdict = "insufficient_evidence"
                    model_preserved = True
            elif coverage_verdict == "insufficient_evidence":
                if (_model_part_verdict == "mixed"
                        and model_has_bound_inputs
                        and _coverage_has_direct_support(cov)):
                    # Partial coverage must not erase a bound structural mixed
                    # finding; indirect/qualifies-only still follows FC-04.7.
                    part_verdict = "mixed"
                    model_preserved = True
        # A positive part without any bound/current-run evidence cannot be
        # published (e.g. validator/model manufactured confirmation over
        # failed assessments). Keep honest insufficient with its gap.
        if part_verdict in ("supported", "refuted", "mixed") and \
                not bound and not base.get("evidence_quotes"):
            part_verdict = "insufficient_evidence"
        # A claim whose meaning asserts independent confirmations/sources can
        # be supported only by the asserted number of distinct independent
        # chains/groups; same-origin reprints cannot confirm independence.
        independence_forced = False
        independence_gap = ""
        independence_required = _claim_independence_requirement(claim)
        independence_count = 0
        if independence_required is not None:
            independence_count = _independent_support_chain_count(
                getattr(cov, "evidence", ()) or ())
            if part_verdict == "supported" and \
                    independence_count < independence_required:
                part_verdict = "insufficient_evidence"
                independence_forced = True
                independence_gap = (
                    f"недостаточно независимых подтверждений: "
                    f"{independence_count} из {independence_required}")
        if preserve_claim and not independence_forced:
            # Model analytical/logical conclusion with explicit basis and no
            # external evidence: coverage supplies status/link metadata only.
            # A model-positive part cannot override server refuting/
            # conflicting evidence (contradiction must stay visible).
            if base:
                part = {
                    **{k: v for k, v in base.items()
                       if k not in ("part_id", "claim_id")},
                    "part_id": cid,
                    "claim_id": cid,
                    "evidence_refs": bound,
                    "claim_type": str(getattr(claim, "claim_type", "")
                                      or base.get("claim_type", "")),
                    "semantic_role": str(
                        getattr(claim, "semantic_role", "")
                        or base.get("semantic_role", "")),
                    "assertion_kind": str(
                        getattr(claim, "assertion_kind", "")
                        or base.get("assertion_kind", "unknown")),
                    "anchor_tg_message_id": getattr(
                        claim, "anchor_tg_message_id", None),
                    "author": str(getattr(claim, "author", "")
                                  or base.get("author", "")),
                    "unverified_media": bool(getattr(
                        claim, "unverified_media", False)),
                    "fragment_kind": str(getattr(claim, "fragment_kind", "")
                                         or ""),
                    "element_id": getattr(claim, "element_id", None),
                    "range_start": int(getattr(claim, "range_start", 0) or 0),
                    "range_end": int(getattr(claim, "range_end", 0) or 0),
                    "read_state": str(getattr(claim, "read_state", "")
                                      or "read"),
                    "image_required": bool(getattr(
                        claim, "image_required", False)),
                    "source_fragments": list(getattr(
                        claim, "source_fragments", ()) or ()),
                    "search_status": str(getattr(cov, "search_status", "")
                                         or ""),
                    "claim_outcome": outcome,
                    "status_detail": detail,
                    "claim_reason": str(getattr(cov, "reason_code", "")
                                        or ""),
                    "relation_binding": base.get("relation_binding", ""),
                }
            else:
                verdict_for_part = (
                    model_factual if model_factual in _CLAIM_POSITIVE
                    else "insufficient_evidence")
                part = {
                    "part_id": cid,
                    "claim_id": cid,
                    "text": str(getattr(claim, "text", "") or ""),
                    "factual_verdict": verdict_for_part,
                    "evidence_refs": bound,
                    "claim_type": str(getattr(claim, "claim_type", "") or ""),
                    "semantic_role": str(
                        getattr(claim, "semantic_role", "") or ""),
                    "assertion_kind": str(getattr(claim, "assertion_kind", "")
                                          or "unknown"),
                    "anchor_tg_message_id": getattr(
                        claim, "anchor_tg_message_id", None),
                    "author": str(getattr(claim, "author", "") or ""),
                    "unverified_media": bool(getattr(
                        claim, "unverified_media", False)),
                    "fragment_kind": str(getattr(claim, "fragment_kind", "")
                                         or ""),
                    "element_id": getattr(claim, "element_id", None),
                    "range_start": int(getattr(claim, "range_start", 0) or 0),
                    "range_end": int(getattr(claim, "range_end", 0) or 0),
                    "read_state": str(getattr(claim, "read_state", "")
                                      or "read"),
                    "image_required": bool(getattr(
                        claim, "image_required", False)),
                    "source_fragments": list(getattr(
                        claim, "source_fragments", ()) or ()),
                    "search_status": str(getattr(cov, "search_status", "")
                                         or ""),
                    "claim_outcome": outcome,
                    "status_detail": detail,
                    "gap_note": ("" if verdict_for_part in
                                 ("supported", "refuted") else gap),
                    "claim_reason": str(getattr(cov, "reason_code", "")
                                        or ""),
                    "relation_binding": "model_assessment",
                }
            merged_parts.append(part)
            continue
        part = {
            **{k: v for k, v in base.items()
               if k not in ("part_id", "claim_id", "text",
                            "factual_verdict", "evidence_refs", "gap_note",
                            "status_detail")},
            "part_id": cid,
            "claim_id": cid,
            "text": str(getattr(claim, "text", "") or ""),
            "factual_verdict": part_verdict,
            "evidence_refs": bound,
            "claim_type": str(getattr(claim, "claim_type", "") or ""),
            "semantic_role": str(
                getattr(claim, "semantic_role", "") or ""),
            "assertion_kind": str(getattr(claim, "assertion_kind", "")
                                  or "unknown"),
            "anchor_tg_message_id": getattr(claim, "anchor_tg_message_id", None),
            "author": str(getattr(claim, "author", "") or ""),
            "unverified_media": bool(getattr(claim, "unverified_media", False)),
            "fragment_kind": str(getattr(claim, "fragment_kind", "") or ""),
            "element_id": getattr(claim, "element_id", None),
            "range_start": int(getattr(claim, "range_start", 0) or 0),
            "range_end": int(getattr(claim, "range_end", 0) or 0),
            "read_state": str(getattr(claim, "read_state", "") or "read"),
            "image_required": bool(getattr(claim, "image_required", False)),
            "source_fragments": list(getattr(claim, "source_fragments", ()) or ()),
            "search_status": str(getattr(cov, "search_status", "") or ""),
            "claim_outcome": outcome,
            "status_detail": detail,
            "claim_reason": str(getattr(cov, "reason_code", "") or ""),
            "relation_binding": "model_assessment",
        }
        explanation = str(
            base.get("note") or base.get("gap_note") or "").strip()
        if conflict_gap:
            explanation = " ".join(
                x for x in (explanation, conflict_gap)
                if str(x or "").strip())
        if independence_forced and independence_gap.strip() not in explanation:
            explanation = " ".join(
                x for x in (explanation, independence_gap)
                if str(x or "").strip())
        if part_verdict in ("supported", "refuted"):
            part["gap_note"] = explanation if model_preserved else ""
        else:
            gap_text = gap if gap.strip() not in explanation else ""
            part["gap_note"] = (
                " ".join(
                    x for x in (explanation, gap_text) if str(x or "").strip())
                if (model_preserved or independence_forced) else gap)
        if claim_unresolved:
            part["gap_note"] = (
                "тип утверждения не установлен (атрибуция не подтверждена "
                "структурно)")
        if part_verdict == "insufficient_evidence" and not part.get("gap_note"):
            part["gap_note"] = "смысловое подтверждение моделью не установлено"
        merged_parts.append(part)
    basis_top_ok = bool(basis_ids) and bool(cov_claim_ids) \
        and cov_claim_ids <= basis_ids \
        and not any(basis_external.get(cid, True) for cid in cov_claim_ids)
    factual = tf._aggregate_factual_verdict(
        "insufficient_evidence", tuple(merged_parts),
        basis_marked=basis_top_ok)
    # Explicit formal-basis conclusion (uncertainty basis*) is authoritative
    # per owner FC-04.7 / F8/F9 (e.g. internal arithmetic/logic proof).  A
    # model-supplied top/part disagreement with basis is intentionally
    # preserved here rather than rewritten by coverage: the model owns the
    # analytical conclusion and its part verdicts; coverage still contributes
    # IDs/status metadata.  Renderer exposes both; a later response may keep
    # the explicit basis disclaimer visible.
    if basis_top_ok and not (
            model_factual in ("supported", "mixed")
            and has_contrary_coverage):
        factual = verdict.factual_verdict or factual
    validator_top = str(getattr(verdict, "validator_corrected_top", "") or "")
    if validator_top:
        # Validator may agree or set a weaker/cautious/contrary top (mixed,
        # refuted, insufficient) over a positive aggregate; it cannot upgrade
        # bare insufficient parts to supported/mixed/refuted. Equal corrections
        # apply as well.
        if validator_top == factual or validator_top == "insufficient_evidence":
            factual = validator_top
        elif validator_top in ("mixed", "refuted") and \
                factual != "insufficient_evidence":
            factual = validator_top
    if unresolved:
        factual = "insufficient_evidence"
        uncertainty.setdefault(
            "assertion_kind_unknown",
            "тип утверждения не установлен (атрибуция/статус не подтверждены "
            "структурно) — положительный вывод по такому пункту не выдаётся")
    reason = verdict.reason
    if factual in _CLAIM_POSITIVE and str(reason or "") in \
            _TECHNICAL_RETRIEVAL_REASONS:
        reason = None
    return dataclasses.replace(verdict, factual_verdict=factual,
                               parts=tuple(merged_parts), reason=reason,
                               uncertainty=uncertainty)

def _trace_digest(text) -> str:
    """R17-safe якорь содержимого для trace (исходный текст не дублируется)."""
    return hashlib.sha256(str(text or "").encode("utf-8")).hexdigest()


def _writer_payload_anchors(payload: dict) -> dict:
    """Минимальные якоря реального Writer payload (без секретов/сырого текста)."""
    claim_ids: set[str] = set()
    for row in (payload.get("claims") or ()):
        if isinstance(row, dict):
            cid = str(row.get("claim_id") or "")
            if cid:
                claim_ids.add(cid)
    evidence_ids: set[str] = set()
    for row in (payload.get("evidence") or ()):
        if isinstance(row, dict):
            eid = str(row.get("evidence_id") or "")
            if eid:
                evidence_ids.add(eid)
    return {
        "keys": sorted(str(k) for k in payload.keys()),
        "claim_ids": sorted(claim_ids),
        "evidence_ids": sorted(evidence_ids),
        "evidence_count": len(payload.get("evidence") or ()),
        "has_partial": bool(payload.get("partial")),
        "has_limit_note": bool(payload.get("limit_note")),
        "has_fallback_note": bool(payload.get("fallback_note")),
    }


def _trace_row_claim_ids(row: dict) -> set[str]:
    raw_ids = row.get("claim_ids")
    if isinstance(raw_ids, (list, tuple)) and raw_ids:
        return {str(x) for x in raw_ids if str(x)}
    raw_part = row.get("claim_part")
    if not raw_part:
        return set()
    text = str(raw_part)
    if text.startswith("["):
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list):
                return {str(x) for x in parsed if str(x)}
        except (TypeError, ValueError):
            pass
    return {text}


def _build_claim_trace(*, env, retrieval, verdict, evidence_rows,
                       verification_out, verdict_text, writer_generated,
                       fallback_used) -> dict:
    """FCT-902: durable цепочка target → claim → query → candidate →
    passage → relation → evidence_id → part/final verdict → Writer payload →
    отправленный текст. Хранит digest/размеры/якоря/коды, разрешённый текст
    запросов и URL кандидатов/выдачи; сырые claim/Writer payload/rationale и
    промпты не сохраняются, секрет-подобное маскируется при записи."""
    coverage = tuple(getattr(retrieval, "claims", ()) or ()) \
        if retrieval is not None else ()
    assessments = tuple(getattr(retrieval, "assessments", ()) or ()) \
        if retrieval is not None else ()
    documents = tuple(getattr(retrieval, "documents", ()) or ()) \
        if retrieval is not None else ()
    provider_calls = tuple(getattr(retrieval, "provider_calls", ()) or ()) \
        if retrieval is not None else ()
    docs_by_id = {
        str(getattr(doc, "doc_id", "") or ""): doc
        for doc in documents if getattr(doc, "doc_id", "")}
    assessments_by_claim: dict[str, list] = {}
    for assessment in assessments:
        cid = str(getattr(assessment, "claim_id", "") or "")
        if cid:
            assessments_by_claim.setdefault(cid, []).append(assessment)
    ev_rows = [row for row in (evidence_rows or ()) if isinstance(row, dict)]
    parts_by_claim = {
        str(part.get("claim_id") or part.get("part_id") or ""): part
        for part in (verdict.parts or ()) if isinstance(part, dict)}

    def _doc_row(doc) -> dict:
        if doc is None:
            return {}
        return {
            "doc_id": str(getattr(doc, "doc_id", "") or ""),
            "url": getattr(doc, "url", None),
            "opened": bool(getattr(doc, "opened", False)),
            "version": str(getattr(doc, "version", "") or ""),
            "parts_count": len(getattr(doc, "parts", ()) or ()),
            "title_digest": _trace_digest(getattr(doc, "title", "")),
            "title_chars": len(str(getattr(doc, "title", "") or "")),
            "support_digest": _trace_digest(getattr(doc, "support", "")),
            "support_chars": len(str(getattr(doc, "support", "") or "")),
        }

    def _query_row(raw: dict) -> dict:
        attempts = []
        for att in (raw.get("attempts") or ()):
            if isinstance(att, dict):
                attempts.append({
                    "provider": str(att.get("provider") or ""),
                    "outcome": str(att.get("outcome") or ""),
                    "reason": str(att.get("reason") or ""),
                })
        return {
            "text": str(raw.get("text") or raw.get("query") or ""),
            "intent": str(raw.get("intent") or ""),
            "purpose": str(raw.get("purpose") or ""),
            "provider": str(raw.get("provider") or ""),
            "outcome": str(raw.get("outcome") or ""),
            "cause": str(raw.get("cause") or ""),
            "latency_ms": raw.get("latency_ms"),
            "attempts": attempts,
        }

    def _part_row(part: dict, cov=None) -> dict:
        part = part or {}
        return {
            "factual_verdict": str(part.get("factual_verdict") or ""),
            "status_detail": str(
                part.get("status_detail")
                or getattr(cov, "status_detail", "") or ""),
            "claim_outcome": str(
                part.get("claim_outcome")
                or getattr(cov, "outcome", "") or ""),
            "claim_reason": str(
                part.get("claim_reason")
                or getattr(cov, "reason_code", "") or ""),
            "gap_note": str(
                part.get("gap_note")
                or getattr(cov, "gap_note", "") or ""),
            "search_status": str(
                part.get("search_status")
                or getattr(cov, "search_status", "") or ""),
            "evidence_refs": [str(x) for x in
                              (part.get("evidence_refs")
                               or getattr(cov, "citation_ids", ()) or ())],
            "provider_status": [str(x) for x in
                                (getattr(cov, "provider_status", ()) or ())],
            "budget_exhausted": bool(getattr(cov, "budget_exhausted", False)),
        }

    claim_rows: list[dict] = []
    seen_cids: set[str] = set()
    for cov in coverage:
        claim = getattr(cov, "claim", None)
        if claim is None:
            continue
        cid = str(getattr(claim, "claim_id", "") or "")
        if not cid:
            continue
        seen_cids.add(cid)
        raw_queries = tuple(getattr(cov, "queries", ()) or ())
        if raw_queries:
            queries = [_query_row(q) for q in raw_queries
                       if isinstance(q, dict)]
        else:
            queries = []
            for call in provider_calls:
                if not isinstance(call, dict):
                    continue
                call_cids = {str(x) for x in (call.get("claim_ids") or ())}
                if call_cids and cid not in call_cids:
                    continue
                if not call_cids and len(coverage) > 1:
                    continue
                queries.append(_query_row(call))
        related_assessments = assessments_by_claim.get(cid, [])
        related_doc_ids = {
            str(getattr(a, "doc_id", "") or "")
            for a in related_assessments
            if getattr(a, "doc_id", "")}
        linked_ev_rows = [
            row for row in ev_rows
            if cid in _trace_row_claim_ids(row)
            or str(row.get("claim_part") or "") == cid]
        cov_evidence = tuple(getattr(cov, "evidence", ()) or ())
        for ev in cov_evidence:
            eid = str(getattr(ev, "evidence_id", "") or "")
            if eid and not any(
                    str(r.get("evidence_id") or "") == eid
                    for r in linked_ev_rows):
                linked_ev_rows.append({
                    "evidence_id": eid,
                    "url": getattr(ev, "url", None),
                    "support": getattr(ev, "passage", ""),
                    "opened": bool(getattr(ev, "opened", False)),
                    "strength": str(getattr(ev, "strength", "") or ""),
                    "relation": str(getattr(ev, "role", "") or ""),
                    "published_at": getattr(ev, "published_at", None),
                })
        for row in linked_ev_rows:
            for did, doc in docs_by_id.items():
                if doc.url and row.get("url") and doc.url == row.get("url"):
                    related_doc_ids.add(did)
        candidates = [
            _doc_row(docs_by_id[did]) for did in sorted(related_doc_ids)
            if did in docs_by_id]
        passages = []
        for row in linked_ev_rows:
            eid = str(row.get("evidence_id") or "")
            doc_id = ""
            url = row.get("url")
            for did, doc in docs_by_id.items():
                if url and doc.url == url:
                    doc_id = did
                    break
            support = str(row.get("support") or "")
            passages.append({
                "evidence_id": eid,
                "doc_id": doc_id,
                "url": url,
                "opened": bool(row.get("opened", False))
                if row.get("opened") is not None else None,
                "strength": str(row.get("strength") or ""),
                "relation": str(row.get("relation") or ""),
                "published_at": row.get("published_at"),
                "passage_digest": _trace_digest(support),
                "passage_chars": len(support),
            })
        relations = []
        for a in related_assessments:
            relations.append({
                "doc_id": str(getattr(a, "doc_id", "") or ""),
                "part_id": str(getattr(a, "part_id", "") or ""),
                "relation": str(getattr(a, "relation", "") or ""),
                "rationale_digest": _trace_digest(
                    getattr(a, "rationale", "")),
                "rationale_chars": len(
                    str(getattr(a, "rationale", "") or "")),
                "quote_digest": _trace_digest(getattr(a, "quote", "")),
                "quote_chars": len(str(getattr(a, "quote", "") or "")),
                "source_dates": str(getattr(a, "source_dates", "") or ""),
                "origin_chain": str(getattr(a, "origin_chain", "") or ""),
                "negation": getattr(a, "negation", None),
                "modality": str(getattr(a, "modality", "") or ""),
                "assertion_type": str(getattr(a, "assertion_type", "") or ""),
                "material_role": str(getattr(a, "material_role", "") or ""),
                "publication_kind": str(
                    getattr(a, "publication_kind", "") or ""),
            })
        claim_text = str(getattr(claim, "text", "") or "")
        claim_rows.append({
            "claim_id": cid,
            "claim_digest": _trace_digest(claim_text),
            "claim_chars": len(claim_text),
            "claim_type": str(getattr(claim, "claim_type", "") or ""),
            "queries": queries,
            "provider_status": [str(x) for x in
                                (getattr(cov, "provider_status", ()) or ())],
            "candidates": candidates,
            "fetched_passages": passages,
            "semantic_relations": relations,
            "part_verdict": _part_row(parts_by_claim.get(cid, {}), cov),
        })

    for cid, part in parts_by_claim.items():
        if not cid or cid in seen_cids:
            continue
        claim_text = str(part.get("text", "") or "")
        claim_rows.append({
            "claim_id": cid,
            "claim_digest": _trace_digest(claim_text),
            "claim_chars": len(claim_text),
            "claim_type": str(part.get("claim_type", "") or ""),
            "queries": [],
            "provider_status": [],
            "candidates": [],
            "fetched_passages": [],
            "semantic_relations": [],
            "part_verdict": _part_row(part),
        })

    blocks = verification_out.get("blocks") or ()
    anchors = verification_out.get("payload_anchors") or {}
    writer = {
        "payload_digest": str(verification_out.get("payload_digest") or ""),
        "payload_chars": int(verification_out.get("payload_chars") or 0),
        "payload_anchors": anchors if isinstance(anchors, dict) else {},
        "accepted_blocks": len(blocks),
        "rejected": bool(verification_out.get("rejected")),
        "verdict_text_digest": _trace_digest(verdict_text),
        "verdict_text_chars": len(str(verdict_text or "")),
        "text_source": ("writer" if writer_generated
                        else "deterministic_fallback"),
    }
    return {
        "target": {
            "chat_id": getattr(env, "chat_id", None),
            "target_tg_message_id": getattr(env, "target_tg_message_id", None),
            "trigger_tg_message_id": getattr(
                env, "trigger_tg_message_id", None),
            "claim_digest": _trace_digest(getattr(env, "claim_text", "")),
            "claim_chars": len(str(getattr(env, "claim_text", "") or "")),
            "source_type": str(getattr(env, "source_type", "") or ""),
        },
        "search_status": str(
            getattr(retrieval, "search_status", "") or "")
        if retrieval is not None else "",
        "claims": claim_rows,
        "final_verdict": {
            "factual_verdict": str(verdict.factual_verdict or ""),
            "temporal_status": str(verdict.temporal_status or ""),
            "reason": verdict.reason,
            "fallback_used": bool(fallback_used),
            "parts_count": len(verdict.parts or ()),
            "uncertainty_keys": sorted(
                str(k) for k in (verdict.uncertainty or {}).keys()),
        },
        "writer": writer,
    }


def _claim_coverage_payload(coverage) -> str:
    """`<claim_coverage>` для analyst-payload (§3.1): статус каждой части ДО
    вердикта — чтобы анализ не смешивал «не проверено технически» с «нет
    данных», а спорное число разбирал отдельно от события."""
    rows = []
    for cov in coverage or ():
        claim = getattr(cov, "claim", None)
        if claim is None:
            continue
        rows.append({
            "claim_id": getattr(claim, "claim_id", ""),
            "text": getattr(claim, "text", ""),
            "claim_type": getattr(claim, "claim_type", ""),
            "timeframe": getattr(claim, "timeframe", ""),
            "search_status": getattr(cov, "search_status", ""),
            "status_detail": getattr(cov, "status_detail", ""),
            "outcome": getattr(cov, "outcome", ""),
            "gap": getattr(cov, "gap_note", ""),
            "evidence_ids": list(getattr(cov, "citation_ids", ()) or ()),
        })
    if not rows:
        return ""
    return ("<claim_coverage>" + escape_xml_text(json.dumps(
        rows, ensure_ascii=False)) + "</claim_coverage>")


def _analysis_context_for_empty_evidence(retrieval_state: str | None) -> str:
    """§2.4/§2.5: analyst-payload при пустом внешнем evidence — статус
    поиска + явное разрешение самостоятельной проверки + рамка
    происхождения вывода. Существующая схема вердикта не расширяется."""
    note = _RETRIEVAL_SEARCH_NOTE.get(
        str(retrieval_state or ""), "подходящих внешних материалов не найдено")
    return (
        "<analysis_context>\n"
        f"Внешний поиск в этом прогоне: {note}. Внешних доказательств НЕТ.\n"
        "Это НЕ запрещает анализ: утверждение можно проверять само по "
        "себе — логическая проверка (следует ли вывод из предпосылок), "
        "математическая проверка (числа, формулы, соотношения, арифметика, "
        "размерности), техническое рассуждение по известным принципам, "
        "проверка внутренней согласованности, условный вывод (при каких "
        "условиях утверждение может быть истинным), оценка правдоподобия "
        "с явным отделением от подтверждения, проверка по доступным "
        "локальным материалам (контекст беседы, история обсуждения).\n"
        "Запрещено: выдумывать источники, URL, измерения и характеристики; "
        "ссылаться на evidence-ID (в этом прогоне выдержек нет); выдавать "
        "правдоподобие или собственную память модели за проверенный факт.\n"
        "Происхождение вывода: для вывода, сделанного без внешних "
        'источников, добавь в uncertainty пометку "basis": "внутренняя '
        'проверка: <что именно — расчёт/логика/принцип>". Положительный '
        "вердикт (supported/refuted/mixed) без этой пометки понижается "
        "сервером до insufficient_evidence. Внешний факт, который нельзя "
        "проверить без поиска, — insufficient_evidence с пояснением, что "
        "удалось выяснить и какой информации не хватает.\n"
        "</analysis_context>"
    )


def _downgrade_unbacked_positive(verdict: tf.TemporalVerdict,
                                 evidence) -> tf.TemporalVerdict:
    """§2.4/§2.6 (no-false-acceptance в ОБОЕ стороны): без внешнего evidence
    положительный вердикт стоит ТОЛЬКО с явной пометкой основания
    самостоятельной проверки (uncertainty ``basis*``). «Модель вспомнила
    похожую цифру» → честная неопределённость (существующий enum); а
    правильно выполненный расчёт по заданным данным понижения НЕ получает
    (модель помечает basis — F7/F12). Части с положительным вердиктом без
    пометки понижаются тем же правилом (прецедент §3.5: положительный
    вердикт части без доказательства запрещён)."""
    # FCT-221 corrective (F2): сырой `search_text` (`raw_search_text`) — это
    # контекст, а не проверенное evidence. Положительный вывод он не держит.
    backing = tuple(
        row for row in (evidence or ())
        if not (isinstance(row, dict) and row.get("raw_search_text")))
    if backing or verdict.factual_verdict not in (
            "supported", "refuted", "mixed"):
        return verdict
    uncertainty = dict(verdict.uncertainty or {})
    from services.factcheck_semantics import structured_basis_claim_ids
    part_ids = set()
    for p in (verdict.parts or ()):
        if isinstance(p, dict):
            for k in ("part_id", "claim_id"):
                if str(p.get(k) or "").strip():
                    part_ids.add(str(p.get(k)).strip())
    if structured_basis_claim_ids(
            uncertainty, known_claim_ids=(part_ids if part_ids else None)):
        return verdict
    uncertainty["unbacked_positive"] = (
        "внешние доказательства в этом прогоне отсутствуют, основание "
        "самостоятельной проверки не отмечено — подтверждением такой вывод "
        "считать нельзя")
    gap_note = ("нет проверяемого источника/пассажа: сырая поисковая выдача "
                "не является доказательством")
    parts = tuple(
        p if not (isinstance(p, dict) and p.get("factual_verdict")
                  in ("supported", "refuted", "mixed"))
        else {**p, "factual_verdict": "insufficient_evidence",
              "relation_binding": "",
              "gap_note": p.get("gap_note") or gap_note}
        for p in (verdict.parts or ()))
    return dataclasses.replace(
        verdict, factual_verdict="insufficient_evidence",
        uncertainty=uncertainty, parts=parts)


# ═══════════════════════════════════════════════════════════════════════════
# RLR (REMOVE-LEGACY-REPHRASING R-03.4/R-06/§3.4/§8): numeric-контракт
# data-стадии фактчека.
#
# Числа финального текста обязаны происходить из СТРУКТУРНЫХ данных прогона:
# ``MetricResult``/``NumericClaim`` (измерения этого хода), структурный анализ
# (claim/findings/evidence с provenance), сам проверяемый тезис и даты
# envelope. Валидированный набор чисел явно уходит Writer'у в payload ДО
# генерации, а после генерации выполняется детерминированная (без LLM)
# сверка. Неподтверждённое число НЕ переписывается, не вырезается из фразы и
# не заменяется «проверенной формулировкой»: вместо пересказа публикуется
# структурный отчёт той же проверки (вердикт + утверждения + источники).
# Post-L2 numeric-правка (`apply_numeric_guard`/numeric-retry) в фактчеке
# поэтому не применяется (R-04.2), а честность обеспечивается до публикации.
# ═══════════════════════════════════════════════════════════════════════════

#: Токен числа: разделители тысяч, десятичная запятая/точка, диапазон/дробь.
#: Дата ("15.06.2025") остаётся одним токеном — сравнение каноническое.
NUMBER_TOKEN_RE = re.compile(r"\d+(?:[ \u00a0\u202f'.,/-]\d+)*")
_URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"')\]]+", re.IGNORECASE)
_NUMBERS_PAYLOAD_CAP = 24
_NUMERIC_REPORT_SOURCES_CAP = 3
#: Служебный код исхода: число в пересказе не подтверждено структурой.
NUMBER_UNVALIDATED = "factcheck_number_unvalidated"

#: Честная рамка структурного отчёта (публичный текст, не инструкция модели).
NUMERIC_REPORT_NOTE = (
    "Пересказ не публикую: в нём были числа, которых нет в проверенных "
    "данных. Ниже — только результат структурной проверки.")

_SYSTEM2_STATUS_WORDS = {
    "true": "подтверждается",
    "false": "не подтверждается",
    "misleading": "вводит в заблуждение",
    "unverifiable": "проверить не удалось",
}

_PART_FACTUAL_WORDS = {
    "supported": "подтверждается",
    "refuted": "не подтверждается",
    "mixed": "подтверждается частично",
    "insufficient_evidence": "данных недостаточно",
}


@dataclasses.dataclass(frozen=True)
class NumericBinding:
    """Число, привязанное к структурному источнику прогона (provenance).

    ``source``: ``measurement`` (MetricResult/NumericClaim хода), ``evidence``
    (выдержка источника), ``claim`` (проверяемый тезис), ``analysis``
    (структурный разбор), ``date`` (даты envelope), ``part`` (компонент даты).
    ``ref`` — metric_id/evidence_id/имя блока; выдуманных источников нет.
    """
    canon: str
    raw: str
    source: str
    ref: str
    unit: str = ""
    # P0-R05-FC: numeric attestation belongs to a concrete clause/claim
    # context (object/metric/unit/period); a number from another subject does
    # not validate a foreign statement.
    scope_tokens: tuple[str, ...] = ()
    scope_id: str = ""
    # structured model numeric contract (per specific claim)
    claim_id: str = ""
    object: str = ""
    metric: str = ""
    sign: str = ""
    period: str = ""
    operands: tuple = ()
    operation: str = ""
    clause_signature: str = ""


def _canon_number(token) -> str:
    """Канонизация числа: пробелы/NBSP/' — разделители тысяч, ',' → '.'."""
    text = (str(token).replace(" ", "").replace("\u00a0", "")
            .replace("\u202f", "").replace("'", ""))
    if "," in text and "." in text:
        text = text.replace(".", "").replace(",", ".")
    elif "," in text:
        text = text.replace(",", ".")
    return text


def number_tokens(text) -> list[str]:
    """Все числовые токены текста в порядке появления (детерминированно)."""
    return [m.group(0) for m in NUMBER_TOKEN_RE.finditer(str(text or ""))]


def _fmt_ts_date(ts) -> str:
    try:
        return datetime.datetime.fromtimestamp(
            int(ts), datetime.timezone.utc).strftime("%d.%m.%Y")
    except (TypeError, ValueError, OSError, OverflowError):
        return ""


def _bind_numbers(target: dict, text, *, source: str, ref: str,
                  unit: str = "") -> None:
    """Добавить привязки чисел текста (первое вхождение держит provenance)."""
    for raw in number_tokens(text):
        canon = _canon_number(raw)
        if not canon:
            continue
        target.setdefault(canon, NumericBinding(
            canon=canon, raw=raw, source=source, ref=ref,
            unit=str(unit or "")))
        # Компоненты даты ("12.05.2021" → 12/05/2021): пересказ даты словами
        # не становится «выдуманным числом».
        for piece in re.split(r"[./:-]", raw):
            part = _canon_number(piece)
            if part and part != canon:
                target.setdefault(part, NumericBinding(
                    canon=part, raw=piece, source="part", ref=ref))


def _numeric_clauses(text: str) -> list[str]:
    """Lossless formal split into sentences/clauses for numeric provenance."""
    value = str(text or "")
    if not value.strip():
        return []
    parts = re.split(r"(?<=[.!?…;])\s+|\n+", value)
    return [p.strip() for p in parts if p.strip()]


def _bind_numbers(target: dict, text, *, source: str, ref: str,
                  unit: str = "") -> None:
    """Bind formal numeric mentions with their source clause provenance.

    No semantic object/metric/period binding is decided here: lexical matching
    is forbidden (Law 01).  Semantic correspondence is owned by the model and
    checked structurally by
    ``factcheck_semantics.validate_writer_numeric_attestation``.
    """
    from services.factcheck_semantics import numeric_mentions
    for clause in _numeric_clauses(text):
        scope_id = hashlib.sha1(
            f"{source}:{ref}:{clause}".encode("utf-8")).hexdigest()[:12]
        for mention in numeric_mentions(clause):
            raw = str(mention.get("raw") or "")
            canon = _canon_number(raw)
            if not canon:
                continue
            key = f"{canon}|{source}|{ref}|{scope_id}"
            target.setdefault(key, NumericBinding(
                canon=canon, raw=raw, source=source, ref=ref,
                unit=str(mention.get("unit") or unit or ""),
                scope_id=scope_id))
            # date components (12.05.2021 → 12/05/2021) are formal parts
            for piece in re.split(r"[./:-]", raw):
                part = _canon_number(piece)
                if part and part != canon:
                    target.setdefault(
                        f"part:{part}|{source}|{ref}|{scope_id}",
                        NumericBinding(
                            canon=part, raw=piece, source="part", ref=ref,
                            scope_id=scope_id))


def build_numeric_contract(
    *,
    claim_text: str = "",
    writer_payload: str = "",
    metric_results=(),
    evidence_rows=(),
    temporal_context=None,
    numeric_assertions=(),
    claim_id: str = "",
) -> tuple[NumericBinding, ...]:
    """Collect current-run numeric provenance bindings for Writer payload.

    Structured model numeric assertions keep their full verified tuple
    (object/metric/value/unit/sign/period/base/operands/operation); text
    mentions are recorded as formal provenance only.  Semantic matching of
    Writer output numbers is model-owned and validated separately.
    """
    bindings: dict[str, NumericBinding] = {}
    for idx, assertion in enumerate(numeric_assertions or ()):
        if not isinstance(assertion, dict):
            continue
        try:
            from services import factcheck_semantics as _sem
            ok, _problems = _sem.validate_numeric_assertion(assertion)
            if not ok:
                continue
            canon = _canon_number(assertion.get("value"))
            obj = str(assertion.get("object") or "")
            metric = str(assertion.get("metric") or "")
            unit = str(assertion.get("unit") or "")
            cid = str(assertion.get("claim_id") or claim_id or f"contract:{idx}")
            key = f"{canon}|contract|{cid}|{idx}"
            bindings[key] = NumericBinding(
                canon=canon, raw=str(assertion.get("value")), source="contract",
                ref=cid, unit=unit, scope_id=cid, claim_id=cid, object=obj,
                metric=metric, sign=str(assertion.get("sign") or ""),
                period=str(assertion.get("period") or ""),
                operands=tuple(assertion.get("operands") or ()),
                operation=str(assertion.get("operation") or ""))
        except Exception:
            continue
    _bind_numbers(bindings, claim_text, source="claim", ref="claim")
    _bind_numbers(bindings, writer_payload, source="analysis",
                  ref="writer_payload")
    for result in metric_results or ():
        try:
            from services import chat_statistics as _cs
            claims = _cs.claims_for_result(result)
        except Exception:
            continue
        for claim in claims:
            value = getattr(claim, "value", None)
            if value is None:
                continue
            canon = _canon_number(value)
            if not canon:
                continue
            metric = str(getattr(claim, "metric_id", "") or "measurement")
            unit = str(getattr(claim, "unit", "") or "")
            key = f"{canon}|measurement|{metric}|{unit}"
            bindings.setdefault(key, NumericBinding(
                canon=canon, raw=str(value), source="measurement",
                ref=metric, unit=unit, scope_id=metric))
    for row in evidence_rows or ():
        if not isinstance(row, dict):
            continue
        ref = str(row.get("evidence_id") or row.get("url") or "evidence")
        _bind_numbers(bindings, row.get("support"), source="evidence",
                      ref=ref)
        date = _fmt_ts_date(row.get("published_at"))
        if date:
            _bind_numbers(bindings, date, source="date", ref=ref)
    if temporal_context is not None:
        env = temporal_context
        for ts in (getattr(env, "original_published_at", None),
                   getattr(env, "repost_received_at", None),
                   getattr(env, "claim_period_from", None),
                   getattr(env, "claim_period_to", None)):
            date = _fmt_ts_date(ts)
            if date:
                _bind_numbers(bindings, date, source="date",
                              ref="temporal_context")
    return tuple(bindings.values())


def numeric_contract_payload(bindings) -> dict:
    """Payload Writer'а: какие числа проверены и чем именно (с контекстом)."""
    checked: list[dict] = []
    seen: set[tuple[str, str, str]] = set()
    for binding in bindings or ():
        if binding.source not in ("measurement", "evidence", "date",
                                  "contract"):
            continue
        key = (binding.canon, binding.source, binding.ref)
        if key in seen:
            continue
        seen.add(key)
        item = {"value": binding.canon, "source": binding.source,
                "ref": binding.ref}
        if binding.unit:
            item["unit"] = binding.unit
        checked.append(item)
    return {
        "checked": checked,
        "note": ("числа из checked проверены по структурным данным этого "
                 "прогона с учётом контекста; остальные числа не проверены"),
    }


def _canon_unit(unit: str) -> str:
    """Formal unit normalization (symbols/morphology/currency aliases)."""
    from services.factcheck_semantics import _unit_canon
    return _unit_canon(unit)


def _convert_unit_value(value_canon: str, from_unit: str, to_unit: str):
    """Formal unit conversion for equivalent numeric expressions."""
    from services.factcheck_semantics import _values_equal_with_units
    try:
        if _values_equal_with_units(value_canon, from_unit, value_canon,
                                    to_unit):
            return True
    except Exception:
        pass
    return None


def unvalidated_numbers(text, bindings, *, claim_id: str | None = None
                        ) -> tuple[str, ...]:
    """Formal provenance check of numeric value/unit against bindings.

    This helper NEVER decides semantic object/metric/sign/period binding by
    words or stems: that semantic correspondence belongs to the model and is
    structurally validated by
    ``factcheck_semantics.validate_writer_numeric_attestation``.  Here only
    numeric value/unit provenance is checked (including formal unit
    conversion); numbers with an unsupported unit or foreign value are
    reported.
    """
    from services.factcheck_semantics import (
        numeric_mentions, _unit_canon, _values_equal_with_units,
    )
    rows = tuple(bindings or ())
    result: list[str] = []
    for clause in _numeric_clauses(text):
        for mention in numeric_mentions(clause):
            raw = str(mention.get("raw") or "")
            canon = _canon_number(raw)
            m_unit = _unit_canon(mention.get("unit") or "")
            matched = False
            for binding in rows:
                b_unit = _unit_canon(binding.unit)
                if m_unit:
                    if not b_unit:
                        continue
                    if _values_equal_with_units(canon, m_unit,
                                                binding.canon, b_unit):
                        matched = True
                        break
                else:
                    if binding.canon == canon:
                        matched = True
                        break
            if not matched and raw and raw not in result:
                result.append(raw)
    return tuple(result)


def report_sources_from_text(*texts, limit: int = _NUMERIC_REPORT_SOURCES_CAP
                             ) -> tuple[str, ...]:
    """URL из материалов прогона (реальная выдача; ничего не изобретаем)."""
    out: list[str] = []
    for text in texts:
        for match in _URL_IN_TEXT_RE.finditer(str(text or "")):
            url = match.group(0).rstrip(".,;:!?)]}")
            if url not in out:
                out.append(url)
            if len(out) >= limit:
                return tuple(out)
    return tuple(out)


def deterministic_analysis_report(data: dict, *, sources=()) -> str:
    """Структурный отчёт вместо пересказа (без LLM): вердикт + утверждения.

    Текст собран ТОЛЬКО из проверенной структуры Stage-1 (claim/findings) и
    ссылок фактической выдачи; числа в нём по построению привязаны к этой же
    структуре. Verdict-класс не меняется и не «сглаживается».
    """
    lines: list[str] = []
    verdict = str((data or {}).get("verdict") or "").strip()
    if verdict:
        lines.append(f"Вердикт: {verdict}")
    for item in (data or {}).get("findings") or ():
        if not isinstance(item, dict):
            continue
        assertion = str(item.get("assertion") or "").strip()
        if not assertion:
            continue
        status = _SYSTEM2_STATUS_WORDS.get(str(item.get("status") or ""), "")
        when = str(item.get("human_time") or "").strip()
        tail = f" — {status}" if status else ""
        if when and when != "без даты":
            tail += f" ({when})"
        lines.append(f"• {assertion}{tail}")
    sources = tuple(s for s in (sources or ()) if str(s or "").strip())
    if sources:
        lines.append("Источники: " + ", ".join(sources))
    else:
        lines.append("Проверяемых ссылок в этот раз получить не удалось.")
    lines.append(NUMERIC_REPORT_NOTE)
    return "\n".join(lines).strip()


def deterministic_temporal_report(env, verdict, *, evidence=(),
                                  reason_code: str | None = None) -> str:
    """Структурный отчёт temporal-ветки (без LLM): вердикт + части + даты.

    ``factual_verdict``/``temporal_status`` берутся из уже проверенного
    ``TemporalVerdict`` как есть: `insufficient_evidence` не превращается в
    `mixed`/`supported`, `refuted` не смягчается.
    """
    pieces = ["Вердикт: " + _human_factual_verdict(verdict.factual_verdict)
              + "."]
    period = _human_evaluated_period(verdict.evaluated_period)
    if period:
        pieces.append(f"Проверялось {period}.")
    orig = _fmt_ts_date(getattr(env, "original_published_at", None))
    date_source = str(getattr(env, "date_source", "") or "")
    if orig and date_source in ("telegram_origin", "telegram_message"):
        kind = "оригинала" if date_source == "telegram_origin" else "сообщения"
        pieces.append(f"Дата {kind}: {orig}.")
    part_lines: list[str] = []
    for part in (verdict.parts or ()):
        if not isinstance(part, dict):
            continue
        text = str(part.get("text") or part.get("note") or "").strip()
        if not text:
            continue
        label = _PART_FACTUAL_WORDS.get(
            str(part.get("factual_verdict") or ""), "")
        # FCT-013: прежний потолок 4 строк молча выбрасывал части тезиса из
        # публичного отчёта (пользователь не знал, что разбор неполный).
        # Все части вердикта печатаются как есть; длина ограничена самим
        # текстом тезиса, а доставка режется существующим Telegram-делением.
        part_lines.append(f"• {text}" + (f" — {label}" if label else ""))
    if part_lines:
        pieces.append("Утверждения:\n" + "\n".join(part_lines))
    links = report_sources_from_text(
        *(str((row or {}).get("url") or "")
          for row in (evidence or ()) if isinstance(row, dict)))
    if links:
        pieces.append("Источники: " + ", ".join(links))
    technical = _RETRIEVAL_CAVEAT.get(str(reason_code or ""))
    if technical:
        pieces.append(technical[0].upper() + technical[1:] + ".")
    pieces.append(NUMERIC_REPORT_NOTE)
    return " ".join(pieces).strip()


def _merge_user_context(*blocks: str | None) -> str | None:
    """Склеить готовые user-context блоки (оба — типизированные wrapper'ы).

    FCT-315 (S4 U2): контекст чата из conversation-feed и факты/RAG чата идут
    ОТДЕЛЬНЫМИ `<chat_context>`-секциями (не сырым текстом и не в
    `<search_results>`). Пустые блоки отбрасываются; всё пусто → None."""
    parts = [str(b).strip() for b in blocks if str(b or "").strip()]
    return "\n\n".join(parts) if parts else None


class _ToolLoopLLMProxy:
    """Route a semantic LLM stage through the existing _invoke_llm/chat_with_tools
    capability when the service has a tool_router and a concrete chat_id.

    The model remains the semantic reasoner; tools are the existing factcheck
    tool set dispatched by the router.  No new loop/limits are introduced here.
    """

    def __init__(self, service, *, chat_id, target_text="",
                 correlation_id=None, step_prefix=""):
        self._service = service
        self._chat_id = chat_id
        self._target_text = str(target_text or "")
        self._correlation_id = correlation_id
        self._step_prefix = step_prefix

    async def generate(self, messages, **kwargs):
        step = str(kwargs.get("step") or "single")
        if self._step_prefix and not step.startswith(self._step_prefix):
            step = f"{self._step_prefix}:{step}"
        corr = kwargs.get("correlation_id") or self._correlation_id
        raw, _used = await self._service._invoke_llm(
            messages, self._target_text, self._chat_id,
            correlation_id=corr, step=step,
            fallback_payload_adapter=kwargs.get("fallback_payload_adapter"))
        return str(raw)


class FactCheckService:
    """Фактчек: поиск фактов по целевому тексту → LLM-вердикт → cleanup."""

    def __init__(self, aggregator: SearchAggregator, llm: LLMClient,
                 memory: MemoryManager | None = None,
                 tool_router=None) -> None:
        self.aggregator = aggregator
        self.llm = llm
        self.memory = memory
        # T-1907: DI ToolRouter (None → прежнее поведение без тулов).
        self.tool_router = tool_router

    # ── P0-R05-FC: structured semantic contract (server IDs + LLM meaning) ──
    def _semantic_llm(self, *, chat_id: int | None, target_text: str = "",
                      correlation_id: str | None = None,
                      allow_tools: bool = False):
        """LLM boundary for active semantic stages.

        Scope analysis may use the existing `_invoke_llm`/chat_with_tools
        tool-loop so factcheck tools remain dispatchable on the active path.
        Strict JSON data stages (assessment, analyst, validator, writer
        verification) are data-only by contract (CA-20-12) and call the plain
        client directly: tool calls there would inject unrequested external
        material and corrupt the strict JSON reply.
        """
        if allow_tools and self.tool_router is not None and chat_id is not None:
            return _ToolLoopLLMProxy(
                self, chat_id=chat_id, target_text=target_text,
                correlation_id=correlation_id)
        return self.llm

    async def analyze_factcheck_scope(
        self, *, material_text: str, request_text: str = "",
        context: str = "", attribution: str = "", source_type: str = "text",
        private_chat: bool = False, material_date: str = "",
        media_ranges=(),
        correlation_id: str | None = None,
        chat_id: int | None = None,
    ):
        from services import factcheck_semantics as sem
        llm = self._semantic_llm(
            chat_id=chat_id, target_text=str(material_text or ""),
            correlation_id=correlation_id, allow_tools=True)
        return await sem.analyze_scope(
            llm, material_text=material_text, request_text=request_text,
            context=context, attribution=attribution,
            source_type=source_type, private_chat=private_chat,
            material_date=material_date, media_ranges=media_ranges,
            correlation_id=correlation_id)

    async def assess_factcheck_evidence(
        self, *, claims, documents, temporal_context=None,
        material_text: str = "", request_text: str = "",
        context: str = "",
        correlation_id: str | None = None,
        chat_id: int | None = None,
    ):
        from services import factcheck_semantics as sem
        llm = self._semantic_llm(
            chat_id=chat_id, target_text=str(material_text or ""),
            correlation_id=correlation_id, allow_tools=False)
        return await sem.assess_claims(
            llm, claims=claims, documents=documents,
            temporal_context=temporal_context, material_text=material_text,
            request_text=request_text, context=context,
            correlation_id=correlation_id)

    async def verify_factcheck_writer(
        self, *, final_text: str, claims, assessments=(),
        evidence_rows=(), env_summary: str = "",
        correlation_id: str | None = None, prior_defects=(),
        uncertainty=None, search_boundary: str = "",
        known_claim_ids=None, known_evidence_ids=None,
        claim_evidence_map=None,
        chat_id: int | None = None,
    ):
        from services import factcheck_semantics as sem
        llm = self._semantic_llm(
            chat_id=chat_id, target_text=str(final_text or ""),
            correlation_id=correlation_id, allow_tools=False)
        return await sem.verify_writer_text(
            llm, final_text=final_text, claims=claims,
            assessments=assessments, evidence_rows=evidence_rows,
            env_summary=env_summary, correlation_id=correlation_id,
            prior_defects=prior_defects, uncertainty=uncertainty,
            search_boundary=search_boundary,
            known_claim_ids=known_claim_ids,
            known_evidence_ids=known_evidence_ids,
            claim_evidence_map=claim_evidence_map)

    async def _verify_legacy_answer(self, text: str, *, retrieval,
                                    target_text: str = "",
                                    chat_id: int | None = None) -> str:
        """Structured semantic check for legacy Writer text; never raw draft.

        Uses the same semantic contract as the envelope path: real claim IDs,
        claim<->evidence links, opened-status from retrieval documents/coverage
        (never hardcoded), current-run URL registry, full verification
        payload with uncertainty.  No claims -> honest failure.
        """
        import re as _re
        cov_list = tuple(getattr(retrieval, "claims", ()) or ())
        claims = [getattr(c, "claim", None) for c in cov_list
                  if getattr(c, "claim", None) is not None]
        if not claims:
            scope = getattr(retrieval, "semantic_scope", None)
            claims = list(getattr(scope, "claims", ()) or ())
        if not claims:
            raise LLMBadResponseError("factcheck: no verified claims for answer")
        opened_by_doc: dict[str, bool] = {}
        for d in (getattr(retrieval, "documents", ()) or ()):
            if getattr(d, "doc_id", None) is not None:
                opened_by_doc[str(d.doc_id)] = bool(getattr(d, "opened", False))
        ev_rows: list[dict] = []
        ref_support = {
            str(getattr(ref, "evidence_id", "") or ""):
                str(getattr(ref, "support", "") or "")
            for ref in (getattr(getattr(retrieval, "evidence_map", None),
                                "refs", ()) or ())
            if str(getattr(ref, "evidence_id", "") or "")}
        link_map: dict[str, set[str]] = {
            str(getattr(c, "claim_id", "")): set() for c in claims}
        for cov in cov_list:
            cl = getattr(cov, "claim", None)
            cid = str(getattr(cl, "claim_id", "") or "")
            for e in (getattr(cov, "evidence", ()) or ()):
                eid = str(getattr(e, "evidence_id", "") or "")
                if not eid:
                    continue
                opened = bool(getattr(e, "opened", False))
                role = str(getattr(e, "role", "") or "")
                passage = str(getattr(e, "passage", "")
                              or getattr(e, "note", "") or "")
                ev_rows.append({
                    "evidence_id": eid,
                    "url": getattr(e, "url", None),
                    "support": ref_support.get(eid) or passage,
                    "support_full": ref_support.get(eid) or passage,
                    "opened": opened,
                    "claim_part": cid or None,
                    "claim_ids": [cid] if cid else None,
                    "relation": role,
                    "source_kind": "",
                    "published_at": getattr(e, "published_at", None),
                    "media_note": (getattr(e, "note", "")
                                   if getattr(e, "unverified_media", False)
                                   else None),
                })
                if cid and eid and opened and role in (
                        "supports", "contradicts", "qualifies",
                        "background_only"):
                    link_map.setdefault(cid, set()).add(eid)
        if not ev_rows:
            emap = getattr(retrieval, "evidence_map", None)
            for ref in (getattr(emap, "refs", ()) or ()):
                eid = str(getattr(ref, "evidence_id", "") or "")
                url = getattr(ref, "url", None)
                opened = False
                for doc in (getattr(retrieval, "documents", ()) or ()):
                    if str(getattr(doc, "url", "") or "") == str(url or ""):
                        opened = bool(getattr(doc, "opened", False))
                ref_claims = [str(x) for x in (getattr(ref, "claims", ()) or ())]
                ev_rows.append({
                    "evidence_id": eid, "url": url,
                    "support": str(getattr(ref, "support", "") or ""),
                    "opened": opened,
                    "claim_part": (ref_claims[0] if len(ref_claims) == 1
                                   else (ref_claims or None)),
                    "claim_ids": ref_claims or None,
                    "relation": "",
                    "source_kind": getattr(ref, "source_kind", ""),
                    "published_at": getattr(ref, "published_at", None),
                })
                if opened:
                    for rc in ref_claims:
                        if rc in link_map:
                            link_map[rc].add(eid)
        assessments = []
        for a in (getattr(retrieval, "assessments", ()) or ()):
            if dataclasses.is_dataclass(a):
                assessments.append(dataclasses.asdict(a))
            elif isinstance(a, dict):
                assessments.append(dict(a))
        allowed_urls = {str(r["url"]) for r in ev_rows if r.get("url")}
        known_claims = {str(getattr(c, "claim_id", "")) for c in claims}
        known_evs = {str(r["evidence_id"]) for r in ev_rows}
        try:
            vres = await self.verify_factcheck_writer(
                final_text=text, claims=claims, assessments=assessments,
                evidence_rows=ev_rows, env_summary="legacy_single",
                uncertainty=(getattr(retrieval, "semantic_scope", None)
                             and {"search_status": str(getattr(
                                 retrieval, "search_status", "") or "")}
                             or {}),
                known_claim_ids=known_claims,
                known_evidence_ids=known_evs,
                claim_evidence_map=link_map,
                chat_id=chat_id)
            numeric_ok = True
            if vres is not None and vres.ok:
                from services import factcheck_semantics as _sem
                require_numbers = any(
                    isinstance(a, dict) and a.get("valid", True)
                    for c in claims
                    for a in (getattr(c, "numeric_assertions", ()) or ()))
                if require_numbers or getattr(vres, "numeric_bindings", ()):
                    numeric_ok, _num_defects = (
                        _sem.validate_writer_numeric_attestation(
                            text, getattr(vres, "numeric_bindings", ()),
                            claims=claims, evidence_rows=ev_rows,
                            assessments=assessments,
                            allowed_claim_ids=known_claims,
                            allowed_evidence_ids=known_evs,
                            claim_evidence_map=link_map,
                            require_all=bool(require_numbers),
                            segments=getattr(vres, "segments", None)))
                else:
                    numeric_ok = True
            if vres is not None and vres.ok and numeric_ok:
                urls = [u.rstrip(".,;:!?)]}") for u in _re.findall(
                    r"https?://[^\s<>'\"]+", text)]
                foreign_url = any(u not in allowed_urls for u in urls)
                if not foreign_url:
                    return text
        except Exception:
            logger.warning("[factcheck] legacy writer verification failed",
                           exc_info=True)
        # Rejected draft is never published: emit only server-known verified
        # claims with an explicit limitation.
        from services.factcheck_planner import CLAIM_OUTCOME_CONFIRMED, CLAIM_OUTCOME_REFUTED
        lines = []
        for cov in cov_list:
            cl = getattr(cov, "claim", None)
            if cl is None:
                continue
            outcome = str(getattr(cov, "outcome", "") or "")
            status = ("подтверждается" if outcome == CLAIM_OUTCOME_CONFIRMED
                      else "опровергается" if outcome == CLAIM_OUTCOME_REFUTED
                      else "надёжно не установлено")
            lines.append(f"• {getattr(cl, 'text', '')} — {status}")
        if not lines:
            raise LLMBadResponseError("factcheck: unverified writer answer")
        return ("Проверка по подтверждённым данным:\n" + "\n".join(lines)
                + "\n\nОтвет writer не прошёл смысловую проверку; "
                  "приведены только проверенные утверждения.")
    async def check_claim(
        self,
        target_text: str,
        user_hint: str | None = None,
        forward_source: str | None = None,
        chat_id: int | None = None,
        chat_context: str | None = None,
        search_results: str | None = None,
        retrieval=None,
    ) -> str:
        """Legacy entry point routed through the SAME structured semantic
        contract: scope -> real semantic retrieval -> assessments -> Writer
        verification -> accepted text/verified-only.  No raw draft fallback."""
        started = time.monotonic()

        def duration_ms() -> int:
            return int((time.monotonic() - started) * 1000)

        try:
            from services import factcheck_semantics as sem
            scope = (getattr(retrieval, "semantic_scope", None)
                     if retrieval is not None else None)
            if scope is None:
                scope = await self.analyze_factcheck_scope(
                    material_text=str(target_text or ""),
                    request_text=str(user_hint or ""),
                    context=str(chat_context or ""),
                    attribution=str(forward_source or ""),
                    source_type="text",
                    private_chat=(chat_id is not None and int(chat_id) > 0),
                    correlation_id=None, chat_id=chat_id)
            env = tf.TemporalClaimEnvelope(
                claim_id="legacy", chat_id=chat_id,
                target_tg_message_id=None, target_revision=None,
                target_content_hash=None, trigger_tg_message_id=None,
                claim_text=str(target_text or ""), claim_span=None,
                source_type="text", attribution={}, origin_type=None,
                origin_sender_user_id=None, origin_chat_id=None,
                origin_display_name=None, repost_received_at=None,
                original_published_at=None,
                original_published_precision=None,
                claim_period_from=None, claim_period_to=None,
                claim_period_precision=None, date_source="unknown",
                date_precision="unknown", date_timezone=None,
                date_uncertainty={}, requested_mode="contextual",
                analysis_as_of=int(time.time()),
                request_text=str(user_hint or "") or None,
                semantic_scope=scope)
            run = await self.check_claim_envelope(
                env, chat_context=chat_context, retrieval=retrieval,
                run_id=None)
            result = str(getattr(run, "verdict_text", "") or "").strip()
            if not result:
                raise LLMBadResponseError("factcheck: empty answer")
        except SemanticError as exc:
            _emit_factcheck("failed", level="WARN", chat_id=chat_id,
                            reason_code="model_unavailable",
                            duration_ms=duration_ms())
            raise LLMError(f"factcheck semantic error: {exc}") from exc
        except AllSearchEnginesFailedException:
            _emit_factcheck("failed", level="WARN", chat_id=chat_id,
                            reason_code="provider_unavailable",
                            duration_ms=duration_ms())
            raise
        except LLMError:
            _emit_factcheck("failed", level="WARN", chat_id=chat_id,
                            reason_code="model_unavailable",
                            duration_ms=duration_ms())
            raise
        except Exception:
            _emit_factcheck("failed", level="WARN", chat_id=chat_id,
                            duration_ms=duration_ms())
            raise
        _emit_factcheck("success", chat_id=chat_id,
                        duration_ms=duration_ms())
        return result
    async def _check_claim_pipeline(
        self,
        target_text: str,
        user_hint: str | None = None,
        forward_source: str | None = None,
        chat_id: int | None = None,
        chat_context: str | None = None,
        search_results: str | None = None,
        retrieval=None,
    ) -> str:
        """Фактчек-пайплайн (10.22, ADR-1022-3): агрегатор → (System 2:
        Аналитик JSON → Вербализатор) либо одиночный путь 10.21.

        * ``SYSTEM2_FACTCHECK_ENABLED`` ON → два физических вызова; при
          невалидном JSON/провале Stage-2/исчерпании validator-loop — fallback
          на одиночный путь (пользователь ВСЕГДА получает ответ).
        * OFF → байт-в-байт 10.21 (один вызов `self.llm.generate`/tool-loop).
        * ``search_results`` (W6): готовая выдача единого retrieval-контура
          v2 → агрегатор не вызывается; None → прежний поиск байт-в-байт.
        Raises: AllSearchEnginesFailedException (поиск) / LLMError (LLM)."""
        # F7 (ADR-1023-7 D4): один сквозной id на вердикт фактчека.
        correlation_id = usage_events.new_correlation_id()
        # T-619: лимит и промпт — горячие точки (ConfigCache с settings-фолбеком)
        max_symbols = hot.get("limits.factcheck_max_symbols",
                              settings.FACTCHECK_MAX_SYMBOLS)
        # SOUL-1 (W1 fix-pass, BLOCKER-2): единый резолвер реестра —
        # persisted-значение канона проходит провенанс/вычистку legacy-речи.
        system_prompt = resolve_prompt("prompts.factcheck_system_prompt",
                                       FACTCHECK_SYSTEM_PROMPT)
        # P0-R05-FC: non-empty search_results alone is not proof of a fresh
        # provider call.  Reuse in-run retrieval only when it carries an actual
        # provider trace (or an explicit safe query block); otherwise search.
        verified_reuse = False
        if retrieval is not None:
            provider_calls = tuple(getattr(retrieval, "provider_calls", ()) or ())
            if provider_calls or bool(getattr(retrieval, "search_blocked", False)):
                verified_reuse = True
        if verified_reuse:
            results = str(getattr(retrieval, "search_text", "") or "")
        elif search_results is None or True:
            from services.search_hits import SearchRequest
            results, _typed_batch = await search_text_via_typed(
                self.aggregator,
                SearchRequest(
                    route="factcheck", query=str(target_text or ""),
                    intent_class="claim_check"),
                max_symbols=max_symbols,
            )
        if self.memory is not None and chat_id is not None:
            # WEB-SEARCH-QUALITY-01 (S5 memory boundary): raw search/page
            # results are NOT written to graph memory as confirmed facts.
            # RAG context is still read as chat context (historical raw
            # search rows are excluded on the read side).
            rag = await self.memory.get_rag_context(
                chat_id, target_text, sort_by_timestamp=True)
        else:
            rag = ""
        user = self.build_user_content(target_text, user_hint, forward_source,
                                       results, chat_context=chat_context)
        if rag:
            # FCT-315 (S4 U2, MAN-FCT-22): данные чата — КОНТЕКСТ и внутренние
            # сведения, а не внешнее доказательство публичного тезиса. Раньше
            # RAG шёл СЫРЫМ префиксом user-content (перед <claim>), из-за чего
            # читался как найденные материалы. Теперь — типизированный
            # <chat_context> с явной пометкой «не доказательство»; в
            # <search_results>/<evidence> он не попадает.
            rag_block = (
                '<chat_context note="факты и заметки этого чата — контекст и '
                'внутренние сведения; это НЕ внешнее доказательство '
                'публичного утверждения">\n'
                f"{escape_xml_text(rag)}\n</chat_context>")
            user = self.build_user_content(
                target_text, user_hint, forward_source, results,
                chat_context=_merge_user_context(chat_context, rag_block))
        # UR-C-CLOCK (UR-26.4): время ОЦЕНКИ из ChatClock чата — единый
        # снапшот на проверку (single/stage1/stage2); дата публикации
        # источника остаётся отдельным полем в СВОЁМ поясе (UR-27 не
        # подменяется). chat_id None (unit-вызовы) → блок не выдаётся,
        # причина честно логируется.
        _fc_snap = None
        if chat_id is not None:
            try:
                _fc_snap = await _cclock.snapshot(chat_id)
                user = _cclock.append_time_block(
                    user, _fc_snap, phase=_cclock.PHASE_ANSWER,
                    source_label=None)
            except Exception:      # pragma: no cover - fail-open honest
                logger.warning("[factcheck] chat clock unavailable — no "
                               "time block | chat=%s", chat_id, exc_info=True)
                _fc_snap = None
        if getattr(settings, "SYSTEM2_FACTCHECK_ENABLED", True):
            two_call = await self._check_claim_two_call(
                target_text, user, rag, results, chat_id, max_symbols,
                correlation_id, time_snap=_fc_snap)
            if two_call is not None:
                return two_call
            logger.info(
                "factcheck system2: fallback на одиночный путь 10.21 | chat=%s",
                chat_id)
        # ── Одиночный путь 10.21 (kill-switch / fallback) ──
        # UNIFIED-CORE (P0, 20.10.2026): одиночный путь — тоже пользовательская
        # вербализация: после жанрового канона идут ТЕ ЖЕ Core + Expression
        # (GLOBAL/per-chat, hot-apply); конфиг-слой недоступен → блок пуст
        # (байт-паритет прежней сборки).
        # ASAP-FC-VOICE-01 / A (§3): слои владельца приходят из единственной
        # точки сборки (манифест с причиной пропуска), ручной склейки нет.
        genre_canon = system_prompt.replace("{max_symbols}", str(max_symbols))
        # EVOL §5 (W5): одиночный путь — тоже публичная Writer-фаза. Критика
        # здесь self-assessed: структуры проверенных частей нет (Writer сам и
        # аналитик), поэтому инструкция требует критиковать только уже
        # названные им ошибки и запрещает выдуманное опровержение. Политика —
        # по наличию доказательств прогона. Форма раздела снята (голос внутри
        # рассуждения), гейт политики сохранен.
        critique_block = await _critique_section_block(
            chat_id, critique_policy_for_verdict(
                factual_verdict=None,
                has_evidence=bool(str(results or "").strip())))
        genre_canon = _with_critique_block(genre_canon, critique_block)
        system = await _compose_genre_speech(
            chat_id, writer="factcheck_single", base_prompt=genre_canon,
            run_id=correlation_id)
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        raw, used_tools = await self._invoke_llm(
            messages, target_text, chat_id, correlation_id=correlation_id,
            step="single")
        # UR-26.4: payload-событие одиночного пути 10.21 (kill-switch или
        # fallback после двухвызовного) — та же стадия stage1 с честным
        # кодом маршрута; наличие ChatClock-блока берётся из фактического
        # payload'а вызова.
        _tpe.emit_stage(
            _tpe.STAGE_FC_STAGE1, outcome="success", chat_id=chat_id,
            correlation_id=correlation_id, model=_tpe.llm_model(self.llm),
            provider=_tpe.llm_provider(self.llm),
            finish_reason="generated",
            chars=len(str(raw or "")),
            text_digest=_tpe.text_digest(str(raw or "")),
            clock=_tpe.clock_meta_messages(messages, chat_id=chat_id),
            decision=("single_path:tool_loop" if used_tools
                      else "single_path:plain"))
        return self._finalize(raw, used_tools, rag, results)

    async def _check_claim_two_call(
        self, target_text: str, user: str, rag: str, results: str,
        chat_id: int | None, max_symbols: int,
        correlation_id: str | None = None, *, time_snap=None,
    ) -> str | None:
        """System 2 фактчека. ``None`` → вызывающий уходит на 10.21.

        UR-C-CLOCK: Stage-1 получает блок времени в общем ``user``; Stage-2
        (Writer) — тот же снапшот оценки (один на проверку)."""
        analyst_messages = [
            {"role": "system", "content": resolve_prompt(
                "prompts.factcheck_analyst_system_prompt",
                FACTCHECK_ANALYST_SYSTEM_PROMPT)},
            {"role": "user", "content": user},
        ]
        try:
            raw_analyst, used_tools = await self._invoke_llm(
                analyst_messages, target_text, chat_id,
                correlation_id=correlation_id, step="stage1")
        except Exception as exc:                # таймаут/ошибка Stage-1 → 10.21
            logger.info(
                "factcheck system2: stage1 failed — fallback | chat=%s | "
                "error=%s", chat_id, type(exc).__name__)
            # UR-26.4: транспортный сбой Stage-1 — явное событие с кодом
            # fallback-решения (пользователь получает ответ по 10.21 ниже).
            _tpe.emit_stage(
                _tpe.STAGE_FC_STAGE1, outcome="error", chat_id=chat_id,
                correlation_id=correlation_id,
                model=_tpe.llm_model(self.llm),
                provider=_tpe.llm_provider(self.llm),
                finish_reason=f"llm_{type(exc).__name__}",
                clock=_tpe.clock_meta_messages(
                    analyst_messages, chat_id=chat_id),
                decision="stage1_error:fallback_single")
            return None
        tool_context = str(getattr(raw_analyst, "tool_context", "") or "")
        anchors = collect_allowed_anchors(
            self._trusted_text(rag, results, tool_context))
        analyst_text = strip_reasoning_tags(str(raw_analyst))
        analyst_text, _gstats = strip_phantom_tags(analyst_text, anchors)
        data = parse_factcheck_analysis(analyst_text)
        # UR-26.4: payload-событие Stage-1 (аналитик JSON) — модель/
        # провайдер, маршрут tool-loop/plain, размер/digest ответа
        # аналитика, наличие ChatClock-блока в фактическом payload'е.
        # R17: только числа/коды/digest (без текста анализа).
        _tpe.emit_stage(
            _tpe.STAGE_FC_STAGE1,
            outcome="success" if data is not None else "error",
            chat_id=chat_id, correlation_id=correlation_id,
            model=_tpe.llm_model(self.llm),
            provider=_tpe.llm_provider(self.llm),
            finish_reason="parsed_json" if data is not None
            else "parse_invalid",
            chars=len(str(analyst_text or "")),
            text_digest=_tpe.text_digest(str(analyst_text or "")),
            clock=_tpe.clock_meta_messages(
                analyst_messages, chat_id=chat_id),
            decision=("tool_loop" if used_tools else "plain")
            + ("" if data is not None else ":parse_invalid_fallback"))
        if data is None:
            logger.info(
                "factcheck system2: невалидный JSON аналитика — fallback | "
                "chat=%s", chat_id)
            return None
        response_mode = normalize_response_mode(data.get("response_mode"))
        modes_on = getattr(settings, "SMART_VERBALIZER_MODES_ENABLED", True)
        # ASAP-FC-VOICE-01 / A (§1, §6 инвариант 6): OFF → ПРЕЖНЯЯ заводская
        # редакция вербализатора (байты прода 2.58.148), режимный блок и так
        # не подключается. Активная редакция — исторический голос жанра.
        verbalizer_template = (
            resolve_prompt("prompts.factcheck_verbalizer_system_prompt",
                           FACTCHECK_VERBALIZER_SYSTEM_PROMPT)
            if modes_on else PREV_FACTCHECK_VERBALIZER_VOICE01)
        verbalizer_base = verbalizer_template.replace(
            "{max_symbols}", str(max_symbols))
        # EVOL §5 (W5): жанровая директива критики — в ТОЙ ЖЕ публичной
        # Writer-фазе (второго LLM-вызова нет). Политика считается по
        # структуре проверенных findings: все подтверждены / не проверяемы →
        # директивы нет (выдуманный разгром запрещён). ASAP-FC-VOICE-01 / A:
        # директива действует внутри рассуждения, обязательного раздела с
        # фиксированным заголовком нет.
        critique_block = await _critique_section_block(
            chat_id, critique_policy_for_findings(data.get("findings")))
        verbalizer_base = _with_critique_block(verbalizer_base,
                                               critique_block)
        # UNIFIED-CORE → ASAP-FC-VOICE-01 / A: Core/Expression/Style/примеры
        # приходят из ОДНОЙ точки сборки (manifest с причиной пропуска).
        # Ручная склейка `compose_verbalizer_system(character_block=...)`
        # удалена: иначе owner-слои попадали бы в payload дважды.
        verbalizer_system = await _compose_genre_speech(
            chat_id, writer="factcheck_verbalizer",
            base_prompt=verbalizer_base, run_id=correlation_id)
        # RLR R-03.4/R-06/§3.4: проверенный набор чисел строится из
        # СТРУКТУРНЫХ данных (Stage-1 facts + MetricResult этого хода) и
        # отдаётся Writer'у ЯВНО — до генерации, а не правкой после неё.
        stage2_data = stage2_payload(data)
        numeric_bindings = build_numeric_contract(
            claim_text=target_text,
            writer_payload=json.dumps(stage2_data, ensure_ascii=False),
            metric_results=getattr(raw_analyst, "metric_results", None) or ())
        stage2_data["numbers"] = numeric_contract_payload(numeric_bindings)
        if time_snap is not None:
            # UR-C-CLOCK: Stage-2 получает тот же ChatClock-снапшот оценки.
            stage2_data["server_time"] = {
                "local": "%s %s, %s" % (
                    time_snap.local_datetime.strftime("%d.%m.%Y"),
                    time_snap.local_datetime.strftime("%H:%M"),
                    time_snap.weekday),
                "tz": time_snap.timezone,
                "as_of_utc": time_snap.as_of_utc.strftime(
                    "%Y-%m-%dT%H:%M:%S+00:00"),
            }
        base_messages = [
            {"role": "system", "content": verbalizer_system},
            {"role": "user",
             # spec F3 §3.1: служебный response_mode в Stage-2 не утекает.
             "content": "АНАЛИЗ (JSON):\n" + json.dumps(
                 stage2_data, ensure_ascii=False)},
        ]

        from services.model_slots import task_call_kwargs

        async def _generate(messages):
            return await self.llm.generate(
                messages, module="factcheck", step="stage2",
                correlation_id=correlation_id,
                **task_call_kwargs("factcheck.analysis"))

        # F3 (ADR-1023-3): plain-канал → guard от таблиц (без запрета буллитов,
        # буллиты в фактческе жанром не запрещены).
        enabled_rules = (channel_enabled_rules("plain", response_mode)
                         if modes_on else None)
        # RLR R-04.2: post-L2 numeric-правки (`numeric_contract` →
        # retry/verified_phrase/снятие части) здесь НЕТ. Числа проверяются
        # data-стадией выше и детерминированной сверкой ниже; Writer-текст
        # не переписывается.
        text, stats = await verbalize_validated(
            _generate, base_messages, max_retries=2,
            enabled_rules=enabled_rules,
            dynamic_rules=anticliche_cache.get_rules() or None,
            metatext_reason=_metatext_retry_reason())
        logger.info(
            "factcheck system2 verbalizer | chat=%s | mode=%s | attempts=%d "
            "| retries=%d | hits=%d | fallback=%s", chat_id, response_mode,
            stats.get("attempts", 0), stats.get("retries", 0),
            len(stats.get("hits") or []), bool(stats.get("fallback")))
        # UR-26.4: payload-событие Stage-2 (вербализатор) — режим ответа
        # (response_mode, в т.ч. короткие формы), попытки/ретраи, размер/
        # digest текста, наличие ChatClock-блока в payload'е (Stage-2
        # получает время оценки полем server_time из того же снапшота —
        # честный код отсутствия блока в messages при наличии снапшота).
        _tpe.emit_stage(
            _tpe.STAGE_FC_STAGE2,
            outcome="error" if stats.get("fallback") else "success",
            chat_id=chat_id, correlation_id=correlation_id,
            model=_tpe.llm_model(self.llm),
            provider=_tpe.llm_provider(self.llm),
            finish_reason=("fallback" if stats.get("fallback")
                           else "generated"),
            chars=len(str(text or "")),
            text_digest=_tpe.text_digest(str(text or "")),
            clock=_tpe.clock_meta_messages(base_messages, chat_id=chat_id),
            decision=("mode=%s;attempts=%d;retries=%d;server_time=%s"
                      % (str(response_mode or "unset"),
                         int(stats.get("attempts", 0) or 0),
                         int(stats.get("retries", 0) or 0),
                         "snapshot" if time_snap is not None else "absent")),
            attempt=max(1, int(stats.get("attempts", 1) or 1)))
        if stats.get("fallback"):
            return None
        final_text = self._finalize_text(text, used_tools, tool_context,
                                        rag, results)
        # RLR §3.4/§8: неподтверждённое число не публикуется как факт и НЕ
        # правится в предложении — вместо пересказа идёт структурный отчёт.
        unverified = unvalidated_numbers(final_text, numeric_bindings)
        if unverified:
            logger.warning(
                "factcheck numeric | chat=%s | code=%s | unverified=%d | "
                "action=structural_report", chat_id, NUMBER_UNVALIDATED,
                len(unverified))
            return deterministic_analysis_report(
                data, sources=report_sources_from_text(results, tool_context))
        return final_text

    async def _invoke_llm(self, messages, target_text, chat_id, *,
                          correlation_id: str | None = None,
                          step: str = "single",
                          fallback_payload_adapter=None):
        """Один LLM-вызов: tool-loop (при `tool_router` + `chat_id`) или plain.

        F7 (ADR-1023-7 D4): `correlation_id`/`step` — аддитивная телеметрия
        (когда тулов нет, вызов идёт с переданным `step`)."""
        started = time.monotonic()
        used_tools = False
        from services.model_slots import task_call_kwargs
        if self.tool_router is not None and chat_id is not None:
            lore_enabled = await resolve_lore_compiler_flag(chat_id)
            tools = factcheck_tools(bool(lore_enabled))
            ctx = ToolContext(chat_id, target_text,
                              lore_verbatim_instruction=False,
                              correlation_id=correlation_id)
            _chat_kw = {}
            if fallback_payload_adapter is not None:
                _chat_kw["fallback_payload_adapter"] = fallback_payload_adapter
            raw = await chat_with_tools(
                self.llm, messages, tools=tools,
                router=self.tool_router, ctx=ctx, chat_id=chat_id,
                module="factcheck", correlation_id=correlation_id,
                **_chat_kw,
                **task_call_kwargs("factcheck.analysis"))
            used_tools = True
            # MCA-15 (T-4931, D5): per-turn MetricResult-реестр хода —
            # numeric-гард фактчек-ответа (без второго измерения/судьи).
            try:
                raw.metric_results = list(
                    getattr(ctx, "metric_results", []) or [])
            except Exception:      # str-результат без атрибутов — не гард
                pass
            logger.info(
                "factcheck tool-loop OK | chat=%s | tools=%d | out_chars=%d "
                "| latency_ms=%.0f", chat_id, len(tools), len(raw),
                (time.monotonic() - started) * 1000.0,
            )
        else:
            _plain_kw = {}
            if fallback_payload_adapter is not None and _accepts_kwarg(
                    self.llm.generate, "fallback_payload_adapter"):
                _plain_kw["fallback_payload_adapter"] = fallback_payload_adapter
            raw = await self.llm.generate(
                messages, module="factcheck", step=step,
                correlation_id=correlation_id,
                **_plain_kw,
                **task_call_kwargs("factcheck.analysis"))
            logger.info(
                "factcheck LLM OK | out_chars=%d | latency_ms=%.0f",
                len(raw), (time.monotonic() - started) * 1000.0,
            )
        return raw, used_tools

    @staticmethod
    def _trusted_text(rag, results, tool_context) -> str:
        """Доверенные источники grounding-якорей (S10.21-5: без claim/hint).

        10.23 (F2, ADR-1023-2, R1023F2-04/12): ``chat_context`` (включая
        ``<reply_chains>``) НАМЕРЕННО не принимается — это контекст «не
        доказательства», и его таймстампы (``ДД.ММ.ГГГГ``) не должны
        становиться grounding-якорями и «заземлять» фантомные ``[ММ.ГГГГ]``
        теги. Якоря — только из доказательств: RAG, поисковая выдача,
        tool-контекст. Параметр убран, чтобы исключение нельзя было случайно
        откатить «для симметрии»."""
        parts = [str(rag or ""), str(results or "")]
        if tool_context:
            parts.append(str(tool_context))
        return "\n".join(parts)

    def _finalize(self, raw, used_tools, rag, results) -> str:
        tool_context = str(getattr(raw, "tool_context", "") or "")
        return self._finalize_text(str(raw), used_tools, tool_context,
                                   rag, results)

    def _finalize_text(self, text, used_tools, tool_context, rag, results) -> str:
        """cleanup → grounding-strip → HTML-strip → пустой ответ.

        Review iter1 (H2): whitelist-HTML-теги (`<b>` и пр.) срезаются ВСЕГДА,
        а не только при тулах — фактчек-канал не рендерит HTML, сырой тег
        пользователю показывать нельзя.
        """
        anchors = collect_allowed_anchors(
            self._trusted_text(rag, results, tool_context))
        out = cleanup_llm_text(text)
        out, gstats = strip_phantom_tags(out, anchors)
        if gstats.stripped_phantom or gstats.stripped_bare:
            logger.info(
                "factcheck grounding | stripped_phantom=%d | stripped_bare=%d "
                "| kept=%d",
                gstats.stripped_phantom, gstats.stripped_bare, gstats.kept,
            )
        out = strip_lore_html(out)
        # S16-FC-FINALIZE / SFC-10-06 (owner §10.6): legacy-путь публикует тот же
        # пользовательский текст — служебные метки/ID/окружения сюда не
        # проходят. Пустой после чистки ответ — прежняя честная ошибка.
        out = strip_service_tokens(out)
        if not out.strip():
            raise LLMBadResponseError("factcheck: empty answer")
        return out

    @staticmethod
    def build_user_content(
        target_text: str,
        user_hint: str | None,
        forward_source: str | None,
        search_results: str,
        chat_context: str | None = None,
    ) -> str:
        """Контекст пользователя (42.6 + Epic 65):
        # <claim>…</claim>  — всегда (ПЕРВЫМ — SIGIR'26: улики по краям промпта)
        #   с атрибутом is_forward/forward_source при репосте
        # <chat_context …>…</chat_context> — Epic 65: болтовня чата вокруг цели,
        #   маркирована НЕ-доказательства (NAACL'22/MAD2: контекст помогает);
        # <user_hint>…</user_hint> — только если user_hint задан
        # <search_results>…</search_results> — всегда (ПОСЛЕДНИМ)
        # Все значения — через escape_xml_text (services/summary_xml.py)"""
        claim_text = escape_xml_text(target_text)
        if forward_source:
            claim = (
                f'<claim is_forward="true" '
                f'forward_source="{escape_xml_text(forward_source, quote=True)}">'
                f"{claim_text}</claim>"
            )
        else:
            claim = f"<claim>{claim_text}</claim>"
        parts = [claim]
        if chat_context:
            parts.append(chat_context)       # готовый <chat_context> из chat_context.py
        if user_hint:
            parts.append(f"<user_hint>{escape_xml_text(user_hint)}</user_hint>")
        parts.append(f"<search_results>{escape_xml_text(search_results)}</search_results>")
        return "\n\n".join(parts)

    # ── MCA-20 (ADR-1028-20 D1/D11, round 10.44): envelope-пайплайн ────────
    # ЕДИНЫЙ сервис фактчека (не второй пайплайн, CA-20-1): аналитик →
    # validator/verbalizer и ВСЕ fallback-пути читают один
    # TemporalClaimEnvelope; стадии — data-only БЕЗ инструментов
    # (рекурсивный fact_check невозможен по построению — CA-20-12);
    # BehaviorFrame/стилизация применяются только после TemporalVerdict
    # (CA-20-13). OFF-путь `check_claim` не тронут (бит-в-бит d298f1f).

    async def check_claim_envelope(
        self,
        envelope: tf.TemporalClaimEnvelope,
        *,
        chat_context: str | None = None,
        stage_trace: tf.StageTrace | None = None,
        retrieval=None,
        run_id: str | None = None,
    ) -> tf.TemporalRunResult:
        """Сквозной пайплайн `temporal.factcheck` (8 стадий, D15).

        ``retrieval`` (FC-UNIFY, owner 21.10.2026 §3.2): выдача единого
        retrieval-контура v2 (factcheck_planner.RetrievalOutcome) — внутренний
        temporal-поиск не дублируется (один поиск на прогон); evidence
        строится из структурных строк планировщика (включая primary-выдержки
        SafeFetcher). None → прежний внутренний поиск (теперь тоже смысловые
        запросы, FC-SEMQUERY).

        Raises: LLMBadResponseError (пустой ответ вербализатора на всех
        ветках) — вызывающий решает показ ошибки. Поиск НИКОГДА не делает
        утверждение подтверждённым/опровергнутым сам по себе (F-1/TH-5);
        при пустом evidence существующий аналитик продолжает проверку
        (логика/расчёт/согласованность, §2.4), а положительный вердикт без
        внешних доказательств и без помеченного основания понижается
        сервером до honest insufficient_evidence."""
        trace = stage_trace or tf.StageTrace()
        env = envelope
        # P0-R05-FC: direct service calls also get the structured semantic
        # scope and a real provider search (single decomposition path).
        if getattr(env, "semantic_scope", None) is None \
                and getattr(self, "llm", None) is not None \
                and callable(getattr(self.llm, "generate", None)):
            _scope = await self.analyze_factcheck_scope(
                material_text=env.claim_text,
                request_text=str(getattr(env, "request_text", "") or ""),
                context=chat_context or "",
                attribution=str((env.attribution or {}).get(
                    "display_name", "") if isinstance(env.attribution, dict)
                    else ""),
                source_type=str(env.source_type or "text"),
                private_chat=(int(env.chat_id) > 0
                              if env.chat_id is not None else False),
                correlation_id=run_id, chat_id=env.chat_id)
            if _scope is not None:
                env = dataclasses.replace(env, semantic_scope=_scope)
        trace.add("target_resolve", "success"
                  if env.target_tg_message_id is not None else "skipped")
        # origin/date_resolve: даты уже в envelope (каскад D5); unknown —
        # честный исход, не ошибка.
        trace.add("origin_date_resolve", "success",
                  reason=None if env.date_source != "unknown"
                  else "temporal_date_unknown")
        tf.stage_event("origin_date_resolve", "success", chat_id=env.chat_id,
                       reason_code=env.date_source == "unknown"
                       and "temporal_date_unknown" or None)

        # claim_decompose (D8): части с собственными периодами; числа —
        # REUSE mca-15 (NumericClaim-совместимые словари).
        parts = tf.decompose_claim(env)
        trace.add("claim_decompose", "success")
        tf.stage_event("claim_decompose", "success", chat_id=env.chat_id)
        # A retrieval passed without a current-run provider trace (or explicit
        # safe-query block) is NOT proof of a fresh provider call: run the same
        # semantic retrieval for this run instead of reusing search_text.
        def _is_run_retrieval(obj):
            return bool(
                obj is not None and (
                    getattr(obj, "provider_calls", ())
                    or bool(getattr(obj, "search_blocked", False))
                    or (int(getattr(obj, "queries_attempted", 0) or 0) > 0
                        and getattr(obj, "semantic_scope", None) is not None)))
        retrieval_verified = _is_run_retrieval(retrieval)
        fresh_retrieval = False
        if (retrieval is None or not retrieval_verified) \
                and getattr(env, "semantic_scope", None) is not None \
                and getattr(self, "aggregator", None) is not None:
            from services import factcheck_planner as _fsp
            _scope = env.semantic_scope
            _units = _fsp.claim_units_from_semantic_scope(
                _scope, request_text=str(getattr(env, "request_text", "") or ""))
            _blocked = bool(getattr(_scope, "public_search_blocked", False))
            _queries = []
            _seen = set()
            _unsafe_skipped = 0
            for _q in (getattr(_scope, "queries", ()) or ()):
                _qt = str(getattr(_q, "text", "") or "").strip()
                if not _qt:
                    continue
                if getattr(_q, "public_safe", None) is not True:
                    _unsafe_skipped += 1
                    continue
                from services import audit_redaction as _audit_redaction
                if _audit_redaction.contains_secret(_qt):
                    _unsafe_skipped += 1
                    continue
                if _qt.casefold() in _seen:
                    continue
                _seen.add(_qt.casefold())
                for _u in (_units or ()):
                    _queries.append(_fsp.SearchQuery(
                        text=_qt, intent=_fsp.INTENT_ENTITY_CHECK,
                        claim_id=_u.claim_id))
            if not _queries and not _blocked:
                _blocked = True
            elif _queries and _blocked and _unsafe_skipped:
                _blocked = False
            _plan = _fsp.RetrievalPlan(
                queries=tuple(_queries), needs_web=True,
                needs_primary_fetch=True, claim_text=env.claim_text,
                claims=tuple(_units), semantic_scope=_scope,
                search_blocked=_blocked,
                search_block_reason=str(getattr(_scope, "block_reason", "") or
                                        ("semantic_queries_missing"
                                         if _blocked else "")))
            _assessor = None
            if _units:
                async def _direct_assessor(*, claims, documents,
                                           temporal_context=None,
                                           material_text="", request_text="",
                                           context=""):
                    return await self.assess_factcheck_evidence(
                        claims=claims, documents=documents,
                        temporal_context=temporal_context,
                        material_text=material_text, request_text=request_text,
                        context=context or (chat_context or ""),
                        correlation_id=run_id, chat_id=env.chat_id)
                _assessor = _direct_assessor
            try:
                retrieval = await _fsp.run_retrieval(
                    _plan, aggregator=self.aggregator,
                    semantic_assessor=_assessor,
                    temporal_context={
                        "claim_period_from": env.claim_period_from,
                        "claim_period_to": env.claim_period_to,
                        "original_published_at": env.original_published_at,
                        "repost_received_at": env.repost_received_at,
                        "analysis_as_of": env.analysis_as_of,
                        "requested_mode": env.requested_mode},
                    material_text=env.claim_text,
                    request_text=str(getattr(env, "request_text", "") or ""),
                    context=str(chat_context or ""),
                    correlation_id=run_id)
                fresh_retrieval = retrieval is not None
            except Exception:
                logger.warning("[factcheck] direct semantic retrieval failed",
                               exc_info=True)
                retrieval = None

        retrieval_verified = bool(fresh_retrieval or _is_run_retrieval(retrieval))
        if retrieval is not None and not retrieval_verified:
            # Cannot prove origin and fresh search unavailable/not applicable:
            # do not reuse unverified search_text as if it were a fresh call.
            if not getattr(retrieval, "search_blocked", False):
                retrieval = None
        # temporal_search (D8/FC-UNIFY): выдача ЕДИНОГО retrieval-контура v2,
        # когда план выполнен оркестратором (один поиск на прогон); None →
        # внутренний fallback — теперь тоже СМЫСЛОВЫЕ запросы по частям
        # (FC-SEMQUERY), а не слайс начала публикации. Отказ движков →
        # honest verdict, не исключение до пользователя (F-1).
        plan_results = ""
        if retrieval is not None:
            plan_results = str(getattr(retrieval, "search_text", "") or "")
        results_parts: list[str] = []
        search_reason = None
        # §5.1: машинная причина неудачи внутреннего поиска ветки (пустая/
        # нерелевантная выдача ≠ недоступность провайдеров)
        internal_failure_cause = None
        if plan_results.strip():
            results = plan_results
            trace.add("temporal_search", "success", reason="unified_retrieval")
            tf.stage_event("temporal_search", "success",
                           reason_code="unified_retrieval",
                           chat_id=env.chat_id)
        elif retrieval is not None:
            # Unified retrieval already owns this run: never start a second
            # internal search (no duplicate provider call / no fake search).
            results = ""
            rstatus = str(getattr(retrieval, "search_status", "") or "")
            if bool(getattr(retrieval, "search_blocked", False)):
                search_reason = "temporal_search_blocked"
                internal_failure_cause = "blocked_private_query"
            elif rstatus == "provider_unavailable":
                search_reason = "temporal_insufficient_evidence"
                internal_failure_cause = "provider_error"
            elif rstatus == "empty_results":
                search_reason = "temporal_insufficient_evidence"
                internal_failure_cause = "empty_results"
            elif rstatus in ("source_unreadable", "source_extract_failed"):
                search_reason = "temporal_insufficient_evidence"
                internal_failure_cause = "source_unreadable"
            elif rstatus in ("blocked_private_query",):
                search_reason = "temporal_search_blocked"
                internal_failure_cause = "blocked_private_query"
            else:
                search_reason = "temporal_insufficient_evidence"
                internal_failure_cause = ""
            trace.add("temporal_search",
                      "success" if rstatus == "provider_ok" else "skipped",
                      reason=search_reason)
            tf.stage_event("temporal_search",
                           "success" if rstatus == "provider_ok" else "skipped",
                           reason_code=search_reason, chat_id=env.chat_id)
        else:
            # Direct service calls without orchestrator retrieval: the
            # temporal branch must use semantic queries if present; otherwise
            # temporal search queries are formal-only.
            queries = tf.search_queries_for(parts, env)
            from services.search_aggregator import content_terms
            for q in queries:
                try:
                    # P0-R05-FC + WEB-SEARCH-QUALITY-01: no lexical overlap
                    # prefilter; typed retrieval path feeds the semantic
                    # model assessment.
                    from services.search_hits import SearchRequest
                    chunk, _typed_batch = await search_text_via_typed(
                        self.aggregator,
                        SearchRequest(route="factcheck", query=str(q or ""),
                                      intent_class="claim_check"),
                        max_symbols=2500,
                    )
                except AllSearchEnginesFailedException as exc:
                    search_reason = "temporal_insufficient_evidence"
                    internal_failure_cause = str(
                        getattr(exc, "reason", "") or "provider_error")
                    continue
                except Exception:
                    search_reason = "temporal_insufficient_evidence"
                    internal_failure_cause = "provider_error"
                    continue
                if chunk and str(chunk).strip():
                    results_parts.append(str(chunk))
            results = "\n\n".join(results_parts)
            trace.add("temporal_search",
                      "success" if results else "skipped",
                      reason=search_reason)
            tf.stage_event("temporal_search",
                           "success" if results else "skipped",
                           reason_code=search_reason, chat_id=env.chat_id)

        # evidence_validate (D9): evidence-контракт из выдачи (стабильные
        # ID ev-N); FC-UNIFY: структурные строки единого контура (включая
        # primary-выдержки SafeFetcher с уже извлечёнными датами) вместо
        # повторного разбора текста. D10/§18G.1: попытка fetch/parse даты
        # публикации оставшихся web-evidence (bounded, fail-open) — parse
        # failure не прерывает pipeline и не подставляет now().
        # Пусто → insufficient_evidence (no-false-acceptance).
        #
        # S15-FC-EVIDENCE: доставка строк считается по ЁМКОСТИ фактического
        # маршрута (единый resolver S4), а не по прежнему потолку 20 строк;
        # support не режется историческим 1200; остаток сохраняется
        # указателями и виден аналитику (`<evidence_delivery>`).
        retrieval_refs = ()
        if retrieval is not None:
            retrieval_refs = tuple(
                getattr(getattr(retrieval, "evidence_map", None),
                        "refs", ()) or ())
        route = _route_capacity(self.llm, "primary")
        fallback_route = _route_capacity(self.llm, "fallback")
        if retrieval is not None:
            # F2 (review r1): веб-прогон даёт evidence ТОЛЬКО из структурных
            # строк плана. Прежний fallback разбирал `search_text` заново и
            # возвращал строки с url=None (прод-симптом tfr-6e0ab2db…).
            # Нет проверяемых ссылок → evidence пуст, класс
            # `processing_failed` вместо содержательного «нет данных».
            delivery = _evidence_delivery(
                retrieval, route=route, fallback_results=results,
                refs_only=True)
            evidence = delivery.rows
            if retrieval_refs and evidence:
                # §3.3: выдержка связана с claim-частью, к которой привязана
                # на retrieval-слое (иначе в хранинном evidence claim_part
                # всегда null и связь «тезис ↔ источник» теряется).
                # Preserve ALL justified claim<->evidence links both ways
                # (never only ref.claims[0]).
                claims_by_evidence = {
                    str(getattr(ref, "evidence_id", "")):
                        tuple(str(c) for c in
                              (getattr(ref, "claims", ()) or ()) if str(c))
                    for ref in retrieval_refs
                    if (getattr(ref, "claims", ()) or ())}
                if claims_by_evidence:
                    def _with_links(row):
                        eid = str(row.get("evidence_id"))
                        cids = claims_by_evidence.get(eid)
                        if not cids:
                            return row
                        claim_part = (cids[0] if len(cids) == 1
                                      else json.dumps(list(cids),
                                                      ensure_ascii=False))
                        return {**row, "claim_part": claim_part,
                                "claim_ids": list(cids)}
                    evidence = tuple(_with_links(row) for row in evidence)
                    all_rows_full = tuple(
                        _with_links(row) for row in
                        (getattr(delivery, "all_rows", ()) or evidence))
                    delivery = dataclasses.replace(
                        delivery, rows=evidence, all_rows=all_rows_full)
        else:
            # Внутренний поиск ветки: строки без URL тоже не доказательство
            # (их нельзя открыть и проверить). Порция — по ёмкости маршрута.
            delivery = _evidence_delivery(
                retrieval, route=route, fallback_results=results)
            evidence = tuple(r for r in delivery.rows if r.get("url"))
            delivery = dataclasses.replace(delivery, rows=evidence)
        date_summary = None
        if evidence and tf.evidence_date_fetch_enabled():
            try:
                evidence, date_summary = await tf.enrich_evidence_dates(
                    evidence)
                by_id = {str(r.get("evidence_id")): r for r in evidence}
                delivery = dataclasses.replace(
                    delivery, rows=evidence,
                    all_rows=tuple(by_id.get(str(r.get("evidence_id")), r)
                                   for r in delivery.all_rows))
            except Exception:
                logger.warning("[factcheck] evidence date enrich failed — "
                               "honest unknown", exc_info=True)
                date_summary = None
        trace.add("evidence_validate", "success" if evidence else "skipped",
                  reason=None if evidence else "temporal_insufficient_evidence")
        tf.stage_event("evidence_validate",
                       "success" if evidence else "skipped",
                       reason_code=None if evidence
                       else "temporal_insufficient_evidence",
                       chat_id=env.chat_id)

        correlation_id = str(run_id) if run_id else \
            usage_events.new_correlation_id()
        fallback_used = False
        verdict_reason = search_reason
        # P0-FACTCHECK (§3.6)/§11.2: технический класс исхода retrieval —
        # единая функция (см. `envelope_retrieval_state`), а не «нет URL →
        # поломка разбора».
        retrieval_state = envelope_retrieval_state(
            evidence=evidence, retrieval=retrieval,
            results_text=str(results or ""),
            internal_failure_cause=internal_failure_cause)
        if retrieval_state in _RETRIEVAL_REASON:
            verdict_reason = _RETRIEVAL_REASON[retrieval_state]

        # verdict (D10/D11): data-only JSON-стадия; невалидный JSON →
        # fallback-попытка; обе мимо → честный degraded-вердикт с датами.
        # §18G.3: evidence_refs модели валидируются по current-run
        # allowlist стабильных ID (ev-N) — произвольный service text
        # evidence сам по себе не становится.
        # P0-FACTCHECK-CORRECTIVE (§1/§2.4): пустой evidence больше НЕ
        # подменяет анализ серверным insufficient_evidence — СУЩЕСТВУЮЩИЙ
        # аналитический verdict-вызов выполняется всегда; при пустом
        # evidence payload получает <analysis_context> (статус поиска,
        # разрешение логической/математической проверки, рамка
        # происхождения вывода). Без доказательств положительный вердикт
        # держит только серверный guard `_downgrade_unbacked_positive`
        # (никаких «вспомнил цифру → подтверждено»).
        analysis_context = ("" if evidence
                            else _analysis_context_for_empty_evidence(
                                retrieval_state))
        if not evidence and retrieval_state == RETRIEVAL_NO_RESULTS and int(
                getattr(retrieval, "queries_used", 0) or 0) > 0:
            # §11.2 п.6/§11.3: материалы прочитаны, но цитируемых URL/выдержек
            # нет — это ограничение ССЫЛОЧНОЙ доказательности. Writer обязан
            # сказать именно это, а не «материалы не удалось разобрать».
            analysis_context += (
                "\n<analysis_context>\n"
                "Ограничение ссылочной доказательности: материалы этой выдачи "
                "прочитаны, но проверяемых URL/цитат в них не оказалось. Это "
                "НЕ технический сбой поиска; ссылки в ответе не выдумывать.\n"
                "</analysis_context>")
        # S15 (owner §8.2): остановка поиска бюджетом/deadline — ограничение
        # ПОИСКА, а не доказательство отсутствия; аналитик обязан знать это
        # ДО вердикта, даже когда часть evidence уже есть.
        budget_note = _evidence_context_note(retrieval, evidence)
        if budget_note:
            analysis_context = (analysis_context + "\n" + budget_note
                                if analysis_context else budget_note)
        # S16-FC-FINALIZE (owner §9.3): та же граница поиска, но человеческой
        # фразой — для вербализатора и детерминированного частичного ответа.
        # Без этого при непустом evidence классификация «ok» скрывала
        # техническое прерывание от финального ответа.
        search_boundary = _search_boundary_situation(retrieval, evidence)
        # ASAP-FC-EVIDENCE-STYLE-02 §3.1: покрытие частей известно ДО вердикта
        # (retrieval уже отработал) — аналитик получает статус каждого пункта,
        # чтобы не смешивать технический сбой с «нет данных» и разбирать
        # спорное число отдельно от события.
        claim_coverage = tuple(getattr(retrieval, "claims", ()) or ()) \
            if retrieval is not None else ()

        semantic_assessments = tuple(
            getattr(retrieval, "assessments", ()) or ()) if retrieval is not None else ()

        def _analyst_payload(delivery_obj: EvidenceDelivery) -> str:
            """Payload аналитика для конкретной порции evidence (route-aware)."""
            payload = self._temporal_user_payload(
                env, parts, delivery_obj.rows, chat_context, analysis_context,
                coverage=claim_coverage, delivery=delivery_obj,
                assessments=semantic_assessments)
            if _temporal_snap is not None:
                payload = _cclock.append_time_block(
                    payload, _temporal_snap, phase=_cclock.PHASE_ANSWER)
            return payload

        # UR-C-CLOCK (UR-26.4): время ОЦЕНКИ (ChatClock чата) — отдельный
        # авторитетный блок; даты публикации источника остаются в
        # <temporal_context>/<evidence> в СВОЁМ поясе (UR-27), ChatClock их
        # не подменяет.
        _temporal_snap = None
        try:
            if env.chat_id is not None:
                _temporal_snap = await _cclock.snapshot(env.chat_id)
        except Exception:      # pragma: no cover - fail-open honest
            _temporal_snap = None
        user_payload = _analyst_payload(delivery)
        allowed_refs = ({str(r.get("evidence_id")) for r in evidence
                         if r.get("evidence_id")}
                        if evidence else set())

        def _route_adapter(builder):
            """Recompose под ёмкость ФАКТИЧЕСКИ вызванного fallback-маршрута.

            Owner §7.4: при переходе на fallback/другой endpoint используются
            характеристики фактического маршрута; уменьшенная порция не
            теряется молча — остаток остаётся в `<evidence_delivery>`."""
            if fallback_route is None or not delivery.all_rows:
                return None

            def _adapt(payload):
                try:
                    messages = list(payload.get("messages") or ())
                    if len(messages) < 2:
                        return payload
                    packed = _pack_evidence(
                        delivery.all_rows,
                        budget_chars=fallback_route.input_chars,
                        route=fallback_route)
                    messages[-1] = {**messages[-1],
                                    "content": builder(packed)}
                    return {**payload, "messages": messages}
                except Exception:      # pragma: no cover — fail-open
                    return payload
            return _adapt

        _analyst_adapter = _route_adapter(_analyst_payload)
        raw_payload = await self._temporal_verdict_json(
            tf.TEMPORAL_ANALYST_SYSTEM, user_payload, env,
            correlation_id, step="temporal_verdict",
            fallback_payload_adapter=_analyst_adapter)
        if raw_payload is None:
            fallback_used = True
            raw_payload = await self._temporal_verdict_json(
                tf._TEMPORAL_FALLBACK_SYSTEM, user_payload, env,
                correlation_id, step="temporal_fallback",
                fallback_payload_adapter=_analyst_adapter)
        if raw_payload is None:
            # Обе попытки мимо: честный degraded-вердикт. Техническая
            # причина retrieval (бюджет/недоступность/обработка, §5.1)
            # не маскируется fallback-кодом — режим fallback фиксируется
            # через fallback_used и trace (§5.3).
            fallback_used = True
            if verdict_reason not in _TECHNICAL_RETRIEVAL_REASONS:
                verdict_reason = "temporal_fallback_mode"
            raw_payload = {}
        verdict = tf.verdict_from_payload(raw_payload, env,
                                          fallback_reason=verdict_reason,
                                          allowed_refs=allowed_refs)
        # §2.4: положительный вердикт без внешних доказательств и без
        # помеченного основания самостоятельной проверки → честная
        # неопределённость (существующий enum, части сохраняются).
        _pre_downgrade = str(verdict.factual_verdict or "")
        verdict = _downgrade_unbacked_positive(verdict, evidence)
        _downgraded = (str(verdict.factual_verdict or "") != _pre_downgrade)
        # §7.3: содержательный вывод без поиска не помечается техническим
        # заголовком «проверка не завершена» — реальное состояние поиска
        # остаётся оговоркой в uncertainty (ниже).
        if not evidence and verdict.reason in _TECHNICAL_RETRIEVAL_REASONS \
                and _verdict_is_substantive(verdict):
            verdict = dataclasses.replace(verdict, reason=None)
        # UR-26.4: payload-событие temporal_verdict — код вердикта
        # (decision) + РАЗДЕЛЬНЫЕ маркеры времени ОЦЕНКИ (ChatClock-блок
        # payload'а, as_of_utc в clock) и дат ПУБЛИКАЦИИ источника
        # (date_source/наличие original_published_at в reason_code —
        # остаются в СВОЁМ поясе, UR-27). downgrade — явный код, не
        # молчаливая подмена. R17: digest JSON вердикта, без текстов.
        _verdict_payload_json = json.dumps(raw_payload or {},
                                           ensure_ascii=False, default=str)
        _tpe.emit_stage(
            _tpe.STAGE_FC_TEMPORAL_VERDICT,
            outcome="success" if raw_payload else "error",
            chat_id=getattr(env, "chat_id", None),
            correlation_id=correlation_id,
            model=_tpe.llm_model(self.llm),
            provider=_tpe.llm_provider(self.llm),
            finish_reason=("parsed_json" if raw_payload else "degraded")
            + ("+fallback" if fallback_used else ""),
            chars=len(_verdict_payload_json),
            text_digest=_tpe.text_digest(_verdict_payload_json),
            clock=_tpe.clock_meta_text(user_payload,
                                       chat_id=getattr(env, "chat_id",
                                                       None)),
            decision="v=%s;dg=%s;fb=%s"
            % (str(verdict.factual_verdict or "unknown")[:24],
               "unbacked_positive" if _downgraded else "none",
               "yes" if fallback_used else "no"),
            reason_code="temporal=%s;date_source=%s;pub_date=%s"
            % (str(verdict.temporal_status or "unknown")[:24],
               str(getattr(env, "date_source", "") or "unknown")[:32],
               "present" if getattr(env, "original_published_at", None)
               else "absent"))

        # validator (spec D11/TH-2, CoVe REUSE): bounded data-only
        # перепроверка evidence↔claim — ровно ОДИН вызов, только при
        # аналитик-вердикте ({} после обеих мимо-попыток валидировать
        # нечего). Согласие/мусор → вердикт стоит; disagree проходит
        # ТОЛЬКО через серверный guard (tf.apply_validator). Отказ/невалидный
        # JSON → СУЩЕСТВУЮЩИЙ fallback-путь с существующим reason-кодом
        # (честная деградация, не тихая). Стадия реестра не меняется:
        # исход фиксируется дополнительной записью "verdict" в трассе.
        validator_outcome = None
        if evidence and raw_payload:
            # S15: validator получает ту же серверную границу поиска, что и
            # аналитик (owner §8.2) — остановка бюджетом не превращается в
            # «доказательств нет» на стадии подтверждения вердикта.
            validator_boundary = _evidence_context_note(retrieval, evidence)

            def _validator_payload(delivery_obj: EvidenceDelivery) -> str:
                content = self._temporal_validator_payload(
                    env, verdict, delivery_obj.rows, delivery=delivery_obj,
                    boundary_note=validator_boundary,
                    chat_context=str(chat_context or ""))
                if _temporal_snap is not None:
                    content = _cclock.append_time_block(
                        content, _temporal_snap, phase=_cclock.PHASE_ANSWER)
                return content

            _validator_content = _validator_payload(delivery)
            _validator_adapter = _route_adapter(_validator_payload)
            v_payload = await self._temporal_verdict_json(
                tf.TEMPORAL_VALIDATOR_SYSTEM,
                _validator_content,
                env, correlation_id, step="temporal_validator",
                fallback_payload_adapter=_validator_adapter)
            if v_payload is not None:
                verdict, corrected = tf.apply_validator(verdict, v_payload,
                                                        env)
                validator_outcome = "corrected" if corrected else "validated"
                # UR-26.4: исход CoVe-валидатора — явный код (согласие/
                # понижение вердикта валидатором не бывает молчаливым).
                _validator_json = json.dumps(v_payload, ensure_ascii=False,
                                             default=str)
                _tpe.emit_stage(
                    _tpe.STAGE_FC_TEMPORAL_VALIDATOR, outcome="success",
                    chat_id=getattr(env, "chat_id", None),
                    correlation_id=correlation_id,
                    model=_tpe.llm_model(self.llm),
                    provider=_tpe.llm_provider(self.llm),
                    finish_reason="corrected" if corrected
                    else "validated",
                    chars=len(_validator_json),
                    text_digest=_tpe.text_digest(_validator_json),
                    clock=_tpe.clock_meta_text(
                        _validator_content,
                        chat_id=getattr(env, "chat_id", None)),
                    decision=("validator=%s;corrected=%s"
                              % (validator_outcome, bool(corrected))),
                    attempt=1)
            else:
                validator_outcome = "failed"
                # UR-26.4: отказ/невалидный JSON валидатора — явный код
                # fallback-решения (строгий повтор аналитика ниже).
                _tpe.emit_stage(
                    _tpe.STAGE_FC_TEMPORAL_VALIDATOR, outcome="error",
                    chat_id=getattr(env, "chat_id", None),
                    correlation_id=correlation_id,
                    model=_tpe.llm_model(self.llm),
                    provider=_tpe.llm_provider(self.llm),
                    finish_reason="validator_failed",
                    clock=_tpe.clock_meta_text(
                        _validator_content,
                        chat_id=getattr(env, "chat_id", None)),
                    decision="validator=failed:fallback_retry",
                    attempt=1)
                if not fallback_used:
                    # Существующий fallback-путь (общий слот ≤1 попытки):
                    # валидация не удалась → строгий повтор аналитика;
                    # обе мимо → честный degraded-вердикт.
                    # REV-P1 (§18G.3): allowlist обязателен и здесь —
                    # fallback-промпт может вернуть refs, они фильтруются
                    # тем же current-run allowlist (ev-N), что и у аналитика.
                    fallback_used = True
                    verdict_reason = "temporal_fallback_mode"
                    retry = await self._temporal_verdict_json(
                        tf._TEMPORAL_FALLBACK_SYSTEM, user_payload, env,
                        correlation_id, step="temporal_fallback")
                    verdict = tf.verdict_from_payload(
                        retry or {}, env, fallback_reason=verdict_reason,
                        allowed_refs=allowed_refs)

        trace.add("verdict", "success",
                  reason=verdict.reason or verdict_reason)
        if validator_outcome:
            trace.add("verdict", validator_outcome,
                      reason="temporal_fallback_mode"
                      if validator_outcome == "failed" else None)
        # D10/§18G.4: временная недостаточность (даты оригинала неизвестны И
        # даты публикаций evidence не разпознаны) → bounded uncertainty,
        # НЕ forced certainty (вердикт не повышается и не понижается).
        if evidence and env.date_source == "unknown" and not any(
                r.get("date_parse_status") == "parsed" for r in evidence):
            uncertainty = dict(verdict.uncertainty or {})
            uncertainty.setdefault(
                "dates_unresolved",
                "дата публикации оригинала не определена — временная оценка "
                "ограничена")
            verdict = dataclasses.replace(verdict, uncertainty=uncertainty)
        # P0-FACTCHECK (§3.5): части есть даже без разбора модели — из
        # СЕРВЕРНОЙ декомпозиции, с вердиктом не выше insufficient и
        # привязкой evidence к части (в durable evidence раньше было
        # claim_part=null у всех строк). Положительный вердикт части без
        # доказательства запрещён.
        #
        # F5 (review r1): синтезированные части не должны противоречить
        # положительному общему вердикту («Подтверждается» + все части
        # «данных недостаточно»). Поэтому синтез только для честного
        # insufficient_evidence; иначе разбора частей нет вовсе.
        if not verdict.parts and verdict.factual_verdict == \
                "insufficient_evidence":
            server_parts = _server_parts(env, evidence)
            if server_parts:
                verdict = dataclasses.replace(verdict, parts=server_parts)
        # P0-FACTCHECK (§3.6): технический класс пишется в оговорки, чтобы
        # пользователь и вербализатор не читали «сбой» как «фактов нет».
        caveat = _RETRIEVAL_CAVEAT.get(retrieval_state)
        if caveat:
            uncertainty = dict(verdict.uncertainty or {})
            uncertainty["retrieval_state"] = caveat
            verdict = dataclasses.replace(verdict, uncertainty=uncertainty)
        # S16 (owner §9.3): техническое прерывание при уже собранных материалах
        # — такая же честная оговорка, а не «обычный вердикт»/«нет данных».
        if search_boundary:
            uncertainty = dict(verdict.uncertainty or {})
            uncertainty.setdefault("search_boundary", search_boundary)
            verdict = dataclasses.replace(verdict, uncertainty=uncertainty)
        # ASAP-FC-EVIDENCE-STYLE-02 §3.1/§4: покрытие ПО КАЖДОЙ части —
        # подтверждённые части не растворяются в общем «данных недостаточно»,
        # каждый пробел получает конкретную причину, ссылки части — только
        # claim-привязанные evidence этого прогона.
        if claim_coverage:
            verdict = merge_claim_coverage(verdict, claim_coverage, evidence)
            tf.stage_event("claim_coverage", "success",
                           reason_code=verdict.reason, chat_id=env.chat_id)
        tf.stage_event("verdict", "success", reason_code=verdict.reason,
                       chat_id=env.chat_id)

        # verbalize (D11/CA-20-13): стилизация ПОСЛЕ вердикта; даты/
        # оговорки — обязательная часть payload каждой стадии; все ветки
        # (включая fallback) получают один envelope.
        verification_out: dict = {}
        full_evidence = tuple(
            getattr(delivery, "all_rows", ()) or evidence)
        verdict_text = await self._temporal_verbalize(
            env, verdict, fallback_used, correlation_id,
            retrieval_state=retrieval_state, coverage=claim_coverage,
            evidence=evidence, time_snap=_temporal_snap,
            search_boundary=search_boundary,
            verification_out=verification_out,
            semantic_assessments=semantic_assessments,
            verification_evidence=full_evidence)
        _writer_generated = bool(verdict_text)
        if verification_out.get("blocks"):
            _unc = dict(verdict.uncertainty or {})
            _unc["verified_blocks"] = list(verification_out["blocks"])
            verdict = dataclasses.replace(verdict, uncertainty=_unc)
        elif verification_out.get("rejected"):
            _unc = dict(verdict.uncertainty or {})
            _unc["writer_verification_rejected"] = (
                "Часть ответа не прошла проверку по источникам — ниже "
                "показаны только подтверждённые утверждения.")
            verdict = dataclasses.replace(verdict, uncertainty=_unc)
        _verbalize_reason = None
        if not verdict_text:
            if verification_out.get("rejected") and not fallback_used:
                _verbalize_reason = "writer_verification_rejected"
            elif fallback_used:
                _verbalize_reason = "temporal_fallback_mode"
            else:
                _verbalize_reason = "verbalize_failed"
        trace.add("verbalize", "success" if verdict_text else "skipped",
                  reason=_verbalize_reason)

        if not verdict_text:
            verdict_text = self._temporal_fallback_text(
                env, verdict, retrieval_state=retrieval_state,
                evidence=evidence, search_boundary=search_boundary)

        # §11.3 (FC-EVIDENCE-STATUS-01): диагностика прогона из фактических
        # счётчиков стадии — не из «нет URL». Неизвестное → «нет данных».
        emit_evidence_diagnostics(
            chat_id=env.chat_id, retrieval=retrieval,
            retrieval_state=retrieval_state, evidence=evidence,
            verdict=verdict, pipeline_run_id=correlation_id,
            delivery=delivery)

        _provider_calls = tuple(
            getattr(retrieval, "provider_calls", ()) or ()
            if retrieval is not None else ())
        _search_status = (str(getattr(retrieval, "search_status", "") or "")
                          if retrieval is not None else "")
        _trace_list = trace.as_list()
        if _provider_calls or _search_status:
            _trace_list.append({
                "stage": "provider_calls", "outcome": "success"
                if _search_status == "provider_ok" else _search_status or "unknown",
                "search_status": _search_status,
                "calls": [{
                    "provider": str(c.get("provider") or ""),
                    "outcome": str(c.get("outcome") or ""),
                    "reason": str(c.get("reason") or ""),
                    "query": str(c.get("query") or "")[:160],
                    "latency_ms": c.get("latency_ms"),
                } for c in _provider_calls if isinstance(c, dict)]})
        _trace_list.append({
            "stage": "claim_trace",
            "outcome": "success",
            **(_build_claim_trace(
                env=env, retrieval=retrieval, verdict=verdict,
                evidence_rows=full_evidence,
                verification_out=verification_out,
                verdict_text=verdict_text,
                writer_generated=_writer_generated,
                fallback_used=fallback_used)),
        })
        return tf.TemporalRunResult(
            envelope=env, verdict=verdict, verdict_text=verdict_text,
            evidence_rows=evidence, stage_trace=_trace_list,
            fallback_used=fallback_used, cache_hit=False,
            provider_calls=_provider_calls,
            search_status=_search_status)

    def _temporal_user_payload(
        self, env: tf.TemporalClaimEnvelope, parts, evidence,
        chat_context: str | None, analysis_context: str = "",
        coverage=(),
        delivery: EvidenceDelivery | None = None,
        assessments=(),
    ) -> str:
        """User-content вердиктной стадии: <claim> + <temporal_context>
        (даты/периоды/режим — серверные метаданные, D2) + <evidence> +
        <chat_context> (НЕ доказательства — подпись как в legacy).
        P0-FACTCHECK-CORRECTIVE (§2.4): при пустом evidence добавляется
        <analysis_context> — статус поиска и рамка самостоятельной
        проверки (серверный текст, не доказательства).
        ASAP-FC-EVIDENCE-STYLE-02 §3.1: <claim_coverage> — что именно уже
        проверено по каждой части и чего не хватает (серверные метаданные).
        S15: <evidence_delivery> — машинная граница доставки, когда материалов
        больше, чем поместилось в ёмкость маршрута (остаток не выдумывается).
        """
        sections = [
            "<claim>" + escape_xml_text(env.claim_text) + "</claim>",
            "<temporal_context>" + escape_xml_text(json.dumps({
                "date_source": env.date_source,
                "original_published_at": env.original_published_at,
                "repost_received_at": env.repost_received_at,
                "claim_period": [env.claim_period_from,
                                 env.claim_period_to,
                                 env.claim_period_precision],
                "date_uncertainty": env.date_uncertainty,
                "assessment_mode": env.requested_mode,
                "analysis_as_of": env.analysis_as_of,
            }, ensure_ascii=False)) + "</temporal_context>",
        ]
        # S16-FC-FINALIZE (owner §9.2): предмет может быть вопросом пользователя
        # о СВЯЗАННОЙ ЧАСТИ материала. Тогда исходный материал обязан быть
        # виден аналитику — иначе проверяется вопрос без проверяемого
        # содержания. Когда предмет и есть материал, блок не дублируется.
        material = _distinct_text(getattr(env, "material_claim_text", ""),
                                  env.claim_text)
        if material:
            sections.append("<original_material>"
                            + escape_xml_text(material)
                            + "</original_material>")
        request_text = _distinct_text(getattr(env, "request_text", ""),
                                      env.claim_text, material)
        if request_text:
            sections.append("<user_request>" + escape_xml_text(request_text)
                            + "</user_request>")
        if parts:
            sections.append("<claim_parts>" + escape_xml_text(json.dumps(
                [{"part_id": p.part_id, "text": p.text,
                  "period": [p.period_from, p.period_to],
                  "assertion_kind": str(next((
                      getattr(cov.claim, "assertion_kind", "")
                      for cov in (coverage or ())
                      if str(getattr(getattr(cov, "claim", None),
                                     "claim_id", "") or "")
                      == str(p.part_id)), "") or "unknown")}
                 for p in parts], ensure_ascii=False)) + "</claim_parts>")
        if evidence:
            # §18G.3/§18G.5: каждая выдержка — со стабильным ID и датой
            # публикации (unknown — честно); model evidence_refs ссылаются
            # только на эти ID (allowlist проверяется сервером).
            # §3.3: выдержка помечается claim-частью, к которой привязана.
            # S15: provenance (source_kind/opened/strength) — заголовок и
            # сниппет не выдаются за прочитанный документ (owner §8.2).
            sections.append("<evidence>" + escape_xml_text("\n\n".join(
                "[%s]%s published: %s%s%s\n%s" % (
                    r.get("evidence_id") or "?",
                    (" claim=%s" % r["claim_part"])
                    if r.get("claim_part") else "",
                    _fmt_evidence_date(r.get("published_at")),
                    (" (%s)" % r["published_at_source"])
                    if r.get("published_at_source") else "",
                    (" source=%s;opened=%s;strength=%s%s%s" % (
                        r.get("source_kind") or "unknown",
                        "yes" if r.get("opened") else "no",
                        r.get("strength") or "none",
                        (";publication=%s" % r["publication_kind"])
                        if r.get("publication_kind") else "",
                        (";independent=%s" % ("yes" if r.get("independent", True)
                                              else "no"))
                        if r.get("independence_group") else "")),
                    r["support"])
                for r in evidence)) + "</evidence>")
        if delivery is not None:
            block = delivery.payload_block()
            if block:
                sections.append(block)
        coverage_section = _claim_coverage_payload(coverage)
        if coverage_section:
            sections.append(coverage_section)
        if assessments:
            rows = []
            for a in assessments:
                if dataclasses.is_dataclass(a):
                    rows.append(dataclasses.asdict(a))
                elif isinstance(a, dict):
                    rows.append(dict(a))
            if rows:
                sections.append(
                    "<claim_passage_assessments>"
                    + escape_xml_text(json.dumps(rows, ensure_ascii=False))
                    + "</claim_passage_assessments>")
        if analysis_context:
            sections.append(analysis_context)
        if chat_context:
            sections.append(chat_context)
        return "\n\n".join(sections)

    def _temporal_validator_payload(
        self, env: tf.TemporalClaimEnvelope, verdict: tf.TemporalVerdict,
        evidence,
        delivery: EvidenceDelivery | None = None,
        boundary_note: str = "",
        chat_context: str = "",
    ) -> str:
        """User-content validator-стадии (D11/TH-2, data-only): утверждение +
        серверный контекст + черновой вердикт + выдержки. Untrusted-evidence
        остаётся ДАННЫМИ: экранирование то же, что у аналитика, контейнер
        <search_results> не разрывается содержимым сниппетов.

        S15-FC-EVIDENCE: validator видит ТУ ЖЕ границу доказательств, что и
        аналитик: provenance каждой выдержки (source/opened/strength — сниппет
        не равен прочитанному документу, owner §8.2) и серверную оговорку об
        остановке поиска бюджетом (`boundary_note`), иначе он может утвердить
        вывод «доказательств нет» из искусственного предела."""
        sections = [
            "<claim>" + escape_xml_text(env.claim_text) + "</claim>",
            "<temporal_context>" + escape_xml_text(json.dumps({
                "date_source": env.date_source,
                "original_published_at": env.original_published_at,
                "claim_period": [env.claim_period_from,
                                 env.claim_period_to,
                                 env.claim_period_precision],
                "assessment_mode": env.requested_mode,
            }, ensure_ascii=False)) + "</temporal_context>",
            "<verdict_draft>" + escape_xml_text(json.dumps({
                "factual_verdict": verdict.factual_verdict,
                "temporal_status": verdict.temporal_status,
                "evaluated_period": verdict.evaluated_period,
                "assessment_mode": verdict.assessment_mode,
                "parts": [
                    {"part_id": p.get("part_id") or p.get("claim_id"),
                     "claim_id": p.get("claim_id") or p.get("part_id"),
                     "text": p.get("text", ""),
                     "factual_verdict": p.get("factual_verdict", ""),
                     "evidence_refs": p.get("evidence_refs", [])}
                    for p in (verdict.parts or ()) if isinstance(p, dict)],
            }, ensure_ascii=False)) + "</verdict_draft>",
            "<evidence>" + escape_xml_text("\n\n".join(
                "[%s] published: %s source=%s;opened=%s;strength=%s\n%s" % (
                    r.get("evidence_id") or "?",
                    _fmt_evidence_date(r.get("published_at")),
                    r.get("source_kind") or "unknown",
                    "yes" if r.get("opened") else "no",
                    r.get("strength") or "none",
                    r["support"])
                for r in evidence)) + "</evidence>",
        ]
        # S16-FC-FINALIZE (owner §9.2): валидатор проверяет ТОТ ЖЕ предмет, что
        # аналитик: вопрос о связанной части материала без самого материала
        # проверить нельзя. Дубли предмета не добавляются.
        material = _distinct_text(getattr(env, "material_claim_text", ""),
                                  env.claim_text)
        if material:
            sections.insert(1, "<original_material>"
                            + escape_xml_text(material)
                            + "</original_material>")
        request_text = _distinct_text(getattr(env, "request_text", ""),
                                      env.claim_text, material)
        if request_text:
            sections.insert(2, "<user_request>" + escape_xml_text(request_text)
                            + "</user_request>")
        if delivery is not None:
            block = delivery.payload_block()
            if block:
                sections.append(block)
        if chat_context:
            sections.append(chat_context)
        if boundary_note:
            sections.append(boundary_note)
        return "\n\n".join(sections)

    async def _temporal_verdict_json(
        self, system: str, user_payload: str, env,
        correlation_id: str | None, *, step: str,
        fallback_payload_adapter=None,
    ) -> dict | None:
        """Один data-only LLM-вызов вердиктной стадии → dict|None.

        ``fallback_payload_adapter`` (S15, owner §7.4): при фактическом переходе
        клиента на fallback-модель/endpoint payload recompose'ится под ёмкость
        ЭТОГО маршрута; None → прежнее поведение (payload не меняется)."""
        from services.system2_handoff import parse_json_object
        from services.model_slots import task_call_kwargs
        llm_obj = self._semantic_llm(
            chat_id=getattr(env, "chat_id", None),
            target_text=str(getattr(env, "claim_text", "") or ""),
            correlation_id=correlation_id)
        generate = getattr(llm_obj, "generate", None)
        if generate is None:
            return None
        kwargs = {"module": "factcheck", "step": step,
                  "correlation_id": correlation_id,
                  **task_call_kwargs("factcheck.analysis")}
        if fallback_payload_adapter is not None \
                and _accepts_kwarg(generate, "fallback_payload_adapter"):
            kwargs["fallback_payload_adapter"] = fallback_payload_adapter
        try:
            raw = await generate(
                [{"role": "system", "content": system},
                 {"role": "user", "content": user_payload}], **kwargs)
        except Exception:
            return None
        payload = parse_json_object(str(raw))
        return payload if isinstance(payload, dict) else None

    async def _temporal_verbalize(
        self, env: tf.TemporalClaimEnvelope, verdict: tf.TemporalVerdict,
        fallback_used: bool, correlation_id: str | None,
        *, retrieval_state: str | None = None, coverage=(), evidence=(),
        time_snap=None, search_boundary: str = "",
        verification_out: dict | None = None,
        semantic_assessments=(),
        verification_evidence=(),
    ) -> str:
        """Вербализатор (REUSE существующего контракта фактчека): verdict →
        текст с СОХРАНЕНИЕМ существенных дат/оговорок (SC-R3c). Любой сбой
        → '' (вызывающий берёт детерминированный fallback-текст)."""
        max_symbols = hot.get("limits.factcheck_max_symbols",
                              settings.FACTCHECK_MAX_SYMBOLS)
        try:
            from services.factcheck_prompts import (
                FACTCHECK_VERBALIZER_SYSTEM_PROMPT,
            )
            # ASAP-FC-VOICE-01 / A (§1, §6 инвариант 6): OFF умных режимов →
            # ПРЕЖНЯЯ заводская редакция вербализатора (байты прода), иначе —
            # активная редакция голоса жанра.
            _modes_on = getattr(settings, "SMART_VERBALIZER_MODES_ENABLED",
                                True)
            if _modes_on:
                base = resolve_prompt(
                    "prompts.factcheck_verbalizer_system_prompt",
                    FACTCHECK_VERBALIZER_SYSTEM_PROMPT)
            else:
                from services.factcheck_prompts import (
                    PREV_FACTCHECK_VERBALIZER_VOICE01 as _PREV_VOICE,
                )
                base = _PREV_VOICE
            base = base.replace("{max_symbols}", str(max_symbols))
        except Exception:
            base = ("Перескажи проверку фактов кратко и по-человечески. "
                    "СОХРАНИ существенные даты и оговорки; не выдумывай "
                    "дат и фактов; недостаток данных честно называй.")
        # CFG-06 W5 (06A.5/06B, утечка «период проверки (unknown)»):
        # style_note с техполями удалён; вербализатор получает
        # человекочитаемый дайджест вердикта, сырые служебные поля
        # (enum-статусы, precision, as_of, тех-ключи uncertainty) — мимо
        # payload («unknown» → человеческие слова). Раскладка остального
        # текста (обёртка сообщений, порядок человекочитаемых ключей,
        # fallback_note) сохранена — байт-защита тестом W5.
        payload = {
            "verdict": _human_factual_verdict(verdict.factual_verdict),
            "freshness": _human_temporal_status(verdict.temporal_status),
        }
        period_phrase = _human_evaluated_period(verdict.evaluated_period)
        if period_phrase:
            payload["period"] = period_phrase
        caveats = [str(v).strip()
                   for v in (verdict.uncertainty or {}).values()
                   if str(v or "").strip()]
        if caveats:
            payload["caveats"] = caveats
        # ASAP-FC-VOICE-01 / A (§4): два необязательных смысловых поля
        # Аналитика ТОЙ ЖЕ стадии. Пустое значение в payload не появляется
        # (выдумывать поле запрещено каноном), поэтому Writer видит только
        # действительно установленный разрыв вывода и честный контрапункт.
        _gap = str(getattr(verdict, "inference_gap", "") or "").strip()
        if _gap:
            payload["inference_gap"] = _gap
        _counterpoint = str(getattr(verdict, "counterpoint", "") or "").strip()
        if _counterpoint:
            payload["counterpoint"] = _counterpoint
        payload["parts"] = list(verdict.parts)
        # S16-FC-FINALIZE (owner §9.2): ответ адресуется фактическому предмету.
        # Если пользователь спрашивал о связанной части материала, вербализатор
        # видит и вопрос, и материал (и просьбу о форме, если она была) — иначе
        # он отвечает только на переформулировку и вынужден ограничиваться
        # оговоркой. Это ДАННЫЕ существующей стадии, а не новый жанр/шаблон.
        material = _distinct_text(getattr(env, "material_claim_text", ""),
                                  env.claim_text)
        if material:
            payload["original_material"] = material
        request_text = _distinct_text(getattr(env, "request_text", ""),
                                      env.claim_text, material)
        if request_text:
            payload["user_request"] = request_text
        form_request = str(getattr(env, "form_request", "") or "").strip()
        if form_request:
            payload["requested_form"] = form_request
        # §3.1/§5: покрытие частей — вербализатор пишет КОНКРЕТНЫЕ пробелы
        # (техсбой/нет источников/недоказанное число), а не общее «данных
        # недостаточно» после каждого пункта.
        claim_rows = claim_payload_rows(coverage)
        if claim_rows:
            payload["claims"] = claim_rows
        # R05-FC (FC-04, live 2.58.375): вербализатор получает проверенные
        # открытые выдержки источника с провенансом, а не только статусы
        # частей. Это существующее поле входного контракта («Ты получаешь
        # проверенную запись фактчека … evidence»), поэтому Writer может
        # изложить подтверждённые источником факты (основание, квалификацию,
        # период, обжалование) без домыслов; сниппет остаётся помеченным как
        # неоткрытый и доказательством не подаётся.
        source_rows: list[dict] = []
        for row in (evidence or ()):
            if not isinstance(row, dict):
                continue
            support = str(row.get("support") or "").strip()
            if not support:
                continue
            source_rows.append({
                "evidence_id": str(row.get("evidence_id") or ""),
                "url": row.get("url"),
                "source_kind": str(row.get("source_kind") or "secondary"),
                "publication_kind": str(row.get("publication_kind") or ""),
                "opened": bool(row.get("opened", False)),
                "strength": str(row.get("strength") or ""),
                "relation": str(row.get("relation") or row.get("role") or ""),
                "claim_part": row.get("claim_part"),
                "published_at": row.get("published_at"),
                "material_role": row.get("material_role", ""),
                "publication_kind": row.get("publication_kind", ""),
                "independence_group": row.get("independence_group", ""),
                "independent": bool(row.get("independent", True)),
                "origin_chain": row.get("origin_chain", ""),
                "support": support,
            })
        if source_rows:
            payload["evidence"] = source_rows
        payload["claim"] = env.claim_text
        # UR-C-CLOCK (UR-26.4): вербализатор видит время ОЦЕНКИ из ChatClock
        # (человекочитаемо); даты публикации остаются в своём блоке/полях.
        if time_snap is not None:
            payload["server_time"] = {
                "local": "%s %s, %s" % (
                    time_snap.local_datetime.strftime("%d.%m.%Y"),
                    time_snap.local_datetime.strftime("%H:%M"),
                    time_snap.weekday),
                "tz": time_snap.timezone,
                "as_of_utc": time_snap.as_of_utc.strftime(
                    "%Y-%m-%dT%H:%M:%S+00:00"),
            }
        # FCT-801 (S5 U1): даты публикации оригинала и фактическая дата
        # доказательств — из уже собранных полей evidence (без новых запросов).
        # Неизвестная дата не подменяется now(): блока просто нет.
        dates_payload = _writer_dates_payload(evidence, env)
        if dates_payload:
            payload["dates"] = dates_payload
        # RLR R-03.4/R-06/§3.4: проверенный набор чисел — из структурного
        # payload'а, evidence этого прогона и дат envelope; уходит Writer'у
        # ЯВНО до генерации. Post-L2 numeric-правки здесь нет.
        _contract_assertions = []
        for _cov in (coverage or ()):
            _cl = getattr(_cov, "claim", None)
            _cid = str(getattr(_cl, "claim_id", "") or "")
            for _a in (getattr(_cl, "numeric_assertions", ()) or ()):
                if isinstance(_a, dict):
                    _row = dict(_a)
                    _row.setdefault("claim_id", _cid)
                    _contract_assertions.append(_row)
        numeric_bindings = build_numeric_contract(
            claim_text=env.claim_text,
            writer_payload=json.dumps(payload, ensure_ascii=False),
            evidence_rows=evidence,
            temporal_context=env,
            numeric_assertions=_contract_assertions)
        payload["numbers"] = numeric_contract_payload(numeric_bindings)
        situation = _RETRIEVAL_SITUATION.get(str(retrieval_state or ""))
        if situation:
            # §3.6: вербализатор не должен называть сбой «отсутствием фактов».
            payload["situation"] = situation
        # S16-FC-FINALIZE (owner §9.3): техническая граница поиска существует и
        # тогда, когда часть evidence уже собрана (иначе классификация «ok»
        # скрывала её от ответа). Технический факт — не вердикт по тезису.
        if search_boundary:
            payload["situation"] = (
                f"{payload['situation']}; {search_boundary}"
                if payload.get("situation") else search_boundary)
        if fallback_used:
            payload["fallback_note"] = (
                "структурированный анализ не удался — не утверждай больше, "
                "чем следует из данных")
        # §7.2: анализ без содержания ≠ поиск без результатов. Только когда
        # содержательного анализа НЕТ — короткая честная граница вместо
        # абзацев-компенсаций. Универсального правила длины НЕ вводится:
        # содержательный ответ передаётся как есть (§7.1).
        #
        # S16-FC-FINALIZE (owner §9.3): если часть результата уже получена
        # (части вердикта/собранный evidence/техническая граница), «назови
        # ограничение» больше НЕ подменяет содержательный частичный ответ.
        # Вербализатор получает честное разделение и обязан ответить по нему —
        # живым текстом, без нового шаблона.
        inventory = partial_inventory(verdict, evidence,
                                      search_boundary=search_boundary)
        incomplete = bool(fallback_used or search_boundary or (
            bool(tuple(getattr(verdict, "parts", ()) or ()))
            and not _verdict_is_substantive(verdict)))
        if incomplete and partial_inventory_has_content(inventory):
            payload["partial"] = inventory
            payload["partial_note"] = (
                "разбор неполный — скажи прямо, что подтверждено, что "
                "опровергнуто, что осталось недостаточно подтверждённым и что "
                "технически не проверено. Пиши тем же живым голосом, без "
                "карточек, служебных полей и отдельного раздела: уже собранные "
                "сведения не заменяй общей оговоркой, а техническое прерывание "
                "не делай доказательством истинности или ложности утверждения")
        elif not _verdict_is_substantive(verdict):
            payload["limit_note"] = (
                "содержательного разбора не получилось — коротко назови "
                "фактическое ограничение и какой информации не хватает, "
                "без абзацев ради объёма и без историй про сломанные "
                "инструменты")
        # UNIFIED-CORE → ASAP-FC-VOICE-01 / A: временной вербализатор —
        # пользовательская речь → слои владельца из ЕДИНОЙ точки сборки
        # (Core/Expression/Style/примеры, причина пропуска — в манифесте).
        # Порядок слоёв прежний по смыслу: жанровый канон → Core →
        # Expression (+ её финальный контракт последним) → примеры → Style.
        # EVOL §5 (W5): та же директива критики, что на остальных публичных
        # путях (политика — по проверенному вердикту: supported/insufficient/
        # техсбой → директивы нет).
        _chat = getattr(env, "chat_id", None)
        critique_block = await _critique_section_block(
            _chat, critique_policy_for_verdict(
                factual_verdict=verdict.factual_verdict,
                parts=tuple(verdict.parts or ()),
                reason_code=verdict.reason,
                fallback_used=bool(fallback_used),
                has_evidence=bool(verdict.parts or ())))
        base = _with_critique_block(base, critique_block)
        system = await _compose_genre_speech(
            _chat, writer="factcheck_temporal_verbalizer", base_prompt=base,
            run_id=correlation_id)
        if verification_out is not None:
            _payload_json = json.dumps(payload, ensure_ascii=False)
            verification_out["payload_digest"] = _trace_digest(_payload_json)
            verification_out["payload_chars"] = len(_payload_json)
            verification_out["payload_anchors"] = _writer_payload_anchors(
                payload)
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": "ВЕРДИКТ (JSON):\n" + json.dumps(
                payload, ensure_ascii=False)},
        ]

        from services.model_slots import task_call_kwargs

        async def _generate(msgs):
            return await self.llm.generate(
                msgs, module="factcheck", step="temporal_verbalize",
                correlation_id=correlation_id,
                **task_call_kwargs("factcheck.verbalize"))

        try:
            text, _stats = await verbalize_validated(
                _generate, messages, max_retries=1,
                dynamic_rules=anticliche_cache.get_rules() or None,
                metatext_reason=_metatext_retry_reason())
        except Exception:
            _tpe.emit_stage(
                _tpe.STAGE_FC_TEMPORAL_VERBALIZE, outcome="error",
                chat_id=getattr(env, "chat_id", None),
                correlation_id=correlation_id,
                model=_tpe.llm_model(self.llm),
                provider=_tpe.llm_provider(self.llm),
                finish_reason="verbalize_failed",
                clock=_tpe.clock_meta_messages(messages, chat_id=_chat),
                decision=("verbalize=failed;server_time=%s"
                          % ("snapshot" if time_snap is not None
                             else "absent")))
            return ""
        try:
            out = cleanup_llm_text(strip_reasoning_tags(str(text)))
        except Exception:
            _tpe.emit_stage(
                _tpe.STAGE_FC_TEMPORAL_VERBALIZE, outcome="error",
                chat_id=getattr(env, "chat_id", None),
                correlation_id=correlation_id,
                model=_tpe.llm_model(self.llm),
                provider=_tpe.llm_provider(self.llm),
                finish_reason="cleanup_failed",
                clock=_tpe.clock_meta_messages(messages, chat_id=_chat),
                decision=("verbalize=failed;server_time=%s"
                          % ("snapshot" if time_snap is not None
                             else "absent")))
            return ""
        out = out.strip()
        # S16-FC-FINALIZE / SFC-10-06 (owner §10.6): служебные метки и ID
        # срезаются ДО проверки чисел. Иначе `ev-1`/`p2` из служебной метки
        # выглядели «непроверенным числом» и заменяли живой ответ
        # формализованным структурным отчётом.
        out = strip_service_tokens(out)
        if not out:
            return ""
        # P0-R05-FC: unvalidated numbers are a concrete Writer defect (not a
        # silent rewrite); returned to Writer for one repair within budget,
        # otherwise only verified content is published.
        # ── P0-R05-FC: structured final semantic check of the whole Writer
        # answer (intro, ending, jokes, omissions) against verified claims.
        # No regex/word filtering here; on defect return specific defect to
        # Writer within the existing budget; never publish raw draft.
        verify_fn = getattr(self, "verify_factcheck_writer", None)
        accepted_blocks = None
        if verify_fn is None:
            # Contract cannot degrade to raw ungated Writer draft.
            if verification_out is not None:
                verification_out["rejected"] = True
            logger.warning("[factcheck] semantic verifier unavailable | "
                           "chat=%s | action=verified_only",
                           getattr(env, "chat_id", None))
            return ""
        if verify_fn is not None:
            verify_claims = [cov.claim for cov in (coverage or ())
                             if getattr(cov, "claim", None) is not None]
            if not verify_claims:
                verify_claims = [
                    {
                        "claim_id": str(getattr(p, "part_id", "") or ""),
                        "text": str(getattr(p, "text", "") or ""),
                        "role": str(getattr(p, "role", "fact") or "fact"),
                        "attribution": str(getattr(p, "attribution", "") or ""),
                        "negation": getattr(p, "negation", None),
                        "modality": str(getattr(p, "modality", "fact") or "fact"),
                        "period": "",
                        "numeric_assertions": [
                            dict(a) for a in
                            (getattr(p, "numeric_assertions", ()) or ())
                            if isinstance(a, dict)],
                    }
                    for p in tf.decompose_claim(env)
                ]
            assessments = []
            if semantic_assessments:
                for a in semantic_assessments:
                    if dataclasses.is_dataclass(a):
                        assessments.append(dataclasses.asdict(a))
                    elif isinstance(a, dict):
                        assessments.append(dict(a))
            else:
                for cov in (coverage or ()):
                    for ev in (getattr(cov, "evidence", ()) or ()):
                        role = str(getattr(ev, "role", "") or "")
                        relation = {
                            "supports": "support", "contradicts": "refute",
                            "qualifies": "partial",
                        }.get(role, "context")
                        assessments.append({
                            "claim_id": getattr(ev, "claim_id", ""),
                            "evidence_id": getattr(ev, "evidence_id", ""),
                            "relation": relation,
                            "rationale": getattr(ev, "note", ""),
                            "quote": getattr(ev, "passage", ""),
                            "url": getattr(ev, "url", None),
                            "opened": bool(getattr(ev, "opened", False)),
                        })
            def _verify_claim_id(c) -> str:
                if isinstance(c, dict):
                    return str(c.get("claim_id") or c.get("part_id") or "")
                return str(getattr(c, "claim_id", "")
                           or getattr(c, "part_id", ""))

            allowed_claim_ids = {_verify_claim_id(c) for c in verify_claims
                                 if _verify_claim_id(c)}
            verify_ev_rows = tuple(verification_evidence or evidence or ())
            allowed_ev_ids = {str(r.get("evidence_id") or "")
                              for r in verify_ev_rows if isinstance(r, dict)}
            claim_ev_map = {}
            for _cov in (coverage or ()):
                _cl = getattr(_cov, "claim", None)
                _cid = str(getattr(_cl, "claim_id", "") or "")
                if _cid:
                    claim_ev_map[_cid] = set(
                        str(e.evidence_id) for e in
                        (getattr(_cov, "evidence", ()) or ())
                        if str(e.evidence_id) and
                        str(e.role) in ("supports", "contradicts",
                                        "qualifies", "background_only"))
            env_summary = (
                f"factual={verdict.factual_verdict}; "
                f"temporal={verdict.temporal_status}; "
                f"mode={env.requested_mode}; original_date="
                f"{env.original_published_at}; search={retrieval_state or ''}")
            prior_defects = ()
            accepted_blocks = None
            out_repaired = out
            _has_contract = any(
                b.source == "contract" for b in numeric_bindings)
            from services import factcheck_semantics as _sem
            for attempt in range(2):
                v_kwargs = dict(
                    final_text=out_repaired, claims=verify_claims,
                    assessments=assessments,
                    evidence_rows=verify_ev_rows,
                    env_summary=env_summary,
                    correlation_id=correlation_id,
                    prior_defects=prior_defects)
                optional = {
                    "uncertainty": dict(verdict.uncertainty or {}),
                    "search_boundary": str(search_boundary or ""),
                    "known_claim_ids": allowed_claim_ids,
                    "known_evidence_ids": allowed_ev_ids,
                    "claim_evidence_map": claim_ev_map,
                    "chat_id": getattr(env, "chat_id", None),
                }
                for k, v in optional.items():
                    if _accepts_kwarg(verify_fn, k):
                        v_kwargs[k] = v
                try:
                    vres = await verify_fn(**v_kwargs)
                except Exception:
                    logger.warning("[factcheck] writer semantic verify failed",
                                   exc_info=True)
                    vres = None
                if vres is None:
                    accepted_blocks = None
                    out_repaired = ""
                    break
                # Segment binding contract: every factual segment must carry
                # valid claim ids and valid linked evidence ids; voice-only
                # segment must be explicitly non_factual and carry no evidence.
                foreign = []
                blocks = []
                allowed_urls = {
                    str(r.get("url")) for r in verify_ev_rows
                    if isinstance(r, dict) and r.get("url")}
                for seg in vres.segments:
                    seg_text = str(seg.get("text") or "")
                    cids = [str(c) for c in (seg.get("claim_ids") or ())
                            if str(c) in allowed_claim_ids]
                    eids = [str(e) for e in (seg.get("evidence_ids") or ())
                            if str(e) in allowed_ev_ids]
                    raw_non_factual = seg.get("non_factual") is True
                    if raw_non_factual and (cids or eids):
                        foreign.append({"span": seg_text,
                                        "kind": "attribution",
                                        "detail": ("non_factual segment "
                                                   "cannot carry claim_ids "
                                                   "or evidence_ids"),
                                        "claim_id": cids[0] if cids else None})
                    non_factual = bool(
                        not cids and not eids and (
                            raw_non_factual
                            or _sem.is_formatting_separator(seg_text)))
                    if len(cids) != len(seg.get("claim_ids") or ()) or \
                            len(eids) != len(seg.get("evidence_ids") or ()):
                        foreign.append({"span": seg_text,
                                        "kind": "attribution",
                                        "detail": "segment references unknown claim/evidence id",
                                        "claim_id": None})
                    if not cids and not non_factual:
                        foreign.append({"span": seg_text,
                                        "kind": "unsupported",
                                        "detail": "segment without claim_ids/no non_factual",
                                        "claim_id": None})
                    if not cids and eids:
                        foreign.append({"span": seg_text,
                                        "kind": "url",
                                        "detail": "evidence_ids attached to unbound segment",
                                        "claim_id": None})
                    if non_factual and eids:
                        foreign.append({"span": seg_text,
                                        "kind": "url",
                                        "detail": "voice segment has evidence_ids",
                                        "claim_id": None})
                    if cids and eids:
                        allowed_links = set()
                        for cid in cids:
                            allowed_links |= claim_ev_map.get(str(cid), set())
                        if any(str(e) not in allowed_links for e in eids):
                            foreign.append({"span": seg_text,
                                            "kind": "url",
                                            "detail": "evidence not linked to cited claim",
                                            "claim_id": cids[0]})
                    for u in re.findall(r"https?://[^\s<>'\"]+", seg_text):
                        if u.rstrip(".,;:!?)]}") not in allowed_urls:
                            foreign.append({"span": seg_text,
                                            "kind": "url",
                                            "detail": "foreign URL in segment",
                                            "claim_id": cids[0] if cids else None})
                    blocks.append({
                        "text": seg_text,
                        "claim_ids": cids,
                        "evidence_ids": eids,
                        "non_factual": non_factual,
                        "quotes": tuple(seg.get("quotes") or ()),
                    })
                numeric_defects = ()
                if _has_contract or getattr(vres, "numeric_bindings", ()):
                    _num_ok, numeric_defects = (
                        _sem.validate_writer_numeric_attestation(
                            out_repaired,
                            getattr(vres, "numeric_bindings", ()),
                            claims=verify_claims,
                            evidence_rows=verify_ev_rows,
                            assessments=assessments,
                            metric_results=(),
                            allowed_claim_ids=allowed_claim_ids,
                            allowed_evidence_ids=allowed_ev_ids,
                            claim_evidence_map=claim_ev_map,
                            require_all=bool(_has_contract),
                            segments=blocks))
                    if numeric_defects:
                        logger.warning(
                            "factcheck numeric | chat=%s | code=%s | "
                            "unverified=%d | action=writer_defect",
                            getattr(env, "chat_id", None), NUMBER_UNVALIDATED,
                            len(numeric_defects))
                if vres.ok and not numeric_defects and not foreign:
                    normalized_blocks = []
                    for blk in blocks:
                        cids = list(blk.get("claim_ids") or ())
                        eids = list(blk.get("evidence_ids") or ())
                        non_factual = bool(blk.get("non_factual"))
                        if cids:
                            allowed_ev = set()
                            for cid in cids:
                                allowed_ev |= claim_ev_map.get(str(cid), set())
                            eids = [e for e in eids if str(e) in allowed_ev]
                            if not eids:
                                # Never auto-attach unquoted evidence. A
                                # segment with no explicit evidence_ids may
                                # inherit only evidence IDs it explicitly
                                # quoted verbatim (already parser-validated).
                                quoted_eids = [
                                    str(q_eid) for q_eid, _q in
                                    (blk.get("quotes") or ())
                                    if str(q_eid) in allowed_ev]
                                eids = list(dict.fromkeys(quoted_eids))
                        else:
                            eids = []
                        normalized_blocks.append({
                            "text": blk["text"], "claim_ids": cids,
                            "evidence_ids": eids,
                            "non_factual": non_factual})
                    accepted_blocks = normalized_blocks
                    break
                prior_defects = (
                    tuple(getattr(vres, "defects", ()) or ())
                    + tuple(foreign or ())
                    + tuple(numeric_defects or ())) or (
                    {"kind": "invalid", "detail": "answer rejected",
                     "span": ""},)
                if attempt == 0:
                    defect_note = (
                        "<verification_defects>"
                        + json.dumps(list(prior_defects), ensure_ascii=False)
                        + "</verification_defects>\nТвою проверку отклонили: "
                          "исправь именно эти дефекты, сохранив живой "
                          "авторский голос, подтверждённое объяснение, "
                          "расчёты, точные даты/сроки/этапы и дословные "
                          "цитаты источников; не выбрасывай подтверждённые "
                          "части ответа и не заменяй его голым списком, "
                          "не добавляй новых неподтверждённых фактов.")
                    repair_messages = list(messages) + [
                        {"role": "assistant", "content": out_repaired},
                        {"role": "user", "content": defect_note},
                    ]
                    try:
                        raw2 = await self.llm.generate(
                            repair_messages, module="factcheck",
                            step="temporal_verbalize_repair",
                            correlation_id=correlation_id,
                            **task_call_kwargs("factcheck.verbalize"))
                        out_repaired = cleanup_llm_text(
                            strip_reasoning_tags(str(raw2 or ""))).strip()
                        out_repaired = strip_service_tokens(out_repaired)
                    except Exception:
                        out_repaired = ""
                    if not out_repaired:
                        break
                else:
                    break
            if accepted_blocks is None or not out_repaired:
                # Honest failure: no raw draft publication; caller uses
                # deterministic verified-only fallback.
                logger.warning("[factcheck] writer answer rejected by semantic "
                               "verification | chat=%s | action=verified_only",
                               getattr(env, "chat_id", None))
                if verification_out is not None:
                    verification_out["rejected"] = True
                _tpe.emit_stage(
                    _tpe.STAGE_FC_TEMPORAL_VERBALIZE, outcome="error",
                    chat_id=getattr(env, "chat_id", None),
                    correlation_id=correlation_id,
                    model=_tpe.llm_model(self.llm),
                    provider=_tpe.llm_provider(self.llm),
                    finish_reason="semantic_verification_rejected",
                    clock=_tpe.clock_meta_messages(messages, chat_id=_chat),
                    decision="writer=rejected;unverified_draft=blocked")
                return ""
            out = out_repaired
            if verification_out is not None:
                verification_out["blocks"] = accepted_blocks
        # UR-26.4: payload-событие вербализации — размер/digest текста,
        # маркер снапшота времени оценки (server_time из ChatClock), коды
        # ретраев. Даты публикации остаются отдельными полями вердикта.
        _tpe.emit_stage(
            _tpe.STAGE_FC_TEMPORAL_VERBALIZE, outcome="success",
            chat_id=getattr(env, "chat_id", None),
            correlation_id=correlation_id,
            model=_tpe.llm_model(self.llm),
            provider=_tpe.llm_provider(self.llm),
            finish_reason="generated",
            chars=len(out),
            text_digest=_tpe.text_digest(out),
            clock=_tpe.clock_meta_messages(messages, chat_id=_chat),
            decision=("verbalize=generated;retries=%d;server_time=%s"
                      % (int((_stats or {}).get("retries", 0) or 0),
                         "snapshot" if time_snap is not None else "absent")))
        return out

    @staticmethod
    def _temporal_fallback_text(env: tf.TemporalClaimEnvelope,
                                verdict: tf.TemporalVerdict,
                                *, retrieval_state: str | None = None,
                                evidence=(), search_boundary: str = "") -> str:
        """Детерминированный честный текст (все ветки получают даты, D11):
        краткая дата/неопределённость без технической схемы (D15).

        P0-FACTCHECK (§3.6): технический сбой не маскируется под «мало
        данных» — фраза прямо называет причину (бюджет/недоступность/
        непригодные выдержки).

        S16-FC-FINALIZE (owner §9.3): при отказе вербализатора уже собранный
        результат НЕ превращается в стандартную заглушку — он честно
        разделяется на подтверждённое/опровергнутое/недостаточно
        подтверждённое/технически непроверенное. Заглушка остаётся только
        когда результата действительно нет."""
        import datetime as _dt

        def _fmt(ts):
            if not ts:
                return None
            try:
                return _dt.datetime.fromtimestamp(
                    int(ts), _dt.timezone.utc).strftime("%d.%m.%Y")
            except (ValueError, OverflowError, OSError):
                return None

        openers = {
            RETRIEVAL_BUDGET:
                "Проверку не удалось довести до конца: истёк лимит времени "
                "на поиск. Это не значит, что утверждение опровергнуто.",
            RETRIEVAL_SEARCH_FAILED:
                "Проверку не удалось выполнить: поисковые сервисы не "
                "ответили. Это технический сбой, а не отсутствие фактов.",
            RETRIEVAL_PROCESSING_FAILED:
                "Материалы найти удалось, но пригодных для проверки "
                "выдержек из них получить не вышло.",
            RETRIEVAL_NO_RESULTS:
                "Поиск ответил, но подходящих материалов не дал — поэтому "
                "вывод сделан без внешних источников.",
        }
        inventory = partial_inventory(verdict, evidence,
                                      search_boundary=search_boundary)
        has_partial = partial_inventory_has_content(inventory)
        if _verdict_is_substantive(verdict):
            # §7: содержательный разбор не подменяется сообщением о сбое —
            # даже при отказе вербализатора разбор частей сохраняется.
            opener = ("Внешний поиск не удался, поэтому разбор сделан без "
                      "веб-источников."
                      if str(retrieval_state or "") in (
                          RETRIEVAL_BUDGET, RETRIEVAL_SEARCH_FAILED,
                          RETRIEVAL_PROCESSING_FAILED, RETRIEVAL_NO_RESULTS)
                      else "Проверка неполная — ниже то, что уже установлено.")
            pieces = [opener]
            pieces.extend(partial_inventory_lines(
                inventory, search_boundary=search_boundary))
        elif has_partial:
            if str(retrieval_state or "") in openers:
                # P0-FACTCHECK (§3.6)/FC-05: технический класс поиска называется
                # ДОСЛОВНО прежней честной фразой — частичный разбор идёт после
                # неё, а не вместо неё.
                opener = openers[str(retrieval_state)]
            elif search_boundary:
                opener = (
                    "Проверку не удалось довести до конца: "
                    f"{search_boundary}. Это ограничение проверки, а не "
                    "доказательство истинности или ложности утверждения.")
            else:
                opener = ("Проверку удалось выполнить только частично — ниже "
                          "то, что уже установлено.")
            pieces = [opener]
            pieces.extend(partial_inventory_lines(
                inventory, search_boundary=search_boundary))
        else:
            # R05-FC: при полном сбое называем сбой, при неизвестной причине —
            # отсутствие подтверждённых сведений, но не общий штамп
            # «Недостаточно данных для проверки».
            fallback_line = openers.get(str(retrieval_state or ""))
            if not fallback_line:
                # Внутренний reason-код не выводится в пользовательский
                # текст (диагностика остаётся в трассе/логах).
                fallback_line = ("Проверка не завершена: подтверждённых "
                                 "сведений по утверждению не получено.")
            pieces = [fallback_line]
        orig = _fmt(env.original_published_at)
        if env.date_source in ("telegram_origin", "telegram_message") and orig:
            kind = "оригинала" if env.date_source == "telegram_origin" \
                else "сообщения"
            pieces.append(f"Дата {kind}: {orig}.")
        period = verdict.evaluated_period or {}
        p_from, p_to = _fmt(period.get("from")), _fmt(period.get("to"))
        if p_from and p_to and p_from != p_to:
            pieces.append(f"Проверялось на период {p_from}—{p_to}.")
        elif p_from:
            pieces.append(f"Проверялось на период {p_from}.")
        if verdict.temporal_status == "old_but_valid":
            pieces.append("Возраст публикации сам по себе не делает "
                          "утверждение ложным.")
        return " ".join(pieces)
