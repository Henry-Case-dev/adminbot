import asyncio, json, os, sys
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-R06-CLOSURE-2026-12-23-093858c68b7c-e0c0a87e')
sys.path.insert(0,str(ROOT))
from tests.support.r06_personality_sim import R06World, ROLES, BUYERS, CHAT_X
from services import prompt_composer as pc
async def main():
    out={}
    with R06World() as w:
        w.activate('A', chat_id=CHAT_X, buyer=BUYERS['igor'])
        # date separator corruption
        w.llm.reset(); w.llm.responder='Напоминаю: срок {{F1}} {{F2}} {{F3}}.'
        r=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText('Срок 2026-12-23', authorial=True), instruction='x', situation='Срок 2026-12-23', task_id='direct.writer')
        out['date_case']={'out':r,'exact_fallback':r=='Срок 2026-12-23','corrupted_2026_12_23':'2026 12 23' in r}
        # decimal/unit with comma?
        w.llm.reset(); w.llm.responder='Цена {{F1}} {{F2}}.'
        r2=await pc.authorial_template(chat_id=CHAT_X, llm=w.llm, template=pc.ProtectedText('Цена 1 500', authorial=True), instruction='x', situation='Цена 1 500', task_id='direct.writer')
        out['two_numbers_case']={'out':r2,'exact_fallback':r2=='Цена 1 500'}
        # handler statuses corrected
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
    print(json.dumps(out,ensure_ascii=False,indent=2)); sys.stdout.flush(); os._exit(0)
asyncio.run(main())
