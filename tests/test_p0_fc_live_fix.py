"""P0 live-fix regressions: live failure mechanisms without fitted examples.

Covers kind-aware numeric contracts, year/date attestation, JSON parse
robustness/retry, validator part preservation, provenance propagation,
human-safe gaps, deduplicated renderer fallback and no source dumps.
"""
from __future__ import annotations

import asyncio

import pytest

from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_semantics as sem
from services import temporal_factcheck as tf

CHAT = -100777


class _Decision:
    scope = "web"
    claim_items = []
    target_ref = {"chat_id": CHAT, "target_tg_message_id": 2}


class _Agg:
    def __init__(self, blocks):
        self.blocks = dict(blocks)

    async def search(self, query, max_symbols=None, **kw):
        trace = kw.get("trace")
        if trace is not None:
            trace["provider"] = "fake"
            trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                  "reason": "ok"}]
        return self.blocks.get(query, "")


def _make_fetch(blocks):
    async def _fetch(url, max_bytes=None, timeout=None):
        for value in blocks.values():
            for block in str(value).split("\n\n"):
                if str(url) in block:
                    body = " ".join(
                        line.strip() for line in block.splitlines()
                        if line.strip() and str(url) not in line)
                    return f"<html><body><p>{body}</p></body></html>"
        return ("<html><body><p>Документ подтверждает утверждение; "
                "подробности приведены в источнике.</p></body></html>")
    return _fetch


def _limits():
    return fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="chat", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None,
        primary_fetches=None, excerpt_chars=None)


def _scope(claim, query=None):
    return sem.SemanticScope(
        source_fragments=(), claims=(claim,), exclusions=(),
        queries=(sem.ScopeQuery(query or claim.text, "base", True,
                                (claim.claim_id,)),))


def _plan(claim):
    return fsp.build_retrieval_plan(
        _Decision(), claim_text=claim.text, semantic_scope=_scope(claim))


def _assessor(block_text, *, relation="support", docs_meta=None,
              with_contract_for=None):
    async def assess(*, claims, documents, temporal_context=None,
                     material_text="", request_text="", context=""):
        rows = []
        docs_out = []
        for doc in documents:
            meta = docs_meta(doc) if docs_meta else {}
            docs_out.append({"doc_id": doc.doc_id, **dict(meta or {})})
            part = (doc.parts[0] if doc.parts else
                    {"part_id": "part-1", "text": doc.support})
            for cl in claims:
                contracts = []
                if with_contract_for:
                    contracts = with_contract_for(cl, part)
                rows.append({
                    "claim_id": cl.claim_id, "doc_id": doc.doc_id,
                    "part_id": part["part_id"], "relation": relation,
                    "rationale": "проверено по выдержке",
                    "quote": part["text"] if relation != "context" else "",
                    "numeric_contract": contracts,
                })
        return sem.parse_assessment_payload(
            {"assessments": rows, "documents": docs_out},
            claims=claims, documents=documents)
    return assess


def _retrieve(claim, blocks, assessor, *, max_queries=None):
    return asyncio.run(fsp.run_retrieval(
        _plan(claim), aggregator=_Agg(blocks), fetch_text=_make_fetch(blocks),
        semantic_assessor=assessor, limits=_limits()))


def test_numeric_kind_contract_sparse_temporal_vs_strict_quantity():
    assert sem.validate_numeric_assertion(
        {"kind": "year", "value": 1984})[0] is True
    assert sem.validate_numeric_assertion(
        {"kind": "date", "value": "1991-04-05"})[0] is True
    assert sem.validate_numeric_assertion(
        {"kind": "year", "value": "не год"})[0] is False
    assert sem.validate_numeric_assertion(
        {"kind": "quantity", "object": "Компания", "metric": "выбросы",
         "value": 10})[0] is False
    assert sem.validate_numeric_assertion(
        {"kind": "quantity", "object": "Компания", "metric": "выбросы",
         "value": 10, "unit": "%", "sign": "+"})[0] is True
    bad_calc = {"kind": "calculation", "object": "Курс", "metric": "разница",
                "value": 9, "unit": "rub", "sign": "-",
                "operands": [{"value": 10}, {"value": 2}],
                "operation": "subtract"}
    ok, problems = sem.validate_numeric_assertion(bad_calc)
    assert not ok and "computed_value_mismatch" in problems


def test_year_and_quantity_assessments_without_echoed_contract_survive():
    year_claim = sem.SemanticClaim(
        "c1", "Тестовое событие состоялось в 1984 году.",
        numeric_assertions=({"kind": "year", "value": 1984},))
    out = _retrieve(
        year_claim,
        {"Тестовое событие состоялось в 1984 году.":
         "Тестовое событие состоялось в 1984 году.\n"
         "https://example.org/a"},
        _assessor("", with_contract_for=lambda cl, part: []))
    assert out.claims[0].outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    # quantitative number missing from the specific source is still rejected
    qty = sem.SemanticClaim(
        "c1", "Компания снизила выбросы на 10%.",
        numeric_assertions=({"kind": "quantity", "object": "Компания",
                             "metric": "выбросы", "value": 10, "unit": "%",
                             "sign": "+"},))
    bad = _retrieve(
        qty,
        {"Компания снизила выбросы на 10%.":
         "Компания снизила выбросы на 10%.\nhttps://example.org/a"},
        _assessor("", with_contract_for=lambda cl, part: []))
    # source has 10% -> accepted without echoed contract
    assert bad.claims[0].outcome == fsp.CLAIM_OUTCOME_CONFIRMED
    wrong = _assessor(
        "", with_contract_for=lambda cl, part: [])
    wrong = _retrieve(
        qty,
        {"Компания снизила выбросы на 10%.":
         "Завод снизил выбросы на 20%.\nhttps://example.org/a"},
        wrong)
    # The quote is the document part itself; number 10% is absent -> rejected.
    assert wrong.claims[0].outcome != fsp.CLAIM_OUTCOME_CONFIRMED


def test_numeric_refute_may_cite_conflicting_number():
    claim = sem.SemanticClaim(
        "c1", "Компания снизила выбросы на 10%.",
        numeric_assertions=({"kind": "quantity", "object": "Компания",
                             "metric": "выбросы", "value": 10, "unit": "%",
                             "sign": "+"},))
    assessment = sem.PassageAssessment(
        "c1", "doc-1", "part-1", "refute", "расхождение",
        quote="Компания снизила выбросы на 20%.")
    assert sem.numeric_claim_problem(
        claim, assessment, "Компания снизила выбросы на 20%.") is None
    support = sem.PassageAssessment(
        "c1", "doc-1", "part-1", "support", "совпадение",
        quote="Компания снизила выбросы на 20%.")
    assert sem.numeric_claim_problem(
        claim, support, "Компания снизила выбросы на 20%.") is not None


def test_writer_temporal_attestation_accepts_verified_year_only():
    claim = sem.SemanticClaim(
        "c1", "Событие состоялось в 1984 году.",
        numeric_assertions=({"kind": "year", "value": 1984},))
    ok, defects = sem.validate_writer_numeric_attestation(
        "Событие состоялось в 1984 году.", [],
        claims=(claim,), require_all=True)
    assert ok and not defects
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        "Событие состоялось в 1985 году.", [],
        claims=(claim,), require_all=True)
    assert not ok2 and defects2


def test_writer_sparse_temporal_binding_matches_assertion():
    claim = sem.SemanticClaim(
        "c1", "Событие состоялось в 1984 году.",
        numeric_assertions=({"kind": "year", "value": 1984},))
    binding = {"mention_id": "nm-1", "kind": "assertion", "claim_id": "c1",
               "assertion_id": "c1:a0", "value": 1984}
    ok, defects = sem.validate_writer_numeric_attestation(
        "Событие состоялось в 1984 году.", [binding], claims=(claim,))
    assert ok, defects


def test_validator_preserves_parts_and_applies_explicit_corrections():
    env = tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=CHAT, target_tg_message_id=1,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=2, claim_text="A. B.", claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1)
    draft = tf.verdict_from_payload({
        "factual_verdict": "mixed", "temporal_status": "current",
        "parts": [
            {"part_id": "c1", "factual_verdict": "supported",
             "evidence_refs": ["ev-1"]},
            {"part_id": "c2", "factual_verdict": "refuted",
             "evidence_refs": ["ev-2"]},
        ]}, env, allowed_refs=("ev-1", "ev-2"))
    corrected, applied = tf.apply_validator(
        draft, {"agree": False,
                "corrected_factual_verdict": "insufficient_evidence",
                "corrected_parts": [{"part_id": "c1",
                                     "factual_verdict": "insufficient_evidence",
                                     "reason": "internal"}],
                "note": "internal validator note"}, env)
    assert applied and corrected.factual_verdict == "insufficient_evidence"
    by_id = {p["part_id"]: p for p in corrected.parts}
    assert by_id["c1"]["factual_verdict"] == "insufficient_evidence"
    assert by_id["c2"]["factual_verdict"] == "refuted"
    assert by_id["c1"]["evidence_refs"] == ["ev-1"]
    assert all("validator" not in str(p.get("gap_note") or "")
               for p in corrected.parts)


def test_json_parse_tolerates_raw_newlines_and_retries_malformed_json():
    assert sem._parse_json_object('{"a": "line1\nline2"}')["a"] == "line1\nline2"

    class RetryLLM:
        def __init__(self):
            self.calls = []

        async def generate(self, messages, **kw):
            self.calls.append(messages)
            if len(self.calls) == 1:
                return '{"claims": ['
            return ('{"claims": [{"fragment_ids": ["src-1"], '
                    '"text": "Утверждение.", "role": "fact", '
                    '"claim_type": "fact"}], "exclusions": [], '
                    '"queries": [{"text": "Утверждение.", '
                    '"purpose": "base", "public_safe": true}], '
                    '"public_search_blocked": false}')

    llm = RetryLLM()
    scope = asyncio.run(sem.analyze_scope(
        llm, material_text="Утверждение."))
    assert len(llm.calls) == 2
    assert scope.claims and scope.claims[0].text == "Утверждение."

    class BadLLM:
        async def generate(self, messages, **kw):
            return "секретный сырой ответ, не JSON"

    with pytest.raises(sem.SemanticError) as excinfo:
        asyncio.run(sem.analyze_scope(BadLLM(), material_text="Тезис."))
    assert "секретный сырой ответ" not in str(excinfo.value)


def test_provenance_chain_grouping_and_evidence_row_propagation():
    claim = sem.SemanticClaim("c1", "Орган опубликовал сообщение.")
    blocks = {
        "Орган опубликовал сообщение.":
        "Орган опубликовал сообщение.\nhttps://a.example/press\n\n"
        "Орган опубликовал сообщение.\nhttps://b.example/reprint",
    }

    async def assess(*, claims, documents, temporal_context=None,
                     material_text="", request_text="", context=""):
        rows = []
        docs_out = []
        for doc in documents:
            docs_out.append({
                "doc_id": doc.doc_id, "origin_chain": "press-release-1",
                "reprint_of_doc_id": (documents[0].doc_id
                                      if doc is documents[-1] and
                                      len(documents) > 1 else None)})
            part = doc.parts[0]
            rows.append({
                "claim_id": "c1", "doc_id": doc.doc_id,
                "part_id": part["part_id"], "relation": "support",
                "rationale": "совпадает", "quote": part["text"],
            })
        return sem.parse_assessment_payload(
            {"assessments": rows, "documents": docs_out},
            claims=claims, documents=documents)

    out = _retrieve(claim, blocks, assess, max_queries=2)
    ev = out.claims[0].evidence
    assert len(ev) == 2
    assert ev[0].independence_group
    assert ev[0].independence_group == ev[1].independence_group
    assert ev[0].independent is True and ev[1].independent is False
    assert ev[0].origin_chain == "press-release-1"
    assert ev[1].origin_chain == "press-release-1"


def test_gap_notes_and_renderer_avoid_internal_codes_truncation_duplication():
    long_gap = ("источники подтверждают только часть утверждения, "
                "а остальные детали требуют отдельной проверки — " * 4)
    claim = fsp.ClaimUnit(claim_id="c1", text="Повторяющийся тезис.")
    coverage = (fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_PARTIAL,
        outcome=fsp.CLAIM_OUTCOME_PARTIAL, gap_note=long_gap,
        evidence=()),)
    verdict = orch.CheckedVerdict(
        verdict_text="Черновик", route="envelope_temporal",
        factual_verdict="insufficient_evidence", temporal_status="current",
        evaluated_period={}, uncertainty={},
        evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=coverage,
        parts=(
            {"part_id": "c1", "claim_id": "c1",
             "text": "Повторяющийся тезис.",
             "factual_verdict": "insufficient_evidence",
             "gap_note": long_gap, "evidence_refs": []},
            {"part_id": "c2", "claim_id": "c2",
             "text": "Повторяющийся тезис.",
             "factual_verdict": "insufficient_evidence",
             "gap_note": long_gap, "evidence_refs": []},
        ))
    rendered = fr._serialize(
        orch.FactcheckPresentation(text="Черновик", links=()),
        verdict, html_mode=False)
    assert rendered.count("Повторяющийся тезис.") == 1
    assert " ".join(long_gap.split()) in rendered
    assert "…" not in rendered
    assert "numeric_integrity" not in rendered
    assert "validator не подтвердил" not in rendered
    assert "не прошёл смысловую проверку" not in rendered

    ref = orch.EvidenceRef("ev-1", "https://unlinked.example/x", "snippet")
    unlinked = orch.CheckedVerdict(
        verdict_text="Ответ", route="envelope_temporal",
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={}, uncertainty={},
        evidence=orch.EvidenceMap(refs=(ref,), allowlist=("ev-1",)),
        claims=coverage, parts=())
    assert orch._public_links_for_verdict(unlinked) == ()


def test_numeric_integrity_gap_is_human_and_never_exposes_code():
    claim = sem.SemanticClaim(
        "c1", "Компания снизила выбросы на 10%.",
        numeric_assertions=({"kind": "quantity", "object": "Компания",
                             "metric": "выбросы", "value": 10, "unit": "%",
                             "sign": "+"},))
    out = _retrieve(
        claim,
        {"Компания снизила выбросы на 10%.":
         "Завод снизил выбросы на 20%.\nhttps://example.org/a"},
        _assessor("", with_contract_for=lambda cl, part: []))
    gap = out.claims[0].gap_note
    assert gap and "numeric_integrity" not in gap
    assert "число" in gap or "числовое" in gap


def test_service_prompt_contracts_cover_kind_meta_and_primary_queries():
    scope_prompt = sem.SCOPE_ANALYSIS_SYSTEM
    assert '"kind":"year|date|quantity|count|rate|change|calculation"' \
        in scope_prompt
    assert "служебные слова команды" in scope_prompt.lower() or \
        "НЕ проверяемые утверждения" in scope_prompt
    assert "первоисточнику" in scope_prompt
    assert "numeric_contract" in sem.PASSAGE_ASSESSMENT_SYSTEM
    assert "origin_chain" in sem.PASSAGE_ASSESSMENT_SYSTEM
    assert "corrected_parts" in tf.TEMPORAL_VALIDATOR_SYSTEM
    assert "перепоста" in tf.TEMPORAL_ANALYST_SYSTEM
    from services import factcheck_orchestrator as o
    assert "посчитай" in o.FACTCHECK_SUBJECT_SYSTEM_PROMPT


def test_writer_verification_uses_plain_json_client_not_tool_loop():
    from services import factcheck_service as fsvc
    import json

    class _LLM:
        def __init__(self):
            self.calls = []

        async def generate(self, messages, **kw):
            self.calls.append(kw)
            return json.dumps({
                "ok": True, "defects": [],
                "segments": [{"text": "Факт установлен.",
                              "claim_ids": ["c1"],
                              "evidence_ids": ["ev-1"],
                              "quotes": [{"evidence_id": "ev-1",
                                          "quote": "Факт установлен."}]}],
                "numeric_bindings": [],
            }, ensure_ascii=False)

        async def generate_chat(self, *a, **kw):
            raise AssertionError("data-only verify must not use tool loop")

    class _Router:
        async def dispatch(self, *a, **kw):
            raise AssertionError("data-only verify must not dispatch tools")

    llm = _LLM()
    svc = fsvc.FactCheckService(aggregator=None, llm=llm,
                                tool_router=_Router())
    claim = sem.SemanticClaim("c1", "Факт установлен.")
    res = asyncio.run(svc.verify_factcheck_writer(
        final_text="Факт установлен.", claims=[claim],
        evidence_rows=({"evidence_id": "ev-1", "url": "https://e/a",
                        "support": "Факт установлен.", "opened": True},),
        known_claim_ids={"c1"}, known_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, chat_id=CHAT))
    assert res.ok
    assert llm.calls and llm.calls[0]["step"] == "semantic_verify_writer"


def test_scope_deduplicates_identical_request_and_material():
    class _LLM:
        def __init__(self):
            self.payloads = []

        async def generate(self, messages, **kw):
            self.payloads.append(str(messages[-1].get("content") or ""))
            return ('{"claims": [{"fragment_ids": ["src-1"], '
                    '"text": "Один тезис.", "role": "fact", '
                    '"claim_type": "fact"}], "exclusions": [], '
                    '"queries": [{"text": "Один тезис.", '
                    '"purpose": "base", "public_safe": true}], '
                    '"public_search_blocked": false}')

    llm = _LLM()
    scope = asyncio.run(sem.analyze_scope(
        llm, material_text="Один тезис.", request_text="Один тезис."))
    assert len(scope.claims) == 1 and scope.claims[0].text == "Один тезис."
    assert "<request></request>" in llm.payloads[0]


def test_natural_language_date_source_and_legacy_bare_year_shape():
    claim = sem.SemanticClaim(
        "c1", "Событие состоялось 11 февраля 1984 года.",
        numeric_assertions=({"kind": "date", "value": "1984-02-11"},))
    assessment = sem.PassageAssessment(
        "c1", "doc-1", "part-1", "support", "совпадает",
        quote="Событие состоялось 11 февраля 1984 года.")
    assert sem.numeric_claim_problem(
        claim, assessment,
        "Событие состоялось 11 февраля 1984 года.") is None
    # Bare legacy year/date assertion without model kind does not get
    # rejected as an incomplete quantitative tuple.
    assert sem.validate_numeric_assertion({"value": 1984})[0] is True
    assert sem.validate_numeric_assertion(
        {"value": "1991-04-05"})[0] is True


def test_support_plus_partial_sources_do_not_masquerade_as_conflict():
    claim = sem.SemanticClaim("c1", "Событие произошло в 1984 году.")
    blocks = {
        "Событие произошло в 1984 году.":
        "Событие произошло в 1984 году, детали уточняются.\nhttps://a.example/1\n\n"
        "Событие произошло в 1984 году, но есть второстепенное отличие.\n"
        "https://b.example/2",
    }

    async def assess(*, claims, documents, temporal_context=None,
                     material_text="", request_text="", context=""):
        rows = []
        for doc in documents:
            part = doc.parts[0]
            rel = "support" if "a.example" in str(doc.url) else "partial"
            rows.append({
                "claim_id": "c1", "doc_id": doc.doc_id,
                "part_id": part["part_id"], "relation": rel,
                "rationale": "semantic", "quote": part["text"],
            })
        return sem.parse_assessment_payload(
            {"assessments": rows, "documents": []},
            claims=claims, documents=documents)

    out = _retrieve(claim, blocks, assess, max_queries=2)
    assert out.claims[0].outcome == fsp.CLAIM_OUTCOME_CONFIRMED


def test_basis_analytical_part_survives_coverage_partial():
    from services import factcheck_service as fsvc
    claim = fsp.ClaimUnit(claim_id="c1", text="Событие опровергнуто источниками.")
    coverage = (fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_PARTIAL,
        outcome=fsp.CLAIM_OUTCOME_PARTIAL,
        evidence=(fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-1", url="https://e/a",
            role="qualifies", strength="direct", opened=True),),
        citation_ids=("ev-1",)),)
    model = tf.verdict_from_payload({
        "factual_verdict": "refuted", "temporal_status": "current",
        "uncertainty": {"basis": "сопоставление тезиса и источника"},
        "parts": [{"part_id": "c1", "text": claim.text,
                   "factual_verdict": "refuted",
                   "evidence_refs": ["ev-1"]}],
    }, tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=CHAT, target_tg_message_id=1,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=2, claim_text=claim.text, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1))
    merged = fsvc.merge_claim_coverage(model, coverage, ())
    # Free-text basis cannot override external coverage; analytical basis is
    # restricted to claims without external evidence.
    assert merged.factual_verdict == "insufficient_evidence"
    assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"


def test_verifier_schema_defect_triggers_repair_not_blind_rejection():
    import json
    from tests.test_evol_fc_evidence_style import (
        StyleLLM, RoutedAggregator, _assessor, _off_limits, _plan,
        _open_blocks, _run_service, _checked, _publish_fallback,
    )

    claim = "Компания снизила выбросы на 10%."
    plan = _plan(claim)
    agg = RoutedAggregator((("компания", f"{claim}\nhttps://eco.example/1"),))
    outcome = asyncio.run(fsp.run_retrieval(
        plan, aggregator=agg, fetch_text=_open_blocks(agg), limits=_off_limits(),
        semantic_assessor=_assessor(lambda cl, doc, part: {
            "relation": "support", "quote": part["text"]})))

    class RepairVerifyLLM(StyleLLM):
        def __init__(self):
            super().__init__(verdict={
                "factual_verdict": "supported",
                "temporal_status": "current",
                "parts": [{"part_id": "c1", "text": claim,
                           "factual_verdict": "supported",
                           "evidence_refs": ["ev-1"]}]},
                text=claim)
            self.verify_calls = 0
            self.repaired = False

        async def generate(self, messages, **kw):
            step = kw.get("step")
            if step == "semantic_verify_writer":
                self.verify_calls += 1
                if self.verify_calls == 1:
                    # Live-like schema defect: an unbound connective segment.
                    return json.dumps({
                        "ok": True, "defects": [],
                        "segments": [
                            {"text": "Коротко: ", "claim_ids": [],
                             "evidence_ids": [], "non_factual": False},
                            {"text": claim, "claim_ids": ["c1"],
                             "evidence_ids": ["ev-1"],
                             "quotes": [{"evidence_id": "ev-1",
                                         "quote": claim}]},
                        ],
                        "numeric_bindings": [],
                    }, ensure_ascii=False)
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [{"text": claim, "claim_ids": ["c1"],
                                  "evidence_ids": ["ev-1"],
                                  "quotes": [{"evidence_id": "ev-1",
                                              "quote": claim}]}],
                    "numeric_bindings": [],
                }, ensure_ascii=False)
            if step == "temporal_verbalize_repair":
                self.repaired = True
                return claim
            return await super().generate(messages, **kw)

    llm = RepairVerifyLLM()
    run, _llm = asyncio.run(_run_service(outcome, units=(claim,), llm=llm))
    assert llm.verify_calls == 2 and llm.repaired
    visible = fr.visible_text(_publish_fallback(_checked(run)))
    assert claim in visible
    assert "не прошла проверку по источникам" not in visible


def test_writer_natural_language_date_mentions_verified_without_bindings():
    claim = sem.SemanticClaim(
        "c1", "Событие состоялось 11 февраля 1984 года.",
        numeric_assertions=({"kind": "date", "value": "1984-02-11"},))
    evidence = ({"evidence_id": "ev-1",
                 "support": "Событие состоялось 11 февраля 1984 года.",
                 "opened": True},)
    ok, defects = sem.validate_writer_numeric_attestation(
        "Событие состоялось 11 февраля 1984 года.", [],
        claims=(claim,), evidence_rows=evidence, require_all=True)
    assert ok, defects
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        "Событие состоялось 12 февраля 1984 года.", [],
        claims=(claim,), evidence_rows=evidence, require_all=True)
    assert not ok2 and defects2


def test_writer_computed_number_requires_explicit_binding():
    claim = sem.SemanticClaim(
        "c1", "Разница составила 2%.",
        numeric_assertions=({"kind": "calculation", "object": "разница",
                             "metric": "проценты", "value": 2,
                             "unit": "%", "sign": "+",
                             "operands": [{"value": 12}, {"value": 10}],
                             "operation": "subtract"},))
    text = "Разница составила 2%."
    ok, defects = sem.validate_writer_numeric_attestation(
        text, [], claims=(claim,), require_all=True)
    assert not ok and defects
    binding = {
        "mention_id": "nm-1", "kind": "assertion", "claim_id": "c1",
        "assertion_id": "c1:a0", "object": "разница", "metric": "проценты",
        "value": 2, "unit": "%", "sign": "+",
        "operands": [{"value": 12}, {"value": 10}],
        "operation": "subtract",
    }
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        text, [binding], claims=(claim,), require_all=True)
    assert ok2, defects2

def test_formal_date_conflict_rejects_without_crash():
    claim = sem.SemanticClaim(
        "c1", "Событие состоялось 11 февраля 1984 года.",
        numeric_assertions=({"kind": "date", "value": "1984-02-11"},))
    for source in ("Событие состоялось 1984-02-12.",
                   "Событие состоялось 12.02.1984."):
        for relation in ("support", "partial"):
            assessment = sem.PassageAssessment(
                "c1", "doc-1", "part-1", relation, "расхождение",
                quote=source)
            assert sem.numeric_claim_problem(
                claim, assessment, source) == "numeric_not_in_specific_source"
    match = sem.PassageAssessment(
        "c1", "doc-1", "part-1", "support", "совпадает",
        quote="Событие состоялось 1984-02-11.")
    assert sem.numeric_claim_problem(
        claim, match, "Событие состоялось 1984-02-11.") is None


def test_run_retrieval_rejects_conflicting_formal_date_without_crash():
    claim = sem.SemanticClaim(
        "c1", "Событие состоялось 11 февраля 1984 года.",
        numeric_assertions=({"kind": "date", "value": "1984-02-11"},))
    blocks = {
        "Событие состоялось 11 февраля 1984 года.":
        "Событие состоялось 1984-02-12.\nhttps://example.org/date",
    }
    out = _retrieve(claim, blocks, _assessor(""))
    assert out.claims[0].outcome != fsp.CLAIM_OUTCOME_CONFIRMED


def test_writer_unbound_numbers_require_scoped_semantic_binding():
    assertion = {
        "kind": "quantity", "object": "Компания", "metric": "выбросы",
        "value": 10, "unit": "%", "sign": "+", "period": "2024",
        "base": "2023",
    }
    claim = sem.SemanticClaim(
        "c1", "Компания снизила выбросы на 10% в 2024 году.",
        numeric_assertions=({**assertion, "valid": True, "problems": []},))
    ev1 = {"evidence_id": "ev-1", "url": "https://e/a", "opened": True,
           "support": "Компания снизила выбросы на 10% в 2024 году."}
    ev2 = {"evidence_id": "ev-2", "url": "https://e/b", "opened": True,
           "support": "Другой завод снизил цены на 99%."}
    for text in ("Компания снизила выбросы на 10% в 2024 году.",
                 "Завод повысил инфляцию на 10%.",
                 "Компания снизила выбросы на -10%.",
                 "Завод снизил цены на 99%."):
        ok, defects = sem.validate_writer_numeric_attestation(
            text, [], claims=(claim,), evidence_rows=(ev1, ev2),
            allowed_claim_ids={"c1"},
            allowed_evidence_ids={"ev-1", "ev-2"},
            claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
        assert not ok and defects, text
    # foreign number from another claim even when only c1 is allowed
    claim2 = sem.SemanticClaim(
        "c2", "Другой завод снизил цены на 99%.",
        numeric_assertions=({
            "kind": "quantity", "object": "Завод", "metric": "цены",
            "value": 99, "unit": "%", "sign": "+", "valid": True,
            "problems": []},))
    ok, defects = sem.validate_writer_numeric_attestation(
        "Завод снизил цены на 99%.", [], claims=(claim, claim2),
        allowed_claim_ids={"c1"}, require_all=True)
    assert not ok and defects
    # computed result/operands are never accepted from unbound text
    calc = sem.SemanticClaim(
        "c1", "12% минус 10% равно 2%.",
        numeric_assertions=({
            "kind": "calculation", "object": "разница",
            "metric": "проценты", "value": 2, "unit": "%", "sign": "+",
            "operands": [{"value": 12}, {"value": 10}],
            "operation": "subtract", "valid": True, "problems": []},))
    for text in ("Разница составила 2%.", "Разница составила 12%.",
                 "Разница составила 10%."):
        ok, defects = sem.validate_writer_numeric_attestation(
            text, [], claims=(calc,), require_all=True)
        assert not ok and defects, text
    # explicit semantic binding for own assertion/translation/paraphrase
    text = "The company cut emissions by 10% in 2024."
    bindings = [
        {"mention_id": "nm-1", "kind": "assertion", "claim_id": "c1",
         "assertion_id": "c1:a0", "object": "Компания",
         "metric": "выбросы", "value": 10, "unit": "%", "sign": "+",
         "period": "2024", "base": "2023"},
        {"mention_id": "nm-2", "kind": "period", "claim_id": "c1",
         "value": 2024, "unit": "year"},
    ]
    ok, defects = sem.validate_writer_numeric_attestation(
        text, bindings, claims=(claim,), evidence_rows=(ev1,),
        allowed_claim_ids={"c1"}, allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects


def test_unbound_year_is_scoped_to_cited_claim_segment():
    c1 = sem.SemanticClaim(
        "c1", "Событие состоялось в 1984 году.",
        numeric_assertions=({"kind": "year", "value": 1984},))
    c2 = sem.SemanticClaim(
        "c2", "Другое событие состоялось в 1991 году.",
        numeric_assertions=({"kind": "year", "value": 1991},))
    text = "Событие состоялось в 1984 году."
    ok, defects = sem.validate_writer_numeric_attestation(
        text, [], claims=(c1, c2), allowed_claim_ids={"c1", "c2"},
        require_all=True,
        segments=[{"text": text, "claim_ids": ["c1"], "evidence_ids": []}])
    assert ok, defects
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        text, [], claims=(c1, c2), allowed_claim_ids={"c1", "c2"},
        require_all=True,
        segments=[{"text": text, "claim_ids": ["c2"], "evidence_ids": []}])
    assert not ok2 and defects2


def test_quantity_and_count_require_explicit_sign():
    for kind in ("quantity", "count"):
        base = {"kind": kind, "object": "Компания", "metric": "выбросы",
                "value": 10, "unit": "%"}
        ok, problems = sem.validate_numeric_assertion(base)
        assert not ok and "missing_sign" in problems, kind
        ok2, problems2 = sem.validate_numeric_assertion(
            {**base, "sign": "+"})
        assert ok2 and not problems2, kind

def test_numeric_claim_problem_no_contract_is_model_owned_and_contract_strict():
    assertion = {"kind": "quantity", "object": "Компания",
                 "metric": "выбросы", "value": 10, "unit": "%",
                 "sign": "+", "period": "2024"}
    claim = sem.SemanticClaim(
        "c1", "Компания снизила выбросы на 10% в 2024 году.",
        numeric_assertions=({**assertion, "valid": True, "problems": []},))
    quote = "Завод снизил цены на 10%."
    no_contract = sem.PassageAssessment(
        "c1", "doc-1", "part-1", "support", "модель считает отношение верным",
        quote=quote)
    # Without an echoed contract the server checks formal number/unit presence;
    # the supported relation owns subject/metric/period semantics.
    assert sem.numeric_claim_problem(claim, no_contract, quote) is None
    foreign_contract = {**assertion, "object": "Завод", "valid": True}
    with_contract = sem.PassageAssessment(
        "c1", "doc-1", "part-1", "support", "контракт чужой",
        quote=quote, numeric_contract=(foreign_contract,))
    assert sem.numeric_claim_problem(claim, with_contract, quote) is not None
