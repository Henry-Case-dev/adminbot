"""RLR — numeric-контракт data-стадии фактчека (REMOVE-LEGACY-REPHRASING).

R-03.4/R-06/§3.4/§8: числа финального фактчека обязаны происходить из
СТРУКТУРНЫХ данных прогона (MetricResult/NumericClaim, facts-слой Stage-1,
evidence с provenance, даты envelope). Валидированный набор уходит Writer'у
ЯВНО в payload ДО генерации, после генерации выполняется детерминированная
(без LLM) сверка.

Неподтверждённое число НЕ публикуется и НЕ переписывается в готовой фразе:
вместо пересказа доставляется структурный отчёт той же проверки (вердикт +
утверждения + источники). Post-L2 numeric-правки (`apply_numeric_guard`,
numeric-retry, `verified_phrase`) на этом маршруте нет.

TEST-LIFECYCLE: CONTRACT owner=REMOVE-LEGACY-REPHRASING (RLR-FC-NUMERIC)
"""
from tests.support.verifier_fixtures import attach_test_quotes as _attach_test_quotes
"""RLR — numeric-контракт data-стадии фактчека (REMOVE-LEGACY-REPHRASING).

Active P0 structured semantic contract: the Writer receives the validated
numeric contract explicitly before generation; invented numbers are concrete
Writer defects returned for one repair and, if still unverified, the raw draft
is never published (only verified content / honest fallback).  No post-L2
numeric rewrite (`apply_numeric_guard`/`verified_phrase`) exists.

The former legacy two-call Analyst/Writer numerical-report assertions are
migrated to the active semantic envelope path (scope -> retrieval assessments
-> verdict/validator -> Writer verification).  External model/search/network
boundaries are controlled doubles; service/merge/verifier/fallback/renderer
remain real.

TEST-LIFECYCLE: CONTRACT owner=REMOVE-LEGACY-REPHRASING (RLR-FC-NUMERIC)
"""
import asyncio
import json

import pytest

from services import chat_statistics as cs
from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import factcheck_service as fs
from services import negative_constraints as nc
from services import temporal_factcheck as tf
from services.factcheck_service import FactCheckService

pytestmark = pytest.mark.system2      # двухвызовный фактчек-маршрут включён



@pytest.fixture(autouse=True)
def _offline_dates():
    """No network date fetch of evidence URLs during unit tests."""
    from config.settings import settings
    old = getattr(settings, "TEMPORAL_EVIDENCE_DATE_FETCH_ENABLED", True)
    object.__setattr__(settings, "TEMPORAL_EVIDENCE_DATE_FETCH_ENABLED", False)
    yield
    object.__setattr__(settings, "TEMPORAL_EVIDENCE_DATE_FETCH_ENABLED", old)

CHAT_ID = -100555
TARGET_TG = 9200
TRIGGER_TG = 9201

_ANALYST_EMPTY = {
    "claim": "земля плоская",
    "findings": [{"assertion": "земля плоская", "status": "false",
                  "human_time": "в августе", "author": "Вася",
                  "evidence": "спутники и фото"}],
    "verdict": "полный бред",
}


# ── Harness (active structured semantic envelope path) ──────────────────────

def _metric_result(value=42, unit="messages",
                   metric_id="cs:deadbeef1234") -> cs.MetricResult:
    return cs.MetricResult(
        metric_id=metric_id, status=cs.STATUS_OK, value=value, unit=unit,
        query_spec_hash="h", human_label="сообщений: 42",
        scope={"chat_id": CHAT_ID}, coverage=cs.COVERAGE_KNOWN_COMPLETE,
        time_bounds={}, data_as_of=1760900000, watermark={})


def _assertion(value, *, obj, metric, unit, period="2026", base="2026",
               sign="+"):
    return {"object": obj, "metric": metric, "value": value, "unit": unit,
            "sign": sign, "period": period, "base": base}


def _scope_claim(claim_text, *, numeric_assertions=()):
    return sem.SemanticClaim(
        claim_id="c1", text=claim_text, fragment_ids=("src-1",),
        source_texts=(claim_text,), numeric_assertions=tuple(
            numeric_assertions))


def _scope(claim_text, *, numeric_assertions=()):
    claim = _scope_claim(claim_text, numeric_assertions=numeric_assertions)
    return sem.SemanticScope(
        source_fragments=(), claims=(claim,), exclusions=(),
        queries=(sem.ScopeQuery(text=claim_text, purpose="base",
                                public_safe=True, claim_ids=("c1",)),))


def _envelope(claim="в Килякете выпало 120 мм осадков за сутки",
              *, numeric_assertions=(), scope=None):
    scope = scope or _scope(claim, numeric_assertions=numeric_assertions)
    return tf.TemporalClaimEnvelope(
        claim_id="c-1", chat_id=CHAT_ID, target_tg_message_id=TARGET_TG,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=TRIGGER_TG, claim_text=claim, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1760900000,
        semantic_scope=scope)


def _retrieval(claim_text, scope, *, numeric_assertions=(),
               outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
               support="", relation="support", quote=""):
    claim = fsp.ClaimUnit(
        claim_id="c1", text=claim_text, source_fragments=(claim_text,),
        numeric_assertions=tuple(numeric_assertions))
    has_ev = bool(support)
    ev = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1", url="https://news.example/a",
        role={"support": fsp.EVIDENCE_ROLE_SUPPORTS,
              "refute": fsp.EVIDENCE_ROLE_CONTRADICTS,
              "partial": fsp.EVIDENCE_ROLE_QUALIFIES}.get(
                  relation, fsp.EVIDENCE_ROLE_BACKGROUND),
        strength="direct" if relation in ("support", "refute", "partial")
        else "indirect",
        opened=has_ev, passage=support or quote or claim_text,
        snippet_only=not has_ev) if has_ev else None
    cov = fsp.ClaimCoverage(
        claim=claim,
        search_status=(fsp.CLAIM_SEARCH_SOURCE_READ if has_ev
                       else fsp.CLAIM_SEARCH_SEARCHED),
        status_detail={
            fsp.CLAIM_OUTCOME_CONFIRMED: fsp.CLAIM_STATUS_VERIFIED,
            fsp.CLAIM_OUTCOME_REFUTED: fsp.CLAIM_STATUS_REFUTED,
            fsp.CLAIM_OUTCOME_PARTIAL: fsp.CLAIM_STATUS_PARTIAL,
        }.get(outcome, fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES),
        outcome=outcome,
        gap_note="" if outcome in (fsp.CLAIM_OUTCOME_CONFIRMED,
                                    fsp.CLAIM_OUTCOME_REFUTED)
        else "смысловое подтверждение моделью не установлено",
        evidence=(ev,) if ev is not None else (),
        citation_ids=("ev-1",) if ev is not None else ())
    refs = ()
    documents = ()
    assessments = ()
    if has_ev:
        refs = (orch.EvidenceRef(
            evidence_id="ev-1", url="https://news.example/a",
            support=support or quote or claim_text,
            source_kind="secondary", claims=("c1",)),)
        documents = (sem.build_evidence_document(
            "doc-1", url="https://news.example/a", opened=True,
            support=support or quote or claim_text),)
        assessments = (sem.PassageAssessment(
            claim_id="c1", doc_id="doc-1", part_id="part-1",
            relation=relation, rationale="model relation",
            quote=quote or support or claim_text),)
    return fsp.RetrievalOutcome(
        evidence_map=orch.EvidenceMap(refs=refs,
                                     allowlist=tuple(r.evidence_id
                                                     for r in refs))
        if refs else None,
        search_text=(support or claim_text) if has_ev else "",
        queries_attempted=1, queries_used=1 if has_ev else 0,
        refs_collected=len(refs), fetch_errors=0, budget_exhausted=False,
        claims=(cov,),
        provider_calls=({"provider": "fake", "outcome": "ok",
                         "reason": "ok"},),
        search_status="provider_ok",
        documents=documents, assessments=assessments,
        semantic_scope=scope)


class _NumericLLM:
    """Controlled external model boundary for the active envelope pipeline."""

    _chat_model = "unit-model"
    _base_url = "https://unit.example/v1"

    def __init__(self, *, writer_text="", verdict=None, verify_fn=None):
        self.writer_text = writer_text
        self.verdict = verdict or {
            "factual_verdict": "supported", "temporal_status": "current",
            "evaluated_period": {}, "uncertainty": {},
            "parts": [{"part_id": "c1", "factual_verdict": "supported",
                       "evidence_refs": ["ev-1"]}],
        }
        self.verify_fn = verify_fn
        self.calls = []
        self.writer_inputs = []
        self.steps = []

    async def generate(self, messages, **kwargs):
        step = str(kwargs.get("step") or "")
        self.steps.append(step)
        msg = str((messages or [{}])[-1].get("content") or "")
        self.calls.append((step, messages))
        if step in ("temporal_verdict", "temporal_fallback"):
            return json.dumps(self.verdict, ensure_ascii=False)
        if step == "temporal_validator":
            return json.dumps({"agree": True})
        if step in ("temporal_verbalize", "temporal_verbalize_repair"):
            self.writer_inputs.append(msg)
            if callable(self.writer_text):
                return self.writer_text(len(self.writer_inputs))
            return self.writer_text
        if step == "semantic_verify_writer":
            import re
            am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
            txt = am.group(1) if am else ""
            if self.verify_fn is not None:
                return json.dumps(_attach_test_quotes(
                    self.verify_fn(txt, msg), msg), ensure_ascii=False)
            vm = re.search(r"<verified_claims>(.*?)</verified_claims>",
                           msg, re.S)
            em = re.search(r"<evidence>(.*?)</evidence>", msg, re.S)
            nm = re.search(r"<number_mentions>(.*?)</number_mentions>",
                           msg, re.S)
            claims_rows = json.loads(vm.group(1)) if vm else []
            ev_rows = json.loads(em.group(1)) if em else []
            mentions = json.loads(nm.group(1)) if nm else []
            cids = [str(r.get("claim_id")) for r in claims_rows
                    if r.get("claim_id")]
            eids = [str(r.get("evidence_id")) for r in ev_rows
                    if r.get("evidence_id")]
            bindings = []
            for mention in mentions:
                m_val = sem._canon_num(mention.get("value"))
                m_unit = sem._unit_canon(mention.get("unit") or "")
                found = None
                for row in claims_rows:
                    cid = str(row.get("claim_id") or "")
                    for idx, assertion in enumerate(
                            row.get("numeric_assertions") or ()):
                        if not isinstance(assertion, dict):
                            continue
                        ok, _ = sem.validate_numeric_assertion(assertion)
                        if not ok:
                            continue
                        a_val = sem._canon_num(assertion.get("value"))
                        a_unit = sem._unit_canon(assertion.get("unit") or "")
                        values_ok = (m_val == a_val
                                     if not m_unit else
                                     sem._values_equal_with_units(
                                         m_val, m_unit, a_val, a_unit))
                        if not values_ok:
                            continue
                        binding = {
                            "mention_id": mention.get("mention_id"),
                            "kind": "assertion", "claim_id": cid,
                            "assertion_id": assertion.get("assertion_id")
                            or f"{cid}:a{idx}",
                        }
                        for key in ("object", "metric", "value", "unit",
                                    "sign", "period", "base"):
                            binding[key] = assertion.get(key)
                        for key in ("operands", "operation"):
                            if assertion.get(key):
                                binding[key] = assertion.get(key)
                        found = binding
                        break
                    if found is not None:
                        break
                if found is not None:
                    bindings.append(found)
            return json.dumps(_attach_test_quotes({
                "ok": True, "defects": [],
                "segments": [{"text": txt, "claim_ids": cids,
                              "evidence_ids": eids}],
                "numeric_bindings": bindings,
            }, msg), ensure_ascii=False)
        if step == "semantic_scope_analyze":
            return json.dumps({"claims": [], "exclusions": [],
                               "queries": [], "public_search_blocked": False},
                              ensure_ascii=False)
        if step == "semantic_assess_evidence":
            return json.dumps({"assessments": [], "documents": []},
                              ensure_ascii=False)
        return "{}"

    def user_of(self, step):
        for name, messages in self.calls:
            if name == step:
                return messages[-1]["content"]
        raise AssertionError(f"нет вызова стадии {step}")


async def _run(env, retrieval, *, writer_text="", verdict=None,
               verify_fn=None):
    llm = _NumericLLM(writer_text=writer_text, verdict=verdict,
                      verify_fn=verify_fn)
    service = FactCheckService(type("A", (), {})(), llm)
    run = await service.check_claim_envelope(env, retrieval=retrieval)
    return run, llm


# ── (a) выдуманное число → черновик не публикуется, только проверенное ──────

@pytest.mark.asyncio
async def test_invented_number_is_not_published(monkeypatch):
    claim = "в чате 1200 сообщений"
    assertion = _assertion(1200, obj="чат", metric="сообщения",
                           unit="сообщений")
    scope = _scope(claim, numeric_assertions=(assertion,))
    env = _envelope(claim, numeric_assertions=(assertion,), scope=scope)
    outcome = _retrieval(claim, scope, numeric_assertions=(assertion,),
                         outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
                         support="в чате 1200 сообщений")
    invented = "В чате 12 345 сообщений про это — я проверял."
    run, llm = await _run(env, outcome, writer_text=invented)
    result = run.verdict_text

    # выдуманное число не опубликовано ни в каком написании
    assert "12 345" not in result
    assert "12345" not in result
    assert "12\xa0345" not in result
    assert invented not in result
    # вместо сырого черновика — проверенное содержание / честная граница
    assert "1200" in result or "сообщени" in result
    assert "writer_verification_rejected" in (run.verdict.uncertainty or {})
    # дефект числа возвращён Writer'у на ремонт (в рамках бюджета)
    assert "temporal_verbalize_repair" in llm.steps
    # валидированный набор был отдан Writer'у ЯВНО, до генерации
    payload = json.loads(llm.writer_inputs[0].split("\n", 1)[1])
    assert {"value": "1200", "source": "contract", "ref": "c1",
            "unit": "сообщений"} in payload["numbers"]["checked"]


# ── (b) все числа подтверждены → обычный ответ без изменений ────────────────

@pytest.mark.asyncio
async def test_validated_numbers_keep_writer_text(monkeypatch):
    claim = "в чате 1200 сообщений"
    assertion = _assertion(1200, obj="чат", metric="сообщения",
                           unit="сообщений")
    scope = _scope(claim, numeric_assertions=(assertion,))
    env = _envelope(claim, numeric_assertions=(assertion,), scope=scope)
    outcome = _retrieval(claim, scope, numeric_assertions=(assertion,),
                         outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
                         support="выгрузка: в чате 1200 сообщений")
    writer_text = "Да, в чате 1 200 сообщений, сходится с выгрузкой."
    run, llm = await _run(env, outcome, writer_text=writer_text)

    assert run.verdict_text == writer_text          # текст Writer'а не переписан
    assert llm.steps.count("semantic_verify_writer") == 1
    assert "temporal_verbalize_repair" not in llm.steps
    payload = json.loads(llm.writer_inputs[0].split("\n", 1)[1])
    assert any(c["value"] == "1200" for c in payload["numbers"]["checked"])


# ── (c) insufficient_evidence не превращается в mixed/подтверждение ────────

@pytest.mark.asyncio
async def test_insufficient_evidence_stays_insufficient(monkeypatch):
    claim = "в Килякете выпало 120 мм осадков за сутки"
    assertion = _assertion(120, obj="Килякете", metric="осадки", unit="мм")
    scope = _scope(claim, numeric_assertions=(assertion,))
    env = _envelope(claim, numeric_assertions=(assertion,), scope=scope)
    outcome = _retrieval(claim, scope, numeric_assertions=(assertion,),
                         outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT)
    run, llm = await _run(
        env, outcome,
        writer_text="Нашлось 987 совпадений — всё сходится.",
        verdict={"factual_verdict": "insufficient_evidence",
                 "temporal_status": "current", "evaluated_period": {},
                 "uncertainty": {},
                 "parts": [{"part_id": "c1",
                            "factual_verdict": "insufficient_evidence",
                            "evidence_refs": []}]})
    out = run.verdict_text

    assert "987" not in out
    assert run.verdict.factual_verdict == "insufficient_evidence"
    low = out.casefold()
    assert "частично" not in low
    assert "подтверждается" not in low      # никакого апгрейда
    assert "temporal_verbalize" in llm.steps


# ── (d) подтверждённый/опровергнутый вердикт не меняется ────────────────────

@pytest.mark.asyncio
async def test_supported_verdict_with_validated_numbers(monkeypatch):
    claim = "в Килякете выпало 120 мм осадков за сутки"
    assertion = _assertion(120, obj="Килякете", metric="осадки", unit="мм")
    scope = _scope(claim, numeric_assertions=(assertion,))
    env = _envelope(claim, numeric_assertions=(assertion,), scope=scope)
    outcome = _retrieval(claim, scope, numeric_assertions=(assertion,),
                         outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
                         support="в Килякете выпало 120 мм осадков за сутки")
    writer_text = ("Подтверждается: за сутки в Килякете выпало 120 мм "
                   "осадков.")
    run, llm = await _run(env, outcome, writer_text=writer_text)
    # 120 — число самого тезиса (структурный источник claim), не выдумка
    assert run.verdict_text == writer_text
    assert llm.steps.count("semantic_verify_writer") == 1
    assert "temporal_verbalize_repair" not in llm.steps


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "claim_text,assertion,writer_text",
    [
        ("в чате 1200 сообщений",
         _assertion(1200, obj="чат", metric="сообщения", unit="сообщений"),
         "Да, в чате 1200 долларов, сходится с выгрузкой."),
        ("в Килякете выпало 120 мм осадков за сутки",
         _assertion(120, obj="Килякете", metric="осадки", unit="мм"),
         "Подтверждается: за сутки в Килякете выпало 120 м осадков."),
    ])
async def test_wrong_unit_or_currency_number_not_published(
        monkeypatch, claim_text, assertion, writer_text):
    scope = _scope(claim_text, numeric_assertions=(assertion,))
    env = _envelope(claim_text, numeric_assertions=(assertion,), scope=scope)
    outcome = _retrieval(claim_text, scope, numeric_assertions=(assertion,),
                         outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
                         support=claim_text)
    run, llm = await _run(env, outcome, writer_text=writer_text)
    assert writer_text not in run.verdict_text
    assert "temporal_verbalize_repair" in llm.steps
    assert "writer_verification_rejected" in (run.verdict.uncertainty or {})


@pytest.mark.asyncio
async def test_refuted_verdict_reports_without_softening(monkeypatch):
    claim = "в Килякете выпало 120 мм осадков за сутки"
    assertion = _assertion(120, obj="Килякете", metric="осадки", unit="мм")
    scope = _scope(claim, numeric_assertions=(assertion,))
    env = _envelope(claim, numeric_assertions=(assertion,), scope=scope)
    outcome = _retrieval(claim, scope, numeric_assertions=(assertion,),
                         outcome=fsp.CLAIM_OUTCOME_REFUTED,
                         relation="refute",
                         support="за сутки в Килякете выпало 0 мм осадков",
                         quote="за сутки в Килякете выпало 0 мм осадков")
    run, _llm = await _run(
        env, outcome,
        writer_text="Опровергнуто: нашлось 987 доказательств.",
        verdict={"factual_verdict": "refuted",
                 "temporal_status": "current", "evaluated_period": {},
                 "uncertainty": {},
                 "parts": [{"part_id": "c1", "factual_verdict": "refuted",
                            "evidence_refs": ["ev-1"]}]})
    out = run.verdict_text

    assert "987" not in out
    assert run.verdict.factual_verdict == "refuted"
    assert "частично" not in out.casefold()
    assert ("не подтвержда" in out.casefold()
            or "опроверг" in out.casefold())


# ── (e) никакой post-L2 правки готового текста ──────────────────────────────

@pytest.mark.asyncio
async def test_no_post_l2_numeric_rewrite(monkeypatch):
    def _forbidden(*_a, **_kw):
        raise AssertionError("apply_numeric_guard не применяется в фактчеке")

    monkeypatch.setattr(nc, "apply_numeric_guard", _forbidden)
    monkeypatch.setattr(fs, "apply_numeric_guard", _forbidden,
                        raising=False)
    claim = "в чате 1200 сообщений"
    assertion = _assertion(1200, obj="чат", metric="сообщения",
                           unit="сообщений")
    scope = _scope(claim, numeric_assertions=(assertion,))
    env = _envelope(claim, numeric_assertions=(assertion,), scope=scope)
    outcome = _retrieval(claim, scope, numeric_assertions=(assertion,),
                         outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
                         support="в чате 1200 сообщений")
    run, llm = await _run(
        env, outcome,
        writer_text="В чате 12 345 сообщений про это — я проверял.")
    out = run.verdict_text

    # выдуманное предложение не «починено» и не вырезано — не публикуется
    assert "12 345" not in out and "12345" not in out
    assert "я проверял" not in out
    # источник модуля не содержит post-L2 numeric-правки
    import inspect
    src = inspect.getsource(fs)
    assert "apply_numeric_guard(" not in src      # только упоминание в комментарии
    assert "verified_phrase=" not in src          # никакой подстановки фразы
    assert ".verified_phrase" not in src


# ── Чистые помощники контракта ──────────────────────────────────────────────

class TestNumericContractHelpers:
    def test_canonical_forms_match(self):
        claim = "в чате 1200 сообщений"
        bindings = fs.build_numeric_contract(claim_text=claim)
        assert fs.unvalidated_numbers("1 200 сообщений", bindings) == ()
        bindings2 = fs.build_numeric_contract(claim_text="1,5 млн")
        assert fs.unvalidated_numbers("1.5 млн", bindings2) == ()
        assert fs.unvalidated_numbers("1.6 млн", bindings2) == ("1.6",)

    def test_date_components_are_bound(self):
        rows = ({"evidence_id": "ev-1", "support": "выдержка",
                 "published_at": 1750000000},)      # 15.06.2025 UTC
        bindings = fs.build_numeric_contract(evidence_rows=rows)
        assert "15.06.2025" in {b.canon for b in bindings}
        # пересказ даты словами не считается выдуманным числом
        assert fs.unvalidated_numbers("15 июня 2025", bindings) == ()
        assert fs.unvalidated_numbers("16 июня 2025", bindings) == ("16",)

    def test_measurement_claims_are_bound_with_provenance(self):
        bindings = fs.build_numeric_contract(
            metric_results=(_metric_result(42),))
        payload = fs.numeric_contract_payload(bindings)
        assert payload["checked"] == [{"value": "42", "source": "measurement",
                                       "ref": "cs:deadbeef1234",
                                       "unit": "messages"}]
        assert fs.unvalidated_numbers("42 сообщения", bindings) == ()
        assert fs.unvalidated_numbers("43 сообщения", bindings) == ("43",)
        for wrong in ("42 доллара", "42 километра", "42% акций"):
            assert fs.unvalidated_numbers(wrong, bindings) == ("42",), wrong

    def test_empty_contract_rejects_any_number(self):
        assert fs.unvalidated_numbers("итого 7 штук", ()) == ("7",)

    def test_report_sources_come_from_real_search_output(self):
        urls = fs.report_sources_from_text(
            "см. https://example.org/a. и https://example.org/b")
        assert urls == ("https://example.org/a", "https://example.org/b")
        assert fs.deterministic_analysis_report(_ANALYST_EMPTY, sources=urls) \
            .count("https://example.org/a") == 1
