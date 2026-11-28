import asyncio
from services import factcheck_planner as fsp
CLAIM = 'Индекс S&P 500 упал на 2,1% 30 октября 2026 года.'
def plan():
    unit = fsp.ClaimUnit(claim_id='c1', text=CLAIM, metrics=('2,1%',), entities=('S&P',), timeframe='30 октября 2026', units=('percent',))
    q = fsp.SearchQuery(text='s&p 500 индекс', intent=fsp.INTENT_ENTITY_CHECK, claim_id='c1')
    return fsp.RetrievalPlan(queries=(q,), needs_web=True, needs_primary_fetch=True, claim_text=CLAIM, claims=(unit,), chat_id=-100)
class Agg:
    def __init__(self,text): self.text=text
    async def search(self,q,m): return self.text
    async def search_relevant(self,q,m,**kw): return self.text
async def page(url, max_bytes=None, timeout=None):
    return '<html><body><p>S&P 500 falls 2.1% on October 30, as investors sold risk assets into the close.</p></body></html>'
for url in ['https://www.eurekalert.org/news-releases/123', 'https://www.politico.com/news/2024/01/15/markets-fall']:
    text='S&P 500 falls 2.1% on October 30\nUS stocks slid\n'+url
    out=asyncio.run(fsp.run_retrieval(plan(), aggregator=Agg(text), fetch_text=page, limits=fsp.FactcheckLimits(budgets_enabled=False, primary_fetches=None)))
    cov=out.claims[0]
    for ev in cov.evidence:
        print(url, '| kind=',ev.publication_kind,'| opened=',ev.opened,'| role=',ev.role,'| strength=',ev.strength,'| snippet_only=',ev.snippet_only)