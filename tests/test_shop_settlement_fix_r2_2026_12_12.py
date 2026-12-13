"""SHOP-AUCTION-01 rev12 / SHOP-CONFLICT-MODEL-01 rev8 — r2 corrections.

Reviewer-confirmed active-path defects after ca2ed594:

* G2 — chat-wide behavior rules must have a canonical server resource identity
  (not be silently dropped);
* C2 — the protected vote claim must persist past the poll deadline until the
  actual terminal result (no paid competitor in the close→process window);
* C3 — a paid mute/ban vote must promote its acquisition claim into the
  authoritative ``moderation_contribution`` (reverse pricing/refund input);
* C4 — an unconfirmed protection write must fail closed before ``send_poll``
  without losing the paid order's refund obligation.

The product store/lifecycle/plan are real; Telegram/Stars are the existing
simulator seam.
"""
from __future__ import annotations

import os
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services import shop_claims as claims
from services.shop_catalog import (
    MappingSettings,
    OfferUnavailable,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_context import (
    BotVotePort,
    ClaimContextPort,
    ShopContextProvider,
    StoreSlotPort,
)
from services.shop_orders import OrderStatus
from services.shop_store import SQLiteShopStore
from services.shop_task_effect import TaskEffect
from services import managed_directives
from services.shop_personality_session import (
    overlay_holders,
    remove_overlay_holder,
)

from services.shop_vote_lifecycle import ShopVoteLifecycle
from services.shop_votes import KIND_MODERATION
from tests.support.vote_simulation import (
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    build_stack,
    latest_vote,
    moderation_target,
    personality_target,
    purchase,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
CHAT = DEFAULT_CHAT
BUYER = 7001
OTHER = 7002
TARGET = DEFAULT_TARGET
FUTURE = int(NOW.timestamp()) + 3600
HOUR = 3600


def _catalog() -> ShopCatalog:
    return ShopCatalog(settings=MappingSettings({
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality_vote.price_xtr": 0,
        "shop.products.task.price_xtr": 0,
        "shop.products.moderation.price_xtr": 75,
    }))


class _Access:
    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id)))


class _MemOverrides:
    def __init__(self):
        self.docs = {}

    async def get(self, chat_id):
        return self.docs.get(int(chat_id))

    async def apply(self, chat_id, document):
        self.docs[int(chat_id)] = dict(document)
        return True

    async def clear(self, chat_id, **_kwargs):
        self.docs.pop(int(chat_id), None)
        return True


def _register_effects(stack):
    from services.shop_personality_effect import PersonalityEffect
    from services.shop_task_effect import TaskEffect
    stack.effects.register(ProductKey.TASK,
                           TaskEffect(db=stack.db, now_fn=lambda: stack.now))
    stack.effects.register(
        ProductKey.PERSONALITY,
        PersonalityEffect(db=stack.db, overrides=_MemOverrides(),
                          now_fn=lambda: stack.now))


def _claim_aware_provider(stack):
    port = ClaimContextPort(
        stack.shop_store, legacy=StoreSlotPort(stack.shop_store),
        allow_replacement=True, catalog=stack.catalog,
        now_fn=lambda: stack.now)
    stack.service.context_provider = ShopContextProvider(
        catalog=stack.catalog, access_port=_Access(),
        slot_port=port, vote_port=BotVotePort(stack.bot),
        effects=stack.effects, claim_port=port,
        now_fn=lambda: stack.now)
    return port


def _live(store, order_id):
    return [c for c in store.claims_for_order(str(order_id))
            if str(getattr(c.state, "value", c.state)) in ("pending", "held")]


# ---------------------------------------------------------------------------
# H1 — compatible shared behavior overlays coexist with real lifetimes
# ---------------------------------------------------------------------------


class _HolderOverrides:
    """Holder-aware in-memory overrides mirroring the production contract."""

    def __init__(self, now_fn):
        self.now_fn = now_fn
        self.docs = {}

    async def get(self, chat_id):
        return self.docs.get(int(chat_id))

    async def apply(self, chat_id, document):
        self.docs[int(chat_id)] = dict(document)
        return True

    async def clear(self, chat_id, *, order_id="", directive_id=""):
        document, hit = remove_overlay_holder(
            self.docs.get(int(chat_id)), order_id=order_id,
            directive_id=directive_id, now=self.now_fn())
        if not hit:
            return True
        if document is None:
            self.docs.pop(int(chat_id), None)
        else:
            self.docs[int(chat_id)] = document
        return True

    async def get_for_user(self, chat_id, user_id):
        return self.docs.get((int(chat_id), int(user_id)))

    async def apply_for_user(self, chat_id, user_id, document):
        self.docs[(int(chat_id), int(user_id))] = dict(document)
        return True

    async def clear_for_user(self, chat_id, user_id, *, order_id="",
                             directive_id=""):
        key = (int(chat_id), int(user_id))
        document, hit = remove_overlay_holder(
            self.docs.get(key), order_id=order_id,
            directive_id=directive_id, now=self.now_fn())
        if not hit:
            return True
        if document is None:
            self.docs.pop(key, None)
        else:
            self.docs[key] = document
        return True


class _Sender:
    def __init__(self):
        self.sent = []

    async def __call__(self, chat_id, text, reply_to=None):
        self.sent.append((int(chat_id), str(text), reply_to))


async def _paid_task(stack, *, buyer, text, value):
    plan = {
        "steps": [{"action": "behavior", "mode": "set", "text": text,
                   "expires_at": FUTURE,
                   "target_user_id": {"$ref": "targets.addressed_user_id"}}],
        "trigger": {"kind": "at", "at": int(stack.now.timestamp()) + 60},
        "expires_at": FUTURE,
        "targets": {"addressed_user_id": TARGET},
        "claims": [{"resource": "behavior", "dimension": "answer_language",
                    "value": value}],
    }
    res = await stack.service.start_purchase(
        ProductKey.TASK, user_id=int(buyer), chat_id=CHAT,
        duration_seconds=HOUR, target={"text": text, "plan": plan},
        now=stack.now)
    invoice = res.invoice
    assert invoice is not None
    paid = await stack.service.handle_successful_payment(
        payer_user_id=int(buyer), chat_id=CHAT, currency="XTR",
        total_amount=int(invoice.amount_xtr),
        invoice_payload=invoice.payload,
        charge_id=f"charge:{res.order.order_id}",
        paid_at=stack.now, now=stack.now)
    assert paid.enqueued, paid.reason
    return res.order


@pytest.mark.asyncio
async def test_compatible_shared_behavior_overlays_coexist_and_survive_cancel(
        tmp_path):
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.task.price_xtr": 50}))
    stack = await build_stack(tmp_path, catalog=catalog, now=NOW,
                              members={BUYER: "member", OTHER: "member",
                                       TARGET: "member"})
    try:
        overrides = _HolderOverrides(lambda: stack.now.timestamp())
        stack.effects.register(
            ProductKey.TASK,
            TaskEffect(db=stack.db, overrides=overrides,
                       now_fn=lambda: stack.now).handler)
        _claim_aware_provider(stack)
        first = await _paid_task(
            stack, buyer=BUYER, text="отвечай по-латыни", value="latin")
        second = await _paid_task(
            stack, buyer=OTHER, text="тоже по-латыни", value="latin")
        key = claims.behavior_key(CHAT, TARGET, "answer_language")
        live = stack.shop_store.live_claims((key,), now=int(stack.now.timestamp()))
        assert len([c for c in live
                    if c.holder_order_id == first.order_id]) == 1
        assert len([c for c in live
                    if c.holder_order_id == second.order_id]) == 1

        await stack.run_shop_worker()
        sender = _Sender()
        executor = managed_directives.build_tool_executor(
            None, bot=stack.bot, sender=sender, db=stack.db,
            overrides=overrides, now_fn=lambda: stack.now.timestamp())
        runner = managed_directives.DirectiveRunner(
            stack.db, executor=executor, worker_id="shared-overlay",
            settlement=stack.worker.settle_directive)
        stack.advance(61)
        await runner.run_due(now=int(stack.clock["now"]))

        assert stack.shop_store.get(first.order_id).status is \
            OrderStatus.DELIVERED
        assert stack.shop_store.get(second.order_id).status is \
            OrderStatus.DELIVERED
        overlay = overrides.docs[(CHAT, TARGET)]
        # Both independently purchased compatible texts are effective (formal
        # composition), not a representative label.
        assert "отвечай по-латыни" in overlay["core_text"]
        assert "тоже по-латыни" in overlay["core_text"]
        initial = overlay_holders(overlay, now=stack.now.timestamp())
        assert {h["order_id"] for h in initial} == {
            first.order_id, second.order_id}
        # Cancelling one holder keeps the other purchase's effect.
        await overrides.clear_for_user(CHAT, TARGET, order_id=first.order_id)
        remaining = overrides.docs.get((CHAT, TARGET))
        assert remaining is not None
        holders = overlay_holders(remaining, now=stack.now.timestamp())
        assert len(holders) == 1
        assert holders[0]["order_id"] == second.order_id
        assert remaining["core_text"] == "тоже по-латыни"
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# C2 — protection survives poll close until the real terminal outcome
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_vote_protection_holds_after_deadline_until_terminal(tmp_path):
    members = {uid: "member" for uid in (BUYER, OTHER, 11, 12, 13)}
    stack = await build_stack(tmp_path, catalog=_catalog(), now=NOW,
                              members=members)
    try:
        _register_effects(stack)
        _claim_aware_provider(stack)
        vote_order = await purchase(
            stack, ProductKey.PERSONALITY_VOTE, buyer=OTHER, price=0,
            duration_seconds=HOUR,
            target=personality_target(text="коллективная личность"))
        await stack.run_shop_worker()
        vote = latest_vote(stack, vote_order.order_id)
        assert vote.state == "open"
        assert _live(stack.shop_store, vote_order.order_id)
        # Past the poll deadline but BEFORE the result is processed: the
        # acquisition claim is still live, so a paid competitor cannot buy.
        stack.advance(int(vote.closes_at - int(stack.now.timestamp())) + 5)
        with pytest.raises(OfferUnavailable):
            await stack.service.start_purchase(
                ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
                duration_seconds=HOUR, target={"text": "Ты пират"},
                now=stack.now)
        # The real terminal outcome releases the protected claim.
        await stack.run_vote_worker()
        assert latest_vote(stack, vote_order.order_id).state in (
            "rejected", "executed", "failed")
        assert _live(stack.shop_store, vote_order.order_id) == []
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# C3 — paid mute vote promotes the acquisition claim into a contribution
# ---------------------------------------------------------------------------


def _claim_schema(store: SQLiteShopStore) -> None:
    conn = getattr(store, "_conn", None)
    assert conn is not None
    for ddl in claims.SHOP_CLAIMS_DDL:
        conn.execute(ddl)
    conn.commit()


class _StaticVoteStore:
    def __init__(self, vote):
        self.vote = vote

    def get(self, vote_id):
        return self.vote if str(vote_id) == str(self.vote.vote_id) else None


def test_paid_mute_vote_promotes_contribution_and_is_not_released(tmp_path):
    path = str(tmp_path / "claims.db")
    store = SQLiteShopStore(path)
    try:
        _claim_schema(store)
        key = claims.moderation_key(CHAT, TARGET)
        store.insert_claim(claims.Claim(
            resource_key=key, holder_order_id="mod-order",
            holder_user_id=BUYER, mode=claims.ClaimMode.EXCLUSIVE,
            state=claims.ClaimState.PENDING, protected=True,
            value={"kind": "collective_vote", "vote_kind": KIND_MODERATION,
                   "vote_id": "vote-1"}, revision=1, active_until=0,
            created_at=int(NOW.timestamp()), updated_at=int(NOW.timestamp())))
        vote = SimpleNamespace(
            vote_id="vote-1", kind=KIND_MODERATION, chat_id=CHAT,
            intent={"capability": "mute", "target_user_id": TARGET},
            execution_ref="mod-ref", baseline={})
        lifecycle = ShopVoteLifecycle(
            store=_StaticVoteStore(vote),
            orders=SimpleNamespace(store=store),
            bot=None, grants=None, db=None,
            now_fn=lambda: int(NOW.timestamp()))
        spec = claims.ClaimSpec(key, mode=claims.ClaimMode.EXCLUSIVE,
                                protected=True, active_until=0)
        order = SimpleNamespace(
            order_id="mod-order", buyer_user_id=BUYER, chat_id=CHAT,
            quote=SimpleNamespace(terms={"claims": [spec.as_terms()]}),
            payment=SimpleNamespace(amount_xtr=75))
        lifecycle._settle_moderation_commerce(vote, order)
        rows = [c for c in store.claims_for_order("mod-order")
                if c.value.get("kind") == "moderation_contribution"]
        assert len(rows) == 1
        contribution = rows[0]
        assert contribution.mode is claims.ClaimMode.SHARED
        assert contribution.state is claims.ClaimState.HELD
        assert contribution.protected is True
        assert contribution.bid_xtr == 75
        assert contribution.bid_source == "stars"
        assert contribution.value["capability"] == "mute"
        # The reverse/refund pricing seam now sees the paid contribution.
        live = store.live_claims((key,))
        assert claims.moderation_contributions(live, "mute") == (
            contribution,)
        assert claims.moderation_contribution_terms(
            (contribution,))[0]["bid_xtr"] == 75
        # Terminal cleanup must NOT release the authoritative contribution.
        lifecycle.release_vote_claim(vote, "vote_executed")
        assert claims.moderation_contributions(
            store.live_claims((key,)), "mute") == (contribution,)
        # A repeated settlement is idempotent (no duplicate contribution).
        lifecycle._settle_moderation_commerce(vote, order)
        assert len([c for c in store.claims_for_order("mod-order")
                    if c.value.get("kind") == "moderation_contribution"]) == 1
    finally:
        store.close()


# ---------------------------------------------------------------------------
# C4 — unconfirmed protection write fails closed before send_poll
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_unconfirmed_claim_write_does_not_publish_or_lose_paid_order(
        tmp_path):
    stack = await build_stack(tmp_path, catalog=_catalog(), now=NOW,
                              members={BUYER: "member", TARGET: "member"})
    try:
        original = stack.shop_store.insert_claim

        def boom(*_args, **_kwargs):
            raise RuntimeError("disk write failed")

        stack.shop_store.insert_claim = boom
        order = await purchase(
            stack, ProductKey.MODERATION, buyer=BUYER, price=75,
            duration_seconds=600, target=moderation_target())
        results = await stack.run_shop_worker()
        # No poll was exposed without protection.
        assert stack.session.poll_requests == []
        # The already-paid order is not silently lost: the failed effect is
        # closed honestly (worker result/order state) with a refund obligation.
        assert results and all(r.status == "failed" for r in results), results
        current = stack.shop_store.get(order.order_id)
        assert current.status in (OrderStatus.FAILED, OrderStatus.REFUNDED)
        # The already-paid 75 Stars are not lost: a durable refund obligation
        # (order refund + outbox + ledger adjustment) exists.
        refunds = [e for e in stack.shop_store.outbox_entries()
                   if e.order_id == order.order_id and e.requires_refund]
        assert refunds, "unconfirmed protection must not lose the paid refund"
        assert current.refund is not None and current.refund.status == "pending"
        stack.shop_store.insert_claim = original
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_claim_acquire_unknown_failure_is_failed_and_replay_is_ok(
        tmp_path):
    stack = await build_stack(tmp_path, catalog=_catalog(), now=NOW)
    try:
        vote = SimpleNamespace(kind="personality_vote", chat_id=CHAT,
                               vote_id="v")
        order = SimpleNamespace(order_id="o", buyer_user_id=BUYER)
        first = stack.lifecycle.acquire_vote_claim(
            vote=vote, order=order, intent={}, now=int(NOW.timestamp()),
            active_until=0)
        assert first == "ok"
        # Same-order retry is an idempotent success, never a false failure.
        again = stack.lifecycle.acquire_vote_claim(
            vote=vote, order=order, intent={}, now=int(NOW.timestamp()),
            active_until=0)
        assert again == "ok"
        original = stack.shop_store.insert_claim
        stack.shop_store.insert_claim = lambda *a, **k: (_ for _ in ()).throw(
            RuntimeError("unknown"))
        try:
            order2 = SimpleNamespace(order_id="o2", buyer_user_id=BUYER)
            assert stack.lifecycle.acquire_vote_claim(
                vote=vote, order=order2, intent={},
                now=int(NOW.timestamp()), active_until=0) == "failed"
        finally:
            stack.shop_store.insert_claim = original
    finally:
        await stack.close()
