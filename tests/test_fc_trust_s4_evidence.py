"""FCT-S4 U1 evidence/provenance/time/media under P0 structured contract.

Model supplies semantic relation and provenance metadata (material_role,
publication_kind, assertion_type, origin_chain); the server validates IDs and
quotes, stores metadata on ClaimEvidence, preserves unknown dates as unknown,
and marks only media-derived parts as unverified_media.
"""
from __future__ import annotations

import asyncio
import types

import pytest

from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import search_aggregator as sa
from services import temporal_factcheck as tf
from services.factcheck_suitability import (CHECKABLE_FACTUAL_CLAIM,
                                            DECISION_CHECKABLE, ClaimItem,
                                            SuitabilityDecision)

CHAT_ID = -100777
CLAIM = "Индекс S&P 500 упал на 2,1% 30 октября 2026 года."


def _decision(items=()):
    return SuitabilityDecision(
        decision=DECISION_CHECKABLE, claim_type=CHECKABLE_FACTUAL_CLAIM,
        claim_items=tuple(items), scope="web", reason_code=None,
        confidence=0.9, target_ref={"target_tg_message_id": 7712,
                                    "chat_id": CHAT_ID})


def _off_limits(**overrides):
    base = fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="chat", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None,
        primary_fetches=None, excerpt_chars=None)
    return __import__("dataclasses").replace(base, **overrides)


class _Agg:
    def __init__(self, text):
        self.text = text
        self.calls = []

    async def search(self, query, max_symbols=None, **kw):
        self.calls.append(query)
        trace = kw.get("trace")
        if trace is not None:
            trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                  "reason": "ok", "latency_ms": 1}]
            trace["provider"] = "fake"
        return self.text


def _plan(claims, *, queries=None, claim_valid_from=None,
          claim_valid_to=None, original_posted_at=None, needs_fetch=False):
    scope = sem.SemanticScope(
        source_fragments=(), claims=tuple(claims), exclusions=(),
        queries=tuple(queries or ()) or (
            sem.ScopeQuery("s&p 500 индекс", "base", True),))
    return fsp.build_retrieval_plan(
        _decision(), claim_text=" ".join(c.text for c in claims),
        claim_valid_from=claim_valid_from, claim_valid_to=claim_valid_to,
        original_posted_at=original_posted_at, semantic_scope=scope)


def _assessor_from_payload(assessment_by_doc, doc_meta=None,
                           *, default_relation="support"):
    """Build deterministic assessor through real parse_assessment_payload."""
    async def assessor(*, claims, documents, **kw):
        payload_assessments = []
        for cl in claims:
            for doc in documents:
                part = doc.parts[0]
                spec = (assessment_by_doc or {}).get(doc.doc_id, {})
                relation = spec.get("relation", default_relation)
                payload_assessments.append({
                    "claim_id": cl.claim_id, "doc_id": doc.doc_id,
                    "part_id": part["part_id"], "relation": relation,
                    "quote": part["text"] if relation in (
                        "support", "refute", "partial") else "",
                    "rationale": f"model:{relation}",
                    "numeric_contract": spec.get("numeric_contract", []),
                })
        payload = {"assessments": payload_assessments,
                   "documents": list(doc_meta or [])}
        return sem.parse_assessment_payload(
            payload, claims=claims, documents=documents)
    return assessor


def _run(claims, *, pack, page=None, page_error=None, assessment_by_doc=None,
         doc_meta=None, claim_valid_from=None, claim_valid_to=None,
         original_posted_at=None, limits=None):
    plan = _plan(claims, claim_valid_from=claim_valid_from,
                 claim_valid_to=claim_valid_to,
                 original_posted_at=original_posted_at)
    limits = limits or _off_limits()

    async def fetch(url, **kw):
        if page_error is not None:
            raise page_error
        return page

    return asyncio.run(fsp.run_retrieval(
        plan, aggregator=_Agg(pack), fetch_text=fetch, limits=limits,
        semantic_assessor=_assessor_from_payload(assessment_by_doc, doc_meta)))


# ── FCT-023: publication form axis (public helper + model metadata) ────────

class TestPublicationKind:
    @pytest.mark.parametrize("url,expected", [
        ("https://arxiv.org/abs/2401.00001", "preprint"),
        ("https://www.medrxiv.org/content/10.1101/2026.01.01.1v1", "preprint"),
        ("https://www.eurekalert.org/news-releases/123", "press_release"),
        ("https://www.prnewswire.com/news-releases/x-301.html",
         "press_release"),
        ("https://www.nature.com/articles/s41586-026-00001-1",
         "journal_article"),
        ("https://doi.org/10.1038/s41586-026-00001-1", "journal_article"),
        ("https://pubmed.ncbi.nlm.nih.gov/12345678/", "journal_article"),
        ("https://example.org/opinion/2026/what-we-think", "interpretation"),
        ("https://news.example.com/story/2026/01/01/markets",
         "secondary_report"),
        ("", "unknown"),
        ("not-a-url", "unknown"),
    ])
    def test_kind_is_distinguishable(self, url, expected):
        kind, basis = sa.classify_publication_kind(url)
        assert kind == expected
        assert kind in sa.PUBLICATION_KINDS
        assert basis

    def test_source_kind_is_not_extended(self):
        assert sa.classify_source_kind("https://arxiv.org/abs/1") == "research"
        assert sa.classify_source_kind("https://www.sec.gov/x") == "primary"
        assert sa.classify_source_kind("https://ru.wikipedia.org/x") == \
            "reference"
        assert sa.classify_source_kind("https://example.org/a") == "secondary"
        row = tf.evidence_rows_from_refs((
            types.SimpleNamespace(
                evidence_id="ev-1", url="https://arxiv.org/abs/1",
                support="S&P 500 falls 2.1%", source_kind="research",
                published_at=None),))[0]
        assert row["source_kind"] == "research"
        assert row["publication_kind"] == "preprint"
        assert row["publication_kind_basis"].startswith("host:")

    @pytest.mark.parametrize("url", [
        "https://www.politico.com/news/2024/01/15/markets-fall",
        "https://www.politico.com/story/2024/01/15/markets-fall",
    ])
    def test_ordinary_news_path_is_not_press_release(self, url):
        kind, basis = sa.classify_publication_kind(url)
        assert kind == "secondary_report"
        assert basis == "default:secondary_report"

    def test_model_metadata_flows_to_claim_evidence_and_as_dict(self):
        claim = sem.SemanticClaim("c1", CLAIM)
        out = _run(
            [claim],
            pack="Article\nSnippet\nhttps://example.org/release",
            page="<html><body><p>Индекс S&P 500 упал на 2,1%.</p></body></html>",
            doc_meta=[{
                "doc_id": "doc-1", "origin_chain": "release-chain",
                "material_role": "original",
                "publication_kind": "press_release",
                "assertion_type": "report_fact"}])
        cov = out.claims[0]
        ev = cov.evidence[0]
        assert ev.publication_kind == "press_release"
        assert ev.publication_kind_basis == "model"
        assert ev.material_role == "original"
        assert ev.assertion_type == "report_fact"
        assert ev.role == "supports" and ev.strength == "direct"
        assert ev.opened is True and ev.snippet_only is False
        data = ev.as_dict()
        assert data["publication_kind"] == "press_release"
        assert "publication_kind_basis" in data
        for key in ("claim_id", "evidence_id", "url", "role",
                    "published_at", "opened", "snippet_only",
                    "date_status"):
            assert key in data

    def test_snippet_only_document_is_context_not_proof(self):
        claim = sem.SemanticClaim("c1", CLAIM)
        out = _run(
            [claim],
            pack="Article\nSnippet with claim text\n"
                 "https://example.org/unread",
            page_error=RuntimeError("unreadable"),
            assessment_by_doc={"doc-1": {"relation": "support"}})
        cov = out.claims[0]
        assert cov.outcome in (fsp.CLAIM_OUTCOME_INSUFFICIENT,
                               fsp.CLAIM_OUTCOME_TECHNICAL)
        assert cov.citation_ids == ()
        # snippet document remained as context, never opened proof
        assert out.documents[0].opened is False
        if cov.evidence:
            assert all(e.opened is False and e.snippet_only is True
                       for e in cov.evidence)
            assert all(e.strength != "direct" for e in cov.evidence)

    def test_reprints_share_independence_group_via_model_origin_chain(self):
        claim = sem.SemanticClaim("c1", CLAIM)
        out = _run(
            [claim],
            pack=("One\nS&P 500 falls 2.1%\nhttps://a.example/1\n\n"
                  "Two\nS&P 500 falls 2.1%\nhttps://b.example/2"),
            page="<html><body><p>Индекс S&P 500 упал на 2,1%.</p></body></html>",
            doc_meta=[
                {"doc_id": "doc-1", "origin_chain": "agency-1",
                 "material_role": "reprint"},
                {"doc_id": "doc-2", "origin_chain": "agency-1",
                 "material_role": "reprint"}])
        cov = out.claims[0]
        assert len(cov.evidence) == 2
        groups = [e.independence_group for e in cov.evidence]
        assert groups[0] and groups[0] == groups[1]
        assert [e.independent for e in cov.evidence] == [True, False]
        assert cov.evidence[0].material_role == "reprint"


# ── FCT-501: separate dates, unknown stays unknown ─────────────────────────

class TestTimeFields:
    def test_plan_and_evidence_carry_valid_period_and_original_posted_at(self):
        claim = sem.SemanticClaim("c1", CLAIM)
        out = _run(
            [claim],
            pack="S&P 500 falls 2.1%\nhttps://example.org/a",
            page='<html><head><meta property="article:published_time" '
                 'content="2026-10-30T08:00:00+00:00"></head><body><p>'
                 'Индекс S&P 500 упал на 2,1%.</p></body></html>',
            claim_valid_from=1767225600, claim_valid_to=1767312000,
            original_posted_at=1767225600)
        unit = out.claims[0].claim
        assert (unit.valid_from, unit.valid_to,
                unit.original_posted_at) == (1767225600, 1767312000,
                                             1767225600)
        ev = out.claims[0].evidence[0]
        assert ev.claim_valid_from == 1767225600
        assert ev.claim_valid_to == 1767312000
        assert ev.original_posted_at == 1767225600

    def test_model_period_fields_win_over_envelope_fallback(self):
        claim = sem.SemanticClaim("c1", CLAIM, period="2025",
                                  period_from=1735689600,
                                  period_to=1767225599,
                                  period_precision="year")
        plan = _plan([claim], claim_valid_from=1, claim_valid_to=2,
                     original_posted_at=3)
        assert plan is not None
        unit = plan.claims[0]
        assert unit.valid_from == 1735689600
        assert unit.valid_to == 1767225599
        assert unit.timeframe == "2025"

    def test_unknown_dates_stay_unknown_never_now(self):
        now_year = __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc).year
        claim = sem.SemanticClaim("c1", CLAIM)
        out = _run(
            [claim],
            pack="S&P 500 falls 2.1%\nhttps://example.org/a",
            page="<html><body><p>Индекс S&P 500 упал на 2,1%.</p></body></html>")
        ev = out.claims[0].evidence[0]
        assert ev.published_at is None
        assert ev.date_status == "unknown"
        assert ev.original_posted_at is None
        assert ev.claim_valid_from is None and ev.claim_valid_to is None
        assert ev.timestamp_source == ""
        assert ev.timestamp_confidence == "unknown"
        assert now_year != ev.published_at

    def test_opened_page_fills_retrieved_at_and_page_date(self):
        html = ('<html><head><meta property="article:published_time" '
                'content="2026-10-30T08:00:00+00:00"></head><body><p>'
                'Индекс S&P 500 упал на 2,1%.</p></body></html>')
        claim = sem.SemanticClaim("c1", CLAIM)
        out = _run([claim],
                   pack="S&P 500 falls 2.1%\nhttps://example.org/a",
                   page=html)
        ev = out.claims[0].evidence[0]
        assert ev.opened is True
        assert ev.published_at is not None
        assert ev.timestamp_source == "page"
        assert ev.timestamp_confidence == "high"
        assert isinstance(ev.retrieved_at, int) and ev.retrieved_at > 0

    def test_temporal_row_carries_same_time_fields(self):
        rows = tf.evidence_rows_from_refs((
            types.SimpleNamespace(
                evidence_id="ev-1", url="https://example.org/a",
                support="S&P 500 falls 2.1%", source_kind="secondary",
                published_at=1767225600),))
        row = rows[0]
        assert row["retrieved_at"]
        assert "publication_kind" in row and "publication_kind_basis" in row
        assert row["claim_valid_from"] is None
        assert row["original_posted_at"] is None
        assert row["timezone"] == ""
        assert row["timestamp_source"] == "provider"
        assert row["timestamp_confidence"] == "medium"
        assert row["unverified_media"] is False


# ── FCT-702: unverified_media — only affected media-derived part ───────────

class _MediaHelpers:
    def _pub(self, **kw):
        base = dict(image_unchecked=False, vision_failed=False,
                    image_not_analyzed=False, truncated=False,
                    element_segments=(), caption="")
        base.update(kw)
        return types.SimpleNamespace(
            media=types.SimpleNamespace(**base))

    def test_helpers_follow_factual_media_state(self):
        from services import factcheck_orchestrator as orch
        pub = self._pub(image_unchecked=True,
                        element_segments=((1, "ocr_block", "OCR block"),),
                        caption="Caption")
        assert orch._media_unverified(pub) is True
        segs = orch._media_segments(pub)
        assert "OCR block" in segs and "Caption" in segs
        clean = self._pub()
        assert orch._media_unverified(clean) is False
        assert orch._media_segments(clean) == ()

    def test_no_parts_flagged_when_media_verified(self):
        claim = sem.SemanticClaim("c1", "На фото расписание поездов")
        out = _run(
            [claim],
            pack="На фото расписание\nhttps://example.org/a",
            page="<html><body><p>На фото расписание поездов.</p></body></html>")
        assert all(not e.unverified_media for e in out.claims[0].evidence)


class TestUnverifiedMediaPerPart:
    def _media_scope(self):
        material = "На фото расписание на завтра.\n\nПоезда ходят."
        caption = "На фото расписание на завтра."
        ranges = [(material.index(caption),
                   material.index(caption) + len(caption))]
        frags = sem.build_source_fragments(material, media_ranges=ranges)
        return sem.parse_scope_payload(
            {"claims": [
                {"fragment_ids": [frags[0]["fragment_id"]],
                 "text": caption},
                {"fragment_ids": [frags[1]["fragment_id"]],
                 "text": "Поезда ходят."},
             ],
             "queries": [{"text": "расписание поездов", "purpose": "base",
                          "public_safe": True}]},
            fragments=frags)

    def test_only_media_derived_part_is_flagged(self):
        scope = self._media_scope()
        units = fsp.claim_units_from_semantic_scope(
            scope, media_unverified=True)
        flags = {u.text: u.unverified_media for u in units}
        assert flags["На фото расписание на завтра."] is True
        assert flags["Поезда ходят."] is False
        clean = fsp.claim_units_from_semantic_scope(
            scope, media_unverified=False)
        assert all(u.unverified_media is False for u in clean)

    def test_evidence_carries_flag_for_affected_part(self):
        scope = self._media_scope()
        plan = fsp.build_retrieval_plan(
            _decision(), claim_text=scope.claims[0].text,
            media_unverified=True, semantic_scope=scope)
        out = asyncio.run(fsp.run_retrieval(
            plan, aggregator=_Agg("На фото расписание\nhttps://example.org/a"),
            fetch_text=lambda *a, **k: _async_html(
                "<html><body><p>На фото расписание на завтра. "
                "Поезда ходят.</p></body></html>"),
            limits=_off_limits(),
            semantic_assessor=_assessor_from_payload(None)))
        cov = {c.claim.claim_id: c for c in out.claims}
        assert cov["c1"].claim.unverified_media is True
        assert cov["c2"].claim.unverified_media is False
        assert cov["c1"].evidence and cov["c1"].evidence[0].unverified_media is True
        assert cov["c2"].evidence and cov["c2"].evidence[0].unverified_media is False
        assert cov["c1"].as_dict()["claim"]["unverified_media"] is True


async def _async_html(text):
    return text
