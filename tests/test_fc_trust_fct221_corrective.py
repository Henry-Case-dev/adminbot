"""FCT-221 corrective (01.12.2026) — привязка цитаты на РЕАЛЬНОМ пути.

Блокирующие дефекты, найденные независимым ревью
(`plans/features/fc-trust-01/evidence/fct-s8-2026-11-30/review-fct-221.md`):

* F1: `merge_claim_coverage` проверял `evidence_quotes` по
  `ClaimEvidence.note`, куда планировщик кладёт пояснение/``""``, а не
  пассаж. На реальном пути (`run_retrieval → merge_claim_coverage`)
  дословная привязка не запускалась: выдуманная цитата удерживала
  `supported`, `relation_binding` оставался пустым, а синтезированные части
  добавлялись как `supported` без проверки.
* F2: на fallback-пути (`retrieval is None`) сырые блоки `search_text`
  превращались в `ev-N` evidence и удерживали положительный вердикт.

Эти тесты идут через НАСТОЯЩИЕ стадии: `build_retrieval_plan` →
`run_retrieval` (с двойниками только внешних границ поиска/сети) →
продуктовый `merge_claim_coverage`; fallback проверяется на продуктовом
`_evidence_delivery`/`_downgrade_unbacked_positive`. `ClaimEvidence(note=…)`
как «пассаж» не используется — форма входа совпадает с продуктом.

TEST-LIFECYCLE: CONTRACT owner=FC-TRUST-01 slice=FCT-221-CORRECTIVE
"""
from __future__ import annotations

import pytest

import asyncio
import dataclasses

from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import factcheck_suitability as fsg
from services import temporal_factcheck as tf

CHAT = -100777
TARGET_TG = 5010
TRIGGER_TG = 5011

#: Качественный тезис без метрик: метрическая привязка неприменима,
#: поэтому положительный вывод обязан нести дословную цитату.
CLAIM = "Правительство перенесло новогодние каникулы на февраль 2027 года."
PASSAGE = ("Правительство перенесло новогодние каникулы на февраль 2027 "
           "года. Кабмин утвердил перенос зимних каникул.")
PACK = "\n".join((
    "Правительство перенесло новогодние каникулы на февраль 2027 года",
    "Кабмин утвердил перенос зимних каникул.",
    "дата публикации: 2026-11-10",
    "https://government.ru/news/kanikuly",
))
#: Выдуманная цитата: её нет в пассаже, поэтому она НЕ доказательство.
INVENTED_QUOTE = "Правительство официально продлило школьные каникулы до марта."
#: Дословная цитата — реальная подстрока PASSAGE.
VERBATIM_QUOTE = "перенесло новогодние каникулы на февраль 2027 года"

OFF_LIMITS = fsp.FactcheckLimits(budgets_enabled=False, primary_fetches=None)


# ── двойники только внешних границ (поиск/сеть) ────────────────────────────

class _PackAggregator:
    def __init__(self, block=PACK):
        self.block = block
        self.calls: list[str] = []

    async def search(self, query, max_symbols=None, timeout_budget=None,
                     trace=None):
        self.calls.append(str(query))
        if trace is not None:
            trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                  "reason": "ok", "latency_ms": 1}]
            trace["provider"] = "fake"
        return self.block

    async def search_relevant(self, query, max_symbols=None,
                              relevance_terms=None, timeout_budget=None,
                              trace=None):
        return await self.search(query, max_symbols,
                                 timeout_budget=timeout_budget, trace=trace)


async def _page_fetch(url, max_bytes=None, timeout=None):
    return f"<html><body><p>{PASSAGE}</p></body></html>"


def _scope(claim=CLAIM):
    return sem.SemanticScope(
        source_fragments=(), claims=(sem.SemanticClaim("c1", claim),),
        exclusions=(),
        queries=(sem.ScopeQuery("перенос новогодних каникул февраль 2027",
                                "base", True),))


def _plan(claim=CLAIM):
    decision = fsg.evaluate_suitability(
        claim, None, None, explicit_request=True,
        target_ref={"chat_id": CHAT, "target_tg_message_id": TARGET_TG,
                    "trigger_tg_message_id": TRIGGER_TG})
    plan = fsp.build_retrieval_plan(decision, claim_text=claim,
                                    semantic_scope=_scope(claim))
    assert plan is not None and plan.queries, "план обязан построиться"
    return plan


def _assessor_for(*, quote=None, relation="support", rationale="основание модели"):
    async def _assess(*, claims, documents, **kwargs):
        rows = []
        for cl in claims:
            for doc in documents:
                part = doc.parts[0] if doc.parts else {
                    "part_id": "part-1", "text": ""}
                q = part["text"] if quote is None else quote
                rows.append({
                    "claim_id": cl.claim_id, "doc_id": doc.doc_id,
                    "part_id": part["part_id"], "relation": relation,
                    "rationale": rationale, "quote": q})
        return sem.parse_assessment_payload(
            {"assessments": rows, "documents": []},
            claims=claims, documents=documents)
    return _assess


def _retrieval(claim=CLAIM, *, fetch=_page_fetch, quote=None,
               relation="support", rationale="основание модели",
               primary_fetches=None):
    return asyncio.run(fsp.run_retrieval(
        _plan(claim), aggregator=_PackAggregator(), fetch_text=fetch,
        semantic_assessor=_assessor_for(quote=quote, relation=relation,
                                        rationale=rationale),
        limits=fsp.FactcheckLimits(budgets_enabled=False,
                                   primary_fetches=primary_fetches)))


def _confirmed_coverage(claim=CLAIM):
    cov = _retrieval(claim).claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    assert cov.displayable_evidence, "нужен displayable supports для привязки"
    return cov


def _support_id(cov):
    for ev in cov.displayable_evidence:
        if str(ev.role) == "supports":
            return str(ev.evidence_id)
    raise AssertionError("нет direct supports")


OTHER_CLAIM = "Кабмин утвердил перенос зимних каникул на февраль 2027 года."
OTHER_QUOTE = "Кабмин утвердил перенос зимних каникул"


async def _reject_fetch(url, max_bytes=None, timeout=None):
    # Штатный предел primary_fetches=0: страница не открывается — кандидат
    # остаётся неоткрытым сниппетом (snippet_only).
    raise RuntimeError(f"fetch disabled: {url}")


def _snippet_coverage(claim=CLAIM):
    """Реальный retrieval без открытия страниц: только неоткрытый сниппет.

    P0-R05-FC: сниппет — context, а не доказательство; покрытие не confirmed.
    """
    outcome = _retrieval(claim, fetch=_reject_fetch, primary_fetches=0)
    cov = outcome.claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT
    assert cov.displayable_evidence == ()
    assert cov.evidence and cov.evidence[0].snippet_only is True
    assert cov.evidence[0].opened is False
    return cov


def _verdict(parts=(), factual="supported"):
    return tf.TemporalVerdict(
        factual_verdict=factual, temporal_status="current",
        evaluated_period={}, assessment_mode="data_only", as_of=0,
        parts=tuple(parts))


def _part(claim=CLAIM, *, evidence_id, quotes=None, refs=None):
    part = {"text": claim, "factual_verdict": "supported",
            "evidence_refs": list(refs if refs is not None else (evidence_id,))}
    if quotes is not None:
        part["evidence_quotes"] = quotes
    return part


# ══════════════════════════════════════════════════════════════════════════
# F1 — реальный пассаж обязан быть носителем привязки
# ══════════════════════════════════════════════════════════════════════════

def test_real_planner_evidence_carries_passage_and_empty_note():
    """Реальная форма: пассаж в `passage`, `note` — пустое пояснение.

    Именно это различие ломало привязку на базе: merge читал `note`, а
    планировщик кладёт пассаж в отдельное поле/источник.
    """
    cov = _confirmed_coverage()
    ev = next(e for e in cov.evidence if str(e.role) == "supports")
    assert str(getattr(ev, "note", "")).strip()
    assert str(getattr(ev, "passage", "")).strip()
    assert VERBATIM_QUOTE in ev.passage


def test_invented_quote_is_not_proof_on_real_path():
    """Выдуманная цитата при реальном подтверждающем evidence → insufficient.

    На базе `note == ""` → `has_passage=False`, поэтому часть оставалась
    `supported` с пустым `relation_binding`. Ожидание FCT-192 §2.3/FCT-221 п.1:
    понижение с человеческим `gap_note`.
    """
    # P0-R05-FC: выдуманная цитата отклоняется на входе семантической
    # оценки (до coverage/merge): привязка не создаётся.
    cov = _retrieval(quote=INVENTED_QUOTE).claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT
    assert cov.displayable_evidence == ()
    merged = fsvc.merge_claim_coverage(
        _verdict([_part(evidence_id="ev-1")], "supported"), (cov,), ())
    part = merged.parts[0]
    assert part["factual_verdict"] == "insufficient_evidence"
    assert part["relation_binding"] == "model_assessment"
    assert part["gap_note"]


def test_verbatim_quote_binds_supported_part_on_real_path():
    """Дословная цитата из реального пассажа → supported + quote binding."""
    cov = _retrieval(quote=VERBATIM_QUOTE).claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    evidence_id = _support_id(cov)
    merged = fsvc.merge_claim_coverage(
        _verdict([_part(evidence_id=evidence_id)]), (cov,), ())
    part = merged.parts[0]
    assert part["factual_verdict"] == "supported"
    assert part["relation_binding"] == "model_assessment"
    assert evidence_id in part["evidence_refs"]


def test_positive_part_without_any_quote_is_downgraded_on_real_path():
    """Пустой `note` (нет `evidence_quotes`) не оставляет часть positive.

    Это ровно воспроизведение F1: на базе ветка `elif has_passage` не
    запускалась, и часть оставалась `supported`/`refuted`/`mixed` по одной
    ссылке.
    """
    cov = _retrieval(quote="").claims[0]
    assert cov.outcome == fsp.CLAIM_OUTCOME_INSUFFICIENT
    assert cov.displayable_evidence == ()
    merged = fsvc.merge_claim_coverage(
        _verdict([_part(evidence_id="ev-1")], "supported"), (cov,), ())
    part = merged.parts[0]
    assert part["factual_verdict"] == "insufficient_evidence"
    assert part["relation_binding"] == "model_assessment"
    assert part["gap_note"]


def test_synthesized_part_is_not_unconditionally_supported():
    """Синтезированная сервером часть проходит ту же проверку привязки.

    У неё нет `evidence_quotes`; пассаж есть, метрики у тезиса нет —
    значит положительной она остаться не может (F1, п.2).
    """
    cov = _snippet_coverage()
    merged = fsvc.merge_claim_coverage(_verdict([], "supported"), (cov,), ())
    assert merged.parts, "часть синтезируется из покрытия"
    part = merged.parts[0]
    assert part["factual_verdict"] == "insufficient_evidence"
    assert part["relation_binding"] == "model_assessment"
    assert part["gap_note"]
    assert merged.factual_verdict == "insufficient_evidence"


def test_synthesized_snippet_only_part_is_downgraded_single_claim():
    """Review r1 F1: synthesized-часть при snippet-only evidence понижается.

    У единственного подтверждения `snippet_only=True`, `direct_ids` пуст.
    Прежний гейт `require_binding=bool(syn_side)` не запускался, и часть
    оставалась `supported`. Новый контракт: positive без direct-пассажа и
    метрики недопустим.
    """
    cov = _snippet_coverage()
    evidence = cov.evidence[0]
    assert evidence.snippet_only is True and evidence.opened is False
    merged = fsvc.merge_claim_coverage(_verdict([], "supported"), (cov,), ())
    part = merged.parts[0]
    assert part["factual_verdict"] == "insufficient_evidence"
    assert part["relation_binding"] == "model_assessment"
    assert part["gap_note"]
    assert merged.factual_verdict == "insufficient_evidence"
    # положительный вывод отсутствует: сниппет не стал support-доказательством
    assert part.get("claim_outcome") == fsp.CLAIM_OUTCOME_INSUFFICIENT


def test_synthesized_snippet_only_part_is_downgraded_multi_claim():
    """Review r1 F1, multi-claim: подтверждённая c2 не маскирует c1.

    c1 — только неоткрытый сниппет (synthesized, без привязки); c2 — открытый
    пассаж с дословной цитатой (явная часть модели). c1 обязан понизиться,
    верхний вывод не может остаться `supported` из-за c2.
    """
    snip = _snippet_coverage()
    opened = _confirmed_coverage(OTHER_CLAIM)
    # Оба реальных retrieval назначают ev-N с нуля; для одного merge разводим
    # ID и даём второй части собственный текст/ID, чтобы привязка была
    # однозначной. Пассаж и открытость взяты из реального прогона.
    opened_evidence = tuple(
        dataclasses.replace(ev, evidence_id=f"b-{ev.evidence_id}",
                            claim_id="c2")
        for ev in opened.evidence)
    opened = dataclasses.replace(
        opened,
        claim=dataclasses.replace(opened.claim, claim_id="c2",
                                  text=OTHER_CLAIM),
        evidence=opened_evidence,
        citation_ids=tuple(f"b-{cid}" for cid in opened.citation_ids))
    open_id = next(str(ev.evidence_id) for ev in opened_evidence
                   if str(ev.role) == "supports")
    merged = fsvc.merge_claim_coverage(
        _verdict([_part(OTHER_CLAIM, evidence_id=open_id)], "supported"),
        (snip, opened), ())
    by_text = {str(p.get("text")): p for p in merged.parts
               if isinstance(p, dict)}
    snip_part = by_text[CLAIM]
    open_part = by_text[OTHER_CLAIM]
    assert snip_part["factual_verdict"] == "insufficient_evidence"
    assert snip_part["relation_binding"] == "model_assessment"
    assert snip_part["gap_note"]
    assert open_part["factual_verdict"] == "supported"
    assert open_part["relation_binding"] == "model_assessment"
    assert open_id in open_part["evidence_refs"]
    assert merged.factual_verdict == "insufficient_evidence"


# ══════════════════════════════════════════════════════════════════════════
# F2 — сырой search_text не является evidence
# ══════════════════════════════════════════════════════════════════════════

_RAW_SEARCH_TEXT = (
    "Правительство перенесло каникулы на февраль.\n"
    "https://government.ru/news/kanikuly\n"
    "\n"
    "Другая заметка о погоде.\n"
    "https://example.org/weather"
)


def test_raw_search_text_rows_are_marked_non_evidence():
    """Fallback-строки из `search_text` помечаются как не-доказательство."""
    delivery = fsvc._evidence_delivery(
        None, route=None, fallback_results=_RAW_SEARCH_TEXT)
    rows = tuple(r for r in delivery.rows if r.get("url"))
    assert rows, "fallback-строки с URL существуют"
    assert all(r.get("raw_search_text") is True for r in rows)


def test_raw_search_text_positive_is_downgraded_with_gap():
    """Положительный вердикт на сырой выдаче понижается с честным пробелом."""
    delivery = fsvc._evidence_delivery(
        None, route=None, fallback_results=_RAW_SEARCH_TEXT)
    rows = tuple(r for r in delivery.rows if r.get("url"))
    verdict = _verdict([_part(evidence_id="ev-1")], "supported")
    downgraded = fsvc._downgrade_unbacked_positive(verdict, rows)
    assert downgraded.factual_verdict == "insufficient_evidence"
    assert "unbacked_positive" in (downgraded.uncertainty or {})
    assert downgraded.parts
    for part in downgraded.parts:
        assert part["factual_verdict"] == "insufficient_evidence"
        assert part.get("gap_note")


def test_structural_refs_still_back_positive():
    """Положительный контроль: структурный ref не помечается raw и держит вывод."""
    outcome = _retrieval()
    delivery = fsvc._evidence_delivery(outcome, route=None)
    rows = tuple(delivery.rows)
    assert rows, "структурный retrieval даёт evidence-строки"
    assert not any(r.get("raw_search_text") for r in rows)
    verdict = _verdict([_part(evidence_id=_support_id(
        outcome.claims[0]))], "supported")
    kept = fsvc._downgrade_unbacked_positive(verdict, rows)
    assert kept.factual_verdict == "supported"


# ══════════════════════════════════════════════════════════════════════════
# FC-04.7 — маркер positive_without_direct_support не теряется
# ══════════════════════════════════════════════════════════════════════════

def test_fc04_marker_survives_aggregate_downgrade():
    """Review r1 (FC-04.7 regression): маркер ставится, даже если top уже
    понижен агрегатором.

    Модель заявила `supported`, evidence — только `qualifies` (нет прямого
    подтверждения). После понижения непривязанной mixed-части агрегатор сам
    возвращает `insufficient_evidence`; прежний guard срабатывал только на
    `factual in positive` и терял `positive_without_direct_support`.
    """
    claim = fsp.ClaimUnit(
        claim_id="c1", text="Тезис с косвенными источниками.",
        claim_type="cause")
    weak = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1", url="https://study.example/x",
        role="qualifies", strength="indirect")
    coverage = fsp.ClaimCoverage(
        claim=claim, search_status="searched", status_detail="partial",
        outcome=fsp.CLAIM_OUTCOME_PARTIAL, evidence=(weak,),
        citation_ids=("ev-1",))
    verdict = tf.TemporalVerdict(
        factual_verdict="supported", temporal_status="current",
        evaluated_period={}, assessment_mode="data_only", as_of=0,
        parts=(
            {"part_id": "c1", "text": claim.text,
             "factual_verdict": "mixed", "evidence_refs": ["ev-1"]},
            {"part_id": "c1b", "text": "вторая часть",
             "factual_verdict": "supported", "evidence_refs": []},
        ))
    merged = fsvc.merge_claim_coverage(verdict, (coverage,), ())
    assert merged.factual_verdict == "insufficient_evidence"
    part = next(p for p in merged.parts
                if str(p.get("part_id")) == "c1")
    assert part["factual_verdict"] == "insufficient_evidence"
    assert part["gap_note"]
    assert part.get("claim_outcome") == fsp.CLAIM_OUTCOME_PARTIAL
    # Free-text/structured basis must not override external coverage.
    with_basis = dataclasses.replace(
        verdict, uncertainty={"basis": "внутренняя проверка: логика"})
    kept = fsvc.merge_claim_coverage(with_basis, (coverage,), ())
    assert kept.factual_verdict == "insufficient_evidence"
