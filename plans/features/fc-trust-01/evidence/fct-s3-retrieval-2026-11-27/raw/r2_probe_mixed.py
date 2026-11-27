# -*- coding: utf-8 -*-
import asyncio, json, dataclasses
from services import factcheck_planner as fsp
from services import search_aggregator as sa
SP = "S&P 500 fell 2.1% on October 30 2026"
GOOD = "S&P 500 fell 2.1% on October 30\nmarkets\nhttps://m.example/1"
QUAL = "S&P 500 markets fell hard\ninvestors\nhttps://q.example/1"

class Seq:
    def __init__(self, kinds, default=""):
        self.kinds = list(kinds); self.calls = []; self.default = default
    async def search_relevant(self, query, max_symbols=None, relevance_terms=None, timeout_budget=None, trace=None):
        self.calls.append(query)
        kind = self.kinds.pop(0) if self.kinds else None
        if kind is None:
            if self.default:
                return self.default
            raise sa.AllSearchEnginesFailedException("x", reason="empty_results")
        raise sa.AllSearchEnginesFailedException("x", reason=kind)

def unit(t, cid="c1", **kw): return fsp.ClaimUnit(claim_id=cid, text=t, **kw)
U = unit(SP, metrics=("2.1%",), entities=("S&P",), timeframe="October 2026", units=("percent",))

def plan(*units):
    qs = tuple(fsp.SearchQuery(text=" ".join(fsp._claim_terms(u.text, limit=6)),
                               intent=fsp.INTENT_ENTITY_CHECK, claim_id=u.claim_id)
               for u in units)
    return fsp.RetrievalPlan(queries=qs, needs_web=True, needs_primary_fetch=False,
                             claim_text=" ".join(u.text for u in units),
                             claims=tuple(units), chat_id=-1)

def brief(o, i=0):
    c = o.claims[i]
    return {"detail": c.status_detail, "outcome": c.outcome, "reason": c.reason_code,
            "search_status": c.search_status, "stop": o.stop_reason,
            "attempts": o.queries_attempted, "evidence": len(c.evidence),
            "gap": c.gap_note, "budget_flag": c.budget_exhausted}

async def main():
    out = {}
    lim = lambda **kw: fsp.FactcheckLimits(budgets_enabled=True, **kw)
    cases = {
      "empty_429": ("empty_results", "rate_limit"),
      "429_empty": ("rate_limit", "empty_results"),
      "empty_timeout": ("empty_results", "timeout"),
      "timeout_empty": ("timeout", "empty_results"),
      "provider_error_empty": ("provider_error", "empty_results"),
      "irrelevant_429": ("irrelevant_results", "rate_limit"),
      "429_timeout": ("rate_limit", "timeout"),
      "timeout_429": ("timeout", "rate_limit"),
    }
    for name, kinds in cases.items():
        o = await fsp.run_retrieval(plan(U), aggregator=Seq(kinds), limits=lim())
        out[name] = brief(o)
        out[name]["rate_limits"] = o.rate_limits
        out[name]["timeouts"] = o.provider_timeouts

    # pure "no sources": all attempts answered empty
    o = await fsp.run_retrieval(plan(U), aggregator=Seq(()), limits=lim())
    out["pure_empty"] = brief(o)
    # pure irrelevant
    o = await fsp.run_retrieval(plan(U), aggregator=Seq(("irrelevant_results", "irrelevant_results")), limits=lim())
    out["pure_irrelevant"] = brief(o)

    # 5: claim with displayable evidence keeps content status despite a technical refine failure
    agg = Seq(("__ok__",), default=QUAL)
    class Mixed:
        def __init__(self): self.calls=[]
        async def search_relevant(self, query, max_symbols=None, relevance_terms=None, timeout_budget=None, trace=None):
            self.calls.append(query)
            if len(self.calls) == 1:
                return QUAL
            raise sa.AllSearchEnginesFailedException("x", reason="rate_limit")
    o = await fsp.run_retrieval(plan(U), aggregator=Mixed(), limits=lim())
    out["evidence_then_429"] = brief(o)
    out["evidence_then_429"]["roles"] = [e.role for e in o.claims[0].evidence]

    # 6: evidence claim + second claim cut by cap
    c2 = unit("Nasdaq lost 3.4%", cid="c2", metrics=("3.4%",), entities=("Nasdaq",), units=("percent",))
    class Routed:
        def __init__(self): self.calls=[]
        async def search_relevant(self, query, max_symbols=None, relevance_terms=None, timeout_budget=None, trace=None):
            self.calls.append(query)
            if "s&p" in query.lower() or "nasdaq" in query.lower() and "s" in query.lower() and "500" in query.lower():
                return GOOD
            if "500" in query: return GOOD
            raise sa.AllSearchEnginesFailedException("x", reason="empty_results")
    o = await fsp.run_retrieval(plan(U, c2), aggregator=Routed(), limits=lim(total_queries=1))
    out["cap_after_evidence"] = {"claims": [brief(o, 0), brief(o, 1)], "stop": o.stop_reason,
                                 "budget_exhausted": o.budget_exhausted}

    # 7: one provider error among empty answers -> run-level wording
    o = await fsp.run_retrieval(plan(U), aggregator=Seq(("empty_results", "provider_error")), limits=lim())
    out["empty_then_provider_error_run"] = brief(o)

    # 8: budget_hit side effect: empty attempt + refine blocked by cap
    o = await fsp.run_retrieval(plan(U), aggregator=Seq(("empty_results",)), limits=lim(total_queries=1))
    out["empty_then_capped_refine"] = brief(o)

    print(json.dumps(out, ensure_ascii=False, indent=1, default=str))

asyncio.run(main())
