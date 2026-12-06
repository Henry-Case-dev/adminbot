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
import json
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

# Deterministic outcome answers for the structured cancel intent. These are
# replies about execution state, not a semantic phrase table: the model has
# already decided "cancel" and the code reports what actually happened.
CANCEL_DONE_TEXT = "Поручение отменено. Больше не придёт."
CANCEL_ALREADY_TEXT = "Это поручение уже отменено."
CANCEL_NONE_TEXT = "Активных отложенных поручений сейчас нет."
CANCEL_COMPLETED_TEXT = "Это поручение уже выполнено, отменять нечего."
CANCEL_INACTIVE_TEXT = "Это поручение уже не активно."
CANCEL_FAILED_TEXT = "Не удалось отменить поручение. Попробуйте ещё раз."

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


def _trigger_and_limits(task, snapshot, *, now: int):
    """Map the validated free task to the existing durable trigger contract.

    * ``every_seconds`` + ``repeat`` -> the SAME ``interval`` trigger/run budget
      the managed scheduler already executes (bounded by the user's own count);
    * otherwise -> the existing one-off ``at`` trigger.

    Returns ``(trigger, limits, scheduled, due)`` or ``(None, None, False,
    None)`` for an invalid due. An unbounded recurring request is never turned
    into a one-off here: the store rejects it honestly.
    """
    if bool(getattr(task, "is_recurring", False)):
        trigger = {
            "kind": _md.TRIGGER_INTERVAL,
            "every": int(task.every_seconds),
        }
        limits = {"max_runs": int(task.repeat)}
        return trigger, limits, True, 0
    due = resolve_due(task, snapshot, now=now)
    if due is None:
        return None, None, False, None
    return {"kind": _md.TRIGGER_AT, "at": int(due)}, None, False, int(due)


async def _reply(message, text: str) -> None:
    answer = getattr(message, "answer", None)
    if not callable(answer):
        return
    try:
        await answer(text)
    except Exception:      # noqa: BLE001 — the state is already committed
        logger.warning("[free-task] cancel reply failed", exc_info=True)


async def _cancel_free_plan(message, *, chat_id: int, now: int) -> dict:
    """Cancel the user's newest live free directive in this chat.

    The structured ``service_action=cancel`` intent is executed against the
    SAME durable directive row the scheduler reads. ``cancel_directive`` is a
    CAS transition inside the store's single writer, so an occurrence claimed
    concurrently either completes before the cancel (and is then reported as
    completed) or is refused afterwards by the live gate. Ownership/chat scope
    are enforced by the query, so another user's or chat's task is untouched.
    """
    if not configured():
        return {HANDLED: False, REASON: "runtime_unavailable"}
    db = _state["db"]
    owner = await _owner_id(message, chat_id)
    scope = _md._normalize_scope_key(chat_id)
    try:
        live = await _md.list_directives(
            db, scope_key=scope, owner_user_id=owner,
            states=_md.LIVE_STATES, limit=200)
    except Exception:
        logger.warning("[free-task] cancel lookup failed | chat=%s",
                       chat_id, exc_info=True)
        await _reply(message, CANCEL_FAILED_TEXT)
        return {HANDLED: True, SUPPRESS_WRITER: True,
                REASON: "cancel_lookup_failed"}
    free_live = [d for d in live if d.source_kind == _md.SOURCE_FREE]
    if not free_live:
        # Idempotent repeat: distinguish "already cancelled" from "nothing
        # to cancel" without ever claiming a stop that did not happen.
        try:
            earlier = await _md.list_directives(
                db, scope_key=scope, owner_user_id=owner,
                states=(_md.STATE_CANCELLED,), limit=200)
        except Exception:
            earlier = []
        if any(d.source_kind == _md.SOURCE_FREE for d in earlier):
            await _reply(message, CANCEL_ALREADY_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "already_cancelled"}
        await _reply(message, CANCEL_NONE_TEXT)
        return {HANDLED: True, SUPPRESS_WRITER: True,
                REASON: "no_active_task"}
    target = max(free_live, key=lambda d: (int(d.created_at),
                                           str(d.directive_id)))
    result = await _md.cancel_directive(
        db, target.directive_id, expected_generation=target.generation,
        actor_user_id=owner, actor_source="direct_chat",
        reason="user_cancelled", now=now)
    if result.ok and result.directive is not None \
            and result.directive.state == _md.STATE_CANCELLED:
        await _reply(message, CANCEL_DONE_TEXT)
        logger.info("[free-task] cancelled | chat=%s | directive=%s | "
                    "trigger=%s", chat_id, target.directive_id,
                    (target.trigger or {}).get("kind"))
        return {HANDLED: True, SUPPRESS_WRITER: True,
                REASON: "cancelled", DIRECTIVE_ID: target.directive_id}
    # A concurrent tick/claim may have moved the generation. Re-read once and
    # retry only while the row is still live; otherwise report the truth.
    try:
        current = await _md.get_directive(db, target.directive_id)
    except Exception:
        current = None
    if current is not None and current.state in _md.LIVE_STATES:
        retry = await _md.cancel_directive(
            db, target.directive_id,
            expected_generation=current.generation,
            actor_user_id=owner, actor_source="direct_chat",
            reason="user_cancelled", now=now)
        if retry.ok and retry.directive is not None \
                and retry.directive.state == _md.STATE_CANCELLED:
            await _reply(message, CANCEL_DONE_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "cancelled", DIRECTIVE_ID: target.directive_id}
    state = str(getattr(current, "state", "") or "")
    if state == _md.STATE_CANCELLED:
        await _reply(message, CANCEL_ALREADY_TEXT)
        return {HANDLED: True, SUPPRESS_WRITER: True,
                REASON: "already_cancelled"}
    if state == _md.STATE_COMPLETED:
        await _reply(message, CANCEL_COMPLETED_TEXT)
        return {HANDLED: True, SUPPRESS_WRITER: True,
                REASON: "already_completed"}
    if state in (_md.STATE_FAILED, _md.STATE_EXPIRED):
        await _reply(message, CANCEL_INACTIVE_TEXT)
        return {HANDLED: True, SUPPRESS_WRITER: True,
                REASON: "inactive"}
    await _reply(message, CANCEL_FAILED_TEXT)
    return {HANDLED: True, SUPPRESS_WRITER: True,
            REASON: "cancel_failed"}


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
        str(getattr(task, "every_seconds", "") or ""),
        str(getattr(task, "repeat", "") or ""),
        str(getattr(task, "capabilities", ()) or ()),
        str(getattr(plan, "target_message_id", "") or ""),
        str(getattr(plan, "target_user_id", "") or ""),
    ]
    return "free1:" + hashlib.sha256(
        "|".join(parts).encode("utf-8")).hexdigest()


async def _delivered_any(db, final) -> bool:
    """True only when a message was actually delivered for this directive.

    ``completed_steps`` alone is not enough for a partially failed multi-part
    delivery: the step can be ``unknown`` while the durable per-part cursor
    already recorded ``sent_count > 0``/message ids. Only confirmed delivery
    suppresses the Writer; an assumption/outcome-unknown does not.
    """
    if final is None:
        return False
    if final.state == _md.STATE_COMPLETED and _md.delivery_confirmed(final):
        return True
    try:
        cursor = await db.db.execute(
            "SELECT state, result_json FROM %s WHERE directive_id=? "
            "AND revision=?" % _md.ACTION_DIRECTIVE_STEPS_TABLE,
            (final.directive_id, int(final.revision)))
        rows = await cursor.fetchall()
    except Exception:
        return False
    for row in rows:
        try:
            raw = row["result_json"] if hasattr(row, "keys") else row[1]
            data = json.loads(raw or "{}")
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        # ``_delivery_result`` stores confirmed sends directly.
        if data.get("delivered") is True or data.get("message_ids"):
            return True
        try:
            if int(data.get("delivered_count") or 0) > 0:
                return True
        except (TypeError, ValueError):
            pass
        # A live/partial step may still carry the per-part progress envelope.
        progress = data.get("delivery")
        if isinstance(progress, dict):
            try:
                sent = int(progress.get("sent_count") or 0)
            except (TypeError, ValueError):
                sent = 0
            if sent > 0 or progress.get("message_ids"):
                return True
    return False


def _writer_decision(final, *, delivered_any: bool, run_reason: str,
                     now: int) -> tuple[bool, str]:
    """Durable final-state decision: suppress Writer only on confirmed facts.

    * completed + delivery confirmed -> one delivered answer, suppress Writer;
    * confirmed partial delivery -> suppress (do not duplicate a part);
    * live lease (``lease_until > now``) -> background owner will deliver,
      suppress to avoid a parallel answer;
    * everything else (clean failure, expired/stale lease, outcome-unknown
      without confirmed delivery) -> do NOT suppress; Writer answers honestly.
    """
    if final is None:
        return False, run_reason or "no_directive"
    state = str(getattr(final, "state", "") or "")
    if state == _md.STATE_COMPLETED and delivered_any:
        return True, "delivered"
    if delivered_any:
        return True, "partial_delivery"
    lease_until = getattr(final, "lease_until", None)
    try:
        live = (lease_until is not None and int(lease_until) > int(now)
                and bool(getattr(final, "lease_owner", "")))
    except (TypeError, ValueError):
        live = False
    if state == _md.STATE_ACTIVE and live:
        return True, "in_progress"
    if state == _md.STATE_FAILED:
        return False, "failed"
    return False, run_reason or state or "executed"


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
    # A composite turn may carry a free part and a protected `admin_action`
    # part in the same L1 plan.  The free part still runs only through the
    # existing free-safe step compiler (no moderation/paid tool can ride here);
    # the protected part is executed separately by the server moderation path.
    if request_kind not in ("ordinary", "deferred_self", "admin_action") \
            or source not in ("llm", "repair") \
            or str(getattr(plan, "action", "") or "") != "reply":
        return {HANDLED: False, REASON: "not_free_task"}
    ts = _now(now)
    # The same structured L1 field cancels a previously created free task; no
    # new task is created and the Writer never narrates an unverified stop.
    wants_cancel = getattr(plan, "wants_free_task_cancel", None)
    if callable(wants_cancel) and wants_cancel():
        return await _cancel_free_plan(message, chat_id=int(chat_id), now=ts)
    if task is None or not bool(getattr(task, "needed", False)):
        return {HANDLED: False, REASON: "not_free_task"}
    if snapshot is None:
        try:
            from services import chat_clock
            snapshot = await chat_clock.snapshot(chat_id)
        except Exception:
            snapshot = None
    trigger, limits, recurring, due = _trigger_and_limits(
        task, snapshot, now=ts)
    if trigger is None:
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
    runner = _state.get("runner")
    # Immediate tasks are created ALREADY LEASED by the in-turn runner in the
    # same INSERT transaction. The background ``claim_due`` therefore cannot
    # steal the row between create and execution; if this process dies, the
    # lease expires and the normal scheduler recovery applies. Recurring free
    # tasks are never claimed in-turn: the durable scheduler owns their grid.
    is_immediate = bool(not recurring and due is not None and due <= ts)
    claim_owner = (runner.worker_id
                   if runner is not None and is_immediate else None)
    claim_lease = (runner.lease_seconds if runner is not None else
                   _md._DEFAULT_LEASE_SECONDS)
    result = await _md.create_free_directive(
        _state["db"], owner_user_id=owner, chat_id=int(chat_id),
        steps=steps, trigger=trigger, limits=limits,
        source_text=_source_text(message), targets=targets,
        idempotency_key=idempotency_key,
        claim_worker_id=claim_owner, claim_lease_seconds=claim_lease, now=ts)
    if not result.ok or result.directive is None:
        logger.warning("[free-task] create failed | chat=%s | reason=%s",
                       chat_id, result.reason_code)
        return {HANDLED: False, REASON: result.reason_code or "create_failed"}
    directive = result.directive
    if result.created:
        logger.info("[free-task] planned | chat=%s | directive=%s | "
                    "steps=%d | trigger=%s | due=%s", chat_id,
                    directive.directive_id, len(directive.steps),
                    trigger.get("kind"), directive.next_due_at)
    if recurring:
        if directive.state in _md.LIVE_STATES:
            return {HANDLED: True, DEFERRED: True, SUPPRESS_WRITER: False,
                    DIRECTIVE_ID: directive.directive_id,
                    REASON: "scheduled"}
        # Duplicate submission of an already finished series: never claim a
        # new schedule and never duplicate a confirmed delivery.
        delivered_any = await _delivered_any(_state["db"], directive)
        suppress, reason = _writer_decision(
            directive, delivered_any=delivered_any, run_reason="", now=ts)
        return {HANDLED: True, SUPPRESS_WRITER: suppress,
                DIRECTIVE_ID: directive.directive_id, REASON: reason}
    if due is None or due > ts:
        return {HANDLED: True, DEFERRED: True, SUPPRESS_WRITER: False,
                DIRECTIVE_ID: directive.directive_id,
                REASON: "scheduled"}
    if runner is None:
        return {HANDLED: True, IMMEDIATE: True, SUPPRESS_WRITER: False,
                DIRECTIVE_ID: directive.directive_id,
                REASON: "runner_unavailable"}
    if result.created and str(directive.lease_owner) == runner.worker_id:
        # Execute the claim created atomically above, using the existing
        # runner path (no second claim, no scheduler race).
        run = await runner.run_claim({
            "directive_id": directive.directive_id,
            "generation": directive.generation,
            "revision": directive.revision,
            "lease_until": directive.lease_until,
        }, now=ts)
    else:
        run = await runner.run_directive(directive.directive_id, now=ts)
    # ``run.ok`` only means "the claim was executed", not "the effect was
    # delivered". Decide from the durable final state AND confirmed delivery:
    # * completed/partial confirmed delivery -> suppress the Writer;
    # * live lease (strictly future) -> background owner will answer;
    # * clean failure / expired lease / unknown without confirmed delivery ->
    #   do NOT suppress: the Writer must answer, never silence.
    final = await _md.get_directive(_state["db"], directive.directive_id)
    delivered_any = await _delivered_any(_state["db"], final)
    suppress, reason = _writer_decision(
        final, delivered_any=delivered_any,
        run_reason=str(run.reason_code or run.state or ""), now=ts)
    return {HANDLED: True, IMMEDIATE: True, SUPPRESS_WRITER: suppress,
            DIRECTIVE_ID: directive.directive_id, REASON: reason}


__all__ = [
    "setup", "reset", "configured", "resolve_due", "build_steps",
    "submit_plan", "HANDLED", "DEFERRED", "IMMEDIATE", "SUPPRESS_WRITER",
    "DIRECTIVE_ID", "REASON", "CANCEL_DONE_TEXT", "CANCEL_ALREADY_TEXT",
    "CANCEL_NONE_TEXT", "CANCEL_COMPLETED_TEXT", "CANCEL_INACTIVE_TEXT",
    "CANCEL_FAILED_TEXT",
]
