import asyncio, sys, time
from pathlib import Path
from services.database import DatabaseService
CHAT=-100556
async def scalar(db, sql, params=()):
    c=await db.db.execute(sql,params); r=await c.fetchone(); return r[0] if r else None
async def main(tmp):
    db=DatabaseService(str(Path(tmp)/"p21b.db")); await db.initialize()
    try:
        fid=await db.insert_graph_fact(CHAT,"unconfirmed rumor about turbines","chat_history",None,status="unconfirmed")
        now=int(time.time())+1
        n=await db.purge_unconfirmed_graph_facts(now,0)
        f=await scalar(db,"SELECT COUNT(*) FROM graph_facts"); d=await scalar(db,"SELECT COUNT(*) FROM graph_facts_fts_docsize")
        c=await db.db.execute("SELECT rowid FROM graph_facts_fts WHERE graph_facts_fts MATCH ?", ('"turbines"*',))
        m=[int(r[0]) for r in await c.fetchall()]
        print(("PASS" if (n==1 and f==d==0 and m==[]) else "FAIL"), "| purged=",n,"facts=",f,"docsize=",d,"match=",m)
    finally:
        await db.close()
asyncio.run(main(sys.argv[1]))
