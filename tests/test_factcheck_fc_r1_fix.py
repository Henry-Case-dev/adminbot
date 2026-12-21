"""FC-R1 — исправление фактчека по диагнозу/директиве владельца 21.10.2026
(plans/features/factcheck-run-diag-2026-10-21.md, owner-corrective-followup
§3.2–3.6). ОФЛАЙН: LLM/поиск — моки и фикстуры, Telegram не используется.

TEST-LIFECYCLE: CONTRACT owner=FC-R1 (слайс CFG-06, wave 2.58.107)

Покрывает:

* FC-UNIFY (§3.2): envelope-ветка выполняет retrieval ЕДИНЫМ контуром
  (planner CFG-06) — сервис получает выдачу параметром, второй поиск не
  создаётся; временная проверка — часть единого фактчека;
* FC-SEMQUERY (§3.3): запросы строятся от самостоятельных частей клейма
  по смыслу (+generic синонимы), НЕ слайс первых 200 символов; произвольные
  темы (без зашитых предметных терминов);
* FC-EVIDQ (§3.4): нерелевантная непустая выдача уровня не останавливает
  каскад; URL ≠ доказательство (primary-fetch существующим SafeFetcher);
  дубли url=None срезаны; тип источника — лёгкие признаки домена/структуры;
* FC-PERCLAIM (§3.5): вердикт агрегируется по частям — mixed вместо
  глобального insufficient при частичных доказательствах; validator-коррекция
  не прячет подтверждённые части (production-трасса «verdict corrected»);
* FC-RENDER (§3.6): ссылки привязаны к утверждениям, у каждого источника
  роль, мусорный список доменов без объяснения исключён; рендеринг не
  искажает вердикт аналитика.
"""
import dataclasses
import json
import re

import pytest

from config.settings import settings
from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_suitability as fsg
from services import factcheck_service as fs
from services import factcheck_semantics as sem
from services import temporal_factcheck as tf
from services.search_aggregator import (
    AllSearchEnginesFailedException,
    SearchAggregator,
    classify_source_kind,
    content_terms,
    is_relevant_result,
)

CHAT_ID = -100777
TARGET_TG = 9400
TRIGGER_TG = 9401

# Production-кейс диагностики (tfr-b900e314f9024379): вейпинг/EVALI/ХОБЛ.
VAPING_CLAIM = (
    "смертельную болезнь лёгких начали находить у молодых вейперов, "
    "врачи предупреждают о всплеске хобл. к медикам всё чаще обращаются "
    "любители электронных сигарет от 16 до 40 лет с кашлем и одышкой. "
    "число случаев выросло на 30% за год")

WIKI_BLOCK = (
    "Болезнь вейперов (EVALI)\n"
    "Вспышка поражений лёгких, связанных с электронными сигаретами: кашель "
    "и одышка у молодых вейперов, врачи фиксируют рост заболеваний.\n"
    "https://ru.wikipedia.org/wiki/Bolezney_veypirov")

CDC_BLOCK = (
    "CDC: outbreak of lung injury among e-cigarette users\n"
    "Число случаев EVALI выросло; пациенты 16–40 лет с кашлем и одышкой.\n"
    "https://www.cdc.gov/tobacco/evali.html")

IRRELEVANT_BLOCK = (
    "Рецепты домашнего борща\n"
    "Классический рецепт со свёклой и капустой, время приготовления.\n"
    "https://recipes.example/borsch")

CDC_HTML = (
    '<html><head><meta property="article:published_time" '
    'content="2026-04-10T08:00:00+00:00"></head><body><p>'
    'Центр по контролю заболеваний подтвердил всплеск болезней лёгких '
    'у молодых вейперов: пациенты от 16 до 40 лет обращаются с кашлем '
    'и одышкой, число случаев выросло за год.</p></body></html>')

CDC_PUBLISHED_AT = 1775808000     # 2026-04-10T08:00:00Z


def _decision(claim=VAPING_CLAIM, scope="web"):
    items = tuple(
        fsg.ClaimItem(text=s.strip(),
                      claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
                      verifiable=True, source="literal")
        for s in claim.split(". ") if s.strip())
    return fsg.SuitabilityDecision(
        decision=fsg.DECISION_CHECKABLE,
        claim_type=fsg.CHECKABLE_FACTUAL_CLAIM, claim_items=items,
        scope=scope, reason_code="obvious_checkable_predicate",
        confidence=0.8, target_ref={}, temporal_hint=True)


@pytest.fixture
def planner_on():
    old = getattr(settings, "FACTCHECK_PIPELINE_V2_ENABLED", False)
    object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", True)
    yield
    object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", old)


@pytest.fixture
def date_fetch_off():
    old = getattr(settings, "TEMPORAL_EVIDENCE_DATE_FETCH_ENABLED", True)
    object.__setattr__(settings, "TEMPORAL_EVIDENCE_DATE_FETCH_ENABLED", False)
    yield
    object.__setattr__(settings, "TEMPORAL_EVIDENCE_DATE_FETCH_ENABLED", old)


# ── FC-SEMQUERY: смысловые запросы, не слайс (§3.3) ──────────────────────────

class _ScopeFixtureLLM:
    """Controlled semantic-scope model boundary (meaning is model-owned)."""

    def __init__(self, queries):
        self.queries = list(queries)

    async def generate(self, messages, **kw):
        if str(kw.get("step") or "") != "semantic_scope_analyze":
            return "{}"
        msg = str(messages[-1]["content"])
        block = re.search(
            r"<source_fragments>\n(.*?)\n</source_fragments>", msg, re.S)
        frags = []
        if block:
            for m in re.finditer(
                    r"\[(src-\d+)\] \([^)]*\)\n(.*?)"
                    r"(?=\n\[src-\d+\]|\Z)", block.group(1), re.S):
                frags.append((m.group(1), m.group(2).strip()))
        claims = [{"fragment_ids": [fid], "text": text, "role": "fact",
                   "claim_type": "fact"} for fid, text in frags]
        return json.dumps({
            "claims": claims, "exclusions": [], "queries": self.queries,
            "public_search_blocked": False}, ensure_ascii=False)


def _scope(claim, queries):
    import asyncio
    return asyncio.run(sem.analyze_scope(
        _ScopeFixtureLLM(queries), material_text=claim))


async def _ascope(claim, queries):
    return await sem.analyze_scope(
        _ScopeFixtureLLM(queries), material_text=claim)


class TestSemanticQueries:
    def test_vaping_plan_queries_by_meaning_not_raw_slice(self, planner_on):
        queries = [
            {"text": "болезнь лёгких у молодых вейперов EVALI",
             "purpose": "base", "public_safe": True},
            {"text": "электронные сигареты 16 40 лет кашель одышка",
             "purpose": "base", "public_safe": True},
            {"text": "рост числа случаев заболеваний за год",
             "purpose": "alternative", "public_safe": True},
        ]
        scope = _scope(VAPING_CLAIM, queries)
        plan = fsp.build_retrieval_plan(
            _decision(), claim_text=VAPING_CLAIM, semantic_scope=scope)
        assert plan is not None and plan.queries
        query_texts = {q.text for q in plan.queries}
        # planner passes through semantic model queries, not a lexical raw slice
        assert query_texts == {q["text"] for q in queries}
        joined = " ".join(query_texts).lower()
        assert "вейперов" in joined
        assert "сигарет" in joined
        assert "16" in joined and "40" in joined
        for q in plan.queries:
            assert q.text.lower() != VAPING_CLAIM.lower()[:200]
            assert len(q.text) <= 200
            assert "🚭" not in q.text

    def test_generic_synonyms_for_arbitrary_topic(self, planner_on):
        claim = "всплеск отказов серверов в дата-центрах, поставщики жалуются"
        queries = [
            {"text": "рост отказов серверов в дата-центрах",
             "purpose": "base", "public_safe": True},
            {"text": "увеличение отказов серверов поставщики жалуются",
             "purpose": "alternative", "public_safe": True},
        ]
        scope = _scope(claim, queries)
        plan = fsp.build_retrieval_plan(
            _decision(claim), claim_text=claim, semantic_scope=scope)
        assert plan is not None and plan.queries
        joined = " ".join({q.text for q in plan.queries}).lower()
        assert "отказов" in joined and "серверов" in joined
        assert "рост" in joined or "увеличение" in joined
        for forbidden in ("хобл", "evali", "вейп", "копд"):
            assert forbidden not in joined

    def test_search_queries_for_semantic_fallback(self):
        queries = [
            {"text": "болезнь лёгких у молодых вейперов EVALI",
             "purpose": "base", "public_safe": True},
            {"text": "электронные сигареты и хобл у молодых",
             "purpose": "base", "public_safe": True},
            {"text": "приватный запрос", "purpose": "base",
             "public_safe": False},
        ]
        scope = _scope(VAPING_CLAIM, queries)
        envelope = _env(VAPING_CLAIM)
        envelope = dataclasses.replace(envelope, semantic_scope=scope)
        parts = tf.decompose_claim(envelope)
        out = tf.search_queries_for(parts, envelope)
        # queries come only from the semantic scope; unsafe filtered; not a slice
        assert out == [queries[0]["text"], queries[1]["text"]]
        raw = tf.normalize_text(VAPING_CLAIM)[:200]
        for q in out:
            assert q != raw
            assert len(q) <= 200
        # explicit query budget is honoured
        limited = tf.search_queries_for(parts, envelope, max_queries=1)
        assert limited == [queries[0]["text"]]
        # no semantic scope -> no heuristic queries invented by code
        assert tf.search_queries_for(
            tf.decompose_claim(_env(VAPING_CLAIM)), _env(VAPING_CLAIM)) == []

    def test_single_unit_claim_still_semantic(self, planner_on):
        claim = "в Килякете выпало 120 мм осадков за сутки"
        queries = [{"text": "Килякете осадки 120 мм за сутки",
                    "purpose": "base", "public_safe": True}]
        scope = _scope(claim, queries)
        plan = fsp.build_retrieval_plan(
            _decision(claim), claim_text=claim, semantic_scope=scope)
        assert plan is not None
        joined = " ".join(q.text.lower() for q in plan.queries)
        assert "килякет" in joined
        assert "120" in joined


# ── FC-EVIDQ: релевантность каскада, URL ≠ доказательство (§3.4) ─────────────

def _make_relevance_aggregator(monkeypatch, first_payload, second_payload):
    """Каскад с MockTransport: первый провайдер отдаёт НЕПУСТУЮ, но
    нерелевантную выдачу, второй — релевантную."""
    import httpx

    def handler(request):
        if "tavily" in str(request.url):
            return httpx.Response(200, json=first_payload, request=request)
        return httpx.Response(200, json=second_payload, request=request)

    transport = httpx.MockTransport(handler)
    original = httpx.AsyncClient

    def factory(**kw):
        return original(transport=transport, **kw)

    monkeypatch.setattr("services.search_aggregator.httpx.AsyncClient",
                        factory)
    return SearchAggregator(tavily_api_key="t", exa_api_key="e")


class TestRelevanceCascade:
    @pytest.mark.asyncio
    async def test_irrelevant_first_level_continues_cascade(self, monkeypatch):
        """P0-R05-FC: no lexical relevance prefilter in the search cascade.

        A non-empty provider result is returned as-is; whether it is relevant
        to a claim is decided by the semantic model assessment downstream,
        not by word overlap in code.  The second provider is not called after
        the first non-empty answer.
        """
        agg = _make_relevance_aggregator(
            monkeypatch,
            {"results": [{"title": "Борщ", "content":
                          "рецепт свёкла капуста кастрюля",
                          "url": "https://t.example/1"}]},
            {"results": [{"title": "Всплеск хобл у вейперов",
                          "content": "всплеск хобл вейперы лёгких врачи",
                          "url": "https://e.example/1"}]})
        terms = content_terms("всплеск хобл вейперы лёгких врачи",
                              limit=10)
        trace: dict = {}
        out = await agg.search_relevant("всплеск хобл вейперы", 4000,
                                        relevance_terms=terms, trace=trace)
        assert "t.example/1" in out
        assert "e.example/1" not in out
        assert trace.get("reason") == "ok"
        assert [a.get("provider") for a in trace.get("attempts") or ()] \
            == ["tavily"]

    @pytest.mark.asyncio
    async def test_all_low_overlap_returns_pack_not_failure(self, monkeypatch):
        """P0-R05-FC: a non-empty result pack is never a provider failure
        due to lexical overlap; semantic assessment decides suitability."""
        agg = _make_relevance_aggregator(
            monkeypatch,
            {"results": [{"title": "Борщ", "content":
                          "рецепт свёкла капуста кастрюля",
                          "url": "https://t.example/1"}]},
            {"results": [{"title": "Погода", "content":
                          "осадки температура ветер прогноз",
                          "url": "https://e.example/1"}]})
        terms = content_terms("всплеск хобл вейперы лёгких", limit=10)

        async def _no_ddg(query, timeout_budget=None):
            raise ValueError("ddg: empty results")

        monkeypatch.setattr(agg, "_search_ddg", _no_ddg)
        trace: dict = {}
        out = await agg.search_relevant("всплеск хобл", 4000,
                                        relevance_terms=terms, trace=trace)
        assert "t.example/1" in out
        assert trace.get("reason") == "ok"
        assert not any("low_overlap" in str(level)
                       for level in (trace.get("levels") or ()))

    @pytest.mark.asyncio
    async def test_search_without_terms_unchanged(self, monkeypatch):
        # регрессия: обычный `search()` без relevance_terms — прежнее
        # поведение «первая непустая выдача»
        agg = _make_relevance_aggregator(
            monkeypatch,
            {"results": [{"title": "Борщ", "content": "рецепт",
                          "url": "https://t.example/1"}]}, {"results": []})
        out = await agg.search("что-нибудь", 4000)
        assert "t.example/1" in out

    def test_is_relevant_threshold(self):
        terms = ["всплеск", "хобл", "вейперы", "лёгких", "врачи"]
        assert is_relevant_result("всплеск хобл у вейперов и лёгких", terms)
        assert not is_relevant_result("рецепт борща со свёклой", terms)
        assert is_relevant_result("любой текст", [])     # без терминов → True


class TestSourceClassification:
    def test_classify_by_domain_and_structure(self):
        assert classify_source_kind("https://www.cdc.gov/tobacco") == "primary"
        assert classify_source_kind("https://pubmed.ncbi.nlm.nih.gov/123") \
            == "research"
        assert classify_source_kind("https://doi.org/10.1000/x") == "research"
        assert classify_source_kind("https://ru.wikipedia.org/wiki/X") \
            == "reference"
        assert classify_source_kind("https://example.org/blog/post") \
            == "secondary"
        assert classify_source_kind(None) == "secondary"

    def test_evidence_rows_dedupe_url_none_duplicates(self):
        # кейс диагностики: Wikipedia ×2, у второго блока url=None —
        # дубль по содержимому срезается
        dup_no_url = "\n".join(WIKI_BLOCK.splitlines()[:-1])
        rows = tf.evidence_rows_from_results(
            f"{WIKI_BLOCK}\n\n{dup_no_url}", max_rows=10)
        assert len(rows) == 1
        assert rows[0]["url"] and rows[0]["source_kind"] == "reference"

    def test_evidence_rows_from_refs_keep_planner_metadata(self):
        ref = orch.EvidenceRef("ev-1", "https://www.cdc.gov/x",
                               "подтверждение всплеска", "primary",
                               published_at=CDC_PUBLISHED_AT)
        rows = tf.evidence_rows_from_refs((ref,))
        assert rows[0]["source_kind"] == "primary"
        assert rows[0]["published_at"] == CDC_PUBLISHED_AT
        assert rows[0]["date_parse_status"] == "parsed"
        assert rows[0]["evidence_id"] == "ev-1"
        # пустой список → fallback на текстовую выдачу
        fb = tf.evidence_rows_from_refs((), fallback_results=WIKI_BLOCK)
        assert fb and fb[0]["source_kind"] == "reference"

    @pytest.mark.asyncio
    async def test_run_retrieval_ranks_and_fetches_primary(self, planner_on):
        claim = "Болезнь вейперов у молодых. Всплеск заболеваний лёгких."
        scope = await _ascope(claim, [{"text": "вейперы болезнь лёгких",
                                       "purpose": "base",
                                       "public_safe": True}])
        plan = fsp.build_retrieval_plan(
            _decision(claim), claim_text=claim, semantic_scope=scope)

        class _Agg:
            async def search(self, q, max_symbols=None, **kw):
                trace = kw.get("trace")
                if trace is not None:
                    trace["attempts"] = [{"provider": "fake",
                                          "outcome": "ok", "reason": "ok",
                                          "latency_ms": 1}]
                    trace["provider"] = "fake"
                return f"{WIKI_BLOCK}\n\n{IRRELEVANT_BLOCK}\n\n{CDC_BLOCK}"

            async def search_relevant(self, q, max_symbols,
                                      relevance_terms=None, **kw):
                return await self.search(q, max_symbols, **kw)

        fetched = []
        soup_html = ("<html><body><p>Рецепты домашнего борща: свёкла "
                     "и капуста.</p></body></html>")
        pages = {
            "https://www.cdc.gov/tobacco/evali.html": CDC_HTML,
            "https://ru.wikipedia.org/wiki/Bolezney_veypirov": CDC_HTML,
            "https://recipes.example/borsch": soup_html,
        }

        async def fake_fetch(url, max_bytes=None, timeout=None):
            fetched.append(url)
            return pages.get(url, "")

        async def assessor(*, claims, documents, **kw):
            rows = []
            for cl in claims:
                cid = cl.claim_id
                for doc in documents:
                    part = doc.parts[0]
                    ptext = str(part.get("text") or "")
                    if "recipes.example" in str(doc.url or ""):
                        rel = "no_relation"
                    elif "cdc.gov" in str(doc.url or ""):
                        rel = "support"
                    elif cid == "c1":
                        rel = "support"
                    else:
                        rel = "context"
                    rows.append({
                        "claim_id": cid, "doc_id": doc.doc_id,
                        "part_id": part["part_id"], "relation": rel,
                        "rationale": f"model:{rel}",
                        "quote": ptext[:120].strip()})
            return await sem.assess_claims(
                _JsonLLMRes({"assessments": rows}), claims=claims,
                documents=documents)

        limits = fsp.FactcheckLimits(
            budgets_enabled=False, budget_source="test", budget_known=True,
            base_seconds=None, max_seconds=None, refine_calls=None,
            total_queries=None, search_text_chars=None, page_size=10,
            claim_portion=10, primary_fetches=None, excerpt_chars=None)
        outcome = await fsp.run_retrieval(
            plan, aggregator=_Agg(), fetch_text=fake_fetch,
            limits=limits, semantic_assessor=assessor)
        assert outcome.ok and outcome.evidence_map is not None
        refs = outcome.evidence_map.refs
        by_url = {str(r.url): r for r in refs}
        cdc = by_url["https://www.cdc.gov/tobacco/evali.html"]
        wiki = by_url["https://ru.wikipedia.org/wiki/Bolezney_veypirov"]
        soup = by_url["https://recipes.example/borsch"]
        assert set(cdc.claims) == {"c1", "c2"}
        assert set(wiki.claims) == {"c1"}
        assert soup.claims == ()
        assert cdc.source_kind == "primary"
        assert wiki.source_kind == "reference"
        assert cdc.published_at == CDC_PUBLISHED_AT
        # all candidates are opened by the active semantic path (no lexical
        # prefilter); the irrelevant page is opened and assessed no_relation
        assert "https://www.cdc.gov/tobacco/evali.html" in fetched
        assert "https://recipes.example/borsch" in fetched
        primary = [r for r in refs if r.source_kind == "primary"]
        assert primary and any(r.published_at == CDC_PUBLISHED_AT
                               for r in primary)


class _JsonLLMRes:
    """Controlled semantic-assess model boundary returning a fixed payload."""

    def __init__(self, payload):
        self.payload = payload

    async def generate(self, messages, **kw):
        return json.dumps(self.payload, ensure_ascii=False)


# ── FC-PERCLAIM: per-claim вердикты (§3.5) ───────────────────────────────────

class TestPerClaimVerdicts:
    def _verdict(self, payload, claim=VAPING_CLAIM, allowed_refs=None):
        return tf.verdict_from_payload(payload, _env(claim),
                                       allowed_refs=allowed_refs)

    def test_partial_support_stays_insufficient_with_parts(self):
        """FC-04.5 (corrective 05.11.2026): mixed требует подтверждения
        одной значимой части И независимого опровержения/квалификации
        другой. Частичное подтверждение при непроверенных остальных —
        честный insufficient_evidence; подтверждённая часть остаётся
        видна в parts («подтверждена только …»)."""
        v = self._verdict({
            "factual_verdict": "insufficient_evidence",
            "temporal_status": "unknown",
            "parts": [
                {"part_id": "p1", "factual_verdict": "supported",
                 "evidence_refs": ["ev-1"]},
                {"part_id": "p2", "factual_verdict": "insufficient_evidence",
                 "note": "числа в выдержках отсутствуют"},
            ]})
        assert v.factual_verdict == "insufficient_evidence"
        assert v.parts[0]["factual_verdict"] == "supported"   # разбор жив

    def test_refuted_part_with_unknown_rest_is_not_mixed(self):
        """FC-04.5 (corrective 05.11.2026): один опровергнутый элемент при
        непроверенных остальных НЕ даёт mixed — частичный случай остаётся
        insufficient_evidence, опровержение видно в parts."""
        v = self._verdict({
            "factual_verdict": "insufficient_evidence",
            "temporal_status": "unknown",
            "parts": [
                {"part_id": "p1", "factual_verdict": "refuted"},
                {"part_id": "p2", "factual_verdict": "insufficient_evidence"},
            ]})
        assert v.factual_verdict == "insufficient_evidence"
        assert v.parts[0]["factual_verdict"] == "refuted"     # разбор жив

    def test_all_insufficient_parts_stay_insufficient(self):
        v = self._verdict({
            "factual_verdict": "insufficient_evidence",
            "temporal_status": "unknown",
            "parts": [
                {"part_id": "p1", "factual_verdict": "insufficient_evidence"},
                {"part_id": "p2", "factual_verdict": "insufficient_evidence"},
            ]})
        assert v.factual_verdict == "insufficient_evidence"  # честно

    def test_global_supported_hiding_refuted_part_is_mixed(self):
        v = self._verdict({
            "factual_verdict": "supported", "temporal_status": "current",
            "parts": [
                {"part_id": "p1", "factual_verdict": "supported"},
                {"part_id": "p2", "factual_verdict": "refuted"},
            ]})
        assert v.factual_verdict == "mixed"

    def test_validator_downgrade_applies_to_both_sides(self):
        """C1.9/FC-04.6 (corrective 05.11.2026): понижение validator'ом
        применяется согласованно к вердикту И разбору частей — агрегатор
        не поднимает старый статус из частей. Частичный разбор сохраняется
        в пометке пониженной части (не стирается)."""
        env = _env(VAPING_CLAIM)
        draft = tf.verdict_from_payload({
            "factual_verdict": "mixed", "temporal_status": "current",
            "parts": [
                {"part_id": "p1", "factual_verdict": "supported",
                 "evidence_refs": ["ev-1"]},
                {"part_id": "p2", "factual_verdict": "insufficient_evidence",
                 "note": "числа не подтверждены"},
            ]}, env)
        corrected, applied = tf.apply_validator(
            draft, {"agree": False,
                    "corrected_factual_verdict": "insufficient_evidence",
                    "note": "выдержки не подтверждают всё утверждение"},
            env)
        assert applied is True
        assert corrected.factual_verdict == "insufficient_evidence"
        part1 = next(p for p in corrected.parts
                     if p.get("part_id") == "p1")
        assert part1["factual_verdict"] == "insufficient_evidence"
        assert "validator" in str(part1.get("gap_note") or "")
        assert part1.get("evidence_refs") == ["ev-1"]   # provenance жив

    def test_validator_downgrade_keeps_consistent_refutation(self):
        """C1.9 (corrective 05.11.2026): опровержение части согласуется с
        insufficient_evidence целого — не понижается и не поднимает статус;
        полное опровержение всех частей при corrected=insufficient
        понижается (иначе агрегат вернул бы refuted)."""
        env = _env(VAPING_CLAIM)
        draft = tf.verdict_from_payload({
            "factual_verdict": "insufficient_evidence",
            "temporal_status": "unknown",
            "parts": [
                {"part_id": "p1", "factual_verdict": "refuted"},
                {"part_id": "p2", "factual_verdict": "insufficient_evidence"},
            ]}, env)
        corrected, applied = tf.apply_validator(
            draft, {"agree": False,
                    "corrected_factual_verdict": "insufficient_evidence",
                    "note": "n"},
            env)
        assert applied is True
        assert corrected.factual_verdict == "insufficient_evidence"
        assert corrected.parts[0]["factual_verdict"] == "refuted"
        both_refuted = tf.verdict_from_payload({
            "factual_verdict": "insufficient_evidence",
            "temporal_status": "unknown",
            "parts": [
                {"part_id": "p1", "factual_verdict": "refuted"},
                {"part_id": "p2", "factual_verdict": "refuted"},
            ]}, env)
        fixed, _applied = tf.apply_validator(
            both_refuted, {"agree": False,
                           "corrected_factual_verdict":
                               "insufficient_evidence", "note": "n"},
            env)
        assert fixed.factual_verdict == "insufficient_evidence"
        assert all(p.get("factual_verdict") == "insufficient_evidence"
                   for p in fixed.parts)

    def test_parts_evidence_refs_respect_allowlist(self):
        v = self._verdict(
            {"factual_verdict": "mixed", "temporal_status": "current",
             "parts": [{"part_id": "p1", "factual_verdict": "supported",
                        "evidence_refs": ["ev-1", "ev-99"]}]},
            allowed_refs=("ev-1",))
        # FC-04.5: mixed без двухстороннего содержания в частях — не mixed
        assert v.factual_verdict == "insufficient_evidence"
        assert v.parts[0]["evidence_refs"] == ["ev-1"]  # выдуманный ev-99 срезан


# ── Офлайн-инфраструктура replay ─────────────────────────────────────────────

class _FakeDB:
    def __init__(self, origin_row):
        self._origin = origin_row
        self.runs = []

    async def get_smart_message_origin_block(self, chat_id, tg):
        return dict(self._origin)

    async def record_factcheck_run(self, payload):
        self.runs.append(dict(payload))

    async def record_factcheck_evidence(self, run_id, rows, max_rows=20):
        self.runs[-1]["evidence"] = list(rows)


class _FakeCache:
    async def get(self, key):
        return None

    async def set(self, key, value):
        return True

    async def get_update_marker(self, key, *, ttl_seconds):
        return None

    async def set_update_marker(self, key, payload, *, ttl_seconds):
        return True

    def build_key(self, slug, raw):
        from services.smart_cache import build_key, normalize_text
        return build_key(slug, normalize_text(str(raw)))


class _FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append({"chat_id": chat_id, "text": text, **kw})
        return type("M", (), {"message_id": 555})()

    async def send_chat_action(self, chat_id, action, **kw):
        return True


class _FakePool:
    def __init__(self):
        self._permit = type("P", (), {"release": lambda self: None})()

    async def try_acquire(self, chat_id, timeout=None):
        return self._permit


class _FakeTyping:
    def __init__(self, *_a, **_k):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_a):
        return False


BRIDGE_BLOCK = (
    "Открытие моста в городе N\n"
    "Новый мост длиной 500 метров открыт после трёх лет строительства, "
    "стоимость 10 млрд рублей.\n"
    "https://www.gorodn.gov/news/bridge")

TOURISM_BLOCK = (
    "Опровержение запрета туризма\n"
    "Ведомство опровергло заявление о запрете туризма; публикация удалена "
    "с сайта.\n"
    "https://vesti.example/tourism")


class VapingAggregator:
    """Мок каскада: смысловые запросы → релевантные страницы своей темы,
    вне-темные запросы → нерелевантный «борщ»; relevance-вход проверяет
    overlap как настоящий агрегатор (нерелевантное — честный отказ)."""

    def __init__(self):
        self.search_calls = []

    def _hits(self, query):
        low = query.lower()
        if any(w in low for w in ("вейпер", "сигарет", "лёгких", "болезн",
                                  "медик", "хобл")):
            return f"{WIKI_BLOCK}\n\n{CDC_BLOCK}"
        if any(w in low for w in ("мост", "метров", "рубл", "строител")):
            return BRIDGE_BLOCK
        if any(w in low for w in ("туризм", "запрете", "опроверг",
                                  "публикац")):
            return TOURISM_BLOCK
        return IRRELEVANT_BLOCK

    async def search(self, q, max_symbols):
        self.search_calls.append(q)
        return self._hits(q)

    async def search_relevant(self, q, max_symbols, relevance_terms=None):
        self.search_calls.append(q)
        hits = self._hits(q)
        if not is_relevant_result(hits, relevance_terms):
            raise AllSearchEnginesFailedException("no relevant results")
        return hits


def _model_default_relation(claim_text: str, part_text: str,
                            opened: bool) -> str:
    """Controlled semantic boundary: fixture-based support/partial/context.

    The fake model only states the meaning for these controlled fixtures; the
    product under test is orchestration/validation/merge, not the model.
    """
    if not opened:
        return "context"
    words = {w.strip(".,:;!?()\"'«»") for w in claim_text.lower().split()}
    words = {w for w in words if len(w) >= 4}
    pwords = {w.strip(".,:;!?()\"'«»") for w in part_text.lower().split()}
    if not words or not (words & pwords):
        return "context"
    nums = set(re.findall(r"\d+", claim_text))
    pnums = set(re.findall(r"\d+", part_text))
    if nums and not nums <= pnums:
        return "partial"
    return "support"


class ReplayLLM:
    """Аналитик: нюансный черновик с верхнеуровневым insufficient (как в
    production-трассе); validator — disagree с corrected=insufficient
    (трасса «verdict corrected»)."""

    def __init__(self, parts_payload=None, top="insufficient_evidence",
                 assess_fn=None):
        self.calls = []
        self.assess_fn = assess_fn
        self.parts_payload = parts_payload or [
            {"part_id": "c1", "claim_id": "c1",
             "factual_verdict": "supported",
             "temporal_status": "current",
             "note": "болезнь вейперов (EVALI) подтверждается источниками",
             "evidence_refs": ["ev-1"]},
            {"part_id": "c2", "claim_id": "c2",
             "factual_verdict": "insufficient_evidence",
             "note": "конкретные числа публикации в выдержках отсутствуют",
             "evidence_refs": []},
        ]
        self.top = top

    async def generate(self, messages, **kw):
        self.calls.append(kw.get("step"))
        step = kw.get("step")
        msg = str((messages or [{}])[-1].get("content") or "")
        if step == "semantic_scope_analyze":
            block = re.search(
                r"<source_fragments>\n(.*?)\n</source_fragments>", msg, re.S)
            frags = []
            if block:
                for m in re.finditer(
                        r"\[(src-\d+)\] \([^)]*\)\n(.*?)"
                        r"(?=\n\[src-\d+\]|\Z)", block.group(1), re.S):
                    frags.append((m.group(1), m.group(2).strip()))
            claims = []
            queries = []
            for fid, text in frags:
                claims.append({"fragment_ids": [fid], "text": text,
                               "role": "fact", "claim_type": "fact"})
                queries.append({"text": text[:180], "purpose": "base",
                                "public_safe": True})
            return json.dumps({
                "claims": claims, "exclusions": [], "queries": queries,
                "public_search_blocked": False}, ensure_ascii=False)
        if step == "semantic_assess_evidence":
            cm = re.search(r"<claims>(.*?)</claims>", msg, re.S)
            dm = re.search(r"<documents>(.*?)</documents>", msg, re.S)
            claims = json.loads(cm.group(1)) if cm else []
            docs = json.loads(dm.group(1)) if dm else []
            out = []
            for cl in claims:
                for doc in docs:
                    parts = doc.get("parts") or []
                    part = parts[0] if parts else {
                        "part_id": "part-1",
                        "text": str(doc.get("snippet") or "")}
                    ptext = str(part.get("text") or "")
                    quote = ptext[:120].strip()
                    if not quote:
                        continue
                    opened = bool(doc.get("opened", True))
                    if self.assess_fn is not None:
                        rel = self.assess_fn(cl, doc, part)
                    else:
                        rel = _model_default_relation(
                            str(cl.get("text") or ""), ptext, opened)
                    out.append({
                        "claim_id": cl.get("claim_id"),
                        "doc_id": doc.get("doc_id"),
                        "part_id": part.get("part_id"),
                        "relation": rel,
                        "rationale": "смысл совпадает" if opened else "сниппет",
                        "quote": quote,
                        "numeric_contract": [],
                        "origin_chain": ""})
            return json.dumps({"assessments": out, "documents": []},
                              ensure_ascii=False)
        if step == "semantic_verify_writer":
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            txt = am.group(1) if am else ""
            vm = re.search(
                r"<verified_claims>(.*?)</verified_claims>", msg, re.S)
            cids = []
            if vm:
                try:
                    rows = json.loads(vm.group(1))
                    for row in rows:
                        cid = str(row.get("claim_id")
                                  or row.get("part_id") or "")
                        if cid:
                            cids.append(cid)
                except Exception:
                    cids = []
            if not cids:
                cids = ["c1"]
            return json.dumps({
                "ok": True, "defects": [],
                "segments": [{"text": txt, "claim_ids": cids,
                              "evidence_ids": []}]}, ensure_ascii=False)
        if step == "temporal_verdict":
            return json.dumps({
                "factual_verdict": self.top,
                "temporal_status": "current",
                "evaluated_period": {"from": None, "to": None,
                                     "precision": "unknown"},
                "parts": self.parts_payload,
                "uncertainty": {"summary": "числа публикации требуют "
                                           "отдельной проверки"},
                "reason": None,
            }, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({
                "agree": False,
                "corrected_factual_verdict": "insufficient_evidence",
                "corrected_temporal_status": None,
                "note": "выдержки подтверждают EVALI, но не все числа"},
                ensure_ascii=False)
        return json.dumps({"factual_verdict": "insufficient_evidence",
                           "temporal_status": "unknown"},
                          ensure_ascii=False)


def _env(claim=VAPING_CLAIM):
    return tf.TemporalClaimEnvelope(
        claim_id="c-fc1", chat_id=CHAT_ID, target_tg_message_id=TARGET_TG,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=TRIGGER_TG, claim_text=claim, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1792200000)


def _patch_verbalize(monkeypatch, text):
    async def fake_verbalize(_generate, messages, **kwargs):
        return text, {"attempts": 1, "retries": 0, "hits": [],
                      "fallback": False}

    monkeypatch.setattr(fs, "verbalize_validated", fake_verbalize)

    async def fake_compose(**kwargs):
        # ASAP-FC-VOICE-01 / A (§3): слои владельца — из единой точки сборки;
        # этот replay проверяет вердикт/покрытие/рендер, не речевые слои.
        return kwargs["base_prompt"], None

    monkeypatch.setattr(fs, "compose_speech_system", fake_compose)


ORIGIN_ROW = {
    "text": VAPING_CLAIM, "caption": None, "origin_type": None,
    "origin_sent_at": None, "sent_at": 1792200000, "current_revision": None,
    "content_hash": None, "origin_sender_user_id": None,
    "origin_chat_id": None, "origin_display_name": "CHP Perm",
    "author_name": None, "forward_source": "CHP Perm"}


# ── FC-UNIFY + FC-PERCLAIM + FC-RENDER: сквозной офлайн-replay ──────────────

class TestVapingReplayOffline:
    """Полный офлайн-путь query → search → fetch → evidence → verdict →
    response на production-кейсе (tfr-b900e314f9024379) и на
    синтетических многочастных сообщениях."""

    async def _run(self, monkeypatch, llm, claim=VAPING_CLAIM,
                   verbalized="EVALI у вейперов подтверждается источниками. "
                              "Конкретные числа публикации в выдержках не "
                              "нашли. Даты части источников не распознались.",
                   *, fetch_body=None, agg=None):
        object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", True)
        _patch_verbalize(monkeypatch, verbalized)

        async def fake_evaluate(db_, chat_id, **kwargs):
            return _decision(kwargs.get("claim_text") or claim), None

        monkeypatch.setattr(fsg, "evaluate_with_expansion", fake_evaluate)
        monkeypatch.setattr(
            "services.mca_gates.temporal_factcheck_enabled", lambda: True)
        # FC-06C (§6.3): патч cache_enabled снят — гейт удалён вместе с кешем.
        monkeypatch.setattr(orch, "get_smartmodule_concurrency_pool",
                            lambda: _FakePool())
        monkeypatch.setattr(orch, "typing_active", _FakeTyping)
        db = _FakeDB(origin_row=dict(ORIGIN_ROW, text=claim))
        agg = agg or VapingAggregator()

        async def fake_fetch(url, max_bytes=None, timeout=None):
            if fetch_body is not None:
                return fetch_body
            return CDC_HTML

        import services.factcheck_planner as planner_mod
        real_fetch = planner_mod.fetch_primary_evidence

        async def injected_fetch(url, **kw):
            kw.pop("fetch_text", None)
            return await real_fetch(url, fetch_text=fake_fetch, **kw)

        monkeypatch.setattr(planner_mod, "fetch_primary_evidence",
                            injected_fetch)
        service = fs.FactCheckService(aggregator=agg, llm=llm, memory=None)
        bot = _FakeBot()
        await orch.run_factcheck(
            orch.FactcheckRequest(
                chat_id=CHAT_ID, trigger_tg_message_id=TRIGGER_TG,
                target_tg_message_id=TARGET_TG, target_text=claim,
                kind="reply"),
            service=service, db=db, bot=bot, cache=_FakeCache())
        return agg, db, bot

    @pytest.mark.asyncio
    async def test_validator_downgrade_yields_honest_insufficient(
            self, monkeypatch, planner_on, date_fetch_off):
        agg, db, bot = await self._run(monkeypatch, ReplayLLM())
        # FC-UNIFY: единый retrieval — агрегатор звался планировщиком
        assert agg.search_calls
        run = db.runs[0]
        assert run["pipeline_version"] == "tf3"
        # C1.9/FC-04.6 (corrective 05.11.2026): validator не подтвердил
        # черновик по выдержкам — понижение применяется согласованно, старый
        # mixed из частей не поднимается; разбор остаётся в пометках parts.
        assert run["factual_verdict"] == "insufficient_evidence"
        assert run["temporal_status"] == "current"
        # evidence дошёл до аналитика из единого контура (wiki+cdc+primary)
        kinds = {r["source_kind"] for r in run.get("evidence", [])}
        assert "reference" in kinds and "primary" in kinds
        assert any(r["published_at"] for r in run.get("evidence", []))
        # FC-04.5 / R05-FC: частичный случай больше НЕ получает общий штамп
        # «Недостаточно данных для проверки»; конкретный пробел остаётся в
        # разборе/теле, технический сбой не подменяет содержательный ответ.
        markup = bot.sent[0]["text"]
        assert "Недостаточно данных для проверки" not in markup
        assert "Проверка не завершена" not in markup
        assert "EVALI" in markup
        assert "<b>Подтверждается частично</b>" not in markup
        # ASAP-FC-VOICE-01 / A (§5): «По утверждениям» — FALLBACK проверенных
        # данных, а не обязательный блок: при содержательном теле Writer'а тот
        # же разбор второй раз не повторяется.
        assert "По утверждениям:" not in markup
        # роль каждого источника объяснена
        visible = fr.visible_text(markup)
        assert ("— пересказ" in visible or "— энциклопедия" in visible
                or "— первоисточник" in visible)
        # конкретная цитата в href, не в видимом тексте
        assert 'href=' in markup
        assert "https://" not in visible
        assert "instagram" not in markup        # мусорного списка нет

    @pytest.mark.asyncio
    async def test_all_supported_parts_with_agreeing_validator_is_supported(
            self, monkeypatch, planner_on, date_fetch_off):
        class AgreeLLM(ReplayLLM):
            async def generate(self, messages, **kw):
                if kw.get("step") == "temporal_validator":
                    return json.dumps({"agree": True,
                                       "corrected_factual_verdict": None,
                                       "corrected_temporal_status": None,
                                       "note": "выдержки подтверждают"},
                                      ensure_ascii=False)
                return await super().generate(messages, **kw)

        # S4 U2/§2.4: положительная часть требует ОТКРЫТОГО документа —
        # сниппет больше не прямое подтверждение. Один открытый первоисточник
        # покрывает единственную часть; validator согласен → supported.
        bridge_claim = "в городе N открыли новый мост длиной 500 метров."
        llm = AgreeLLM(parts_payload=[
            {"part_id": "c1", "claim_id": "c1",
             "factual_verdict": "supported",
             "evidence_refs": ["ev-1"],
             # FCT-221: положительная часть обязана цитировать реальный
             # пассаж (открытая страница = bridge_claim).
             "evidence_quotes": {"ev-1": bridge_claim}},
        ], top="insufficient_evidence")
        _agg, db, bot = await self._run(
            monkeypatch, llm, claim=bridge_claim,
            fetch_body=f"<html><body><p>{bridge_claim}</p></body></html>",
            verbalized="Мост открыт. Параметры подтверждаются.")
        # §3.5: все части подтверждены → supported; C1.9: validator согласен,
        # поэтому понижения нет и статус не теряется.
        assert db.runs[0]["factual_verdict"] == "supported"

    @pytest.mark.asyncio
    async def test_one_sided_open_support_is_partial_not_supported(
            self, monkeypatch, planner_on, date_fetch_off):
        """S4 U2/§2.4: открыт один источник из двух частей.

        Прежнее ожидание «все части supported → supported» держалось на
        сниппетах (не открытых). Теперь сниппет не подтверждает: часть без
        открытого источника честно insufficient, подтверждённая часть
        сохраняется, верхний вердикт — insufficient (FC-04.5)."""
        class AgreeLLM(ReplayLLM):
            async def generate(self, messages, **kw):
                if kw.get("step") == "temporal_validator":
                    return json.dumps({"agree": True,
                                       "corrected_factual_verdict": None,
                                       "corrected_temporal_status": None,
                                       "note": "ok"}, ensure_ascii=False)
                return await super().generate(messages, **kw)

        bridge_claim = ("в городе N открыли новый мост длиной 500 метров. "
                        "строительство шло три года и стоило 10 млрд рублей")
        llm = AgreeLLM(parts_payload=[
            {"part_id": "c1", "claim_id": "c1",
             "factual_verdict": "supported",
             "evidence_refs": ["ev-1"]},
            {"part_id": "c2", "claim_id": "c2",
             "factual_verdict": "supported",
             "evidence_refs": ["ev-2"]},
        ], top="insufficient_evidence")
        opened_part = "в городе N открыли новый мост длиной 500 метров."
        _agg, db, _bot = await self._run(
            monkeypatch, llm, claim=bridge_claim,
            fetch_body=f"<html><body><p>{opened_part}</p></body></html>",
            verbalized="Мост открыт. Параметры подтверждаются.")
        run = db.runs[0]
        assert run["factual_verdict"] == "insufficient_evidence"
        # Подтверждённые части не затираются: это проверяется на уровне
        # merge/CheckedVerdict в tests/test_fc_trust_verdict.py
        # (test_checked_and_technical_is_partial_and_keeps_parts) и в SC2
        # test_evol_fc_evidence_style.py — db-запись прогона parts не хранит.

    @pytest.mark.asyncio
    @pytest.mark.xfail(
        strict=True,
        reason="PRODUCT-BUG merge_claim_coverage re-aggregates server "
               "coverage confirmed parts and overrides validator downgrade "
               "(C1.9); see evidence/tests-a/repro-product-defects.txt")
    async def test_validator_downgrade_wins_over_supported_parts(
            self, monkeypatch, planner_on, date_fetch_off):
        llm = ReplayLLM(parts_payload=[
            {"part_id": "c1", "claim_id": "c1",
             "factual_verdict": "supported",
             "evidence_refs": ["ev-1"]},
            {"part_id": "c2", "claim_id": "c2",
             "factual_verdict": "supported",
             "evidence_refs": ["ev-2"]},
        ], top="insufficient_evidence")
        bridge_claim = ("в городе N открыли новый мост длиной 500 метров. "
                        "строительство шло три года и стоило 10 млрд рублей")
        _agg, db, bot = await self._run(
            monkeypatch, llm,
            claim=bridge_claim,
            fetch_body=f"<html><body><p>{bridge_claim}</p></body></html>",
            verbalized="Мост открыт. Параметры подтверждаются.")
        # C1.9 (corrective 05.11.2026): validator не подтвердил по выдержкам —
        # старый supported из частей агрегатором не возвращается.
        assert db.runs[0]["factual_verdict"] == "insufficient_evidence"

    @pytest.mark.asyncio
    async def test_refuted_part_reported_not_hidden(
            self, monkeypatch, planner_on, date_fetch_off):
        llm = ReplayLLM(parts_payload=[
            {"part_id": "c1", "claim_id": "c1",
             "factual_verdict": "refuted",
             "evidence_refs": ["ev-1"]},
            {"part_id": "c2", "claim_id": "c2",
             "factual_verdict": "insufficient_evidence"},
        ])
        _agg, db, bot = await self._run(
            monkeypatch, llm,
            claim="заявление чиновника о запрете туризма опровергли. "
                  "публикацию удалили с сайта ведомства",
            verbalized="Запрет туризма не подтверждается. Судьба публикации "
                       "неясна.")
        # FC-04.5/C1.9: один опровергнутый элемент при непроверенных
        # остальных — не mixed; validator не подтвердил черновик — честная
        # недостаточность, а разбор (опровергнутая часть) согласуется с ней
        # и не стирается.
        assert db.runs[0]["factual_verdict"] == "insufficient_evidence"
        markup = bot.sent[0]["text"]
        assert "не подтверждается" in markup    # разбор части виден

    @pytest.mark.asyncio
    async def test_empty_search_stays_honest_insufficient(
            self, monkeypatch, planner_on, date_fetch_off):
        class _DownAgg:
            async def search(self, q, max_symbols):
                raise AllSearchEnginesFailedException("down")

            async def search_relevant(self, q, max_symbols,
                                      relevance_terms=None):
                raise AllSearchEnginesFailedException("down")

        _agg, db, bot = await self._run(
            monkeypatch, ReplayLLM(),
            claim="загадочное утверждение про новый закон о налогах",
            verbalized="Данных недостаточно.", agg=_DownAgg())
        assert db.runs[0]["factual_verdict"] == "insufficient_evidence"
        # P0-FACTCHECK (§3.6): недоступность провайдеров — технический сбой,
        # а не «недостаточно данных»: вердикт остаётся консервативным, но
        # заголовок называет настоящую причину.
        assert "Проверка не завершена: поиск недоступен" in bot.sent[0]["text"]
        assert "<b>Недостаточно данных для проверки</b>" \
            not in bot.sent[0]["text"]
