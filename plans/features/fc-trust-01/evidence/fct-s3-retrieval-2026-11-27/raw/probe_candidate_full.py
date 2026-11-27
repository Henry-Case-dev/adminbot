# -*- coding: utf-8 -*-
"""Reviewer independent probes (ASCII-only source; Cyrillic via escapes)."""
import asyncio, json, dataclasses
from services import factcheck_planner as fsp
from services import search_aggregator as sa

CHAT = -1
OUT = {}
SP = "S&P 500 fell 2.1% on October 30 2026"
LIMIT = "\u043b\u0438\u043c\u0438\u0442"          # limit
TIME = "\u043b\u0438\u043c\u0438\u0442\u0443 \u0432\u0440\u0435\u043c\u0435\u043d\u0438"  # limit time

def unit(text, cid="c1", metrics=(), entities=(), timeframe="", units=()):
    return fsp.ClaimUnit(claim_id=cid, text=text, metrics=tuple(metrics),
                         entities=tuple(entities), units=tuple(units),
                         timeframe=timeframe)

def plan(*units):
    qs = tuple(fsp.SearchQuery(text=" ".join(fsp._claim_terms(u.text, limit=6)),
                               intent=fsp.INTENT_ENTITY_CHECK, claim_id=u.claim_id)
               for u in units)
    return fsp.RetrievalPlan(queries=qs, needs_web=True, needs_primary_fetch=False,
                             claim_text=" ".join(u.text for u in units),
                             claims=tuple(units), chat_id=CHAT)

def off_limits(**ov):
    base = fsp.FactcheckLimits(budgets_enabled=False, budget_source="chat",
        budget_known=True, base_seconds=None, max_seconds=None, refine_calls=None,
        total_queries=None, search_text_chars=None, primary_fetches=None,
        excerpt_chars=None)
    return dataclasses.replace(base, **ov)

class Agg:
    def __init__(self, routes=(), default="", fail=(), reason="provider_error",
                 empty=(), sleep=0.0, slow=()):
        self.routes=tuple(routes); self.default=default; self.fail=tuple(fail)
        self.reason=reason; self.empty=tuple(empty); self.sleep=sleep; self.slow=tuple(slow)
        self.calls=[]
    async def search_relevant(self, query, max_symbols=None, relevance_terms=None,
                              timeout_budget=None, trace=None):
        self.calls.append(query); low=query.lower()
        if any(n in low for n in self.slow):
            await asyncio.sleep(self.sleep)
        if any(n in low for n in self.fail):
            raise sa.AllSearchEnginesFailedException("x", reason=self.reason)
        if any(n in low for n in self.empty):
            raise sa.AllSearchEnginesFailedException("x", reason="empty_results")
        for n, b in self.routes:
            if n in low: return b
        if not self.default:
            raise sa.AllSearchEnginesFailedException("x", reason="empty_results")
        return self.default

async def main():
    # A: provider dates
    packs = {
      "no_date": "Title\ntext without date\nhttps://e/1",
      "bad_value": "Title\ntext\n\u0434\u0430\u0442\u0430 \u043f\u0443\u0431\u043b\u0438\u043a\u0430\u0446\u0438\u0438: someday\nhttps://e/2",
      "rfc2822": "Title\ntext\n\u0434\u0430\u0442\u0430 \u043f\u0443\u0431\u043b\u0438\u043a\u0430\u0446\u0438\u0438: Tue, 11 Mar 2025 17:00:00 GMT\nhttps://e/3",
      "year_in_title": "Report for 2019\ntext\nhttps://e/4",
      "tz_shift": "Title\ntext\n\u0434\u0430\u0442\u0430 \u043f\u0443\u0431\u043b\u0438\u043a\u0430\u0446\u0438\u0438: 2019-07-01T02:30:00+05:00\nhttps://e/5",
      "date_first": "\u0434\u0430\u0442\u0430 \u043f\u0443\u0431\u043b\u0438\u043a\u0430\u0446\u0438\u0438: 2025-03-11\nTitle\ntext\nhttps://e/6",
    }
    ad = {}
    for k, pack in packs.items():
        c = fsp.search_candidates(pack)
        ad[k] = [{"pub": x.published_at, "src": x.published_at_source,
                  "status": x.date_status, "support": x.support,
                  "block": x.block_text()} for x in c]
    OUT["A_dates"] = ad

    U = unit(SP, metrics=("2.1%",), entities=("S&P",), timeframe="October 2026", units=("percent",))
    u_e = dataclasses.replace(U, event_at=1793145600)
    stale_pack = ("S&P 500 fell 2.1% on October 30\nmarkets\n"
                  "\u0434\u0430\u0442\u0430 \u043f\u0443\u0431\u043b\u0438\u043a\u0430\u0446\u0438\u0438: 2019-07-01\nhttps://old.example/1")
    fresh_pack = ("S&P 500 fell 2.1% on October 30\nmarkets\n"
                  "\u0434\u0430\u0442\u0430 \u043f\u0443\u0431\u043b\u0438\u043a\u0430\u0446\u0438\u0438: 2026-10-31\nhttps://new.example/2")
    o_stale = await fsp.run_retrieval(plan(u_e), aggregator=Agg(default=stale_pack), limits=off_limits())
    o_fresh = await fsp.run_retrieval(plan(u_e), aggregator=Agg(default=fresh_pack), limits=off_limits())
    OUT["A2_stale"] = {
        "stale": {"dropped": o_stale.stale_sources_dropped, "refs": o_stale.refs_collected,
                  "evidence": len(o_stale.claims[0].evidence),
                  "text_has_old": "old.example" in o_stale.search_text},
        "fresh": {"dropped": o_fresh.stale_sources_dropped, "refs": o_fresh.refs_collected,
                  "role": [e.role for e in o_fresh.claims[0].evidence],
                  "pub": [e.published_at for e in o_fresh.claims[0].evidence],
                  "pub_src": [e.published_at_source for e in o_fresh.claims[0].evidence],
                  "date_status": [e.date_status for e in o_fresh.claims[0].evidence]}}

    # B: typed projection
    off = "Gold rallies\nInvestors buy gold\nhttps://metals.example/gold"
    good = "S&P 500 fell 2.1% on October 30\nmarkets\nhttps://m.example/1"
    no_url = "S&P 500 fell 2.1% on October 30\nsnippet without link"
    o = await fsp.run_retrieval(plan(U), aggregator=Agg(default="\n\n".join((off, no_url, good))), limits=off_limits())
    OUT["B_projection"] = {
        "header_prefix": o.search_text.startswith(fsp._CANDIDATE_CONTEXT_HEADER),
        "off_url_in_text": "metals.example" in o.search_text,
        "good_url_in_text": "m.example/1" in o.search_text,
        "no_url_snippet_in_text": "snippet without link" in o.search_text,
        "refs": [r.url for r in (o.evidence_map.refs if o.evidence_map else ())],
        "citation_ids": list(o.claims[0].citation_ids),
        "evidence_urls": [e.url for e in o.claims[0].evidence],
        "off_topic_dropped": o.off_topic_sources_dropped,
        "summary": o.coverage_summary()}

    # C: codes
    cases = {}
    o = await fsp.run_retrieval(plan(U), aggregator=Agg(fail=("nasdaq", "s&p"), reason="rate_limit"), limits=off_limits())
    cases["429"] = {"detail": o.claims[0].status_detail, "search_status": o.claims[0].search_status,
                    "reason": o.claims[0].reason_code, "outcome": o.claims[0].outcome,
                    "stop": o.stop_reason, "rate_limits": o.rate_limits,
                    "gap": o.claims[0].gap_note,
                    "summary_rate_limits": o.coverage_summary()["rate_limits"]}
    o = await fsp.run_retrieval(plan(U), aggregator=Agg(fail=("s&p",), reason="timeout"), limits=off_limits())
    cases["timeout"] = {"detail": o.claims[0].status_detail, "stop": o.stop_reason,
                        "reason": o.claims[0].reason_code, "gap": o.claims[0].gap_note}
    o = await fsp.run_retrieval(plan(U), aggregator=Agg(empty=("s&p",)), limits=off_limits())
    cases["empty"] = {"detail": o.claims[0].status_detail, "stop": o.stop_reason,
                      "reason": o.claims[0].reason_code, "gap": o.claims[0].gap_note}
    o = await fsp.run_retrieval(plan(U), aggregator=Agg(fail=("s&p",)), limits=off_limits())
    cases["provider_error"] = {"detail": o.claims[0].status_detail, "stop": o.stop_reason,
                               "reason": o.claims[0].reason_code}
    two = (U, unit("Nasdaq lost 3.4%", cid="c2", metrics=("3.4%",), entities=("Nasdaq",), units=("percent",)))
    o = await fsp.run_retrieval(plan(*two), aggregator=Agg(routes=(("s&p", good),)),
                                limits=fsp.FactcheckLimits(budgets_enabled=True, total_queries=1))
    cases["limit_1of2"] = [{"cid": c.claim.claim_id, "detail": c.status_detail,
                            "attempts": c.queries_count, "outcome": c.outcome,
                            "budget": c.budget_exhausted, "gap": c.gap_note} for c in o.claims]
    c2 = unit("Nasdaq lost 3.4%", cid="c2", metrics=("3.4%",), entities=("Nasdaq",), units=("percent",))
    partial_plan = fsp.RetrievalPlan(
        queries=(fsp.SearchQuery(text="s&p index fell", intent=fsp.INTENT_ENTITY_CHECK, claim_id="c1"),),
        needs_web=True, needs_primary_fetch=False,
        claim_text=SP + "Nasdaq lost 3.4%", claims=(U, c2), chat_id=CHAT)
    o = await fsp.run_retrieval(partial_plan, aggregator=Agg(default=good), limits=off_limits())
    cases["claim_without_plan_query"] = [{"cid": c.claim.claim_id, "detail": c.status_detail,
                                          "attempts": c.queries_count, "outcome": c.outcome,
                                          "search_status": c.search_status, "gap": c.gap_note}
                                         for c in o.claims]
    cases["claim_without_plan_query_stop"] = o.stop_reason
    no_q_plan = fsp.RetrievalPlan(queries=(), needs_web=True, needs_primary_fetch=False,
                                  claim_text=SP, claims=(U,), chat_id=CHAT)
    o2 = await fsp.run_retrieval(no_q_plan, aggregator=Agg(default=good), limits=off_limits())
    cases["plan_without_queries"] = {"claims": len(o2.claims), "stop": o2.stop_reason}
    # mixed: 429 on base pass, empty on refine pass
    o = await fsp.run_retrieval(plan(U), aggregator=Agg(fail=("s&p",), reason="rate_limit"),
                                limits=fsp.FactcheckLimits(budgets_enabled=True))
    cases["429_with_refine"] = {"detail": o.claims[0].status_detail, "stop": o.stop_reason,
                                "attempts": o.queries_attempted}
    OUT["C_codes"] = cases

    # E: query composition
    terms = ["verylongtoken%d" % i for i in range(60)]
    q = fsp._make_query(terms, fsp.INTENT_NUMERIC, tail="658 billion 30 October 2026")
    q2 = fsp._make_query(["a"*400], fsp.INTENT_NUMERIC)
    q3 = fsp._make_query(["alpha"], fsp.INTENT_ENTITY_CHECK, tail="2026")
    OUT["E_query"] = {"long_len": len(q.text),
                      "keeps_tail": "658 billion 30 October 2026" in q.text,
                      "mid_word_cut": q.text.endswith("verylongtoken5"),
                      "max_chars": fsp._QUERY_MAX_CHARS,
                      "single_giant_token": None if q2 is None else {"len": len(q2.text), "text": q2.text},
                      "short": q3.text}

    # G: displayable role basis never empty
    docs = ["S&P 500 fell 2.1% on October 30", "markets sold off", "2.1% drop",
            "S&P", "October 2026", "the index S&P 500 dropped",
            "stocks fell 2.1% in October 2026", "shares rose 2.1%"]
    claims = [SP, "World markets crashed in October 2026.",
              "Alphabet lost 658 billion in value.", "Gold rose to 4200 dollars."]
    bad = []
    for ct in claims:
        cu = fsp._pseudo_claim(ct)
        for d in docs:
            ref = fsp.EvidenceRef(evidence_id="", url="https://x/1", support=d, source_kind="secondary")
            rel = fsp._relevance_for(ref, cu)
            if rel.role in sa.DISPLAYABLE_EVIDENCE_ROLES and not rel.basis:
                bad.append({"claim": ct, "doc": d, "role": rel.role})
    OUT["G_basis_empty_displayable"] = bad

    # H: evidence purity
    o = await fsp.run_retrieval(plan(U), aggregator=Agg(default="\n\n".join((off, good))), limits=off_limits())
    OUT["H_evidence_purity"] = {"evidence": [[e.url, e.role, list(e.basis)] for e in o.claims[0].evidence],
                                "displayable": [e.url for e in o.claims[0].displayable_evidence],
                                "map_refs": [r.url for r in o.evidence_map.refs] if o.evidence_map else None,
                                "citation_ids": list(o.claims[0].citation_ids),
                                "gold_in_text": "gold" in o.search_text}

    # I: material_role axis
    ATT = "\u043f\u043e \u0434\u0430\u043d\u043d\u044b\u043c \u0430\u0433\u0435\u043d\u0442\u0441\u0442\u0432\u0430"  # "according to the agency"
    SUM = "\u0441\u0432\u043e\u0434\u043a\u0430"  # summary/digest
    OUT["I_material_role"] = {
        "gov_attrib": fsp._material_role("https://minfin.gov.ru/n/1", "Ministry " + ATT, "primary"),
        "gov_summary": fsp._material_role("https://minfin.gov.ru/n/1", "Daily " + SUM, "primary"),
        "gov_plain": fsp._material_role("https://minfin.gov.ru/n/1", "The ministry approved the budget.", "primary"),
        "secondary_plain": fsp._material_role("https://news.example/1", "An event happened.", "secondary"),
        "research_plain": fsp._material_role("https://pubmed.ncbi.nlm.nih.gov/1", "A study.", "research")}

    # J: classify_source_kind for gov
    OUT["J_source_kind"] = {u: sa.classify_source_kind(u) for u in (
        "https://minfin.gov.ru/n/1", "https://www.cdc.gov/x", "https://news.example/1",
        "https://pubmed.ncbi.nlm.nih.gov/1")}

    print(json.dumps(OUT, ensure_ascii=False, indent=1, default=str))

asyncio.run(main())
