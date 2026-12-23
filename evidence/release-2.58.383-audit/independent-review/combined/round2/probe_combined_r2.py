import asyncio, json, os, sys, tempfile
from pathlib import Path
ROOT=Path('/scratch/worktrees/b09e23f3a1543f6e/AUDIT-SHOP-ADDR-UNMUTE-2026-12-7f161cb12f78-e75a1c4c')
sys.path.insert(0,str(ROOT))
from types import SimpleNamespace
from services import chat_links, event_ingress, addressee_resolution as addrs, shop_moderation_intent as mi
from services.database import DatabaseService
from services.tool_router import ToolRouter, ToolDeps, ToolContext
from tests.test_moderation_production_fix import CHAT, NOW, BUYER

class Bot:
    id=42
    def __init__(self, admins={9}, member=True): self.admins=set(admins); self.member=member; self.sent=[]
    async def get_chat_member(self, chat_id, user_id):
        if int(user_id)==self.id:
            if not self.member: raise RuntimeError('gone')
            return SimpleNamespace(status='administrator')
        if int(user_id) in self.admins: return SimpleNamespace(status='administrator')
        return SimpleNamespace(status='member')
    async def send_message(self, chat_id, text, **kw):
        self.sent.append((int(chat_id),text,kw)); return SimpleNamespace(message_id=100+len(self.sent))

async def main():
    out={}
    # B2 complete roster left candidate bypass
    for complete in (True, False):
        roster=addrs.AddresseeRoster((addrs.AddresseeCandidate(ref='p1', user_id=5005, name='U5005', username='u5005', membership_status='left'),), identity_complete=complete)
        parsed=mi.ParsedIntent(capability='unban', target_username='u5005', target_fragment='U5005', target_mention='U5005')
        res=await mi.resolve_explicit_target(parsed, roster=roster, chat_id=CHAT, db=None, text='Бот, разбань U5005', allow_absent=True, allow_banned=True)
        out[f'b2_left_complete_{complete}']={'uid':res.target_user_id,'resolution':res.target_resolution,'candidates':res.target_candidates}
    with tempfile.TemporaryDirectory() as td:
        db=DatabaseService(str(Path(td)/'links.sqlite')); await db.initialize()
        try:
            await chat_links.ensure_schema(db)
            bot=Bot()
            # create needs admin both (bot returns admin for id 9)
            link,reason=await chat_links.create_link(db, actor_user_id=9, source_chat_id=-1001, target_chat_id=-1002, permissions={'read':True,'transfer':True,'observe':True}, topics=[5], initiators=[7], data_classes=['text','metadata'], bot=bot, now=NOW)
            out['link_create']={'ok':bool(link),'reason':reason}
            router=ToolRouter(ToolDeps(None,None,db=db))
            ctx=ToolContext(-1001,'linked',bot=bot,user_id=7)
            # allowed read and send
            read=json.loads(await router.dispatch('linked_chat',{'operation':'read_recent','target_chat_id':-1002,'topic_id':5,'data_class':'text'},ctx))
            send=json.loads(await router.dispatch('send_message',{'text':'own-link','target_chat_id':-1002,'topic_id':5},ctx))
            # reverse, wrong initiator, wrong topic, unlinked
            rev=json.loads(await router.dispatch('send_message',{'text':'rev','target_chat_id':-1001,'topic_id':5},ToolContext(-1002,'rev',bot=bot,user_id=7)))
            badu=json.loads(await router.dispatch('send_message',{'text':'bad','target_chat_id':-1002,'topic_id':5},ToolContext(-1001,'bad',bot=bot,user_id=8)))
            badt=json.loads(await router.dispatch('send_message',{'text':'bad','target_chat_id':-1002,'topic_id':6},ctx))
            unlinked=json.loads(await router.dispatch('send_message',{'text':'bad','target_chat_id':-1003},ctx))
            out['link_enforcement']={'read':read.get('status'),'send':send.get('status'),'sent_chats':[x[0] for x in bot.sent],'reverse':rev.get('status'),'wrong_user':badu.get('status'),'wrong_topic':badt.get('status'),'unlinked':unlinked.get('status')}
            # revoke
            revok=await chat_links.revoke_link(db, link['link_id'], actor_user_id=9, reason='probe', now=NOW+1)
            after=json.loads(await router.dispatch('send_message',{'text':'after','target_chat_id':-1002,'topic_id':5},ctx))
            out['link_revoke']={'revoked':revok,'after':after.get('status'),'reason':after.get('reason'),'sent_count':len(bot.sent)}
        finally:
            await db.close()
    # B3 event ingress chat_member persists membership and processed
    with tempfile.TemporaryDirectory() as td:
        db=DatabaseService(str(Path(td)/'ing.sqlite')); await db.initialize()
        try:
            event_ingress.configure(db=db, bot=None)
            old=SimpleNamespace(user=SimpleNamespace(id=9001,is_bot=False),status='left')
            new=SimpleNamespace(user=SimpleNamespace(id=9001,is_bot=False,username='u9001',first_name='U'),status='member')
            upd=SimpleNamespace(update_id=8111,event_type='chat_member',message=None,chat_join_request=None,chat_member=SimpleNamespace(chat=SimpleNamespace(id=CHAT),date=SimpleNamespace(timestamp=lambda: NOW),old_chat_member=old,new_chat_member=new,from_user=SimpleNamespace(id=9001)))
            ok=await event_ingress.register_update(db,upd,now=NOW)
            before=await event_ingress.pending_count(db)
            processed=await event_ingress.drain_pending(db,now=NOW)
            after=await event_ingress.pending_count(db)
            mem=await db.get_tg_membership(CHAT,9001)
            cur=await db.db.execute("SELECT state,attempts,last_error FROM telegram_event_ingress WHERE update_id=8111")
            row=dict(await cur.fetchone())
            out['b3_ingress_chat_member']={'registered':ok,'pending_before':before,'processed':processed,'pending_after':after,'row':row,'membership':dict(mem) if mem else None}
        finally:
            event_ingress._RUNTIME['configured']=False; event_ingress._RUNTIME['bot']=None
            await db.close()
    print(json.dumps(out,ensure_ascii=False,indent=2)); sys.stdout.flush(); os._exit(0)
asyncio.run(main())
