"""Controlled probe for VMQ Q-02/Q-03 independent review round-1 fixes.

Reproduces original review blockers B1/B2/B3 against the current worktree with
temporary SQLite only (no network/real IBM/paid jobs/secrets/prod writes):
  * B1 concurrent reserve exhaustion -> truthful provider/PRNG transition;
  * B2 auto_refill=False -> random_ibm_demand not_submitted(auto_refill_disabled)
    for draw_index/draw_probability/build_dream_source and production
    ExperienceReviewRunner archive-direction path; zero background tasks;
  * B3 build_dream_source provider failover -> one provider transition event.
Writes plans/features/vmq-onto-01/evidence/continuation-2.58.380/review-fixes-probe.json.
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import mca_events  # noqa: E402
from services import mca_random_source as mrs  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.mca_experience_jobs import ExperienceReviewRunner  # noqa: E402
from services.task_supervisor import reset_task_supervisor  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "review-fixes-probe.json"


class FakeClock:
    def __init__(self, start: float = 1000.0) -> None:
        self.now = float(start)

    def __call__(self) -> float:
        return self.now


class FakeIbmClient:
    def available(self):
        return True

    def status(self):
        return {"fails": 0, "circuit_open_until": 0.0,
                "last_error": None, "last_success_at": None,
                "last_failure_at": None}


class Capture:
    def __init__(self) -> None:
        self.events: list[dict] = []
        self._orig = None

    def __enter__(self):
        self._orig = mrs.mca_events.emit_mca_event

        def fake_emit(event_name, *, outcome, **fields):
            built = mca_events.build_event(
                event_name, outcome=outcome, **fields)
            if built:
                self.events.append(built)
            return built or {}

        mrs.mca_events.emit_mca_event = fake_emit
        return self

    def __exit__(self, *_exc):
        mrs.mca_events.emit_mca_event = self._orig
        return False

    def named(self, name: str):
        out = []
        for e in self.events:
            if e.get("event_name") != name:
                continue
            item = {k: e[k] for k in (
                "event_name", "outcome", "level", "stage", "reason_code",
                "provider", "chat_id") if e.get(k) is not None}
            raw = e.get("entity_ids")
            if raw:
                try:
                    item["entity_ids"] = json.loads(raw)
                except Exception:
                    item["entity_ids"] = raw
            out.append(item)
        return out


def _settings():
    orig_hot = mrs._hot_setting
    orig_mem = mrs._read_memory_setting
    hot: dict = {}
    mem: dict = {}

    def fake_hot(key, default):
        return hot.get(key, default)

    async def fake_mem(key, chat_id, default):
        return mem.get(key, default)

    mrs._hot_setting = fake_hot
    mrs._read_memory_setting = fake_mem
    return hot, mem, (orig_hot, orig_mem)


def _restore(orig) -> None:
    mrs._hot_setting, mrs._read_memory_setting = orig


async def _db(tmpdir: str, name: str):
    db = DatabaseService(str(Path(tmpdir) / name))
    await db.initialize()
    return db


async def _insert(db, provider, values, *, fp=None):
    return await mrs.RandomStore(db).insert_batch(
        mrs.AnuBatch(values=list(values), data_type="uint16",
                     length=len(values), provider=provider),
        config_fingerprint=fp)


async def _tasks(db):
    cur = await db.db.execute("SELECT COUNT(*) FROM task_jobs")
    return int((await cur.fetchone())[0])


def _ibm_ready(hot: dict) -> None:
    hot[mrs.SETTING_IBM_KEY] = "probe-not-real-ibm-key-0123456789"
    hot[mrs.SETTING_IBM_CRN] = (
        "crn:v1:bluemix:public:quantum-computing:us-east:a/b:c::")
    hot[mrs.SETTING_IBM_INSTANCE] = "open-instance"


async def _b1_race(tmpdir: str, *, fallback_stock: int, prng: bool):
    hot, mem, orig = _settings()
    try:
        hot.clear(); mem.clear()
        hot[mrs.SETTING_PRIMARY_PROVIDER] = "anu"
        hot[mrs.SETTING_FALLBACK_ORDER] = ["lfdr"]
        hot[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        hot[mrs.SETTING_KEY] = "anu-probe-race-key"
        mem[mrs.SETTING_FALLBACK] = bool(prng)
        anu_fp = mrs.key_fingerprint("anu-probe-race-key")
        db = await _db(tmpdir, f"race_{fallback_stock}_{int(prng)}.db")
        await _insert(db, mrs.PROVIDER_ID_ANU, [4], fp=anu_fp)
        if fallback_stock:
            await _insert(db, mrs.PROVIDER_ID_LFDR,
                          list(range(fallback_stock)))
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        with Capture() as cap:
            first, second = await asyncio.gather(
                svc.draw_index(2, chat_id=1, purpose="race1"),
                svc.draw_index(2, chat_id=2, purpose="race2"))
        cur = await db.db.execute(
            "SELECT chat_id, source, provider, fallback_reason "
            "FROM mca_random_draws ORDER BY created_at, rowid")
        rows = [dict(r) for r in await cur.fetchall()]
        fb = [e for e in cap.named("random_fallback")]
        out = {
            "scenario": ("race_provider_fallback"
                         if fallback_stock else "race_prng_fallback"),
            "results": [
                {"index": r.index, "source": r.source,
                 "provider_id": r.provider_id,
                 "fallback_reason": r.fallback_reason}
                for r in (first, second)],
            "draw_rows": rows,
            "fallback_events": fb,
            "checks": {
                "event_count": len(fb),
                "provider_or_prng_truthful": (
                    (len(fb) == 1 and (
                        (fb[0]["entity_ids"].get("effective_provider")
                         == next((r.provider_id for r in (first, second)
                                  if r.fallback_reason), None)
                         if fallback_stock else
                         fb[0]["entity_ids"].get("effective_source")
                         == "pseudorandom"
                         and fb[0]["entity_ids"].get(
                             "effective_provider") is None
                         and fb[0]["entity_ids"].get(
                             "effective_local_prng") is True))
                    )),
                "skip_reasons_present": bool(
                    fb and fb[0]["entity_ids"].get("skip_reasons")),
            },
        }
        await db.close()
        return out
    finally:
        _restore(orig)
        reset_task_supervisor()


async def _b2_auto_refill(tmpdir: str):
    hot, mem, orig = _settings()
    try:
        hot.clear(); mem.clear()
        _ibm_ready(hot)
        mem[mrs.SETTING_FALLBACK] = True
        db = await _db(tmpdir, "b2_auto.db")
        out = []
        with Capture() as cap:
            svc = mrs.RandomSourceService(db, auto_refill=False,
                                          clock=FakeClock())
            svc.set_ibm_client(FakeIbmClient())
            for label, extra, call in (
                    ("draw_index", None, lambda: svc.draw_index(
                        3, chat_id=42, purpose="archive_sample")),
                    ("draw_probability", None, lambda: svc.draw_probability(
                        chat_id=43, purpose="nostalgia_publication")),
                    ("build_dream_source", None,
                     lambda: svc.build_dream_source(
                         1, k_hint=3, chat_id=44))):
                before = len(cap.named("random_ibm_demand"))
                result = await call()
                demand = cap.named("random_ibm_demand")
                new_events = demand[before:]
                out.append({
                    "scenario": f"auto_refill_false_{label}",
                    "source": getattr(result, "source", None),
                    "event_count_for_op": len(new_events),
                    "events": new_events,
                })
            out.append({
                "scenario": "auto_refill_false_tasks",
                "tasks": await _tasks(db),
            })
            # Production path ExperienceReviewRunner.
            runner = ExperienceReviewRunner(db)
            candidates = [
                {"chat_id": -1001, "year": 2024, "weight": 2.0,
                 "rows": 10, "rowid": 0, "stop": 100},
                {"chat_id": -1001, "year": 2023, "weight": 1.0,
                 "rows": 5, "rowid": 0, "stop": 100},
            ]
            before = len(cap.named("random_ibm_demand"))
            chosen = await runner._pick_archive_direction(
                {"counters": {}}, candidates)
            demand = cap.named("random_ibm_demand")
            out.append({
                "scenario": "experience_archive_direction",
                "chosen": chosen,
                "new_demand_events": demand[before:],
                "tasks": await _tasks(db),
            })
        await db.close()
        return out
    finally:
        _restore(orig)
        reset_task_supervisor()


async def _b3_dream(tmpdir: str):
    hot, mem, orig = _settings()
    try:
        hot.clear(); mem.clear()
        hot[mrs.SETTING_PRIMARY_PROVIDER] = "ibm_quantum"
        hot[mrs.SETTING_FALLBACK_ORDER] = ["lfdr"]
        hot[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        mem[mrs.SETTING_FALLBACK] = True
        db = await _db(tmpdir, "b3_dream.db")
        await _insert(db, mrs.PROVIDER_ID_LFDR, list(range(20)))
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        with Capture() as cap:
            src = await svc.build_dream_source(11, k_hint=3, chat_id=5)
            fb = cap.named("random_fallback")
            demand = cap.named("random_ibm_demand")
        result = {
            "scenario": "dream_provider_failover",
            "dream": {"source": getattr(src, "source", None),
                      "provider": getattr(src, "provider", None),
                      "values": len(getattr(src, "values", ()) or ())},
            "fallback_events": fb,
            "demand_events": demand,
            "checks": {
                "fallback_event_count": len(fb),
                "provider_transition": bool(
                    fb and fb[0]["entity_ids"].get("transition") == "provider"
                    and fb[0]["entity_ids"].get("effective_provider") == "lfdr"
                    and fb[0]["entity_ids"].get("skip_reasons")),
                "demand_decision": (
                    demand[0]["entity_ids"].get("decision")
                    if demand else None),
            },
        }
        await db.close()
        return result
    finally:
        _restore(orig)
        reset_task_supervisor()


async def main():
    with tempfile.TemporaryDirectory() as tmpdir:
        payload = {
            "schema": "vmq-review-round1-fixes-probe-v1",
            "date": "2026-12-23",
            "base_version": "2.58.380",
            "mode": ("controlled_local_adapter_and_temporary_sqlite; "
                     "no network, no real IBM/paid calls, no prod writes"),
            "b1": [
                await _b1_race(tmpdir, fallback_stock=1, prng=False),
                await _b1_race(tmpdir, fallback_stock=0, prng=True),
            ],
            "b2": await _b2_auto_refill(tmpdir),
            "b3": await _b3_dream(tmpdir),
        }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    asyncio.run(main())
