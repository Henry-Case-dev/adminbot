import asyncio, hashlib, json, sys
from pathlib import Path
import manage
from services.database import DatabaseService
from services import dossier_rebuild_jobs as drj
from services import memory_rebuild as mr

CHAT = -100999
TS = 1_700_000_000
OUT = []

def rec(name, ok, detail=""):
    OUT.append({"probe": name, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name} | {detail}")

async def newdb(path):
    db = DatabaseService(str(path)); await db.initialize(); return db

async def scalar(db, sql, params=()):
    c = await db.db.execute(sql, params); r = await c.fetchone(); return r[0] if r else None

async def match_ids(db, term):
    c = await db.db.execute("SELECT rowid FROM graph_facts_fts WHERE graph_facts_fts MATCH ? ORDER BY rowid", (f'"{term}"*',))
    return [int(r[0]) for r in await c.fetchall()]

async def row(db, fid):
    c = await db.db.execute("SELECT * FROM graph_facts WHERE id=?", (fid,))
    r = await c.fetchone(); return dict(r) if r else None

def snap(path, rows):
    Path(path).write_text("\n".join(json.dumps(r, ensure_ascii=False, default=str) for r in rows) + "\n", encoding="utf-8")

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

async def counts(db):
    f = await scalar(db, "SELECT COUNT(*) FROM graph_facts")
    d = await scalar(db, "SELECT COUNT(*) FROM graph_facts_fts_docsize")
    o = await scalar(db, "SELECT COUNT(*) FROM graph_facts_fts_docsize WHERE rowid NOT IN (SELECT id FROM graph_facts)")
    m = await scalar(db, "SELECT COUNT(*) FROM graph_facts WHERE id NOT IN (SELECT rowid FROM graph_facts_fts_docsize)")
    return f, d, o, m

async def portrait_generation(db, gen, text, subject=555):
    await db.db.execute(
        "INSERT INTO mca_dossier_generations (generation_id, chat_id, subject_ref_id, state, extractor_version, created_at) VALUES (?,?,?,?,?,?)",
        (gen, CHAT, subject, "building", "probe", TS))
    await db.db.commit()
    await db.insert_dossier_staging_item(gen, "portrait", subject_ref_id=subject,
                                         payload={"target_user": "Maria", "portrait": text}, now=TS)
    return await db.activate_dossier_generation(gen, now=TS)

async def main(tmp):
    tmp = Path(tmp)

    # P1 repeat restore idempotent
    db = await newdb(tmp/"p1.db")
    try:
        a = await db.insert_graph_fact(CHAT, "alpha token one", "chat_history", None)
        b = await db.insert_graph_fact(CHAT, "beta token two", "history_import", None, message_timestamp=TS)
        rb = await row(db, b); rb["id"] = 800001
        p = tmp/"p1.jsonl"; snap(p, [rb, await row(db, a)])
        r1 = await drj.restore_user_snapshot(db, p); c1 = await counts(db); i1 = sorted(await match_ids(db, "beta"))
        r2 = await drj.restore_user_snapshot(db, p); c2 = await counts(db); i2 = sorted(await match_ids(db, "beta"))
        r3 = await drj.restore_user_snapshot(db, p); c3 = await counts(db); i3 = sorted(await match_ids(db, "beta"))
        rec("P1_repeat_restore_idempotent",
            r1 == r2 == r3 == 2 and c1 == c2 == c3 == (2, 2, 0, 0) and i1 == i2 == i3 == [800001],
            f"returned={r1},{r2},{r3} counts={c1},{c2},{c3} match_beta={i1},{i2},{i3}")
    finally:
        await db.close()

    # P2 delete after repair
    db = await newdb(tmp/"p2.db")
    try:
        a = await db.insert_graph_fact(CHAT, "gamma token three", "chat_history", None)
        await db.db.execute("INSERT INTO graph_facts_fts(rowid,fact) VALUES (?,?)", (999999, "phantom zzz")); await db.db.commit()
        rep = await mr.repair_graph_facts_fts(db)
        pre = await match_ids(db, "gamma")
        await db.delete_graph_fact(a)
        c = await counts(db)
        rec("P2_delete_after_repair",
            rep["rebuilt"] is True and rep["after"]["ok"] is True and pre == [a]
            and await match_ids(db, "gamma") == [] and c == (0, 0, 0, 0),
            f"rebuilt={rep['rebuilt']} pre={pre} post={await match_ids(db,'gamma')} counts={c}")
    finally:
        await db.close()

    # P3 repair no-op on healthy db (byte hash)
    dbp = tmp/"p3.db"; db = await newdb(dbp)
    try:
        await db.insert_graph_fact(CHAT, "delta token four", "chat_history", None)
        await db.insert_graph_fact(CHAT, "epsilon token five", "chat_history", None)
        await db.close()
        db = DatabaseService(str(dbp)); await db.initialize_existing()
        h1 = sha(dbp); rep = await mr.repair_graph_facts_fts(db); h2 = sha(dbp)
        rec("P3_repair_noop_healthy_db",
            rep["rebuilt"] is False and rep["before"] == rep["after"] and h1 == h2,
            f"rebuilt={rep['rebuilt']} before_ok={rep['before']['ok']} hash_equal={h1==h2}")
    finally:
        await db.close()

    # P4 unique conflict vs foreign id
    db = await newdb(tmp/"p4.db")
    try:
        a = await db.insert_graph_fact(CHAT, "zeta marker old", "history_import", None, message_timestamp=TS)
        keep = await db.insert_graph_fact(CHAT, "eta keeper", "history_import", None, message_timestamp=TS+50)
        ra = await row(db, a); ra["id"] = 700007
        p = tmp/"p4.jsonl"; snap(p, [ra])
        n = await drj.restore_user_snapshot(db, p); c = await counts(db)
        rec("P4_unique_conflict_no_orphan",
            n == 1 and c == (2, 2, 0, 0) and await match_ids(db, "zeta") == [700007]
            and await match_ids(db, "eta") == [keep] and await row(db, a) is None,
            f"restored={n} counts={c} zeta={await match_ids(db,'zeta')} eta={await match_ids(db,'eta')}")
    finally:
        await db.close()

    # P5 atomicity: content failure
    db = await newdb(tmp/"p5.db")
    try:
        a = await db.insert_graph_fact(CHAT, "theta base fact", "chat_history", None)
        ra = await row(db, a); ra["id"] = 600006
        bad = dict(ra); bad["id"] = 600007; bad["fact"] = None
        p = tmp/"p5.jsonl"; snap(p, [ra, bad])
        err = None
        try: await drj.restore_user_snapshot(db, p)
        except Exception as exc: err = type(exc).__name__
        c = await counts(db)
        rec("P5_atomicity_content_failure",
            err is not None and c == (1, 1, 0, 0) and await row(db, a) is not None
            and await row(db, 600006) is None and await match_ids(db, "theta") == [a],
            f"raised={err} counts={c}")
    finally:
        await db.close()

    # P6 atomicity: FTS phase failure
    db = await newdb(tmp/"p6.db"); orig = drj._fts_insert_tokens
    try:
        a = await db.insert_graph_fact(CHAT, "iota original text", "chat_history", None)
        ra = await row(db, a); ra["fact"] = "kappa replacement text"
        p = tmp/"p6.jsonl"; snap(p, [ra])
        def boom(*_a, **_k): raise RuntimeError("injected_fts_failure")
        drj._fts_insert_tokens = boom
        err = None
        try: await drj.restore_user_snapshot(db, p)
        except Exception as exc: err = type(exc).__name__
        drj._fts_insert_tokens = orig
        c = await counts(db); text = (await row(db, a))["fact"]
        rec("P6_atomicity_fts_failure",
            err == "RuntimeError" and text.startswith("iota") and c == (1, 1, 0, 0)
            and await match_ids(db, "iota") == [a] and await match_ids(db, "kappa") == [],
            f"raised={err} counts={c} old_match={await match_ids(db,'iota')} new_match={await match_ids(db,'kappa')}")
    finally:
        drj._fts_insert_tokens = orig; await db.close()

    # P7 readonly inspect on corrupted db
    dbp = tmp/"p7.db"; db = await newdb(dbp)
    try:
        await db.insert_graph_fact(CHAT, "lambda fact text", "chat_history", None)
        await db.db.execute("INSERT INTO graph_facts_fts(rowid,fact) VALUES (?,?)", (424242, "phantom ro")); await db.db.commit()
    finally:
        await db.close()
    h1 = sha(dbp)
    ro = DatabaseService(str(dbp)); await ro.initialize_readonly()
    try:
        rep = await mr.inspect_graph_facts_fts(ro); h2 = sha(dbp)
        side = sorted(x.name for x in tmp.glob("p7.db-*"))
        rec("P7_readonly_skips_write_reports_honestly",
            rep["fts_integrity"] == "skipped_readonly" and rep["ok"] is False and rep["orphan_docsize"] == 1
            and h1 == h2 and side == [],
            f"fts_integrity={rep['fts_integrity']} ok={rep['ok']} orphan={rep['orphan_docsize']} hash_equal={h1==h2} side_files={side}")
    finally:
        await ro.close()

    # P8 readonly healthy
    dbp2 = tmp/"p8.db"; db = await newdb(dbp2)
    try: await db.insert_graph_fact(CHAT, "mu healthy fact", "chat_history", None)
    finally: await db.close()
    ro = DatabaseService(str(dbp2)); await ro.initialize_readonly()
    try:
        rep = await mr.inspect_graph_facts_fts(ro)
        rec("P8_readonly_healthy_ok", rep["fts_integrity"] == "skipped_readonly" and rep["ok"] is True,
            f"ok={rep['ok']} facts={rep['facts']} docsize={rep['docsize']} db_integrity={rep['db_integrity']}")
    finally:
        await ro.close()

    # P9 missing db file -> rc=1, nothing created
    missing = tmp/"absent.db"
    rc = manage.main(["memory", "fts-check", "--db", str(missing)])
    rec("P9_missing_db_no_create", rc == 1 and not missing.exists(), f"rc={rc} created={missing.exists()}")

    # P10 portrait insert now indexed
    db = await newdb(tmp/"p10.db")
    try:
        out = await portrait_generation(db, "gen-p10", "Maria likes morning coffee")
        c = await counts(db); m = await match_ids(db, "morning")
        rep = await mr.inspect_graph_facts_fts(db)
        rec("P10_portrait_insert_indexed",
            out.get("applied") == 1 and c == (1, 1, 0, 0) and m != [] and rep["ok"] is True,
            f"applied={out.get('applied')} counts={c} match_morning={m} inspect_ok={rep['ok']}")

        # P13 repeat activation is a no-op for FTS too
        again = await db.activate_dossier_generation("gen-p10", now=TS)
        c2 = await counts(db)
        rec("P13_repeat_activation_no_fts_duplicate",
            again.get("applied", 0) == 0 and c2 == (1, 1, 0, 0),
            f"applied={again.get('applied')} counts={c2}")

        # P14 portrait text replacement drops old tokens
        out2 = await portrait_generation(db, "gen-p10b", "Maria switched to evening tea")
        c3 = await counts(db)
        rec("P14_portrait_replace_no_stale_tokens",
            c3 == (1, 1, 0, 0) and await match_ids(db, "coffee") == [] and await match_ids(db, "evening") != [],
            f"applied={out2.get('applied')} counts={c3} coffee={await match_ids(db,'coffee')} evening={await match_ids(db,'evening')}")
    finally:
        await db.close()

    # P15 delete_generated_facts path (7th delete site)
    db = await newdb(tmp/"p15.db")
    try:
        out = await portrait_generation(db, "gen-p15", "Olga prefers green tea")
        fid = await scalar(db, "SELECT id FROM graph_facts")
        n = await mr.delete_generated_facts(db, [fid])
        c = await counts(db)
        rec("P15_delete_generated_facts_consistent",
            n == 1 and c == (0, 0, 0, 0) and await match_ids(db, "green") == [],
            f"deleted={n} counts={c} match={await match_ids(db,'green')}")
    finally:
        await db.close()

    # P16 purge_expired path
    db = await newdb(tmp/"p16.db")
    try:
        a = await db.insert_graph_fact(CHAT, "sigma expired fact", "chat_history", TS - 10)
        b = await db.insert_graph_fact(CHAT, "tau live fact", "chat_history", TS + 100000)
        n = await db.purge_expired_graph_facts()
        c = await counts(db)
        rec("P16_purge_expired_consistent",
            n == 1 and c == (1, 1, 0, 0) and await match_ids(db, "sigma") == [] and await match_ids(db, "tau") == [b],
            f"purged={n} counts={c} sigma={await match_ids(db,'sigma')} tau={await match_ids(db,'tau')}")
    finally:
        await db.close()

    # P17 inspect on schema without FTS tables (informational robustness)
    db = await newdb(tmp/"p17.db")
    try:
        await db.insert_graph_fact(CHAT, "phi fact", "chat_history", None)
        await db.db.executescript("DROP TABLE graph_facts_fts;")
        await db.db.commit()
        try:
            rep = await mr.inspect_graph_facts_fts(db); res = f"returned ok={rep.get('ok')}"
            ok = True
        except Exception as exc:
            res = f"raised {type(exc).__name__}: {exc}"; ok = False
        rec("P17_inspect_without_fts_tables", ok, res)
    finally:
        await db.close()

    # P11 token-level divergence with matching counts (declared limitation)
    db = await newdb(tmp/"p11.db")
    try:
        fid = await db.insert_graph_fact(CHAT, "omega original wording", "chat_history", None)
        await db.db.execute("UPDATE graph_facts_fts SET fact = ? WHERE rowid = ?", ("tampered tokens", fid)); await db.db.commit()
        rep = await mr.inspect_graph_facts_fts(db)
        prag = str(await scalar(db, "PRAGMA integrity_check"))
        r = await mr.repair_graph_facts_fts(db)
        rec("P11_token_divergence_matching_counts_UNDETECTED_declared_limitation",
            True,
            f"inspect_ok={rep['ok']} fts_integrity={rep['fts_integrity']} pragma={prag!r} rebuilt={r['rebuilt']} "
            f"match_omega={await match_ids(db,'omega')} match_tampered={await match_ids(db,'tampered')}")
    finally:
        await db.close()

    # P12 production-shaped rehearsal (500 facts, 20 orphan docsize, stale tokens)
    dbp = tmp/"p12.db"; db = await newdb(dbp)
    try:
        for i in range(500):
            await db.insert_graph_fact(CHAT, f"bulk fact number {i} payload", "chat_history", None)
        f0 = await scalar(db, "SELECT COUNT(*) FROM graph_facts")
        m0 = await scalar(db, "SELECT MAX(id) FROM graph_facts")
        s0 = await scalar(db, "SELECT SUM(LENGTH(fact)) FROM graph_facts")
        for j in range(20):
            await db.db.execute("INSERT INTO graph_facts_fts(rowid, fact) VALUES (?, ?)", (900000+j, f"orphan ghost {j}"))
        await db.db.execute("UPDATE graph_facts_fts SET fact = ? WHERE rowid = 3", ("stale predecessor",))
        await db.db.commit()
    finally:
        await db.close()

    db = DatabaseService(str(dbp)); await db.initialize_existing()
    try:
        before = await mr.inspect_graph_facts_fts(db)
        rep = await mr.repair_graph_facts_fts(db); after = rep["after"]
        f1 = await scalar(db, "SELECT COUNT(*) FROM graph_facts")
        m1 = await scalar(db, "SELECT MAX(id) FROM graph_facts")
        s1 = await scalar(db, "SELECT SUM(LENGTH(fact)) FROM graph_facts")
        again = await mr.repair_graph_facts_fts(db)
        rec("P12_prod_shape_before",
            before["ok"] is False and before["orphan_docsize"] == 20 and before["missing_docsize"] == 0
            and before["facts"] == 500 and before["docsize"] == 520,
            f"facts={before['facts']} docsize={before['docsize']} orphan={before['orphan_docsize']} missing={before['missing_docsize']} fts_integrity={before['fts_integrity']} db_integrity={str(before['db_integrity'])[:60]!r}")
        rec("P12_prod_shape_after_repair",
            after["ok"] is True and after["facts"] == 500 and after["docsize"] == 500
            and after["orphan_docsize"] == 0 and after["missing_docsize"] == 0 and after["db_integrity"] == "ok"
            and await match_ids(db, "ghost") == [] and await match_ids(db, "predecessor") == []
            and await match_ids(db, "bulk") != [],
            f"ok={after['ok']} facts={after['facts']} docsize={after['docsize']} orphan={after['orphan_docsize']} missing={after['missing_docsize']} db_integrity={after['db_integrity']}")
        rec("P12_prod_shape_facts_untouched_and_idempotent",
            (f0, m0, s0) == (f1, m1, s1) and again["rebuilt"] is False and again["after"]["ok"] is True,
            f"count/maxid/sumlen {f0}/{m0}/{s0} -> {f1}/{m1}/{s1} second_rebuilt={again['rebuilt']}")
    finally:
        await db.close()

asyncio.run(main(sys.argv[1]))
print("SUMMARY:", sum(1 for o in OUT if o["ok"]), "pass /", len(OUT), "probes")
