import asyncio
from services import factcheck_planner as fsp
from services.factcheck_suitability import CHECKABLE_FACTUAL_CLAIM, DECISION_CHECKABLE, ClaimItem, SuitabilityDecision
CLAIM = 'Индекс S&P 500 упал на 2,1% 30 октября 2026 года.'
def plan():
    unit = fsp.ClaimUnit(claim_id='c1', text=CLAIM, metrics=('2,1%',), entities=('S&P',), timeframe='30 октября 2026', units=('percent',))
    q = fsp.SearchQuery(text='s&p 500 индекс', intent=fsp.INTENT_ENTITY_CHECK, claim_id='c1')
    return fsp.RetrievalPlan(queries=(q,), needs_web=True, needs_primary_fetch=False, claim_text=CLAIM, claims=(unit,), chat_id=-100)
class Agg:
    def __init__(self,text): self.text=text
    async def search(self,q,m): return self.text
    async def search_relevant(self,q,m,**kw): return self.text
def run(text):
    return asyncio.run(fsp.run_retrieval(plan(), aggregator=Agg(text), fetch_text=None, limits=fsp.FactcheckLimits(budgets_enabled=False, primary_fetches=None)))
for url in ['https://www.eurokalert.org/news-releases/123'.replace('eurokalert','eurekalert'),
            'https://www.politico.com/news/2024/01/15/markets-fall',
            'https://www.politico.com/story/2024/01/15/markets-fall']:
    text='S&P 500 falls 2.1% on October 30\nUS stocks slid\n'+url
    cov=run(text).claims[0]; ev=cov.evidence[0]
    print(url)
    print('  kind=',ev.publication_kind,'| role=',ev.role,'| strength=',ev.strength,'| outcome=',cov.outcome,'| note=',ev.note)