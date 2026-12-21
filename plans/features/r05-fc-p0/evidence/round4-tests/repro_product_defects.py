"""Exact reproductions for genuine product defects found during round4 test migration.

Run from worktree root:
  PYTHONPATH=. /scratch/r05-venv312/bin/python \
    plans/features/r05-fc-p0/evidence/round4-tests/repro_product_defects.py
No product files are modified; only reads real service code.
"""
import asyncio
import dataclasses

from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import factcheck_renderer as fr
from services import factcheck_semantics as sem
from services import factcheck_service as fsvc
from services import search_aggregator as sa
from services import temporal_factcheck as tf


def _assertion(value, obj, metric, unit, *, period="2026", base="2025",
               sign="+"):
    return {"object": obj, "metric": metric, "value": value, "unit": unit,
            "sign": sign, "period": period, "base": base}


def defect_b1_active_writer_numeric_gating():
    print("== B1 active Writer numeric contract gating ==")
    a = _assertion(1200, "чат", "сообщения", "сообщений")
    bindings = fsvc.build_numeric_contract(
        claim_text="в чате 1200 сообщений", numeric_assertions=(a,))
    text = "Да, в чате 1 200 сообщений, сходится с выгрузкой."
    print("case 1200 сообщений unvalidated:", fsvc.unvalidated_numbers(text, bindings))
    print("  (bare 4-digit 1200 is treated as year because 'сообщений' unit is not parsed)")

    a2 = _assertion(120, "Килякете", "осадков", "мм")
    b2 = fsvc.build_numeric_contract(
        claim_text="в Килякете выпало 120 мм осадков за сутки",
        numeric_assertions=(a2,))
    t2 = "Подтверждается: за сутки в Килякете выпало 120 мм осадков."
    print("case 120 мм unvalidated:", fsvc.unvalidated_numbers(t2, b2))
    print("  numeric_mentions('120 мм') =", sem.numeric_mentions(t2))

    a3 = _assertion(10, "Компания", "выбросы", "%", period="2024",
                    base="2023", sign="-")
    b3 = fsvc.build_numeric_contract(
        claim_text="Компания снизила выбросы на 10% в 2024 году.",
        numeric_assertions=(a3,))
    for t3 in ("The company cut emissions by 10%.",
               "Компания снизила выбросы на 10% в 2024 году."):
        print("case paraphrase/own-period", repr(t3), "unvalidated:",
              fsvc.unvalidated_numbers(t3, b3))

    from services import chat_statistics as cs
    metric = cs.MetricResult(
        metric_id="cs:deadbeef1234", status=cs.STATUS_OK, value=42,
        unit="messages", query_spec_hash="h", human_label="сообщений: 42",
        scope={"chat_id": -1}, coverage=cs.COVERAGE_KNOWN_COMPLETE,
        time_bounds={}, data_as_of=1760900000, watermark={})
    mb = fsvc.build_numeric_contract(metric_results=(metric,))
    for t4 in ("42 сообщения", "42 доллара", "42 километра", "42% акций"):
        print("measurement unit case", repr(t4), "unvalidated:",
              fsvc.unvalidated_numbers(t4, mb))


def defect_critique_setting_verified_blocks():
    print("== critique setting OFF ignores verified_blocks ==")
    heading = "Критический разнос"
    writer = "Тезис не подтверждается.\n\n" + heading + ": автор нафантазировал срок."
    verdict = orch.CheckedVerdict(
        verdict_text=writer, route="envelope_temporal",
        factual_verdict="refuted",
        evidence=orch.EvidenceMap(
            refs=(orch.EvidenceRef("ev-1", "https://news.example/a", "s"),),
            allowlist=("ev-1",)),
        parts=({"part_id": "c1", "claim_id": "c1", "text": "тезис",
                "factual_verdict": "refuted",
                "evidence_refs": ["ev-1"]},),
        uncertainty={"verified_blocks": [{
            "text": writer, "claim_ids": ["c1"],
            "evidence_ids": ["ev-1"]}]})

    async def main():
        stripped = await orch._apply_critique_section_setting(
            -100777, verdict, resolved=(False, "chat"))
        presentation = orch.build_presentation(stripped)
        markup = fr.render_factcheck(presentation, stripped).text
        return stripped, markup

    stripped, markup = asyncio.run(main())
    print("verdict_text contains heading after OFF:", heading in stripped.verdict_text)
    print("published markup still contains heading:", heading in markup)
    print("visible snippet:", fr.visible_text(markup)[:180])


def defect_provider_status_detail_masking():
    print("== provider/timeout status_detail masked by no_relation assessments ==")
    from services import factcheck_semantics as sem2

    class Agg:
        def __init__(self):
            self.calls = []
        async def search(self, query, max_symbols=None, **kw):
            self.calls.append(query)
            trace = kw.get("trace")
            if "мировые" in str(query).lower():
                if trace is not None:
                    trace["attempts"] = [{"provider": "fake", "outcome": "error",
                                          "reason": "provider_error"}]
                raise sa.AllSearchEnginesFailedException("down", reason="provider_error")
            if trace is not None:
                trace["attempts"] = [{"provider": "fake", "outcome": "ok",
                                      "reason": "ok"}]
            return ("S&P 500 falls 2.1%\nSnippet\nhttps://m.example/sp")

    def rule(cl, doc, part):
        if cl.claim_id == "c1":
            return {"relation": "no_relation", "rationale": "другой тезис"}
        return {"relation": "support", "quote": part["text"],
                "rationale": "совпадает"}

    async def main():
        c1 = sem2.SemanticClaim(
            claim_id="c1", text="Мировые рынки обвалились.",
            numeric_assertions=())
        c2 = sem2.SemanticClaim(
            claim_id="c2", text="Индекс S&P 500 упал на 2,1%.")
        scope = sem2.SemanticScope(
            source_fragments=(), claims=(c1, c2), exclusions=(),
            queries=(
                sem2.ScopeQuery("мировые рынки", "base", True, ("c1",)),
                sem2.ScopeQuery("s&p 500", "base", True, ("c2",))))
        decision = type("D", (), {
            "scope": "web", "claim_items": [],
            "target_ref": None})()
        plan = fsp.build_retrieval_plan(
            decision, claim_text="Мировые рынки обвалились. Индекс S&P 500 упал на 2,1%.",
            semantic_scope=scope)
        limits = fsp.FactcheckLimits(
            budgets_enabled=False, budget_source="test", budget_known=True,
            base_seconds=None, max_seconds=None, refine_calls=None,
            total_queries=None, search_text_chars=None,
            primary_fetches=None, excerpt_chars=None)

        async def assess(*, claims, documents, **kw):
            out = []
            for cl in claims:
                for doc in documents:
                    p = doc.parts[0]
                    res = rule(cl, doc, p)
                    out.append({
                        "claim_id": cl.claim_id, "doc_id": doc.doc_id,
                        "part_id": p["part_id"],
                        "relation": res["relation"],
                        "rationale": res["rationale"],
                        "quote": res.get("quote", ""),
                        "numeric_contract": []})
            return sem2.parse_assessment_payload(
                {"assessments": out, "documents": []},
                claims=claims, documents=documents)

        async def fetch(url, **kw):
            return ("<html><body><p>S&P 500 falls 2.1% on October 30</p>"
                    "</body></html>")

        out = await fsp.run_retrieval(
            plan, aggregator=Agg(), fetch_text=fetch,
            semantic_assessor=assess, limits=limits)
        cov = next(c for c in out.claims if c.claim.claim_id == "c1")
        return cov

    cov = asyncio.run(main())
    print("c1 search_status:", cov.search_status)
    print("c1 status_detail:", cov.status_detail)
    print("c1 gap_note:", cov.gap_note)


if __name__ == "__main__":
    defect_b1_active_writer_numeric_gating()
    defect_critique_setting_verified_blocks()
    defect_provider_status_detail_masking()
