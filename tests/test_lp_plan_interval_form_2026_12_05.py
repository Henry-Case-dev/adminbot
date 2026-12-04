"""LP-PLAN-INTERVAL-FORM-01 — repetition belongs to the trigger, not to steps.

Live acceptance F1b (2.58.307 evidence `shop-acceptance-2.58.307.md` §3.3):
«Каждую минуту присылай … всего два раза» compiled to ``interval every=60`` +
``max_runs=2`` with **two identical deliver steps**.  Both messages were sent by
the first run (``run_count=1``), instead of one delivery in each of two runs.

The semantic contract under test:

* a repeated action is one deliver step whose repetitions are runs
  (``trigger.kind=interval/calendar`` + ``limits.max_runs`` / ``until``);
* a plan with structurally identical deliver steps is ambiguous and goes
  through the existing bounded repair contour, never silently repeated in one
  run;
* the 2.58.308 delivery shape (one deliver step with a ``text`` array for
  several parts; or several *distinct* deliver steps) keeps working.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services import shop_task_plan as planner

NOW = 1_800_000_000
CHAT = -1005778012842


def _plan(*, steps, trigger, limits=None):
    payload = {"steps": steps, "trigger": trigger}
    if limits is not None:
        payload["limits"] = limits
    return payload


def _deliver(text):
    return {"action": "deliver", "text": text}


def _last_user_message(messages) -> str:
    for message in reversed(messages or []):
        if message.get("role") == "user":
            return str(message.get("content") or "")
    return ""


def test_duplicate_deliver_steps_without_interval_are_rejected_with_repair():
    """RED on the base: a one-shot plan with two identical steps was accepted."""
    validation = planner.validate_plan(
        _plan(
            steps=[_deliver("ТИК-2"), _deliver("ТИК-2")],
            trigger={"kind": "at", "at": NOW + 600},
            limits={"max_runs": 1},
        ),
        allowed_tools=(), now=NOW)
    assert validation.plan is None
    assert validation.reason == planner.REASON_STEPS_AMBIGUOUS
    assert validation.repairable is True
    assert "steps[0]" in validation.detail
    assert "steps[1]" in validation.detail
    assert "interval" in validation.detail


def test_f1b_interval_plan_with_duplicate_deliver_steps_is_rejected():
    """Exact F1b shape: interval/max_runs existed, but the repeat was in steps."""
    validation = planner.validate_plan(
        _plan(
            steps=[_deliver("ТИК-307"), _deliver("ТИК-307")],
            trigger={"kind": "interval", "every": 60},
            limits={"max_runs": 2},
        ),
        allowed_tools=(), now=NOW)
    assert validation.plan is None
    assert validation.reason == planner.REASON_STEPS_AMBIGUOUS
    assert validation.repairable is True


def test_interval_repetition_with_single_deliver_and_max_runs_is_accepted():
    validation = planner.validate_plan(
        _plan(
            steps=[_deliver("ТИК-307")],
            trigger={"kind": "interval", "every": 60},
            limits={"max_runs": 2},
        ),
        allowed_tools=(), now=NOW)
    assert validation.ok, validation.detail
    assert validation.plan["trigger"]["kind"] == "interval"
    assert validation.plan["trigger"]["every"] == 60
    assert validation.plan["limits"]["max_runs"] == 2
    assert validation.plan["steps"] == [{"action": "deliver", "text": "ТИК-307"}]


def test_258308_delivery_shapes_keep_working():
    """Several parts of one answer and distinct sequential deliveries stay valid."""
    parts = planner.validate_plan(
        _plan(
            steps=[_deliver(["первый", "второй", "третий"])],
            trigger={"kind": "at", "at": NOW + 600},
            limits={"max_runs": 1},
        ),
        allowed_tools=(), now=NOW)
    assert parts.ok, parts.detail
    assert parts.plan["steps"][0]["text"] == ["первый", "второй", "третий"]

    distinct = planner.validate_plan(
        _plan(
            steps=[_deliver("первый"), _deliver("второй")],
            trigger={"kind": "at", "at": NOW + 600},
            limits={"max_runs": 1},
        ),
        allowed_tools=(), now=NOW)
    assert distinct.ok, distinct.detail
    assert [step["text"] for step in distinct.plan["steps"]] == [
        "первый", "второй"]


class _SequencedLLM:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls: list[list[dict]] = []

    async def generate(self, messages, **kwargs):
        self.calls.append([dict(message) for message in messages])
        item = self.answers.pop(0)
        return item


@pytest.mark.asyncio
async def test_duplicate_steps_use_existing_bounded_repair_contour():
    """The ambiguous plan is fed back through the existing D14 repair path."""
    order = SimpleNamespace(
        chat_id=CHAT, buyer_user_id=7, order_id="lp-plan-form-red",
        quote=None)
    llm = _SequencedLLM([
        json.dumps(_plan(
            steps=[_deliver("ТИК"), _deliver("ТИК")],
            trigger={"kind": "at", "at": NOW + 600},
            limits={"max_runs": 1})),
        json.dumps(_plan(
            steps=[_deliver("ТИК")],
            trigger={"kind": "interval", "every": 60},
            limits={"max_runs": 2})),
    ])
    outcome = await planner.compile_plan_outcome(
        llm=llm, order=order, text="Каждую минуту присылай ТИК, всего два раза",
        tools=None, now=NOW)
    assert outcome.ok, outcome.detail or outcome.reason
    assert outcome.attempts == 2
    assert outcome.repaired is True
    assert len(llm.calls) == 2
    repair_tail = _last_user_message(llm.calls[1])
    assert "не прошёл проверку плана" in repair_tail
    assert "идентичные deliver-шаги" in repair_tail
    assert outcome.plan["limits"]["max_runs"] == 2
    assert len(outcome.plan["steps"]) == 1
