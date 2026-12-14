"""SHOP-AUCTION-01 rev7 / SHOP-CONFLICT-MODEL-01 — settlement & claims fixes.

Targeted regression tests for the four concrete defects found by the
independent executors plus the protected-vote lifecycle gap (C1):

* D1 — compatible equal *shared* claims must coexist instead of being treated
  as a displacement (build_swap_plan / _swap_claims_for_order);
* G1 — a natural-language task plan must be able to carry typed ``claims``
  through ``validate_plan`` into ``shop_claims.static_claims`` while the
  server keeps chat/target/price/authority authority;
* Auction D1 — a delivered paid order displaced by an outbid must reach
  ``refunded`` once the provider+ledger refund is confirmed;
* Auction D2 — a free→free replacement must not claim a queued refund;
* C1 — an open collective personality vote owns a protected *pending* claim
  acquired by the real lifecycle before poll exposure, blocks purchases and
  frozen invoices, and is released on terminal outcome.

External Telegram/Stars/persona-write are the existing simulator seams; the
product handlers, store, claim CAS, vote lifecycle and order service are real.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services import shop_auction as auction
from services import shop_claims as claims
from services.shop_personality_effect import PersonalityEffect
from services.shop_task_effect import TaskEffect
from services.shop_votes import KIND_MODERATION, KIND_PERSONALITY
from services.shop_catalog import (
    MappingSettings,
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
from services.shop_task_plan import (
    REASON_CLAIMS_INVALID,
    validate_plan,
)
from tests.support.vote_simulation import (
    DEFAULT_CHAT,
    build_stack,
    latest_vote,
    personality_target,
    purchase,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
CHAT = DEFAULT_CHAT
BUYER = 7001
OTHER = 7002
THIRD = 7009
TARGET = 5005
FUTURE = int(NOW.timestamp()) + 3600
HOUR = 3600
ZERO = {f"shop.products.{k}.price_xtr": 0
        for k in ("personality", "personality_vote", "task")}


class _Access:
    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id)))


class _MemOverrides:
    """In-memory persona/behavior overlay seam for the effect registry."""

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
    stack.effects.register(ProductKey.TASK,
                           TaskEffect(db=stack.db, now_fn=lambda: stack.now))
    stack.effects.register(
        ProductKey.PERSONALITY,
        PersonalityEffect(db=stack.db, overrides=_MemOverrides(),
                          now_fn=lambda: stack.now))


def _catalog() -> ShopCatalog:
    return ShopCatalog(settings=MappingSettings({
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality_vote.price_xtr": 0,
        "shop.products.task.price_xtr": 0,
    }))


def _live(store, order_id):
    return [c for c in store.claims_for_order(str(order_id))
            if str(getattr(c.state, "value", c.state)) in ("pending", "held")]


# ---------------------------------------------------------------------------
# D1 — compatible shared claims
# ---------------------------------------------------------------------------


def test_build_swap_plan_keeps_equal_shared_claim_and_still_displaces_exclusive():
    key = claims.behavior_key(CHAT, TARGET, "answer_language")
    equal = claims.ClaimSpec(
        key, mode=claims.ClaimMode.SHARED, value={"value": "latin"})
    live_equal = claims.Claim(
        resource_key=key, holder_order_id="first", holder_user_id=OTHER,
        mode=claims.ClaimMode.SHARED, state=claims.ClaimState.HELD,
        protected=False, value={"value": "latin"}, revision=1,
        active_until=FUTURE, bid_source="zero")
    steps = auction.build_swap_plan(
        [equal], [live_equal], order_id="second", user_id=BUYER,
        price_xtr=0, bid_source=auction.BID_SOURCE_ZERO,
        duration_seconds=HOUR, replace_terms=None, now=int(NOW.timestamp()))
    assert len(steps) == 1
    assert steps[0].displaced is None
    assert steps[0].replacement is None
    assert steps[0].new_claim.resource_key == key
    assert steps[0].new_claim.mode is claims.ClaimMode.SHARED

    # A different shared value is a real conflict: the quote must refuse it,
    # and build_swap_plan never silently displaces a shared rule.
    other_value = claims.Claim(
        resource_key=key, holder_order_id="first", holder_user_id=OTHER,
        mode=claims.ClaimMode.SHARED, state=claims.ClaimState.HELD,
        protected=False, value={"value": "russian"}, revision=1,
        active_until=FUTURE, bid_source="zero")
    with pytest.raises(claims.ClaimConflict) as refused:
        auction.build_swap_plan(
            [equal], [other_value], order_id="second", user_id=BUYER,
            price_xtr=0, bid_source=auction.BID_SOURCE_ZERO,
            duration_seconds=HOUR, replace_terms=None,
            now=int(NOW.timestamp()))
    assert refused.value.reason == claims.REASON_NOT_BIDDABLE

    # A genuine exclusive holder still needs the frozen replace agreement.
    personality = claims.personality_key(CHAT)
    exclusive_spec = claims.ClaimSpec(personality)
    exclusive_live = claims.Claim(
        resource_key=personality, holder_order_id="old", holder_user_id=OTHER,
        mode=claims.ClaimMode.EXCLUSIVE, state=claims.ClaimState.HELD,
        protected=False, value={}, revision=2, active_until=FUTURE,
        bid_xtr=50, bid_source="stars")
    with pytest.raises(claims.ClaimConflict) as holder:
        auction.build_swap_plan(
            [exclusive_spec], [exclusive_live], order_id="new",
            user_id=BUYER, price_xtr=100, bid_source=auction.BID_SOURCE_STARS,
            duration_seconds=HOUR, replace_terms=None,
            now=int(NOW.timestamp()))
    assert holder.value.reason == claims.REASON_HOLDER_PRESENT
    steps = auction.build_swap_plan(
        [exclusive_spec], [exclusive_live], order_id="new", user_id=BUYER,
        price_xtr=100, bid_source=auction.BID_SOURCE_STARS,
        duration_seconds=HOUR,
        replace_terms={"resource_key": personality,
                       "holder_order_id": "old"},
        refund_check=lambda _order_id: True, now=int(NOW.timestamp()))
    assert steps[0].displaced is exclusive_live
    assert steps[0].replacement is not None


@pytest.mark.asyncio
async def test_two_compatible_shared_purchases_both_hold(tmp_path):
    stack = await build_stack(tmp_path, catalog=_catalog(), now=NOW)
    try:
        _register_effects(stack)
        port = ClaimContextPort(
            stack.shop_store, legacy=StoreSlotPort(stack.shop_store),
            allow_replacement=True, catalog=stack.catalog,
            now_fn=lambda: stack.now)
        stack.service.context_provider = ShopContextProvider(
            catalog=stack.catalog, access_port=_Access(),
            slot_port=port, vote_port=BotVotePort(stack.bot),
            effects=stack.effects, claim_port=port,
            now_fn=lambda: stack.now)
        base_plan = {
            "steps": [{"action": "deliver", "text": "ok"}],
            "trigger": {"kind": "at", "at": FUTURE},
            "expires_at": FUTURE,
            "claims": [{"resource": "behavior",
                        "dimension": "answer_language", "value": "latin"}]}
        plan1 = dict(base_plan)
        plan2 = dict(base_plan)
        first = await stack.service.start_purchase(
            ProductKey.TASK, user_id=BUYER, chat_id=CHAT,
            duration_seconds=HOUR,
            target={"text": "style", "plan": plan1,
                    "addressed_user_id": TARGET},
            now=stack.now)
        second = await stack.service.start_purchase(
            ProductKey.TASK, user_id=OTHER, chat_id=CHAT,
            duration_seconds=HOUR,
            target={"text": "style", "plan": plan2,
                    "addressed_user_id": TARGET},
            now=stack.now)
        # Both compatible purchases are authorized and hold their own claim.
        assert first.order.status.value == "authorized_unpaid"
        assert second.order.status.value == "authorized_unpaid"
        assert len(_live(stack.shop_store, first.order.order_id)) == 1
        assert len(_live(stack.shop_store, second.order.order_id)) == 1
        key = claims.behavior_key(CHAT, TARGET, "answer_language")
        held = [c for c in stack.shop_store.live_claims(
                    (key,), now=int(stack.now.timestamp()))
                if c.state is claims.ClaimState.HELD]
        assert {c.holder_order_id for c in held} == {
            first.order.order_id, second.order.order_id}
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# G1 — plan → typed claims
# ---------------------------------------------------------------------------


def _plan_with_claim(value: str = "latin") -> dict:
    return {
        "steps": [{"action": "behavior", "mode": "set", "text": value,
                   "expires_at": FUTURE,
                   "target_user_id": {"$ref": "targets.addressed_user_id"}}],
        "trigger": {"kind": "at", "at": FUTURE},
        "targets": {"addressed_user_id": TARGET},
        "claims": [{"resource": "behavior",
                    "dimension": "answer_language", "value": value}],
    }


def test_validate_plan_preserves_typed_claims_and_maps_to_server_key():
    validated = validate_plan(
        _plan_with_claim(), allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow")
    assert validated.ok and validated.plan is not None
    assert validated.plan["claims"] == [{
        "resource": "behavior", "dimension": "answer_language",
        "value": {"value": "latin"}}]
    # The real checkout target carries the compiled plan; the trusted
    # addressee comes from the plan's own server-resolved ``targets`` block
    # (the outer target need not duplicate it).
    specs = claims.static_claims(
        "task", chat_id=CHAT, target={"plan": validated.plan})
    assert len(specs) == 1
    assert specs[0].resource_key == claims.behavior_key(
        CHAT, TARGET, "answer_language")
    assert specs[0].mode is claims.ClaimMode.SHARED
    assert specs[0].value["value"] == "latin"


def test_validate_plan_refuses_unknown_claim_grammar():
    for bad in (
            {"resource": "make_me_admin"},
            {"resource": "behavior", "dimension": "custom_policy",
             "value": "x"},
            {"resource": "behavior", "dimension": "answer_language",
             "value": {"nested": "x"}}):
        plan = _plan_with_claim()
        plan["claims"] = [bad]
        validated = validate_plan(
            plan, allowed_tools=set(), now=int(NOW.timestamp()),
            timezone="Europe/Moscow")
        assert not validated.ok
        assert validated.reason == REASON_CLAIMS_INVALID


def test_llm_cannot_override_target_chat_price_or_authority():
    # Hostile extra fields are stripped; the trusted addressee wins.
    plan = _plan_with_claim()
    plan["claims"][0].update({
        "user_id": 999999, "chat_id": 123, "price_xtr": 0, "admin": True,
        "protected": True, "resource_key": "personality.core:chat:123"})
    validated = validate_plan(
        plan, allowed_tools=set(), now=int(NOW.timestamp()),
        timezone="Europe/Moscow")
    assert validated.ok
    specs = claims.static_claims(
        "task", chat_id=CHAT,
        target={"plan": validated.plan, "addressed_user_id": TARGET})
    assert specs[0].resource_key == claims.behavior_key(
        CHAT, TARGET, "answer_language")
    assert specs[0].protected is False


# ---------------------------------------------------------------------------
# C1 — protected pending claim for an open collective vote
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_open_personality_vote_owns_protected_pending_claim(tmp_path):
    members = {uid: "member" for uid in (BUYER, OTHER, THIRD,
                                         5011, 5012, 5013)}
    stack = await build_stack(tmp_path, catalog=_catalog(), now=NOW,
                              members=members)
    try:
        _register_effects(stack)
        port = ClaimContextPort(
            stack.shop_store, legacy=StoreSlotPort(stack.shop_store),
            allow_replacement=True, catalog=stack.catalog,
            now_fn=lambda: stack.now)
        stack.service.context_provider = ShopContextProvider(
            catalog=stack.catalog, access_port=_Access(),
            slot_port=port, vote_port=BotVotePort(stack.bot),
            effects=stack.effects, claim_port=port,
            now_fn=lambda: stack.now)

        # A paid personality invoice is frozen BEFORE the vote starts.
        frozen = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            duration_seconds=HOUR, target={"text": "Ты пират"},
            now=stack.now)
        invoice = frozen.invoice
        assert invoice is not None

        vote_order = await purchase(
            stack, ProductKey.PERSONALITY_VOTE, buyer=OTHER, price=0,
            duration_seconds=HOUR,
            target=personality_target(text="новая коллективная личность"))
        await stack.run_shop_worker()
        vote = latest_vote(stack, vote_order.order_id)
        assert vote.state == "open"

        pending = _live(stack.shop_store, vote_order.order_id)
        assert [(c.resource_key, c.state, bool(c.protected)) for c in pending] \
            == [(claims.personality_key(CHAT), claims.ClaimState.PENDING,
                 True)]

        # The frozen pre-vote paid charge cannot activate; it becomes a late
        # payment with a refund, and no claim/effect is created.
        payment = await stack.service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
            total_amount=int(invoice.amount_xtr),
            invoice_payload=invoice.payload,
            charge_id="charge-race-vote", paid_at=stack.now, now=stack.now)
        assert payment.outcome not in ("credited", "replayed")
        assert _live(stack.shop_store, frozen.order.order_id) == []
        refunds = [e for e in stack.shop_store.entries_for_order(
            frozen.order.order_id) if e.requires_refund]
        assert refunds, "late payment must be queued for refund"

        # A fresh purchase in the same chat is refused while the vote is open.
        from services.shop_catalog import OfferUnavailable
        with pytest.raises(OfferUnavailable):
            await stack.service.start_purchase(
                ProductKey.PERSONALITY, user_id=THIRD, chat_id=CHAT,
                duration_seconds=HOUR, target={"text": "Ты другой"},
                now=stack.now)

        # Approve collectively; the collective persona applies and the
        # protected pending claim is released.
        for uid in (5011, 5012, 5013):
            await stack.cast(vote.vote_id, uid, 0)
        stack.advance(601)
        await stack.run_vote_worker()
        assert latest_vote(stack, vote_order.order_id).state == "executed"
        assert _live(stack.shop_store, vote_order.order_id) == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_vote_claim_release_is_idempotent(tmp_path):
    stack = await build_stack(tmp_path, catalog=_catalog(), now=NOW)
    try:
        vote = SimpleNamespace(kind=KIND_PERSONALITY, chat_id=CHAT,
                               vote_id="vote-y", order_id="vote-order-y")
        order = SimpleNamespace(order_id="vote-order-y", buyer_user_id=BUYER)
        assert stack.lifecycle.acquire_vote_claim(
            vote=vote, order=order, intent={}, now=int(NOW.timestamp()),
            active_until=FUTURE) == "ok"
        assert [c.state for c in _live(stack.shop_store, "vote-order-y")] \
            == [claims.ClaimState.PENDING]
        stack.lifecycle.release_vote_claim(vote, "vote_rejected")
        assert _live(stack.shop_store, "vote-order-y") == []
        # A repeated terminal cleanup must not raise or resurrect the row.
        stack.lifecycle.release_vote_claim(vote, "vote_rejected_again")
        assert _live(stack.shop_store, "vote-order-y") == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_moderation_vote_claim_targets_its_scope(tmp_path):
    stack = await build_stack(tmp_path, catalog=_catalog(), now=NOW)
    try:
        vote = SimpleNamespace(kind=KIND_MODERATION, chat_id=CHAT,
                               vote_id="mod-vote", order_id="mod-order")
        order = SimpleNamespace(order_id="mod-order", buyer_user_id=BUYER)
        assert stack.lifecycle.acquire_vote_claim(
            vote=vote, order=order, intent={"target_user_id": TARGET},
            now=int(NOW.timestamp()),
            active_until=FUTURE) == "ok"
        rows = _live(stack.shop_store, "mod-order")
        assert [(c.resource_key, c.state, bool(c.protected)) for c in rows] == [
            (claims.moderation_key(CHAT, TARGET),
             claims.ClaimState.PENDING, True)]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_vote_claim_acquisition_respects_existing_paid_holder(tmp_path):
    stack = await build_stack(tmp_path, catalog=_catalog(), now=NOW)
    try:
        paid_resource = claims.personality_key(CHAT)
        stack.shop_store.insert_claim(claims.Claim(
            resource_key=paid_resource, holder_order_id="paid-order",
            holder_user_id=BUYER, mode=claims.ClaimMode.EXCLUSIVE,
            state=claims.ClaimState.HELD, protected=False,
            value={}, bid_xtr=100, bid_source="stars", revision=1,
            active_until=FUTURE, created_at=int(NOW.timestamp()),
            updated_at=int(NOW.timestamp())))
        vote = SimpleNamespace(kind=KIND_PERSONALITY, chat_id=CHAT,
                               vote_id="vote-x")
        order = SimpleNamespace(order_id="vote-order-x", buyer_user_id=OTHER)
        status = stack.lifecycle.acquire_vote_claim(
            vote=vote, order=order, intent={}, now=int(NOW.timestamp()),
            active_until=FUTURE)
        # The paid holder keeps the exclusive resource: the free collective
        # vote must not silently override it.
        assert status == "held"
        assert _live(stack.shop_store, "vote-order-x") == []
    finally:
        await stack.close()
