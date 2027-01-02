"""WEB-SEARCH-QUALITY-01 S5: memory boundary, evidence read-level honesty,
source_reuse semantics, SmartSearch typed digest/rerank and prompt preservation."""
import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from services import direct_execution as dx
from services import hot_config as hot
from services import search_limits as sl
from services import search_service as search_service_mod
from services import source_reuse
from services import summary_memory
from services.search_hits import (
    SearchBatch,
    SearchHit,
    SearchRequest,
    canonicalize_url,
)
from services.search_service import SearchService


def _batch(hits):
    return SearchBatch(hits=tuple(hits), merged_hits=tuple(hits),
                       ranked_hits=tuple(hits), stop_reason="needs_followup")


class _FakeAggregator:
    def __init__(self, batch):
        self.batch = batch
        self.requests = []
        self._legacy_failure_reason = lambda b: "provider_error"

    async def search_batch(self, request, *, trace=None, candidates_limit=None):
        self.requests.append((request, candidates_limit))
        return self.batch


class TestSearchServiceContract:
    @pytest.mark.asyncio
    async def test_typed_discovery_no_raw_memory_write_and_id_rerank(self,
                                                                      monkeypatch):
        a = SearchHit(
            query="q", title="A", url="https://a.example/1",
            canonical_url=canonicalize_url("https://a.example/1"),
            snippet="alpha snippet", provider="tavily",
            upstream_index="tavily", index_identity="tavily",
            independence_known=True, rank=1, read_level="snippet",
            epistemic_state="snippet_found", status="snippet_found")
        b = SearchHit(
            query="q", title="B", url="https://b.example/2",
            canonical_url=canonicalize_url("https://b.example/2"),
            snippet="beta snippet", provider="exa",
            upstream_index="exa", index_identity="exa",
            independence_known=True, rank=2, read_level="snippet",
            epistemic_state="snippet_found", status="snippet_found")
        agg = _FakeAggregator(_batch([a, b]))
        llm = MagicMock()
        rerank_payload = json.dumps([
            {"hit_id": b.hit_id, "score": 0.9},
            {"hit_id": a.hit_id, "score": 0.1},
        ])
        llm.generate = AsyncMock(side_effect=[rerank_payload, "выжимка"])
        memory = MagicMock()
        memory.memorize_facts = AsyncMock()
        memory.get_rag_context = AsyncMock(return_value="")
        service = SearchService(agg, llm, memory=memory)
        monkeypatch.setattr(hot, "get", lambda key, default=None: default)
        result = await service.research("q", chat_id=-100)
        assert result == "выжимка"
        memory.memorize_facts.assert_not_called()  # raw results not facts
        assert agg.requests and agg.requests[0][0].route == "smartsearch"
        messages = llm.generate.await_args.args[0]
        user_content = messages[1]["content"]
        assert "beta snippet" in user_content
        # original source data still intact after ID rerank
        assert a.url == "https://a.example/1" and b.title == "B"
        # rerank prompt asks for IDs only, not text rewrite
        rerank_system = llm.generate.await_args_list[0].args[0][0]["content"]
        assert "hit_id" in rerank_system and "score" in rerank_system
        assert "JSON" in rerank_system

    @pytest.mark.asyncio
    async def test_response_mode_manual_uses_saved_value_auto_uses_capacity(
            self, monkeypatch):
        hit = SearchHit(
            query="q", title="T", url="https://e/1",
            canonical_url="https://e/1", snippet="S", provider="tavily",
            upstream_index="tavily", index_identity="tavily",
            independence_known=True, rank=1, read_level="snippet",
            epistemic_state="snippet_found", status="snippet_found")
        agg = _FakeAggregator(_batch([hit]))
        llm = MagicMock()
        llm.generate = AsyncMock(return_value="выжимка")
        llm._chat_model = None
        llm._base_url = None
        memory = MagicMock()
        memory.memorize_facts = AsyncMock()
        memory.get_rag_context = AsyncMock(return_value="")
        service = SearchService(agg, llm, memory=memory)
        mapping = {
            "limits.search_response_mode": "manual",
            "limits.search_max_symbols": 8000,
            "flags.search_rerank_enabled": False,
        }
        monkeypatch.setattr(hot, "get",
                            lambda key, default=None: mapping.get(key, default))
        await service.research("q")
        system = llm.generate.await_args.args[0][0]["content"]
        assert "8000" in system
        memory.memorize_facts.assert_not_called()

        mapping.pop("limits.search_response_mode")
        mapping.pop("limits.search_max_symbols")
        llm.generate.reset_mock()
        await service.research("q")
        system2 = llm.generate.await_args.args[0][0]["content"]
        adaptive = str(sl.adaptive_response_limit_chars())
        assert adaptive in system2
        assert "8000" not in system2

    @pytest.mark.asyncio
    async def test_no_hits_raises_honest_search_failure(self, monkeypatch):
        from services.search_aggregator import AllSearchEnginesFailedException
        agg = _FakeAggregator(SearchBatch(stop_reason="all_unavailable"))
        llm = MagicMock()
        llm.generate = AsyncMock()
        service = SearchService(agg, llm)
        monkeypatch.setattr(hot, "get", lambda key, default=None: default)
        with pytest.raises(AllSearchEnginesFailedException):
            await service.research("q")
        llm.generate.assert_not_called()


class TestMemoryBoundary:
    def test_raw_search_fact_is_not_confirmed_origin_and_excluded_from_reads(
            self):
        assert summary_memory.is_historical_search_origin("search_fact")
        assert not summary_memory.is_historical_search_origin("chat_history")
        assert summary_memory._is_historical_search_row(
            {"origin": "search_fact"}) is True
        assert summary_memory._is_historical_search_row(
            {"origin": "chat_history"}) is False
        assert "не перепроверено" in summary_memory._RAG_PREFIXES["search_fact"]

    def test_search_service_and_factcheck_have_no_raw_memorize_hook(self):
        import inspect
        from services import factcheck_service
        src_search = inspect.getsource(search_service_mod)
        src_fc = inspect.getsource(factcheck_service)
        assert 'memorize_facts(chat_id, results, "search_fact")' not in src_search
        assert 'memorize_facts(chat_id, results, "search_fact")' not in src_fc
        assert 'fire_and_forget' not in src_fc

    def test_historical_search_origin_is_downgraded_on_write(self):
        # Any legacy writer passing search_fact cannot create confirmed status.
        import inspect
        from services import summary_memory as sm
        src = inspect.getsource(sm)
        assert 'source_type == "search_fact"' in src


class TestSourceReuseReadBoundary:
    def test_reusable_read_alias_and_delivered_excerpt_not_proof(self):
        key = source_reuse.ClaimKey(entity="e", relation="version")
        record = source_reuse.SourceRecord(
            claim=key, url="https://e/1", read_level="parsed",
            delivered_chars=10, contested=False)
        assert record.reusable_read is True
        assert record.verified_reuse is True
        assert record.as_evidence_fields()["reuse"] is True
        contested = source_reuse.SourceRecord(
            claim=key, url="https://e/1", read_level="parsed",
            delivered_chars=10, contested=True)
        assert contested.reusable_read is False
        assert contested.verified_reuse is False

    def test_snippet_level_store_is_not_returned_as_read(self):
        key = source_reuse.ClaimKey(entity="snippet-check", relation="version")
        source_reuse.store(key, url="https://e/s", snippet="s",
                           read_level="snippet", scope="public")
        assert source_reuse.lookup(key, scope="public") is None
        source_reuse.store(key, url="https://e/s", snippet="read excerpt",
                           read_level="parsed", scope="public")
        found = source_reuse.lookup(key, scope="public")
        assert found is not None and found.read_level == "parsed"
        # bypass forces real refetch
        assert source_reuse.lookup(key, scope="public", bypass=True) is None


class TestEvidenceHonesty:
    def test_evidence_pack_prints_snippet_found_and_page_read(self):
        snippet_src = dx.EvidenceSource(
            tool="execute_web_search", status="ok", content="snippet body",
            total_chars=12, read_level="snippet",
            epistemic_state="snippet_found", published_at="2025-03-11")
        pack = dx.build_evidence_pack(
            dx.ChainResult("", evidence_sources=[snippet_src]),
            capacity_chars=1000)
        header = next(line for line in pack.text.splitlines()
                      if line.startswith("[ИСТОЧНИК 1"))
        assert "сниппет найден" in header
        assert "[ИСТОЧНИК 1 | execute_web_search | ok | сниппет найден | " \
            "дата публикации: 2025-03-11]" == header

        page_src = dx.EvidenceSource(
            tool="fetch_article", status="ok", content="full page text",
            total_chars=14, read_level="parsed",
            epistemic_state="page_read", published_at="2025-03-11")
        pack2 = dx.build_evidence_pack(
            dx.ChainResult("", evidence_sources=[page_src]),
            capacity_chars=1000)
        header2 = next(line for line in pack2.text.splitlines()
                       if line.startswith("[ИСТОЧНИК 1"))
        assert "страница прочитана" in header2
        assert "доказано" not in header2.lower()

    def test_source_records_carry_additive_provenance_fields(self):
        records = dx._parse_search_sources(
            "T\nS\nhttps://e.example/1?utm_source=x", tool="execute_web_search")
        assert len(records) == 1
        rec = records[0]
        assert rec.canonical_url == "https://e.example/1"
        assert rec.read_level == "snippet"
        assert rec.epistemic_state == "snippet_found"

    def test_prompt_text_and_registry_not_reset(self):
        from services.search_prompts import SEARCH_SYSTEM_PROMPT
        assert "{max_symbols}" in SEARCH_SYSTEM_PROMPT
        assert "Максимальный жесткий потолок" in SEARCH_SYSTEM_PROMPT

    def test_initiative_public_query_even_without_structural_claims(self):
        from services import evidence_policy as evp
        from services.direct_l1 import L1Plan
        plan = L1Plan(
            capabilities_needed=("web_search",),
            knowledge_origin="open_world", search_intent="required",
            final_goal="курс биткоина сегодня")
        decision = evp.EvidenceDecision(required=True)
        q = evp.initiative_query(decision, plan=plan)
        assert q and "биткоин" in q.lower()
        # internal observer wording is not the public query
        assert "напомнить" not in q.lower()
        assert "служебн" not in q.lower()
