import asyncio
from services import factcheck_planner as fsp
from services.search_aggregator import classify_publication_kind, classify_source_kind
CLAIM='Индекс S&P 500 упал на 2,1% 30 октября 2026 года.'
def plan(needs_fetch):
    unit=fsp.ClaimUnit(claim_id='c1',text=CLAIM,metrics=('2,1%',),entities=('S&P',),timeframe='30 октября 2026',units=('percent',))
    q=fsp.SearchQuery(text='s&p 500 индекс',intent=fsp.INTENT_ENTITY_CHECK,claim_id='c1')
    return fsp.RetrievalPlan(queries=(q,),needs_web=True,needs_primary_fetch=needs_fetch,claim_text=CLAIM,claims=(unit,),chat_id=-100)
class Agg:
    def __init__(self,t): self.text=t
    async def search(self,q,m): return self.text
    async def search_relevant(self,q,m,**kw): return self.text
async def page(url,max_bytes=None,timeout=None):
    return '<html><body><p>S&P 500 falls 2.1% on October 30, as investors sold risk assets into the close.</p></body></html>'
def run(url, need=False):
    text='S&P 500 falls 2.1% on October 30\nUS stocks slid\n'+url
    out=asyncio.run(fsp.run_retrieval(plan(need),aggregator=Agg(text),fetch_text=page if need else None,limits=fsp.FactcheckLimits(budgets_enabled=False,primary_fetches=None)))
    cov=out.claims[0]
    return cov
urls=['https://www.eurekalert.org/news-releases/123',
      'https://www.sec.gov/newsroom/press-release-2026-1',
      'https://www.politico.com/news/2024/01/15/markets-fall',
      'https://www.politico.com/story/2024/01/15/markets-fall']
for u in urls:
    for need in (False,True):
        cov=run(u,need); ev=cov.evidence[0]
        print(('OPEN ' if need else 'SNIP '), u.split('/')[2], u.split('/')[3],
              '| kind=',ev.publication_kind,'| role=',ev.role,'| strength=',ev.strength,
              '| opened=',ev.opened,'| outcome=',cov.outcome,'| note=',('yes' if 'пресс-релиз' in (ev.note or '') else 'no'))
print('CLASSIFY:', [(u.split('/')[2]+'/'+u.split('/')[3], classify_publication_kind(u)) for u in urls])