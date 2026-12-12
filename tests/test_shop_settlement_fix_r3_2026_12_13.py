"""SHOP-AUCTION-01 rev18 / SHOP-CONFLICT-MODEL-01 rev8 — r3 corrections.

Reviewer r2 terminal mechanisms:

* C3 reverse moderation agreement: shared price/ID/revision contract at
  quote/consent/payment/effect; 75+50 active contributions, base 30, factor 2
  → 250; changed contributions are stale; a pending vote still blocks.
* C3 deferred settlement: a transient promotion failure keeps the acquisition
  guard and is retried after restart without repeating the native mute.
* C2: a delivered personality vote crash leaves an indefinite acquisition
  guard; recovery releases it (active contributions are never deleted).
* C4: a schema SQL error is not legacy; it fails closed before poll exposure.
* G2: explicit ``scope=user`` without an address is a repairable refusal.
* H1: the effective overlay text composes all live holders; an expired holder
  no longer supplies text while another purchase is active.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from services import shop_claims as claims
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_personality_session import (
    active_personality,
    core_text_of,
)
from services.shop_catalog import MappingSettings, ShopCatalog
from services.shop_context import (
    BotVotePort,
    ClaimContextPort,
    ShopContextProvider,
    StoreSlotPort,
)
from services.shop_store import SQLiteShopStore
from services.shop_task_plan import (
    REASON_CLAIMS_INVALID,
    validate_plan,
)
from services.shop_vote_lifecycle import ShopVoteLifecycle
from tests.support.vote_simulation import (
    DEFAULT_CHAT,
    DEFAULT_TARGET,
    build_stack,
    latest_vote,
    moderation_target,
    personality_target,
    purchase,
    restart,
)

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
CHAT = DEFAULT_CHAT
TARGET = DEFAULT_TARGET
BUYER = 7001
OTHER = 7002
THIRD = 7009
FUTURE = int(NOW.timestamp()) + 3600
HOUR = 3600


def _set_policy(monkeypatch, **overrides):
    values = dict(poll_seconds=600, quorum=0)
    values.update(overrides)
    policy = votes.VotePolicy(**values)
    monkeypatch.setattr(votes, "vote_policy", lambda: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda: policy)
    return policy


def _claim_schema(store: SQLiteShopStore) -> None:
    conn = store._conn
    for ddl in claims.SHOP_CLAIMS_DDL:
        conn.execute(ddl)
    conn.commit()


def _contribution(*, order_id: str, user_id: int, bid: int,
                  revision: int = 1, capability: str = "mute") -> claims.Claim:
    return claims.Claim(
        resource_key=claims.moderation_key(CHAT, TARGET),
        holder_order_id=order_id, holder_user_id=user_id,
        mode=claims.ClaimMode.SHARED, state=claims.ClaimState.HELD,
        protected=True,
        value={"kind": "moderation_contribution",
               "capability": capability, "vote_id": f"v:{order_id}"},
        bid_xtr=int(bid), bid_source="stars", revision=int(revision),
        active_until=FUTURE, created_at=int(NOW.timestamp()),
        updated_at=int(NOW.timestamp()))


def _reverse_order(terms: dict) -> SimpleNamespace:
    spec = claims.ClaimSpec(
        claims.moderation_key(CHAT, TARGET),
        mode=claims.ClaimMode.EXCLUSIVE, protected=True,
        active_until=FUTURE)
    return SimpleNamespace(
        order_id="reverse-order", buyer_user_id=THIRD, chat_id=CHAT,
        product_key=ProductKey.MODERATION,
        quote=SimpleNamespace(
            terms={"claims": [spec.as_terms()], "replace": terms},
            actual_price_xtr=int(terms.get("quoted_price_xtr") or 0)))


# ---------------------------------------------------------------------------
# C3 — reverse moderation agreement (owner §5)
# ---------------------------------------------------------------------------


def test_reverse_agreement_price_and_frozen_contract(tmp_path):
    store = SQLiteShopStore(str(tmp_path / "claims.db"))
    try:
        _claim_schema(store)
        first = _contribution(order_id="older", user_id=BUYER, bid=75)
        second = _contribution(order_id="newer", user_id=OTHER, bid=50)
        assert store.insert_claim(first)
        assert store.insert_claim(second)
        live = store.live_claims((claims.moderation_key(CHAT, TARGET),),
                                 now=int(NOW.timestamp()))
        agreement = claims.moderation_reverse_terms(
            live, chat_id=CHAT, target_user_id=TARGET,
            capability="unmute", requester_user_id=THIRD,
            base_price_xtr=30, factor_millis=2000,
            now=int(NOW.timestamp()))
        assert agreement["kind"] == "moderation_reverse"
        assert agreement["quoted_price_xtr"] == 250
        assert agreement["sum_bid_xtr"] == 125
        assert {item["holder_order_id"]
                for item in agreement["moderation_contributions"]} == {
            "older", "newer"}

        spec = claims.ClaimSpec(
            claims.moderation_key(CHAT, TARGET),
            mode=claims.ClaimMode.EXCLUSIVE, protected=True,
            active_until=FUTURE)
        view = claims.build_conflict_view(
            [spec], live, reverse_terms=agreement,
            now=int(NOW.timestamp()))
        assert view is not None and not view.blocks_purchase
        assert view.required_xtr == 250
        assert view.agreement["quoted_price_xtr"] == 250

        order = _reverse_order(agreement)
        claims.assert_order_claims(order, store, now=int(NOW.timestamp()))
        claims.assert_context_claims(
            order.quote.terms, view, order_id=order.order_id)

        # A changed contribution revision after consent is stale.
        store.transition_claim(
            claims.moderation_key(CHAT, TARGET), "newer",
            expected_revision=1, expected_state="held", new_state="held",
            bid_xtr=50, now=int(NOW.timestamp()))
        with pytest.raises(claims.ReplaceStale):
            claims.assert_order_claims(
                order, store, now=int(NOW.timestamp()))
    finally:
        store.close()


def test_reverse_view_still_blocks_a_pending_vote(tmp_path):
    store = SQLiteShopStore(str(tmp_path / "claims.db"))
    try:
        _claim_schema(store)
        active = _contribution(order_id="active", user_id=BUYER, bid=75)
        assert store.insert_claim(active)
        key = claims.moderation_key(CHAT, TARGET)
        guard = claims.Claim(
            resource_key=key, holder_order_id="open-vote",
            holder_user_id=OTHER, mode=claims.ClaimMode.SHARED,
            state=claims.ClaimState.PENDING, protected=True,
            value={"kind": "collective_vote", "vote_kind": "moderation",
                   "vote_id": "open"}, revision=1, active_until=0,
            created_at=int(NOW.timestamp()), updated_at=int(NOW.timestamp()))
        assert store.insert_claim(guard)
        live = store.live_claims((key,), now=int(NOW.timestamp()))
        agreement = claims.moderation_reverse_terms(
            [active], chat_id=CHAT, target_user_id=TARGET,
            capability="unmute", requester_user_id=THIRD,
            base_price_xtr=30, factor_millis=2000,
            now=int(NOW.timestamp()))
        view = claims.build_conflict_view(
            [claims.ClaimSpec(key, protected=True, active_until=FUTURE)],
            live, reverse_terms=agreement, now=int(NOW.timestamp()))
        assert view is not None and view.blocks_purchase
        assert view.state is claims.ConflictState.BLOCKED
    finally:
        store.close()


@pytest.mark.asyncio
async def test_deferred_moderation_settlement_recovers_without_repeating_mute(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    members = {uid: "member" for uid in (11, 12, 13, BUYER, TARGET)}
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members=members, now=NOW)
    try:
        order = await purchase(
            stack, ProductKey.MODERATION, price=75, buyer=BUYER,
            duration_seconds=600,
            target=moderation_target(duration_seconds=600))
        await stack.run_shop_worker()
        vote = latest_vote(stack, order.order_id)
        for uid in (11, 12, 13):
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        stack.advance(601)

        real_promote = stack.shop_store.promote_claim
        calls = {"n": 0}

        def fail_once(*args, **kwargs):
            calls["n"] += 1
            # Fail the effect settlement and its same-tick retry; the restart
            # recovery then succeeds.
            if calls["n"] <= 2:
                raise RuntimeError("transient promotion failure")
            return real_promote(*args, **kwargs)

        stack.shop_store.promote_claim = fail_once
        await stack.run_vote_worker()
        assert calls["n"] >= 1
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert (fresh.result or {}).get("settlement_pending") is True
        assert len(stack.session.restricted) == 1   # mute applied once
        guard = [c for c in stack.shop_store.claims_for_order(order.order_id)
                 if c.value.get("kind") == "collective_vote"]
        assert guard, "transient protection must stay until settled"

        stack = await restart(stack)
        await stack.run_vote_worker()
        rows = [c for c in stack.shop_store.claims_for_order(order.order_id)
                if c.value.get("kind") == "moderation_contribution"]
        assert len(rows) == 1 and rows[0].bid_xtr == 75
        assert len(stack.session.restricted) == 1   # no repeated mute
        fresh = stack.vote_store.get(vote.vote_id)
        assert (fresh.result or {}).get("settlement_pending") is not True
        assert not [c for c in stack.shop_store.claims_for_order(
            order.order_id) if c.value.get("kind") == "collective_vote"]
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# C2 — terminal delivered order crash leaves an orphan guard
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_terminal_delivered_personality_guard_released_on_recovery(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    members = {uid: "member" for uid in (11, 12, 13, BUYER)}
    stack = await build_stack(tmp_path, price=0, member_count=6,
                              members=members, now=NOW)
    try:
        order = await purchase(
            stack, ProductKey.PERSONALITY_VOTE, price=0, buyer=BUYER,
            duration_seconds=HOUR,
            target=personality_target(text="коллективная личность"))
        await stack.run_shop_worker()
        vote = latest_vote(stack, order.order_id)
        for uid in (11, 12, 13):
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_EXECUTED
        # Simulate a crash between DELIVERED and cleanup: restore the released
        # acquisition row to live pending (same durable row/provenance).
        row = next(c for c in stack.shop_store.claims_for_order(
            order.order_id)
            if c.resource_key == claims.personality_key(CHAT))
        stack.shop_store.transition_claim(
            row.resource_key, order.order_id,
            expected_revision=int(row.revision),
            expected_state=str(getattr(row.state, "value", row.state)),
            new_state="pending", active_until=0,
            clear_release_reason=True, now=int(NOW.timestamp()))
        await stack.run_vote_worker()
        live = [c for c in stack.shop_store.claims_for_order(order.order_id)
                if str(getattr(c.state, "value", c.state))
                in ("pending", "held")]
        assert live == []
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# C4 — schema SQL error is not legacy
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_schema_sql_error_fails_closed_not_legacy(tmp_path):
    stack = await build_stack(tmp_path, price=0, member_count=3, now=NOW)
    try:
        vote = SimpleNamespace(kind="personality_vote", chat_id=CHAT,
                               vote_id="v")
        order = SimpleNamespace(order_id="o", buyer_user_id=BUYER)

        def broken():
            raise RuntimeError("schema query failed")

        stack.shop_store.claim_store_state = broken
        assert stack.lifecycle.acquire_vote_claim(
            vote=vote, order=order, intent={}, now=int(NOW.timestamp()),
            active_until=0) == "failed"
        assert stack.shop_store.claims_for_order("o") == ()
    finally:
        await stack.close()


# ---------------------------------------------------------------------------
# G2 — explicit user scope without an address is repairable
# ---------------------------------------------------------------------------


def test_explicit_user_scope_without_addressee_is_repairable():
    plan = {
        "steps": [{"action": "behavior", "mode": "set", "text": "latin",
                   "expires_at": FUTURE}],
        "trigger": {"kind": "at", "at": FUTURE},
        "expires_at": FUTURE,
        "claims": [{"resource": "behavior", "scope": "user",
                    "dimension": "answer_language", "value": "latin"}],
    }
    validated = validate_plan(plan, allowed_tools=set(),
                              now=int(NOW.timestamp()),
                              timezone="Europe/Moscow")
    assert not validated.ok
    assert validated.reason == REASON_CLAIMS_INVALID
    assert validated.repairable is True


def test_explicit_chat_scope_without_addressee_is_accepted():
    plan = {
        "steps": [{"action": "behavior", "mode": "set", "text": "latin",
                   "expires_at": FUTURE}],
        "trigger": {"kind": "at", "at": FUTURE},
        "expires_at": FUTURE,
        "claims": [{"resource": "behavior", "scope": "chat",
                    "dimension": "answer_language", "value": "latin"}],
    }
    validated = validate_plan(plan, allowed_tools=set(),
                              now=int(NOW.timestamp()),
                              timezone="Europe/Moscow")
    assert validated.ok
    specs = claims.static_claims(
        "task", chat_id=CHAT, target={"plan": validated.plan})
    assert specs[0].resource_key == claims.behavior_chat_key(
        CHAT, "answer_language")


# ---------------------------------------------------------------------------
# H1 — real composition of live holders
# ---------------------------------------------------------------------------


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


class _Access:
    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot
        from services.shop_catalog import ViewerContext
        return AccessSnapshot(True, ViewerContext(user_id=int(user_id)))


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


@pytest.mark.asyncio
async def test_late_payment_refund_state_is_canonical(tmp_path):
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.personality.price_xtr": 100,
        "shop.products.personality_vote.price_xtr": 0,
    }))
    stack = await build_stack(tmp_path, catalog=catalog, now=NOW,
                              members={BUYER: "member"})
    try:
        from services.shop_personality_effect import PersonalityEffect
        stack.effects.register(
            ProductKey.PERSONALITY,
            PersonalityEffect(db=stack.db, overrides=_MemOverrides(),
                              now_fn=lambda: stack.now))
        _claim_aware_provider(stack)
        frozen = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            duration_seconds=HOUR, target={"text": "Ты пират"},
            now=stack.now)
        invoice = frozen.invoice
        vote_order = await purchase(
            stack, ProductKey.PERSONALITY_VOTE, buyer=BUYER, price=0,
            duration_seconds=HOUR,
            target=personality_target(text="коллективная личность"))
        await stack.run_shop_worker()
        payment = await stack.service.handle_successful_payment(
            payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
            total_amount=int(invoice.amount_xtr),
            invoice_payload=invoice.payload,
            charge_id="charge-late-ui", paid_at=stack.now, now=stack.now)
        assert payment.outcome == "late_payment"
        order_id = frozen.order.order_id
        assert stack.shop_store.late_payment_refund_state(order_id) == "pending"
        entry = next(e for e in stack.shop_store.entries_for_order(order_id)
                     if e.requires_refund)
        stack.shop_store.mark_outbox(entry.entry_id, "done")
        assert stack.shop_store.late_payment_refund_state(order_id) == \
            "confirmed"
    finally:
        await stack.close()


def test_active_overlay_composes_live_holders_and_drops_expired():
    document = {
        "status": "active", "enabled": True, "source":
        "managed_directive_behavior", "expires_at": FUTURE + 100,
        "core_text": "first",
        "holders": [
            {"order_id": "a", "directive_id": "d1", "core_text": "first",
             "expires_at": int(NOW.timestamp()) + 10, "revision": 1,
             "source": "managed_directive_behavior"},
            {"order_id": "b", "directive_id": "d2", "core_text": "second",
             "expires_at": FUTURE + 100, "revision": 1,
             "source": "managed_directive_behavior"},
        ],
    }
    early = active_personality(document, now=int(NOW.timestamp()) + 5)
    assert early is not None
    assert "first" in core_text_of(early) and "second" in core_text_of(early)
    late = active_personality(document, now=int(NOW.timestamp()) + 50)
    assert late is not None
    assert "first" not in core_text_of(late)
    assert core_text_of(late) == "second"
    expired = active_personality(document, now=FUTURE + 200)
    assert expired is None
