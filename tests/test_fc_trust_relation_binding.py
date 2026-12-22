"""Claim↔passage relation binding under the active structured P0 contract.

The model owns meaning (support/refute/partial/context/no_relation/unknown);
the server owns stable IDs, provenance, quote/URL/version/numeric integrity and
ID-based merge.  Lexical year/word-overlap gates no longer bind relations.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json

import pytest

from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import temporal_factcheck as tf

CHAT_ID = -100777

CLAIM_2025 = "ЭкоПром снизила выбросы на 12% в 2025 году."
CLAIM_2024 = "ЭкоПром снизила выбросы на 12% в 2024 году."
PASSAGE_2024 = "ЭкоПром снизила выбросы на 12% в 2024 году."
PASSAGE_2025 = "ЭкоПром снизила выбросы на 12% в 2025 году."


def _claim(timeframe="2025", *, text=CLAIM_2025, numeric_assertions=()):
    return fsp.ClaimUnit(claim_id="c1", text=text, metrics=("12%",),
                         entities=("ЭкоПром",), units=("percent",),
                         timeframe=timeframe,
                         claim_type="checkable_factual_claim")


def _envelope(text):
    return tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=CHAT_ID, target_tg_message_id=7712,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=7713, claim_text=text, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="", analysis_as_of=0)


def _payload(*, assertion_kind=None, evidence_quotes=None,
             part_verdict="supported"):
    part = {"part_id": "c1", "factual_verdict": part_verdict,
            "evidence_refs": ["ev-1"]}
    if assertion_kind is not None:
        part["assertion_kind"] = assertion_kind
    if evidence_quotes is not None:
        part["evidence_quotes"] = evidence_quotes
    return {"factual_verdict": part_verdict, "temporal_status": "current",
            "evaluated_period": {}, "parts": [part]}


def _doc(doc_id, support, *, opened=True, url=None):
    return sem.build_evidence_document(
        doc_id, url=url or f"https://example.org/{doc_id}",
        support=support, opened=opened)


# ── semantic relation contract: model meaning + server integrity ───────────

class TestSemanticRelationBinding:

    def test_model_relation_is_authoritative_not_lexical_overlap(self):
        claim = sem.SemanticClaim("c1", CLAIM_2025,
                                  period="2025", numeric_assertions=())
        doc = _doc("doc-1", "Предприятие сократило эмиссию на двенадцать "
                            "процентов в 2025 году.")
        # paraphrase without shared surface words is accepted when the model
        # returns a verbatim quote and support relation
        support, _ = sem.parse_assessment_payload(
            {"assessments": [{
                "claim_id": "c1", "doc_id": "doc-1", "part_id": "part-1",
                "relation": "support", "quote": doc.parts[0]["text"],
                "rationale": "смысловое совпадение"}]},
            claims=(claim,), documents=(doc,))
        assert len(support) == 1 and support[0].relation == "support"
        assert support[0].claim_id == "c1" and support[0].doc_id == "doc-1"
        # identical words do not force support: the model's no_relation wins
        same_words_doc = _doc("doc-2", PASSAGE_2025)
        none, _ = sem.parse_assessment_payload(
            {"assessments": [{
                "claim_id": "c1", "doc_id": "doc-2", "part_id": "part-1",
                "relation": "no_relation", "quote": "",
                "rationale": "модель сочла отрывок нерелевантным"}]},
            claims=(claim,), documents=(same_words_doc,))
        assert len(none) == 1 and none[0].relation == "no_relation"

    def test_period_and_dates_from_model_are_preserved(self):
        claim = sem.SemanticClaim("c1", CLAIM_2024, period="2024")
        doc = _doc("doc-1", PASSAGE_2024)
        parsed, docs = sem.parse_assessment_payload(
            {"assessments": [{
                "claim_id": "c1", "doc_id": "doc-1", "part_id": "part-1",
                "relation": "support", "quote": PASSAGE_2024,
                "period": "2024", "source_dates": "2024-01-01",
                "rationale": "совпадает период"},
             ],
             "documents": [{
                 "doc_id": "doc-1", "origin_chain": "eco-report-2024",
                 "material_role": "original",
                 "publication_kind": "journal_article",
                 "assertion_type": "report_fact"}]},
            claims=(claim,), documents=(doc,))
        assert len(parsed) == 1
        a = parsed[0]
        assert (a.period, a.source_dates) == ("2024", "2024-01-01")
        assert a.material_role == "original"
        assert a.publication_kind == "journal_article"
        assert a.assertion_type == "report_fact"
        assert docs["doc-1"]["origin_chain"] == "eco-report-2024"

    def test_assessment_integrity_rejects_foreign_ids_quotes_urls_version(self):
        claim = sem.SemanticClaim("c1", CLAIM_2025)
        doc = _doc("doc-1", PASSAGE_2025)
        base = {"claim_id": "c1", "doc_id": "doc-1", "part_id": "part-1",
                "relation": "support", "quote": PASSAGE_2025,
                "rationale": "совпадает с источником"}
        assert len(sem.parse_assessment_payload(
            {"assessments": [base]}, claims=(claim,),
            documents=(doc,))[0]) == 1
        for bad in (
                {**base, "claim_id": "c9"},
                {**base, "doc_id": "doc-9"},
                {**base, "part_id": "part-9"},
                {**base, "quote": "выдуманная цитата"},
                {**base, "url": "https://foreign.example/x"},
                {**base, "version": "deadbeef"}):
            parsed, _ = sem.parse_assessment_payload(
                {"assessments": [bad]}, claims=(claim,),
                documents=(doc,))
            assert parsed == (), bad
        # snippet-only document cannot prove support
        snippet = _doc("doc-2", "Заголовок и сниппет", opened=False)
        parsed, _ = sem.parse_assessment_payload(
            {"assessments": [{
                "claim_id": "c1", "doc_id": "doc-2", "part_id": "part-1",
                "relation": "support", "quote": "Заголовок и сниппет"}]},
            claims=(claim,), documents=(snippet,))
        assert parsed[0].relation == "context"
        assert parsed[0].quote == ""

    def test_numeric_relation_requires_same_object_metric_unit_period_base(self):
        assertion = {"object": "ЭкоПром", "metric": "выбросы", "value": 12,
                     "unit": "%", "sign": "-", "period": "2025",
                     "base": "2024"}
        assert sem.validate_numeric_assertion(assertion)[0] is True
        claim = sem.SemanticClaim(
            "c1", CLAIM_2025,
            numeric_assertions=({**assertion, "valid": True,
                                 "problems": []},))
        good = sem.PassageAssessment(
            "c1", "doc-1", "part-1", "support", "ok",
            quote=PASSAGE_2025,
            numeric_contract=({**assertion, "valid": True},))
        assert sem.numeric_claim_problem(claim, good, PASSAGE_2025) is None
        for field, value in (("object", "Завод"), ("metric", "цены"),
                             ("unit", "руб"), ("period", "2024"),
                             ("base", "2019")):
            bad = dataclasses.replace(
                good, numeric_contract=({**assertion, field: value,
                                         "valid": True},))
            assert sem.numeric_claim_problem(
                claim, bad, PASSAGE_2025) is not None, field
        # sign mismatch and value mismatch must not bind either
        bad_sign = dataclasses.replace(
            good, numeric_contract=({**assertion, "sign": "+",
                                     "valid": True},))
        assert sem.numeric_claim_problem(claim, bad_sign, PASSAGE_2025)
        wrong_quote = "ЭкоПром снизила выбросы на 20% в 2025 году."
        assert sem.numeric_claim_problem(claim, good, wrong_quote)

    def test_rejected_numeric_assessment_is_removed_before_links(self,
                                                                  monkeypatch):
        assertion = {"object": "ЭкоПром", "metric": "выбросы", "value": 12,
                     "unit": "%", "sign": "-", "period": "2025",
                     "base": "2024"}
        claim = sem.SemanticClaim(
            "c1", CLAIM_2025,
            numeric_assertions=({**assertion, "valid": True,
                                 "problems": []},))
        scope = sem.SemanticScope(
            source_fragments=(), claims=(claim,), exclusions=(),
            queries=(sem.ScopeQuery("ЭкоПром выбросы", "base", True),))
        plan = fsp.build_retrieval_plan(
            type("D", (), {"scope": "web", "claim_items": [],
                           "target_ref": {"chat_id": CHAT_ID,
                                          "target_tg_message_id": 7712}})(),
            claim_text=claim.text, semantic_scope=scope)
        page = "<html><body><p>Завод снизил выбросы на 12% в 2025 году.</p></body></html>"

        class Agg:
            def __init__(self):
                self.calls = []

            async def search(self, query, max_symbols=None, **kw):
                self.calls.append(query)
                trace = kw.get("trace")
                if trace is not None:
                    trace["attempts"] = [{"provider": "fake",
                                          "outcome": "ok", "reason": "ok"}]
                    trace["provider"] = "fake"
                return "Doc\nSnippet\nhttps://news.example/eco"

        async def fetch(url, **kw):
            return page

        async def assessor(*, claims, documents, **kw):
            doc = documents[0]
            part = doc.parts[0]
            a = sem.PassageAssessment(
                claim_id="c1", doc_id=doc.doc_id, part_id=part["part_id"],
                relation="support", quote=part["text"], rationale="model",
                numeric_contract=({**assertion, "object": "Завод",
                                   "valid": True},))
            return (a,), {}

        limits = fsp.FactcheckLimits(
            budgets_enabled=False, budget_source="chat", budget_known=True,
            base_seconds=None, max_seconds=None, refine_calls=None,
            total_queries=None, search_text_chars=None,
            primary_fetches=None, excerpt_chars=None)
        out = asyncio.run(fsp.run_retrieval(
            plan, aggregator=Agg(), fetch_text=fetch, limits=limits,
            semantic_assessor=assessor))
        assert out.assessments == ()
        assert out.evidence_map is None or all(
            not ref.claims for ref in out.evidence_map.refs)
        assert out.claims[0].citation_ids == ()
        assert out.claims[0].outcome in (fsp.CLAIM_OUTCOME_INSUFFICIENT,
                                         fsp.CLAIM_OUTCOME_TECHNICAL)

    def test_one_document_supports_and_refutes_different_claims_by_ids(
            self, monkeypatch):
        c1 = "Компания снизила выбросы на 10%."
        c2 = "Компания повысила выбросы."
        claims = (sem.SemanticClaim("c1", c1), sem.SemanticClaim("c2", c2))
        scope = sem.SemanticScope(
            source_fragments=(), claims=claims, exclusions=(),
            queries=(sem.ScopeQuery("компания выбросы", "base", True),))
        plan = fsp.build_retrieval_plan(
            type("D", (), {"scope": "web", "claim_items": [],
                           "target_ref": {"chat_id": CHAT_ID,
                                          "target_tg_message_id": 7712}})(),
            claim_text=c1 + "\n\n" + c2, semantic_scope=scope)

        class Agg:
            def __init__(self):
                self.calls = []

            async def search(self, query, max_symbols=None, **kw):
                self.calls.append(query)
                trace = kw.get("trace")
                if trace is not None:
                    trace["attempts"] = [{"provider": "fake",
                                          "outcome": "ok", "reason": "ok"}]
                    trace["provider"] = "fake"
                return ("Doc1\nSnippet1\nhttps://news.example/one\n\n"
                        "Doc2\nSnippet2\nhttps://news.example/two")

        pages = {
            "https://news.example/one":
                "<html><body><p>Выбросы снизились на 10%.</p></body></html>",
            "https://news.example/two":
                "<html><body><p>Выбросы выросли.</p></body></html>",
        }

        async def fetch(url, **kw):
            return pages[url]

        async def assessor(*, claims, documents, **kw):
            out = []
            for cl in claims:
                for doc in documents:
                    part = doc.parts[0]
                    if doc.doc_id == "doc-1":
                        rel = "support" if cl.claim_id == "c1" else "refute"
                    elif doc.doc_id == "doc-2":
                        rel = "support" if cl.claim_id == "c2" else "context"
                    else:
                        continue
                    out.append(sem.PassageAssessment(
                        claim_id=cl.claim_id, doc_id=doc.doc_id,
                        part_id=part["part_id"], relation=rel,
                        rationale=f"model:{rel}", quote=part["text"]))
            return tuple(out), {}

        limits = fsp.FactcheckLimits(
            budgets_enabled=False, budget_source="chat", budget_known=True,
            base_seconds=None, max_seconds=None, refine_calls=None,
            total_queries=None, search_text_chars=None,
            primary_fetches=None, excerpt_chars=None)
        out = asyncio.run(fsp.run_retrieval(
            plan, aggregator=Agg(), fetch_text=fetch, limits=limits,
            semantic_assessor=assessor))
        cov = {c.claim.claim_id: c for c in out.claims}
        assert cov["c1"].outcome == fsp.CLAIM_OUTCOME_CONFIRMED
        # c2: doc1 refutes it, doc2 supports it -> conflicting, never one-sided
        assert cov["c2"].outcome == fsp.CLAIM_OUTCOME_CONFLICTING
        ref1 = next(r for r in out.evidence_map.refs
                    if r.url == "https://news.example/one")
        ref2 = next(r for r in out.evidence_map.refs
                    if r.url == "https://news.example/two")
        assert set(ref1.claims) == {"c1", "c2"}
        assert set(ref2.claims) == {"c2"}
        # merge strictly by server claim IDs; reordered/foreign parts ignored
        model = tf.TemporalVerdict(
            factual_verdict="mixed", temporal_status="current",
            evaluated_period={}, assessment_mode="data_only", as_of=0,
            parts=(
                {"part_id": "c2", "factual_verdict": "supported",
                 "evidence_refs": ["ev-2"], "text": "wrong"},
                {"part_id": "c999", "factual_verdict": "supported",
                 "evidence_refs": ["ev-1"]}))
        merged = fsvc.merge_claim_coverage(model, out.claims, ())
        by_id = {p["claim_id"]: p for p in merged.parts}
        assert set(by_id) == {"c1", "c2"}
        assert by_id["c1"]["factual_verdict"] == "supported"
        assert by_id["c2"]["factual_verdict"] == "mixed"
        assert by_id["c1"]["relation_binding"] == "model_assessment"
        assert set(by_id["c1"]["evidence_refs"]) == {"ev-1"}
        assert set(by_id["c2"]["evidence_refs"]) == {"ev-1", "ev-2"}
        assert "c999" not in by_id

    def test_merge_keeps_verdicts_symmetric_for_confirmed_refuted_partial(self):
        claim = _claim()
        ev = fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-1", url="https://eco.example/1",
            role="supports", strength="direct", opened=True, passage=PASSAGE_2025,
            basis=("model:support",), snippet_only=False)
        for outcome, expected in (
                (fsp.CLAIM_OUTCOME_CONFIRMED, "supported"),
                (fsp.CLAIM_OUTCOME_REFUTED, "refuted"),
                (fsp.CLAIM_OUTCOME_PARTIAL, "insufficient_evidence"),
                (fsp.CLAIM_OUTCOME_CONFLICTING, "mixed")):
            cov = fsp.ClaimCoverage(
                claim=claim, search_status="source_read",
                status_detail="verified", outcome=outcome,
                evidence=(ev,), citation_ids=("ev-1",))
            model = tf.TemporalVerdict(
                factual_verdict="supported", temporal_status="current",
                evaluated_period={}, assessment_mode="data_only", as_of=0,
                parts=({"part_id": "c1", "factual_verdict": "supported",
                        "evidence_refs": ["ev-1"]},))
            merged = fsvc.merge_claim_coverage(model, (cov,), ())
            assert merged.parts[0]["factual_verdict"] == expected, outcome
            assert merged.parts[0]["relation_binding"] == "model_assessment"


# ── evidence_quotes: форма аддитивного поля части ──────────────────────────

class TestEvidenceQuotesForm:

    def test_verbatim_quote_is_preserved(self):
        verdict = tf.verdict_from_payload(
            _payload(evidence_quotes={"ev-1": "  снизила выбросы на 12%  "}),
            _envelope(CLAIM_2025), allowed_refs={"ev-1"})
        assert verdict.parts[0]["evidence_quotes"] == {
            "ev-1": "снизила выбросы на 12%"}

    @pytest.mark.parametrize("quotes", [
        "снизила выбросы на 12%",            # не словарь
        ["ev-1", "снизила выбросы"],         # не словарь
        None,
        7,
    ])
    def test_non_dict_quotes_are_dropped(self, quotes):
        verdict = tf.verdict_from_payload(
            _payload(evidence_quotes=quotes), _envelope(CLAIM_2025),
            allowed_refs={"ev-1"})
        assert "evidence_quotes" not in verdict.parts[0]

    @pytest.mark.parametrize("phrase", [5, None, True, ["фраза"], {"t": "x"}])
    def test_non_string_phrase_is_dropped(self, phrase):
        verdict = tf.verdict_from_payload(
            _payload(evidence_quotes={"ev-1": phrase}),
            _envelope(CLAIM_2025), allowed_refs={"ev-1"})
        assert "evidence_quotes" not in verdict.parts[0]

    def test_empty_phrase_is_dropped(self):
        verdict = tf.verdict_from_payload(
            _payload(evidence_quotes={"ev-1": "   "}),
            _envelope(CLAIM_2025), allowed_refs={"ev-1"})
        assert "evidence_quotes" not in verdict.parts[0]

    def test_quote_for_foreign_evidence_is_dropped(self):
        """ID выдержки вне текущего прогона не становится основанием."""
        verdict = tf.verdict_from_payload(
            _payload(evidence_quotes={"ev-9": "снизила выбросы на 12%"}),
            _envelope(CLAIM_2025), allowed_refs={"ev-1"})
        assert "evidence_quotes" not in verdict.parts[0]

    def test_mixed_quotes_keep_only_current_run_evidence(self):
        verdict = tf.verdict_from_payload(
            _payload(evidence_quotes={"ev-1": "снизила выбросы на 12%",
                                      "ev-9": "чужая выдержка"}),
            _envelope(CLAIM_2025), allowed_refs={"ev-1"})
        assert verdict.parts[0]["evidence_quotes"] == {
            "ev-1": "снизила выбросы на 12%"}

    def test_quotes_survive_validator_correction(self):
        """Перепроверка validator'ом не стирает цитаты-основания."""
        env = _envelope(CLAIM_2025)
        verdict = tf.verdict_from_payload(
            _payload(evidence_quotes={"ev-1": "снизила выбросы на 12%"}),
            env, allowed_refs={"ev-1"})
        corrected, applied = tf.apply_validator(
            verdict, {"agree": False, "corrected_factual_verdict": "mixed"},
            env)
        assert applied is True
        assert corrected.parts[0]["evidence_quotes"] == {
            "ev-1": "снизила выбросы на 12%"}

    def test_quotes_do_not_change_part_verdict(self):
        verdict = tf.verdict_from_payload(
            _payload(evidence_quotes={"ev-9": "чужая выдержка"}),
            _envelope(CLAIM_2025), allowed_refs={"ev-1"})
        assert verdict.parts[0]["factual_verdict"] == "supported"
