"""LP-RESIDUAL-LIMITS-CYCLE-01 (owner directive 2026-12-15 §7).

Deterministic contracts for the remaining artificial product ceilings and
for progress-based adaptive-cycle detection:

* long natural goals survive L1 -> free_task -> durable directive step with no
  truncation;
* ``final_goal`` and external claims are not clipped;
* capability lists are not capped by a dead constant;
* deferred day offsets are not limited to the old 3660-day product ceiling
  while the real calendar still validates the resulting date;
* repeated adaptive tool calls with the same arguments continue after changed
  external state/new data/another action, while a true no-progress loop still
  stops safely;
* non-idempotent external effects are still not repeated blindly;
* transient error retry semantics stay bounded by the existing policy.
"""
from __future__ import annotations

import datetime
import json

import pytest
import pytest_asyncio

from services import chat_clock
from services import direct_execution as dx
from services import direct_l1 as l1
from services import evidence_policy as ep
from services import free_tasks
from services import managed_directives as md
from services import tool_loop
from services.database import DatabaseService

NOW = 1_700_000_000
CHAT = -1001234567890
USER = 501


# ── L1 / free-task / writer goal preservation ──────────────────────────────

LONG_GOAL = (
    "Собери подробный отчёт по всем сообщениям за неделю, сравни позиции "
    "участников, отметь противоречия и изменения решений, затем предложи "
    "три варианта продолжения разговора с учётом разной степени резкости, "
    "сохрани имена и ссылки на исходные сообщения, не теряй контекст ранних "
    "договорённостей и закончи вывод точной фразой ХВОСТ_ЦЕЛИ_СОХРАНЁН"
)
assert len(LONG_GOAL) > 300


def _collapse(text: str) -> str:
    return " ".join(text.split())


def test_long_free_task_goal_is_preserved_without_truncation():
    raw = json.dumps({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": {"needed": True, "kind": "analysis", "goal": LONG_GOAL,
                      "capabilities": ["chat_history"]}},
        ensure_ascii=False)
    plan = l1.parse_l1_plan(raw)
    assert plan is not None and plan.free_task is not None
    assert plan.free_task.goal == _collapse(LONG_GOAL)
    assert "ХВОСТ_ЦЕЛИ_СОХРАНЁН" in plan.free_task.goal
    assert len(plan.free_task.goal) > 200


def test_long_final_goal_is_preserved_and_reaches_writer_block():
    plan = l1.normalize_l1_plan({
        "action": "reply", "response_act": "research", "structure": "answer",
        "source": "llm", "final_goal": "  " + LONG_GOAL.replace(" ", "   ")})
    assert plan is not None
    assert plan.final_goal == _collapse(LONG_GOAL)
    assert "ХВОСТ_ЦЕЛИ_СОХРАНЁН" in plan.final_goal
    block = l1.build_l2_plan_block(plan)
    assert "ХВОСТ_ЦЕЛИ_СОХРАНЁН" in block


def test_active_l1_prompt_has_no_artificial_goal_length_wording():
    from services import chat_prompts as cp
    from services import prompt_registry as pr

    canon = cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT
    assert "максимум 200 символов" not in canon
    assert "короткая цель, максимум" not in canon
    assert "одной короткой фразой" not in canon
    assert "своими короткими понятиями" not in canon
    assert cp._DIRECT_L1_FUTURE_INTENT_GOAL_NEW in canon
    assert "цель поручения" in cp.DIRECT_L1_FREE_TASK_ADDENDUM
    assert "goal - короткая цель" not in cp.DIRECT_L1_FREE_TASK_ADDENDUM
    from services import initiative_observer as obs
    assert "до 200 символов" not in obs.OBSERVER_EVAL_SYSTEM_PROMPT
    assert "суть повода" in obs.OBSERVER_EVAL_SYSTEM_PROMPT
    # Frozen previous active bytes stay available for migration/rollback.
    assert pr.sha12(cp.PREV_DIRECT_L1_PLANNER_RESIDUAL_LIMITS_01) == \
        "36cac3d82b6c"
    assert pr.sha12(cp.DIRECT_L1_PLANNER_SYSTEM_PROMPT) == "5c9dee8a084a"


def test_open_vocabulary_fields_and_future_intent_goal_not_truncated():
    long_act = "очень подробный особый смысловой акт " + "a" * 80
    long_tone = "особая манера общения " + "t" * 80
    long_target = "недостающий предмет уточнения " + "c" * 120
    long_future = "вернуться к подробному обсуждению " * 12 + "ХВОСТ"
    plan = l1.normalize_l1_plan({
        "action": "reply", "source": "llm",
        "response_act": long_act, "tone": long_tone,
        "clarification_target": long_target,
        "future_intent": {"kind": "follow_up", "goal": long_future},
    })
    assert plan is not None
    assert plan.response_act == long_act
    assert plan.tone == long_tone
    assert plan.clarification_target == long_target
    assert plan.future_intent is not None
    assert plan.future_intent.goal == long_future
    assert len(plan.future_intent.goal) > 200


def test_external_claims_are_not_capped_or_field_truncated():
    entities = [f"длинное название устройства или модели номер {i} "
                f"с уточнением ХВОСТ_УТВЕРЖДЕНИЯ_{i}" for i in range(7)]
    claims = []
    for i, entity in enumerate(entities):
        claims.append({
            "entity": entity,
            "relation": "spec",
            "version": f"версия-{i}-" + "x" * 80 + f"-ХВОСТ_ВЕРСИИ_{i}",
            "date": f"дата-{i}-" + "d" * 80 + f"-ХВОСТ_ДАТЫ_{i}",
            "metric": f"метрика-{i}-" + "m" * 80 + f"-ХВОСТ_МЕТРИКИ_{i}",
        })
    plan = l1.normalize_l1_plan({
        "action": "reply", "response_act": "answer", "source": "llm",
        "external_claims": claims})
    assert plan is not None
    assert len(plan.external_claims) == 7
    for i, claim in enumerate(plan.external_claims):
        assert claim["entity"] == entities[i]
        assert "ХВОСТ_УТВЕРЖДЕНИЯ_%d" % i in claim["entity"]
        assert "ХВОСТ_ВЕРСИИ_%d" % i in claim["version"]
        assert "ХВОСТ_ДАТЫ_%d" % i in claim["date"]
        assert "ХВОСТ_МЕТРИКИ_%d" % i in claim["metric"]
    classified = ep.classify_claims(plan)
    assert len(classified) == 7
    assert len({c.key() for c in classified}) == 7


def test_capability_lists_are_not_capped():
    caps = [f"capability_{i:02d}" for i in range(12)]
    plan = l1.normalize_l1_plan({
        "action": "reply", "source": "llm", "capabilities_needed": caps,
        "free_task": {"needed": True, "kind": "analysis",
                      "goal": LONG_GOAL, "capabilities": caps}})
    assert plan is not None and plan.free_task is not None
    assert list(plan.capabilities_needed) == caps
    assert list(plan.free_task.capabilities) == caps
    assert not hasattr(l1, "CAPABILITIES_MAX")


def test_free_task_day_offset_beyond_old_product_range_resolves():
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": {"needed": True, "kind": "reminder", "text": "далёкое",
                      "due": {"day_offset": 3661, "hour": 9, "minute": 30}}})
    assert plan is not None and plan.free_task is not None
    task = plan.free_task
    assert task.due_day_offset == 3661
    moment = datetime.datetime.fromtimestamp(NOW, tz=datetime.timezone.utc)
    snapshot = chat_clock.TimeSnapshot(
        as_of_utc=moment, local_datetime=moment, weekday="пятница",
        timezone="UTC", utc_offset="+00:00",
        timezone_source="chat", config_version="")
    due = free_tasks.resolve_due(task, snapshot, now=NOW)
    assert due is not None and due > NOW
    expected_date = (moment + datetime.timedelta(days=3661)).date()
    actual = datetime.datetime.fromtimestamp(
        due, tz=datetime.timezone.utc).date()
    assert actual == expected_date
    # Non-integers / booleans remain invalid component values.
    bad = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary",
        "free_task": {"needed": True, "kind": "reminder", "text": "x",
                      "due": {"day_offset": True, "hour": 9, "minute": 0}}})
    assert bad is not None and bad.free_task is None


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "lp_residual.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


class _Message:
    def __init__(self, text: str, *, message_id: int = 77):
        self.text = text
        self.caption = None
        self.message_id = message_id
        self.from_user = type("User", (), {"id": USER})()
        self.answers: list[str] = []

    async def answer(self, text: str):
        self.answers.append(str(text))


class _Snapshot:
    @staticmethod
    def make():
        moment = datetime.datetime.fromtimestamp(NOW, tz=datetime.timezone.utc)
        return chat_clock.TimeSnapshot(
            as_of_utc=moment, local_datetime=moment, weekday="пятница",
            timezone="UTC", utc_offset="+00:00",
            timezone_source="chat", config_version="")


@pytest.mark.asyncio
async def test_long_goal_reaches_durable_action_runtime_step(db):
    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": {"needed": True, "kind": "analysis", "goal": LONG_GOAL,
                      "capabilities": ["chat_history"]}})
    assert plan is not None and plan.free_task is not None
    assert plan.free_task.goal == _collapse(LONG_GOAL)
    seen: list[str] = []

    class _Executor:
        async def __call__(self, step, ctx):
            seen.append(str(step.get("goal") or ""))
            return {"ok": True, "result": {"ok": True}}

    class _Sender:
        async def __call__(self, chat_id, text, reply_to=None):
            return 1

    free_tasks.setup(
        db, executor=_Executor(), sender=_Sender(),
        active_tools=lambda chat_id: ("get_recent_history",),
        clock=lambda: NOW)
    try:
        result = await free_tasks.submit_plan(
            plan, _Message("подробно разбери всё за неделю"),
            chat_id=CHAT, snapshot=_Snapshot.make(), now=NOW)
        assert result[free_tasks.HANDLED]
        assert result.get(free_tasks.REASON) != "no_executable_steps"
        directive = await md.get_directive(db, result[free_tasks.DIRECTIVE_ID])
        assert directive is not None and directive.steps
        assert directive.steps[0]["action"] == "loop"
        assert directive.steps[0]["goal"] == _collapse(LONG_GOAL)
        assert "ХВОСТ_ЦЕЛИ_СОХРАНЁН" in directive.steps[0]["goal"]
        assert seen == [_collapse(LONG_GOAL)]
    finally:
        free_tasks.reset()


# ── adaptive chain progress-based cycle detection ──────────────────────────

def _plan(execution_mode: str = "adaptive_tool_chain"):
    return type("P", (), {"execution_mode": execution_mode})()


class _Router:
    def __init__(self, handler):
        self.handler = handler
        self.dispatched: list[tuple[str, dict]] = []

    async def dispatch(self, name, arguments, ctx):
        self.dispatched.append((name, dict(arguments or {})))
        return await self.handler(name, arguments, ctx)


class _OrchLLM:
    def __init__(self, decisions):
        self.decisions = list(decisions)
        self.calls = 0

    async def generate(self, messages, temperature=None, chat_id=None,
                       module=None, step=None, correlation_id=None, **kw):
        self.calls += 1
        if self.calls > 50:
            raise AssertionError("orchestrator looped without stopping")
        item = (self.decisions.pop(0) if self.decisions
                else {"action": "finish", "reason": "done"})
        return json.dumps(item, ensure_ascii=False)


def _schemas(*names):
    return [{"function": {"name": n, "description": "d"}} for n in names]


async def _run_chain(llm, router, *, chat_id=CHAT):
    return await dx.run_adaptive_chain(
        llm=llm, router=router, ctx=None, plan=_plan(), query="q",
        tool_schemas=_schemas("execute_web_search", "fetch_article",
                              "generate_image"),
        chat_id=chat_id, correlation_id="corr-residual-cycle")


def _budgets(monkeypatch, enabled: bool):
    async def _limits(chat_id):
        return tool_loop.ChainLimits(budgets_enabled=enabled)
    monkeypatch.setattr(dx, "resolve_chain_limits_for", _limits)


@pytest.mark.asyncio
async def test_repeated_same_args_after_external_state_change_continues(
        monkeypatch):
    _budgets(monkeypatch, False)
    state = {"value": "v1"}

    async def handler(name, arguments, ctx):
        return f"state={state['value']}"

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-1"},
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-2"},
        {"action": "finish", "reason": "done"},
    ])

    async def _change_between_calls():
        # The external state changes before the repeated call is dispatched.
        state["value"] = "v2"

    original_dispatch = router.dispatch

    async def dispatch(name, arguments, ctx):
        if len(router.dispatched) == 1:
            await _change_between_calls()
        return await original_dispatch(name, arguments, ctx)

    router.dispatch = dispatch
    result = await _run_chain(llm, router)
    assert len(router.dispatched) == 2
    assert result.chain_meta["reason"] == "finish"
    assert "state=v2" in result.tool_context


@pytest.mark.asyncio
async def test_repeated_same_args_with_budgets_on_default_continues(monkeypatch):
    _budgets(monkeypatch, True)
    state = {"value": "v1"}

    async def handler(name, arguments, ctx):
        return f"state={state['value']}"

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-1"},
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-2"},
        {"action": "finish", "reason": "done"},
    ])
    original_dispatch = router.dispatch

    async def dispatch(name, arguments, ctx):
        if len(router.dispatched) == 1:
            state["value"] = "v2"
        return await original_dispatch(name, arguments, ctx)

    router.dispatch = dispatch
    result = await _run_chain(llm, router)
    assert result.chain_meta["reason"] == "finish"
    assert len(router.dispatched) == 2


@pytest.mark.asyncio
async def test_repeated_same_args_after_other_action_continues(monkeypatch):
    _budgets(monkeypatch, False)
    state = {"value": "v1"}
    calls = {"search": 0}

    async def handler(name, arguments, ctx):
        if name == "fetch_article":
            state["value"] = "v2"
            return "changed-state"
        calls["search"] += 1
        return f"state={state['value']}"

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-1"},
        {"action": "call_tool", "tool": "fetch_article",
         "arguments": {"url": "https://example.test/change"}, "reason": "act"},
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-2"},
        {"action": "finish", "reason": "done"},
    ])
    result = await _run_chain(llm, router)
    assert [t for t, _ in router.dispatched] == [
        "execute_web_search", "fetch_article", "execute_web_search"]
    assert result.chain_meta["reason"] == "finish"
    assert "state=v2" in result.tool_context


@pytest.mark.asyncio
async def test_repeated_same_args_after_other_progress_with_same_result_continues(
        monkeypatch):
    _budgets(monkeypatch, False)

    async def handler(name, arguments, ctx):
        if name == "fetch_article":
            return "different-new-data"
        return "static-state"

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same"}, "reason": "a1"},
        {"action": "call_tool", "tool": "fetch_article",
         "arguments": {"url": "https://example.test/x"}, "reason": "b1"},
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same"}, "reason": "a2"},
        {"action": "finish", "reason": "done"},
    ])
    result = await _run_chain(llm, router)
    assert len(router.dispatched) == 3
    assert result.chain_meta["reason"] == "finish"


@pytest.mark.asyncio
async def test_true_no_progress_repeat_stops_safely(monkeypatch):
    _budgets(monkeypatch, False)

    async def handler(name, arguments, ctx):
        return "identical-result"

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same"}, "reason": "loop-1"},
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same"}, "reason": "loop-2"},
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same"}, "reason": "loop-3"},
    ])
    result = await _run_chain(llm, router)
    assert result.chain_meta["reason"] in ("cycle_detected", "no_progress")
    assert len(router.dispatched) == 2
    assert llm.calls == 2


@pytest.mark.asyncio
async def test_alternating_identical_results_loop_still_stops(monkeypatch):
    _budgets(monkeypatch, False)

    async def handler(name, arguments, ctx):
        return f"same:{name}"

    router = _Router(handler)
    decisions = []
    for i in range(10):
        tool = "execute_web_search" if i % 2 == 0 else "fetch_article"
        args = ({"query": "same"} if i % 2 == 0
                else {"url": "https://example.test/same"})
        decisions.append({"action": "call_tool", "tool": tool,
                          "arguments": args, "reason": f"r{i}"})
    llm = _OrchLLM(decisions)
    result = await _run_chain(llm, router)
    assert result.chain_meta["reason"] in ("cycle_detected", "no_progress")
    assert len(router.dispatched) <= 4


@pytest.mark.asyncio
async def test_budget_resolver_fallback_does_not_restore_cycle_limit(
        monkeypatch):
    from services import budget_gate

    async def _broken(chat_id):
        raise RuntimeError("config unavailable")

    monkeypatch.setattr(budget_gate, "budgets_enabled", _broken)
    state = {"value": "v1"}

    async def handler(name, arguments, ctx):
        return f"state={state['value']}"

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-1"},
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-2"},
        {"action": "finish", "reason": "done"},
    ])
    original_dispatch = router.dispatch

    async def dispatch(name, arguments, ctx):
        if len(router.dispatched) == 1:
            state["value"] = "v2"
        return await original_dispatch(name, arguments, ctx)

    router.dispatch = dispatch
    result = await _run_chain(llm, router)
    assert result.chain_meta["limits"]["limits_enforced"] is False
    assert len(router.dispatched) == 2
    assert result.chain_meta["reason"] == "finish"


@pytest.mark.asyncio
async def test_non_idempotent_external_effect_not_repeated(monkeypatch):
    _budgets(monkeypatch, False)

    async def handler(name, arguments, ctx):
        return json.dumps({"status": "success", "message": "sent"})

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "generate_image",
         "arguments": {"prompt": "кот"}, "reason": "send"},
        {"action": "call_tool", "tool": "generate_image",
         "arguments": {"prompt": "кот"}, "reason": "retry"},
    ])
    result = await _run_chain(llm, router)
    assert len(router.dispatched) == 1
    assert result.chain_meta["reason"] in ("step_skipped", "cycle_detected",
                                           "no_progress")


@pytest.mark.asyncio
async def test_identical_terminal_failure_stops_without_infinite_loop(
        monkeypatch):
    _budgets(monkeypatch, False)

    async def handler(name, arguments, ctx):
        return json.dumps({"status": "error", "error": "not_found"})

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same"}, "reason": f"fail-{i}"}
        for i in range(10)
    ])
    result = await _run_chain(llm, router)
    assert len(router.dispatched) == 1
    assert result.chain_meta["reason"] in ("step_skipped", "cycle_detected",
                                           "no_progress")


@pytest.mark.asyncio
async def test_explicit_operator_same_call_policy_still_enforced(monkeypatch):
    from config.settings import Settings

    monkeypatch.setenv("MCA_TOOL_MAX_SAME_CALL", "1")
    monkeypatch.setattr(Settings, "MCA_TOOL_MAX_SAME_CALL", 1,
                        raising=False)
    _budgets(monkeypatch, True)

    async def handler(name, arguments, ctx):
        return "state=changed"

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-1"},
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same-status"}, "reason": "probe-2"},
    ])
    result = await _run_chain(llm, router)
    assert len(router.dispatched) == 1
    assert result.chain_meta["reason"] in ("step_skipped", "cycle_detected",
                                           "no_progress")


@pytest.mark.asyncio
async def test_transient_retry_semantics_preserved_and_bounded(monkeypatch):
    _budgets(monkeypatch, False)
    monkeypatch.delenv("MCA_TOOL_TRANSIENT_RETRIES_MAX", raising=False)

    async def handler(name, arguments, ctx):
        return json.dumps({"status": "error", "error": "timeout"})

    router = _Router(handler)
    llm = _OrchLLM([
        {"action": "call_tool", "tool": "execute_web_search",
         "arguments": {"query": "same"}, "reason": f"retry-{i}"}
        for i in range(10)
    ])
    result = await _run_chain(llm, router)
    # Existing ToolResult retry policy: initial attempt + configured transient
    # retries (default 2), never an infinite repeat.
    assert len(router.dispatched) == 3
    assert result.chain_meta["reason"] in ("step_skipped", "cycle_detected",
                                           "no_progress")
