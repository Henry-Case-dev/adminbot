"""P0 live-fix3 regressions: verification parser/numeric edge shapes and
fail-closed Writer rejection trace/fallback rendering mechanisms.

Generic synthetic inputs only; no scenario-specific entities/dates.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import factcheck_orchestrator as orch


def _qty_claim(claim_id="c1", text="Компания снизила выбросы на 10% в 2024 году."):
    return sem.SemanticClaim(
        claim_id, text,
        numeric_assertions=({
            "kind": "quantity", "object": "Компания",
            "metric": "выбросы", "value": 10, "unit": "%", "sign": "+",
            "period": "2024", "base": "2023", "valid": True, "problems": []},))


def test_verification_segments_tolerate_boundary_whitespace_and_scalar_ids():
    text = "Первое утверждение. Второе утверждение."
    payload = {
        "ok": True, "defects": [],
        "segments": [
            {"text": "Первое утверждение.", "claim_ids": ["c1"],
             "evidence_ids": ["ev-1"], "non_factual": False},
            # Boundary space omitted by the model: content is unchanged.
            {"text": "Второе утверждение.", "claim_ids": "c1",
             "evidence_id": "ev-1", "non_factual": "false"},
        ],
    }
    parsed = sem.parse_verification_payload(
        payload, text, known_claim_ids={"c1"},
        known_evidence_ids={"ev-1"}, claim_evidence_map={"c1": {"ev-1"}})
    assert parsed.ok, parsed.defects
    assert len(parsed.segments) == 2
    assert parsed.segments[1]["claim_ids"] == ("c1",)
    assert parsed.segments[1]["evidence_ids"] == ("ev-1",)
    # Real content change/reorder still fails strict reconstruction.
    changed = sem.parse_verification_payload(
        {"ok": True, "defects": [], "segments": [
            {"text": "Другое утверждение.", "claim_ids": ["c1"],
             "evidence_ids": ["ev-1"]}]},
        text, known_claim_ids={"c1"}, known_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}})
    assert not changed.ok
    assert any(d["kind"] == "segments_mismatch" for d in changed.defects)


def test_numeric_mentions_time_and_english_date_comma_shape():
    text = "The note says Mar. 4, 1992 at 3:45."
    mentions = sem.numeric_mentions(text)
    assert [(m["raw"], m["value"]) for m in mentions] == [
        ("4", "4"), ("1992", "1992"), ("3", "3"), ("45", "45")]
    claim = sem.SemanticClaim("c1", "Запись началась в 3:45.")
    rows = ({"evidence_id": "ev-1", "url": "https://example.test/a",
             "opened": True, "support": "Запись началась в 3:45."},)
    bindings = [
        {"mention_id": "nm-1", "kind": "source_number", "claim_id": "c1",
         "evidence_id": "ev-1", "object": "время", "metric": "час",
         "value": 3, "unit": "час", "sign": "="},
        {"mention_id": "nm-2", "kind": "source_number", "claim_id": "c1",
         "evidence_id": "ev-1", "object": "время", "metric": "минута",
         "value": 45, "unit": "минута", "sign": "="},
    ]
    ok, defects = sem.validate_writer_numeric_attestation(
        "Запись началась в 3:45.", bindings, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects
    bad = [dict(bindings[0], unit="км"), bindings[1]]
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        "Запись началась в 3:45.", bad, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not ok2 and defects2


def test_period_binding_rejects_unrelated_evidence_support_year():
    claim = sem.SemanticClaim(
        "c1", "Событие произошло в 1984 году.",
        numeric_assertions=({"kind": "year", "value": 1984},))
    rows = ({"evidence_id": "ev-1", "url": "https://example.test/a",
             "opened": True,
             "support": "Справочная заметка: другое событие упоминалось в 1992 году."},)
    text = "Событие произошло в 1984 году, ещё упоминание в 1992 году."
    bindings = [
        {"mention_id": "nm-1", "kind": "assertion", "claim_id": "c1",
         "assertion_id": "c1:a0", "value": 1984, "unit": "год"},
        {"mention_id": "nm-2", "kind": "period", "evidence_id": "ev-1",
         "value": 1992, "unit": "год"},
    ]
    ok, defects = sem.validate_writer_numeric_attestation(
        text, bindings, claims=(claim,), evidence_rows=rows,
        allowed_claim_ids={"c1"}, allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not ok and defects
    # Own claim period remains acceptable.
    own = [bindings[0], {"mention_id": "nm-2", "kind": "period",
                         "claim_id": "c1", "value": 1984, "unit": "год"}]
    text_own = "Событие произошло в 1984 году, ещё раз в 1984 году."
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        text_own, own, claims=(claim,), evidence_rows=rows,
        allowed_claim_ids={"c1"}, allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok2, defects2


def test_assertion_date_components_and_descriptive_source_unit():
    claim = sem.SemanticClaim(
        "c1", "Событие состоялось 15 марта 1984 года.",
        numeric_assertions=({"kind": "date", "value": "1984-03-15"},))
    text = "Событие состоялось 15 марта 1984 года."
    bindings = [
        {"mention_id": "nm-1", "kind": "assertion", "claim_id": "c1",
         "assertion_id": "c1:a0", "value": 15, "unit": "день"},
        {"mention_id": "nm-2", "kind": "assertion", "claim_id": "c1",
         "assertion_id": "c1:a0", "value": 1984, "unit": "год"},
    ]
    ok, defects = sem.validate_writer_numeric_attestation(
        text, bindings, claims=(claim,), require_all=True)
    assert ok, defects
    bad = [dict(bindings[0], value=16), bindings[1]]
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        text, bad, claims=(claim,), require_all=True)
    assert not ok2 and defects2
    # Unknown descriptive measure word after a unitless number: model binding
    # still matches when source/claim presence is verified structurally.
    c2 = sem.SemanticClaim("c2", "За запрос проголосовали 237 голосов.")
    rows = ({"evidence_id": "ev-1", "url": "https://example.test/v",
             "opened": True, "support": "Итог: 237 голосов за."},)
    ok3, defects3 = sem.validate_writer_numeric_attestation(
        "За запрос проголосовали 237 голосов.",
        [{"mention_id": "nm-1", "kind": "source_number", "claim_id": "c2",
          "evidence_id": "ev-1", "object": "голоса", "value": 237,
          "unit": "голос", "sign": "="}],
        claims=(c2,), evidence_rows=rows, allowed_claim_ids={"c2"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c2": {"ev-1"}}, require_all=True)
    assert ok3, defects3


def test_source_number_partial_object_metadata_and_foreign_rejection():
    c1 = sem.SemanticClaim("c1", "Модель X-1 выпущена.")
    rows = ({"evidence_id": "ev-1", "url": "https://example.test/a",
             "opened": True, "support": "Модель X-1 выпущена."},)
    ok, defects = sem.validate_writer_numeric_attestation(
        "Модель X-1 выпущена.",
        [{"mention_id": "nm-1", "kind": "source_number", "claim_id": "c1",
          "evidence_id": "ev-1", "object": "модель X-1", "value": 1,
          "unit": "", "sign": "="}],
        claims=(c1,), evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects
    foreign = sem.validate_writer_numeric_attestation(
        "Модель X-1 выпущена.",
        [{"mention_id": "nm-1", "kind": "source_number", "claim_id": "c1",
          "evidence_id": "ev-1", "object": "модель X-1", "value": 1,
          "unit": "", "sign": "="}],
        claims=(c1,), evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": set()}, require_all=True)
    assert not foreign[0] and foreign[1]


def test_active_writer_split_segments_missing_boundary_space_accept():
    import tests.test_p0_r05_fc_round4_numeric as r4

    claim_text = "Компания снизила выбросы на 10% в 2024 году."
    assertion = r4.ASSERTION_10

    class SplitLLM(r4._ActiveLLM):
        async def generate(self, messages, **kw):
            step = str(kw.get("step") or "")
            if step == "semantic_verify_writer":
                msg = str((messages or [{}])[-1].get("content") or "")
                self.calls.append((step, msg))
                import re
                am = re.search(r"<answer_text>(.*?)</answer_text>", msg, re.S)
                answer = am.group(1) if am else ""
                bindings = r4._bindings_for(answer, lambda mid, m: (
                    r4._assertion_binding(mid, assertion=assertion)
                    if m["value"] == "10" else
                    {"mention_id": mid, "kind": "period", "claim_id": "c1",
                     "value": 2024, "unit": "year"}
                    if m["value"] == "2024" else None))
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [
                        {"text": "Компания снизила выбросы на 10%",
                         "claim_ids": ["c1"], "evidence_ids": ["ev-1"],
                         "quotes": r4._quotes_for_prompt(msg, ["ev-1"])},
                        {"text": "в 2024 году.",
                         "claim_ids": ["c1"], "evidence_ids": ["ev-1"],
                         "quotes": r4._quotes_for_prompt(msg, ["ev-1"])},
                    ],
                    "numeric_bindings": bindings,
                }, ensure_ascii=False)
            return await super().generate(messages, **kw)

    llm = SplitLLM(claim_text, lambda mid, m: None)
    text, llm, vout = r4._run_active(
        claim_text, claim_text, assertion, lambda mid, m: None, llm=llm)
    steps = [s for s, _ in llm.calls]
    assert steps == ["temporal_verbalize", "semantic_verify_writer"]
    assert text == claim_text
    assert not vout.get("rejected")
    assert "".join(b["text"] for b in vout["blocks"]) == claim_text
    cov = fsp.ClaimCoverage(
        claim=fsp.ClaimUnit(claim_id="c1", text=claim_text),
        search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
        evidence=(fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-1", url="https://e/a",
            role="supports", strength="direct", opened=True),),
        citation_ids=("ev-1",))
    vd = orch.CheckedVerdict(
        verdict_text=claim_text, route="envelope_temporal",
        factual_verdict="supported", temporal_status="current",
        evaluated_period={},
        evidence=orch.EvidenceMap(
            refs=(orch.EvidenceRef("ev-1", "https://e/a", "A"),),
            allowlist=("ev-1",)),
        claims=(cov,), parts=(),
        uncertainty={"verified_blocks": list(vout["blocks"])})
    p = orch.FactcheckPresentation(text=claim_text, links=())
    plain = fr.render_plain(p, vd, allow_critique=False).text
    html = fr.render_factcheck(p, vd, allow_critique=False).text
    for out in (plain, html):
        assert "10%в" not in out
        assert "в 2024 году." in out


@pytest.mark.asyncio
async def test_writer_rejection_trace_reason_is_specific_not_temporal_fallback():
    from tests.test_evol_fc_evidence_style import (
        StyleLLM, RoutedAggregator, _assessor, _off_limits, _plan,
        _open_blocks, _run_service,
    )

    claim = "Компания снизила выбросы на 10%."
    plan = _plan(claim)
    agg = RoutedAggregator((("компания", f"{claim}\nhttps://eco.example/1"),))
    outcome = await fsp.run_retrieval(
        plan, aggregator=agg, fetch_text=_open_blocks(agg),
        limits=_off_limits(), semantic_assessor=_assessor(
            lambda cl, doc, part: {"relation": "support",
                                   "quote": part["text"]}))

    class RejectLLM(StyleLLM):
        async def generate(self, messages, **kw):
            if kw.get("step") == "semantic_verify_writer":
                return json.dumps({
                    "ok": False,
                    "defects": [{"span": "x", "kind": "semantic",
                                 "detail": "generic semantic defect",
                                 "claim_id": "c1"}],
                    "segments": [{"text": claim, "claim_ids": ["c1"],
                                  "evidence_ids": ["ev-1"],
                                  "quotes": r4._quotes_for_prompt(
                                      str((messages or [{}])[-1].get("content") or ""),
                                      ["ev-1"])}],
                    "numeric_bindings": [],
                }, ensure_ascii=False)
            return await super().generate(messages, **kw)

    run, _llm = await _run_service(outcome, units=(claim,),
                                   llm=RejectLLM(text=claim))
    verbal = [s for s in run.stage_trace if s.get("stage") == "verbalize"]
    assert verbal and verbal[-1].get("outcome") == "skipped"
    assert verbal[-1].get("reason") == "writer_verification_rejected"
    assert "temporal_fallback_mode" not in [
        s.get("reason") for s in run.stage_trace if s.get("stage") == "verbalize"]
    assert run.verdict.uncertainty.get("writer_verification_rejected")


def test_renderer_deduplicates_repeated_binding_citations_by_url():
    refs = (
        orch.EvidenceRef("ev-1", "https://example.test/a", "A",
                         source_kind="secondary"),
        orch.EvidenceRef("ev-2", "https://example.test/a", "A",
                         source_kind="secondary"),
    )
    vd = orch.CheckedVerdict(
        verdict_text="draft", route="envelope_temporal",
        factual_verdict="supported", temporal_status="current",
        evaluated_period={},
        evidence=orch.EvidenceMap(refs=refs, allowlist=("ev-1", "ev-2")),
        parts=({"part_id": "c1", "claim_id": "c1", "text": "Утверждение.",
                "factual_verdict": "supported",
                "evidence_refs": ["ev-1", "ev-1", "ev-2"]},),
        uncertainty={})
    p = orch.FactcheckPresentation(text="", links=())
    out = fr.render_plain(p, vd, allow_critique=False).text
    assert out.count("https://example.test/a") == 1


def test_challenge_or_empty_page_is_not_opened_evidence():
    import tests.test_p0_fc_live_fix3 as _self  # noqa: F401

    async def challenge(url, max_bytes=None, timeout=None):
        return ("<html><body><p>Checking your browser before accessing "
                "example.test. Please enable JavaScript and cookies to "
                "continue.</p></body></html>")

    async def normal(url, max_bytes=None, timeout=None):
        return ("<html><body><article><p>Документ содержит описание события "
                "и подтверждающие детали в нескольких предложениях.</p>"
                "</article></body></html>")

    ref = asyncio.run(fsp.fetch_primary_evidence(
        "https://example.test/doc", fetch_text=challenge))
    assert ref is not None
    assert "Checking your browser" in ref.support
    meta = {}
    ref2 = asyncio.run(fsp.fetch_primary_evidence(
        "https://example.test/doc", fetch_text=normal, meta=meta))
    assert ref2 is not None
    assert not meta.get("failure")


def test_merge_basis_positive_part_cannot_override_refuting_coverage():
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис опровергнут источником.")
    coverage = (fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_REFUTED,
        outcome=fsp.CLAIM_OUTCOME_REFUTED,
        evidence=(fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-1", url="https://example.test/a",
            role=fsp.EVIDENCE_ROLE_CONTRADICTS, strength="direct",
            opened=True),),
        citation_ids=("ev-1",)),)
    from services import temporal_factcheck as tf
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
        "factual_verdict": "supported", "temporal_status": "current",
        "uncertainty": {"basis": "внутренняя проверка: логика"},
        "parts": [{"part_id": "c1", "text": claim.text,
                   "factual_verdict": "supported",
                   "evidence_refs": ["ev-1"]}],
    }, env)
    merged = fsvc.merge_claim_coverage(model, coverage, ())
    assert merged.factual_verdict == "refuted"
    assert merged.parts[0]["factual_verdict"] == "refuted"

def test_verified_context_evidence_link_can_be_attached_by_claim():
    claim = fsp.ClaimUnit(claim_id="c1", text="Событие описано в публикации.")
    cov = fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
        evidence=(fsp.ClaimEvidence(
            claim_id="c1", evidence_id="ev-1",
            url="https://example.test/context", role="background_only",
            strength="indirect", opened=True),),
        citation_ids=())
    refs = (orch.EvidenceRef("ev-1", "https://example.test/context",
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
    assert "https://example.test/context" not in out
    assert "Событие описано в публикации" in out
