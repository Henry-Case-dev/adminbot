"""P0 live-fix11 regressions: 505/generic service-unavailable shells and
bound-evidence cautious merge without a free-text uncertainty caveat."""
from __future__ import annotations

import asyncio

from services import factcheck_planner as fsp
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


def _evidence(claim, *, role="supports", strength="direct"):
    return fsp.ClaimEvidence(
        claim_id=claim.claim_id, evidence_id="ev-1",
        url="https://source.example/ev-1", role=role, strength=strength,
        opened=True, passage="Источник.", basis=(f"model:{role}",),
        snippet_only=False, independent=True)


def _merge(claim, *, outcome, model_part, ev=None):
    ev = ev or _evidence(claim)
    cov = fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail={
            fsp.CLAIM_OUTCOME_CONFLICTING: fsp.CLAIM_STATUS_CONFLICTING,
            fsp.CLAIM_OUTCOME_PARTIAL: fsp.CLAIM_STATUS_PARTIAL,
        }.get(outcome, fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES),
        outcome=outcome, evidence=(ev,), citation_ids=("ev-1",))
    model = tf.verdict_from_payload({
        "factual_verdict": "insufficient_evidence",
        "temporal_status": "unknown", "evaluated_period": {},
        "parts": [{"part_id": "c1", "claim_id": "c1",
                   "factual_verdict": model_part,
                   "evidence_refs": ["ev-1"]}],
    }, _env(claim.text), allowed_refs={"ev-1"})
    assert model.uncertainty == {}
    return fsvc.merge_claim_coverage(model, (cov,), ())


def test_guard_rejects_5xx_and_trailing_service_unavailable_shells():
    for text in (
        "500 Internal Server Error",
        "501 Not Implemented",
        "502 Bad Gateway",
        "503 Service Unavailable",
        "504 Gateway Timeout",
        "505 HTTP Version Not Supported",
        "505 HTTP Version Not Supported. Try later.",
        "HTTP Version Not Supported",
        "Service Unavailable. Try later.",
        "Service Unavailable - Try again.",
        "Internal Server Error. Please retry.",
        "503 Service Unavailable. Try later.",
    ):
        assert safe_fetch.looks_like_unusable_page(text), repr(text)


def test_guard_preserves_legitimate_prose_containing_error_words():
    for text in (
        "Официальная таблица: значение 12.",
        "Our article discusses access denied errors in web servers and how "
        "to fix them in production environments.",
        "Service Unavailable is a common HTTP status code described in this "
        "guide for backend engineers.",
        "The guide explains why server error pages should be monitored.",
    ):
        assert not safe_fetch.looks_like_unusable_page(text), repr(text)


def test_cloud_extractor_and_planner_reject_505_and_trailing_shell(
        monkeypatch):
    from services import web_content_extractor as wce
    extractor = wce.WebContentExtractor(tavily_api_key="k", exa_api_key="k")

    async def allow(url, *, trusted=False):
        return safe_fetch.GuardedTarget(
            url=str(url), host="official.example", port=443,
            scheme="https", resolved=("93.184.216.34",))

    async def good(url):
        return ("Официальная таблица: значение 12.", (), "", "")

    monkeypatch.setattr(safe_fetch, "aguarded_target", allow)
    monkeypatch.setattr(extractor, "_extract_exa", good)
    for shell in ("505 HTTP Version Not Supported",
                  "Service Unavailable. Try later."):
        async def bad(url, shell=shell):
            return (shell, (), "", "")
        monkeypatch.setattr(extractor, "_extract_tavily", bad)
        doc = asyncio.run(
            extractor.extract_cloud("https://official.example/doc"))
        assert doc.provider == "exa"
        assert "12" in doc.text

    shell = "505 HTTP Version Not Supported"

    async def fake_fetch(self, url, **kw):
        return safe_fetch.SafeFetchText(shell, status_code=200)

    class FakeExtractor:
        async def extract_cloud(self, url, **kw):
            return type("Doc", (), {"text": shell, "provider": "tavily",
                                    "total_chars": len(shell)})()

        async def close(self):
            pass

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fake_fetch)
    monkeypatch.setattr(wce, "WebContentExtractor", FakeExtractor)
    meta = {}
    ref = asyncio.run(fsp.fetch_primary_evidence(
        "https://official.example/doc", meta=meta))
    assert ref is None
    assert meta.get("failure_code") == "page_unavailable_or_challenge"


def test_bound_cautious_part_preserved_over_conflicting_without_summary():
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис о событии.")
    merged = _merge(
        claim, outcome=fsp.CLAIM_OUTCOME_CONFLICTING,
        model_part="insufficient_evidence")
    assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
    assert merged.factual_verdict == "insufficient_evidence"


def test_bound_mixed_part_preserved_over_partial_without_summary():
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис из двух сторон.")
    merged = _merge(
        claim, outcome=fsp.CLAIM_OUTCOME_PARTIAL, model_part="mixed")
    assert merged.parts[0]["factual_verdict"] == "mixed"
    assert merged.factual_verdict == "mixed"


def test_partial_mixed_with_indirect_only_evidence_still_downgrades():
    """FC-04.7 remains: partial coverage with only indirect/qualifies evidence
    does not publish mixed even when model refs are bound and no caveat."""
    claim = fsp.ClaimUnit(claim_id="c1", text="Тезис из двух сторон.")
    weak = _evidence(claim, role="qualifies", strength="indirect")
    merged = _merge(
        claim, outcome=fsp.CLAIM_OUTCOME_PARTIAL, model_part="mixed",
        ev=weak)
    assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
    assert merged.factual_verdict == "insufficient_evidence"
