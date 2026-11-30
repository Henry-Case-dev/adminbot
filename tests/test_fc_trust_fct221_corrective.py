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

import asyncio

from services import factcheck_planner as fsp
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

    async def search_relevant(self, query, max_symbols=None,
                              relevance_terms=None, timeout_budget=None,
                              trace=None):
        self.calls.append(str(query))
        return self.block


async def _page_fetch(url, max_bytes=None, timeout=None):
    return f"<html><body><p>{PASSAGE}</p></body></html>"


def _plan(claim=CLAIM):
    decision = fsg.evaluate_suitability(
        claim, None, None, explicit_request=True,
        target_ref={"chat_id": CHAT, "target_tg_message_id": TARGET_TG,
                    "trigger_tg_message_id": TRIGGER_TG})
    plan = fsp.build_retrieval_plan(decision, claim_text=claim)
    assert plan is not None and plan.queries, "план обязан построиться"
    return plan


def _retrieval(claim=CLAIM):
    return asyncio.run(fsp.run_retrieval(
        _plan(claim), aggregator=_PackAggregator(), fetch_text=_page_fetch,
        limits=OFF_LIMITS))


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
    assert str(getattr(ev, "note", "")) == ""
    assert str(getattr(ev, "passage", "")).strip()
    assert VERBATIM_QUOTE in ev.passage


def test_invented_quote_is_not_proof_on_real_path():
    """Выдуманная цитата при реальном подтверждающем evidence → insufficient.

    На базе `note == ""` → `has_passage=False`, поэтому часть оставалась
    `supported` с пустым `relation_binding`. Ожидание FCT-192 §2.3/FCT-221 п.1:
    понижение с человеческим `gap_note`.
    """
    cov = _confirmed_coverage()
    evidence_id = _support_id(cov)
    merged = fsvc.merge_claim_coverage(
        _verdict([_part(evidence_id=evidence_id,
                        quotes={evidence_id: INVENTED_QUOTE})]),
        (cov,), ())
    part = merged.parts[0]
    assert part["factual_verdict"] == "insufficient_evidence"
    assert part["relation_binding"] == ""
    assert part["gap_note"]


def test_verbatim_quote_binds_supported_part_on_real_path():
    """Дословная цитата из реального пассажа → supported + quote binding."""
    cov = _confirmed_coverage()
    evidence_id = _support_id(cov)
    merged = fsvc.merge_claim_coverage(
        _verdict([_part(evidence_id=evidence_id,
                        quotes={evidence_id: VERBATIM_QUOTE})]),
        (cov,), ())
    part = merged.parts[0]
    assert part["factual_verdict"] == "supported"
    assert part["relation_binding"] == "quote"


def test_positive_part_without_any_quote_is_downgraded_on_real_path():
    """Пустой `note` (нет `evidence_quotes`) не оставляет часть positive.

    Это ровно воспроизведение F1: на базе ветка `elif has_passage` не
    запускалась, и часть оставалась `supported`/`refuted`/`mixed` по одной
    ссылке.
    """
    cov = _confirmed_coverage()
    evidence_id = _support_id(cov)
    merged = fsvc.merge_claim_coverage(
        _verdict([_part(evidence_id=evidence_id)]), (cov,), ())
    part = merged.parts[0]
    assert part["factual_verdict"] == "insufficient_evidence"
    assert part["relation_binding"] == ""
    assert part["gap_note"]


def test_synthesized_part_is_not_unconditionally_supported():
    """Синтезированная сервером часть проходит ту же проверку привязки.

    У неё нет `evidence_quotes`; пассаж есть, метрики у тезиса нет —
    значит положительной она остаться не может (F1, п.2).
    """
    cov = _confirmed_coverage()
    merged = fsvc.merge_claim_coverage(_verdict([], "supported"), (cov,), ())
    assert merged.parts, "часть синтезируется из покрытия"
    part = merged.parts[0]
    assert part["factual_verdict"] == "insufficient_evidence"
    assert part["relation_binding"] == ""
    assert part["gap_note"]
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
    retrieval = _retrieval()
    delivery = fsvc._evidence_delivery(retrieval, route=None)
    rows = tuple(delivery.rows)
    assert rows, "структурный retrieval даёт evidence-строки"
    assert not any(r.get("raw_search_text") for r in rows)
    verdict = _verdict([_part(evidence_id=_support_id(
        retrieval.claims[0]))], "supported")
    kept = fsvc._downgrade_unbacked_positive(verdict, rows)
    assert kept.factual_verdict == "supported"
