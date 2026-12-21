"""ASAP-FC-EVIDENCE-STYLE-02 — полнота поиска, привязка источников и живая речь.

TEST-LIFECYCLE: CONTRACT owner=ASAP-FC-EVIDENCE-STYLE-02 (§3.1–3.3, §4, §5, §6)

Двенадцать сценариев §8 и ревью-фиксы F1–F5 на активном P0 structured
semantic контракте: модель определяет смысл/запросы/отношения, сервер
закрепляет ID, происхождение, числовую целостность, покрытие, проверку
Writer'а, рендер и доставку. Внешние границы (поисковый провайдер, сеть,
LLM, Telegram) — управляемые двойники; сервис/планировщик/семантика/merge/
рендер/доставка — настоящий код. Лексические эвристики старого контракта
(`claim_relevance`, regex-извлечение foreign_terms/timeframe/metrics,
автоматический stale/off-topic drop) заменены модель-владельными
структурными полями и семантической оценкой; проверяются пользовательские
инварианты, а не подгонка под конкретные фразы.
"""
from __future__ import annotations

import dataclasses
import json
import re

import pytest

from config.settings import settings
from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_prompts as fp
from services import factcheck_renderer as fr
from services import factcheck_semantics as sem
from services import factcheck_suitability as fsg
from services import search_aggregator as sa
from services import temporal_factcheck as tf
from services.factcheck_service import (
    CLAIM_STATUS_HUMAN,
    FactCheckService,
    claim_payload_rows,
    critique_section_default,
    merge_claim_coverage,
    resolve_critique_section,
)

CHAT_ID = -100902
TARGET_TG = 9020
TRIGGER_TG = 9021

HEADING = fp.FACTCHECK_CRITIQUE_HEADING
DIRECTIVE = fp.FACTCHECK_CRITIQUE_DIRECTIVE


# ── Fixtures: составная рыночная новость (6 независимых claim) ──────────────

CLAIM_MARKETS = (
    "30 октября 2026 года мировые рынки обвалились.",
    "Индекс S&P 500 упал на 2,1%.",
    "Nasdaq потерял 3,4%.",
    "Золото выросло до 4200 долларов за унцию.",
    "Биткоин упал ниже 90000 долларов.",
    "Alphabet (GOOGL) потерял $658 млрд капитализации.",
)

BLOCK_WORLD = ("Мировые рынки обвалились 30 октября 2026\n"
               "Инвесторы уходили из риска третий день подряд\n"
               "https://news.example.com/world-markets")
BLOCK_SP = ("S&P 500 falls 2.1% on October 30\n"
            "US stocks slid as investors fled risk assets\n"
            "https://markets.example.com/sp500")
BLOCK_NASDAQ = ("Nasdaq drops 3.4% on October 30\n"
                "Tech shares led the sell-off in New York\n"
                "https://markets.example.com/nasdaq")
BLOCK_GOLD = ("Золото подорожало до 4200 долларов за унцию\n"
              "Драгметалл обновил максимум на фоне бегства в защиту\n"
              "https://metals.example.com/gold")
BLOCK_BTC = ("Биткоин упал ниже 90000 долларов\n"
             "Криптовалюта потеряла поддержку на азиатской сессии\n"
             "https://crypto.example.com/btc")
BLOCK_ALPHABET = ("Alphabet (GOOGL) loses $658 billion in market value\n"
                  "Shares fell as investors repriced the whole complex\n"
                  "https://markets.example.com/alphabet")
BLOCK_ALPHABET_NO_NUMBER = (
    "Alphabet (GOOGL) shares fell on October 30\n"
    "Market wrap without the claimed figure\n"
    "https://markets.example.com/markets-wrap")

MARKET_ROUTES = (
    ("мировые", BLOCK_WORLD),
    ("s&p", BLOCK_SP),
    ("nasdaq", BLOCK_NASDAQ),
    ("золото", BLOCK_GOLD),
    ("биткоин", BLOCK_BTC),
    ("alphabet", BLOCK_ALPHABET),
)

ASSERT_658 = {
    "object": "Alphabet", "metric": "капитализация", "value": 658,
    "unit": "$ млрд", "sign": "-", "period": "2026-10-30",
    "base": "2025-10-30",
}
ASSERT_NASDAQ_34 = {
    "object": "Nasdaq", "metric": "падение", "value": 3.4, "unit": "%",
    "sign": "-", "period": "2026-10-30", "base": "2026-10-29",
}


# ── Фейки (без сети/БД/LLM) ─────────────────────────────────────────────────

class FakeDB:
    def __init__(self, text: str) -> None:
        self._row = {
            "text": text, "caption": None, "origin_type": None,
            "origin_sent_at": None, "sent_at": 1792200000,
            "current_revision": None, "content_hash": None,
            "origin_sender_user_id": None, "origin_chat_id": None,
            "origin_display_name": None, "author_name": None,
            "forward_source": None,
        }

    async def get_smart_message_origin_block(self, chat_id, tg):
        return dict(self._row)

    async def get_media_assets_for_message(self, chat_id, tg):
        return []

    async def get_smart_message_by_tg_id(self, chat_id, tg):
        return dict(self._row)

    async def get_smart_messages_reply_to(self, *a, **kw):
        return []


class FakeBot:
    id = 861000902

    def __init__(self) -> None:
        self.sent: list[dict] = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append({"chat_id": chat_id, "text": text, **kw})
        return type("M", (), {"message_id": 800 + len(self.sent)})()

    async def send_chat_action(self, chat_id, action, **kw):
        return True


class RoutedAggregator:
    """Выдача по первому совпавшему needle запроса; журнал и provider trace."""

    def __init__(self, routes=MARKET_ROUTES, *, default: str = "",
                 fail_needles=(), slow_needles=(), sleep: float = 0.0):
        self.routes = tuple((n.lower(), b) for n, b in routes)
        self.default = default
        self.fail_needles = tuple(n.lower() for n in fail_needles)
        self.slow_needles = tuple(n.lower() for n in slow_needles)
        self.sleep = sleep
        self.calls: list[str] = []

    async def search(self, query, max_symbols=None, **kw):
        import asyncio
        trace = kw.get("trace")
        self.calls.append(str(query))
        low = str(query).lower()
        if any(needle in low for needle in self.fail_needles):
            if trace is not None:
                trace["provider"] = "fake"
                trace["attempts"] = [{"provider": "fake", "outcome": "error",
                                      "reason": "provider_error"}]
            raise sa.AllSearchEnginesFailedException(
                "engines down", reason="provider_error")
        if self.sleep and any(needle in low for needle in self.slow_needles):
            await asyncio.sleep(self.sleep)
            if trace is not None:
                trace["provider"] = "fake"
                trace["attempts"] = [{"provider": "fake", "outcome": "error",
                                      "reason": "timeout"}]
            raise sa.AllSearchEnginesFailedException("timeout", reason="timeout")
        block = self.default
        for needle, value in self.routes:
            if needle in low:
                block = value
                break
        if trace is not None:
            trace["provider"] = "fake"
            trace["attempts"] = [{
                "provider": "fake",
                "outcome": "ok" if str(block or "").strip() else "empty",
                "reason": "ok" if str(block or "").strip() else "empty_results",
                "latency_ms": 1}]
        return block


_NO_VERDICT = object()


class StyleLLM:
    """Controlled external model boundary for active semantic stages."""

    def __init__(self, *, verdict=None, text="Готово.", validator=None,
                 verify_fn=None, scope_payload=None):
        if verdict is _NO_VERDICT:
            self.verdict = None
        elif verdict is None:
            self.verdict = {"factual_verdict": "supported",
                            "temporal_status": "current",
                            "evaluated_period": {},
                            "uncertainty": {}, "parts": []}
        else:
            self.verdict = verdict
        self.validator = validator or {"agree": True}
        self.text = text
        self.verify_fn = verify_fn
        self.scope_payload = scope_payload
        self.calls: list[dict] = []

    async def generate(self, messages, **kw):
        step = kw.get("step")
        self.calls.append({"step": step, "messages": messages})
        msg = str((messages or [{}])[-1].get("content") or "")
        if step == "semantic_scope_analyze":
            if self.scope_payload is not None:
                return json.dumps(self.scope_payload, ensure_ascii=False)
            block = re.search(
                r"<source_fragments>\n(.*?)\n</source_fragments>", msg, re.S)
            frags = []
            if block:
                for m in re.finditer(
                        r"\[(src-\d+)\] \([^)]*\)\n(.*?)(?=\n\[src-\d+\]|\Z)",
                        block.group(1), re.S):
                    frags.append((m.group(1), m.group(2).strip()))
            fid, claim = (frags[0] if frags else ("src-1", "утверждение"))
            return json.dumps({
                "claims": [{"fragment_ids": [fid], "text": claim,
                            "role": "fact"}],
                "exclusions": [],
                "queries": [{"text": claim[:120], "purpose": "base",
                             "public_safe": True, "claim_ids": ["c1"]}],
                "public_search_blocked": False, "block_reason": "",
            }, ensure_ascii=False)
        if step == "semantic_assess_evidence":
            return json.dumps({"assessments": [], "documents": []},
                              ensure_ascii=False)
        if step == "temporal_verdict":
            if self.verdict is None:
                return "не json"
            return json.dumps(self.verdict, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps(self.validator, ensure_ascii=False)
        if step in ("temporal_verbalize", "temporal_verbalize_repair"):
            if callable(self.text):
                return self.text(len(self._writer_calls()))
            return self.text
        if step == "semantic_verify_writer":
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            txt = am.group(1) if am else ""
            if self.verify_fn is not None:
                return json.dumps(self.verify_fn(txt, msg),
                                  ensure_ascii=False)
            vm = re.search(r"<verified_claims>(.*?)</verified_claims>",
                           msg, re.S)
            em = re.search(r"<evidence>(.*?)</evidence>", msg, re.S)
            claims_rows = json.loads(vm.group(1)) if vm else []
            ev_rows = json.loads(em.group(1)) if em else []
            cids = [str(r.get("claim_id")) for r in claims_rows
                    if r.get("claim_id")]
            link = {c: set() for c in cids}
            for row in claims_rows:
                cid = str(row.get("claim_id") or "")
                if cid not in link:
                    continue
                for eid in (row.get("linked_evidence_ids") or ()):
                    if str(eid):
                        link[cid].add(str(eid))
            for row in ev_rows:
                rel = str(row.get("relation") or "")
                if rel not in ("supports", "contradicts", "qualifies",
                               "support", "refute", "partial"):
                    continue
                eid = str(row.get("evidence_id") or "")
                claim_ids = row.get("claim_ids") or (
                    [row.get("claim_part")] if row.get("claim_part") else ())
                for rc in claim_ids:
                    if str(rc) in link and eid:
                        link[str(rc)].add(eid)
            allowed = sorted(set().union(*link.values())) if link else []
            support_by_id = {
                str(r.get("evidence_id") or ""): str(r.get("support") or "")
                for r in ev_rows if isinstance(r, dict)}
            quotes = []
            for eid in allowed[:2]:
                support = support_by_id.get(eid, "").strip()
                if support:
                    quotes.append({"evidence_id": eid,
                                   "quote": support[:300]})
            return json.dumps({
                "ok": True, "defects": [],
                "segments": [{"text": txt, "claim_ids": cids[:2],
                              "evidence_ids": allowed[:2],
                              "quotes": quotes}],
            }, ensure_ascii=False)
        return self.text

    def _writer_calls(self):
        return [c for c in self.calls
                if c["step"] in ("temporal_verbalize",
                                 "temporal_verbalize_repair")]

    def system_of(self, step: str) -> str:
        for call in self.calls:
            if call["step"] == step:
                return call["messages"][0]["content"]
        raise AssertionError(f"нет вызова стадии {step}")

    def user_of(self, step: str) -> str:
        for call in self.calls:
            if call["step"] == step:
                return call["messages"][1]["content"]
        raise AssertionError(f"нет вызова стадии {step}")

    def systems(self) -> str:
        return "\n".join(str(c["messages"][0]["content"]) for c in self.calls)


@pytest.fixture
def planner_on():
    old = getattr(settings, "FACTCHECK_PIPELINE_V2_ENABLED", False)
    object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", True)
    yield
    object.__setattr__(settings, "FACTCHECK_PIPELINE_V2_ENABLED", old)


@pytest.fixture(autouse=True)
def _offline_network():
    """Полный офлайн: дата-фетч выдержек и провайдеры не ходят в сеть."""
    old = getattr(settings, "TEMPORAL_EVIDENCE_DATE_FETCH_ENABLED", True)
    object.__setattr__(settings, "TEMPORAL_EVIDENCE_DATE_FETCH_ENABLED", False)
    yield
    object.__setattr__(settings, "TEMPORAL_EVIDENCE_DATE_FETCH_ENABLED", old)


@pytest.fixture(autouse=True)
def _isolate_hot_cache():
    """Изоляция процесса: живой hot-кеш не протекает в следующие файлы."""
    from services import hot_config as hot

    hot.set_config_cache(None)
    yield
    hot.set_config_cache(None)


def _decision(*units: str):
    items = tuple(fsg.ClaimItem(text=u, claim_type=fsg.CHECKABLE_FACTUAL_CLAIM,
                                verifiable=True, source="literal")
                  for u in units)
    return fsg.SuitabilityDecision(
        decision=fsg.DECISION_CHECKABLE,
        claim_type=fsg.CHECKABLE_FACTUAL_CLAIM, claim_items=items,
        scope="web", reason_code="obvious_checkable_predicate",
        confidence=0.8, target_ref={})


def _assertion_for(value, *, obj, metric, unit, period, base, sign):
    return {"object": obj, "metric": metric, "value": value, "unit": unit,
            "sign": sign, "period": period, "base": base}


def _scope(*units, specs=None, queries=None) -> sem.SemanticScope:
    specs = list(specs or ())
    claims = []
    for idx, unit in enumerate(units):
        spec = specs[idx] if idx < len(specs) and isinstance(specs[idx], dict) \
            else {}
        text = str(spec.get("text") or unit)
        claims.append(sem.SemanticClaim(
            claim_id=f"c{idx + 1}", text=text,
            fragment_ids=(f"src-{idx + 1}",), source_texts=(text,),
            role=str(spec.get("role") or "fact"),
            claim_type=str(spec.get("claim_type") or "fact"),
            numeric_assertions=tuple(spec.get("numeric_assertions") or ()),
            metrics=tuple(spec.get("metrics") or ()),
            units=tuple(spec.get("units") or ()),
            entities=tuple(spec.get("entities") or ()),
            foreign_terms=tuple(spec.get("foreign_terms") or ()),
            period=str(spec.get("period") or ""),
            event_at=spec.get("event_at"),
        ))
    if queries is None:
        queries = tuple(
            sem.ScopeQuery(text=u, purpose="base", public_safe=True,
                           claim_ids=(f"c{i + 1}",))
            for i, u in enumerate(units))
    return sem.SemanticScope(
        source_fragments=(), claims=tuple(claims), exclusions=(),
        queries=tuple(queries))


def _plan_from_scope(scope, claim_text):
    return fsp.build_retrieval_plan(
        _decision(*[c.text for c in scope.claims]),
        claim_text=claim_text, semantic_scope=scope)


def _plan(*units: str, specs=None, queries=None):
    scope = _scope(*units, specs=specs, queries=queries)
    return _plan_from_scope(scope, " ".join(units))


async def _envelope(text: str):
    env, _reject = await tf.build_envelope(
        FakeDB(text),
        tf.InputRef(kind="reply", chat_id=CHAT_ID,
                    target_tg_message_id=TARGET_TG,
                    trigger_tg_message_id=TRIGGER_TG))
    return env


async def _run_service(outcome, *, units=CLAIM_MARKETS, llm=None):
    llm = llm or StyleLLM()
    env = await _envelope(" ".join(units))
    scope = getattr(outcome, "semantic_scope", None)
    if scope is not None:
        env = dataclasses.replace(env, semantic_scope=scope)
    service = FactCheckService(aggregator=RoutedAggregator(), llm=llm)
    run = await service.check_claim_envelope(env, retrieval=outcome)
    return run, llm


async def _offline_fetch(url, max_bytes=None, timeout=None):
    raise RuntimeError("offline test")


def _open_blocks(agg):
    async def fetch(url, max_bytes=None, timeout=None):
        for _needle, block in agg.routes:
            if str(url) and str(url) in block:
                body = " ".join(line.strip() for line in block.splitlines()
                                if line.strip() and str(url) not in line)
                return f"<html><body><p>{body}</p></body></html>"
        raise RuntimeError("offline test: no block for url")

    return fetch


def _off_limits() -> fsp.FactcheckLimits:
    return fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="chat", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None,
        primary_fetches=None, excerpt_chars=None)


def _contract_for(claim):
    out = []
    for assertion in (getattr(claim, "numeric_assertions", ()) or ()):
        if not isinstance(assertion, dict):
            continue
        row = {k: assertion.get(k) for k in (
            "object", "metric", "value", "unit", "sign", "period", "base")}
        out.append(row)
    return out


def _assessor(rule, *, docs_meta=None):
    async def assess(*, claims, documents, temporal_context=None,
                     material_text="", request_text=""):
        assessments = []
        docs_out = []
        for doc in documents:
            meta = docs_meta(doc) if docs_meta is not None else {}
            docs_out.append({"doc_id": doc.doc_id, **dict(meta or {})})
        for cl in claims:
            for doc in documents:
                part = (doc.parts[0] if doc.parts
                        else {"part_id": "part-1", "text": doc.support})
                res = rule(cl, doc, part) if callable(rule) else rule
                if res is None:
                    continue
                if not isinstance(res, dict):
                    res = {"relation": str(res)}
                relation = str(res.get("relation") or "support")
                quote = res.get("quote")
                if quote is None:
                    quote = part["text"] if relation in sem.EVIDENCE_RELATIONS \
                        else ""
                contracts = list(res.get("numeric_contract") or ())
                if not contracts and relation in sem.EVIDENCE_RELATIONS:
                    contracts = _contract_for(cl)
                assessments.append({
                    "claim_id": cl.claim_id, "doc_id": doc.doc_id,
                    "part_id": str(res.get("part_id") or part["part_id"]),
                    "relation": relation,
                    "rationale": str(res.get("rationale") or "смысл совпадает"),
                    "quote": str(quote or ""),
                    "numeric_contract": contracts,
                    "origin_chain": str(res.get("origin_chain") or ""),
                    "material_role": str(res.get("material_role") or ""),
                    "publication_kind": str(res.get("publication_kind") or ""),
                })
        return sem.parse_assessment_payload(
            {"assessments": assessments, "documents": docs_out},
            claims=claims, documents=documents)

    return assess


async def _retrieve(plan, aggregator, *, fetch=_offline_fetch,
                    assessor=None, **kw):
    if "limits" not in kw:
        kw["limits"] = _off_limits()
    return await fsp.run_retrieval(
        plan, aggregator=aggregator, fetch_text=fetch,
        semantic_assessor=assessor, **kw)


def _checked(run) -> orch.CheckedVerdict:
    """Тот же egress-переход, что делает оркестратор."""
    refs = tuple(
        orch.EvidenceRef(evidence_id=str(r.get("evidence_id") or ""),
                         url=r.get("url"),
                         support=str(r.get("support") or ""),
                         source_kind=str(r.get("source_kind") or "secondary"),
                         published_at=r.get("published_at"),
                         claims=((str(r.get("claim_part")),)
                                 if r.get("claim_part") else ()))
        for r in (run.evidence_rows or ()))
    return orch.CheckedVerdict(
        verdict_text=run.verdict_text or "Вердикт.",
        route="envelope_temporal",
        factual_verdict=run.verdict.factual_verdict,
        temporal_status=run.verdict.temporal_status,
        evaluated_period=run.verdict.evaluated_period,
        uncertainty=run.verdict.uncertainty,
        evidence=orch.EvidenceMap(refs=refs,
                                 allowlist=tuple(r.evidence_id
                                                 for r in refs)),
        reason_code=run.verdict.reason,
        fallback_used=run.fallback_used,
        evidence_refs=tuple(run.verdict.evidence_refs or ()),
        parts=tuple(run.verdict.parts or ()))


def _publish(verdict: orch.CheckedVerdict, *, allow_critique: bool = True,
             notice: str = "") -> str:
    presentation = orch.build_presentation(verdict, notice=notice)
    return fr.render_factcheck(presentation, verdict,
                               allow_critique=allow_critique).text


def _publish_fallback(verdict: orch.CheckedVerdict, *,
                      allow_critique: bool = True) -> str:
    """Публикация при ПУСТОМ теле Writer'а (verify-blocks отсутствуют)."""
    unc = {k: v for k, v in (verdict.uncertainty or {}).items()
           if k != "verified_blocks"}
    clean = dataclasses.replace(verdict, uncertainty=unc)
    presentation = orch.build_presentation(clean)
    return fr.render_factcheck(
        dataclasses.replace(presentation, text=""), clean,
        allow_critique=allow_critique).text


def _hrefs(markup: str) -> list[str]:
    return re.findall(r'href="([^"]+)"', markup)


def asyncio_run(coro):
    import asyncio
    return asyncio.run(coro)


# ═══ 1. Составная новость: попытка у КАЖДОЙ части ═══════════════════════════

@pytest.mark.asyncio
async def test_sc1_every_claim_gets_a_search_attempt(planner_on):
    plan = _plan(*CLAIM_MARKETS)
    assert plan is not None and len(plan.claims) == 6
    assert len(plan.queries) >= 6
    assert len({q.claim_id for q in plan.queries}) == 6

    agg = RoutedAggregator()
    needle_by_claim = {
        "c1": "мировые", "c2": "s&p", "c3": "nasdaq",
        "c4": "золото", "c5": "биткоин", "c6": "alphabet"}

    def rule(cl, doc, part):
        needle = needle_by_claim.get(cl.claim_id, "")
        if needle and needle in str(doc.support or "").lower():
            return {"relation": "support", "quote": part["text"],
                    "rationale": "смысл совпадает"}
        return {"relation": "no_relation", "rationale": "другой тезис"}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    assert len(outcome.claims) == 6
    for cov in outcome.claims:
        assert cov.queries_count >= 1
        assert cov.search_status in (fsp.CLAIM_SEARCH_SEARCHED,
                                     fsp.CLAIM_SEARCH_SOURCE_READ)
    summary = outcome.coverage_summary()
    assert summary["total_claims"] == 6
    assert summary["claims_searched"] == 6
    assert summary["claims_with_direct_evidence"] == 6
    urls_by_claim = {cov.claim.claim_id: {e.url for e in cov.evidence}
                     for cov in outcome.claims}
    assert all(urls_by_claim.values())
    assert len({u for urls in urls_by_claim.values() for u in urls}) >= 6
    for ref in outcome.evidence_map.refs:
        assert ref.url and ref.claims, "у ссылки нет claim-привязки"
    assert outcome.coverage_summary()["refine_calls"] == 0


# ═══ 1b. Refinement: модель задаёт уточнение для непокрытой части ═══════════

@pytest.mark.asyncio
async def test_adaptive_refinement_only_for_uncovered_claim(planner_on):
    units = ("Индекс упал на 2,1%.", "Nasdaq потерял 3,4%.")
    scope = _scope(*units, queries=(
        sem.ScopeQuery(text=units[0], purpose="base", public_safe=True,
                       claim_ids=("c1",)),
        sem.ScopeQuery(text="Индекс упал на 2,1% уточнение",
                       purpose="alternative", public_safe=True,
                       claim_ids=("c1",)),
        sem.ScopeQuery(text=units[1], purpose="base", public_safe=True,
                       claim_ids=("c2",)),
    ))
    plan = _plan_from_scope(scope, " ".join(units))
    base_queries = {q.text for q in plan.queries
                    if q.purpose == fsp.QUERY_PURPOSE_BASE}
    refine_queries = {q.text for q in plan.queries
                      if q.purpose == fsp.QUERY_PURPOSE_REFINE}
    assert len(base_queries) == 2 and len(refine_queries) == 1

    block_index = ("Индекс упал на 2,1% в среду\n"
                   "Торги закрылись снижением\n"
                   "https://markets.example.com/index")

    class FirstEmpty:
        def __init__(self):
            self.calls: list[str] = []

        async def search(self, query, max_symbols=None, **kw):
            self.calls.append(query)
            trace = kw.get("trace")
            if trace is not None:
                trace["provider"] = "fake"
                if query in base_queries:
                    trace["attempts"] = [{
                        "provider": "fake", "outcome": "empty",
                        "reason": "empty_results"}]
                else:
                    trace["attempts"] = [{"provider": "fake",
                                          "outcome": "ok",
                                          "reason": "ok"}]
            if query in base_queries:
                return ""
            return block_index

    async def fetch(url, max_bytes=None, timeout=None):
        return ("<html><body><p>Индекс упал на 2,1% в среду. "
                "Торги закрылись снижением.</p></body></html>")

    def rule(cl, doc, part):
        if cl.claim_id == "c1" and "индекс" in doc.support.lower():
            return {"relation": "support", "quote": part["text"]}
        return {"relation": "no_relation", "rationale": "не относится"}

    agg = FirstEmpty()
    outcome = await _retrieve(plan, agg, fetch=fetch,
                              assessor=_assessor(rule))
    assert outcome.refine_calls >= 1
    assert len(agg.calls) > len(base_queries)
    assert len(agg.calls) == len(set(agg.calls))
    by_id = {cov.claim.claim_id: cov for cov in outcome.claims}
    assert by_id["c1"].evidence
    assert by_id["c1"].status_detail == fsp.CLAIM_STATUS_VERIFIED
    assert by_id["c2"].status_detail == fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES


# ═══ 2. 4 подтверждены, 2 нет → не общий insufficient ═══════════════════════

@pytest.mark.asyncio
async def test_sc2_four_confirmed_two_concrete_gaps(planner_on):
    units = CLAIM_MARKETS
    specs = [{} for _ in units]
    specs[5] = {"numeric_assertions": (ASSERT_658,)}
    plan = _plan(*units, specs=specs)
    routes = tuple(r for r in MARKET_ROUTES if r[0] != "мировые")
    routes = tuple((n, (BLOCK_ALPHABET_NO_NUMBER if n == "alphabet" else b))
                   for n, b in routes)
    agg = RoutedAggregator(routes, fail_needles=("мировые",))
    needle_by_claim = {
        "c2": "s&p", "c3": "nasdaq", "c4": "золото",
        "c5": "биткоин", "c6": "alphabet"}

    def rule(cl, doc, part):
        if cl.claim_id == "c1":
            # поиск c1 не дал материалов — модель не оценивает чужие docs
            return None
        needle = needle_by_claim.get(cl.claim_id, "")
        if needle and needle in str(doc.support or "").lower():
            return {"relation": "support", "quote": part["text"]}
        return {"relation": "no_relation", "rationale": "не относится"}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))

    by_id = {cov.claim.claim_id: cov for cov in outcome.claims}
    assert by_id["c1"].search_status == fsp.CLAIM_SEARCH_PROVIDER_FAILED
    # c6: числа 658 в источнике нет → numeric integrity не пропускает support
    assert by_id["c6"].outcome != fsp.CLAIM_OUTCOME_CONFIRMED
    assert "число/сумма" in by_id["c6"].gap_note or "числовое" in by_id["c6"].gap_note

    verdict_payload = {
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "current",
        "parts": [
            {"part_id": f"p{i}", "text": units[i],
             "factual_verdict": "supported",
             "evidence_refs": []}
            for i in (2, 3, 4)],
    }
    llm = StyleLLM(verdict=verdict_payload,
                   text="Четыре пункта сходится. По Alphabet суммы нет.")
    run, _llm = await _run_service(outcome, units=units, llm=llm)

    parts = {str(p.get("claim_id")): p for p in (run.verdict.parts or ())
             if p.get("claim_id")}
    supported = [p for p in parts.values()
                 if p.get("factual_verdict") == "supported"]
    assert len(supported) == 4, parts
    assert run.verdict.factual_verdict == "insufficient_evidence"
    assert parts["c1"]["status_detail"] == fsp.CLAIM_STATUS_PROVIDER_ERROR
    assert parts["c6"]["factual_verdict"] == "insufficient_evidence"
    assert "технический сбой" in parts["c1"]["gap_note"]
    assert "число/сумма" in parts["c6"]["gap_note"] or "числовое" in parts["c6"]["gap_note"]

    markup = _publish_fallback(_checked(run))
    visible = fr.visible_text(markup)
    assert "число/сумма" in visible or "числовое" in visible
    assert "технический сбой" in visible
    assert visible.lower().count("данных недостаточно") <= 2


# ═══ 3. Золото при тезисе об Alphabet — off-topic не привязан ══════════════

@pytest.mark.asyncio
async def test_sc3_off_topic_source_not_bound_to_claim(planner_on):
    unit = "Alphabet (GOOGL) потерял $658 млрд капитализации."
    specs = [{"numeric_assertions": (ASSERT_658,)}]
    plan = _plan(unit, specs=specs)
    agg = RoutedAggregator((), default=BLOCK_GOLD)

    def rule(cl, doc, part):
        return {"relation": "context",
                "rationale": "статья о золоте, не о капитализации Alphabet"}

    async def fetch(url, max_bytes=None, timeout=None):
        return ("<html><body><p>Золото подорожало до 4200 долларов "
                "за унцию. Драгметалл обновил максимум.</p></body></html>")

    outcome = await _retrieve(
        plan, agg, fetch=fetch, assessor=_assessor(rule))
    cov = outcome.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT
    assert cov.status_detail in (fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
                                 fsp.CLAIM_STATUS_EXACT_NUMBER)
    assert cov.citation_ids == ()
    assert not cov.displayable_evidence
    # внутренний provenance не дропается, но публичный ответ его не показывает
    assert outcome.evidence_map is not None
    assert orch._off_topic_evidence_urls(outcome) == {
        "https://metals.example.com/gold"}
    assert cov.gap_note and "источники" in cov.gap_note
    verdict = orch.CheckedVerdict(
        verdict_text="Про капитализацию подтверждений нет.",
        route="envelope_temporal",
        factual_verdict="insufficient_evidence",
        parts=({"part_id": "c1", "claim_id": "c1", "text": unit,
                "factual_verdict": "insufficient_evidence",
                "evidence_refs": []},))
    markup = _publish_fallback(verdict)
    assert "metals.example.com" not in markup
    assert not _hrefs(markup)


# ═══ 4. Русский пересказ с английским именем/тикером ═══════════════════════

def test_sc4_foreign_name_produces_english_query(planner_on):
    unit = ("В пересказе пишут, что акции Alphabet (GOOGL) обвалились "
            "после отчёта.")
    fragments = sem.build_source_fragments(unit)
    payload = {
        "claims": [{
            "fragment_ids": ["src-1"], "text": unit,
            "foreign_terms": ["Alphabet", "GOOGL"]}],
        "exclusions": [],
        "queries": [{
            "text": "Alphabet GOOGL shares fell after report",
            "purpose": "base", "public_safe": True,
            "claim_ids": ["c1"]}],
        "public_search_blocked": False,
    }
    scope = sem.parse_scope_payload(payload, fragments=fragments,
                                    material_text=unit)
    claim = scope.claims[0]
    assert set(claim.foreign_terms) == {"Alphabet", "GOOGL"}
    plan = _plan_from_scope(scope, unit)
    assert plan.claims[0].foreign_terms == ("Alphabet", "GOOGL")
    latin_queries = [q.text for q in plan.queries
                     if "alphabet" in q.text.lower()
                     and "googl" in q.text.lower()]
    assert latin_queries
    query = latin_queries[0]
    latin_chars = sum(1 for ch in query if ch.isascii() and ch.isalpha())
    assert latin_chars >= len(query) / 2
    assert query.lower() != unit.lower()
    # Law01: без модели foreign_terms не придумываются лексическим regex
    scope_no_terms = sem.parse_scope_payload(
        {"claims": [{"fragment_ids": ["src-1"], "text": unit}],
         "exclusions": [], "queries": [{"text": unit, "purpose": "base",
                                        "public_safe": True}]},
        fragments=fragments, material_text=unit)
    assert scope_no_terms.claims[0].foreign_terms == ()


# ═══ 5. Дата статьи ≠ дата события ═════════════════════════════════════════

@pytest.mark.asyncio
async def test_sc5_stale_article_not_fresh_confirmation(planner_on):
    unit = "30 октября 2026 года акции Alphabet (GOOGL) упали на 5%."
    fragments = sem.build_source_fragments(unit)
    scope = sem.parse_scope_payload({
        "claims": [{
            "fragment_ids": ["src-1"], "text": unit,
            "period": "30 октября 2026",
            "period_from": "2026-10-30",
            "period_precision": "day",
            "event_at": "2026-10-30"}],
        "exclusions": [],
        "queries": [{"text": "Alphabet GOOGL 30 октября 2026 акции",
                     "purpose": "base", "public_safe": True,
                     "claim_ids": ["c1"]}],
    }, fragments=fragments, material_text=unit)
    claim = scope.claims[0]
    assert "30" in claim.period and "октября" in claim.period
    assert claim.event_at is not None
    plan = _plan_from_scope(scope, unit)
    assert "30" in plan.claims[0].timeframe
    assert plan.claims[0].event_at is not None
    assert any("30" in q.text for q in plan.queries)

    old_html = ('<html><head><meta property="article:published_time" '
                'content="2020-01-05T08:00:00+00:00"></head><body><p>'
                'Alphabet (GOOGL) shares fell on October 30, 2020 after the '
                'report: the market value dropped sharply that day.</p>'
                '</body></html>')

    async def fake_fetch(url, max_bytes=None, timeout=None):
        return old_html

    snippet = ("Alphabet (GOOGL) shares fell on October 30\n"
               "Market recap of the sell-off\n"
               "https://markets.example.com/alphabet-old")
    agg = RoutedAggregator((("alphabet", snippet),))

    def rule(cl, doc, part):
        return {"relation": "context",
                "rationale": "статья 2020 года старше события 2026 года; "
                             "устаревшая публикация не подтверждает событие"}

    outcome = await _retrieve(plan, agg, fetch=fake_fetch,
                              assessor=_assessor(rule))
    cov = outcome.claims[0]
    assert cov.status_detail != fsp.CLAIM_STATUS_VERIFIED
    assert cov.gap_note and "источники" in cov.gap_note
    assert not cov.displayable_evidence
    # provenance даты сохранён (не подменён датой запуска)
    ref = outcome.documents[0]
    assert ref.opened is True
    assert outcome.evidence_map.refs
    assert outcome.evidence_map.refs[0].published_at is not None
    assert int(outcome.evidence_map.refs[0].published_at) < 1700000000
    # контекстная оценка остаётся внутренним provenance, но не доказательством
    assert all(e.role == "background_only" for e in cov.evidence)
    assert cov.citation_ids == ()
    off_urls = orch._off_topic_evidence_urls(outcome)
    assert "https://markets.example.com/alphabet-old" in off_urls
    refs = tuple(r for r in outcome.evidence_map.refs
                 if str(r.url or "") not in off_urls)
    verdict = dataclasses.replace(
        _verdict_only(outcome),
        evidence=orch.EvidenceMap(
            refs=refs, allowlist=tuple(r.evidence_id for r in refs)))
    markup = _publish_fallback(verdict)
    assert "alphabet-old" not in " ".join(_hrefs(markup))


def _verdict_only(outcome) -> orch.CheckedVerdict:
    """Минимальный вердикт из покрытия (без LLM) для проверок рендера."""
    return orch.CheckedVerdict(
        verdict_text="Источник оказался старше заявленного события.",
        route="envelope_temporal", factual_verdict="insufficient_evidence",
        parts=tuple({
            "part_id": c.claim.claim_id,
            "claim_id": c.claim.claim_id,
            "text": c.claim.text,
            "factual_verdict": fsp.CLAIM_OUTCOME_TO_VERDICT.get(
                c.outcome, "insufficient_evidence"),
            "evidence_refs": list(c.citation_ids),
            "gap_note": c.gap_note,
            "status_detail": c.status_detail,
            "search_status": c.search_status,
        } for c in outcome.claims),
        evidence=outcome.evidence_map or orch.EvidenceMap())


# ═══ 6. Заголовок о падении индекса ≠ $658 млрд ════════════════════════════

@pytest.mark.asyncio
async def test_sc6_index_drop_headline_does_not_confirm_market_cap(planner_on):
    assert "658" not in BLOCK_SP
    units = ("Индекс S&P 500 упал 30 октября 2026 года.",
             "Alphabet (GOOGL) потеряла $658 млрд капитализации.")
    specs = [{}, {"numeric_assertions": (ASSERT_658,)}]
    plan = _plan(*units, specs=specs)
    agg = RoutedAggregator((("s&p", BLOCK_SP),
                            ("alphabet", BLOCK_ALPHABET_NO_NUMBER)))

    def rule(cl, doc, part):
        if cl.claim_id == "c1":
            if "sp500" in str(doc.url or ""):
                return {"relation": "support", "quote": part["text"]}
            return {"relation": "no_relation", "rationale": "другой тезис"}
        # модель ошибочно пытается подтвердить $658 млрд заголовком без суммы
        return {"relation": "support", "quote": part["text"],
                "rationale": "заголовок про Alphabet"}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    by_id = {cov.claim.claim_id: cov for cov in outcome.claims}
    assert by_id["c1"].status_detail == fsp.CLAIM_STATUS_VERIFIED
    assert by_id["c2"].outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT
    assert by_id["c2"].status_detail in (
        fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES, fsp.CLAIM_STATUS_EXACT_NUMBER)
    assert "число/сумма" in by_id["c2"].gap_note or "числовое" in by_id["c2"].gap_note
    assert {e.url for e in by_id["c1"].evidence} == {
        "https://markets.example.com/sp500"}
    assert not by_id["c2"].displayable_evidence

    verdict = _verdict_only(outcome)
    visible = fr.visible_text(_publish_fallback(verdict))
    assert "число/сумма" in visible or "числовое" in visible
    assert "Индекс" in visible and "капитализации" in visible

    # Даже если модель назовёт сумму подтверждённой, coverage сервера
    # (numeric integrity) не даёт положительный вердикт по c2.
    llm = StyleLLM(verdict={
        "factual_verdict": "supported", "temporal_status": "current",
        "parts": [{"part_id": "c2", "text": units[1],
                   "factual_verdict": "supported",
                   "evidence_refs": []}]})
    run, _llm = await _run_service(outcome, units=units, llm=llm)
    part = next(p for p in run.verdict.parts if p.get("claim_id") == "c2")
    assert part["factual_verdict"] == "insufficient_evidence"
    assert "число/сумма" in part["gap_note"] or "числовое" in part["gap_note"]
    assert run.verdict.factual_verdict != "supported"


# ═══ 7. Противоречивые данные ═════════════════════════════════════════════

@pytest.mark.asyncio
async def test_sc7_conflicting_sources_explained(planner_on):
    unit = "Nasdaq упал 3,4% 30 октября 2026 года."
    specs = [{"numeric_assertions": (ASSERT_NASDAQ_34,)}]
    plan = _plan(unit, specs=specs)
    blocks = ("Nasdaq fell 3.4% initially on October 30\n"
              "Tech sell-off deepened in New York\n"
              "https://markets.example.com/nasdaq-a\n\n"
              "Nasdaq fell 3.4% initially but later revisions showed 2.8%\n"
              "Markets rechecked the figure\n"
              "https://markets.example.com/nasdaq-b")
    agg = RoutedAggregator((("nasdaq", blocks),))

    def rule(cl, doc, part):
        if "nasdaq-a" in str(doc.url or ""):
            return {"relation": "support", "quote": part["text"],
                    "rationale": "первичная оценка совпадает"}
        return {"relation": "refute", "quote": part["text"],
                "rationale": "источники расходятся: 2.8% против 3.4%",
                "numeric_contract": [dict(ASSERT_NASDAQ_34)]}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    cov = outcome.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_CONFLICTING
    assert cov.status_detail == fsp.CLAIM_STATUS_CONFLICTING
    assert "расходятся" in cov.gap_note
    assert len(cov.evidence) >= 2
    verdict = _verdict_only(outcome)
    verdict = dataclasses.replace(verdict, factual_verdict="mixed")
    visible = fr.visible_text(_publish_fallback(verdict))
    assert "расходятся" in visible


# ═══ 8. Провайдер/дедлайн: не «данных нет» ═════════════════════════════════

@pytest.mark.asyncio
async def test_sc8_provider_and_deadline_are_technical(planner_on):
    units = ("Индекс S&P 500 упал 30 октября 2026 года.",
             "Nasdaq вырос на 2% в тот же день.",
             "Золото подорожало до 4200 долларов за унцию.")
    plan = _plan(*units)
    agg = RoutedAggregator((("s&p", BLOCK_SP),),
                           fail_needles=("nasdaq",),
                           slow_needles=("золото",), sleep=0.01)

    def rule(cl, doc, part):
        if cl.claim_id == "c1" and "s&p" in str(doc.support or "").lower():
            return {"relation": "support", "quote": part["text"]}
        return None

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule),
        budget_seconds=0.5)
    by_id = {cov.claim.claim_id: cov for cov in outcome.claims}
    assert by_id["c1"].status_detail == fsp.CLAIM_STATUS_VERIFIED
    assert by_id["c2"].search_status == fsp.CLAIM_SEARCH_PROVIDER_FAILED
    assert by_id["c2"].status_detail == fsp.CLAIM_STATUS_PROVIDER_ERROR
    assert "технический сбой" in by_id["c2"].gap_note
    assert by_id["c3"].status_detail in (
        fsp.CLAIM_STATUS_DEADLINE, fsp.CLAIM_STATUS_PROVIDER_TIMEOUT,
        fsp.CLAIM_STATUS_PROVIDER_ERROR)
    deadline_claims = [cov for cov in outcome.claims
                       if cov.status_detail == fsp.CLAIM_STATUS_DEADLINE
                       or cov.search_status == fsp.CLAIM_SEARCH_DEADLINE]
    assert outcome.coverage_summary()[
        "claims_unchecked_due_to_deadline"] == len(deadline_claims)

    verdict = _verdict_only(outcome)
    verdict = dataclasses.replace(verdict, factual_verdict="mixed")
    markup = _publish_fallback(verdict)
    visible = fr.visible_text(markup)
    assert ("технический сбой" in visible
            or "лимит времени" in visible)
    assert "данных недостаточно" not in visible
    assert "в интернете данных нет" not in visible.lower()
    assert any("markets.example.com/sp500" in url for url in _hrefs(markup))

    # Отдельный жёсткий дедлайн: часть не исчезает молча и помечена лимитом.
    plan_dl = _plan("Золото подорожало до 4200 долларов за унцию.")
    agg_dl = RoutedAggregator((), default=BLOCK_GOLD,
                              slow_needles=("золото",), sleep=0.05)
    out_dl = await _retrieve(
        plan_dl, agg_dl, assessor=_assessor(rule), budget_seconds=0.01)
    cov_dl = out_dl.claims[0]
    assert cov_dl.status_detail in (
        fsp.CLAIM_STATUS_DEADLINE, fsp.CLAIM_STATUS_PROVIDER_TIMEOUT)
    assert out_dl.coverage_summary()[
        "claims_unchecked_due_to_deadline"] == len(
            [c for c in out_dl.claims
             if c.status_detail == fsp.CLAIM_STATUS_DEADLINE
             or c.search_status == fsp.CLAIM_SEARCH_DEADLINE])


@pytest.mark.asyncio
async def test_provider_failure_status_detail_not_masked_by_other_docs(
        planner_on):
    units = CLAIM_MARKETS[:2]
    plan = _plan(*units)
    agg = RoutedAggregator((("s&p", BLOCK_SP),), fail_needles=("мировые",))

    def rule(cl, doc, part):
        if cl.claim_id == "c1":
            return {"relation": "no_relation", "rationale": "другой тезис"}
        return {"relation": "support", "quote": part["text"]}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    c1 = next(c for c in outcome.claims if c.claim.claim_id == "c1")
    assert c1.search_status == fsp.CLAIM_SEARCH_PROVIDER_FAILED
    assert c1.status_detail == fsp.CLAIM_STATUS_PROVIDER_ERROR
    assert c1.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
    assert "технический сбой" in c1.gap_note


@pytest.mark.asyncio
async def test_provider_timeout_status_detail_not_masked_by_other_docs(
        planner_on):
    units = CLAIM_MARKETS[:2]
    plan = _plan(*units)
    agg = RoutedAggregator((("s&p", BLOCK_SP),), slow_needles=("мировые",),
                           sleep=0.001)

    def rule(cl, doc, part):
        if cl.claim_id == "c1":
            return {"relation": "no_relation", "rationale": "другой тезис"}
        return {"relation": "support", "quote": part["text"]}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    c1 = next(c for c in outcome.claims if c.claim.claim_id == "c1")
    assert c1.search_status == fsp.CLAIM_SEARCH_PROVIDER_FAILED
    assert c1.status_detail == fsp.CLAIM_STATUS_PROVIDER_TIMEOUT
    assert c1.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
    assert "не ответил вовремя" in c1.gap_note


@pytest.mark.asyncio
async def test_provider_failure_not_masked_by_context_document(planner_on):
    units = CLAIM_MARKETS[:2]
    plan = _plan(*units)
    agg = RoutedAggregator((("s&p", BLOCK_SP),), fail_needles=("мировые",))

    def rule(cl, doc, part):
        if cl.claim_id == "c1":
            return {"relation": "context", "rationale": "фон без вердикта"}
        return {"relation": "support", "quote": part["text"]}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    c1 = next(c for c in outcome.claims if c.claim.claim_id == "c1")
    assert c1.search_status == fsp.CLAIM_SEARCH_PROVIDER_FAILED
    assert c1.status_detail == fsp.CLAIM_STATUS_PROVIDER_ERROR
    assert c1.outcome == fsp.CLAIM_OUTCOME_TECHNICAL
    assert "технический сбой" in c1.gap_note
    assert all(e.role == sa.EVIDENCE_ROLE_BACKGROUND
               for e in c1.evidence)


# ═══ 9. Полный пакет источников ════════════════════════════════════════════

@pytest.mark.asyncio
async def test_sc9_displayed_links_are_real_refs_of_this_run(planner_on):
    plan = _plan(*CLAIM_MARKETS)
    agg = RoutedAggregator()
    needle_by_claim = {
        "c1": "мировые", "c2": "s&p", "c3": "nasdaq",
        "c4": "золото", "c5": "биткоин", "c6": "alphabet"}

    def rule(cl, doc, part):
        needle = needle_by_claim.get(cl.claim_id, "")
        if needle and needle in str(doc.support or "").lower():
            return {"relation": "support", "quote": part["text"]}
        return {"relation": "no_relation", "rationale": "другой тезис"}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    run, _llm = await _run_service(outcome)
    checked = _checked(run)
    markup = _publish(checked)
    hrefs = _hrefs(markup)
    known = {ref.url for ref in checked.evidence.refs if ref.url}
    assert hrefs
    assert set(hrefs) <= known, "в разметке ссылка не из EvidenceMap прогона"
    bound = {p.get("claim_id"): set(p.get("evidence_refs") or ())
             for p in checked.parts if p.get("claim_id")}
    refs_by_id = {r.evidence_id: r for r in checked.evidence.refs}
    for claim_id, ids in bound.items():
        for evidence_id in ids:
            ref = refs_by_id[evidence_id]
            assert claim_id in (ref.claims or ()), (
                "ссылка показана рядом с чужим тезисом")
    assert checked.evidence.refs
    for ref in checked.evidence.refs:
        assert ref.claims, "ссылка без claim-привязки не должна попадать в ответ"
    assert outcome.off_topic_sources_dropped == 0


# ═══ 10. Частичный вердикт, стиль включён ══════════════════════════════════

@pytest.mark.asyncio
async def test_sc10_partial_verdict_live_style_within_structure(
        planner_on, monkeypatch):
    assert critique_section_default() is True
    units = ("Индекс S&P 500 упал 30 октября 2026 года.",
             "Alphabet потеряла $658 млрд капитализации.")
    specs = [{}, {}]
    plan = _plan(*units, specs=specs)
    _agg = RoutedAggregator((("s&p", BLOCK_SP),
                             ("alphabet", BLOCK_ALPHABET_NO_NUMBER)))

    def rule(cl, doc, part):
        if cl.claim_id == "c1":
            return {"relation": "support", "quote": part["text"]}
        return {"relation": "context",
                "rationale": "сумма/число не подтверждена источником"}

    outcome = await _retrieve(
        plan, _agg, fetch=_open_blocks(_agg), assessor=_assessor(rule))
    writer = (
        "Коротко: индекс действительно просел, а вот сумма потерь — фантазия.\n\n"
        "S&P 500 в тот день упал, это подтверждается источником.\n\n"
        + HEADING + ": сумму в 658 миллиардов автор просто придумал, "
        "ни один источник её не даёт.")
    llm = StyleLLM(verdict={
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "current",
        "parts": [{"part_id": "c1", "text": units[0],
                   "factual_verdict": "supported", "evidence_refs": [],
                   "evidence_quotes": {
                       f"ev-{i}": "S&P 500 falls 2.1% on October 30"
                       for i in range(1, 9)}}]},
        text=writer)
    run, llm = await _run_service(outcome, units=units, llm=llm)

    system = llm.system_of("temporal_verbalize")
    assert DIRECTIVE not in system
    assert "начинается строкой ровно так" not in system
    payload = llm.user_of("temporal_verbalize")
    assert "claims" in payload and "658" in payload

    verdict = _checked(run)
    assert verdict.factual_verdict == "insufficient_evidence"
    markup = _publish(verdict)
    visible = fr.visible_text(markup)
    assert visible.index("Коротко") < visible.index(HEADING)
    assert "По утверждениям:" not in visible
    fallback_visible = fr.visible_text(_publish_fallback(verdict))
    assert "не подтверждают" in fallback_visible
    assert "<b>Недостаточно данных для проверки</b>" not in markup
    assert "<a href=" in markup or "<i>" in markup
    assert set(_hrefs(markup)) <= {r.url for r in verdict.evidence.refs}
    supported = [p for p in verdict.parts
                 if p.get("factual_verdict") == "supported"]
    assert len(supported) == 1


# ═══ 11. Стиль выключен/иная настройка + fallback ══════════════════════════

@pytest.mark.asyncio
async def test_sc11_style_isolation_and_fallback(planner_on, monkeypatch):
    from services import chat_params

    async def fake_param(chat_id, key, default):
        if int(chat_id) == -1001:
            return False, "chat"
        if int(chat_id) == -1002:
            return True, "chat"
        return default, "factory"

    monkeypatch.setattr(chat_params, "get_chat_param_sourced", fake_param)
    assert (await resolve_critique_section(-1001))[0] is False
    assert (await resolve_critique_section(-1002))[0] is True
    assert (await resolve_critique_section(-1003))[0] is critique_section_default()

    verdict = orch.CheckedVerdict(
        verdict_text="Разбор.\n\n" + HEADING + ": автор наврал с суммой.",
        route="envelope_temporal", factual_verdict="mixed",
        parts=({"part_id": "p1", "text": "тезис",
                "factual_verdict": "insufficient_evidence",
                "evidence_refs": []},))
    stripped = await orch._apply_critique_section_setting(-1001, verdict)
    assert HEADING not in stripped.verdict_text
    assert "Разбор." in stripped.verdict_text
    kept = await orch._apply_critique_section_setting(-1002, verdict)
    assert HEADING in kept.verdict_text

    assert fp.critique_policy_for_verdict(
        factual_verdict="unsupported-unknown", fallback_used=True) == \
        fp.CRITIQUE_POLICY_FORBIDDEN
    assert fp.critique_policy_for_verdict(
        factual_verdict="insufficient_evidence",
        reason_code="deadline_exceeded") == fp.CRITIQUE_POLICY_FORBIDDEN

    units = ("Индекс S&P 500 упал 30 октября 2026 года.",)
    plan = _plan(*units)
    outcome = await _retrieve(
        plan, RoutedAggregator((("s&p", BLOCK_SP),)))
    llm = StyleLLM(verdict=_NO_VERDICT, text="")
    run, llm = await _run_service(outcome, units=units, llm=llm)
    assert run.fallback_used is True
    assert HEADING not in llm.systems()
    fallback_text = (run.verdict_text or "").lower()
    assert "подтверждается" not in fallback_text
    assert "источник подтверждает" not in fallback_text


# ═══ 12. Доставка и кеш ════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_sc12_delivery_split_and_no_stale_links(planner_on):
    plan = _plan(*CLAIM_MARKETS)
    agg = RoutedAggregator()
    needle_by_claim = {
        "c1": "мировые", "c2": "s&p", "c3": "nasdaq",
        "c4": "золото", "c5": "биткоин", "c6": "alphabet"}

    def rule(cl, doc, part):
        needle = needle_by_claim.get(cl.claim_id, "")
        if needle and needle in str(doc.support or "").lower():
            return {"relation": "support", "quote": part["text"]}
        return {"relation": "no_relation", "rationale": "другой тезис"}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    run, _llm = await _run_service(outcome)
    checked = _checked(run)
    first = _publish(checked)
    second = _publish(checked)
    assert first == second
    presentation = orch.build_presentation(checked)
    presentation = dataclasses.replace(
        presentation,
        links=presentation.links + ("https://old.example.org/stale",))
    markup = fr.render_factcheck(presentation, checked).text
    assert "old.example.org" not in markup

    chunks = fr.split_entity_safe(first, limit=300)
    assert len(chunks) > 1
    for chunk in chunks:
        assert len(chunk) <= 300
        for tag in ("b", "i", "a"):
            assert chunk.count(f"<{tag}") == chunk.count(f"</{tag}>")
    assert sum(chunk.count('href="') for chunk in chunks) == first.count('href="')
    assert checked.cache_hit is False
    assert "cache" not in fr.visible_text(first).lower()


# ═══ §6: телеметрия покрытия и подачи ═════════════════════════════════════

@pytest.mark.asyncio
async def test_telemetry_claim_trace_and_turn_summary(planner_on, caplog):
    import logging
    plan = _plan(*CLAIM_MARKETS)
    agg = RoutedAggregator()

    def rule(cl, doc, part):
        return {"relation": "support", "quote": part["text"]}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    run, _llm = await _run_service(outcome)
    checked = _checked(run)
    with caplog.at_level(logging.INFO,
                         logger="services.factcheck_orchestrator"):
        fields = await orch._emit_claim_coverage(
            chat_id=CHAT_ID, outcome=outcome, verdict=checked,
            verbalizer_path="envelope_temporal", renderer_path="telegram_html",
            critical_section_enabled=True, fallback_reason="")
    for key in ("total_claims", "claims_searched", "claims_with_direct_evidence",
                "claims_partial", "claims_unchecked_due_to_deadline",
                "off_topic_sources_dropped", "verbalizer_path", "renderer_path",
                "critical_section_enabled", "fallback_reason", "core_revision",
                "expression_revision", "style_revision"):
        assert key in fields, key
    assert fields["total_claims"] == 6
    lines = [r.getMessage() for r in caplog.records
             if "[factcheck_claims]" in r.getMessage()]
    assert lines and "chat=-100902" in lines[-1]
    assert "S&P" not in lines[-1] and "http" not in lines[-1]
    payload_rows = claim_payload_rows(outcome.claims)
    assert payload_rows and all("status" in row for row in payload_rows)
    assert CLAIM_STATUS_HUMAN["provider_error"]


# ═══ Reviewer fixes F1–F5 (ASAP-FC-EVIDENCE-STYLE-02, round 2) ═════════════

BLOCK_EVENT_ONLY = ("Alphabet (GOOGL) shares fell on October 30\n"
                    "Market wrap without the claimed figure\n"
                    "https://markets.example.com/wrap")
BLOCK_WRONG_SCALE = ("Alphabet (GOOGL) loses $658 million in market value\n"
                     "Shares fell as investors repriced the complex\n"
                     "https://markets.example.com/alphabet-mn")
BLOCK_ALPHABET_DOLLARS = (
    "Alphabet lost 658 billion dollars of market value\n"
    "Investors repriced the whole complex\n"
    "https://news.example.com/alphabet-dollars")


@pytest.mark.asyncio
async def test_review_f1a_units_must_match_scale(planner_on):
    unit = "Alphabet (GOOGL) потерял $658 млрд капитализации."
    specs = [{"numeric_assertions": (ASSERT_658,),
              "metrics": ("$658 млрд",), "units": ("$", "млрд")}]
    plan = _plan(unit, specs=specs)
    claim = plan.claims[0]
    assert claim.metrics == ("$658 млрд",)
    assert set(claim.units) == {"$", "млрд"}

    def wrong_scale_rule(cl, doc, part):
        return {"relation": "partial", "quote": part["text"],
                "rationale": "источники расходятся по масштабу: $658 million, а не млрд",
                "numeric_contract": [dict(ASSERT_658)]}

    outcome = await _retrieve(
        plan, RoutedAggregator((("alphabet", BLOCK_WRONG_SCALE),)),
        fetch=_open_blocks(RoutedAggregator(
            (("alphabet", BLOCK_WRONG_SCALE),))),
        assessor=_assessor(wrong_scale_rule))
    cov = outcome.claims[0]
    assert cov.outcome != fsp.CLAIM_OUTCOME_CONFIRMED
    assert cov.status_detail != fsp.CLAIM_STATUS_VERIFIED
    assert "число/сумма" in cov.gap_note or "числовое" in cov.gap_note
    run, _llm = await _run_service(outcome, units=(unit,))
    assert run.verdict.factual_verdict != "supported"
    visible = fr.visible_text(_publish_fallback(_checked(run)))
    assert "Подтверждается\n" not in visible
    assert "число/сумма" in visible or "числовое" in visible


@pytest.mark.asyncio
async def test_review_f1b_server_does_not_upgrade_insufficient(planner_on):
    unit = "Индекс S&P 500 упал 30 октября 2026 года."
    plan = _plan(unit)

    def context_rule(cl, doc, part):
        return {"relation": "context",
                "rationale": "источник не даёт основания для подтверждения"}

    outcome = await _retrieve(
        plan, RoutedAggregator((("s&p", BLOCK_SP),)),
        fetch=_open_blocks(RoutedAggregator((("s&p", BLOCK_SP),))),
        assessor=_assessor(context_rule))
    assert outcome.claims[0].outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT
    llm = StyleLLM(verdict={"factual_verdict": "insufficient_evidence",
                            "temporal_status": "current"})
    run, _llm = await _run_service(outcome, units=(unit,), llm=llm)
    assert run.verdict.factual_verdict == "insufficient_evidence"
    part = next(p for p in run.verdict.parts if p.get("claim_id") == "c1")
    assert part["factual_verdict"] == "insufficient_evidence"


@pytest.mark.asyncio
async def test_review_f1c_cause_requires_causal_link(planner_on):
    unit = "Индекс упал из-за отчёта Alphabet."
    specs = [{"claim_type": "cause"}]
    plan = _plan(unit, specs=specs)
    assert plan.claims[0].claim_type == fsp.CLAIM_TYPE_CAUSE
    no_cause_block = ("Индекс упал на 2,1% в среду\n"
                      "Торги закрылись снижением\n"
                      "https://markets.example.com/plain")
    with_cause_block = ("Индекс упал на 2,1% из-за слабого отчёта Alphabet\n"
                        "Торги закрылись снижением\n"
                        "https://markets.example.com/cause")

    def rule(cl, doc, part):
        if "из-за" in str(doc.support or "").lower():
            return {"relation": "support", "quote": part["text"]}
        return {"relation": "partial",
                "rationale": "тема падения есть, причинная связка не подтверждена"}

    plan_plain = _plan_from_scope(_scope(unit, specs=specs), unit)
    agg_plain = RoutedAggregator((("индекс", no_cause_block),))
    out_plain = await _retrieve(
        plan_plain, agg_plain, fetch=_open_blocks(agg_plain),
        assessor=_assessor(rule))
    assert out_plain.claims[0].outcome != fsp.CLAIM_OUTCOME_CONFIRMED
    assert out_plain.claims[0].status_detail == fsp.CLAIM_STATUS_PARTIAL

    agg_cause = RoutedAggregator((("индекс", with_cause_block),))
    out_cause = await _retrieve(
        plan, agg_cause, fetch=_open_blocks(agg_cause),
        assessor=_assessor(rule))
    assert out_cause.claims[0].outcome == fsp.CLAIM_OUTCOME_CONFIRMED


@pytest.mark.asyncio
async def test_review_f1d_direction_morphology(planner_on):
    unit = "Золото выросло до 4200 долларов за унцию."
    plan = _plan(unit)
    for body in ("Золото подешевело до 4000 долларов за унцию\nРынок металлов\n"
                 "https://metals.example.com/down",
                 "Золото снизилось до 4000 долларов за унцию\nРынок металлов\n"
                 "https://metals.example.com/fall"):
        agg = RoutedAggregator((("золото", body),))

        def rule(cl, doc, part):
            return {"relation": "refute", "quote": part["text"],
                    "rationale": "направление противоположное: снижение"}

        outcome = await _retrieve(
            plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
        assert outcome.claims[0].outcome == fsp.CLAIM_OUTCOME_REFUTED


@pytest.mark.asyncio
async def test_review_f1e_currency_words_in_sources(planner_on):
    unit = "Alphabet (GOOGL) потерял $658 млрд капитализации."
    specs = [{"numeric_assertions": (ASSERT_658,)}]
    plan = _plan(unit, specs=specs)

    def word_rule(cl, doc, part):
        return {"relation": "support", "quote": part["text"],
                "numeric_contract": [dict(ASSERT_658)]}

    agg = RoutedAggregator((("alphabet", BLOCK_ALPHABET_DOLLARS),))

    def rule(cl, doc, part):
        if "alphabet-dollars" in str(doc.url or ""):
            return word_rule(cl, doc, part)
        return word_rule(cl, doc, part)

    cov = (await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule)
    )).claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    assert cov.status_detail == fsp.CLAIM_STATUS_VERIFIED

    agg_both = RoutedAggregator((
        ("alphabet", BLOCK_ALPHABET + "\n\n" + BLOCK_ALPHABET_DOLLARS),))
    cov_both = (await _retrieve(
        plan, agg_both, fetch=_open_blocks(agg_both),
        assessor=_assessor(rule))).claims[0]
    assert {e.role for e in cov_both.evidence} == {sa.EVIDENCE_ROLE_SUPPORTS}
    assert cov_both.outcome == fsp.CLAIM_OUTCOME_CONFIRMED

    # Несовместимый масштаб в контракте источника отклоняется numeric integrity
    def wrong_scale_rule(cl, doc, part):
        bad = dict(ASSERT_658)
        bad["unit"] = "$ млн"
        return {"relation": "support", "quote": part["text"],
                "numeric_contract": [bad]}

    agg_bad = RoutedAggregator((("alphabet", BLOCK_WRONG_SCALE),))
    cov_bad = (await _retrieve(
        plan, agg_bad, fetch=_open_blocks(agg_bad),
        assessor=_assessor(wrong_scale_rule))).claims[0]
    assert cov_bad.outcome != fsp.CLAIM_OUTCOME_CONFIRMED
    assert "число/сумма" in cov_bad.gap_note or "числовое" in cov_bad.gap_note or "расходятся" in cov_bad.gap_note


@pytest.mark.asyncio
async def test_review_f2_diverging_estimates_become_conflicting(planner_on):
    unit = "Nasdaq упал 3,4% 30 октября 2026 года."
    plan = _plan(unit)
    blocks = ("Nasdaq fell 2.8% on October 30\n"
              "Tech sell-off deepened\n"
              "https://markets.example.com/a\n\n"
              "Nasdaq fell 3.1% on October 30\n"
              "Later revisions\n"
              "https://markets.example.com/b")
    agg = RoutedAggregator((("nasdaq", blocks),))

    def rule(cl, doc, part):
        return {"relation": "partial", "quote": part["text"],
                "rationale": "оценки расходятся с заявленными 3.4%"}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    cov = outcome.claims[0]
    # Обе расходящиеся оценки не замолчаны: частичное/неподтверждённое
    # покрытие с объяснением, а не «подтверждено» и не тихий выбор одной.
    assert cov.outcome == fsp.CLAIM_OUTCOME_PARTIAL
    assert cov.status_detail == fsp.CLAIM_STATUS_PARTIAL
    assert "расходятся" in cov.gap_note
    assert len(cov.evidence) >= 2
    visible = fr.visible_text(_publish_fallback(_verdict_only(outcome)))
    assert "расходятся" in visible


def _technical_verdict() -> orch.CheckedVerdict:
    return orch.CheckedVerdict(
        verdict_text="Поиск не дал материалов.",
        route="envelope_temporal", factual_verdict="insufficient_evidence",
        parts=(
            {"part_id": "p1", "text": "Индекс упал",
             "factual_verdict": "insufficient_evidence",
             "status_detail": "provider_error", "evidence_refs": []},
            {"part_id": "p2", "text": "Nasdaq вырос",
             "factual_verdict": "insufficient_evidence",
             "status_detail": "deadline_exceeded", "evidence_refs": []},
        ))


def test_review_f3_technical_failure_not_called_insufficient(planner_on):
    markup = _publish_fallback(_technical_verdict())
    visible = fr.visible_text(markup)
    assert "Проверка не завершена: поиск недоступен" in visible
    assert "Недостаточно данных для проверки" not in visible
    assert "данных недостаточно" not in visible
    assert "поиск не завершён: технический сбой" in visible
    assert "поиск не завершён: лимит времени" in visible


@pytest.mark.asyncio
async def test_review_f4_telemetry_has_no_texts_and_has_trace_id(
        planner_on, caplog):
    import logging
    plan = _plan(*CLAIM_MARKETS)
    agg = RoutedAggregator()

    def rule(cl, doc, part):
        return {"relation": "support", "quote": part["text"]}

    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(agg), assessor=_assessor(rule))
    run, _llm = await _run_service(outcome)
    checked = _checked(run)
    with caplog.at_level(logging.INFO, logger="services.mca_events"):
        await orch._emit_claim_coverage(
            chat_id=CHAT_ID, outcome=outcome, verdict=checked,
            verbalizer_path="envelope_temporal", renderer_path="telegram_html",
            critical_section_enabled=True, trace_id="tr-f4-1",
            pipeline_run_id="tr-f4-1")
    event_lines = [r.getMessage() for r in caplog.records
                   if "mca_event=factcheck_claims" in r.getMessage()]
    assert event_lines, "событие factcheck_claims не записано"
    line = event_lines[-1]
    assert "trace_id=tr-f4-1" in line
    assert "pipeline_run_id=tr-f4-1" in line
    assert "мировые рынки" not in line.lower()
    assert "http" not in line
    assert "example.com" not in line
    assert '"text"' not in line and '"url"' not in line
    assert "citation_ids" in line and "status_detail" in line


@pytest.mark.asyncio
async def test_review_f5_qualifies_does_not_stop_refinement(planner_on):
    unit = "Alphabet (GOOGL) потеряла $658 млрд капитализации."
    specs = [{"numeric_assertions": (ASSERT_658,)}]
    scope = _scope(unit, specs=specs, queries=(
        sem.ScopeQuery(text="Alphabet GOOGL капитализация", purpose="base",
                       public_safe=True, claim_ids=("c1",)),
        sem.ScopeQuery(text="Alphabet GOOGL $658 млрд выручка уточнение",
                       purpose="alternative", public_safe=True,
                       claim_ids=("c1",)),
    ))
    plan = _plan_from_scope(scope, unit)
    base_queries = {q.text for q in plan.queries
                    if q.purpose == fsp.QUERY_PURPOSE_BASE}
    assert len(base_queries) == 1

    class NumberOnRefine:
        def __init__(self):
            self.calls: list[str] = []

        async def search(self, query, max_symbols=None, **kw):
            self.calls.append(query)
            trace = kw.get("trace")
            if trace is not None:
                trace["provider"] = "fake"
                trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                      "reason": "ok"}]
            if query in base_queries:
                return BLOCK_EVENT_ONLY
            return ("Alphabet (GOOGL) market value fell by $658 billion\n"
                    "Confirmed by the filing\n"
                    "https://markets.example.com/filing")

    def rule(cl, doc, part):
        if "wrap" in str(doc.url or ""):
            return {"relation": "context",
                    "rationale": "событие есть, суммы нет"}
        return {"relation": "support", "quote": part["text"],
                "numeric_contract": [dict(ASSERT_658)]}

    agg = NumberOnRefine()
    outcome = await _retrieve(
        plan, agg, fetch=_open_blocks(RoutedAggregator((
            ("wrap", BLOCK_EVENT_ONLY),
            ("filing",
             "Alphabet (GOOGL) market value fell by $658 billion\n"
             "Confirmed by the filing\n"
             "https://markets.example.com/filing"),
        ))), assessor=_assessor(rule))
    assert outcome.refine_calls >= 1
    assert len(agg.calls) > len(base_queries)
    cov = outcome.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    assert cov.status_detail == fsp.CLAIM_STATUS_VERIFIED


@pytest.mark.asyncio
async def test_review_claims_beyond_query_budget_are_marked_honestly(
        planner_on):
    units = tuple(f"Утверждение {i} про рынок и индекс." for i in range(14))
    plan = _plan(*units)
    assert len(plan.claims) == 14
    limits = dataclasses.replace(_off_limits(), budgets_enabled=True,
                                 total_queries=2)
    outcome = await _retrieve(
        plan, RoutedAggregator((), default=""), limits=limits)
    unchecked = [cov for cov in outcome.claims
                 if cov.outcome == fsp.CLAIM_OUTCOME_TECHNICAL]
    assert len(unchecked) == 14 - 2
    for cov in unchecked:
        assert cov.status_detail == fsp.CLAIM_STATUS_RESOURCE_LIMIT
        assert "лимит" in cov.gap_note
    summary = outcome.coverage_summary()
    assert summary["total_claims"] == 14
    assert summary["claims_unchecked_due_to_budget"] == 14 - 2
