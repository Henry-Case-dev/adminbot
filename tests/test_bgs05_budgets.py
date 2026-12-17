"""OWNER-LIMITS-REMOVAL-01 — окно модели не ограничивает число действий.

Контракт после удаления искусственных потолков:

* окно модели задаёт только физический размер payload-срезов
  (запрос/сниппет) — здесь нет полей «сколько шагов разрешено»;
* adaptive-цепочка завершается по прогрессу: `finish`, отсутствие нового
  результата при повторе (`cycle_detected`), отсутствие нового материала,
  invalid output, типизированный отказ, отмена. Длинная последовательность РАЗНЫХ полезных
  вызовов не останавливается счётчиком (прежние 4/8/16 удалены);
* объёмная политика — только явное значение оператора (`DIRECT_ORCHESTRATOR_*`,
  `MCA_TOOL_*`) при effective `flags.budgets_enabled=true`; с budgets OFF
  эквивалентного ограничителя нет;
* metered/usage остаются наблюдательными осями, METERED_TOOLS и явный
  аварийный fuse не тронуты.
"""
from __future__ import annotations

import json

import pytest

from config.settings import Settings
from services import direct_execution as dx
from services import model_capacity as mc
from services import param_catalog as pc
from services import tool_loop


# ── локальные фейки (паттерн test_asap8_v6_wc_direct_d04) ───────────────────


def _plan(execution_mode: str = "adaptive_tool_chain"):
    return type("P", (), {"execution_mode": execution_mode})()


class _Router:
    def __init__(self):
        self.dispatched = []

    async def dispatch(self, name, arguments, ctx):
        self.dispatched.append({"tool": name,
                                "arguments": dict(arguments or {})})
        return f"результат {name}: {arguments.get('query', '')}"


class _OrchLLM:
    """Fake LLM оркестратора: последовательность JSON-решений."""

    def __init__(self, decisions, *, chat_model: str = "",
                 base_url: str = ""):
        self.decisions = list(decisions)
        self.calls = []
        if chat_model:
            self._chat_model = chat_model
        if base_url:
            self._base_url = base_url

    async def generate(self, messages, temperature=None, chat_id=None,
                       module=None, step=None, correlation_id=None, **kw):
        self.calls.append({"step": step, "messages": messages})
        item = self.decisions.pop(0) if self.decisions else {
            "action": "finish", "reason": "done"}
        return json.dumps(item, ensure_ascii=False)


def _tool_decisions(n: int) -> list[dict]:
    return [{"action": "call_tool", "tool": "execute_web_search",
             "arguments": {"query": f"q{i}"}, "reason": f"r{i}"}
            for i in range(n)]


async def _run_chain(llm, *, router=None, chat_id: int = 1) -> dx.ChainResult:
    return await dx.run_adaptive_chain(
        llm=llm, router=router or _Router(), ctx=None, plan=_plan(),
        query="q",
        tool_schemas=[{"function": {"name": "execute_web_search",
                                    "description": "d"}}],
        chat_id=chat_id, correlation_id="corr-limits")


def _budgets(monkeypatch, enabled: bool) -> None:
    async def _limits(chat_id):
        return tool_loop.ChainLimits(budgets_enabled=enabled)
    monkeypatch.setattr(dx, "resolve_chain_limits_for", _limits)


# ── (a) окно модели — только размер payload ─────────────────────────────────


class TestWindowIsPayloadOnly:
    def test_unknown_window_keeps_payload_floors(self):
        """Окно недоступно → базовые срезы; полей числа шагов/токенов нет."""
        budget = dx.orchestrator_budget_for_window(0)
        assert budget.window_tokens == 0
        assert budget.window_source == "fallback_default"
        assert budget.query_chars == dx.ORCHESTRATOR_QUERY_CHARS == 800
        assert budget.snippet_chars == \
            dx.ORCHESTRATOR_EVIDENCE_SNIPPET_CHARS == 400
        assert not hasattr(budget, "max_steps")
        assert not hasattr(budget, "max_total_tokens")

    def test_large_window_scales_payload_slices_only(self):
        """Окно 128k увеличивает срезы, но не вводит предел действий."""
        budget = dx.orchestrator_budget_for_window(131072)
        assert budget.query_chars > 800
        assert budget.snippet_chars > 400
        assert not hasattr(budget, "max_steps")
        assert not hasattr(budget, "max_total_tokens")
        assert dx.orchestrator_budget_for_window(131072) == budget

    @pytest.mark.asyncio
    async def test_resolver_window_flows_into_payload(self, monkeypatch):
        """Окно из resolve_stage_window того же слота течёт в срезы."""
        async def _fake_stage_window(base_url, model, *, slot=None):
            assert slot == "direct.primary"
            assert base_url == "http://llm.example" and model == "big-model"
            return 131072, "runtime"

        monkeypatch.setattr(mc, "resolve_stage_window", _fake_stage_window)
        llm = _OrchLLM([], chat_model="big-model",
                       base_url="http://llm.example")
        limits = await dx.resolve_orchestrator_budget(llm=llm)
        assert limits.window_tokens == 131072
        assert limits.window_source == "runtime"
        assert limits.query_chars == 131072
        assert limits.snippet_chars == 131072 // 32
        assert not hasattr(limits, "max_steps")

    @pytest.mark.asyncio
    async def test_resolver_failure_falls_back_without_raise(self, monkeypatch):
        """Runtime-резолвер упал → sync-путь без сети → честное окно."""
        async def _boom(base_url, model, *, slot=None):
            raise RuntimeError("provider discovery down")

        monkeypatch.setattr(mc, "resolve_stage_window", _boom)
        monkeypatch.setattr(
            mc, "resolve_evidence_window_tokens",
            lambda model=None, base_url=None: (
                mc.UNKNOWN_WINDOW_DEFAULT, "unknown_fallback"))
        llm = _OrchLLM([], chat_model="big-model",
                       base_url="http://llm.example")
        limits = await dx.resolve_orchestrator_budget(llm=llm)
        assert limits.window_tokens == 1_000_000
        assert limits.window_source == "unknown_fallback"
        assert limits.query_chars == 1_000_000
        assert not hasattr(limits, "max_steps")

    def test_big_window_keeps_long_query_intact(self):
        """На большом окне запрос не режется локальным дефолтом 800."""
        marker_tail = "ХВОСТ-КОНТРДОВОД который раньше терялся на позиции 900"
        query = ("запрос " * 300) + " " + marker_tail
        caps = dx.orchestrator_budget_for_window(131072)
        messages = dx._orchestrator_messages(
            query=query, allowlist=[], evidence_sources=[], steps_done=[],
            query_chars=caps.query_chars, snippet_chars=caps.snippet_chars)
        assert marker_tail in messages[-1]["content"]


# ── (b) только явная политика оператора при budgets ON ─────────────────────


class TestExplicitOperatorPolicy:
    def test_ceiling_functions_return_zero_when_unset(self, monkeypatch):
        for name in ("DIRECT_ORCHESTRATOR_MAX_STEPS",
                     "DIRECT_ORCHESTRATOR_MAX_TOTAL_TOKENS",
                     "DIRECT_ORCHESTRATOR_MAX_METERED_CALLS"):
            monkeypatch.delenv(name, raising=False)
            monkeypatch.delattr(Settings, name, raising=False)
        assert dx.orchestrator_max_steps() == 0
        assert dx.orchestrator_max_total_tokens() == 0
        assert dx.orchestrator_max_metered_calls() == 0

    def test_settings_classvar_takes_priority_over_env(self, monkeypatch):
        monkeypatch.setenv("DIRECT_ORCHESTRATOR_MAX_STEPS", "3")
        monkeypatch.setattr(Settings, "DIRECT_ORCHESTRATOR_MAX_STEPS", 5,
                            raising=False)
        assert dx.orchestrator_max_steps() == 5

    @pytest.mark.asyncio
    async def test_env_steps_binds_only_with_budgets_on(self, monkeypatch):
        monkeypatch.setenv("DIRECT_ORCHESTRATOR_MAX_STEPS", "2")
        _budgets(monkeypatch, True)
        router = _Router()
        result = await _run_chain(_OrchLLM(_tool_decisions(9)), router=router)
        assert len(router.dispatched) == 2
        assert result.chain_meta["reason"] == "max_steps"
        assert result.chain_meta["max_steps"] == 2

    @pytest.mark.asyncio
    async def test_budgets_off_ignores_env_policy(self, monkeypatch):
        """OFF важнее env: эквивалентного ограничителя не остаётся."""
        monkeypatch.setenv("DIRECT_ORCHESTRATOR_MAX_STEPS", "1")
        monkeypatch.setenv("DIRECT_ORCHESTRATOR_MAX_TOTAL_TOKENS", "1")
        _budgets(monkeypatch, False)
        router = _Router()
        result = await _run_chain(_OrchLLM(_tool_decisions(5)), router=router)
        assert len(router.dispatched) == 5
        assert result.chain_meta["reason"] == "finish"
        assert result.chain_meta["limits"]["limits_enforced"] is False

    @pytest.mark.asyncio
    async def test_env_tokens_binds_only_with_budgets_on(self, monkeypatch):
        monkeypatch.setenv("DIRECT_ORCHESTRATOR_MAX_TOTAL_TOKENS", "1")
        _budgets(monkeypatch, True)
        router = _Router()
        result = await _run_chain(_OrchLLM(_tool_decisions(3)), router=router)
        assert result.chain_meta["reason"] == "token_budget_exceeded"
        assert result.chain_meta["max_tokens"] == 1

    @pytest.mark.asyncio
    async def test_explicit_metered_policy_still_applies(self, monkeypatch):
        """Явный денежный потолок оператора по-прежнему режет платные
        (не read-only) вызовы; read-only факты — отдельная защита ER-08."""
        monkeypatch.setenv("DIRECT_ORCHESTRATOR_MAX_METERED_CALLS", "1")
        _budgets(monkeypatch, True)
        decisions = [{"action": "call_tool", "tool": "generate_image",
                      "arguments": {"prompt": f"p{i}"}, "reason": f"r{i}"}
                     for i in range(3)]
        result = await dx.run_adaptive_chain(
            llm=_OrchLLM(decisions), router=_Router(), ctx=None,
            plan=_plan(), query="q",
            tool_schemas=[{"function": {"name": "generate_image",
                                        "description": "d"}}],
            chat_id=1, correlation_id="corr-metered")
        assert result.chain_meta["max_metered"] == 1
        assert result.chain_meta["cost_calls"] == 1
        assert len(result.evidence_sources) == 2  # вызов + denied-строка
        assert result.chain_meta["reason"] == tool_loop.CHAIN_COST_LIMIT_REASON


# ── (c) сам срез не вводит новых каталожных ключей ──────────────────────────


class TestCatalogClassification:
    def test_orchestrator_knobs_are_not_catalog_entries(self):
        editable = {spec.pg_key for spec in pc.REGISTRY.values()
                    if spec.category is not None and not spec.hidden}
        for name in ("DIRECT_ORCHESTRATOR_MAX_STEPS",
                     "DIRECT_ORCHESTRATOR_MAX_TOTAL_TOKENS",
                     "DIRECT_ORCHESTRATOR_MAX_METERED_CALLS"):
            assert name not in pc.REGISTRY
            assert name not in editable

    def test_no_new_catalog_rows_for_budget_slice(self):
        for spec in pc.REGISTRY.values():
            if spec.migration_class:
                assert "ORCHESTRATOR" not in spec.pg_key


# ── (d) завершение по прогрессу, а не по числу шагов ────────────────────────


class TestProgressCompletion:
    @pytest.mark.asyncio
    async def test_long_sequence_of_distinct_useful_steps_is_not_stopped(
            self, monkeypatch):
        """30 разных полезных вызовов с новым материалом — все исполнены.

        Прежний анти-цикл 4/8/16 обрывал такую цепочку по числу; теперь
        единственные причины остановки — finish/цикл/отсутствие прогресса.
        """
        for name in ("DIRECT_ORCHESTRATOR_MAX_STEPS",
                     "DIRECT_ORCHESTRATOR_MAX_TOTAL_TOKENS",
                     "DIRECT_ORCHESTRATOR_MAX_METERED_CALLS"):
            monkeypatch.delenv(name, raising=False)
        _budgets(monkeypatch, False)
        router = _Router()
        result = await _run_chain(_OrchLLM(_tool_decisions(30)), router=router)
        assert len(router.dispatched) == 30
        assert result.chain_meta["steps"] == 30
        assert result.chain_meta["reason"] == "finish"
        assert result.degraded is False
        assert result.chain_meta["max_steps"] == 0

    @pytest.mark.asyncio
    async def test_same_tool_and_args_without_progress_is_still_a_cycle(self):
        """Разные полезные действия — не цикл; повтор без нового результата
        проверяется один раз и завершается `cycle_detected`."""
        router = _Router()
        llm = _OrchLLM([
            {"action": "call_tool", "tool": "execute_web_search",
             "arguments": {"query": "same"}, "reason": "a"},
            {"action": "call_tool", "tool": "execute_web_search",
             "arguments": {"query": "same"}, "reason": "loop"}])
        result = await _run_chain(llm, router=router)
        assert result.chain_meta["reason"] == "cycle_detected"
        assert len(router.dispatched) == 2

    @pytest.mark.asyncio
    async def test_finish_wins_before_any_policy(self, monkeypatch):
        monkeypatch.setenv("DIRECT_ORCHESTRATOR_MAX_STEPS", "10")
        _budgets(monkeypatch, True)
        llm = _OrchLLM([{"action": "finish", "reason": "done"}])
        result = await _run_chain(llm)
        assert result.chain_meta["reason"] == "finish"
        assert result.chain_meta["steps"] == 0

    @pytest.mark.asyncio
    async def test_invalid_output_stops_without_blind_repair(self):
        class _BadLLM(_OrchLLM):
            async def generate(self, *a, **kw):
                self.calls.append({"step": "orchestrator"})
                return "не json"

        router = _Router()
        result = await _run_chain(_BadLLM([]), router=router)
        assert result.chain_meta["reason"] == "orchestrator_invalid_output"
        assert router.dispatched == []


# ── (e) реальные защиты не ослаблены ────────────────────────────────────────


class TestHardProtectionsUntouched:
    @pytest.mark.asyncio
    async def test_chain_keeps_metered_observational_by_default(
            self, monkeypatch):
        """Без явной политики денежного потолка нет; счётчик наблюдаемый."""
        async def _fake_stage_window(base_url, model, *, slot=None):
            return 131072, "runtime"

        monkeypatch.setattr(mc, "resolve_stage_window", _fake_stage_window)
        for name in ("DIRECT_ORCHESTRATOR_MAX_STEPS",
                     "DIRECT_ORCHESTRATOR_MAX_TOTAL_TOKENS",
                     "DIRECT_ORCHESTRATOR_MAX_METERED_CALLS"):
            monkeypatch.delenv(name, raising=False)
            monkeypatch.delattr(Settings, name, raising=False)
        _budgets(monkeypatch, True)
        llm = _OrchLLM([{"action": "finish", "reason": "done"}],
                       chat_model="big-model", base_url="http://llm.example")
        result = await _run_chain(llm)
        assert result.chain_meta["max_metered"] == 0
        assert result.chain_meta["metered"] == 0
        assert result.chain_meta["window_tokens"] == 131072
        assert result.chain_meta["max_steps"] == 0

    def test_metered_tools_set_unchanged(self):
        for name in ("execute_web_search", "fetch_article", "fact_check",
                     "generate_image", "transcribe_video"):
            assert name in tool_loop.METERED_TOOLS

    def test_chain_deadline_resolution_unchanged(self, monkeypatch):
        """Явный аварийный fuse — по-прежнему авторитетен."""
        monkeypatch.delenv("DIRECT_ORCHESTRATOR_MAX_TIME_SECONDS",
                           raising=False)
        monkeypatch.setattr(Settings, "DIRECT_ORCHESTRATOR_MAX_TIME_SECONDS",
                            42.0, raising=False)
        assert dx.orchestrator_max_time_seconds() == 42.0
        monkeypatch.setattr(Settings, "DIRECT_ORCHESTRATOR_MAX_TIME_SECONDS",
                            None, raising=False)
        monkeypatch.setattr(Settings, "MCA_TOOL_CHAIN_TIMEOUT_SECONDS", 360.0,
                            raising=False)
        assert dx.orchestrator_max_time_seconds() == 360.0

    @pytest.mark.asyncio
    async def test_shared_logic_for_direct_and_initiative(self, monkeypatch):
        async def _fake_stage_window(base_url, model, *, slot=None):
            return 131072, "runtime"

        monkeypatch.setattr(mc, "resolve_stage_window", _fake_stage_window)
        llm = _OrchLLM([], chat_model="big-model",
                       base_url="http://llm.example")
        a = await dx.resolve_orchestrator_budget(llm=llm)
        b = await dx.resolve_orchestrator_budget(llm=llm)
        assert a == b
