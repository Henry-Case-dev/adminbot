"""Epic 33/46 + WEB-SEARCH-QUALITY-01 — SearchService: SmartSearch digest.

Production path uses the typed discovery API (``SearchAggregator.search_batch``)
and shared ranking: the old text-rewrite "rerank" is removed.  Optional LLM
rerank returns only hit IDs/scores; original URL/title/snippet/dates remain
byte-unchanged.  SmartSearch keeps its existing owner prompt
(``prompts.search_system_prompt``); ``{max_symbols}`` receives the manual
legacy/own value or a capacity-derived adaptive ceiling in auto mode.

Memory boundary: raw search results are never written to graph memory as
confirmed facts (no ``memorize_facts(..., "search_fact")`` hook).  Existing
RAG context is still read as chat context.
"""
from __future__ import annotations

import json
import logging
import time

from config.settings import settings
from services import auto_budget
from services import chat_clock
from services import search_limits
from services import hot_config as hot
from services.llm_client import LLMBadResponseError, LLMClient
from services.search_aggregator import (
    AllSearchEnginesFailedException,
    SearchAggregator,
)
from services.search_hits import Deadline, SearchRequest
from services.search_prompts import SEARCH_SYSTEM_PROMPT
from services.search_ranking import apply_id_rerank
from services.prompt_composer import speech_owner_block
from services.prompt_style_blocks import resolve_prompt
from services import mca_retrieval_context as _mca_rc
from services.summary_cleanup import cleanup_llm_text
from services.summary_memory import MemoryManager
from services.summary_xml import escape_xml_text

logger = logging.getLogger(__name__)

#: Utility prompt (not owner canon): document semantic ranking returns ONLY
#: IDs/scores; it never rewrites, glues or shortens source text.
_RERANK_BY_IDS_SYSTEM_PROMPT = (
    "Ты ранжируешь найденные документы по смысловому соответствию запросу. "
    "На вход даётся JSON-массив документов с hit_id, title, snippet, url, "
    "published_at. Верни СТРОГО JSON-массив объектов вида "
    "{\"hit_id\": \"...\", \"score\": 0.0..1.0} без пояснений и без текста "
    "документов. Не придумывай hit_id и не переписывай содержимое."
)


def _format_hits_for_digest(hits) -> str:
    blocks: list[str] = []
    for hit in hits or ():
        lines = [str(hit.title or "")]
        snippet = str(hit.snippet or "").strip()
        if snippet:
            lines.append(snippet)
        published = str(hit.published_at or "").strip()
        if published:
            lines.append(f"дата публикации: {published}")
        if hit.url:
            lines.append(str(hit.url))
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


class SearchService:
    """Смарт-поиск: typed discovery → optional ID rerank → LLM-выжимка → cleanup."""

    def __init__(self, aggregator: SearchAggregator, llm: LLMClient,
                 memory: MemoryManager | None = None) -> None:
        self.aggregator = aggregator
        self.llm = llm
        self.memory = memory

    async def _resolve_response_ceiling(self, chat_id: int | None) -> int:
        res = await search_limits.resolve_response_mode(chat_id)
        if res.mode in (search_limits.MODE_MANUAL,
                        search_limits.MODE_LEGACY_MANUAL):
            try:
                value = int(res.value if res.value is not None
                            else settings.SEARCH_MAX_SYMBOLS)
                if value >= 1:
                    return value
            except (TypeError, ValueError):
                pass
        return search_limits.adaptive_response_limit_chars(
            model=str(getattr(self.llm, "_chat_model", "") or "") or None,
            base_url=str(getattr(self.llm, "_base_url", "") or "") or None,
        )

    async def _rerank_hits_by_ids(self, query: str, hits: tuple,
                                  *, chat_id: int | None = None):
        """Return ``(hits, applied)`` with honest fallback on any failure."""
        if len(hits) < 2:
            return hits, False
        try:
            from services.model_slots import task_call_kwargs
            payload = [
                {
                    "hit_id": h.hit_id,
                    "title": h.title,
                    "snippet": h.snippet,
                    "url": h.url,
                    "published_at": h.published_at,
                }
                for h in hits
            ]
            raw = await self.llm.generate(
                [
                    {"role": "system", "content": _RERANK_BY_IDS_SYSTEM_PROMPT},
                    {"role": "user", "content": (
                        f"<query>{escape_xml_text(query)}</query>\n\n"
                        f"<documents>{json.dumps(payload, ensure_ascii=False)}"
                        "</documents>"
                    )},
                ],
                chat_id=chat_id, module="search_service", step="rerank",
                **task_call_kwargs("search.rerank"),
            )
        except Exception as exc:
            logger.warning("smartsearch rerank failed — original order | error=%s",
                           exc)
            _mca_rc.emit_stage_event(
                "reranker", "failed",
                reason_code=_mca_rc.classify_rerank_exception(exc))
            return hits, False
        cleaned = cleanup_llm_text(raw)
        scores = None
        try:
            candidate = json.loads(cleaned)
            if isinstance(candidate, dict):
                candidate = candidate.get("scores") or candidate.get("results")
            if isinstance(candidate, list):
                scores = candidate
        except Exception:
            scores = None
        if scores is None:
            logger.info("smartsearch rerank skipped (invalid id/score payload)")
            _mca_rc.emit_stage_event(
                "reranker", "skipped", reason_code="rerank_invalid")
            return hits, False
        result = apply_id_rerank(hits, scores)
        if not result.applied:
            logger.info("smartsearch rerank rejected (no valid ids)")
            _mca_rc.emit_stage_event(
                "reranker", "skipped", reason_code="rerank_invalid")
            return hits, False
        logger.info("smartsearch rerank OK | ids=%d | rejected=%d",
                    len(result.scores), len(result.rejected_ids))
        _mca_rc.emit_stage_event("reranker", "success")
        return result.hits, True

    async def research(self, query: str, chat_id: int | None = None,
                       chat_context: str | None = None, *,
                       snapshot: chat_clock.TimeSnapshot | None = None) -> str:
        """Смарт-поиск:
        1) typed discovery via SearchAggregator.search_batch;
        1b) optional LLM rerank by hit IDs only;
        2) system = SEARCH_SYSTEM_PROMPT with {max_symbols} replaced by manual
           value (legacy/manual mode) or capacity-derived adaptive ceiling;
        3) user = [rag] [chat_context] <query>/<search_results>;
        4) raw = await llm.generate; 5) cleanup_llm_text.
        Raises AllSearchEnginesFailedException / LLMError.
        """
        deadline_res = await search_limits.resolve_search_deadline(
            chat_id, base_deadline=None)
        deadline = search_limits.deadline_from_mode_resolution(
            deadline_res, base_deadline=None)
        candidates_res = await search_limits.resolve_candidates_mode(chat_id)
        candidates_limit = candidates_res.value
        strategy_override = None
        try:
            _sres, override = await search_limits.resolve_strategy_mode(
                chat_id)
            if override is not None and override.mode == "manual" \
                    and override.validated:
                strategy_override = override
        except Exception:
            strategy_override = None
        request = SearchRequest(
            route="smartsearch",
            query=str(query or ""),
            intent_class="general",
            deadline=deadline,
            strategy_override=strategy_override,
        )
        batch = await self.aggregator.search_batch(
            request, candidates_limit=candidates_limit)
        hits = tuple(batch.ranked_hits or ())
        if not hits:
            reason = self.aggregator._legacy_failure_reason(batch) \
                if hasattr(self.aggregator, "_legacy_failure_reason") \
                else "provider_error"
            raise AllSearchEnginesFailedException(
                f"all search engines failed (smartsearch) | query={query!r}",
                reason=reason)
        if hot.get("flags.search_rerank_enabled",
                   settings.SEARCH_RERANK_ENABLED) and hits:
            hits, _applied = await self._rerank_hits_by_ids(
                query, hits, chat_id=chat_id)
        results = _format_hits_for_digest(hits)
        system_prompt = resolve_prompt("prompts.search_system_prompt",
                                       SEARCH_SYSTEM_PROMPT)
        digest_cap = await self._resolve_response_ceiling(chat_id)
        if self.memory is not None and chat_id is not None:
            rag = await self.memory.get_rag_context(
                chat_id, query, sort_by_timestamp=True)
        else:
            rag = ""
        system = system_prompt.replace("{max_symbols}", str(digest_cap))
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
            raise LLMBadResponseError("smartsearch: empty answer")
        return raw
