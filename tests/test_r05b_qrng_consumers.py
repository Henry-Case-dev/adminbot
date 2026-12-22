"""R05B Q11: потребители QRNG в изолированном симуляторе.

Проверяется сквозной путь реального RandomSourceService + реального durable
хранилища (без пользовательских чатов/Telegram/сети):
  * ностальгия и инициатива (semantic_schedule.draw_next) — вызов,
    журнал draw (source=quantum, фактический провайдер ANU после авто-порядка
    из унаследованного []), событие и срок следующей проверки;
  * решение без розыгрыша (инициатива p=1.0, ностальгия <2 кандидатов,
    память без допустимых альтернатив) НЕ расходует PRNG и не создаёт
    draw-строку;
  * память (choose_conversation_alternative) — фактический провайдер и
    журнал random_uses;
  * qnd/UI-проекция: источник+время последнего розыгрыша, scheduled/
    overdue/disabled/no_data сроки.
"""
import asyncio
import json
import time
import types

import pytest

from services import mca_events
from services import mca_exploration
from services import mca_random_source as mrs
from services import qnd_diagnostics as qnd
from services import quantum_publication as qp
from services import semantic_schedule as sched
from services import initiative_observer as obs
from services import hot_config
from services import chat_params
from services.database import DatabaseService
from services.nostalgia_worker import NostalgiaWorker

CHAT = -2702
NOW = int(time.time())
ORDER = mrs.SETTING_FALLBACK_ORDER
FB = mrs.SETTING_PROVIDER_FALLBACK_ENABLED


class _FakeHot:
    def __init__(self, values):
        self.values = dict(values)

    def get(self, key, default=None):
        return self.values.get(key, default)


class _FakeChatParams:
    def __init__(self, values):
        self.values = dict(values)

    async def get_chat_params(self, chat_id):
        return {"overrides": dict(self.values)}

    async def get_chat_param(self, chat_id, key, default=None):
        return self.values.get(key, default)


async def _fresh_db(tmp_path, name):
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


def _ibm_ready(cfg):
    cfg[mrs.SETTING_IBM_KEY] = "ibm-test-key-0123456789abcdef"
    cfg[mrs.SETTING_IBM_CRN] = (
        "crn:v1:bluemix:public:quantum-computing:us-east:a/x:y::")


def _install_caches():
    values = {
        "memory.nostalgia_enabled": True,
        "flags.nostalgia_enabled": True,
        "flags.initiative_enabled": True,
        "flags.initiative_observer_enabled": True,
        "memory.random_uses_conversation_variant": True,
        "memory.random_exploration_probability": 1.0,
        "memory.random_nostalgia_quiet_start_hour": 24,
        "memory.random_nostalgia_quiet_end_hour": 0,
    }
    hot_config.set_config_cache(_FakeHot(values))
    chat_params.set_chat_params_cache(_FakeChatParams(values))


def _clear_caches():
    hot_config.set_config_cache(None)
    chat_params.set_chat_params_cache(None)


@pytest.fixture
def settings_env(monkeypatch):
    cfg = {}
    mem = {
        mrs.SETTING_SOURCE: "quantum",
        mrs.SETTING_FALLBACK: True,
        mrs.SETTING_EXPLORATION: 1.0,
    }
    monkeypatch.setattr(
        mrs, "_hot_setting", lambda key, default: cfg.get(key, default))

    async def fake_mem(key, chat_id, default):
        return mem.get(key, default)

    monkeypatch.setattr(mrs, "_read_memory_setting", fake_mem)
    _install_caches()
    mca_events.reset_pending()
    try:
        yield cfg, mem
    finally:
        mca_events.reset_pending()
        _clear_caches()


async def _init_quantum_pool(tmp_path, cfg, mem):
    db = await _fresh_db(tmp_path, "q11.db")
    _ibm_ready(cfg)
    cfg[mrs.SETTING_KEY] = "anu-key-q11"
    # Унаследованное старое [] + включённый резерв → автоматический порядок.
    cfg[ORDER] = []
    cfg[FB] = True
    svc = mrs.RandomSourceService(db, auto_refill=False, clock=lambda: 1000.0)
    await mrs.RandomStore(db).insert_batch(
        mrs.AnuBatch(values=list(range(20)), data_type="uint16", length=20,
                     provider=mrs.PROVIDER_ID_ANU),
        config_fingerprint=mrs.key_fingerprint("anu-key-q11"))
    return db, svc


async def _draw_rows(db):
    cur = await db.db.execute(
        "SELECT draw_id, purpose, source, provider, fallback_reason "
        "FROM mca_random_draws ORDER BY created_at, rowid")
    return [dict(r) for r in await cur.fetchall()]


@pytest.mark.asyncio
async def test_q11_nostalgia_initiative_schedule_draw_journal_provider_ui(
        tmp_path, settings_env):
    cfg, mem = settings_env
    db, svc = await _init_quantum_pool(tmp_path, cfg, mem)
    try:
        # Ностальгия: реальный draw расписания из ANU (авто-порядок).
        row_n = await sched.draw_next(db, sched.MECH_NOSTALGIA, CHAT,
                                      now=NOW, source=svc,
                                      trigger=sched.TRIGGER_SCHEDULE)
        assert row_n["next_due_ts"] > NOW
        assert row_n["source"] == "quantum"
        # Инициатива: реальный draw расписания из ANU.
        row_i = await sched.draw_next(db, sched.MECH_INITIATIVE, CHAT,
                                      now=NOW, source=svc,
                                      trigger=sched.TRIGGER_SCHEDULE)
        assert row_i["next_due_ts"] > NOW
        assert row_i["source"] == "quantum"
        rows = await _draw_rows(db)
        by_purpose = {r["purpose"]: r for r in rows}
        assert by_purpose["nostalgia_schedule"]["source"] == "quantum"
        assert by_purpose["nostalgia_schedule"]["provider"] == "anu"
        assert by_purpose["nostalgia_schedule"]["fallback_reason"] == (
            "reserve_empty")
        assert by_purpose["initiative_schedule"]["source"] == "quantum"
        assert by_purpose["initiative_schedule"]["provider"] == "anu"
        assert all(r["provider"] != mrs.PROVIDER_PRNG for r in rows)

        await mca_events.flush_events(db)
        block = await qnd.collect_quantum(db, chat_id=CHAT, now=NOW + 5)
        for mech in ("nostalgia", "initiative"):
            part = block["mechanisms"][mech]
            assert part["last_draw"]["source"] == "quantum"
            assert part["last_draw"]["provider"] == "anu"
            assert part["last_draw"]["ts"]
            assert part["next_due_state"] == "scheduled"
            assert part["next_due_ts"] > NOW
            assert part["next_due_in_seconds"] > 0
            assert part["draws_quantum"] >= 1

        # Q11: решение без розыгрыша не становится использованием PRNG.
        before = len(await _draw_rows(db))
        dec = await obs.random_trigger(
            svc, chat_id=CHAT, purpose=mrs.PURPOSE_INITIATIVE_SCHEDULE,
            probability=1.0, now=NOW)
        assert dec.ok is True
        assert dec.trace["reason"] == obs.DRAW_PROBABILITY_ONE
        assert dec.trace["source"] == ""
        assert len(await _draw_rows(db)) == before
        # Ностальгия: <2 кандидатов → направления не выбираются, draw нет.
        worker = NostalgiaWorker.__new__(NostalgiaWorker)
        worker.db = db
        worker._random_source = lambda: svc
        info = {}
        idx = await worker._direction_pick(CHAT, [1], info)
        assert idx is None and info == {}
        assert len(await _draw_rows(db)) == before
        # Инициатива: публикация с p=0.0 → shortcut без draw/PRNG.
        dec0 = await obs.random_trigger(
            svc, chat_id=CHAT, purpose=mrs.PURPOSE_INITIATIVE_SCHEDULE,
            probability=0.0, now=NOW)
        assert dec0.ok is False
        assert dec0.trace["reason"] == obs.DRAW_PROBABILITY_ZERO
        assert len(await _draw_rows(db)) == before
        # В журнале нет pseudorandom/python-random после no-draw решений.
        rows2 = await _draw_rows(db)
        assert len(rows2) == before
        assert all(r["provider"] != mrs.PROVIDER_PRNG for r in rows2)
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_q11_memory_consumer_draw_and_no_draw_journal_provider(
        tmp_path, settings_env):
    cfg, mem = settings_env
    db, svc = await _init_quantum_pool(tmp_path, cfg, mem)
    try:
        # Пустой пул: memory-применение не делает draw/PRNG.
        choice, res = await mca_exploration.choose_conversation_alternative(
            db, chat_id=CHAT, operation_id="mem-empty",
            primary=types.SimpleNamespace(candidate_id="p"),
            pool=[], source=svc)
        assert choice is None
        assert res.outcome == mca_exploration.OUTCOME_NO_ALTERNATIVE
        assert await _draw_rows(db) == []

        # Непустой пул: probability+index draws реально идут из ANU.
        primary = types.SimpleNamespace(candidate_id="p", candidate_version=1,
                                        admissible=True)
        a = types.SimpleNamespace(candidate_id="a", candidate_version=1,
                                  admissible=True)
        b = types.SimpleNamespace(candidate_id="b", candidate_version=1,
                                  admissible=True)
        choice2, res2 = await mca_exploration.choose_conversation_alternative(
            db, chat_id=CHAT, operation_id="mem-draw", primary=primary,
            pool=[a, b], source=svc)
        assert choice2 is not None
        assert res2.outcome == mca_exploration.OUTCOME_EXPLORED
        assert res2.actual_source == "quantum"
        assert res2.actual_provider == "anu"
        assert res2.draw_ids
        rows = await _draw_rows(db)
        assert len(rows) >= 2
        assert all(r["source"] == "quantum" for r in rows)
        assert all(r["provider"] == "anu" for r in rows)
        assert all(r["provider"] != mrs.PROVIDER_PRNG for r in rows)
        assert all(r["purpose"] == "conversation_variant" for r in rows)
        await mca_events.flush_events(db)
        cur = await db.db.execute(
            "SELECT event_name, usage_json, entity_ids FROM mca_events "
            "WHERE component='random' AND event_name='random_uses' "
            "ORDER BY id")
        events = [dict(r) for r in await cur.fetchall()]
        draw_ev = [e for e in events if "mem-draw" in (
            e.get("entity_ids") or "")]
        assert draw_ev
        entity = json.loads(draw_ev[-1]["entity_ids"])
        assert entity.get("actual_source") == "quantum"
        assert entity.get("actual_provider") == "anu"
        empty_ev = [e for e in events if "mem-empty" in (
            e.get("entity_ids") or "")]
        assert empty_ev
        empty_entity = json.loads(empty_ev[-1]["entity_ids"])
        assert empty_entity.get("actual_source") is None
        assert empty_entity.get("actual_provider") is None
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_r05b_qnd_next_due_states_overdue_disabled_no_data(
        tmp_path, settings_env):
    cfg, mem = settings_env
    db, svc = await _init_quantum_pool(tmp_path, cfg, mem)
    try:
        # Просроченный срок: вчерашняя дата не становится «следующей через 0 с».
        past = NOW - 3600
        await db.db.execute(
            "INSERT INTO semantic_schedule (chat_id, mechanism, next_due_ts, "
            "last_check_ts, last_draw_ts, source, provider, settings_hash) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (CHAT, "nostalgia", past, NOW - 100, NOW - 7200, "quantum",
             "anu", "h"))
        await db.db.commit()
        block = await qnd.collect_quantum(db, chat_id=CHAT, now=NOW)
        part = block["mechanisms"]["nostalgia"]
        assert part["next_due_state"] == "overdue"
        assert part["next_due_raw_ts"] == past
        assert part["next_due_overdue_seconds"] == 3600
        assert part["next_due_chat_id"] == CHAT
        assert part["next_due_ts"] is None
        assert part["next_due_in_seconds"] is None
        # Инициатива без строки → no_data, не выдуманный срок.
        init = block["mechanisms"]["initiative"]
        assert init["next_due_state"] == "no_data"
        assert init["next_due_ts"] is None

        # Событийный запрос/срок ровно сейчас → due_now (не «просрочена 0 с»).
        await db.db.execute(
            "UPDATE semantic_schedule SET next_due_ts = ?, "
            "scan_requested_at = ? WHERE chat_id = ? AND mechanism = ?",
            (NOW + 500, NOW, CHAT, "nostalgia"))
        await db.db.commit()
        block_due = await qnd.collect_quantum(db, chat_id=CHAT, now=NOW)
        part_due = block_due["mechanisms"]["nostalgia"]
        assert part_due["next_due_state"] == "due_now"
        assert part_due["next_due_ts"] is None
        assert part_due["next_due_overdue_seconds"] is None
        assert part_due["next_due_due_now_chats"] == 1
        # Вернуть просроченный срок для следующей проверки disabled.
        await db.db.execute(
            "UPDATE semantic_schedule SET next_due_ts = ?, "
            "scan_requested_at = NULL WHERE chat_id = ? AND mechanism = ?",
            (past, CHAT, "nostalgia"))
        await db.db.commit()

        # Отключённый модуль → disabled, старый срок не показывается будущим.
        hot_config.get_config_cache().values["memory.nostalgia_enabled"] = False
        block2 = await qnd.collect_quantum(db, chat_id=CHAT, now=NOW)
        part2 = block2["mechanisms"]["nostalgia"]
        assert part2["next_due_state"] == "disabled"
        assert part2["next_due_ts"] is None

        # Память/публикация без veto-ветки: реальный draw публикации идёт
        # в журнал с фактическим ANU (не PRNG).
        await qnd.collect_quantum(db, chat_id=CHAT, now=NOW)
        decision = await qp.decide(
            db, mechanism=qp.MECH_NOSTALGIA, chat_id=CHAT,
            factors={"r": 1.0, "s": 1.0}, candidate_ref="ep:q11",
            source=svc, trigger=sched.TRIGGER_SCHEDULE, now=NOW)
        assert decision.source == "quantum"
        assert decision.provider == "anu"
        rows = await _draw_rows(db)
        pub = [r for r in rows if r["purpose"] == "nostalgia_publication"]
        assert pub and pub[-1]["source"] == "quantum"
        assert pub[-1]["provider"] == "anu"
    finally:
        await db.close()
