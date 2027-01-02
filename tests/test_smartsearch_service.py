"""Tests for services/search_service.py (T-253-B, Section 42.6/42.10).

research: aggregator→SEARCH_SYSTEM_PROMPT→<query>/<search_results>→LLM→cleanup;
ошибки пробрасываются.
"""
from unittest.mock import AsyncMock, MagicMock

import pytest

from config.settings import settings
from services import auto_budget
from services.llm_client import LLMBadResponseError, LLMError
from services.search_aggregator import AllSearchEnginesFailedException
from services.search_service import SearchService
from services.search_hits import SearchBatch, SearchHit, canonicalize_url


def _hit(title="T", url="https://e/1", snippet="snippet"):
    return SearchHit(
        query="q", title=title, url=url, canonical_url=canonicalize_url(url),
        snippet=snippet, provider="tavily", upstream_index="tavily",
        index_identity="tavily", independence_known=True, rank=1,
        read_level="snippet", epistemic_state="snippet_found",
        status="snippet_found")


def _typed_aggregator(hits=None):
    from unittest.mock import MagicMock
    agg = MagicMock()
    batch = SearchBatch(
        hits=tuple(hits or [_hit()]),
        merged_hits=tuple(hits or [_hit()]),
        ranked_hits=tuple(hits or [_hit()]),
        stop_reason="needs_followup")
    agg.search_batch = AsyncMock(return_value=batch)
    agg._legacy_failure_reason = MagicMock(return_value="provider_error")
    return agg, batch


class TestResearch:
    def _service(self, hits=None):
        aggregator, batch = _typed_aggregator(hits)
        llm = MagicMock()
        llm.generate = AsyncMock(return_value="выжимка «да» — суть")
        return SearchService(aggregator, llm), aggregator, llm, batch

    @pytest.mark.asyncio
    async def test_pipeline_and_xml_content(self, monkeypatch):
        from services import hot_config as hot
        monkeypatch.setattr(hot, "get", lambda key, default=None: default)
        service, aggregator, llm, batch = self._service()
        result = await service.research("найди пруфы")
        aggregator.search_batch.assert_awaited_once()
        req = aggregator.search_batch.await_args.args[0]
        assert req.route == "smartsearch"
        messages = llm.generate.await_args.args[0]
        system, user = messages[0]["content"], messages[1]["content"]
        assert "{max_symbols}" not in system
        assert "Максимальный жесткий потолок" in system
        assert "snippet" in user
        assert user.startswith("<query>найди пруфы</query>\n\n<search_results>")

    @pytest.mark.asyncio
    async def test_manual_response_mode_uses_saved_limit(self, monkeypatch):
        from services import hot_config as hot
        mapping = {
            "limits.search_response_mode": "manual",
            "limits.search_max_symbols": 4000,
            "flags.search_rerank_enabled": False,
        }
        monkeypatch.setattr(hot, "get",
                            lambda key, default=None: mapping.get(key, default))
        service, aggregator, llm, batch = self._service()
        await service.research("q")
        system = llm.generate.await_args.args[0][0]["content"]
        assert "4000" in system

    @pytest.mark.asyncio
    async def test_cleanup_applied_to_llm_output(self, monkeypatch):
        from services import hot_config as hot
        monkeypatch.setattr(hot, "get", lambda key, default=None: default)
        monkeypatch.setattr(hot, "get",
                            lambda key, default=None: (
                                False if key == "flags.search_rerank_enabled"
                                else default))
        service, _, _, _ = self._service()
        service.llm.generate = AsyncMock(return_value="«ёлочки» — тире")
        result = await service.research("q")
        assert result == '"ёлочки" - тире'

    @pytest.mark.asyncio
    async def test_query_and_results_xml_escaped(self, monkeypatch):
        from services import hot_config as hot
        monkeypatch.setattr(hot, "get", lambda key, default=None: default)
        service, _, llm, _ = self._service([_hit(snippet="a < b")])
        await service.research("a < b")
        user = llm.generate.await_args.args[0][1]["content"]
        assert "<query>a &lt; b</query>" in user
        assert "a &lt; b" in user

    @pytest.mark.asyncio
    async def test_search_failure_propagates(self, monkeypatch):
        from services import hot_config as hot
        monkeypatch.setattr(hot, "get", lambda key, default=None: default)
        aggregator, batch = _typed_aggregator()
        aggregator.search_batch = AsyncMock(
            return_value=SearchBatch(stop_reason="all_unavailable"))
        llm = MagicMock(); llm.generate = AsyncMock()
        service = SearchService(aggregator, llm)
        with pytest.raises(AllSearchEnginesFailedException):
            await service.research("q")
        llm.generate.assert_not_called()

    @pytest.mark.asyncio
    async def test_llm_failure_propagates(self, monkeypatch):
        from services import hot_config as hot
        monkeypatch.setattr(hot, "get", lambda key, default=None: default)
        service, _, llm, _ = self._service()
        llm.generate = AsyncMock(side_effect=LLMError("llm сдох"))
        with pytest.raises(LLMError):
            await service.research("q")

    @pytest.mark.asyncio
    async def test_empty_answer_raises_bad_response(self, monkeypatch):
        from services import hot_config as hot
        monkeypatch.setattr(hot, "get", lambda key, default=None: default)
        service, _, llm, _ = self._service()
        llm.generate = AsyncMock(return_value="   ")
        with pytest.raises(LLMBadResponseError):
            await service.research("q")


# ── Epic 46 (55.5, T-366-A #17-18) ────────────────────────────────

def _spy_create_task(monkeypatch):
    spy = []
    monkeypatch.setattr(
        "services.summary_memory.asyncio.create_task", lambda coro: spy.append(coro)
    )
    return spy


class TestGraphRagV2Hooks:
    def _service_with_memory(self):
        aggregator, batch = _typed_aggregator()
        llm = MagicMock()
        llm.generate = AsyncMock(return_value="выжимка")
        memory = MagicMock()
        memory.memorize_facts = AsyncMock()
        memory.get_rag_context = AsyncMock(return_value="")
        return SearchService(aggregator, llm, memory=memory), aggregator, llm, memory

    @pytest.mark.asyncio
    async def test_memory_none_old_path_no_create_task(self, monkeypatch):
        spy = _spy_create_task(monkeypatch)
        service, _, llm, _ = TestResearch._service(self)
        result = await service.research("найди пруфы")
        assert result == 'выжимка "да" - суть'
        assert spy == []
        user = llm.generate.await_args.args[0][1]["content"]
        assert user.startswith("<query>найди пруфы</query>")

    @pytest.mark.asyncio
    async def test_chat_id_none_old_path_no_create_task(self, monkeypatch):
        spy = _spy_create_task(monkeypatch)
        service, _, llm, _ = self._service_with_memory()
        result = await service.research("найди пруфы")
        assert result == "выжимка"
        assert spy == []

    @pytest.mark.asyncio
    async def test_memory_set_reads_rag_but_never_writes_raw_search_fact(
            self, monkeypatch):
        spy = _spy_create_task(monkeypatch)
        service, _, llm, memory = self._service_with_memory()
        result = await service.research("найди пруфы", chat_id=-100)
        assert result == "выжимка"
        assert spy == []
        memory.memorize_facts.assert_not_called()
        memory.get_rag_context.assert_awaited_once_with(
            -100, "найди пруфы", sort_by_timestamp=True)
        user = llm.generate.await_args.args[0][1]["content"]
        assert "<search_results>" in user

    @pytest.mark.asyncio
    async def test_rag_context_prefixed_to_user_content(self, monkeypatch):
        service, _, llm, memory = self._service_with_memory()
        memory.get_rag_context = AsyncMock(
            return_value="<context>ctx</context>")
        await service.research("найди пруфы", chat_id=-100)
        user = llm.generate.await_args.args[0][1]["content"]
        assert user.startswith(
            "<context>ctx</context>\n\n<query>найди пруфы</query>")
