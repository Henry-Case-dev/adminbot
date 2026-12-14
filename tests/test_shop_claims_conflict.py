"""SHOP-CONFLICT-MODEL-01 (Wave 1 A) — claim/conflict primitives.

Covers the finite contract of this slice:

* additive migration v59 (fresh DB, v58 copy, second start no-op, code-only
  rollback remains runnable);
* the partial unique exclusive-holder index as a real two-connection race
  arbiter;
* reuse of the one ``SQLiteShopStore`` connection/atomic block;
* product → claim classification for the real products (independent,
  compatible-parallel, exclusive/scoped, temporary-exclusive, protected);
* quote/pre-checkout/success refusing a stale or conflicting bid with no
  double charge/refund and no second effect.

Bidding/replacement execution itself is SHOP-AUCTION-01 (Wave 2) and is not
implemented here.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime, timedelta, timezone

import pytest

from services import shop_claims as claims
from services.database import DatabaseService
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    OfferUnavailable,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from services.shop_context import ClaimContextPort
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from tests.test_shop_durable import (
    BUYER,
    CHAT,
    NOW,
    SECRET,
    XTR,
    FakeGrants,
    FakeQueue,
    awaiting_order,
    buy,
    make_stack,
    payload_for,
    quote_order,
    values,
)

OTHER = 7002
ADMIN = 7003
FUTURE = int((datetime.now(timezone.utc) + timedelta(hours=2)).timestamp())


def ensure_claim_schema(path_or_conn) -> None:
    if isinstance(path_or_conn, str):
        conn = sqlite3.connect(path_or_conn)
        owns = True
    else:      # pragma: no cover - explicit connection helper
        conn = path_or_conn
        owns = False
    try:
        for statement in claims.SHOP_CLAIMS_DDL:
            conn.execute(statement)
        conn.commit()
    finally:
        if owns:
            conn.close()


def held_claim(*, resource: str, order_id: str = "order-live",
               user_id: int = OTHER,
               mode: claims.ClaimMode = claims.ClaimMode.EXCLUSIVE,
               protected: bool = False,
               state: claims.ClaimState = claims.ClaimState.HELD,
               value: dict | None = None, bid_xtr: int = 100,
               bid_source: str = "stars",
               revision: int = 1,
               active_until: int = FUTURE) -> claims.Claim:
    now = int(time.time())
    return claims.Claim(
        resource_key=resource, holder_order_id=order_id,
        holder_user_id=user_id, mode=mode, state=state,
        protected=protected, value=dict(value or {}), bid_xtr=bid_xtr,
        bid_source=bid_source,
        revision=revision, active_until=active_until, created_at=now,
        updated_at=now)


# ---------------------------------------------------------------------------
# Migration v59
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_fresh_db_reaches_v59_and_second_start_is_noop(tmp_path):
    path = str(tmp_path / "fresh.db")
    head = max(step.version for step in DatabaseService.migration_steps())
    db = DatabaseService(path)
    await db.initialize()
    try:
        cursor = await db.db.execute("PRAGMA user_version")
        assert int((await cursor.fetchone())[0]) == head
        cursor = await db.db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name IN "
            "('shop_service_claims','shop_replacements')")
        assert {row["name"] for row in await cursor.fetchall()} == {
            "shop_service_claims", "shop_replacements"}
        cursor = await db.db.execute(
            "SELECT name FROM schema_migrations WHERE version=59")
        rows = await cursor.fetchall()
        assert len(rows) == 1
        assert rows[0]["name"] == claims.SHOP_CLAIMS_MIGRATION_STEP_NAME
        cursor = await db.db.execute(
            "SELECT sql FROM sqlite_master WHERE type='index' "
            "AND name='idx_shop_claim_exclusive_holder'")
        index_sql = str((await cursor.fetchone())[0])
        assert "WHERE" in index_sql.upper()
        assert "pending" in index_sql and "held" in index_sql
    finally:
        await db.close()

    # Re-running the whole head is a no-op, not a duplicate row.
    again = DatabaseService(path)
    await again.initialize()
    try:
        cursor = await again.db.execute(
            "SELECT COUNT(*) FROM schema_migrations WHERE version=59")
        assert int((await cursor.fetchone())[0]) == 1
    finally:
        await again.close()


@pytest.mark.asyncio
async def test_v58_copy_upgrades_once_and_keeps_v52_v58(tmp_path):
    path = str(tmp_path / "v58-copy.db")
    seed = DatabaseService(path)
    await seed.initialize()
    await seed.close()

    with sqlite3.connect(path) as conn:
        # Reconstruct a production 2.58.298 (v58) database: only the v59
        # additions are absent; v52..v58 tables/data must survive.
        conn.execute("DROP TABLE IF EXISTS shop_replacements")
        conn.execute("DROP TABLE IF EXISTS shop_service_claims")
        conn.execute("DELETE FROM schema_migrations WHERE version=59")
        conn.execute("CREATE TABLE release_marker (value TEXT)")
        conn.execute("INSERT INTO release_marker VALUES ('keep-me')")
        conn.execute("PRAGMA user_version = 58")
        conn.commit()
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        assert {"action_grants", "action_directives", "shop_votes",
                "image_credit_lots", "shop_avatar_sessions",
                "shop_panel_drafts", "shop_orders"} <= tables

    head = max(step.version for step in DatabaseService.migration_steps())
    upgraded = DatabaseService(path)
    await upgraded.initialize()
    try:
        with sqlite3.connect(path) as conn:
            assert conn.execute(
                "PRAGMA user_version").fetchone()[0] == head
            assert conn.execute(
                "SELECT value FROM release_marker").fetchone()[0] == "keep-me"
            tables = {row[0] for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}
            assert {"shop_service_claims", "shop_replacements",
                    "shop_panel_drafts"} <= tables
            assert conn.execute(
                "SELECT COUNT(*) FROM schema_migrations WHERE version=59"
            ).fetchone()[0] == 1
            # v58's own bookkeeping is untouched and still exactly one row.
            assert conn.execute(
                "SELECT COUNT(*) FROM schema_migrations WHERE version=58"
            ).fetchone()[0] == 1
    finally:
        await upgraded.close()


@pytest.mark.asyncio
async def test_code_only_rollback_to_v58_runner_is_runnable(tmp_path,
                                                            monkeypatch):
    path = str(tmp_path / "v59-then-v58-code.db")
    db = DatabaseService(path)
    await db.initialize()
    await db.close()

    head = max(step.version for step in DatabaseService.migration_steps())
    original = DatabaseService.migration_steps
    monkeypatch.setattr(
        DatabaseService, "migration_steps",
        staticmethod(lambda: [step for step in original() if step.version <= 58]))
    old_code = DatabaseService(path)
    await old_code.initialize()       # must not fail on a "schema ahead" DB
    try:
        cursor = await old_code.db.execute("PRAGMA user_version")
        assert int((await cursor.fetchone())[0]) == head
    finally:
        await old_code.close()


# ---------------------------------------------------------------------------
# Race arbiter + single-connection atomicity
# ---------------------------------------------------------------------------


def test_partial_unique_index_rejects_second_exclusive_held_claim(tmp_path):
    path = str(tmp_path / "race.db")
    ensure_claim_schema(path)
    store_a = SQLiteShopStore(path)
    store_b = SQLiteShopStore(path)
    barrier = threading.Barrier(2)
    outcomes: list[str] = []
    errors: list[BaseException] = []

    def writer(store: SQLiteShopStore, order_id: str) -> None:
        try:
            barrier.wait(timeout=5)
            store.insert_claim(held_claim(
                resource=claims.personality_key(CHAT), order_id=order_id))
            outcomes.append(order_id)
        except BaseException as exc:      # noqa: BLE001 - collected below
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(store_a, "order-a")),
               threading.Thread(target=writer, args=(store_b, "order-b"))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=10)
    try:
        assert len(outcomes) == 1
        assert len(errors) == 1
        assert isinstance(errors[0], claims.ExclusiveClaimHeld)
        assert store_a.live_claims([claims.personality_key(CHAT)]) == \
            store_b.live_claims([claims.personality_key(CHAT)])
        assert len(store_a.live_claims([claims.personality_key(CHAT)])) == 1
    finally:
        store_a.close()
        store_b.close()


def test_claim_write_uses_the_orders_connection_and_atomic_block(tmp_path):
    path = str(tmp_path / "atomic.db")
    ensure_claim_schema(path)
    store = SQLiteShopStore(path)
    other = SQLiteShopStore(path)
    key = claims.personality_key(CHAT)
    claim = held_claim(resource=key, order_id="order-a")
    try:
        with pytest.raises(RuntimeError):
            with store.atomic():
                store.insert_claim(claim)
                # Uncommitted claim is visible on the same connection...
                assert store.live_claims([key])
                # ...but not to a second real connection (WAL snapshot).
                assert other.live_claims([key]) == ()
                raise RuntimeError("rollback")
        assert store.live_claims([key]) == ()
        assert other.live_claims([key]) == ()

        with store.atomic():
            store.insert_claim(claim)
            assert store.live_claims([key])
        # Same transaction committed; the second connection now sees it.
        assert len(other.live_claims([key])) == 1
        # CAS leaves exactly one row and bumps revision.
        fresh = store.transition_claim(
            key, "order-a", expected_revision=1, expected_state="held",
            new_state="held", holder_ref="directive:1")
        assert fresh.revision == 2 and fresh.holder_ref == "directive:1"
        with pytest.raises(claims.ClaimRevisionConflict):
            store.transition_claim(
                key, "order-a", expected_revision=1, expected_state="held",
                new_state="released", release_reason="stale")
    finally:
        store.close()
        other.close()


# ---------------------------------------------------------------------------
# Classification matrix (real products)
# ---------------------------------------------------------------------------


def test_classification_matrix_for_real_products():
    personality = claims.personality_key(CHAT)
    avatar = claims.avatar_key()
    behavior = claims.behavior_key(CHAT, OTHER, "answer_language")
    moderation = claims.moderation_key(CHAT, OTHER)
    image_claims = claims.static_claims("image_generation", chat_id=CHAT)

    # Independent: personality vs global avatar; image_generation declares none.
    assert claims.classify(
        claims.ClaimSpec(personality), held_claim(resource=avatar)
    ) is claims.ConflictState.INDEPENDENT
    assert image_claims == ()

    # Mutually exclusive / temporary-exclusive: one live holder per resource.
    state = claims.classify(
        claims.ClaimSpec(personality), held_claim(resource=personality))
    assert state is claims.ConflictState.EXCLUSIVE

    # Compatible-parallel: same shared rule value; different value conflicts.
    same = {"dimension": "answer_language", "value": "latin"}
    compatible = claims.ClaimSpec(
        behavior, mode=claims.ClaimMode.SHARED, value=same)
    live_same = held_claim(
        resource=behavior, mode=claims.ClaimMode.SHARED, value=same)
    assert claims.classify(compatible, live_same) \
        is claims.ConflictState.COMPATIBLE
    live_other = held_claim(
        resource=behavior, mode=claims.ClaimMode.SHARED,
        value={"dimension": "answer_language", "value": "russian"})
    assert claims.classify(compatible, live_other) \
        is claims.ConflictState.EXCLUSIVE

    # Scoped-conflict: the same behavior dimension for a different participant
    # is a different resource key, so it is independent.
    other_behavior = claims.behavior_key(CHAT, BUYER + 99, "answer_language")
    assert claims.classify(
        claims.ClaimSpec(behavior, mode=claims.ClaimMode.SHARED, value=same),
        held_claim(resource=other_behavior, mode=claims.ClaimMode.SHARED,
                   value=same)) is claims.ConflictState.INDEPENDENT

    # Specially authorized / protected: moderation and running votes block.
    protected = held_claim(resource=moderation, protected=True)
    assert claims.classify(
        claims.ClaimSpec(moderation, protected=True), protected) \
        is claims.ConflictState.BLOCKED
    pending_vote = held_claim(
        resource=personality, state=claims.ClaimState.PENDING,
        protected=True)
    assert claims.classify(
        claims.ClaimSpec(personality), pending_vote) \
        is claims.ConflictState.BLOCKED

    # Owner/system stops share the same protected semantics and are never
    # displaceable by a paid bid.
    for reserved in (claims.SYSTEM_STOP_KEY, claims.OWNER_AUTHORITY_KEY):
        live = held_claim(resource=reserved, protected=True)
        assert claims.classify(
            claims.ClaimSpec(reserved, protected=True), live) \
            is claims.ConflictState.BLOCKED
        denied = claims.resolve_conflict(
            [claims.ClaimSpec(reserved, protected=True)], [live],
            requester_user_id=ADMIN, admin=True, biddable=True)
        assert not denied.allowed
        assert denied.reason == claims.REASON_PROTECTED_CLAIM


def test_task_claims_are_effect_scoped_not_product_scoped():
    # Two task purchases with no claims are independent: buying the same
    # product twice must not create a conflict.
    assert claims.static_claims(
        "task", chat_id=CHAT, target={"plan": {"claims": []}}) == ()
    assert claims.classify_claims((), ()) is claims.ConflictState.INDEPENDENT

    plan = {"expires_at": FUTURE, "claims": [
        {"resource": "behavior", "dimension": "answer_language",
         "value": {"value": "latin"}, "user_id": 999999}]}
    specs = claims.static_claims(
        "task", chat_id=CHAT,
        target={"plan": plan, "addressed_user_id": OTHER})
    assert len(specs) == 1
    # The model may not pick the participant: trusted target wins.
    assert specs[0].resource_key == claims.behavior_key(
        CHAT, OTHER, "answer_language")
    assert specs[0].mode is claims.ClaimMode.SHARED

    with pytest.raises(claims.InvalidClaim):
        claims.static_claims(
            "task", chat_id=CHAT,
            target={"plan": {"claims": [
                {"resource": "behavior", "dimension": "invented_dimension",
                 "value": {"value": "x"}}]},
                "addressed_user_id": OTHER})


def test_resolve_conflict_protected_admin_and_stale_bids():
    personality = claims.personality_key(CHAT)
    spec = claims.ClaimSpec(personality)
    live = held_claim(resource=personality, order_id="old", user_id=OTHER,
                      revision=3, bid_xtr=100)

    # Normal paid replacement with matching expectations is allowed.
    decision = claims.resolve_conflict(
        [spec], [live], requester_user_id=BUYER, biddable=True,
        expected_holder_order_id="old", expected_revision=3,
        expected_bid_xtr=100, required_xtr=200)
    assert decision.allowed and decision.replacement
    assert decision.reason == claims.REASON_REPLACEMENT

    # Stale holder/revision/bid are typed refusals.
    base = {"expected_holder_order_id": "old", "expected_revision": 3,
            "expected_bid_xtr": 100}
    for override, reason in (
            ({"expected_holder_order_id": "newer"}, claims.REASON_HOLDER_CHANGED),
            ({"expected_revision": 2}, claims.REASON_CLAIM_REVISION_STALE),
            ({"expected_bid_xtr": 50}, claims.REASON_BID_PRICE_STALE)):
        kwargs = {**base, **override}
        denied = claims.resolve_conflict(
            [spec], [live], requester_user_id=BUYER, biddable=True,
            **kwargs)
        assert not denied.allowed and denied.reason == reason

    # Self-replacement is a normal replacement (tariff handled by the lane).
    same_user = claims.resolve_conflict(
        [spec], [live], requester_user_id=OTHER, biddable=True)
    assert same_user.allowed and same_user.reason == claims.REASON_SELF_REPLACEMENT

    # Admin authority wins a normal claim, but never a protected one.
    admin_ok = claims.resolve_conflict(
        [spec], [live], requester_user_id=ADMIN, admin=True, biddable=False)
    assert admin_ok.allowed and admin_ok.reason == claims.REASON_ADMIN_REPLACEMENT

    protected_live = held_claim(
        resource=personality, order_id="vote", user_id=OTHER, protected=True,
        state=claims.ClaimState.PENDING)
    blocked = claims.resolve_conflict(
        [spec], [protected_live], requester_user_id=ADMIN, admin=True,
        biddable=True)
    assert not blocked.allowed
    assert blocked.reason == claims.REASON_PROTECTED_CLAIM

    # A running vote (pending) is specifically vote_in_progress.
    pending = held_claim(resource=personality, order_id="vote", user_id=OTHER,
                         state=claims.ClaimState.PENDING, protected=False)
    vote_denied = claims.resolve_conflict(
        [spec], [pending], requester_user_id=BUYER, biddable=True)
    assert not vote_denied.allowed
    assert vote_denied.reason == claims.REASON_VOTE_IN_PROGRESS

    # Auction disabled: no replacement at all.
    denied = claims.resolve_conflict(
        [spec], [live], requester_user_id=BUYER, biddable=False)
    assert not denied.allowed and denied.reason == claims.REASON_NOT_BIDDABLE


# ---------------------------------------------------------------------------
# Quote / replace agreement
# ---------------------------------------------------------------------------


def _catalog() -> ShopCatalog:
    return ShopCatalog(settings=MappingSettings(values()))


def _view(*, holder: str, revision: int = 1, bid: int = 100,
          protected: bool = False, state: claims.ConflictState | None = None,
          biddable: bool = True, required: int | None = None,
          required_missing: bool = False) -> claims.ConflictView:
    return claims.ConflictView(
        state=state or claims.ConflictState.EXCLUSIVE,
        resource_key=claims.personality_key(CHAT),
        holder_order_id=holder, holder_user_id=OTHER,
        active_until=FUTURE, current_bid_xtr=bid,
        required_xtr=(None if required_missing else
                      required if required is not None else 100),
        biddable=biddable, protected=protected,
        protected_reason=(claims.REASON_PROTECTED_CLAIM if protected else ""),
        revision=revision)


def test_quote_freezes_replace_and_rejects_stale_holder_revision_or_bid():
    catalog = _catalog()
    context = OfferContext(chat_id=CHAT, conflict=_view(holder="old"))
    quote = catalog.build_quote(
        ProductKey.PERSONALITY, context, buyer_user_id=BUYER,
        duration_seconds=3600, quote_id="new-order")
    assert quote.terms["replace"]["holder_order_id"] == "old"
    assert quote.terms["replace"]["revision"] == 1
    assert quote.terms["claims"][0]["resource_key"] == \
        claims.personality_key(CHAT)
    catalog.assert_quote_scope(quote, context)      # same live state passes

    for view, reason in (
            (_view(holder="someone-else"), claims.REASON_HOLDER_CHANGED),
            (_view(holder="old", revision=2),
             claims.REASON_CLAIM_REVISION_STALE),
            (_view(holder="old", bid=150), claims.REASON_BID_PRICE_STALE)):
        with pytest.raises(claims.ReplaceStale) as info:
            catalog.assert_quote_scope(
                quote, OfferContext(chat_id=CHAT, conflict=view))
        assert info.value.reason == reason

    with pytest.raises(claims.ProtectedClaim):
        catalog.assert_quote_scope(
            quote, OfferContext(chat_id=CHAT,
                                conflict=_view(holder="old", protected=True)))
    # No live claim at all: the quote cannot silently honour a replacement.
    with pytest.raises(claims.ReplaceStale) as info:
        catalog.assert_quote_scope(quote, OfferContext(chat_id=CHAT))
    assert info.value.reason == claims.REASON_LIVE_CLAIM_MISSING


def test_quote_refuses_blocked_claim_and_fresh_quote_detects_taken_claim():
    catalog = _catalog()
    blocked = _view(holder="old", protected=True)
    with pytest.raises(OfferUnavailable) as info:
        catalog.build_quote(
            ProductKey.PERSONALITY,
            OfferContext(chat_id=CHAT, conflict=blocked),
            buyer_user_id=BUYER, duration_seconds=3600)
    assert UnavailableReason.SLOT_OCCUPIED in info.value.reasons

    fresh = catalog.build_quote(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=CHAT, slot_available=True),
        buyer_user_id=BUYER, duration_seconds=3600, quote_id="new-order")
    assert "replace" not in fresh.terms
    assert fresh.terms["claims"]
    # The resource was taken after the fresh quote was frozen.
    with pytest.raises(claims.ClaimConflict):
        catalog.assert_quote_scope(
            fresh, OfferContext(chat_id=CHAT, conflict=_view(holder="old")))


def test_evaluate_only_allows_slot_when_replacement_is_explicitly_enabled():
    catalog = _catalog()
    blocked = catalog.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=CHAT, slot_available=False,
                     conflict=_view(holder="old", biddable=False)))
    assert blocked.can_purchase is False
    assert UnavailableReason.SLOT_OCCUPIED in blocked.reasons

    allowed = catalog.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=CHAT, slot_available=False,
                     conflict=_view(holder="old", biddable=True)))
    assert allowed.can_purchase is True
    assert allowed.conflict is not None
    assert allowed.conflict.holder_order_id == "old"

    protected = catalog.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=CHAT, slot_available=True,
                     conflict=_view(holder="old", biddable=True,
                                    protected=True)))
    assert protected.can_purchase is False
    assert UnavailableReason.SLOT_OCCUPIED in protected.reasons

    # SHOP-AUCTION-01: the offer is sold at the server-computed replacement
    # price (never the stale tariff).  ``required`` is authoritative.
    auction = catalog.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=CHAT, slot_available=False,
                     conflict=_view(holder="old", biddable=True,
                                    required=200)))
    assert auction.can_purchase is True
    assert auction.price_xtr == 200
    assert auction.conflict is not None
    assert auction.conflict.required_xtr == 200

    # A biddable view without a server price is refused rather than sold at
    # the stale tariff price.
    no_price = catalog.evaluate(
        ProductKey.PERSONALITY,
        OfferContext(chat_id=CHAT, slot_available=False,
                     conflict=_view(holder="old", biddable=True,
                                    required=None,
                                    required_missing=True)))
    assert no_price.can_purchase is False
    assert UnavailableReason.INVALID_PRICE in no_price.reasons


# ---------------------------------------------------------------------------
# Payment-path guards: invoice/pre-checkout/success, no double charge/refund
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_invoice_and_precheckout_refuse_stale_bid_without_charge(tmp_path):
    store, catalog, orders, service, bot, _, _ = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    try:
        quoted = quote_order(
            orders, catalog,
            context=OfferContext(chat_id=CHAT, conflict=_view(holder="old")))
        new_view = _view(holder="new")
        with pytest.raises(claims.ReplaceStale):
            await service.create_invoice(
                quoted.order_id,
                context=OfferContext(chat_id=CHAT, conflict=new_view),
                expected_version=quoted.version,
                idempotency_key="invoice-stale")
        # Refused before the order transitioned; no invoice, no ledger row.
        assert service.orders.store.get(quoted.order_id).status.value == "quoted"
        assert bot.invoices == []
        assert service.ledger.entries_for_order(quoted.order_id) == []

        awaiting = awaiting_order(
            orders, catalog,
            context=OfferContext(chat_id=CHAT, conflict=_view(holder="old")))
        result = await service.handle_pre_checkout(
            query_id="q1", payer_user_id=BUYER, currency=XTR,
            total_amount=awaiting.quote.actual_price_xtr,
            invoice_payload=payload_for(awaiting),
            context=OfferContext(chat_id=CHAT, conflict=new_view),
            now=NOW + timedelta(minutes=1))
        assert result.approved is False
        assert bot.precheckout_answers[-1]["ok"] is False
        assert service.ledger.entries_for_order(awaiting.order_id) == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_confirmed_stale_bid_is_refunded_once_and_never_activated(
        tmp_path):
    store, catalog, orders, service, bot, _, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    try:
        awaiting = awaiting_order(
            orders, catalog,
            context=OfferContext(chat_id=CHAT, conflict=_view(holder="old")))
        # Another order became the live exclusive holder after the quote.
        store.insert_claim(held_claim(
            resource=claims.personality_key(CHAT), order_id="winner",
            user_id=OTHER))
        result = await buy(service, awaiting, charge="charge-stale")
        assert result.durable is True
        assert result.refund_pending is True
        assert queue.orders == []          # no effect was enqueued
        assert bot.invoices == []

        entries = store.entries_for_order(awaiting.order_id)
        kinds = [entry.kind.value for entry in entries]
        assert "payment_credit" not in kinds
        assert "late_payment_credit" in kinds
        assert sum(entry.requires_refund for entry in entries) == 1
        # The lost charge is not credited to an order effect.
        assert store.get(awaiting.order_id).status.value == "awaiting_payment"

        # Telegram replay of the same charge must not add a second refund.
        replay = await buy(service, awaiting, charge="charge-stale")
        assert replay.durable is True
        assert len(store.entries_for_order(awaiting.order_id)) == len(entries)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_admin_seizure_cannot_displace_protected_claim(tmp_path):
    store, catalog, orders, service, bot, _, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    try:
        moderation = claims.moderation_key(CHAT, OTHER)
        store.insert_claim(held_claim(
            resource=moderation, order_id="vote-order", user_id=OTHER,
            protected=True, state=claims.ClaimState.PENDING))
        target = {"user_id": OTHER, "action": "mute"}
        quote = quote_order(
            orders, catalog, product=ProductKey.MODERATION,
            context=OfferContext(
                chat_id=CHAT,
                viewer=ViewerContext(user_id=ADMIN, is_global_admin=True,
                                     global_admin_acl=True),
                target=target))
        decision = claims.resolve_conflict(
            claims.static_claims("moderation", chat_id=CHAT, target=target),
            store.live_claims([moderation]), requester_user_id=ADMIN,
            admin=True, biddable=True)
        assert not decision.allowed
        assert decision.reason == claims.REASON_PROTECTED_CLAIM
        with pytest.raises(claims.ProtectedClaim):
            service._assert_order_claims(quote)
        assert queue.orders == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_admin_execute_cannot_displace_protected_claim(tmp_path):
    store, catalog, orders, service, bot, _, queue = make_stack(tmp_path)
    ensure_claim_schema(str(tmp_path / "shop.db"))
    try:
        moderation = claims.moderation_key(CHAT, OTHER)
        store.insert_claim(held_claim(
            resource=moderation, order_id="vote-order", user_id=OTHER,
            protected=True, state=claims.ClaimState.PENDING))
        with pytest.raises(claims.ProtectedClaim):
            await service.admin_execute(
                ProductKey.MODERATION, user_id=ADMIN, chat_id=CHAT,
                duration_seconds=3600,
                target={"user_id": OTHER, "action": "mute"}, now=NOW)
        assert queue.orders == []
        assert bot.invoices == []
        for order in store.list_by_user(ADMIN):
            assert order.status.value != "authorized_unpaid"
    finally:
        store.close()


def test_old_v58_quote_without_claim_terms_still_cannot_bypass_protected(
        tmp_path):
    path = str(tmp_path / "old-quote.db")
    ensure_claim_schema(path)
    store = SQLiteShopStore(path)
    try:
        catalog = _catalog()
        quote = catalog.build_quote(
            ProductKey.PERSONALITY,
            OfferContext(chat_id=CHAT, slot_available=True),
            buyer_user_id=BUYER, duration_seconds=3600, quote_id="old-order")
        # Simulate a 2.58.298 quote: no v59 claim terms were frozen.
        old_quote = quote.__class__(
            **{**quote.__dict__,
               "terms": {k: v for k, v in quote.terms.items()
                         if k not in ("claims", "replace")}})
        order = type("Order", (), {
            "order_id": "old-order", "product_key": ProductKey.PERSONALITY,
            "chat_id": CHAT, "origin_chat_id": CHAT, "quote": old_quote})()
        store.insert_claim(held_claim(
            resource=claims.personality_key(CHAT), order_id="vote",
            protected=True, state=claims.ClaimState.PENDING))
        with pytest.raises(claims.ProtectedClaim):
            claims.assert_order_claims(order, store)
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Context port
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_claim_context_port_reads_live_claim_and_derives_slot(tmp_path):
    path = str(tmp_path / "context.db")
    ensure_claim_schema(path)
    store = SQLiteShopStore(path)
    try:
        port = ClaimContextPort(store, allow_replacement=True)
        free = await port.slot_state(
            product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=NOW)
        assert free.available is True
        store.insert_claim(held_claim(
            resource=claims.personality_key(CHAT), order_id="old"))
        occupied = await port.slot_state(
            product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=NOW)
        assert occupied.available is False
        assert occupied.reason == "claim_held"
        view = await port.conflict_for(
            product_key=ProductKey.PERSONALITY, chat_id=CHAT, target=None,
            user_id=BUYER, now=NOW)
        assert view is not None
        assert view.state is claims.ConflictState.EXCLUSIVE
        assert view.biddable is True
        # Image generations never compete: no claim view at all.
        none = await port.conflict_for(
            product_key=ProductKey.IMAGE_GENERATION, chat_id=CHAT,
            target={"prompt": "cat"}, user_id=BUYER, now=NOW)
        assert none is None
    finally:
        store.close()


# ---------------------------------------------------------------------------
# Composite preflight seam
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_composite_checkout_preflight_runs_every_installed_hook(tmp_path):
    store, _, _, service, _, _, _ = make_stack(tmp_path)
    try:
        calls: list[str] = []

        async def first(order, context):
            calls.append("first")

        async def second(order, context):
            calls.append("second")

        service.set_checkout_preflight(first)
        service.add_checkout_preflight(second)
        await service._run_checkout_preflight(object(), None)
        assert calls == ["first", "second"]
    finally:
        store.close()
