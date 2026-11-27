import asyncio, hashlib, sys
from pathlib import Path
from services.database import DatabaseService
from services import memory_rebuild as mr

CHAT = -100555
TS = 1_700_000_000
OUT = []

def rec(name, ok, detail=""):
    OUT.append(bool(ok)); print(f"[{'PASS' if ok else 'FAIL'}] {name} | {detail}")

async def scalar(db, sql, params=()):
    c = await db.db.execute(sql, params); r = await c.fetchone(); return r[0] if r else None

async def match_ids(db, term):
    c = await db.db.execute("SELECT rowid FROM graph_facts_fts WHERE graph_facts_fts MATCH ? ORDER BY rowid", (f'"{term}"*',))
    return [int(r[0]) for r in await c.fetchall()]

def hashes(p):
    base = Path(p)
    out = {}
    for f in sorted(base.parent.glob(base.name + "*")):
        out[f.name] = hashlib.sha256(f.read_bytes()).hexdigest()
    return out

async def counts(db):
    f = await scalar(db, "SELECT COUNT(*) FROM graph_facts")
    d = await scalar(db, "SELECT COUNT(*) FROM graph_facts_fts_docsize")
    o = await scalar(db, "SELECT COUNT(*) FROM graph_facts_fts_docsize WHERE rowid NOT IN (SELECT id FROM graph_facts)")
    m = await scalar(db, "SELECT COUNT(*) FROM graph_facts WHERE id NOT IN (SELECT rowid FROM graph_facts_fts_docsize)")
    return f, d, o, m

async def main(tmp):
    tmp = Path(tmp)

    # P7b: read-only check must not modify db or sidecar files (rollback journal mode)
    dbp = tmp/"p7b.db"
    db = DatabaseService(str(dbp)); await db.initialize()
    try:
        await db.insert_graph_fact(CHAT, "lambda fact text", "chat_history", None)
        await db.db.execute("INSERT INTO graph_facts_fts(rowid,fact) VALUES (?,?)", (424242, "phantom ro"))
        await db.db.commit()
        await db.db.execute("PRAGMA journal_mode=DELETE")
    finally:
        await db.close()
    await asyncio.sleep(0.2)
    h1 = hashes(dbp)
    ro = DatabaseService(str(dbp)); await ro.initialize_readonly()
    try:
        rep = await mr.inspect_graph_facts_fts(ro)
    finally:
        await ro.close()
    await asyncio.sleep(0.2)
    h2 = hashes(dbp)
    rec("P7b_readonly_check_leaves_files_untouched",
        h1 == h2 and rep["fts_integrity"] == "skipped_readonly" and rep["ok"] is False,
        f"files_equal={h1==h2} names={sorted(h2)} fts_integrity={rep['fts_integrity']} orphan={rep['orphan_docsize']}")

    # P16b: purge_expired with old confirmation -> FTS consistent
    db = DatabaseService(str(tmp/"p16b.db")); await db.initialize()
    try:
        a = await db.insert_graph_fact(CHAT, "sigma expired fact", "chat_history", TS - 10)
        b = await db.insert_graph_fact(CHAT, "tau live fact", "chat_history", TS + 100000)
        await db.db.execute("UPDATE graph_facts SET last_confirmed_at = ? WHERE id = ?", (TS - 10*86400, a))
        await db.db.commit()
        n = await db.purge_expired_graph_facts()
        c = await counts(db)
        rec("P16b_purge_expired_consistent",
            n == 1 and c == (1, 1, 0, 0) and await match_ids(db, "sigma") == [] and await match_ids(db, "tau") == [b],
            f"purged={n} counts={c} sigma={await match_ids(db,'sigma')} tau={await match_ids(db,'tau')}")
    finally:
        await db.close()

    # P18: clear_direct_dialogue
    db = DatabaseService(str(tmp/"p18.db")); await db.initialize()
    try:
        fid = await db.insert_graph_fact(CHAT, "direct reply about weather", "bot_direct_reply", None, target_user="Ann")
        n = await db.clear_direct_dialogue(CHAT, "Ann")
        c = await counts(db)
        rec("P18_clear_direct_dialogue_consistent",
            n == 1 and c == (0, 0, 0, 0) and await match_ids(db, "weather") == [],
            f"cleared={n} counts={c} match={await match_ids(db,'weather')}")
    finally:
        await db.close()

    # P19: forget_direct_facts
    db = DatabaseService(str(tmp/"p19.db")); await db.initialize()
    try:
        fid = await db.insert_graph_fact(CHAT, "direct reply about bicycles", "bot_direct_reply", None, target_user="Bob")
        n = await db.forget_direct_facts(CHAT, "Bob", "bicycles", int(time.time()) if False else 1_700_000_100)
        c = await counts(db)
        rec("P19_forget_direct_facts_consistent",
            n == 1 and c == (0, 0, 0, 0) and await match_ids(db, "bicycles") == [],
            f"forgotten={n} counts={c} match={await match_ids(db,'bicycles')}")
    finally:
        await db.close()

    # P20: forget_memory_facts
    db = DatabaseService(str(tmp/"p20.db")); await db.initialize()
    try:
        fid = await db.insert_graph_fact(CHAT, "user memory about sailing boats", "user_memory", None)
        n = await db.forget_memory_facts(CHAT, ["sailing"], now_ts=1_700_000_100)
        c = await counts(db)
        rec("P20_forget_memory_facts_consistent",
            n == 1 and c == (0, 0, 0, 0) and await match_ids(db, "sailing") == [],
            f"forgotten={n} counts={c} match={await match_ids(db,'sailing')}")
    finally:
        await db.close()

    # P21: purge_unconfirmed_graph_facts
    db = DatabaseService(str(tmp/"p21.db")); await db.initialize()
    try:
        fid = await db.insert_graph_fact(CHAT, "unconfirmed rumor about turbines", "chat_history", None, status="unconfirmed")
        n = await db.purge_unconfirmed_graph_facts(int(1_700_000_100), 0)
        c = await counts(db)
        rec("P21_purge_unconfirmed_consistent",
            n == 1 and c == (0, 0, 0, 0) and await match_ids(db, "turbines") == [],
            f"purged={n} counts={c} match={await match_ids(db,'turbines')}")
    finally:
        await db.close()

asyncio.run(main(sys.argv[1]))
print("SUMMARY:", sum(OUT), "pass /", len(OUT), "probes")
