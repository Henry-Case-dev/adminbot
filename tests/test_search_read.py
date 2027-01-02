"""WEB-SEARCH-QUALITY-01 S4: typed ToolRouter.run_web_research / read levels,
dates, source pointers, sections, read failures and snippet-only honesty."""
import json
import time

import pytest

from services.search_hits import (
    SearchBatch,
    SearchHit,
    SearchRequest,
    canonicalize_url,
    merge_hits,
    soft_cluster_hits,
)
from services.tool_router import ToolContext, ToolDeps, ToolRouter
from services.web_content_extractor import ExtractedDocument


def _hit(url, *, provider="tavily", title="Title", rank=1,
         source_kind="secondary"):
    return SearchHit(
        query="q", title=title, url=url, canonical_url=canonicalize_url(url),
        snippet="candidate snippet", provider=provider,
        upstream_index=provider, index_identity=provider,
        independence_known=True, rank=rank, read_level="snippet",
        epistemic_state="snippet_found", status="snippet_found",
        source_kind=source_kind)


class _SearchBatchStub:
    def __init__(self, batch):
        self.batch = batch
        self.requests = []

    async def search_batch(self, request, *, trace=None, candidates_limit=None):
        self.requests.append(request)
        return self.batch


class _ExtractorStub:
    def __init__(self, failing_url=None):
        self.failing_url = failing_url
        self.calls = []

    async def extract_document(self, url, ceiling=0):
        self.calls.append(url)
        if url == self.failing_url:
            raise RuntimeError("blocked by safe fetch")
        return ExtractedDocument(
            url=url,
            text="# Title\n\nFull page text with useful details.",
            provider="trafilatura",
            published_at="2025-04-01",
            published_at_source="meta",
            total_chars=44,
            ceiling=ceiling,
        )


def _batch_for(hits):
    merged = merge_hits(tuple(hits), query="q")
    clustered, clusters = soft_cluster_hits(merged)
    return SearchBatch(
        hits=tuple(hits), merged_hits=merged, ranked_hits=clustered,
        clusters=clusters, stop_reason="needs_followup")


class TestRunWebResearch:
    @pytest.mark.asyncio
    async def test_reads_via_existing_fetch_article_path_and_records_levels(self):
        h1 = _hit("https://a.example/page", title="A", rank=1,
                  source_kind="primary")
        h2 = _hit("https://b.example/fail", title="B", rank=2,
                  provider="exa")
        search = _SearchBatchStub(_batch_for([h1, h2]))
        extractor = _ExtractorStub(failing_url=h2.url)
        router = ToolRouter(ToolDeps(search=search, memory=object(),
                                     extractor=extractor))
        ctx = ToolContext(-100, "question")
        ctx.evidence_budget_chars = 5000
        result = await router.run_web_research(
            SearchRequest(route="direct", query="question"), ctx)
        assert result.route == "direct"
        assert len(result.sources) == 1
        src = result.sources[0]
        assert src.url == h1.url
        assert src.read_level in ("parsed", "selected")
        assert src.epistemic_state == "page_read"
        assert src.published_at == "2025-04-01"
        assert src.published_at_source == "meta"
        assert src.provider == "tavily"
        assert src.index_identity == "tavily"
        assert src.delivered_chars > 0
        assert src.full_source_pointer
        assert len(result.read_failures) == 1
        fail = result.read_failures[0]
        assert fail.url == h2.url and fail.read_level == "failed"
        assert result.batch.stop_reason == "sufficient"
        assert extractor.calls == [h1.url, h2.url]

    @pytest.mark.asyncio
    async def test_url_read_route_tries_direct_urls_first(self):
        h1 = _hit("https://a.example/1", rank=1)
        h2 = _hit("https://b.example/2", rank=2)
        search = _SearchBatchStub(_batch_for([h1, h2]))
        extractor = _ExtractorStub()
        router = ToolRouter(ToolDeps(search=search, memory=object(),
                                     extractor=extractor))
        ctx = ToolContext(-100, "q")
        await router.run_web_research(SearchRequest(
            route="web_read", query="q", direct_urls=(h2.url,)), ctx)
        assert extractor.calls[0] == h2.url

    @pytest.mark.asyncio
    async def test_expired_deadline_stops_read_without_network(self):
        from services.search_hits import Deadline
        h1 = _hit("https://a.example/page")
        search = _SearchBatchStub(_batch_for([h1]))
        extractor = _ExtractorStub()
        router = ToolRouter(ToolDeps(search=search, memory=object(),
                                     extractor=extractor))
        ctx = ToolContext(-100, "q")
        result = await router.run_web_research(SearchRequest(
            route="direct", query="q",
            deadline=Deadline(deadline_at=time.time() - 1, source="model",
                              hard=True)), ctx)
        assert extractor.calls == []
        assert result.batch.stop_reason == "deadline"

    @pytest.mark.asyncio
    async def test_user_forbidden_skips_discovery_and_read(self):
        search = _SearchBatchStub(_batch_for([_hit("https://a/1")]))
        extractor = _ExtractorStub()
        router = ToolRouter(ToolDeps(search=search, memory=object(),
                                     extractor=extractor))
        ctx = ToolContext(-100, "q")
        result = await router.run_web_research(SearchRequest(
            route="direct", query="q", user_forbidden=True), ctx)
        assert search.requests == []
        assert result.sources == ()
        assert result.batch.stop_reason == "user_forbidden"

    @pytest.mark.asyncio
    async def test_execute_web_search_is_snippet_adapter_over_typed_path(self):
        import dataclasses
        h = _hit("https://a.example/1", title="Typed Title")
        h = dataclasses.replace(
            h, published_at="2025-05-01", published_at_source="provider")
        search = _SearchBatchStub(_batch_for([h]))
        router = ToolRouter(ToolDeps(search=search, memory=object(),
                                     extractor=_ExtractorStub()))
        ctx = ToolContext(-100, "typed query")
        ctx.evidence_budget_chars = 4000
        ctx.evidence_limits = []
        text = await router._execute_web_search({"query": "typed query"}, ctx)
        assert "Typed Title" in text
        assert "https://a.example/1" in text
        assert "дата публикации: 2025-05-01" in text
        assert len(search.requests) == 1
        assert ctx.evidence_limits
        assert ctx.evidence_limits[-1]["source_read_level"] == "snippet"
        assert ctx.evidence_limits[-1]["tool"] == "execute_web_search"
