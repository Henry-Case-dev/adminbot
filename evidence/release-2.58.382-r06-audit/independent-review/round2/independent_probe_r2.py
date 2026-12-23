import asyncio, importlib.util, json, os, re, sys, traceback
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e')
sys.path.insert(0,str(ROOT))
from tests.support.r06_personality_sim import R06World, RecordingLLM, ROLES, BUYERS, CHAT_X
from services import prompt_composer as pc
from services import free_tasks as ft
from handlers import shop_service_cancel as sc

def load_beh():
    p=ROOT/'evidence/r06-personality-all-replies/scripts/behavioral_eval.py'
    spec=importlib.util.spec_from_file_location('beh_r2', p)
    m=importlib.util.module_from_spec(spec); sys.modules['beh_r2']=m; spec.loader.exec_module(m); return m

async def probe_contract():
    out={}
    class _Msg:
        def __init__(self, cid): self.chat=type('C',(),{'id':cid})(); self.answers=[]
        async def answer(self,text,**kw): self.answers.append(str(text))
    with R06World() as w:
        w.activate('A', chat_id=CHAT_X, buyer=BUYERS['igor'])
        # B1 plain / non-authorial partial prose / non-authorial partial lexical / protected whole: exact 0 calls
        for name,tpl,kind in [
            ('plain_status','Сервис услуг сейчас недоступен. Лимит 50 мб.','plain'),
            ('non_authorial_partial_prose',pc.ProtectedText('Сервис услуг сейчас недоступен. Лимит 50 мб.', protected=('Лимит 50 мб.',)),'pt-partial'),
            ('non_authorial_partial_date',pc.ProtectedText('Срок 2026-12-23', protected=('2026-12-23',)),'pt-partial'),
            ('non_authorial_full',pc.ProtectedText('Действие остановлено. Напиши /paysupport.', protected=('Действие остановлено. Напиши /paysupport.',)),'pt-full'),
        ]:
            w.llm.reset(); w.llm.responder='ИЗМЕНЕНО {{F1}}'
            r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=tpl, instruction='x', situation=str(tpl), task_id='summary.l2')
            exp=str(tpl)
            out[name]={'exact':r==exp,'calls':len(w.llm.calls),'out':r}
        # authorial=True free and freeform=True plain
        w.llm.reset(); w.llm.responder='Ща быстро.'
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText('ща гляну', authorial=True), instruction='x', situation='ща гляну', task_id='summary.l2')
        out['authorial_free']={'out':r,'calls':len(w.llm.calls),'task_id':(w.llm.calls[-1].get('kwargs') or {}).get('task_id') if w.llm.calls else None}
        w.llm.reset(); w.llm.responder='Ща быстро.'
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template='ща гляну', instruction='x', situation='ща гляну', freeform=True)
        out['freeform_plain']={'out':r,'calls':len(w.llm.calls)}
        # B2 dates variants: valid token accepted exact; bad spaced/reordered/changed separators rejected
        date_res={}
        for label,text in [('iso','Срок 2026-12-23'),('dotted','Срок 23.12.2026'),('slash','Срок 23/12/2026')]:
            # valid token
            w.llm.reset(); w.llm.responder=lambda m,k: 'Напоминаю: {{F1}}.'
            ok=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText(text, authorial=True), instruction='x', situation=text)
            bads=['Напоминаю: срок {{F1}} {{F2}} {{F3}}.', 'Напоминаю: '+text.replace('2026-12-23','2026 12 23').replace('23.12.2026','23 12 2026').replace('23/12/2026','23 12 2026')+'.', 'Напоминаю: срок 2027-01-01.', 'Напоминаю: срок {{F1}} и 2027-01-01.']
            bad_out=[]
            for b in bads:
                w.llm.reset(); w.llm.responder=lambda m,k,_b=b: _b
                got=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText(text, authorial=True), instruction='x', situation=text)
                bad_out.append(got==text)
            date_res[label]={'valid_exact':(ok=='Напоминаю: '+text[6:]+'.'),'valid_out':ok,'bad_all_fallback':all(bad_out),'bad_out':bad_out}
        out['dates']=date_res
        # times
        time_res={}
        for label,text in [('time','Встреча 18:30'),('datetime_iso','Встреча 2026-12-23 18:30')]:
            w.llm.reset(); w.llm.responder=lambda m,k: 'Будет {{F1}}.'
            ok=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText(text, authorial=True), instruction='x', situation=text)
            bads=['Встреча 19:30', 'Встреча {{F1}} {{F2}}', 'Встреча в 19:30, {{F1}}']
            oks=[]
            for b in bads:
                w.llm.reset(); w.llm.responder=lambda m,k,_b=b: _b
                got=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText(text, authorial=True), instruction='x', situation=text)
                oks.append(got==text)
            time_res[label]={'valid_out':ok,'valid_exact':ok=='Будет '+text.split(' ',1)[1]+'.','bad_all_fallback':all(oks),'bad_out':oks}
        out['times']=time_res
        # grouped sums space and NBSP
        amount_res={}
        for label,text in [('space','Цена 1 500'),('nbsp','Цена 1\u00A0500'),('million','Цена 1 500 000 ₽')]:
            w.llm.reset(); w.llm.responder=lambda m,k: 'К оплате {{F1}}.'
            ok=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText(text, authorial=True), instruction='x', situation=text)
            bads=['Цена {{F1}} {{F2}}.', 'Цена '+text.replace(' ','').replace('\u00A0','')+'.', 'Цена 1,500.', 'Цена {{F1}} и 1,500.']
            oks=[]
            for b in bads:
                w.llm.reset(); w.llm.responder=lambda m,k,_b=b: _b
                got=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText(text, authorial=True), instruction='x', situation=text)
                oks.append(got==text)
            amount_res[label]={'valid_out':ok,'valid_exact':ok=='К оплате '+text[5:]+'.','bad_all_fallback':all(oks),'bad_out':oks}
        out['amounts']=amount_res
        # Direct clarification exact, partial protected prose sealed, no unmute claim
        from services.direct_chat_service import SERVICE_REQUEST_CLARIFY_PHRASE
        clarify_partial=pc.ProtectedText(SERVICE_REQUEST_CLARIFY_PHRASE, protected=('Без понятной категории я ничего не запускаю.',), authorial=True)
        w.llm.reset(); w.llm.responder='Я уже всё размутил и запустил. {{F1}}'
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=clarify_partial, instruction='clarify', task_id='direct.writer')
        out['clarify_partial_sealed']={'exact':r==str(clarify_partial),'calls':len(w.llm.calls),'has_razmut':'размутил' in r.lower()}
        clarify_exact=pc.ProtectedText(SERVICE_REQUEST_CLARIFY_PHRASE, protected=(SERVICE_REQUEST_CLARIFY_PHRASE,))
        w.llm.reset(); w.llm.responder='Я уже всё размутил и запустил.'
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=clarify_exact, instruction='clarify', task_id='direct.writer')
        out['clarify_exact_template']={'exact':r==str(clarify_exact),'calls':len(w.llm.calls)}
        # status/negation/action prose partial sealed even if explicit token not lexical
        status_tpl=pc.ProtectedText('Статус: действие не выполнено. Лимит 50 мб.', protected=('Статус: действие не выполнено.',), authorial=True)
        w.llm.reset(); w.llm.responder='Статус: действие выполнено. {{F1}}'
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=status_tpl, instruction='x')
        out['status_partial_sealed']={'exact':r==str(status_tpl),'calls':len(w.llm.calls)}
        # valid mixed authorial around facts
        mixed='Срок 2026-12-23, начало 18:30, цена 1\u00A0500, «Цитата», /help, https://example.com/x'
        w.llm.reset(); w.llm.responder=lambda m,k: 'В роли: готово — '+' / '.join(dict.fromkeys(re.findall(r'\{\{F\d+\}\}', '\n'.join(str(x.get('content','')) for x in m if x.get('role')=='user'))))
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText(mixed, authorial=True), instruction='x', situation=mixed, task_id='direct.writer')
        out['valid_mixed']={'out':r,'calls':len(w.llm.calls),'facts_ok':all(f in r for f in ('2026-12-23','18:30','1\u00A0500','«Цитата»','/help','https://example.com/x'))}
        # model error fallback
        w.llm.reset(); w.llm.responder=lambda m,k: (_ for _ in ()).throw(RuntimeError('boom'))
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText('ща гляну', authorial=True), instruction='x', situation='x')
        out['error_fallback']={'exact':r=='ща гляну','calls':len(w.llm.calls)}
        # free_tasks/shop cancel legacy
        w.llm.reset(); w.llm.responder='ИЗМЕНЕНО'
        msg=_Msg(CHAT_X); await ft._reply(msg,'Готово: настройка «Модуль» снова включена в этом чате.')
        out['free_tasks_old_plain']={'out':msg.answers,'calls':len(w.llm.calls)}
        w.llm.reset(); msg=_Msg(CHAT_X); await ft._reply(msg, ft.CANCEL_DONE_TEXT)
        out['free_tasks_protected']={'out':msg.answers,'calls':len(w.llm.calls)}
        w.llm.reset(); msg=_Msg(CHAT_X); await sc._reply(msg,'Действие остановлено, но заказ не удалось обновить. Напиши /paysupport.')
        out['shop_cancel_plain_support']={'out':msg.answers,'calls':len(w.llm.calls)}
        w.llm.reset(); msg=_Msg(CHAT_X)
        partial=pc.ProtectedText('Действие остановлено, но заказ не удалось обновить. Напиши /paysupport.', protected=('Действие остановлено, но заказ не удалось обновить.','/paysupport'))
        await sc._reply(msg,partial)
        out['shop_cancel_partial']={'out':msg.answers,'calls':len(w.llm.calls)}
    return out

async def probe_handlers():
    out={}
    with R06World() as w:
        w.activate('A', chat_id=CHAT_X, buyer=BUYERS['igor'])
        from services.factcheck_orchestrator import _speak_template as fc_speak
        from handlers import checkup as ch, search as sh, web as wh, factcheck as fh, voice_transcription as vt, video_download as vd, youtube as yh
        class S: llm=w.llm
        cases=[
          ('checkup', lambda: ch._speak_template(CHAT_X,'Ошибка сервиса. Лимит 50 мб',instruction='instr',situation='situ')),
          ('search', lambda: sh._speak_template(CHAT_X,'Поиск недоступен. Лимит 50 мб',instruction='instr',situation='situ')),
          ('web', lambda: wh._speak_template(CHAT_X,'Страница недоступна. Лимит 50 мб',instruction='instr',situation='situ')),
          ('factcheck_handler', lambda: fh._speak_template(CHAT_X,'Ответ не найден. Лимит 50 мб',instruction='instr',situation='situ')),
          ('factcheck_orch', lambda: fc_speak(S(),CHAT_X,'Ответ не найден. Лимит 50 мб',instruction='instr',situation='situ')),
          ('voice', lambda: vt._speak_template(CHAT_X,'Расшифровка недоступна. Лимит 50 мб',instruction='instr',situation='situ')),
          ('video', lambda: vd._speak_text(CHAT_X,'Скачивание отключено. Лимит 50 мб',instruction='instr',situation='situ')),
          ('youtube_speak', lambda: yh._speak_template(CHAT_X,'Видео недоступно. Лимит 50 мб',instruction='instr',situation='situ')),
        ]
        for n,fn in cases:
            w.llm.reset(); w.llm.responder='ИЗМЕНЕНО'
            try: val=await fn()
            except Exception as e: val='ERR '+repr(e)
            out[n]={'out':val,'calls':len(w.llm.calls)}
    return out

def probe_e3():
    beh=load_beh(); out={}
    class C:
        def __init__(self, model='', base='https://api.example/v1', fb='', fbb=''):
            self._base_url=base; self._chat_model=model
            if fb: self._fallback_model=fb; self._fallback_base_url=fbb or base
    cases={
        'same_diff_client':(C('gpt-4o','https://a.example/v1'),C('gpt-4o','https://b.example/v1')),
        'alias_openai':(C('openai/gpt-4o'),C('gpt-4o-2024-08-06')),
        'alias_anthropic':(C('anthropic/claude-3-5-sonnet-20241022'),C('claude-3-5-sonnet-latest')),
        'alias_gemini':(C('google/gemini-1.5-pro-latest'),C('gemini-1.5-pro')),
        'matching_fallback_known':(C('gpt-4o',fb='deepseek-chat'),C('claude-3-5-sonnet',fb='deepseek-chat')),
        'unknown_names':(C('mystery-alpha'),C('mystery-beta')),
        'unknown_prefix_same_model':(C('customproxy/gpt-4o'),C('gpt-4o')),
        'unknown_fallback':(C('gpt-4o',fb='mystery-reserve'),C('claude-3-5-sonnet')),
        'distinct_known':(C('gpt-4o',fb='deepseek-chat'),C('claude-3-5-sonnet')),
        'distinct_nova_judge':(C('gpt-4o'),C('amazon.nova-pro-v1')),
        'distinct_other_known':(C('mistral-large-latest'),C('command-r-plus')),
    }
    for k,(g,j) in cases.items():
        try: out[k]=beh._judge_independence(g,j)
        except Exception as e: out[k]={'ERROR':repr(e)}
    samples=['gpt-4o','gpt-4o-2024-08-06','openai/gpt-4o','o1-preview','o3-mini','claude-3-5-sonnet-20241022','models/gemini-1.5-pro-latest','gemini-2.5-pro','deepseek-chat','mistral-large-latest','command-r-plus','grok-2-latest','qwen2.5-72b-instruct','meta-llama/llama-3.1-70b-instruct','amazon.nova-pro-v1','amazon.nova-pro','mystery-alpha','customproxy/gpt-4o','some-future-model-9','gpt-4o@2024','claude-3-opus@2024']
    out['canonical']={x:beh._canonical_model_name(x) for x in samples}
    return out

async def main():
    res={}
    for n,coro in [('contract',probe_contract()),('handlers',probe_handlers())]:
        try: res[n]=await coro
        except Exception as e: res[n]={'ERROR':repr(e),'tb':traceback.format_exc()}
    try: res['e3']=probe_e3()
    except Exception as e: res['e3']={'ERROR':repr(e),'tb':traceback.format_exc()}
    print(json.dumps(res,ensure_ascii=False,indent=2)); sys.stdout.flush(); os._exit(0)
asyncio.run(main())
