"""P0 live-fix10 regressions from independent live-fix9 code review.

Synthetic neutral inputs only. Covers: 5xx/challenge shell guard and narrow
English error marker; uncovered request-claim preservation; cautious model
merge over conflicting/partial coverage; validator top lowering; structural
independence requirement with same-origin vs independent chains; date-variant
expansion restricted to model-derived official hosts.
"""
from __future__ import annotations

import asyncio

from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import safe_fetch
from services import temporal_factcheck as tf


def _env(text: str):
    return tf.TemporalClaimEnvelope(
        claim_id="c1", chat_id=-100777, target_tg_message_id=1,
        target_revision=None, target_content_hash=None,
        trigger_tg_message_id=2, claim_text=text, claim_span=None,
        source_type="text", attribution={}, origin_type=None,
        origin_sender_user_id=None, origin_chat_id=None,
        origin_display_name=None, repost_received_at=None,
        original_published_at=None, original_published_precision=None,
        claim_period_from=None, claim_period_to=None,
        claim_period_precision=None, date_source="unknown",
        date_precision="unknown", date_timezone=None, date_uncertainty={},
        requested_mode="contextual", analysis_as_of=1)


def _evidence(claim, *, evidence_id="ev-1", role="supports",
              group="", independent=True):
    return fsp.ClaimEvidence(
        claim_id=claim.claim_id, evidence_id=evidence_id,
        url=f"https://source.example/{evidence_id}", role=role,
        strength="direct", opened=True, passage="Источник.",
        basis=(f"model:{role}",), snippet_only=False,
        independence_group=group, independent=independent)


def _coverage(claim, *, outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
              evidence=None, citations=None, gap_note=""):
    evs = tuple(evidence or ())
    if citations is None:
        citations = tuple(e.evidence_id for e in evs)
    return fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail={
            fsp.CLAIM_OUTCOME_CONFIRMED: fsp.CLAIM_STATUS_VERIFIED,
            fsp.CLAIM_OUTCOME_REFUTED: fsp.CLAIM_STATUS_REFUTED,
            fsp.CLAIM_OUTCOME_CONFLICTING: fsp.CLAIM_STATUS_CONFLICTING,
            fsp.CLAIM_OUTCOME_PARTIAL: fsp.CLAIM_STATUS_PARTIAL,
            fsp.CLAIM_OUTCOME_INSUFFICIENT: fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        }.get(outcome, fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES),
        outcome=outcome, evidence=evs, citation_ids=citations,
        gap_note=gap_note)


def _render(verdict, parts=(), claims=()):
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict=verdict.factual_verdict,
        temporal_status=verdict.temporal_status,
        evaluated_period={}, evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=tuple(claims), parts=tuple(parts),
        uncertainty=dict(verdict.uncertainty or {}))
    return fr._serialize(
        orch.FactcheckPresentation(text="", links=()), vd, html_mode=False)


# ── B1: 5xx/generic error shells rejected; English marker narrowed ─────────

def test_http_200_generic_error_text_is_content_while_403_is_rejected():
    async def ok_fetch(url, **kw):
        return safe_fetch.SafeFetchText("503 Service Unavailable",
                                        status_code=200)
    meta = {}
    ref = asyncio.run(fsp.fetch_primary_evidence(
        "https://official.example/doc", fetch_text=ok_fetch, meta=meta))
    assert ref is not None and "503" in ref.support
    async def err_fetch(url, **kw):
        return safe_fetch.SafeFetchText("403 Forbidden", status_code=403)
    meta2 = {}
    assert asyncio.run(fsp.fetch_primary_evidence(
        "https://official.example/doc", fetch_text=err_fetch,
        meta=meta2)) is None
    assert meta2.get("failure_code") == "http_403"


def test_cloud_extractor_and_planner_keep_nonempty_500_text(monkeypatch):
    from services import web_content_extractor as wce
    extractor = wce.WebContentExtractor(tavily_api_key="k", exa_api_key="k")

    async def allow(url, *, trusted=False):
        return safe_fetch.GuardedTarget(
            url=str(url), host="official.example", port=443,
            scheme="https", resolved=("93.184.216.34",))

    async def server_error(url):
        return ("500 Internal Server Error", (), "", "")

    async def empty(url):
        return ("", (), "", "")

    async def good(url):
        return ("Официальная таблица: значение 12.", (), "", "")

    monkeypatch.setattr(safe_fetch, "aguarded_target", allow)
    monkeypatch.setattr(extractor, "_extract_tavily", server_error)
    monkeypatch.setattr(extractor, "_extract_exa", good)
    doc = asyncio.run(extractor.extract_cloud("https://official.example/doc"))
    assert doc.provider == "tavily" and "500" in doc.text
    monkeypatch.setattr(extractor, "_extract_tavily", empty)
    doc2 = asyncio.run(extractor.extract_cloud("https://official.example/doc"))
    assert doc2.provider == "exa" and "12" in doc2.text

    async def fake_fetch(self, url, **kw):
        return safe_fetch.SafeFetchText("500 Internal Server Error",
                                        status_code=200)

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fake_fetch)
    meta = {}
    ref = asyncio.run(fsp.fetch_primary_evidence(
        "https://official.example/doc", meta=meta))
    assert ref is not None and "500" in ref.support
    assert meta.get("failure") == ""


# ── B2: uncovered user_request claim remains disclosed ─────────────────────

def test_uncovered_user_request_claim_is_preserved_in_render():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Основной тезис.")
    c2 = fsp.ClaimUnit(
        claim_id="c2", text="Проверяемое числовое утверждение.",
        provenance=(("source", "user_request"),))
    cov1 = _coverage(c1, evidence=(_evidence(c1),))
    cov2 = _coverage(
        c2, outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
        gap_note="источники не подтверждают этот пункт")
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={}, evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=(cov1, cov2),
        parts=({"part_id": "c1", "claim_id": "c1", "text": c1.text,
                "factual_verdict": "supported"},
               {"part_id": "c2", "claim_id": "c2", "text": c2.text,
                "factual_verdict": "insufficient_evidence",
                "status_detail": fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
                "gap_note": "источники не подтверждают этот пункт"}),
        uncertainty={"verified_blocks": [{
            "text": "Основной тезис подтверждён.", "claim_ids": ["c1"],
            "evidence_ids": [], "non_factual": False}]})
    out = fr._serialize(
        orch.FactcheckPresentation(text="", links=()), vd, html_mode=False)
    assert "Основной тезис подтверждён." in out
    assert "Проверяемое числовое утверждение." in out
    assert "источники не подтверждают этот пункт" in out


def test_covered_user_request_claim_has_no_residual_duplicate():
    c1 = fsp.ClaimUnit(claim_id="c1", text="Основной тезис.")
    c2 = fsp.ClaimUnit(
        claim_id="c2", text="Контекстная атрибуция.",
        provenance=(("source", "user_request"),))
    cov1 = _coverage(c1, evidence=(_evidence(c1),))
    cov2 = _coverage(
        c2, outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
        gap_note="источники не подтверждают этот пункт")
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={}, evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=(cov1, cov2),
        parts=({"part_id": "c1", "claim_id": "c1", "text": c1.text,
                "factual_verdict": "supported"},
               {"part_id": "c2", "claim_id": "c2", "text": c2.text,
                "factual_verdict": "insufficient_evidence",
                "status_detail": fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
                "gap_note": "источники не подтверждают этот пункт"}),
        uncertainty={"verified_blocks": [{
            "text": "Основной тезис подтверждён и атрибуция учтена.",
            "claim_ids": ["c1", "c2"], "evidence_ids": [],
            "non_factual": False}]})
    out = fr._serialize(
        orch.FactcheckPresentation(text="", links=()), vd, html_mode=False)
    assert "атрибуция учтена" in out
    assert "Контекстная атрибуция." not in out


# ── B3: cautious model verdict preserved over conflicting/partial coverage ─

def _merge_one(claim, *, model_parts, outcome, evidence=None,
               uncertainty=None, citations=None):
    cov = _coverage(claim, outcome=outcome, evidence=evidence,
                    citations=citations)
    model = tf.verdict_from_payload({
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "unknown", "evaluated_period": {},
        "uncertainty": uncertainty if uncertainty is not None else {
            "summary": "Осторожный вывод по неполным данным."},
        "parts": model_parts,
    }, _env(claim.text), allowed_refs={"ev-1", "ev-2", "ev-3"})
    return fsvc.merge_claim_coverage(model, (cov,), ())


def test_cautious_insufficient_preserved_over_conflicting_coverage():
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис о событии.")
    ev = _evidence(claim, role="qualifies")
    merged = _merge_one(
        claim, outcome=fsp.CLAIM_OUTCOME_CONFLICTING, evidence=(ev,),
        model_parts=[{"part_id": "c1", "claim_id": "c1",
                      "factual_verdict": "insufficient_evidence",
                      "evidence_refs": ["ev-1"]}])
    assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
    assert merged.factual_verdict == "insufficient_evidence"


def test_partial_coverage_keeps_model_mixed_verdict():
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис из двух сторон.")
    ev = _evidence(claim, role="supports")
    merged = _merge_one(
        claim, outcome=fsp.CLAIM_OUTCOME_PARTIAL, evidence=(ev,),
        model_parts=[{"part_id": "c1", "claim_id": "c1",
                      "factual_verdict": "mixed",
                      "evidence_refs": ["ev-1"]}])
    assert merged.parts[0]["factual_verdict"] == "mixed"
    assert merged.factual_verdict == "mixed"


def test_conflicting_coverage_stays_mixed_over_positive_model():
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис о событии.")
    ev = _evidence(claim, role="qualifies")
    merged = _merge_one(
        claim, outcome=fsp.CLAIM_OUTCOME_CONFLICTING, evidence=(ev,),
        model_parts=[{"part_id": "c1", "claim_id": "c1",
                      "factual_verdict": "supported",
                      "evidence_refs": ["ev-1"]}],
        uncertainty={})
    assert merged.parts[0]["factual_verdict"] == "mixed"
    assert merged.factual_verdict == "mixed"


# ── B4: validator top lowering to mixed/refuted applied ────────────────────

def test_validator_top_mixed_and_refuted_applied():
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис.")
    cov = _coverage(claim, evidence=(_evidence(claim),))
    env = _env(claim.text)
    for corrected in ("mixed", "refuted", "insufficient_evidence"):
        draft = tf.verdict_from_payload({
            "factual_verdict": "supported", "temporal_status": "current",
            "evaluated_period": {},
            "parts": [{"part_id": "c1", "claim_id": "c1",
                       "factual_verdict": "supported",
                       "evidence_refs": ["ev-1"]}],
        }, env)
        corrected_v, applied = tf.apply_validator(
            draft, {"agree": False,
                    "corrected_factual_verdict": corrected,
                    "note": "internal"}, env)
        assert applied
        merged = fsvc.merge_claim_coverage(corrected_v, (cov,), ())
        assert merged.factual_verdict == corrected
        assert merged.parts[0]["factual_verdict"] == "supported"


def test_validator_top_supported_cannot_upgrade_insufficient_parts():
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис.")
    cov = _coverage(
        claim, outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
        gap_note="источники не подтверждают этот пункт")
    env = _env(claim.text)
    draft = tf.verdict_from_payload({
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "unknown", "evaluated_period": {},
        "parts": [{"part_id": "c1", "claim_id": "c1",
                   "factual_verdict": "insufficient_evidence"}],
    }, env)
    corrected_v, _ = tf.apply_validator(
        draft, {"agree": False,
                "corrected_factual_verdict": "supported",
                "note": "internal"}, env)
    merged = fsvc.merge_claim_coverage(corrected_v, (cov,), ())
    assert merged.factual_verdict == "insufficient_evidence"


# ── B5: structural independence requirement ────────────────────────────────

def test_scope_independence_flag_propagates_to_claim_unit():
    fragments = sem.build_source_fragments("Утверждение подтверждено независимыми источниками.")
    scope = sem.parse_scope_payload({
        "claims": [{
            "fragment_ids": [fragments[0]["fragment_id"]],
            "text": "Утверждение подтверждено независимыми источниками.",
            "requires_independent_sources": True,
            "required_independent_sources": 3,
        }],
        "queries": [],
    }, fragments=tuple(fragments))
    claim = scope.claims[0]
    assert claim.requires_independent_sources is True
    assert claim.required_independent_sources == 3
    units = fsp.claim_units_from_semantic_scope(scope)
    assert units[0].requires_independent_sources is True
    assert units[0].required_independent_sources == 3


def test_independence_claim_same_chain_not_confirmed_without_caveat():
    claim = fsp.ClaimUnit(
        claim_id="c1", text="Утверждение подтверждено независимыми источниками.",
        requires_independent_sources=True,
        required_independent_sources=3)
    evs = tuple(
        _evidence(claim, evidence_id=f"ev-{i}",
                  group="c:same-origin", independent=(i == 1))
        for i in (1, 2, 3))
    cov = _coverage(claim, outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
                    evidence=evs)
    model = tf.verdict_from_payload({
        "factual_verdict": "supported", "temporal_status": "current",
        "evaluated_period": {},
        "parts": [{"part_id": "c1", "claim_id": "c1",
                   "factual_verdict": "supported",
                   "evidence_refs": ["ev-1", "ev-2", "ev-3"]}],
    }, _env(claim.text), allowed_refs={"ev-1", "ev-2", "ev-3"})
    assert model.parts[0]["factual_verdict"] == "supported"
    merged = fsvc.merge_claim_coverage(model, (cov,), ())
    assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
    assert merged.factual_verdict == "insufficient_evidence"
    assert "1 из 3" in str(merged.parts[0].get("gap_note") or "")
    out = _render(merged, merged.parts, (cov,))
    assert "— подтверждается" not in out
    assert "данных недостаточно" in out


def test_independence_claim_multiple_independent_groups_confirmed():
    claim = fsp.ClaimUnit(
        claim_id="c1", text="Утверждение подтверждено независимыми источниками.",
        independence_claim=True, independence_required_count=3)
    evs = tuple(
        _evidence(claim, evidence_id=f"ev-{i}",
                  group=f"c:chain-{i}", independent=True)
        for i in (1, 2, 3))
    cov = _coverage(claim, outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
                    evidence=evs)
    model = tf.verdict_from_payload({
        "factual_verdict": "supported", "temporal_status": "current",
        "evaluated_period": {},
        "parts": [{"part_id": "c1", "claim_id": "c1",
                   "factual_verdict": "supported",
                   "evidence_refs": ["ev-1", "ev-2", "ev-3"]}],
    }, _env(claim.text), allowed_refs={"ev-1", "ev-2", "ev-3"})
    merged = fsvc.merge_claim_coverage(model, (cov,), ())
    assert merged.parts[0]["factual_verdict"] == "supported"
    assert merged.factual_verdict == "supported"


# ── B6: date variants only on model-derived official hosts ─────────────────

def test_no_mass_date_url_variant_generation():
    assert not hasattr(fsp, "_expand_date_variant_candidates")
    assert not hasattr(fsp, "_date_variant_url")