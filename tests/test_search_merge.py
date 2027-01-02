"""WEB-SEARCH-QUALITY-01 S2: frozen SearchHit/SearchBatch, canonical URL,
merge/independence, ranking RRF and ID-only rerank."""
import dataclasses

import pytest

from services.search_hits import (
    Deadline,
    EvidenceCapacity,
    ExpectedAspect,
    Novelty,
    ProbeOutcome,
    ProviderOutcome,
    QueryVariant,
    SearchBatch,
    SearchHit,
    SearchRequest,
    SeenVia,
    SourceCluster,
    WebResearchResult,
    canonicalize_url,
    compute_coverage,
    compute_novelty,
    count_independent_confirmations,
    merge_hits,
    soft_cluster_hits,
)
from services.search_ranking import (
    RankingConfig,
    apply_id_rerank,
    fuse_and_rank,
    rank_with_scores,
)


def _hit(provider="tavily", url="https://example.com/a", rank=1, **kw):
    index = kw.pop("index_identity", provider if provider != "ddgs" else "unknown")
    upstream = kw.pop("upstream_index", index)
    return SearchHit(
        query=kw.pop("query", "q"),
        title=kw.pop("title", f"title-{provider}"),
        url=url,
        canonical_url=kw.pop("canonical_url", canonicalize_url(url)),
        snippet=kw.pop("snippet", "snippet"),
        provider=provider,
        upstream_index=upstream,
        index_identity=index,
        independence_known=kw.pop("independence_known", index != "unknown"),
        rank=rank,
        published_at=kw.pop("published_at", ""),
        published_at_source=kw.pop("published_at_source", ""),
        read_level=kw.pop("read_level", "snippet"),
        status=kw.pop("status", "snippet_found"),
        epistemic_state=kw.pop("epistemic_state", "snippet_found"),
        seen_via=kw.pop("seen_via", ()),
        quality_signals=kw.pop("quality_signals", {}),
        **kw,
    )


class TestFrozenSchemas:
    def test_supported_fields_are_frozen_with_documented_defaults(self):
        req = SearchRequest(
            request_id="r1", route="direct", query="q", intent_class="general",
            deadline=Deadline(deadline_at=None, source="model", hard=False),
            evidence_capacity=EvidenceCapacity(mode="auto"),
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            req.query = "changed"
        assert req.route in ("direct", "initiative", "smartsearch",
                             "factcheck", "web_read", "manual_test")
        hit = _hit()
        with pytest.raises(dataclasses.FrozenInstanceError):
            hit.title = "x"
        outcome = ProviderOutcome(provider="tavily", status="rate_limited",
                                  retry_after_seconds=12.5,
                                  error_code="http_429")
        assert outcome.retry_after_seconds == 12.5
        probe = ProbeOutcome(provider="tavily", status="ok",
                             quota_state="unknown")
        assert probe.quota_state == "unknown"  # unknown is not unlimited
        batch = SearchBatch(stop_reason="no_new_hits")
        assert batch.stop_reason == "no_new_hits"

    def test_hit_id_is_deterministic_from_canonical_url(self):
        a = canonicalize_url("https://Example.com:443/x?utm_source=a&b=2&a=1#frag")
        b = canonicalize_url("https://example.com/x?a=1&b=2&fbclid=z")
        assert a == b == "https://example.com/x?a=1&b=2"
        h1 = _hit(url="https://example.com/x?utm_source=1", provider="tavily")
        h2 = _hit(url="https://example.com/x?utm_source=2", provider="exa")
        assert h1.hit_id == h2.hit_id
        no_url = _hit(url="", provider="ddgs", rank=1)
        no_url2 = _hit(url="", provider="ddgs", rank=2)
        assert no_url.hit_id != no_url2.hit_id

    def test_all_supporting_types_serializable(self):
        cluster = SourceCluster(cluster_id="c1", document_cluster_id="d1",
                                hit_ids=("h1",), syndication_state="unique",
                                independent_confirmation_eligible=True)
        result = WebResearchResult(batch=SearchBatch(), sources=(), route="direct")
        assert dataclasses.asdict(cluster)["hit_ids"] == ("h1",)
        assert result.route == "direct"


class TestCanonicalization:
    @pytest.mark.parametrize("raw,expected", [
        ("HTTPS://EXAMPLE.COM:443/Path/?b=2&utm_medium=x&a=1#frag",
         "https://example.com/Path/?a=1&b=2"),
        ("http://example.com", "http://example.com/"),
        ("https://example.com/a/", "https://example.com/a/"),
        ("https://example.com/a", "https://example.com/a"),
        ("https://example.com/%7euser/%2Fpath",
         "https://example.com/~user/%2Fpath"),
    ])
    def test_deterministic_identity(self, raw, expected):
        assert canonicalize_url(raw) == expected

    def test_distinct_documents_are_not_merged(self):
        aw = canonicalize_url("https://example.com/a/")
        b = canonicalize_url("https://example.com/a")
        assert aw != b
        assert canonicalize_url("https://example.com/@user/post") != \
            canonicalize_url("https://example.com/user/post")
        assert canonicalize_url("https://example.com/page?v=1") != \
            canonicalize_url("https://example.com/page?v=2")

    def test_non_http_and_original_url_preserved(self):
        assert canonicalize_url("javascript:alert(1)") == ""
        assert canonicalize_url("ftp://example.com/x") == ""
        original = "https://Example.com/x?utm_source=a#f"
        hit = _hit(url=original)
        assert hit.url == original
        assert hit.canonical_url == "https://example.com/x"


class TestMergeIndependence:
    def test_hard_merge_exact_url_preserves_all_provenance(self):
        a = _hit(provider="tavily", url="https://example.com/x",
                 title="T1", snippet="short", rank=1,
                 published_at="2025-03-11", published_at_source="provider")
        b = _hit(provider="exa", url="https://example.com/x?utm_source=z",
                 title="T2", snippet="much longer snippet", rank=3,
                 published_at="2025-03-12", published_at_source="provider")
        merged = merge_hits([a, b], query="q")
        assert len(merged) == 1
        hit = merged[0]
        assert hit.hit_id == a.hit_id
        assert {v.provider for v in hit.seen_via} == {"tavily", "exa"}
        assert hit.snippet == "much longer snippet"
        pointer = hit.full_source_pointer
        assert pointer["seen_urls"] == [a.url, b.url]
        assert len(pointer["seen_published_at"]) == 2
        assert hit.published_at == "2025-03-11"
        class _UnrelatedDoc:
            pass
        c = _hit(provider="diffbot", url="https://example.com/other",
                 title="T1", snippet="much longer snippet")
        assert len(merge_hits([a, c])) == 2  # title/snippet alone never merge

    def test_same_index_through_two_providers_is_not_independent(self):
        a = _hit(provider="wrapper-a", index_identity="same_index",
                 url="https://a.example/x")
        b = _hit(provider="wrapper-b", index_identity="same_index",
                 url="https://b.example/x")
        merged = merge_hits([a, b])
        hits, clusters = soft_cluster_hits(merged)
        assert len(clusters) == 2
        assert count_independent_confirmations(clusters, hits) == 1

    def test_unknown_index_never_independent(self):
        a = _hit(provider="ddgs", index_identity="unknown", upstream_index="unknown",
                 independence_known=False, url="https://x.example/1")
        hits, clusters = soft_cluster_hits(merge_hits([a]))
        assert clusters[0].independent_confirmation_eligible is False
        assert count_independent_confirmations(clusters, hits) == 0

    def test_distinct_known_indexes_give_independent_confirmation(self):
        a = _hit(provider="tavily", index_identity="tavily",
                 url="https://a.example/1")
        b = _hit(provider="diffbot", index_identity="diffbot",
                 url="https://b.example/2")
        hits, clusters = soft_cluster_hits(merge_hits([a, b]))
        assert count_independent_confirmations(clusters, hits) == 2

    def test_soft_cluster_marks_syndication_after_read_content_identity(self):
        a = _hit(provider="tavily", url="https://a.example/1")
        b = _hit(provider="exa", url="https://mirror.example/1")
        hits, clusters = soft_cluster_hits([a, b], content_keys={
            a.hit_id: "same-content", b.hit_id: "same-content"})
        assert len(clusters) == 1
        assert clusters[0].syndication_state == "syndicated_member"
        assert clusters[0].independent_confirmation_eligible is False
        assert all(h.syndication_state == "syndicated_member" for h in hits)
        assert count_independent_confirmations(clusters, hits) == 0

    def test_dates_are_per_hit_never_copied_across_batch(self):
        a = _hit(url="https://a.example/1", published_at="2025-03-11",
                 published_at_source="provider")
        b = _hit(url="https://b.example/2", published_at="")
        merged = merge_hits([a, b])
        by_url = {h.url: h for h in merged}
        assert by_url[a.url].published_at == "2025-03-11"
        assert by_url[b.url].published_at == ""


class TestRanking:
    def test_rrf_is_deterministic_and_does_not_mutate_hits(self):
        a = _hit(provider="tavily", url="https://a.example/1", rank=1,
                 snippet="keep-me")
        b = _hit(provider="exa", url="https://b.example/2", rank=2,
                 snippet="keep-me-too")
        ranked, scores = rank_with_scores([a, b], config=RankingConfig(),
                                          now=1700000000)
        assert {h.hit_id for h in ranked} == {a.hit_id, b.hit_id}
        assert scores[a.hit_id] >= scores[b.hit_id]
        assert ranked[0].url in (a.url, b.url)
        assert ranked[0].snippet in ("keep-me", "keep-me-too")
        # repeated call deterministic
        ranked2, scores2 = rank_with_scores([b, a], config=RankingConfig(),
                                            now=1700000000)
        assert [h.hit_id for h in ranked2] == [h.hit_id for h in ranked]
        assert scores2 == scores

    def test_id_rerank_changes_order_only_and_keeps_fields_byte_identical(self):
        a = _hit(provider="tavily", url="https://a.example/1")
        b = _hit(provider="exa", url="https://b.example/2")
        c = _hit(provider="diffbot", url="https://c.example/3")
        snapshot = {h.hit_id: dataclasses.asdict(h) for h in (a, b, c)}
        res = apply_id_rerank((a, b, c), [
            {"hit_id": c.hit_id, "score": 0.9},
            {"hit_id": a.hit_id, "score": 0.1},
        ])
        assert res.applied is True
        assert [h.hit_id for h in res.hits] == [c.hit_id, a.hit_id, b.hit_id]
        for h in res.hits:
            assert dataclasses.asdict(h) == snapshot[h.hit_id]

    def test_invalid_rerank_ids_rejected_and_fallback_is_honest(self):
        a = _hit(provider="tavily", url="https://a.example/1")
        b = _hit(provider="exa", url="https://b.example/2")
        res = apply_id_rerank((a, b), [
            {"hit_id": "unknown", "score": 1.0},
            {"hit_id": a.hit_id, "score": "bad"},
        ])
        assert res.applied is False
        assert [h.hit_id for h in res.hits] == [a.hit_id, b.hit_id]
        assert res.reason
        trace = res.trace()
        assert trace["applied"] is False
        assert "unknown" in trace["rejected_ids"]


class TestCoverageNovelty:
    def test_coverage_never_inferred_from_lexical_overlap(self):
        req = SearchRequest(query="q", expected_aspects=(
            ExpectedAspect(aspect_id="a1", description="ecosystem"),
        ), claim_ids=("c1",))
        hit = _hit(snippet="ecosystem c1")
        cov = compute_coverage(req, [hit], evidence_basis="snippet")
        assert cov.covered_aspect_ids == ()
        assert cov.uncovered_aspect_ids == ("a1",)
        assert cov.coverage_ratio == 0.0

    def test_structured_signals_cover_aspect_and_claim(self):
        req = SearchRequest(query="q", expected_aspects=(
            ExpectedAspect(aspect_id="a1", description="x"),),
            claim_ids=("c1",))
        hit = _hit(quality_signals={"aspect_ids": ("a1",),
                                    "claim_ids": ("c1",)})
        cov = compute_coverage(req, [hit], evidence_basis="read")
        assert cov.covered_aspect_ids == ("a1",)
        assert cov.covered_claim_ids == ("c1",)
        assert cov.coverage_ratio == 1.0

    def test_novelty_progress_requires_new_canonical_cluster_or_coverage(self):
        h = _hit(url="https://a.example/1")
        novel = compute_novelty(new_hits=[h])
        assert novel.is_progress is True
        assert novel.new_canonical_urls == 1
        again = compute_novelty(previous_canonical_urls={h.canonical_url},
                                previous_clusters={h.document_cluster_id},
                                new_hits=[h])
        assert again.is_progress is False
        aspect = compute_novelty(new_aspects=("a1",))
        assert aspect.is_progress is True
