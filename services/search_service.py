"""Epic 33/46 — SearchService: пайплайн смарт-поиска (R33-4, Sections 42.6/55.5).

research: SearchAggregator.search → SEARCH_SYSTEM_PROMPT (подстановка
{max_symbols} через .replace) → XML-контекст <query>/<search_results> →
LLMClient.generate → cleanup_llm_text (R33-7, ВСЕГДА). Ошибки поиска/LLM
пробрасываются в хендлер — фразы выбирает хендлер.

Epic 46 (55.5): после aggregator.search() — fire_and_forget-хук
memorize_facts(chat_id, results, "search_fact") (raw-результаты поиска, НЕ
LLM-ответ) + гибридный RAG (get_rag_context) префиксом user-контента.
memory=None / chat_id=None → ровно старое поведение.
"""
import logging
import time

from config.settings import settings
from services import auto_budget
from services import chat_clock
from services import hot_config as hot
from services.llm_client import LLMBadResponseError, LLMClient
from services.search_aggregator import SearchAggregator
from services.search_prompts import SEARCH_SYSTEM_PROMPT
from services.prompt_composer import speech_owner_block
from services.prompt_style_blocks import resolve_prompt
from services import mca_retrieval_context as _mca_rc
from services.summary_cleanup import cleanup_llm_text
from services.summary_memory import MemoryManager, fire_and_forget
from services.summary_xml import escape_xml_text

logger = logging.getLogger(__name__)

# Epic 65: LLM-реранкинг выдачи (Anthropic Contextual Retrieval: rerank даёт
# крупнейший прирост поверх контекста). Компактный утилитарный промпт — НЕ канон.
_RERANK_SYSTEM_PROMPT = (
    "Ты — фильтр поисковой выдачи. Тебе даны запрос и сырые результаты поиска. "
    "Верни ТОЛЬКО фрагменты результатов, реально релевантные запросу, склеенные "
    "в один связный текст (можно сокращать формулировки, но не выдумывать факты). "
    "Ничего не комментируй. Если релевантного нет вообще — верни пустую строку."
)

# Экономия: если после реранка осталось слишком мало — считаем промахом и
# возвращаем исходную выдачу (fail-open, урок BiCon-Gate'26 про семантический дрейф).
_RERANK_MIN_CHARS = 300


def _rerank_usable(original: str, reranked: str) -> bool:
    """Epic 65 (pure): использовать ли результат реранка."""
    return bool(reranked) and len(reranked.strip()) >= _RERANK_MIN_CHARS \
        and len(reranked.strip()) < len(original)


class SearchService:
    """Смарт-поиск: факты из каскада → LLM-выжимка → cleanup."""

    def __init__(self, aggregator: SearchAggregator, llm: LLMClient,
                 memory: MemoryManager | None = None) -> None:
        self.aggregator = aggregator
        self.llm = llm
        self.memory = memory

    async def research(self, query: str, chat_id: int | None = None,
                       chat_context: str | None = None, *,
                       snapshot: chat_clock.TimeSnapshot | None = None) -> str:
        """Смарт-поиск:
        1) results = await self.aggregator.search(query, settings.SEARCH_MAX_SYMBOLS)
        1b) Epic 65: LLM-реранкинг выдачи (SEARCH_RERANK_ENABLED, fail-open)
        2) system = SEARCH_SYSTEM_PROMPT.replace("{max_symbols}", str(settings.SEARCH_MAX_SYMBOLS))
        3) user = [rag] [chat_context] "<query>…</query>\n\n<search_results>…</search_results>"
        4) raw = await self.llm.generate([{system}, {user}])
        5) return cleanup_llm_text(raw)          # R33-7
        Raises: AllSearchEnginesFailedException / LLMError — пробрасываются.

        ASAP-VISION-SYNC-01 §4: поиск НЕ потребляет сырое визуальное
        содержимое само по себе — ``chat_context`` приходит уже собранным из
        ЗАВЕРШЁННЫХ анализов (``chat_context.collect_media_analysis_blocks``),
        а неготовое изображение рендерится честной строкой «ещё не
        распознано». Поэтому `pending` здесь физически не может стать
        доказательством: собственную логику ожидания поиск не заводит
        (единый контракт — ``services.media_readiness``)."""
        # T-619: лимит/флаг реранка/промпт — горячие точки (фолбек settings)
        max_symbols = hot.get("limits.search_max_symbols",
                              settings.SEARCH_MAX_SYMBOLS)
        # ASAP-EVIDENCE-ROUTING-01 v3 (§4.3, волна 4): третий кап того же
        # класса. Раньше агрегатор получал 4000 «слепым» лимитом качества и
        # терял релевантные URL до нашей упаковки. Теперь берётся РЕАЛЬНОЕ
        # окно (`resolve_evidence_tool_window`): технический ceiling — в
        # агрегатор, динамический лимит — в инструкцию выжимки. При
        # `EVIDENCE_WINDOW_DYNAMIC_ENABLED=OFF` лимит остаётся прежним 4000.
        try:
            # SMART D4: окно считается для ФАКТИЧЕСКИ назначенной модели этого
            # клиента (search может идти отдельным ключом/моделью), а не для
            # «главной модели чата» из настроек.
            window = auto_budget.resolve_evidence_tool_window(
                "search",
                model=str(getattr(self.llm, "_chat_model", "") or "") or None,
                base_url=str(getattr(self.llm, "_base_url", "") or "") or None)
            # OFF (legacy) → ровно прежние 4000 и в агрегаторе, и в выжимке.
            search_cap = int(window.effective_limit
                             if window.source == "legacy"
                             else (window.hard_ceiling
                                   or window.effective_limit))
            # `{max_symbols}` в каноне означает ПОТОЛОК ОТВЕТА (не объём
            # выборки), поэтому в инструкцию идёт операторский лимит как есть;
            # технический ceiling влияет только на то, что отдаёт агрегатор.
            digest_cap = int(max_symbols)
        except Exception:      # pragma: no cover - защитная ветка
            search_cap, digest_cap = int(max_symbols), int(max_symbols)
        # SOUL-1 (W1 fix-pass, BLOCKER-2): persisted-значение канона — через
        # единый резолвер реестра (провенанс + вычистка legacy-речи).
        system_prompt = resolve_prompt("prompts.search_system_prompt",
                                       SEARCH_SYSTEM_PROMPT)
        results = await self.aggregator.search(query, search_cap)
        if hot.get("flags.search_rerank_enabled", settings.SEARCH_RERANK_ENABLED) \
                and results.strip():
            results = await self._rerank_results(query, results,
                                                 chat_id=chat_id)
        if self.memory is not None and chat_id is not None:
            fire_and_forget(
                self.memory.memorize_facts(chat_id, results, "search_fact"), "search")
            # 10.20 (БЛОК 2.6, ADR-1020-2): ASC-хронология перед рендером.
            rag = await self.memory.get_rag_context(
                chat_id, query, sort_by_timestamp=True)   # 55.6, никогда не бросает
        else:
            rag = ""
        system = system_prompt.replace("{max_symbols}", str(digest_cap))
        # UNIFIED-CORE (P0, 20.10.2026): выжимка поиска — пользовательская
        # речь → Core + Expression владельца (без конфиг-слоя — байт-паритет).
        owner_block = await speech_owner_block(chat_id)
        if owner_block:
            system = f"{system}\n\n{owner_block}"
        ctx_block = f"{chat_context}\n\n" if chat_context else ""
        user = (f"{rag}\n\n" if rag else "") + ctx_block + (
            f"<query>{escape_xml_text(query)}</query>\n\n"
            f"<search_results>{escape_xml_text(results)}</search_results>")
        started = time.monotonic()
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        # UR-26.6: информационный поиск — пользовательский ответ. Явный
        # snapshot (тесты/будущие call-sites) имеет приоритет; иначе берётся
        # ОДИН ChatClock-снапшот по chat_id. У SearchService нет технического
        # tool-call-site (tool_router ходит в агрегатор), поэтому «магического»
        # дефолта без chat_id здесь нет: chat_id=None → блока нет.
        if snapshot is None and chat_id is not None:
            snapshot = await chat_clock.snapshot(chat_id)
        if snapshot is not None:
            messages = chat_clock.attach_time_context(
                messages, snapshot, phase=chat_clock.PHASE_ANSWER)
        from services.model_slots import task_call_kwargs
        raw = await self.llm.generate(
            messages, chat_id=chat_id, module="search_service", step="digest",
            **task_call_kwargs("search.digest"))
        logger.info(
            "smartsearch LLM OK | out_chars=%d | latency_ms=%.0f",
            len(raw), (time.monotonic() - started) * 1000.0,
        )
        raw = cleanup_llm_text(raw)
        if not raw.strip():
            # Epic 60 (65.1, T-469): пустой ответ → молчание + 🗿 (хендлер).
            raise LLMBadResponseError("smartsearch: empty answer")
        return raw

    async def _rerank_results(self, query: str, results: str,
                              *, chat_id: int | None = None) -> str:
        """Epic 65: LLM-фильтр выдачи. Fail-open: любая ошибка/слишком короткий
        ответ → исходные результаты (WARNING). Никогда не бросает.

        UR-26.6 (D4): технический фильтр — БЕЗ блока часов; единая
        наблюдаемость честно пишет clock_included=false (причина
        `no_time_block`) на фактическом вызове."""
        try:
            from services.model_slots import task_call_kwargs
            reranked = await self.llm.generate(
                [
                    {"role": "system", "content": _RERANK_SYSTEM_PROMPT},
                    {"role": "user", "content": (
                        f"<query>{escape_xml_text(query)}</query>\n\n"
                        f"<search_results>{escape_xml_text(results)}</search_results>"
                    )},
                ],
                chat_id=chat_id, module="search_service", step="rerank",
                **task_call_kwargs("search.rerank"),
            )
        except Exception as exc:
            logger.warning("smartsearch rerank failed — original results | error=%s", exc)
            # MCA-07 (T-3846): адаптер к единому типизированному ядру —
            # статус виден потребителю (timeout/error); текст-компрессия
            # fail-open остаётся (это не выбор ID-кандидатов).
            _mca_rc.emit_stage_event(
                "reranker", "failed",
                reason_code=_mca_rc.classify_rerank_exception(exc))
            return results
        reranked = cleanup_llm_text(reranked)
        if _rerank_usable(results, reranked):
            logger.info("smartsearch rerank OK | %d -> %d chars",
                        len(results), len(reranked))
            _mca_rc.emit_stage_event("reranker", "success")
            return reranked
        logger.info("smartsearch rerank skipped (thin output) | %d -> %d chars",
                    len(results), len(reranked or ""))
        _mca_rc.emit_stage_event("reranker", "skipped",
                                 reason_code="rerank_invalid")
        return results
