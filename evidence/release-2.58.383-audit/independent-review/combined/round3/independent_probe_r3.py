import asyncio, json, os, sys, tempfile, time
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-SHOP-ADDR-UNMUTE-2026-12-7f161cb12f78-e75a1c4c')
sys.path.insert(0,str(ROOT))
from types import SimpleNamespace
from services import addressee_resolution as addrs, shop_moderation_intent as mi, moderation_deferred
from services.database import DatabaseService
from services.shop_moderation_intent import ParsedIntent
CHAT=-100; BUYER=7; NOW=1700000000

async def main():
    out={}
    with tempfile.TemporaryDirectory() as td:
        db=DatabaseService(str(Path(td)/'b2.sqlite')); await db.initialize()
        try:
            async def add(did, cap='ban', chat=CHAT, user=5005, state='active', expires=None):
                await db.db.execute("INSERT INTO action_directives (directive_id, owner_user_id, chat_id, scope_key, source_kind, state, trigger_json, steps_json, targets_json, created_at, updated_at, idempotency_key, indefinite, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",(did,BUYER,chat,f'chat:{chat}','shop_order',state,json.dumps({'kind':'event','event':'moderation_target_join'}),json.dumps([{'action':'moderation'}]),json.dumps({'kind':moderation_deferred.KIND,'capability':cap,'target_user_id':user,'chat_id':chat,'indefinite':True}),NOW,NOW,did,1,expires))
                await db.db.commit()
            async def resolve(complete, status='left', capability='unban', uid=5005, db_obj='default'):
                roster=addrs.AddresseeRoster((addrs.AddresseeCandidate(ref='p1',user_id=uid,name='U5005',username='u5005',membership_status=status),),identity_complete=complete)
                parsed=ParsedIntent(capability=capability, target_username='u5005', target_fragment='U5005', target_mention='U5005')
                return await mi.resolve_explicit_target(parsed,roster=roster,chat_id=CHAT,db=db if db_obj=='default' else None,text='Бот, разбань U5005',allow_absent=True,allow_banned=True)
            # baseline left no obligation complete/incomplete
            for complete in (True,False):
                r=await resolve(complete,'left')
                out[f'left_no_obligation_complete_{complete}']={'uid':r.target_user_id,'res':r.target_resolution,'cands':r.target_candidates}
                r0=await resolve(complete,'left',db_obj=None)
                out[f'left_no_obligation_nodb_complete_{complete}']={'uid':r0.target_user_id,'res':r0.target_resolution}
            # current member no obligation and with active obligation incomplete
            for complete in (True,False):
                r=await resolve(complete,'member')
                out[f'member_no_obligation_complete_{complete}']={'uid':r.target_user_id,'res':r.target_resolution}
            await add('active-ban')
            for complete in (True,False):
                r=await resolve(complete,'left')
                out[f'left_active_obligation_complete_{complete}']={'uid':r.target_user_id,'res':r.target_resolution}
            # present member with active obligation, incomplete roster: currently bypasses confirm?
            for complete in (True,False):
                r=await resolve(complete,'member')
                out[f'member_active_obligation_complete_{complete}']={'uid':r.target_user_id,'res':r.target_resolution}
            # current member active mute obligation incomplete/unmute
            await add('active-mute', cap='mute')
            for complete in (True,False):
                r=await resolve(complete,'member',capability='unmute')
                out[f'member_active_mute_unmute_complete_{complete}']={'uid':r.target_user_id,'res':r.target_resolution}
            # negative obligations (left candidate) using fresh db state with active mandates
            for label, cap, chat, state, exp in [
                ('wrong_cap','mute',CHAT,'active',None),
                ('wrong_chat','ban',-1009,'active',None),
                ('expired','ban',CHAT,'active',int(time.time())-1),
                ('stopped','ban',CHAT,'stopped',None),
                ('paused','ban',CHAT,'paused',None),
                ('completed','ban',CHAT,'completed',None),
            ]:
                # use separate temp db for each to isolate (existing active-ban present would always pass)
                with tempfile.TemporaryDirectory() as td2:
                    db2=DatabaseService(str(Path(td2)/'x.db')); await db2.initialize()
                    try:
                        await db2.db.execute("INSERT INTO action_directives (directive_id, owner_user_id, chat_id, scope_key, source_kind, state, trigger_json, steps_json, targets_json, created_at, updated_at, idempotency_key, indefinite, expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",('d',BUYER,chat,f'chat:{chat}','shop_order',state,json.dumps({'kind':'event','event':'moderation_target_join'}),json.dumps([{'action':'moderation'}]),json.dumps({'kind':moderation_deferred.KIND,'capability':cap,'target_user_id':5005,'chat_id':chat,'indefinite':True}),NOW,NOW,'d',1,exp))
                        await db2.db.commit()
                        roster=addrs.AddresseeRoster((addrs.AddresseeCandidate(ref='p1',user_id=5005,name='U5005',username='u5005',membership_status='left'),),identity_complete=True)
                        parsed=ParsedIntent(capability='unban',target_username='u5005',target_fragment='U5005',target_mention='U5005')
                        r=await mi.resolve_explicit_target(parsed,roster=roster,chat_id=CHAT,db=db2,text='Бот, разбань U5005',allow_absent=True,allow_banned=True)
                        out[f'negative_{label}']={'uid':r.target_user_id,'res':r.target_resolution}
                    finally: await db2.close()
            # conflicting historical two IDs complete
            roster2=addrs.AddresseeRoster((addrs.AddresseeCandidate(ref='p1',user_id=5005,name='U5005',username='u5005',membership_status='left'),addrs.AddresseeCandidate(ref='p2',user_id=5006,name='U5005',username='u5006',membership_status='left')),identity_complete=True)
            r=await mi.resolve_explicit_target(ParsedIntent(capability='unban',target_username='u5005',target_fragment='U5005',target_mention='U5005'),roster=roster2,chat_id=CHAT,db=db,text='Бот, разбань U5005',allow_absent=True,allow_banned=True)
            out['conflicting_historical']={'uid':r.target_user_id,'res':r.target_resolution,'cands':r.target_candidates}
        finally: await db.close()
    print(json.dumps(out,ensure_ascii=False,indent=2)); sys.stdout.flush(); os._exit(0)
asyncio.run(main())
