import asyncio, json, sys
from pathlib import Path
from services.database import DatabaseService
from services import dossier_rebuild_jobs as drj

CHAT=-100111; TS=1_700_000_000; OUT=[]
def rec(n, ok, d=""):
    OUT.append(bool(ok)); print(f"[{'PASS' if ok else 'FAIL'}] {n} | {d}")
async def sc(db, sql, params=()):
    c=await db.db.execute(sql,params); r=await c.fetchone(); return r[0] if r else None
async def match(db, term):
    c=await db.db.execute("SELECT rowid FROM graph_facts_fts WHERE graph_facts_fts MATCH ? ORDER BY rowid", (f'"{term}"*',))
    return [int(r[0]) for r in await c.fetchall()]
def snap(p, rows):
    Path(p).write_text("\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in rows)+"\n", encoding="utf-8")
async def row(db, fid):
    c=await db.db.execute("SELECT * FROM graph_facts WHERE id=?", (fid,)); r=await c.fetchone(); return dict(r) if r else None

async def main(tmp):
    tmp=Path(tmp)
    # P22: chained churn - snapshot deletes a row then re-creates it with new text
    db=DatabaseService(str(tmp/"p22.db")); await db.initialize()
    try:
        one=await db.insert_graph_fact(CHAT,"unique X text","history_import",None,message_timestamp=TS)
        r1=await row(db,one); r1["id"]=2; r1["fact"]="unique X text"          # conflict -> deletes id 1
        r2=dict(r1); r2["id"]=1; r2["fact"]="fresh Y text"                     # re-creates id 1 new text
        p=tmp/"p22.jsonl"; snap(p,[r1,r2])
        n=await drj.restore_user_snapshot(db,p)
        facts=await sc(db,"SELECT COUNT(*) FROM graph_facts")
        docsize=await sc(db,"SELECT COUNT(*) FROM graph_facts_fts_docsize")
        orphan=await sc(db,"SELECT COUNT(*) FROM graph_facts_fts_docsize WHERE rowid NOT IN (SELECT id FROM graph_facts)")
        missing=await sc(db,"SELECT COUNT(*) FROM graph_facts WHERE id NOT IN (SELECT rowid FROM graph_facts_fts_docsize)")
        mx=await match(db,"unique"); my=await match(db,"fresh")
        got={(int(r["id"]),str(r["fact"])) for r in [await row(db,1), await row(db,2)] if r}
        rec("P22_chained_unique_churn", n==2 and (facts,docsize,orphan,missing)==(2,2,0,0)
            and mx==[2] and my==[1] and got=={(1,"fresh Y text"),(2,"unique X text")},
            f"returned={n} counts=({facts},{docsize},{orphan},{missing}) match_unique={mx} match_fresh={my} rows={sorted(got)}")
    finally:
        await db.close()

    # P23: duplicate ids in snapshot (last wins) - no duplicate docsize
    db=DatabaseService(str(tmp/"p23.db")); await db.initialize()
    try:
        p=tmp/"p23.jsonl"; base={"chat_id":CHAT,"origin":"chat_history","expires_at":None,"created_at":TS}
        snap(p,[dict(base,id=5,fact="dupe first text"),dict(base,id=5,fact="dupe second text")])
        n=await drj.restore_user_snapshot(db,p)
        facts=await sc(db,"SELECT COUNT(*) FROM graph_facts"); docsize=await sc(db,"SELECT COUNT(*) FROM graph_facts_fts_docsize")
        rec("P23_duplicate_ids_last_wins", n==2 and facts==1 and docsize==1
            and await match(db,"first")==[] and await match(db,"second")==[5],
            f"returned={n} facts={facts} docsize={docsize} match_first={await match(db,'first')} match_second={await match(db,'second')}")
    finally:
        await db.close()

asyncio.run(main(sys.argv[1]))
print("SUMMARY:", sum(OUT), "pass /", len(OUT), "probes")
