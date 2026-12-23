"""VMQ-Q1 (I-01..I-06 / Q-09) — QAN consumer influence, local deterministic proof.

Production handlers stay real (mca_exploration, DreamWorker, NostalgiaWorker,
meme_initiative, handle_initiative); only external provider boundary is a
scripted RandomSourceService-compatible stub and temporary SQLite.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import datetime, timezone

import pytest

from services import mca_events, mca_exploration as mx
from services import mca_random_source as mrs
from services import mca_gates
from services import mca_intents as mi
from services import direct_chat_service as dcs
from services import dream_worker as dw
from services import meme_initiative as meme
from services import nostalgia_worker as nw
from services import mca_dream_history as hist
from services.database import DatabaseService
from services.direct_chat_service import DecisionCandidate


@pytest.fixture(autouse=True)
def _clean_event_buffer():
    mca_events.reset_pending()
    yield
    mca_events.reset_pending()


class ScriptedSource:
    """External provider boundary stub for deterministic local tests."""

    def __init__(self, *, probability=0.0, index=0, value=None,
                 source="quantum", provider="lfdr", deferred=False,
                 reason=None):
        self.probability = probability
        self.index = index
        self.value = value
        self.source = source
        self.provider = provider
        self.deferred = deferred
        self.reason = reason
        self.calls = []

    async def choose(self, primary, alternatives, **kwargs):
        return await mrs.ExplorationPolicy(self).choose(primary, alternatives,
                                                        **kwargs)

    async def draw_probability(self, **kwargs):
        self.calls.append(("prob", kwargs))
        if self.deferred:
            return mrs.DrawResult(
                value=None, deferred=True,
                reason=self.reason or "provider_unavailable",
                source=self.source, selected_source=self.source,
                provider_id=self.provider, provider=self.provider,
                draw_id=f"p{len(self.calls)}",
                policy_version=kwargs.get("policy_version"))
        return mrs.DrawResult(
            value=(self.probability if self.value is None else self.value),
            source=self.source, selected_source="quantum",
            provider_id=self.provider, provider=self.provider,
            draw_id=f"p{len(self.calls)}", policy_version=kwargs.get(
                "policy_version"))

    async def draw_index(self, n, **kwargs):
        self.calls.append(("index", kwargs))
        if self.deferred:
            return mrs.DrawResult(
                index=None, deferred=True,
                reason=self.reason or "provider_unavailable",
                source=self.source, selected_source=self.source,
                provider_id=self.provider, provider=self.provider,
                draw_id=f"i{len(self.calls)}",
                policy_version=kwargs.get("policy_version"))
        return mrs.DrawResult(index=min(max(0, int(self.index)), max(0, n - 1)),
                              source=self.source, selected_source="quantum",
                              provider_id=self.provider, provider=self.provider,
                              draw_id=f"i{len(self.calls)}",
                              policy_version=kwargs.get("policy_version"))


class _FakeBot:
    def __init__(self):
        self.id = 4242
        self.sent = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text))

        class _Msg:
            message_id = 9000 + len(self.sent)

        return _Msg()


async def _fresh_db(tmp_path, name="q1.db"):
    db = DatabaseService(str(tmp_path / name))
    await db.initialize()
    return db


async def _events(db, *, chat_id=None, event_name="random_uses"):
    await mca_events.flush_events(db)
    cur = await db.db.execute(
        "SELECT event_name, outcome, reason_code, stage, chat_id, "
        "entity_ids, trace_id FROM mca_events WHERE event_name = ? "
        "AND (? IS NULL OR chat_id = ?) ORDER BY id", (event_name, chat_id,
                                                       chat_id))
    out = []
    for row in await cur.fetchall():
        item = dict(row)
        try:
            item["entity"] = json.loads(item.get("entity_ids") or "{}")
        except Exception:
            item["entity"] = {}
        out.append(item)
    return out


def _cand(cid, *, priority=0, refs=()):
    return DecisionCandidate(candidate_id=cid, action="reply",
                             reason_code="default", source="intent",
                             priority=priority, source_refs=refs,
                             admissible=True)


@pytest.mark.asyncio
async def test_q09_same_pool_different_draws_change_admissible_focus(
        tmp_path, monkeypatch):
    db = await _fresh_db(tmp_path, "q09.db")
    try:
        primary = _cand("primary", priority=9)
        alt1 = _cand("alt-1")
        alt2 = _cand("alt-2")
        pool = [primary, alt1, alt2]
        src0 = ScriptedSource(probability=0.0, index=0)
        src1 = ScriptedSource(probability=0.0, index=1)
        monkeypatch.setattr(mx, "get_source", lambda db=None: src0)
        choice0, res0 = await mx.choose_conversation_alternative(
            db, chat_id=-9, operation_id="same-pool-0", primary=primary,
            pool=pool, source=src0)
        monkeypatch.setattr(mx, "get_source", lambda db=None: src1)
        choice1, res1 = await mx.choose_conversation_alternative(
            db, chat_id=-9, operation_id="same-pool-1", primary=primary,
            pool=pool, source=src1)
        assert choice0.selected.candidate_id != choice1.selected.candidate_id
        assert {choice0.selected.candidate_id, choice1.selected.candidate_id} \
            <= {"alt-1", "alt-2"}
        assert res0.baseline_ref == res1.baseline_ref == "primary"
        assert res0.selection_changed and res1.selection_changed
        evs = await _events(db)
        for op, chosen in (("same-pool-0", choice0.selected.candidate_id),
                           ("same-pool-1", choice1.selected.candidate_id)):
            found = [e for e in evs if e["entity"].get("operation_id") == op]
            assert found, op
            entity = found[-1]["entity"]
            assert entity["baseline_focus_ref"] == "primary"
            assert entity["deterministic_reference_choice"] == "primary"
            assert entity["chosen_focus_ref"] == chosen
            assert entity["selection_changed"] is True
        # Baseline kept for comparison; decision layer accepts the chosen focus
        # and metadata reports actual source.
        decision = mi.decide_initiative(
            situation=mi.InitiativeSituation(trigger_kind="intent_due",
                                             chat_id=-9),
            candidates=pool, random_choice=choice0)
        assert decision.selected_candidate == choice0.selected.candidate_id
        assert decision.random_metadata.get("actual_source") == "quantum"
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_i05_initiative_selection_changed_and_delivered_without_forced_publish(
        tmp_path, monkeypatch):
    db = await _fresh_db(tmp_path, "i05.db")
    try:
        svc = mi.get_service(db)
        intent_id, created = await svc.create_intent(
            -15, "follow_up", "unanswered_question",
            goal="Спросить про встречу", source_refs=("msg:1",),
            not_before=0, activation_condition="time_due")
        assert created
        alt = mi.candidate_from_trigger(
            trigger_kind="intent_due", chat_id=-15, intent_id=intent_id)
        primary = mi.candidate_from_trigger(
            trigger_kind="intent_due", chat_id=-15)
        primary.priority = 5
        src = ScriptedSource(probability=0.0, index=0)
        monkeypatch.setattr(mx, "get_source", lambda db=None: src)
        bot = _FakeBot()
        result = await dcs.handle_initiative(
            bot=bot, chat_id=-15,
            situation=mi.InitiativeSituation(trigger_kind="intent_due",
                                             chat_id=-15),
            candidates=[alt, primary], prepared_text="давай вспомним встречу",
            db=db, correlation_id="q09-corr-ok")
        assert result["status"] == "sent"
        assert bot.sent and bot.sent[0][0] == -15
        await mca_events.flush_events(db)
        evs = await _events(db)
        mine = [e for e in evs
                if e["entity"].get("operation_id") == "q09-corr-ok"]
        assert any(e["entity"].get("influence_stage") == "selected"
                   and e["entity"].get("selection_changed") is True
                   for e in mine)
        assert any(e["entity"].get("influence_stage") == "decision_delivered"
                   and e["entity"].get("decision_delivered") is True
                   for e in mine)
        published = [e for e in mine
                     if e["entity"].get("influence_stage") == "published"]
        assert published and published[-1]["entity"].get(
            "published_or_persisted") is True and published[-1]["entity"].get(
            "evidence_count") == 1
        cur = await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_bot_outputs "
            "WHERE correlation_id = ?", ("q09-corr-ok",))
        assert int((await cur.fetchone())["n"]) == 1

        # Negative: same eligible pool, but a hard context gate silences — no
        # forced publish, no fake ledger row; selection is still recorded.
        before = len(bot.sent)
        silent = await dcs.handle_initiative(
            bot=bot, chat_id=-15,
            situation=mi.InitiativeSituation(
                trigger_kind="intent_due", chat_id=-15,
                sensitive_moment=True),
            candidates=[alt, primary], prepared_text="не публиковать",
            db=db, correlation_id="q09-corr-silent")
        assert silent["status"] == "silent"
        assert len(bot.sent) == before
        await mca_events.flush_events(db)
        evs = await _events(db)
        silent_ev = [e for e in evs
                     if e["entity"].get("operation_id") == "q09-corr-silent"]
        assert any(e["entity"].get("selection_changed") is True
                   for e in silent_ev)
        dec_ev = [e for e in silent_ev
                  if e["entity"].get("influence_stage")
                  == "decision_delivered"]
        assert dec_ev and dec_ev[-1]["entity"].get(
            "decision_delivered") is False
        cur = await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_bot_outputs "
            "WHERE correlation_id = ?", ("q09-corr-silent",))
        assert int((await cur.fetchone())["n"]) == 0
    finally:
        await db.close()


async def _seed_archive_messages(db, chat_id=-100):
    rows = [
        (chat_id, 1, "обсуждение старых встреч в октябре", 1696118400),
        (chat_id, 1, "подробности октябрьской встречи друзей", 1696204800),
        (chat_id, 1, "обсуждение старых встреч в ноябре", 1698796800),
        (chat_id, 1, "подробности ноябрьской встречи друзей", 1698883200),
    ]
    for cid, uid, text, ts in rows:
        await db.db.execute(
            "INSERT INTO smart_messages (chat_id, user_id, text, timestamp) "
            "VALUES (?,?,?,?)", (cid, uid, text, ts))
    await db.db.commit()


@pytest.mark.asyncio
async def test_i01_archive_focus_selection_persisted_success_and_retry(
        tmp_path):
    db = await _fresh_db(tmp_path, "i01_success.db")
    try:
        await _seed_archive_messages(db)
        src = ScriptedSource(probability=0.0, index=1)
        sel = await mx.select_archive_sample(
            db, src, package_run_id="q1-run", chat_ids=[-100])
        assert sel["status"] == "selected"
        assert sel["baseline_focus_ref"] != sel["chosen_focus_ref"]
        assert sel["selection_changed"] is True
        outcome = await mx._archive_sample_select_and_enqueue(
            db, src, package_run_id="q1-run")
        assert outcome["status"] == "selected" and outcome["job_id"]
        status = await mx.execute_archive_sample_job(
            db, outcome["job_id"], llm=None)
        assert status == "succeeded"
        cur = await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_episodes WHERE chat_id = -100")
        episodes_n = int((await cur.fetchone())["n"])
        assert episodes_n > 0
        lifecycle = await _events(db, event_name="random_uses_lifecycle")
        persisted = [e for e in lifecycle
                     if e["entity"].get("influence_stage") == "persisted"]
        assert persisted
        ent = persisted[-1]["entity"]
        assert ent["selection_changed"] is True
        assert ent["decision_delivered"] is True
        assert ent["published_or_persisted"] is True
        assert ent["evidence_count"] == episodes_n
        refs = ent.get("persisted_refs") or []
        assert any(str(r).startswith("episode:") for r in refs)
        assert any(str(r).startswith("mca_archive_coverage:")
                   for r in refs)
        assert ent["final"] == mx.FINAL_STORED_ONLY
        assert ent["coverage_episodes_after"] >= 1
        assert persisted[-1]["outcome"] == "success"
        # Retry/idempotency: same terminal job cannot re-write or duplicate.
        again = await mx.execute_archive_sample_job(
            db, outcome["job_id"], llm=None)
        assert again in ("already_running", "missing")
        cur = await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_episodes WHERE chat_id = -100")
        assert int((await cur.fetchone())["n"]) == episodes_n
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_i01_archive_zero_written_reports_not_persisted_honestly(
        tmp_path):
    db = await _fresh_db(tmp_path, "i01_zero.db")
    try:
        await _seed_archive_messages(db)
        src = ScriptedSource(probability=0.0, index=1)
        outcome = await mx._archive_sample_select_and_enqueue(
            db, src, package_run_id="q1-zero")
        assert outcome["status"] == "selected"
        # Simulate idempotent duplicate: range already has the same segment
        # stored, so process_batch writes 0 new episodes on job execution.
        from services.mca_episodes import EpisodeService
        job = await (await db.db.execute(
            "SELECT payload FROM task_jobs WHERE job_id = ?",
            (outcome["job_id"],))).fetchone()
        payload = json.loads(job["payload"])
        rows = [dict(r) for r in await (await db.db.execute(
            "SELECT id, chat_id, user_id, text, reply_to_id, timestamp, "
            "tg_message_id FROM smart_messages WHERE chat_id = ? AND id >= ? "
            "AND id <= ? ORDER BY id", (int(payload["chat_id"]),
                                        int(payload["id_from"]),
                                        int(payload["id_to"])))).fetchall()]
        pre = await EpisodeService(db, llm=None).process_batch(-100, rows)
        assert pre.get("extracted", 0) > 0
        before = int((await (await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_episodes WHERE chat_id = -100"
        )).fetchone())["n"])
        status = await mx.execute_archive_sample_job(
            db, outcome["job_id"], llm=None)
        assert status == "succeeded"
        after = int((await (await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_episodes WHERE chat_id = -100"
        )).fetchone())["n"])
        assert after == before
        lifecycle = await _events(db, event_name="random_uses_lifecycle")
        zero = [e for e in lifecycle
                if e["entity"].get("influence_stage") == "not_persisted"]
        assert zero
        ent = zero[-1]["entity"]
        assert ent["selection_changed"] is True
        assert ent["decision_delivered"] is False
        assert ent["published_or_persisted"] is False
        assert ent["evidence_count"] == 0
        assert ent["persisted_refs"] == []
        assert ent["final"] == mx.FINAL_NOT_USED
        assert ent["rejection_reason"] == "exploration_not_used"
        assert zero[-1]["outcome"] == "skipped"
        # Coverage-only state is visible separately, never as episode evidence.
        assert ent["coverage_updated"] is True
        assert ent["coverage_episodes_after"] == ent["coverage_episodes_before"]
        again = await mx.execute_archive_sample_job(
            db, outcome["job_id"], llm=None)
        assert again in ("already_running", "missing")
    finally:
        await db.close()



@pytest.mark.asyncio
async def test_i02_nostalgia_direction_uses_qan_focus_with_truthful_trace(
        tmp_path, monkeypatch):
    db = await _fresh_db(tmp_path, "i02.db")
    try:
        src = ScriptedSource(value=0.99, source="quantum", provider="lfdr")
        monkeypatch.setattr(mx, "get_source", lambda db=None: src)
        async def _allowed(*a, **k):
            return True, None
        monkeypatch.setattr(mx, "exploration_allowed", _allowed)
        worker = nw.NostalgiaWorker(db, memory=None, store=None,
                                    llm=None, bot=None, bot_id=1)
        ordered = [{"year": 2020 + i, "topical": False, "start_ts": 100 + i,
                    "end_ts": 200 + i, "weight_score": 1.0 + i,
                    "memory_ref": f"episode:ep-{i}"} for i in range(5)]
        info = {}
        chosen = await worker._direction_pick(-30, ordered, info)
        assert chosen == 4
        direction = info["direction"]
        assert direction["baseline_focus_ref"] == "episode:ep-0"
        assert direction["chosen_focus_ref"] == "episode:ep-4"
        assert direction["deterministic_reference_choice"] == "episode:ep-0"
        assert direction["selection_changed"] is True
        # B1: helper only picks direction; delivery is not claimed until
        # _pick_candidate actually applies it to candidate/prompt.
        assert direction["decision_delivered"] is False
        evs = await _events(db)
        mine = [e for e in evs
                if e["entity"].get("operation_id")
                == direction["operation_id"]]
        assert mine and mine[-1]["entity"].get("selection_changed") is True
        assert mine[-1]["entity"].get("decision_delivered") is False
        assert mine[-1]["entity"].get("chosen_focus_ref") == "episode:ep-4"
    finally:
        await db.close()



async def _run_nostalgia_pick(tmp_path, monkeypatch, *, u, pool_size,
                              name, deferred=False, reason=None):
    db = await _fresh_db(tmp_path, name)
    src = ScriptedSource(value=u, source="quantum", provider="lfdr",
                         deferred=deferred, reason=reason)
    monkeypatch.setattr(mx, "get_source", lambda db=None: src)
    async def _allowed(*a, **k):
        return True, None
    monkeypatch.setattr(mx, "exploration_allowed", _allowed)
    worker = nw.NostalgiaWorker(db, memory=None, store=None,
                                llm=None, bot=None, bot_id=1)

    def _eps():
        return [{
            "year": 2020 + i, "topical": False, "start_ts": 100 + i * 1000,
            "end_ts": 200 + i * 1000, "year_start_ts": 100 + i * 1000,
            "year_end_ts": 200 + i * 1000,
            "rows": [{"message_key": f"m{i}", "timestamp": 150 + i * 1000,
                      "text": f"msg{i}", "user_id": 1}],
            "weight_score": 1.0 + i, "memory_ref": f"episode:ep-{i}",
            "relevance": 0.5 + i * 0.1, "usage_stale": False,
            "messages": 1, "message_keys": [f"m{i}"]}
            for i in range(pool_size)]

    async def _told(*a, **k):
        return []
    async def _recent(*a, **k):
        return [], []
    async def _sem(*a, **k):
        eps = _eps()
        return eps, len(eps), None
    async def _them(*a, **k):
        return [], None
    async def _cal(*a, **k):
        return []
    async def _golden(*a, **k):
        return []
    async def _names(*a, **k):
        return {}
    worker._told_identities = _told
    worker._recent_context = _recent
    worker._semantic_episodes = _sem
    worker._thematic_episodes = _them
    worker._calendar_episodes = _cal
    worker._golden_rows = _golden
    worker._display_names = _names
    worker._episode_lines = lambda ep, names, tz: [
        f"ep:{ep.get('memory_ref')} year:{ep.get('year')}"]
    candidate, info = await worker._pick_candidate(-40, int(time.time()))
    evs = await _events(db, chat_id=-40)
    inf = [e for e in evs
           if e["entity"].get("purpose") == "memory_recall"]
    await db.close()
    return candidate, info, inf


@pytest.mark.asyncio
@pytest.mark.parametrize("pool_size", [2, 3, 4, 5])
async def test_i02_pick_candidate_applies_qan_focus_for_all_pool_sizes(
        tmp_path, monkeypatch, pool_size):
    """B1 regression: different QAN draws must change real candidate output,
    not only helper metadata, for small (2–4) and larger pools."""
    mca_events.reset_pending()
    cand0, info0, ev0 = await _run_nostalgia_pick(
        tmp_path, monkeypatch, u=0.0, pool_size=pool_size,
        name=f"i02-s{pool_size}-base.db")
    mca_events.reset_pending()
    cand1, info1, ev1 = await _run_nostalgia_pick(
        tmp_path, monkeypatch, u=0.99, pool_size=pool_size,
        name=f"i02-s{pool_size}-changed.db")
    refs0 = [e["memory_ref"] for e in cand0["episodes"]]
    refs1 = [e["memory_ref"] for e in cand1["episodes"]]
    assert refs0[0] == info0["direction"]["baseline_focus_ref"]
    assert refs1[0] == info1["direction"]["chosen_focus_ref"]
    assert refs0 != refs1 or cand0["year_lines"] != cand1["year_lines"]
    assert cand0["year_lines"] or cand0["text"]
    # Baseline index0 draw must not claim influence/delivery: same candidate
    # content/order/prompt, selection_changed=false, decision_delivered=false,
    # and no decision-delivered/published event.
    assert info0["direction"]["selection_changed"] is False
    assert info0["direction"]["decision_delivered"] is False
    assert cand0["_qan_influence"].get("decision_delivered") is False
    assert not any(e["entity"].get("influence_stage")
                   == "decision_delivered" for e in ev0)
    dummy = nw.NostalgiaWorker.__new__(nw.NostalgiaWorker)
    mca_events.reset_pending()
    dummy._emit_qan_persisted(-40, cand0)
    assert mca_events.pending_size() == 0
    dummy._emit_qan_persisted(-40, cand1)
    assert mca_events.pending_size() == 1
    mca_events.reset_pending()
    assert info1["direction"]["selection_changed"] is True
    assert info1["direction"]["decision_delivered"] is True
    dec1 = [e for e in ev1
            if e["entity"].get("influence_stage") == "decision_delivered"]
    assert dec1 and dec1[-1]["entity"].get("decision_delivered") is True
    assert dec1[-1]["entity"].get("chosen_focus_ref") == refs1[0]
    if pool_size > 4:
        assert len(refs1) == 4 and refs1 != refs0


@pytest.mark.asyncio
async def test_i02_pick_candidate_deferred_draw_no_false_influence(
        tmp_path, monkeypatch):
    mca_events.reset_pending()
    cand, info, ev = await _run_nostalgia_pick(
        tmp_path, monkeypatch, u=0.99, pool_size=4,
        name="i02-deferred.db", deferred=True,
        reason="provider_unavailable")
    refs = [e["memory_ref"] for e in cand["episodes"]]
    assert refs == ["episode:ep-3", "episode:ep-2",
                    "episode:ep-1", "episode:ep-0"]
    assert info["direction"]["deferred"] is True
    assert info["direction"].get("decision_delivered") is not True
    assert cand["_qan_influence"].get("decision_delivered") is not True
    assert not any(e["entity"].get("influence_stage")
                   == "decision_delivered" for e in ev)
    dummy = nw.NostalgiaWorker.__new__(nw.NostalgiaWorker)
    mca_events.reset_pending()
    dummy._emit_qan_persisted(-40, cand)
    assert mca_events.pending_size() == 0


@pytest.mark.asyncio
async def test_i02_single_eligible_episode_does_not_claim_influence(
        tmp_path, monkeypatch):
    mca_events.reset_pending()
    cand, info, ev = await _run_nostalgia_pick(
        tmp_path, monkeypatch, u=0.99, pool_size=1, name="i02-single.db")
    assert cand is not None
    assert [e["memory_ref"] for e in cand["episodes"]] == ["episode:ep-0"]
    assert ev == []
    assert "direction" not in info
    assert cand.get("_qan_influence") == {}


@pytest.mark.asyncio
async def test_i03_ordinary_sleep_qan_focus_persists_truthful_influence(
        tmp_path, monkeypatch):
    db = await _fresh_db(tmp_path, "i03.db")
    try:
        now = int(time.time())
        for text, imp in (
                ("вася платит деньги в баре раз", 4),
                ("вася платит деньги в баре два", 4),
                ("петя купил новую машину раз", 4),
                ("петя купил новую машину два", 4)):
            await db.insert_graph_fact(-100, text, "chat_history", None,
                                       importance=imp)
        class _LLM:
            def __init__(self):
                self.calls = 0
            async def generate(self, messages, temperature=None, **kwargs):
                self.calls += 1
                return json.dumps({"beliefs": [{
                    "text": f"вывод номер {self.calls}",
                    "evidence": [1, 2]}]}, ensure_ascii=False)
        src = ScriptedSource(probability=0.0, index=1)
        monkeypatch.setattr(mx, "get_source", lambda db=None: src)
        async def _yes(*a, **k):
            return True
        monkeypatch.setattr(mca_gates, "random_source_enabled_for_chat", _yes)
        monkeypatch.setattr(mca_gates, "random_source_enabled", lambda: True)
        monkeypatch.setattr(mca_gates, "random_uses_enabled", lambda: True)
        class _Hot:
            def get(self, key, default=None):
                vals = {"memory.dream_enabled": True,
                        "memory.dream_repeat_threshold": 2,
                        "memory.dream_importance_sum_threshold": 8}
                return vals.get(key, default)
        from services import hot_config as hot
        monkeypatch.setattr(hot, "_cache", _Hot())
        worker = dw.DreamWorker(db, memory=None, llm=_LLM())
        out = await worker._process_chat(-100, now, manual=True,
                                         fallback_active=False)
        assert out["clusters"] >= 2 and out["distilled"] >= 2
        evs = await _events(db)
        selected = [e for e in evs
                    if e["entity"].get("purpose") == "sleep_after_consolidation"
                    and e["entity"].get("influence_stage") == "selected"]
        assert selected and selected[-1]["entity"].get(
            "selection_changed") is True
        persisted = [e for e in evs
                     if e["entity"].get("purpose") == "sleep_after_consolidation"
                     and e["entity"].get("influence_stage") == "persisted"]
        assert persisted and persisted[-1]["entity"].get(
            "decision_delivered") is True
        assert persisted[-1]["entity"].get("published_or_persisted") is True
        refs = persisted[-1]["entity"].get("persisted_refs") or []
        assert any(str(r).startswith("graph_fact:") for r in refs)
        # Real persisted revision + watermark; repeat is idempotent (no new).
        cur = await db.db.execute(
            "SELECT COUNT(*) AS n FROM graph_facts WHERE kind='belief'")
        beliefs = int((await cur.fetchone())["n"])
        assert beliefs >= 2
        state = await db.get_dream_state(-100)
        assert state and int(state["last_processed_fact_id"]) > 0
        out2 = await worker._process_chat(-100, now, manual=True,
                                          fallback_active=False)
        assert out2["distilled"] == 0
        cur = await db.db.execute(
            "SELECT COUNT(*) AS n FROM graph_facts WHERE kind='belief'")
        assert int((await cur.fetchone())["n"]) == beliefs
    finally:
        await db.close()


@pytest.mark.asyncio
async def test_i04_deep_selection_meta_keeps_reference_choice_and_changed():
    rows = [
        {"id": 1, "chat_id": -1, "fact": "старое событие альфа",
         "message_timestamp": 1600000000, "tg_message_id": 11},
        {"id": 2, "chat_id": -1, "fact": "старое событие бета",
         "message_timestamp": 1600000001, "tg_message_id": 12},
        {"id": 3, "chat_id": -1, "fact": "старое событие гамма",
         "message_timestamp": 1600000002, "tg_message_id": 13},
    ]
    class _Mem:
        _vec_available = False
        async def retrieve_fact_candidates(self, chat_id, query, limit=20):
            return list(rows)
    class _PickShifted:
        def pick(self, candidates, *, chat_id, purpose, k):
            pool = list(candidates)
            items = (pool[1:] + pool[:1])[:k]
            return items, {"source": "quantum", "purpose": purpose,
                           "seed": None, "k": k, "pool": len(candidates),
                           "picked": [1, 2]}
    sel = await hist.select_historical_candidates(
        _Mem(), None, -1, "query", top_k=2, now=1700000000,
        min_age_days=1, random_source=_PickShifted())
    meta = sel.selection_meta
    assert meta["baseline_focus_ref"] == "tg:-1:13"
    assert meta["chosen_focus_ref"] == "tg:-1:12"
    assert meta["deterministic_reference_choice"] == "tg:-1:13"
    assert meta["selection_changed"] is True
    assert meta["chosen_refs"] == ["tg:-1:12", "tg:-1:13"]


@pytest.mark.asyncio
async def test_i06_meme_focus_changes_summary_input_keeps_prompts_and_ledger(
        tmp_path):
    rows = [
        {"chat_id": -20, "id": 1, "text": "реплика про кота"},
        {"chat_id": -20, "id": 2, "text": "реплика про собаку"},
        {"chat_id": -20, "id": 3, "text": "реплика про рыб"},
    ]
    seen = {}
    class _Source:
        def __init__(self, u_focus):
            self.u_focus = u_focus
            self.calls = 0
        async def draw_probability(self, **kwargs):
            self.calls += 1
            return mrs.DrawResult(
                value=(0.0 if self.calls == 1 else self.u_focus),
                source="quantum", selected_source="quantum",
                provider_id="lfdr", provider="lfdr",
                draw_id=f"m{self.calls}")
    async def _summarizer(cid, summary_rows, system):
        seen["rows"] = list(summary_rows)
        seen["system"] = system
        return f"выжимка по {summary_rows[0]['text']}"
    async def _joke(cid, summary, instruction):
        seen["summary"] = summary
        seen["instruction"] = instruction
        return "короткий прикол"
    class _Provider:
        async def __call__(self, prompt, chat_id, job_id):
            seen["prompt"] = prompt
            return type("R", (), {"ok": True, "called": True, "reason": "",
                                  "content": b"png"})()
    class _Sender:
        async def __call__(self, chat_id, content, prompt):
            return type("M", (), {"message_id": 555})()
    from services.meme_initiative import SqliteQuotaLedger
    led = SqliteQuotaLedger(str(tmp_path / "meme.db"))
    led.apply_schema()
    import services.meme_initiative as meme_mod
    now = datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)
    settings = meme_mod.MemeSettings(
        enabled=True, window_messages=8, daily_limit=3, cooldown_seconds=0,
        min_messages=1, trigger_probability=1.0)
    src = _Source(0.9)
    result = await meme_mod.consider_chat(
        None, -20, settings=settings, ledger=led, now=now,
        tz_name="UTC", tz_source="utc_fallback",
        initiative_enabled=lambda: True,
        image_status={"available": True, "reason": "ok", "health": "healthy",
                      "configured": True, "module_enabled": True},
        random_source=src, messages=rows, summarizer=_summarizer,
        joke_generator=_joke, image_provider=_Provider(),
        publish_gate=lambda _cid: _ok(), sender=_Sender(),
        model_chars=200)
    assert result.published is True and result.reason == "sent"
    # QAN selected the last eligible row as focus (u=0.9 -> index 2) and it is
    # first in the real summary input; all 3 rows preserved; prompts untouched.
    assert seen["rows"][0]["text"] == "реплика про рыб"
    assert len(seen["rows"]) == 3
    assert seen["system"] == meme_mod.MEME_SUMMARY_SYSTEM_PROMPT
    assert seen["prompt"] == f"{meme_mod.MEME_IMAGE_PROMPT} короткий прикол"
    assert seen["summary"] == "выжимка по реплика про рыб"
    all_rows = led.attempts(-20)
    influence = None
    for row in all_rows:
        f = meme_mod.parse_attempt_facts(row)
        inf = (f or {}).get("influence")
        if inf:
            influence = inf
            break
    assert influence and influence["selection_changed"] is True
    assert influence["chosen_focus_ref"] == "msg:3"
    assert influence["baseline_focus_ref"] == "msg:1"
    assert influence["decision_delivered"] is True
    # published outcome reaches the existing ledger (one spent slot, no fake).
    assert led.spent(-20, now.strftime("%Y-%m-%d")) == 1


async def _ok():
    return True, "ok"
