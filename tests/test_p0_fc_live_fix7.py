"""P0 live-fix7 regressions: verifier grounding quotes, date components from
matching cited formal dates, model-driven official source role, residual
bullet deduplication and cloud extraction fallback.

Generic synthetic inputs only; no scenario-specific entities/dates.
"""
from __future__ import annotations

import asyncio
import json
import re
from datetime import datetime, timezone

import pytest

from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_semantics as sem
from services import factcheck_orchestrator as orch
from services import factcheck_service as fsvc


def test_period_binding_accepts_formal_date_components_of_matching_source():
    claim = sem.SemanticClaim(
        "c1", "Событие произошло 14 марта 2088 года.",
        numeric_assertions=({"kind": "year", "value": 2088},))
    rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
             "opened": True,
             "support": "14 марта 2088 года состоялось событие."},)
    base = [{"mention_id": "nm-1", "kind": "period", "claim_id": "c1",
             "evidence_id": "ev-1", "value": 14, "unit": "день"},
            {"mention_id": "nm-2", "kind": "assertion", "claim_id": "c1",
             "assertion_id": "c1:a0", "value": 2088, "unit": "год"}]
    ok, defects = sem.validate_writer_numeric_attestation(
        "Событие произошло 14 марта 2088 года.", base, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects
    # English formal date with the same claim year is also accepted.
    en_rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
                "opened": True,
                "support": "The event happened on March 14, 2088."},)
    ok_en, defects_en = sem.validate_writer_numeric_attestation(
        "The event happened on March 14, 2088.", base, claims=(claim,),
        evidence_rows=en_rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok_en, defects_en
    # A formal date of a different year or a quantity cannot satisfy period.
    wrong_rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
                   "opened": True,
                   "support": "Другое событие 07.04.2087; скидка 14%."},)
    for bad_text, bad in (
            ("Событие произошло в 2087 году.",
             [{"mention_id": "nm-1", "kind": "period", "claim_id": "c1",
               "evidence_id": "ev-1", "value": 2087, "unit": "год"}]),
            ("Событие произошло 14 марта 2088 года.",
             [{"mention_id": "nm-1", "kind": "period", "claim_id": "c1",
               "evidence_id": "ev-1", "value": 14, "unit": "день"}]),
            ("Событие произошло 14 марта 2088 года.",
             [{"mention_id": "nm-1", "kind": "period", "claim_id": "c1",
               "evidence_id": "ev-1", "value": 14, "unit": "%"}])):
        ok_bad, defects_bad = sem.validate_writer_numeric_attestation(
            bad_text, bad, claims=(claim,),
            evidence_rows=wrong_rows, allowed_claim_ids={"c1"},
            allowed_evidence_ids={"ev-1"},
            claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
        assert not ok_bad and defects_bad
    # A full date from cited evidence is accepted when the answer itself
    # states that full formal date (e.g. a date of a supporting event).
    dated_claim = sem.SemanticClaim(
        "c1", "Событие произошло в 2088 году.",
        numeric_assertions=({"kind": "year", "value": 2088},))
    full_rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
                  "opened": True,
                  "support": "Другое событие 07.03.2089 подтверждает контекст."},)
    ok_full, defects_full = sem.validate_writer_numeric_attestation(
        "На 7 марта 2089 года было другое событие.",
        [{"mention_id": "nm-1", "kind": "period", "claim_id": "c1",
          "evidence_id": "ev-1", "value": 7, "unit": "день"},
         {"mention_id": "nm-2", "kind": "period", "claim_id": "c1",
          "evidence_id": "ev-1", "value": 2089, "unit": "год"}],
        claims=(dated_claim,), evidence_rows=full_rows,
        allowed_claim_ids={"c1"}, allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok_full, defects_full


def test_dot_date_mention_matches_canonical_iso_period_binding():
    claim = sem.SemanticClaim(
        "c1", "Событие произошло 14.03.2088.",
        numeric_assertions=({"kind": "date", "value": "2088-03-14"},))
    row = ({"evidence_id": "ev-1", "url": "https://e.test/a",
            "opened": True, "support": "Событие 14.03.2088 произошло."},)
    binding = [{"mention_id": "nm-1", "kind": "assertion", "claim_id": "c1",
                "assertion_id": "c1:a0", "value": "2088-03-14",
                "unit": ""}]
    ok, defects = sem.validate_writer_numeric_attestation(
        "Событие произошло 14.03.2088.", binding, claims=(claim,),
        evidence_rows=row, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects


def test_verifier_support_quotes_required_and_verbatim():
    final_text = "Официальный орган сообщил о правиле."
    base = {
        "ok": True, "defects": [],
        "segments": [{"text": final_text, "claim_ids": ["c1"],
                      "evidence_ids": ["ev-1"]}],
    }
    rows = ({"evidence_id": "ev-1",
             "support": "Официальный орган сообщил о правиле в документе."},)
    missing = sem.parse_verification_payload(
        base, final_text, known_claim_ids={"c1"},
        known_evidence_ids={"ev-1"}, claim_evidence_map={"c1": {"ev-1"}},
        evidence_rows=rows, require_support_quotes=True)
    assert not missing.ok and any("missing verbatim" in d["detail"]
                                  for d in missing.defects)
    good = {"ok": True, "defects": [], "segments": [{
        "text": final_text, "claim_ids": ["c1"], "evidence_ids": ["ev-1"],
        "quotes": [{"evidence_id": "ev-1",
                    "quote": "Официальный орган сообщил о правиле"}]}]}
    ok = sem.parse_verification_payload(
        good, final_text, known_claim_ids={"c1"},
        known_evidence_ids={"ev-1"}, claim_evidence_map={"c1": {"ev-1"}},
        evidence_rows=rows, require_support_quotes=True)
    assert ok.ok, ok.defects
    fabricated = json.loads(json.dumps(good))
    fabricated["segments"][0]["quotes"][0]["quote"] = \
        "Орган предписал применять правило точечно"
    bad = sem.parse_verification_payload(
        fabricated, final_text, known_claim_ids={"c1"},
        known_evidence_ids={"ev-1"}, claim_evidence_map={"c1": {"ev-1"}},
        evidence_rows=rows, require_support_quotes=True)
    assert not bad.ok and any("not present verbatim" in d["detail"]
                              for d in bad.defects)


def test_active_writer_repairs_fabricated_quote_preserving_explanation():
    import tests.test_p0_r05_fc_round4_numeric as r4
    assertion = {"kind": "count", "object": "орган", "metric": "правило",
                 "value": 10, "unit": "пункт", "sign": "=",
                 "period": "", "base": ""}
    claim_text = "Орган опубликовал правило из 10 пунктов."
    writer_text = "Орган опубликовал правило из 10 пунктов."

    class QuoteLLM(r4._ActiveLLM):
        async def generate(self, messages, **kw):
            step = str(kw.get("step") or "")
            if step == "semantic_verify_writer":
                msg = str((messages or [{}])[-1].get("content") or "")
                self.calls.append((step, msg))
                answer = re.search(
                    r"<answer_text>(.*?)</answer_text>", msg, re.S).group(1)
                quotes = r4._quotes_for_prompt(msg, ["ev-1"])
                if sum(1 for s, _ in self.calls
                       if s == "semantic_verify_writer") == 1:
                    quotes = [{"evidence_id": "ev-1",
                               "quote": "Правило предписывает навигацию"}]
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [{"text": answer, "claim_ids": ["c1"],
                                  "evidence_ids": ["ev-1"],
                                  "quotes": quotes}],
                    "numeric_bindings": r4._bindings_for(answer, lambda mid, m: (
                        r4._assertion_binding(mid, assertion=assertion)
                        if m["value"] == "10" else None)),
                }, ensure_ascii=False)
            return await super().generate(messages, **kw)

    llm = QuoteLLM(writer_text, lambda mid, m: None,
                   repair_text=writer_text)
    text, llm, vout = r4._run_active(
        writer_text, claim_text, assertion, lambda mid, m: None, llm=llm,
        evidence_text=claim_text)
    steps = [s for s, _ in llm.calls]
    assert steps == ["temporal_verbalize", "semantic_verify_writer",
                     "temporal_verbalize_repair", "semantic_verify_writer"]
    assert text == writer_text and not vout.get("rejected")
    repair_prompt = [m for s, m in llm.calls
                     if s == "temporal_verbalize_repair"][0]
    assert "подтверждённое объяснение" in repair_prompt


def test_model_source_kind_marks_official_primary_in_retrieval():
    claim = sem.SemanticClaim("c1", "Орган установил правило.")
    scope = sem.SemanticScope(
        source_fragments=(), claims=(claim,), exclusions=(),
        queries=(sem.ScopeQuery("орган правило", "base", True),))
    plan = fsp.build_retrieval_plan(
        type("D", (), {"scope": "web", "claim_items": [],
                       "target_ref": {"chat_id": -100777,
                                      "target_tg_message_id": 1}})(),
        claim_text=claim.text, semantic_scope=scope)

    class Agg:
        async def search(self, query, max_symbols=None, **kw):
            return "Официальный документ\nСниппет\nhttps://official.example/doc"

    async def fetch_text(url, **kw):
        return ("<html><body><p>Официальный орган установил правило "
                "в документе.</p></body></html>")

    async def assessor(*, claims, documents, **kw):
        payload = {
            "documents": [{"doc_id": documents[0].doc_id,
                           "source_kind": "primary"}],
            "assessments": [{
                "claim_id": claims[0].claim_id,
                "doc_id": documents[0].doc_id, "part_id": "part-1",
                "relation": "support",
                "rationale": "документ органа",
                "quote": "Официальный орган установил правило"}]}
        return sem.parse_assessment_payload(
            payload, claims=claims, documents=documents)

    limits = fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="chat", budget_known=True,
        base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None, primary_fetches=None,
        excerpt_chars=None)
    out = asyncio.run(fsp.run_retrieval(
        plan, aggregator=Agg(), fetch_text=fetch_text, limits=limits,
        semantic_assessor=assessor))
    assert out.evidence_map is not None
    ref = out.evidence_map.refs[0]
    assert ref.source_kind == "primary"
    assert fr._source_suffix(ref.source_kind, "") == " — первоисточник"


def test_renderer_attaches_publication_role_and_skips_covered_residual():
    assert fr._source_suffix(
        "secondary", "interpretation") == (
            " — пересказ (авторская интерпретация — не прямое доказательство)")
    assert fr._source_suffix("primary", "") == " — первоисточник"
    assert fr._source_suffix("primary", "secondary_report") == " — первоисточник"
    assert fr._source_suffix(
        "primary", "press_release") == " — первоисточник (пресс-релиз)"
    assert fr._source_suffix(
        "primary", "interpretation") == (
            " — первоисточник (авторская интерпретация)")
    assert "не прямое доказательство" not in fr._source_suffix(
        "primary", "press_release")
    assert "не прямое доказательство" not in fr._source_suffix(
        "primary", "interpretation")
    assert fr._source_suffix(
        "secondary", "press_release") == (
            " — пересказ (пресс-релиз — не прямое доказательство)")
    claim1 = fsp.ClaimUnit(claim_id="c1", text="Первый тезис.")
    claim2 = fsp.ClaimUnit(claim_id="c2", text="Второй тезис.")
    cov1 = fsp.ClaimCoverage(
        claim=claim1, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_CONFIRMED)
    cov2 = fsp.ClaimCoverage(
        claim=claim2, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_PARTIAL,
        gap_note="источники расходятся: подтверждают только часть утверждения")
    vd = orch.CheckedVerdict(
        verdict_text="Первый тезис подтверждён.",
        route="envelope_temporal", factual_verdict="mixed",
        temporal_status="current", evaluated_period={},
        evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=(cov1, cov2),
        parts=({"part_id": "c1", "claim_id": "c1",
                "text": "Первый тезис.",
                "factual_verdict": "insufficient_evidence"},
               {"part_id": "c2", "claim_id": "c2",
                "text": "Второй тезис.",
                "factual_verdict": "insufficient_evidence"}),
        uncertainty={"verified_blocks": [{
            "text": "Первый тезис подтверждён.",
            "claim_ids": ["c1"], "evidence_ids": [],
            "non_factual": False}]})
    out = fr._serialize(orch.FactcheckPresentation(text="", links=()), vd,
                        html_mode=False)
    assert "Первый тезис подтверждён." in out
    assert "• Первый тезис." not in out
    assert "• Второй тезис." in out


def test_cloud_extraction_fallback_opens_challenge_page(monkeypatch):
    from services import web_content_extractor as wce
    from services import safe_fetch
    from services.factcheck_orchestrator import EvidenceRef

    async def fail_fetch(self, url, *a, **kw):
        raise safe_fetch.SafeFetchError("client_error", "connect", "challenge")

    expected = EvidenceRef(evidence_id="", url="https://official.example/doc",
                           support="Официальная таблица: значение 10.",
                           source_kind="secondary")
    calls = {}

    class FakeExtractor:
        async def extract_cloud(self, url, **kw):
            calls["url"] = url
            return type("Doc", (), {
                "text": "Официальная таблица: значение 10.",
                "provider": "exa", "total_chars": 34,
                "published_at": "2010-06-02T10:00:00Z",
                "published_at_source": "provider"})()

        async def close(self):
            calls["closed"] = True

    monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fail_fetch)
    monkeypatch.setattr(wce, "WebContentExtractor", FakeExtractor)
    meta = {}
    ref = asyncio.run(fsp.fetch_primary_evidence(
        "https://official.example/doc", meta=meta))
    assert ref is not None and ref.support.startswith("Официальная таблица")
    assert calls.get("url") == "https://official.example/doc"
    assert calls.get("closed") is True
    assert meta.get("fetch_provider") == "exa"
    assert ref.published_at == int(datetime(
        2010, 6, 2, 10, tzinfo=timezone.utc).timestamp())
    assert meta.get("published_at_source") == "provider"
    assert meta.get("date_status") == "known"


def test_extract_cloud_uses_existing_provider_cascade(monkeypatch):
    from services import web_content_extractor as wce
    from services import safe_fetch
    extractor = wce.WebContentExtractor()
    extractor._tavily_api_key = "test-key"
    extractor._exa_api_key = "test-key"

    async def allow_preflight(url, *, trusted=False):
        return safe_fetch.GuardedTarget(
            url=str(url), host="official.example", port=443,
            scheme="https", resolved=("93.184.216.34",))

    async def fail_tavily(url):
        raise ValueError("challenge extraction unavailable")

    async def ok_exa(url):
        return ("Таблица: значение 10.", (), "2010-06-02T10:00:00Z",
                "provider")

    monkeypatch.setattr(safe_fetch, "aguarded_target", allow_preflight)
    monkeypatch.setattr(extractor, "_extract_tavily", fail_tavily)
    monkeypatch.setattr(extractor, "_extract_exa", ok_exa)
    doc = asyncio.run(extractor.extract_cloud("https://official.example/doc"))
    assert doc.provider == "exa"
    assert "Таблица: значение 10." in doc.text
    assert doc.published_at == "2010-06-02T10:00:00Z"
    assert doc.published_at_source == "provider"


def test_service_prompts_declare_grounding_and_primary_source_contracts():
    assert "site:<домен>" in sem.SCOPE_ANALYSIS_SYSTEM
    assert "«официальная таблица/архив»" in sem.SCOPE_ANALYSIS_SYSTEM
    assert "source_kind" in sem.PASSAGE_ASSESSMENT_SYSTEM
    assert "официальн" in sem.PASSAGE_ASSESSMENT_SYSTEM
    assert '"quotes"' in sem.WRITER_VERIFY_SYSTEM
    assert "дословная подстрока" in sem.WRITER_VERIFY_SYSTEM
    assert "omission" in sem.WRITER_VERIFY_SYSTEM


def test_source_number_schema_null_operand_fields_are_not_operand_kind():
    claim = sem.SemanticClaim("c1", "Полёт продолжался 47 минут.")
    rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
             "opened": True, "support": "Полёт продолжался 47 минут."},)
    binding = [{
        "mention_id": "nm-1", "kind": "source_number", "claim_id": "c1",
        "evidence_id": "ev-1", "assertion_id": None,
        "operand_index": None, "operator": None, "measurement_id": None,
        "object": "полёт", "metric": "длительность", "value": 47,
        "unit": "минуты", "sign": "=", "period": None, "base": None,
        "operands": [], "operation": None,
    }]
    ok, defects = sem.validate_writer_numeric_attestation(
        "Полёт продолжался 47 минут.", binding, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects
    # Explicit operand_index still selects operand validation.
    bad = [dict(binding[0], operand_index=0)]
    ok2, defects2 = sem.validate_writer_numeric_attestation(
        "Полёт продолжался 47 минут.", bad, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not ok2 and defects2


def test_active_writer_accepts_null_operand_fields_on_source_number():
    import tests.test_p0_r05_fc_round4_numeric as r4
    claim_text = "Полёт продолжался 47 минут."
    writer_text = "Полёт продолжался 47 минут."

    class SchemaNullLLM(r4._ActiveLLM):
        async def generate(self, messages, **kw):
            step = str(kw.get("step") or "")
            if step == "semantic_verify_writer":
                msg = str((messages or [{}])[-1].get("content") or "")
                self.calls.append((step, msg))
                answer = re.search(
                    r"<answer_text>(.*?)</answer_text>", msg, re.S).group(1)
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [{
                        "text": answer, "claim_ids": ["c1"],
                        "evidence_ids": ["ev-1"],
                        "quotes": r4._quotes_for_prompt(msg, ["ev-1"])}],
                    "numeric_bindings": [{
                        "mention_id": "nm-1", "kind": "source_number",
                        "claim_id": "c1", "evidence_id": "ev-1",
                        "assertion_id": None, "operand_index": None,
                        "operator": None, "measurement_id": None,
                        "object": "полёт", "metric": "длительность",
                        "value": 47, "unit": "минуты", "sign": "=",
                        "period": None, "base": None,
                        "operands": [], "operation": None,
                    }],
                }, ensure_ascii=False)
            return await super().generate(messages, **kw)

    llm = SchemaNullLLM(writer_text, lambda mid, m: None)
    text, llm, vout = r4._run_active(
        writer_text, claim_text, None, lambda mid, m: None, llm=llm,
        evidence_text=claim_text)
    assert text == writer_text and not vout.get("rejected")
    assert [s for s, _ in llm.calls] == [
        "temporal_verbalize", "semantic_verify_writer"]


def test_derived_calculation_binding_requires_grounded_operands_and_recompute():
    claim = sem.SemanticClaim("c1", "Курс изменился.")
    rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
             "opened": True,
             "support": "Значение 120,50 рубля и 90,25 рубля."},)
    binding = [{
        "mention_id": "nm-1", "kind": "calculation", "claim_id": "c1",
        "evidence_ids": ["ev-1"], "object": "разница", "metric": "курс",
        "value": 30.25, "unit": "рубль", "sign": "=",
        "operands": [{"value": 120.5}, {"value": 90.25}],
        "operation": "subtract",
    }]
    ok, defects = sem.validate_writer_numeric_attestation(
        "Разница составила 30,25 рубля.", binding, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects
    bad_cases = [
        [dict(binding[0], value=7)],  # wrong recomputed result
        [dict(binding[0], operands=[{"value": 120.5},
                                    {"value": 80.0}])],  # operand absent
        [dict(binding[0], evidence_ids=[])],  # no cited source
        [dict(binding[0], evidence_ids=["ev-9"])],  # foreign source
        [dict(binding[0], claim_id=None)],  # missing mandatory claim_id
    ]
    for bad in bad_cases:
        ok_bad, defects_bad = sem.validate_writer_numeric_attestation(
            "Разница составила 30,25 рубля.", bad, claims=(claim,),
            evidence_rows=rows, allowed_claim_ids={"c1"},
            allowed_evidence_ids={"ev-1", "ev-9"},
            claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
        assert not ok_bad and defects_bad
    # A claim calculation result/operand cannot be substituted this way.
    calc_claim = sem.SemanticClaim(
        "c1", "18% минус 5% равно 13%.", numeric_assertions=({
            "kind": "calculation", "object": "разница",
            "metric": "проценты", "value": 13, "unit": "%", "sign": "+",
            "operands": [{"value": 18}, {"value": 5}],
            "operation": "subtract", "valid": True, "problems": []},))
    calc_rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
                  "opened": True,
                  "support": "18% минус 5% равно 13%."},)
    subst = [{
        "mention_id": "nm-1", "kind": "calculation", "claim_id": "c1",
        "evidence_ids": ["ev-1"], "object": "разница",
        "metric": "проценты", "value": 18, "unit": "%", "sign": "=",
        "operands": [{"value": 5}, {"value": 13}], "operation": "add",
    }]
    ok_subst, defects_subst = sem.validate_writer_numeric_attestation(
        "Разница составила 18%.", subst, claims=(calc_claim,),
        evidence_rows=calc_rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not ok_subst and defects_subst


def test_covered_media_part_keeps_unverified_note_without_residual_bullet():
    claim = fsp.ClaimUnit(claim_id="c1", text="Подпись утверждает курс.")
    cov = fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_VERIFIED,
        outcome=fsp.CLAIM_OUTCOME_REFUTED)
    note = "изображение не проверено — оговорка относится только к этому пункту"
    vd = orch.CheckedVerdict(
        verdict_text="Подпись опровергнута по открытой таблице.",
        route="envelope_temporal", factual_verdict="refuted",
        temporal_status="current", evaluated_period={},
        evidence=orch.EvidenceMap(refs=(), allowlist=()),
        claims=(cov,),
        parts=({"part_id": "c1", "claim_id": "c1",
                "text": "Подпись утверждает курс.",
                "factual_verdict": "refuted",
                "unverified_media": True, "media_note": note},),
        uncertainty={"verified_blocks": [{
            "text": "Подпись опровергнута по открытой таблице.",
            "claim_ids": ["c1"], "evidence_ids": [],
            "non_factual": False}]})
    out = fr._serialize(orch.FactcheckPresentation(text="", links=()), vd,
                        html_mode=False)
    assert "Подпись опровергнута по открытой таблице." in out
    assert out.count(note) == 1
    assert "• Подпись утверждает курс." not in out


def test_source_number_same_value_in_evidence_context_is_allowed():
    claim = sem.SemanticClaim(
        "c1", "В 2092 году будет 14 праздничных дней.",
        numeric_assertions=({
            "kind": "quantity", "object": "дней в периоде 2092",
            "metric": "дней", "value": 14, "unit": "дни",
            "sign": "=", "period": "2092", "base": "обычный год"},))
    rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
             "opened": True,
             "support": "В 2091 году было 14 дней, а в 2092 — 12."},)
    binding = [{
        "mention_id": "nm-1", "kind": "source_number", "claim_id": "c1",
        "evidence_id": "ev-1", "object": "дней в периоде 2091",
        "metric": "дней", "value": 14, "unit": "дни",
        "sign": "=", "period": "2091", "base": "прошлый год",
    }]
    ok, defects = sem.validate_writer_numeric_attestation(
        "Было 14 дней.", binding, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects


def test_active_writer_accepts_derived_calculation_binding():
    import tests.test_p0_r05_fc_round4_numeric as r4
    claim_text = "Курс изменился."
    writer_text = "Разница составила 30,25 рубля."

    class DerivedLLM(r4._ActiveLLM):
        async def generate(self, messages, **kw):
            step = str(kw.get("step") or "")
            if step == "semantic_verify_writer":
                msg = str((messages or [{}])[-1].get("content") or "")
                self.calls.append((step, msg))
                answer = re.search(
                    r"<answer_text>(.*?)</answer_text>", msg, re.S).group(1)
                return json.dumps({
                    "ok": True, "defects": [],
                    "segments": [{
                        "text": answer, "claim_ids": ["c1"],
                        "evidence_ids": ["ev-1"],
                        "quotes": r4._quotes_for_prompt(msg, ["ev-1"])}],
                    "numeric_bindings": [{
                        "mention_id": "nm-1", "kind": "calculation",
                        "claim_id": "c1", "evidence_ids": ["ev-1"],
                        "object": "разница", "metric": "курс",
                        "value": 30.25, "unit": "рубль", "sign": "=",
                        "operands": [{"value": 120.5},
                                     {"value": 90.25}],
                        "operation": "subtract",
                    }],
                }, ensure_ascii=False)
            return await super().generate(messages, **kw)

    llm = DerivedLLM(writer_text, lambda mid, m: None)
    text, llm, vout = r4._run_active(
        writer_text, claim_text, None, lambda mid, m: None, llm=llm,
        evidence_text="Значение 120,50 рубля и 90,25 рубля.")
    assert text == writer_text and not vout.get("rejected")
    assert [s for s, _ in llm.calls] == [
        "temporal_verbalize", "semantic_verify_writer"]


def test_model_official_domain_is_applied_as_site_query_filter():
    claim = sem.SemanticClaim("c1", "Орган установил правило.")
    scope = sem.SemanticScope(
        source_fragments=(), claims=(claim,), exclusions=(),
        queries=(sem.ScopeQuery(
            "официальный документ органа", "base", True, (),
            "official.example"),))
    plan = fsp.build_retrieval_plan(
        type("D", (), {"scope": "web", "claim_items": [],
                       "target_ref": {"chat_id": -100777,
                                      "target_tg_message_id": 1}})(),
        claim_text=claim.text, semantic_scope=scope)
    assert plan.queries
    assert plan.queries[0].text.endswith("site:official.example")
    fragments = sem.build_source_fragments("Орган установил правило.")
    parsed = sem.parse_scope_payload({
        "claims": [{"fragment_ids": ["src-1"], "text": "Орган установил правило."}],
        "queries": [{"text": "официальный документ", "purpose": "base",
                     "public_safe": True,
                     "official_domain": "Official.Example"}],
    }, fragments=fragments)
    assert parsed.queries[0].official_domain == "official.example"


def test_source_number_temporal_component_units_accepted_for_dates():
    claim = sem.SemanticClaim("c1", "Событие упомянуто в источнике.")
    rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
             "opened": True,
             "support": "Событие произошло 14 марта 2088 года."},)
    binding = [{
        "mention_id": "nm-1", "kind": "source_number", "claim_id": "c1",
        "evidence_id": "ev-1", "object": "дата события", "metric": "день",
        "value": 14, "unit": "день", "sign": "=", "period": "14 марта 2088",
    }, {
        "mention_id": "nm-2", "kind": "source_number", "claim_id": "c1",
        "evidence_id": "ev-1", "object": "дата события", "metric": "год",
        "value": 2088, "unit": "год", "sign": "=", "period": "2088",
    }]
    ok, defects = sem.validate_writer_numeric_attestation(
        "14 марта 2088 года состоялось событие.", binding, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok, defects
    bad = [dict(binding[0], unit="км"), binding[1]]
    ok_bad, defects_bad = sem.validate_writer_numeric_attestation(
        "14 марта 2088 года состоялось событие.", bad, claims=(claim,),
        evidence_rows=rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not ok_bad and defects_bad


def test_context_evidence_is_citable_for_explanation_and_rendered():
    """Context/background evidence assessed for a claim (no proof role) may be
    cited by verified Writer explanation; it does not become proof."""
    import tests.test_p0_r05_fc_round4_numeric as r4
    claim = sem.SemanticClaim("c1", "Тезис о явлении.")
    env = r4._envelope(claim.text)
    verdict = r4.tf.TemporalVerdict(
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={}, assessment_mode="contextual", as_of=1,
        evidence_refs=(), uncertainty={}, parts=())
    cov_ev = fsp.ClaimEvidence(
        claim_id="c1", evidence_id="ev-1",
        url="https://ctx.example/a", role=fsp.EVIDENCE_ROLE_BACKGROUND,
        note="model:context", strength="indirect", opened=True)
    cov = fsp.ClaimCoverage(
        claim=claim, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
        status_detail=fsp.CLAIM_STATUS_NO_RELEVANT_SOURCES,
        outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT, evidence=(cov_ev,))
    writer_text = "Контекстное наблюдение подтверждено источником."
    row = {"evidence_id": "ev-1", "url": "https://ctx.example/a",
           "support": writer_text, "opened": True,
           "relation": "background_only"}
    llm = r4._ActiveLLM(writer_text, lambda mid, mention: None)
    svc = fsvc.FactCheckService(aggregator=None, llm=llm)
    vout = {}
    text = asyncio.run(svc._temporal_verbalize(
        env, verdict, False, "cid", coverage=(cov,), evidence=(row,),
        verification_out=vout, semantic_assessments=(),
        verification_evidence=(row,)))
    assert text == writer_text and not vout.get("rejected")
    verify_prompt = [m for s, m in llm.calls
                     if s == "semantic_verify_writer"][0]
    assert '"linked_evidence_ids": ["ev-1"]' in verify_prompt
    # Background-only context is verified internally for the explanation but
    # remains a non-public inline citation per the existing renderer contract.
    ref = orch.EvidenceRef("ev-1", "https://ctx.example/a", writer_text)
    vd = orch.CheckedVerdict(
        verdict_text="", route="envelope_temporal",
        factual_verdict="insufficient_evidence", temporal_status="unknown",
        evaluated_period={},
        evidence=orch.EvidenceMap(refs=(ref,), allowlist=("ev-1",)),
        claims=(cov,),
        parts=({"part_id": "c1", "claim_id": "c1",
                "text": claim.text,
                "factual_verdict": "insufficient_evidence"},),
        uncertainty={"verified_blocks": [{
            "text": writer_text, "claim_ids": ["c1"],
            "evidence_ids": ["ev-1"], "non_factual": False}]})
    out = fr._serialize(
        orch.FactcheckPresentation(text="", links=(),
                                   reply_to_message_id=1),
        vd, html_mode=False)
    assert "https://ctx.example/a" not in out
    assert "Контекстное наблюдение подтверждено источником" in out


def test_same_year_wrong_month_formal_date_components_reject():
    claim = sem.SemanticClaim(
        "c1", "Событие произошло в 2088 году.",
        numeric_assertions=({"kind": "year", "value": 2088},))
    wrong_rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
                   "opened": True,
                   "support": "Другое событие 07.04.2088."},)
    bad_binding = [
        {"mention_id": "nm-1", "kind": "period", "claim_id": "c1",
         "evidence_id": "ev-1", "value": 7, "unit": "день"},
        {"mention_id": "nm-2", "kind": "period", "claim_id": "c1",
         "evidence_id": "ev-1", "value": 2088, "unit": "год"},
    ]
    ok_bad, defects_bad = sem.validate_writer_numeric_attestation(
        "На 7 марта 2088 года было событие.", bad_binding, claims=(claim,),
        evidence_rows=wrong_rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert not ok_bad and defects_bad
    good_rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
                  "opened": True,
                  "support": "Другое событие 07.03.2088."},)
    ok_good, defects_good = sem.validate_writer_numeric_attestation(
        "На 7 марта 2088 года было событие.", bad_binding, claims=(claim,),
        evidence_rows=good_rows, allowed_claim_ids={"c1"},
        allowed_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, require_all=True)
    assert ok_good, defects_good


def test_non_factual_flag_cannot_bypass_claim_quotes_direct():
    claim = sem.SemanticClaim("c1", "Орган сообщил о правиле.")
    rows = ({"evidence_id": "ev-1", "url": "https://e.test/a",
             "opened": True,
             "support": "Орган сообщил о правиле в документе."},)
    payload = {
        "ok": True, "defects": [],
        "segments": [{"text": "Орган сообщил о правиле.",
                      "claim_ids": ["c1"], "evidence_ids": [],
                      "non_factual": True}],
    }
    parsed = sem.parse_verification_payload(
        payload, "Орган сообщил о правиле.", known_claim_ids={"c1"},
        known_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, evidence_rows=rows,
        require_support_quotes=True)
    assert not parsed.ok
    assert any("non_factual" in d["detail"] for d in parsed.defects)
    good = {
        "ok": True, "defects": [],
        "segments": [
            {"text": "Орган сообщил о правиле.",
             "claim_ids": ["c1"], "evidence_ids": ["ev-1"],
             "quotes": [{"evidence_id": "ev-1",
                         "quote": "Орган сообщил о правиле"}],
             "non_factual": False},
            {"text": " Шутка.", "claim_ids": [], "evidence_ids": [],
             "non_factual": True},
        ],
    }
    ok = sem.parse_verification_payload(
        good, "Орган сообщил о правиле. Шутка.",
        known_claim_ids={"c1"}, known_evidence_ids={"ev-1"},
        claim_evidence_map={"c1": {"ev-1"}}, evidence_rows=rows,
        require_support_quotes=True)
    assert ok.ok, ok.defects


def test_active_non_factual_claim_without_quotes_rejected_no_auto_attach():
    import tests.test_p0_r05_fc_round4_numeric as r4
    claim_text = "Орган сообщил о правиле."
    writer_text = "Орган сообщил о правиле."

    class NonFactualLLM(r4._ActiveLLM):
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
                                  "evidence_ids": [],
                                  "non_factual": True}],
                    "numeric_bindings": [],
                }, ensure_ascii=False)
            return await super().generate(messages, **kw)

    llm = NonFactualLLM(writer_text, lambda mid, m: None,
                        repair_text=writer_text)
    text, llm, vout = r4._run_active(
        writer_text, claim_text, None, lambda mid, m: None, llm=llm,
        evidence_text=writer_text)
    assert text == ""
    assert vout.get("rejected") is True
    assert not vout.get("blocks")


def test_cloud_policy_rejection_blocks_cloud_fallback_before_provider(
        monkeypatch):
    from services import factcheck_planner as planner_mod
    from services import safe_fetch
    from services import web_content_extractor as wce
    calls = []

    class FakeExtractor:
        async def extract_cloud(self, url, **kw):
            calls.append(url)
            raise AssertionError("cloud provider must not be called")

        async def close(self):
            calls.append("closed")

    monkeypatch.setattr(wce, "WebContentExtractor", FakeExtractor)
    for url, code in (
            ("http://127.0.0.1/internal", "destination_blocked"),
            ("http://user:pass@example.test/x", "credentials_in_url")):
        async def fail_fetch(self, target, *a, **kw):
            raise safe_fetch.SafeFetchError(code, "resolve", "policy")
        monkeypatch.setattr(safe_fetch.SafeFetcher, "fetch_text", fail_fetch)
        meta = {}
        ref = asyncio.run(fsp.fetch_primary_evidence(url, meta=meta))
        assert ref is None
        assert meta.get("failure_code") == code
    assert calls == []


def test_extract_cloud_blocks_dangerous_urls_before_any_provider(monkeypatch):
    from services import web_content_extractor as wce
    calls = []
    extractor = wce.WebContentExtractor(
        tavily_api_key="test-key", exa_api_key="test-key")

    async def boom(url):
        calls.append(url)
        raise AssertionError("provider must not be called")

    monkeypatch.setattr(extractor, "_extract_tavily", boom)
    monkeypatch.setattr(extractor, "_extract_exa", boom)
    for url, code in (
            ("http://127.0.0.1/internal", "destination_blocked"),
            ("http://user:pass@example.test/x", "credentials_in_url")):
        with pytest.raises(wce.WebContentExtractionFailedException) as exc:
            asyncio.run(extractor.extract_cloud(url))
        assert exc.value.safe_error is not None
        assert exc.value.safe_error.code == code
    assert calls == []


def test_challenge_marker_does_not_drop_legitimate_short_content(monkeypatch):
    import asyncio
    from services import web_content_extractor as wce
    extractor = wce.WebContentExtractor(tavily_api_key="k", exa_api_key="k")
    for legitimate in (
            "В инструкции сказано, что доступ запрещён для гостей, а страница "
            "не найдена только при неверном адресе.",
            "Сервис недоступен — типичная фраза в статусе примера."):
        async def ok(url, value=legitimate):
            return (value, (), "", "")
        monkeypatch.setattr(extractor, "_extract_trafilatura", ok)
        doc = asyncio.run(extractor.extract_document(
            "https://example.test/page"))
        assert doc.text == legitimate
