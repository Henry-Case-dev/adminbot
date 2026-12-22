#!/usr/bin/env python3
"""Independent QRNG server-chain checks Q1-Q9 on the integrated candidate.

Read-only against candidate product code (imports it with bytecode disabled and
uses disposable /tmp/opencode SQLite DBs); no production/Telegram/IBM network.
Expected outcomes are derived from addendum §3-4, not from product tests.
"""
from __future__ import annotations
import argparse
import asyncio
import json
import pathlib
import sys
import time
import shutil

HERE = pathlib.Path(__file__).resolve().parent


class FakeClock:
    def __init__(self, start=1000.0): self.now = float(start)
    def __call__(self): return self.now
    def advance(self, s): self.now += float(s)


async def main_async(candidate: pathlib.Path, outdir: pathlib.Path):
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(candidate))
    from services import mca_random_source as mrs
    from services.database import DatabaseService

    ORDER = mrs.SETTING_FALLBACK_ORDER
    PRIMARY = mrs.SETTING_PRIMARY_PROVIDER
    FB = mrs.SETTING_PROVIDER_FALLBACK_ENABLED
    cfg = {}
    mem = {}

    def fake_hot(key, default): return cfg.get(key, default)
    async def fake_mem(key, chat_id, default): return mem.get(key, default)
    mrs._hot_setting = fake_hot
    mrs._read_memory_setting = fake_mem

    async def fresh_db(name):
        db = DatabaseService(str(outdir / name))
        await db.initialize()
        return db

    def ibm_ready(c):
        c[mrs.SETTING_IBM_KEY] = "ibm-review-key-0123456789abcdef"
        c[mrs.SETTING_IBM_CRN] = "crn:v1:bluemix:public:quantum-computing:us-east:a/x:y::"

    async def insert(db, svc, provider, values):
        fp = svc._provider_fingerprint(provider)
        return await mrs.RandomStore(db).insert_batch(
            mrs.AnuBatch(values=list(values), data_type="uint16", length=len(values),
                         provider=provider),
            config_fingerprint=fp)

    def make_service(db, clock=None, auto_refill=False):
        return mrs.RandomSourceService(db, auto_refill=auto_refill,
                                       clock=clock or FakeClock())

    async def rows(db, purpose=None):
        sql = "SELECT draw_id,purpose,source,provider,fallback_reason FROM mca_random_draws"
        args = ()
        if purpose:
            sql += " WHERE purpose=?"; args = (purpose,)
        cur = await db.db.execute(sql, args)
        return [dict(r) for r in await cur.fetchall()]

    results = {}

    # Q1 legacy saved [] + fallback inherited ON + both reserves
    for k in (PRIMARY, FB, ORDER): cfg.pop(k, None)
    cfg[ORDER] = []
    cfg[FB] = True
    db = await fresh_db("q1.db")
    try:
        ibm_ready(cfg)
        svc = make_service(db)
        await insert(db, svc, mrs.PROVIDER_ID_ANU, [40, 41, 42])
        await insert(db, svc, mrs.PROVIDER_ID_LFDR, [70, 71, 72])
        d = await svc.draw_index(2, chat_id=1, purpose="r05b-q1")
        snap = await svc.status_snapshot(1)
        jr = await rows(db, "r05b-q1")
        results["Q1"] = {
            "ok": bool(d.source == "quantum" and d.provider_id == mrs.PROVIDER_ID_ANU and
                       snap["fallback_order_state"] == "set" and snap["fallback_order_raw"] == [] and
                       snap["fallback_order_mode"] == "automatic" and
                       snap["effective_order"] == ["ibm_quantum", "anu", "lfdr"] and
                       jr and jr[0]["provider"] == "anu" and jr[0]["source"] == "quantum" and
                       jr[0]["fallback_reason"] == "reserve_empty" and
                       snap["provider_reserve"]["anu"] == 2 and
                       snap["provider_reserve"]["lfdr"] == 3 and
                       snap["provider_reserve"]["ibm_quantum"] == 0),
            "draw": {"source": d.source, "provider_id": d.provider_id,
                     "fallback_reason": d.fallback_reason},
            "journal": jr, "status": {k: snap.get(k) for k in
                ("fallback_order_state", "fallback_order_raw", "fallback_order_mode",
                 "effective_order", "fallback_order", "provider_reserve", "reserve_total",
                 "reserve_reachable")},
        }
    finally: await db.close()

    # Q2 absent order -> auto IBM -> ANU -> LfDR; IBM/ANU empty uses LfDR
    for k in (PRIMARY, FB, ORDER): cfg.pop(k, None)
    cfg[PRIMARY] = "ibm_quantum"
    db = await fresh_db("q2.db")
    try:
        ibm_ready(cfg)
        svc = make_service(db)
        await insert(db, svc, mrs.PROVIDER_ID_LFDR, [70, 71, 72])
        snap = await svc.status_snapshot(1)
        d = await svc.draw_index(2, chat_id=1, purpose="r05b-q2")
        jr = await rows(db, "r05b-q2")
        results["Q2"] = {
            "ok": bool(snap["fallback_order_state"] == "absent" and
                       snap["fallback_order_mode"] == "automatic" and
                       snap["effective_order"] == ["ibm_quantum", "anu", "lfdr"] and
                       d.source == "quantum" and d.provider_id == mrs.PROVIDER_ID_LFDR and
                       jr and jr[0]["provider"] == "lfdr" and jr[0]["source"] == "quantum"),
            "draw": {"source": d.source, "provider_id": d.provider_id},
            "status": {k: snap.get(k) for k in
                ("fallback_order_state", "fallback_order_mode", "effective_order")},
        }
    finally: await db.close()

    # Q3 manual order LfDR -> ANU; then only ANU, excluded LfDR untouched
    for k in (PRIMARY, FB, ORDER): cfg.pop(k, None)
    cfg[ORDER] = ["lfdr", "anu"]
    db = await fresh_db("q3.db")
    try:
        ibm_ready(cfg)
        svc = make_service(db)
        await insert(db, svc, mrs.PROVIDER_ID_LFDR, [70, 71, 72])
        await insert(db, svc, mrs.PROVIDER_ID_ANU, [40, 41, 42])
        d1 = await svc.draw_index(2, chat_id=1, purpose="r05b-q3a")
        res1 = await svc.provider_reserve()
        cfg[ORDER] = ["anu"]
        svc2 = make_service(db)
        d2 = await svc2.draw_index(2, chat_id=1, purpose="r05b-q3b")
        res2 = await svc2.provider_reserve()
        jr = await rows(db, "r05b-q3b")
        snap = await svc2.status_snapshot(1)
        results["Q3"] = {
            "ok": bool(d1.provider_id == "lfdr" and res1["lfdr"] == 2 and
                       snap["fallback_order_mode"] == "manual" and
                       snap["effective_order"] == ["ibm_quantum", "anu"] and
                       d2.provider_id == "anu" and res2["lfdr"] == 2 and
                       res2["anu"] == 2 and jr and jr[0]["provider"] == "anu"),
            "first": {"provider": d1.provider_id, "reserves": res1},
            "second": {"provider": d2.provider_id, "reserves": res2,
                       "effective_order": snap["effective_order"]},
        }
    finally: await db.close()

    # Q4 explicit fallback off: primary only; PRNG allowed -> local, forbidden -> deferred; pools intact
    for k in (PRIMARY, FB, ORDER): cfg.pop(k, None)
    cfg[FB] = False
    cfg[ORDER] = []
    db = await fresh_db("q4.db")
    try:
        ibm_ready(cfg)
        svc = make_service(db)
        await insert(db, svc, mrs.PROVIDER_ID_ANU, [40, 41, 42])
        await insert(db, svc, mrs.PROVIDER_ID_LFDR, [70, 71, 72])
        mem[mrs.SETTING_FALLBACK] = True
        d1 = await svc.draw_index(2, chat_id=1, purpose="r05b-q4a")
        res1 = await svc.provider_reserve()
        mem[mrs.SETTING_FALLBACK] = False
        d2 = await svc.draw_index(2, chat_id=1, purpose="r05b-q4b")
        res2 = await svc.provider_reserve()
        snap = await svc.status_snapshot(1)
        results["Q4"] = {
            "ok": bool(d1.source == "pseudorandom" and d1.provider == mrs.PROVIDER_PRNG and
                       res1.get("ibm_quantum", 0) == 0 and res1.get("anu") == 3 and res1.get("lfdr") == 3 and
                       d2.deferred is True and d2.index is None and
                       res2.get("ibm_quantum", 0) == 0 and res2.get("anu") == 3 and res2.get("lfdr") == 3 and
                       snap["fallback_order_mode"] == "primary_only" and
                       snap["effective_order"] == ["ibm_quantum"] and
                       snap["fallback_order_raw"] == []),
            "prng_allowed": {"source": d1.source, "provider": d1.provider,
                             "reserves": res1},
            "prng_forbidden": {"deferred": d2.deferred, "reason": d2.reason,
                               "index": d2.index, "reserves": res2},
            "status": {k: snap.get(k) for k in
                ("fallback_order_mode", "effective_order", "fallback_order_raw")},
        }
    finally: await db.close()

    # Q5 all empty, refill fail then success -> automatic quantum without restart
    for k in (PRIMARY, FB, ORDER): cfg.pop(k, None)
    cfg[PRIMARY] = "lfdr"
    cfg[ORDER] = []
    cfg[mrs.SETTING_BATCH_LENGTH] = 4
    cfg[FB] = True
    cfg[mrs.SETTING_KEY] = ""
    mem[mrs.SETTING_FALLBACK] = True
    db = await fresh_db("q5.db")
    try:
        clock = FakeClock()
        calls = []
        responses = [(500, {}, '{"error":"boom"}'), (200, {}, json.dumps({"length": 4, "qrn": "5e5e5e5e"}))]
        async def fake_http(url, headers, params, timeout):
            calls.append((url, headers))
            code, hdrs, text = responses.pop(0) if responses else (500, {}, "{}")
            return mrs._HttpResponse(status=code, headers=hdrs, text=text)
        svc = make_service(db, clock=clock)
        svc.set_lfdr_client(mrs.LfdrClient(http_get=fake_http, min_interval=0.0,
                                           circuit_fails=10, circuit_cooldown=1.0, clock=clock))
        failed = await svc.refill_if_needed(force=True)
        before = await svc.draw_index(4, chat_id=1, purpose="r05b-q5a")
        clock.advance(10.0)
        okrefill = await svc.refill_if_needed(force=True)
        after = await svc.draw_index(4, chat_id=1, purpose="r05b-q5b")
        res = await svc.provider_reserve()
        results["Q5"] = {
            "ok": bool(failed.get("status") == "failed" and
                       (before.deferred is True or before.source == "pseudorandom") and
                       okrefill.get("status") == "completed" and okrefill.get("provider") == "lfdr" and
                       after.source == "quantum" and after.provider_id == "lfdr" and
                       res.get("lfdr") == 3),
            "failed": failed, "before": {"source": before.source, "deferred": before.deferred},
            "refill": okrefill, "after": {"source": after.source, "provider": after.provider_id},
            "reserve": res,
        }
    finally: await db.close()

    # Q6 IBM access success clears blocker, refill separate, draw IBM, ANU not spent
    class FakeIbm:
        def __init__(self, check_result=None, started=None, release=None):
            self.calls = []; self.fetch_calls = []; self.started = started; self.release = release
            self.result = check_result or {
                "provider": "ibm_quantum", "healthy": True, "blocker": None, "stage": None,
                "reason": "", "checked_at": int(time.time()), "selected_backend": "ibm_hw",
                "plan": "Open", "usage": {}, "instance": "open-instance", "region": "us-east"}
        async def check_access(self, **kw):
            self.calls.append(dict(kw))
            if self.started: self.started.set()
            if self.release: await self.release.wait()
            return dict(self.result)
        async def fetch(self, **kw):
            self.fetch_calls.append(dict(kw))
            batch = mrs.AnuBatch(values=[11, 12, 13], data_type="uint16", length=3,
                                  provider=mrs.PROVIDER_ID_IBM,
                                  provenance={"job_id":"review-job","backend":"ibm_hw","usage_seconds":0.2})
            dep = kw.get("deposit")
            if dep is not None:
                batch.provenance["batch_id"] = await dep(batch)
            return batch
        def status(self): return {"fails": 0, "circuit_open_until": 0.0}
        def available(self): return True

    for k in (PRIMARY, FB, ORDER): cfg.pop(k, None)
    cfg[ORDER] = ["anu", "lfdr"]
    db = await fresh_db("q6.db")
    try:
        ibm_ready(cfg); cfg[mrs.SETTING_IBM_MAX_JOBS_PER_DAY] = 10
        svc = make_service(db)
        await insert(db, svc, mrs.PROVIDER_ID_ANU, [40, 41, 42])
        fake = FakeIbm(); svc.set_ibm_client(fake)
        svc._note_ibm_failure("permission_denied", stage="permission")
        skip_before = await svc._ibm_skip_reason()
        before_count = int((await (await db.db.execute("SELECT COUNT(*) FROM mca_random_batches")).fetchone())[0])
        checked = await svc.ibm_check_access()
        skip_after = await svc._ibm_skip_reason()
        after_count = int((await (await db.db.execute("SELECT COUNT(*) FROM mca_random_batches")).fetchone())[0])
        res_check = await svc.provider_reserve()
        refill = await svc.refill_if_needed(force=True)
        res_refill = await svc.provider_reserve()
        draw = await svc.draw_index(2, chat_id=1, purpose="r05b-q6")
        res_draw = await svc.provider_reserve()
        results["Q6"] = {
            "ok": bool(skip_before == "permission_denied" and checked["healthy"] is True and
                       checked["persisted"] is True and checked["config_matches"] is True and
                       checked["deposited"] is False and skip_after is None and
                       before_count == after_count and res_check["anu"] == 3 and
                       refill.get("status") == "completed" and refill.get("provider") == "ibm_quantum" and
                       res_refill["anu"] == 3 and res_refill["ibm_quantum"] == 3 and
                       draw.source == "quantum" and draw.provider_id == "ibm_quantum" and
                       res_draw["anu"] == 3),
            "check": {"healthy": checked["healthy"], "persisted": checked["persisted"],
                      "config_matches": checked["config_matches"], "deposited": checked["deposited"]},
            "refill": {"status": refill.get("status"), "provider": refill.get("provider")},
            "draw": {"source": draw.source, "provider": draw.provider_id},
            "reserves": {"check": res_check, "refill": res_refill, "draw": res_draw},
        }
    finally: await db.close()

    # Q7 stale during access check, draft ignored, corrupt order not allow-all
    for k in (PRIMARY, FB, ORDER): cfg.pop(k, None)
    db = await fresh_db("q7.db")
    try:
        ibm_ready(cfg)
        started = asyncio.Event(); release = asyncio.Event()
        fake = FakeIbm(started=started, release=release)
        svc = make_service(db); svc.set_ibm_client(fake)
        task = asyncio.create_task(svc.ibm_check_access())
        await asyncio.wait_for(started.wait(), timeout=2.0)
        cfg[mrs.SETTING_IBM_KEY] = "new-ibm-key-0123456789abcdef"
        release.set()
        stale = await task
        draft = await svc.ibm_check_access(draft_key="draft-key-other")
        cfg[mrs.SETTING_IBM_KEY] = "ibm-review-key-0123456789abcdef"
        cfg[ORDER] = "not-json"; cfg[FB] = True
        svc2 = make_service(db)
        await insert(db, svc2, mrs.PROVIDER_ID_ANU, [40, 41, 42])
        await insert(db, svc2, mrs.PROVIDER_ID_LFDR, [70, 71, 72])
        mem[mrs.SETTING_FALLBACK] = True
        snap = await svc2.status_snapshot(1)
        draw = await svc2.draw_index(2, chat_id=1, purpose="r05b-q7")
        res = await svc2.provider_reserve()
        cfg[ORDER] = ["anu", "lizaonair", "anu"]
        svc3 = make_service(db)
        snap3 = await svc3.status_snapshot(1)
        res3 = await svc3.provider_reserve()
        results["Q7"] = {
            "ok": bool(stale["stale"] is True and stale["persisted"] is False and
                       stale["config_matches"] is False and
                       svc._ibm_health["last_error"] is None and
                       draft["persisted"] is False and
                       svc._ibm_health["last_error"] is None and
                       snap["fallback_order_state"] == "requires_resolution" and
                       snap["fallback_order_raw"] == "not-json" and
                       snap["fallback_order_mode"] == "invalid_normalized" and
                       snap["effective_order"] == ["ibm_quantum"] and
                       draw.source in ("pseudorandom", "deferred") and
                       res.get("ibm_quantum", 0) == 0 and res.get("anu") == 3 and res.get("lfdr") == 3 and
                       snap3["fallback_order_state"] == "requires_resolution" and
                       snap3["effective_order"] == ["ibm_quantum", "anu"] and
                       res3["lfdr"] == 3),
            "stale": {k: stale.get(k) for k in ("stale", "persisted", "config_matches")},
            "draft_persisted": draft.get("persisted"),
            "corrupt": {k: snap.get(k) for k in
                ("fallback_order_state", "fallback_order_raw", "fallback_order_mode", "effective_order")},
            "draw": {"source": draw.source, "deferred": draw.deferred},
            "reserves": res, "reserves_partial": res3,
            "partial_effective_order": snap3["effective_order"],
        }
    finally: await db.close()

    # Q8 concurrent last primary value unique; next draw checks reserve (no duplicate draw)
    for k in (PRIMARY, FB, ORDER): cfg.pop(k, None)
    cfg[ORDER] = ["anu"]
    db = await fresh_db("q8.db")
    try:
        ibm_ready(cfg)
        svc = make_service(db)
        await insert(db, svc, mrs.PROVIDER_ID_IBM, [7])
        await insert(db, svc, mrs.PROVIDER_ID_ANU, [40, 41, 42])
        a, b = await asyncio.gather(
            svc.draw_index(2, chat_id=1, purpose="r05b-q8a"),
            svc.draw_index(2, chat_id=1, purpose="r05b-q8b"))
        rr = await rows(db)
        res = await svc.provider_reserve()
        results["Q8"] = {
            "ok": bool(sorted([a.provider_id, b.provider_id]) == ["anu", "ibm_quantum"] and
                       a.source == b.source == "quantum" and len(rr) == 2 and
                       len({r["draw_id"] for r in rr}) == 2 and
                       res.get("ibm_quantum", 0) == 0 and res.get("anu") == 2),
            "providers": sorted([a.provider_id, b.provider_id]),
            "draw_rows": len(rr), "unique_draw_ids": len({r["draw_id"] for r in rr}),
            "reserves": res,
        }
    finally: await db.close()

    # Q9 large excluded LfDR stock does not suppress ANU refill; status split
    for k in (PRIMARY, FB, ORDER): cfg.pop(k, None)
    cfg[PRIMARY] = "anu"
    cfg[ORDER] = ["ibm_quantum"]
    cfg[FB] = True
    db = await fresh_db("q9.db")
    try:
        ibm_ready(cfg)
        svc = make_service(db, auto_refill=True)
        await insert(db, svc, mrs.PROVIDER_ID_ANU, list(range(10)))
        await insert(db, svc, mrs.PROVIDER_ID_LFDR, list(range(1500)))
        sel = await svc.resolve_selection(1)
        calls = []
        svc._schedule_refill = lambda *a, **k: calls.append(a)
        svc._maybe_schedule_refill(sel)
        snap = await svc.status_snapshot(1)
        from services.status_service import StatusService
        orig = mrs.get_service
        mrs.get_service = lambda db=None: svc
        try:
            block = await StatusService().random_source_snapshot(chat_id=1, chat_scope_allowed=True)
        finally:
            mrs.get_service = orig
        results["Q9"] = {
            "ok": bool(sel.effective_order == ("anu", "ibm_quantum") and
                       sel.provider_reserve["anu"] == 10 and
                       sel.provider_reserve["lfdr"] == 1500 and
                       sel.reserve_total == 1510 and sel.reserve_reachable == 10 and
                       calls and snap["reserve_total"] == 1510 and
                       snap["reserve_reachable"] == 10 and snap["reserve_remaining"] == 1510 and
                       snap["provider_reserve"]["anu"] == 10 and
                       snap["provider_reserve"]["lfdr"] == 1500 and
                       snap["forecast"]["reserve_reachable"] == 10 and
                       block["reserve_total"] == 1510 and block["reserve_reachable"] == 10 and
                       block["fallback_order_mode"] == "manual" and
                       block["provider_reserve"]["anu"] == 10 and "ibm_diagnosis" in block),
            "selection": {"effective_order": list(sel.effective_order),
                          "reserve_total": sel.reserve_total,
                          "reserve_reachable": sel.reserve_reachable,
                          "provider_reserve": dict(sel.provider_reserve)},
            "refill_scheduled_by_low_primary": bool(calls),
            "status": {"reserve_total": snap["reserve_total"],
                       "reserve_reachable": snap["reserve_reachable"],
                       "reserve_remaining": snap["reserve_remaining"],
                       "provider_reserve": snap["provider_reserve"]},
            "status_service": {"reserve_total": block.get("reserve_total"),
                               "reserve_reachable": block.get("reserve_reachable"),
                               "fallback_order_mode": block.get("fallback_order_mode")},
        }
    finally: await db.close()
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--candidate", required=True)
    ap.add_argument("--out", required=True)
    args = ap.parse_args()
    candidate = pathlib.Path(args.candidate).resolve()
    outdir = pathlib.Path("/tmp/opencode/r05b-qrng-server-%d" % int(time.time()))
    outdir.mkdir(parents=True, exist_ok=True)
    try:
        res = asyncio.run(main_async(candidate, outdir))
        ok = all(v.get("ok") for v in res.values())
        import subprocess
        try:
            sha = subprocess.check_output(["git", "-C", str(candidate), "rev-parse", "HEAD"], text=True).strip()
        except Exception:
            sha = candidate.name
        payload = {"candidate_head": sha, "checks": res, "ok": bool(ok)}
        p = pathlib.Path(args.out)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        print(json.dumps({"ok": ok, "checks": {k: v["ok"] for k, v in res.items()}},
                         ensure_ascii=False))
        if not ok:
            sys.exit(2)
    finally:
        shutil.rmtree(outdir, ignore_errors=True)


if __name__ == "__main__":
    main()
