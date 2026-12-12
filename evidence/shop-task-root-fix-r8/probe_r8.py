"""SHOP-AGENTIC-EXECUTION-01 r8 — semantic event + shared-instant probe.

Pure call-level probe (no DB/network) for the three r7 NEEDS_FIXES items:

* a ``trigger.semantic`` meaning condition is accepted and judged by the
  injected model edge (not a literal substring);
* ``text_contains`` stays the explicit literal control;
* one captured instant keeps the reachability check and the persisted grid
  identical, so a wall-clock tick cannot drop the last accepted run.

Run from the worktree root:

    /scratch/oc-abvenv312/bin/python evidence/shop-task-root-fix-r8/probe_r8.py
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

from services import managed_directives as md
from services.shop_task_plan import (
    SCHEDULE_STALE,
    count_scheduled_runs,
    materialized_schedule_problem,
)

NOW = int(datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc).timestamp())


class FakeLLM:
    def __init__(self, answers):
        self.answers = list(answers)
        self.calls = 0

    async def generate_background(self, messages, *, purpose, deadline=None):
        self.calls += 1
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer


def _event(text: str) -> dict:
    return {"kind": "message", "kinds": ["message"], "chat_id": -100,
            "user_id": 7, "message_id": 11, "text": text,
            "event_key": "msg:-100:11:message"}


def main() -> int:
    semantic_trigger = {"kind": "event", "event": "message",
                        "semantic": "сообщение о погоде или прогулке"}
    clean, reason = md._validate_trigger(semantic_trigger)
    literal, literal_reason = md._validate_trigger(
        {"kind": "event", "event": "message", "text_contains": "прогул"})
    empty, empty_reason = md._validate_trigger(
        {"kind": "event", "event": "message", "semantic": "   "})

    llm = FakeLLM([json.dumps({"match": True}),
                   json.dumps({"match": False}),
                   RuntimeError("provider down")])
    true_match = asyncio.run(
        md.semantic_event_matches(llm, semantic_trigger,
                                  _event("льёт дождь, иду в парк")))
    false_match = asyncio.run(
        md.semantic_event_matches(llm, semantic_trigger,
                                  _event("поставь чайник")))
    error_match = asyncio.run(
        md.semantic_event_matches(llm, semantic_trigger, _event("дождь")))

    # one captured instant -> the same reachable grid at check and creation.
    shared = {"kind": "interval", "every": 120, "until": NOW + 360,
              "misfire": "skip"}
    later = {**shared}
    checks = {
        "semantic_trigger": {
            "clean_has_semantic": bool(clean and clean.get("semantic")),
            "reason": reason,
        },
        "literal_control": {
            "clean_text_contains": bool(literal
                                        and literal.get("text_contains")),
            "has_semantic": bool(literal and literal.get("semantic")),
            "reason": literal_reason,
        },
        "empty_semantic_rejected": {
            "clean": empty,
            "reason": empty_reason,
        },
        "semantic_meaning": {
            "relevant_without_literal_word": true_match,
            "unrelated": false_match,
            "provider_error": error_match,
            "model_calls": llm.calls,
        },
        "shared_instant_grid": {
            "reachable_at_$NOW": count_scheduled_runs(
                shared, starts_at=None, now=NOW, until=shared["until"],
                max_runs=3),
            "reachable_at_$NOW+121": count_scheduled_runs(
                later, starts_at=None, now=NOW + 121,
                until=later["until"], max_runs=3),
            "check_at_$NOW": materialized_schedule_problem(
                shared, {"max_runs": 3}, None, now=NOW),
            "check_at_$NOW+121": materialized_schedule_problem(
                later, {"max_runs": 3}, None, now=NOW + 121),
        },
    }
    expected = {
        "semantic_trigger": {
            "clean_has_semantic": True,
            "reason": "",
        },
        "literal_control": {
            "clean_text_contains": True,
            "has_semantic": False,
            "reason": "",
        },
        "empty_semantic_rejected": {
            "clean": None,
            "reason": md.REASON_DIRECTIVE_INVALID,
        },
        "semantic_meaning": {
            "relevant_without_literal_word": True,
            "unrelated": False,
            "provider_error": False,
            "model_calls": 3,
        },
        "shared_instant_grid": {
            "reachable_at_$NOW": 3,
            "reachable_at_$NOW+121": 1,
            "check_at_$NOW": "",
            "check_at_$NOW+121": SCHEDULE_STALE,
        },
    }
    ok = checks == expected
    print(json.dumps({"ok": ok, "observed": checks, "expected": expected},
                     ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
