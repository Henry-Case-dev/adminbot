"""WEB-SEARCH-QUALITY-01 S3: adaptive strategy, >2 useful waves, real stops,
multi-index selection and model/caller/model-deadline consistency."""
import asyncio
import time

import pytest

from services.search_aggregator import SearchAggregator
from services.search_hits import (
    Deadline,
    EvidenceCapacity,
    ExpectedAspect,
    ProbeOutcome,
    ProviderOutcome,
    QueryVariant,
    SearchRequest,
    StrategyOverride,
)
from services.search_providers.base import ProviderAdapter, effective_timeout
from services.search_strategy import (
    ProviderRuntime,
    StrategyConfig,
    select_providers,
)


class FakeAdapter(ProviderAdapter):
    requires_key = False
    free_mode = True
    capabilities = frozenset({"general", "fresh_news", "technical",
                              "regional_ru", "science"})
    default_timeout = 5.0

    def __init__(self, provider_id, index_identity, *, mode="unique",
                 status="ok", retry_after=None, snippet="snippet",
                 usage=None, delay=0.0):
        super().__init__(client_provider=lambda: None,
                         key_resolver=lambda _k: "")
        self.provider_id = provider_id
        self.index_identity = index_identity
        self.mode = mode
        self.status = status
        self.retry_after = retry_after
        self.snippet = snippet
        self.usage = usage
        self.delay = delay
        self.calls = []
        self.seen_deadlines = []

    async def search(self, variant: QueryVariant, request: SearchRequest):
        self.calls.append(variant)
        self.seen_deadlines.append(request.deadline)
        if self.delay:
            await asyncio.sleep(self.delay)
        if self.status != "ok":
            return ProviderOutcome(
                provider=self.provider_id,
                index_identity=self.index_identity,
                status=self.status, latency_ms=1, result_count=0,
                retry_after_seconds=self.retry_after,
                usage=self.usage,
                error_code=("quota_exhausted" if self.status == "rate_limited"
                            and self.usage else f"http_{self.status}"),
            ), ()
        from services.search_providers.base import make_hit
        if self.mode == "same":
            url = f"https://{self.provider_id}.example/same"
        else:
            idx = len(self.calls)
            url = f"https://{self.provider_id}.example/{idx}"
        hit = make_hit(
            provider=self.provider_id,
            upstream_index=self.index_identity,
            index_identity=self.index_identity,
            variant=variant, request=request,
            title=f"T {variant.text}", url=url,
            snippet=self.snippet, rank=1,
        )
        return ProviderOutcome(
            provider=self.provider_id,
            index_identity=self.index_identity,
            status="ok", latency_ms=1, result_count=1,
        ), (hit,)

    async def probe(self) -> ProbeOutcome:
        return ProbeOutcome(provider=self.provider_id,
                            index_identity=self.index_identity,
                            status="ok", checked_at=int(time.time()))


def _agg(adapters, **kw):
    return SearchAggregator(adapters={a.provider_id: a for a in adapters},
                            **kw)


class TestStrategySelection:
    def _providers(self):
        return [
            ProviderRuntime("tavily", "tavily", frozenset({"general"}),
                            requires_key=True),
            ProviderRuntime("exa", "exa", frozenset({"general", "technical"}),
                            requires_key=True),
            ProviderRuntime("diffbot", "diffbot", frozenset({"general"}),
                            requires_key=True),
            ProviderRuntime("you_free_mcp", "you.com",
                            frozenset({"general", "fresh_news"})),
            ProviderRuntime("ddgs", "unknown",
                            frozenset({"general", "fresh_news"})),
        ]

    def test_simple_general_does_not_call_all_providers(self):
        ids, trace = select_providers(
            SearchRequest(query="q"), self._providers(), StrategyConfig())
        assert 1 <= len(ids) < 5
        assert trace["needed_index_groups"] == 1

    def test_structured_or_fresh_needs_multiple_distinct_indexes(self):
        req = SearchRequest(query="q", intent_class="claim_check",
                            expected_aspects=(
                                ExpectedAspect("a1", "one"),
                                ExpectedAspect("a2", "two"),
                                ExpectedAspect("a3", "three"),
                                ExpectedAspect("a4", "four"),
                            ))
        ids, trace = select_providers(
            req, self._providers(), StrategyConfig(aspects_per_index_group=1))
        assert len(ids) >= 4
        assert len(trace["known_indexes"]) >= 4
        # explicitly configurable, no hidden hard cap in code
        req2 = SearchRequest(query="q", freshness="day")
        ids2, trace2 = select_providers(
            req2, self._providers(), StrategyConfig(freshness_index_groups=2))
        assert len(ids2) >= 2

    def test_manual_override_validates_and_filters_unavailable(self):
        providers = [
            ProviderRuntime("tavily", "tavily", frozenset({"general"}),
                            configured=False),
            ProviderRuntime("exa", "exa", frozenset({"general"})),
            ProviderRuntime("diffbot", "diffbot", frozenset({"general"})),
        ]
        req = SearchRequest(
            query="q", strategy_override=StrategyOverride(
                mode="manual", provider_ids=("tavily", "exa"),
                source="manual_test", validated=True))
        ids, trace = select_providers(req, providers, StrategyConfig())
        assert ids == ("exa",)
        assert "tavily" in trace["override"]["rejected"]
        assert trace["override"]["validated"] is False

    def test_user_forbidden_and_chat_memory_never_select(self):
        for req in (SearchRequest(query="q", user_forbidden=True),
                    SearchRequest(query="q", intent_class="chat_memory")):
            ids, trace = select_providers(req, self._providers())
            assert ids == ()
            assert trace["reason"] == "search_forbidden_or_empty"


class TestAdaptiveWaves:
    @pytest.mark.asyncio
    async def test_more_than_two_useful_waves_continue_until_gaps_done(self):
        alpha = FakeAdapter("alpha", "idx-a")
        beta = FakeAdapter("beta", "idx-b")
        agg = _agg([alpha, beta])
        aspects = (
            ExpectedAspect("a1", "alpha topic"),
            ExpectedAspect("a2", "beta topic"),
            ExpectedAspect("a3", "gamma topic"),
        )
        req = SearchRequest(
            query="question", intent_class="claim_check",
            expected_aspects=aspects, request_id="req-waves")
        batch = await agg.search_batch(req)
        # initial wave + one refinement wave per gap => 4 rounds (>2 useful
        # waves), no fixed wave cap.
        assert len(batch.rounds) == 4
        assert len(batch.rounds) >= 3
        assert all(len(r.variants) >= 1 for r in batch.rounds)
        assert all(r.progress.is_progress for r in batch.rounds)
        assert all(len(a.calls) == 4 for a in (alpha, beta))
        assert batch.stop_reason == "needs_followup"
        assert set(batch.coverage.covered_aspect_ids) == {"a1", "a2", "a3"}

    @pytest.mark.asyncio
    async def test_no_progress_stops_instead_of_looping(self):
        alpha = FakeAdapter("alpha", "idx-a", mode="same")
        beta = FakeAdapter("beta", "idx-b", mode="same")
        agg = _agg([alpha, beta])
        req = SearchRequest(
            query="question", intent_class="claim_check",
            expected_aspects=(ExpectedAspect("a1", "one"),
                              ExpectedAspect("a2", "two")))
        batch = await agg.search_batch(req)
        assert batch.stop_reason in ("no_new_hits", "no_coverage_gain")
        # did not spin through every gap blindly after no progress
        assert len(batch.rounds) <= 2

    @pytest.mark.asyncio
    async def test_retry_after_and_quota_and_all_unavailable_stops(self):
        agg = _agg([FakeAdapter("alpha", "idx-a", status="rate_limited",
                                retry_after=30)])
        batch = await agg.search_batch(SearchRequest(query="q"))
        assert batch.stop_reason == "retry_after"
        assert batch.ranked_hits == ()

        agg2 = _agg([FakeAdapter(
            "alpha", "idx-a", status="rate_limited", retry_after=30,
            usage={"quota_exhausted": True})])
        batch2 = await agg2.search_batch(SearchRequest(query="q"))
        assert batch2.stop_reason == "quota"

        agg3 = _agg([FakeAdapter("alpha", "idx-a", status="timeout")])
        batch3 = await agg3.search_batch(SearchRequest(query="q"))
        assert batch3.stop_reason == "all_unavailable"

    @pytest.mark.asyncio
    async def test_deadline_and_capacity_stops(self):
        alpha = FakeAdapter("alpha", "idx-a")
        agg = _agg([alpha])
        expired = Deadline(deadline_at=time.time() - 1, source="model",
                           hard=True)
        batch = await agg.search_batch(SearchRequest(
            query="q", deadline=expired))
        assert batch.stop_reason == "deadline"
        assert alpha.calls == []

        long_adapter = FakeAdapter("alpha2", "idx-a2", snippet="x" * 100)
        agg2 = _agg([long_adapter])
        cap = EvidenceCapacity(mode="manual", effective_search_limit_chars=10)
        batch2 = await agg2.search_batch(SearchRequest(
            query="q", evidence_capacity=cap,
            intent_class="claim_check",
            expected_aspects=(ExpectedAspect("a1", "one"),
                              ExpectedAspect("a2", "two"))))
        assert batch2.stop_reason == "capacity"
        # hits discovered before capacity stop are retained (no silent drop)
        assert batch2.ranked_hits

    @pytest.mark.asyncio
    async def test_user_forbidden_no_provider_call(self):
        alpha = FakeAdapter("alpha", "idx-a")
        agg = _agg([alpha])
        batch = await agg.search_batch(SearchRequest(
            query="q", user_forbidden=True))
        assert batch.stop_reason == "user_forbidden"
        assert alpha.calls == []

    @pytest.mark.asyncio
    async def test_model_deadline_propagates_to_adapter_and_limits_timeout(self):
        alpha = FakeAdapter("alpha", "idx-a", delay=0.25)
        agg = _agg([alpha])
        dl = Deadline(deadline_at=time.time() + 10, source="model", hard=True)
        req = SearchRequest(query="q", deadline=dl)
        await agg.search_batch(req)
        assert alpha.seen_deadlines and alpha.seen_deadlines[0].source == "model"
        # child timeout never exceeds parent remaining deadline
        short = Deadline(deadline_at=time.time() + 0.05, source="caller",
                         hard=True)
        assert effective_timeout(
            SearchRequest(query="q", deadline=short), 5.0) <= 0.06

    @pytest.mark.asyncio
    async def test_real_provider_429_retry_after_blocks_immediate_retry(self):
        class RateLimitedAdapter(FakeAdapter):
            async def search(self, variant, request):
                self.calls.append(variant)
                return ProviderOutcome(
                    provider=self.provider_id,
                    index_identity=self.index_identity,
                    status="rate_limited", latency_ms=1, result_count=0,
                    retry_after_seconds=60, error_code="http_429"), ()
        a = RateLimitedAdapter("alpha", "idx-a")
        agg = _agg([a])
        await agg.search_batch(SearchRequest(query="q"))
        second = await agg.search_batch(SearchRequest(query="q"))
        assert len(a.calls) == 1  # blocked by provider Retry-After
        assert second.stop_reason in ("retry_after", "deadline")
