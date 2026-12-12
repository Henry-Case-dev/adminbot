"""SHOP-AGENTIC-EXECUTION-01 r7 — deadline-provenance probe.

Pure call-level probe of the corrected materialization policy (no DB/network).
It records *why* the r6 equality classification is wrong and which accepted
counts survive a delayed materialization. Run from the worktree root:

    /scratch/oc-abvenv312/bin/python evidence/shop-task-root-fix-r7/probe_r7.py
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

from services import schedule_calendar
from services.shop_task_plan import (
    SCHEDULE_STALE,
    count_scheduled_runs,
    materialized_schedule_problem,
)

NOW = int(datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc).timestamp())


def _calendar_trigger() -> dict:
    return {"kind": "calendar", "freq": "daily", "tz": "UTC",
            "at": "12:00", "anchor_date": "2026-12-12",
            "misfire": "skip"}


def _slots(trigger: dict, count: int = 3) -> list[int]:
    slots: list[int] = []
    slot = schedule_calendar.first_occurrence(trigger, not_before=NOW)
    while slot is not None and len(slots) < count:
        slots.append(int(slot))
        slot = schedule_calendar.next_occurrence(trigger, int(slot))
    return slots


def main() -> int:
    explicit = {"kind": "interval", "every": 120,
                "until": NOW + 120 + 240, "misfire": "skip"}
    starts = NOW + 120
    first, second, third = _slots(_calendar_trigger())
    checks = {
        # r6 classified this as "derived" because until == the last slot.
        "explicit_until_equals_preview_last_slot": {
            "preview_reachable": count_scheduled_runs(
                explicit, starts_at=starts, now=NOW,
                until=explicit["until"], max_runs=3),
            "decision_after_delay": materialized_schedule_problem(
                explicit, {"max_runs": 3}, starts, now=starts + 1),
        },
        "count_only_interval_without_starts_at": {
            "decision_after_delay": materialized_schedule_problem(
                {"kind": "interval", "every": 120}, {"max_runs": 3}, None,
                now=NOW + 5000),
            "runtime_deliveries": count_scheduled_runs(
                {"kind": "interval", "every": 120}, starts_at=None,
                now=NOW + 5000, max_runs=3),
        },
        "calendar_explicit_until_short": {
            "decision": materialized_schedule_problem(
                dict(_calendar_trigger(), until=second), {"max_runs": 3},
                None, now=NOW),
        },
        "calendar_explicit_until_fits": {
            "decision": materialized_schedule_problem(
                dict(_calendar_trigger(), until=third), {"max_runs": 3},
                None, now=NOW),
        },
    }
    expected = {
        "explicit_until_equals_preview_last_slot": {
            "preview_reachable": 3, "decision_after_delay": SCHEDULE_STALE},
        "count_only_interval_without_starts_at": {
            "decision_after_delay": "", "runtime_deliveries": 3},
        "calendar_explicit_until_short": {"decision": SCHEDULE_STALE},
        "calendar_explicit_until_fits": {"decision": ""},
    }
    ok = checks == expected
    print(json.dumps({"ok": ok, "observed": checks,
                      "expected": expected}, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
