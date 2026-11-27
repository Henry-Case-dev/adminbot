import asyncio, sys
from pathlib import Path
from services.database import DatabaseService
CHAT=-100222; TS=1_700_000_000
async def sc(db, sql, params=()):
    c=await db.db.execute(sql,params); r=await c.fetchone(); return r[0] if r else None
async def match(db, term):
    c=await db.db.execute("SELECT rowid FROM graph_facts_fts WHERE graph_facts_fts MATCH ? ORDER BY rowid", (f'"{term}"*',))
    return [int(r[0]) for r in await c.fetchall()]
async def main(tmp):
    db=DatabaseService(str(Path(tmp)/"p24.db")); await db.initialize()
    try:
        fid=await db.upsert_generated_dossier(CHAT,"Zoe","Zoe collects vintage radios",["a"],["b"],TS)
        f1=await sc(db,"SELECT COUNT(*) FROM graph_facts"); d1=await sc(db,"SELECT COUNT(*) FROM graph_facts_fts_docsize")
        m1=await match(db,"radios")
        fid2=await db.upsert_generated_dossier(CHAT,"Zoe","Zoe collects antique gramophones",["a"],["b"],TS+10)
        f2=await sc(db,"SELECT COUNT(*) FROM graph_facts"); d2=await sc(db,"SELECT COUNT(*) FROM graph_facts_fts_docsize")
        old=await match(db,"radios"); new=await match(db,"gramophones")
        ok=(fid==fid2 and f1==d1==1 and m1==[fid] and f2==d2==1 and old==[] and new==[fid])
        print(("PASS" if ok else "FAIL"), "| upsert_generated_dossier text-update |",
              f"id={fid}->{fid2} counts1=({f1},{d1}) match_radios={m1} counts2=({f2},{d2}) old={old} new={new}")
    finally:
        await db.close()
asyncio.run(main(sys.argv[1]))
