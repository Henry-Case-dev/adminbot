"""SHOP-SCHEDULE-CALENDAR-01 — pure calendar/schedule math.

This module is a *library*, not a second scheduler: ``services.managed_directives``
owns the durable directive row, the lease and the runner; this module only
answers "when is the next occurrence" and "what did the misfire policy say"
for the trigger blob already stored in ``action_directives.trigger_json``.

Contract (``plans/owner_inputs/2026-12-04-action-runtime-capability-acceptance.md``
§7/§8/§9, design §5):

* calendar recurrence is anchored to a local wall clock in the chat's IANA
  timezone and computed directly per ``freq`` (no day-by-day scanning, hence
  no invented iteration cap). A calendar month is not 30 days; Feb 29 clamps
  to Feb 28; a DST gap resolves to the first valid instant after the gap and
  an ambiguous wall time to ``fold=0`` (both via ``chat_clock``);
* interval schedules keep a durable grid anchored to ``starts_at`` or the
  directive's ``created_at``, so a restart or pause/resume never shifts a
  permanent schedule; optional ``weekdays`` (and their timezone) constrain the
  grid to local weekdays ("каждые два часа по будням");
* a missed occurrence is defined structurally — the *following* scheduled
  slot has already arrived — and the per-plan policy is one of
  ``run_late | merge | skip | catch_up``;
* ``estimate_runs`` is presentation only: it never caps or blocks anything.
"""
from __future__ import annotations

import calendar as _calendar
import dataclasses
import datetime
import logging
import zoneinfo
from typing import Any, Mapping

from services import chat_clock

logger = logging.getLogger(__name__)

# ── calendar recurrence ───────────────────────────────────────────────────
FREQ_DAILY = "daily"
FREQ_WEEKLY = "weekly"
FREQ_MONTHLY = "monthly"
FREQ_YEARLY = "yearly"
FREQS = frozenset({FREQ_DAILY, FREQ_WEEKLY, FREQ_MONTHLY, FREQ_YEARLY})
#: ``weekday`` follows Python ``date.weekday()``: 0 = Monday … 6 = Sunday.
WEEKDAY_NAMES = ("понедельник", "вторник", "среда", "четверг", "пятница",
                 "суббота", "воскресенье")

# ── misfire policies (§9) ────────────────────────────────────────────────
MISFIRE_RUN_LATE = "run_late"
MISFIRE_MERGE = "merge"
MISFIRE_SKIP = "skip"
MISFIRE_CATCH_UP = "catch_up"
MISFIRE_MODES = frozenset({
    MISFIRE_RUN_LATE, MISFIRE_MERGE, MISFIRE_SKIP, MISFIRE_CATCH_UP})
#: Per-plan default, never one hard rule for every task (§9).
DEFAULT_MISFIRE = {
    "at": MISFIRE_RUN_LATE,          # important one-off result
    "interval": MISFIRE_MERGE,       # hourly feeds: one message, not twenty
    "calendar": MISFIRE_SKIP,        # alarms: no late-morning alarm at night
}

#: Relevance bound for the ``skip`` policy (SCHED-R1-01). A skipped slot may
#: still run inside this window, but never later: the canonical §9 example is
#: a morning alarm that must not be published at night. One hour is short
#: relative to a daily occurrence, keeps the alarm in the morning, and for
#: short intervals the window is further capped by the occurrence period
#: (``min(period, 1h)``), so a 10-minute feed never gets a one-hour grace.
#: ``at`` keeps its own plan ``expires_at`` as the relevance bound.
SKIP_LATE_GRACE_SECONDS = 3600

# ── validation helpers ───────────────────────────────────────────────────
def valid_timezone(name) -> bool:
    text = str(name or "").strip()
    if not text:
        return False
    try:
        zoneinfo.ZoneInfo(text)
    except (zoneinfo.ZoneInfoNotFoundError, ValueError, FileNotFoundError,
            KeyError, OSError):
        return False
    return True


def parse_time_of_day(value) -> tuple[int, int] | None:
    """``"HH:MM"``/``"H:MM"`` → ``(hour, minute)``; anything else is invalid."""
    text = str(value or "").strip()
    if not text or ":" not in text:
        return None
    hour_text, _, minute_text = text.partition(":")
    if not hour_text.isdigit() or not minute_text.isdigit():
        return None
    if len(minute_text) != 2:
        return None
    hour, minute = int(hour_text), int(minute_text)
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return hour, minute


def parse_anchor_date(value) -> datetime.date | None:
    if isinstance(value, datetime.datetime):
        return value.date()
    if isinstance(value, datetime.date):
        return value
    text = str(value or "").strip()
    if not text:
        return None
    try:
        parsed = datetime.date.fromisoformat(text)
    except ValueError:
        return None
    return parsed


def normalize_weekdays(value) -> list[int] | None:
    """Unique sorted ``0..6`` weekdays, or ``None`` when malformed/empty."""
    if value is None:
        return None
    if isinstance(value, (str, bytes)) or not isinstance(
            value, (list, tuple, set, frozenset)):
        return None
    days: set[int] = set()
    for item in value:
        if isinstance(item, bool):
            return None
        try:
            day = int(item)
        except (TypeError, ValueError):
            return None
        if day < 0 or day > 6:
            return None
        days.add(day)
    if not days:
        return None
    return sorted(days)


def validate_calendar_trigger(trigger) -> tuple[dict | None, str]:
    """Strict, normalized calendar trigger (same strictness as at/interval).

    ``tz`` is mandatory: the planner may never choose a zone; it injects the
    resolved chat zone (``chat_clock.resolve_chat_timezone``).
    """
    if not isinstance(trigger, Mapping):
        return None, "calendar_trigger"
    clean: dict[str, Any] = {"kind": "calendar"}
    freq = str(trigger.get("freq") or "").strip().lower()
    if freq not in FREQS:
        return None, "calendar_freq"
    clean["freq"] = freq
    tz = str(trigger.get("tz") or "").strip()
    if not valid_timezone(tz):
        return None, "calendar_tz"
    clean["tz"] = tz
    at = parse_time_of_day(trigger.get("at"))
    if at is None:
        return None, "calendar_at"
    clean["at"] = "%02d:%02d" % at
    anchor = parse_anchor_date(trigger.get("anchor_date"))
    if anchor is None:
        return None, "calendar_anchor_date"
    clean["anchor_date"] = anchor.isoformat()
    if freq == FREQ_WEEKLY:
        try:
            weekday = int(trigger.get("weekday"))
        except (TypeError, ValueError):
            return None, "calendar_weekday"
        if isinstance(trigger.get("weekday"), bool) or not 0 <= weekday <= 6:
            return None, "calendar_weekday"
        clean["weekday"] = weekday
    if freq == FREQ_MONTHLY:
        try:
            monthday = int(trigger.get("monthday"))
        except (TypeError, ValueError):
            return None, "calendar_monthday"
        if isinstance(trigger.get("monthday"), bool) \
                or not 1 <= monthday <= 31:
            return None, "calendar_monthday"
        clean["monthday"] = monthday
    if trigger.get("until") is not None:
        try:
            until = int(trigger.get("until"))
        except (TypeError, ValueError):
            return None, "calendar_until"
        if isinstance(trigger.get("until"), bool):
            return None, "calendar_until"
        clean["until"] = until
    if trigger.get("misfire") is not None:
        misfire = str(trigger.get("misfire") or "").strip().lower()
        if misfire not in MISFIRE_MODES:
            return None, "calendar_misfire"
        clean["misfire"] = misfire
    return clean, ""


# ── zone / wall-clock primitives ─────────────────────────────────────────
def _zone_name(trigger: Mapping) -> str:
    return str(trigger.get("tz") or "UTC")


def _local_date(epoch: int, zone: str) -> datetime.date:
    return datetime.datetime.fromtimestamp(
        int(epoch), tz=zoneinfo.ZoneInfo(zone)).date()


def _wall_epoch(zone: str, day: datetime.date, hour: int,
                minute: int) -> int:
    """Local wall clock → exact UTC epoch via the canonical chat clock."""
    instant = chat_clock.local_wall_to_utc(
        zone, day=day, hour=int(hour), minute=int(minute))
    return int(instant.utc.timestamp())


def _local_midnight(day: datetime.date, zone: str) -> int:
    return _wall_epoch(zone, day, 0, 0)


def _hour_minute(trigger: Mapping) -> tuple[int, int]:
    parsed = parse_time_of_day(trigger.get("at")) or (0, 0)
    return parsed


def _anchor(trigger: Mapping) -> datetime.date | None:
    return parse_anchor_date(trigger.get("anchor_date"))


def _until(trigger: Mapping) -> int | None:
    value = trigger.get("until")
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ── calendar occurrences ─────────────────────────────────────────────────
def next_occurrence(trigger: Mapping, after_epoch: int) -> int | None:
    """First calendar occurrence strictly after ``after_epoch``.

    ``None`` means the schedule has no further occurrence (unknown/invalid
    trigger, or the next slot is beyond ``until``). The computation is direct
    per frequency, then advanced at most once to guarantee strict progress.
    """
    clean, reason = validate_calendar_trigger(trigger)
    if clean is None:
        logger.warning("[schedule-calendar] invalid trigger | reason=%s",
                       reason)
        return None
    after = int(after_epoch)
    zone = _zone_name(clean)
    hour, minute = _hour_minute(clean)
    anchor = _anchor(clean)
    assert anchor is not None  # validated
    freq = clean["freq"]
    until = _until(clean)

    def _accept(stamp: int) -> int | None:
        if stamp <= after:
            return None
        if until is not None and stamp > until:
            return None
        return stamp

    if freq == FREQ_DAILY:
        day = max(anchor, _local_date(after, zone))
        stamp = _wall_epoch(zone, day, hour, minute)
        if stamp <= after:
            day = day + datetime.timedelta(days=1)
            stamp = _wall_epoch(zone, day, hour, minute)
        return _accept(stamp)

    if freq == FREQ_WEEKLY:
        weekday = int(clean["weekday"])
        start_day = max(anchor, _local_date(after, zone))
        delta = (weekday - start_day.weekday()) % 7
        day = start_day + datetime.timedelta(days=delta)
        stamp = _wall_epoch(zone, day, hour, minute)
        if stamp <= after:
            day = day + datetime.timedelta(days=7)
            stamp = _wall_epoch(zone, day, hour, minute)
        return _accept(stamp)

    if freq == FREQ_MONTHLY:
        monthday = int(clean["monthday"])
        after_day = _local_date(after, zone)
        index = max(anchor.year * 12 + anchor.month - 1,
                    after_day.year * 12 + after_day.month - 1)
        for _ in range(2):
            year, month_index = divmod(index, 12)
            month = month_index + 1
            day = min(monthday, _calendar.monthrange(year, month)[1])
            candidate = datetime.date(year, month, day)
            stamp = _wall_epoch(zone, candidate, hour, minute)
            if candidate >= anchor and stamp > after:
                return _accept(stamp)
            index += 1
        return None

    # yearly: month/day come from the anchor date (Feb 29 clamps in non-leap).
    after_day = _local_date(after, zone)
    year = max(anchor.year, after_day.year)
    for _ in range(2):
        day = datetime.date(
            year, anchor.month,
            min(anchor.day, _calendar.monthrange(year, anchor.month)[1]))
        stamp = _wall_epoch(zone, day, hour, minute)
        if stamp > after:
            return _accept(stamp)
        year += 1
    return None


def first_occurrence(trigger: Mapping, *, not_before: int) -> int | None:
    """First calendar occurrence at or after ``not_before``."""
    return next_occurrence(trigger, int(not_before) - 1)


# ── interval grid (durable, anchored) ────────────────────────────────────
def _interval_every(trigger: Mapping) -> int:
    return max(1, int(trigger.get("every") or 1))


def _interval_anchor(trigger: Mapping, anchor: int | None) -> int:
    if anchor is not None:
        return int(anchor)
    value = trigger.get("anchor")
    if value is not None:
        try:
            return int(value)
        except (TypeError, ValueError):
            pass
    return 0


def _weekdays(trigger: Mapping) -> list[int] | None:
    raw = trigger.get("weekdays")
    if raw is None:
        return None
    if isinstance(raw, tuple):
        raw = list(raw)
    return normalize_weekdays(raw)


def _align_interval(trigger: Mapping, slot: int, *, anchor: int
                    ) -> int | None:
    """First grid slot >= ``slot`` whose local weekday is allowed."""
    weekdays = _weekdays(trigger)
    if not weekdays:
        return slot
    zone = _zone_name(trigger)
    every = _interval_every(trigger)
    until = _until(trigger)

    def _ok(stamp: int) -> bool:
        return until is None or stamp <= until

    if _local_date(slot, zone).weekday() in weekdays:
        return slot if _ok(slot) else None

    if every <= 86400:
        # One grid slot exists in every local day; check the next 8 days.
        day0 = _local_date(slot, zone)
        for offset in range(1, 9):
            day = day0 + datetime.timedelta(days=offset)
            if day.weekday() not in weekdays:
                continue
            base = max(int(slot), _local_midnight(day, zone))
            steps = (base - anchor + every - 1) // every
            candidate = anchor + steps * every
            if candidate < base:
                candidate += every
            if _local_date(candidate, zone) != day:
                continue
            if _ok(candidate):
                return candidate
            return None
        return None

    # Longer periods: inspect the next 14 grid slots (two full weekday cycles).
    candidate = slot
    for _ in range(15):
        if _local_date(candidate, zone).weekday() in weekdays:
            return candidate if _ok(candidate) else None
        candidate += every
        if not _ok(candidate):
            return None
    return None


def first_interval_slot(trigger: Mapping, *, not_before: int,
                        anchor: int | None) -> int | None:
    """First allowed interval grid slot at or after ``not_before``."""
    every = _interval_every(trigger)
    base_anchor = _interval_anchor(trigger, anchor)
    start = int(not_before)
    if start <= base_anchor:
        slot = base_anchor
    else:
        steps = (start - base_anchor + every - 1) // every
        slot = base_anchor + steps * every
        if slot < start:
            slot += every
    slot = _align_interval(trigger, slot, anchor=base_anchor)
    until = _until(trigger)
    if slot is not None and until is not None and int(slot) > until:
        return None
    return slot


def next_interval_slot(trigger: Mapping, *, after: int,
                       anchor: int | None) -> int | None:
    return first_interval_slot(trigger, not_before=int(after) + 1,
                               anchor=anchor)


def initial_interval_slot(trigger: Mapping, *, starts_at: int | None,
                          now: int, created_at: int | None = None,
                          frozen: bool = False) -> int | None:
    """Find the first runnable grid slot, retaining a not-yet-missed start.

    A frozen explicit start remains due until the following grid occurrence
    makes it missed. A plan without ``starts_at`` is anchored at creation and
    begins strictly after that instant, as before.
    """
    if starts_at is None:
        anchor = int(created_at) if created_at is not None else int(now)
        return first_interval_slot(trigger, not_before=int(now) + 1,
                                   anchor=anchor)
    anchor = int(starts_at)
    until = _until(trigger)
    if not frozen or until is None:
        return first_interval_slot(trigger, not_before=max(anchor, now + 1),
                                   anchor=anchor)
    first = first_interval_slot(trigger, not_before=anchor, anchor=anchor)
    if first is None or first > int(now):
        return first
    if int(now) > until:
        return None
    missed = is_missed(trigger, now=now, next_due_at=first, anchor=anchor)
    policy = misfire_policy(trigger)
    stale_skip = (policy == MISFIRE_SKIP
                  and is_beyond_grace(trigger, now=int(now),
                                      scheduled_at=int(first)))
    if not missed and not stale_skip:
        return first
    return first_interval_slot(trigger, not_before=int(now),
                               anchor=anchor)


# ── misfire policy ───────────────────────────────────────────────────────
def misfire_policy(trigger: Mapping) -> str:
    value = str(trigger.get("misfire") or "").strip().lower()
    if value in MISFIRE_MODES:
        return value
    kind = str(trigger.get("kind") or "")
    return DEFAULT_MISFIRE.get(kind, MISFIRE_RUN_LATE)


def next_slot_after(trigger: Mapping, slot: int, *, anchor: int | None
                    ) -> int | None:
    """The scheduled slot that follows ``slot`` (the missed-run boundary)."""
    kind = str(trigger.get("kind") or "")
    if kind == "interval":
        return next_interval_slot(trigger, after=int(slot), anchor=anchor)
    if kind == "calendar":
        return next_occurrence(trigger, int(slot))
    return None


def is_missed(trigger: Mapping, *, now: int, next_due_at: int,
              anchor: int | None = None) -> bool:
    """An occurrence is missed when the following scheduled slot has arrived."""
    following = next_slot_after(trigger, int(next_due_at), anchor=anchor)
    return following is not None and int(now) >= int(following)


def schedule_period_seconds(trigger: Mapping) -> int | None:
    """Nominal period of one occurrence (lower bound for monthly/yearly)."""
    kind = str(trigger.get("kind") or "")
    if kind == "interval":
        return _interval_every(trigger)
    if kind == "calendar":
        freq = str(trigger.get("freq") or "")
        if freq == FREQ_DAILY:
            return 86400
        if freq == FREQ_WEEKLY:
            return 7 * 86400
        if freq == FREQ_MONTHLY:
            return 28 * 86400
        if freq == FREQ_YEARLY:
            return 365 * 86400
    return None


def lateness_grace_seconds(trigger: Mapping) -> int | None:
    """Bounded same-day relevance window for ``skip`` (never for ``at``).

    ``min(period, SKIP_LATE_GRACE_SECONDS)``: a daily/weekly/monthly/yearly
    alarm gets one hour; a short interval gets at most its own period. This
    is a relevance rule, not a run cap: merge/run_late/catch_up keep their
    own contract-defined missed-slot behaviour.
    """
    period = schedule_period_seconds(trigger)
    if period is None:
        return None
    return max(1, min(int(period), SKIP_LATE_GRACE_SECONDS))


def lateness_seconds(*, now: int, scheduled_at: int) -> int:
    return max(0, int(now) - int(scheduled_at))


def is_beyond_grace(trigger: Mapping, *, now: int,
                    scheduled_at: int) -> bool:
    """True when a slot is older than the bounded ``skip`` grace window."""
    grace = lateness_grace_seconds(trigger)
    if grace is None:
        return False
    return int(now) - int(scheduled_at) > int(grace)


def count_missed(trigger: Mapping, *, now: int, next_due_at: int,
                 anchor: int | None = None) -> int:
    """Scheduled occurrences in ``[next_due_at, now]`` (inclusive)."""
    kind = str(trigger.get("kind") or "")
    start = int(next_due_at)
    end = int(now)
    if end < start:
        return 0
    if kind == "interval":
        return _count_interval_slots(trigger, start, end, anchor)
    if kind == "calendar":
        count = 0
        slot: int | None = start
        while slot is not None and slot <= end:
            count += 1
            slot = next_occurrence(trigger, slot)
        return count
    return 0


def _count_interval_slots(trigger: Mapping, start: int, end: int,
                          anchor: int | None) -> int:
    every = _interval_every(trigger)
    until = _until(trigger)
    if until is not None:
        end = min(int(end), int(until))
        if end < start:
            return 0
    weekdays = _weekdays(trigger)
    if not weekdays:
        return max(0, (end - start) // every + 1)
    zone = _zone_name(trigger)
    base_anchor = _interval_anchor(trigger, anchor)
    day = _local_date(start, zone)
    last_day = _local_date(end, zone)
    count = 0
    while day <= last_day:
        if day.weekday() in weekdays:
            day_start = _local_midnight(day, zone)
            day_end = _local_midnight(
                day + datetime.timedelta(days=1), zone) - 1
            low = max(start, day_start)
            high = min(end, day_end)
            if low <= high:
                steps = (low - base_anchor + every - 1) // every
                first = base_anchor + steps * every
                if first < low:
                    first += every
                if first <= high:
                    count += (high - first) // every + 1
        day += datetime.timedelta(days=1)
    return count


def next_future_slot(trigger: Mapping, *, now: int, anchor: int | None
                     ) -> int | None:
    """The first scheduled slot strictly after ``now`` (skip/merge target)."""
    kind = str(trigger.get("kind") or "")
    if kind == "interval":
        return next_interval_slot(trigger, after=int(now), anchor=anchor)
    if kind == "calendar":
        return next_occurrence(trigger, int(now))
    return None


# ── presentation ─────────────────────────────────────────────────────────
def _cadence_label(trigger: Mapping) -> str:
    every = _interval_every(trigger)
    if every % 86400 == 0:
        days = every // 86400
        return "раз в день" if days == 1 else (
            "раз в %d %s" % (days, _plural(days, "день", "дня", "дней")))
    if every % 3600 == 0:
        hours = every // 3600
        return "раз в час" if hours == 1 else (
            "раз в %d %s" % (hours, _plural(hours, "час", "часа", "часов")))
    if every % 60 == 0:
        minutes = every // 60
        return "раз в минуту" if minutes == 1 else (
            "раз в %d %s" % (minutes,
                             _plural(minutes, "минуту", "минуты", "минут")))
    return "раз в %d с" % every


def _plural(value: int, one: str, few: str, many: str) -> str:
    number = abs(int(value)) % 100
    if 11 <= number <= 14:
        return many
    tail = number % 10
    if tail == 1:
        return one
    if 2 <= tail <= 4:
        return few
    return many


def describe_trigger(trigger: Mapping) -> str:
    """Short Russian schedule line; presentation only, never authority."""
    if not isinstance(trigger, Mapping):
        return "Однократно"
    kind = str(trigger.get("kind") or "")
    if kind == "calendar":
        clean, _ = validate_calendar_trigger(trigger)
        if clean is None:
            return "Календарное расписание"
        freq = clean["freq"]
        at = clean["at"]
        if freq == FREQ_DAILY:
            base = "каждый день в %s" % at
        elif freq == FREQ_WEEKLY:
            base = "каждую неделю в %s, %s" % (
                at, WEEKDAY_NAMES[int(clean["weekday"])])
        elif freq == FREQ_MONTHLY:
            base = "%d-го числа каждого месяца в %s" % (
                int(clean["monthday"]), at)
        else:
            anchor = _anchor(clean)
            base = "каждый год %d.%d в %s" % (
                anchor.day, anchor.month, at) if anchor else "каждый год"
        return "%s (%s)" % (base, clean["tz"])
    if kind == "interval":
        base = _cadence_label(trigger)
        weekdays = _weekdays(trigger)
        if weekdays:
            base += " по будням" if weekdays == [0, 1, 2, 3, 4] else (
                " по дням: " + ", ".join(WEEKDAY_NAMES[d] for d in weekdays))
        return base
    return ""


def estimate_runs(trigger: Mapping, *, starts_at: int | None,
                  expires_at: int | None, indefinite: bool = False,
                  max_runs: int | None = None, now: int | None = None) -> dict:
    """Expected number of runs for the frozen schedule and term (§7).

    Presentation only: it never caps a purchase, a run or a term.

    An ``indefinite`` schedule has no finite count by definition (it lasts
    until the user cancels).  It returns ``indefinite=True`` and a human label
    instead of guessing a huge number or treating "no end" as one run.  The
    durable directive itself stores ``NULL`` expiry, not a sentinel date.

    A plan bounded only by ``limits.max_runs`` (no date bound) is finite and is
    counted as that many runs, not as indefinite.
    """
    kind = str(trigger.get("kind") or "")
    until = _until(trigger) if isinstance(trigger, Mapping) else None
    end_candidates = [value for value in (expires_at, until)
                      if value is not None]
    end = min(int(value) for value in end_candidates) \
        if end_candidates else None
    run_cap = None
    try:
        if max_runs is not None and int(max_runs) > 0:
            run_cap = int(max_runs)
    except (TypeError, ValueError):
        run_cap = None
    if not indefinite and kind in ("interval", "calendar") \
            and end is None and run_cap is None:
        indefinite = True
    if indefinite:
        label = describe_trigger(trigger) if kind else ""
        if label:
            label = "%s, бессрочно до отмены" % label
        else:
            label = "бессрочно до отмены"
        return {"count": 0, "label": label, "indefinite": True}
    if kind == "at":
        at = None
        try:
            at = int(trigger.get("at"))
        except (TypeError, ValueError):
            at = None
        count = 1 if at is not None and (end is None or at <= end) else 0
        return {"count": count, "label": "однократно"}
    if kind == "interval":
        anchor = int(starts_at) if starts_at is not None else None
        if anchor is None:
            return {"count": 0, "label": _cadence_label(trigger)}
        first = initial_interval_slot(
            trigger, starts_at=anchor if now is not None else None,
            now=now if now is not None else anchor, frozen=True)
        if first is None:
            return {"count": 0, "label": _cadence_label(trigger)}
        if end is not None and end < first:
            count = 0
        elif end is None and run_cap is not None:
            count = int(run_cap)
        else:
            count = _count_interval_slots(
                trigger, first, end if end is not None else first, anchor)
            if end is None:
                count = 1
            if run_cap is not None:
                count = min(int(count), int(run_cap))
        label = _cadence_label(trigger)
        if count > 1:
            label = "%s, ожидаемо %d запусков" % (label, count)
        return {"count": count, "label": label}
    if kind == "calendar":
        anchor_int = int(starts_at) if starts_at is not None else 0
        slot = first_occurrence(trigger, not_before=anchor_int)
        count = 0
        while slot is not None and (end is None or slot <= end):
            count += 1
            if run_cap is not None and count >= int(run_cap):
                break
            slot = next_occurrence(trigger, slot)
            if end is None and run_cap is None:
                break       # unbounded calendar schedules are not offered
        label = describe_trigger(trigger)
        if count > 1:
            label = "%s, ожидаемо %d запусков" % (label, count)
        return {"count": count, "label": label}
    return {"count": 0, "label": ""}


__all__ = [
    "FREQ_DAILY", "FREQ_WEEKLY", "FREQ_MONTHLY", "FREQ_YEARLY", "FREQS",
    "WEEKDAY_NAMES", "MISFIRE_RUN_LATE", "MISFIRE_MERGE", "MISFIRE_SKIP",
    "MISFIRE_CATCH_UP", "MISFIRE_MODES", "DEFAULT_MISFIRE",
    "valid_timezone", "parse_time_of_day", "parse_anchor_date",
    "normalize_weekdays", "validate_calendar_trigger", "next_occurrence",
    "first_occurrence", "first_interval_slot", "next_interval_slot",
    "initial_interval_slot",
    "misfire_policy", "next_slot_after", "is_missed", "count_missed",
    "schedule_period_seconds", "lateness_grace_seconds", "lateness_seconds",
    "is_beyond_grace", "next_future_slot", "describe_trigger", "estimate_runs",
]
