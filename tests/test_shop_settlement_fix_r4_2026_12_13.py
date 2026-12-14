"""SHOP-AUCTION-01 rev24 — transaction corrections atop financial 6bb6870.

Reviewer 6aaa six concrete mechanisms:

1. one frozen reverse agreement price/tier authoritative at quote, payment and
   effect (75+50, base 300, factor 2 → 300; a legit 0 is not rejected);
2. a new pending vote after consent blocks **payment**, not only quote/effect;
3. deferred settlement retry is not released by the old reconcile pass, and a
   claim-store read failure keeps the guard instead of faking success;
4. reverse release + refund obligation + replacement commit atomically and
   finish idempotently for every affected contribution/payer exactly once;
5. the overlay CAS recomputes from fresh durable holders (apply/apply and
   apply/clear) instead of replaying a stale precomputed document.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services import chat_params
from services import shop_claims as claims
from services.shop_orders import FinancialState
from services.shop_personality_effect import ChatParamsPersonalityStore
from services.shop_personality_session import (
    PERSONALITY_OVERRIDE_KEY,
    compose_overlay,
    overlay_holders,
    remove_overlay_holder,
)
from tests.test_shop_personality_task_effects import (
    FakeChatParamsCache,
    FakePG,
)
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import ShopVoteLifecycle

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
TARGET = 5005
BUYER = 7001
OTHER = 7002
THIRD = 7009
FUTURE = int(NOW.timestamp()) + 3600


def _claim_schema(store: SQLiteShopStore) -> None:
    for ddl in claims.SHOP_CLAIMS_DDL:
        store._conn.execute(ddl)
    store._conn.commit()


def _contribution(*, order_id, user_id, bid, revision=1):
    return claims.Claim(
        resource_key=claims.moderation_key(CHAT, TARGET),
        holder_order_id=order_id, holder_user_id=user_id,
        mode=claims.ClaimMode.SHARED, state=claims.ClaimState.HELD,
        protected=True,
        value={"kind": "moderation_contribution",
               "capability": "mute", "vote_id": f"v:{order_id}"},
        bid_xtr=int(bid), bid_source="stars", revision=int(revision),
        active_until=FUTURE, created_at=int(NOW.timestamp()),
        updated_at=int(NOW.timestamp()))


def _store_with_two(tmp_path):
    store = SQLiteShopStore(str(tmp_path / "claims.db"))
    _claim_schema(store)
    store.insert_claim(_contribution(order_id="older", user_id=BUYER, bid=75))
    store.insert_claim(_contribution(order_id="newer", user_id=OTHER, bid=50))
    return store


def _agreement(store, *, base=300, factor=2000, requester=THIRD, admin=False):
    live = store.live_claims((claims.moderation_key(CHAT, TARGET),),
                             now=int(NOW.timestamp()))
    return claims.moderation_reverse_terms(
        live, chat_id=CHAT, target_user_id=TARGET, capability="unmute",
        requester_user_id=requester, base_price_xtr=base,
        factor_millis=factor, admin=admin, now=int(NOW.timestamp()))


def _reverse_order(agreement, *, actual=None):
    return SimpleNamespace(
        order_id="reverse", buyer_user_id=THIRD, chat_id=CHAT,
        product_key=SimpleNamespace(value="moderation"),
        quote=SimpleNamespace(
            terms={
                "params": {"capability": "unmute", "target_user_id": TARGET,
                           "chat_id": CHAT},
                "claims": [claims.ClaimSpec(
                    claims.moderation_key(CHAT, TARGET),
                    mode=claims.ClaimMode.EXCLUSIVE, protected=True,
                    active_until=FUTURE).as_terms()],
                "replace": agreement},
            actual_price_xtr=(int(agreement["quoted_price_xtr"])
                              if actual is None else int(actual)),
            authorization_source=SimpleNamespace(value="stars")))


# ---------------------------------------------------------------------------
# 1. one frozen agreement price at payment AND effect
# ---------------------------------------------------------------------------


def test_reverse_agreement_price_is_single_source_for_payment_and_effect(
        tmp_path):
    store = _store_with_two(tmp_path)
    try:
        agreement = _agreement(store, base=300, factor=2000)
        assert agreement["quoted_price_xtr"] == 300
        assert agreement["tier_price_xtr"] == 300
        order = _reverse_order(agreement)
        claims.assert_order_claims(order, store, now=int(NOW.timestamp()))
        # Effect uses the same frozen agreement (previously it re-read a
        # missing tier_price_xtr, expected 250 and rejected the paid 300).
        claims.assert_moderation_agreement(
            order, store, now=int(NOW.timestamp()))
    finally:
        store.close()


def test_reverse_free_agreement_zero_price_is_not_rejected(tmp_path):
    store = _store_with_two(tmp_path)
    try:
        # Free reverse: base 0 and zero bids -> legitimately 0.
        for claim in store.live_claims(
                (claims.moderation_key(CHAT, TARGET),), now=int(NOW.timestamp())):
            store.transition_claim(
                claim.resource_key, claim.holder_order_id,
                expected_revision=claim.revision, expected_state="held",
                new_state="held", bid_xtr=0, now=int(NOW.timestamp()))
        agreement = _agreement(store, base=0, factor=2000)
        assert agreement["quoted_price_xtr"] == 0
        order = _reverse_order(agreement)
        claims.assert_order_claims(order, store, now=int(NOW.timestamp()))
        claims.assert_moderation_agreement(
            order, store, now=int(NOW.timestamp()))
    finally:
        store.close()


# ---------------------------------------------------------------------------
# 2. a new pending vote after consent blocks payment
# ---------------------------------------------------------------------------


def test_new_pending_vote_after_consent_blocks_reverse_payment(tmp_path):
    store = _store_with_two(tmp_path)
    try:
        agreement = _agreement(store)
        order = _reverse_order(agreement)
        # A new collective vote opens after the reverse consent.
        store.insert_claim(claims.Claim(
            resource_key=claims.moderation_key(CHAT, TARGET),
            holder_order_id="new-vote", holder_user_id=THIRD,
            mode=claims.ClaimMode.SHARED,
            state=claims.ClaimState.PENDING, protected=True,
            value={"kind": "collective_vote", "vote_kind": "moderation",
                   "vote_id": "new-vote"}, revision=1, active_until=0,
            created_at=int(NOW.timestamp()), updated_at=int(NOW.timestamp())))
        with pytest.raises(claims.ProtectedClaim):
            claims.assert_order_claims(
                order, store, now=int(NOW.timestamp()))
    finally:
        store.close()


# ---------------------------------------------------------------------------
# 4. reverse settlement is atomic and idempotent for both payers
# ---------------------------------------------------------------------------


class _Orders:
    def __init__(self, store):
        self.store = store
        self.pending = []
        try:
            setattr(store, "_refund_log", self.pending)
        except Exception:      # noqa: BLE001 — spy may be immutable
            pass

    def record_refund_pending(self, order_id, refund, **kwargs):
        self.pending.append((order_id, int(refund.amount_xtr)))
        return None


class _SpyStore:
    """Real store with controllable claim get/transition failures."""

    def __init__(self, store, *, fail_second=False):
        self._store = store
        self.fail_second = fail_second
        self._transitions = 0

    def __getattr__(self, name):
        return getattr(self._store, name)

    def get(self, order_id):
        amount = 50 if str(order_id) == "newer" else 75
        return SimpleNamespace(
            order_id=str(order_id),
            payment=SimpleNamespace(amount_xtr=amount,
                                    charge_id=f"c:{order_id}",
                                    payer_user_id=BUYER),
            financial_state=FinancialState.STARS_PAID, version=1)

    def transition_claim(self, *args, **kwargs):
        self._transitions += 1
        if self.fail_second and self._transitions == 2:
            raise RuntimeError("second contribution write failed")
        return self._store.transition_claim(*args, **kwargs)


def _reverse_lifecycle(store):
    return ShopVoteLifecycle(
        store=SimpleNamespace(get=lambda _vid: None),
        orders=_Orders(store), bot=None, grants=None, db=None,
        now_fn=lambda: int(NOW.timestamp()))


def _reverse_vote_order(agreement, store):
    lifecycle = _reverse_lifecycle(store)
    order = SimpleNamespace(
        order_id="reverse-order", buyer_user_id=THIRD, chat_id=CHAT,
        payment=SimpleNamespace(amount_xtr=int(agreement["quoted_price_xtr"]),
                                currency="XTR", payer_user_id=THIRD),
        quote=SimpleNamespace(
            terms={"params": {"capability": "unmute",
                              "target_user_id": TARGET, "chat_id": CHAT},
                   "claims": [claims.ClaimSpec(
                       claims.moderation_key(CHAT, TARGET),
                       mode=claims.ClaimMode.EXCLUSIVE, protected=True,
                       active_until=FUTURE).as_terms()],
                   "replace": agreement},
            actual_price_xtr=int(agreement["quoted_price_xtr"])))
    vote = SimpleNamespace(vote_id="reverse-vote", kind="moderation",
                           intent={"capability": "unmute",
                                   "target_user_id": TARGET},
                           execution_ref="reverse-ref", baseline={})
    return lifecycle, vote, order


def test_reverse_settlement_rolls_back_partial_and_finishes_once(tmp_path):
    real = _store_with_two(tmp_path)
    try:
        agreement = _agreement(real, base=300, factor=2000)
        spy = _SpyStore(real, fail_second=True)
        lifecycle, vote, order = _reverse_vote_order(agreement, spy)
        with pytest.raises(RuntimeError):
            lifecycle._settle_moderation_commerce(vote, order)
        # The first release rolled back with the second failure.
        held = [c for c in real.claims_for_order("older") if c.state.value
                == "held"]
        assert held, "partial release must roll back"
        assert not real.replacements_for_new(order.order_id)

        # Retry against the same frozen agreement finishes idempotently.
        spy.fail_second = False
        lifecycle, vote, order = _reverse_vote_order(agreement, spy)
        lifecycle._settle_moderation_commerce(vote, order)
        for holder in ("older", "newer"):
            assert all(c.state.value != "held"
                       for c in real.claims_for_order(holder))
        assert real.replacements_for_new(order.order_id)
        refunds = dict(lifecycle._orders.pending)
        assert refunds == {"older": 75, "newer": 50}
        # Replay creates no second replacement/refund.
        before = list(lifecycle._orders.pending)
        lifecycle._settle_moderation_commerce(vote, order)
        assert lifecycle._orders.pending == before
    finally:
        real.close()


# ---------------------------------------------------------------------------
# 3. deferred guard is retained on read failure / old reconcile
# ---------------------------------------------------------------------------


def test_settlement_read_error_keeps_deferred_guard(tmp_path):
    real = _store_with_two(tmp_path)
    try:
        agreement = _agreement(real)
        lifecycle, vote, order = _reverse_vote_order(agreement, real)
        original = real.live_claims

        def broken(*_a, **_k):
            raise claims.ClaimStoreUnavailable("read failed")

        real.live_claims = broken
        try:
            with pytest.raises(claims.ClaimStoreUnavailable):
                lifecycle._settle_moderation_commerce(vote, order)
        finally:
            real.live_claims = original
    finally:
        real.close()


@pytest.mark.asyncio
async def test_old_reconcile_does_not_release_deferred_guard_before_settlement(
        tmp_path, monkeypatch):
    from services import shop_votes as votes
    from tests.support.vote_simulation import (
        build_stack, latest_vote, moderation_target, purchase,
    )
    policy = votes.VotePolicy(poll_seconds=600, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda: policy)
    members = {uid: "member" for uid in (11, 12, 13, BUYER, TARGET)}
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=members, now=NOW)
    try:
        from services.shop_catalog import ProductKey
        order = await purchase(
            stack, ProductKey.MODERATION, price=75,
            buyer=BUYER, duration_seconds=600,
            target=moderation_target(duration_seconds=600))
        await stack.run_shop_worker()
        vote = latest_vote(stack, order.order_id)
        for uid in (11, 12, 13):
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        stack.advance(601)

        original_complete = stack.lifecycle._complete_delivery
        stack.lifecycle._complete_delivery = lambda *a, **k: False
        real_promote = stack.shop_store.promote_claim

        def fail(*_a, **_k):
            raise RuntimeError("promotion unavailable")

        stack.shop_store.promote_claim = fail
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert (fresh.result or {}).get("settlement_pending") is True
        guaranteed = [c for c in stack.shop_store.claims_for_order(
            order.order_id) if c.value.get("kind") == "collective_vote"]
        assert guaranteed, "deferred guard must survive"

        # The old reconcile pass runs before settlement recovery; it must not
        # release the only retry row.
        stack.lifecycle.reconcile_orders()
        still = [c for c in stack.shop_store.claims_for_order(
            order.order_id) if c.value.get("kind") == "collective_vote"]
        assert still, "reconcile must not release the deferred guard"

        stack.shop_store.promote_claim = real_promote
        stack.lifecycle._complete_delivery = original_complete
        await stack.lifecycle.recover_stale()
        contributions = [c for c in stack.shop_store.claims_for_order(
            order.order_id)
            if c.value.get("kind") == "moderation_contribution"]
        assert len(contributions) == 1
        assert len(stack.session.restricted) == 1
        assert not [c for c in stack.shop_store.claims_for_order(
            order.order_id) if c.value.get("kind") == "collective_vote"]
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# 5. overlay CAS recomputes from fresh holders (apply/apply, apply/clear)
# ---------------------------------------------------------------------------


def _holder(order_id, text, *, expires=FUTURE):
    return {"order_id": order_id, "directive_id": f"d:{order_id}",
            "core_text": text, "expires_at": float(expires),
            "revision": 1, "source": "managed_directive_behavior"}


def _mutate_add(order_id, text):
    def mutate(current):
        holders = [h for h in overlay_holders(
            current, now=NOW.timestamp()) if h["order_id"] != order_id]
        holders.append(_holder(order_id, text))
        return compose_overlay(
            holders, now=NOW.timestamp(), chat_id=CHAT,
            source="managed_directive_behavior")
    return mutate


@pytest.mark.asyncio
async def test_overlay_cas_apply_apply_keeps_concurrent_holder(
        monkeypatch):
    initial = compose_overlay([_holder("a", "A")], now=NOW.timestamp(),
                              chat_id=CHAT,
                              source="managed_directive_behavior")
    cache = FakeChatParamsCache(
        {"overrides": {PERSONALITY_OVERRIDE_KEY: initial}})
    prev = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(cache)
    state = {"n": 0}

    async def fake_set_chat_params(chat_id, patch, *, changed_by=None,
                                   pg=None, expected_updated_at=None):
        state["n"] += 1
        if state["n"] == 1:
            # A concurrent holder B committed between read and write.
            root = dict(cache.root)
            overrides = dict(root.get("overrides") or {})
            overrides[PERSONALITY_OVERRIDE_KEY] = compose_overlay(
                [_holder("a", "A"), _holder("b", "B")],
                now=NOW.timestamp(), chat_id=CHAT,
                source="managed_directive_behavior")
            root["overrides"] = overrides
            cache.root = root
            cache.updated_at = "2026-12-04T12:00:01+00:00"
            raise chat_params.ChatParamsConflict(
                int(chat_id), cache.updated_at)
        root = dict(cache.root)
        for key, value in (patch or {}).items():
            root[key] = value
        cache.root = root
        cache.updated_at = "2026-12-04T12:00:02+00:00"

    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)
    try:
        store = ChatParamsPersonalityStore(FakePG())
        assert await store.apply_mutated(
            CHAT, _mutate_add("c", "C"))
        doc = await store.get(CHAT)
        assert {h["order_id"] for h in overlay_holders(
            doc, now=NOW.timestamp())} == {"a", "b", "c"}
        assert "A" in doc["core_text"] and "B" in doc["core_text"] \
            and "C" in doc["core_text"]
    finally:
        chat_params.set_chat_params_cache(prev)


@pytest.mark.asyncio
async def test_overlay_cas_apply_clear_does_not_resurrect(monkeypatch):
    initial = compose_overlay([_holder("a", "A")], now=NOW.timestamp(),
                              chat_id=CHAT,
                              source="managed_directive_behavior")
    cache = FakeChatParamsCache(
        {"overrides": {PERSONALITY_OVERRIDE_KEY: initial}})
    prev = chat_params.get_chat_params_cache()
    chat_params.set_chat_params_cache(cache)
    state = {"n": 0}

    async def fake_set_chat_params(chat_id, patch, *, changed_by=None,
                                   pg=None, expected_updated_at=None):
        state["n"] += 1
        if state["n"] == 1:
            # A concurrent clear removed holder A between read and write.
            root = dict(cache.root)
            overrides = dict(root.get("overrides") or {})
            overrides.pop(PERSONALITY_OVERRIDE_KEY, None)
            root["overrides"] = overrides
            cache.root = root
            cache.updated_at = "2026-12-04T12:00:03+00:00"
            raise chat_params.ChatParamsConflict(
                int(chat_id), cache.updated_at)
        root = dict(cache.root)
        for key, value in (patch or {}).items():
            root[key] = value
        cache.root = root
        cache.updated_at = "2026-12-04T12:00:04+00:00"

    monkeypatch.setattr(chat_params, "set_chat_params", fake_set_chat_params)
    try:
        store = ChatParamsPersonalityStore(FakePG())
        assert await store.apply_mutated(CHAT, _mutate_add("c", "C"))
        doc = await store.get(CHAT)
        ids = {h["order_id"] for h in overlay_holders(
            doc, now=NOW.timestamp())}
        assert ids == {"c"}
        assert "A" not in doc["core_text"]
    finally:
        chat_params.set_chat_params_cache(prev)
