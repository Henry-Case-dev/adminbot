"""SHOP-AUCTION-01 rev30 — formal refund-obligation idempotence (TX-R4-01).

The reverse settlement writes claim releases, the refund obligation and the
replacement in one SQLite transaction. A real ledger INSERT fault on the
**second** refund must roll back the first release/refund and leave no
replacement; a retry/restart then writes both obligations exactly once for a
truthful 75 and 50 payment, and the simulated external refund boundary pays
each once.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services import shop_claims as claims
from services.shop_catalog import (
    AuthorizationSource,
    MappingSettings,
    ProductKey,
    ProductScope,
    Quote,
    ShopCatalog,
)
from services.shop_orders import (
    FinancialState,
    Order,
    OrderService,
    OrderStatus,
    PaymentRecord,
    RefundNotAllowed,
)
from services.shop_store import SQLiteShopStore, reconcile_refunds_async
from services.shop_vote_lifecycle import ShopVoteLifecycle
from services.stars_payments import (
    LedgerConflict,
    LedgerEntry,
    LedgerKind,
)

NOW = datetime(2026, 12, 13, 12, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
TARGET = 5005
BUYER_A = 7001
BUYER_B = 7002
OTHER_PAYER = 7002
THIRD = 7009
FUTURE = int(NOW.timestamp()) + 3600


def _schema(store: SQLiteShopStore) -> None:
    for ddl in claims.SHOP_CLAIMS_DDL:
        store._conn.execute(ddl)
    store._conn.commit()


def _quote(order_id, amount):
    return Quote(
        quote_id=f"q:{order_id}", revision=1,
        product_key=ProductKey.MODERATION, scope=ProductScope.CHAT,
        chat_id=CHAT, origin_chat_id=CHAT, duration_seconds=600,
        directives=(), list_price_xtr=amount, actual_price_xtr=amount,
        currency="XTR", authorization_source=AuthorizationSource.STARS,
        pricing_revision="r1", nonce=f"n:{order_id}", terms={},
        frozen_at=NOW)


def _order(order_id, amount, payer):
    return Order(
        order_id=order_id, product_key=ProductKey.MODERATION,
        buyer_user_id=payer, chat_id=CHAT, origin_chat_id=CHAT,
        status=OrderStatus.DELIVERED, quote=_quote(order_id, amount),
        draft_revision=1, created_at=NOW, updated_at=NOW, version=1,
        financial_state=FinancialState.STARS_PAID,
        payment=PaymentRecord(
            charge_id=f"charge:{order_id}", amount_xtr=amount,
            currency="XTR", payer_user_id=payer, payload_nonce=f"n:{order_id}",
            paid_at=NOW))


def _contribution(order_id, amount, payer):
    return claims.Claim(
        resource_key=claims.moderation_key(CHAT, TARGET),
        holder_order_id=order_id, holder_user_id=payer,
        mode=claims.ClaimMode.SHARED, state=claims.ClaimState.HELD,
        protected=True,
        value={"kind": "moderation_contribution",
               "capability": "mute", "vote_id": f"v:{order_id}"},
        bid_xtr=amount, bid_source="stars", revision=1,
        active_until=FUTURE, created_at=int(NOW.timestamp()),
        updated_at=int(NOW.timestamp()))


def _build(tmp_path):
    store = SQLiteShopStore(str(tmp_path / "r5.db"))
    _schema(store)
    orders = OrderService(store, ShopCatalog(settings=MappingSettings({})))
    for order_id, amount, payer in (("older", 75, BUYER_A),
                                    ("newer", 50, BUYER_B)):
        store.create(_order(order_id, amount, payer))
        store.insert_claim(_contribution(order_id, amount, payer))
        # Truthful original payment credits (retained through the refund).
        store.append(LedgerEntry(
            entry_id=f"pay-{order_id}", kind=LedgerKind.PAYMENT_CREDIT,
            order_id=order_id, charge_id=f"charge:{order_id}",
            amount_xtr=amount, balance_effect_xtr=amount,
            idempotency_key=f"pay:{order_id}", created_at=NOW,
            requires_refund=False, payer_user_id=payer))
    live = store.live_claims((claims.moderation_key(CHAT, TARGET),),
                             now=int(NOW.timestamp()))
    agreement = claims.moderation_reverse_terms(
        live, chat_id=CHAT, target_user_id=TARGET, capability="unmute",
        requester_user_id=THIRD, base_price_xtr=300, factor_millis=2000,
        now=int(NOW.timestamp()))
    spec = claims.ClaimSpec(
        claims.moderation_key(CHAT, TARGET),
        mode=claims.ClaimMode.EXCLUSIVE, protected=True,
        active_until=FUTURE)
    reverse_order = SimpleNamespace(
        order_id="reverse", buyer_user_id=THIRD, chat_id=CHAT,
        payment=PaymentRecord(
            charge_id="charge:reverse", amount_xtr=300, currency="XTR",
            payer_user_id=THIRD, payload_nonce="rev", paid_at=NOW),
        quote=SimpleNamespace(
            terms={"params": {"capability": "unmute",
                              "target_user_id": TARGET, "chat_id": CHAT},
                   "claims": [spec.as_terms()], "replace": agreement},
            actual_price_xtr=300))
    vote = SimpleNamespace(
        vote_id="reverse-vote", kind="moderation",
        intent={"capability": "unmute", "target_user_id": TARGET},
        execution_ref="reverse-ref", baseline={})
    lifecycle = ShopVoteLifecycle(
        store=SimpleNamespace(get=lambda _vid: None),
        orders=orders, bot=None, grants=None, db=None,
        now_fn=lambda: int(NOW.timestamp()))
    return store, orders, lifecycle, vote, reverse_order, agreement


def _states(store):
    rows = store._conn.execute(
        "SELECT holder_order_id,state FROM shop_service_claims "
        "WHERE resource_key=? ORDER BY holder_order_id",
        (claims.moderation_key(CHAT, TARGET),)).fetchall()
    return {str(row[0]): str(row[1]) for row in rows}


def _adjustments(store):
    return [e for e in store.entries_for_order("older")
            + store.entries_for_order("newer")
            if e.kind is LedgerKind.ADJUSTMENT]


def test_real_second_refund_insert_fault_rolls_back_then_retry_once(tmp_path):
    store, orders, lifecycle, vote, reverse_order, agreement = _build(tmp_path)
    try:
        real_append = store.append
        calls = {"n": 0}

        def fail_second(entry):
            if entry.kind is LedgerKind.ADJUSTMENT:
                calls["n"] += 1
                if calls["n"] == 2:
                    raise sqlite3.OperationalError("disk I/O error")
            return real_append(entry)

        store.append = fail_second
        with pytest.raises(sqlite3.OperationalError):
            lifecycle._settle_moderation_commerce(vote, reverse_order)

        # Atomic rollback: both claims held, no refund adjustment, no
        # replacement, no partial order refund.
        assert _states(store) == {"older": "held", "newer": "held"}
        assert _adjustments(store) == []
        assert store.replacements_for_new(reverse_order.order_id) == ()
        for holder in ("older", "newer"):
            assert store.get(holder).refund is None

        # Retry after the fault (same frozen agreement) writes both once.
        store.append = real_append
        lifecycle._settle_moderation_commerce(vote, reverse_order)
        assert _states(store) == {"older": "released", "newer": "released"}
        adjustments = _adjustments(store)
        assert sorted((e.order_id, e.amount_xtr) for e in adjustments) == [
            ("newer", 50), ("older", 75)]
        replacements = store.replacements_for_new(reverse_order.order_id)
        assert len(replacements) == 1 and replacements[0].refund_queued is True
        for holder in ("older", "newer"):
            assert store.get(holder).refund is not None
            assert store.get(holder).financial_state is \
                FinancialState.REFUND_PENDING

        # Replay is idempotent: no second replacement/adjustment/refund.
        lifecycle._settle_moderation_commerce(vote, reverse_order)
        assert len(_adjustments(store)) == 2
        assert len(store.replacements_for_new(reverse_order.order_id)) == 1

        # Simulated external refund boundary: each 75 and 50 exactly once.
        class RefundAPI:
            def __init__(self):
                self.calls = []

            async def refund(self, charge, amount):
                self.calls.append((charge, int(amount)))
                return f"r:{charge}"

        api = RefundAPI()
        first = __import__("asyncio").run(reconcile_refunds_async(
            store, orders, api, now=NOW))
        assert first and all(r.get("outcome") == "confirmed" for r in first)
        assert len(api.calls) == 2
        assert set(api.calls) == {("charge:older", 75), ("charge:newer", 50)}
        second = __import__("asyncio").run(reconcile_refunds_async(
            store, orders, api, now=NOW))
        assert not [r for r in second if r.get("outcome") == "confirmed"]
        assert len(api.calls) == 2
        # Original payment credits retained; each displaced order refunded.
        for holder, amount in (("older", 75), ("newer", 50)):
            kinds = [e.kind for e in store.entries_for_order(holder)]
            assert LedgerKind.PAYMENT_CREDIT in kinds
            assert LedgerKind.REFUND_CONFIRMED in kinds
            assert store.get(holder).status is OrderStatus.REFUNDED
    finally:
        store.close()


class _FakeOrders:
    def __init__(self, *, existing=None, refund_error=None):
        self.store = SimpleNamespace(append=self._append)
        self.existing = existing
        self.refund_error = refund_error
        self.pending = []
        self.appended = []

    def _append(self, entry):
        if self.existing is None:
            self.appended.append(entry)
            return entry, True
        return self.existing, False

    def record_refund_pending(self, order_id, refund, **kwargs):
        if self.refund_error is not None:
            raise self.refund_error
        self.pending.append(order_id)


def _pending_order():
    return SimpleNamespace(
        order_id="older",
        payment=SimpleNamespace(charge_id="charge:older", amount_xtr=75,
                                payer_user_id=BUYER_A),
        version=1)


def test_pending_duplicate_only_same_consistent_obligation():
    order = _pending_order()
    # Exact consistent durable obligation -> idempotent, no raise.
    existing = LedgerEntry(
        entry_id="e", kind=LedgerKind.ADJUSTMENT, order_id="older",
        charge_id="charge:older", amount_xtr=75, balance_effect_xtr=0,
        idempotency_key="shop-vote-refund:older:charge:older",
        created_at=NOW, requires_refund=True, payer_user_id=BUYER_A)
    fake = _FakeOrders(existing=existing)
    lifecycle = ShopVoteLifecycle(
        store=SimpleNamespace(get=lambda _vid: None), orders=fake, bot=None,
        grants=None, db=None, now_fn=lambda: int(NOW.timestamp()))
    assert lifecycle._record_pending(order, "superseded_by_bid", 75) is True
    assert fake.pending == ["older"]

    # Same key but a different payer is a conflict, not idempotence.
    fake.existing = LedgerEntry(
        entry_id="e", kind=LedgerKind.ADJUSTMENT, order_id="older",
        charge_id="charge:older", amount_xtr=75, balance_effect_xtr=0,
        idempotency_key="shop-vote-refund:older:charge:older",
        created_at=NOW, requires_refund=True, payer_user_id=OTHER_PAYER)
    with pytest.raises(LedgerConflict):
        lifecycle._record_pending(order, "superseded_by_bid", 75)

    # Genuine ledger write error propagates.
    fake2 = _FakeOrders()
    fake2.store = SimpleNamespace(
        append=lambda _e: (_ for _ in ()).throw(
            sqlite3.OperationalError("disk I/O error")))
    lifecycle2 = ShopVoteLifecycle(
        store=SimpleNamespace(get=lambda _vid: None), orders=fake2, bot=None,
        grants=None, db=None, now_fn=lambda: int(NOW.timestamp()))
    with pytest.raises(sqlite3.OperationalError):
        lifecycle2._record_pending(order, "superseded_by_bid", 75)

    # A genuine order write error propagates (not swallowed).
    fake3 = _FakeOrders(refund_error=RuntimeError("order write failed"))
    lifecycle3 = ShopVoteLifecycle(
        store=SimpleNamespace(get=lambda _vid: None), orders=fake3, bot=None,
        grants=None, db=None, now_fn=lambda: int(NOW.timestamp()))
    with pytest.raises(RuntimeError):
        lifecycle3._record_pending(order, "superseded_by_bid", 75)

    # Only an already-terminal/refunded order is an expected duplicate.
    fake4 = _FakeOrders(
        refund_error=RefundNotAllowed("older", "confirmed_refund_exists"))
    lifecycle4 = ShopVoteLifecycle(
        store=SimpleNamespace(get=lambda _vid: None), orders=fake4, bot=None,
        grants=None, db=None, now_fn=lambda: int(NOW.timestamp()))
    assert lifecycle4._record_pending(
        order, "superseded_by_bid", 75) is True

