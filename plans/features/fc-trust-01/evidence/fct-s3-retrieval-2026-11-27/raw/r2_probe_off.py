import asyncio, json, dataclasses
from services import factcheck_planner as fsp
from services import search_aggregator as sa
SP = "S&P 500 fell 2.1% on October 30 2026"
class Seq:
    def __init__(self, kinds): self.kinds=list(kinds); self.calls=[]
    async def search_relevant(self, query, max_symbols=None, relevance_terms=None, timeout_budget=None, trace=None):
        self.calls.append(query)
        k = self.kinds.pop(0) if self.kinds else "empty_results"
        raise sa.AllSearchEnginesFailedException("x", reason=k)
U = fsp.ClaimUnit(claim_id="c1", text=SP, metrics=("2.1%",), entities=("S&P",),
                  timeframe="October 2026", units=("percent",))
q = fsp.SearchQuery(text="s&p 500 fell 2.1% october 2026", intent=fsp.INTENT_ENTITY_CHECK, claim_id="c1")
plan = fsp.RetrievalPlan(queries=(q,), needs_web=True, needs_primary_fetch=False, claim_text=SP, claims=(U,), chat_id=-1)
OFF = fsp.FactcheckLimits(budgets_enabled=False, budget_source="default", budget_known=True,
    base_seconds=None, max_seconds=None, refine_calls=None, total_queries=None,
    search_text_chars=None, primary_fetches=None, excerpt_chars=None)
async def main():
    out={}
    for name, kinds in (("off_empty_429", ("empty_results","rate_limit")),
                        ("off_429_empty", ("rate_limit","empty_results")),
                        ("off_pure_empty", ()),
                        ("off_empty_timeout", ("empty_results","timeout"))):
        o = await fsp.run_retrieval(plan, aggregator=Seq(kinds), limits=OFF)
        c = o.claims[0]
        out[name] = {"detail": c.status_detail, "outcome": c.outcome, "stop": o.stop_reason,
                     "attempts": o.queries_attempted, "budget_exhausted": o.budget_exhausted,
                     "sum_stop": o.coverage_summary()["stop_reason"]}
    print(json.dumps(out, ensure_ascii=False, indent=1))
asyncio.run(main())
