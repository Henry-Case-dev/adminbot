"""Independent repro checks for P0-FC-PRODUCT-FIX product defects.

Run from this worktree root:
  PYTHONPATH=. /scratch/r05-venv312/bin/python \
    plans/features/r05-fc-p0/evidence/product-fix/repro_product_fixes.py
"""
import asyncio
import dataclasses
import json
import sys
import types

from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import factcheck_planner as fsp
from services import factcheck_orchestrator as orch
from services import factcheck_renderer as fr
from services import temporal_factcheck as tf

print("== 1. numeric: conversion, 1000 not year, foreign object, measurement ==")
km = {"object": "Трасса", "metric": "длина", "value": 1, "unit": "км",
      "sign": "+", "period": "2024", "base": "проект"}
m = {**km, "value": 1000, "unit": "м"}
print("assessment 1km vs 1000m:",
      sem.numeric_claim_problem(
          sem.SemanticClaim("c1", "Длина трассы 1 км.",
                            numeric_assertions=({**km, "valid": True},)),
          sem.PassageAssessment(
              "c1", "doc-1", "part-1", "support", "x",
              quote="Длина трассы 1000 м.",
              numeric_contract=({**m, "valid": True},)),
          "Длина трассы 1000 м."))
bindings_km = fsvc.build_numeric_contract(
    claim_text="Длина трассы 1 км.",
    numeric_assertions=[{**km, "valid": True, "claim_id": "c1"}])
print("writer 1000m unbound:", fsvc.unvalidated_numbers(
    "Длина трассы 1000 м.", bindings_km))
comp = {"object": "Компания", "metric": "выбросы", "value": 10,
        "unit": "%", "sign": "+", "period": "2024", "base": "2023"}
bindings_c = fsvc.build_numeric_contract(
    claim_text="Компания снизила выбросы на 10%.",
    numeric_assertions=[{**comp, "valid": True, "claim_id": "c1"}])
for text in ("Компания снизила выбросы на 10%.",
             "Компания-конкурент снизила выбросы на 10%.",
             "Завод снизил выбросы на 10%.",
             "В 2030 году компания снизила выбросы на 10%."):
    print("writer", repr(text), "unbound:", fsvc.unvalidated_numbers(
        text, bindings_c))
from services import chat_statistics as cs
metric = cs.MetricResult(
    metric_id="cs:deadbeef1234", status=cs.STATUS_OK, value=42,
    unit="messages", query_spec_hash="h", human_label="сообщений: 42",
    scope={"chat_id": -1}, coverage=cs.COVERAGE_KNOWN_COMPLETE,
    time_bounds={}, data_as_of=1760900000, watermark={})
mb = fsvc.build_numeric_contract(metric_results=(metric,))
print("measurement 42:", fsvc.unvalidated_numbers("42 сообщения", mb),
      "43:", fsvc.unvalidated_numbers("43 сообщения", mb))

print("== 2. renderer separator / foreign URL / full verify evidence / trace ==")
refs = (orch.EvidenceRef("ev-1", "https://e/a", "A"),)
vd = orch.CheckedVerdict(
    verdict_text="draft", route="envelope_temporal",
    factual_verdict="supported", temporal_status="current",
    evaluated_period={},
    evidence=orch.EvidenceMap(refs=refs, allowlist=("ev-1",)),
    parts=({"part_id": "c1", "claim_id": "c1", "text": "A",
            "factual_verdict": "supported", "evidence_refs": ["ev-1"]},),
    uncertainty={"verified_blocks": [
        {"text": "A. ", "claim_ids": ["c1"], "evidence_ids": ["ev-1"]},
        {"text": "Second sentence.", "claim_ids": [], "evidence_ids": [],
         "non_factual": True},
        {"text": "См. https://evil.example/x.", "claim_ids": ["c1"],
         "evidence_ids": ["ev-1"]}]})
p = orch.FactcheckPresentation(text="draft", links=(),
                               reply_to_message_id=1)
plain = fr._serialize(p, vd, html_mode=False)
print("renderer repr:", repr(plain))
print("glued:", "пересказ.Second" in plain or ".Second" in plain)
print("evil url:", "evil.example" in plain)

long_support = "Evidence " + ("x" * 900) + " TAIL_CAVEAT"
row = {"evidence_id": "ev-1", "url": "https://e/a", "support": long_support,
       "opened": True}
truncated = fsvc._pack_evidence((row,), budget_chars=400)
built = sem._build_verify_payload(
    final_text="ans", claims=[sem.SemanticClaim("c1", "t")],
    assessments=[], evidence_rows=truncated.rows,
    uncertainty={"search_boundary": "xB"}, search_boundary="SB")
print("verify full evidence:", "TAIL_CAVEAT" in built,
      "caveat+boundary:", "xB" in built and "SB" in built)


async def _trace_probe():
    claim = "AMD — производитель процессоров."
    scope = sem.SemanticScope(
        (), (sem.SemanticClaim("c1", claim),), (),
        (sem.ScopeQuery("AMD base", "base", True),))
    plan = fsp.build_retrieval_plan(
        types.SimpleNamespace(scope="web", claim_items=(), target_ref={}),
        claim_text=claim, semantic_scope=scope)

    class NoTraceAgg:
        async def search(self, query, max_symbols=None):
            return "T\nS\nhttps://news.example/a"

    async def _no_fetch(*_a, **_kw):
        raise RuntimeError("network disabled in repro")
    limits = fsp.FactcheckLimits(
        budgets_enabled=False, budget_source="test", budget_known=True)
    out = await fsp.run_retrieval(plan, aggregator=NoTraceAgg(), limits=limits,
                                  fetch_text=_no_fetch)
    print("provider_calls:", out.provider_calls,
          "search_status:", out.search_status)


asyncio.run(_trace_probe())

print("== 3. product fixes from B5 group xfails ==")
env = tf.TemporalClaimEnvelope(
    claim_id="c1", chat_id=-1, target_tg_message_id=1, target_revision=None,
    target_content_hash=None, trigger_tg_message_id=2, claim_text="A. B.",
    claim_span=None, source_type="text", attribution={}, origin_type=None,
    origin_sender_user_id=None, origin_chat_id=None,
    origin_display_name=None, repost_received_at=None,
    original_published_at=None, original_published_precision=None,
    claim_period_from=None, claim_period_to=None,
    claim_period_precision=None, date_source="unknown",
    date_precision="unknown", date_timezone=None, date_uncertainty={},
    requested_mode="contextual", analysis_as_of=1)
draft = tf.verdict_from_payload({
    "factual_verdict": "supported", "temporal_status": "current",
    "parts": [{"part_id": "c1", "factual_verdict": "supported"},
              {"part_id": "c2", "factual_verdict": "supported"}]}, env)
corrected, applied = tf.apply_validator(
    draft, {"agree": False,
            "corrected_factual_verdict": "insufficient_evidence"}, env)
unit = fsp.ClaimUnit(claim_id="c1", text="A", claim_type=fsp.CLAIM_TYPE_FACT)
ev = fsp.ClaimEvidence(
    claim_id="c1", evidence_id="ev-1", url="https://e/a",
    role=fsp.EVIDENCE_ROLE_SUPPORTS, note="model:support", strength="direct",
    opened=True)
cov = fsp.ClaimCoverage(
    claim=unit, search_status=fsp.CLAIM_SEARCH_SOURCE_READ,
    status_detail=fsp.CLAIM_STATUS_VERIFIED,
    outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=(ev,),
    citation_ids=("ev-1",), queries_count=1, candidates=1, opened=1)
merged = fsvc.merge_claim_coverage(
    corrected, (cov,),
    ({"evidence_id": "ev-1", "url": "https://e/a", "support": "A",
      "opened": True},))
print("validator precedence top/parts:", merged.factual_verdict,
      [p.get("factual_verdict") for p in merged.parts])

model = tf.verdict_from_payload({
    "factual_verdict": "mixed", "temporal_status": "current",
    "parts": [{"part_id": "c1", "claim_id": "c1", "text": "logical",
               "factual_verdict": "refuted"}],
    "uncertainty": {"basis": "internal arithmetic"}}, env)
cov2 = fsp.ClaimCoverage(
    claim=unit, search_status=fsp.CLAIM_SEARCH_PROVIDER_FAILED,
    status_detail=fsp.CLAIM_STATUS_PROVIDER_ERROR,
    outcome=fsp.CLAIM_OUTCOME_TECHNICAL, evidence=(),
    citation_ids=(), queries_count=1, candidates=0, opened=0,
    gap_note="provider error")
analytical = fsvc.merge_claim_coverage(model, (cov2,), ())
print("analytical basis preserved:",
      analytical.factual_verdict,
      [(p.get("claim_id"), p.get("factual_verdict"))
       for p in analytical.parts])

quote = fsp.ClaimUnit(
    claim_id="c1", text="Дуров сказал про свободу.",
    provenance=(("source", "quote"), ("assertion_signal", "yes"),
                ("assertion_kind", fsp.ASSERTION_KIND_UNKNOWN)))
qverdict = tf.verdict_from_payload({
    "factual_verdict": "supported", "temporal_status": "current",
    "parts": [{"part_id": "c1", "factual_verdict": "supported",
               "evidence_refs": ["ev-1"]}]}, env, allowed_refs={"ev-1"})
qcov = fsp.ClaimCoverage(
    claim=quote, search_status="source_read", status_detail="verified",
    outcome=fsp.CLAIM_OUTCOME_CONFIRMED, evidence=(ev,),
    citation_ids=("ev-1",))
qmerged = fsvc.merge_claim_coverage(qverdict, (qcov,), ())
print("sensitive quote guard:",
      qmerged.factual_verdict,
      "assertion_kind_unknown" in (qmerged.uncertainty or {}))

print("== 4. anchors / budget-refine / provider date / off-topic / tools ==")
scope = sem.SemanticScope(
    (), (sem.SemanticClaim("c1", "Франция влияла на традицию."),), (),
    (sem.ScopeQuery("Франция традиция влияние", "base", True),))
plan = fsp.build_retrieval_plan(
    types.SimpleNamespace(
        scope="web", claim_items=(),
        target_ref={"chat_id": -1, "target_tg_message_id": 5010}),
    claim_text="Франция влияла на традицию.", subject_origin="mixed",
    subject_anchor_tg_message_id=5011, subject_author="Аня",
    subject_request_text="Франция",
    subject_material_text="Франция влияла на традицию.",
    semantic_scope=scope)
print("mixed material anchor:", plan.claim_anchors[0])


async def _planner_probe():
    claim = "Центробанк снизил ключевую ставку на 0,5 процента."
    scope = sem.SemanticScope(
        (), (sem.SemanticClaim("c1", claim),), (),
        (sem.ScopeQuery("ставка base", "base", True, ("c1",)),
         sem.ScopeQuery("ставка alternative", "alternative", True, ("c1",))))
    plan = fsp.build_retrieval_plan(
        types.SimpleNamespace(
            scope="web", claim_items=(),
            target_ref={"chat_id": -1, "target_tg_message_id": 1}),
        claim_text=claim, semantic_scope=scope)

    class Agg:
        async def search(self, query, max_symbols=None, **kw):
            trace = kw.get("trace")
            if trace is not None:
                trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                      "reason": "ok", "latency_ms": 1}]
                trace["provider"] = "fake"
            return ("ЦБ снизил ставку\nРегулятор снизил ставку\n"
                    "дата публикации: 2026-10-30\nhttps://cbr.ru/stavka")

    async def fetch(url, **kw):
        return "<html><body><p>Центробанк снизил ключевую ставку.</p></body></html>"

    limits = fsp.FactcheckLimits(
        budgets_enabled=True, budget_source="test", budget_known=True,
        base_seconds=120, max_seconds=600, refine_calls=1,
        total_queries=10, search_text_chars=100000, page_size=10,
        primary_fetches=2, excerpt_chars=1000)
    async def assessor(*, claims, documents, **kw):
        d = documents[0]
        part = d.parts[0] if d.parts else {"part_id": "part-1",
                                           "text": d.support}
        return (sem.PassageAssessment(
            "c1", d.doc_id, part["part_id"], "support", "ok",
            quote=part["text"][:80]),), {}

    out = await fsp.run_retrieval(plan, aggregator=Agg(), limits=limits,
                                  fetch_text=fetch,
                                  semantic_assessor=assessor)
    print("budget_seconds/refine:", out.budget_seconds, out.refine_calls,
          "refine limit:", fsp._budget_seconds(1, limits))
    ev = out.claims[0].evidence[0] if out.claims[0].evidence else None
    print("provider date preserved:", ev.published_at if ev else None,
          ev.published_at_source if ev else None)


asyncio.run(_planner_probe())

# off-topic public link filter
refs = (orch.EvidenceRef("ev-1", "https://example.org/off", "off"),
        orch.EvidenceRef("ev-2", "https://example.org/good", "good"))
cov_off = fsp.ClaimCoverage(
    claim=fsp.ClaimUnit("c1", "тезис"), outcome=fsp.CLAIM_OUTCOME_INSUFFICIENT,
    evidence=())
cov_good = fsp.ClaimCoverage(
    claim=fsp.ClaimUnit("c2", "тезис2"), outcome=fsp.CLAIM_OUTCOME_CONFIRMED,
    evidence=(fsp.ClaimEvidence(
        claim_id="c2", evidence_id="ev-2", url="https://example.org/good",
        role="supports", strength="direct", opened=True),),
    citation_ids=("ev-2",))
v = orch.CheckedVerdict(
    verdict_text="Вывод.", route="envelope_temporal",
    factual_verdict="mixed", temporal_status="current",
    evaluated_period={},
    evidence=orch.EvidenceMap(refs=refs, allowlist=("ev-1", "ev-2")),
    claims=(cov_off, cov_good), parts=())
print("public links:", orch.build_presentation(v).links)
