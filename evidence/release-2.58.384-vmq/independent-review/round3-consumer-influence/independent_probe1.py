import asyncio, json, sys, time, tempfile
from pathlib import Path
ROOT = Path('/scratch/worktrees/b09e23f3a1543f6e/vmq-onto-01-3689dd92710d-e899d6c5')
sys.path.insert(0, str(ROOT))
from services import mca_events, mca_exploration as mx, mca_random_source as mrs
from services import nostalgia_worker as nw
from services.database import DatabaseService

class Src:
    def __init__(self, value=0.99, index=1, source='quantum', provider='lfdr', deferred=False, reason=None):
        self.value=value; self.index=index; self.source=source; self.provider=provider
        self.deferred=deferred; self.reason=reason; self.calls=[]
    async def draw_probability(self, **kw):
        self.calls.append(('prob', kw))
        if self.deferred:
            return mrs.DrawResult(value=None, deferred=True, reason=self.reason or 'provider_unavailable', source=self.source, selected_source=self.source)
        return mrs.DrawResult(value=self.value, source=self.source, selected_source='quantum', provider_id=self.provider, provider=self.provider, draw_id='p1')
    async def draw_index(self, n, **kw):
        self.calls.append(('idx', kw))
        if self.deferred:
            return mrs.DrawResult(index=None, deferred=True, reason=self.reason or 'provider_unavailable', source=self.source, selected_source=self.source)
        return mrs.DrawResult(index=min(max(0,self.index),max(0,n-1)), source=self.source, selected_source='quantum', provider_id=self.provider, provider=self.provider, draw_id='i1')
    async def choose(self, primary, alternatives, **kw):
        return await mrs.ExplorationPolicy(self).choose(primary, alternatives, **kw)

async def fresh(name):
    db=DatabaseService(f'/tmp/opencode/r3-{name}.db'); await db.initialize(); return db

async def events(db):
    await mca_events.flush_events(db)
    cur=await db.db.execute("SELECT event_name,outcome,reason_code,stage,chat_id,entity_ids FROM mca_events ORDER BY id")
    out=[]
    for r in await cur.fetchall():
        d=dict(r)
        try:
            v=json.loads(d.get('entity_ids') or '{}')
            d['entity']=v if isinstance(v,dict) else {}
        except Exception: d['entity']={}
        out.append(d)
    return out

async def i02_full():
    results=[]
    for label, u in [('draw0',0.1),('draw1',0.6)]:
        db=await fresh('i02-'+label)
        mca_events.reset_pending()
        src=Src(value=u)
        old_get, old_allowed = mx.get_source, mx.exploration_allowed
        mx.get_source=lambda db=None, s=src: s
        async def allowed(*a, **k): return True, None
        mx.exploration_allowed=allowed
        eps=[]
        for i in range(4):
            eps.append({'year':2020+i,'topical':False,'start_ts':100+i*1000,'end_ts':200+i*1000,
                        'year_start_ts':100+i*1000,'year_end_ts':200+i*1000,
                        'rows':[{'message_key':f'm{i}','timestamp':150+i*1000,'text':f'msg{i}','user_id':1}],
                        'weight_score':1.0+i,'memory_ref':f'episode:ep-{i}','relevance':0.5+i*0.1,
                        'usage_stale':False,'messages':1,'message_keys':[f'm{i}']})
        w=nw.NostalgiaWorker(db, memory=None, store=None, llm=None, bot=None, bot_id=1)
        async def told(*a, **k): return []
        async def recent(*a, **k): return ([],[])
        async def sem(*a, **k): return ([dict(e) for e in eps], len(eps), None)
        async def them(*a, **k): return ([], None)
        async def cal(*a, **k): return []
        async def golden(*a, **k): return []
        async def names(*a, **k): return {}
        w._told_identities=told; w._recent_context=recent; w._semantic_episodes=sem
        w._thematic_episodes=them; w._calendar_episodes=cal; w._golden_rows=golden
        w._display_names=names
        w._episode_lines=lambda ep, names, tz: [f"ep:{ep.get('memory_ref')} year:{ep.get('year')}"]
        cand, info = await w._pick_candidate(-40, int(time.time()))
        ev=await events(db)
        inf=[e for e in ev if e['entity'].get('purpose')=='memory_recall']
        results.append({
            'label':label,'u':u,
            'shown_refs':[e.get('memory_ref') for e in (cand or {}).get('episodes',[])],
            'year_lines':(cand or {}).get('year_lines'),
            'text':(cand or {}).get('text'),
            'info_direction': {k:info.get('direction',{}).get(k) for k in ('index','chosen_focus_ref','baseline_focus_ref','selection_changed','decision_delivered','operation_id')},
            'events':[{ 'stage':e['entity'].get('influence_stage'),'chosen':e['entity'].get('chosen_focus_ref'),'baseline':e['entity'].get('baseline_focus_ref'),'selection_changed':e['entity'].get('selection_changed'),'decision_delivered':e['entity'].get('decision_delivered')} for e in inf],
        })
        mx.get_source, mx.exploration_allowed = old_get, old_allowed
        await db.close(); mca_events.reset_pending()
    return results

async def i02_deferred():
    db=await fresh('i02-def')
    mca_events.reset_pending()
    src=Src(deferred=True, reason='provider_unavailable')
    old_get, old_allowed = mx.get_source, mx.exploration_allowed
    mx.get_source=lambda db=None: src
    async def allowed(*a,**k): return True,None
    mx.exploration_allowed=allowed
    w=nw.NostalgiaWorker(db, memory=None, store=None, llm=None, bot=None, bot_id=1)
    ordered=[{'year':2020+i,'topical':False,'start_ts':100+i,'end_ts':200+i,'weight_score':1.0+i,'memory_ref':f'episode:ep-{i}'} for i in range(3)]
    info={}
    idx=await w._direction_pick(-41, ordered, info)
    ev=await events(db)
    out={'index':idx,'direction':info.get('direction'),'events':[{'stage':e['entity'].get('influence_stage'),'chosen':e['entity'].get('chosen_focus_ref'),'baseline':e['entity'].get('baseline_focus_ref'),'selection_changed':e['entity'].get('selection_changed'),'decision_delivered':e['entity'].get('decision_delivered'),'outcome':e.get('outcome'),'reason':e.get('reason_code'),'fallback':e['entity'].get('fallback_reason')} for e in ev if e['entity'].get('purpose')=='memory_recall']}
    mx.get_source, mx.exploration_allowed = old_get, old_allowed
    await db.close(); mca_events.reset_pending()
    return out

async def i05_primary_no_explore():
    from services import direct_chat_service as dcs, mca_intents as mi
    db=await fresh('i05-prim')
    mca_events.reset_pending()
    src=Src(value=0.99)  # probability miss -> primary
    old_get=mx.get_source
    mx.get_source=lambda db=None: src
    class Bot:
        id=42; sent=[]
        async def send_message(self, chat_id, text, **kw):
            self.sent.append((chat_id,text)); return type('M',(),{'message_id':1})()
    alt=dcs.DecisionCandidate(candidate_id='alt', action='reply', reason_code='default', source='intent', admissible=True)
    prim=dcs.DecisionCandidate(candidate_id='prim', action='reply', reason_code='default', source='intent', priority=9, admissible=True)
    bot=Bot()
    res=await dcs.handle_initiative(bot=bot, chat_id=-50, situation=mi.InitiativeSituation(trigger_kind='intent_due', chat_id=-50), candidates=[alt,prim], prepared_text='hello', db=db, correlation_id='prim-run')
    ev=await events(db)
    mine=[e for e in ev if e['entity'].get('operation_id')=='prim-run']
    out={'result_status':res.get('status'),'events':[{'event_name':e['event_name'],'stage':e['entity'].get('influence_stage'),'chosen':e['entity'].get('chosen_focus_ref'),'baseline':e['entity'].get('baseline_focus_ref'),'selection_changed':e['entity'].get('selection_changed'),'decision_delivered':e['entity'].get('decision_delivered'),'published':e['entity'].get('published_or_persisted'),'actual_source':e['entity'].get('actual_source')} for e in mine], 'sent':len(bot.sent)}
    mx.get_source=old_get; await db.close(); mca_events.reset_pending()
    return out

async def i06_manual_scope():
    from services import meme_initiative as meme
    from datetime import datetime, timezone
    db=await fresh('i06-man')
    class S:
        calls=0
        async def draw_probability(self, **kw):
            self.calls+=1
            return mrs.DrawResult(value=0.9, source='quantum', selected_source='quantum', provider_id='lfdr', provider='lfdr', draw_id='x')
    seen={}
    async def summ(cid, rows, sysp): seen['first']=rows[0]['text']; seen['n']=len(rows); return 'summary'
    async def joke(cid, summary, instr): return 'joke'
    class P:
        async def __call__(self, prompt, chat_id, job_id): return type('R',(),{'ok':True,'called':True,'reason':'','content':b'png'})()
    class Snd:
        async def __call__(self, chat_id, content, prompt): return type('M',(),{'message_id':1})()
    async def gate(cid): return True,'ok'
    from services.meme_initiative import SqliteQuotaLedger
    led=SqliteQuotaLedger('/tmp/opencode/r3-meme.db'); led.apply_schema()
    st=meme.MemeSettings(enabled=True, window_messages=8, daily_limit=3, cooldown_seconds=0, min_messages=1, trigger_probability=1.0)
    rows=[{'chat_id':-60,'id':1,'text':'a'},{'chat_id':-60,'id':2,'text':'b'},{'chat_id':-60,'id':3,'text':'c'}]
    src=S(); mca_events.reset_pending()
    res=await meme.consider_chat(db,-60,settings=st,ledger=led,now=datetime(2026,11,3,12,0,tzinfo=timezone.utc),tz_name='UTC',tz_source='utc_fallback',initiative_enabled=lambda: True,image_status={'available':True,'reason':'ok','health':'healthy','configured':True,'module_enabled':True},random_source=src,messages=rows,summarizer=summ,joke_generator=joke,image_provider=P(),publish_gate=gate,sender=Snd(),model_chars=200,manual=True,job_id='man-1')
    ev=await events(db)
    out={'manual':True,'result_reason':res.reason,'published':res.published,'summary_first':seen.get('first'),'source_calls':src.calls,'influence_events':[{'stage':e['entity'].get('influence_stage'),'selection_changed':e['entity'].get('selection_changed'),'chosen':e['entity'].get('chosen_focus_ref')} for e in ev if e['entity'].get('purpose')=='meme_trigger']}
    await db.close(); mca_events.reset_pending()
    return out

async def main():
    import os
    out={}
    for k, coro in [('i02_full_pick_candidate_same_pool', i02_full()), ('i02_deferred', i02_deferred()), ('i05_probability_miss_primary', i05_primary_no_explore()), ('i06_manual', i06_manual_scope())]:
        try:
            out[k]=await coro
        except Exception as e:
            out[k]={'ERROR':repr(e)}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.stdout.flush()
    os._exit(0)

asyncio.run(main())
