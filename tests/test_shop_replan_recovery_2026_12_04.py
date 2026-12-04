"""SHOP-REPLAN-RECOVERY-01 — bounded semantic replanning of shop tasks.

Contract under test (real directive/shop stacks; only LLM/Telegram fakes):

* a transient provider failure is owned by the transport policy: the planner
  makes one semantic call and does not multiply the transport's retries; a
  transport that recovers within its own policy still yields a plan;
* a deterministic validation error (schema/type/enum/unknown tool) is fed back
  to the planner through the existing bounded repair contour (D14), and a
  repaired plan is accepted; validation itself is not loosened;
* an identical validation failure twice in a row is no progress and stops;
* a genuinely missing user parameter is returned as a typed clarification and
  never invented (no numeric addressee, no side effect);
* an addressee is resolved through the injected shared-resolver seam; a model
  id that is not in the roster is not trusted;
* a repaired plan cannot smuggle an unannounced/privileged tool;
* a later step receives a real earlier step result; an unusable result is not
  substituted and the dependent step fails honestly;
* an impossible paid plan settles fail-closed: failed order + refund pending,
  zero directives, no delivery.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
import pytest_asyncio

from services import managed_directives as md
from services import shop_task_plan as planner
from services.database import DatabaseService
from services.llm_client import LLMBadResponseError, LLMTimeoutError
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectFailed
from services.shop_orders import FinancialState, OrderStatus
from services.shop_task_effect import TaskEffect
from tests.test_shop_agentic_execution import (
    CHAT,
    NOW as AGENT_NOW,
    USER,
    FakeRouter,
    FakeSender,
    _create,
    _issue,
)
from tests.test_shop_personality_task_effects import (
    NOW,
    Stack,
    TOOLS,
    _worker_stack,
    settings_values,
)

NOW_TS = int(NOW.timestamp())


# ---------------------------------------------------------------------------
# Controlled inputs
# ---------------------------------------------------------------------------
class SequencedLLM:
    """Model transport stub: answers in order; exceptions are raised as-is."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.calls: list[tuple[list[dict], dict]] = []

    async def generate(self, messages, **kwargs):
        self.calls.append((messages, kwargs))
        if not self.answers:
            raise AssertionError("planner called more times than expected")
        item = self.answers.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


class Candidate:
    def __init__(self, ref: str, user_id: int, label: str):
        self.ref = ref
        self.user_id = int(user_id)
        self.label = label


class FakeRoster:
    def __init__(self, entries):
        self.candidates = tuple(entries)

    def prompt_block(self) -> str:
        lines = ["Кандидаты в этом чате (ref — значение для addressed_ref):"]
        for item in self.candidates:
            lines.append(f"- {item.ref}: {item.label}")
        return "\n".join(lines)

    def get(self, ref: str):
        for item in self.candidates:
            if item.ref == ref:
                return item
        return None

    def persons(self):
        return self.candidates


async def _tools_provider(_chat_id):
    return TOOLS


def _plan(*, steps=None, trigger=None, limits=None, targets=None,
          preview=None) -> str:
    payload = {
        "steps": steps or [{"action": "deliver", "text": "готово"}],
        "trigger": trigger or {"kind": "at", "at": NOW_TS + 600},
        "limits": limits or {"max_runs": 1},
    }
    if targets is not None:
        payload["targets"] = targets
    if preview is not None:
        payload["preview"] = preview
    return json.dumps(payload, ensure_ascii=False)


def _last_user_message(messages) -> str:
    for message in reversed(messages or []):
        if message.get("role") == "user":
            return str(message.get("content") or "")
    return ""


@pytest_asyncio.fixture()
async def db(tmp_path):
    service = DatabaseService(str(tmp_path / "replan.db"))
    await service.initialize()
    try:
        yield service
    finally:
        await service.close()


# ---------------------------------------------------------------------------
# 1. Transient retry belongs to the transport; the planner does not duplicate it
# ---------------------------------------------------------------------------
class PolicyTransportLLM:
    """Transport stub with its own retry policy (the real client's contour).

    ``generate`` is one semantic call; inside it the transport may make several
    HTTP attempts according to its configured policy. This mirrors
    ``LLMClient.generate``/``_post`` and lets the test separate planner calls
    from transport attempts.
    """

    def __init__(self, answers, *, max_retries: int = 1):
        self.answers = list(answers)
        self.max_retries = int(max_retries)
        self.semantic_calls = 0
        self.http_attempts = 0

    async def generate(self, messages, **kwargs):
        self.semantic_calls += 1
        for attempt in range(self.max_retries + 1):
            self.http_attempts += 1
            if not self.answers:
                raise AssertionError("transport called more times than expected")
            item = self.answers.pop(0)
            if isinstance(item, BaseException):
                if attempt < self.max_retries:
                    continue
                raise item
            return item
        raise AssertionError("transport exhausted without an answer")


@pytest.mark.asyncio
async def test_transient_failure_is_not_duplicated_by_the_planner(tmp_path):
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "сделай отчёт"}, duration=0)
    # The transport policy is already exhausted (its own retries happened
    # inside the client and are invisible here). The planner must return the
    # honest provider failure instead of paying for another identical call.
    llm = SequencedLLM([LLMTimeoutError("timeout"), _plan()])
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="сделай отчёт", tools=TOOLS,
            now=NOW_TS)
    finally:
        await stack.db.close()
        stack.store.close()
    assert not outcome.ok
    assert outcome.reason == planner.REASON_PROVIDER_ERROR
    assert outcome.attempts == 1
    assert len(llm.calls) == 1
    assert outcome.plan is None


@pytest.mark.asyncio
async def test_malformed_response_is_not_repeated_blindly(tmp_path):
    """NB-2: a malformed HTTP 200 is an honest provider error, not a retry.

    Neither the transport (``_post`` does not retry a bad 200) nor the planner
    may repeat the identical prompt: an identical malformed answer cannot be
    repaired by resending it. The planner returns ``provider_error`` after one
    semantic call; the caller decides about any changed-prompt continuation.
    """
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "сделай отчёт"}, duration=0)
    llm = SequencedLLM([LLMBadResponseError("malformed 200"), _plan()])
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="сделай отчёт", tools=TOOLS,
            now=NOW_TS)
    finally:
        await stack.db.close()
        stack.store.close()
    assert not outcome.ok
    assert outcome.reason == planner.REASON_PROVIDER_ERROR
    assert outcome.attempts == 1
    assert len(llm.calls) == 1
    assert outcome.plan is None
    # The planner adds no per-call deadline/attempt cap of its own; the
    # interactive moderation setting is not a planner/background limit.
    assert "deadline" not in llm.calls[0][1]
    assert "max_attempts" not in llm.calls[0][1]


@pytest.mark.asyncio
async def test_transport_recovers_transient_failure_within_its_own_policy(
        tmp_path):
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "сделай отчёт"}, duration=0)
    llm = PolicyTransportLLM(
        [LLMTimeoutError("timeout"), _plan()], max_retries=1)
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="сделай отчёт", tools=TOOLS,
            now=NOW_TS)
    finally:
        await stack.db.close()
        stack.store.close()
    assert outcome.ok, outcome.reason
    # One semantic planner call; recovery happened inside the transport.
    assert llm.semantic_calls == 1
    assert llm.http_attempts == 2
    assert outcome.attempts == 1


# ---------------------------------------------------------------------------
# 2. Invalid JSON is repaired with deterministic validation feedback
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_invalid_json_repaired_with_validation_feedback(tmp_path):
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "напомни про встречу"}, duration=0)
    llm = SequencedLLM(["{not json", _plan()])
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="напомни про встречу", tools=TOOLS,
            now=NOW_TS)
    finally:
        await stack.db.close()
        stack.store.close()
    assert outcome.ok, outcome.reason
    assert outcome.repaired is True
    assert outcome.attempts == 2
    repair_text = _last_user_message(llm.calls[1][0])
    assert "не прошёл проверку плана" in repair_text
    assert planner.REASON_INVALID_JSON in repair_text or "JSON" in repair_text
    assert "{not json" in repair_text  # previous answer is quoted back


# ---------------------------------------------------------------------------
# 3. Schema-invalid plan (required field missing) gets the exact error
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_missing_required_trigger_field_repaired(tmp_path):
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "каждый час присылай курс"},
        duration=0)
    missing_trigger = json.dumps({
        "steps": [{"action": "deliver", "text": "курс"}],
        "limits": {"max_runs": 2},
    }, ensure_ascii=False)
    valid = _plan(trigger={"kind": "interval", "every": 3600,
                           "until": NOW_TS + 7200})
    llm = SequencedLLM([missing_trigger, valid])
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="каждый час присылай курс",
            tools=TOOLS, now=NOW_TS)
    finally:
        await stack.db.close()
        stack.store.close()
    assert outcome.ok, outcome.reason
    repair_text = _last_user_message(llm.calls[1][0])
    assert "trigger" in repair_text
    assert "at|interval|calendar|event" in repair_text
    assert outcome.plan["trigger"]["kind"] == "interval"


# ---------------------------------------------------------------------------
# 4. Genuinely missing parameter: clarify, never invent
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_missing_parameter_is_clarified_not_invented(tmp_path):
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "передай это ему"}, duration=0)
    needs = json.dumps({
        "needs": {"parameter": "addressee",
                  "question": "Кому именно передать?"},
    }, ensure_ascii=False)
    llm = SequencedLLM([needs])
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="передай это ему", tools=TOOLS,
            now=NOW_TS)
    finally:
        await stack.db.close()
        stack.store.close()
    assert not outcome.ok
    assert outcome.clarification is not None
    assert outcome.clarification.parameter == "addressee"
    assert outcome.clarification.question == "Кому именно передать?"
    assert outcome.plan is None
    assert len(llm.calls) == 1, "a clarification is not a repairable defect"


@pytest.mark.asyncio
async def test_unresolved_addressee_ref_is_not_converted_to_invented_id(
        tmp_path):
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "ответь Лёхе"}, duration=0)
    roster = FakeRoster([Candidate("p1", 4242, "@leha")])
    # The model references a ref the shared roster does not contain.
    payload = json.loads(_plan(targets={"addressed_ref": "p9"}))
    llm = SequencedLLM([json.dumps(payload, ensure_ascii=False)])
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="ответь Лёхе", tools=TOOLS,
            now=NOW_TS, roster=roster)
    finally:
        await stack.db.close()
        stack.store.close()
    assert not outcome.ok
    assert outcome.clarification is not None
    assert outcome.clarification.parameter == "addressee"
    assert outcome.plan is None


@pytest.mark.asyncio
async def test_addressee_resolved_through_shared_roster_seam(tmp_path):
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "ответь Лёхе в его стиле"},
        duration=0)
    roster = FakeRoster([Candidate("p1", 4242, "@leha")])
    provider_calls = []

    async def roster_provider(chat_id):
        provider_calls.append(chat_id)
        return roster

    payload = json.loads(_plan(targets={"addressed_ref": "p1"}))
    payload["steps"] = [
        {"action": "behavior", "mode": "set", "text": "пиратский стиль",
         "expires_at": NOW_TS + 3600,
         "target_user_id": {"$ref": "targets.addressed_user_id"}},
    ]
    llm = SequencedLLM([json.dumps(payload, ensure_ascii=False)])
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="ответь Лёхе в его стиле",
            tools=TOOLS, now=NOW_TS, roster_provider=roster_provider)
    finally:
        await stack.db.close()
        stack.store.close()
    assert outcome.ok, outcome.reason
    assert provider_calls == [order.chat_id]
    assert "AddresseeRoster" in _last_user_message(llm.calls[0][0])
    targets = outcome.plan["targets"]
    assert targets["addressed_user_id"] == 4242
    assert "addressed_ref" not in targets
    assert outcome.plan["steps"][0]["target_user_id"] == {
        "$ref": "targets.addressed_user_id"}


# ---------------------------------------------------------------------------
# 5. No-progress: identical validation failure terminates honestly
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_identical_validation_failure_stops_as_no_progress(tmp_path):
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "сделай что-то"}, duration=0)
    invalid = "{not json"
    llm = SequencedLLM([invalid, invalid, invalid])
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="сделай что-то", tools=TOOLS,
            now=NOW_TS)
    finally:
        await stack.db.close()
        stack.store.close()
    assert not outcome.ok
    assert outcome.no_progress is True
    assert outcome.reason == planner.REASON_INVALID_JSON
    assert len(llm.calls) == 2, "a blind identical repeat is not attempted"


# ---------------------------------------------------------------------------
# 6. A repair cannot widen privileges / tools
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_repair_cannot_smuggle_unannounced_privileged_tool(tmp_path):
    stack = await Stack(tmp_path).init()
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "почини всё"}, duration=0)
    invalid = "{not json"
    smuggled = _plan(steps=[
        {"action": "tool", "tool": "read_source_code", "arguments": {}}])
    llm = SequencedLLM([invalid, smuggled, smuggled])
    effect = TaskEffect(
        db=stack.db,
        compiler=planner.build_llm_compiler(
            llm, tools_provider=_tools_provider))
    try:
        with pytest.raises(ShopEffectFailed) as err:
            await effect.handler(order, grant_id=grant, job_id="j",
                                 action_key="a")
        assert err.value.reason_code == "task_compiler_failed"
        cursor = await stack.db.db.execute(
            "SELECT COUNT(*) AS c FROM action_directives")
        row = await cursor.fetchone()
        assert int(row["c"]) == 0
    finally:
        await stack.db.close()
        stack.store.close()
    assert len(llm.calls) == 3
    # The second repair (after the tool rejection) names the offending tool.
    repair_text = _last_user_message(llm.calls[2][0])
    assert "read_source_code" in repair_text


# ---------------------------------------------------------------------------
# 7. A clarification surfaces as a precise, side-effect-free shop failure
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_clarification_surfaces_as_parameters_required(tmp_path):
    stack = await Stack(tmp_path).init()
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "передай ему"}, duration=0)
    needs = json.dumps({"needs": {"parameter": "addressee",
                                  "question": "Кому?"}}, ensure_ascii=False)
    effect = TaskEffect(
        db=stack.db,
        compiler=planner.build_llm_compiler(
            SequencedLLM([needs]), tools_provider=_tools_provider))
    try:
        with pytest.raises(ShopEffectFailed) as err:
            await effect.handler(order, grant_id=grant, job_id="j",
                                 action_key="a")
        assert err.value.reason_code == \
            "task_parameters_required:addressee"
        cursor = await stack.db.db.execute(
            "SELECT COUNT(*) AS c FROM action_directives")
        row = await cursor.fetchone()
        assert int(row["c"]) == 0
    finally:
        await stack.db.close()
        stack.store.close()


# ---------------------------------------------------------------------------
# 8. Previous step results are real; an unusable result is not substituted
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_previous_step_message_id_reaches_later_step(db):
    grant = await _issue(db)
    created = await _create(db, grant, steps=[
        {"action": "deliver", "text": "первый"},
        {"action": "deliver", "text": "второй",
         "reply_to": {"$ref": "steps.0.message_id"}},
    ])
    assert created.ok, created.reason_code
    sender = FakeSender(message_id=9000)
    executor = md.build_tool_executor(
        FakeRouter(), None, sender=sender, db=db,
        now_fn=lambda: AGENT_NOW)
    result = await md.DirectiveRunner(
        db, executor=executor, worker_id="replan-ref").run_once(
            now=AGENT_NOW)
    assert result.ok, result.reason_code
    step0_id = 9000 + 1
    assert sender.sent == [(CHAT, "первый", None),
                           (CHAT, "второй", step0_id)]


@pytest.mark.asyncio
async def test_unusable_step_result_fails_dependent_step_honestly(db):
    grant = await _issue(db)
    # A tool step succeeds but produces no Telegram message id; the next
    # deliver step asks for that id. The value must not be substituted.
    created = await _create(db, grant, steps=[
        {"action": "tool", "tool": "execute_web_search",
         "arguments": {"query": "x"}},
        {"action": "deliver", "text": "итог",
         "reply_to": {"$ref": "steps.0.message_id"}},
    ], limits={"max_runs": 1, "stop_on_failure": False})
    assert created.ok, created.reason_code
    sender = FakeSender()
    executor = md.build_tool_executor(
        FakeRouter("описание"), None, sender=sender, db=db,
        now_fn=lambda: AGENT_NOW)
    await md.DirectiveRunner(
        db, executor=executor, worker_id="replan-missing").run_once(
            now=AGENT_NOW)
    assert sender.sent == [], "no fabricated reply target, no delivery"
    cursor = await db.db.execute(
        "SELECT state, reason FROM action_directive_steps "
        "WHERE directive_id=? AND step_index=1",
        (created.directive.directive_id,))
    row = await cursor.fetchone()
    assert row is not None
    assert row["state"] == md.STEP_FAILED
    assert row["reason"] == md.REASON_DIRECTIVE_REF_UNAVAILABLE


# ---------------------------------------------------------------------------
# 9. Impossible paid plan: fail closed with refund, zero effects
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_impossible_paid_task_refunds_without_effect(tmp_path):
    stack = await Stack(tmp_path, values=settings_values(task=50)).init()
    order, grant = await stack.order(
        ProductKey.TASK, target={"text": "сделай невозможное"}, duration=0)
    queue, effects, worker = await _worker_stack(stack)
    llm = SequencedLLM(["{not json", "{not json", "{not json"])
    effect = TaskEffect(
        db=stack.db,
        compiler=planner.build_llm_compiler(
            llm, tools_provider=_tools_provider))
    effects.register(ProductKey.TASK, effect.handler)
    try:
        assert await queue.enqueue(stack.store.get(order.order_id), grant)
        results = await worker.tick()
        assert results and results[0].status == "failed"
        fresh = stack.store.get(order.order_id)
        assert fresh.status is OrderStatus.FAILED
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        cursor = await stack.db.db.execute(
            "SELECT COUNT(*) AS c FROM action_directives")
        row = await cursor.fetchone()
        assert int(row["c"]) == 0
        assert len(llm.calls) <= 3
    finally:
        worker.close()
        await stack.db.close()
        stack.store.close()


# ---------------------------------------------------------------------------
# 10. Plan schema is not loosened to make a bad plan pass
# ---------------------------------------------------------------------------
def test_validation_is_not_loosened():
    allowed = {"execute_web_search"}
    assert planner.parse_plan(
        {"steps": [{"action": "tool", "tool": "read_source_code",
                    "arguments": {}}],
         "trigger": {"kind": "at", "at": NOW_TS + 60}},
        allowed_tools=allowed, now=NOW_TS) is None
    assert planner.parse_plan(
        {"steps": [{"action": "deliver", "text": "тик"}],
         "trigger": {"kind": "interval", "every": 60}},
        allowed_tools=allowed, now=NOW_TS) is None
    assert planner.parse_plan(
        {"steps": [{"action": "deliver", "text": "поздно"}],
         "trigger": {"kind": "at", "at": 1}},
        allowed_tools=allowed, now=NOW_TS) is None


# ---------------------------------------------------------------------------
# 11. Merge regression REL-307-F1: the detail never references the removed
#     delivery cap, so a repairable plan stays repairable
# ---------------------------------------------------------------------------
def test_step_detail_never_references_the_removed_delivery_cap():
    """``validate_plan`` must not raise for an invalid multi-message plan.

    The detail used to read ``managed_directives.MAX_DELIVER_MESSAGES`` (the
    cap removed by full-sequence delivery), so a repairable plan raised
    ``AttributeError`` and became ``task_compiler_failed`` after payment.
    """
    allowed = {"execute_web_search"}
    bad_steps = [{"action": "deliver", "text": ["a", "b"]},
                 {"action": "tool"}]
    plan = {"steps": bad_steps, "trigger": {"kind": "at", "at": NOW_TS + 60},
            "limits": {"max_runs": 1}}
    outcome = planner.validate_plan(plan, allowed_tools=allowed, now=NOW_TS)
    assert outcome.plan is None
    assert outcome.reason == planner.REASON_STEPS_INVALID
    assert outcome.repairable is True
    assert "steps[1]" in outcome.detail and "tool" in outcome.detail

    # Control: the same defect without a deliver sequence behaves identically.
    control = {"steps": [{"action": "tool"}],
               "trigger": {"kind": "at", "at": NOW_TS + 60},
               "limits": {"max_runs": 1}}
    other = planner.validate_plan(control, allowed_tools=allowed, now=NOW_TS)
    assert other.plan is None
    assert other.reason == planner.REASON_STEPS_INVALID
    assert other.repairable is True
    assert "steps[0]" in other.detail and "tool" in other.detail


@pytest.mark.asyncio
async def test_multi_message_invalid_plan_is_repaired_not_dropped(tmp_path):
    """The compiler sends the step detail back instead of failing at once."""
    stack = await Stack(tmp_path).init()
    order, _grant = await stack.order(
        ProductKey.TASK, target={"text": "два сообщения"}, duration=0)
    bad = _plan(steps=[{"action": "deliver", "text": ["a", "b"]},
                       {"action": "tool"}])
    llm = SequencedLLM(["{not json", bad, bad])
    try:
        outcome = await planner.compile_plan_outcome(
            llm=llm, order=order, text="два сообщения", tools=TOOLS,
            now=NOW_TS)
    finally:
        await stack.db.close()
        stack.store.close()
    assert not outcome.ok
    # The invalid multi-message plan was a repairable defect: it reached the
    # repair contour (one more call) and its detail named the offending step.
    assert len(llm.calls) == 3
    repair_text = _last_user_message(llm.calls[2][0])
    assert "steps[1]" in repair_text and "tool" in repair_text
