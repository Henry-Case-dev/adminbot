from services import factcheck_orchestrator as orch
from services import factcheck_planner as fsp
from services import temporal_factcheck as tf

def claim(text, cid, outcome, detail, role='supports'):
    c=fsp.ClaimUnit(claim_id=cid,text=text)
    ev=fsp.ClaimEvidence(claim_id=cid,evidence_id='ev-'+cid,url='https://e.org',role=role,strength='direct',opened=True,basis=('entity',),snippet_only=False)
    return fsp.ClaimCoverage(claim=c,search_status='source_read',status_detail=detail,outcome=outcome,reason_code='',gap_note='',evidence=(ev,),citation_ids=('ev-'+cid,))

r=fsp.RetrievalOutcome(evidence_map=None,search_text='',queries_attempted=1,queries_used=0,refs_collected=0,fetch_errors=0,budget_exhausted=False)
print('A tech+unknown-detail:', orch.derive_execution_state(retrieval=r, claims=(claim('t1','c1',fsp.CLAIM_OUTCOME_TECHNICAL,'search_not_started'),)))
print('B insufficient+search_not_started:', orch.derive_execution_state(retrieval=r, claims=(claim('t2','c2',fsp.CLAIM_OUTCOME_INSUFFICIENT,'search_not_started'),)))
print('C no_progress stop:', orch.derive_execution_state(retrieval=fsp.RetrievalOutcome(evidence_map=None,search_text='',queries_attempted=0,queries_used=0,refs_collected=0,fetch_errors=0,budget_exhausted=False,stop_reason='no_progress')))
print('D real technical:', orch.derive_execution_state(retrieval=r, claims=(claim('t3','c3',fsp.CLAIM_OUTCOME_TECHNICAL,'rate_limit'), claim('t4','c4',fsp.CLAIM_OUTCOME_CONFIRMED,''))))