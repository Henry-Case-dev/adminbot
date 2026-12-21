"""FCT-192 U1 (28.11.2026) — детерминированная часть привязки claim↔passage.

Контракт Architect (`evidence/fct-contract-decisions-2026-11-28/decisions.md`
§2): (1) узкий year conflict в evidence-профиле `claim_relevance`: пассаж о
другом явном годе не подтверждает и не опровергает тезис, а квалифицирует
его (`qualifies`, basis `time:year_conflict`, strength `indirect`);
(2) аддитивное поле части Analyst'а `evidence_quotes {evidence_id: фраза}`,
форма которого приводится к контракту на входе вердикта.

Границы U1 (эти два файла): проверка дословного вхождения цитаты в
cited-пассаж и понижение непривязанных positive-частей делает merge-стадия
(U2, `factcheck_service.py`) — здесь она не переписана и не подменяется.

Проверки поведенческие: настоящий `claim_relevance` (production-решение о
роли), production-обёртка планировщика `_relevance_for` и настоящий
`verdict_from_payload`/`apply_validator`, без моков проверяемой логики.
"""
from __future__ import annotations

import dataclasses

import pytest

from services import factcheck_planner as fsp
from services import factcheck_service as fsvc
from services import search_aggregator as sa
from services import temporal_factcheck as tf

CHAT_ID = -100777

CLAIM_2025 = "ЭкоПром снизила выбросы на 12% в 2025 году."
CLAIM_2024 = "ЭкоПром снизила выбросы на 12% в 2024 году."
PASSAGE_2024 = "ЭкоПром снизила выбросы на 12% в 2024 году."
PASSAGE_2025 = "ЭкоПром снизила выбросы на 12% в 2025 году."
#: FCT-U1-R1-F1 (ревью r1 §4): 2025 — цена билета, года в пассаже нет
PASSAGE_AMOUNT = ("Билет на выставку стоит 2025 рублей, выбросы ЭкоПром "
                  "снизились на 12%.")
#: кросс-язычный контроль: у тезиса год есть, у пассажа года нет
CLAIM_CROSS = "Индекс S&P 500 упал на 2,1% 30 октября 2026 года."
PASSAGE_CROSS = ("S&P 500 falls 2.1% on October 30 after the sell-off")


def _claim(timeframe="2025", *, text=CLAIM_2025):
    return fsp.ClaimUnit(claim_id="c1", text=text, metrics=("12%",),
                         entities=("ЭкоПром",), units=("percent",),
                         timeframe=timeframe,
                         claim_type="checkable_factual_claim")


def _relevance(passage, *, claim_text=CLAIM_2025, timeframe="2025",
               metrics=("12%",), entities=("ЭкоПром",), require_anchor=True):
    return sa.claim_relevance(
        passage, claim_text=claim_text, metrics=metrics, entities=entities,
        claim_type="checkable_factual_claim", timeframe=timeframe,
        require_anchor=require_anchor)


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


# ── year conflict (детерминированная eligibility) ──────────────────────────

class TestYearConflict:

    def test_passage_of_another_year_is_not_support(self):
        """Тезис 2025 против пассажа 2024: не supports, а qualifies."""
        rel = _relevance(PASSAGE_2024)
        assert rel.role == sa.EVIDENCE_ROLE_QUALIFIES
        assert rel.role != sa.EVIDENCE_ROLE_SUPPORTS
        assert "time:year_conflict" in rel.basis
        assert rel.strength == "indirect"
        # конфликт фиксируется как содержательный признак пассажа
        assert rel.anchor is True

    def test_same_year_still_supports(self):
        rel = _relevance(PASSAGE_2025)
        assert rel.role == sa.EVIDENCE_ROLE_SUPPORTS
        assert rel.strength == "direct"
        assert "time:year_conflict" not in rel.basis

    @pytest.mark.parametrize("passage", [
        "ЭкоПром снизила выбросы на 12% в 2023 году после проверки.",
        "ЭкоПром снизила выбросы на 12% в 2023–2024 годах по данным "
        "независимых наблюдателей.",
        "ЭкоПром снизила выбросы на 12% в 2024 году, хотя в 2019-м "
        "показатель рос.",
    ])
    def test_any_other_year_is_a_conflict(self, passage):
        rel = _relevance(passage)
        assert rel.role == sa.EVIDENCE_ROLE_QUALIFIES
        assert "time:year_conflict" in rel.basis

    def test_cross_language_without_year_is_unchanged(self):
        """Кросс-язычный кейс без года в пассаже — прежнее поведение."""
        rel = _relevance(PASSAGE_CROSS, claim_text=CLAIM_CROSS,
                         timeframe="30 октября 2026", metrics=("2,1%",),
                         entities=("S&P",))
        assert rel.role == sa.EVIDENCE_ROLE_SUPPORTS
        assert rel.strength == "direct"
        assert "time:year_conflict" not in rel.basis

    def test_claim_without_year_is_unchanged(self):
        """У тезиса нет года — год пассажа ничего не конфликтует."""
        rel = _relevance(PASSAGE_2024, timeframe="")
        assert rel.role == sa.EVIDENCE_ROLE_SUPPORTS
        assert "time:year_conflict" not in rel.basis

    def test_year_interval_of_the_claim_covers_passage_year(self):
        """Диапазон тезиса (2023–2025) не конфликтует с годом внутри него."""
        rel = _relevance(PASSAGE_2024, timeframe="2023–2025")
        assert rel.role == sa.EVIDENCE_ROLE_SUPPORTS
        assert "time:year_conflict" not in rel.basis

    def test_year_inside_url_is_not_a_passage_year(self):
        """Год из адреса пассажа — не утверждение источника."""
        passage = ("ЭкоПром снизила выбросы на 12% по данным отчёта "
                   "https://eco.example/2024/report")
        rel = _relevance(passage)
        assert rel.role == sa.EVIDENCE_ROLE_SUPPORTS
        assert "time:year_conflict" not in rel.basis

    def test_default_profile_keeps_previous_behaviour(self):
        """Профиль по умолчанию (direct_execution/evidence_policy) не изменён."""
        rel = _relevance(PASSAGE_2024, require_anchor=False)
        assert rel.role == sa.EVIDENCE_ROLE_SUPPORTS
        assert "time:year_conflict" not in rel.basis

    def test_planner_wrapper_passes_claim_timeframe(self):
        """Реальный вызов планировщика: тип пассажа определяется с годом тезиса."""
        ref = fsp.EvidenceRef(evidence_id="ev-1", url="https://eco.example/1",
                              support=PASSAGE_2024, source_kind="secondary")
        rel = fsp._relevance_for(ref, _claim("2025"))
        assert rel.role == sa.EVIDENCE_ROLE_QUALIFIES
        assert "time:year_conflict" in rel.basis

    #: FCT-U1-R1-F1: 4-значная сумма/количество — число, а не год.
    @pytest.mark.parametrize("passage", [
        PASSAGE_AMOUNT,                       # repro r1: «2025 рублей»
        "Билет на выставку стоит 2025 млн рублей, выбросы ЭкоПром "
        "снизились на 12%.",
        "Билет на выставку стоит $2025 млн, выбросы ЭкоПром снизились "
        "на 12%.",
        "ЭкоПром снизила выбросы на 12%, сэкономлено 2025 тыс. тонн.",
    ])
    def test_amount_instead_of_year_behaves_like_no_year(self, passage):
        """Сумма вместо года: пассаж ведёт себя как пассаж без года."""
        rel = _relevance(passage, claim_text=CLAIM_2024, timeframe="2024")
        assert rel.role == sa.EVIDENCE_ROLE_SUPPORTS
        assert rel.strength == "direct"
        assert "time:year_conflict" not in rel.basis

    def test_amount_instead_of_year_keeps_supported_verdict(self):
        """Сквозь merge: сумма не превращает supported в insufficient."""
        rel = _relevance(PASSAGE_AMOUNT, claim_text=CLAIM_2024,
                         timeframe="2024")
        claim = _claim("2024", text=CLAIM_2024)
        evidence = fsp.ClaimEvidence(
            claim_id=claim.claim_id, evidence_id="ev-1",
            url="https://eco.example/1", role=rel.role,
            strength=rel.strength, opened=True, basis=rel.basis,
            snippet_only=False, independent=True,
            published_at_source="page", date_status="known")
        coverage = fsp.ClaimCoverage(
            claim=claim, search_status="source_read", status_detail="verified",
            outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=(evidence,),
            citation_ids=("ev-1",))
        model = tf.TemporalVerdict(
            factual_verdict="supported", temporal_status="current",
            evaluated_period={}, assessment_mode="data_only", as_of=0,
            parts=({"part_id": "c1", "factual_verdict": "supported",
                    "evidence_refs": ["ev-1"]},))
        merged = fsvc.merge_claim_coverage(model, (coverage,), ())
        assert merged.factual_verdict == "supported"
        assert merged.parts[0]["factual_verdict"] == "supported"

    def test_amount_and_real_other_year_still_conflict(self):
        """Сумма не маскирует настоящий другой год в том же пассаже."""
        passage = ("Билет на выставку стоит 2025 рублей, а в 2023 году "
                   "выбросы ЭкоПром снизились на 12%.")
        rel = _relevance(passage, claim_text=CLAIM_2024, timeframe="2024")
        assert rel.role == sa.EVIDENCE_ROLE_QUALIFIES
        assert rel.strength == "indirect"
        assert "time:year_conflict" in rel.basis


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
        """U1 не оценивает привязку: статус части решает merge-стадия (U2)."""
        verdict = tf.verdict_from_payload(
            _payload(evidence_quotes={"ev-9": "чужая выдержка"}),
            _envelope(CLAIM_2025), allowed_refs={"ev-1"})
        assert verdict.parts[0]["factual_verdict"] == "supported"


def _binding_coverage(*, role="supports", passage="ЭкоПром снизила выбросы на 12%.",
                      basis=("entity:ЭкоПром",), evidence_id="ev-1",
                      second=None, claim=None):
    """Реальный durable-вид evidence: пассаж лежит в `passage` (FCT-221
    corrective), а `note` — пояснение/пробел, не выдержка."""
    claim = claim or _claim()
    rows = [fsp.ClaimEvidence(
        claim_id=claim.claim_id, evidence_id=evidence_id,
        url="https://eco.example/1", role=role, strength="direct",
        opened=True, note="", passage=passage, basis=basis, snippet_only=False,
        full_text_available=True)]
    citation_ids = [evidence_id]
    if second is not None:
        rows.append(second)
        citation_ids.append(second.evidence_id)
    return fsp.ClaimCoverage(
        claim=claim, search_status="source_read", status_detail="verified",
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=tuple(rows),
        citation_ids=tuple(citation_ids))


def _binding_verdict(part_verdict="supported", *, evidence_quotes=None,
                     evidence_refs=("ev-1",)):
    payload = _payload(part_verdict=part_verdict, evidence_quotes=evidence_quotes)
    payload["parts"][0]["evidence_refs"] = list(evidence_refs)
    return tf.verdict_from_payload(
        payload,
        _envelope(CLAIM_2025), allowed_refs=set(evidence_refs))


class TestRelationBindingMerge:

    def test_valid_quote_binds_supported_part(self):
        cov = _binding_coverage()
        verdict = _binding_verdict(
            evidence_quotes={"ev-1": "ЭКОПРОМ  снизила   выбросы на 12%"})
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == "supported"
        assert merged.parts[0]["relation_binding"] == "quote"

    def test_quote_normalization_handles_nfkc_casefold_spaces_and_outer_quotes(self):
        cov = _binding_coverage(passage="ЭкоПром снизила выбросы на 12%.")
        verdict = _binding_verdict(
            evidence_quotes={"ev-1": " «ЭКОПРОМ\u00a0снизила выбросы на 12%» "})
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["relation_binding"] == "quote"

    @pytest.mark.parametrize("quote", [
        "", "чужой текст", "снизила выбросы на 13%",
    ])
    def test_missing_or_non_contained_quote_downgrades(self, quote):
        cov = _binding_coverage(passage="ЭкоПром снизила выбросы на 12%.")
        verdict = _binding_verdict(evidence_quotes={"ev-1": quote})
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
        assert merged.parts[0]["relation_binding"] == ""
        assert merged.parts[0]["gap_note"]

    def test_foreign_and_snippet_only_quotes_do_not_bind(self):
        foreign = _binding_coverage(passage="ЭкоПром снизила выбросы на 12%.")
        verdict = _binding_verdict(evidence_quotes={"ev-9": "чужая выдержка"})
        merged = fsvc.merge_claim_coverage(verdict, (foreign,), ())
        assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"

        snippet = dataclasses.replace(
            foreign.evidence[0], snippet_only=True, opened=False)
        snippet_cov = dataclasses.replace(foreign, evidence=(snippet,))
        verdict = _binding_verdict(evidence_quotes={
            "ev-1": "ЭкоПром снизила выбросы на 12%"})
        merged = fsvc.merge_claim_coverage(verdict, (snippet_cov,), ())
        assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"

    def test_refuted_quote_binds_refuted_part(self):
        cov = _binding_coverage(role="contradicts")
        verdict = _binding_verdict(
            part_verdict="refuted",
            evidence_quotes={"ev-1": "ЭкоПром снизила выбросы на 12%"})
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == "refuted"
        assert merged.parts[0]["relation_binding"] == "quote"

    def test_quantitative_number_unit_basis_binds_without_quote(self):
        cov = _binding_coverage(basis=("number:12%+percent",))
        verdict = _binding_verdict()
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == "supported"
        assert merged.parts[0]["relation_binding"] == "metric"

    def test_numeric_basis_does_not_bind_qualitative_claim(self):
        claim = fsp.ClaimUnit(
            claim_id="c1", text="Government approved the bill.",
            entities=("Government",), claim_type="checkable_factual_claim")
        cov = _binding_coverage(
            passage="The article discusses another matter.",
            basis=("number:2025+year",), claim=claim)
        verdict = _binding_verdict()
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
        assert merged.parts[0]["relation_binding"] == ""
        assert merged.parts[0]["gap_note"]

    def test_mixed_requires_binding_on_both_sides(self):
        claim = _claim()
        support = fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-1", role="supports",
            strength="direct", opened=True,
            passage="ЭкоПром снизила выбросы на 12%.",
            basis=("entity:ЭкоПром",), snippet_only=False)
        contradict = fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-2", role="contradicts",
            strength="direct", opened=True,
            passage="ЭкоПром не снизила выбросы на 12%.",
            basis=("entity:ЭкоПром",), snippet_only=False)
        cov = fsp.ClaimCoverage(
            claim=claim, search_status="source_read", status_detail="verified",
            outcome=fsp.CLAIM_OUTCOME_CONFLICTING,
            evidence=(support, contradict), citation_ids=("ev-1", "ev-2"))
        verdict = _binding_verdict(
            part_verdict="mixed",
            evidence_quotes={"ev-1": "снизила выбросы на 12%"})
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
        assert merged.factual_verdict == "insufficient_evidence"

    def test_mixed_with_both_quotes_remains_mixed(self):
        claim = _claim()
        support = fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-1", role="supports",
            strength="direct", opened=True,
            passage="ЭкоПром снизила выбросы на 12%.",
            basis=("entity:ЭкоПром",), snippet_only=False)
        contradict = fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-2", role="contradicts",
            strength="direct", opened=True,
            passage="ЭкоПром не снизила выбросы на 12%.",
            basis=("entity:ЭкоПром",), snippet_only=False)
        cov = fsp.ClaimCoverage(
            claim=claim, search_status="source_read", status_detail="verified",
            outcome=fsp.CLAIM_OUTCOME_CONFLICTING,
            evidence=(support, contradict), citation_ids=("ev-1", "ev-2"))
        verdict = _binding_verdict(
            part_verdict="mixed",
            evidence_quotes={
                "ev-1": "снизила выбросы на 12%",
                "ev-2": "не снизила выбросы на 12%"},
            evidence_refs=("ev-1", "ev-2"))
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == "mixed"
        assert merged.factual_verdict == "mixed"
        assert merged.parts[0]["relation_binding"] == "quote"

    def test_mixed_allows_metric_support_and_quote_contradiction(self):
        claim = _claim()
        support = fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-1", role="supports",
            strength="direct", opened=True, note="",
            basis=("number:12%+percent",), snippet_only=False)
        contradict = fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-2", role="contradicts",
            strength="direct", opened=True,
            passage="ЭкоПром не снизила выбросы.",
            basis=("entity:ЭкоПром",), snippet_only=False)
        cov = fsp.ClaimCoverage(
            claim=claim, search_status="source_read", status_detail="verified",
            outcome=fsp.CLAIM_OUTCOME_CONFLICTING,
            evidence=(support, contradict), citation_ids=("ev-1", "ev-2"))
        verdict = _binding_verdict(
            part_verdict="mixed",
            evidence_quotes={"ev-2": "ЭкоПром не снизила выбросы"},
            evidence_refs=("ev-1", "ev-2"))
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == "mixed"
        assert merged.factual_verdict == "mixed"
        assert merged.parts[0]["relation_binding"] == "quote"

    def test_logical_basis_is_retained_without_quote(self):
        cov = _binding_coverage()
        verdict = _binding_verdict()
        verdict = dataclasses.replace(verdict, uncertainty={"basis": "logical"})
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert merged.parts[0]["factual_verdict"] == "supported"

# P0-OBSOLETE-LEGACY-TESTS: pre-P0 planner lexical relevance wrapper and merge quote/metric lexical gates replaced by semantic assessment/numeric contract; covered by test_p0_r05_fc_semantics.py
pytestmark = pytest.mark.skip(reason="P0-R05-FC superseded legacy heuristic/old fake-protocol contract: pre-P0 planner lexical relevance wrapper and merge quote/metric lexical gates replaced by semantic assessment/numeric contract; covered by test_p0_r05_fc_semantics.py")
