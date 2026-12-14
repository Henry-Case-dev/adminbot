"""OWNER-LIMITS-REMOVAL-01 behaviour probe (base RED / candidate GREEN).

Run from a worktree root:  python evidence/limits-removal-74fc/probe_limits.py

Four observable properties:
1. adaptive chain: 30 distinct useful tool calls reach `finish` (not a
   step-count stop);
2. L1 output: a model with max_output=32000 gets exactly 32000 (no local
   ceiling/reserve);
3. history segments: LLM_TOTAL_BUDGET is a per-request limit, not a total
   deadline for the whole segmented analysis;
4. free interval task without a user repeat count is a durable indefinite
   obligation with no max_runs.
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile

ROOT = os.getcwd()
sys.path.insert(0, ROOT)

from services import direct_execution as dx  # noqa: E402
from services import direct_l1 as l1  # noqa: E402


class _OrchLLM:
    def __init__(self, useful_calls: int):
        self.useful_calls = int(useful_calls)
        self.calls = 0

    async def generate(self, messages, **kwargs):
        self.calls += 1
        if self.calls > self.useful_calls:
            return json.dumps({"action": "finish", "reason": "done"})
        return json.dumps({
            "action": "call_tool", "tool": "execute_web_search",
            "arguments": {"query": "distinct-%d" % self.calls},
            "reason": "new material"})


class _Router:
    def __init__(self):
        self.dispatched = []

    async def dispatch(self, name, arguments, ctx):
        self.dispatched.append((name, dict(arguments or {})))
        return "fresh material %d" % len(self.dispatched)


async def probe_adaptive_chain():
    router = _Router()
    llm = _OrchLLM(30)
    plan = type("P", (), {"execution_mode": "adaptive_tool_chain"})()
    result = await dx.run_adaptive_chain(
        llm=llm, router=router, ctx=None, plan=plan, query="q",
        tool_schemas=[{"function": {"name": "execute_web_search",
                                    "description": "d"}}],
        chat_id=1, correlation_id="probe-limits")
    return {
        "dispatched": len(router.dispatched),
        "orchestrator_calls": llm.calls,
        "reason": result.chain_meta.get("reason"),
        "max_steps": result.chain_meta.get("max_steps"),
        "pass": (len(router.dispatched) == 30
                 and result.chain_meta.get("reason") == "finish"),
    }


def probe_l1_output():
    class Cap:
        supports_reasoning = True
        max_output = 32000

    budget, reserve, source = l1.l1_plan_output_budget(Cap())
    return {
        "budget": budget,
        "reserve": reserve,
        "source": source,
        "pass": budget == 32000 and reserve == 0,
    }


async def probe_history():
    from config.settings import settings
    from tests.test_history_segments import (
        CHAT_ID, SegmentLLM, _coverage, _make_db, _make_turn, _service)

    db = await _make_db(120)
    llm = SegmentLLM(delay=0.4)
    service = _service(db, llm)
    ctx, raw = await _make_turn(db, 120)
    old_budget = settings.LLM_TOTAL_BUDGET
    object.__setattr__(settings, "LLM_TOTAL_BUDGET", 0.1)
    try:
        block = await service.collect_history_segments(
            ctx, raw, slot_chars=4000, chat_id=CHAT_ID)
    finally:
        object.__setattr__(settings, "LLM_TOTAL_BUDGET", old_budget)
        await db.close()
    fields = _coverage(block)[0] if block else {}
    return {
        "complete": fields.get("complete"),
        "processed": fields.get("processed"),
        "reason": fields.get("reason"),
        "llm_calls": len(llm.calls),
        "pass": fields.get("complete") == "1"
        and fields.get("processed") == "120",
    }


async def probe_free_indefinite():
    from services import free_tasks
    from services import managed_directives as md
    from services.database import DatabaseService
    from tests.test_free_task_cancel_interval import (
        CHAT, NOW, Message, Sender, _setup, _snapshot)

    plan = l1.normalize_l1_plan({
        "action": "reply", "request_kind": "ordinary", "source": "llm",
        "free_task": {"needed": True, "kind": "reminder", "text": "x",
                      "every_seconds": 120}})
    task = getattr(plan, "free_task", None) if plan is not None else None
    if task is None:
        return {"free_task": None, "pass": False}

    with tempfile.TemporaryDirectory() as tmp:
        db = DatabaseService(os.path.join(tmp, "free.db"))
        await db.initialize()
        sender = Sender()
        _setup(db, sender)
        try:
            result = await free_tasks.submit_plan(
                plan, Message("каждые 2 минуты"), chat_id=CHAT,
                snapshot=_snapshot(), now=NOW)
            directive_id = result.get(free_tasks.DIRECTIVE_ID)
            stored = (await md.get_directive(db, directive_id)
                      if directive_id else None)
            return {
                "free_task": bool(task),
                "handled": bool(result.get(free_tasks.HANDLED)),
                "deferred": bool(result.get(free_tasks.DEFERRED)),
                "indefinite": bool(getattr(stored, "indefinite", False)),
                "max_runs": (stored.limits.get("max_runs")
                             if stored is not None else "missing"),
                "pass": (bool(result.get(free_tasks.HANDLED))
                         and bool(result.get(free_tasks.DEFERRED))
                         and stored is not None
                         and bool(stored.indefinite)
                         and "max_runs" not in stored.limits),
            }
        finally:
            free_tasks.reset()
            await db.close()


async def main():
    probes = {
        "adaptive_chain_30_distinct_steps": await probe_adaptive_chain(),
        "l1_output_real_model_max": probe_l1_output(),
        "history_no_request_budget_as_task_deadline": await probe_history(),
        "free_interval_indefinite": await probe_free_indefinite(),
    }
    ok = all(item["pass"] for item in probes.values())
    print(json.dumps(probes, ensure_ascii=False, indent=2))
    print("PROBE_PASS" if ok else "PROBE_FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
