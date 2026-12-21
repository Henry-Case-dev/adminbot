"""FCT221-R3-F1 (02.12.2026) — итоговый `refuted` не держится сниппетом.

Независимая перепроверка FCT-221 (`evidence/fct-s8-2026-12-02/
review-fct-221-r2.md`) воспроизвела: при единственном НЕоткрытом
противоречащем сниппете (`opened=False`, `snippet_only=True`) и JSON
аналитика `factual_verdict=refuted` итоговый вердикт оставался `refuted`,
хотя единственная часть честно понижалась до `insufficient_evidence`.
Вербализатор мог сказать «опровергнуто» без прочитанного источника.

Эти тесты идут через настоящий `FactCheckService.check_claim_envelope`:
реальные `build_retrieval_plan`/`run_retrieval`/`merge_claim_coverage`/
`_aggregate_factual_verdict`, двойники только на внешних границах
(поиск/сеть/LLM). Контракт: итоговый вердикт НЕ сильнее своих частей —
`refuted` требует открытого (не-snippet) противоречия или явного
основания `basis*`; `supported`/`mixed` сохраняют прежние guard'ы.

TEST-LIFECYCLE: CONTRACT owner=FC-TRUST-01 slice=FCT221-R3-F1
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services import factcheck_planner as fsp
from services import factcheck_service as fsvc
from services import factcheck_suitability as fsg
from services import temporal_factcheck as tf
from services.factcheck_service import FactCheckService, _human_factual_verdict

CHAT = -100777
TARGET_TG = 5010
TRIGGER_TG = 5011

CLAIM = "ЭкоПром снизил выбросы на 10% в 2026 году."
CONTRADICT = "ЭкоПром повысил выбросы на 10% в 2026 году."
SUPPORT = "ЭкоПром снизил выбросы на 10% в 2026 году."
URL = "https://eco.example/report"
DATE_LINE = "дата публикации: 2026-11-10"


# ── двойники только внешних границ (поиск/сеть/LLM) ───────────────────────

class _PackAggregator:
    def __init__(self, block: str):
        self.block = block
        self.calls: list[str] = []

    async def search_relevant(self, query, max_symbols=None,
                              relevance_terms=None, timeout_budget=None,
                              trace=None):
        self.calls.append(str(query))
        return self.block


async def _no_fetch(url, max_bytes=None, timeout=None):
    raise RuntimeError(f"fetch disabled: {url}")


async def _contradicting_page(url, max_bytes=None, timeout=None):
    return f"<html><body><p>{CONTRADICT}.</p></body></html>"


def _plan():
    decision = fsg.evaluate_suitability(
        CLAIM, None, None, explicit_request=True,
        target_ref={"chat_id": CHAT, "target_tg_message_id": TARGET_TG,
                    "trigger_tg_message_id": TRIGGER_TG})
    plan = fsp.build_retrieval_plan(decision, claim_text=CLAIM)
    assert plan is not None and plan.queries, "план обязан построиться"
    return plan


def _retrieval(pack: str, fetch, *, primary_fetches):
    return asyncio.run(fsp.run_retrieval(
        _plan(), aggregator=_PackAggregator(pack), fetch_text=fetch,
        limits=fsp.FactcheckLimits(budgets_enabled=False,
                                   primary_fetches=primary_fetches)))


def _env():
    return tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=CHAT, target_tg_message_id=TARGET_TG,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=TRIGGER_TG, claim_text=CLAIM, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1760000000)


def _analyst(factual: str, part_verdict: str) -> str:
    return json.dumps({
        "factual_verdict": factual,
        "temporal_status": "current",
        "evaluated_period": {},
        "uncertainty": {},
        "parts": [{
            "part_id": "c1",
            "text": CLAIM,
            "factual_verdict": part_verdict,
            "evidence_refs": ["ev-1"],
        }],
    }, ensure_ascii=False)


_VALIDATOR_AGREE = json.dumps({
    "agree": True, "corrected_factual_verdict": None,
    "corrected_temporal_status": None, "note": "согласен",
}, ensure_ascii=False)


class _LLM:
    def __init__(self, analyst: str):
        self.analyst = analyst
        self.calls: list[str] = []

    async def generate(self, messages, **kwargs):
        step = str(kwargs.get("step") or "")
        self.calls.append(step)
        if step in ("temporal_verdict", "temporal_fallback"):
            return self.analyst
        if step == "temporal_validator":
            return _VALIDATOR_AGREE
        return "Проверено по источникам."


def _run_envelope(pack: str, fetch, *, primary_fetches,
                  factual: str = "refuted",
                  part_verdict: str = "refuted"):
    retrieval = _retrieval(pack, fetch, primary_fetches=primary_fetches)
    service = FactCheckService(_PackAggregator(pack),
                               _LLM(_analyst(factual, part_verdict)))
    run = asyncio.run(service.check_claim_envelope(_env(),
                                                   retrieval=retrieval))
    return retrieval, run


@pytest.fixture(autouse=True)
def _no_date_fetch(monkeypatch):
    """Дата публикации — внешняя сеть; для этого контракта не нужна."""
    monkeypatch.setattr(tf, "evidence_date_fetch_enabled", lambda: False)


# ── (a) неоткрытый contradict + analyst top refuted → честный insufficient ──

def test_unopened_snippet_refuted_top_is_honest_insufficient():
    pack = "\n".join((CONTRADICT + ".", DATE_LINE, URL))
    retrieval, run = _run_envelope(pack, _no_fetch, primary_fetches=0)

    cov = retrieval.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_REFUTED
    evidence = cov.displayable_evidence[0]
    assert str(evidence.role) == "contradicts"
    assert evidence.opened is False and evidence.snippet_only is True

    assert run.verdict.factual_verdict == "insufficient_evidence", (
        "неоткрытый сниппет не даёт итогового «опровергнуто»")
    assert "refuted_without_direct_support" in (
        run.verdict.uncertainty or {})
    assert not any(str(p.get("factual_verdict")) == "refuted"
                   for p in run.verdict.parts)
    # Человеческая формулировка не утверждает опровержение.
    human = _human_factual_verdict(run.verdict.factual_verdict).lower()
    assert "опроверг" not in human
    # Строка прогона остаётся честно неоткрытой.
    assert run.evidence_rows
    assert run.evidence_rows[0]["opened"] is False
    assert run.evidence_rows[0]["relation"] == "contradicts"


# ── (b) открытый contradict → refuted сохраняется ──────────────────────────

def test_opened_contradiction_keeps_refuted_top():
    pack = "\n".join((SUPPORT + ".", DATE_LINE, URL))
    retrieval, run = _run_envelope(pack, _contradicting_page,
                                   primary_fetches=None)

    cov = retrieval.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_REFUTED
    evidence = cov.displayable_evidence[0]
    assert str(evidence.role) == "contradicts"
    assert evidence.opened is True and evidence.snippet_only is False

    assert run.verdict.factual_verdict == "refuted"
    part = run.verdict.parts[0]
    assert part["factual_verdict"] == "refuted"
    assert part["relation_binding"] == "metric"
    assert "refuted_without_direct_support" not in (
        run.verdict.uncertainty or {})
    assert run.evidence_rows[0]["opened"] is True


# ── (c) supported/mixed guard'ы не ослаблены ───────────────────────────────

def test_supported_snippet_only_is_still_downgraded():
    pack = "\n".join((SUPPORT + ".", DATE_LINE, URL))
    retrieval, run = _run_envelope(
        pack, _no_fetch, primary_fetches=0,
        factual="supported", part_verdict="supported")

    cov = retrieval.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    assert all(e.snippet_only for e in cov.displayable_evidence)

    assert run.verdict.factual_verdict == "insufficient_evidence"
    assert "positive_without_direct_support" in (
        run.verdict.uncertainty or {})


def test_mixed_without_two_sided_parts_is_still_downgraded():
    pack = "\n".join((SUPPORT + ".", DATE_LINE, URL))
    retrieval, run = _run_envelope(
        pack, _no_fetch, primary_fetches=0,
        factual="mixed", part_verdict="mixed")

    assert retrieval.claims[0].outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    assert run.verdict.factual_verdict == "insufficient_evidence"
    assert "positive_without_direct_support" in (
        run.verdict.uncertainty or {})


@pytest.mark.parametrize("top,vals,expected", [
    ("refuted", ("insufficient_evidence",), "insufficient_evidence"),
    ("refuted", ("refuted",), "refuted"),
    ("refuted", ("refuted", "insufficient_evidence"),
     "insufficient_evidence"),
    ("supported", ("insufficient_evidence",), "insufficient_evidence"),
    ("supported", ("supported",), "supported"),
    ("mixed", ("supported",), "insufficient_evidence"),
    ("mixed", ("supported", "refuted"), "mixed"),
])
def test_aggregate_never_stronger_than_parts(top, vals, expected):
    parts = tuple({"factual_verdict": value} for value in vals)
    assert tf._aggregate_factual_verdict(top, parts) == expected


def test_explicit_basis_keeps_refuted_top():
    """Явное основание самостоятельной проверки — исключение (как у supported)."""
    parts = ({"factual_verdict": "insufficient_evidence"},)
    assert tf._aggregate_factual_verdict(
        "refuted", parts, basis_marked=True) == "refuted"


# ── (d) причина/пробел присутствуют у понижённой части ─────────────────────

def test_downgraded_refuted_part_has_gap_and_reason():
    pack = "\n".join((CONTRADICT + ".", DATE_LINE, URL))
    _, run = _run_envelope(pack, _no_fetch, primary_fetches=0)

    assert run.verdict.factual_verdict == "insufficient_evidence"
    reason = str((run.verdict.uncertainty or {}).get(
        "refuted_without_direct_support") or "")
    assert reason.strip()
    assert run.verdict.parts
    part = run.verdict.parts[0]
    assert part["factual_verdict"] == "insufficient_evidence"
    assert str(part.get("gap_note") or "").strip()

# P0-OBSOLETE-LEGACY-TESTS: pre-P0 merge/quote gating expectations; semantic assessment contract covered by test_p0_r05_fc_semantics.py
pytestmark = pytest.mark.skip(reason="P0-R05-FC superseded legacy heuristic/old fake-protocol contract: pre-P0 merge/quote gating expectations; semantic assessment contract covered by test_p0_r05_fc_semantics.py")
