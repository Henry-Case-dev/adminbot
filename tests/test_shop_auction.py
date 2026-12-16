"""SHOP-AUCTION-01 (Wave 2 B) — outbidding an active paid effect.

Finite contract of this slice:

* the integer price formula and its declared settings (default ON, no caps);
* the exactly-once replacement token (UNIQUE new/replaced order + resource);
* claim swap inside the SAME ``store.atomic()`` as the payment credit;
* displaced refund queued only after the new effect is really applied, with a
  shared idempotency key so failure/outbid can never refund twice;
* restore from the claim snapshot when the new order fails (old buyer is not
  refunded, old service untouched);
* two real SQLite connections racing a stale bid: one winner, one full refund;
* protected claims (moderation/vote) are never displaceable, admin included;
* panel/web read model: holder, current bid, computed price, protected state;
* a stale confirm button is refused before money moves;
* multi-claim plans scan protected/pending and every shared holder (R1-F1/F2).
"""
from __future__ import annotations

import asyncio
import sqlite3
import threading
from collections.abc import Mapping
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services import shop_auction as auction
from services import shop_claims as claims
from services.database import DatabaseService
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    OfferUnavailable,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_context import ClaimContextPort
from services.shop_execution import ShopOrderExecuteWorker
from services.shop_orders import FinancialState, OrderService, OrderStatus
from services.shop_panel import (
    PanelSession,
    parse_callback,
    preview_view,
    product_view,
)
from services.shop_service import ShopPaymentService, ShopProductOffer
from services.shop_store import SQLiteShopStore
from tests.test_shop_claims_conflict import ensure_claim_schema, held_claim
from tests.test_shop_durable import (
    BUYER,
    CHAT,
    NOW,
    SECRET,
    XTR,
    FakeBot,
    FakeGrants,
    FakeQueue,
    awaiting_order,
    make_stack,
    payload_for,
    quote_order,
    values,
)

OTHER = 7002
THIRD = 7004
ADMIN = 7003
FUTURE = int(NOW.timestamp()) + 3600
HOUR = 3600


def _catalog(**extra) -> ShopCatalog:
    cfg = dict(values())
    cfg.update(extra)
    return ShopCatalog(settings=MappingSettings(cfg))


def _port(store, catalog, *, allow=True) -> ClaimContextPort:
    return ClaimContextPort(store, allow_replacement=allow, catalog=catalog,
                            now_fn=lambda: NOW)


async def _view_for(port, *, user, product=ProductKey.PERSONALITY,
                    duration=HOUR, target=None):
    return await port.conflict_for(
        product_key=product, chat_id=CHAT, target=target, user_id=user,
        now=NOW, duration_seconds=duration)


def _claim_row(store, resource):
    rows = [claim for claim in store.live_claims([resource], now=int(
        NOW.timestamp()))]
    return rows


def _buy_for(service, order, *, payer, charge):
    quote = order.quote
    return service.handle_successful_payment(
        payer_user_id=int(payer), chat_id=CHAT, currency=XTR,
        total_amount=quote.actual_price_xtr,
        invoice_payload=payload_for(order), charge_id=charge,
        paid_at=NOW + timedelta(minutes=1), now=NOW + timedelta(minutes=1))


async def _pay(service, order, *, payer, charge):
    return await _buy_for(service, order, payer=payer, charge=charge)

async def _checkout_with_conflict(orders, catalog, view, *, buyer=OTHER,
                                  duration=HOUR, target=None):
    quoted = orders.create_draft(
        buyer_user_id=buyer, product_key=ProductKey.PERSONALITY,
        chat_id=CHAT, now=NOW)
    context = OfferContext(chat_id=CHAT, conflict=view, target=target)
    frozen = orders.freeze_quote(
        quoted.order_id, context=context, expected_version=quoted.version,
        idempotency_key="auction-quote", duration_seconds=duration, now=NOW)
    return orders.begin_checkout(
        frozen.order_id, expected_version=frozen.version,
        idempotency_key="auction-checkout", now=NOW)


# ---------------------------------------------------------------------------
# Price formula (integer millis, no float money, no invented caps)
# ---------------------------------------------------------------------------


def test_price_formula_table():
    # Owner example: 50 -> 100 -> 200 -> 400 (2.0×).
    assert auction.required_price(tier_price_xtr=50, active_bid_xtr=50) == 100
    assert auction.required_price(tier_price_xtr=50, active_bid_xtr=100) == 200
    assert auction.required_price(tier_price_xtr=50, active_bid_xtr=200) == 400
    # Tariff floor wins when the escalated bid is lower.
    assert auction.required_price(tier_price_xtr=500, active_bid_xtr=100) == 500
    # ceil(100 * 1500 / 1000) = 150 exactly; ceil(101 * 1500/1000) = 152.
    assert auction.ceil_millis(100, 1500) == 150
    assert auction.ceil_millis(101, 1500) == 152
    # Self replacement is the ordinary tariff; a zero active bid means free.
    assert auction.required_price(
        tier_price_xtr=50, active_bid_xtr=400, holder_is_buyer=True) == 50
    assert auction.required_price(tier_price_xtr=0, active_bid_xtr=0) == 0
    assert auction.required_price(tier_price_xtr=50, active_bid_xtr=0) == 50
    # Admin seizure is free and is not revenue.
    assert auction.required_price(
        tier_price_xtr=50, active_bid_xtr=400, admin=True) == 0


def test_settings_default_on_and_invalid_values_fall_back_safely():
    factory = auction.auction_settings(MappingSettings({}))
    assert factory.enabled is True
    assert factory.factor_millis == auction.DEFAULT_FACTOR_MILLIS == 2000
    assert factory.products == ("personality", "avatar")

    disabled = auction.auction_settings(MappingSettings({
        "shop.auction.enabled": "0",
        "shop.auction.factor_millis": 1500,
        "shop.auction.products": '["avatar"]',
    }))
    assert disabled.enabled is False
    assert disabled.factor_millis == 1500
    assert disabled.products == ("avatar",)

    # A factor <= 1.0 is refused as a value; the safe factory factor is used.
    assert auction.auction_settings(MappingSettings({
        "shop.auction.factor_millis": 500,
    })).factor_millis == 2000
    assert auction.auction_settings(MappingSettings({
        "shop.auction.products": '["nonsense"]',
    })).products == ("personality", "avatar")


def test_catalog_exposes_auction_setting_keys():
    from services.shop_catalog import SHOP_SETTING_KEYS
    assert auction.AUCTION_ENABLED_KEY in SHOP_SETTING_KEYS
    assert auction.AUCTION_FACTOR_KEY in SHOP_SETTING_KEYS
    assert auction.AUCTION_PRODUCTS_KEY in SHOP_SETTING_KEYS
    catalog = _catalog()
    assert catalog.setting(auction.AUCTION_ENABLED_KEY, None) is None
    assert auction.auction_settings(catalog).enabled is True


# ---------------------------------------------------------------------------
# Claim view price + protected/not-biddable state
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_claim_view_computes_replacement_price_and_biddability(tmp_path):
    path = str(tmp_path / "view.db")
    ensure_claim_schema(path)
    store = SQLiteShopStore(path)
    catalog = _catalog()
    try:
        store.insert_claim(held_claim(
            resource=claims.personality_key(CHAT), order_id="old",
            user_id=OTHER, bid_xtr=100))
        port = _port(store, catalog)
        view = await _view_for(port, user=BUYER)
        assert view is not None and view.biddable is True
        assert view.current_bid_xtr == 100
        assert view.tier_price_xtr == 100
        assert view.required_xtr == 200
        assert view.factor_millis == 2000

        # Self replacement is sold at the ordinary tariff.
        self_view = await _view_for(port, user=OTHER)
        assert self_view.required_xtr == 100

        # Auction off: the resource is not biddable at all.
        off_port = ClaimContextPort(store, allow_replacement=True,
                                    catalog=_catalog(**{
                                        "shop.auction.enabled": False}),
                                    now_fn=lambda: NOW)
        off_view = await _view_for(off_port, user=BUYER)
        assert off_view.biddable is False

        # Protected (running vote) is never biddable, admin included.
        store.release_claim(claims.personality_key(CHAT), "old",
                            expected_revision=1, reason="test",
                            now=int(NOW.timestamp()))
        store.insert_claim(held_claim(
            resource=claims.personality_key(CHAT), order_id="vote",
            user_id=THIRD, protected=True, state=claims.ClaimState.PENDING))
        blocked = await port.conflict_for(
            product_key=ProductKey.PERSONALITY, chat_id=CHAT, target=None,
            user_id=ADMIN, now=NOW, duration_seconds=HOUR, admin=True)
        assert blocked is not None
        assert blocked.state is claims.ConflictState.BLOCKED
        assert blocked.biddable is False and blocked.protected is True
    finally:
        store.close()


@pytest.mark.asyncio
async def test_offer_uses_server_replacement_price_not_tariff(tmp_path):
    path = str(tmp_path / "offer.db")
    ensure_claim_schema(path)
    store = SQLiteShopStore(path)
    catalog = _catalog()
    try:
        store.insert_claim(held_claim(
            resource=claims.personality_key(CHAT), order_id="old",
            user_id=OTHER, bid_xtr=100))
        view = await _view_for(_port(store, catalog), user=BUYER)
        offer = catalog.evaluate(
            ProductKey.PERSONALITY,
            OfferContext(chat_id=CHAT, conflict=view),
            duration_seconds=HOUR)
        assert offer.can_purchase is True
        assert offer.price_xtr == 200
        quote = catalog.build_quote(
            ProductKey.PERSONALITY,
            OfferContext(chat_id=CHAT, conflict=view, target={"text": "пират"}),
            buyer_user_id=BUYER, duration_seconds=HOUR, quote_id="new-order")
        assert quote.actual_price_xtr == 200
        assert quote.terms["replace"]["holder_order_id"] == "old"
        assert quote.terms["replace"]["required_xtr"] == 200
        assert quote.terms["replace"]["tier_price_xtr"] == 100
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Multi-claim resolution R1-F1 / R1-F2
# ---------------------------------------------------------------------------


def test_multi_claim_scans_protected_and_all_shared_holders():
    personality = claims.personality_key(CHAT)
    behavior = claims.behavior_key(CHAT, OTHER, "answer_language")
    base = claims.ClaimSpec(personality, mode=claims.ClaimMode.EXCLUSIVE)
    rule = claims.ClaimSpec(
        behavior, mode=claims.ClaimMode.SHARED,
        value={"dimension": "answer_language", "value": "latin"})

    self_held = held_claim(resource=personality, order_id="mine",
                           user_id=BUYER, bid_xtr=100)
    other_rule = held_claim(
        resource=behavior, order_id="their-rule", user_id=OTHER,
        mode=claims.ClaimMode.SHARED,
        value={"dimension": "answer_language", "value": "russian"})
    # R1-F1: the self-held personality must not short-circuit before the
    # non-displaceable shared rule is checked.
    denied = claims.resolve_conflict(
        [base, rule], [self_held, other_rule], requester_user_id=BUYER,
        biddable=True)
    assert denied.allowed is False
    assert denied.reason in (claims.REASON_NOT_BIDDABLE,
                             claims.REASON_HOLDER_PRESENT)

    # R1-F1 also holds for a protected claim on any requested resource.
    protected = held_claim(resource=personality, order_id="vote",
                           user_id=THIRD, protected=True,
                           state=claims.ClaimState.PENDING)
    blocked = claims.resolve_conflict(
        [base, rule], [protected], requester_user_id=BUYER, admin=True,
        biddable=True)
    assert blocked.allowed is False
    assert blocked.reason == claims.REASON_PROTECTED_CLAIM

    # R1-F2: every live shared holder is compared, not just the last row.
    same_rule = held_claim(
        resource=behavior, order_id="a", user_id=OTHER,
        mode=claims.ClaimMode.SHARED,
        value={"dimension": "answer_language", "value": "latin"})
    other_same = held_claim(
        resource=behavior, order_id="b", user_id=THIRD,
        mode=claims.ClaimMode.SHARED,
        value={"dimension": "answer_language", "value": "latin"})
    assert claims.resolve_conflict(
        [rule], [same_rule, other_same], requester_user_id=BUYER,
        biddable=True).state is claims.ConflictState.COMPATIBLE
    assert claims.resolve_conflict(
        [rule], [same_rule, other_rule], requester_user_id=BUYER,
        biddable=True).allowed is False
    # A second exclusive resource cannot be covered by one frozen agreement.
    avatar = claims.ClaimSpec(claims.avatar_key())
    two = claims.resolve_conflict(
        [base, avatar],
        [held_claim(resource=personality, order_id="p", user_id=OTHER),
         held_claim(resource=claims.avatar_key(), order_id="a", user_id=THIRD)],
        requester_user_id=BUYER, biddable=True)
    assert two.allowed is False and two.reason == claims.REASON_NOT_BIDDABLE


# ---------------------------------------------------------------------------
# Exactly-once replacement token
# ---------------------------------------------------------------------------


def test_replacement_rows_are_exactly_once_per_order_and_resource(tmp_path):
    path = str(tmp_path / "token.db")
    ensure_claim_schema(path)
    store = SQLiteShopStore(path)
    now = int(NOW.timestamp())
    try:
        def row(new_id: str, old_id: str) -> auction.Replacement:
            return auction.Replacement(
                replacement_id=auction.replacement_id_for(
                    new_id, claims.personality_key(CHAT)),
                resource_key=claims.personality_key(CHAT),
                kind=auction.KIND_REPLACE, new_order_id=new_id,
                new_user_id=BUYER, new_bid_xtr=200,
                replaced_order_id=old_id, replaced_user_id=OTHER,
                replaced_bid_xtr=100, replaced_revision=1,
                refund_required=True, snapshot={"holder_order_id": old_id},
                created_at=now, updated_at=now)

        store.insert_replacement(row("new-1", "old-1"))
        with pytest.raises(claims.ClaimConflict):
            store.insert_replacement(row("new-1", "old-2"))
        with pytest.raises(claims.ClaimConflict):
            store.insert_replacement(row("new-2", "old-1"))
        assert len(store.replacements_for_new("new-1")) == 1
        assert len(store.replacements_for_replaced("old-1")) == 1
        moved = store.transition_replacement(
            auction.replacement_id_for("new-1",
                                       claims.personality_key(CHAT)),
            expected_state=auction.STATE_SWAPPED,
            new_state=auction.STATE_APPLIED, refund_queued=True, now=now)
        assert moved.state == auction.STATE_APPLIED and moved.refund_queued
        with pytest.raises(claims.ClaimConflict):
            store.transition_replacement(
                auction.replacement_id_for(
                    "new-1", claims.personality_key(CHAT)),
                expected_state=auction.STATE_SWAPPED,
                new_state=auction.STATE_APPLIED, now=now)
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Payment swap + refund ordering
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_replacement_swap_credits_once_and_refunds_only_after_effect(
        tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    resource = claims.personality_key(CHAT)
    try:
        # First buyer holds a paid personality (100 ★).
        first = await _checkout_with_conflict(
            orders, catalog, None, buyer=BUYER, target={"text": "пират"})
        first_paid = await _buy_for(service, first, payer=BUYER,
                                    charge="charge-a")
        assert first_paid.outcome == "credited"
        assert _claim_row(store, resource)[0].holder_order_id == first.order_id

        port = _port(store, catalog)
        view = await _view_for(port, user=OTHER, target={"text": "робот"})
        assert view.required_xtr == 200
        second = await _checkout_with_conflict(
            orders, catalog, view, buyer=OTHER, target={"text": "робот"})
        assert second.quote.actual_price_xtr == 200
        second_paid = await _buy_for(service, second, payer=OTHER,
                                     charge="charge-b")
        assert second_paid.outcome == "credited"

        live = _claim_row(store, resource)
        assert len(live) == 1 and live[0].holder_order_id == second.order_id
        assert live[0].bid_xtr == 200
        displaced = store.claims_for_order(first.order_id)
        assert len(displaced) == 1
        assert displaced[0].state is claims.ClaimState.RELEASED
        assert displaced[0].release_reason == "superseded"

        rows = store.replacements_for_new(second.order_id)
        assert len(rows) == 1
        replacement = rows[0]
        assert replacement.state == auction.STATE_SWAPPED
        assert replacement.refund_required is True
        assert replacement.refund_queued is False
        assert replacement.replaced_order_id == first.order_id

        # The displaced buyer is NOT refunded before the new effect exists.
        assert sum(entry.requires_refund for entry in
                   store.entries_for_order(first.order_id)) == 0
        assert store.get(first.order_id).financial_state is not \
            FinancialState.REFUND_PENDING
        # Exactly one credit for the new charge.
        credits = [entry for entry in store.entries_for_order(second.order_id)
                   if entry.kind.value == "payment_credit"]
        assert len(credits) == 1

        # Effect applied → supersede old + queue the full refund once.
        hooks: list[auction.Replacement] = []

        async def _hook(rep):
            hooks.append(rep)
            return True

        worker = ShopOrderExecuteWorker(
            store=store, orders=orders, grants=FakeGrants(),
            effects=None, db=None, supersede_handler=_hook,
            now_fn=lambda: NOW)
        fresh = store.get(second.order_id)
        await worker._on_effect_applied(fresh, "directive:new")
        assert hooks and hooks[0].replaced_order_id == first.order_id

        settled = store.replacements_for_new(second.order_id)[0]
        assert settled.state == auction.STATE_APPLIED
        assert settled.refund_queued is True
        refunded = store.get(first.order_id)
        assert refunded.financial_state is FinancialState.REFUND_PENDING
        assert refunded.refund is not None
        assert refunded.refund.amount_xtr == 100
        outbox = [entry for entry in store.entries_for_order(first.order_id)
                  if entry.requires_refund]
        assert len(outbox) == 1 and outbox[0].charge_id == "charge-a"

        # Replay/restart: no second refund and no second credit.
        await worker._on_effect_applied(store.get(second.order_id),
                                        "directive:new")
        await worker.reconcile_replacements()
        again = [entry for entry in store.entries_for_order(first.order_id)
                 if entry.requires_refund]
        assert len(again) == 1
        assert len([entry for entry in store.entries_for_order(
            second.order_id) if entry.kind.value == "payment_credit"]) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_failed_new_order_restores_old_claim_without_refund(tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    resource = claims.personality_key(CHAT)
    try:
        first = await _checkout_with_conflict(
            orders, catalog, None, buyer=BUYER, target={"text": "пират"})
        await _buy_for(service, first, payer=BUYER, charge="charge-a")
        port = _port(store, catalog)
        view = await _view_for(port, user=OTHER, target={"text": "робот"})
        second = await _checkout_with_conflict(
            orders, catalog, view, buyer=OTHER, target={"text": "робот"})
        await _buy_for(service, second, payer=OTHER, charge="charge-b")
        assert _claim_row(store, resource)[0].holder_order_id == second.order_id

        worker = ShopOrderExecuteWorker(
            store=store, orders=orders, grants=FakeGrants(),
            effects=None, db=None, now_fn=lambda: NOW)
        await worker._fail_order(second.order_id, "effect:boom")

        live = _claim_row(store, resource)
        assert len(live) == 1 and live[0].holder_order_id == first.order_id
        assert live[0].bid_xtr == 100 and live[0].revision >= 2
        restored = store.replacements_for_new(second.order_id)[0]
        assert restored.state == auction.STATE_RESTORED
        assert restored.refund_queued is False

        old = store.get(first.order_id)
        assert old.status is OrderStatus.PAID
        assert old.financial_state is not FinancialState.REFUND_PENDING
        assert sum(entry.requires_refund for entry in
                   store.entries_for_order(first.order_id)) == 0

        new = store.get(second.order_id)
        assert new.status is OrderStatus.FAILED
        assert new.financial_state is FinancialState.REFUND_PENDING
        assert sum(entry.requires_refund for entry in
                   store.entries_for_order(second.order_id)) == 1

        # Replay of the failure does not duplicate the new refund.
        await worker._fail_order(second.order_id, "effect:boom")
        assert sum(entry.requires_refund for entry in
                   store.entries_for_order(second.order_id)) == 1
    finally:
        store.close()


def _write_probe(path: str) -> str:
    conn = sqlite3.connect(path, timeout=0)
    try:
        conn.execute("PRAGMA busy_timeout=100")
        conn.execute("BEGIN IMMEDIATE")
        conn.rollback()
        return "ok"
    except sqlite3.OperationalError as exc:
        return f"locked:{exc}"
    finally:
        conn.close()


@pytest.mark.asyncio
async def test_authorize_free_does_not_hold_write_lock_across_await(tmp_path):
    """A transaction must never span an ``await``.

    Live 2.58.321: ``authorize_free`` resolved the scoped catalog *inside*
    ``atomic()`` (BEGIN IMMEDIATE). The event loop suspended with the write
    lock held, the notification tick blocked the loop for its busy timeout and
    the panel read path failed with ``database is locked``.
    """
    store, catalog, orders, service, *_ = make_stack(
        tmp_path, settings_values={
            "shop.products.personality.price_xtr": 0})
    waiting = awaiting_order(orders, catalog)
    entered = asyncio.Event()
    release = asyncio.Event()

    async def gated_catalog(chat_id):
        entered.set()
        await release.wait()
        return catalog

    service.catalog_for = gated_catalog
    task = asyncio.create_task(service.authorize_free(
        waiting.order_id, user_id=BUYER,
        expected_version=waiting.version,
        idempotency_key="free-lock", now=NOW))
    try:
        await asyncio.wait_for(entered.wait(), timeout=5)
        probe = await asyncio.to_thread(
            _write_probe, str(tmp_path / "shop.db"))
        assert probe == "ok", probe
        release.set()
        authorized = await asyncio.wait_for(task, timeout=10)
        assert authorized.order is not None
        assert authorized.order.status is OrderStatus.AUTHORIZED_UNPAID
    finally:
        release.set()
        if not task.done():
            try:
                await asyncio.wait_for(task, timeout=5)
            except BaseException:
                task.cancel()
        store.close()


@pytest.mark.asyncio
async def test_two_real_connections_racing_a_stale_bid(tmp_path):
    path = str(tmp_path / "race.db")
    db = DatabaseService(path)
    await db.initialize()          # v59 claim/replacement schema
    await db.close()

    def stack():
        store = SQLiteShopStore(path)
        catalog = ShopCatalog(settings=MappingSettings(values()))
        orders = OrderService(store, catalog,
                              reservation_ttl=timedelta(minutes=15))
        service = ShopPaymentService(
            order_service=orders, catalog=catalog, ledger=store,
            bot=FakeBot(), execution_queue=FakeQueue(), grant_port=FakeGrants(),
            secret=SECRET, now_fn=lambda: NOW)
        return store, catalog, orders, service

    store_a, catalog_a, orders_a, service_a = stack()
    store_b, catalog_b, orders_b, service_b = stack()
    store_c, catalog_c, orders_c, service_c = stack()
    resource = claims.personality_key(CHAT)
    try:
        holder = await _checkout_with_conflict(
            orders_a, catalog_a, None, buyer=BUYER, target={"text": "пират"})
        assert (await _buy_for(service_a, holder, payer=BUYER,
                               charge="charge-holder")).outcome == "credited"

        port = _port(store_a, catalog_a)
        view = await _view_for(port, user=OTHER, target={"text": "робот"})
        bid1 = await _checkout_with_conflict(
            orders_b, catalog_b, view, buyer=OTHER, target={"text": "робот"})
        bid2 = await _checkout_with_conflict(
            orders_c, catalog_c, view, buyer=THIRD, target={"text": "кот"})
        assert bid1.quote.actual_price_xtr == 200
        assert bid2.quote.actual_price_xtr == 200

        barrier = threading.Barrier(2)
        results: dict[str, object] = {}

        def run(name, service, order, payer, charge):
            barrier.wait(timeout=10)
            results[name] = asyncio.run(
                _buy_for(service, order, payer=payer, charge=charge))

        threads = [
            threading.Thread(target=run, args=(
                "b", service_b, bid1, OTHER, "charge-b")),
            threading.Thread(target=run, args=(
                "c", service_c, bid2, THIRD, "charge-c")),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=30)

        outcomes = {name: getattr(result, "outcome", None)
                    for name, result in results.items()}
        assert sorted(outcomes.values()) == ["credited", "late_payment"]

        live = store_a.live_claims([resource], now=int(NOW.timestamp()))
        assert len(live) == 1
        winner = live[0]
        assert winner.holder_order_id in (bid1.order_id, bid2.order_id)
        assert winner.bid_xtr == 200

        rows = store_a.replacements_by_state(auction.STATE_SWAPPED)
        assert len(rows) == 1
        assert rows[0].replaced_order_id == holder.order_id

        all_credits = [
            entry for order in (bid1, bid2)
            for entry in store_a.entries_for_order(order.order_id)
            if entry.kind.value == "payment_credit"]
        assert len(all_credits) == 1
        loser = bid2 if winner.holder_order_id == bid1.order_id else bid1
        loser_entries = store_a.entries_for_order(loser.order_id)
        assert any(entry.kind.value == "late_payment_credit"
                   for entry in loser_entries)
        assert sum(entry.requires_refund for entry in loser_entries) == 1
        # The loser never becomes the holder and never gets an effect.
        assert store_a.get(loser.order_id).status is OrderStatus.AWAITING_PAYMENT
    finally:
        for store in (store_a, store_b, store_c):
            store.close()


@pytest.mark.asyncio
async def test_vote_purchase_never_creates_a_held_claim(tmp_path):
    """The vote lifecycle owns `pending`; payment must not fabricate `held`."""
    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    try:
        draft = orders.create_draft(
            buyer_user_id=BUYER, product_key=ProductKey.PERSONALITY_VOTE,
            chat_id=CHAT, now=NOW)
        context = OfferContext(
            chat_id=CHAT, target={"target_user_id": OTHER, "action": "mute"})
        frozen = orders.freeze_quote(
            draft.order_id, context=context, expected_version=draft.version,
            idempotency_key="vote-quote", duration_seconds=HOUR, now=NOW)
        awaiting = orders.begin_checkout(
            frozen.order_id, expected_version=frozen.version,
            idempotency_key="vote-checkout", now=NOW)
        result = await _buy_for(service, awaiting, payer=BUYER,
                                charge="charge-vote")
        assert result.outcome == "credited"
        assert store.claims_for_order(awaiting.order_id) == ()
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Protected / admin seizure
# ---------------------------------------------------------------------------


class _Provider:
    """Minimal real context provider over the claim port (tests only)."""

    def __init__(self, port, viewer=None):
        self.port = port
        self.viewer = viewer

    async def context_for_offer(self, product_key, *, user_id, chat_id,
                                duration_seconds=None, target=None,
                                exclude_order_id=None, now=None):
        view = await self.port.conflict_for(
            product_key=product_key, chat_id=chat_id, target=target,
            user_id=int(user_id), now=NOW,
            duration_seconds=duration_seconds)
        return OfferContext(chat_id=chat_id, viewer=self.viewer,
                            target=target, conflict=view)


@pytest.mark.asyncio
async def test_admin_seizure_replaces_paid_claim_but_never_protected(tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    resource = claims.personality_key(CHAT)
    try:
        holder = await _checkout_with_conflict(
            orders, catalog, None, buyer=BUYER, target={"text": "пират"})
        await _buy_for(service, holder, payer=BUYER, charge="charge-a")
        port = _port(store, catalog)
        service.context_provider = _Provider(
            port, ViewerContext(user_id=ADMIN, is_global_admin=True,
                                global_admin_acl=True))
        await service.admin_execute(
            ProductKey.PERSONALITY, user_id=ADMIN, chat_id=CHAT,
            duration_seconds=HOUR, target={"text": "админ"}, now=NOW)
        live = _claim_row(store, resource)
        assert len(live) == 1
        assert live[0].holder_user_id == ADMIN
        assert live[0].bid_source == auction.BID_SOURCE_ADMIN
        assert live[0].bid_xtr == 0
        admin_orders = [o for o in store.list_by_user(ADMIN)
                        if o.product_key is ProductKey.PERSONALITY]
        assert admin_orders and admin_orders[-1].financial_state is \
            FinancialState.ADMIN_BYPASS
        replacement = store.replacements_for_new(admin_orders[-1].order_id)[0]
        assert replacement.kind == auction.KIND_ADMIN
        assert replacement.refund_required is True

        # A running vote (protected, pending) is never displaced, admin too.
        admin_claim = _claim_row(store, resource)[0]
        store.release_claim(resource, admin_claim.holder_order_id,
                            expected_revision=admin_claim.revision,
                            reason="test", now=int(NOW.timestamp()))
        store.insert_claim(held_claim(
            resource=resource, order_id="vote-order", user_id=THIRD,
            protected=True, state=claims.ClaimState.PENDING))
        with pytest.raises(OfferUnavailable):
            await service.admin_execute(
                ProductKey.PERSONALITY, user_id=ADMIN, chat_id=CHAT,
                duration_seconds=HOUR, target={"text": "нельзя"}, now=NOW)
        pending = [c for c in store.claims_for_order("vote-order")
                   if c.state is claims.ClaimState.PENDING]
        assert len(pending) == 1 and pending[0].protected
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Stale confirm / free replacement / panel read model
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_stale_confirm_is_refused_before_any_order_or_money(tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    try:
        holder = await _checkout_with_conflict(
            orders, catalog, None, buyer=BUYER, target={"text": "пират"})
        await _buy_for(service, holder, payer=BUYER, charge="charge-a")
        port = _port(store, catalog)
        confirmed = await _view_for(port, user=OTHER, target={"text": "робот"})
        service.context_provider = _Provider(port)
        # Another buyer takes the effect at a new price after the card render.
        store.release_claim(claims.personality_key(CHAT), holder.order_id,
                            expected_revision=1, reason="test", now=int(
                                NOW.timestamp()))
        store.insert_claim(held_claim(
            resource=claims.personality_key(CHAT), order_id="third",
            user_id=THIRD, bid_xtr=300))
        with pytest.raises(Exception) as info:
            await service.start_purchase(
                ProductKey.PERSONALITY, user_id=OTHER, chat_id=CHAT,
                duration_seconds=HOUR, target={"text": "робот"},
                expected_conflict=confirmed, expected_price_xtr=200, now=NOW)
        from services.shop_catalog import OfferChanged
        assert isinstance(info.value, OfferChanged)
        assert store.list_by_user(OTHER) == []
        assert store.entries_for_order(holder.order_id) and not any(
            entry.charge_id == "charge-new" for entry in
            store.entries_for_order(holder.order_id))
    finally:
        store.close()


@pytest.mark.asyncio
async def test_zero_price_replacement_is_free_and_creates_no_refund(tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(
        tmp_path, settings_values={
            "shop.products.personality.price_xtr": 0})
    ensure_claim_schema(str(tmp_path / "shop.db"))
    resource = claims.personality_key(CHAT)
    try:
        store.insert_claim(held_claim(
            resource=resource, order_id="free-holder", user_id=OTHER,
            bid_xtr=0, bid_source="zero"))
        port = _port(store, catalog)
        view = await _view_for(port, user=THIRD, target={"text": "кот"})
        assert view.required_xtr == 0 and view.biddable is True
        awaiting = await _checkout_with_conflict(
            orders, catalog, view, buyer=THIRD, target={"text": "кот"})
        assert awaiting.quote.actual_price_xtr == 0
        await service.authorize_free(
            awaiting.order_id, user_id=THIRD,
            expected_version=awaiting.version,
            idempotency_key="free-auction", now=NOW)
        live = _claim_row(store, resource)
        assert len(live) == 1 and live[0].holder_order_id == awaiting.order_id
        assert live[0].bid_xtr == 0
        assert live[0].bid_source == auction.BID_SOURCE_ZERO
        replacement = store.replacements_for_new(awaiting.order_id)[0]
        assert replacement.refund_required is False
        assert replacement.new_bid_xtr == 0
        assert store.get("free-holder") is None
        # No fictional financial event for a free displacement.
        assert store.entries_for_order(awaiting.order_id) == []
    finally:
        store.close()


def test_free_replacement_creates_no_fictional_financial_event():
    spec = claims.ClaimSpec(claims.personality_key(CHAT))
    old = held_claim(resource=claims.personality_key(CHAT), order_id="free",
                     user_id=OTHER, bid_xtr=0, bid_source="zero")
    steps = auction.build_swap_plan(
        [spec], [old], order_id="new", user_id=BUYER, price_xtr=0,
        bid_source=auction.BID_SOURCE_ZERO, duration_seconds=HOUR,
        replace_terms={"resource_key": old.resource_key,
                       "holder_order_id": old.holder_order_id},
        refund_check=lambda _order_id: True, now=int(NOW.timestamp()))
    assert len(steps) == 1 and steps[0].replacement is not None
    assert steps[0].replacement.kind == auction.KIND_REPLACE
    assert steps[0].replacement.refund_required is False
    assert steps[0].new_claim.bid_xtr == 0
    assert steps[0].new_claim.bid_source == auction.BID_SOURCE_ZERO


def _offer_with_conflict(catalog, view):
    return catalog.evaluate(
        ProductKey.PERSONALITY, OfferContext(chat_id=CHAT, conflict=view),
        duration_seconds=HOUR)


def test_panel_product_card_shows_holder_bid_and_replacement_price():
    catalog = _catalog()
    view = claims.ConflictView(
        state=claims.ConflictState.EXCLUSIVE,
        resource_key=claims.personality_key(CHAT),
        holder_order_id="old", holder_user_id=OTHER,
        active_until=FUTURE, current_bid_xtr=100, required_xtr=200,
        factor_millis=2000, tier_price_xtr=100, biddable=True,
        revision=1)
    offer = _offer_with_conflict(catalog, view)
    from services.shop_panel import ShopProductOffer  # re-exported alias
    card = product_view(ShopProductOffer(
        catalog.get_spec(ProductKey.PERSONALITY),
        catalog.effective(ProductKey.PERSONALITY), (offer,)))
    text = card.text
    assert "Сейчас действует" in text
    # No technical/user id is ever rendered; the holder is human-readable.
    assert "другой участник" in text
    assert str(OTHER) not in text
    assert "Текущая ставка: 100 ★" in text
    assert "Стоимость перебития: 200 ★" in text
    # The confirm button carries the displayed price for re-validation.
    session = PanelSession(token="a" * 12, chat_id=CHAT, user_id=BUYER,
                           product_key=ProductKey.PERSONALITY,
                           duration_seconds=HOUR, stage="preview",
                           description="робот")
    preview = preview_view(session, offer)
    confirm = [button for row in preview.rows for button in row
               if button.data and ":c:" in button.data][0]
    action = parse_callback(confirm.data)
    assert action is not None and action.kind == "confirm"
    assert action.price_xtr == 200

    protected = claims.ConflictView(
        state=claims.ConflictState.BLOCKED,
        resource_key=claims.personality_key(CHAT),
        holder_order_id="vote", holder_user_id=THIRD,
        active_until=FUTURE, current_bid_xtr=100, biddable=False,
        protected=True, protected_reason=claims.REASON_VOTE_IN_PROGRESS,
        revision=1)
    blocked_card = product_view(ShopProductOffer(
        catalog.get_spec(ProductKey.PERSONALITY),
        catalog.effective(ProductKey.PERSONALITY),
        (_offer_with_conflict(catalog, protected),)))
    assert "идёт голосование" in blocked_card.text


def test_web_payload_exposes_conflict_and_auction_settings(tmp_path):
    from types import SimpleNamespace

    from web.api.shop import (
        _auction_payload,
        _conflict_payload,
        _replacements_payload,
    )

    catalog = _catalog()
    view = claims.ConflictView(
        state=claims.ConflictState.EXCLUSIVE,
        resource_key=claims.personality_key(CHAT),
        holder_order_id="old", holder_user_id=OTHER,
        active_until=FUTURE, current_bid_xtr=100, required_xtr=200,
        factor_millis=2000, tier_price_xtr=100, biddable=True, revision=1)
    payload = _conflict_payload(_offer_with_conflict(catalog, view))
    assert payload["state"] == "exclusive"
    assert payload["holder_user_id"] == OTHER
    assert payload["current_bid_xtr"] == 100
    assert payload["required_xtr"] == 200
    assert payload["biddable"] is True
    # The web payload shares the Mini App's canonical U+2605 price glyph.
    assert payload["price_label"] == "200 ★"

    settings = _auction_payload(catalog)
    assert settings["enabled"] is True
    assert settings["factor_millis"] == 2000
    assert settings["products"] == ["personality", "avatar"]

    path = str(tmp_path / "web.db")
    ensure_claim_schema(path)
    store = SQLiteShopStore(path)
    now = int(NOW.timestamp())
    try:
        store.insert_replacement(auction.Replacement(
            replacement_id=auction.replacement_id_for(
                "admin-new", claims.personality_key(CHAT)),
            resource_key=claims.personality_key(CHAT),
            kind=auction.KIND_ADMIN, new_order_id="admin-new",
            new_user_id=ADMIN, new_bid_xtr=0, replaced_order_id="old",
            replaced_user_id=OTHER, replaced_bid_xtr=100,
            replaced_revision=1, refund_required=True,
            snapshot={"holder_order_id": "old"},
            created_at=now, updated_at=now))
        history = _replacements_payload(
            SimpleNamespace(orders=SimpleNamespace(store=store)))
        assert len(history) == 1
        assert history[0]["admin_seizure"] is True
        assert history[0]["refund_required"] is True
        assert history[0]["created_at"]
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Corrective r2 — B1 web tiered quote / B5 catalog logger / B2 replayed fail
# ---------------------------------------------------------------------------


class _WebProvider:
    """Real claim-backed provider exposing both context entry points.

    The web draft path calls ``context_for_offer`` with the selected duration
    (B1); invoice/pre-checkout call the provider as an order callable.  Both
    must resolve the SAME claim view for the same term.
    """

    def __init__(self, port):
        self.port = port

    async def context_for_offer(self, product_key, *, user_id, chat_id,
                                duration_seconds=None, target=None,
                                exclude_order_id=None, now=None):
        view = await self.port.conflict_for(
            product_key=product_key, chat_id=chat_id, target=target,
            user_id=int(user_id), now=NOW,
            duration_seconds=duration_seconds)
        return OfferContext(chat_id=chat_id, target=target, conflict=view)

    async def context_for_order(self, order, *, duration_seconds=None):
        quote = order.quote
        duration = (duration_seconds if duration_seconds is not None
                    else (quote.duration_seconds
                          if quote is not None else None))
        target = None
        if quote is not None and isinstance(quote.terms, Mapping):
            target = quote.terms.get("payload") or quote.terms.get("params")
        return await self.context_for_offer(
            order.product_key, user_id=int(order.buyer_user_id),
            chat_id=(order.origin_chat_id or order.chat_id),
            duration_seconds=duration, target=target,
            exclude_order_id=order.order_id)

    async def __call__(self, order):
        return await self.context_for_order(order)


def _tiered_values() -> dict:
    cfg = values()
    cfg["shop.products.personality.tiers"] = [
        {"duration_seconds": HOUR, "price_xtr": 50, "label": "1 час"},
        {"duration_seconds": 6 * HOUR, "price_xtr": 150, "label": "6 часов"},
    ]
    return cfg


async def _web_checkout(service, *, duration, user_id=BUYER):
    from handlers import shop as handlers_shop
    from web.api import shop as web_shop

    request = SimpleNamespace(
        app=SimpleNamespace(state=SimpleNamespace(cache=None)))
    body = web_shop.CheckoutRequest(
        product_key="personality", duration_seconds=duration)
    previous = handlers_shop._shop_service
    handlers_shop._shop_service = service
    try:
        return await web_shop.shop_checkout(
            request, body, SimpleNamespace(id=int(user_id)), str(CHAT))
    finally:
        handlers_shop._shop_service = previous


@pytest.mark.asyncio
async def test_web_tiered_quote_uses_selected_duration_and_precheckout(
        tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(
        tmp_path, settings_values=_tiered_values())
    ensure_claim_schema(str(tmp_path / "shop.db"))
    resource = claims.personality_key(CHAT)
    try:
        store.insert_claim(held_claim(
            resource=resource, order_id="old", user_id=OTHER, bid_xtr=0))
        port = _port(store, catalog)
        service.context_provider = _WebProvider(port)

        # 6h tier (150) at bid 0 → the web quote, invoice and pre-checkout
        # must all use 150, not the default 1h tier (50).
        resp = await _web_checkout(service, duration=6 * HOUR)
        assert resp["status"] == "invoice_created", resp
        assert resp["amount_xtr"] == 150
        assert resp["actual_price_xtr"] == 150
        assert resp["tier_label"] == "6 часов"
        order = store.get(resp["order_id"])
        quote = order.quote
        assert quote.duration_seconds == 6 * HOUR
        assert quote.terms["replace"]["required_xtr"] == 150
        assert quote.terms["replace"]["tier_price_xtr"] == 150
        assert bot.invoices[-1]["prices"][0].amount == 150

        pre = await service.handle_pre_checkout(
            query_id="pre-6h", payer_user_id=BUYER, currency=XTR,
            total_amount=150, invoice_payload=payload_for(order), now=NOW)
        assert pre.approved is True, pre

        # 1h tier of the same live claim is 50, still server-computed.
        resp_1h = await _web_checkout(service, duration=HOUR)
        assert resp_1h["status"] == "invoice_created", resp_1h
        assert resp_1h["amount_xtr"] == 50
        order_1h = store.get(resp_1h["order_id"])
        assert order_1h.quote.terms["replace"]["required_xtr"] == 50

        # Panel/Telegram for the same state is unchanged: same 6h price.
        telegram = await service.start_purchase(
            ProductKey.PERSONALITY, user_id=THIRD, chat_id=CHAT,
            duration_seconds=6 * HOUR, target={"text": "новый"}, now=NOW)
        assert telegram.offer.price_xtr == 150
        assert telegram.invoice is not None
        assert telegram.invoice.amount_xtr == 150
    finally:
        store.close()


@pytest.mark.asyncio
async def test_web_tiered_quote_with_live_bid_uses_computed_price(tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(
        tmp_path, settings_values=_tiered_values())
    ensure_claim_schema(str(tmp_path / "shop.db"))
    try:
        store.insert_claim(held_claim(
            resource=claims.personality_key(CHAT), order_id="old",
            user_id=OTHER, bid_xtr=100))
        port = _port(store, catalog)
        service.context_provider = _WebProvider(port)

        # max(6h tariff 150, ceil(100 * 2000 / 1000)=200) = 200.
        resp = await _web_checkout(service, duration=6 * HOUR)
        assert resp["status"] == "invoice_created", resp
        assert resp["amount_xtr"] == 200
        order = store.get(resp["order_id"])
        assert order.quote.terms["replace"]["required_xtr"] == 200
        assert order.quote.terms["replace"]["tier_price_xtr"] == 150
        assert bot.invoices[-1]["prices"][0].amount == 200

        pre = await service.handle_pre_checkout(
            query_id="pre-live-bid", payer_user_id=BUYER, currency=XTR,
            total_amount=200, invoice_payload=payload_for(order), now=NOW)
        assert pre.approved is True, pre
    finally:
        store.close()


def test_build_quote_claim_mapping_rejection_is_offer_unavailable():
    # B5: the catalog must translate a claim-mapping contract violation into
    # the typed OfferUnavailable, not raise NameError from a missing logger.
    catalog = _catalog()
    context = OfferContext(
        chat_id=CHAT,
        target={"text": "план", "plan": {"claims": "not-a-list"}})
    with pytest.raises(OfferUnavailable):
        catalog.build_quote(
            ProductKey.TASK, context, buyer_user_id=BUYER,
            quote_id="bad-plan")


@pytest.mark.asyncio
async def test_fail_order_after_displacement_refund_is_idempotent(tmp_path):
    store, catalog, orders, service, bot, grants, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    resource = claims.personality_key(CHAT)
    try:
        first = await _checkout_with_conflict(
            orders, catalog, None, buyer=BUYER, target={"text": "пират"})
        await _buy_for(service, first, payer=BUYER, charge="charge-a")
        port = _port(store, catalog)
        view = await _view_for(port, user=OTHER, target={"text": "робот"})
        second = await _checkout_with_conflict(
            orders, catalog, view, buyer=OTHER, target={"text": "робот"})
        await _buy_for(service, second, payer=OTHER, charge="charge-b")
        worker = ShopOrderExecuteWorker(
            store=store, orders=orders, grants=FakeGrants(),
            effects=None, db=None, now_fn=lambda: NOW)
        await worker._on_effect_applied(
            store.get(second.order_id), "directive:new")

        displaced = store.get(first.order_id)
        assert displaced.financial_state is FinancialState.REFUND_PENDING
        before = [entry for entry in store.entries_for_order(first.order_id)
                  if entry.requires_refund]
        assert len(before) == 1

        # The displaced order's own late job must not raise
        # PaymentStateError nor queue a second refund for the same charge.
        await worker._fail_order(first.order_id, "claim_lost")

        after = [entry for entry in store.entries_for_order(first.order_id)
                 if entry.requires_refund]
        assert len(after) == 1
        still = store.get(first.order_id)
        assert still.financial_state is FinancialState.REFUND_PENDING
        assert still.status is OrderStatus.PAID
        assert _claim_row(store, resource)[0].holder_order_id == second.order_id
    finally:
        store.close()
