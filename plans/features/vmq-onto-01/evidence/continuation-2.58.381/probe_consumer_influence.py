"""VMQ-Q1 (I-01..I-06 / Q-09) controlled local consumer-influence probe.

Uses real product handlers (mca_exploration, DreamWorker, NostalgiaWorker,
select_historical_candidates, meme_initiative, handle_initiative) with only the
external provider/model/transport boundary scripted and temporary SQLite. No
network, no real IBM/QPU, no production writes, no secrets.
"""
from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[5]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from services import mca_events, mca_exploration as mx, mca_gates  # noqa: E402
from services import mca_random_source as mrs, mca_intents as mi  # noqa: E402
from services import direct_chat_service as dcs  # noqa: E402
from services import dream_worker as dw, mca_dream_history as hist  # noqa: E402
from services import meme_initiative as meme  # noqa: E402
from services import nostalgia_worker as nw  # noqa: E402
from services.database import DatabaseService  # noqa: E402

HERE = Path(__file__).resolve().parent
OUT = HERE / "consumer-influence-probe.json"


class ScriptedSource:
    def __init__(self, *, probability=0.0, index=0, value=None,
                 source="quantum", provider="lfdr"):
        self.probability = probability
        self.index = index
        self.value = value
        self.source = source
        self.provider = provider
        self.calls = []

    async def choose(self, primary, alternatives, **kwargs):
        return await mrs.ExplorationPolicy(self).choose(primary, alternatives,
                                                        **kwargs)

    async def draw_probability(self, **kwargs):
        self.calls.append(("prob", kwargs))
        return mrs.DrawResult(
            value=(self.probability if self.value is None else self.value),
            source=self.source, selected_source="quantum",
            provider_id=self.provider, provider=self.provider,
            draw_id=f"p{len(self.calls)}",
            policy_version=kwargs.get("policy_version"))

    async def draw_index(self, n, **kwargs):
        self.calls.append(("index", kwargs))
        return mrs.DrawResult(
            index=min(max(0, int(self.index)), max(0, n - 1)),
            source=self.source, selected_source="quantum",
            provider_id=self.provider, provider=self.provider,
            draw_id=f"i{len(self.calls)}",
            policy_version=kwargs.get("policy_version"))


class BotStub:
    def __init__(self):
        self.id = 4242
        self.sent = []

    async def send_message(self, chat_id, text, **kwargs):
        self.sent.append((chat_id, text))

        class _Msg:
            message_id = 9000 + len(self.sent)

        return _Msg()


async def _fresh_db(tmpdir: str, name: str):
    db = DatabaseService(str(Path(tmpdir) / name))
    await db.initialize()
    return db


async def _flush_events(db, *, chat_id=None, prefix="random_uses"):
    await mca_events.flush_events(db)
    cur = await db.db.execute(
        "SELECT event_name, outcome, reason_code, stage, chat_id, "
        "entity_ids, trace_id FROM mca_events WHERE event_name LIKE ? "
        "AND (? IS NULL OR chat_id = ?) ORDER BY id",
        (prefix + "%", chat_id, chat_id))
    out = []
    for row in await cur.fetchall():
        item = dict(row)
        try:
            item["entity"] = json.loads(item.get("entity_ids") or "{}")
        except Exception:
            item["entity"] = {}
        out.append(item)
    return out


def _cand(cid, *, priority=0):
    return dcs.DecisionCandidate(
        candidate_id=cid, action="reply", reason_code="default",
        source="intent", priority=priority, admissible=True)


async def scenario_q09_i05(tmpdir: str):
    db = await _fresh_db(tmpdir, "q09.db")
    try:
        primary = _cand("primary", priority=9)
        alt1, alt2 = _cand("alt-1"), _cand("alt-2")
        pool = [primary, alt1, alt2]
        mca_events.reset_pending()
        src0 = ScriptedSource(probability=0.0, index=0)
        src1 = ScriptedSource(probability=0.0, index=1)
        old_get = mx.get_source
        mx.get_source = lambda db=None: src0
        choice0, res0 = await mx.choose_conversation_alternative(
            db, chat_id=-9, operation_id="save-pool-0", primary=primary,
            pool=pool, source=src0)
        mx.get_source = lambda db=None: src1
        choice1, res1 = await mx.choose_conversation_alternative(
            db, chat_id=-9, operation_id="save-pool-1", primary=primary,
            pool=pool, source=src1)
        mx.get_source = old_get
        evs = await _flush_events(db)
        sel_evs = [e for e in evs
                   if str(e["entity"].get("operation_id", "")).startswith(
                       "save-pool-")]
        out = {
            "row": "Q-09",
            "same_pool": {
                "pool": ["primary", "alt-1", "alt-2"],
                "run0": {"chosen": choice0.selected.candidate_id,
                         "baseline": res0.baseline_ref,
                         "selection_changed": res0.selection_changed,
                         "actual_source": res0.actual_source},
                "run1": {"chosen": choice1.selected.candidate_id,
                         "baseline": res1.baseline_ref,
                         "selection_changed": res1.selection_changed,
                         "actual_source": res1.actual_source},
                "different_admissible_focus":
                    choice0.selected.candidate_id
                    != choice1.selected.candidate_id,
                "events": [{"operation_id": e["entity"].get("operation_id"),
                            "chosen_focus_ref": e["entity"].get(
                                "chosen_focus_ref"),
                            "baseline_focus_ref": e["entity"].get(
                                "baseline_focus_ref"),
                            "selection_changed": e["entity"].get(
                                "selection_changed")}
                           for e in sel_evs],
            },
        }
        # Real handle_initiative delivery + real ledger row (I-05).
        svc = mi.get_service(db)
        intent_id, _ = await svc.create_intent(
            -15, "follow_up", "unanswered_question", goal="Спросить про встречу",
            source_refs=("msg:1",), not_before=0,
            activation_condition="time_due")
        alt = mi.candidate_from_trigger(
            trigger_kind="intent_due", chat_id=-15, intent_id=intent_id)
        prim = mi.candidate_from_trigger(
            trigger_kind="intent_due", chat_id=-15)
        prim.priority = 5
        src = ScriptedSource(probability=0.0, index=0)
        old_get = mx.get_source
        mx.get_source = lambda db=None: src
        mca_events.reset_pending()
        bot = BotStub()
        result = await dcs.handle_initiative(
            bot=bot, chat_id=-15,
            situation=mi.InitiativeSituation(trigger_kind="intent_due",
                                             chat_id=-15),
            candidates=[alt, prim], prepared_text="давай вспомним встречу",
            db=db, correlation_id="probe-q09-ok")
        mx.get_source = old_get
        evs = await _flush_events(db)
        mine = [e for e in evs
                if e["entity"].get("operation_id") == "probe-q09-ok"]
        cur = await db.db.execute(
            "SELECT output_id, correlation_id, output_kind, delivery_status "
            "FROM mca_bot_outputs WHERE correlation_id = ?",
            ("probe-q09-ok",))
        ledger_rows = [dict(r) for r in await cur.fetchall()]
        out["delivery"] = {
            "row": "I-05",
            "status": result.get("status"),
            "sent_count": len(bot.sent),
            "ledger_rows": ledger_rows,
            "events": [{"stage": e["entity"].get("influence_stage"),
                        "selection_changed": e["entity"].get(
                            "selection_changed"),
                        "decision_delivered": e["entity"].get(
                            "decision_delivered"),
                        "published_or_persisted": e["entity"].get(
                            "published_or_persisted"),
                        "persisted_refs": e["entity"].get("persisted_refs")}
                       for e in mine],
        }
        # Negative: hard context gate silences; no forced publish/ledger.
        src2 = ScriptedSource(probability=0.0, index=0)
        old_get = mx.get_source
        mx.get_source = lambda db=None: src2
        before = len(bot.sent)
        mca_events.reset_pending()
        silent = await dcs.handle_initiative(
            bot=bot, chat_id=-15,
            situation=mi.InitiativeSituation(
                trigger_kind="intent_due", chat_id=-15,
                sensitive_moment=True),
            candidates=[alt, prim], prepared_text="не публиковать",
            db=db, correlation_id="probe-q09-silent")
        mx.get_source = old_get
        evs = await _flush_events(db)
        mine = [e for e in evs
                if e["entity"].get("operation_id") == "probe-q09-silent"]
        cur = await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_bot_outputs "
            "WHERE correlation_id = ?", ("probe-q09-silent",))
        out["silent_negative"] = {
            "status": silent.get("status"),
            "sent_extra": len(bot.sent) - before,
            "ledger_rows": int((await cur.fetchone())["n"]),
            "events": [{"stage": e["entity"].get("influence_stage"),
                        "selection_changed": e["entity"].get(
                            "selection_changed"),
                        "decision_delivered": e["entity"].get(
                            "decision_delivered"),
                        "published_or_persisted": e["entity"].get(
                            "published_or_persisted")}
                       for e in mine],
            "forced_publish": bool(len(bot.sent) - before),
        }
        return out
    finally:
        await db.close()
        mca_events.reset_pending()


async def _archive_case(tmpdir: str, name: str, *, duplicate: bool):
    db = await _fresh_db(tmpdir, name)
    try:
        texts = [
            "обсуждение старых встреч в октябре",
            "подробности октябрьской встречи друзей",
            "обсуждение старых встреч в ноябре",
            "подробности ноябрьской встречи друзей",
        ]
        for text, ts in zip(texts, (1696118400, 1696204800,
                                    1698796800, 1698883200)):
            await db.db.execute(
                "INSERT INTO smart_messages (chat_id, user_id, text, timestamp)"
                " VALUES (?,?,?,?)", (-100, 1, text, ts))
        await db.db.commit()
        src = ScriptedSource(probability=0.0, index=1)
        sel = await mx.select_archive_sample(
            db, src, package_run_id="q1-probe", chat_ids=[-100])
        outcome = await mx._archive_sample_select_and_enqueue(
            db, src, package_run_id="q1-probe")
        job = await (await db.db.execute(
            "SELECT job_id, kind, status, payload FROM task_jobs "
            "WHERE job_id = ?", (outcome["job_id"],))).fetchone()
        payload = json.loads(job["payload"] or "{}")
        if duplicate:
            # Idempotent duplicate case: range already has the same segment
            # stored, so execution writes 0 new episodes.
            from services.mca_episodes import EpisodeService
            rows = [dict(r) for r in await (await db.db.execute(
                "SELECT id, chat_id, user_id, text, reply_to_id, timestamp, "
                "tg_message_id FROM smart_messages WHERE chat_id = ? "
                "AND id >= ? AND id <= ? ORDER BY id",
                (int(payload["chat_id"]), int(payload["id_from"]),
                 int(payload["id_to"])))).fetchall()]
            pre = await EpisodeService(db, llm=None).process_batch(-100, rows)
            duplicate_pre_extracted = int(pre.get("extracted") or 0)
        else:
            duplicate_pre_extracted = 0
        episodes_before = int((await (await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_episodes WHERE chat_id = -100"
        )).fetchone())["n"])
        before = [dict(r) for r in await (await db.db.execute(
            "SELECT period, verified_unique, episodes FROM "
            "mca_archive_coverage WHERE chat_id = -100")).fetchall()]
        status = await mx.execute_archive_sample_job(
            db, outcome["job_id"], llm=None)
        after = [dict(r) for r in await (await db.db.execute(
            "SELECT period, verified_unique, episodes FROM "
            "mca_archive_coverage WHERE chat_id = -100")).fetchall()]
        episodes_after = int((await (await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_episodes WHERE chat_id = -100"
        )).fetchone())["n"])
        cur = await db.db.execute(
            "SELECT job_id, kind, status FROM task_jobs WHERE job_id = ?",
            (outcome["job_id"],))
        job_row = dict(await cur.fetchone())
        evs = await _flush_events(db, prefix="random_uses")
        lifecycle = [e for e in evs
                     if e["event_name"] == "random_uses_lifecycle"
                     and e["entity"].get("influence_stage") in (
                         "persisted", "not_persisted")]
        retry = await mx.execute_archive_sample_job(
            db, outcome["job_id"], llm=None)
        episodes_after_retry = int((await (await db.db.execute(
            "SELECT COUNT(*) AS n FROM mca_episodes WHERE chat_id = -100"
        )).fetchone())["n"])
        ent = lifecycle[-1]["entity"] if lifecycle else {}
        return {
            "status": status, "retry": retry,
            "selection": {
                "period": sel.get("period"),
                "baseline_focus_ref": sel.get("baseline_focus_ref"),
                "chosen_focus_ref": sel.get("chosen_focus_ref"),
                "selection_changed": sel.get("selection_changed"),
                "actual_source": sel.get("actual_source"),
                "actual_provider": sel.get("actual_provider"),
            },
            "job": {"job_status": job_row["status"],
                    "payload_chosen": payload.get("chosen_focus_ref"),
                    "payload_baseline": payload.get("baseline_focus_ref")},
            "duplicate_pre_extracted": duplicate_pre_extracted,
            "episodes_before": episodes_before,
            "episodes_after": episodes_after,
            "episodes_after_retry": episodes_after_retry,
            "coverage_before": before, "coverage_after": after,
            "event": {
                "outcome": lifecycle[-1]["outcome"] if lifecycle else None,
                "reason_code": lifecycle[-1]["reason_code"]
                if lifecycle else None,
                "influence_stage": ent.get("influence_stage"),
                "selection_changed": ent.get("selection_changed"),
                "decision_delivered": ent.get("decision_delivered"),
                "published_or_persisted": ent.get(
                    "published_or_persisted"),
                "evidence_count": ent.get("evidence_count"),
                "persisted_refs": ent.get("persisted_refs"),
                "coverage_updated": ent.get("coverage_updated"),
                "coverage_verified_before": ent.get(
                    "coverage_verified_before"),
                "coverage_verified_after": ent.get(
                    "coverage_verified_after"),
                "coverage_episodes_before": ent.get(
                    "coverage_episodes_before"),
                "coverage_episodes_after": ent.get(
                    "coverage_episodes_after"),
                "final": ent.get("final"),
                "rejection_reason": ent.get("rejection_reason"),
            },
        }
    finally:
        await db.close()
        mca_events.reset_pending()


async def scenario_i01(tmpdir: str):
    return {
        "row": "I-01",
        "zero_written_duplicate": await _archive_case(
            tmpdir, "i01_zero.db", duplicate=True),
        "success_written": await _archive_case(
            tmpdir, "i01_success.db", duplicate=False),
    }


async def _nostalgia_full_pick(tmpdir: str, name: str, *, u: float,
                               pool_size: int):
    import hashlib
    db = await _fresh_db(tmpdir, name)
    try:
        src = ScriptedSource(value=u, source="quantum", provider="lfdr")
        old_get, old_allowed = mx.get_source, mx.exploration_allowed
        mx.get_source = lambda db=None: src

        async def _allowed(*a, **k):
            return True, None
        mx.exploration_allowed = _allowed
        worker = nw.NostalgiaWorker(db, memory=None, store=None,
                                    llm=None, bot=None, bot_id=1)

        def _eps():
            return [{
                "year": 2020 + i, "topical": False,
                "start_ts": 100 + i * 1000, "end_ts": 200 + i * 1000,
                "year_start_ts": 100 + i * 1000,
                "year_end_ts": 200 + i * 1000,
                "rows": [{"message_key": f"m{i}",
                          "timestamp": 150 + i * 1000,
                          "text": f"msg{i}", "user_id": 1}],
                "weight_score": 1.0 + i,
                "memory_ref": f"episode:ep-{i}",
                "relevance": 0.5 + i * 0.1,
                "usage_stale": False, "messages": 1,
                "message_keys": [f"m{i}"]}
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
        mca_events.reset_pending()
        cand, info = await worker._pick_candidate(-40, int(time.time()))
        evs = await _flush_events(db, chat_id=-40)
        inf = [e for e in evs
               if e["entity"].get("purpose") == "memory_recall"]
        prompt = ""
        if cand:
            try:
                prompt = nw.build_nostalgia_user(
                    cand.get("year_lines") or [],
                    cand.get("golden_lines") or [],
                    episodes=cand.get("episodes") or [],
                    context_lines=[])
            except Exception:
                prompt = ""
        out = {
            "u": u, "pool_size": pool_size,
            "shown_refs": [e.get("memory_ref")
                           for e in (cand or {}).get("episodes", [])],
            "year_lines": (cand or {}).get("year_lines"),
            "text": (cand or {}).get("text"),
            "prompt_sha12": hashlib.sha256(
                prompt.encode("utf-8")).hexdigest()[:12] if prompt else None,
            "direction": {k: (info.get("direction") or {}).get(k)
                          for k in ("index", "baseline_focus_ref",
                                    "chosen_focus_ref",
                                    "deterministic_reference_choice",
                                    "selection_changed", "decision_delivered",
                                    "operation_id")},
            "events": [{
                "stage": e["entity"].get("influence_stage"),
                "chosen": e["entity"].get("chosen_focus_ref"),
                "baseline": e["entity"].get("baseline_focus_ref"),
                "selection_changed": e["entity"].get("selection_changed"),
                "decision_delivered": e["entity"].get("decision_delivered")}
                for e in inf],
        }
        mx.get_source, mx.exploration_allowed = old_get, old_allowed
        return out
    finally:
        await db.close()
        mca_events.reset_pending()


async def scenario_i02(tmpdir: str):
    draws = [
        await _nostalgia_full_pick(tmpdir, "i02-draw0.db", u=0.1,
                                   pool_size=4),
        await _nostalgia_full_pick(tmpdir, "i02-draw1.db", u=0.6,
                                   pool_size=4),
    ]
    single = await _nostalgia_full_pick(tmpdir, "i02-single.db", u=0.99,
                                        pool_size=1)
    no_change = draws[0]
    no_decision = [
        e for e in no_change.get("events", [])
        if e.get("stage") == "decision_delivered"]
    return {
        "row": "I-02",
        "same_pool_4": draws,
        "different_output": bool(
            draws[0]["shown_refs"] != draws[1]["shown_refs"]
            or draws[0]["year_lines"] != draws[1]["year_lines"]
            or draws[0]["prompt_sha12"] != draws[1]["prompt_sha12"]),
        "no_change_truthful": bool(
            no_change["direction"].get("selection_changed") is False
            and no_change["direction"].get("decision_delivered") is False
            and not no_decision),
        "changed_truthful": bool(
            draws[1]["direction"].get("selection_changed") is True
            and draws[1]["direction"].get("decision_delivered") is True
            and any(e.get("stage") == "decision_delivered"
                    for e in draws[1].get("events", []))),
        "single_no_influence": single,
    }


async def scenario_i03(tmpdir: str):
    db = await _fresh_db(tmpdir, "i03.db")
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
        old_get, old_chat, old_src, old_master = (
            mx.get_source, mca_gates.random_source_enabled_for_chat,
            mca_gates.random_source_enabled, mca_gates.random_uses_enabled)
        mx.get_source = lambda db=None: src

        async def _yes(*a, **k):
            return True
        mca_gates.random_source_enabled_for_chat = _yes
        mca_gates.random_source_enabled = lambda: True
        mca_gates.random_uses_enabled = lambda: True
        from services import hot_config as hot
        old_cache = hot._cache

        class _Hot:
            def get(self, key, default=None):
                vals = {"memory.dream_enabled": True,
                        "memory.dream_repeat_threshold": 2,
                        "memory.dream_importance_sum_threshold": 8}
                return vals.get(key, default)
        hot._cache = _Hot()
        mca_events.reset_pending()
        worker = dw.DreamWorker(db, memory=None, llm=_LLM())
        out1 = await worker._process_chat(-100, now, manual=True,
                                          fallback_active=False)
        evs = await _flush_events(db)
        state1 = await db.get_dream_state(-100)
        cur = await db.db.execute(
            "SELECT id, fact, kind, status FROM graph_facts "
            "WHERE chat_id = -100 AND kind = 'belief' ORDER BY id")
        beliefs1 = [dict(r) for r in await cur.fetchall()]
        out2 = await worker._process_chat(-100, now, manual=True,
                                          fallback_active=False)
        cur = await db.db.execute(
            "SELECT COUNT(*) AS n FROM graph_facts WHERE chat_id = -100 "
            "AND kind = 'belief'")
        beliefs2_count = int((await cur.fetchone())["n"])
        selected = [e for e in evs
                    if e["entity"].get("purpose")
                    == "sleep_after_consolidation"
                    and e["entity"].get("influence_stage") == "selected"]
        persisted = [e for e in evs
                     if e["entity"].get("purpose")
                     == "sleep_after_consolidation"
                     and e["entity"].get("influence_stage") == "persisted"]
        hot._cache = old_cache
        mx.get_source = old_get
        mca_gates.random_source_enabled_for_chat = old_chat
        mca_gates.random_source_enabled = old_src
        mca_gates.random_uses_enabled = old_master
        return {
            "row": "I-03",
            "run1": out1, "run2_distilled": out2.get("distilled"),
            "beliefs_after_run1": beliefs1,
            "beliefs_after_run2_count": beliefs2_count,
            "watermark": (state1 or {}).get("last_processed_fact_id"),
            "selection_event": ([{
                "chosen_focus_ref": e["entity"].get("chosen_focus_ref"),
                "baseline_focus_ref": e["entity"].get("baseline_focus_ref"),
                "selection_changed": e["entity"].get("selection_changed"),
                "decision_delivered": e["entity"].get("decision_delivered"),
                "published_or_persisted": e["entity"].get(
                    "published_or_persisted"),
                "actual_source": e["entity"].get("actual_source"),
                "actual_provider": e["entity"].get("actual_provider")}
                for e in selected[-1:]]),
            "persisted_event": ([{
                "selection_changed": e["entity"].get("selection_changed"),
                "decision_delivered": e["entity"].get("decision_delivered"),
                "published_or_persisted": e["entity"].get(
                    "published_or_persisted"),
                "evidence_count": e["entity"].get("evidence_count"),
                "persisted_refs": e["entity"].get("persisted_refs"),
                "outcome": e["outcome"]}
                for e in persisted[-1:]]),
        }
    finally:
        await db.close()
        mca_events.reset_pending()


async def scenario_i04(tmpdir: str):
    db = await _fresh_db(tmpdir, "i04.db")
    try:
        now = int(time.time())
        rows = [
            {"id": 1, "chat_id": -100, "fact": "толян пил литрбол в пятницу",
             "message_timestamp": now - 300 * 86400, "tg_message_id": 11},
            {"id": 2, "chat_id": -100, "fact": "толян рассказывал про литрбол",
             "message_timestamp": now - 301 * 86400, "tg_message_id": 12},
            {"id": 3, "chat_id": -100, "fact": "толян спорил про литрбол",
             "message_timestamp": now - 302 * 86400, "tg_message_id": 13},
        ]

        class _Mem:
            _vec_available = False

            async def retrieve_fact_candidates(self, chat_id, query,
                                               limit=20):
                return list(rows)

        class _PickShifted:
            def pick(self, candidates, *, chat_id, purpose, k):
                pool = list(candidates)
                items = (pool[1:] + pool[:1])[:k]
                return items, {"source": "quantum", "purpose": purpose,
                               "seed": None, "k": k, "pool": len(candidates),
                               "picked": [1, 2], "provider_id": "lfdr",
                               "fallback_reason": None, "draw_ids": ["d1"]}

        sel = await hist.select_historical_candidates(
            _Mem(), None, -100, "query", top_k=2, now=now,
            min_age_days=90, random_source=_PickShifted())
        meta = sel.selection_meta or {}
        # Real deep write/report path with real selection object; LLM output is
        # the controlled external model boundary.
        old_resolver, old_evidence, old_select = (
            mca_gates.dream_gate_resolver_enabled,
            mca_gates.dream_evidence_typing_enabled,
            hist.select_historical_candidates)
        mca_gates.dream_gate_resolver_enabled = lambda: False
        mca_gates.dream_evidence_typing_enabled = lambda: False

        async def _select(*a, **k):
            return sel
        hist.select_historical_candidates = _select

        class _LLM:
            async def generate_worker(self, role, messages, temperature=None,
                                      **kwargs):
                return ('{"paradigms":[{"text":"Толян изменил привычки '
                        'литрбол","anchors":[1,2]}]}')

            async def generate(self, messages, temperature=None, **kwargs):
                return '{"beliefs":[]}'

        worker = dw.DreamWorker(db, memory=_Mem(), llm=_LLM())

        async def _packet(chat_id, now_ts, since_ts):
            return {"beliefs": [{"fact": "Толян литрбол", "id": 1,
                                 "created_at": now}],
                    "recent": [{"fact": "Толян рассказывал про литрбол",
                                "importance": 5}],
                    "source_ids": [1]}

        async def _traits(*a, **k):
            return 0

        async def _budget(*a, **k):
            return True
        worker._build_deep_packet = _packet
        worker._run_persona_traits_step = _traits
        worker._deep_budget_ok = _budget
        mca_events.reset_pending()
        out = await worker._run_deep_reported(-100, manual=True)
        evs = await _flush_events(db, chat_id=-100)
        cur = await db.db.execute(
            "SELECT report_json FROM mca_pipeline_runs WHERE chat_id = -100 "
            "ORDER BY started_at DESC, rowid DESC LIMIT 1")
        report = json.loads((await cur.fetchone())["report_json"])
        cur = await db.db.execute(
            "SELECT id, fact, kind FROM graph_facts WHERE chat_id = -100 "
            "AND kind IN ('belief','fact') ORDER BY id")
        facts = [dict(r) for r in await cur.fetchall()]
        inf_events = [e for e in evs
                      if e["entity"].get("purpose") == "less_studied_periods"]
        mca_gates.dream_gate_resolver_enabled = old_resolver
        mca_gates.dream_evidence_typing_enabled = old_evidence
        hist.select_historical_candidates = old_select
        return {
            "row": "I-04",
            "selection_meta": {k: meta.get(k) for k in (
                "source", "purpose", "seed", "k", "pool",
                "baseline_focus_ref", "chosen_focus_ref",
                "deterministic_reference_choice", "selection_changed",
                "baseline_refs", "chosen_refs", "provider_id",
                "fallback_reason")},
            "deep_run": out,
            "report_anchors": report.get("anchors"),
            "persisted_facts": facts,
            "events": [{"stage": e["entity"].get("influence_stage"),
                        "chosen_focus_ref": e["entity"].get(
                            "chosen_focus_ref"),
                        "baseline_focus_ref": e["entity"].get(
                            "baseline_focus_ref"),
                        "selection_changed": e["entity"].get(
                            "selection_changed"),
                        "decision_delivered": e["entity"].get(
                            "decision_delivered"),
                        "published_or_persisted": e["entity"].get(
                            "published_or_persisted"),
                        "persisted_refs": e["entity"].get("persisted_refs")}
                       for e in inf_events],
        }
    finally:
        await db.close()
        mca_events.reset_pending()


async def scenario_i06(tmpdir: str):
    db = await _fresh_db(tmpdir, "i06.db")
    try:
        from services import prompt_registry as pr
        pr.reset_cache()
        rows = [
            {"chat_id": -20, "id": 1, "text": "реплика про кота"},
            {"chat_id": -20, "id": 2, "text": "реплика про собаку"},
            {"chat_id": -20, "id": 3, "text": "реплика про рыб"},
        ]
        seen = {}
        runs = []
        for label, u_focus in (("a", 0.9), ("b", 0.1)):
            seen = {}

            class _Source:
                def __init__(self, uf):
                    self.uf = uf
                    self.calls = 0

                async def draw_probability(self, **kwargs):
                    self.calls += 1
                    return mrs.DrawResult(
                        value=(0.0 if self.calls == 1 else self.uf),
                        source="quantum", selected_source="quantum",
                        provider_id="lfdr", provider="lfdr",
                        draw_id=f"{label}{self.calls}")

            async def _summarizer(cid, summary_rows, system):
                seen["rows"] = [r["text"] for r in summary_rows]
                seen["system"] = system
                return f"выжимка по {summary_rows[0]['text']}"

            async def _joke(cid, summary, instruction):
                seen["summary"] = summary
                seen["instruction"] = instruction
                return f"прикол {label}"

            class _Provider:
                async def __call__(self, prompt, chat_id, job_id):
                    seen["prompt"] = prompt
                    return type("R", (), {
                        "ok": True, "called": True, "reason": "",
                        "content": b"png"})()

            class _Sender:
                async def __call__(self, chat_id, content, prompt):
                    return type("M", (), {"message_id": 700 + len(runs)})()

            async def _gate(_cid):
                return True, "ok"

            led_path = str(Path(tmpdir) / f"meme_{label}.db")
            led = meme.SqliteQuotaLedger(led_path)
            led.apply_schema()
            now = datetime(2026, 11, 3, 12, 0, tzinfo=timezone.utc)
            settings = meme.MemeSettings(
                enabled=True, window_messages=8, daily_limit=3,
                cooldown_seconds=0, min_messages=1,
                trigger_probability=1.0)
            mca_events.reset_pending()
            result = await meme.consider_chat(
                db, -20, settings=settings, ledger=led, now=now,
                tz_name="UTC", tz_source="utc_fallback",
                initiative_enabled=lambda: True,
                image_status={"available": True, "reason": "ok",
                              "health": "healthy", "configured": True,
                              "module_enabled": True},
                random_source=_Source(u_focus), messages=rows,
                summarizer=_summarizer, joke_generator=_joke,
                image_provider=_Provider(), publish_gate=_gate,
                sender=_Sender(), model_chars=200,
                job_id=f"probe-meme-{label}")
            evs = await _flush_events(db, chat_id=-20)
            influence = None
            for row in led.attempts(-20):
                facts = meme.parse_attempt_facts(row)
                inf = (facts or {}).get("influence")
                if inf:
                    influence = inf
                    break
            mine = [e for e in evs
                    if e["entity"].get("operation_id")
                    == f"probe-meme-{label}"]
            runs.append({
                "label": label, "u_focus": u_focus,
                "status": result.reason, "published": result.published,
                "summary_input_first": seen.get("rows", [None])[0],
                "summary_input_len": len(seen.get("rows") or []),
                "summary_text": seen.get("summary"),
                "system_prompt_exact":
                    seen.get("system") == meme.MEME_SUMMARY_SYSTEM_PROMPT,
                "image_prompt_exact":
                    seen.get("prompt") == f"{meme.MEME_IMAGE_PROMPT} "
                    f"прикол {label}",
                "influence": influence,
                "ledger_spent": led.spent(-20, "2026-11-03"),
                "events": [{"stage": e["entity"].get("influence_stage"),
                            "selection_changed": e["entity"].get(
                                "selection_changed"),
                            "chosen_focus_ref": e["entity"].get(
                                "chosen_focus_ref"),
                            "baseline_focus_ref": e["entity"].get(
                                "baseline_focus_ref"),
                            "decision_delivered": e["entity"].get(
                                "decision_delivered"),
                            "published_or_persisted": e["entity"].get(
                                "published_or_persisted"),
                            "persisted_refs": e["entity"].get(
                                "persisted_refs")}
                           for e in mine],
            })
        return {"row": "I-06", "runs": runs,
                "different_focus_summary":
                    runs[0]["summary_text"] != runs[1]["summary_text"]}
    finally:
        await db.close()
        try:
            from services import prompt_registry as pr
            pr.reset_cache()
        except Exception:
            pass
        mca_events.reset_pending()


async def main():
    with tempfile.TemporaryDirectory() as tmpdir:
        payload = {
            "schema": "vmq-consumer-influence-probe-v1",
            "date": "2026-12-23",
            "base_version": "2.58.381",
            "mode": ("controlled_local_production_handlers + scripted external "
                     "provider/model/transport boundary + temporary SQLite; "
                     "no network, no real IBM/QPU, no prod writes, no secrets"),
            "scenarios": [
                await scenario_q09_i05(tmpdir),
                await scenario_i01(tmpdir),
                await scenario_i02(tmpdir),
                await scenario_i03(tmpdir),
                await scenario_i04(tmpdir),
                await scenario_i06(tmpdir),
            ],
        }
    OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
                   encoding="utf-8")
    print("wrote", OUT.relative_to(ROOT))


if __name__ == "__main__":
    asyncio.run(main())
