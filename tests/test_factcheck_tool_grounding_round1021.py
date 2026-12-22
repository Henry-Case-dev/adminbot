"""Grounding coverage migrated to the P0 contracts.

The legacy tool-loop ``check_claim`` route is superseded by the structured
semantic contract (server IDs/quotes/registry checks in
``factcheck_semantics``).  The grounding helper still used by the legacy
fallback path (``_finalize_text`` -> ``strip_phantom_tags``) keeps its
capability contract: anchors from tool output are trusted, phantom tags are
stripped.  Active semantic grounding is checked against the same idea using
server-owned claim/evidence IDs (foreign IDs/quotes rejected).
"""
import pytest

from services import factcheck_semantics as sem
from services.factcheck_service import FactCheckService


class TestToolOutputAnchors:
    """Direct contract of the legacy-fallback grounding helper."""

    def _svc(self):
        return FactCheckService(None, None)

    def test_id_from_tool_output_kept(self):
        tag = "[01.01.2024 | Ваня | fact:777]"
        out = self._svc()._finalize_text(
            f"по данным {tag} это правда", True,
            f"нашёл: {tag} Ваня подтвердил", "", "")
        assert "fact:777" in out

    def test_phantom_id_still_stripped(self):
        tag = "[01.01.2024 | Ваня | fact:555]"
        out = self._svc()._finalize_text(
            "ссылка [01.01.2024 | Ваня | fact:999] не существует", True,
            f"{tag} подтверждение", "", "")
        assert "fact:999" not in out

    def test_no_tool_context_keeps_old_behavior(self):
        out = self._svc()._finalize_text(
            "ссылка [01.01.2024 | Ваня | fact:777]", False, "", "", "")
        assert "fact:777" not in out


class TestActiveSemanticGrounding:
    """P0 semantic contract: grounding comes from server-owned IDs/quotes."""

    def test_foreign_evidence_and_missing_quote_rejected(self):
        claims = [sem.SemanticClaim("c1", "Компания снизила выбросы на 10%.")]
        doc = sem.build_evidence_document(
            "doc-1", url="https://example.org/a", opened=True,
            support="Компания снизила выбросы на 10%.")
        # linked current-run evidence accepted
        ok, _meta = sem.parse_assessment_payload(
            {"assessments": [{
                "claim_id": "c1", "doc_id": "doc-1",
                "part_id": "part-1", "relation": "support",
                "rationale": "совпадает с отрывком",
                "quote": "Компания снизила выбросы на 10%."}]},
            claims=claims, documents=(doc,))
        assert len(ok) == 1 and ok[0].relation == "support"
        # foreign doc ID, invented quote and foreign URL are rejected
        for bad in (
                {"claim_id": "c1", "doc_id": "doc-999",
                 "part_id": "part-1", "relation": "support",
                 "quote": "Компания снизила выбросы на 10%."},
                {"claim_id": "c1", "doc_id": "doc-1",
                 "part_id": "part-1", "relation": "support",
                 "quote": "выдуманная цитата"},
                {"claim_id": "c1", "doc_id": "doc-1",
                 "part_id": "part-1", "relation": "support",
                 "quote": "Компания снизила выбросы на 10%.",
                 "url": "https://foreign.example/x"},
        ):
            parsed, _ = sem.parse_assessment_payload(
                {"assessments": [bad]}, claims=claims, documents=(doc,))
            assert parsed == (), bad

    def test_writer_verification_rejects_foreign_ids_and_unbound_segment(self):
        payload = {"ok": True, "defects": [], "segments": [
            {"text": "A. ", "claim_ids": ["c999"],
             "evidence_ids": ["ev-999"]},
            {"text": "B.", "claim_ids": [], "evidence_ids": ["ev-1"]}]}
        v = sem.parse_verification_payload(
            payload, "A. B.", known_claim_ids={"c1"},
            known_evidence_ids={"ev-1"}, claim_evidence_map={"c1": {"ev-1"}})
        assert v.ok is False
        assert v.defects
