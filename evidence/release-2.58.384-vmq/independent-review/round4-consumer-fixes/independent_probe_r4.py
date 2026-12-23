import asyncio, json, sys, time, hashlib, os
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
    for suf in ('',):
        try: os.remove(f'/tmp/opencode/r4-{name}.db')
        except FileNotFoundError: pass
    db=DatabaseService(f'/tmp/opencode/r4-{name}.db'); await db.initialize(); return db

async def events(db, chat_id=None):
    await mca_events.flush_events(db)
    cur=await db.db.execute("SELECT event_name,outcome,reason_code,stage,chat_id,entity_ids FROM mca_events WHERE (? IS NULL OR chat_id = ?) ORDER BY id", (chat_id, chat_id))
    out=[]
    for r in await cur.fetchall():
        d=dict(r)
        try:
            v=json.loads(d.get('entity_ids') or '{}')
            d['entity']=v if isinstance(v,dict) else {}
        except Exception: d['entity']={}
        out.append(d)
    return out

def make_eps(pool_size):
    out=[]
    for i in range(pool_size):
        out.append({'year':2020+i,'topical':False,'start_ts':1600000000+i*40000000,'end_ts':1600001000+i*40000000,
                    'year_start_ts':1600000000+i*40000000,'year_end_ts':1600001000+i*40000000,
                    'rows':[{'message_key':f'm{i}','timestamp':1600000500+i*40000000,'text':f'msg{i}','user_id':1}],
                    'weight_score':1.0+i,'memory_ref':f'episode:ep-{i}','relevance':0.5+i*0.1,
                    'usage_stale':False,'messages':1,'message_keys':[f'm{i}']})
    return out

async def run_nostalgia(label, *, u=None, pool=4, deferred=False, reason=None, source='quantum', provider='lfdr'):
    db=await fresh('i02-'+label)
    mca_events.reset_pending()
    src=Src(value=(0.0 if u is None else u), deferred=deferred, reason=reason, source=source, provider=provider)
    old_get, old_allowed = mx.get_source, mx.exploration_allowed
    mx.get_source=lambda db=None: src
    async def allowed(*a, **k): return True, None
    mx.exploration_allowed=allowed
    eps=make_eps(pool)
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
    ev=await events(db, -40)
    inf=[e for e in ev if e['entity'].get('purpose')=='memory_recall']
    prompt=""
    if cand:
        prompt=nw.build_nostalgia_user(cand.get('year_lines') or [], cand.get('golden_lines') or [], episodes=cand.get('episodes') or [], context_lines=[])
    result={
        'label':label,'u':u,'pool':pool,'deferred':deferred,'source':source,
        'shown_refs':[e.get('memory_ref') for e in (cand or {}).get('episodes',[])],
        'year_lines':(cand or {}).get('year_lines'),
        'text':(cand or {}).get('text'),
        'prompt_sha256':hashlib.sha256(prompt.encode()).hexdigest() if prompt else None,
        'prompt':prompt,
        'cand_influence':(cand or {}).get('_qan_influence'),
        'info_direction': {k:info.get('direction',{}).get(k) for k in ('index','deferred','chosen_focus_ref','baseline_focus_ref','selection_changed','decision_delivered','applied','applied_focus_ref','operation_id')} if info.get('direction') else None,
        'events':[{'event':e['event_name'],'outcome':e.get('outcome'),'reason':e.get('reason_code'),'stage':e['entity'].get('influence_stage'),'chosen':e['entity'].get('chosen_focus_ref'),'baseline':e['entity'].get('baseline_focus_ref'),'selection_changed':e['entity'].get('selection_changed'),'decision_delivered':e['entity'].get('decision_delivered'),'published':e['entity'].get('published_or_persisted'),'actual_source':e['entity'].get('actual_source'),'fallback':e['entity'].get('fallback_reason')} for e in inf],
    }
    mx.get_source, mx.exploration_allowed = old_get, old_allowed
    await db.close(); mca_events.reset_pending()
    return result

async def seed_archive(db, chat_id=-100):
    rows=[(chat_id,1,'обсуждение старых встреч в октябре',1696118400),
          (chat_id,1,'подробности октябрьской встречи друзей',1696204800),
          (chat_id,1,'обсуждение старых встреч в ноябре',1698796800),
          (chat_id,1,'подробности ноябрьской встречи друзей',1698883200)]
    for cid,uid,text,ts in rows:
        await db.db.execute("INSERT INTO smart_messages (chat_id,user_id,text,timestamp) VALUES (?,?,?,?)",(cid,uid,text,ts))
    await db.db.commit()

async def archive_case(label, duplicate=False):
    db=await fresh('i01-'+label)
    mca_events.reset_pending()
    await seed_archive(db)
    src=Src(index=1)
    outcome=await mx._archive_sample_select_and_enqueue(db, src, package_run_id='r4-'+label)
    payload=json.loads((await (await db.db.execute("SELECT payload FROM task_jobs WHERE job_id=?", (outcome['job_id'],))).fetchone())['payload'])
    rows=[dict(r) for r in await (await db.db.execute("SELECT id,chat_id,user_id,text,reply_to_id,timestamp,tg_message_id FROM smart_messages WHERE chat_id=? AND id>=? AND id<=? ORDER BY id",(int(payload['chat_id']),int(payload['id_from']),int(payload['id_to'])))).fetchall()]
    pre=None
    if duplicate:
        from services.mca_episodes import EpisodeService
        pre=await EpisodeService(db, llm=None).process_batch(-100, rows)
    ep_before=int((await (await db.db.execute("SELECT COUNT(*) n FROM mca_episodes WHERE chat_id=-100")).fetchone())['n'])
    status=await mx.execute_archive_sample_job(db, outcome['job_id'], llm=None)
    cur=await db.db.execute("SELECT episode_id FROM mca_episodes WHERE chat_id=-100 ORDER BY episode_id")
    ep_ids=[str(r['episode_id']) for r in await cur.fetchall()]
    ep_after=len(ep_ids)
    cur=await db.db.execute("SELECT period,verified_unique,episodes FROM mca_archive_coverage WHERE chat_id=-100")
    cov=[dict(r) for r in await cur.fetchall()]
    ev=await events(db)
    life=[e for e in ev if e['event_name']=='random_uses_lifecycle']
    retry=await mx.execute_archive_sample_job(db, outcome['job_id'], llm=None)
    ev2=await events(db)
    life2=[e for e in ev2 if e['event_name']=='random_uses_lifecycle']
    ep_after_retry=int((await (await db.db.execute("SELECT COUNT(*) n FROM mca_episodes WHERE chat_id=-100")).fetchone())['n'])
    out={
        'label':label,'duplicate':duplicate,'pre_extracted':pre.get('extracted') if pre else None,
        'pre_episode_ids':pre.get('episode_ids') if pre else None,
        'selection':{'status':outcome.get('status'),'period':outcome.get('period'),'chosen':outcome.get('chosen_focus_ref'),'baseline':outcome.get('baseline_focus_ref'),'selection_changed':outcome.get('selection_changed')},
        'job_status':status,'retry':retry,'retry_added_lifecycle_events':len(life2)-len(life),
        'episodes_before':ep_before,'episodes_after':ep_after,'episodes_after_retry':ep_after_retry,'episode_ids':ep_ids,
        'coverage':cov,
        'lifecycle_events':[{'outcome':e.get('outcome'),'reason':e.get('reason_code'),'stage':e['entity'].get('influence_stage'),'episodes':e['entity'].get('episodes'),'evidence_count':e['entity'].get('evidence_count'),'selection_changed':e['entity'].get('selection_changed'),'decision_delivered':e['entity'].get('decision_delivered'),'published':e['entity'].get('published_or_persisted'),'persisted_refs':e['entity'].get('persisted_refs'),'final':e['entity'].get('final'),'rejection':e['entity'].get('rejection_reason'),'coverage_updated':e['entity'].get('coverage_updated'),'coverage_episodes_before':e['entity'].get('coverage_episodes_before'),'coverage_episodes_after':e['entity'].get('coverage_episodes_after')} for e in life if e['entity'].get('type')=='archive_sample' or e['entity'].get('influence_stage')],
    }
    await db.close(); mca_events.reset_pending()
    return out

async def main():
    import sys
    out={}
    tests=[('nostalgia_draw_0.1_pool4', lambda: run_nostalgia('d01p4', u=0.1, pool=4)),
           ('nostalgia_draw_0.6_pool4', lambda: run_nostalgia('d06p4', u=0.6, pool=4)),
           ('nostalgia_draw_0.0_nochange_pool4', lambda: run_nostalgia('d00p4', u=0.0, pool=4)),
           ('nostalgia_draw_0.6_pool2', lambda: run_nostalgia('d06p2', u=0.6, pool=2)),
           ('nostalgia_draw_0.6_pool5', lambda: run_nostalgia('d06p5', u=0.6, pool=5)),
           ('nostalgia_draw_0.0_nochange_pool3', lambda: run_nostalgia('d00p3', u=0.0, pool=3)),
           ('nostalgia_single', lambda: run_nostalgia('single', u=0.99, pool=1)),
           ('nostalgia_deferred', lambda: run_nostalgia('deferred', u=0.99, pool=4, deferred=True, reason='provider_unavailable')),
           ('nostalgia_prng', lambda: run_nostalgia('prng', u=0.6, pool=4, source='pseudorandom', provider='local_prng')),
           ('archive_success', lambda: archive_case('success', duplicate=False)),
           ('archive_zero_duplicate', lambda: archive_case('zero', duplicate=True))]
    for k, fn in tests:
        try: out[k]=await fn()
        except Exception as e:
            import traceback; out[k]={'ERROR':repr(e),'tb':traceback.format_exc()}
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.stdout.flush(); os._exit(0)
asyncio.run(main())
