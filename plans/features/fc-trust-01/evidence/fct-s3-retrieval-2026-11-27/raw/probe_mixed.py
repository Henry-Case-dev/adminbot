import asyncio, json
from services import factcheck_planner as fsp
from services import search_aggregator as sa
SP = "S&P 500 fell 2.1% on October 30 2026"
class Agg:
    def __init__(self, plan_kinds): self.calls=[]; self.kinds=list(plan_kinds)
    async def search_relevant(self, query, max_symbols=None, relevance_terms=None, timeout_budget=None, trace=None):
        self.calls.append(query)
        kind = self.kinds.pop(0) if self.kinds else "empty_results"
        raise sa.AllSearchEnginesFailedException("x", reason=kind)
def unit(t, cid="c1", **kw): return fsp.ClaimUnit(claim_id=cid, text=t, **kw)
U = unit(SP, metrics=("2.1%",), entities=("S&P",), timeframe="October 2026", units=("percent",))
q = fsp.SearchQuery(text="s&p 500 fell 2.1% october 2026", intent=fsp.INTENT_ENTITY_CHECK, claim_id="c1")
plan = fsp.RetrievalPlan(queries=(q,), needs_web=True, needs_primary_fetch=False, claim_text=SP, claims=(U,), chat_id=-1)
async def main():
    out = {}
    for label, kinds in (("empty_then_429", ("empty_results", "rate_limit")),
                         ("429_then_empty", ("rate_limit", "empty_results")),
                         ("provider_error_then_empty", ("provider_error", "empty_results")),
                         ("empty_then_timeout", ("empty_results", "timeout"))):
        o = await fsp.run_retrieval(plan, aggregator=Agg(kinds), limits=fsp.FactcheckLimits(budgets_enabled=True))
        c = o.claims[0]
        out[label] = {"detail": c.status_detail, "outcome": c.outcome, "reason": c.reason_code,
                      "search_status": c.search_status, "stop": o.stop_reason,
                      "gap": c.gap_note, "attempts": o.queries_attempted}
    print(json.dumps(out, ensure_ascii=False, indent=1))
asyncio.run(main())
