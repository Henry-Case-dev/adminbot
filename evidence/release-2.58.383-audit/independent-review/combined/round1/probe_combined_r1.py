import asyncio, json, os, sys, tempfile
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-SHOP-ADDR-UNMUTE-2026-12-7f161cb12f78-e75a1c4c')
sys.path.insert(0,str(ROOT))
from types import SimpleNamespace
from services import event_ingress
from services.database import DatabaseService
from services.tool_router import ToolRouter, ToolDeps, ToolContext
from tests.test_shop_universal_media_events_01 import _virtual_bot
from tests.test_moderation_production_fix import CHAT, BUYER

async def main():
    out={}
    # 1 chat_member ingress recovery no-op check
    with tempfile.TemporaryDirectory() as td:
        db=DatabaseService(str(Path(td)/'i.db')); await db.initialize()
        try:
            event_ingress.configure(db=db)
            member=SimpleNamespace(user=SimpleNamespace(id=9001,is_bot=False),status='member')
            old=SimpleNamespace(user=SimpleNamespace(id=9001,is_bot=False),status='left')
            upd=SimpleNamespace(update_id=9911,event_type='chat_member',
                message=None,chat_member=SimpleNamespace(chat=SimpleNamespace(id=CHAT),date=SimpleNamespace(timestamp=lambda: 1800000000),new_chat_member=member,old_chat_member=old),
                chat_join_request=None)
            ok=await event_ingress.register_update(db,upd,now=1800000000)
            pending_before=await event_ingress.pending_count(db)
            processed=await event_ingress.drain_pending(db,now=1800000000)
            pending_after=await event_ingress.pending_count(db)
            cur=await db.db.execute("SELECT state,event_type,payload_json FROM telegram_event_ingress WHERE update_id=9911")
            row=dict(await cur.fetchone())
            # check any participant_directory rows/tables changed; just report table names and counts
            cur=await db.db.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%participant%' OR name LIKE '%action_directive_events%')")
            tables=[r[0] for r in await cur.fetchall()]
            out['ingress_chat_member']={'registered':ok,'pending_before':pending_before,'processed':processed,'pending_after':pending_after,'row':row,'tables':tables}
        finally:
            event_ingress._RUNTIME['configured']=False
            await db.close()
    # 2 real ToolRouter.dispatch render_chart/send_media with catalog handler
    with tempfile.TemporaryDirectory() as td:
        os.environ['IMAGE_ARTIFACT_DIR']=str(Path(td)/'artifacts')
        db=DatabaseService(str(Path(td)/'c.db')); await db.initialize()
        try:
            bot, session=_virtual_bot()
            router=ToolRouter(ToolDeps(db=db, bot=bot))
            ctx=ToolContext(CHAT,'сравни числа и пришли график',bot=bot,user_id=BUYER)
            ctx.current_plan_step='chart'
            r1=await router.dispatch('render_chart', {'chart_type':'line','title':'Rates','series':[{'label':'A','points':[{'x':'Q1','y':2.0},{'x':'Q2','y':4.0}]}]}, ctx)
            out['real_toolrouter_render_chart']=r1[:500]
            try: j=json.loads(r1)
            except Exception: j={}
            if j.get('status')=='ok':
                r2=await router.dispatch('send_media', {'media':j.get('artifact_ref')}, ctx)
                out['real_toolrouter_send_media']={'result':r2[:300],'media_sent':len(session.media_sent)}
        except Exception as e:
            import traceback; out['real_toolrouter_error']={'error':repr(e),'tb':traceback.format_exc()}
        finally:
            await db.close()
    print(json.dumps(out,ensure_ascii=False,indent=2)); sys.stdout.flush(); os._exit(0)
asyncio.run(main())
