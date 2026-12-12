"""EPIC-LIVING-PERSONALITY §6 — real universal-task shop effect.

A purchased task is a durable managed directive (v54), not a second scheduler
and not a table of hardcoded phrases.  The order payload carries the user's
free text plus the typed plan produced by the existing LLM/action runtime
*before* checkout (the human preview is that plan).  This module validates the
plan through the already-reviewed directive engine and materializes it with the
same ``paid_directive`` grant the shop already issued.

The optional ``compiler`` seam exists for callers that provide only free text.
It must use the existing action runtime; this module never pattern-matches
phrases or ships a scenario table.  When no plan/compiler is available the
order fails honestly with ``task_plan_required`` before any side effect.

Execution itself is done by ``DirectiveRunner`` in ``bot.py``: at/interval/event
triggers, multi-step tool calls, deliveries, checkpoints, cancellation, grant
revocation and emergency stop are all engine behaviour.  This module only adds
the shop-to-directive bridge.

Creating the directive is *not* a delivery (the owner's rule: a successful plan
is not a successful execution).  The handler therefore returns
``pending:directive:<id>``: the shop worker keeps the order ``executing`` and
the actual transition to ``delivered`` happens only after the directive's first
occurrence really executed (see ``ShopOrderExecuteWorker.settle_directive``).
"""
from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Awaitable, Callable, Mapping, Protocol

from services import managed_directives
from services import schedule_calendar
from services import shop_catalog
from services.shop_catalog import AuthorizationSource, ProductKey
from services.shop_execution import (
    CHECKPOINT_EFFECT_PENDING_PREFIX,
    CHECKPOINT_EFFECT_PRODUCED_PREFIX,
    PENDING_RESULT_PREFIX,
    ShopEffectFailed,
)
from services.shop_orders import Order, OrderStatus
from services.shop_task_plan import (
    PlanClarificationRequired,
    count_scheduled_runs,
)

logger = logging.getLogger(__name__)

CHAT_REQUIRED = "chat_required"
TARGET_MISSING = "target_missing"
PLAN_REQUIRED = "task_plan_required"
PLAN_INVALID = "task_plan_invalid"
COMPILER_FAILED = "task_compiler_failed"
#: The plan needs a parameter only the user knows (addressee/time/duration).
#: Nothing is created; paid orders settle through the existing refund path.
PARAMETERS_REQUIRED = "task_parameters_required"
PAYMENT_REQUIRED = "payment_required"
DIRECTIVE_FAILED = "directive_failed"
SESSION_TERMINAL = "task_directive_terminal"
#: The frozen plan's schedule no longer fits the accepted run count because a
#: confirmation/payment/materialization delay consumed a slot and the deadline
#: is an explicit user bound. The effect fails (no false delivered); the
#: existing settlement refunds. A changed-terms re-confirmation flow is a panel
#: concern and is proposed separately.
SCHEDULE_STALE = "task_schedule_unreachable"
EFFECT_REF_PREFIX = "directive:"
#: Bounded liveness hint for the shop worker: one plan-compiler LLM call can
#: legitimately exceed the global 30 s worker timeout.  The hint only extends
#: the worker's wait; it is not a model/instruction quota.
TASK_EFFECT_TIMEOUT_SECONDS = 240.0


class TaskPlanCompiler(Protocol):
    async def __call__(self, *, order: Order, text: str) -> Mapping | None: ...


Compiler = Callable[..., Awaitable[Mapping | None]]


def _now_ts(now: datetime | None = None) -> float:
    return (now or datetime.now(timezone.utc)).timestamp()


def _target(order: Order) -> dict:
    quote = order.quote
    terms = quote.terms if quote is not None and isinstance(
        quote.terms, Mapping) else {}
    target = terms.get("target")
    result = dict(target) if isinstance(target, Mapping) else {}
    # SHOP-CONFLICT-MODEL-01 (D4 seam): the checkout preflight may freeze the
    # validated plan separately from the user payload.  The effect must reuse
    # that exact plan instead of compiling a second one after payment.
    plan = terms.get("plan")
    if isinstance(plan, Mapping):
        result.setdefault("plan", dict(plan))
    return result


def _free_text(order: Order) -> str:
    text = _target(order).get("text")
    if not isinstance(text, str) or not text.strip():
        raise ShopEffectFailed(TARGET_MISSING)
    return text


def _plan_from_target(target: Mapping) -> dict | None:
    plan = target.get("plan")
    if isinstance(plan, Mapping):
        return dict(plan)
    # Callers may flatten the plan into the target itself.
    if "steps" in target and "trigger" in target:
        return dict(target)
    return None


def _int_ts(value) -> int | None:
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        moment = value if value.tzinfo else value.replace(tzinfo=timezone.utc)
        return int(moment.timestamp())
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _assert_authorized(order: Order) -> None:
    quote = order.quote
    if quote is None:
        raise ShopEffectFailed(PAYMENT_REQUIRED)
    if quote.authorization_source is AuthorizationSource.STARS \
            and order.payment is None:
        raise ShopEffectFailed(PAYMENT_REQUIRED)
    if order.status is not OrderStatus.EXECUTING:
        raise ShopEffectFailed("order_not_executing")


def _grid_slots(trigger: Mapping, *, anchor: int, first: int | None,
                limit: int) -> list[int]:
    """The first ``limit`` runtime grid slots from ``first`` (inclusive).

    The trigger's own ``until`` is stripped: the caller controls the horizon by
    ``limit`` (reachability) or supplies the new bound (re-anchoring). Keeping
    the old ``until`` would cap a re-anchored grid at the old deadline.
    """
    grid = {key: value for key, value in trigger.items() if key != "until"}
    slots: list[int] = []
    slot = first
    kind = str(trigger.get("kind") or "")
    while slot is not None and len(slots) < int(limit):
        slots.append(int(slot))
        if kind == managed_directives.TRIGGER_INTERVAL:
            slot = schedule_calendar.next_interval_slot(
                grid, after=int(slot), anchor=int(anchor))
        else:
            slot = schedule_calendar.next_occurrence(grid, int(slot))
    return slots


def _first_grid_slot(trigger: Mapping, *, anchor: int,
                     not_before: int) -> int | None:
    grid = {key: value for key, value in trigger.items() if key != "until"}
    kind = str(trigger.get("kind") or "")
    if kind == managed_directives.TRIGGER_INTERVAL:
        return schedule_calendar.first_interval_slot(
            grid, not_before=int(not_before), anchor=int(anchor))
    return schedule_calendar.first_occurrence(
        grid, not_before=int(not_before))


def _reconcile_materialized_schedule(trigger: Mapping, limits: Mapping,
                                     starts_at: int | None, *, now: int
                                     ) -> tuple[int | None, int | None, str]:
    """Keep the accepted run count valid across a materialization delay.

    The plan was validated against its preview anchor. If confirmation, payment
    or execution is delayed past the first grid slot, the runtime's next slot
    moves forward and the trigger's own ``until`` can no longer fit all
    ``max_runs`` runs — the preview promised N but the directive would complete
    after fewer (R4-F3 delayed-confirmation false-delivered).

    * no requested count, or no own ``until`` -> the runtime already runs
      exactly ``max_runs`` (no deadline truncates it); nothing to reconcile.
    * still reachable -> unchanged.
    * unreachable and the deadline is *derived* (exactly the last requested
      slot from the preview anchor) -> re-anchor the grid to the materialization
      instant and move that derived deadline to the new last slot. The accepted
      count and interval are preserved; only absolute times shift by the delay.
    * unreachable and the deadline is an *explicit* user bound -> never extend
      it; return ``SCHEDULE_STALE`` so the effect fails instead of delivering
      fewer runs as if the promise held.

    Returns ``(starts_at, until, error)``; ``error`` is ``""`` on success.
    """
    kind = str(trigger.get("kind") or "")
    max_runs = _int_ts((limits or {}).get("max_runs"))
    until = _int_ts(trigger.get("until"))
    if kind not in (managed_directives.TRIGGER_INTERVAL,
                    managed_directives.TRIGGER_CALENDAR):
        return starts_at, until, ""
    if max_runs is None or until is None:
        return starts_at, until, ""
    reachable = count_scheduled_runs(
        trigger, starts_at=starts_at, now=int(now), until=until,
        max_runs=max_runs)
    if reachable >= int(max_runs):
        return starts_at, until, ""
    if starts_at is None:
        # No explicit preview anchor: the schedule is anchored to the
        # materialization instant, so a short ``until`` is an intrinsic bound,
        # not a delayed-confirmation truncation. Keep it (the effect preview
        # already shows the effective count).
        return starts_at, until, ""
    # The delay ate a slot. Classify the deadline against the preview anchor.
    plan_anchor = int(starts_at)
    plan_first = _first_grid_slot(trigger, anchor=plan_anchor,
                                  not_before=plan_anchor - 1)
    preview_slots = _grid_slots(trigger, anchor=plan_anchor, first=plan_first,
                                limit=int(max_runs))
    derived_until = (preview_slots[-1]
                     if len(preview_slots) == int(max_runs) else None)
    if derived_until is not None and int(until) < int(derived_until):
        # Explicit earlier deadline: the user bounded the schedule before the
        # requested count. Keep it; the runtime stops honestly at the user's
        # own bound and the effect preview shows the effective count.
        return starts_at, until, ""
    if derived_until is None or int(until) != int(derived_until):
        # No provable derived deadline, or an explicit later deadline the delay
        # can no longer satisfy: never extend it; fail honestly.
        return starts_at, until, SCHEDULE_STALE
    # Coherent at preview, broken by the delay: re-anchor to the materialization
    # instant and move the derived deadline to the new last slot.
    new_anchor = int(now)
    new_first = _first_grid_slot(trigger, anchor=new_anchor,
                                 not_before=new_anchor + 1)
    new_slots = _grid_slots(trigger, anchor=new_anchor, first=new_first,
                            limit=int(max_runs))
    if len(new_slots) < int(max_runs):
        return starts_at, until, SCHEDULE_STALE
    return new_slots[0], new_slots[-1], ""


def trigger_label(trigger: Mapping | None) -> str:
    trig = trigger if isinstance(trigger, Mapping) else {}
    kind = str(trig.get("kind") or "")
    if kind == managed_directives.TRIGGER_AT:
        at = _int_ts(trig.get("at"))
        if at is not None:
            return datetime.fromtimestamp(
                at, tz=timezone.utc).strftime("%d.%m.%Y %H:%M UTC")
        return "В назначенный срок"
    if kind == managed_directives.TRIGGER_INTERVAL:
        every = _int_ts(trig.get("every")) or 0
        if trig.get("weekdays"):
            return schedule_calendar.describe_trigger(trig)
        return f"Повтор каждые {every} с"
    if kind == managed_directives.TRIGGER_CALENDAR:
        return schedule_calendar.describe_trigger(trig) \
            or "Календарное расписание"
    if kind == managed_directives.TRIGGER_EVENT:
        event = trig.get("event") or "*"
        return f"По событию: {event}"
    return "Однократно"


def _planned_message_count(plan) -> int:
    """How many messages a typed plan will publish (0 when not a deliver plan).

    This is a disclosure for the existing purchase confirmation, not a limit:
    a one-item ``deliver`` is one message, a list is one message per item. A
    ``loop`` answer's length is only known after generation and is not guessed.
    """
    steps = plan.get("steps") if isinstance(plan, Mapping) else None
    count = 0
    for step in steps or ():
        if not isinstance(step, Mapping):
            continue
        if str(step.get("action") or "") != "deliver":
            continue
        text = step.get("text")
        count += len(text) if isinstance(text, (list, tuple)) else 1
    return count


def preview(order: Order, plan: Mapping | None = None) -> dict:
    """Human preview: what, who, when, end condition, price, conditions."""
    quote = order.quote
    target = _target(order)
    source = str(target.get("text") or "")
    chosen = plan if isinstance(plan, Mapping) else {}
    plan_preview = chosen.get("preview") if isinstance(
        chosen.get("preview"), Mapping) else {}
    trigger = chosen.get("trigger") if isinstance(
        chosen.get("trigger"), Mapping) else {}
    limits = chosen.get("limits") if isinstance(
        chosen.get("limits"), Mapping) else {}
    targets = chosen.get("targets") if isinstance(
        chosen.get("targets"), Mapping) else {}
    expires = _int_ts(chosen.get("expires_at"))
    until = _int_ts(trigger.get("until"))
    term_end = expires if expires is not None else until
    duration = int(quote.duration_seconds) if quote is not None else 0
    price = int(quote.actual_price_xtr) if quote is not None else 0
    addressed = bool(targets.get("addressed_user_id")
                     or targets.get("user_id"))
    who = plan_preview.get("who")
    if not who:
        # No technical IDs in the human preview: a participant addressed by
        # numeric id is described as a participant, never as `12345`.
        who = "Участник" if addressed else "В этом чате"
    starts = _int_ts(chosen.get("starts_at"))
    if starts is None and quote is not None:
        starts = _int_ts(getattr(quote, "frozen_at", None))
    indefinite = bool(chosen.get("indefinite") or trigger.get("indefinite"))
    max_runs = limits.get("max_runs")
    effective = None
    if max_runs and not indefinite:
        # The effective volume is the runs the frozen schedule will actually
        # execute (bounded by the trigger's own ``until`` and ``max_runs``),
        # never the bare requested count. This is the same formal count the
        # planner validates, so "promised N" and "delivers N" cannot drift.
        effective = count_scheduled_runs(
            trigger, starts_at=starts,
            now=int(datetime.now(timezone.utc).timestamp()),
            until=until, max_runs=max_runs)
    if indefinite:
        # A truly open-ended task has no end date/sentinel; its term is the
        # user's own cancellation. The directive engine persists this as an
        # indefinite row (NULL expiry), never as a huge fake date.
        term_end = None
        end_condition = "Бессрочно, до отмены"
    elif effective is not None and int(effective) < int(max_runs):
        # The schedule's own ``until`` ends before the requested count; show
        # the real number, never the unachievable promise.
        end_condition = f"Не более {effective} запусков (срок)"
    else:
        end_condition = str(
            plan_preview.get("end")
            or (f"До {datetime.fromtimestamp(term_end, tz=timezone.utc):%d.%m.%Y %H:%M UTC}"
                if term_end else
                (f"Не более {max_runs} запусков"
                 if max_runs else "По завершении шагов")))
    if effective is not None:
        count = int(effective)
        if count > 1:
            cadence = schedule_calendar.describe_trigger(trigger)
            label = (f"{cadence}, ожидаемо {count} запусков"
                     if cadence else f"ожидаемо {count} запусков")
        else:
            label = ""
        estimate = {"count": count, "label": label}
    else:
        estimate = schedule_calendar.estimate_runs(
            trigger, starts_at=starts, expires_at=term_end,
            indefinite=indefinite, max_runs=max_runs)
    view = {
        "product": ProductKey.TASK.value,
        "what": str(plan_preview.get("what") or source),
        "who": str(who),
        "when": str(plan_preview.get("when") or trigger_label(trigger)),
        "end_condition": end_condition,
        "price_xtr": price,
        "term_seconds": duration,
        "conditions": (
            "Исполнение идёт существующим планировщиком; отмена и аварийная "
            "остановка прекращают будущие шаги. Отзыв полномочий "
            "останавливает исполнение."),
    }
    # §7 scale estimate: presentation only, never a cap or a price change.
    if int(estimate.get("count") or 0) > 1:
        view["estimate"] = str(estimate.get("label") or "")
    planned_messages = _planned_message_count(chosen)
    if planned_messages > 1:
        # The purchase confirmation states the real planned volume; there is
        # no hidden cap and no silent shortening of the sequence.
        view["message_count"] = planned_messages
    return view


async def _directive_for_order(db, order: Order):
    ref = str(order.execution_ref or "")
    # ``pending:directive:<id>`` is the honest "plan created, not delivered"
    # reference the shop worker attaches while the directive is scheduled.
    for prefix in (PENDING_RESULT_PREFIX,
                   CHECKPOINT_EFFECT_PENDING_PREFIX):
        if ref.startswith(prefix):
            ref = ref[len(prefix):]
    if ref.startswith(EFFECT_REF_PREFIX):
        directive = await managed_directives.get_directive(
            db, ref[len(EFFECT_REF_PREFIX):])
        if directive is not None:
            return directive
    # The order id is the durable link.  During a cancellation race the
    # execution_ref is still unbound and the chat may already hold hundreds of
    # older directives, so a bounded oldest-first chat lookup would miss the
    # just-created row (BLK-R4-01).  Prefer a live row, then the newest one.
    directives = await managed_directives.list_by_order(db, order.order_id)
    for directive in directives:
        if directive.state in managed_directives.LIVE_STATES:
            return directive
    return directives[0] if directives else None


def pending_ref(directive_id: str) -> str:
    """Reference for a materialized but not yet executed task directive."""
    return f"{PENDING_RESULT_PREFIX}{EFFECT_REF_PREFIX}{directive_id}"


class TaskEffect:
    """Effect handler + cancellation for ``ProductKey.TASK``."""

    def __init__(self, *, db, compiler: Compiler | None = None,
                 overrides=None, now_fn=None, order_reader=None):
        self._db = db
        self._compiler = compiler
        self._overrides = overrides
        self._now = now_fn or (lambda: datetime.now(timezone.utc))
        # Re-read the durable order around plan compilation (up to 240 s) so a
        # panel cancellation cannot be outrun by a stale EXECUTING snapshot.
        self._order_reader = order_reader

    async def _fresh_order(self, order: Order) -> Order:
        reader = self._order_reader
        if reader is None:
            return order
        try:
            fresh = reader(order.order_id)
            if hasattr(fresh, "__await__"):
                fresh = await fresh
        except Exception:      # noqa: BLE001 — stale snapshot is the fallback
            logger.warning("[shop-task] order re-read failed | order=%s",
                           order.order_id, exc_info=True)
            return order
        return fresh if isinstance(fresh, Order) else order

    async def _resolve_plan(self, order: Order, text: str) -> dict:
        plan = _plan_from_target(_target(order))
        compiled_attempted = False
        if plan is None and self._compiler is not None:
            compiled_attempted = True
            try:
                compiled = await self._compiler(order=order, text=text)
            except PlanClarificationRequired as exc:
                # A genuinely missing user parameter is not a plan defect and
                # must never be guessed: fail before any side effect with the
                # exact parameter. The failure reason keeps the parameter for
                # a caller/panel follow-up; the financial settlement stays
                # fail-closed (paid → refund, free → cancel).
                logger.info("[shop-task] plan needs a user parameter | "
                            "order=%s | parameter=%s", order.order_id,
                            exc.parameter)
                raise ShopEffectFailed(
                    f"{PARAMETERS_REQUIRED}:{exc.parameter or 'other'}")
            except Exception:      # noqa: BLE001 — compiler failure is honest
                logger.warning("[shop-task] compiler failed | order=%s",
                               order.order_id, exc_info=True)
                raise ShopEffectFailed(COMPILER_FAILED)
            plan = dict(compiled) if isinstance(compiled, Mapping) else None
        if plan is None:
            # A configured compiler that could not produce a valid plan is a
            # different, honest outcome from "no plan was supplied at all".
            raise ShopEffectFailed(
                COMPILER_FAILED if compiled_attempted else PLAN_REQUIRED)
        return plan

    async def handler(self, order: Order, *, grant_id: str, job_id: str,
                      action_key: str, resume_cursor: str = "",
                      checkpoint=None) -> str:
        del job_id, action_key
        order = await self._fresh_order(order)
        if order.product_key is not ProductKey.TASK:
            raise ShopEffectFailed("wrong_product")
        if order.chat_id is None:
            raise ShopEffectFailed(CHAT_REQUIRED)
        _assert_authorized(order)
        text = _free_text(order)
        # Restart/idempotency: a plan compiled from free text is not
        # deterministic.  If this order already materialized a directive, a
        # retry must return it verbatim instead of compiling a second plan.
        existing = await _directive_for_order(self._db, order)
        if existing is not None:
            # A materialized plan is not a delivery.  Even when the directive
            # already reached a terminal state, the shop settlement owns the
            # honest order outcome (delivered if an occurrence really ran,
            # refunded otherwise); blindly failing here could refund a task
            # whose message was already delivered before a crash.
            return pending_ref(existing.directive_id)
        plan = await self._resolve_plan(order, text)
        steps = plan.get("steps")
        trigger = plan.get("trigger")
        if not isinstance(steps, (list, tuple)) or not steps \
                or not isinstance(trigger, Mapping):
            raise ShopEffectFailed(PLAN_INVALID)
        limits = plan.get("limits") if isinstance(
            plan.get("limits"), Mapping) else {}
        targets = dict(plan.get("targets") or {}) if isinstance(
            plan.get("targets"), Mapping) else {}
        target = _target(order)
        for key in ("addressed_user_id", "reply_to_message_id", "user_id"):
            if key in target and key not in targets:
                targets[key] = target[key]
        targets.setdefault("kind", "shop_task")
        targets.setdefault("order_id", order.order_id)
        targets.setdefault("source_text", text)
        expires_at = _int_ts(plan.get("expires_at"))
        if expires_at is None:
            expires_at = _int_ts(target.get("expires_at"))
        starts_at = _int_ts(plan.get("starts_at"))
        if starts_at is None:
            starts_at = _int_ts(target.get("starts_at"))
        indefinite = bool(plan.get("indefinite")
                          or trigger.get("indefinite"))
        if not indefinite:
            # R4-F3: a confirmation/payment/materialization delay must not
            # silently truncate the accepted run count. Revalidate against the
            # actual materialization instant; a derived deadline is preserved by
            # re-anchoring, while an explicit deadline that can no longer fit
            # the promised runs fails honestly (no false delivered).
            new_starts, new_until, schedule_error = \
                _reconcile_materialized_schedule(
                    trigger, limits, starts_at,
                    now=int(_now_ts(self._now())))
            if schedule_error:
                logger.info("[shop-task] stale materialized schedule | "
                            "order=%s | %s", order.order_id, schedule_error)
                raise ShopEffectFailed(schedule_error)
            if new_starts != starts_at \
                    or new_until != _int_ts(trigger.get("until")):
                logger.info("[shop-task] schedule re-anchored at "
                            "materialization | order=%s | starts=%s | "
                            "until=%s", order.order_id, new_starts, new_until)
                starts_at = new_starts
                if new_until is not None:
                    trigger = dict(trigger, until=int(new_until))
                    plan["trigger"] = trigger
                plan["starts_at"] = starts_at
        targets["preview"] = preview(order, plan)
        if indefinite:
            # An explicit open-ended plan is durable (NULL expiry), never a
            # huge sentinel date and never a finite term. Contradictory
            # finite bounds are not silently converted into an indefinite
            # obligation; the planner must not emit both.
            if expires_at is not None or _int_ts(trigger.get("until")) \
                    or _int_ts(limits.get("max_runs")):
                raise ShopEffectFailed(PLAN_INVALID)
            if str(trigger.get("kind") or "") not in (
                    managed_directives.TRIGGER_INTERVAL,
                    managed_directives.TRIGGER_CALENDAR):
                raise ShopEffectFailed(PLAN_INVALID)
            expires_at = None
        # P2: an ``at`` directive must stay valid past its own due instant.  A
        # frozen/legacy plan may carry no bound (or a colliding one), so the
        # execution window is applied here too, not only in the compiler.
        elif str(trigger.get("kind") or "") == managed_directives.TRIGGER_AT:
            at = _int_ts(trigger.get("at"))
            if at is not None:
                floor = at + int(
                    managed_directives.AT_TRIGGER_GRACE_SECONDS)
                expires_at = floor if expires_at is None \
                    else max(int(expires_at), floor)
        # Fencing after the (potentially 240 s) compiler: a panel cancel must
        # not leave a live directive behind.
        order = await self._fresh_order(order)
        if order.status is not OrderStatus.EXECUTING:
            raise ShopEffectFailed("order_not_executing")
        # The paid-term grant is issued before the typed plan exists; keep it
        # valid for the directive's whole (bounded) life. Only the expiry is
        # extended — scope/capabilities/state/generation are untouched, and a
        # revoked/expired grant is never resurrected.
        if expires_at is not None:
            try:
                from services import action_grants as grants
                if await grants.extend_grant_expiry(
                        self._db, grant_id,
                        not_before=int(expires_at),
                        now=_now_ts(self._now())):
                    logger.info("[shop-task] grant expiry extended to the "
                                "directive bound | grant=%s | until=%s",
                                grant_id, expires_at)
            except Exception:      # noqa: BLE001 — creation still validates
                logger.warning("[shop-task] grant expiry extension failed | "
                               "grant=%s", grant_id, exc_info=True)
        quote = order.quote
        result = await managed_directives.create_directive(
            self._db,
            owner_user_id=order.buyer_user_id,
            chat_id=int(order.chat_id),
            steps=list(steps),
            trigger=dict(trigger),
            grant_id=grant_id,
            source_text=text,
            source_kind=managed_directives.SOURCE_SHOP_ORDER,
            order_id=order.order_id,
            limits=dict(limits),
            targets=targets,
            starts_at=starts_at,
            expires_at=expires_at,
            indefinite=indefinite,
            idempotency_key=(
                f"shop-task:{order.order_id}:"
                f"{quote.revision if quote is not None else 1}"),
            actor_source="shop",
            now=_now_ts(self._now()),
        )
        if not result.ok or result.directive is None:
            reason = result.reason_code or DIRECTIVE_FAILED
            if reason == managed_directives.REASON_DIRECTIVE_UNBOUNDED:
                reason = PLAN_INVALID
            raise ShopEffectFailed(reason)
        directive = result.directive
        if directive.state != managed_directives.STATE_ACTIVE:
            # A directive just created is active; if this process observes a
            # different state the settlement still owns the order outcome.
            return pending_ref(directive.directive_id)
        # Post-create fence: a cancel landing between the pre-check and create
        # must stop the directive immediately; delivery will never be recorded
        # for a CANCELLED order and the task would otherwise fire later.
        fenced = await self._fresh_order(order)
        if fenced.status is not OrderStatus.EXECUTING:
            try:
                await managed_directives.cancel_directive(
                    self._db, directive.directive_id,
                    actor_source="shop", reason="order_not_executing",
                    now=_now_ts(self._now()))
            except Exception:      # noqa: BLE001 — best-effort compensation
                logger.warning("[shop-task] post-create fence cleanup failed | "
                               "directive=%s", directive.directive_id,
                               exc_info=True)
            raise ShopEffectFailed("order_not_executing")
        if checkpoint is not None:
            saved = await checkpoint(
                f"{CHECKPOINT_EFFECT_PRODUCED_PREFIX}{directive.directive_id}")
            if not saved:
                try:
                    await managed_directives.cancel_directive(
                        self._db, directive.directive_id,
                        actor_source="shop", reason="checkpoint_unwritable",
                        now=_now_ts(self._now()))
                except Exception:      # noqa: BLE001 — best effort
                    logger.warning("[shop-task] checkpoint rollback failed | "
                                   "directive=%s", directive.directive_id,
                                   exc_info=True)
                raise ShopEffectFailed("checkpoint_unwritable")
            # The panel can cancel while the worker persists the produced
            # checkpoint. The last fence must run after it, otherwise the
            # directive stays live on a CANCELLED order.
            after = await self._fresh_order(order)
            if after.status is not OrderStatus.EXECUTING:
                try:
                    await managed_directives.cancel_directive(
                        self._db, directive.directive_id,
                        actor_source="shop", reason="order_not_executing",
                        now=_now_ts(self._now()))
                except Exception:      # noqa: BLE001 — best-effort compensation
                    logger.warning("[shop-task] post-checkpoint fence cleanup "
                                   "failed | directive=%s",
                                   directive.directive_id, exc_info=True)
                raise ShopEffectFailed("order_not_executing")
        logger.info("[shop-task] planned | order=%s | directive=%s | "
                    "trigger=%s | steps=%s", order.order_id,
                    directive.directive_id, trigger.get("kind"),
                    len(directive.steps))
        return pending_ref(directive.directive_id)

    async def session_live(self, order: Order, *, now: datetime | None = None
                           ) -> bool:
        """Есть ли у доставленного поручения ещё живая directive.

        Разовое/отложенное поручение имеет ``quote.duration_seconds == 0``,
        но его directive может быть active и сработать позже. Именно она, а не
        срок заказа, определяет, нужно ли показывать остановку.
        """
        directive = await _directive_for_order(self._db, order)
        if directive is None \
                or directive.state not in managed_directives.LIVE_STATES:
            return False
        moment = _now_ts(now or self._now())
        if directive.expires_at is not None \
                and moment >= int(directive.expires_at):
            return False
        return True

    async def cancel(self, order: Order, *, actor_user_id=None,
                     reason: str = "admin_cancel",
                     actor_source: str = "admin") -> bool:
        directive = await _directive_for_order(self._db, order)
        if directive is None:
            return False
        cancelled = False
        # One retry, then a durable grant revocation as defense in depth: a
        # buyer-facing order must not stay cancelled while its directive keeps
        # executing. Any failure is reported instead of a false success.
        for _attempt in (1, 2):
            try:
                result = await managed_directives.cancel_directive(
                    self._db, directive.directive_id,
                    actor_user_id=actor_user_id, actor_source=actor_source,
                    reason=reason, now=_now_ts(self._now()))
                cancelled = bool(result.ok)
            except Exception:      # noqa: BLE001 - cancellation is idempotent
                logger.warning("[shop-task] cancel failed | directive=%s",
                               directive.directive_id, exc_info=True)
                cancelled = False
            if cancelled:
                break
        revoked = False
        if getattr(directive, "grant_id", ""):
            try:
                from services import action_grants as grants
                revoked = await grants.revoke_grant(
                    self._db, directive.grant_id,
                    actor_user_id=actor_user_id,
                    reason=f"shop_task_cancel:{reason}"[:128],
                    now=_now_ts(self._now()))
            except Exception:      # noqa: BLE001 - best-effort hard stop
                logger.warning("[shop-task] cancel grant revoke failed | "
                               "directive=%s", directive.directive_id,
                               exc_info=True)
                revoked = False
        stopped = bool(cancelled or revoked
                       or directive.state in managed_directives.TERMINAL_STATES)
        # A cancelled plan must not leave a behavior/loop overlay live.  The
        # directive-id guard makes this a no-op for a newer session.  This is
        # best-effort like the reviewed slice: the directive is already
        # cancelled, so the overlay can no longer be re-applied and its own
        # expiry/maintenance remains the backstop.
        if self._overrides is not None and directive.chat_id is not None:
            try:
                cleared = await self._overrides.clear(
                    int(directive.chat_id), order_id=directive.order_id or "",
                    directive_id=directive.directive_id)
                if not cleared:
                    logger.warning("[shop-task] overlay clear returned false | "
                                   "directive=%s", directive.directive_id)
                if hasattr(self._overrides, "clear_for_user"):
                    for user_id in await managed_directives.behavior_targets(
                            self._db, directive.directive_id):
                        await self._overrides.clear_for_user(
                            int(directive.chat_id), int(user_id),
                            order_id=directive.order_id or "",
                            directive_id=directive.directive_id)
            except Exception:      # noqa: BLE001 — best effort restore
                logger.warning("[shop-task] overlay clear failed | "
                               "directive=%s", directive.directive_id,
                               exc_info=True)
        logger.info("[shop-task] cancel requested | order=%s | directive=%s "
                    "| cancelled=%s | grant_revoked=%s", order.order_id,
                    directive.directive_id, cancelled, revoked)
        return stopped


def build_task_effect(*, db, compiler: Compiler | None = None,
                      overrides=None, now_fn=None,
                      order_reader=None) -> TaskEffect:
    return TaskEffect(db=db, compiler=compiler, overrides=overrides,
                      now_fn=now_fn, order_reader=order_reader)


_DEFAULT_EFFECT: TaskEffect | None = None


def set_default_effect(effect: TaskEffect | None) -> None:
    global _DEFAULT_EFFECT
    _DEFAULT_EFFECT = effect


def default_effect() -> TaskEffect | None:
    return _DEFAULT_EFFECT


__all__ = [
    "Compiler",
    "EFFECT_REF_PREFIX",
    "PARAMETERS_REQUIRED",
    "PLAN_INVALID",
    "PLAN_REQUIRED",
    "TaskEffect",
    "TaskPlanCompiler",
    "TASK_EFFECT_TIMEOUT_SECONDS",
    "build_task_effect",
    "default_effect",
    "pending_ref",
    "preview",
    "set_default_effect",
    "trigger_label",
]
