"""Behavioral RED/GREEN probe for R4-F1 (event author) and R4-F3 (volume).

Run against a candidate's ``services/shop_task_plan.py``. Prints one JSON line
per check; the same script is used to prove the defect on the pristine r4
candidate (RED) and the corrected candidate (GREEN).
"""
from __future__ import annotations

import json
import sys

from services.shop_task_plan import validate_plan

NOW = 1797081317


def _run(plan, **kw):
    return validate_plan(json.dumps(plan), allowed_tools=set(), now=NOW,
                         timezone="Europe/Moscow", **kw)


def main() -> int:
    checks = {}

    # F3: natural 3-run plan whose model ``until`` only allows 2 runs.
    f3 = {
        "steps": [{"action": "deliver", "text": "размяться"}],
        "trigger": {"kind": "interval", "every": 120, "until": 1797081564,
                    "misfire": "skip"},
        "limits": {"max_runs": 3},
        "starts_at": 1797081444,
        "targets": {},
    }
    v = _run(f3)
    checks["f3_incoherent_rejected"] = {
        "plan_is_none": v.plan is None,
        "reason": v.reason,
        "repairable": v.repairable,
    }

    # F1: buyer-only event task must carry the author filter.
    f1 = {
        "steps": [{"action": "deliver", "text": "совет"}],
        "trigger": {"kind": "event", "event": "message", "author": "buyer"},
        "expires_at": NOW + 600,
        "targets": {"addressed_user_id": 7001},
    }
    v = _run(f1, author_user_id=7001)
    trigger = (v.plan or {}).get("trigger") or {}
    checks["f1_author_resolved"] = {
        "plan_ok": v.plan is not None,
        "trigger_user_id": trigger.get("user_id"),
        "author_key_removed": "author" not in trigger,
        "addressee": ((v.plan or {}).get("targets") or {}).get(
            "addressed_user_id"),
    }

    print(json.dumps(checks, ensure_ascii=False, sort_keys=True))
    # GREEN expectations:
    ok = (
        checks["f3_incoherent_rejected"]["plan_is_none"]
        and checks["f3_incoherent_rejected"]["reason"]
            == "schedule_inconsistent"
        and checks["f1_author_resolved"]["plan_ok"]
        and checks["f1_author_resolved"]["trigger_user_id"] == 7001
        and checks["f1_author_resolved"]["author_key_removed"]
        and checks["f1_author_resolved"]["addressee"] == 7001
    )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
