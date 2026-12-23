import asyncio, json, os, sys, traceback
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e')
sys.path.insert(0,str(ROOT))
from tests.support.r06_real_world import RealR06World, RouteLLM, CHAT_X, CHAT_Y
from tests.support.r06_personality_sim import BUYERS, ROLES, CHAT_X as SIM_CHAT_X

async def main():
    out={}
    async with RealR06World() as w:
        await w.reset()
        doc=await w.activate('A', buyer=BUYERS['igor'], duration=3600, chat_id=CHAT_X)
        out['role_doc_ok']=bool(doc and doc.get('core_text')==ROLES['A'])
        out['role_text']=w.role_of()
        now=int(w.stack.clock['now'])
        for i,(uid,text,author) in enumerate(((BUYERS['pavel'],'Иван выбрал вторник','Иван'),(BUYERS['marina'],'Ольга перенесла на среду','Ольга'),(BUYERS['pavel'],'Итог ещё не согласован','Иван'))):
            await w.seed_smart_message(uid,text,timestamp=now-300+i*30,author_name=author,message_id=310+i)
        w.llm.short_reply_text='Сейчас гляну, что у вас там.'
        w.llm.summary_doc={'schema_version':1,'title':'Итог','paragraphs':[{'text':'Иван выбрал вторник, Ольга перенесла на среду.','emphasis':None}]}
        before=len(w._llm_calls())
        r=await w.summary_turn(manual=True,user_id=BUYERS['pavel'])
        calls=w._llm_calls()[before:]
        short=[c for c in calls if (c.get('kwargs') or {}).get('step')=='short_reply']
        writers=[c for c in calls if (c.get('kwargs') or {}).get('step')=='l2_writer' and 'l2 reviewer' not in w.system_text(c).lower() and 'семантический проверяющий' not in w.system_text(c).lower()]
        out['summary_nonbuyer']={'delivered':r.get('delivered'),'short_calls':len(short),'short_task':(short[0].get('kwargs') or {}).get('task_id') if short else None,
          'short_role_count':w.system_text(short[0]).count(ROLES['A']) if short else None,
          'short_user_has_token':'{{F1}}' in ''.join(str(m.get('content','')) for m in (short[0]['messages'] if short else []) if m.get('role')=='user'),
          'writer_calls':len(writers),'writer_role_count':w.system_text(writers[-1]).count(ROLES['A']) if writers else None,
          'other_roles_absent':all(ROLES[x] not in w.system_text(short[0]) for x in ('B','C','D')) if short else None}
        from handlers import summary as sh
        old=sh._generator; sh._generator=None
        for mw in list(getattr(sh.summary_router.message.outer_middleware,'_middlewares',()) or ()):
            if hasattr(mw,'_last'): mw._last.clear()
        before=len(w._llm_calls())
        rs=await w.summary_turn(manual=True,user_id=BUYERS['pavel'])
        calls2=w._llm_calls()[before:]
        out['protected_status']={'delivered':rs.get('delivered'),'short_calls':len([c for c in calls2 if (c.get('kwargs') or {}).get('step')=='short_reply']),'calls':len(calls2)}
        sh._generator=old
        # actual user cancel via shop cancel handler? use API/seam through Direct? Test direct service cancel via plan
        # first inspect active order and cancel via stack service/personality effect path as user-level cancel handler likely uses
        prev_id=getattr(w,'_active_orders',{}).get(CHAT_X)
        out['active_order']=prev_id
        if prev_id:
            prev=w.stack.orders.store.get(prev_id)
            # call real service cancel via shop_service_cancel.cancel_active_service requires message/plan; use personality effect cancel as existing helper does
            if prev is not None:
                await w.personality_effect.cancel(prev, reason='probe_cancel', actor_source='user')
        await w.activate('O', buyer=BUYERS['igor'], duration=3600, chat_id=CHAT_X)
        out['role_after_cancel']=w.role_of()
        for mw in list(getattr(sh.summary_router.message.outer_middleware,'_middlewares',()) or ()):
            if hasattr(mw,'_last'): mw._last.clear()
        w.llm.reset(); w.llm.summary_doc={'schema_version':1,'title':'Итог','paragraphs':[{'text':'Иван выбрал вторник, Ольга перенесла на среду.','emphasis':None}]}
        before=len(w._llm_calls())
        r2=await w.summary_turn(manual=True,user_id=BUYERS['pavel'])
        calls3=w._llm_calls()[before:]
        short3=[c for c in calls3 if (c.get('kwargs') or {}).get('step')=='short_reply']
        writers3=[c for c in calls3 if (c.get('kwargs') or {}).get('step')=='l2_writer' and 'l2 reviewer' not in w.system_text(c).lower() and 'семантический проверяющий' not in w.system_text(c).lower()]
        out['after_cancel_repeat']={'delivered':r2.get('delivered'),'short_calls':len(short3),'writer_calls':len(writers3),'writer_role_present':any(ROLES[x] in w.system_text(writers3[-1]) for x in ('A','B')) if writers3 else None}
        # long direct
        await w.reset()
        await w.activate('A', buyer=BUYERS['igor'], duration=3600, chat_id=CHAT_X)
        long_text='Начало в роли A. Середина в роли A с деталями. Конец в роли A.'
        w.llm.response_text=long_text
        before=len(w._llm_calls())
        r3=await w.feed_message(BUYERS['pavel'],'@adminbot Расскажи подробно')
        delivered=''.join(r3.get('delivered') or [])
        calls4=w._llm_calls()[before:]
        l2=[c for c in calls4 if (c.get('kwargs') or {}).get('step')=='l2_writer']
        out['long_direct']={'exact_delivered':delivered==long_text,'delivered':delivered,'role_once':any(w.system_text(c).count(ROLES['A'])==1 for c in l2),'l2_calls':len(l2),'all_calls':len(calls4)}
        # neighbor chat isolation
        from services import prompt_composer as pc
        sys_x,_=await pc.compose_speech_system(chat_id=CHAT_X, writer='l2_writer', run_id='probe-x', base_prompt='БАЗА', base_source='code', profile='speech_plain', channel='plain')
        sys_y,_=await pc.compose_speech_system(chat_id=CHAT_Y, writer='l2_writer', run_id='probe-y', base_prompt='БАЗА', base_source='code', profile='speech_plain', channel='plain')
        out['isolation']={'x_role_count':sys_x.count(ROLES['A']),'y_has_role':ROLES['A'] in sys_y}
        # checkup with role
        w.llm.checkup_text='Отчёт чекапа: стабильно.'
        # clear maybe
        before=len(w._llm_calls())
        rc=await w.checkup_turn()
        cc=w._llm_calls()[before:]
        out['checkup']={'delivered':''.join(rc.get('delivered') or [])[:160],'calls':len(cc),'role_once':any(w.system_text(c).count(ROLES['A'])==1 for c in cc)}
    print(json.dumps(out,ensure_ascii=False,indent=2)); sys.stdout.flush(); os._exit(0)
asyncio.run(main())
