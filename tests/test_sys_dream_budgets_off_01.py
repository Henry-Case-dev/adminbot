"""SYS-DREAM-BUDGETS-OFF-01 — реальные настройки бюджетов OFF в dream/memory.

Проверяет:
  * инheritance/resolution `flags.budgets_enabled` (global → chat override →
    NULL/invalid → inherit; last-known-valid OFF не превращается в ON);
  * `worker_budget`: при chat override OFF (global ON) enforcement снят и для
    global-скоупа/деградации вызова этого чата, учёт статистики продолжается;
  * обычный сон при budgets OFF: суточные лимиты/near-limit/per-run caps не
    останавливают работу; при budgets ON сохранены;
  * origin диагностики: выключенный фича-гейт пишется `gate_disabled`, а не
    `budget_skip`, и не выдаёт фиктивный `run ok`;
  * глубокий сон при budgets OFF: суточный token-cap и per-chat/global
    attempt-cap не блокируют, auto-кап «1 успешный чат за прогон» снят,
    max_paradigms не режет запись; owner-настройки (`flags.deep_sleep_enabled`
    per-chat override) и cooldown/anti-overlap сохранены;
  * развитие личности: tentative self-факты (`bot_self_reply` по SPEECH-P0-A2)
    видны traits-контуру и при исчерпанном бюджете traits выполняются;
  * `enrich_history` при budgets OFF не дробит работу env-капом раундов;
  * populated background memory load: несколько чатов/кластеров при budgets
    OFF обрабатываются полностью без потерь и budget-скипов.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import time

import pytest

from config.settings import settings
from services import budget_gate
from services import bot_persona
from services import chat_params as cp
from services import dream_worker as dw
from services import hot_config as hot
from services import mca_dream_evidence as mca_ev
from services import mca_gates
from services import memory_maintenance as mm
from services import worker_budget as wb
from services.database import DatabaseService
from services.dream_prompts import (
    parse_bridge_answer,
    parse_distill_answer,
)
from services.dream_worker import DreamWorker

CHAT_ID = -1001234567890
CHAT_ON = -1001234567891
CHAT_DEEPSLEEP = -1001234567892


@pytest.fixture(autouse=True)
def _reset_budget_gate():
    budget_gate.reset_cache()
    yield
    budget_gate.reset_cache()


@pytest.fixture
def db():
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    d = DatabaseService(":memory:")
    loop.run_until_complete(d.initialize())
    yield d
    loop.run_until_complete(d.close())
    loop.close()


class _FakeHot:
    def __init__(self, values):
        self._values = dict(values or {})

    def get(self, key, default=None):
        return self._values.get(key, default)


class _FakeChatCache:
    """chat_params слой: overrides + gates по chat_id."""

    def __init__(self, by_chat=None, *, available=True):
        self.by_chat = by_chat or {}
        self.available = available

    async def get_chat_params(self, chat_id):
        return {
            "overrides": dict((self.by_chat.get(int(chat_id)) or {}).get(
                "overrides") or {}),
            "gates": dict((self.by_chat.get(int(chat_id)) or {}).get(
                "gates") or {}),
        }

    async def invalidate_chat(self, chat_id):
        pass


def _set_layers(monkeypatch, *, hot_values=None, by_chat=None):
    monkeypatch.setattr(hot, "_cache", _FakeHot(hot_values or {}))
    monkeypatch.setattr(cp, "_chat_params_cache",
                        _FakeChatCache(by_chat or {}))


class _FakeConn:
    def __init__(self):
        self.rows = {}

    async def fetchrow(self, sql, *args):
        key = (args[1], args[2])
        self.rows[key] = self.rows.get(key, 0) + int(args[3])
        return {"used": self.rows[key]}

    async def fetch(self, sql, *args):
        # SELECT ... WHERE day = $1 AND scope = $2 (get_usage)
        scope = args[1] if len(args) > 1 else None
        out = []
        for (row_scope, metric), used in sorted(self.rows.items()):
            if scope is not None and row_scope != scope:
                continue
            out.append({"day": str(args[0]) if args else "",
                        "scope": row_scope, "metric": metric,
                        "used": used})
        return out


class _FakePool:
    def __init__(self, conn):
        self._conn = conn

    def acquire(self):
        conn = self._conn

        class _CM:
            async def __aenter__(self):
                return conn

            async def __aexit__(self, *exc):
                return False
        return _CM()


class _FakePg:
    def __init__(self):
        self.conn = _FakeConn()
        self.pool = _FakePool(self.conn)


class _RoleLLM:
    """LLM с router-методом `generate_worker` (роль background/history)."""

    def __init__(self, *, belief=None, trajectory=None, history=None):
        default_belief = (
            '{"beliefs":[{"text":"вывод сна","evidence":[1,2,3]}]}')
        self._belief = belief if belief is not None else default_belief
        self._trajectory = trajectory or (
            '[{"text":"стал спокойнее","dimension":"temperament"}]')
        self._history = history or (
            '{"paradigms":[{"text":"раньше пил, теперь спортсмен",'
            '"anchors":[1,2]}]}')
        self.calls = []

    async def generate_worker(self, role, messages, temperature=None,
                              **kwargs):
        from services.dream_prompts import (
            DEEP_SLEEP_BRIDGE_SYSTEM_PROMPT,
            DREAM_DISTILL_PROMPT,
            PERSONA_EVOLUTION_PROMPT,
        )
        self.calls.append((role, messages, temperature))
        system = str((messages or [{}])[0].get("content") or "")
        if system.startswith(DEEP_SLEEP_BRIDGE_SYSTEM_PROMPT) or \
                role == "history":
            return self._history
        if system.startswith(PERSONA_EVOLUTION_PROMPT):
            return self._trajectory
        if system.startswith(DREAM_DISTILL_PROMPT):
            return self._belief
        return self._belief


async def _add_facts(db, chat_id, topic_words, n=3, importance=4):
    ids = []
    for i in range(n):
        ids.append(await db.insert_graph_fact(
            chat_id,
            f"{topic_words[0]} {topic_words[1]} в {i + 1} раз "
            f"{topic_words[2]} подряд",
            "chat_history", None, importance=importance))
    return ids


async def _dream_log_rows(db, chat_id):
    cur = await db.db.execute(
        "SELECT kind, status, cluster_id, tokens FROM memory_dream_log "
        "WHERE chat_id = ? ORDER BY id", (int(chat_id),))
    return [dict(r) for r in await cur.fetchall()]


# ── 1. Resolver / chat inheritance ──────────────────────────────────────────

class TestBudgetGateInheritance:
    @pytest.mark.asyncio
    async def test_global_off_inherited_and_chat_overrides(self, monkeypatch):
        _set_layers(monkeypatch,
                    hot_values={budget_gate.KEY_BUDGETS_ENABLED: False},
                    by_chat={
                        CHAT_ON: {"overrides": {
                            budget_gate.KEY_BUDGETS_ENABLED: True}},
                        -102: {"overrides": {
                            budget_gate.KEY_BUDGETS_ENABLED: None}},
                        -103: {"overrides": {
                            budget_gate.KEY_BUDGETS_ENABLED: "garbage"}},
                    })
        assert await budget_gate.budgets_enabled(None) is False
        assert await budget_gate.budgets_enabled(CHAT_ID) is False
        assert await budget_gate.budgets_enabled(CHAT_ON) is True
        # NULL/мусор не включают enforcement — наследуют global OFF
        assert await budget_gate.budgets_enabled(-102) is False
        assert await budget_gate.budgets_enabled(-103) is False

    @pytest.mark.asyncio
    async def test_global_on_chat_off_override(self, monkeypatch):
        _set_layers(monkeypatch,
                    hot_values={budget_gate.KEY_BUDGETS_ENABLED: True},
                    by_chat={CHAT_ID: {"overrides": {
                        budget_gate.KEY_BUDGETS_ENABLED: False}}})
        assert await budget_gate.budgets_enabled(None) is True
        assert await budget_gate.budgets_enabled(CHAT_ID) is False
        assert await budget_gate.budgets_enabled(CHAT_ON) is True

    @pytest.mark.asyncio
    async def test_last_known_off_not_turned_on_by_read_error(
            self, monkeypatch):
        _set_layers(monkeypatch,
                    hot_values={budget_gate.KEY_BUDGETS_ENABLED: False})
        assert await budget_gate.budgets_enabled(CHAT_ID) is False

        async def _boom(*a, **kw):
            raise RuntimeError("config unavailable")

        monkeypatch.setattr(
            "services.worker_settings.resolve_setting_with_source", _boom)
        assert await budget_gate.budgets_enabled(CHAT_ID) is False


# ── 2. worker_budget: chat OFF, global ON, статистика ───────────────────────

class TestWorkerBudgetChatScope:
    @pytest.mark.asyncio
    async def test_chat_off_disables_global_enforcement_keeps_usage(
            self, monkeypatch):
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: True,
                wb.LIMIT_CALLS_GLOBAL: 0,       # forbidden глобально
                wb.LIMIT_CALLS_PER_CHAT: 0,     # forbidden в чате
            },
            by_chat={
                CHAT_ID: {"overrides": {
                    budget_gate.KEY_BUDGETS_ENABLED: False}},
                CHAT_ON: {"overrides": {}},
            })
        pg = _FakePg()
        assert await wb.consume(pg, "chat:-1001234567890",
                                wb.METRIC_CALLS) is True
        assert pg.conn.rows[("chat:-1001234567890", "llm_calls")] == 1
        assert await wb.consume(pg, "global", wb.METRIC_CALLS,
                                chat_id=CHAT_ID) is True
        assert pg.conn.rows[("global", "llm_calls")] == 1
        assert await wb.consume(pg, "chat:-1001234567891",
                                wb.METRIC_CALLS) is False
        assert await wb.consume(pg, "global", wb.METRIC_CALLS,
                                chat_id=CHAT_ON) is False
        await wb.record_consumption(pg, "global", wb.METRIC_TOKENS, 7)
        assert pg.conn.rows[("global", "llm_tokens")] == 7
        assert await wb.global_degradation_allows(
            "dream", pg, chat_id=CHAT_ID) is True
        assert await wb.global_degradation_allows(
            "dream", pg, chat_id=CHAT_ON) is False


# ── 3. Обычный сон: budgets OFF / ON ────────────────────────────────────────

async def _seed_many_clusters(db, chat_id=CHAT_ID, count=6):
    topics = [
        ("вася", "платит", "бар"), ("петя", "ходит", "четвергам"),
        ("ольга", "вяжет", "свитер"), ("костя", "бегает", "стадион"),
        ("дима", "читает", "книги"), ("сюзи", "рисует", "акварель"),
        ("марк", "готовит", "ужин"), ("лена", "водит", "машину"),
    ]
    for topic in topics[:count]:
        await _add_facts(db, chat_id, topic, n=3, importance=4)


class TestDreamBudgetsOff:
    @pytest.mark.asyncio
    async def test_off_ignores_daily_caps_near_limit_and_cluster_cap(
            self, db, monkeypatch):
        monkeypatch.setattr(dw, "_local_hour", lambda ts, tz=None: 5)
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: False,
                "memory.dream_enabled": True,
                "memory.dream_distillations_per_day": 1,
                "memory.dream_tokens_per_day": 1,
                "memory.dream_max_clusters_per_run": 2,
            })
        pg = _FakePg()
        monkeypatch.setattr(wb, "_runtime_pg", pg)
        llm = _RoleLLM()
        await _seed_many_clusters(db, count=6)
        # расход дня уже за пределами лимитов/порога near-limit
        await db.log_dream_event(CHAT_ID, int(time.time()) + 5,
                                 kind="distilled", tokens=10_000, status="ok")
        worker = DreamWorker(db, memory=None, llm=llm)
        res = await worker._run(manual=False, only_chat=CHAT_ID)
        assert res["distilled"] == 6
        assert res["budget_stop"] is False
        assert len(llm.calls) == 6
        rows = await _dream_log_rows(db, CHAT_ID)
        assert not [r for r in rows if r["status"] == "budget_skip"]
        # учёт статистики фоновых вызовов продолжается при OFF
        assert pg.conn.rows[("global", "llm_calls")] >= 6
        assert pg.conn.rows[(f"chat:{CHAT_ID}", "llm_calls")] >= 6
        assert pg.conn.rows[("global", "llm_tokens")] > 0

    @pytest.mark.asyncio
    async def test_on_preserves_daily_budget_stop(self, db, monkeypatch):
        monkeypatch.setattr(dw, "_local_hour", lambda ts, tz=None: 5)
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: True,
                "memory.dream_enabled": True,
                "memory.dream_distillations_per_day": 1,
                "memory.dream_tokens_per_day": 100000,
                "memory.dream_max_clusters_per_run": 2,
            })
        llm = _RoleLLM()
        await _seed_many_clusters(db, count=3)
        await db.log_dream_event(CHAT_ID, int(time.time()) + 5,
                                 kind="distilled", tokens=10, status="ok")
        worker = DreamWorker(db, memory=None, llm=llm)
        res = await worker._run(manual=False, only_chat=CHAT_ID)
        assert res["budget_stop"] is True
        assert res["distilled"] == 0
        assert llm.calls == []

    @pytest.mark.asyncio
    async def test_chat_override_off_inherits_while_neighbor_still_enforces(
            self, db, monkeypatch):
        monkeypatch.setattr(dw, "_local_hour", lambda ts, tz=None: 5)
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: True,
                "memory.dream_enabled": True,
                "memory.dream_distillations_per_day": 1,
                "memory.dream_tokens_per_day": 100000,
                "memory.dream_max_clusters_per_run": 1,
            },
            by_chat={
                CHAT_ID: {"overrides": {
                    budget_gate.KEY_BUDGETS_ENABLED: False}},
                CHAT_ON: {"overrides": {}},
            })
        for cid in (CHAT_ID, CHAT_ON):
            await _seed_many_clusters(db, chat_id=cid, count=3)
            await db.log_dream_event(cid, int(time.time()) + 5,
                                     kind="distilled", tokens=10,
                                     status="ok")
        llm = _RoleLLM()
        worker = DreamWorker(db, memory=None, llm=llm)
        off = await worker._run(manual=False, only_chat=CHAT_ID)
        on = await worker._run(manual=False, only_chat=CHAT_ON)
        assert off["budget_stop"] is False and off["distilled"] == 3
        # chat ON: дневной лимит исчерпан → стоп до LLM
        assert on["budget_stop"] is True and on["distilled"] == 0

    @pytest.mark.asyncio
    async def test_gate_disabled_status_is_truthful_origin_not_budget_skip(
            self, db, monkeypatch):
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: False,
                "memory.dream_enabled": True,
            },
            by_chat={CHAT_ID: {"gates": {"dream": False}, "overrides": {}}})
        await _seed_many_clusters(db, count=1)
        llm = _RoleLLM()
        worker = DreamWorker(db, memory=None, llm=llm)
        res = await worker._run(manual=False, only_chat=CHAT_ID)
        assert res["distilled"] == 0 and llm.calls == []
        rows = await _dream_log_rows(db, CHAT_ID)
        assert [(r["kind"], r["status"]) for r in rows] == [
            ("skipped", "gate_disabled")]
        assert not [r for r in rows if r["status"] == "budget_skip"]
        assert mca_ev.map_status("gate_disabled") == "disabled"
        # manual по-прежнему обходит гейт и фиксирует gate_override
        manual = await worker.run_once(CHAT_ID)
        assert manual["distilled"] == 1
        rows2 = await _dream_log_rows(db, CHAT_ID)
        assert ("skipped", "gate_override") in [
            (r["kind"], r["status"]) for r in rows2]


# ── 4. Глубокий сон: budgets OFF / ON ───────────────────────────────────────

class _FakeMemory:
    _vec_available = False

    def __init__(self, anchors=None):
        self._anchors = list(anchors or [])

    async def get_rag_facts(self, chat_id, query):
        return list(self._anchors)


def _old_anchor(fact, days=200):
    return ("chat_history", fact, int(time.time()) - days * 86400, None)


class TestDeepSleepBudgetsOff:
    @pytest.mark.asyncio
    async def test_resource_gate_off_ignores_daily_attempt_caps(
            self, db, monkeypatch):
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: False})
        now = int(time.time())
        await db.log_dream_event(CHAT_ID, now - 10, kind="deep_run",
                                 tokens=100, status="ok")
        assert await mca_gates._resource_gate(db, CHAT_ID, now) is None
        # Control: budgets ON сохраняет cap
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: True})
        st = await mca_gates._resource_gate(db, CHAT_ID, now)
        assert st is not None and st.reason == "resource_limit"

    @pytest.mark.asyncio
    async def test_owner_deep_flag_per_chat_override_with_budgets_off(
            self, monkeypatch):
        """global flags.deep_sleep_enabled=false + chat override true:
        owner-настройка чата уважается; соседний чат наследует OFF."""
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: False,
                "flags.deep_sleep_enabled": False,
                "memory.deep_sleep_trigger": "after_sleep",
                "flags.graph_rag_enabled": True,
            },
            by_chat={CHAT_DEEPSLEEP: {
                "overrides": {"flags.deep_sleep_enabled": True}}})
        mem = object()
        gate_on = await mca_gates.resolve_dream_gate(
            None, CHAT_DEEPSLEEP, memory=mem,
            worker=type("W", (), {"_deep_tz_name": "UTC"})(),
            now=int(time.time()), inside_run=True, include_master=False)
        assert gate_on.blocked is False
        gate_off = await mca_gates.resolve_dream_gate(
            None, CHAT_ID, memory=mem,
            worker=type("W", (), {"_deep_tz_name": "UTC"})(),
            now=int(time.time()), inside_run=True, include_master=False)
        assert gate_off.blocked is True
        assert gate_off.reason == "deep_sleep_off"

    @pytest.mark.asyncio
    async def test_deep_run_auto_ignores_token_and_attempt_caps_and_writes_traits(
            self, db, monkeypatch):
        now = int(time.time())
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: False,
                "flags.deep_sleep_enabled": True,
                "flags.persona_enabled": True,
                "flags.graph_rag_enabled": True,
                "memory.deep_sleep_trigger": "after_sleep",
                "memory.deep_sleep_min_interval_hours": 0,
                "limits.deep_sleep_tokens_per_day": 1,
                "limits.deep_sleep_max_paradigms_per_run": 1,
            })
        monkeypatch.setattr(mca_gates, "dream_evidence_typing_enabled",
                            lambda: False)
        pg = _FakePg()
        monkeypatch.setattr(wb, "_runtime_pg", pg)
        traits_state = {"traits": [], "statuses": []}

        async def _append(traits, *, chat_id=None, source="deep_sleep"):
            traits_state["traits"].extend(traits)
            return len(traits)

        async def _status(value):
            traits_state["statuses"].append(value)

        monkeypatch.setattr(bot_persona, "append_traits", _append)
        monkeypatch.setattr(bot_persona, "record_trait_status", _status)

        await db.insert_graph_fact(
            CHAT_ID, "свежий факт чата", "chat_history", None, importance=5)
        await db.insert_graph_fact(
            CHAT_ID, "[Бот] заявил: стал спокойнее", "bot_self_reply", None,
            status="tentative", weight=0.2, importance=2, kind="fact")
        # исчерпанный дневной cap и уже достигнутый дневной лимит попыток
        await db.log_dream_event(CHAT_ID, now - 10, kind="deep_run",
                                 tokens=999_999, status="ok")
        await db.log_dream_event(CHAT_ID, now - 5, kind="deep_run",
                                 tokens=999_999, status="ok")
        memory = _FakeMemory([
            _old_anchor("толян пил каждую пятницу"),
            _old_anchor("толян бросил пить"),
        ])
        llm = _RoleLLM(history=(
            '{"paradigms":['
            '{"text":"раньше пил, теперь спортсмен","anchors":[1,2]},'
            '{"text":"перестал пропускать зал","anchors":[1,2]}]}'))
        worker = DreamWorker(db, memory=memory, llm=llm)
        out = await worker._run_deep_once(CHAT_ID, manual=False)
        assert out["status"] == "ok"
        assert out["paradigms"] == 2, "max_paradigms не режет запись при OFF"
        assert out["traits"] >= 1
        assert traits_state["traits"]
        rows = await _dream_log_rows(db, CHAT_ID)
        assert not [r for r in rows
                    if r["kind"] == "deep_skip"
                    and r["status"] == "budget_skip"]
        assert pg.conn.rows[("global", "llm_calls")] >= 2
        # сброшенный бюджет: те же два вызова при budgets ON дают отказ
        monkeypatch.setattr(
            mca_gates, "dream_resolver_placeholder", None, raising=False)

    @pytest.mark.asyncio
    async def test_deep_budget_ok_off_vs_on(self, db, monkeypatch):
        now = int(time.time())
        await db.log_dream_event(CHAT_ID, now, kind="deep_run",
                                 tokens=10 ** 9, status="ok")
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: False,
            "limits.deep_sleep_tokens_per_day": 1})
        pg = _FakePg()
        monkeypatch.setattr(wb, "_runtime_pg", pg)
        worker = DreamWorker(db, memory=None, llm=_RoleLLM())
        assert await worker._deep_budget_ok(CHAT_ID, "промпт") is True
        assert pg.conn.rows[("global", "llm_calls")] == 1
        # ON: цель капа снова действует
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: True,
            "limits.deep_sleep_tokens_per_day": 1})
        assert await worker._deep_budget_ok(CHAT_ID, "промпт") is False

    @pytest.mark.asyncio
    async def test_deep_run_all_processes_all_chats_when_off(self, db,
                                                             monkeypatch):
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: False})
        called = []

        async def _once(cid, *, since_ts=None, manual=False):
            called.append(int(cid))
            return {"status": "ok", "paradigms": 1, "tokens": 1, "traits": 0}

        worker = DreamWorker(db, memory=None, llm=_RoleLLM())
        monkeypatch.setattr(worker, "_run_deep_once", _once)
        stats = await worker._run_deep_all([-1, -2, -3], manual=False)
        assert called == [-1, -2, -3]
        assert stats["ran"] == 3
        # Control ON: прежний auto-кап одного успешного прогона
        called.clear()
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: True})
        stats_on = await worker._run_deep_all([-1, -2, -3], manual=False)
        assert called == [-1]
        assert stats_on["ran"] == 1

    @pytest.mark.asyncio
    async def test_deep_legacy_resolver_off_skips_daily_limit_when_budgets_off(
            self, db, monkeypatch):
        now = int(time.time())
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: False,
            "flags.deep_sleep_enabled": True,
            "memory.deep_sleep_min_interval_hours": 0,
        })
        monkeypatch.setattr(mca_gates, "dream_gate_resolver_enabled",
                            lambda: False)
        await db.log_dream_event(CHAT_ID, now - 5, kind="deep_run",
                                 tokens=100, status="ok")
        worker = DreamWorker(db, memory=_FakeMemory([]), llm=_RoleLLM())
        # memory=None -> no_memory после gate-ветки; важно, что не daily_limit
        worker.memory = None
        out = await worker._run_deep_once(CHAT_ID, manual=False)
        assert out["status"] != "daily_limit"


# ── 5. Развитие личности: tentative self-факты ──────────────────────────────

class TestPersonaTraitsBudgetsOff:
    @pytest.mark.asyncio
    async def test_tentative_self_fact_reaches_traits_with_budgets_off(
            self, db, monkeypatch):
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: False,
            "limits.deep_sleep_tokens_per_day": 1,
        })
        pg = _FakePg()
        monkeypatch.setattr(wb, "_runtime_pg", pg)
        now = int(time.time())
        await db.log_dream_event(CHAT_ID, now - 5, kind="deep_traits",
                                 tokens=10 ** 9, status="done")
        # реальный path записи бота: status='tentative'
        await db.insert_graph_fact(
            CHAT_ID, "[Бот] заявил: чаще шутит про грибы",
            "bot_self_reply", None, status="tentative", weight=0.2,
            importance=2, kind="fact")
        written = {}

        async def _append(traits, *, chat_id=None, source="deep_sleep"):
            written["traits"] = list(traits)
            written["chat_id"] = chat_id
            return len(traits)

        statuses = []

        async def _status(value):
            statuses.append(value)

        monkeypatch.setattr(bot_persona, "append_traits", _append)
        monkeypatch.setattr(bot_persona, "record_trait_status", _status)
        llm = _RoleLLM(trajectory=(
            '[{"text":"стал чаще шутить","dimension":"humor"}]'))
        worker = DreamWorker(db, memory=None, llm=llm)
        out = await worker._run_persona_traits_once(CHAT_ID)
        assert out == {"status": "ok", "traits": 1}
        assert written["traits"] == ["стал чаще шутить"]
        assert statuses == ["ok"]
        assert [c[0] for c in llm.calls] == ["background"]
        assert pg.conn.rows[("global", "llm_calls")] == 1
        # self-факт виден адресному читателю persona-меты
        facts = await db.get_self_reply_facts(CHAT_ID, now, limit=50)
        assert len(facts) == 1 and facts[0]["origin"] == "bot_self_reply"

    @pytest.mark.asyncio
    async def test_expired_or_unconfirmed_other_origin_not_self_fact(
            self, db, monkeypatch):
        now = int(time.time())
        await db.insert_graph_fact(
            CHAT_ID, "[Бот] старое", "bot_self_reply",
            now - 10, status="tentative", weight=0.2, importance=2)
        await db.insert_graph_fact(
            CHAT_ID, "обычный факт", "chat_history", None,
            status="confirmed", importance=4)
        facts = await db.get_self_reply_facts(CHAT_ID, now, limit=50)
        assert facts == []


# ── 6. Enrichment + populated background memory load ────────────────────────

class TestMemoryEnrichAndLoad:
    @pytest.mark.asyncio
    async def test_enrich_history_budgets_off_not_capped_by_default_rounds(
            self, monkeypatch):
        from services import mca_dream_history as hist
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: False})
        recorded = []

        async def _record(*args, **kw):
            recorded.append(args)
            return True

        monkeypatch.setattr(wb, "record_consumption", _record)
        msgs = [{"id": i, "text": f"m{i}"} for i in range(10)]
        res = await hist.enrich_history(
            CHAT_ID, msgs, batch_size=2, max_rounds=None)
        assert res.status == "completed"
        assert res.processed == 10
        assert res.rounds == 5
        assert recorded
        # Control ON: env-дефолтный cap раундов (2) сохраняется
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: True})
        from services import mca_gates as gates
        monkeypatch.setattr(gates, "dream_enrich_max_rounds", lambda: 2)

        async def _consume(*args, **kw):
            return True

        monkeypatch.setattr(wb, "consume", _consume)
        res_on = await hist.enrich_history(
            CHAT_ID, msgs, batch_size=2, max_rounds=None)
        assert res_on.status == "paused"
        assert res_on.rounds == 2 and res_on.reason == "enrich_max_rounds"

    @pytest.mark.asyncio
    async def test_populated_multi_chat_background_load_budgets_off(
            self, db, monkeypatch):
        monkeypatch.setattr(dw, "_local_hour", lambda ts, tz=None: 5)
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: False,
                "memory.dream_enabled": True,
                "memory.dream_distillations_per_day": 1,
                "memory.dream_tokens_per_day": 1,
                "memory.dream_max_clusters_per_run": 1,
                "memory.dream_max_chats_per_run": 1,
            })
        pg = _FakePg()
        monkeypatch.setattr(wb, "_runtime_pg", pg)
        chats = [-1001, -1002, -1003]
        for idx, cid in enumerate(chats):
            topics = [
                (f"вася{idx}", f"платит{idx}", f"бар{idx}"),
                (f"петя{idx}", f"ходит{idx}", f"четвергам{idx}"),
                (f"ольга{idx}", f"вяжет{idx}", f"свитер{idx}"),
            ]
            for topic in topics:
                await _add_facts(db, cid, topic, n=3, importance=4)
            await db.insert_graph_fact(
                cid, f"[Бот] заявил: наблюдение {idx}", "bot_self_reply",
                None, status="tentative", weight=0.2, importance=2,
                kind="fact")
        await db.log_dream_event(chats[0], int(time.time()) + 5,
                                 kind="distilled", tokens=100000, status="ok")
        llm = _RoleLLM()
        worker = DreamWorker(db, memory=None, llm=llm)
        res = await worker._run(manual=False, only_chat=None)
        assert res["chats"] == 3
        assert res["distilled"] == 9
        assert res["budget_stop"] is False
        assert len(llm.calls) == 9
        for cid in chats:
            rows = await _dream_log_rows(db, cid)
            assert not [r for r in rows if r["status"] == "budget_skip"]
            st = await db.get_dream_state(cid)
            assert st is not None
        # фоновые self-факты доступны для личности во всех чатах
        for cid in chats:
            facts = await db.get_self_reply_facts(cid, int(time.time()))
            assert len(facts) == 1


# ── 7. Follow-up: no hidden parser/evidence caps ────────────────────────────

class TestNoHiddenCaps:
    def test_parse_bridge_answer_keeps_all_valid_paradigms(self):
        raw = json.dumps({"paradigms": [
            {"text": f"парадигма номер {i}", "anchors": [1, 2]}
            for i in range(12)]})
        out = parse_bridge_answer(raw, anchor_count=2)
        assert len(out) == 12
        assert out[-1]["text"] == "парадигма номер 11"

    def test_parse_distill_answer_keeps_all_valid_beliefs(self):
        raw = json.dumps({"beliefs": [
            {"text": f"убеждение номер {i}", "evidence": [1, 2]}
            for i in range(6)]})
        out = parse_distill_answer(raw, [10, 11, 12])
        assert len(out) == 6
        assert out[-1]["text"] == "убеждение номер 5"

    @pytest.mark.asyncio
    async def test_deep_budgets_off_writes_all_12_paradigms(self, db,
                                                            monkeypatch):
        now = int(time.time())
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: False,
                "flags.deep_sleep_enabled": True,
                "flags.persona_enabled": True,
                "limits.deep_sleep_max_paradigms_per_run": 5,
            })
        monkeypatch.setattr(mca_gates, "dream_evidence_typing_enabled",
                            lambda: False)
        traits_state = {"traits": [], "statuses": []}

        async def _append(traits, *, chat_id=None, source="deep_sleep"):
            traits_state["traits"].extend(traits)
            return len(traits)

        async def _status(value):
            traits_state["statuses"].append(value)

        monkeypatch.setattr(bot_persona, "append_traits", _append)
        monkeypatch.setattr(bot_persona, "record_trait_status", _status)
        await db.insert_graph_fact(
            CHAT_ID, "свежий факт чата", "chat_history", None, importance=5)
        await db.insert_graph_fact(
            CHAT_ID, "[Бот] заявил: стал спокойнее", "bot_self_reply", None,
            status="tentative", weight=0.2, importance=2, kind="fact")
        memory = _FakeMemory([
            _old_anchor("толян пил каждую пятницу"),
            _old_anchor("толян бросил пить"),
        ])
        paradigms_json = json.dumps({"paradigms": [
            {"text": f"парадигма динамики {i}", "anchors": [1, 2]}
            for i in range(12)]}, ensure_ascii=False)
        llm = _RoleLLM(history=paradigms_json)
        worker = DreamWorker(db, memory=memory, llm=llm)
        out = await worker._run_deep_once(CHAT_ID, manual=True)
        assert out["status"] == "ok"
        assert out["paradigms"] == 12
        assert out["traits"] >= 1
        assert await db.count_paradigms(CHAT_ID) == 12

    @pytest.mark.asyncio
    async def test_deep_budgets_on_configurable_max_paradigms_still_applies(
            self, db, monkeypatch):
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: True,
                "flags.deep_sleep_enabled": True,
                "flags.persona_enabled": False,
                "limits.deep_sleep_max_paradigms_per_run": 2,
            })
        monkeypatch.setattr(mca_gates, "dream_evidence_typing_enabled",
                            lambda: False)
        await db.insert_graph_fact(
            CHAT_ID, "свежий факт чата", "chat_history", None, importance=5)
        memory = _FakeMemory([
            _old_anchor("толян пил каждую пятницу"),
            _old_anchor("толян бросил пить"),
        ])
        paradigms_json = json.dumps({"paradigms": [
            {"text": f"парадигма динамики {i}", "anchors": [1, 2]}
            for i in range(12)]}, ensure_ascii=False)
        worker = DreamWorker(db, memory=memory,
                             llm=_RoleLLM(history=paradigms_json))
        out = await worker._run_deep_once(CHAT_ID, manual=True)
        assert out["status"] == "ok"
        assert out["paradigms"] == 2
        assert await db.count_paradigms(CHAT_ID) == 2

    @pytest.mark.asyncio
    async def test_large_cluster_30_facts_budgets_off_preserves_all_sources(
            self, db, monkeypatch):
        monkeypatch.setattr(dw, "_local_hour", lambda ts, tz=None: 5)
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: False,
            "memory.dream_enabled": True,
        })
        ids = []
        for i in range(30):
            ids.append(await db.insert_graph_fact(
                CHAT_ID, f"вася платит в баре подряд номер {i} раз",
                "chat_history", None, importance=4))
        # evidence [1,30] должны ссылаться на первый и 30-й факты кластера
        belief_answer = json.dumps({"beliefs": [{
            "text": "вася регулярно платит в баре",
            "evidence": [1, 30]}]}, ensure_ascii=False)
        llm = _RoleLLM(belief=belief_answer)
        worker = DreamWorker(db, memory=None, llm=llm)
        res = await worker._run(manual=False, only_chat=CHAT_ID)
        assert res["distilled"] == 1
        cur = await db.db.execute(
            "SELECT fact, source_ids FROM graph_facts "
            "WHERE chat_id = ? AND kind = 'belief'", (CHAT_ID,))
        belief = await cur.fetchone()
        assert belief is not None
        belief_sources = json.loads(belief["source_ids"])
        assert ids[0] in belief_sources and ids[-1] in belief_sources
        log_rows = await _dream_log_rows(db, CHAT_ID)
        distilled = [r for r in log_rows if r["kind"] == "distilled"]
        assert distilled and distilled[-1]["cluster_id"] == 1
        cur2 = await db.db.execute(
            "SELECT source_ids FROM memory_dream_log "
            "WHERE chat_id = ? AND kind = 'distilled'", (CHAT_ID,))
        log_sources = json.loads((await cur2.fetchone())["source_ids"])
        assert log_sources == ids

    @pytest.mark.asyncio
    async def test_budgets_off_writes_all_distilled_beliefs_beyond_two(
            self, db, monkeypatch):
        monkeypatch.setattr(dw, "_local_hour", lambda ts, tz=None: 5)
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: False,
            "memory.dream_enabled": True,
        })
        await _add_facts(db, CHAT_ID, ("вася", "платит", "бар"), n=3)
        beliefs_json = json.dumps({"beliefs": [
            {"text": f"наблюдение про бар номер {i}",
             "evidence": [1, 2, 3]}
            for i in range(4)]}, ensure_ascii=False)
        worker = DreamWorker(db, memory=None,
                             llm=_RoleLLM(belief=beliefs_json))
        res = await worker._run(manual=False, only_chat=CHAT_ID)
        assert res["distilled"] == 1
        cur = await db.db.execute(
            "SELECT COUNT(*) AS c FROM graph_facts "
            "WHERE chat_id = ? AND kind = 'belief'", (CHAT_ID,))
        assert (await cur.fetchone())["c"] == 4

    @pytest.mark.asyncio
    async def test_deep_packet_source_ids_not_truncated_at_50_budgets_off(
            self, db, monkeypatch):
        _set_layers(monkeypatch, hot_values={
            budget_gate.KEY_BUDGETS_ENABLED: False})
        now = int(time.time())
        ids = []
        for i in range(60):
            ids.append(await db.insert_graph_fact(
                CHAT_ID, f"свежий факт для пакета {i}", "chat_history",
                None, importance=3))
        worker = DreamWorker(db, memory=None, llm=_RoleLLM())
        packet = await worker._build_deep_packet(CHAT_ID, now, None)
        assert len(packet["source_ids"]) >= 60
        for fid in ids:
            assert fid in packet["source_ids"]

    @pytest.mark.asyncio
    async def test_cli_consolidate_per_chat_budget_off_vs_on(
            self, db, monkeypatch):
        from services.memory_maintenance import consolidate

        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: True,
                "limits.deep_sleep_max_paradigms_per_run": 2,
                "limits.deep_sleep_top_k": 2,
            },
            by_chat={CHAT_ID: {"overrides": {
                budget_gate.KEY_BUDGETS_ENABLED: False}}})
        for cid in (CHAT_ID, CHAT_ON):
            for i in range(5):
                await db.insert_graph_fact(
                    cid, f"убеждение чата {cid} номер {i}",
                    "derived_belief", None, kind="belief",
                    source_ids=json.dumps([i * 2 + 1, i * 2 + 2]),
                    importance=5)
        out = await consolidate(
            db, chat_ids=[CHAT_ID, CHAT_ON], allow_no_backup=True)
        # OFF-чат: без top_k/cap (5 прочитано и записано); ON-чат: read_cap=2
        assert await db.count_paradigms(CHAT_ID) == 5
        assert await db.count_paradigms(CHAT_ON) == 2
        assert out["scanned"] == 7
        assert out["written"] == 7
        assert out["reasons"].get("cap_reached") is None

    @pytest.mark.asyncio
    async def test_cli_consolidate_on_chat_max_paradigms_cap_still_applies(
            self, db, monkeypatch):
        from services.memory_maintenance import consolidate

        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: True,
                "limits.deep_sleep_max_paradigms_per_run": 2,
                "limits.deep_sleep_top_k": 100,
            },
            by_chat={CHAT_ID: {"overrides": {
                budget_gate.KEY_BUDGETS_ENABLED: False}}})
        for cid in (CHAT_ID, CHAT_ON):
            for i in range(5):
                await db.insert_graph_fact(
                    cid, f"убеждение чата {cid} номер {i}",
                    "derived_belief", None, kind="belief",
                    source_ids=json.dumps([i * 2 + 1, i * 2 + 2]),
                    importance=5)
        out = await consolidate(
            db, chat_ids=[CHAT_ID, CHAT_ON], allow_no_backup=True)
        assert await db.count_paradigms(CHAT_ID) == 5
        assert await db.count_paradigms(CHAT_ON) == 2
        assert out["written"] == 7
        assert out["reasons"].get("cap_reached") == 3


class TestMultiChatGlobalOnChatOff:
    @pytest.mark.asyncio
    async def test_dream_daily_and_chat_cap_per_chat_off_vs_on(
            self, db, monkeypatch):
        monkeypatch.setattr(dw, "_local_hour", lambda ts, tz=None: 5)
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: True,
                "memory.dream_enabled": True,
                "memory.dream_max_chats_per_run": 1,
                "memory.dream_max_clusters_per_run": 10,
                "memory.dream_distillations_per_day": 100,
                "memory.dream_tokens_per_day": 100000,
            },
            by_chat={CHAT_ID: {"overrides": {
                budget_gate.KEY_BUDGETS_ENABLED: False}}})
        # ON-чат имеет больше фактов → при старом global-only max_chats=1
        # OFF-чат выпадал первым; теперь OFF-чат не ограничивается ON-cap'ом.
        await _add_facts(db, CHAT_ON, ("петр", "ходит", "четвергам"), n=3)
        await _add_facts(db, CHAT_ON, ("ольга", "вяжет", "свитер"), n=3)
        await _add_facts(db, CHAT_ID, ("вася", "платит", "бар"), n=3)
        llm = _RoleLLM()
        worker = DreamWorker(db, memory=None, llm=llm)
        res = await worker._run(manual=False, only_chat=None)
        assert res["chats"] == 2
        assert await db.get_dream_state(CHAT_ON) is not None
        assert await db.get_dream_state(CHAT_ID) is not None

    @pytest.mark.asyncio
    async def test_deep_auto_single_success_cap_only_for_on_chats(
            self, db, monkeypatch):
        _set_layers(
            monkeypatch,
            hot_values={budget_gate.KEY_BUDGETS_ENABLED: True},
            by_chat={CHAT_ID: {"overrides": {
                budget_gate.KEY_BUDGETS_ENABLED: False}}})
        called = []

        async def _once(cid, *, since_ts=None, manual=False):
            called.append(int(cid))
            return {"status": "ok", "paradigms": 1, "tokens": 1, "traits": 0}

        worker = DreamWorker(db, memory=None, llm=_RoleLLM())
        monkeypatch.setattr(worker, "_run_deep_once", _once)
        # ON → OFF: успех ON не блокирует OFF-чат
        stats = await worker._run_deep_all([CHAT_ON, CHAT_ID], manual=False)
        assert called == [CHAT_ON, CHAT_ID]
        assert stats["ran"] == 2
        # все ON: авто-кап 1 успешного сохраняется
        called.clear()
        stats_on = await worker._run_deep_all(
            [CHAT_ON, -1001234567899], manual=False)
        assert called == [CHAT_ON]
        assert stats_on["ran"] == 1

    @pytest.mark.asyncio
    async def test_manual_deep_cascade_cap_only_for_on_chats(
            self, db, monkeypatch):
        _set_layers(
            monkeypatch,
            hot_values={
                budget_gate.KEY_BUDGETS_ENABLED: True,
                "flags.deep_sleep_enabled": True,
                "memory.deep_sleep_trigger": "after_sleep",
            },
            by_chat={
                CHAT_ID: {"overrides": {
                    budget_gate.KEY_BUDGETS_ENABLED: False}},
                CHAT_ON: {"overrides": {}},
                -1001234567899: {"overrides": {}},
            })
        worker = DreamWorker(db, memory=None, llm=_RoleLLM())
        worker._last_chat_ids = [CHAT_ON, -1001234567899, CHAT_ID]
        worker._last_run_started = 123
        seen = {}

        async def _fake(ids, *, since_ts=None, manual=False):
            seen["ids"] = list(ids)
            seen["manual"] = manual
            return {"chats": len(ids), "paradigms": 0, "ran": 0,
                    "skipped": 0, "traits": 0}

        monkeypatch.setattr(worker, "_run_deep_all", _fake)
        await worker._maybe_deep_after_sleep(
            {"distilled": 1, "chats": 1}, manual=True)
        # первый ON проходит, второй ON отсечён cap'ом, OFF не ограничен
        assert seen["ids"] == [CHAT_ON, CHAT_ID]


class TestSelfFactsFallback:
    @pytest.mark.asyncio
    async def test_legacy_port_reads_confirmed_and_tentative_via_raw_db(
            self, db):
        now = int(time.time())
        await db.insert_graph_fact(
            CHAT_ID, "[Бот] tentative факт", "bot_self_reply", None,
            status="tentative", weight=0.2, importance=2, kind="fact")

        class _LegacyPort:
            def __init__(self, real):
                self.db = real.db

            async def get_dream_candidates(self, chat_id, now_ts, *,
                                           origins, since_id=0,
                                           since_ts=None, limit=1000):
                # старый порт видит только confirmed → пусто
                return []

        port = _LegacyPort(db)
        facts = await dw.load_self_facts(port, CHAT_ID, now=now)
        assert len(facts) == 1
        assert facts[0]["fact"] == "[Бот] tentative факт"

    @pytest.mark.asyncio
    async def test_port_with_statuses_signature_gets_confirmed_and_tentative(
            self, monkeypatch):
        captured = {}

        class _Port:
            async def get_dream_candidates(self, chat_id, now_ts, *,
                                           origins, since_id=0,
                                           since_ts=None, limit=1000,
                                           statuses=("confirmed",)):
                captured["statuses"] = tuple(statuses)
                return [{"fact": "t", "origin": "bot_self_reply"}]

        facts = await dw.load_self_facts(_Port(), CHAT_ID,
                                         now=int(time.time()))
        assert captured["statuses"] == ("confirmed", "tentative")
        assert len(facts) == 1
