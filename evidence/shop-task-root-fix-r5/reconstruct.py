"""Reconstruct the SHOP-AGENTIC-EXECUTION-01 r5 product edits from HEAD.

Deterministic, idempotent string replacement so the correction can be rebuilt
from the exact base without the fragile cp/checkout dance. Run from the repo
root; it writes services/shop_task_plan.py and services/shop_task_effect.py.
"""
from __future__ import annotations

import subprocess
import sys


def head(path: str) -> str:
    return subprocess.check_output(["git", "show", f"HEAD:{path}"], text=True)


def apply(text: str, old: str, new: str, *, label: str) -> str:
    count = text.count(old)
    if count != 1:
        raise SystemExit(f"[{label}] expected exactly one match, got {count}")
    return text.replace(old, new, 1)


# ── services/shop_task_plan.py ────────────────────────────────────────────
plan = head("services/shop_task_plan.py")

plan = apply(
    plan,
    'REASON_STARTS_AFTER_EXPIRY = "starts_after_expiry"\n'
    'REASON_PROVIDER_ERROR = "provider_error"',
    'REASON_STARTS_AFTER_EXPIRY = "starts_after_expiry"\n'
    'REASON_SCHEDULE_INCONSISTENT = "schedule_inconsistent"\n'
    'REASON_PROVIDER_ERROR = "provider_error"',
    label="reason",
)

plan = apply(
    plan,
    'CONTENT_QUESTION = (\n'
    '    "Опишите, пожалуйста, что именно нужно сделать: без описания я не могу "\n'
    '    "собрать поручение.")\n',
    'CONTENT_QUESTION = (\n'
    '    "Опишите, пожалуйста, что именно нужно сделать: без описания я не могу "\n'
    '    "собрать поручение.")\n\n'
    '#: Per-call semantic scope appended to the user turn (not the registered\n'
    '#: system prompt, whose revision/seal must stay byte-identical). It names\n'
    '#: the two schema fields the base contract lists only by name: the interval\n'
    '#: count/deadline relationship and the event *author* filter, which is\n'
    '#: independent from the delivery recipient. The model still interprets the\n'
    '#: natural request; code only resolves the chosen author scope to an id.\n'
    'PLAN_SCOPE_GUIDANCE = (\n'
    '    "\\n\\nПравила этого плана:\\n"\n'
    '    "- interval: для «N раз» без явного срока окончания ставь "\n'
    '    "limits.max_runs=N и НЕ ставь trigger.until (число запусков задаёт "\n'
    '    "повтор). trigger.until — только при явном сроке от пользователя; "\n'
    '    "тогда max_runs должен совпадать с числом запусков до этого срока "\n'
    '    "(или не указывай max_runs).\\n"\n'
    '    "- event.author: \\"buyer\\", если реагировать только на сообщения "\n'
    '    "покупателя («когда я напишу», «на сообщения остальных это не "\n'
    '    "распространяется»); \\"all\\" или не указывай — для всех участников. "\n'
    '    "author — фильтр автора события, НЕ адресат ответа "\n'
    '    "(targets.addressed_user_id задаётся отдельно).\\n"\n'
    ')\n',
    label="guidance-constant",
)

HELPERS = '''# ── semantic scope → concrete ids (author vs recipient) ────────────────────
_AUTHOR_BUYER_ALIASES = frozenset({"buyer", "self", "requester", "author",
                                   "me", "owner"})
_AUTHOR_ALL_ALIASES = frozenset({"all", "any", "everyone", "*", "anyone"})


def _resolve_trigger_author(trigger: Any, author_user_id: int | None
                            ) -> tuple[Any, str]:
    """Resolve the semantic ``trigger.author`` to a concrete event-author id.

    ``trigger.user_id`` is the *event author* filter (whose message triggers
    the task). It is independent from ``targets.addressed_user_id`` (the
    recipient of the result): a task can react to one participant and answer
    another. The model names the *semantic* author scope ("buyer"/"all"/an
    explicit id) and code resolves the identity, so the model never has to
    copy a numeric id and the two concepts cannot be conflated. A trigger
    without ``author`` is returned unchanged (the model may still set
    ``user_id`` directly; an omitted author means "any participant").
    """
    if not isinstance(trigger, Mapping) or "author" not in trigger:
        return trigger, ""
    trig = dict(trigger)
    raw = trig.pop("author")
    if str(trig.get("kind") or "") != managed_directives.TRIGGER_EVENT:
        return None, ("trigger.author допустим только для event-триггера; "
                      "для остальных убери author.")
    token = raw.strip().lower() if isinstance(raw, str) else ""
    if token in _AUTHOR_BUYER_ALIASES:
        if author_user_id is None:
            return None, ("trigger.author='buyer' требует известного автора "
                          "(покупателя), но он не передан в этом контексте.")
        trig["user_id"] = int(author_user_id)
        return trig, ""
    if token in _AUTHOR_ALL_ALIASES:
        trig.pop("user_id", None)
        return trig, ""
    number = _positive_int(raw)
    if number is None:
        return None, ("trigger.author должен быть 'buyer', 'all' или "
                      "конкретный user id.")
    trig["user_id"] = number
    return trig, ""


def count_scheduled_runs(trigger: Mapping, *, starts_at: int | None,
                         now: int, until: int | None = None,
                         max_runs: int | None = None) -> int:
    """Runs the durable runtime grid will actually execute.

    This mirrors ``DirectiveRunner``'s grid exactly (the first interval slot is
    ``starts_at`` when it is in the future, else the next slot after ``now``;
    ``trigger.until`` is the hard schedule bound) and caps by ``max_runs``. It
    is the single formal count shared by the plan consistency check and the
    human preview, so "promised N" and "delivers N" cannot drift apart. It is
    presentation/validation only: it never caps a purchase or a run.
    """
    kind = str(trigger.get("kind") or "")
    cap = _positive_int(max_runs)
    limit = _to_epoch(until) if until is not None else None
    if kind == managed_directives.TRIGGER_AT:
        at = _to_epoch(trigger.get("at"))
        if at is None:
            return 0
        return 1 if (limit is None or at <= int(limit)) else 0
    if kind == managed_directives.TRIGGER_INTERVAL:
        anchor = int(starts_at) if starts_at is not None else int(now)
        not_before = (int(starts_at)
                      if starts_at is not None and int(starts_at) > int(now)
                      else int(now) + 1)
        slot = schedule_calendar.first_interval_slot(
            trigger, not_before=not_before, anchor=anchor)

        def _advance(moment):
            return schedule_calendar.next_interval_slot(
                trigger, after=int(moment), anchor=anchor)
    elif kind == managed_directives.TRIGGER_CALENDAR:
        not_before = int(now)
        if starts_at is not None:
            not_before = max(not_before, int(starts_at))
        slot = schedule_calendar.first_occurrence(
            trigger, not_before=not_before)

        def _advance(moment):
            return schedule_calendar.next_occurrence(trigger, int(moment))
    else:
        return 0
    count = 0
    while slot is not None and (limit is None or int(slot) <= int(limit)):
        if cap is not None and count >= int(cap):
            break
        count += 1
        slot = _advance(slot)
    return count


def _schedule_volume_problem(trigger: Mapping, limits: Mapping, *,
                             starts_at: int | None, now: int) -> str:
    """Reconcile ``limits.max_runs`` with the trigger's own ``until``.

    A bounded regular plan that requests ``max_runs=N`` must be able to fire N
    occurrences inside its own ``trigger.until``. If ``until`` is earlier than
    the N-th slot the directive completes with fewer runs while the preview
    promises N (the R4-F3 defect: promise 3, deliver 2). Only ``trigger.until``
    truncates: the plan-level ``expires_at`` is extended by the engine to cover
    the last requested slot (``_scheduled_term_floor``), so it is not a hard
    bound here. The contradiction is reported as a repairable validation error
    so the semantic layer recompiles one coherent plan — it never silently
    hides a requested run, deletes ``max_runs`` or runs past an explicit
    ``until``.
    """
    kind = str(trigger.get("kind") or "")
    if kind not in (managed_directives.TRIGGER_INTERVAL,
                    managed_directives.TRIGGER_CALENDAR):
        return ""
    max_runs = _positive_int((limits or {}).get("max_runs"))
    until = _to_epoch(trigger.get("until"))
    if max_runs is None or until is None:
        return ""
    slots = count_scheduled_runs(trigger, starts_at=starts_at, now=int(now),
                                 until=until)
    if slots < int(max_runs):
        return (f"limits.max_runs={max_runs}, но trigger.until допускает "
                f"только {slots} запуск(ов). Для {max_runs} запусков убери "
                "или увеличь trigger.until (число запусков задаёт max_runs); "
                f"если пользователь явно ограничил срок — поставь "
                f"max_runs={slots}.")
    return ""


# ── deterministic validation with repair feedback ─────────────────────────
'''
plan = apply(
    plan,
    "# ── deterministic validation with repair feedback ─────────────────────────\n",
    HELPERS,
    label="helpers",
)

plan = apply(
    plan,
    "def validate_plan(raw: Any, *, allowed_tools: Iterable[str] | set[str] | None,\n"
    "                  now: int, default_expires_at: int | None = None,\n"
    "                  timezone: str = \"\", roster: Any = None) -> PlanValidation:",
    "def validate_plan(raw: Any, *, allowed_tools: Iterable[str] | set[str] | None,\n"
    "                  now: int, default_expires_at: int | None = None,\n"
    "                  timezone: str = \"\", roster: Any = None,\n"
    "                  author_user_id: int | None = None) -> PlanValidation:",
    label="signature",
)

plan = apply(
    plan,
    "    trigger = payload.get(\"trigger\")\n    if isinstance(trigger, Mapping):",
    "    trigger = payload.get(\"trigger\")\n"
    "    trigger, author_error = _resolve_trigger_author(trigger, author_user_id)\n"
    "    if author_error:\n"
    "        logger.info(\"[shop-task-plan] event author scope rejected\")\n"
    "        return PlanValidation(reason=REASON_TRIGGER_INVALID,\n"
    "                              detail=author_error, repairable=True)\n"
    "    if isinstance(trigger, Mapping):",
    label="author-resolution",
)

plan = apply(
    plan,
    "    if starts_at is not None and expires_at is not None and starts_at >= expires_at:\n"
    "        return PlanValidation(\n"
    "            reason=REASON_STARTS_AFTER_EXPIRY,\n"
    "            detail=(f\"starts_at={starts_at} должен быть раньше \"\n"
    "                    f\"expires_at={expires_at}.\"),\n"
    "            repairable=True)\n"
    "    if not managed_directives._bounded(clean_trigger, clean_limits,",
    "    if starts_at is not None and expires_at is not None and starts_at >= expires_at:\n"
    "        return PlanValidation(\n"
    "            reason=REASON_STARTS_AFTER_EXPIRY,\n"
    "            detail=(f\"starts_at={starts_at} должен быть раньше \"\n"
    "                    f\"expires_at={expires_at}.\"),\n"
    "            repairable=True)\n"
    "    if not indefinite:\n"
    "        volume_problem = _schedule_volume_problem(\n"
    "            clean_trigger, clean_limits, starts_at=starts_at, now=int(now))\n"
    "        if volume_problem:\n"
    "            logger.info(\"[shop-task-plan] schedule volume is inconsistent\")\n"
    "            return PlanValidation(\n"
    "                reason=REASON_SCHEDULE_INCONSISTENT,\n"
    "                detail=volume_problem, repairable=True)\n"
    "    if not managed_directives._bounded(clean_trigger, clean_limits,",
    label="schedule-check",
)

plan = apply(
    plan,
    "        validation = validate_plan(\n"
    "            raw, allowed_tools=allowed, now=int(now),\n"
    "            default_expires_at=default_expires, timezone=timezone,\n"
    "            roster=roster)",
    "        validation = validate_plan(\n"
    "            raw, allowed_tools=allowed, now=int(now),\n"
    "            default_expires_at=default_expires, timezone=timezone,\n"
    "            roster=roster,\n"
    "            author_user_id=_positive_int(\n"
    "                getattr(order, \"buyer_user_id\", None)))",
    label="compile-author",
)

plan = apply(
    plan,
    "    \"compile_plan\",\n    \"compile_plan_outcome\",\n    \"parse_plan\",",
    "    \"compile_plan\",\n    \"compile_plan_outcome\",\n"
    "    \"count_scheduled_runs\",\n    \"parse_plan\",",
    label="all-count",
)

plan = apply(
    plan,
    "    \"REASON_PROVIDER_ERROR\",\n    \"REASON_REFUSED\",\n    \"REASON_STARTS_AFTER_EXPIRY\",",
    "    \"REASON_PROVIDER_ERROR\",\n    \"REASON_REFUSED\",\n"
    "    \"REASON_SCHEDULE_INCONSISTENT\",\n    \"REASON_STARTS_AFTER_EXPIRY\",",
    label="all-reason",
)

plan = apply(
    plan,
    "    return [{\"role\": \"system\", \"content\": system},\n"
    "            {\"role\": \"user\", \"content\": user}]",
    "    user += PLAN_SCOPE_GUIDANCE\n"
    "    return [{\"role\": \"system\", \"content\": system},\n"
    "            {\"role\": \"user\", \"content\": user}]",
    label="messages-guidance",
)

with open("services/shop_task_plan.py", "w", encoding="utf-8") as handle:
    handle.write(plan)
print("shop_task_plan.py reconstructed")

# ── services/shop_task_effect.py ──────────────────────────────────────────
effect = head("services/shop_task_effect.py")

effect = apply(
    effect,
    "from services.shop_task_plan import PlanClarificationRequired",
    "from services.shop_task_plan import (\n"
    "    PlanClarificationRequired,\n"
    "    count_scheduled_runs,\n"
    ")",
    label="effect-import",
)

effect = apply(
    effect,
    "    indefinite = bool(chosen.get(\"indefinite\") or trigger.get(\"indefinite\"))\n"
    "    if indefinite:\n"
    "        # A truly open-ended task has no end date/sentinel; its term is the\n"
    "        # user's own cancellation. The directive engine persists this as an\n"
    "        # indefinite row (NULL expiry), never as a huge fake date.\n"
    "        term_end = None\n"
    "        end_condition = \"Бессрочно, до отмены\"\n"
    "    else:\n"
    "        end_condition = str(\n"
    "            plan_preview.get(\"end\")\n"
    "            or (f\"До {datetime.fromtimestamp(term_end, tz=timezone.utc):%d.%m.%Y %H:%M UTC}\"\n"
    "                if term_end else\n"
    "                (f\"Не более {limits.get('max_runs')} запусков\"\n"
    "                 if limits.get(\"max_runs\") else \"По завершении шагов\")))\n"
    "    estimate = schedule_calendar.estimate_runs(\n"
    "        trigger, starts_at=starts, expires_at=term_end, indefinite=indefinite,\n"
    "        max_runs=limits.get(\"max_runs\"))",
    "    indefinite = bool(chosen.get(\"indefinite\") or trigger.get(\"indefinite\"))\n"
    "    max_runs = limits.get(\"max_runs\")\n"
    "    effective = None\n"
    "    if max_runs and not indefinite:\n"
    "        # The effective volume is the runs the frozen schedule will actually\n"
    "        # execute (bounded by the trigger's own ``until`` and ``max_runs``),\n"
    "        # never the bare requested count. This is the same formal count the\n"
    "        # planner validates, so \"promised N\" and \"delivers N\" cannot drift.\n"
    "        effective = count_scheduled_runs(\n"
    "            trigger, starts_at=starts,\n"
    "            now=int(datetime.now(timezone.utc).timestamp()),\n"
    "            until=until, max_runs=max_runs)\n"
    "    if indefinite:\n"
    "        # A truly open-ended task has no end date/sentinel; its term is the\n"
    "        # user's own cancellation. The directive engine persists this as an\n"
    "        # indefinite row (NULL expiry), never as a huge fake date.\n"
    "        term_end = None\n"
    "        end_condition = \"Бессрочно, до отмены\"\n"
    "    elif effective is not None and int(effective) < int(max_runs):\n"
    "        # The schedule's own ``until`` ends before the requested count; show\n"
    "        # the real number, never the unachievable promise.\n"
    "        end_condition = f\"Не более {effective} запусков (срок)\"\n"
    "    else:\n"
    "        end_condition = str(\n"
    "            plan_preview.get(\"end\")\n"
    "            or (f\"До {datetime.fromtimestamp(term_end, tz=timezone.utc):%d.%m.%Y %H:%M UTC}\"\n"
    "                if term_end else\n"
    "                (f\"Не более {max_runs} запусков\"\n"
    "                 if max_runs else \"По завершении шагов\")))\n"
    "    if effective is not None:\n"
    "        count = int(effective)\n"
    "        if count > 1:\n"
    "            cadence = schedule_calendar.describe_trigger(trigger)\n"
    "            label = (f\"{cadence}, ожидаемо {count} запусков\"\n"
    "                     if cadence else f\"ожидаемо {count} запусков\")\n"
    "        else:\n"
    "            label = \"\"\n"
    "        estimate = {\"count\": count, \"label\": label}\n"
    "    else:\n"
    "        estimate = schedule_calendar.estimate_runs(\n"
    "            trigger, starts_at=starts, expires_at=term_end,\n"
    "            indefinite=indefinite, max_runs=max_runs)",
    label="effect-preview",
)

with open("services/shop_task_effect.py", "w", encoding="utf-8") as handle:
    handle.write(effect)
print("shop_task_effect.py reconstructed")

sys.exit(0)
