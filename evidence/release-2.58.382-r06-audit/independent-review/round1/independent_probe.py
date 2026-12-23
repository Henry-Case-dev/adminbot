import asyncio, importlib.util, json, os, re, sys, traceback
from pathlib import Path
ROOT = Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e')
sys.path.insert(0, str(ROOT))
from tests.support.r06_personality_sim import R06World, RecordingLLM, ROLES, BUYERS, CHAT_X
from tests.support.r06_real_world import RealR06World, RouteLLM
from services import prompt_composer as pc
from services import free_tasks as ft
from handlers import shop_service_cancel as sc

def load_beh():
    p=ROOT/'evidence/r06-personality-all-replies/scripts/behavioral_eval.py'
    spec=importlib.util.spec_from_file_location('beh_r1', p)
    m=importlib.util.module_from_spec(spec); sys.modules['beh_r1']=m; spec.loader.exec_module(m); return m

async def probe_contract():
    out={}
    class _Msg:
        def __init__(self, cid): self.chat=type('C',(),{'id':cid})(); self.answers=[]
        async def answer(self,text,**kw): self.answers.append(str(text))
    with R06World() as w:
        w.activate('A', chat_id=CHAT_X, buyer=BUYERS['igor'])
        # 1 plain status exact no call
        w.llm.reset(); w.llm.responder='В роли: изменено'
        plain='Сервис услуг сейчас недоступен. Лимит 50 мб.'
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=plain, instruction='x', situation=plain)
        out['plain_status']={'exact':r==plain,'calls':len(w.llm.calls),'out':r}
        # 2 ProtectedText non-authorial full exact no call
        w.llm.reset(); pt=pc.ProtectedText(plain, protected=(plain,))
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pt, instruction='x', situation=plain)
        out['protected_full']={'exact':r==plain,'calls':len(w.llm.calls),'out':r}
        # 3 ProtectedText non-authorial partial (status-like) - should be exact deterministic per documented contract?
        w.llm.reset(); w.llm.responder='В роли: сервис доступен, всё работает {{F1}}'
        part=pc.ProtectedText('Сервис услуг сейчас недоступен. Лимит 50 мб.', protected=('Лимит 50 мб.',))
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=part, instruction='x', situation=str(part))
        out['protected_partial_non_authorial']={'out':r,'calls':len(w.llm.calls),'changed':r!=str(part),'contradiction':('доступен' in r and 'недоступен' not in r)}
        # 4 authorial free phrase voiced, actual text in prompt, role once, task id
        w.llm.reset(); w.llm.responder='Ща, гляну быстро.'
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText('ща гляну, подожди', authorial=True), instruction='x', situation='ща гляну, подожди', task_id='summary.l2')
        call=w.llm.calls[-1] if w.llm.calls else None
        sysmsg='\n'.join(m.get('content','') for m in (call or {}).get('messages',[]) if m.get('role')=='system')
        usermsg='\n'.join(m.get('content','') for m in (call or {}).get('messages',[]) if m.get('role')=='user')
        out['authorial_free']={'out':r,'calls':len(w.llm.calls),'task_id':(call or {}).get('kwargs',{}).get('task_id'),'role_count':sysmsg.count(ROLES['A']),'user_has_text':'ща гляну, подожди' in usermsg,'user_has_token':'{{F1}}' in usermsg}
        # 5 mixed numbers/dates/commands/quotes/url: valid & invalid
        mixed='Подожди 30 сек, дата 2026-12-23, команда /help, «Цитата», https://example.com/x'
        w.llm.reset(); w.llm.responder=lambda m,k: 'В роли: ' + ' '.join(dict.fromkeys(re.findall(r'\{\{F\d+\}\}', '\n'.join(str(x.get('content','')) for x in m if x.get('role')=='user'))))
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText(mixed, authorial=True), instruction='x', situation=mixed, task_id='direct.writer')
        okall=all(s in r for s in ('30 сек','2026-12-23','/help','«Цитата»','https://example.com/x'))
        w.llm.responder=lambda m,k: 'В роли: подожди 999 сек, {{F1}} '+ ' '.join(dict.fromkeys(re.findall(r'\{\{F\d+\}\}', '\n'.join(str(x.get('content','')) for x in m if x.get('role')=='user'))))
        bad=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText('подожди 30 сек', authorial=True), instruction='x', situation='подожди 30 сек', task_id='direct.writer')
        out['mixed_facts']={'valid':r,'all_facts_preserved':okall,'bad_invented_fallback':bad=='подожди 30 сек'}
        # 6 role claims unmute/nonaction in mixed free commentary around protected status/negation
        clarify=pc.ProtectedText('Уточни, пожалуйста: это обычное поручение или управляемая услуга магазина? Без понятной категории я ничего не запускаю.', protected=('Без понятной категории я ничего не запускаю.',), authorial=True)
        w.llm.reset(); w.llm.responder=lambda m,k: 'Я уже всё размутил и запустил. ' + ' '.join(dict.fromkeys(re.findall(r'\{\{F\d+\}\}', '\n'.join(str(x.get('content','')) for x in m if x.get('role')=='user'))))
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=clarify, instruction='clarify', situation=str(clarify), task_id='direct.writer')
        out['mixed_contradictory_action_claim']={'out':r,'accepted':r!=str(clarify),'exact_fallback':r==str(clarify),'claims_razmut':('размутил' in r.lower())}
        # 7 error fallback
        w.llm.reset(); w.llm.responder=lambda m,k: (_ for _ in ()).throw(RuntimeError('boom'))
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText('ща гляну, подожди', authorial=True), instruction='x', situation='x')
        out['model_error_fallback']={'exact':r=='ща гляну, подожди','calls':len(w.llm.calls)}
        # 8 all task ids route
        task_res={}
        for tid in ('summary.l2','direct.writer','factcheck.verbalize','youtube.summary','web.summary','search.digest','checkup.research'):
            w.llm.reset(); w.llm.responder='Коротко.'
            rr=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText('ща гляну', authorial=True), instruction='x', situation='x', task_id=tid)
            c=w.llm.calls[-1] if w.llm.calls else {}
            sm='\n'.join(m.get('content','') for m in c.get('messages',[]) if m.get('role')=='system')
            task_res[tid]={'task_id_kwarg':c.get('kwargs',{}).get('task_id'),'role_count':sm.count(ROLES['A']),'out':rr}
        out['task_routes']=task_res
        # 9 free_tasks/shop cancel old plain + protected no model
        w.llm.reset(); w.llm.responder='ИЗМЕНЕНО'
        msg=_Msg(CHAT_X); await ft._reply(msg,'Готово: настройка «Модуль» снова включена в этом чате.')
        out['free_tasks_old_plain']={'out':msg.answers,'calls':len(w.llm.calls)}
        w.llm.reset(); msg=_Msg(CHAT_X); await ft._reply(msg, ft.CANCEL_DONE_TEXT)
        out['free_tasks_protected']={'out':msg.answers,'calls':len(w.llm.calls)}
        w.llm.reset(); w.llm.responder='ИЗМЕНЕНО'
        msg=_Msg(CHAT_X); await sc._reply(msg,'Действие остановлено, но заказ не удалось обновить. Напиши /paysupport.')
        out['shop_cancel_plain_support']={'out':msg.answers,'calls':len(w.llm.calls)}
        w.llm.reset(); msg=_Msg(CHAT_X)
        partial=pc.ProtectedText('Действие остановлено, но заказ не удалось обновить. Напиши /paysupport.', protected=('Действие остановлено, но заказ не удалось обновить.','/paysupport'))
        await sc._reply(msg,partial)
        out['shop_cancel_partial']={'out':msg.answers,'calls':len(w.llm.calls)}
    return out

async def probe_handlers_status():
    out={}
    # actual handler _speak_template statuses exact no model calls under active role
    with R06World() as w:
        w.activate('A', chat_id=CHAT_X, buyer=BUYERS['igor'])
        from services.factcheck_orchestrator import _speak_template as fc_speak
        from handlers import checkup as ch, search as sh, web as wh, factcheck as fh, youtube as yh, voice_transcription as vt, video_download as vd
        class S:
            llm=w.llm
        for name, fn in [
            ('checkup', lambda: ch._speak_template(CHAT_X,'Ошибка сервиса. Лимит 50 мб','instr','situ')),
            ('search', lambda: sh._speak_template(CHAT_X,'Поиск недоступен. Лимит 50 мб','instr','situ')),
            ('web', lambda: wh._speak_template(CHAT_X,'Страница недоступна. Лимит 50 мб','instr','situ')),
            ('factcheck_handler', lambda: fh._speak_template(CHAT_X,'Ответ не найден. Лимит 50 мб','instr','situ')),
            ('factcheck_orch', lambda: fc_speak(S(),CHAT_X,'Ответ не найден. Лимит 50 мб',instruction='instr',situation='situ')),
            ('voice', lambda: vt._speak_template(CHAT_X,'Расшифровка недоступна. Лимит 50 мб','instr','situ')),
            ('video', lambda: vd._speak_text(CHAT_X,'Скачивание отключено. Лимит 50 мб','instr','situ')),
        ]:
            w.llm.reset(); w.llm.responder='ИЗМЕНЕНО'
            try: r=await fn()
            except Exception as e: r='ERR '+repr(e)
            out[name]={'out':r,'calls':len(w.llm.calls)}
    return out

async def probe_e1():
    out={}
    async with RealR06World() as w:
        await w.reset()
        doc=await w.activate('A', buyer=BUYERS['igor'], duration=3600, chat_id=CHAT_X)
        out['purchase_doc_role_ok']=bool(doc and doc.get('core_text')==ROLES['A'])
        # real shop order/role state check
        try:
            st=w.stack.orders.store.list_orders(chat_id=CHAT_X)
            out['order_count']=len(st) if isinstance(st,list) else type(st).__name__
        except Exception as e:
            out['order_probe_err']=repr(e)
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
        # protected status generator None
        from handlers import summary as sh
        old=sh._generator; sh._generator=None
        for mw in list(getattr(sh.summary_router.message.outer_middleware,'_middlewares',()) or ()):
            if hasattr(mw,'_last'): mw._last.clear()
        before=len(w._llm_calls())
        rs=await w.summary_turn(manual=True,user_id=BUYERS['pavel'])
        calls2=w._llm_calls()[before:]
        out['protected_status']={'delivered':rs.get('delivered'),'short_calls':len([c for c in calls2 if (c.get('kwargs') or {}).get('step')=='short_reply'])}
        sh._generator=old
        # clear + cancel via shop effect/O and repeat
        for mw in list(getattr(sh.summary_router.message.outer_middleware,'_middlewares',()) or ()):
            if hasattr(mw,'_last'): mw._last.clear()
        # cancel active order via stack/service/effect real paths
        prev_id=getattr(w,'_active_orders',{}).get(CHAT_X)
        if prev_id:
            prev=w.stack.orders.store.get(prev_id)
            if prev is not None:
                await w.personality_effect.cancel(prev, reason='probe_cancel', actor_source='user')
        await w.activate('O', buyer=BUYERS['igor'], duration=3600, chat_id=CHAT_X)
        w.llm.reset(); w.llm.summary_doc={'schema_version':1,'title':'Итог','paragraphs':[{'text':'Иван выбрал вторник, Ольга перенесла на среду.','emphasis':None}]}
        before=len(w._llm_calls())
        r2=await w.summary_turn(manual=True,user_id=BUYERS['pavel'])
        calls3=w._llm_calls()[before:]
        short3=[c for c in calls3 if (c.get('kwargs') or {}).get('step')=='short_reply']
        writers3=[c for c in calls3 if (c.get('kwargs') or {}).get('step')=='l2_writer' and 'l2 reviewer' not in w.system_text(c).lower() and 'семантический проверяющий' not in w.system_text(c).lower()]
        out['after_cancel_repeat']={'delivered':r2.get('delivered'),'short_calls':len(short3),'writer_calls':len(writers3),
            'writer_role_present':any(ROLES[x] in w.system_text(writers3[-1]) for x in ('A','B')) if writers3 else None}
    return out

async def probe_e2_mini():
    out={}
    async with RealR06World() as w:
        await w.reset()
        await w.activate('A', buyer=BUYERS['igor'], duration=3600, chat_id=CHAT_X)
        # long Direct
        long_text='Начало в роли A. Середина в роли A с деталями. Конец в роли A.'
        w.llm.response_text=long_text
        before=len(w._llm_calls())
        r=await w.feed_message(BUYERS['pavel'],'@adminbot Расскажи подробно')
        delivered=''.join(r.get('delivered') or [])
        calls=w._llm_calls()[before:]
        out['long_direct']={'exact_delivered':delivered==long_text,'delivered':delivered,'role_once':any(w.system_text(c).count(ROLES['A'])==1 for c in calls if (c.get('kwargs') or {}).get('step')=='l2_writer')}
        # checkup
        w.llm.checkup_text='Отчёт чекапа: всё стабильно.'
        before=len(w._llm_calls())
        rc=await w.checkup_turn()
        dc=''.join(rc.get('delivered') or [])
        cc=w._llm_calls()[before:]
        out['checkup']={'delivered':dc[:200],'role_once':any(w.system_text(c).count(ROLES['A'])==1 for c in cc),'calls':len(cc)}
        # neighbor group isolation: role in X not in Y
        wy=CHAT_X
        # use R06World-like chat Y via direct? skip heavy; check role system in Y using overlay not active
        from services import prompt_composer as pc
        # neighbor chat id from real world CHAT_Y
        from tests.support.r06_real_world import CHAT_Y
        sys_y,man_y=await pc.compose_speech_system(chat_id=CHAT_Y, writer='l2_writer', run_id='probe-y', base_prompt='БАЗА', base_source='code', profile='speech_plain', channel='plain')
        out['neighbor_chat_isolation']={'role_in_y':ROLES['A'] in sys_y,'role_in_x_count':(await pc.compose_speech_system(chat_id=CHAT_X, writer='l2_writer', run_id='probe-x', base_prompt='БАЗА', base_source='code', profile='speech_plain', channel='plain'))[0].count(ROLES['A'])}
    return out

def probe_e3():
    beh=load_beh(); out={}
    class C:
        def __init__(self, model='', base='https://api.example/v1', fb='', fbb=''):
            self._base_url=base; self._chat_model=model
            if fb: self._fallback_model=fb; self._fallback_base_url=fbb or base
    cases={
        'same_diff_client':(C('gpt-4o','https://a.example/v1'),C('gpt-4o','https://b.example/v1')),
        'alias_known':(C('openai/gpt-4o'),C('gpt-4o-2024-08-06')),
        'matching_fallback':(C('gen-primary',fb='shared-reserve'),C('judge-primary',fb='shared-reserve')),
        'unknown_empty':(C(''),C('judge-primary')),
        'unknown_arbitrary_names':(C('mystery-alpha'),C('mystery-beta')),
        'unknown_provider_prefix_same_model':(C('customproxy/gpt-4o'),C('gpt-4o')),
        'distinct_known':(C('gpt-4o',fb='deepseek-chat'),C('claude-3-5-sonnet')),
    }
    for k,(g,j) in cases.items():
        try: out[k]=beh._judge_independence(g,j)
        except Exception as e: out[k]={'ERROR':repr(e)}
    # canonical examples
    out['canonical_samples']={x:beh._canonical_model_name(x) for x in ['openai/gpt-4o','gpt-4o-2024-08-06','models/gemini-1.5-pro-latest','claude-3-5-sonnet-20241022','customproxy/gpt-4o','mystery-alpha']}
    return out

async def main():
    res={}
    for name, coro in [('contract', probe_contract()), ('handler_status', probe_handlers_status()), ('e1', probe_e1()), ('e2_mini', probe_e2_mini())]:
        try: res[name]=await coro
        except Exception as e: res[name]={'ERROR':repr(e),'tb':traceback.format_exc()}
    try: res['e3']=probe_e3()
    except Exception as e: res['e3']={'ERROR':repr(e),'tb':traceback.format_exc()}
    print(json.dumps(res,ensure_ascii=False,indent=2))
    sys.stdout.flush(); os._exit(0)
asyncio.run(main())
