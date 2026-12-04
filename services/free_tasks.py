"""FREE-TASK-EXECUTION-01 — ordinary free tasks through the durable runtime.

An ordinary/deferred free request (reminder, deferred greeting, addressed
delivery, history analysis, composite action) is a model decision in the SAME
L1 plan (``direct_l1.FreeTask``). This module is a thin adapter: it validates
the already-model-decided structured task and submits it to the EXISTING
durable directive store/runner/scheduler (``services.managed_directives``).

Deliberate boundaries:

* no second scheduler, queue or phrase handler;
* no paid/sensitive authority: the directive is created with
  ``source_kind="free"`` and an empty grant, the runner skips every grant
  branch, and ``managed_directives._validate_free_steps`` allows only
  delivery/noop and free-safe read-only loop tools (no Stars, admin,
  moderation, identity, external send, paid media or behavior mutation);
* deferred work survives a restart because the row/step/cursor live in the
  existing durable tables; a confirmed part is never re-sent;
* immediate work is claimed with the same lease and executed by the same
  ``DirectiveRunner`` in the current turn;
* "message text" and target are data from the validated plan, never authority.
"""
from __future__ import annotations

import hashlib
import logging
import time
from typing import Any

from services import managed_directives as _md

logger = logging.getLogger(__name__)

#: `free_tasks.submit_plan` result keys: the caller only decides whether the
#: Writer still runs. A deferred task is durable while the Writer is free to
#: acknowledge it now; an immediate successful task suppresses a duplicate.
HANDLED = "handled"
DEFERRED = "deferred"
IMMEDIATE = "immediate"
SUPPRESS_WRITER = "suppress_writer"
DIRECTIVE_ID = "directive_id"
REASON = "reason"

_state: dict[str, Any] = {
    "db": None,
    "executor": None,
    "sender": None,
    "runner": None,
    "active_tools": None,
    "clock": None,
}


def setup(db, *, executor, sender=None, active_tools=None, clock=None,
          worker_id: str = "free-task-immediate",
          lease_seconds: int = _md._DEFAULT_LEASE_SECONDS) -> None:
    """Bind the existing directive executor/store to the free-task adapter.

    Called once from bot startup. Safe to call again (e.g. a test) — it replaces
    the configuration but never starts a second scheduler loop.
    """
    runner = _md.DirectiveRunner(
        db, executor=executor, worker_id=worker_id,
        lease_seconds=lease_seconds, clock=clock)
    _state.update(db=db, executor=executor, sender=sender, runner=runner,
                  active_tools=active_tools, clock=clock)


def reset() -> None:
    """Drop the test/process configuration."""
    _state.update(db=None, executor=None, sender=None, runner=None,
                  active_tools=None, clock=None)


def configured() -> bool:
    return _state.get("db") is not None and _state.get("executor") is not None


def _now(now=None) -> int:
    if now is not None:
        return int(now)
    clock = _state.get("clock") or time.time
    return int(clock())


def resolve_due(task, snapshot, *, now: int) -> int | None:
    """Resolve the model's local wall-clock components to a server instant.

    The model never supplies a UTC timestamp/timezone: ``Chat_Time_Context``
    already carries the chat zone, and the existing deterministic calendar
    module does the wall-clock → instant conversion. A time that has just
    passed is executed now (never silently shifted to another day).
    """
    if task is None or not getattr(task, "has_due", False):
        return int(now)
    try:
        from services import chat_clock
        instant = chat_clock.local_wall_to_utc(
            snapshot, day_offset=int(task.due_day_offset or 0),
            hour=int(task.due_hour), minute=int(task.due_minute))
        due = int(instant.utc.timestamp())
    except Exception:
        return None
    return max(int(now), due)


def _deliver_steps(task, plan) -> list[dict]:
    reply_to = getattr(plan, "target_message_id", None)
    reply = ({"reply_to": int(reply_to)}
             if isinstance(reply_to, int) and not isinstance(reply_to, bool)
             and reply_to > 0 else {})
    texts = list(getattr(task, "parts", ()) or ())
    if not texts and str(getattr(task, "text", "") or "").strip():
        texts = [str(task.text)]
    return [{"action": "deliver", "text": text, **reply} for text in texts]


async def _active_tool_names_async(chat_id: int) -> tuple[str, ...]:
    provider = _state.get("active_tools")
    if callable(provider):
        try:
            result = provider(chat_id)
            if hasattr(result, "__await__"):
                result = await result
            return tuple(str(n) for n in (result or ())
                         if str(n or "").strip())
        except Exception:
            logger.debug("[free-task] active tools provider failed",
                         exc_info=True)
            return ()
    try:
        from services import tool_schemas
        image_on = False
        try:
            from services import image_generation
            image_on = bool(await image_generation.resolve_module_enabled(
                chat_id))
        except Exception:
            image_on = False
        schemas = await tool_schemas.active_tools_for_chat(
            chat_id, image_generation_enabled=image_on)
        names: list[str] = []
        for entry in schemas or ():
            function = entry.get("function") if isinstance(entry, dict) else None
            name = str((function or {}).get("name") or "").strip()
            if name:
                names.append(name)
        return tuple(names)
    except Exception:
        logger.debug("[free-task] tool catalogue unavailable", exc_info=True)
        return ()


def _safe_loop_tool_names(plan, goal: str, capabilities,
                          active_tools) -> tuple[str, ...]:
    """Derive declared tools from the plan's structured capabilities.

    This reuses the existing deterministic capability → step derivation (no
    phrase matching, no hardcoded scenario table) and then subtracts every
    non-free tool by the existing action-policy classification.
    """
    try:
        from services import direct_execution
        # ``required_caps`` already carries the task capabilities, so the same
        # derivation works for an L1Plan and for a narrow test double without
        # inventing a second capability mapping.
        steps, _ = direct_execution.derive_simple_steps(
            plan, query=str(goal or ""), announced=tuple(active_tools or ()),
            required_caps=tuple(capabilities or ()))
    except Exception:
        logger.debug("[free-task] step derivation failed", exc_info=True)
        return ()
    names: list[str] = []
    for step in steps:
        tool = str(step.get("tool") or "").strip()
        if tool and _md.is_free_loop_tool(tool) and tool not in names:
            names.append(tool)
    return tuple(names)


async def build_steps(task, plan, *, chat_id: int, goal: str = ""
                      ) -> list[dict]:
    """Build the typed free-safe steps for the validated model decision."""
    kind = str(getattr(task, "kind", "") or "")
    deliver = _deliver_steps(task, plan)
    if kind in ("message", "reminder", "addressed"):
        return deliver
    goal = str(goal or getattr(task, "goal", "") or getattr(task, "text", "")
               or getattr(plan, "final_goal", "") or "").strip()
    caps = tuple(getattr(task, "capabilities", ()) or ()) \
        or tuple(getattr(plan, "capabilities_needed", ()) or ())
    # A pure analysis/composite request derives a loop step; a model that
    # already produced the text can deliver it without a second LLM call.
    if not caps:
        return deliver
    active = await _active_tool_names_async(chat_id)
    names = _safe_loop_tool_names(plan, goal, caps, active)
    if not names:
        return deliver
    return [{"action": "loop", "goal": goal or "выполнить поручение",
             "tools": list(names)}]


def _stable_key(*, chat_id, message, plan, task, due: int) -> str:
    """Per-turn idempotency key independent of the attempt timestamp.

    A retry of the same turn (same message id) must return the same durable
    directive even when ``now`` moved by a second. A new user message gets a
    new id and therefore a new task. Content/due targets are part of the key,
    so an edited/replanned task is not silently collapsed into an old one.
    """
    message_id = getattr(message, "message_id", None)
    parts = [
        "free1", str(int(chat_id)),
        str(message_id if message_id is not None else ""),
        str(getattr(task, "kind", "") or ""),
        str(getattr(task, "text", "") or ""),
        "\u241f".join(str(p) for p in (getattr(task, "parts", ()) or ())),
        str(getattr(task, "goal", "") or ""),
        str(getattr(task, "due_day_offset", "") or ""),
        str(getattr(task, "due_hour", "") or ""),
        str(getattr(task, "due_minute", "") or ""),
        str(getattr(task, "capabilities", ()) or ()),
        str(getattr(plan, "target_message_id", "") or ""),
        str(getattr(plan, "target_user_id", "") or ""),
    ]
    return "free1:" + hashlib.sha256(
        "|".join(parts).encode("utf-8")).hexdigest()


async def _owner_id(message, chat_id: int) -> int:
    try:
        from_user = getattr(message, "from_user", None)
        value = getattr(from_user, "id", None)
        if isinstance(value, int) and not isinstance(value, bool) and value:
            return value
    except Exception:
        pass
    return int(chat_id)


def _source_text(message) -> str:
    for name in ("text", "caption"):
        value = getattr(message, name, None)
        if isinstance(value, str) and value.strip():
            return value
    return ""


async def submit_plan(plan, message, *, chat_id: int, snapshot=None,
                      now=None) -> dict:
    """Submit one L1 ``free_task`` to the existing durable runtime.

    Returns a small dict; ``SUPPRESS_WRITER`` is the only caller decision:
    * deferred -> durable now, Writer may acknowledge immediately;
    * immediate -> same runner claimed/executed in this turn; suppress a
      duplicate Writer answer (a failed immediate run leaves the durable state
      visible and lets the Writer answer honestly).
    """
    if not configured():
        return {HANDLED: False, REASON: "runtime_unavailable"}
    task = getattr(plan, "free_task", None)
    request_kind = str(getattr(plan, "request_kind", "") or "")
    source = str(getattr(plan, "source", "") or "")
    if task is None or not bool(getattr(task, "needed", False)) \
            or request_kind not in ("ordinary", "deferred_self") \
            or source not in ("llm", "repair") \
            or str(getattr(plan, "action", "") or "") != "reply":
        return {HANDLED: False, REASON: "not_free_task"}
    ts = _now(now)
    if snapshot is None:
        try:
            from services import chat_clock
            snapshot = await chat_clock.snapshot(chat_id)
        except Exception:
            snapshot = None
    due = resolve_due(task, snapshot, now=ts)
    if due is None:
        return {HANDLED: False, REASON: "invalid_due"}
    steps = await build_steps(
        task, plan, chat_id=chat_id,
        goal=str(getattr(task, "goal", "") or ""))
    if not steps:
        return {HANDLED: False, REASON: "no_executable_steps"}
    targets: dict = {}
    target_message = getattr(plan, "target_message_id", None)
    if isinstance(target_message, int) and not isinstance(target_message, bool) \
            and target_message > 0:
        targets["reply_to_message_id"] = int(target_message)
    target_user = getattr(plan, "target_user_id", None)
    if isinstance(target_user, int) and not isinstance(target_user, bool) \
            and target_user > 0:
        targets["addressed_user_id"] = int(target_user)
    owner = await _owner_id(message, chat_id)
    idempotency_key = _stable_key(
        chat_id=int(chat_id), message=message, plan=plan, task=task, due=due)
    result = await _md.create_free_directive(
        _state["db"], owner_user_id=owner, chat_id=int(chat_id),
        steps=steps, trigger={"kind": _md.TRIGGER_AT, "at": int(due)},
        source_text=_source_text(message), targets=targets,
        idempotency_key=idempotency_key, now=ts)
    if not result.ok or result.directive is None:
        logger.warning("[free-task] create failed | chat=%s | reason=%s",
                       chat_id, result.reason_code)
        return {HANDLED: False, REASON: result.reason_code or "create_failed"}
    directive = result.directive
    if result.created:
        logger.info("[free-task] planned | chat=%s | directive=%s | "
                    "steps=%d | due=%s", chat_id, directive.directive_id,
                    len(directive.steps), due)
    if due > ts:
        return {HANDLED: True, DEFERRED: True, SUPPRESS_WRITER: False,
                DIRECTIVE_ID: directive.directive_id,
                REASON: "scheduled"}
    runner = _state.get("runner")
    if runner is None:
        return {HANDLED: True, IMMEDIATE: True, SUPPRESS_WRITER: False,
                DIRECTIVE_ID: directive.directive_id,
                REASON: "runner_unavailable"}
    run = await runner.run_directive(directive.directive_id, now=ts)
    # ``run.ok`` only means "the claim was executed", not "the effect was
    # delivered". Decide from the durable final state:
    # * completed delivery -> suppress the Writer (no duplicate answer);
    # * partial delivery / honest unknown -> suppress (a second send could
    #   duplicate a part; the durable state already owns the outcome);
    # * clean failure with no external effect -> do NOT suppress, the Writer
    #   must answer the user honestly instead of leaving them in silence.
    final = await _md.get_directive(_state["db"], directive.directive_id)
    # The durable final state is authoritative, not the in-turn run result.
    # A second submit of an already completed directive returns the same id and
    # ``run_directive`` reports ``directive_no_due``; the Writer must still be
    # suppressed because the delivery already happened.
    completed = bool(
        final is not None and final.state == _md.STATE_COMPLETED
        and _md.delivery_confirmed(final))
    partial_unknown = bool(
        final is not None and (
            _md.outcome_unknown(final)
            or str(final.last_error or "") in (
                "delivery_unknown",
                _md.REASON_DIRECTIVE_STEP_OUTCOME_UNKNOWN)))
    partial_delivered = bool(final is not None
                             and int(final.completed_steps or 0) > 0)
    # Narrow race: the background scheduler may claim the directive between
    # create and the in-turn ``run_directive``. The durable lease owner is then
    # delivering; suppress the Writer so the user gets exactly one answer.
    in_progress = bool(
        final is not None and final.state == _md.STATE_ACTIVE
        and (final.lease_owner or final.lease_until is not None))
    suppress = (completed or partial_unknown or partial_delivered
                or in_progress)
    if completed:
        reason = "delivered"
    elif partial_unknown:
        reason = "outcome_unknown"
    elif partial_delivered:
        reason = "partial_delivery"
    elif in_progress:
        reason = "in_progress"
    elif final is not None and final.state == _md.STATE_FAILED:
        reason = "failed"
    else:
        reason = run.reason_code or run.state or "executed"
    return {HANDLED: True, IMMEDIATE: True, SUPPRESS_WRITER: suppress,
            DIRECTIVE_ID: directive.directive_id, REASON: reason}


__all__ = [
    "setup", "reset", "configured", "resolve_due", "build_steps",
    "submit_plan", "HANDLED", "DEFERRED", "IMMEDIATE", "SUPPRESS_WRITER",
    "DIRECTIVE_ID", "REASON",
]
