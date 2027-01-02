"""Owner P0 targeted verification: document availability, one consistent
per-claim verdict, exact numeric/unit comparison, language-neutral writer
verification, date/independence provenance and a mixed publication user path.

External boundaries (HTTP fetch, search provider, LLM, Telegram) are
controlled doubles; planner, service, merge, verifier, renderer and delivery
remain the real product code.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import re
import types
from datetime import datetime, timezone

from config.settings import settings
from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import search_aggregator as sa
from services import temporal_factcheck as tf
from services import web_content_extractor as wce
from services import safe_fetch
from services import mca_gates
from services.smartmodule_concurrency import ChatConcurrencyPool

CHAT = -100777
TARGET_TG = 7700
TRIGGER_TG = 7701


def _limits():
    return fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="chat", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None, primary_fetches=None,
        excerpt_chars=None)


async def _limits_async(chat_id=None):
    return _limits()


def _limits_sync(chat_id=None):
    return _limits()


def _scope(claim_texts, *, queries=None, claims=None):
    claims = tuple(claims or (
        sem.SemanticClaim(claim_id=f"c{i + 1}", text=text)
        for i, text in enumerate(claim_texts)))
    if queries is None:
        queries = tuple(
            sem.ScopeQuery(text=c.text, purpose="base", public_safe=True,
                           claim_ids=(c.claim_id,))
            for c in claims)
    return sem.SemanticScope(
        source_fragments=(), claims=claims, exclusions=(),
        queries=tuple(queries))


def _decision(*units):
    from services import factcheck_suitability as fsg
    items = tuple(
        fsg.ClaimItem(text=u, claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
                      verifiable=True, source="literal")
        for u in units)
    return fsg.SuitabilityDecision(
        decision=fsg.DECISION_CHECKABLE,
        claim_type=fsg.CHECKABLE_FACTUAL_CLAIM, claim_items=items,
        scope="web", reason_code="obvious_checkable_predicate",
        confidence=0.8, target_ref={})


def _plan(scope, claim_text=None):
    texts = [c.text for c in scope.claims]
    return fsp.build_retrieval_plan(
        _decision(*texts),
        claim_text=claim_text if claim_text is not None else " ".join(texts),
        semantic_scope=scope)


class _Agg:
    def __init__(self, result="Заголовок\nСниппет\nhttps://news.example/a",
                 error=None):
        self.result = result
        self.error = error
        self.calls = []

    async def search(self, query, max_symbols=None, **kw):
        self.calls.append(str(query))
        trace = kw.get("trace")
        if self.error is not None:
            if trace is not None:
                reason = str(getattr(self.error, "reason", "") or
                             "provider_error")
                kind = ("empty" if reason == "empty_results" else "error")
                trace["provider"] = "fake"
                trace["attempts"] = [{
                    "provider": "fake", "outcome": kind, "reason": reason}]
            raise self.error
        if trace is not None:
            trace["provider"] = "fake"
            trace["attempts"] = [{
                "provider": "fake", "outcome": "ok" if str(self.result).strip()
                else "empty", "reason": "ok" if str(self.result).strip()
                else "empty_results", "latency_ms": 1}]
        return self.result

    async def search_relevant(self, query, max_symbols=None,
                              relevance_terms=None, **kw):
        assert relevance_terms is None
        return await self.search(query, max_symbols, **kw)


# ── 1. Document availability / provenance ──────────────────────────────────

def test_short_announcement_with_and_without_period_reaches_semantics(
        monkeypatch):
    extractor = wce.WebContentExtractor(tavily_api_key="k", exa_api_key="k")

    async def no_fallback(url):
        raise AssertionError("non-empty short document must not be discarded")

    monkeypatch.setattr(extractor, "_extract_tavily", no_fallback)
    for text in ("Открытие завтра.", "Открытие завтра"):
        async def ok(url, value=text):
            return (value, (), "", "")
        monkeypatch.setattr(extractor, "_extract_trafilatura", ok)
        doc = asyncio.run(extractor.extract_document(
            "https://news.example/short"))
        assert doc.text == text
        assert doc.provider == "trafilatura"


def test_article_about_404_reaches_assessment_while_real_http_error_does_not(
        monkeypatch):
    article = ("<html><body><p>Сайт долго отдавал ошибку 404 Not Found, "
               "после чего администраторы починили маршруты.</p></body></html>")
    calls = []

    async def fetch_article(self, url, **kw):
        return safe_fetch.SafeFetchText(article, status_code=200)

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fetch_article)
    meta = {}
    ref = asyncio.run(fsp.fetch_primary_evidence(
        "https://news.example/404-story", meta=meta))
    assert ref is not None and "404 Not Found" in ref.support
    assert meta.get("failure") == ""
    doc = sem.build_evidence_document("doc-1", url=ref.url,
                                      support=ref.support, opened=True)
    parsed, _ = sem.parse_assessment_payload(
        {"assessments": [{
            "claim_id": "c1", "doc_id": "doc-1", "part_id": "part-1",
            "relation": "context", "rationale": "статья обсуждает ошибку",
            "quote": "Сайт долго отдавал ошибку 404 Not Found"}]},
        claims=(sem.SemanticClaim("c1", "Событие произошло."),),
        documents=(doc,))
    assert parsed and parsed[0].relation == "context"

    async def fetch_403(self, url, **kw):
        calls.append(url)
        return safe_fetch.SafeFetchText("403 Forbidden\n\nnginx",
                                        status_code=403)

    class NoCloud:
        def __init__(self, *a, **kw):
            raise AssertionError("HTTP 403 must not go to cloud extraction")

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fetch_403)
    monkeypatch.setattr(wce, "WebContentExtractor", NoCloud)
    meta403 = {}
    ref403 = asyncio.run(fsp.fetch_primary_evidence(
        "https://news.example/denied", meta=meta403))
    assert ref403 is None and meta403.get("failure_code") == "http_403"
    assert meta403.get("http_status") == 403 and calls


def test_empty_stub_uses_alternative_extraction(monkeypatch):
    async def empty_page(self, url, **kw):
        return safe_fetch.SafeFetchText("<html><body></body></html>",
                                        status_code=200)

    calls = []

    class AltExtractor:
        async def extract_cloud(self, url, **kw):
            calls.append(url)
            return type("Doc", (), {
                "text": "Полезный материал из альтернативного извлечения.",
                "provider": "alt", "total_chars": 48,
                "published_at": "", "published_at_source": ""})()

        async def close(self):
            pass

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", empty_page)
    monkeypatch.setattr(wce, "WebContentExtractor", AltExtractor)
    meta = {}
    ref = asyncio.run(fsp.fetch_primary_evidence(
        "https://news.example/empty", meta=meta))
    assert ref is not None and "альтернативного" in ref.support
    assert calls == ["https://news.example/empty"]
    assert meta.get("fetch_provider") == "alt"


def test_url_path_alone_is_not_publication_date_for_page_or_cloud(
        monkeypatch):
    html = "<html><body><p>Статья без даты в разметке.</p></body></html>"
    url = "https://news.example/2024/05/12/story"

    async def page_fetch(self, url, **kw):
        return safe_fetch.SafeFetchText(html, status_code=200)

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", page_fetch)
    meta_page = {}
    ref_page = asyncio.run(fsp.fetch_primary_evidence(url, meta=meta_page))
    assert ref_page is not None and "Статья без даты" in ref_page.support
    assert ref_page.published_at is None
    assert meta_page.get("published_at_source") == ""
    assert meta_page.get("date_status") == "unknown"

    async def empty_fetch(self, url, **kw):
        return safe_fetch.SafeFetchText("<html><body></body></html>",
                                        status_code=200)

    class AltExtractor:
        async def extract_cloud(self, url, **kw):
            return types.SimpleNamespace(
                text="Текст облачного извлечения без даты.",
                provider="alt", total_chars=32,
                published_at="", published_at_source="")

        async def close(self):
            pass

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", empty_fetch)
    monkeypatch.setattr(wce, "WebContentExtractor", AltExtractor)
    meta_cloud = {}
    ref_cloud = asyncio.run(fsp.fetch_primary_evidence(
        url, meta=meta_cloud))
    assert ref_cloud is not None
    assert ref_cloud.published_at is None
    assert meta_cloud.get("published_at_source") == ""
    assert meta_cloud.get("date_status") == "unknown"
    assert meta_cloud.get("fetch_provider") == "alt"


def test_real_content_or_provider_date_keeps_truthful_source(monkeypatch):
    expected = int(datetime(2024, 5, 12, 10, tzinfo=timezone.utc).timestamp())
    html = ('<html><head><meta property="article:published_time" '
            'content="2024-05-12T10:00:00+00:00"></head><body><p>'
            'Статья с датой в разметке.</p></body></html>')

    async def page_fetch(self, url, **kw):
        return safe_fetch.SafeFetchText(html, status_code=200)

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", page_fetch)
    meta_page = {}
    # URL-паттерн с другой датой не подменяет дату из содержания страницы.
    ref_page = asyncio.run(fsp.fetch_primary_evidence(
        "https://news.example/2020/01/01/story", meta=meta_page))
    assert ref_page is not None
    assert ref_page.published_at == expected
    assert meta_page.get("published_at_source") == "page"
    assert meta_page.get("date_status") == "known"

    async def empty_fetch(self, url, **kw):
        return safe_fetch.SafeFetchText("<html><body></body></html>",
                                        status_code=200)

    class ProviderExtractor:
        async def extract_cloud(self, url, **kw):
            return types.SimpleNamespace(
                text="Текст с датой от провайдера.",
                provider="alt", total_chars=30,
                published_at="2024-05-12T10:00:00Z",
                published_at_source="provider")

        async def close(self):
            pass

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", empty_fetch)
    monkeypatch.setattr(wce, "WebContentExtractor", ProviderExtractor)
    meta_cloud = {}
    ref_cloud = asyncio.run(fsp.fetch_primary_evidence(
        "https://news.example/2020/01/01/story", meta=meta_cloud))
    assert ref_cloud is not None
    assert ref_cloud.published_at == expected
    assert meta_cloud.get("published_at_source") == "provider"
    assert meta_cloud.get("date_status") == "known"


# ── 2. One consistent verdict per claim ID ─────────────────────────────────

def _claim_cov(claim, *, outcome, ev=None):
    evs = tuple(ev or ())
    if not evs:
        evs = (fsp.ClaimEvidence(
            claim_id=claim.claim_id, evidence_id="ev-1",
            url="https://news.example/a", role="supports", strength="direct",
            opened=True, passage="Источник.", basis=("model:support",),
            snippet_only=False, independent=True,
            independence_group="c:group-1"),)
    return fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail={
            fsp.CLAIM_OUTCOME_CONFIRMED: fsp.CLAIM_STATUS_VERIFIED,
            fsp.CLAIM_OUTCOME_REFUTED: fsp.CLAIM_STATUS_REFUTED,
            fsp.CLAIM_OUTCOME_CONFLICTING: fsp.CLAIM_STATUS_CONFLICTING,
            fsp.CLAIM_OUTCOME_PARTIAL: fsp.CLAIM_STATUS_PARTIAL,
            fsp.CLAIM_OUTCOME_INSUFFICIENT: fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        }.get(outcome, fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES),
        outcome=outcome, evidence=evs,
        citation_ids=tuple(e.evidence_id for e in evs),
        gap_note="" if outcome in (fsp.CLAIM_OUTCOME_CONFIRMED,
                                   fsp.CLAIM_OUTCOME_REFUTED) else
        "источники не подтверждают пункт")


def _env(text):
    return tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=-100777, target_tg_message_id=1,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=2, claim_text=text, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1)


def test_same_structure_with_blank_or_dash_note_same_per_id_verdict():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Первый тезис.")
    c2 = fsp.ClaimUnit(claim_id="c2", text="Второй тезис.")
    covs = (_claim_cov(c1, outcome=fsp.CLAIM_OUTCOME_CONFIRMED),
            _claim_cov(c2, outcome=fsp.CLAIM_OUTCOME_CONFIRMED))
    for summary in ("", "-", "—", "заметка"):
        for order in ((c1, c2), (c2, c1)):
            model = tf.verdict_from_payload({
                "factual_verdict": "supported", "temporal_status": "current",
                "evaluated_period": {},
                "uncertainty": {"summary": summary,
                                "counterpoint": summary},
                "inference_gap": summary,
                "parts": [
                    {"part_id": "c2", "factual_verdict":
                     "insufficient_evidence", "evidence_refs": [],
                     "note": summary},
                    {"part_id": "c1", "factual_verdict": "supported",
                     "evidence_refs": ["ev-1"]},
                ],
            }, _env("Первый тезис. Второй тезис."), allowed_refs={"ev-1"})
            merged = fsvc.merge_claim_coverage(
                model, tuple(_claim_cov(c, outcome=fsp.CLAIM_OUTCOME_CONFIRMED)
                             for c in order), ())
            by_id = {p["claim_id"]: p for p in merged.parts}
            assert by_id["c1"]["factual_verdict"] == "supported"
            assert by_id["c1"]["evidence_refs"] == ["ev-1"]
            assert by_id["c2"]["factual_verdict"] == "insufficient_evidence"
            assert merged.factual_verdict == "insufficient_evidence"


def test_confirmation_not_replaced_by_refutation_from_filled_field():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Тезис подтверждён.")
    ev = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1", url="https://news.example/a",
        role="supports", strength="direct", opened=True,
        passage="Тезис подтверждён.", basis=("model:support",),
        snippet_only=False, independent=True, independence_group="c:g")
    cov = _claim_cov(c1, outcome=fsp.CLAIM_OUTCOME_CONFIRMED, ev=(ev,))
    model = tf.verdict_from_payload({
        "factual_verdict": "mixed", "temporal_status": "current",
        "evaluated_period": {},
        "uncertainty": {"summary": "сомнение"},
        "parts": [{"part_id": "c1", "factual_verdict": "refuted",
                   "evidence_refs": ["ev-1"]}],
    }, _env(c1.text), allowed_refs={"ev-1"})
    merged = fsvc.merge_claim_coverage(model, (cov,), ())
    part = merged.parts[0]
    assert part["factual_verdict"] == "insufficient_evidence"
    assert merged.factual_verdict != "refuted"
    assert "подтверждение и опровержение расходятся" in (
        part.get("gap_note") or "")


def test_reversing_evidence_fact_changes_or_limits_verdict():
    claim = sem.SemanticClaim("c1", "Город открыл библиотеку.")
    support = "Город открыл библиотеку."
    refute = "Город не открывал библиотеку."
    for text, expected in ((support, "supported"), (refute, "refuted")):
        async def assess(*, claims, documents, **kw):
            part = documents[0].parts[0]
            return sem.parse_assessment_payload(
                {"assessments": [{
                    "claim_id": "c1", "doc_id": documents[0].doc_id,
                    "part_id": part["part_id"],
                    "relation": "support" if text == support else "refute",
                    "rationale": "сверено с открытым документом",
                    "quote": text}]},
                claims=claims, documents=documents)
        plan = _plan(_scope(["Город открыл библиотеку."],
                            claims=(claim,)))
        async def fetch(url, **kw):
            return f"<html><body><p>{text}</p></body></html>"
        async def search(query, max_symbols=None, **kw):
            trace = kw.get("trace")
            if trace is not None:
                trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                      "reason": "ok"}]
            return ("Открытие библиотеки\nСниппет\n"
                    "https://news.example/library")
        out = asyncio.run(fsp.run_retrieval(
            plan, aggregator=types.SimpleNamespace(search=search),
            fetch_text=fetch, semantic_assessor=assess, limits=_limits()))
        model = tf.verdict_from_payload({
            "factual_verdict": "supported", "temporal_status": "current",
            "evaluated_period": {},
            "parts": [{"part_id": "c1", "factual_verdict": "supported",
                       "evidence_refs": ["ev-1"]}],
        }, _env(claim.text), allowed_refs={"ev-1"})
        merged = fsvc.merge_claim_coverage(model, out.claims, ())
        assert merged.parts[0]["factual_verdict"] == expected


def test_renderer_uses_single_accepted_verdict_and_plain_html_parity():
    refs = (orch.EvidenceRef("ev-1", "https://news.example/a",
                             "Подтверждённый факт."),)
    verdict = orch.CheckedVerdict(
        verdict_text="Принятый текст.",
        route="envelope_temporal",
        factual_verdict="mixed", temporal_status="current",
        evaluated_period={},
        evidence=orch.EvidenceMap(refs=refs, allowlist=("ev-1",)),
        claims=(),
        parts=({"part_id": "c1", "claim_id": "c1",
                "text": "Подтверждённый факт.",
                "factual_verdict": "supported", "evidence_refs": ["ev-1"]},),
        uncertainty={"verified_blocks": [{
            "text": "Принятый текст.", "claim_ids": ["c1"],
            "evidence_ids": ["ev-1"], "non_factual": False}]})
    p = orch.FactcheckPresentation(text="Принятый текст.",
                                   links=("https://news.example/a",))
    html = fr.render_factcheck(p, verdict).text
    plain = fr.render_plain(p, verdict).text
    assert "Подтверждается частично" in fr.visible_text(html)
    assert "Подтверждается частично" in plain
    assert "Принятый текст" in html and "Принятый текст" in plain
    assert "news.example" in fr.visible_text(html)
    assert "https://news.example/a" in plain


# ── 3. Values and units ────────────────────────────────────────────────────

def test_exact_values_units_and_known_rounding():
    assert not sem._values_equal_with_units(
        "0.00001", "kg", "0.00010", "kg")
    assert not sem._values_equal_with_units(
        "0.00001", "kg", "0.00010", "kg")
    assert not sem._values_equal_with_units("0.01", "g", "0.1", "g")
    assert sem._values_equal_with_units("0.00001", "kg", "0.01", "g")
    assert not sem._values_equal_with_units("0.00001", "kg", "0.1", "g")
    assert sem._values_equal_with_units("1", "km", "1000", "m")
    assert not sem._values_equal_with_units("10", "%", "10", "pp")
    assert not sem._values_equal_with_units("1", "km", "-1000", "m")
    # explicit rounding rule allows a justified rounded result; unknown
    # precision does not widen comparison.
    base = {"kind": "calculation", "object": "доля", "metric": "результат",
            "value": "0.3333", "unit": "%", "sign": "=", "period": "2026",
            "base": "2026",
            "operands": [{"value": 1}, {"value": 3}],
            "operation": "divide"}
    assert not sem.validate_numeric_assertion(base)[0]
    rounded = {**base, "value": "0.33", "precision": 2}
    assert sem.validate_numeric_assertion(rounded)[0]
    rounded_step = {**base, "value": "0.33",
                    "rounding": {"step": "0.01", "mode": "down"}}
    assert sem.validate_numeric_assertion(rounded_step)[0]
    half_up = {**base, "value": "0.67", "precision": 2,
               "operands": [{"value": 2}, {"value": 3}]}
    assert sem.validate_numeric_assertion(half_up)[0]
    # recomputation with known operands and round precision
    assert sem.recompute_operation(
        [{"value": 1.2345}], "round", precision=2) == sem._dec("1.23")
    assert sem.recompute_operation(
        [{"value": 1.2345}], "round") == sem._dec("1")
    # percent points cannot substitute percent in writer attestation
    claim = sem.SemanticClaim(
        "c1", "Доля выросла на 10%.",
        numeric_assertions=({"kind": "quantity", "object": "доля",
                             "metric": "рост", "value": 10, "unit": "%",
                             "sign": "+", "period": "2026",
                             "base": "2025"},))
    binding = [{"mention_id": "nm-1", "kind": "assertion",
                "claim_id": "c1", "assertion_id": "c1:a0",
                "object": "доля", "metric": "рост", "value": 10,
                "unit": "pp", "sign": "+", "period": "2026",
                "base": "2025"}]
    ok, defects = sem.validate_writer_numeric_attestation(
        "Доля выросла на 10 п.п.", binding, claims=(claim,),
        require_all=True)
    assert not ok and defects


# ── 4. Any language / roles / punctuation ──────────────────────────────────

def test_language_neutral_verification_requires_role_and_binding():
    for text, claim_id, support in (
            ("Город открыл библиотеку.", "c1",
             "Город открыл библиотеку."),
            ("ქალაქმა ბიბლიოთეკა გახსნა.", "c1",
             "ქალაქმა ბიბლიოთეკა გახსნა.")):
        rows = ({"evidence_id": "ev-1", "support": support},)
        unbound = sem.parse_verification_payload(
            {"ok": True, "defects": [], "segments": [{
                "text": text, "claim_ids": [], "evidence_ids": [],
                "non_factual": False}]},
            text, known_claim_ids={claim_id}, known_evidence_ids={"ev-1"},
            claim_evidence_map={claim_id: {"ev-1"}}, evidence_rows=rows,
            require_support_quotes=True)
        assert unbound.ok is False
        bound = sem.parse_verification_payload(
            {"ok": True, "defects": [], "segments": [{
                "text": text, "claim_ids": [claim_id],
                "evidence_ids": ["ev-1"],
                "quotes": [{"evidence_id": "ev-1", "quote": support}],
                "non_factual": False}]},
            text, known_claim_ids={claim_id}, known_evidence_ids={"ev-1"},
            claim_evidence_map={claim_id: {"ev-1"}}, evidence_rows=rows,
            require_support_quotes=True)
        assert bound.ok, bound.defects
    # unknown script without model role is not auto-classified as voice
    text = "ქალაქი დაკეტილია."
    v = sem.parse_verification_payload(
        {"ok": True, "defects": [], "segments": [{
            "text": text, "claim_ids": [], "evidence_ids": []}]},
        text, known_claim_ids={"c1"}, known_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}})
    assert v.ok is False
    # model-declared voice/irony is allowed and conflicting flags rejected
    voice = sem.parse_verification_payload(
        {"ok": True, "defects": [], "segments": [{
            "text": text, "claim_ids": [], "evidence_ids": [],
            "non_factual": True}]},
        text, known_claim_ids={"c1"}, known_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}})
    assert voice.ok is True
    conflict = sem.parse_verification_payload(
        {"ok": True, "defects": [], "segments": [{
            "text": text, "claim_ids": ["c1"], "evidence_ids": ["ev-1"],
            "non_factual": True}]},
        text, known_claim_ids={"c1"}, known_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}})
    assert conflict.ok is False
    # pure punctuation separator remains formatting
    mixed_text = "Факт. —"
    sep = sem.parse_verification_payload(
        {"ok": True, "defects": [], "segments": [
            {"text": "Факт.", "claim_ids": ["c1"],
             "evidence_ids": ["ev-1"]},
            {"text": " —", "claim_ids": [], "evidence_ids": []}]},
        mixed_text, known_claim_ids={"c1"}, known_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}})
    assert sep.ok, sep.defects
    assert sep.segments[1]["non_factual"] is True


# ── 5. Dates and origin independence ───────────────────────────────────────

def test_period_boundary_url_is_not_rewritten_and_opened_material_owns_date(
        monkeypatch):
    claim = sem.SemanticClaim("c1", "Ставка действовала в марте 2026 года.")
    plan = _plan(_scope([claim.text], claims=(claim,),
                        queries=(sem.ScopeQuery(
                            "ставка март 2026", "base", True, ("c1",),
                            "official.example"),)))
    url = "https://official.example/table?from=01.03.2026&to=31.03.2026"
    fetched = []

    async def search(query, max_symbols=None, **kw):
        trace = kw.get("trace")
        if trace is not None:
            trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                  "reason": "ok"}]
        return f"Таблица ставок\nЗначение на период.\n{url}"

    async def fetch(u, **kw):
        fetched.append(str(u))
        return ("<html><head><meta property=\"article:published_time\" "
                "content=\"2026-04-02T10:00:00Z\"></head><body><p>"
                "Ставка действовала с 01.03.2026 по 31.03.2026."
                "</p></body></html>")

    out = asyncio.run(fsp.run_retrieval(
        plan, aggregator=types.SimpleNamespace(search=search),
        fetch_text=fetch, limits=_limits(), semantic_assessor=None))
    assert fetched == [url]
    assert out.evidence_map is not None
    ref = out.evidence_map.refs[0]
    assert ref.url == url and "from=01.03.2026" in ref.url
    assert "to=31.03.2026" in ref.url
    assert ref.published_at == tf._parse_date_value("2026-04-02T10:00:00Z")
    assert "01.03.2026" in ref.support and "31.03.2026" in ref.support


def _two_reprint_run(*, claim_order=("c1", "c2"), docs_meta=True):
    claims = (
        sem.SemanticClaim("c1", "Ведомство объявило о ремонте."),
        sem.SemanticClaim("c2", "Ремонт завершат в мае."),
    )
    by_id = {c.claim_id: c for c in claims}
    ordered = tuple(by_id[cid] for cid in claim_order)
    scope = sem.SemanticScope(
        source_fragments=(), claims=ordered, exclusions=(),
        queries=(sem.ScopeQuery("ведомство ремонт май", "base", True,
                                claim_order),))
    plan = _plan(scope)
    urls = ["https://news.example/one", "https://news.example/two"]

    async def search(query, max_symbols=None, **kw):
        trace = kw.get("trace")
        if trace is not None:
            trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                  "reason": "ok"}]
        return ("Ведомство сообщило о ремонте\n"
                "Ремонт завершат в мае\n"
                + urls[0] + "\n\n" +
                "Перепечатка сообщения\n"
                "Ремонт завершат в мае\n"
                + urls[1])

    pages = {
        urls[0]: ("<html><body><p>Ведомство объявило о ремонте. "
                  "Ремонт завершат в мае.</p></body></html>"),
        urls[1]: ("<html><body><p>Ведомство объявило о ремонте. "
                  "Ремонт завершат в мае.</p></body></html>"),
    }
    fetched = []

    async def fetch(u, **kw):
        fetched.append(str(u))
        return pages[str(u)]

    async def assess(*, claims, documents, **kw):
        assessments = []
        docs_out = []
        for d in documents:
            meta = ({"origin_chain": "agency-release"}
                    if docs_meta else {})
            docs_out.append({"doc_id": d.doc_id, **meta})
            part = d.parts[0]
            for cl in claims:
                assessments.append({
                    "claim_id": cl.claim_id, "doc_id": d.doc_id,
                    "part_id": part["part_id"], "relation": "support",
                    "rationale": "текст совпадает по смыслу",
                    "quote": part["text"]})
        return sem.parse_assessment_payload(
            {"assessments": assessments, "documents": docs_out},
            claims=claims, documents=documents)

    out = asyncio.run(fsp.run_retrieval(
        plan, aggregator=types.SimpleNamespace(search=search),
        fetch_text=fetch, semantic_assessor=assess, limits=_limits()))
    return out, fetched, urls


def test_shared_origin_group_counts_contribution_per_claim_after_reorder():
    for order in (("c1", "c2"), ("c2", "c1")):
        out, _fetched, urls = _two_reprint_run(claim_order=order)
        cov = {c.claim.claim_id: c for c in out.claims}
        for cid in ("c1", "c2"):
            evs = list(cov[cid].evidence)
            assert len(evs) == 2
            assert len({e.independence_group for e in evs}) == 1
            assert sum(1 for e in evs if e.independent) == 1
            assert fsvc._independent_support_chain_count(evs) == 1
        assert out.evidence_map is not None
        assert {r.url for r in out.evidence_map.refs} == set(urls)


def test_independence_no_imposed_number_and_no_independence_from_urls_only():
    # model says independence is asserted but did not name a number:
    flag, count = sem._model_independence_contract({
        "requires_independent_sources": True})
    assert flag is True and count is None
    claim = fsp.ClaimUnit("c1", "Тезис подтверждён несколькими источниками.",
                          requires_independent_sources=True)
    assert fsvc._claim_independence_requirement(claim) is None
    # two different URLs without origin markup are not confirmed independent
    evs = tuple(
        fsp.ClaimEvidence(
            claim_id="c1", evidence_id=f"ev-{i}", url=f"https://e/{i}",
            role="supports", strength="direct", opened=True,
            basis=("model:support",), snippet_only=False,
            independence_group="", independent=False)
        for i in (1, 2))
    assert fsvc._independent_support_chain_count(evs) == 0
    # explicit count still enforced against same-origin reprints
    claim2 = fsp.ClaimUnit("c1", "Заявлено два независимых подтверждения.",
                           requires_independent_sources=True,
                           required_independent_sources=2)
    cov = _claim_cov(claim2, outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
                     ev=tuple(dataclasses.replace(
                         e, independence_group="c:same", independent=(i == 1))
                         for i, e in enumerate(evs)))
    model = tf.verdict_from_payload({
        "factual_verdict": "supported", "temporal_status": "current",
        "evaluated_period": {},
        "parts": [{"part_id": "c1", "factual_verdict": "supported",
                   "evidence_refs": ["ev-1"]}]},
        _env(claim2.text), allowed_refs={"ev-1", "ev-2"})
    merged = fsvc.merge_claim_coverage(model, (cov,), ())
    assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
    assert "1 из 2" in merged.parts[0].get("gap_note", "")


def test_missing_origin_markup_is_not_confirmed_independence():
    out, _fetched, _urls = _two_reprint_run(docs_meta=False)
    for cov in out.claims:
        for ev in cov.evidence:
            assert ev.independence_group == ""
            assert ev.independent is False
        assert fsvc._independent_support_chain_count(cov.evidence) == 0


# ── 6. Mixed publication user path + boundary refusal ──────────────────────

class _FakeDB:
    def __init__(self, text):
        self.row = {
            "chat_id": CHAT, "tg_message_id": TARGET_TG, "text": text,
            "caption": None, "media_type": "text", "media_group_id": None,
            "reply_to_id": None, "forward_source": None,
            "origin_display_name": None, "origin_type": None,
            "origin_sender_user_id": None, "origin_chat_id": None,
            "origin_message_id": None, "user_id": 1, "author_name": "Igor",
            "sent_at": 1792200000,
        }
        self.runs = []
        self.evidence = []
        self.outputs = []
        self.stages = []

    async def get_smart_message_by_tg_id(self, c, t):
        return dict(self.row) if int(t) == TARGET_TG else None

    async def get_smart_messages_by_media_group(self, *a, **k):
        return []

    async def get_smart_messages_reply_to(self, *a, **k):
        return []

    async def get_smart_message_origin_block(self, c, t):
        return dict(self.row) if int(t) == TARGET_TG else None

    async def get_messages_around(self, *a, **k):
        return []

    async def get_recent_messages(self, *a, **k):
        return []

    async def record_factcheck_run(self, row):
        self.runs.append(dict(row))
        return row.get("run_id")

    async def record_factcheck_evidence(self, run_id, rows, **kw):
        if isinstance(rows, (list, tuple)):
            self.evidence.extend(rows)
        return len(rows) if hasattr(rows, "__len__") else 0

    async def record_factcheck_output(self, *a, **k):
        self.outputs.append(k)
        return 1

    async def record_bot_output(self, **k):
        self.outputs.append(dict(k))
        return 1

    async def append_factcheck_run_stage(self, **k):
        self.stages.append(dict(k))
        return True

    async def get_media_assets_for_message(self, *a, **k):
        return []


class _Bot:
    id = 77

    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append(str(text))
        return types.SimpleNamespace(message_id=len(self.sent))

    async def send_chat_action(self, *a, **k):
        return True


class _NullCtx:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False


class _Cache:
    async def get(self, k):
        return None

    async def set(self, k, v):
        return None

    async def get_update_marker(self, k, *, ttl_seconds):
        return None

    async def set_update_marker(self, k, p, *, ttl_seconds):
        return None

    def build_key(self, s, r):
        return f"{s}:{r}"


class _BoundaryLLM:
    """Controlled external model boundary for active semantic stages."""

    _chat_model = "unit-model"
    _base_url = "https://unit.example/v1"

    def __init__(self, *, writer_text="", reject_writer=False):
        self.writer_text = writer_text
        self.reject_writer = reject_writer
        self.steps = []
        self.fail_writer_verify = reject_writer

    async def generate(self, messages, **kw):
        step = str(kw.get("step") or "")
        self.steps.append(step)
        msg = str((messages or [{}])[-1].get("content") or "")
        if step == "semantic_scope_analyze":
            return json.dumps({
                "claims": [
                    {"fragment_ids": ["src-1"],
                     "text": "Город открыл новую библиотеку.", "role": "fact"},
                    {"fragment_ids": ["src-2"],
                     "text": "Библиотека работает круглосуточно.",
                     "role": "fact"},
                ],
                "exclusions": [],
                "queries": [{
                    "text": "город открыл библиотеку часы работы",
                    "purpose": "base", "public_safe": True}],
            }, ensure_ascii=False)
        if step == "semantic_assess_evidence":
            cm = re.search(r"<claims>(.*?)</claims>", msg, re.S)
            dm = re.search(r"<documents>(.*?)</documents>", msg, re.S)
            claims = json.loads(cm.group(1)) if cm else []
            docs = json.loads(dm.group(1)) if dm else []
            rows = []
            for cl in claims:
                for doc in docs:
                    part = (doc.get("parts") or [{"part_id": "part-1",
                                                  "text": ""}])[0]
                    text = part.get("text", "")
                    if "библиотек" in text.lower():
                        rel = ("support" if "открыл новую библиотеку"
                               in cl.get("text", "").lower() else "refute")
                        quote = ("Город открыл новую библиотеку."
                                 if rel == "support"
                                 else "Библиотека работает с 9 до 18.")
                    else:
                        rel, quote = "no_relation", ""
                    rows.append({
                        "claim_id": cl["claim_id"],
                        "doc_id": doc["doc_id"],
                        "part_id": part["part_id"], "relation": rel,
                        "rationale": "сверено с открытым текстом",
                        "quote": quote})
            return json.dumps({"assessments": rows, "documents": [
                {"doc_id": d["doc_id"], "origin_chain": "city-release",
                 "source_kind": "primary"}
                for d in docs]}, ensure_ascii=False)
        if step in ("temporal_verdict", "temporal_fallback"):
            return json.dumps({
                "factual_verdict": "mixed", "temporal_status": "current",
                "evaluated_period": {},
                "parts": [
                    {"part_id": "c1", "factual_verdict": "supported",
                     "evidence_refs": ["ev-1"]},
                    {"part_id": "c2", "factual_verdict": "refuted",
                     "evidence_refs": ["ev-1"]},
                ]}, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({"agree": True}, ensure_ascii=False)
        if step in ("temporal_verbalize", "temporal_verbalize_repair"):
            return self.writer_text
        if step == "semantic_verify_writer":
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            answer = am.group(1) if am else ""
            if self.reject_writer:
                return json.dumps({
                    "ok": False,
                    "defects": [{"span": answer, "kind": "invented",
                                 "detail": "неподтверждённый вывод",
                                 "claim_id": "c2"}],
                    "segments": [{"text": answer, "claim_ids": ["c1"],
                                  "evidence_ids": ["ev-1"]}],
                }, ensure_ascii=False)
            segs = []
            for chunk in re.findall(r"[^.!?]+[.!?]?\s*", answer):
                if not chunk.strip():
                    continue
                if "круглосуточно" in chunk:
                    segs.append({"text": chunk, "claim_ids": ["c2"],
                                 "evidence_ids": ["ev-1"],
                                 "quotes": [{
                                     "evidence_id": "ev-1",
                                     "quote": "Библиотека работает с 9 до 18."}],
                                 "non_factual": False})
                elif "библиотек" in chunk.lower():
                    segs.append({"text": chunk, "claim_ids": ["c1"],
                                 "evidence_ids": ["ev-1"],
                                 "quotes": [{
                                     "evidence_id": "ev-1",
                                     "quote": "Город открыл новую библиотеку."}],
                                 "non_factual": False})
                else:
                    segs.append({"text": chunk, "claim_ids": [],
                                 "evidence_ids": [], "non_factual": True})
            return json.dumps({"ok": True, "defects": [], "segments": segs},
                              ensure_ascii=False)
        return "{}"


def _patch_orchestrator(monkeypatch, *, pages, agg):
    pool = ChatConcurrencyPool()
    monkeypatch.setattr(orch, "get_smartmodule_concurrency_pool", lambda: pool)
    monkeypatch.setattr(orch, "typing_active", lambda b, c: _NullCtx())
    monkeypatch.setattr(orch, "smartmodule_wait_seconds", lambda: 2)
    monkeypatch.setattr(mca_gates, "temporal_factcheck_enabled", lambda: True)
    monkeypatch.setattr(fsp, "resolve_factcheck_limits", _limits_async)
    monkeypatch.setattr(fsp, "resolve_factcheck_limits_sync", _limits_sync)

    async def fetch(self, url, **kw):
        value = pages.get(str(url))
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise RuntimeError("no page")
        return value

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fetch)


def _run_mixed_publication(monkeypatch, *, reject_writer=False):
    claim = ("Город открыл новую библиотеку.\n\n"
             "Библиотека работает круглосуточно.")
    page = ("<html><body><p>Город открыл новую библиотеку. "
            "Библиотека работает с 9 до 18.</p></body></html>")
    agg = _Agg("Город открыл библиотеку\nЧасы работы\n"
               "https://news.example/library")
    llm = _BoundaryLLM(
        writer_text=("Город открыл новую библиотеку. "
                     "Библиотека работает не круглосуточно: в источнике "
                     "указано время с 9 до 18."),
        reject_writer=reject_writer)
    _patch_orchestrator(monkeypatch, pages={"https://news.example/library":
                                            page}, agg=agg)
    async def build_env(db, ref, **kw):
        env = tf.TemporalClaimEnvelope(
            claim_id="c1", chat_id=CHAT, target_tg_message_id=TARGET_TG,
            target_revision=None, target_content_hash=None,
            trigger_tg_message_id=TRIGGER_TG, claim_text=claim,
            claim_span=None, source_type="text", attribution={},
            origin_type=None, origin_sender_user_id=None, origin_chat_id=None,
            origin_display_name=None, repost_received_at=None,
            original_published_at=None, original_published_precision=None,
            claim_period_from=None, claim_period_to=None,
            claim_period_precision=None, date_source="unknown",
            date_precision="unknown", date_timezone=None, date_uncertainty={},
            requested_mode="contextual", analysis_as_of=1795851866)
        return env, None
    monkeypatch.setattr(tf, "build_envelope", build_env)
    svc = fsvc.FactCheckService(agg, llm)
    db = _FakeDB(claim)
    bot = _Bot()
    req = orch.FactcheckRequest(
        chat_id=CHAT, trigger_tg_message_id=TRIGGER_TG,
        target_tg_message_id=TARGET_TG, target_text=claim, kind="reply")
    outcome = asyncio.run(orch.run_factcheck(
        req, service=svc, db=db, bot=bot, cache=_Cache()))
    visible = "\n\n".join(fr.visible_text(x) for x in bot.sent)
    return types.SimpleNamespace(
        outcome=outcome, bot=bot, db=db, visible=visible,
        llm=llm, agg=agg)


def test_mixed_publication_user_path_search_assess_writer_link_delivery(
        monkeypatch):
    res = _run_mixed_publication(monkeypatch)
    assert res.outcome == orch.OUTCOME_VERDICT
    assert res.agg.calls, "real provider search must be invoked"
    assert res.visible
    assert "библиотек" in res.visible.lower()
    assert "круглосуточно" in res.visible.lower()
    assert "9 до 18" in res.visible
    assert "news.example" in res.visible
    assert res.db.runs and res.db.evidence
    assert all(r.get("opened") for r in res.db.evidence
               if r.get("url") == "https://news.example/library")


def test_writer_rejection_never_delivers_raw_draft(monkeypatch):
    res = _run_mixed_publication(monkeypatch, reject_writer=True)
    assert res.outcome == orch.OUTCOME_VERDICT
    # raw rejected draft with its strong wording must not be published
    assert "не круглосуточно: в источнике указано время с 9 до 18" not in \
        res.visible
    assert res.visible


def test_provider_unavailable_boundary_replayed_honestly():
    claim = sem.SemanticClaim("c1", "Город открыл новую библиотеку.")
    plan = _plan(_scope([claim.text], claims=(claim,)))
    agg = _Agg(error=sa.AllSearchEnginesFailedException(
        "providers unavailable", reason="provider_error"))
    out = asyncio.run(fsp.run_retrieval(
        plan, aggregator=agg, limits=_limits()))
    assert out.search_status == "provider_unavailable"
    assert out.evidence_map is None
    cov = out.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
    assert cov.status_detail == fsp.CLAIM_STATUS_PROVIDER_ERROR
    assert agg.calls, "provider failure must come from a real attempt"

# ── 7. Review recheck: structured basis and any-script cleanup ─────────────

def test_basis_note_and_placeholder_invariance_with_confirmed_coverage():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Тезис подтверждён.")
    ev = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1", url="https://verify.example/a",
        role="supports", strength="direct", opened=True,
        passage="Тезис подтверждён.", basis=("model:support",),
        snippet_only=False, independent=True, independence_group="c:g")
    cov = _claim_cov(c1, outcome=fsp.CLAIM_OUTCOME_CONFIRMED, ev=(ev,))
    variants = (
        "", "-", "—", "none", "N/A", "unknown", "null", "0", "x",
        "внутренний расчёт",
        {"kind": "none", "claim_ids": ["c1"]},
        {"kind": "logic", "claim_ids": ["missing"]},
        {"kind": "logic", "claim_ids": []},
    )
    results = []
    for value in variants:
        model = tf.verdict_from_payload({
            "factual_verdict": "mixed", "temporal_status": "current",
            "evaluated_period": {},
            "uncertainty": {"basis": value},
            "parts": [{"part_id": "c1", "factual_verdict": "refuted",
                       "evidence_refs": ["ev-1"]}],
        }, _env(c1.text), allowed_refs={"ev-1"})
        merged = fsvc.merge_claim_coverage(model, (cov,), ())
        results.append((value, (
            merged.parts[0]["factual_verdict"], merged.factual_verdict,
            merged.parts[0].get("gap_note"))))
    baseline = dict((repr(k), v) for k, v in results)["'—'"]
    assert baseline[0] == baseline[1] == "insufficient_evidence"
    assert "расходятся" in (baseline[2] or "")
    for value, result in results:
        assert result[:2] == baseline[:2], (value, result, baseline)
    # Even valid structured basis cannot override confirming external coverage.
    structured = {"kind": "logic", "claim_ids": ["c1"]}
    model = tf.verdict_from_payload({
        "factual_verdict": "mixed", "temporal_status": "current",
        "evaluated_period": {},
        "uncertainty": {"basis": structured},
        "parts": [{"part_id": "c1", "factual_verdict": "refuted",
                   "evidence_refs": ["ev-1"]}],
    }, _env(c1.text), allowed_refs={"ev-1"})
    merged = fsvc.merge_claim_coverage(model, (cov,), ())
    assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
    assert merged.factual_verdict == "insufficient_evidence"


def test_structured_basis_works_only_without_external_evidence():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Семнадцать умножить на три — 51.")
    cov = fsp.ClaimCoverage(
        claim=c1, search_status=fsp.CLAIM_SEARCH_SEARCHED,
        status_detail=fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
        evidence=(), citation_ids=(), gap_note="источников нет")
    for basis, expected in (
            ({"kind": "calculation", "claim_ids": ["c1"]}, "supported"),
            ({"kind": "none", "claim_ids": ["c1"]}, "insufficient_evidence"),
            ("внутренний расчёт", "insufficient_evidence"),
            ({"kind": "calculation", "claim_ids": ["c9"]},
             "insufficient_evidence"),
    ):
        payload = {
            "factual_verdict": "supported", "temporal_status": "current",
            "evaluated_period": {},
            "uncertainty": {"basis": basis},
            "parts": [{"part_id": "c1", "factual_verdict": "supported",
                       "evidence_refs": []}],
        }
        model = tf.verdict_from_payload(payload, _env(c1.text))
        merged = fsvc.merge_claim_coverage(model, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == expected, basis
        assert merged.factual_verdict == expected, basis
    # Free-text basis is descriptive only; structured form keeps proof_basis.
    _, _, basis_freetext = orch.derive_execution_state(
        retrieval=None, claims=(cov,),
        parts=({"part_id": "c1", "factual_verdict": "supported"},),
        uncertainty={"basis": "внутренняя проверка"})
    _, _, basis_structured = orch.derive_execution_state(
        retrieval=None, claims=(cov,),
        parts=({"part_id": "c1", "factual_verdict": "supported"},),
        uncertainty={"basis": {"kind": "logic", "claim_ids": ["c1"]}})
    assert basis_freetext == "evidence"
    assert basis_structured == "logical"


def test_service_cleanup_preserves_any_script_and_only_strips_service_markers():
    assert fsvc.strip_service_tokens(
        "ქალაქმა ბიბლიოთეკა გახსნა. ev-1").strip() ==         "ქალაქმა ბიბლიოთეკა გახსნა."
    quoted = ("ქალაქმა ბიბლიოთეკა გახსნა; "
              "სიტყვა claim მოჰყავს წყაროს.")
    assert fsvc.strip_service_tokens(quoted).strip() == quoted
    assert fsvc.strip_service_tokens(
        "城市开设了图书馆。 ev-1").strip() == "城市开设了图书馆。"
    assert fsvc.strip_service_tokens(
        "المدينة فتحت المكتبة. c1").strip() == "المدينة فتحت المكتبة."
    assert fsvc.strip_service_tokens(
        "Η πόλη άνοιξε βιβλιοθήκη. <ocr>raw</ocr>").strip() ==         "Η πόλη άνοιξε βιβλιοθήκη."
    assert fsvc.strip_service_tokens(
        "Η πόλη άνοιξε βιβλιοθήκη. OCR").strip() ==         "Η πόλη άνοιξε βιβλιοθήκη."
    assert fsvc.strip_service_tokens(".") == "."
    assert fsvc.strip_service_tokens("—") == "—"
    assert fsvc.strip_service_tokens("Ответ. claim c1") == "Ответ."
    # A pure service dump still yields no publishable content.
    assert fsvc.strip_service_tokens(
        "factual_verdict=insufficient_evidence; ev-1; claim c1; "
        "reason_code=source_missing") == ""
    assert fsvc.strip_service_tokens(
        "<chat_context>raw OCR</chat_context>") == ""
    assert fsvc.strip_service_tokens("ev-1") == ""


class _GeorgianBoundaryLLM(_BoundaryLLM):
    _chat_model = "unit-model"
    _base_url = "https://unit.example/v1"

    async def generate(self, messages, **kw):
        step = str(kw.get("step") or "")
        self.steps.append(step)
        msg = str((messages or [{}])[-1].get("content") or "")
        if step == "semantic_scope_analyze":
            return json.dumps({
                "claims": [
                    {"fragment_ids": ["src-1"],
                     "text": "საცხობი ივნისში გაიხსნა.",
                     "role": "fact"},
                    {"fragment_ids": ["src-2"],
                     "text": "საცხობი საათში 90 პურს აცხობს.",
                     "role": "fact"},
                ],
                "exclusions": [],
                "queries": [{
                    "text": "საცხობი ივნისი გახსნა სიმძლავრე",
                    "purpose": "base", "public_safe": True}],
            }, ensure_ascii=False)
        if step == "semantic_assess_evidence":
            cm = re.search(r"<claims>(.*?)</claims>", msg, re.S)
            dm = re.search(r"<documents>(.*?)</documents>", msg, re.S)
            claims = json.loads(cm.group(1)) if cm else []
            docs = json.loads(dm.group(1)) if dm else []
            rows = []
            for cl in claims:
                for doc in docs:
                    part = (doc.get("parts") or
                            [{"part_id": "part-1", "text": ""}])[0]
                    rel = "support" if "90" not in cl.get("text", "") else "refute"
                    quote = ("საცხობი ივნისში გაიხსნა."
                             if rel == "support" else
                             "სიმძლავრე — 60 პური საათში.")
                    rows.append({
                        "claim_id": cl["claim_id"], "doc_id": doc["doc_id"],
                        "part_id": part["part_id"], "relation": rel,
                        "rationale": "сверено с открытым текстом",
                        "quote": quote})
            return json.dumps({"assessments": rows, "documents": [
                {"doc_id": d["doc_id"], "origin_chain": "factory-release",
                 "source_kind": "primary"} for d in docs]},
                ensure_ascii=False)
        if step in ("temporal_verdict", "temporal_fallback"):
            return json.dumps({
                "factual_verdict": "mixed", "temporal_status": "current",
                "evaluated_period": {},
                "parts": [
                    {"part_id": "c1", "factual_verdict": "supported",
                     "evidence_refs": ["ev-1"]},
                    {"part_id": "c2", "factual_verdict": "refuted",
                     "evidence_refs": ["ev-1"]},
                ]}, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({"agree": True}, ensure_ascii=False)
        if step in ("temporal_verbalize", "temporal_verbalize_repair"):
            return self.writer_text
        if step == "semantic_verify_writer":
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            answer = am.group(1) if am else ""
            segs = []
            for chunk in re.findall(r"[^.!?]+[.!?]?\s*", answer):
                if not chunk.strip():
                    continue
                if "90" in chunk or "60" in chunk:
                    segs.append({
                        "text": chunk, "claim_ids": ["c2"],
                        "evidence_ids": ["ev-1"],
                        "quotes": [{
                            "evidence_id": "ev-1",
                            "quote": "სიმძლავრე — 60 პური საათში."}],
                        "non_factual": False})
                elif "ივნის" in chunk:
                    segs.append({
                        "text": chunk, "claim_ids": ["c1"],
                        "evidence_ids": ["ev-1"],
                        "quotes": [{
                            "evidence_id": "ev-1",
                            "quote": "საცხობი ივნისში გაიხსნა."}],
                        "non_factual": False})
                else:
                    segs.append({"text": chunk, "claim_ids": [],
                                 "evidence_ids": [], "non_factual": True})
            return json.dumps({"ok": True, "defects": [], "segments": segs},
                              ensure_ascii=False)
        return "{}"


def test_georgian_writer_path_keeps_accepted_answer_with_service_token(
        monkeypatch):
    claim = ("საცხობი ივნისში გაიხსნა.\n\n"
             "საცხობი საათში 90 პურს აცხობს.")
    page = ("<html><body><p>საცხობი ივნისში გაიხსნა. "
            "სიმძლავრე — 60 პური საათში.</p></body></html>")
    url = "https://news.example/bakery-ka"
    writer = ("საცხობი ივნისში გაიხსნა. "
              "სიმძლავრე 90 კი არა, 60 პურია საათში. ev-1")
    agg = _Agg("საცხობი ივნისი\nსიმძლავრე\n" + url)
    llm = _GeorgianBoundaryLLM(writer_text=writer)
    _patch_orchestrator(monkeypatch, pages={url: page}, agg=agg)

    async def build_env(db, ref, **kw):
        env = tf.TemporalClaimEnvelope(
            claim_id="c1", chat_id=CHAT, target_tg_message_id=TARGET_TG,
            target_revision=None, target_content_hash=None,
            trigger_tg_message_id=TRIGGER_TG, claim_text=claim,
            claim_span=None, source_type="text", attribution={},
            origin_type=None, origin_sender_user_id=None, origin_chat_id=None,
            origin_display_name=None, repost_received_at=None,
            original_published_at=None, original_published_precision=None,
            claim_period_from=None, claim_period_to=None,
            claim_period_precision=None, date_source="unknown",
            date_precision="unknown", date_timezone=None, date_uncertainty={},
            requested_mode="contextual", analysis_as_of=1795851866)
        return env, None
    monkeypatch.setattr(tf, "build_envelope", build_env)
    svc = fsvc.FactCheckService(agg, llm)
    db = _FakeDB(claim)
    bot = _Bot()
    req = orch.FactcheckRequest(
        chat_id=CHAT, trigger_tg_message_id=TRIGGER_TG,
        target_tg_message_id=TARGET_TG, target_text=claim, kind="reply")
    outcome = asyncio.run(orch.run_factcheck(
        req, service=svc, db=db, bot=bot, cache=_Cache()))
    visible = "\n\n".join(fr.visible_text(x) for x in bot.sent)
    assert outcome == orch.OUTCOME_VERDICT
    assert agg.calls
    assert "ივნის" in visible
    assert "60" in visible and "90" in visible
    assert "news.example" in visible
    assert "ev-1" not in visible
    assert "საცხობი" in visible
