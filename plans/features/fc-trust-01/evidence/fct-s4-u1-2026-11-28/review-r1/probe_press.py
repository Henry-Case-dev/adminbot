from services import factcheck_planner as fsp
from services.factcheck_orchestrator import EvidenceRef
from services.search_aggregator import (classify_publication_kind, classify_source_kind,
    PUBLICATION_NON_DIRECT_KINDS, EVIDENCE_ROLE_QUALIFIES, EVIDENCE_ROLE_SUPPORTS, EVIDENCE_ROLE_CONTRADICTS)
claim = fsp.ClaimUnit(claim_id='c1', text='Индекс S&P 500 упал на 2,1%.')
for support in ['S&P 500 упал на 2,1% в понедельник, данные индекса.',
                'Индекс S&P 500 упал на 2,1% в понедельник.']:
    for url in ['https://www.politico.com/news/2024/01/15/markets-fall',
                'https://www.politico.com/story/2024/01/15/markets-fall']:
        ref = EvidenceRef(evidence_id='ev-1', url=url, support=support, source_kind=classify_source_kind(url))
        rel = fsp._relevance_for(ref, claim)
        kind,_b = classify_publication_kind(url)
        non_direct = bool(kind in PUBLICATION_NON_DIRECT_KINDS and rel.role in (EVIDENCE_ROLE_SUPPORTS, EVIDENCE_ROLE_CONTRADICTS) and (kind=='interpretation' or str(getattr(ref,'source_kind',''))!='primary'))
        print(repr(support[:30]), url.split('/')[2], url.split('/')[3], '| kind=',kind,'| role=',rel.role,'| basis=',rel.basis,'| non_direct=',non_direct)