"""SHOP-AGENTIC-EXECUTION-01 r5 — root fixes for R4-F1 and R4-F3.

Two confirmed product defects from the independent r4 execution on candidate
``1fd2908``:

* **R4-F1** — a natural "react only to my own messages" event task lost the
  event-author filter: the frozen trigger was ``event=message`` with no
  ``user_id``, so a foreign author triggered it. ``trigger.user_id`` is the
  *author* filter and is independent from ``targets.addressed_user_id`` (the
  delivery recipient); the two must never be conflated.
* **R4-F3** — a natural "3 times at 2-minute intervals" plan froze
  ``until = first_due + 120`` together with ``max_runs = 3``. The preview
  promised 3 runs but the directive completed after 2 (``until`` truncated the
  schedule). The plan must be internally consistent: ``max_runs`` must fit
  inside the trigger's own ``until``, and the human preview must show the
  volume the schedule will actually execute.

These tests exercise the planner contract (author resolution + formal schedule
consistency) and the effect preview's effective-count rendering. The runtime
completion semantics themselves are unchanged and already covered by
``test_interval_term_2026_12_04`` (a coherent 3-run schedule delivers 3; an
explicit earlier ``until`` legitimately stops early and is not a shortfall).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

from services import schedule_calendar
from services.shop_task_plan import (
    REASON_SCHEDULE_INCONSISTENT,
    count_scheduled_runs,
    validate_plan,
)
from services.shop_task_effect import preview as task_preview

NOW = 1_797_081_317
CHAT = -1001234567890
BUYER = 7001
OTHER = 7002


def _plan(**overrides):
    base = {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": 120, "misfire": "skip"},
        "limits": {"max_runs": 3},
        "starts_at": NOW + 127,
        "targets": {},
    }
    base.update(overrides)
    return base


def _validate(plan, **kwargs):
    return validate_plan(
        json.dumps(plan), allowed_tools=set(), now=NOW,
        timezone="Europe/Moscow", **kwargs)


# ── F1: event author filter vs delivery recipient ─────────────────────────


def test_event_author_buyer_resolves_to_buyer_id():
    plan = {
        "steps": [{"action": "deliver", "text": "совет"}],
        "trigger": {"kind": "event", "event": "message", "author": "buyer"},
        "expires_at": NOW + 600,
        "targets": {},
    }
    validated = _validate(plan, author_user_id=BUYER)
    assert validated.ok, validated.detail
    assert validated.plan["trigger"]["user_id"] == BUYER
    assert "author" not in validated.plan["trigger"]


def test_event_author_all_clears_author_filter():
    plan = {
        "steps": [{"action": "deliver", "text": "совет"}],
        "trigger": {"kind": "event", "event": "message", "author": "all"},
        "expires_at": NOW + 600,
        "targets": {},
    }
    validated = _validate(plan, author_user_id=BUYER)
    assert validated.ok, validated.detail
    assert "user_id" not in validated.plan["trigger"]


def test_event_author_without_buyer_is_repairable_not_guessed():
    plan = {
        "steps": [{"action": "deliver", "text": "совет"}],
        "trigger": {"kind": "event", "event": "message", "author": "buyer"},
        "expires_at": NOW + 600,
        "targets": {},
    }
    validated = _validate(plan)          # no trusted buyer id in context
    assert validated.plan is None and validated.repairable
    assert validated.reason == "trigger_invalid"


def test_event_author_is_independent_from_addressee():
    plan = {
        "steps": [{"action": "deliver", "text": "совет"}],
        "trigger": {"kind": "event", "event": "message", "author": "buyer"},
        "expires_at": NOW + 600,
        # The result is delivered to a *different* participant.
        "targets": {"addressed_user_id": OTHER},
    }
    validated = _validate(plan, author_user_id=BUYER)
    assert validated.ok, validated.detail
    assert validated.plan["trigger"]["user_id"] == BUYER
    assert validated.plan["targets"]["addressed_user_id"] == OTHER


def test_omitted_author_means_all_authors():
    plan = {
        "steps": [{"action": "deliver", "text": "совет"}],
        "trigger": {"kind": "event", "event": "message"},
        "expires_at": NOW + 600,
        "targets": {},
    }
    validated = _validate(plan, author_user_id=BUYER)
    assert validated.ok, validated.detail
    assert "user_id" not in validated.plan["trigger"]


def test_direct_event_user_id_is_preserved():
    plan = {
        "steps": [{"action": "deliver", "text": "совет"}],
        "trigger": {"kind": "event", "event": "message", "user_id": OTHER},
        "expires_at": NOW + 600,
        "targets": {},
    }
    validated = _validate(plan, author_user_id=BUYER)
    assert validated.ok, validated.detail
    assert validated.plan["trigger"]["user_id"] == OTHER


# ── F3: formal schedule volume consistency ────────────────────────────────


def test_truncating_until_with_max_runs_is_rejected():
    """R4-F3 exact shape: until = first_due + 120 allows only 2 of 3 runs."""
    plan = _plan(
        trigger={"kind": "interval", "every": 120, "until": NOW + 247,
                 "misfire": "skip"})
    validated = _validate(plan)
    assert validated.plan is None
    assert validated.repairable
    assert validated.reason == REASON_SCHEDULE_INCONSISTENT
    # The repair names the exact contradiction (no text-only hiding).
    assert "max_runs=3" in validated.detail and "2" in validated.detail


def test_count_request_without_until_is_accepted():
    validated = _validate(_plan())
    assert validated.ok, validated.detail
    assert validated.plan["limits"]["max_runs"] == 3
    assert validated.plan["trigger"].get("until") is None


def test_consistent_until_covering_all_runs_is_accepted():
    plan = _plan(
        trigger={"kind": "interval", "every": 120, "until": NOW + 367,
                 "misfire": "skip"})
    validated = _validate(plan)
    assert validated.ok, validated.detail
    assert validated.plan["limits"]["max_runs"] == 3


def test_earlier_until_with_fitting_max_runs_is_accepted():
    """Legitimate earlier deadline: the user asked for fewer runs before it."""
    plan = _plan(
        trigger={"kind": "interval", "every": 120, "until": NOW + 247,
                 "misfire": "skip"},
        limits={"max_runs": 2})
    validated = _validate(plan)
    assert validated.ok, validated.detail
    assert validated.plan["limits"]["max_runs"] == 2
    assert validated.plan["trigger"]["until"] == NOW + 247


def test_count_scheduled_runs_matches_runtime_grid():
    trigger = {"kind": "interval", "every": 120, "misfire": "skip"}
    starts = NOW + 127
    assert count_scheduled_runs(
        trigger, starts_at=starts, now=NOW, max_runs=3) == 3
    assert count_scheduled_runs(
        trigger, starts_at=starts, now=NOW, until=starts + 120,
        max_runs=3) == 2
    assert count_scheduled_runs(
        trigger, starts_at=starts, now=NOW, until=starts + 240,
        max_runs=3) == 3


# ── F3: effect preview renders the effective count ────────────────────────


def _order(text="напоминание", duration=0):
    quote = SimpleNamespace(duration_seconds=duration, actual_price_xtr=0,
                            frozen_at=NOW, terms={})
    return SimpleNamespace(chat_id=CHAT, buyer_user_id=BUYER, order_id="o",
                           quote=quote, target={"text": text})


def test_effect_preview_shows_effective_count_on_truncation():
    starts = int(datetime.now(timezone.utc).timestamp()) + 120
    plan = {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": 120,
                    "until": starts + 120, "misfire": "skip"},
        "limits": {"max_runs": 3},
        "starts_at": starts,
        "targets": {},
        "preview": {"end": "после третьего напоминания"},
    }
    view = task_preview(_order(), plan)
    # The schedule only fits two runs before its own until; the preview must
    # not repeat the unachievable "third" promise.
    assert view["estimate"].startswith("раз в 2 минуты, ожидаемо 2 запусков")
    assert "2" in view["end_condition"]
    assert "третьего" not in view["end_condition"]


def test_effect_preview_shows_requested_count_for_coherent_plan():
    starts = int(datetime.now(timezone.utc).timestamp()) + 120
    plan = {
        "steps": [{"action": "deliver", "text": "напоминание"}],
        "trigger": {"kind": "interval", "every": 120, "misfire": "skip"},
        "limits": {"max_runs": 3},
        "starts_at": starts,
        "targets": {},
        "preview": {"end": "после третьего напоминания"},
    }
    view = task_preview(_order(), plan)
    assert view["estimate"].startswith("раз в 2 минуты, ожидаемо 3 запусков")
    assert view["end_condition"] == "после третьего напоминания"


def test_schedule_calendar_estimate_still_presentation_only():
    """Sanity: the shared calendar module still labels a bounded plan."""
    trigger = {"kind": "interval", "every": 120, "misfire": "skip"}
    estimate = schedule_calendar.estimate_runs(
        trigger, starts_at=NOW + 127, expires_at=None, max_runs=3)
    assert estimate["count"] == 3
