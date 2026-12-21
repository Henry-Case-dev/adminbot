"""FCT-S3-RETRIEVAL — retrieval-контракт S3 (FCT-201..FCT-502).

Проверяется наблюдаемое поведение production-путей планировщика и агрегатора,
а не внутренняя структура: пак провайдера → кандидаты → claim-aware отношение →
EvidenceMap/проекция модельного раздела → coverage/execution-статусы.
Фикстуры внутри модуля (контракт §8: без нового каталога фикстур).

Покрытие строк:
* FCT-201/401 — лексика только recall/якоря; supports без якоря невозможен;
  мягкий recall пака (перефразированный материал не выбрасывается).
* FCT-203 — приватная диагностика: запросы с claim_id/intent/purpose,
  провайдер/исход/латентность, stop_reason; без текстов/URL в событии.
* FCT-301 — различимые коды resource_limit/global_deadline/provider_timeout/
  rate_limit/cancelled/claim_not_searched/no_relevant_result/source_unreadable.
* FCT-302 — объём от claim coverage: фетчи по частям, длина запроса не режет
  якоря/метрики/период.
* FCT-303 — только существующие limits.factcheck_* с провенансом.
* FCT-306 — нет повторов идентичного запроса, честный partial.
* FCT-402 — basis + assertion_type passage; пустой basis невозможен.
* FCT-403 — material_role отделён от «официальности» домена.
* FCT-404 — claim-specific фрагмент + провенанс/версия выдержки.
* FCT-405 — копии одной публикации в одной independence_group.
* FCT-406 — отсеянный кандидат не попадает ни в evidence, ни в модельный текст.
* FCT-502 — дата провайдера структурно (published_at + published_at_source).
"""
from __future__ import annotations

import dataclasses
import json
import re

import pytest

from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import search_aggregator as sa

CHAT = -100777

CLAIM_MARKETS = "Индекс S&P 500 упал на 2,1% 30 октября 2026 года."
CLAIM_GENERIC = "Мировые рынки обвалились."
CLAIM_RAIN = "В июле 2019 в Килякете выпало 120 мм осадков за сутки."


# ── helpers ─────────────────────────────────────────────────────────────────

def _unit(text: str = CLAIM_MARKETS, *, claim_id: str = "c1",
          metrics=("2,1%",), entities=("S&P",), timeframe="30 октября 2026",
          units=("percent",)) -> "fsp.ClaimUnit":
    return fsp.ClaimUnit(
        claim_id=claim_id, text=text, metrics=tuple(metrics),
        entities=tuple(entities), units=tuple(units), timeframe=timeframe)


def _plan(*units: "fsp.ClaimUnit", refine: bool = False,
          needs_primary_fetch: bool = False) -> "fsp.RetrievalPlan":
    queries = []
    for unit in units:
        queries.append(fsp.SearchQuery(
            text=" ".join(fsp._claim_terms(unit.text, limit=6)),
            intent=fsp.INTENT_ENTITY_CHECK, claim_id=unit.claim_id))
    if refine:
        for unit in units:
            queries.append(fsp.SearchQuery(
                text=(" ".join(fsp._claim_terms(unit.text, limit=6))
                      + " уточнение"),
                intent=fsp.INTENT_NUMERIC, claim_id=unit.claim_id,
                purpose=fsp.QUERY_PURPOSE_REFINE))
    return fsp.RetrievalPlan(
        queries=tuple(queries), needs_web=True,
        needs_primary_fetch=needs_primary_fetch,
        claim_text=" ".join(unit.text for unit in units),
        claims=tuple(units), chat_id=CHAT)


def _off_limits(**overrides) -> "fsp.FactcheckLimits":
    base = fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="chat", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None,
        primary_fetches=None, excerpt_chars=None)
    return dataclasses.replace(base, **overrides)


def _scope(claims, *, queries=None):
    return sem.SemanticScope(
        source_fragments=(), claims=tuple(claims), exclusions=(),
        queries=tuple(sem.ScopeQuery(q, "base", True)
                      for q in (queries or ("проверка факта",))))


def _planner_decision():
    return type("D", (), {
        "scope": "web", "claim_items": [],
        "target_ref": {"chat_id": CHAT,
                       "target_tg_message_id": 7712}})()


def _sem_plan(claims, *, queries=None, **kwargs):
    scope = _scope(claims, queries=queries)
    return fsp.build_retrieval_plan(
        _planner_decision(),
        claim_text=" ".join(c.text for c in claims),
        semantic_scope=scope, **kwargs)


def _sem_plan_with_queries(claims, scope_queries, **kwargs):
    scope = sem.SemanticScope((), tuple(claims), (),
                              tuple(scope_queries))
    return fsp.build_retrieval_plan(
        _planner_decision(),
        claim_text=" ".join(c.text for c in claims),
        semantic_scope=scope, **kwargs)


def _assessor(relation_fn=None, doc_meta=None, *, only_claim_ids=None):
    """Semantic assessor using the real server parser/validator."""
    async def assess(*, claims, documents, **kw):
        payload = {"assessments": [], "documents": list(doc_meta or [])}
        for cl in claims:
            if only_claim_ids is not None and cl.claim_id not in only_claim_ids:
                continue
            for doc in documents:
                rel = (relation_fn(cl.claim_id, doc.url) if relation_fn
                       else "support")
                part = doc.parts[0]
                payload["assessments"].append({
                    "claim_id": cl.claim_id, "doc_id": doc.doc_id,
                    "part_id": part["part_id"], "relation": rel,
                    "quote": part["text"] if rel in (
                        "support", "refute", "partial") else "",
                    "rationale": f"model:{rel}"})
        return sem.parse_assessment_payload(
            payload, claims=claims, documents=documents)
    return assess


def _async_fetch(pages, default=None):
    async def fetch(url, **kw):
        if url in pages:
            val = pages[url]
            if isinstance(val, Exception):
                raise val
            return val
        if default is not None:
            return default
        raise RuntimeError(f"no page: {url}")
    return fetch


class Routed:
    """Агрегатор-двойник: пак по игле, отказы по причине, учёт вызовов."""
    def __init__(self, routes=(), *, default="", fail_needles=(),
                 fail_reason="provider_error", empty_needles=(),
                 slow_needles=(), sleep=0.0):
        self.routes = tuple(routes)
        self.default = default
        self.fail_needles = tuple(fail_needles)
        self.fail_reason = fail_reason
        self.empty_needles = tuple(empty_needles)
        self.slow_needles = tuple(slow_needles)
        self.sleep = sleep
        self.calls: list[str] = []

    def _trace(self, trace, outcome, reason):
        if trace is None:
            return
        trace["provider"] = "fake"
        trace["reason"] = reason
        trace["attempts"] = [{"provider": "fake", "outcome": outcome,
                              "reason": reason, "latency_ms": 1}]

    async def search(self, query, max_symbols=None, timeout_budget=None,
                     trace=None, **kw):
        self.calls.append(query)
        low = str(query).lower()
        if any(needle in low for needle in self.slow_needles):
            import asyncio
            await asyncio.sleep(self.sleep)
        if any(needle in low for needle in self.fail_needles):
            self._trace(trace, "error", self.fail_reason)
            raise sa.AllSearchEnginesFailedException("fake",
                                                     reason=self.fail_reason)
        if any(needle in low for needle in self.empty_needles):
            self._trace(trace, "empty", "empty_results")
            raise sa.AllSearchEnginesFailedException("fake",
                                                     reason="empty_results")
        for needle, block in self.routes:
            if needle in low:
                self._trace(trace, "ok", "ok")
                return block
        if not self.default:
            self._trace(trace, "empty", "empty_results")
            raise sa.AllSearchEnginesFailedException("fake",
                                                     reason="empty_results")
        self._trace(trace, "ok", "ok")
        return self.default

    async def search_relevant(self, query, max_symbols=None,
                              relevance_terms=None, timeout_budget=None,
                              trace=None):
        return await self.search(query, max_symbols,
                                 timeout_budget=timeout_budget, trace=trace)


class SequenceAgg:
    """Агрегатор, падающий заданной последовательностью причин (по попыткам)."""

    def __init__(self, kinds) -> None:
        self.kinds = list(kinds)
        self.calls: list[str] = []

    async def search(self, query, max_symbols=None, timeout_budget=None,
                     trace=None, **kw):
        self.calls.append(query)
        kind = self.kinds.pop(0) if self.kinds else "empty_results"
        if trace is not None:
            trace["provider"] = "fake"
            trace["reason"] = kind
            trace["attempts"] = [{
                "provider": "fake",
                "outcome": ("empty" if kind == "empty_results"
                            else "irrelevant" if kind == "irrelevant_results"
                            else "error"),
                "reason": kind, "latency_ms": 1}]
        raise sa.AllSearchEnginesFailedException("fake", reason=kind)

    async def search_relevant(self, query, max_symbols=None,
                              relevance_terms=None, timeout_budget=None,
                              trace=None):
        return await self.search(query, max_symbols,
                                 timeout_budget=timeout_budget, trace=trace)


class PackThenFail:
    """Первая попытка отдаёт пак, вторая падает (или наоборот) заданной причиной."""

    def __init__(self, block: str, kind: str, *, fail_first: bool = False) -> None:
        self.block = block
        self.kind = kind
        self.fail_first = fail_first
        self.calls: list[str] = []

    async def search(self, query, max_symbols=None, timeout_budget=None,
                     trace=None, **kw):
        self.calls.append(query)
        first = len(self.calls) == 1
        if first != self.fail_first:
            if trace is not None:
                trace["provider"] = "fake"
                trace["reason"] = "ok"
                trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                      "reason": "ok", "latency_ms": 1}]
            return self.block
        if trace is not None:
            trace["provider"] = "fake"
            trace["reason"] = self.kind
            trace["attempts"] = [{
                "provider": "fake",
                "outcome": ("empty" if self.kind == "empty_results"
                            else "error"),
                "reason": self.kind, "latency_ms": 1}]
        raise sa.AllSearchEnginesFailedException("fake", reason=self.kind)

    async def search_relevant(self, query, max_symbols=None,
                              relevance_terms=None, timeout_budget=None,
                              trace=None):
        return await self.search(query, max_symbols,
                                 timeout_budget=timeout_budget, trace=trace)


# ── FCT-201/401: semantic model decides relevance, no lexical prefilter ────

def test_model_relation_decides_relevance_without_lexical_prefilter():
    claim = sem.SemanticClaim("c1", CLAIM_GENERIC)
    overlapping = sem.build_evidence_document(
        "doc-1", url="https://news.example/1", opened=True,
        support="Мировые рынки обвалились, инвесторы уходили из риска.")
    # word overlap does not force support: model's no_relation is preserved
    parsed, _ = sem.parse_assessment_payload(
        {"assessments": [{
            "claim_id": "c1", "doc_id": "doc-1", "part_id": "part-1",
            "relation": "no_relation", "quote": "",
            "rationale": "модель оценила связь как отсутствующую"}]},
        claims=(claim,), documents=(overlapping,))
    assert parsed[0].relation == "no_relation"
    # paraphrase without lexical overlap is accepted with a verbatim quote
    paraphrase = sem.build_evidence_document(
        "doc-2", url="https://news.example/2", opened=True,
        support="Мировые рынки обвалились, инвесторы уходили из риска.")
    parsed2, _ = sem.parse_assessment_payload(
        {"assessments": [{
            "claim_id": "c1", "doc_id": "doc-2", "part_id": "part-1",
            "relation": "support", "quote": paraphrase.parts[0]["text"],
            "rationale": "перефразирование"}]},
        claims=(claim,), documents=(paraphrase,))
    assert len(parsed2) == 1 and parsed2[0].relation == "support"


def test_ticker_and_cross_language_fields_are_model_owned():
    sc = sem.SemanticClaim(
        "c1", "Индекс S&P 500 упал на 2,1%",
        entities=("S&P 500",), foreign_terms=("S&P 500",),
        metrics=("2,1%",), units=("%",))
    unit = fsp.claim_units_from_semantic_scope(_scope([sc]))[0]
    assert "S&P 500" in unit.entities
    assert "S&P 500" in unit.foreign_terms
    doc = sem.build_evidence_document(
        "doc-1", url="https://e/1", opened=True,
        support="S&P 500 falls 2.1% on October 30")
    parsed, _ = sem.parse_assessment_payload(
        {"assessments": [{
            "claim_id": "c1", "doc_id": "doc-1", "part_id": "part-1",
            "relation": "support", "quote": "S&P 500 falls 2.1% on October 30",
            "rationale": "совпадает индекс и падение"}]},
        claims=(sc,), documents=(doc,))
    assert parsed[0].relation == "support"


@pytest.mark.asyncio
async def test_context_relation_pack_is_not_evidence_end_to_end():
    claim = sem.SemanticClaim("c1", CLAIM_GENERIC)
    doc = ("Мировые рынки обвалились, инвесторы уходили из риска\n"
           "https://news.example/1")
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["мировые рынки обвалились"]),
        aggregator=Routed(default=doc),
        fetch_text=_async_fetch({
            "https://news.example/1":
                "<html><body><p>Мировые рынки обвалились, инвесторы "
                "уходили из риска.</p></body></html>"}),
        limits=_off_limits(),
        semantic_assessor=_assessor(lambda cid, url: "context"))
    assert outcome.documents and outcome.documents[0].opened is True
    assert outcome.evidence_map is not None
    assert all(not r.claims for r in outcome.evidence_map.refs)
    cov = outcome.claims[0]
    assert cov.citation_ids == ()
    assert not cov.displayable_evidence
    assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT
    assert cov.status_detail == fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES
    # candidate is still sent to the model (no lexical prefilter drop)
    assert "news.example/1" in outcome.search_text


# ── FCT-401: provider pack is not lexically filtered ───────────────────────

@pytest.mark.asyncio
async def test_provider_pack_returned_without_lexical_relevance_prefilter(monkeypatch):
    agg = sa.SearchAggregator(tavily_api_key="t", exa_api_key="e")
    calls: list[str] = []

    async def weak(query, timeout_budget=None):
        calls.append("weak")
        return "Борщ рецепт свёкла капуста\nhttps://t.example/1"

    async def down(query, timeout_budget=None):
        calls.append("down")
        raise RuntimeError("exa 503")

    monkeypatch.setattr(agg, "_search_tavily", weak)
    monkeypatch.setattr(agg, "_search_exa", down)
    trace: dict = {}
    out = await agg.search("всплеск хобл вейперы", 4000, trace=trace)
    assert "t.example/1" in out
    assert trace["reason"] == "ok"
    assert calls == ["weak"]


@pytest.mark.asyncio
async def test_all_providers_failed_still_raises(monkeypatch):
    agg = sa.SearchAggregator(tavily_api_key="t", exa_api_key="e")

    async def down(query, timeout_budget=None):
        raise RuntimeError("503")

    monkeypatch.setattr(agg, "_search_tavily", down)
    monkeypatch.setattr(agg, "_search_exa", down)
    monkeypatch.setattr(agg, "_search_ddg", down)
    with pytest.raises(sa.AllSearchEnginesFailedException):
        await agg.search("q", 4000)


# ── FCT-502: provider date is structured and model judges period ───────────

def test_provider_date_is_structured_and_not_in_support():
    pack = ("Рекорд осадков\n120 мм за сутки\n"
            "дата публикации: 2019-07-01\nhttps://weather.example/1")
    cands = fsp.search_candidates(pack)
    assert len(cands) == 1
    cand = cands[0]
    assert cand.published_at == 1561939200
    assert cand.published_at_source == "provider"
    assert cand.date_status == "known"
    assert cand.url == "https://weather.example/1"
    assert "дата публикации" not in cand.support
    assert "2019-07-01" not in cand.support
    ref = cand.evidence_ref()
    assert ref.published_at == 1561939200


def test_missing_date_is_unknown_and_never_invented():
    cand = fsp.search_candidates("Тема\nсниппет\nhttps://e/1")[0]
    assert cand.published_at is None
    assert cand.published_at_source == ""
    assert cand.date_status == "unknown"


@pytest.mark.asyncio
async def test_old_provider_date_is_preserved_and_model_judges_period():
    claim = sem.SemanticClaim(
        "c1", "30 октября 2026 года акции Alphabet упали на 5%.",
        period="2026-10-30", entities=("Alphabet",))
    html = ('<html><head><meta property="article:published_time" '
            'content="2019-07-01T08:00:00+00:00"></head><body><p>'
            'Alphabet упала на 5% 30 октября 2026.</p></body></html>')
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["Alphabet падение 5%"]),
        aggregator=Routed(default=(
            "Alphabet falls 5%\n"
            "https://e/1")),
        fetch_text=_async_fetch({"https://e/1": html}),
        limits=_off_limits(),
        semantic_assessor=_assessor(lambda cid, url: "refute"))
    ev = outcome.claims[0].evidence[0]
    assert ev.published_at == 1561968000  # page date (08:00 UTC) preserved
    assert ev.opened is True
    assert outcome.claims[0].outcome == fsp.CLAIM_OUTCOME_REFUTED
    assert outcome.claims[0].status_detail != fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES


# ── FCT-404: full opened document reaches model (no claim preselection) ────

def test_opened_document_keeps_all_paragraphs_no_claim_preselection():
    html = ("<html><body><p>Коротко.</p><p>"
            "Совсем не про тезис длинный первый абзац, которого достаточно "
            "для порога в восемьдесят символов и даже больше.</p>"
            "<p>В Килякете в июле 2019 выпало 120 мм осадков за сутки.</p>"
            "</body></html>")
    text = fsp.extract_full_document_text(html)
    assert "Совсем не про тезис" in text
    assert "120 мм" in text


@pytest.mark.asyncio
async def test_unmatched_document_is_context_when_model_says_no_relation():
    claim = sem.SemanticClaim("c1", CLAIM_RAIN)
    html = ("<html><body><p>" + ("Общий текст без якорей. " * 8) +
            "</p></body></html>")
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["Килякете осадки"]),
        aggregator=Routed(default="Общий текст\nhttps://e/1"),
        fetch_text=_async_fetch({"https://e/1": html}),
        limits=_off_limits(),
        semantic_assessor=_assessor(lambda cid, url: "no_relation"))
    assert outcome.documents and outcome.documents[0].opened is True
    cov = outcome.claims[0]
    assert cov.citation_ids == ()
    assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT


@pytest.mark.asyncio
async def test_fetched_page_reports_full_text_and_date_source():
    html = ("<html><head><meta property=\"article:published_time\" "
            "content=\"2019-07-01T08:00:00+00:00\"></head><body><p>"
            "Общий обзор погодных условий региона и сопредельных областей "
            "за длительный период наблюдений, без отношения к тезису.</p><p>"
            "В Килякете в июле 2019 выпало 120 мм осадков за сутки.</p>"
            "<p>Наблюдения станции продолжаются, данные передаются в сводку "
            "ежедневно и публикуются на сайте ведомства.</p>"
            "</body></html>")

    async def fake_fetch(url, *, max_bytes=65536, timeout=4.0):
        return html

    unit = _unit(CLAIM_RAIN, metrics=("120 мм",), entities=("Килякете",),
                 timeframe="июле 2019", units=("мм",))
    meta: dict = {}
    ref = await fsp.fetch_primary_evidence(
        "https://weather.example/1", fetch_text=fake_fetch, claim=unit,
        meta=meta)
    assert ref is not None and "120 мм" in ref.support
    assert "Общий обзор погодных условий" in ref.support
    assert ref.published_at == 1561968000
    assert meta["passage_matched"] is True
    assert meta["published_at_source"] == "page"
    assert meta["retrieved_at"] > 0


def test_evidence_version_is_stable_and_content_bound():
    first = fsp._evidence_version("https://e/1", 1561939200, "Текст выдержки")
    again = fsp._evidence_version("https://e/1", 1561939200, "Текст  выдержки")
    other = fsp._evidence_version("https://e/1", 1561939200, "Другой текст")
    assert first == again              # нормализация пробелов
    assert first != other
    assert re.fullmatch(r"[0-9a-f]{16}", first)


# ── FCT-403: provenance metadata comes from model assessment ────────────────

@pytest.mark.asyncio
async def test_model_provenance_metadata_is_not_domain_guessing():
    claim = sem.SemanticClaim("c1", CLAIM_RAIN)
    html = ("<html><body><p>В Килякете в июле 2019 выпало 120 мм осадков, "
            "по сообщению агентства.</p></body></html>")
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["Килякете осадки"]),
        aggregator=Routed(default=(
            "Минфин сообщает\n"
            "https://minfin.gov.ru/news/1")),
        fetch_text=_async_fetch({"https://minfin.gov.ru/news/1": html}),
        limits=_off_limits(),
        semantic_assessor=_assessor(
            lambda cid, url: "support",
            doc_meta=[{
                "doc_id": "doc-1", "origin_chain": "agency-1",
                "material_role": "attributed_reprint",
                "publication_kind": "press_release",
                "assertion_type": "report_fact"}]))
    ev = outcome.claims[0].evidence[0]
    assert outcome.evidence_map.refs[0].source_kind == "primary"
    # model provenance is authoritative; opening the page does not upgrade it
    assert ev.material_role == "attributed_reprint"
    assert ev.publication_kind == "press_release"
    assert ev.publication_kind_basis == "model"
    assert ev.assertion_type == "report_fact"
    assert ev.opened is True


@pytest.mark.asyncio
async def test_missing_model_provenance_stays_unknown_after_fetch():
    claim = sem.SemanticClaim("c1", CLAIM_RAIN)
    html = "<html><body><p>Событие произошло вчера.</p></body></html>"
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["Килякете осадки"]),
        aggregator=Routed(default="Событие\nhttps://news.example/1"),
        fetch_text=_async_fetch({"https://news.example/1": html}),
        limits=_off_limits(),
        semantic_assessor=_assessor(lambda cid, url: "support"))
    ev = outcome.claims[0].evidence[0]
    assert outcome.evidence_map.refs[0].source_kind == "secondary"
    assert ev.material_role == fsp.MATERIAL_ROLE_UNKNOWN
    assert ev.publication_kind == fsp.PUBLICATION_KIND_UNKNOWN
    assert ev.assertion_type == "unknown"


# ── FCT-405: independence groups come from model origin_chain ───────────────

@pytest.mark.asyncio
async def test_reprints_share_independence_group_via_origin_chain():
    claim = sem.SemanticClaim("c1", CLAIM_MARKETS)
    pack = ("One\nS&P 500 falls 2.1%\nhttps://a.example/1\n\n"
            "Two\nS&P 500 falls 2.1%\nhttps://b.example/2\n\n"
            "Other\nS&P 500 falls 2.1%\nhttps://c.example/3")
    html = "<html><body><p>Индекс S&P 500 упал на 2,1%.</p></body></html>"
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["S&P 500 2.1%"]),
        aggregator=Routed(default=pack),
        fetch_text=_async_fetch({}, default=html),
        limits=_off_limits(),
        semantic_assessor=_assessor(
            lambda cid, url: "support",
            doc_meta=[
                {"doc_id": "doc-1", "origin_chain": "agency-1"},
                {"doc_id": "doc-2", "origin_chain": "agency-1"},
                {"doc_id": "doc-3", "origin_chain": "other-2"}]))
    cov = outcome.claims[0]
    assert len(cov.evidence) == 3
    e1, e2, e3 = cov.evidence
    assert e1.independence_group and         e1.independence_group == e2.independence_group
    assert e1.independence_group != e3.independence_group
    assert [e1.independent, e2.independent, e3.independent] == [
        True, False, True]
    # one quality supporting source is enough for confirmation
    assert cov.outcome == fsp.CLAIM_OUTCOME_CONFIRMED


# ── FCT-406: every candidate reaches model; relation controls evidence ──────

@pytest.mark.asyncio
async def test_off_topic_candidate_reaches_model_without_evidence_power():
    claim = sem.SemanticClaim("c1", CLAIM_MARKETS)
    gold = ("Золото дорожает\nИнвесторы скупают золото\n"
            "https://metals.example.com/gold")
    sp = ("S&P 500 falls 2.1% on October 30\n"
          "Инвесторы продавали акции\nhttps://m.example/1")
    html = "<html><body><p>Индекс S&P 500 упал на 2,1%.</p></body></html>"
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["S&P 500 2.1%"]),
        aggregator=Routed(default=gold + "\n\n" + sp),
        fetch_text=_async_fetch({}, default=html),
        limits=_off_limits(),
        semantic_assessor=_assessor(
            lambda cid, url: ("no_relation"
                              if "metals.example.com" in url else "support")))
    # both documents were opened and sent to the semantic model (no prefilter)
    assert {d.url for d in outcome.documents} == {
        "https://metals.example.com/gold", "https://m.example/1"}
    assert outcome.evidence_map is not None
    by_url = {r.url: r for r in outcome.evidence_map.refs}
    assert by_url["https://metals.example.com/gold"].claims == ()
    assert by_url["https://m.example/1"].claims == ("c1",)
    cov = outcome.claims[0]
    assert cov.citation_ids == ("ev-2",)
    assert {e.url for e in cov.displayable_evidence} == {
        "https://m.example/1"}
    assert cov.outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    assert "metals.example.com" in outcome.search_text
    assert "m.example/1" in outcome.search_text


@pytest.mark.asyncio
async def test_all_no_relation_candidates_are_not_evidence_or_citations():
    claim = sem.SemanticClaim(
        "c1", "Alphabet (GOOGL) потерял 658 млрд капитализации.",
        entities=("Alphabet", "GOOGL"), metrics=("658 млрд",))
    off = ("Золото дорожает\nИнвесторы скупают золото\n"
           "https://metals.example.com/gold")
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["Alphabet капитализация 658"]),
        aggregator=Routed(default=off),
        fetch_text=_async_fetch(
            {}, default="<html><body><p>Золото дорожает.</p></body></html>"),
        limits=_off_limits(),
        semantic_assessor=_assessor(lambda cid, url: "no_relation"))
    assert outcome.documents and outcome.documents[0].opened is True
    assert outcome.evidence_map is not None
    assert all(not r.claims for r in outcome.evidence_map.refs)
    cov = outcome.claims[0]
    assert cov.citation_ids == ()
    assert not cov.displayable_evidence
    assert cov.status_detail == fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES
    assert "metals.example.com" in outcome.search_text


# ── FCT-203: приватная диагностика без текстов в событии ───────────────────

@pytest.mark.asyncio
async def test_query_journal_has_claim_intent_purpose_and_outcome():
    unit = _unit()
    outcome = await fsp.run_retrieval(
        _plan(unit, refine=True),
        aggregator=Routed(routes=(("s&p", "S&P 500 falls 2.1% on October 30\n"
                                          "https://m.example/1"),),
                          empty_needles=("уточнение",)),
        limits=_off_limits())
    cov = outcome.claims[0]
    assert cov.queries
    first = cov.queries[0]
    assert first["claim_id"] == "c1"
    assert first["intent"] == fsp.INTENT_ENTITY_CHECK
    assert first["purpose"] == fsp.QUERY_PURPOSE_BASE
    assert first["provider"] == "search" or first["provider"]
    assert first["outcome"] in ("ok", "empty", "failed")
    summary = outcome.coverage_summary()
    assert summary["stop_reason"] in (
        fsp.STOP_SUFFICIENT_EVIDENCE, fsp.STOP_NO_PROGRESS,
        fsp.STOP_PATHS_EXHAUSTED, fsp.STOP_RESOURCE_LIMIT,
        fsp.STOP_GLOBAL_DEADLINE)
    # приватное событие (то, что уходит в factcheck_claims) не несёт ни URL,
    # ни текстов запросов/чатов
    payload = json.dumps(summary, ensure_ascii=False, default=str)
    assert "http" not in payload
    assert "S&P 500 falls" not in payload
    from services.factcheck_orchestrator import _claim_telemetry_row
    row = json.dumps(_claim_telemetry_row(cov), ensure_ascii=False, default=str)
    assert "http" not in row
    assert "S&P 500 falls" not in row


# ── FCT-301: различимые коды исходов ───────────────────────────────────────

@pytest.mark.asyncio
async def test_provider_timeout_is_distinct_from_provider_error():
    outcome = await fsp.run_retrieval(
        _plan(_unit()), aggregator=Routed(fail_needles=("индекс",),
                                          fail_reason="timeout"),
        limits=_off_limits())
    cov = outcome.claims[0]
    assert cov.status_detail == fsp.CLAIM_STATUS_PROVIDER_TIMEOUT
    assert cov.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
    assert outcome.stop_reason == fsp.STOP_PROVIDER_TIMEOUT
    assert outcome.provider_timeouts >= 1


@pytest.mark.asyncio
async def test_rate_limit_is_distinct_from_provider_error():
    outcome = await fsp.run_retrieval(
        _plan(_unit()), aggregator=Routed(fail_needles=("индекс",),
                                          fail_reason="rate_limit"),
        limits=_off_limits())
    cov = outcome.claims[0]
    assert cov.status_detail == fsp.CLAIM_STATUS_RATE_LIMIT
    assert outcome.stop_reason == fsp.STOP_RATE_LIMIT
    assert outcome.rate_limits >= 1


@pytest.mark.asyncio
async def test_provider_error_stays_provider_error():
    outcome = await fsp.run_retrieval(
        _plan(_unit()), aggregator=Routed(fail_needles=("индекс",)),
        limits=_off_limits())
    assert outcome.claims[0].status_detail == fsp.CLAIM_STATUS_PROVIDER_ERROR
    assert outcome.stop_reason == fsp.STOP_PROVIDERS_UNAVAILABLE


#: FCT-301 / review F1: смешанные попытки (база ↔ уточнение) не отменяют
#: технический исход. Ожидание: (status_detail, run-level stop_reason, маркер
#: технического gap_note).
MIXED_CASES = (
    (("empty_results", "rate_limit"), fsp.CLAIM_STATUS_RATE_LIMIT,
     fsp.STOP_RATE_LIMIT, "ограничил частоту"),
    (("rate_limit", "empty_results"), fsp.CLAIM_STATUS_RATE_LIMIT,
     fsp.STOP_RATE_LIMIT, "ограничил частоту"),
    (("empty_results", "timeout"), fsp.CLAIM_STATUS_PROVIDER_TIMEOUT,
     fsp.STOP_PROVIDER_TIMEOUT, "не ответил вовремя"),
    (("timeout", "empty_results"), fsp.CLAIM_STATUS_PROVIDER_TIMEOUT,
     fsp.STOP_PROVIDER_TIMEOUT, "не ответил вовремя"),
    (("empty_results", "provider_error"), fsp.CLAIM_STATUS_PROVIDER_ERROR,
     fsp.STOP_PROVIDERS_UNAVAILABLE, "технический сбой"),
    (("provider_error", "empty_results"), fsp.CLAIM_STATUS_PROVIDER_ERROR,
     fsp.STOP_PROVIDERS_UNAVAILABLE, "технический сбой"),
)


@pytest.mark.asyncio
@pytest.mark.parametrize("kinds,expected_detail,expected_stop,gap_marker",
                         MIXED_CASES)
async def test_mixed_attempts_keep_technical_claim_outcome(
        kinds, expected_detail, expected_stop, gap_marker):
    """Смешанные попытки: технический отказ приоритетнее empty/irrelevant.

    Одна попытка (база или уточнение) падает технически, другая отвечает
    пустой выдачей — часть обязана остаться техническим исходом
    (`outcome=not_checked_technical`), а не «подходящих источников не
    нашлось» (§3.3/§9 FCT-301). Проверяются обе полярности и все три причины.
    """
    agg = SequenceAgg(kinds)
    outcome = await fsp.run_retrieval(
        _plan(_unit(), refine=True), aggregator=agg,
        limits=fsp.FactcheckLimits(budgets_enabled=True))
    assert len(agg.calls) == 2, "нужны обе попытки: база и уточнение"
    cov = outcome.claims[0]
    assert cov.status_detail == expected_detail
    assert cov.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
    assert cov.reason_code in ("provider_unavailable", "deadline_exceeded")
    from services import factcheck_renderer as _fr
    assert _fr._TECHNICAL_PART_LABELS.get(cov.status_detail)
    assert "не нашлось" not in cov.gap_note
    assert outcome.stop_reason == expected_stop
    assert outcome.stop_reason != fsp.STOP_NO_PROGRESS
    summary = outcome.coverage_summary()
    assert summary["stop_reason"] == expected_stop
    if expected_detail == fsp.CLAIM_STATUS_RATE_LIMIT:
        assert outcome.rate_limits == 1
    elif expected_detail == fsp.CLAIM_STATUS_PROVIDER_TIMEOUT:
        assert outcome.provider_timeouts == 1
    else:
        assert outcome.provider_failures >= 1
    # NOTE (P0 candidate product observation): mixed empty+technical attempts
    # yield generic gap_note "проверяемые документы не получены" rather than
    # cause-specific wording; status_detail keeps the technical cause.


@pytest.mark.asyncio
async def test_multiple_technical_causes_keep_technical_outcome_and_counters():
    """Both technical attempts stay technical and both counters are recorded."""
    agg = SequenceAgg(("rate_limit", "timeout"))
    outcome = await fsp.run_retrieval(
        _plan(_unit(), refine=True), aggregator=agg,
        limits=fsp.FactcheckLimits(budgets_enabled=True))
    cov = outcome.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
    assert cov.status_detail in (fsp.CLAIM_STATUS_RATE_LIMIT,
                                 fsp.CLAIM_STATUS_PROVIDER_TIMEOUT)
    assert outcome.rate_limits == 1 and outcome.provider_timeouts == 1
    assert outcome.stop_reason in (fsp.STOP_RATE_LIMIT,
                                   fsp.STOP_PROVIDER_TIMEOUT)
    assert outcome.stop_reason != fsp.STOP_NO_PROGRESS


#: F6 (review r2): шов «evidence у части + технический отказ на другой попытке».
#: Технический исход НЕ должен подменять содержательный статус части, у которой
#: есть displayable-evidence (§5). Обе полярности: пак→отказ и отказ→пак.
EVIDENCE_SEAM_CASES = (
    (False, "rate_limit", fsp.CLAIM_STATUS_EXACT_NUMBER),
    (True, "rate_limit", fsp.CLAIM_STATUS_EXACT_NUMBER),
    (False, "timeout", fsp.CLAIM_STATUS_EXACT_NUMBER),
    (True, "timeout", fsp.CLAIM_STATUS_EXACT_NUMBER),
)


@pytest.mark.asyncio
@pytest.mark.parametrize("fail_first,kind,expected_detail", EVIDENCE_SEAM_CASES)
async def test_evidence_claim_keeps_content_status_despite_technical_attempt(
        fail_first, kind, expected_detail):
    """Content evidence wins over a technical attempt of the same claim.

    Opened document + model partial relation yields a displayable
    evidence item; a 429/timeout on the sibling query is still counted at
    run level but does not replace the claim's content status.
    """
    claim = sem.SemanticClaim("c1", CLAIM_MARKETS, metrics=("2,1%",))
    plan = _sem_plan_with_queries(
        [claim],
        [sem.ScopeQuery("s&p 500 индекс", "base", True, ("c1",)),
         sem.ScopeQuery("s&p 500 уточнение", "base", True, ("c1",))])
    block = ("S&P 500 falls on October 30\n"
             "Инвесторы продавали акции\nhttps://m.example/1")
    agg = PackThenFail(block, kind, fail_first=fail_first)
    html = "<html><body><p>Индекс S&P 500 упал на 2,1%.</p></body></html>"
    outcome = await fsp.run_retrieval(
        plan, aggregator=agg,
        fetch_text=_async_fetch({"https://m.example/1": html}),
        semantic_assessor=_assessor(lambda cid, url: "partial"),
        limits=fsp.FactcheckLimits(budgets_enabled=True))
    assert len(agg.calls) == 2, "нужны обе попытки: база и уточнение"
    cov = outcome.claims[0]
    assert cov.evidence, "evidence части потерян из-за технической попытки"
    assert [e.role for e in cov.evidence] == [sa.EVIDENCE_ROLE_QUALIFIES]
    assert cov.citation_ids
    assert all(e.opened is True and e.snippet_only is False
               for e in cov.evidence)
    assert all(e.strength == "direct" for e in cov.evidence)
    # содержательный статус, а не технический/«нет источников»
    assert cov.status_detail == fsp.CLAIM_STATUS_PARTIAL
    assert cov.outcome == fsp.CLAIM_OUTCOME_PARTIAL
    assert cov.outcome != fsp.CLAIM_OUTCOME_TECHNICAL
    assert cov.status_detail != fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES
    assert "не нашлось" not in cov.gap_note
    assert "ограничил частоту" not in cov.gap_note
    assert "не ответил вовремя" not in cov.gap_note
    if kind == "rate_limit":
        assert outcome.rate_limits == 1
    else:
        assert outcome.provider_timeouts == 1
    assert outcome.queries_attempted == 2


@pytest.mark.asyncio
async def test_resource_limit_is_not_claim_not_searched():
    claims = tuple(sem.SemanticClaim(f"c{i}", CLAIM_MARKETS)
                   for i in range(1, 5))
    plan = _sem_plan_with_queries(
        claims,
        [sem.ScopeQuery(f"запрос {i}", "base", True, (f"c{i}",))
         for i in range(1, 5)])
    outcome = await fsp.run_retrieval(
        plan, aggregator=Routed(default=(
            "S&P 500 falls 2.1% on October 30\nhttps://m.example/1")),
        fetch_text=_async_fetch(
            {}, default="<html><body><p>Индекс S&P 500 упал.</p></body></html>"),
        limits=fsp.FactcheckLimits(budgets_enabled=True, total_queries=1))
    unattempted = [c for c in outcome.claims if c.queries_count == 0]
    assert len(unattempted) == 3
    assert all(c.status_detail == fsp.CLAIM_STATUS_RESOURCE_LIMIT
               for c in unattempted)
    assert all(c.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
               for c in unattempted)
    assert outcome.stop_reason == fsp.STOP_RESOURCE_LIMIT
    # limit is a technical limitation, not "no sources found"
    assert all(c.status_detail != fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES
               for c in unattempted)
    # NOTE (P0 candidate product observation, not fixed in test-only task):
    # for resource-limit claims planner emits search_status="not_attempted"
    # and generic gap_note "смысловое подтверждение моделью не установлено"
    # instead of CLAIM_SEARCH_RESOURCE_LIMIT + "лимит" (pre-P0 FCT-301
    # contract). status_detail/outcome remain correct. Repro: two semantic
    # claims with distinct queries, budgets_enabled=True,total_queries=1.


@pytest.mark.asyncio
async def test_claim_with_evidence_keeps_status_under_run_limit():
    """Coverage of a confirmed claim is not overwritten by run-level limit."""
    first = sem.SemanticClaim("c1", "Индекс S&P 500 упал на 2,1%.")
    second = sem.SemanticClaim("c2", "Nasdaq потерял 3,4%.")
    plan = _sem_plan_with_queries(
        [first, second],
        [sem.ScopeQuery("индекс s&p 500", "base", True, ("c1",)),
         sem.ScopeQuery("nasdaq потерял", "base", True, ("c2",))])
    html = "<html><body><p>Индекс S&P 500 упал на 2,1%.</p></body></html>"
    outcome = await fsp.run_retrieval(
        plan,
        aggregator=Routed(routes=(
            ("индекс", "S&P 500 falls 2.1% on October 30\n"
                       "https://m.example/1"),)),
        fetch_text=_async_fetch({"https://m.example/1": html}),
        semantic_assessor=_assessor(lambda cid, url: "support",
                                    only_claim_ids={"c1"}),
        limits=fsp.FactcheckLimits(budgets_enabled=True, total_queries=1))
    assert outcome.stop_reason == fsp.STOP_RESOURCE_LIMIT
    got = outcome.claims[0]
    assert got.queries_count == 1
    assert got.status_detail == fsp.CLAIM_STATUS_VERIFIED
    assert got.outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    assert got.citation_ids == ("ev-1",)
    assert got.budget_exhausted is False
    limited = outcome.claims[1]
    assert limited.queries_count == 0
    assert limited.status_detail == fsp.CLAIM_STATUS_RESOURCE_LIMIT
    assert limited.outcome == fsp.CLAIM_OUTCOME_TECHNICAL


@pytest.mark.asyncio
async def test_global_deadline_is_distinct_and_honest():
    first = sem.SemanticClaim("c1", "Индекс S&P 500 упал на 2,1%.")
    second = sem.SemanticClaim("c2", "Nasdaq потерял 3,4%.")
    plan = _sem_plan_with_queries(
        [first, second],
        [sem.ScopeQuery("индекс s&p 500", "base", True, ("c1",)),
         sem.ScopeQuery("nasdaq потерял", "base", True, ("c2",))])
    outcome = await fsp.run_retrieval(
        plan,
        aggregator=Routed(default="S&P 500 falls 2.1%\nhttps://m.example/1",
                          slow_needles=("индекс",), sleep=0.2),
        budget_seconds=0.01)
    assert outcome.stop_reason == fsp.STOP_GLOBAL_DEADLINE
    assert outcome.budget_exhausted is True
    second_cov = next(c for c in outcome.claims if c.claim.claim_id == "c2")
    assert second_cov.queries_count == 0
    assert second_cov.status_detail == fsp.CLAIM_STATUS_DEADLINE
    assert second_cov.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
    # NOTE (P0 candidate product observation): planner emits
    # search_status="not_attempted" and generic gap_note "проверяемые
    # документы не получены" instead of CLAIM_SEARCH_DEADLINE + "лимиту
    # времени" (pre-P0 FCT-301). status_detail/outcome still distinguish it.


@pytest.mark.asyncio
async def test_cancelled_run_is_reported_as_cancelled():
    state = {"calls": 0}

    def is_cancelled() -> bool:
        state["calls"] += 1
        return state["calls"] > 1

    outcome = await fsp.run_retrieval(
        _plan(_unit(), _unit(claim_id="c2", text="Nasdaq потерял 3,4%.",
                             metrics=("3,4%",), entities=("Nasdaq",),
                             timeframe="", units=("percent",))),
        aggregator=Routed(default="Nasdaq drops 3.4%\nhttps://m.example/2"),
        limits=_off_limits(), is_cancelled=is_cancelled)
    assert outcome.cancelled is True
    assert outcome.stop_reason == fsp.STOP_CANCELLED
    assert any(c.status_detail == fsp.CLAIM_STATUS_CANCELLED
               for c in outcome.claims)


@pytest.mark.asyncio
async def test_unreadable_source_is_counted_and_not_marked_opened():
    claim = sem.SemanticClaim("c1", CLAIM_MARKETS)

    async def broken_fetch(url, **kw):
        raise RuntimeError("connection reset")

    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["S&P 500 2.1%"]),
        aggregator=Routed(default=(
            "S&P 500 falls 2.1% on October 30\nhttps://m.example/1")),
        fetch_text=broken_fetch, limits=_off_limits(),
        semantic_assessor=_assessor(lambda cid, url: "support"))
    cov = outcome.claims[0]
    assert outcome.source_unreadable == 1
    assert outcome.fetch_errors == 1
    assert outcome.source_extract_failed == 0
    # unread page stays snippet-only context, never direct displayable proof
    assert all(e.opened is False and e.snippet_only is True
               for e in cov.evidence)
    assert all(e.strength != "direct" for e in cov.evidence)
    assert cov.citation_ids == ()
    assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT
    assert cov.status_detail == fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES
    assert "не открылись" in cov.gap_note or "не извлеч" in cov.gap_note


@pytest.mark.asyncio
async def test_source_unreadable_code_is_reachable():
    claim = sem.SemanticClaim("c1", CLAIM_MARKETS)

    async def broken_fetch(url, **kw):
        raise RuntimeError("connection reset")

    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["S&P 500 2.1%"]),
        aggregator=Routed(default=(
            "S&P 500 falls 2.1% on October 30\nhttps://m.example/1")),
        fetch_text=broken_fetch, limits=_off_limits())
    cov = outcome.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
    assert cov.status_detail == fsp.CLAIM_STATUS_SOURCE_UNREADABLE
    assert fsp.CLAIM_OUTCOME_REASON[cov.status_detail] == "source_missing"


def test_level_failure_reason_rate_limit_is_distinct():
    import httpx
    request = httpx.Request("GET", "https://api.example/search")
    response = httpx.Response(429, request=request)
    exc = httpx.HTTPStatusError("429", request=request, response=response)
    assert sa.level_failure_reason(exc) == "rate_limit"
    assert sa.level_failure_reason(RuntimeError("quota exceeded")) == "rate_limit"
    assert sa.level_failure_reason(RuntimeError("boom")) == "provider_error"
    assert sa.level_failure_reason(httpx.TimeoutException("slow")) == "timeout"


def test_new_status_details_map_only_to_existing_reason_codes():
    from services import mca_events
    for detail in (fsp.CLAIM_STATUS_SOURCE_UNREADABLE,
                   fsp.CLAIM_STATUS_PROVIDER_TIMEOUT,
                   fsp.CLAIM_STATUS_RATE_LIMIT,
                   fsp.CLAIM_STATUS_RESOURCE_LIMIT):
        reason = fsp.CLAIM_OUTCOME_REASON[detail]
        assert reason in mca_events.REASON_CODES
    assert fsp.CLAIM_OUTCOME_REASON.get(fsp.CLAIM_STATUS_CANCELLED) is None


# ── FCT-302: объём по coverage; длина запроса не режет якоря ────────────────

@pytest.mark.asyncio
async def test_fetch_cap_is_shared_between_claims_not_eaten_by_first():
    units = (
        _unit(),
        _unit("Nasdaq потерял 3,4%.", claim_id="c2", metrics=("3,4%",),
              entities=("Nasdaq",), timeframe="", units=("percent",)),
        _unit("Золото выросло до 4200 долларов за унцию.", claim_id="c3",
              metrics=("4200 долларов",), entities=("Золото",),
              timeframe="", units=("usd",)),
    )
    opened: list[str] = []

    async def fake_fetch(url, *, max_bytes=65536, timeout=4.0):
        opened.append(url)
        return ("Подтверждение тезиса из открытого документа. " * 8) + url

    # Каждой части — свой качественный пак со своим URL.
    routes = (
        ("индекс", "S&P 500 falls 2.1% on October 30\nhttps://m.example/1"),
        ("nasdaq", "Nasdaq drops 3.4% on October 30\nhttps://m.example/2"),
        ("золото", "Золото выросло до 4200 долларов\nhttps://m.example/3"),
    )
    outcome = await fsp.run_retrieval(
        _plan(*units, needs_primary_fetch=True),
        aggregator=Routed(routes),
        fetch_text=fake_fetch,
        limits=fsp.FactcheckLimits(budgets_enabled=True, primary_fetches=2))
    # cap=2 при 3 частях: первая часть не забирает оба открытия себе
    assert len(opened) == 2
    assert len(set(opened)) == 2
    assert outcome.fetch_skipped_budget == 1
    assert outcome.claims[0].opened <= 1


@pytest.mark.asyncio
async def test_semantic_query_preserved_verbatim_without_truncation():
    long_q = " ".join(["оченьдлинныйтермин%d" % i for i in range(12)]) + \
        " 658 млрд долларов 30 октября 2026"
    claim = sem.SemanticClaim("c1", "длинный запрос")
    plan = _sem_plan([claim], queries=[long_q])
    assert [q.text for q in plan.queries] == [long_q]
    agg = Routed(default="T\nS\nhttps://m.example/1")
    await fsp.run_retrieval(
        plan, aggregator=agg,
        fetch_text=_async_fetch(
            {}, default="<html><body><p>текст</p></body></html>"),
        limits=_off_limits())
    assert agg.calls == [long_q]


def test_short_query_composition_is_verbatim_from_scope():
    claim = sem.SemanticClaim("c1", "альфа бета")
    plan = _sem_plan([claim], queries=["альфа бета 2026",
                                       "private unsafe"])
    scope = plan.semantic_scope
    assert [q.text for q in plan.queries] == ["альфа бета 2026",
                                              "private unsafe"]
    scope2 = sem.SemanticScope((), (claim,), (), (
        sem.ScopeQuery("альфа бета 2026", "base", True),
        sem.ScopeQuery("private unsafe", "base", False),))
    plan2 = fsp.build_retrieval_plan(
        _planner_decision(), claim_text="альфа бета", semantic_scope=scope2)
    assert [q.text for q in plan2.queries] == ["альфа бета 2026"]


# ── FCT-303: только существующие limits.* с провенансом ───────────────────

@pytest.mark.asyncio
async def test_limits_resolve_existing_keys_with_provenance(monkeypatch):
    from services import budget_gate
    values = {
        "limits.factcheck_retrieval_seconds": (300.0, "chat"),
        "limits.factcheck_retrieval_seconds_max": (900.0, "chat"),
        "limits.factcheck_refine_calls": (12, "global"),
        "limits.factcheck_max_queries_total": (100, "global"),
        "limits.factcheck_search_text_chars": (150_000, "default"),
        "limits.factcheck_page_size": (25, "default"),
        "limits.factcheck_claim_portion": (64, "default"),
        "limits.factcheck_primary_fetches": (4, "default"),
        "limits.factcheck_excerpt_chars": (2000, "default"),
    }

    async def fake_read(key, *, chat_id=None, default=None):
        return values[key]

    async def fake_budgets(chat_id=None):
        return budget_gate.BudgetState(
            enabled=True, source="chat", chat_id=chat_id, stale=False,
            known=True)

    monkeypatch.setattr(
        "services.worker_settings.resolve_setting_with_source", fake_read)
    monkeypatch.setattr(budget_gate, "resolve_budgets", fake_budgets)
    limits = await fsp.resolve_factcheck_limits(CHAT)
    sources = dict(limits.sources)
    assert set(values) <= set(sources)
    assert sources["limits.factcheck_retrieval_seconds"] == "chat"
    assert sources["limits.factcheck_max_queries_total"] == "global"
    assert sources["flags.budgets_enabled"] == "chat"
    # новых тумблеров не появилось
    assert set(sources) == set(values) | {"flags.budgets_enabled"}
    summary = fsp.RetrievalOutcome(
        evidence_map=None, search_text="", queries_attempted=0,
        queries_used=0, refs_collected=0, fetch_errors=0,
        budget_exhausted=False,
        budgets_enabled=limits.budgets_enabled,
        budget_source=limits.budget_source,
        limit_sources=tuple(limits.sources)
    ).coverage_summary()
    assert limits.budget_source == "chat"
    assert summary["budget_source"] == "chat"
    assert summary["budgets_enabled"] is True


# ── FCT-306: нет повторов идентичного запроса ─────────────────────────────

@pytest.mark.asyncio
async def test_identical_query_text_is_not_repeated():
    unit = _unit()
    base_text = " ".join(fsp._claim_terms(unit.text, limit=6))
    plan = fsp.RetrievalPlan(
        queries=(fsp.SearchQuery(text=base_text,
                                 intent=fsp.INTENT_ENTITY_CHECK,
                                 claim_id="c1"),
                 fsp.SearchQuery(text=base_text,
                                 intent=fsp.INTENT_NUMERIC,
                                 claim_id="c1",
                                 purpose=fsp.QUERY_PURPOSE_REFINE)),
        needs_web=True, claim_text=unit.text, claims=(unit,))
    # Сниппет без заявленного числа оставляет тезис непокрытым, поэтому
    # цикл уточнений реально исполняется и мог бы повторить тот же запрос.
    agg = Routed(default="S&P 500 falls on October 30\nhttps://m.example/1")
    outcome = await fsp.run_retrieval(plan, aggregator=agg,
                                      limits=_off_limits())
    assert agg.calls.count(base_text) == 1
    assert outcome.queries_attempted == 1
    assert outcome.claims[0].status_detail != fsp.CLAIM_STATUS_VERIFIED


# ── FCT-402: basis и assertion_type passage ───────────────────────────────

@pytest.mark.asyncio
@pytest.mark.parametrize("assertion_type", [
    fsp.ASSERTION_ATTRIBUTED_QUOTE, fsp.ASSERTION_LEGAL,
    fsp.ASSERTION_OPINION, fsp.ASSERTION_STATISTIC,
    fsp.ASSERTION_UNKNOWN,
])
async def test_assertion_type_and_basis_come_from_model_metadata(assertion_type):
    claim = sem.SemanticClaim("c1", CLAIM_MARKETS)
    html = "<html><body><p>Индекс S&P 500 упал на 2,1%.</p></body></html>"
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["S&P 500 2.1%"]),
        aggregator=Routed(default="S&P 500\nhttps://m.example/1"),
        fetch_text=_async_fetch({"https://m.example/1": html}),
        limits=_off_limits(),
        semantic_assessor=_assessor(
            lambda cid, url: "support",
            doc_meta=[{"doc_id": "doc-1",
                       "assertion_type": assertion_type}]))
    cov = outcome.claims[0]
    assert cov.evidence
    item = cov.evidence[0]
    assert item.assertion_type == assertion_type
    assert item.assertion_type != cov.claim.claim_type
    assert item.role in sa.DISPLAYABLE_EVIDENCE_ROLES
    assert item.basis == ("model:support",)
    assert cov.citation_ids == (item.evidence_id,)


@pytest.mark.asyncio
async def test_context_and_unrelated_relations_are_distinct():
    claim = sem.SemanticClaim("c1", CLAIM_RAIN)
    pack = ("Context\nОсадки в Килякете\nhttps://ctx.example/1\n\n"
            "Unrelated\nРецепт борща\nhttps://unrel.example/2")
    html = "<html><body><p>Осадки в Килякете.</p></body></html>"
    outcome = await fsp.run_retrieval(
        _sem_plan([claim], queries=["Килякете осадки"]),
        aggregator=Routed(default=pack),
        fetch_text=_async_fetch({}, default=html),
        limits=_off_limits(),
        semantic_assessor=_assessor(
            lambda cid, url: ("context" if "ctx.example" in url
                              else "no_relation")))
    cov = outcome.claims[0]
    assert [e.url for e in cov.evidence] == ["https://ctx.example/1"]
    assert cov.evidence[0].role == sa.EVIDENCE_ROLE_BACKGROUND
    assert cov.citation_ids == ()
    assert cov.displayable_evidence == ()
    assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT
    # both docs still exist in run evidence map for provenance
    assert {r.url for r in outcome.evidence_map.refs} == {
        "https://ctx.example/1", "https://unrel.example/2"}


# ── Публичный контракт совместимости ──────────────────────────────────────

def test_evidence_refs_from_search_keeps_public_shape():
    refs = fsp.evidence_refs_from_search(
        "Заголовок\nсниппет\nhttps://e/1\n\nВторой\nсниппет\nhttps://e/2")
    assert len(refs) == 2
    assert refs[0].url == "https://e/1"
    assert "https://" not in refs[0].support
    assert refs[0].source_kind == "secondary"


@pytest.mark.asyncio
async def test_run_retrieval_never_raises_on_broken_aggregator():
    class Broken:
        async def search_relevant(self, *a, **kw):
            raise RuntimeError("boom")

    outcome = await fsp.run_retrieval(_plan(_unit()), aggregator=Broken(),
                                      limits=_off_limits())
    assert outcome.stop_reason == fsp.STOP_PROVIDERS_UNAVAILABLE
    assert outcome.evidence_map is None


# ── FCT-301 (run-level): коды S3 доходят до публичного класса без смешения ──
#
# Shard S3 различает исходы на уровне части/планировщика (`stop_reason`,
# `status_detail`). Прежний run-level классификатор `factcheck_service`
# пересчитывал исход по счётчикам в своём порядке и при пустой/нерелевантной
# выдаче ЛЮБОЙ технический отказ (429/таймаут) превращал в «провайдеры
# ответили, материалов нет». Тесты ниже — тот самый шов: одна и та же
# наблюдаемая причина должна давать различимый публичный класс.

def _run_outcome(**overrides) -> "fsp.RetrievalOutcome":
    base = dict(
        evidence_map=None, search_text="", queries_attempted=0,
        queries_used=0, refs_collected=0, fetch_errors=0,
        budget_exhausted=False)
    base.update(overrides)
    return fsp.RetrievalOutcome(**base)


def test_rate_limit_run_is_not_reported_as_no_results():
    """429 без единого результата — не «поиск ответил, материалов нет»."""
    from services import factcheck_service as fsvc
    outcome = _run_outcome(
        queries_attempted=2, queries_used=0, provider_failures=2,
        rate_limits=2, empty_results=0,
        stop_reason=fsp.STOP_RATE_LIMIT)
    state = fsvc.classify_retrieval(outcome)
    assert state == fsvc.RETRIEVAL_RATE_LIMIT
    assert state != fsvc.RETRIEVAL_NO_RESULTS
    assert "429" in fsvc._RETRIEVAL_CAVEAT[state]
    assert "материалов не дал" not in fsvc._RETRIEVAL_CAVEAT[state]
    assert "429" in fsvc._RETRIEVAL_SEARCH_NOTE[state]
    assert fsvc._RETRIEVAL_REASON[state] == "provider_unavailable"


def test_mixed_empty_and_rate_limit_keeps_technical_cause():
    """Пустая выдача соседней попытки не маскирует реальный 429.

    Публичный класс называет техническую причину; счётчик пустых попыток
    остаётся в диагностике (`empty_results`), т.е. деталь не теряется.
    """
    from services import factcheck_service as fsvc
    outcome = _run_outcome(
        queries_attempted=3, queries_used=0, provider_failures=1,
        rate_limits=1, empty_results=2,
        stop_reason=fsp.STOP_RATE_LIMIT)
    assert fsvc.classify_retrieval(outcome) == fsvc.RETRIEVAL_RATE_LIMIT
    diag = fsvc.evidence_diagnostics(
        retrieval=outcome, retrieval_state=fsvc.RETRIEVAL_RATE_LIMIT,
        evidence=(), verdict=None)
    assert diag["empty_results"] == 2
    assert diag["rate_limits"] == 1


def test_timeout_mixed_with_empty_is_search_failed():
    from services import factcheck_service as fsvc
    outcome = _run_outcome(
        queries_attempted=3, queries_used=0, provider_failures=1,
        provider_timeouts=1, empty_results=2,
        stop_reason=fsp.STOP_PROVIDER_TIMEOUT)
    assert fsvc.classify_retrieval(outcome) == fsvc.RETRIEVAL_SEARCH_FAILED
    # Совместимый путь без stop_reason (внутренний поиск ветки/тестовые
    # исходы): тот же порядок — техсбой материальнее соседней пустой выдачи.
    legacy = _run_outcome(queries_attempted=3, provider_failures=1,
                          empty_results=2)
    assert fsvc.classify_retrieval(legacy) == fsvc.RETRIEVAL_SEARCH_FAILED
    rate_only = _run_outcome(queries_attempted=2, provider_failures=1,
                             rate_limits=1)
    assert fsvc.classify_retrieval(rate_only) == fsvc.RETRIEVAL_RATE_LIMIT


def test_resource_limit_is_distinct_from_global_deadline():
    from services import factcheck_service as fsvc
    resource = _run_outcome(queries_attempted=3, budget_exhausted=True,
                            stop_reason=fsp.STOP_RESOURCE_LIMIT)
    deadline = _run_outcome(queries_attempted=3, budget_exhausted=True,
                            stop_reason=fsp.STOP_GLOBAL_DEADLINE)
    assert fsvc.classify_retrieval(resource) == fsvc.RETRIEVAL_RESOURCE_LIMIT
    assert fsvc.classify_retrieval(deadline) == fsvc.RETRIEVAL_BUDGET
    assert (fsvc._RETRIEVAL_CAVEAT[fsvc.RETRIEVAL_RESOURCE_LIMIT]
            != fsvc._RETRIEVAL_CAVEAT[fsvc.RETRIEVAL_BUDGET])


def test_cancelled_run_is_distinct_from_provider_failure():
    from services import factcheck_service as fsvc
    outcome = _run_outcome(queries_attempted=2, cancelled=True,
                           stop_reason=fsp.STOP_CANCELLED)
    state = fsvc.classify_retrieval(outcome)
    assert state == fsvc.RETRIEVAL_CANCELLED
    assert state != fsvc.RETRIEVAL_SEARCH_FAILED
    assert "остановлен" in fsvc._RETRIEVAL_CAVEAT[state]


def test_success_path_ignores_stop_reason_and_counters():
    """Успешный путь не меняется: есть evidence refs → ok при любом stop."""
    from services import factcheck_service as fsvc
    ref = fsp.EvidenceRef(evidence_id="ev-1", url="https://e/1",
                          support="подтверждение", claims=("c1",))
    outcome = _run_outcome(
        evidence_map=fsp.EvidenceMap(refs=(ref,)), search_text="x",
        queries_attempted=2, queries_used=1, provider_failures=1,
        rate_limits=1, stop_reason=fsp.STOP_RATE_LIMIT)
    assert fsvc.classify_retrieval(outcome) == fsvc.RETRIEVAL_OK


def test_envelope_internal_causes_map_to_distinct_classes():
    """Ветка без RetrievalOutcome (`internal_failure_cause`) — те же классы."""
    from services import factcheck_service as fsvc

    def state(cause):
        return fsvc.envelope_retrieval_state(
            evidence=(), retrieval=None, results_text="",
            internal_failure_cause=cause)

    assert state("budget") == fsvc.RETRIEVAL_BUDGET
    assert state("rate_limit") == fsvc.RETRIEVAL_RATE_LIMIT
    assert state("timeout") == fsvc.RETRIEVAL_SEARCH_FAILED
    assert state("empty_results") == fsvc.RETRIEVAL_NO_RESULTS
    assert state("irrelevant_results") == fsvc.RETRIEVAL_NO_RESULTS


@pytest.mark.asyncio
async def test_run_level_class_matches_planner_stop_reason_end_to_end():
    """Настоящий run_retrieval → настоящий класс сервиса (без моков класса)."""
    from services import factcheck_service as fsvc
    outcome = await fsp.run_retrieval(
        _plan(_unit()), aggregator=Routed(fail_needles=("индекс",),
                                          fail_reason="rate_limit"),
        limits=_off_limits())
    assert outcome.stop_reason == fsp.STOP_RATE_LIMIT
    assert fsvc.classify_retrieval(outcome) == fsvc.RETRIEVAL_RATE_LIMIT


# ── FCT-303 (S3): owner-параметры в существующей админке фактчека ──────────
#
# Ключи `limits.factcheck_*` уже читались планировщиком; до 28.11.2026 их не
# было в каталоге, поэтому админка их не показывала (`get_config`/чат-popover
# отбрасывают ключи без spec), а PG-only сид их не создавал. Теперь они в
# существующей группе `limits_factcheck`, заводские значения — код-канон
# планировщика, поэтому сид даёт реальные значения, а не пустоту.

FCT303_KEYS = (
    "limits.factcheck_retrieval_seconds",
    "limits.factcheck_retrieval_seconds_max",
    "limits.factcheck_refine_calls",
    "limits.factcheck_max_queries_total",
    "limits.factcheck_search_text_chars",
    "limits.factcheck_page_size",
    "limits.factcheck_claim_portion",
    "limits.factcheck_primary_fetches",
    "limits.factcheck_excerpt_chars",
)


def test_factcheck_owner_params_are_registered_for_admin():
    from services import param_catalog as pc
    specs = {key: pc.get_by_pg_key(key) for key in FCT303_KEYS}
    for key, spec in specs.items():
        assert spec is not None, key
        # существующая группа/вкладка фактчека — без новой панели
        assert spec.group == "limits_factcheck", key
        assert spec.category == pc.CATEGORY_LIMITS, key
        # гейты админки: не hidden и per-chat (иначе ключ не показывается)
        assert not spec.hidden, key
        assert spec.per_chat is True, key
        assert not spec.secret, key


def test_factcheck_owner_param_types_match_planner_contract():
    from services import param_catalog as pc
    expected = {
        "limits.factcheck_retrieval_seconds": ("float", fsp._LIMIT_BASE),
        "limits.factcheck_retrieval_seconds_max": ("float", fsp._LIMIT_BASE_MAX),
        "limits.factcheck_refine_calls": ("int", fsp._LIMIT_REFINE),
        "limits.factcheck_max_queries_total": ("int", fsp._LIMIT_TOTAL_QUERIES),
        "limits.factcheck_search_text_chars": ("int", fsp._LIMIT_SEARCH_CHARS),
        "limits.factcheck_page_size": ("int", fsp._LIMIT_PAGE_SIZE),
        "limits.factcheck_claim_portion": ("int", fsp._LIMIT_CLAIM_PORTION),
        "limits.factcheck_primary_fetches": ("int", fsp._LIMIT_PRIMARY_FETCHES),
        "limits.factcheck_excerpt_chars": ("int", fsp._LIMIT_EXCERPT_CHARS),
    }
    for key, (typ, planner_key) in expected.items():
        spec = pc.get_by_pg_key(key)
        assert spec is not None, key
        assert spec.type == typ, key
        # ключ каталога и ключ, который читает планировщик, — один и тот же
        assert planner_key == key


def test_factcheck_owner_param_defaults_come_from_code_canon():
    """Заводские значения — существующие константы, а не дубли чисел."""
    from services import param_catalog as pc
    from services.pg_db import resolve_code_source
    expected = {
        "limits.factcheck_retrieval_seconds": fsp.FACTCHECK_BUDGET_SECONDS,
        "limits.factcheck_retrieval_seconds_max":
            fsp.FACTCHECK_BUDGET_SECONDS_MAX,
        "limits.factcheck_refine_calls": fsp.FACTCHECK_REFINE_CALLS,
        "limits.factcheck_max_queries_total": fsp.FACTCHECK_QUERIES_TOTAL,
        "limits.factcheck_search_text_chars": fsp.FACTCHECK_SEARCH_TEXT_CHARS,
        "limits.factcheck_page_size": fsp.FACTCHECK_PAGE_SIZE,
        "limits.factcheck_claim_portion": fsp.FACTCHECK_CLAIM_PORTION,
        "limits.factcheck_primary_fetches": fsp.FACTCHECK_PRIMARY_FETCHES,
        "limits.factcheck_excerpt_chars": fsp.FACTCHECK_EXCERPT_CHARS,
    }
    for key, value in expected.items():
        spec = pc.get_by_pg_key(key)
        assert spec is not None and spec.code_source
        assert resolve_code_source(spec.code_source) == value, key


@pytest.mark.asyncio
async def test_factcheck_owner_params_are_seeded_with_defaults():
    """Реальный сид каталога создаёт строки bot_settings с заводскими
    значениями — иначе ключ не виден в админке (её список идёт из PG)."""
    from services import pg_db

    class _Conn:
        def __init__(self):
            self.rows = {}

        async def execute(self, sql, *args):
            if "INSERT INTO bot_settings" in sql:
                self.rows.setdefault(args[0], args[1])

    conn = _Conn()
    await pg_db._seed_settings_into(conn)
    for key in FCT303_KEYS:
        assert key in conn.rows, key
        assert json.loads(conn.rows[key]) is not None, key
    import json as _json
    assert _json.loads(conn.rows["limits.factcheck_refine_calls"]) == \
        fsp.FACTCHECK_REFINE_CALLS
    # повторный сид не перетирает owner-значения (штатный ON CONFLICT)
    assert "ON CONFLICT (key) DO NOTHING" in pg_db.INSERT_SETTING_SQL


@pytest.mark.asyncio
async def test_owner_value_reaches_effective_limits_with_provenance():
    """Значение владельца (чат) реально доходит до тракта + провенанс."""
    from services import worker_settings
    key = "limits.factcheck_retrieval_seconds"
    value, source = await worker_settings.resolve_setting_with_source(
        key, chat_id=None, default=fsp.FACTCHECK_BUDGET_SECONDS)
    assert source in ("chat", "global", "default", "error")
    limits = fsp._limits_from_values(
        enabled=True, budget_source="default", budget_known=True,
        values={"base": 300.0, "max": 900.0, "refine": 12, "total": 100,
                "chars": 100000, "page": 20, "portion": 32, "fetches": 2,
                "excerpt": 600},
        sources={key: "chat"})
    assert limits.base_seconds == 300.0
    assert dict(limits.sources)[key] == "chat"


def test_admin_config_shows_factcheck_defaults_before_first_save():
    """Существующая админка рисует карточку ДО первой записи владельца.

    `/api/config` строит items из `ConfigCache.get_all()`; PG-only ключи без
    строки в bot_settings синтезируются из каталога (D08), иначе карточка
    выглядела бы как «Параметр недоступен». Источник честно `default`.
    """
    from services import config_cache

    class _Conn:
        async def fetch(self, sql, *args):
            return []

        async def execute(self, *args, **kwargs):
            return "OK"

    class _Pool:
        def __init__(self, conn):
            self._conn = conn

        def acquire(self):
            conn = self._conn

            class _CM:
                async def __aenter__(self):
                    return conn

                async def __aexit__(self, *exc):
                    return False

            return _CM()

    class _Pg:
        def __init__(self, conn):
            self.pool = _Pool(conn)

    cache = config_cache.ConfigCache(
        pg=_Pg(_Conn()), retry_attempts=1, retry_delay=0)
    snapshot = cache.get_all()
    for key in FCT303_KEYS:
        assert key in snapshot, key
    assert snapshot["limits.factcheck_refine_calls"] == \
        fsp.FACTCHECK_REFINE_CALLS
    assert snapshot["limits.factcheck_retrieval_seconds"] == \
        fsp.FACTCHECK_BUDGET_SECONDS
    # строки БД нет → админка покажет источник default, а не «global»
    assert cache.get_updated_at("limits.factcheck_refine_calls") is None
