"""P0 live-fix4 regressions for computed/source_number bypass, descriptive-unit
sign consistency, strict period tokens, context non-proof links, merge
contradiction precedence, and rendered boundary whitespace.

Generic synthetic inputs only; no scenario-specific entities/dates.
"""
from __future__ import annotations

import asyncio
import json
import re

import pytest

from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import temporal_factcheck as tf


def _calc_claim():
    return sem.SemanticClaim(
        "c1", "12% минус 10% равно 2%.",
        numeric_assertions=({
            "kind": "calculation", "object": "разница",
            "metric": "проценты", "value": 2, "unit": "%", "sign": "+",
            "operands": [{"value": 12}, {"value": 10}],
            "operation": "subtract", "valid": True, "problems": []},))


def test_computed_result_rejects_source_number_substitution_and_recomputes():
    claim = _calc_claim()
    rows = ({"evidence_id": "ev-1", "url": "https://example.test/a",
             "opened": True,
             "support": "12% минус 10% равно 2%."},)
    for text, val in (("Разница составила 12%.", 12),
                      ("Разница составила 10%.", 10),
                      ("Разница составила 2%.", 2)):
        ok, defects = sem.validate_writer_numeric_attestation(
            text,
            [{"mention_id": "nm-1", "kind": "source_number",
              "claim_id": "c1", "evidence_id": "ev-1",
              "object": "разница", "value": val, "unit": "%", "sign": "="}],
            claims=(claim,), evidence_rows=rows, allowed_claim_ids={"c1"},
            allowed_evidence_ids={"ev-1"},
            claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
        assert not ok and defects, (text, val)
    # Evidence-only binding cannot bypass the claim's computed assertion.
    ok_e, defects_e = sem.validate_writer_numeric_attestation(
        "Разница составила 12%.",
        [{"mention_id": "nm-1", "kind": "source_number",
          "evidence_id": "ev-1", "object": "разница", "value": 12,
          "unit": "%", "sign": "="}],
        claims=(claim,), evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not ok_e and defects_e
    good = {"mention_id": "nm-1", "kind": "assertion", "claim_id": "c1",
            "assertion_id": "c1:a0", "object": "разница",
            "metric": "проценты", "value": 2, "unit": "%", "sign": "+",
            "operands": [{"value": 12}, {"value": 10}],
            "operation": "subtract", "period": ""}
    ok, defects = sem.validate_writer_numeric_attestation(
        "Разница составила 2%.", [good], claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects
    wrong = {**good, "value": 12,
             "operands": [{"value": 12}, {"value": 10}]}
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        "Разница составила 12%.", [wrong], claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not ok2 and defects2


def test_active_writer_rejects_computed_source_number_substitution():
    import tests.test_p0_r05_fc_round4_numeric as r4
    assertion = {
        "object": "разница", "metric": "проценты", "value": 2,
        "unit": "%", "sign": "+",
        "operands": [{"value": 12}, {"value": 10}],
        "operation": "subtract"}
    claim_text = "12% минус 10% равно 2%."
    writer_text = "Разница составила 12%."

    class BypassLLM(r4._ActiveLLM):
        async def generate(self, messages, **kw):
            step = str(kw.get("step") or "")
            if step == "semantic_verify_writer":
                msg = str((messages or [{}])[-1].get("content") or "")
                self.calls.append((step, msg))
                answer = re.search(
                    r"<answer_text>(.*?)</answer_text>", msg, re.S).group(1)
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [{"text": answer, "claim_ids": ["c1"],
                                  "evidence_ids": ["ev-1"],
                                  "quotes": r4._quotes_for_prompt(msg, ["ev-1"])}],
                    "numeric_bindings": [{
                        "mention_id": "nm-1", "kind": "source_number",
                        "claim_id": "c1", "evidence_id": "ev-1",
                        "object": "разница", "value": 12, "unit": "%",
                        "sign": "="}],
                }, ensure_ascii=False)
            return await super().generate(messages, **kw)

    llm = BypassLLM(writer_text, lambda mid, m: None)
    text, llm, vout = r4._run_active(
        writer_text, claim_text, assertion, lambda mid, m: None, llm=llm)
    assert "temporal_verbalize_repair" in [s for s, _ in llm.calls]
    assert text == "" and vout.get("rejected") is True


def test_descriptive_unit_sign_consistency_direct_and_active():
    claim = sem.SemanticClaim("c1", "За запрос проголосовали 237 голосов.")
    rows = ({"evidence_id": "ev-1", "url": "https://example.test/v",
             "opened": True, "support": "Итог: 237 голосов за."},)
    bad = [{"mention_id": "nm-1", "kind": "source_number", "claim_id": "c1",
            "evidence_id": "ev-1", "object": "голоса", "value": 237,
            "unit": "голос", "sign": "="}]
    ok, defects = sem.validate_writer_numeric_attestation(
        "За запрос проголосовали -237 голосов.", bad, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not ok and defects
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        "За запрос проголосовали 237 голосов.", bad, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok2, defects2
    # Active path rejects the negative literal and returns repair/no publish.
    import tests.test_p0_r05_fc_round4_numeric as r4
    assertion = {"kind": "count", "object": "запрос", "metric": "голоса",
                 "value": 237, "unit": "голос", "sign": "="}
    writer_text = "За запрос проголосовали -237 голосов."

    class SignLLM(r4._ActiveLLM):
        async def generate(self, messages, **kw):
            step = str(kw.get("step") or "")
            if step == "semantic_verify_writer":
                msg = str((messages or [{}])[-1].get("content") or "")
                self.calls.append((step, msg))
                answer = re.search(
                    r"<answer_text>(.*?)</answer_text>", msg, re.S).group(1)
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [{"text": answer, "claim_ids": ["c1"],
                                  "evidence_ids": ["ev-1"],
                                  "quotes": r4._quotes_for_prompt(msg, ["ev-1"])}],
                    "numeric_bindings": bad,
                }, ensure_ascii=False)
            return await super().generate(messages, **kw)

    llm = SignLLM(writer_text, lambda mid, m: None)
    text, llm, vout = r4._run_active(
        writer_text, claim.text, assertion, lambda mid, m: None, llm=llm)
    assert "temporal_verbalize_repair" in [s for s, _ in llm.calls]
    assert text == "" and vout.get("rejected") is True


def test_period_rejects_unrelated_support_year_and_quantity_component():
    claim = sem.SemanticClaim(
        "c1", "Событие произошло в 2024 году.",
        numeric_assertions=({"kind": "year", "value": 2024},))
    rows = ({"evidence_id": "ev-1", "url": "https://example.test/a",
             "opened": True,
             "support": "Другое событие упоминалось в 2031 году; скидка 10%."},)
    for text, val in (("Событие произошло в 2031 году.", 2031),
                      ("Событие произошло в 2024 году, скидка 10%.", 10)):
        if val == 2031:
            bindings = [{"mention_id": "nm-1", "kind": "period",
                         "evidence_id": "ev-1", "value": 2031, "unit": "год"}]
        else:
            bindings = [
                {"mention_id": "nm-1", "kind": "assertion", "claim_id": "c1",
                 "assertion_id": "c1:a0", "value": 2024, "unit": "год"},
                {"mention_id": "nm-2", "kind": "period", "evidence_id": "ev-1",
                 "value": 10, "unit": "%"}]
        ok, defects = sem.validate_writer_numeric_attestation(
            text, bindings, claims=(claim,), evidence_rows=rows,
            allowed_claim_ids={"c1"}, allowed_evidence_ids={"ev-1"},
            claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
        assert not ok and defects, (text, val)
    # Trusted evidence publication-date period still works.
    dated = ({"evidence_id": "ev-1", "url": "https://example.test/a",
              "opened": True, "support": "Текст.",
              "published_at": 1735689600},)  # 2025-01-01 UTC
    ok3, defects3 = sem.validate_writer_numeric_attestation(
        "Событие произошло в 2025 году.",
        [{"mention_id": "nm-1", "kind": "period", "evidence_id": "ev-1",
          "value": 2025, "unit": "год"}],
        claims=(claim,), evidence_rows=dated, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok3, defects3
    ok4, defects4 = sem.validate_writer_numeric_attestation(
        "Событие произошло 2025-01-01.",
        [{"mention_id": "nm-1", "kind": "period", "evidence_id": "ev-1",
          "value": "2025-01-01", "unit": ""}],
        claims=(claim,), evidence_rows=dated, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok4, defects4


def test_background_only_evidence_cannot_be_inline_factual_citation():
    claim = fsp.ClaimUnit(claim_id="c1", text="Событие описано в публикации.")
    cov = fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
        evidence=(fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-1",
            url="https://offtopic.example/context", role="background_only",
            strength="indirect", opened=True),),
        citation_ids=())
    refs = (orch.EvidenceRef("ev-1", "https://offtopic.example/context",
                             "Контекст", source_kind="secondary"),)
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={},
        evidence=orch.EvidenceMap(refs=refs, allowlist=("ev-1",)),
        claims=(cov,), parts=(),
        uncertainty={"verified_blocks": [{
            "text": "Событие описано в публикации.",
            "claim_ids": ["c1"], "evidence_ids": ["ev-1"],
            "non_factual": False}]})
    out = fr.render_plain(
        orch.FactcheckPresentation(text="", links=()),
        vd, allow_critique=False).text
    assert "https://offtopic.example/context" not in out
    parsed = sem.parse_verification_payload(
        {"ok": True, "defects": [], "segments": [
            {"text": "Событие описано в публикации.",
             "claim_ids": ["c1"], "evidence_ids": ["ev-1"]}]},
        "Событие описано в публикации.", known_claim_ids={"c1"},
        known_evidence_ids={"ev-1"}, claim_evidence_map={"c1": set()})
    assert not parsed.ok and parsed.defects


def test_merge_basis_mixed_cannot_override_refuting_or_conflicting_coverage():
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис опровергнут источником.")
    env = tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=-100777, target_tg_message_id=1,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=2, claim_text=claim.text, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1)
    model = tf.verdict_from_payload({
        "factual_verdict": "mixed", "temporal_status": "current",
        "uncertainty": {"basis": "внутренняя проверка: логика"},
        "parts": [{"part_id": "c1", "text": claim.text,
                   "factual_verdict": "mixed",
                   "evidence_refs": ["ev-1"]}],
    }, env)
    for outcome, detail, role, expected in (
        (fsp.CLAIM_OUTCOME_REFUTED, fsp.CLAIM_STATUS_REFUTED,
         fsp.EVIDENCE_ROLE_CONTRADICTS, "refuted"),
        (fsp.CLAIM_OUTCOME_CONFLICTING, fsp.CLAIM_STATUS_CONFLICTING,
         fsp.EVIDENCE_ROLE_QUALIFIES, "mixed"),
    ):
        cov = (fsp.ClaimCoverage(
            claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
            status_detail=detail, outcome=outcome,
            evidence=(fsp.ClaimEvidence(
                claim_id="c1", evidence_id="ev-1",
                url="https://example.test/a", role=role,
                strength="direct", opened=True),),
            citation_ids=("ev-1",)),)
        merged = fsvc.merge_claim_coverage(model, cov, ())
        assert merged.factual_verdict == expected
        assert merged.parts[0]["factual_verdict"] == expected


def test_rendered_verified_segments_preserve_original_boundary_whitespace():
    answer = "Компания снизила выбросы на 10% в 2024 году."
    parsed = sem.parse_verification_payload(
        {"ok": True, "defects": [], "segments": [
            {"text": "Компания снизила выбросы на 10%",
             "claim_ids": ["c1"], "evidence_ids": []},
            {"text": "в 2024 году.",
             "claim_ids": ["c1"], "evidence_ids": []}]},
        answer, known_claim_ids={"c1"}, known_evidence_ids=set(),
        claim_evidence_map={"c1": set()})
    assert parsed.ok, parsed.defects
    assert "".join(s["text"] for s in parsed.segments) == answer
    cov = fsp.ClaimCoverage(
        claim=fsp.ClaimUnit(claim_id="c1", text=answer),
        search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=(), citation_ids=())
    vd = orch.CheckedVerdict(
        verdict_text=answer, route="envelope_temporal",
        factual_verdict="supported", temporal_status="current",
        evaluated_period={}, evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=(cov,), parts=(),
        uncertainty={"verified_blocks": [
            {"text": "Компания снизила выбросы на 10%",
             "claim_ids": ["c1"], "evidence_ids": [], "non_factual": False},
            {"text": "в 2024 году.", "claim_ids": ["c1"],
             "evidence_ids": [], "non_factual": False}]})
    p = orch.FactcheckPresentation(text=answer, links=())
    plain = fr.render_plain(p, vd, allow_critique=False).text
    html = fr.render_factcheck(p, vd, allow_critique=False).text
    for out in (plain, html):
        assert "10%в" not in out
        assert answer in out
