"""FCT-S1-CONTRACT under P0-R05-FC structured semantic scope.

Model owns meaning fields (subject/predicate/object/negation/role/modality/
period/entities/author); server keeps stable IDs, structural assertion_kind
(from envelope source_type/tool attribution/hint), anchors and provenance.
No regex semantic classification in the active path.
"""
from __future__ import annotations

import pytest

from services import factcheck_planner as fsp
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import temporal_factcheck as tf
from services.factcheck_suitability import (CHECKABLE_FACTUAL_CLAIM,
                                            DECISION_CHECKABLE, ClaimItem,
                                            SuitabilityDecision)

CHAT_ID = -100777
CLAIM_MARKETS = "Индекс S&P 500 упал на 2,1% 30 октября 2026 года."
CLAIM_NEGATED = "Депутаты не приняли закон о бюджете."
CLAIM_PLAIN = "Килякетские дожди AcidLand выпали в июле."


def _item(text, *, source="literal", author=None, anchor=None, chat=None,
          claim_type="checkable_factual_claim"):
    return ClaimItem(text=text, claim_type=claim_type, verifiable=True,
                     source=source, author=author,
                     anchor_tg_message_id=anchor, anchor_chat_id=chat)


def _decision(items=(), *, scope="web"):
    return SuitabilityDecision(
        decision=DECISION_CHECKABLE, claim_type=CHECKABLE_FACTUAL_CLAIM,
        claim_items=tuple(items), scope=scope, reason_code=None,
        confidence=0.9, target_ref={"target_tg_message_id": 7712,
                                    "chat_id": CHAT_ID})


def _scope(*claims, queries=()):
    return sem.SemanticScope(
        source_fragments=(), claims=tuple(claims), exclusions=(),
        queries=tuple(queries) or (
            sem.ScopeQuery("проверка факта", "base", True),))


def _cov(claim, *, outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
         detail="verified"):
    ev = fsp.ClaimEvidence(
        claim_id=claim.claim_id, evidence_id="ev-1",
        url="https://example.org/a", role="supports", strength="direct",
        opened=True, basis=("model:support",), snippet_only=False,
        independence_group="", independent=True,
        published_at_source="page", date_status="known")
    return fsp.ClaimCoverage(
        claim=claim, search_status="source_read", status_detail=detail,
        outcome=outcome, reason_code="supported", gap_note="",
        evidence=(ev,), citation_ids=("ev-1",))


def _verdict(parts, *, factual="supported"):
    return tf.TemporalVerdict(
        factual_verdict=factual, temporal_status="current",
        evaluated_period={}, assessment_mode="data_only", as_of=0,
        parts=tuple(parts))


def _envelope(text, scope=None):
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
        requested_mode="", analysis_as_of=0, semantic_scope=scope)


# ── FCT-112: semantic fields and structural anchors ────────────────────────

class TestFCT112ClaimUnitContract:
    def test_old_constructor_keeps_unknown_defaults(self):
        unit = fsp.ClaimUnit(claim_id="c1", text=CLAIM_MARKETS)
        assert unit.subject == "" and unit.predicate == ""
        assert unit.object == "" and unit.negation is None
        assert unit.author == "" and unit.anchor_tg_message_id is None
        assert unit.anchor_chat_id is None and unit.provenance == ()
        assert unit.assertion_kind == fsp.ASSERTION_KIND_UNKNOWN
        data = unit.as_dict()
        assert data["claim_id"] == "c1" and data["text"] == CLAIM_MARKETS
        for key in ("subject", "predicate", "object", "negation", "author",
                    "assertion_kind", "numeric_assertions"):
            assert key in data

    def test_semantic_scope_fields_are_copied_verbatim(self):
        sc = sem.SemanticClaim(
            claim_id="c1", text=CLAIM_NEGATED, role="fact",
            claim_type="fact", negation=True, modality="negation",
            subject="Депутаты", predicate="приняли", object="закон",
            author="Аня", attribution="сказал парламентский корреспондент",
            entities=("Депутаты", "закон"), metrics=("10%",),
            units=("%",), foreign_terms=("AcidLand",), timezone="UTC",
            period="2025", numeric_assertions=(
                {"object": "Депутаты", "metric": "закон", "value": 10,
                 "unit": "%", "sign": "+", "period": "2025", "base": "2024",
                 "valid": True, "problems": []},),
            fragment_ids=("src-1",))
        unit = fsp.claim_units_from_semantic_scope(
            _scope(sc))[0]
        assert unit.claim_id == "c1"
        assert unit.negation is True and unit.modality == "negation"
        assert (unit.subject, unit.predicate, unit.object) == (
            "Депутаты", "приняли", "закон")
        assert unit.author == "Аня"
        assert unit.attribution == "сказал парламентский корреспондент"
        assert unit.entities == ("Депутаты", "закон")
        assert unit.metrics == ("10%",) and unit.units == ("%",)
        assert unit.foreign_terms == ("AcidLand",)
        assert unit.timezone == "UTC" and unit.timeframe == "2025"
        assert unit.numeric_assertions[0]["value"] == 10
        prov = unit.provenance_dict()
        assert prov["semantic_role"] == "fact"
        assert prov["fragments"] == "src-1"

    def test_missing_semantic_fields_are_not_guessed_by_regex(self):
        # Formal fallback must not infer subject/negation semantically.
        units = fsp.build_claim_units([_item(CLAIM_NEGATED)], CLAIM_NEGATED)
        assert units and units[0].text == CLAIM_NEGATED
        assert units[0].subject == "" and units[0].predicate == ""
        assert units[0].object == ""
        assert units[0].negation is None
        assert units[0].entities == () and units[0].metrics == ()
        # model-provided semantic scope keeps negation/entities as supplied
        unit = fsp.claim_units_from_semantic_scope(_scope(sem.SemanticClaim(
            "c1", CLAIM_NEGATED, negation=False, entities=("A",),
            metrics=("x",))))[0]
        assert unit.negation is False
        assert unit.entities == ("A",) and unit.metrics == ("x",)

    def test_request_origin_anchor_and_author_are_structural(self):
        scope = _scope(sem.SemanticClaim(
            "c1", "Правда ли, что тариф вырос?", role="question",
            author="Аня"))
        plan = fsp.build_retrieval_plan(
            _decision(), claim_text="Правда ли, что тариф вырос?",
            subject_origin="request", subject_request_text="тариф вырос?",
            subject_anchor_tg_message_id=55,
            subject_anchor_chat_id=CHAT_ID, subject_author="Аня",
            semantic_scope=scope)
        assert plan is not None and plan.claim_anchors
        row = plan.claim_anchors[0]
        assert row == {
            "claim_id": "c1", "anchor_tg_message_id": 55,
            "anchor_chat_id": CHAT_ID, "author": "Аня",
            "source": "user_request", "origin": "request"}
        unit = plan.claims[0]
        assert unit.anchor_tg_message_id == 55
        assert unit.anchor_chat_id == CHAT_ID and unit.author == "Аня"
        prov = unit.provenance_dict()
        assert prov["source"] == "user_request"
        assert prov["origin"] == "request"
        assert prov["anchor"] == "tg" and prov["author_known"] == "yes"
        assert prov["author_known"] == "yes"

    def test_claim_anchors_projection_and_unknown_author_not_invented(self):
        scope = _scope(
            sem.SemanticClaim("c1", "Ведомство одобрило программу.",
                              author="Аня"),
            sem.SemanticClaim("c2", "Правило действует с 2024 года.",
                              author=""))
        plan = fsp.build_retrieval_plan(
            _decision(), claim_text="Ведомство одобрило программу. "
                                    "Правило действует с 2024 года.",
            subject_origin="material", subject_anchor_tg_message_id=7710,
            subject_anchor_chat_id=CHAT_ID, subject_author="",
            semantic_scope=scope)
        assert plan is not None
        assert plan.claim_anchors == (
            {"claim_id": "c1", "anchor_tg_message_id": 7710,
             "anchor_chat_id": CHAT_ID, "author": "Аня",
             "source": "", "origin": "material"},
            {"claim_id": "c2", "anchor_tg_message_id": 7710,
             "anchor_chat_id": CHAT_ID, "author": "",
             "source": "", "origin": "material"},
        )
        assert plan.claims[1].author == ""
        assert plan.claims[1].provenance_dict()["author_known"] == "no"
        # explicit subject_author applies when claim itself has no author
        plan2 = fsp.build_retrieval_plan(
            _decision(), claim_text=CLAIM_MARKETS,
            subject_origin="material",
            subject_anchor_tg_message_id=7712,
            subject_anchor_chat_id=CHAT_ID,
            subject_author="ВладелецКанала",
            semantic_scope=_scope(sem.SemanticClaim("c1", CLAIM_MARKETS)))
        assert plan2 is not None
        assert plan2.claims[0].author == "ВладелецКанала"


# ── FCT-113: assertion_kind — structural axis, model carries meaning ───────

class TestFCT113AssertionKind:
    def test_axis_is_closed_with_five_values(self):
        assert set(fsp.ASSERTION_KINDS) == {
            "public_statement_attribution", "decision_status",
            "normative_state_on_date", "image_content", "unknown"}
        assert fsp.ASSERTION_KIND_UNKNOWN in fsp.ASSERTION_KINDS

    def test_attribution_tool_marks_public_statement(self):
        units = fsp.build_claim_units(
            [_item("Политик Иванов предложил повысить налог.")],
            "Политик Иванов предложил повысить налог.",
            attribution_detected=True)
        assert units[0].assertion_kind == fsp.ASSERTION_PUBLIC_STATEMENT
        assert units[0].assertion_kind not in (
            fsp.ASSERTION_DECISION_STATUS, fsp.ASSERTION_NORMATIVE_STATE)
        assert units[0].provenance_dict()["assertion_kind"] == \
            fsp.ASSERTION_PUBLIC_STATEMENT

    @pytest.mark.parametrize("source_type,expected", [
        ("caption", fsp.ASSERTION_IMAGE_CONTENT),
        ("ocr", fsp.ASSERTION_IMAGE_CONTENT),
        ("text", fsp.ASSERTION_KIND_UNKNOWN),
        ("free_text", fsp.ASSERTION_KIND_UNKNOWN),
    ])
    def test_image_claim_kind_comes_from_structural_source_type(
            self, source_type, expected):
        units = fsp.build_claim_units(
            [_item("Картинка показывает расписание на завтра.")],
            "Картинка показывает расписание на завтра.",
            claim_source_type=source_type)
        assert units[0].assertion_kind == expected

    @pytest.mark.parametrize("kind", [
        fsp.ASSERTION_DECISION_STATUS, fsp.ASSERTION_NORMATIVE_STATE])
    def test_established_kind_hint_is_preserved(self, kind):
        units = fsp.build_claim_units(
            [_item("Совет одобрил правило.")], "Совет одобрил правило.",
            assertion_kind_hint=kind)
        assert units[0].assertion_kind == kind

    def test_unknown_hint_does_not_invent_type(self):
        units = fsp.build_claim_units(
            [_item(CLAIM_MARKETS)], CLAIM_MARKETS,
            assertion_kind_hint="not_a_kind")
        assert units[0].assertion_kind == fsp.ASSERTION_KIND_UNKNOWN

    def test_semantic_scope_keeps_structural_kind_and_model_role(self):
        scope = _scope(sem.SemanticClaim(
            "c1", "Дуров сказал про свободу.", role="quote"))
        unit = fsp.claim_units_from_semantic_scope(
            scope, claim_source_type="text")[0]
        assert unit.semantic_role == "quote"
        assert unit.assertion_kind == fsp.ASSERTION_KIND_UNKNOWN
        frags = sem.build_source_fragments(
            "На фото расписание.", provenance="caption",
            media_ranges=[(0, len("На фото расписание."))])
        ocr_scope = sem.parse_scope_payload(
            {"claims": [{"fragment_ids": [frags[0]["fragment_id"]],
                         "text": "На фото расписание."}],
             "queries": [{"text": "расписание", "purpose": "base",
                          "public_safe": True}]},
            fragments=frags)
        ocr = fsp.claim_units_from_semantic_scope(
            ocr_scope, claim_source_type="ocr", media_unverified=True)[0]
        assert ocr.assertion_kind == fsp.ASSERTION_IMAGE_CONTENT
        assert ocr.unverified_media is True


class TestFCT113PropagationToAnalystAndVerdict:
    def test_verdict_part_metadata_carries_assertion_kind_and_anchor(self):
        unit = fsp.ClaimUnit(
            claim_id="c1", text="Совет одобрил правило.",
            author="Аня", anchor_tg_message_id=7712,
            assertion_kind=fsp.ASSERTION_DECISION_STATUS)
        cov = _cov(unit)
        verdict = _verdict([{"part_id": "c1", "text": unit.text,
                             "factual_verdict": "supported",
                             "evidence_refs": ["ev-1"]}])
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        part = merged.parts[0]
        assert part["assertion_kind"] == fsp.ASSERTION_DECISION_STATUS
        assert part["anchor_tg_message_id"] == 7712
        assert part["author"] == "Аня"
        assert part["factual_verdict"] == "supported"

    def test_merge_uses_claim_id_not_part_text_matching(self):
        unit = fsp.ClaimUnit(
            claim_id="c1", text="Совет одобрил правило.",
            assertion_kind=fsp.ASSERTION_DECISION_STATUS)
        cov = _cov(unit)
        verdict = _verdict([
            {"part_id": "c999", "text": "Совсем другой тезис.",
             "factual_verdict": "supported", "evidence_refs": ["ev-1"]},
            {"part_id": "c1", "text": "Совет одобрил правило.",
             "factual_verdict": "refuted", "evidence_refs": []}])
        merged = fsvc.merge_claim_coverage(verdict, (cov,), ())
        assert [p["claim_id"] for p in merged.parts] == ["c1"]
        # c999 verdict is not transferred; the c1 conflict with coverage is
        # limited instead of publishing a positive claim.
        assert merged.parts[0]["factual_verdict"] == "insufficient_evidence"
        assert merged.parts[0]["assertion_kind"] == \
            fsp.ASSERTION_DECISION_STATUS
        assert merged.parts[0]["evidence_refs"] == ["ev-1"]


class TestFCT113EndToEndPlanToParts:
    def test_plan_to_analyst_payload_matches_semantic_claim_id(self):
        claim = "Картинка показывает расписание на завтра."
        scope = _scope(sem.SemanticClaim("c1", claim))
        plan = fsp.build_retrieval_plan(
            _decision([_item(claim)]), claim_text=claim,
            claim_source_type="ocr", semantic_scope=scope)
        assert plan is not None
        unit = plan.claims[0]
        assert unit.claim_id == "c1"
        assert unit.assertion_kind == fsp.ASSERTION_IMAGE_CONTENT

        env = _envelope(claim, scope=scope)
        parts = tf.decompose_claim(env)
        assert [p.part_id for p in parts] == ["c1"]
        payload = fsvc.FactCheckService(aggregator=None, llm=None) \
            ._temporal_user_payload(env, parts, (), None,
                                    coverage=(_cov(unit),))
        assert "<claim_parts>" in payload
        import html as _html
        import json as _json
        raw = payload.partition("<claim_parts>")[2].partition(
            "</claim_parts>")[0]
        rows = _json.loads(_html.unescape(raw))
        assert rows[0]["part_id"] == "c1"
        assert rows[0]["assertion_kind"] == fsp.ASSERTION_IMAGE_CONTENT
