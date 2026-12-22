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

import asyncio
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
from services.prompt_composer import ProtectedText as _ProtectedText
CANCEL_DONE_TEXT = _ProtectedText(
    "Поручение отменено. Больше не придёт.",
    protected=("Поручение отменено. Больше не придёт.",))
CANCEL_ALREADY_TEXT = _ProtectedText(
    "Это поручение уже отменено.",
    protected=("Это поручение уже отменено.",))
CANCEL_NONE_TEXT = _ProtectedText(
    "Активных отложенных поручений сейчас нет.",
    protected=("Активных отложенных поручений сейчас нет.",))
CANCEL_COMPLETED_TEXT = _ProtectedText(
    "Это поручение уже выполнено, отменять нечего.",
    protected=("Это поручение уже выполнено, отменять нечего.",))
CANCEL_INACTIVE_TEXT = _ProtectedText(
    "Это поручение уже не активно.",
    protected=("Это поручение уже не активно.",))
CANCEL_FAILED_TEXT = _ProtectedText(
    "Не удалось отменить поручение. Попробуйте ещё раз.",
    protected=("Не удалось отменить поручение. Попробуйте ещё раз.",))
CANCEL_AMBIGUOUS_TEXT = ("Уточните, что именно отменить: активных поручений "
                         "сейчас несколько.")
CANCEL_TARGET_MISSING_TEXT = _ProtectedText(
    "Не нашёл это активное поручение. Уточните, что именно отменить.",
    protected=("Не нашёл это активное поручение. Уточните, что именно отменить.",))
#: The plan named a target whose explicit kind contradicts the resolved row
#: (e.g. ``kind=shop_order`` with the obligation id of a free task). A formal
#: contradiction is refused without touching any obligation, never resolved by
#: silently preferring one id.
REASON_INVALID_TARGET = "invalid_target"

#: Cancel outcome: the plan identified no concrete obligation, so nothing was
#: stopped. The state carries the facts (active count, last row) and the model
#: asks which obligation is meant. A bare cancel never selects a live row by
#: itself: the person may be asking about an obligation that is already
#: terminal or absent, and picking the only live row would cancel an unrelated
#: task (live F1 ``duplicate cancel`` defect).
OUTCOME_CLARIFY = "needs_clarification"
REASON_NO_EXPLICIT_TARGET = "no_explicit_target"

#: A recurring plan that still needs several *distinct* messages per occurrence
#: cannot honour "total N deliveries"; it is clarified before any directive is
#: created. Not a phrase matcher: the structured plan is ambiguous by shape.
REASON_AMBIGUOUS_PLAN = "ambiguous_plan"
FREE_TASK_AMBIGUOUS_TEXT = (
    "Уточни, пожалуйста: в повторяющемся поручении за один раз должно уходить "
    "одно сообщение или несколько разных? После уточнения поставлю точно.")

#: Result key carrying the structured free-task state (``active`` /
#: ``latest_state`` ...) so the model formulates the cancel answer from facts.
CANCEL_STATE = "cancel_state"

#: Protocol state labels for the model-facing state line. These translate the
#: closed directive-state enum; they never match user wording.
_CANCEL_STATE_LABELS = {
    _md.STATE_ACTIVE: "активно",
    _md.STATE_PAUSED: "приостановлено",
    _md.STATE_STOPPED: "остановлено",
    _md.STATE_CANCELLED: "отменено",
    _md.STATE_EXPIRED: "истекло",
    _md.STATE_COMPLETED: "выполнено",
    _md.STATE_FAILED: "завершилось ошибкой",
}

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

    * ``every_seconds`` -> the SAME ``interval`` trigger the managed scheduler
      already executes. ``repeat`` (when the user named a total) becomes the
      ``max_runs`` budget; without it the interval is indefinite until
      cancelled — a scheduled durable obligation, not a busy loop;
    * otherwise -> the existing one-off ``at`` trigger.

    Returns ``(trigger, limits, scheduled, due, indefinite)`` or
    ``(None, None, False, None, False)`` for an invalid due.
    """
    if bool(getattr(task, "is_recurring", False)):
        trigger = {
            "kind": _md.TRIGGER_INTERVAL,
            "every": int(task.every_seconds),
        }
        repeat = getattr(task, "repeat", None)
        limits = {"max_runs": int(repeat)} if repeat is not None else None
        return trigger, limits, True, 0, repeat is None
    due = resolve_due(task, snapshot, now=now)
    if due is None:
        return None, None, False, None, False
    return ({"kind": _md.TRIGGER_AT, "at": int(due)}, None, False, int(due),
            False)


async def _reply(message, text: str) -> None:
    answer = getattr(message, "answer", None)
    if not callable(answer):
        return
    try:
        try:
            from services import prompt_composer as _pc
            protected = tuple(getattr(text, "protected", ()) or ())
            if not protected and str(text).startswith("Готово: настройка «"):
                import re as _re
                m = _re.match(
                    r"^Готово: настройка («[^»]+») (.+) в этом чате\.$",
                    str(text))
                if m:
                    protected = (m.group(1), m.group(2))
            text = await _pc.authorial_template(
                chat_id=getattr(getattr(message, "chat", None), "id", None),
                template=text,
                instruction=("Передай короткую реплику о состоянии поручения "
                             "в действующей роли, сохранив факты о том, что "
                             "произошло с поручением."),
                situation=str(text), protected=protected)
        except Exception:
            pass
        await answer(text)
    except Exception:      # noqa: BLE001 — the state is already committed
        logger.warning("[free-task] cancel reply failed", exc_info=True)


async def _finalize_shop_order_cancel(directive, *, owner: int, now: int
                                      ) -> None:
    """Best-effort reconciliation after a shop-order directive was cancelled.

    The directive is already durably ``cancelled`` — that alone stops every
    future delivery. The order row is the buyer-visible half of the same
    obligation: an unfinished free order can be moved to ``cancelled`` right
    here; a paid order is settled by the existing shop worker/refund path, so
    this helper never invents a payment outcome. No purchase is created.
    """
    grant_id = str(getattr(directive, "grant_id", "") or "")
    if grant_id:
        try:
            from services import action_grants as grants
            await grants.revoke_grant(
                _state["db"], grant_id, actor_user_id=owner,
                reason="buyer_cancelled_from_chat", now=now)
        except Exception:      # noqa: BLE001 — the directive is authoritative
            logger.warning("[free-task] shop-order grant revoke failed | "
                           "directive=%s", directive.directive_id,
                           exc_info=True)
    order_id = str(getattr(directive, "order_id", "") or "")
    if not order_id:
        return
    try:
        from handlers.shop_panel import get_shop_panel_service
        service = get_shop_panel_service()
    except Exception:      # noqa: BLE001 — no service, directive still stops
        service = None
    if service is None:
        return
    try:
        order = service.orders.store.get(order_id)
    except Exception:      # noqa: BLE001
        logger.warning("[free-task] shop-order read failed | order=%s",
                       order_id, exc_info=True)
        return
    if order is None:
        return
    # Reuse the product effect's cleanup (dir/behavior overlays) after the
    # directive CAS. The effect is idempotent on an already-cancelled row.
    try:
        from services import shop_task_effect
        effect = shop_task_effect.default_effect()
        if effect is not None:
            await effect.cancel(
                order, actor_user_id=owner, actor_source="direct_chat",
                reason="user_cancelled")
    except Exception:      # noqa: BLE001 — the directive is already stopped
        logger.warning("[free-task] shop-order effect cleanup failed | "
                       "order=%s", order_id, exc_info=True)
    try:
        from services.shop_orders import OrderStatus
        if order.status is not OrderStatus.EXECUTING:
            # Paid/terminal orders are owned by the existing settlement/refund
            # path; this seam only shortens an unfinished free execution.
            return
        if getattr(order, "has_payment_fact", False):
            return
        await asyncio.to_thread(
            service.orders.cancel,
            order.order_id, expected_version=order.version,
            idempotency_key=f"chat-cancel:{order.order_id}:{order.version}",
            reason="buyer_cancelled_from_chat")
    except Exception:      # noqa: BLE001 — settlement remains the backstop
        logger.warning("[free-task] shop-order cancel failed | order=%s",
                       order_id, exc_info=True)


async def render_active_obligations(*, db, chat_id: int,
                                    owner_user_id: int) -> str:
    """Render this owner's live obligations as L1 context DATA.

    Each line carries the exact structured references the model may put in
    ``cancel_target`` (``obligation_id`` and, for a shop order, ``order_id``),
    the closed kind and the stored source text. The full stored description is
    rendered: it is decision data, so no arbitrary per-binding truncation is
    applied here (the message layer owns Telegram's physical per-message
    limit). This is context, not authority: the server re-resolves the row and
    checks owner/chat/live state before cancelling. An empty/absent store
    yields "" so existing L1 context bytes are unchanged.
    """
    if db is None:
        return ""
    try:
        rows = await _md.list_live_obligations(
            db, chat_id=chat_id, owner_user_id=owner_user_id)
    except Exception:
        logger.debug("[free-task] active obligation lookup failed",
                     exc_info=True)
        return ""
    if not rows:
        return ""
    lines = ["Список от нового к старому."]
    for row in rows:
        source_kind = str(getattr(row, "source_kind", "") or "")
        label = ("заказ магазина" if source_kind == _md.SOURCE_SHOP_ORDER
                 else "бесплатное поручение")
        refs = [f"obligation_id={row.directive_id}"]
        order_id = str(getattr(row, "order_id", "") or "")
        if order_id:
            refs.append(f"order_id={order_id}")
        source = " ".join(str(getattr(row, "source_text", "") or "").split())
        line = f"- {label}; " + "; ".join(refs)
        if source:
            line += f"; описание: {source}"
        lines.append(line)
    return "\n".join(lines)


async def _cancel_done_text(target, *, chat_id: int) -> str:
    """Human confirmation for a cancelled durable obligation.

    Generic tasks keep the existing sentence. A temporary parameter/module
    obligation names its human setting title and the concrete restored state
    (for example «снова включена»), using canonical resolvers after the
    holder was cleared by cancel_directive.
    """
    steps = getattr(target, "steps", ()) or ()
    step = next((dict(item) for item in steps
                 if isinstance(item, dict)
                 and str(item.get("action") or "") == "parameter"), None)
    if step is None:
        return CANCEL_DONE_TEXT
    try:
        from services import chat_params
        from services import feature_gates
        from services import obligations_admin as oa
        from services import param_catalog as pc
        from services import param_overrides as po
        domain = str(step.get("domain") or po.DOMAIN_OVERRIDE)
        key = str(step.get("key") or "")
        module_id = str(step.get("module_id") or "")
        title = oa.parameter_title(
            key if domain != po.DOMAIN_GATE else "", module_id) or "бота"
        if domain == po.DOMAIN_GATE:
            restored = bool(await feature_gates.gates_enabled(chat_id, key))
        else:
            spec = pc.get_by_pg_key(key)
            default = None
            if spec is not None:
                from services.universal_capabilities import _catalog_default
                default = _catalog_default(spec)
            restored = await chat_params.get_chat_param(
                chat_id, key, default)
        root = await chat_params.get_all_chat_params(int(chat_id))
        other = po.active_holder(root, key, domain=domain)
        if other is not None:
            if restored is True:
                state = ("сейчас включена — действует другое временное "
                         "изменение")
            elif restored is False:
                state = ("сейчас выключена — действует другое временное "
                         "изменение")
            else:
                state = "сейчас действует другое временное изменение"
        elif restored is True:
            state = "снова включена"
        elif restored is False:
            state = "снова выключена"
        else:
            state = "вернулась к прежнему значению"
        from services.prompt_composer import ProtectedText
        return ProtectedText(
            f"Готово: настройка «{title}» {state} в этом чате.",
            protected=(f"«{title}»", state))
    except Exception:      # noqa: BLE001 — cancellation is already durable
        return CANCEL_DONE_TEXT


async def _cancel_free_plan(message, plan=None, *, chat_id: int, now: int
                            ) -> dict:
    """Cancel the obligation the model actually pointed at.

    The structured ``service_action=cancel`` intent is executed against the
    SAME durable directive row the scheduler reads. The optional structured
    ``cancel_target`` (kind and/or an ``order_id``/``obligation_id`` from the
    ACTIVE OBLIGATIONS context) is resolved server-side scoped to the
    requesting owner/chat; its live state is re-read here, never trusted from
    the plan. Only an obligation the plan explicitly identifies is ever
    cancelled. When no obligation id was named:

    * several live candidates -> a short clarification (never guess);
    * exactly one live candidate -> also a clarification: the person may be
      referring to an obligation that is already terminal or absent, so the
      sole live row is NOT the target by default (live F1: a repeated cancel of
      an already-cancelled reminder silently cancelled an unrelated live one);
    * none -> the honest ``no_active_task`` state (not a historical
      ``cancelled`` row; F1).

    ``cancel_directive`` remains the authoritative CAS, so a concurrent claim
    either completes before the cancel (reported as completed) or is refused
    afterwards by the live gate. Ownership/chat scope are enforced by the
    query, so another user's or chat's task is untouched.
    """
    if not configured():
        return {HANDLED: False, REASON: "runtime_unavailable"}
    from services import direct_l1 as _l1
    db = _state["db"]
    owner = await _owner_id(message, chat_id)
    scope = _md._normalize_scope_key(chat_id)

    def _owned(row) -> bool:
        return (row is not None
                and getattr(row, "owner_user_id", None) == owner
                and str(getattr(row, "scope_key", "")) == scope)

    target = getattr(plan, "cancel_target", None)
    kind = str(getattr(target, "kind", "") or "")
    order_ref = str(getattr(target, "order_id", "") or "")
    obligation_ref = str(getattr(target, "obligation_id", "") or "")
    explicit_target = bool(kind or order_ref or obligation_ref)

    def _kind_matches(row) -> bool:
        if kind == _l1.CANCEL_TARGET_FREE:
            return row.source_kind == _md.SOURCE_FREE
        if kind == _l1.CANCEL_TARGET_SHOP:
            return row.source_kind == _md.SOURCE_SHOP_ORDER
        return True

    def _cancellable(row) -> bool:
        # This seam owns exactly the two obligation sources created by the
        # durable free/shop runtime. A directive of another source is never a
        # cancel target even if its id is passed explicitly.
        return str(getattr(row, "source_kind", "")) in (
            _md.SOURCE_FREE, _md.SOURCE_SHOP_ORDER)

    # An explicit target is resolved with a targeted store read (directive id,
    # or the order's own directive rows), scoped to this owner/chat and
    # validated as a live free/shop obligation. It must not depend on a bounded
    # page of directives: an older live target is never hidden by an arbitrarily
    # long chat history (owner corrective §4), and no unrelated source can be
    # cancelled through an id reference.
    referenced: list = []
    if obligation_ref:
        try:
            row = await _md.get_directive(db, obligation_ref)
        except Exception:
            row = None
        if _owned(row):
            referenced = [row]
    elif order_ref:
        try:
            rows = await _md.list_by_order(db, order_ref)
        except Exception:
            rows = []
        referenced = [row for row in rows if _owned(row)]

    chosen = None
    if referenced:
        live_rows = [row for row in referenced
                     if _cancellable(row) and row.state in _md.LIVE_STATES]
        if obligation_ref and order_ref:
            # Two explicit references must name the same obligation; a plan
            # that points at one row by directive and another by order is
            # contradictory, never resolved by preferring one id.
            consistent = [row for row in live_rows
                          if str(row.order_id or "") == order_ref]
            if live_rows and not consistent:
                await _reply(message, CANCEL_TARGET_MISSING_TEXT)
                return {HANDLED: True, SUPPRESS_WRITER: True,
                        REASON: REASON_INVALID_TARGET}
        else:
            consistent = live_rows
        if consistent:
            chosen = consistent[0]
            # The explicit kind is a formal constraint, not a hint: a row that
            # contradicts it (a free task named as ``shop_order`` or an order
            # named as ``free_task``) is a contradictory plan and is refused
            # before any side effect.
            if not _kind_matches(chosen):
                await _reply(message, CANCEL_TARGET_MISSING_TEXT)
                return {HANDLED: True, SUPPRESS_WRITER: True,
                        REASON: REASON_INVALID_TARGET}
        else:
            # The referenced obligation exists and is owned but is not a live
            # cancellable target. Report its actual state so the answer is
            # truthful instead of cancelling a different live row or inventing
            # a historical claim.
            history = referenced[0]
            if not _cancellable(history):
                await _reply(message, CANCEL_TARGET_MISSING_TEXT)
                return {HANDLED: True, SUPPRESS_WRITER: True,
                        REASON: REASON_INVALID_TARGET}
            state = str(getattr(history, "state", "") or "")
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
            await _reply(message, CANCEL_TARGET_MISSING_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "needs_clarification"}
    elif obligation_ref or order_ref:
        # The explicit reference is not an owned directive at all. Distinguish
        # "nothing active" from "this reference is not a live target" using the
        # scoped, source-filtered live query; either branch has no side effect.
        try:
            live = await _md.list_live_obligations(
                db, chat_id=chat_id, owner_user_id=owner)
        except Exception:
            logger.warning("[free-task] cancel lookup failed | chat=%s",
                           chat_id, exc_info=True)
            await _reply(message, CANCEL_FAILED_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "cancel_lookup_failed"}
        if not live:
            await _reply(message, CANCEL_NONE_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "no_active_task"}
        await _reply(message, CANCEL_TARGET_MISSING_TEXT)
        return {HANDLED: True, SUPPRESS_WRITER: True,
                REASON: "needs_clarification"}
    else:
        # No explicit reference: the scoped, source-filtered live query is the
        # store-level contract (never a bounded directive list with a Python
        # post-filter). When several obligations remain, the request is
        # genuinely ambiguous: ask, and never pick the newest row.
        try:
            live = await _md.list_live_obligations(
                db, chat_id=chat_id, owner_user_id=owner)
        except Exception:
            logger.warning("[free-task] cancel lookup failed | chat=%s",
                           chat_id, exc_info=True)
            await _reply(message, CANCEL_FAILED_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "cancel_lookup_failed"}
        if not live and not explicit_target:
            # Bare ``service_action=cancel`` with nothing live: the release
            # contract. The historical row is a FACT, not an answer: report the
            # structured state (no active + last state) and let the model phrase
            # honestly whether this means "already cancelled" or "none active".
            # The Writer is NOT suppressed and no fixed phrase is sent; the
            # previous "any cancelled row ever" precedence made the no-active
            # answer unreachable after the first cancellation (F1).
            latest = None
            try:
                latest = await _md.latest_directive_for_source(
                    db, scope_key=scope, owner_user_id=owner,
                    source_kind=_md.SOURCE_FREE,
                    states=tuple(_md.TERMINAL_STATES))
            except Exception:
                latest = None
            state = {
                "outcome": "no_active_task",
                "reason": "no_live_obligation",
                "active": 0,
                "latest_state": (str(latest.state)
                                 if latest is not None else ""),
                "latest_reason": (str(latest.reason)
                                  if latest is not None else ""),
                "latest_updated_at": (int(latest.updated_at)
                                      if latest is not None else 0),
            }
            return {HANDLED: True, SUPPRESS_WRITER: False,
                    REASON: "no_active_task", CANCEL_STATE: state}
        candidates = [row for row in live if _kind_matches(row)]
        if kind and not candidates and live:
            # The model named a kind that has no live candidate, while other
            # obligations are live: do not silently cancel a different one.
            await _reply(message, CANCEL_TARGET_MISSING_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "needs_clarification"}
        if not candidates:
            # No live obligation of any cancellable kind: that is the honest
            # structural answer for a target that could not be resolved. A
            # cancelled row in history is a fact, not a target; it must not
            # masquerade as "already cancelled" for the current request (F1).
            await _reply(message, CANCEL_NONE_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "no_active_task"}
        if len(candidates) > 1:
            # More than one plausible live obligation and the model did not
            # name one: ask, never pick by position or creation time.
            await _reply(message, CANCEL_AMBIGUOUS_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "needs_clarification"}
        # Exactly one live obligation, but the plan never identified it. It is
        # NOT the target by default: the person may be asking about an
        # obligation that is already terminal or absent (a repeated cancel of
        # an already-cancelled reminder), and silently cancelling the only
        # live row destroys an unrelated task. Nothing is cancelled here; the
        # factual state lets the model ask which obligation is meant (or say
        # honestly that the referenced one is already terminal/absent).
        # The "last record" fact must be the newest TERMINAL free row: the
        # sole live obligation is not history and must never be described as
        # "already not active" to the model (it is the very row the user may
        # mean). ``latest_directive_for_source`` is asked for terminal states
        # only, so an unrelated live row cannot leak into this fact.
        latest = None
        try:
            latest = await _md.latest_directive_for_source(
                db, scope_key=scope, owner_user_id=owner,
                source_kind=_md.SOURCE_FREE,
                states=tuple(_md.TERMINAL_STATES))
        except Exception:
            latest = None
        state = {
            "outcome": OUTCOME_CLARIFY,
            "reason": REASON_NO_EXPLICIT_TARGET,
            "active": len(live),
            "latest_state": (str(latest.state)
                             if latest is not None else ""),
            "latest_reason": (str(latest.reason)
                              if latest is not None else ""),
            "latest_updated_at": (int(latest.updated_at)
                                  if latest is not None else 0),
        }
        return {HANDLED: True, SUPPRESS_WRITER: False,
                REASON: "needs_clarification", CANCEL_STATE: state}
    target = chosen
    result = await _md.cancel_directive(
        db, target.directive_id, expected_generation=target.generation,
        actor_user_id=owner, actor_source="direct_chat",
        reason="user_cancelled", now=now)
    if result.ok and result.directive is not None \
            and result.directive.state == _md.STATE_CANCELLED:
        if result.reason_code == _md.REASON_DIRECTIVE_ALREADY_TARGET:
            # A concurrent cancel won the CAS: the row is genuinely cancelled,
            # but this turn did not perform the stop. Report it honestly.
            await _reply(message, CANCEL_ALREADY_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: "already_cancelled",
                    DIRECTIVE_ID: target.directive_id}
        if target.source_kind == _md.SOURCE_SHOP_ORDER:
            await _finalize_shop_order_cancel(
                target, owner=owner, now=now)
        await _reply(message, await _cancel_done_text(target, chat_id=chat_id))
        logger.info("[free-task] cancelled | chat=%s | directive=%s | "
                    "source=%s | trigger=%s", chat_id, target.directive_id,
                    target.source_kind, (target.trigger or {}).get("kind"))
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
            if retry.reason_code == _md.REASON_DIRECTIVE_ALREADY_TARGET:
                await _reply(message, CANCEL_ALREADY_TEXT)
                return {HANDLED: True, SUPPRESS_WRITER: True,
                        REASON: "already_cancelled",
                        DIRECTIVE_ID: target.directive_id}
            if target.source_kind == _md.SOURCE_SHOP_ORDER:
                await _finalize_shop_order_cancel(
                    target, owner=owner, now=now)
            await _reply(message, await _cancel_done_text(
                target, chat_id=chat_id))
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


def _cancel_state_line(state: dict) -> str:
    """Render the structured no-active state for the model (facts only).

    The model receives the exact execution outcome/state/reason and formulates
    the answer; no user wording is matched and no canned "already cancelled" /
    "none" precedence is applied here. The line explicitly forbids claiming a
    cancellation that did not happen, and labels the historical row as history.
    """
    if not isinstance(state, dict):
        return ""
    outcome = str(state.get("outcome") or "no_active_task")
    reason = str(state.get("reason") or "")
    facts = f"outcome={outcome}"
    if reason:
        facts += f", reason={reason}"
    latest_state = str(state.get("latest_state") or "")
    if outcome == OUTCOME_CLARIFY:
        # The request named no concrete obligation: nothing was cancelled.
        # The model gets the facts and asks which obligation is meant, or
        # answers honestly that the referenced one is not active.
        active = state.get("active")
        try:
            active_text = int(active or 0)
        except (TypeError, ValueError):
            active_text = 0
        head = (f"бесплатные поручения: отмена НЕ выполнена — в плане не названо "
                f"конкретное поручение ({facts}); активных сейчас "
                f"{active_text}; назови активные из блока АКТИВНЫЕ ПОРУЧЕНИЯ и "
                "спроси, какое именно отменить, либо честно скажи, что "
                "подходящего активного поручения нет; не утверждай, что отмена "
                "выполнена")
        if latest_state and latest_state not in _md.LIVE_STATES:
            # Only a terminal row may be called a historical record; a live
            # state here would contradict the active count above.
            label = _CANCEL_STATE_LABELS.get(latest_state, latest_state)
            head += ("; последнее бесплатное поручение — "
                     f"{label} (историческая запись, не активное поручение)")
        return head + "."
    head = (f"бесплатные поручения: активных сейчас нет ({facts}); "
            "не утверждай, что отмена только что выполнена")
    if latest_state:
        label = _CANCEL_STATE_LABELS.get(latest_state, latest_state)
        return (head + "; последнее бесплатное поручение — "
                f"{label} (историческая запись, не активное поручение).")
    return head + "; бесплатных поручений в истории этого чата нет."


def _deliver_steps(task, plan) -> list[dict]:
    reply_to = getattr(plan, "target_message_id", None)
    reply = ({"reply_to": int(reply_to)}
             if isinstance(reply_to, int) and not isinstance(reply_to, bool)
             and reply_to > 0 else {})
    texts = list(getattr(task, "parts", ()) or ())
    if not texts and str(getattr(task, "text", "") or "").strip():
        texts = [str(task.text)]
    steps = [{"action": "deliver", "text": text, **reply} for text in texts]
    # Structural normalization shared with the shop planner: two identical
    # deliver steps are the same message, never an extra repetition. A repeated
    # action belongs to the interval trigger and its ``repeat`` total.
    return _md.dedupe_identical_delivery_steps(steps)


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
    """Derive declared tools from plan capabilities and the canonical registry.

    First reuses the deterministic capability → step derivation, then extends
    with declared capability→tool mappings from ``direct_capabilities`` for
    capabilities whose model-chosen arguments arrive in the tool loop.  Every
    candidate must be actively announced and pass the existing action-policy
    free-tool classification; unknown/inactive/forbidden tools fail closed.
    """
    names: list[str] = []
    active = {str(t or "").strip() for t in (active_tools or ())}
    try:
        from services import direct_execution
        steps, _ = direct_execution.derive_simple_steps(
            plan, query=str(goal or ""), announced=tuple(active_tools or ()),
            required_caps=tuple(capabilities or ()))
        for step in steps:
            tool = str(step.get("tool") or "").strip()
            if tool and _md.is_free_loop_tool(tool) and tool not in names:
                names.append(tool)
    except Exception:
        logger.debug("[free-task] step derivation failed", exc_info=True)
    try:
        from services import direct_capabilities as _dc
        for raw_cap in capabilities or ():
            cap = str(raw_cap or "").strip().lower()
            if not cap:
                continue
            candidates: list[str] = []
            for tool in _dc.CAPABILITY_TOOLS.get(cap, ()) or ():
                name = str(tool or "").strip()
                if not name:
                    continue
                candidates.append(name)
                companion = getattr(
                    _dc, "DISCOVERY_COMPANIONS", {}).get(name)
                if companion:
                    candidates.append(str(companion))
            for name in candidates:
                if not name or name in names:
                    continue
                if active and name not in active:
                    continue
                if not active:
                    continue
                if _md.is_free_loop_tool(name):
                    names.append(name)
    except Exception:
        logger.debug("[free-task] capability registry lookup failed",
                     exc_info=True)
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
        str(getattr(task, "target_message_id", "") or ""),
        str(getattr(task, "target_user_id", "") or ""),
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
        cancel_result = await _cancel_free_plan(
            message, plan, chat_id=int(chat_id), now=ts)
        state = cancel_result.get(CANCEL_STATE)
        if isinstance(state, dict):
            # The Writer receives the factual state through the existing plan
            # block; it formulates the answer instead of a frozen phrase.
            try:
                plan.free_task_cancel_state = _cancel_state_line(state)
            except Exception:
                logger.debug("[free-task] cancel state attach failed",
                             exc_info=True)
        return cancel_result
    if task is None or not bool(getattr(task, "needed", False)):
        return {HANDLED: False, REASON: "not_free_task"}
    if snapshot is None:
        try:
            from services import chat_clock
            snapshot = await chat_clock.snapshot(chat_id)
        except Exception:
            snapshot = None
    trigger, limits, recurring, due, indefinite = _trigger_and_limits(
        task, snapshot, now=ts)
    if trigger is None:
        return {HANDLED: False, REASON: "invalid_due"}
    steps = await build_steps(
        task, plan, chat_id=chat_id,
        goal=str(getattr(task, "goal", "") or ""))
    if not steps:
        return {HANDLED: False, REASON: "no_executable_steps"}
    if recurring and getattr(task, "repeat", None) is not None:
        # ``repeat`` is the user's TOTAL number of deliveries, and each
        # interval run executes every step. After identical-step dedupe, more
        # than one distinct deliver step would silently multiply repeat ×
        # parts (e.g. two different messages × "всего 2 раза" = 4 sends).
        # That is ambiguous: ask before creating any durable send. An
        # indefinite series has no total count to multiply, so several
        # distinct messages in one occurrence are the plan itself.
        deliver_steps = [
            step for step in steps
            if isinstance(step, dict)
            and str(step.get("action") or "") == "deliver"]
        if len(deliver_steps) > 1:
            logger.warning(
                "[free-task] ambiguous recurring plan | chat=%s | "
                "deliver_steps=%d | repeat=%s; clarifying",
                chat_id, len(deliver_steps), getattr(task, "repeat", None))
            await _reply(message, FREE_TASK_AMBIGUOUS_TEXT)
            return {HANDLED: True, SUPPRESS_WRITER: True,
                    REASON: REASON_AMBIGUOUS_PLAN}
    targets: dict = {}
    target_message = getattr(task, "target_message_id", None)
    if isinstance(target_message, int) and not isinstance(target_message, bool) \
            and target_message > 0:
        targets["reply_to_message_id"] = int(target_message)
    target_user = getattr(task, "target_user_id", None)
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
        steps=steps, trigger=trigger, limits=limits, indefinite=indefinite,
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
    "submit_plan", "render_active_obligations", "HANDLED", "DEFERRED",
    "IMMEDIATE", "SUPPRESS_WRITER",
    "DIRECTIVE_ID", "REASON", "CANCEL_DONE_TEXT", "CANCEL_ALREADY_TEXT",
    "CANCEL_NONE_TEXT", "CANCEL_COMPLETED_TEXT", "CANCEL_INACTIVE_TEXT",
    "CANCEL_FAILED_TEXT", "CANCEL_STATE", "REASON_AMBIGUOUS_PLAN",
    "REASON_INVALID_TARGET", "FREE_TASK_AMBIGUOUS_TEXT",
    "CANCEL_AMBIGUOUS_TEXT", "CANCEL_TARGET_MISSING_TEXT",
]
