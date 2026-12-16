"""SHOP-SCHEDULE-CALENDAR-01 R2 — full indefinite TASK sale.

Focused local contract for the open-ended sale path (typed plan fixture):
the catalog sells the same fixed TASK price with an explicit indefinite term,
the frozen quote carries ``indefinite=True``/duration 0, the real virtual Stars
payment path issues a NULL-expiry grant, and the real effect materializes an
``indefinite`` durable directive that runs beyond 90 days, survives a restart
without replay and stops only on cancel.

The owning planner contract (explicit ``plan["indefinite"]``, no finite bound)
is a separate transaction slice; these tests use the typed fixture and do not
invent a parallel validator. The small pre-charge consistency guard in the
commercial boundary only refuses a self-contradictory typed fixture.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from services import managed_directives as md
from services import schedule_calendar as sc
from services.shop_catalog import (
    AuthorizationSource,
    OfferContext,
    PriceState,
    ProductKey,
    PRODUCT_SPECS,
    UnavailableReason,
    ViewerContext,
)
from services.shop_task_effect import TaskEffect
from services.stars_payments import LedgerKind
from tests.support.shop_catalog_factory import test_catalog as make_catalog
from tests.support.vote_simulation import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    build_stack,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)


def _values(*, task_price: int | None = 50) -> dict:
    values = {
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
    }
    if task_price is not None:
        values["shop.products.task.price_xtr"] = int(task_price)
    return values


def _context() -> OfferContext:
    return OfferContext(
        chat_id=DEFAULT_CHAT,
        viewer=ViewerContext(user_id=DEFAULT_BUYER),
        target={"text": "Каждый час публикуй курс"},
    )


def _plan(*, indefinite: bool = True, starts_at: int | None = None,
          max_runs: int | None = None,
          expires_at: int | None = None) -> dict:
    start = int(NOW.timestamp()) if starts_at is None else int(starts_at)
    trigger = {"kind": "interval", "every": 3600, "misfire": "merge"}
    if not indefinite and expires_at is not None:
        trigger["until"] = int(expires_at)
    plan = {
        "steps": [{"action": "deliver", "text": "бессрочный тик"}],
        "trigger": trigger,
        "starts_at": start,
        "indefinite": bool(indefinite),
        "preview": {"what": "бессрочный тик"},
    }
    if max_runs is not None:
        plan["limits"] = {"max_runs": int(max_runs)}
    if expires_at is not None:
        plan["expires_at"] = int(expires_at)
    return plan


@pytest.mark.asyncio
async def test_task_indefinite_offer_keeps_the_same_fixed_price_basis():
    paid = make_catalog(_values(task_price=50), chat_id=DEFAULT_CHAT)
    offer = paid.evaluate(ProductKey.TASK, _context(), indefinite=True,
                          duration_seconds=0)
    assert offer.can_purchase
    assert offer.indefinite is True
    assert offer.duration_seconds == 0
    assert offer.price_xtr == 50
    assert offer.authorization_options == (AuthorizationSource.STARS,)
    assert offer.tier is None

    free = make_catalog(_values(task_price=0), chat_id=DEFAULT_CHAT)
    free_offer = free.evaluate(ProductKey.TASK, _context(), indefinite=True,
                               duration_seconds=0)
    assert free_offer.can_purchase
    assert free_offer.indefinite is True
    assert free_offer.price_xtr == 0
    assert free_offer.authorization_options == (
        AuthorizationSource.ZERO_PRICE,)

    # Existing owner semantics: NULL/unset price is free, not unavailable.
    missing = make_catalog({"shop.products.task.enabled": True},
                           chat_id=DEFAULT_CHAT)
    missing_offer = missing.evaluate(ProductKey.TASK, _context(),
                                     indefinite=True, duration_seconds=0)
    assert missing_offer.can_purchase is True
    assert missing_offer.price_xtr == 0
    assert missing_offer.authorization_options == (
        AuthorizationSource.ZERO_PRICE,)
    # A configured fixed mode without a value stays an explicit config error.
    invalid = make_catalog(_values(task_price=None), chat_id=DEFAULT_CHAT)
    invalid_offer = invalid.evaluate(ProductKey.TASK, _context(),
                                     indefinite=True, duration_seconds=0)
    assert invalid_offer.can_purchase is False
    assert UnavailableReason.INVALID_PRICE in invalid_offer.reasons


def test_finite_task_plan_is_not_coerced_into_indefinite():
    catalog = make_catalog(_values(task_price=50), chat_id=DEFAULT_CHAT)
    # Ordinary one-off/finite task: duration 0 is not an indefinite marker.
    finite = catalog.evaluate(ProductKey.TASK, _context(), duration_seconds=0)
    assert finite.indefinite is False
    assert finite.duration_seconds == 0
    assert finite.can_purchase is True
    assert finite.price_xtr == 50
    # An explicit indefinite marker is required.
    marked = catalog.evaluate(ProductKey.TASK, _context(), indefinite=True,
                              duration_seconds=0)
    assert marked.indefinite is True


def test_temporary_personality_indefinite_stays_unavailable():
    assert PRODUCT_SPECS[ProductKey.TASK].supports_indefinite is True
    assert PRODUCT_SPECS[ProductKey.TASK].tiers_supported is False
    assert PRODUCT_SPECS[ProductKey.PERSONALITY].supports_indefinite is False
    catalog = make_catalog(_values(task_price=50), chat_id=DEFAULT_CHAT)
    offer = catalog.evaluate(ProductKey.PERSONALITY, _context(),
                             indefinite=True, duration_seconds=0)
    assert offer.can_purchase is False
    assert offer.indefinite is True
    assert UnavailableReason.INVALID_DURATION in offer.reasons or \
        UnavailableReason.INVALID_TIER in offer.reasons


@pytest.mark.asyncio
async def test_panel_indefinite_task_shows_term_and_price_before_confirm():
    from tests.test_shop_panel import (
        BUYER, FakeCallback, add_effect, make_stack, pending_answer, setup)
    from handlers import shop_panel as panel_handler
    from services.shop_execution import ShopEffectRegistry

    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    try:
        effects = ShopEffectRegistry()
        add_effect(effects, ProductKey.TASK)
        stack = setup(make_stack(effects=effects))
        plan = _plan(indefinite=True,
                     starts_at=int(NOW.timestamp()) + 100 * 86400)

        async def planner(*, order, text):
            return plan

        stack.service.set_task_planner(planner)
        await panel_handler.shop_panel_callback(
            FakeCallback("sp:start:task:0", bot=stack.bot))
        await panel_handler.shop_panel_pending_input(
            pending_answer("Каждый час публикуй курс, пока не отменю",
                           bot=stack.bot))
        card = stack.bot.edited[-1]["text"]
        assert "Срок поручения: каждый час, бессрочно до отмены" in card
        assert "50 ★" in card
        assert "Масштаб:" not in card
        # The paid indefinite card still has no confirm-before-visible-term:
        # the term is on the card and the price is the ordinary task price.
        markup = stack.bot.edited[-1]["reply_markup"]
        confirm = [b.callback_data for row in markup.inline_keyboard
                   for b in row if b.callback_data
                   and b.callback_data.startswith("sp:c:")][0]
        await panel_handler.shop_panel_callback(
            FakeCallback(confirm, bot=stack.bot))
        assert len(stack.bot.invoices) == 1
        assert int(stack.bot.invoices[0]["prices"][0].amount) == 50
        order = stack.store.list_by_user(BUYER)[0]
        assert order.quote is not None
        assert order.quote.indefinite is True
        assert order.quote.terms.get("indefinite") is True
        assert order.quote.duration_seconds == 0
    finally:
        panel_handler._panel_service = None
        panel_handler.reset_shop_panel_state()


@pytest.mark.asyncio
async def test_paid_indefinite_task_quote_grant_and_directive(tmp_path):
    catalog = make_catalog(_values(task_price=50), chat_id=DEFAULT_CHAT)
    stack = await build_stack(
        tmp_path, price=0, member_count=4, catalog=catalog, now=NOW)
    try:
        stack.clock["now"] = int(NOW.timestamp())
        effect = TaskEffect(
            db=stack.db,
            now_fn=lambda: datetime.fromtimestamp(stack.clock["now"],
                                                  tz=timezone.utc))
        stack.effects.register(ProductKey.TASK, effect.handler,
                               cancel=effect.cancel)
        start_at = int(NOW.timestamp()) + 100 * 86400
        plan = _plan(indefinite=True, starts_at=start_at)
        target = {"text": "Каждый час публикуй курс", "plan": plan}
        result = await stack.service.start_purchase(
            ProductKey.TASK, user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            duration_seconds=0, target=target, task_plan=plan, now=NOW)
        order = result.order
        assert order.status.value == "awaiting_payment"
        quote = order.quote
        assert quote is not None and quote.indefinite is True
        assert quote.duration_seconds == 0
        assert quote.terms["indefinite"] is True
        assert quote.actual_price_xtr == 50
        assert result.invoice is not None
        # Unpaid: no grant/directive/ledger credit yet.
        assert await md.list_by_order(stack.db, order.order_id) == []
        assert stack.shop_store.entries_for_order(order.order_id) == []

        paid = await stack.service.handle_successful_payment(
            payer_user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            currency="XTR", total_amount=50,
            invoice_payload=result.invoice.payload,
            charge_id=f"charge:{order.order_id}", paid_at=NOW, now=NOW)
        assert paid.enqueued is True, paid.reason
        await stack.run_shop_worker()
        fresh = stack.orders.store.get(order.order_id)
        assert fresh.status.value == "executing"
        directives = await md.list_by_order(stack.db, order.order_id)
        assert len(directives) == 1
        directive = directives[0]
        assert directive.indefinite is True
        assert directive.expires_at is None
        assert directive.trigger.get("kind") == "interval"
        assert int(directive.next_due_at) > int(NOW.timestamp()) + 90 * 86400
        cursor = await stack.db.db.execute(
            "SELECT expires_at, state FROM action_grants WHERE order_id=?",
            (order.order_id,))
        grant_row = dict(await cursor.fetchone())
        assert grant_row["expires_at"] is None
        assert grant_row["state"] == "active"
        credits = [entry for entry in
                   stack.shop_store.entries_for_order(order.order_id)
                   if entry.kind is LedgerKind.PAYMENT_CREDIT]
        assert len(credits) == 1 and credits[0].amount_xtr == 50

        # Replaying the same charge adds no second ledger fact/directive.
        replay = await stack.service.handle_successful_payment(
            payer_user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            currency="XTR", total_amount=50,
            invoice_payload=result.invoice.payload,
            charge_id=f"charge:{order.order_id}", paid_at=NOW, now=NOW)
        assert replay.durable is True
        await stack.run_shop_worker()
        assert len(await md.list_by_order(stack.db, order.order_id)) == 1
        assert len([entry for entry in
                    stack.shop_store.entries_for_order(order.order_id)
                    if entry.kind is LedgerKind.PAYMENT_CREDIT]) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_indefinite_directive_runs_beyond_90_days_then_cancel(tmp_path):
    catalog = make_catalog(_values(task_price=0), chat_id=DEFAULT_CHAT)
    stack = await build_stack(
        tmp_path, price=0, member_count=4, catalog=catalog, now=NOW)
    try:
        stack.clock["now"] = int(NOW.timestamp())
        effect = TaskEffect(
            db=stack.db,
            now_fn=lambda: datetime.fromtimestamp(stack.clock["now"],
                                                  tz=timezone.utc))
        stack.effects.register(ProductKey.TASK, effect.handler,
                               cancel=effect.cancel)
        start_at = int(NOW.timestamp()) + 100 * 86400
        plan = _plan(indefinite=True, starts_at=start_at)
        result = await stack.service.start_purchase(
            ProductKey.TASK, user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            duration_seconds=0, target={"text": "Каждый час публикуй курс",
                                        "plan": plan},
            task_plan=plan, now=NOW)
        order = result.order
        assert result.invoice is None
        await stack.run_shop_worker()
        directive = (await md.list_by_order(stack.db, order.order_id))[0]
        due = int(directive.next_due_at)
        assert due > int(NOW.timestamp()) + 90 * 86400

        async def sender(chat_id, text, reply_to=None):
            msg = await stack.bot.send_message(
                int(chat_id), str(text), reply_to_message_id=reply_to)
            return msg.message_id

        executor = md.build_tool_executor(
            None, stack.bot, sender=sender, db=stack.db,
            now_fn=lambda: int(stack.clock["now"]))
        stack.clock["now"] = due
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="indef-r2",
            settlement=stack.worker.settle_directive)
        run = await runner.run_once(now=due)
        assert run.steps_run == 1
        assert any("бессрочный тик" in str(msg.get("text", ""))
                   for msg in stack.session.messages)
        live = await md.get_directive(stack.db, directive.directive_id)
        assert live.state == md.STATE_ACTIVE
        assert int(live.next_due_at) > due

        restarted = md.DirectiveRunner(
            stack.db, executor=executor, worker_id="indef-r2b",
            settlement=stack.worker.settle_directive)
        assert (await restarted.run_once(now=due)).steps_run == 0
        cancelled = await md.cancel_directive(
            stack.db, directive.directive_id, now=due + 1)
        assert cancelled.ok
        final = await md.get_directive(stack.db, directive.directive_id)
        assert final.state == md.STATE_CANCELLED
        assert final.next_due_at is None
        assert (await restarted.run_once(now=due + 86400)).steps_run == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_contradictory_indefinite_plan_is_refused_before_quote(tmp_path):
    catalog = make_catalog(_values(task_price=50), chat_id=DEFAULT_CHAT)
    stack = await build_stack(
        tmp_path, price=0, member_count=4, catalog=catalog, now=NOW)
    try:
        stack.clock["now"] = int(NOW.timestamp())
        effect = TaskEffect(
            db=stack.db,
            now_fn=lambda: datetime.fromtimestamp(stack.clock["now"],
                                                  tz=timezone.utc))
        stack.effects.register(ProductKey.TASK, effect.handler,
                               cancel=effect.cancel)
        contradictory = _plan(indefinite=True,
                              expires_at=int(NOW.timestamp()) + 86400)
        with pytest.raises(Exception) as err:
            await stack.service.start_purchase(
                ProductKey.TASK, user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
                duration_seconds=0,
                target={"text": "Каждый час публикуй курс",
                        "plan": contradictory},
                task_plan=contradictory, now=NOW)
        assert "OfferUnavailable" in type(err.value).__name__ or \
            "INVALID" in str(err.value)
        # No order, quote or invoice was created by the refused checkout.
        assert stack.orders.store.list_by_user(DEFAULT_BUYER) == []
        assert stack.session.invoices == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_finite_max_runs_task_quote_and_directive_are_bounded(tmp_path):
    catalog = make_catalog(_values(task_price=0), chat_id=DEFAULT_CHAT)
    stack = await build_stack(
        tmp_path, price=0, member_count=4, catalog=catalog, now=NOW)
    try:
        stack.clock["now"] = int(NOW.timestamp())
        effect = TaskEffect(
            db=stack.db,
            now_fn=lambda: datetime.fromtimestamp(stack.clock["now"],
                                                  tz=timezone.utc))
        stack.effects.register(ProductKey.TASK, effect.handler,
                               cancel=effect.cancel)
        plan = _plan(indefinite=False, max_runs=3)
        result = await stack.service.start_purchase(
            ProductKey.TASK, user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            duration_seconds=0, target={"text": "Три раза", "plan": plan},
            task_plan=plan, now=NOW)
        order = result.order
        assert order.quote is not None
        assert order.quote.indefinite is False
        assert order.quote.terms.get("indefinite") is not True
        await stack.run_shop_worker()
        directive = (await md.list_by_order(stack.db, order.order_id))[0]
        assert directive.indefinite is False
        assert directive.limits.get("max_runs") == 3
        assert directive.expires_at is not None
        estimate = sc.estimate_runs(
            directive.trigger, starts_at=directive.created_at,
            expires_at=directive.expires_at,
            max_runs=directive.limits.get("max_runs"))
        assert estimate["count"] == 3
        assert not estimate.get("indefinite")
    finally:
        await stack.close()


def test_indefinite_to_finite_term_change_invalidates_prior_confirmation():
    from types import SimpleNamespace
    from services import shop_panel as panel
    from services.shop_panel_store import PanelSession
    from services.shop_catalog import PriceState, ProductScope

    session = PanelSession(
        token="indefinite-fp", chat_id=DEFAULT_CHAT, user_id=DEFAULT_BUYER,
        product_key=ProductKey.TASK, duration_seconds=0, stage="preview",
        description="Каждый час публикуй курс")
    offer = SimpleNamespace(
        scope=ProductScope.CHAT, duration_seconds=0, price_xtr=50,
        price_state=PriceState.CONFIGURED, authorization_options=(),
        indefinite=True, tier=None, conflict=None,
        effective=SimpleNamespace(revision="r1"))
    indefinite = _plan(indefinite=True,
                       starts_at=int(NOW.timestamp()) + 100 * 86400)
    finite = _plan(indefinite=False, starts_at=int(NOW.timestamp()),
                   max_runs=3)
    panel.set_session_task_plan(session, indefinite)
    first = panel.confirmation_fingerprint(session, offer)
    panel.set_session_task_plan(session, finite)
    second = panel.confirmation_fingerprint(session, offer)
    assert first != second
