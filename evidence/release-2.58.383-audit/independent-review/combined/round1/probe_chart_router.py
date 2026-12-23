import asyncio, json, os, sys, tempfile
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-SHOP-ADDR-UNMUTE-2026-12-7f161cb12f78-e75a1c4c')
sys.path.insert(0,str(ROOT))
from services.database import DatabaseService
from services.tool_router import ToolRouter, ToolDeps, ToolContext
from tests.test_shop_universal_media_events_01 import _virtual_bot
from tests.test_moderation_production_fix import CHAT, BUYER
async def main():
    out={}
    with tempfile.TemporaryDirectory() as td:
        os.environ['IMAGE_ARTIFACT_DIR']=str(Path(td)/'artifacts')
        db=DatabaseService(str(Path(td)/'c.db')); await db.initialize()
        try:
            bot,session=_virtual_bot()
            router=ToolRouter(ToolDeps(None,None,db=db))
            ctx=ToolContext(CHAT,'сравни числа и пришли график',bot=bot,user_id=BUYER)
            ctx.current_plan_step='chart'
            r1=await router.dispatch('render_chart', {'chart_type':'line','title':'Rates','series':[{'label':'A','points':[{'x':'Q1','y':2.0},{'x':'Q2','y':4.0}]}]}, ctx)
            out['render_chart']=r1[:600]
            try: j=json.loads(r1)
            except Exception: j={}
            if j.get('status')=='ok':
                r2=await router.dispatch('send_media', {'media':j.get('artifact_ref')}, ctx)
                out['send_media']={'result':r2[:400],'media_sent':len(session.media_sent)}
        except Exception as e:
            import traceback; out['error']={'error':repr(e),'tb':traceback.format_exc()}
        finally:
            await db.close()
    print(json.dumps(out,ensure_ascii=False,indent=2))
asyncio.run(main())
