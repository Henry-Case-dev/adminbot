import asyncio, hashlib, json, os, sys, traceback
from pathlib import Path
import manage
from services.database import DatabaseService
from services import dossier_rebuild_jobs as drj
from services import memory_rebuild as mr

CHAT = -100777
TS = 1_700_000_000
OUT = []

def rec(name, ok, detail=""):
    OUT.append({"probe": name, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} | {detail}")

async def newdb(path):
    db = DatabaseService(str(path)); await db.initialize(); return db

async def scalar(db, sql, params=()):
    c = await db.db.execute(sql, params); r = await c.fetchone()
    return r[0] if r else None

async def match_ids(db, term):
    c = await db.db.execute("SELECT rowid FROM graph_facts_fts WHERE graph_facts_fts MATCH ? ORDER BY rowid", (f'"{term}"*',))
    return [int(r[0]) for r in await c.fetchall()]

async def row(db, fid):
    c = await db.db.execute("SELECT * FROM graph_facts WHERE id=?", (fid,))
    r = await c.fetchone(); return dict(r) if r else None

def snap(path, rows):
    Path(path).write_text("\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in rows) + "\n", encoding="utf-8")

def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()

async def counts(db):
    f = await scalar(db, "SELECT COUNT(*) FROM graph_facts")
    d = await scalar(db, "SELECT COUNT(*) FROM graph_facts_fts_docsize")
    o = await scalar(db, "SELECT COUNT(*) FROM graph_facts_fts_docsize WHERE rowid NOT IN (SELECT id FROM graph_facts)")
    m = await scalar(db, "SELECT COUNT(*) FROM graph_facts WHERE id NOT IN (SELECT rowid FROM graph_facts_fts_docsize)")
    return f, d, o, m

async def main(tmp):
    tmp = Path(tmp)
    # ---------- P1: repeated restore with identical snapshot ----------
    db = await newdb(tmp/"p1.db")
    try:
        a = await db.insert_graph_fact(CHAT, "alpha token one", "chat_history", None)
        b = await db.insert_graph_fact(CHAT, "beta token two", "history_import", None, message_timestamp=TS)
        rb = await row(db, b); rb["id"] = 800001
        p = tmp/"p1.jsonl"; snap(p, [rb, await row(db, a)])
        r1 = await drj.restore_user_snapshot(db, p)
        c1 = await counts(db); ids1 = sorted(await match_ids(db, "beta"))
        r2 = await drj.restore_user_snapshot(db, p)
        c2 = await counts(db); ids2 = sorted(await match_ids(db, "beta"))
        r3 = await drj.restore_user_snapshot(db, p)
        c3 = await counts(db); ids3 = sorted(await match_ids(db, "beta"))
        rec("P1_repeat_restore_idempotent",
            r1 == r2 == r3 == 2 and c1 == c2 == c3 and c1[0] == c1[1] and c1[2] == c1[3] == 0
            and ids1 == ids2 == ids3 == [800001],
            f"returned={r1},{r2},{r3} counts(f,d,orph,miss)={c1},{c2},{c3} match_beta={ids1},{ids2},{ids3}")
    finally:
        await db.close()

    # ---------- P2: delete after repair does not come back via MATCH ----------
    db = await newdb(tmp/"p2.db")
    try:
        a = await db.insert_graph_fact(CHAT, "gamma token three", "chat_history", None)
        await db.db.execute("INSERT INTO graph_facts_fts(rowid,fact) VALUES (?,?)", (999999, "phantom zzz"))
        await db.db.commit()
        rep = await mr.repair_graph_facts_fts(db)
        before_del = await match_ids(db, "gamma")
        await db.delete_graph_fact(a)
        c = await counts(db)
        rec("P2_delete_after_repair",
            rep["rebuilt"] is True and rep["after"]["ok"] is True
            and before_del == [a] and await match_ids(db, "gamma") == [] and await match_ids(db, "phantom") == []
            and c == (0, 0, 0, 0),
            f"rebuilt={rep['rebuilt']} pre_match={before_del} post_match={await match_ids(db,'gamma')} counts={c}")
    finally:
        await db.close()

    # ---------- P3: repair on healthy DB is a no-op (hash before/after) ----------
    dbp = tmp/"p3.db"
    db = await newdb(dbp)
    try:
        await db.insert_graph_fact(CHAT, "delta token four", "chat_history", None)
        await db.insert_graph_fact(CHAT, "epsilon token five", "chat_history", None)
        await db.close()
        db = DatabaseService(str(dbp)); await db.initialize_existing()
        h1 = sha(dbp)
        rep = await mr.repair_graph_facts_fts(db)
        h2 = sha(dbp)
        rec("P3_repair_noop_on_healthy_db",
            rep["rebuilt"] is False and rep["before"] == rep["after"] and h1 == h2,
            f"rebuilt={rep['rebuilt']} before_ok={rep['before']['ok']} hash_equal={h1==h2} sha={h1[:16]}")
    finally:
        await db.close()

    # ---------- P4: UNIQUE conflict vs foreign id, two pre-existing rows ----------
    db = await newdb(tmp/"p4.db")
    try:
        a = await db.insert_graph_fact(CHAT, "zeta marker old", "history_import", None, message_timestamp=TS)
        keep = await db.insert_graph_fact(CHAT, "eta keeper", "history_import", None, message_timestamp=TS+50)
        ra = await row(db, a); ra["id"] = 700007
        p = tmp/"p4.jsonl"; snap(p, [ra])
        n = await drj.restore_user_snapshot(db, p)
        c = await counts(db)
        zeta = await match_ids(db, "zeta"); eta = await match_ids(db, "eta")
        txt = (await row(db, 700007))["fact"]
        rec("P4_unique_conflict_no_orphan_no_stale_tokens",
            n == 1 and c == (2, 2, 0, 0) and zeta == [700007] and eta == [keep]
            and await row(db, a) is None and txt.startswith("zeta"),
            f"restored={n} counts={c} zeta_match={zeta} eta_match={eta} old_id_gone={await row(db,a) is None}")
    finally:
        await db.close()

    # ---------- P5: atomicity - content insert fails mid-loop ----------
    dbp = tmp/"p5.db"; db = await newdb(dbp)
    try:
        a = await db.insert_graph_fact(CHAT, "theta base fact", "chat_history", None)
        ra = await row(db, a); ra["id"] = 600006
        bad = dict(ra); bad["id"] = 600007; bad["fact"] = None   # NOT NULL violation
        p = tmp/"p5.jsonl"; snap(p, [ra, bad])
        err = None
        try:
            await drj.restore_user_snapshot(db, p)
        except Exception as exc:
            err = type(exc).__name__
        c = await counts(db)
        rec("P5_atomicity_content_failure_rolls_back",
            err is not None and c == (1, 1, 0, 0) and await row(db, a) is not None
            and await row(db, 600006) is None and await match_ids(db, "theta") == [a],
            f"raised={err} counts={c} original_kept={await row(db,a) is not None} partial_absent={await row(db,600006) is None}")
    finally:
        await db.close()

    # ---------- P6: atomicity - FTS phase fails after content writes ----------
    db = await newdb(tmp/"p6.db")
    orig = drj._fts_insert_tokens
    try:
        a = await db.insert_graph_fact(CHAT, "iota original text", "chat_history", None)
        ra = await row(db, a); ra["fact"] = "kappa replacement text"
        p = tmp/"p6.jsonl"; snap(p, [ra])
        def boom(*_a, **_k):
            raise RuntimeError("injected_fts_failure")
        drj._fts_insert_tokens = boom
        err = None
        try:
            await drj.restore_user_snapshot(db, p)
        except Exception as exc:
            err = type(exc).__name__
        drj._fts_insert_tokens = orig
        c = await counts(db)
        text = (await row(db, a))["fact"]
        old_match = await match_ids(db, "iota"); new_match = await match_ids(db, "kappa")
        rec("P6_atomicity_fts_failure_rolls_back_both",
            err == "RuntimeError" and text.startswith("iota") and c == (1, 1, 0, 0)
            and old_match == [a] and new_match == [],
            f"raised={err} text_rolled_back={text.startswith('iota')} counts={c} old_match={old_match} new_match={new_match}")
    finally:
        drj._fts_insert_tokens = orig
        await db.close()

    # ---------- P7/P8: read-only inspect honesty ----------
    dbp = tmp/"p7.db"
    db = await newdb(dbp)
    try:
        await db.insert_graph_fact(CHAT, "lambda fact text", "chat_history", None)
        await db.db.execute("INSERT INTO graph_facts_fts(rowid,fact) VALUES (?,?)", (424242, "phantom ro"))
        await db.db.commit()
    finally:
        await db.close()
    h1 = sha(dbp); wal = [x.name for x in tmp.glob("p7.db*") if x.suffix in (".db-wal", ".db-shm")]
    ro = DatabaseService(str(dbp)); await ro.initialize_readonly()
    try:
        rep = await mr.inspect_graph_facts_fts(ro)
        h2 = sha(dbp)
        rec("P7_readonly_inspect_skips_write_and_reports",
            rep["fts_integrity"] == "skipped_readonly" and rep["ok"] is False
            and rep["orphan_docsize"] == 1 and h1 == h2,
            f"fts_integrity={rep['fts_integrity']} ok={rep['ok']} orphan={rep['orphan_docsize']} hash_equal={h1==h2} db_integrity={rep['db_integrity']}")
    finally:
        await ro.close()

    dbp2 = tmp/"p8.db"; db = await newdb(dbp2)
    try:
        await db.insert_graph_fact(CHAT, "mu healthy fact", "chat_history", None)
    finally:
        await db.close()
    ro = DatabaseService(str(dbp2)); await ro.initialize_readonly()
    try:
        rep = await mr.inspect_graph_facts_fts(ro)
        rec("P8_readonly_inspect_healthy",
            rep["fts_integrity"] == "skipped_readonly" and rep["ok"] is True,
            f"fts_integrity={rep['fts_integrity']} ok={rep['ok']} facts={rep['facts']} docsize={rep['docsize']} db_integrity={rep['db_integrity']}")
    finally:
        await ro.close()

    # ---------- P10: dossier portrait direct INSERT path ----------
    db = await newdb(tmp/"p10.db")
    try:
        await db.db.execute(
            "INSERT INTO mca_dossier_generations (generation_id, chat_id, subject_ref_id, state, extractor_version, created_at) VALUES (?,?,?,?,?,?)",
            ("gen-probe-1", CHAT, 555, "building", "probe", TS))
        await db.db.commit()
        await db.insert_dossier_staging_item("gen-probe-1", "portrait", subject_ref_id=555,
                                             payload={"target_user": "Maria", "portrait": "Maria likes morning coffee"},
                                             now=TS)
        out = await db.activate_dossier_generation("gen-probe-1", now=TS)
        c = await counts(db)
        m = await match_ids(db, "morning")
        rep = await mr.inspect_graph_facts_fts(db)
        rec("P10_dossier_portrait_writes_fts",
            out.get("applied") == 1 and c[0] == 1 and c[1] == 1 and m != [] and rep["ok"] is True,
            f"applied={out.get('applied')} counts(facts,docsize,orph,miss)={c} match_morning={m} inspect_ok={rep['ok']}")
    finally:
        await db.close()

    # ---------- P9: fts-check on missing DB file ----------
    missing = tmp/"absent.db"
    rc = manage.main(["memory", "fts-check", "--db", str(missing)])
    rec("P9_fts_check_missing_db_no_create", rc == 1 and not missing.exists(), f"rc={rc} file_created={missing.exists()}")

asyncio.run(main(sys.argv[1]))
print("SUMMARY:", sum(1 for o in OUT if o["ok"]), "pass /", len(OUT), "probes")
