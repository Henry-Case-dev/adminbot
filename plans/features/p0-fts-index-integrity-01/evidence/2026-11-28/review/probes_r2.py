import asyncio, hashlib, sys
from pathlib import Path
from services.database import DatabaseService
from services import memory_rebuild as mr

CHAT = -100888
TS = 1_700_000_000
OUT = []

def rec(name, ok, detail=""):
    OUT.append(bool(ok)); print(f"[{'PASS' if ok else 'FAIL'}] {name} | {detail}")

async def scalar(db, sql, params=()):
    c = await db.db.execute(sql, params); r = await c.fetchone(); return r[0] if r else None

async def match_ids(db, term):
    c = await db.db.execute("SELECT rowid FROM graph_facts_fts WHERE graph_facts_fts MATCH ? ORDER BY rowid", (f'"{term}"*',))
    return [int(r[0]) for r in await c.fetchall()]

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

async def main(tmp):
    tmp = Path(tmp)

    # P11: token-level divergence with matching counts must be detected
    dbp = tmp/"p11.db"; db = DatabaseService(str(dbp)); await db.initialize()
    try:
        fid = await db.insert_graph_fact(CHAT, "omega original wording", "chat_history", None)
        await db.db.execute("UPDATE graph_facts_fts SET fact = ? WHERE rowid = ?", ("tampered tokens", fid))
        await db.db.commit()
        rep = await mr.inspect_graph_facts_fts(db)
        pragma = await scalar(db, "PRAGMA integrity_check")
        r = await mr.repair_graph_facts_fts(db)
        rec("P11_token_level_divergence_detected_and_repaired",
            rep["ok"] is False and rep["orphan_docsize"] == 0 and rep["missing_docsize"] == 0
            and rep["facts"] == rep["docsize"] and rep["fts_integrity"].startswith("error")
            and r["rebuilt"] is True and r["after"]["ok"] is True
            and await match_ids(db, "omega") == [fid] and await match_ids(db, "tampered") == [],
            f"before_ok={rep['ok']} fts_integrity={rep['fts_integrity']} counts=({rep['facts']},{rep['docsize']}) pragma={str(pragma)[:60]!r} rebuilt={r['rebuilt']} after_ok={r['after']['ok']} match_omega={await match_ids(db,'omega')} match_tampered={await match_ids(db,'tampered')}")
    finally:
        await db.close()

    # P12: production-shaped rehearsal (many rows, 20 orphan docsize, stale tokens)
    dbp = tmp/"p12.db"; db = DatabaseService(str(dbp)); await db.initialize()
    try:
        for i in range(500):
            await db.insert_graph_fact(CHAT, f"bulk fact number {i} payload", "chat_history", None)
        f0 = await scalar(db, "SELECT COUNT(*) FROM graph_facts")
        maxid0 = await scalar(db, "SELECT MAX(id) FROM graph_facts")
        c = await db.db.execute("SELECT id, fact FROM graph_facts ORDER BY id LIMIT 7")
        sample0 = [(int(r[0]), str(r[1])) for r in await c.fetchall()]
        for j in range(20):
            await db.db.execute("INSERT INTO graph_facts_fts(rowid, fact) VALUES (?, ?)", (900000+j, f"orphan ghost {j}"))
        await db.db.execute("UPDATE graph_facts_fts SET fact = ? WHERE rowid = 3", ("stale predecessor",))
        await db.db.commit()
    finally:
        await db.close()

    db = DatabaseService(str(dbp)); await db.initialize_existing()
    try:
        h0 = sha(dbp)
        before = await mr.inspect_graph_facts_fts(db)
        prag = before["db_integrity"]
        rep = await mr.repair_graph_facts_fts(db)
        after = rep["after"]
        f1 = await scalar(db, "SELECT COUNT(*) FROM graph_facts")
        maxid1 = await scalar(db, "SELECT MAX(id) FROM graph_facts")
        c = await db.db.execute("SELECT id, fact FROM graph_facts ORDER BY id LIMIT 7")
        sample1 = [(int(r[0]), str(r[1])) for r in await c.fetchall()]
        again = await mr.repair_graph_facts_fts(db)
        rec("P12_production_shape_before_repair",
            before["ok"] is False and before["orphan_docsize"] == 20 and before["missing_docsize"] == 0
            and before["fts_integrity"].startswith("error") and "graph_facts_fts" in str(prag),
            f"facts={before['facts']} docsize={before['docsize']} orphan={before['orphan_docsize']} fts_integrity={before['fts_integrity']} db_integrity={str(prag)[:70]!r}")
        rec("P12_repair_heals_and_preserves_facts",
            after["ok"] is True and after["facts"] == after["docsize"] == after["orphan_docsize"] == 0 or False,
            f"after_ok={after['ok']} counts=({after['facts']},{after['docsize']},{after['orphan_docsize']},{after['missing_docsize']}) db_integrity={after['db_integrity']}")
        rec("P12_repair_does_not_touch_graph_facts",
            f0 == f1 and maxid0 == maxid1 and sample0 == sample1 and again["rebuilt"] is False,
            f"facts {f0}->{f1} maxid {maxid0}->{maxid1} sample_equal={sample0==sample1} second_rebuilt={again['rebuilt']} match_orphan={await match_ids(db,'ghost')} match_stale={await match_ids(db,'predecessor')}")
    finally:
        await db.close()

asyncio.run(main(sys.argv[1]))
print("SUMMARY:", sum(OUT), "pass /", len(OUT), "probes")
