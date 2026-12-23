"""VMQ Q-02/Q-03 independent review round1 blockers B1/B2/B3.

Deterministic local tests (temporary SQLite, fake provider transport, no
network/paid QPU/credentials):
  * B1 concurrent reserve exhaustion -> truthful provider transition event
    or truthful PRNG transition (effective_source/provider, skip_reasons);
  * B2 auto_refill=False still emits random_ibm_demand not_submitted with
    auto_refill_disabled and schedules no background job, including the
    production ExperienceReviewRunner archive-direction path;
  * B3 build_dream_source provider failover emits one truthful provider
    transition; primary healthy and PRNG paths stay truthful.
"""
import asyncio
import json

import pytest

from services import mca_random_source as mrs
from services.database import DatabaseService
from services.mca_experience_jobs import ExperienceReviewRunner
from services.task_supervisor import reset_task_supervisor


class FakeClock:
    def __init__(self, start=1000.0):
        self.now = float(start)

    def __call__(self):
        return self.now


class FakeIbmClient:
    def available(self):
        return True

    def status(self):
        return {"fails": 0, "circuit_open_until": 0.0,
                "last_error": None, "last_success_at": None,
                "last_failure_at": None}


@pytest.fixture
def cfg(monkeypatch):
    values = {}

    def fake(key, default):
        return values.get(key, default)

    monkeypatch.setattr(mrs, "_hot_setting", fake)
    return values


@pytest.fixture
def mem(monkeypatch):
    values = {}

    async def fake(key, chat_id, default):
        return values.get(key, default)

    monkeypatch.setattr(mrs, "_read_memory_setting", fake)
    return values


@pytest.fixture
def events(monkeypatch):
    captured = []

    def fake_emit(event_name, *, outcome, **fields):
        captured.append({"event_name": event_name, "outcome": outcome,
                         **fields})
        return {}

    monkeypatch.setattr(mrs.mca_events, "emit_mca_event", fake_emit)
    return captured


@pytest.fixture(autouse=True)
def _reset_supervisor():
    reset_task_supervisor()
    yield
    reset_task_supervisor()


async def _fresh_db(tmp_path, name="fix.db"):
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


def _ibm_ready(cfg):
    cfg[mrs.SETTING_IBM_KEY] = "ibm-test-key-0123456789abcdef"
    cfg[mrs.SETTING_IBM_CRN] = (
        "crn:v1:bluemix:public:quantum-computing:us-east:a/x:y::")
    cfg[mrs.SETTING_IBM_INSTANCE] = "open-instance"


async def _insert(db, provider, values, *, fp=None):
    return await mrs.RandomStore(db).insert_batch(
        mrs.AnuBatch(values=list(values), data_type="uint16",
                     length=len(values), provider=provider),
        config_fingerprint=fp)


def _fb_events(events):
    return [e for e in events if e["event_name"] == "random_fallback"]


def _entity(event):
    return event.get("entity_ids") or {}


async def _task_count(db):
    cur = await db.db.execute("SELECT COUNT(*) FROM task_jobs")
    return int((await cur.fetchone())[0])


# ── B1: concurrent exhaustion event truth ───────────────────────────────────
@pytest.mark.asyncio
async def test_b1_concurrent_exhaustion_provider_transition_truthful(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path, "b1_provider.db")
    try:
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "anu"
        cfg[mrs.SETTING_FALLBACK_ORDER] = ["lfdr"]
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        cfg[mrs.SETTING_KEY] = "anu-key-race"
        mem[mrs.SETTING_FALLBACK] = True
        anu_fp = mrs.key_fingerprint("anu-key-race")
        await _insert(db, mrs.PROVIDER_ID_ANU, [4], fp=anu_fp)
        await _insert(db, mrs.PROVIDER_ID_LFDR, [7])
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        first, second = await asyncio.gather(
            svc.draw_index(2, chat_id=1, purpose="race1"),
            svc.draw_index(2, chat_id=2, purpose="race2"))
        providers = [r.provider_id for r in (first, second)]
        assert sorted(providers) == ["anu", "lfdr"], providers
        lfdr_draw = first if first.provider_id == "lfdr" else second
        assert lfdr_draw.fallback_reason == "reserve_empty"
        fallbacks = _fb_events(events)
        assert len(fallbacks) == 1
        entity = _entity(fallbacks[0])
        assert fallbacks[0]["reason_code"] == "fallback_engaged"
        assert entity["transition"] == "provider"
        assert entity["effective_source"] == "quantum"
        assert entity["effective_provider"] == "lfdr"
        assert entity["effective_provider"] == lfdr_draw.provider_id
        assert entity["effective_local_prng"] is False
        assert entity["effective_order"] == ["anu", "lfdr"]
        assert entity["blocker"] == lfdr_draw.fallback_reason
        assert entity["fallback_reason"] == lfdr_draw.fallback_reason
        assert entity["skip_reasons"] == [
            {"provider": "anu", "reason": "reserve_empty"}]
        # Draw journal contains both actual providers, no phantom event.
        cur = await db.db.execute(
            "SELECT provider, source, fallback_reason FROM mca_random_draws "
            "ORDER BY created_at, rowid")
        rows = [dict(r) for r in await cur.fetchall()]
        assert [r["source"] for r in rows] == ["quantum", "quantum"]
        assert sorted(r["provider"] for r in rows) == ["anu", "lfdr"]
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_b1_concurrent_exhaustion_prng_event_not_stale_quantum(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path, "b1_prng.db")
    try:
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "anu"
        cfg[mrs.SETTING_FALLBACK_ORDER] = ["lfdr"]
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        cfg[mrs.SETTING_KEY] = "anu-key-race"
        mem[mrs.SETTING_FALLBACK] = True
        anu_fp = mrs.key_fingerprint("anu-key-race")
        await _insert(db, mrs.PROVIDER_ID_ANU, [4], fp=anu_fp)
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        first, second = await asyncio.gather(
            svc.draw_index(2, chat_id=1, purpose="race1"),
            svc.draw_index(2, chat_id=2, purpose="race2"))
        quantum = first if first.source == "quantum" else second
        prng = second if quantum is first else first
        assert quantum.provider_id == "anu"
        assert prng.source == "pseudorandom"
        assert prng.provider == mrs.PROVIDER_PRNG
        assert prng.fallback_reason == "provider_unavailable"
        fallbacks = _fb_events(events)
        assert len(fallbacks) == 1
        event = fallbacks[0]
        entity = _entity(event)
        assert event["reason_code"] == "random_fallback"
        assert entity["transition"] == "prng"
        assert entity["effective_source"] == "pseudorandom"
        assert entity["effective_provider"] is None
        assert entity["effective_local_prng"] is True
        assert entity["blocker"] == prng.fallback_reason
        assert entity["fallback_reason"] == prng.fallback_reason
        assert entity["effective_order"] == ["anu", "lfdr"]
        skip = {row["provider"]: row["reason"]
                for row in entity["skip_reasons"]}
        assert skip.get("anu") == "reserve_empty"
        assert skip.get("lfdr") == "reserve_empty"
        assert "python-random" not in {
            row["provider"] for row in entity["skip_reasons"]}
    finally:
        await db.close()


# ── B2: auto_refill=False truthful decision, no submit ──────────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("op", ["draw_index", "draw_probability", "dream"])
async def test_b2_auto_refill_false_emits_not_submitted_no_task(
        tmp_path, cfg, mem, events, op):
    db = await _fresh_db(tmp_path, f"b2_{op}.db")
    try:
        _ibm_ready(cfg)
        mem[mrs.SETTING_FALLBACK] = True
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        svc.set_ibm_client(FakeIbmClient())
        if op == "draw_index":
            result = await svc.draw_index(3, chat_id=42,
                                          purpose="archive_sample")
            assert result.source == "pseudorandom"
        elif op == "draw_probability":
            result = await svc.draw_probability(
                chat_id=43, purpose="nostalgia_publication")
            assert result.source == "pseudorandom"
        else:
            src = await svc.build_dream_source(1, k_hint=3, chat_id=44)
            assert src is not None and src.source == "pseudorandom"
        demand = [e for e in events
                  if e["event_name"] == "random_ibm_demand"]
        assert len(demand) == 1
        entity = _entity(demand[0])
        assert entity["decision"] == "not_submitted"
        assert entity["reason"] == "auto_refill_disabled"
        assert entity["origin"] == "operation"
        assert entity["effective_order"] == [
            "ibm_quantum", "anu", "lfdr"]
        assert await _task_count(db) == 0
        assert svc._refill_task is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_b2_production_experience_archive_direction_emits_demand(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path, "b2_experience.db")
    try:
        _ibm_ready(cfg)
        mem[mrs.SETTING_FALLBACK] = True
        runner = ExperienceReviewRunner(db)
        candidates = [
            {"chat_id": -1001, "year": 2024, "weight": 2.0,
             "rows": 10, "rowid": 0, "stop": 100},
            {"chat_id": -1001, "year": 2023, "weight": 1.0,
             "rows": 5, "rowid": 0, "stop": 100},
        ]
        payload = {"counters": {}}
        chosen = await runner._pick_archive_direction(payload, candidates)
        assert chosen is not None
        assert runner._random_source is not None
        assert runner._random_source._auto_refill is False
        demand = [e for e in events
                  if e["event_name"] == "random_ibm_demand"]
        assert len(demand) == 1
        entity = _entity(demand[0])
        assert entity["decision"] == "not_submitted"
        assert entity["reason"] == "auto_refill_disabled"
        assert entity["purpose"] == "archive_sample"
        assert await _task_count(db) == 0
        selected = [e for e in events
                    if e["event_name"] == "experience.archive_direction_selected"]
        assert len(selected) == 1
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_b2_invalid_channel_is_specific_not_submitted_reason(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path, "b2_channel.db")
    try:
        _ibm_ready(cfg)
        cfg[mrs.SETTING_IBM_CHANNEL] = "wrong-channel"
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        await svc.draw_index(3, chat_id=1, purpose="bad_channel")
        entity = _entity([e for e in events
                          if e["event_name"] == "random_ibm_demand"][-1])
        assert entity["decision"] == "not_submitted"
        assert entity["reason"] == "invalid_channel"
    finally:
        await db.close()


# ── B3: build_dream_source provider transition/PRNG/primary healthy ─────────
@pytest.mark.asyncio
async def test_b3_dream_provider_failover_emits_one_provider_transition(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path, "b3_dream_failover.db")
    try:
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "ibm_quantum"
        cfg[mrs.SETTING_FALLBACK_ORDER] = ["lfdr"]
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        mem[mrs.SETTING_FALLBACK] = True
        await _insert(db, mrs.PROVIDER_ID_LFDR, list(range(20)))
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        src = await svc.build_dream_source(11, k_hint=3, chat_id=5)
        assert src is not None
        assert src.source == "quantum"
        assert src.provider == mrs.PROVIDER_ID_LFDR
        assert len(src.values) > 0
        fallbacks = _fb_events(events)
        assert len(fallbacks) == 1
        event = fallbacks[0]
        entity = _entity(event)
        assert event["reason_code"] == "fallback_engaged"
        assert entity["transition"] == "provider"
        assert entity["selected_source"] == "quantum"
        assert entity["effective_source"] == "quantum"
        assert entity["effective_provider"] == "lfdr"
        assert entity["effective_order"] == ["ibm_quantum", "lfdr"]
        assert entity["skip_reasons"] == [
            {"provider": "ibm_quantum", "reason": "provider_unconfigured"}]
        assert entity["effective_local_prng"] is False
        demand = [e for e in events
                  if e["event_name"] == "random_ibm_demand"]
        assert len(demand) == 1
        assert _entity(demand[0])["decision"] == "not_submitted"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_b3_dream_primary_healthy_no_provider_fallback_event(
        tmp_path, cfg, mem, events):
    db = await _fresh_db(tmp_path, "b3_dream_primary.db")
    try:
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "anu"
        cfg[mrs.SETTING_KEY] = "anu-key-dream"
        anu_fp = mrs.key_fingerprint("anu-key-dream")
        await _insert(db, mrs.PROVIDER_ID_ANU, list(range(20)), fp=anu_fp)
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        src = await svc.build_dream_source(12, k_hint=3, chat_id=6)
        assert src is not None
        assert src.source == "quantum"
        assert src.provider == mrs.PROVIDER_ID_ANU
        assert _fb_events(events) == []
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_b3_dream_prng_fallback_event_truthful(tmp_path, cfg, mem,
                                                     events):
    db = await _fresh_db(tmp_path, "b3_dream_prng.db")
    try:
        cfg[mrs.SETTING_PRIMARY_PROVIDER] = "ibm_quantum"
        cfg[mrs.SETTING_FALLBACK_ORDER] = ["lfdr"]
        cfg[mrs.SETTING_PROVIDER_FALLBACK_ENABLED] = True
        mem[mrs.SETTING_FALLBACK] = True
        svc = mrs.RandomSourceService(db, auto_refill=False,
                                      clock=FakeClock())
        src = await svc.build_dream_source(13, k_hint=3, chat_id=7)
        assert src is not None
        assert src.source == "pseudorandom"
        assert src.fallback is True
        assert src.fallback_reason == "provider_unavailable"
        fallbacks = _fb_events(events)
        assert len(fallbacks) == 1
        entity = _entity(fallbacks[0])
        assert fallbacks[0]["reason_code"] == "random_fallback"
        assert entity["transition"] == "prng"
        assert entity["effective_source"] == "pseudorandom"
        assert entity["effective_provider"] is None
        assert entity["effective_local_prng"] is True
        assert entity["blocker"] == "provider_unavailable"
        assert entity["skip_reasons"] == [
            {"provider": "ibm_quantum", "reason": "provider_unconfigured"},
            {"provider": "lfdr", "reason": "reserve_empty"},
        ]
    finally:
        await db.close()
