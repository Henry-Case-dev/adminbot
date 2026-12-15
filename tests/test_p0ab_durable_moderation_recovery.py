"""P0AB durable-moderation recovery and failpoint matrix (A01-A14, F01).

These tests exercise the real durable vote/order/grant/effect-journal stack on
throwaway SQLite databases. Telegram is a stateful fake at the external
boundary; crashes are raised as ``BaseException`` subclasses to bypass the
executor's exception settlement exactly like a killed process.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import sqlite3
import time
from types import SimpleNamespace

import pytest
from aiogram.exceptions import (
    TelegramBadRequest, TelegramForbiddenError, TelegramNetworkError,
    TelegramRetryAfter,
)

import handlers.direct_chat as direct_chat
from services import action_grants as grants
from services import effect_authority
from services import moderation_interaction as interaction
from services import obligation_effects as effects
from services import obligation_model as model
from services import shop_grants
from services import shop_moderation_intent as moderation
from services import shop_vote_conditions as conditions
from services import shop_votes as votes
from services.database import DatabaseService
from services.shop_catalog import (
    AuthorizationSource, Directive, MappingSettings, ProductKey, ProductScope,
    Quote, ShopCatalog,
)
from services.shop_orders import (
    FinancialState, Order, OrderService, OrderStatus, PaymentRecord,
)
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import ActionGrantsVotePort, ShopVoteLifecycle
from services.shop_votes import (
    KIND_MODERATION, VOTE_EXECUTED, VOTE_EXECUTING, ShopVoteStore, VoteRecord,
)
from tests.support import vote_simulation as sim
from tests.test_moderation_production_fix import StatefulBot


class Crash(BaseException):
    """Simulated hard process termination (not an ordinary exception)."""


class FailWriter:
    """All LLM providers unavailable: every result-generation call fails."""

    def __init__(self):
        self.calls = 0

    async def generate_initiative_reply(self, chat_id, intent_row, *,
                                        l1_plan=None, correlation_id=None):
        self.calls += 1
        raise RuntimeError("all LLM/embedding providers are unavailable")


def _catalog() -> ShopCatalog:
    return ShopCatalog(settings=MappingSettings({}))


def _params(*, capability: str, duration: int | None = None,
            indefinite: bool = False, message_id: int | None = None,
            target_user_id: int | None = sim.DEFAULT_TARGET) -> dict:
    params: dict = {"capability": capability,
                    "chat_id": sim.DEFAULT_CHAT,
                    "target_username": f"u{sim.DEFAULT_TARGET}",
                    "target_label": f"У{sim.DEFAULT_TARGET}",
                    "proposal": f"{capability} target"}
    if target_user_id is not None:
        params["target_user_id"] = int(target_user_id)
    if message_id is not None:
        params["message_id"] = int(message_id)
    if indefinite:
        params["indefinite"] = True
    elif duration is not None:
        params["duration_seconds"] = int(duration)
    return params


async def _make_vote(stack, *, vote_id: str, capability: str,
                     duration: int | None = None,
                     indefinite: bool = False, paid: bool = False,
                     admin_bypass: bool = False,
                     buyer: int = sim.DEFAULT_BUYER,
                     target_user_id: int | None = sim.DEFAULT_TARGET):
    params = _params(capability=capability, duration=duration,
                     indefinite=indefinite, target_user_id=target_user_id)
    now_dt = datetime.datetime.now(datetime.timezone.utc)
    source = (AuthorizationSource.STARS if paid else
              (AuthorizationSource.ADMIN_BYPASS if admin_bypass
               else AuthorizationSource.ZERO_PRICE))
    financial = (FinancialState.STARS_PAID if paid else
                 (FinancialState.ADMIN_BYPASS if admin_bypass
                  else FinancialState.ZERO_PRICE))
    quote = Quote(
        quote_id=f"q-{vote_id}", revision=1,
        product_key=ProductKey.MODERATION, scope=ProductScope.CHAT,
        chat_id=sim.DEFAULT_CHAT, origin_chat_id=sim.DEFAULT_CHAT,
        duration_seconds=(0 if indefinite else int(duration or 0)),
        directives=(Directive.MODERATION_ACTION,),
        list_price_xtr=(100 if paid else (100 if admin_bypass else 0)),
        actual_price_xtr=(100 if paid else 0), currency="XTR",
        authorization_source=source,
        pricing_revision="p1", nonce=vote_id,
        terms={"params": dict(params), "indefinite": bool(indefinite)},
        frozen_at=now_dt, indefinite=bool(indefinite))
    order = Order(
        order_id=f"order-{vote_id}", product_key=ProductKey.MODERATION,
        buyer_user_id=int(buyer), chat_id=sim.DEFAULT_CHAT,
        origin_chat_id=sim.DEFAULT_CHAT, status=OrderStatus.EXECUTING,
        quote=quote, draft_revision=1, created_at=now_dt,
        updated_at=now_dt, version=1,
        financial_state=financial,
        payment=(PaymentRecord(
            charge_id=f"charge-{vote_id}", amount_xtr=100, currency="XTR",
            payer_user_id=int(buyer), payload_nonce=vote_id,
            paid_at=now_dt) if paid else None))
    stack.shop_store.create(order)
    port = shop_grants.ActionGrantsPort(stack.db)
    if admin_bypass:
        async def _owner_global_admin(user_id, chat_id):
            return int(user_id) == int(buyer)
        port.is_global_admin = _owner_global_admin
    grant_id = await port.issue_for_order(order)
    assert grant_id
    assert stack.vote_store.create(VoteRecord(
        vote_id=vote_id, kind=KIND_MODERATION, order_id=order.order_id,
        grant_id=grant_id, chat_id=sim.DEFAULT_CHAT,
        scope_key=grants.scope_key_for(sim.DEFAULT_CHAT),
        buyer_user_id=int(buyer), revision=1, state=VOTE_EXECUTING,
        intent=dict(params), question="Действие?",
        proposal_text=capability, created_at=stack.clock["now"],
        updated_at=stack.clock["now"]))
    return order, stack.vote_store.get(vote_id)


async def _build_stateful(tmp_path, *, name="stateful.db",
                          bot=None, clock=None):
    path = str(tmp_path / name)
    clock = clock or {"now": int(time.time())}
    db = DatabaseService(path)
    await db.initialize()
    shop_grants.install_shop_capabilities()
    shop_store = SQLiteShopStore(path)
    vote_store = ShopVoteStore(path, now_fn=lambda: clock["now"])
    if bot is None:
        bot = StatefulBot()
        bot.seed_member(sim.DEFAULT_TARGET)
        bot.seed_member(sim.DEFAULT_BUYER)
    catalog = _catalog()
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=datetime.timedelta(minutes=15))
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=orders, bot=bot,
        grants=ActionGrantsVotePort(db), db=db,
        now_fn=lambda: clock["now"])
    return SimpleNamespace(
        path=path, db=db, shop_store=shop_store, vote_store=vote_store,
        bot=bot, catalog=catalog, orders=orders, lifecycle=lifecycle,
        clock=clock)


async def _close_stateful(stack):
    try:
        stack.vote_store.close()
    except Exception:
        pass
    try:
        stack.shop_store.close()
    except Exception:
        pass
    try:
        await stack.db.close()
    except Exception:
        pass


async def _restart_stateful(stack):
    from pathlib import Path as _Path
    bot, clock = stack.bot, stack.clock
    path = _Path(stack.path)
    await _close_stateful(stack)
    return await _build_stateful(
        path.parent, name=path.name, bot=bot, clock=clock)


def _many_voters(n: int = 4) -> dict[int, str]:
    return {sim.DEFAULT_TARGET: "member",
            sim.DEFAULT_BUYER: "member",
            **{100 + i: "member" for i in range(n)}}


async def _sim_open_moderation(stack, *, capability="mute", duration=600,
                               indefinite=False, price=0, buyer=None):
    doc = conditions.build_deterministic_document(
        capability=capability,
        duration_seconds=(None if indefinite else duration),
        cadence=1, target_scope="member",
        target_user_id=sim.DEFAULT_TARGET,
        target_username=f"u{sim.DEFAULT_TARGET}",
        target_label=f"У{sim.DEFAULT_TARGET}",
        initiator_user_id=buyer or sim.DEFAULT_BUYER, revision=1,
        decision_mode="poll", poll_duration_seconds=600,
        indefinite=indefinite)
    target = sim.moderation_target(
        duration_seconds=(0 if indefinite else duration),
        capability=capability)
    target["indefinite"] = bool(indefinite)
    if indefinite:
        target.pop("duration_seconds", None)
    order = await sim.purchase(
        stack, ProductKey.MODERATION, price=price,
        buyer=buyer or sim.DEFAULT_BUYER,
        duration_seconds=(None if indefinite else duration),
        target=target, vote_policy=doc)
    await sim.publish_via_worker(stack)
    return order, sim.latest_vote(stack, order.order_id)


# ── A01 / A14: indefinite vote + restart before first vote ─────────────────
@pytest.mark.asyncio
async def test_a01_a14_indefinite_ban_open_vote_survives_restart_before_vote(
        tmp_path):
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": 0,
        "shop.products.personality_vote.price_xtr": 0,
        "shop.products.moderation.tiers": [
            {"tier_id": "ban-inf", "indefinite": True, "price_xtr": 0,
             "label": "бессрочно"},
            {"tier_id": "ban-10", "duration_seconds": 600, "price_xtr": 0,
             "label": "10 мин"},
        ],
        "shop.moderation.actions.temp_ban.pricing_mode": "free_upto",
        "shop.moderation.actions.temp_ban.free_upto_seconds": 86400,
    }))
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6,
        members=_many_voters(), catalog=catalog)
    try:
        order, vote = await _sim_open_moderation(
            stack, capability="ban", indefinite=True)
        assert vote.state == votes.VOTE_OPEN
        snapshot = {
            "vote_id": vote.vote_id, "order_id": order.order_id,
            "poll_id": vote.poll_id, "message_id": vote.message_id,
            "closes_at": vote.closes_at, "opens_at": vote.opens_at,
            "valid_until": vote.valid_until,
            "policy_hash": vote.policy_hash,
            "intent": dict(vote.intent),
        }
        assert snapshot["intent"].get("indefinite") is True
        restarted = await sim.restart(stack)
        stack = restarted
        fresh = stack.vote_store.get(snapshot["vote_id"])
        assert fresh is not None
        assert fresh.state == votes.VOTE_OPEN
        assert fresh.poll_id == snapshot["poll_id"]
        assert fresh.message_id == snapshot["message_id"]
        assert fresh.closes_at == snapshot["closes_at"]
        assert fresh.opens_at == snapshot["opens_at"]
        assert fresh.valid_until == snapshot["valid_until"]
        assert fresh.policy_hash == snapshot["policy_hash"]
        assert dict(fresh.intent) == snapshot["intent"]
        assert stack.shop_store.get(snapshot["order_id"]).status \
            is OrderStatus.EXECUTING
        # The poll is still reachable through the real handler after restart.
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        done = stack.vote_store.get(vote.vote_id)
        assert done.state == votes.VOTE_EXECUTED
        assert done.result.get("effect_indefinite") is True
        assert done.result.get("effect_until") is None
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert [entry["user_id"] for entry in stack.session.banned] == [
            sim.DEFAULT_TARGET]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_a01_indefinite_ban_telegram_call_has_no_fabricated_ttl(
        tmp_path):
    stack = await _build_stateful(tmp_path, name="a01-indefinite.db")
    try:
        order, vote = await _make_vote(
            stack, vote_id="a01-ban", capability="ban", indefinite=True)
        assert await stack.lifecycle._apply_moderation(
            vote, {"approved": True, "yes": 2, "no": 0},
            stack.clock["now"]) is True
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == VOTE_EXECUTED
        assert fresh.result["effect_indefinite"] is True
        assert fresh.result["effect_until"] is None
        ban_calls = [c for c in stack.bot.calls if c[0] == "ban"]
        assert len(ban_calls) == 1
        assert "until_date" not in ban_calls[0][1]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        # The durable indefinite obligation carries no fabricated expiry.
        conn = stack.db.db
        cursor = await conn.execute(
            "SELECT indefinite, expires_at FROM action_directives "
            "WHERE order_id=? ORDER BY rowid DESC LIMIT 1",
            (order.order_id,))
        row = await cursor.fetchone()
        if row is not None:
            assert int(row["indefinite"] or 0) == 1
            assert row["expires_at"] is None
    finally:
        await _close_stateful(stack)


# ── A02: votes + change + crash/restart ────────────────────────────────────
@pytest.mark.asyncio
async def test_a02_votes_and_changes_survive_restart_without_loss(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        order, vote = await _sim_open_moderation(stack)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 100, votes.OPTION_NO)
        restarted = await sim.restart(stack)
        stack = restarted
        # Duplicate stale/new delivery after restart must not double count or
        # resurrect the previous choice.
        await stack.cast(vote.vote_id, 100, votes.OPTION_NO)
        await stack.cast(vote.vote_id, 102, votes.OPTION_YES)
        ballots = stack.vote_store.ballots(vote.vote_id)
        by_user = {b.user_id: b.choice for b in ballots}
        assert by_user == {100: votes.OPTION_NO, 101: votes.OPTION_YES,
                           102: votes.OPTION_YES}
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["yes"] == 2 and row.result["no"] == 1
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        await stack.close()


# ── A03 / A13: duplicate callback/payment, owner free vs paid ──────────────
@pytest.mark.asyncio
async def test_a03_duplicate_updates_and_callbacks_do_not_double_ballot(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        await asyncio.gather(
            stack.cast(vote.vote_id, 100, votes.OPTION_YES),
            stack.cast(vote.vote_id, 100, votes.OPTION_YES),
            stack.cast(vote.vote_id, 101, votes.OPTION_YES))
        # Same choice delivered again after the nominal close must not move the
        # already-counted ballot into the late/excluded bucket.
        stack.advance(600)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        stack.advance(1)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["yes"] == 2 and row.result["no"] == 0
        assert row.result.get("late_excluded", 0) == 0
        assert row.result.get("period_recorded") == 2
        # A duplicate poll update after finalization cannot mutate the outcome.
        await stack.cast(vote.vote_id, 102, votes.OPTION_NO)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).result["no"] == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_a03_ballot_outcome_is_typed_atomic_and_rejects_stale(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        first = stack.lifecycle.record_ballot_outcome(
            vote.poll_id, user_id=100, option_ids=[votes.OPTION_YES],
            update_order=200, update_id=1)
        assert first.accepted and first.first_cast and not first.duplicate
        duplicate = stack.lifecycle.record_ballot_outcome(
            vote.poll_id, user_id=100, option_ids=[votes.OPTION_YES],
            update_order=200, update_id=2)
        assert duplicate.accepted and duplicate.duplicate
        stale = stack.lifecycle.record_ballot_outcome(
            vote.poll_id, user_id=100, option_ids=[votes.OPTION_NO],
            update_order=100, update_id=3)
        assert not stale.accepted and stale.reason == "stale_update"
        changed = stack.lifecycle.record_ballot_outcome(
            vote.poll_id, user_id=100, option_ids=[votes.OPTION_NO],
            update_order=300, update_id=4)
        assert changed.accepted and changed.choice == votes.OPTION_NO
        assert stack.vote_store.ballots(vote.vote_id)[0].choice \
            == votes.OPTION_NO
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_a13_owner_free_paid_order_and_repeat_payment_do_not_double(
        tmp_path):
    class OwnerAccess:
        async def snapshot(self, user_id, chat_id):
            from services.shop_context import AccessSnapshot
            from services.shop_catalog import ViewerContext
            owner = int(user_id) == sim.DEFAULT_OWNER
            return AccessSnapshot(
                True, ViewerContext(
                    user_id=int(user_id),
                    is_global_admin=owner, global_admin_acl=owner))

    owner_dir = tmp_path / "owner"
    owner_dir.mkdir(parents=True, exist_ok=True)
    owner_stack = await sim.build_stack(
        owner_dir, price=75, member_count=6,
        members=_many_voters(), access_port=OwnerAccess())

    async def _owner_acl(user_id, chat_id):
        return int(user_id) == sim.DEFAULT_OWNER

    owner_stack.shop_grants.is_global_admin = _owner_acl
    try:
        owner_order, owner_vote = await _sim_open_moderation(
            owner_stack, price=0, buyer=sim.DEFAULT_OWNER)
        assert owner_order.payment is None
        assert owner_order.financial_state is FinancialState.ADMIN_BYPASS
        await owner_stack.cast(owner_vote.vote_id, 100, votes.OPTION_YES)
        owner_stack.advance(601)
        await owner_stack.run_vote_worker()
        assert owner_stack.vote_store.get(owner_vote.vote_id).state \
            == votes.VOTE_EXECUTED
        assert owner_stack.shop_store.get(owner_order.order_id).status \
            is OrderStatus.DELIVERED
        assert len(owner_stack.session.restricted) == 1
    finally:
        await owner_stack.close()

    paid_dir = tmp_path / "paid"
    paid_dir.mkdir(parents=True, exist_ok=True)
    stack = await sim.build_stack(
        paid_dir, price=75, member_count=6,
        members=_many_voters())
    try:
        order, vote = await _sim_open_moderation(stack, price=75)
        fresh_order = stack.shop_store.get(order.order_id)
        payment_row = fresh_order.payment
        assert payment_row is not None
        # Replaying the exact successful payment is idempotent: no second
        # order, ledger credit, charge, or vote.
        invoice_payload = None
        # Find the stored charge and payload from the order; repeated event is
        # simulated through the real payment service using the same decoded
        # payload identity stored in the order's quote.
        from services.stars_payments import encode_invoice_payload
        payload = encode_invoice_payload(
            order_id=fresh_order.order_id, nonce=fresh_order.quote.nonce,
            amount_xtr=payment_row.amount_xtr, secret=sim.SECRET)
        paid_again = await stack.service.handle_successful_payment(
            payer_user_id=sim.DEFAULT_BUYER, chat_id=sim.DEFAULT_CHAT,
            currency="XTR", total_amount=payment_row.amount_xtr,
            invoice_payload=payload, charge_id=payment_row.charge_id,
            paid_at=stack.now, now=stack.now)
        assert paid_again.enqueued is False
        assert len(stack.vote_store.list_for_order(order.order_id)) == 1
        assert len(stack.shop_store.entries_for_order(order.order_id)) == 1
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_EXECUTED
        assert len(stack.shop_store.entries_for_order(order.order_id)) == 1
    finally:
        await stack.close()


# ── A04: deadline boundary + concurrent finalization ───────────────────────
@pytest.mark.asyncio
async def test_a04_deadline_boundary_and_parallel_finalize_one_terminal_result(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_NO)
        stack.advance(600)  # exactly closes_at: established boundary counts
        stack.session.stop_poll_raises = True
        # Concurrent late vote + two finalizers: exactly one terminal outcome.
        results = await asyncio.gather(
            stack.cast(vote.vote_id, 102, votes.OPTION_YES),
            stack.lifecycle.finalize_vote(vote.vote_id),
            stack.lifecycle.finalize_vote(vote.vote_id),
            return_exceptions=True)
        assert any(result is True for result in results[1:])
        row = stack.vote_store.get(vote.vote_id)
        assert row.state in (votes.VOTE_EXECUTED, votes.VOTE_REJECTED)
        first = dict(row.result)
        # A post-finalization callback/retry never mutates the terminal row.
        stack.advance(1)
        await stack.cast(vote.vote_id, 103, votes.OPTION_NO)
        await stack.run_vote_worker()
        again = stack.vote_store.get(vote.vote_id)
        assert again.state == row.state
        assert again.result == first
        assert len(stack.session.restricted) <= 1
    finally:
        await stack.close()


# ── A05: downtime covers deadline, all LLM/embeddings down ────────────────
@pytest.mark.asyncio
async def test_a05_downtime_past_deadline_with_all_llm_down_executes_once(
        tmp_path, monkeypatch):
    stack = await sim.build_stack(
        tmp_path, price=75, member_count=6, members=_many_voters())
    try:
        order, vote = await _sim_open_moderation(stack, price=75)
        closes_at = int(vote.closes_at)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 102, votes.OPTION_NO)
        restarted = await sim.restart(stack)
        stack = restarted
        writer = FailWriter()
        stack.lifecycle._writer = writer
        monkeypatch.setattr(direct_chat, "_service", writer, raising=False)
        # Simulated downtime past the deadline and approved retry window,
        # still inside the frozen vote-grant authorization lifetime.
        stack.advance(900)
        report = await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED, row.failure_reason
        assert row.result["yes"] == 2 and row.result["no"] == 1
        # Absolute deadline was never restarted or shifted by downtime.
        assert int(row.closes_at) == closes_at
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert len(stack.session.restricted) == 1
        # Deterministic public status still delivered without the LLM.
        assert stack.session.messages
        assert stack.session.unpins, "finished poll must be unpinned"
    finally:
        await stack.close()


# ── A06: crash after decision before Telegram API (safe pre-send resume) ───
@pytest.mark.asyncio
async def test_a06_crash_after_decision_before_telegram_pending_resume_once(
        tmp_path, monkeypatch):
    stack = await _build_stateful(tmp_path, name="a06.db")
    try:
        order, vote = await _make_vote(
            stack, vote_id="a06-mute", capability="mute", duration=3600)
        original_consume = effect_authority.consume_effect_authority
        fired = {"once": False}

        async def crash_after_consume(**kwargs):
            result = await original_consume(**kwargs)
            if not fired["once"]:
                fired["once"] = True
                raise Crash("process killed before native send")
            return result

        monkeypatch.setattr(
            effect_authority, "consume_effect_authority", crash_after_consume)
        with pytest.raises(Crash):
            await stack.lifecycle._apply_moderation(
                vote, {"approved": True, "yes": 2, "no": 0},
                stack.clock["now"])
        assert fired["once"] is True
        assert stack.bot.calls == [], "crash must happen before native API"
        probe = await effects.get_effect(
            stack.db.db, model.effect_key("vote:a06-mute:moderation", -1, -1))
        assert probe is not None and probe["state"] == model.EFFECT_PENDING
        current = stack.vote_store.get(vote.vote_id)
        assert current.state == VOTE_EXECUTING
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.EXECUTING
        # Process restart; recovery resumes the proven pre-send operation once.
        stack = await _restart_stateful(stack)
        stack.clock["now"] += 120
        report = await stack.lifecycle.recover_stale(limit=10)
        assert vote.vote_id in report["executing"]
        done = stack.vote_store.get(vote.vote_id)
        assert done.state == VOTE_EXECUTED, done.failure_reason
        restrict = [c for c in stack.bot.calls if c[0] == "restrict"]
        assert len(restrict) == 1
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        # Repeated recovery/restart executes no second native effect.
        await stack.lifecycle.recover_stale(limit=10)
        assert len([c for c in stack.bot.calls if c[0] == "restrict"]) == 1
    finally:
        await _close_stateful(stack)


# ── A07: Telegram applied ban, response lost, crash before local commit ────
@pytest.mark.asyncio
async def test_a07_telegram_applied_ban_response_lost_reconciles_once(
        tmp_path):
    stack = await _build_stateful(tmp_path, name="a07.db")
    try:
        order, vote = await _make_vote(
            stack, vote_id="a07-ban", capability="ban", indefinite=True,
            paid=True)
        original_ban = stack.bot.ban_chat_member

        async def apply_then_crash(**kwargs):
            await original_ban(**kwargs)          # Telegram state changed
            raise Crash("connection lost after Telegram accepted ban")

        stack.bot.ban_chat_member = apply_then_crash
        with pytest.raises(Crash):
            await stack.lifecycle._apply_moderation(
                vote, {"approved": True, "yes": 3, "no": 0},
                stack.clock["now"])
        assert stack.bot.state(sim.DEFAULT_TARGET)["status"] == "kicked"
        assert stack.vote_store.get(vote.vote_id).state == VOTE_EXECUTING
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.EXECUTING
        # Restart with healthy, stateful Telegram boundary.
        stack = await _restart_stateful(stack)
        stack.clock["now"] += 120
        report = await stack.lifecycle.recover_stale(limit=10)
        assert vote.vote_id in report["executing"]
        done = stack.vote_store.get(vote.vote_id)
        assert done.state == VOTE_EXECUTED, done.failure_reason
        assert done.result["effect_state"] == "applied"
        assert done.result["effect_indefinite"] is True
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        # Exactly one logical ban effect: no blind repeat, no double charge.
        ban_calls = [c for c in stack.bot.calls if c[0] == "ban"]
        assert len(ban_calls) == 1
        assert stack.shop_store.get(order.order_id).payment is not None
        assert stack.shop_store.outbox_entries() == []
        await stack.lifecycle.recover_stale(limit=10)
        assert len([c for c in stack.bot.calls if c[0] == "ban"]) == 1
    finally:
        await _close_stateful(stack)


# ── A08: 429/5xx/permission failures distinguish and recover honestly ──────
@pytest.mark.asyncio
async def test_a08_429_is_retryable_and_recovers_without_false_success(
        tmp_path):
    stack = await _build_stateful(tmp_path, name="a08-429.db")
    try:
        order, vote = await _make_vote(
            stack, vote_id="a08-429", capability="mute", duration=3600,
            paid=True)
        stack.bot.restrict_error = TelegramRetryAfter(
            method=None, message="Too Many Requests", retry_after=180)
        assert await stack.lifecycle._apply_moderation(
            vote, {"approved": True, "yes": 2, "no": 0},
            stack.clock["now"]) is False
        waiting = stack.vote_store.get(vote.vote_id)
        assert waiting.state == VOTE_EXECUTING
        assert waiting.result["execution_retry"]["reason"] == (
            "telegram_retry_after")
        assert waiting.result["execution_retry"]["next_retry_at"] >= (
            stack.clock["now"] + 180)
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.EXECUTING
        assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
        # Before Retry-After recovery makes no external call.
        stack.clock["now"] += 61
        await stack.lifecycle.recover_stale(limit=10)
        assert stack.vote_store.get(vote.vote_id).state == VOTE_EXECUTING
        assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
        # After the provider delay and stale window it applies exactly once.
        stack.bot.restrict_error = None
        stack.clock["now"] += 200
        await stack.lifecycle.recover_stale(limit=10)
        done = stack.vote_store.get(vote.vote_id)
        assert done.state == VOTE_EXECUTED, done.failure_reason
        restrict = [c for c in stack.bot.calls if c[0] == "restrict"]
        assert len(restrict) == 1
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        await _close_stateful(stack)


@pytest.mark.asyncio
async def test_a08_permanent_forbidden_and_ambiguous_network_are_distinct(
        tmp_path):
    stack = await _build_stateful(tmp_path, name="a08-permanent.db")
    try:
        order, vote = await _make_vote(
            stack, vote_id="a08-forbidden", capability="mute", duration=3600,
            paid=True)
        stack.bot.restrict_error = TelegramForbiddenError(
            method=None, message="Forbidden: not enough rights")
        assert await stack.lifecycle._apply_moderation(
            vote, {"approved": True, "yes": 2, "no": 0},
            stack.clock["now"]) is False
        failed = stack.vote_store.get(vote.vote_id)
        assert failed.state == votes.VOTE_FAILED
        assert failed.failure_reason == "bot_cannot_restrict"
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
        assert stack.shop_store.outbox_entries()
        assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
    finally:
        await _close_stateful(stack)

    ambiguous = await _build_stateful(tmp_path, name="a08-ambiguous.db")
    try:
        order, vote = await _make_vote(
            ambiguous, vote_id="a08-net", capability="mute", duration=3600)
        original = ambiguous.bot.restrict_chat_member

        async def timeout_once(**kwargs):
            raise RuntimeError("telegram timeout")

        ambiguous.bot.restrict_chat_member = timeout_once
        assert await ambiguous.lifecycle._apply_moderation(
            vote, {"approved": True, "yes": 2, "no": 0},
            ambiguous.clock["now"]) is False
        waiting = ambiguous.vote_store.get(vote.vote_id)
        assert waiting.state == VOTE_EXECUTING
        assert waiting.result["execution_attention"]["reason"] == (
            "outcome_unknown")
        assert ambiguous.shop_store.get(order.order_id).status \
            is OrderStatus.EXECUTING
        assert [c for c in ambiguous.bot.calls if c[0] == "restrict"] == []
        # If read-back later proves the effect applied, recovery converges to
        # execution without sending another call.
        ambiguous.bot.restrict_chat_member = original
        ambiguous.bot.seed_member(
            sim.DEFAULT_TARGET, muted=True,
            until=ambiguous.clock["now"] + 3600)
        ambiguous.clock["now"] += 120
        await ambiguous.lifecycle.recover_stale(limit=10)
        done = ambiguous.vote_store.get(vote.vote_id)
        assert done.state == VOTE_EXECUTED, done.failure_reason
        assert [c for c in ambiguous.bot.calls if c[0] == "restrict"] == []
    finally:
        await _close_stateful(ambiguous)


# ── A09: effect persists; unpin/result recover independently ───────────────
@pytest.mark.asyncio
async def test_a09_unpin_failure_keeps_effect_and_recovers_independently(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=75, member_count=6, members=_many_voters())
    try:
        order, vote = await _sim_open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        original_unpin = stack.bot.unpin_chat_message
        failures = {"left": 1}

        async def flaky_unpin(**kwargs):
            if failures["left"] > 0:
                failures["left"] -= 1
                raise RuntimeError("transient unpin failure")
            return await original_unpin(**kwargs)

        stack.bot.unpin_chat_message = flaky_unpin
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert len(stack.session.restricted) == 1
        assert len(stack.session.unpins) == 0
        assert (row.result or {}).get("poll_cleanup", {}).get("state") == (
            "pending")
        # Next retry window tick retries the independent unpin outbox; no new
        # vote, effect, or charge is created.
        stack.advance(61)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert "poll_cleanup" not in (fresh.result or {})
        assert fresh.result.get("poll_cleanup_outcome") == "unpinned"
        assert [u for u in stack.session.unpins
                if u.get("message_id") == vote.message_id]
        assert len(stack.session.restricted) == 1
        assert len(stack.vote_store.list_for_order(order.order_id)) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_a09_crash_after_effect_before_cleanup_recovers_ui_without_vote(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=75, member_count=6, members=_many_voters())
    try:
        order, vote = await _sim_open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_YES)
        original_cleanup = stack.lifecycle._cleanup_poll

        async def crash_cleanup(_vote):
            raise Crash("killed after effect before unpin/result")

        stack.lifecycle._cleanup_poll = crash_cleanup
        stack.advance(601)
        with pytest.raises(Crash):
            await stack.lifecycle.finalize_due()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert len(stack.session.restricted) == 1
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        restarted = await sim.restart(stack)
        stack = restarted
        stack.advance(1)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert "poll_cleanup" not in (fresh.result or {})
        assert any(u.get("message_id") == vote.message_id
                   for u in stack.session.unpins)
        assert fresh.result["public_result"]["state"] == "sent"
        assert len(stack.session.restricted) == 1
        assert len(stack.vote_store.list_for_order(order.order_id)) == 1
        assert len(stack.shop_store.entries_for_order(order.order_id)) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_a09_deleted_poll_message_unpin_failure_preserves_evidence(
        tmp_path):
    from aiogram.exceptions import TelegramBadRequest
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        original_unpin = stack.bot.unpin_chat_message

        async def deleted_unpin(**kwargs):
            raise TelegramBadRequest(
                method=None, message="Bad Request: message to unpin not found")

        stack.bot.unpin_chat_message = deleted_unpin
        stack.advance(601)
        await stack.run_vote_worker()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["poll_cleanup"]["state"] == "failed"
        events = [e["action"] for e in stack.vote_store.events(vote.vote_id)]
        assert "poll_unpin_skipped" in events
        assert "poll_unpinned" in events
        # Permanent target disappearance is not retried forever.
        stack.bot.unpin_chat_message = original_unpin
        await stack.run_vote_worker()
        assert [u for u in stack.session.unpins
                if u.get("message_id") == vote.message_id] == []
    finally:
        await stack.close()


# ── A10: strict majority, no hidden quorum/threshold incl microchats ───────
@pytest.mark.asyncio
@pytest.mark.parametrize("yes,no,expected", [
    (1, 0, votes.VOTE_EXECUTED),
    (1, 1, votes.VOTE_REJECTED),
    (0, 2, votes.VOTE_REJECTED),
    (0, 0, votes.VOTE_REJECTED),
])
async def test_a10_microchat_same_strict_majority_no_hidden_quorum(
        tmp_path, yes, no, expected):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=3,
        members={sim.DEFAULT_TARGET: "member",
                 **{100 + i: "member" for i in range(max(1, yes + no))}},
        owner_id=sim.DEFAULT_OWNER)
    try:
        order, vote = await _sim_open_moderation(stack)
        for i in range(yes):
            await stack.cast(vote.vote_id, 100 + i, votes.OPTION_YES)
        for i in range(no):
            await stack.cast(vote.vote_id, 100 + yes + i, votes.OPTION_NO)
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == expected
        assert row.result["yes"] == yes and row.result["no"] == no
        assert "quorum" not in row.result
        if expected == votes.VOTE_EXECUTED:
            assert stack.session.restricted
            assert stack.shop_store.get(order.order_id).status \
                is OrderStatus.DELIVERED
        else:
            assert stack.session.restricted == []
    finally:
        await stack.close()


# ── A11: legitimate unban is not overwritten by delayed old ban worker ─────
@pytest.mark.asyncio
async def test_a11_legitimate_unban_not_overwritten_by_delayed_old_ban(
        tmp_path):
    stack = await _build_stateful(tmp_path, name="a11.db")
    try:
        ban_order, ban_vote = await _make_vote(
            stack, vote_id="a11-ban", capability="ban", indefinite=True)
        assert await stack.lifecycle._apply_moderation(
            ban_vote, {"approved": True, "yes": 3, "no": 0},
            stack.clock["now"]) is True
        assert stack.bot.state(sim.DEFAULT_TARGET)["status"] == "kicked"
        unban_order, unban_vote = await _make_vote(
            stack, vote_id="a11-unban", capability="unban")
        stack.clock["now"] += 5
        assert await stack.lifecycle._apply_moderation(
            unban_vote, {"approved": True, "yes": 3, "no": 0},
            stack.clock["now"]) is True
        assert stack.bot.state(sim.DEFAULT_TARGET)["status"] == "member"
        ban_calls_before = len([c for c in stack.bot.calls if c[0] == "ban"])
        # Delayed stale snapshot of the old ban worker must not re-enter the
        # state machine or overwrite the newer legitimate unban.
        stale = ban_vote.__class__(**{
            **ban_vote.__dict__, "state": VOTE_EXECUTING})
        assert await stack.lifecycle._apply_moderation(
            stale, {"approved": True, "yes": 3, "no": 0},
            stack.clock["now"] + 300) is False
        assert stack.bot.state(sim.DEFAULT_TARGET)["status"] == "member"
        assert len([c for c in stack.bot.calls if c[0] == "ban"]) \
            == ban_calls_before
        # Replaying the old journal authority after the newer reverse is also
        # terminal: it can never execute the old ban again.
        replay = await moderation.execute_capability(
            stack.bot, chat_id=sim.DEFAULT_CHAT,
            intent=dict(ban_vote.intent),
            until_ts=None,
            authority=await stack.lifecycle._moderation_authority(
                ban_vote, stack.shop_store.get(ban_order.order_id)),
            db=stack.db, now=stack.clock["now"] + 300)
        assert replay.ok is False
        assert stack.bot.state(sim.DEFAULT_TARGET)["status"] == "member"
        assert len([c for c in stack.bot.calls if c[0] == "ban"]) \
            == ban_calls_before
    finally:
        await _close_stateful(stack)


# ── A12: mute accumulation and repeat ban conflict semantics ───────────────
@pytest.mark.asyncio
async def test_a12_mute_accumulates_and_repeat_indefinite_ban_has_no_effect(
        tmp_path):
    stack = await _build_stateful(tmp_path, name="a12.db")
    try:
        now = stack.clock["now"]
        stack.bot.seed_member(sim.DEFAULT_TARGET, muted=True, until=now + 3 * 3600)
        _, first = await _make_vote(
            stack, vote_id="a12-m1", capability="mute", duration=12 * 3600)
        _, second = await _make_vote(
            stack, vote_id="a12-m2", capability="mute", duration=12 * 3600)
        assert await stack.lifecycle._apply_moderation(
            first, {"approved": True}, now) is True
        assert await stack.lifecycle._apply_moderation(
            second, {"approved": True}, now) is True
        ends = [c[1]["until_date"] for c in stack.bot.calls
                if c[0] == "restrict"]
        assert ends == [now + 15 * 3600, now + 27 * 3600]
        # Repeat indefinite ban on already-indefinitely-banned target is a
        # typed no-effect refusal, never a second paid ban call.
        _, ban1 = await _make_vote(
            stack, vote_id="a12-b1", capability="ban", indefinite=True)
        assert await stack.lifecycle._apply_moderation(
            ban1, {"approved": True}, now) is True
        bans_before = len([c for c in stack.bot.calls if c[0] == "ban"])
        _, ban2 = await _make_vote(
            stack, vote_id="a12-b2", capability="ban", indefinite=True)
        assert await stack.lifecycle._apply_moderation(
            ban2, {"approved": True}, now) is False
        assert len([c for c in stack.bot.calls if c[0] == "ban"]) \
            == bans_before
        assert stack.vote_store.get("a12-b2").state == votes.VOTE_FAILED
    finally:
        await _close_stateful(stack)


# ── F01: redeploy with active vote preserves votes/IDs/deadline/ledger ─────
@pytest.mark.asyncio
async def test_f01_redeploy_with_active_vote_preserves_accepted_state(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=75, member_count=6, members=_many_voters())
    try:
        order, vote = await _sim_open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_NO)
        original = stack.vote_store.get(vote.vote_id)
        original_ballots = {
            b.user_id: b.choice
            for b in stack.vote_store.ballots(vote.vote_id)}
        original_order = stack.shop_store.get(order.order_id)
        ledger_before = [
            (e.entry_id, e.kind.value, e.amount_xtr)
            for e in stack.shop_store.entries_for_order(order.order_id)]
        # Simulated deploy: close process, reopen same DB through the real
        # migration runner (idempotent additive schema) and new workers.
        restarted = await sim.restart(stack)
        stack = restarted
        migrated = stack.vote_store.get(vote.vote_id)
        assert migrated.vote_id == original.vote_id
        assert migrated.state == votes.VOTE_OPEN
        assert migrated.poll_id == original.poll_id
        assert migrated.message_id == original.message_id
        assert migrated.closes_at == original.closes_at
        assert migrated.opens_at == original.opens_at
        assert migrated.valid_until == original.valid_until
        assert migrated.policy_hash == original.policy_hash
        assert migrated.intent == original.intent
        assert {
            b.user_id: b.choice
            for b in stack.vote_store.ballots(vote.vote_id)
        } == original_ballots
        fresh_order = stack.shop_store.get(order.order_id)
        assert fresh_order.order_id == original_order.order_id
        assert fresh_order.payment.charge_id \
            == original_order.payment.charge_id
        assert fresh_order.financial_state is original_order.financial_state
        assert [
            (e.entry_id, e.kind.value, e.amount_xtr)
            for e in stack.shop_store.entries_for_order(order.order_id)
        ] == ledger_before
        # New worker continues the same vote; new vote counts with preserved.
        await stack.cast(vote.vote_id, 102, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        done = stack.vote_store.get(vote.vote_id)
        assert done.state == votes.VOTE_EXECUTED
        assert done.result["yes"] == 2 and done.result["no"] == 1
        assert len(stack.session.restricted) == 1
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert len(stack.vote_store.list_for_order(order.order_id)) == 1
        conn = stack.db.db
        cursor = await conn.execute(
            "SELECT COUNT(*) AS n FROM shop_runtime_cursors WHERE name=?",
            (stack.lifecycle.RECONCILE_CURSOR_NAME,))
        assert (await cursor.fetchone()) is not None
    finally:
        await stack.close()

# ── P0A live finding: poll_answer lost on SQLite lock ─────────────────────
@pytest.mark.asyncio
async def test_p0a_poll_answer_survives_sqlite_lock_without_drop_or_inflate(
        tmp_path):
    import threading
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        stack.vote_store._conn.execute("PRAGMA busy_timeout=50")
        blocker = sqlite3.connect(stack.path, timeout=0, isolation_level=None, check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")
        release = threading.Timer(0.35, blocker.rollback)
        release.start()
        try:
            await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        finally:
            release.cancel()
            try:
                blocker.rollback()
            except Exception:
                pass
            blocker.close()
        ballots = {b.user_id: b.choice
                   for b in stack.vote_store.ballots(vote.vote_id)}
        assert ballots.get(100) == votes.OPTION_YES
        metrics = stack.vote_store.metrics()
        assert metrics["ballot_lock_retries"] >= 1
        spool = stack.vote_store._ballot_spool_dir()
        assert spool is None or not any(spool.glob("*.json"))
        # Busy timeout was never inflated; production constant stays 5000.
        busy = stack.vote_store._conn.execute(
            "PRAGMA busy_timeout").fetchone()[0]
        assert int(busy) == 50
        assert votes.BUSY_TIMEOUT_MS == 5000
        # The answer is counted normally at close and only once.
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["yes"] == 1 and row.result["no"] == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_p0a_spooled_poll_answer_recovers_after_restart_before_tally(
        tmp_path):
    import threading
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        # The participant's answer already exists on Telegram's side when the
        # PollAnswer update is delivered, even though our local write stalls.
        stack.session.apply_answer(
            vote.poll_id, 100, (votes.OPTION_YES,))
        stack.vote_store._conn.execute("PRAGMA busy_timeout=50")
        blocker = sqlite3.connect(stack.path, timeout=0, isolation_level=None, check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")
        try:
            with pytest.raises(sqlite3.OperationalError):
                stack.vote_store.record_ballot_open_result(
                    vote.vote_id, 100, [votes.OPTION_YES],
                    update_order=stack.clock["now"],
                    received_at=int(vote.closes_at) - 5,
                    retry_on_lock=False)
        finally:
            blocker.rollback()
            blocker.close()
        spool = stack.vote_store._ballot_spool_dir()
        assert spool is not None and len(list(spool.glob("*.json"))) == 1
        # Simulate process death with the answer still in the durable spool.
        restarted = await sim.restart(stack)
        stack = restarted
        stack.advance(601)
        await stack.run_vote_worker()
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        # Received before the deadline: preserved original receipt instant
        # counts even though persistence happened only after restart.
        assert row.result["yes"] == 1 and row.result["no"] == 0
        assert row.result.get("late_excluded", 0) == 0
        spool2 = stack.vote_store._ballot_spool_dir()
        assert spool2 is None or not any(spool2.glob("*.json"))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_f01_additive_schema_upgrade_preserves_active_vote_and_ids(
        tmp_path):
    """2.58.350 DB without the new cursor table/index upgrades additively.

    Opening the shop/vote stores runs the same idempotent CREATE IF NOT
    EXISTS reconcile; the global PRAGMA user_version does not move and every
    vote/ballot/order/ledger row survives with identical IDs/deadline.
    """
    stack = await sim.build_stack(
        tmp_path, price=75, member_count=6, members=_many_voters())
    try:
        order, vote = await _sim_open_moderation(stack, price=75)
        await stack.cast(vote.vote_id, 100, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 101, votes.OPTION_NO)
        before_vote = stack.vote_store.get(vote.vote_id)
        before_ballots = {
            b.user_id: b.choice
            for b in stack.vote_store.ballots(vote.vote_id)}
        before_order = stack.shop_store.get(order.order_id)
        before_ledger = [
            (e.entry_id, e.kind.value, e.amount_xtr)
            for e in stack.shop_store.entries_for_order(order.order_id)]
        conn = stack.db.db
        cursor = await conn.execute("PRAGMA user_version")
        head_before = int((await cursor.fetchone())[0])
        # Simulate pre-candidate database lacking the additive cursor table
        # and keyset index (global user_version already past v53).
        raw = sqlite3.connect(stack.path)
        try:
            raw.execute("DROP TABLE IF EXISTS shop_runtime_cursors")
            raw.execute("DROP INDEX IF EXISTS idx_shop_orders_status_order")
            raw.commit()
        finally:
            raw.close()
        # A deploy opening the new stores applies the additive DDL.
        reopened_shop = SQLiteShopStore(stack.path)
        reopened_votes = ShopVoteStore(stack.path)
        try:
            raw = sqlite3.connect(stack.path)
            try:
                names = {row[0] for row in raw.execute(
                    "SELECT name FROM sqlite_master WHERE type IN "
                    "('table','index')").fetchall()}
                version = int(raw.execute(
                    "PRAGMA user_version").fetchone()[0])
            finally:
                raw.close()
            assert "shop_runtime_cursors" in names
            assert "idx_shop_orders_status_order" in names
            assert version == head_before
            after_vote = reopened_votes.get(vote.vote_id)
            assert after_vote.vote_id == before_vote.vote_id
            assert after_vote.poll_id == before_vote.poll_id
            assert after_vote.closes_at == before_vote.closes_at
            assert after_vote.opens_at == before_vote.opens_at
            assert after_vote.policy_hash == before_vote.policy_hash
            assert {
                b.user_id: b.choice
                for b in reopened_votes.ballots(vote.vote_id)
            } == before_ballots
            after_order = reopened_shop.get(order.order_id)
            assert after_order.order_id == before_order.order_id
            assert after_order.payment.charge_id \
                == before_order.payment.charge_id
            assert [
                (e.entry_id, e.kind.value, e.amount_xtr)
                for e in reopened_shop.entries_for_order(order.order_id)
            ] == before_ledger
        finally:
            reopened_votes.close()
            reopened_shop.close()
        # Existing live vote still finalizes normally after upgrade.
        await stack.cast(vote.vote_id, 102, votes.OPTION_YES)
        stack.advance(601)
        await stack.run_vote_worker()
        done = stack.vote_store.get(vote.vote_id)
        assert done.state == votes.VOTE_EXECUTED
        assert done.result["yes"] == 2 and done.result["no"] == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_a14_active_indefinite_and_finite_obligations_survive_restart(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        order, vote = await _sim_open_moderation(stack, duration=600)
        closes_at = int(vote.closes_at)
        # A long-lived indefinite active order and a finite old active order
        # in the durable shop store must neither disappear nor be age-cut or
        # reset by restart/reconciliation.
        old = datetime.datetime(2024, 1, 1, tzinfo=datetime.timezone.utc)
        now_dt = datetime.datetime.now(datetime.timezone.utc)
        for oid, indefinite, duration in (
                ("active-indef", True, 0),
                ("active-finite", False, 10 * 365 * 86400)):
            quote = Quote(
                quote_id=f"q-{oid}", revision=1,
                product_key=ProductKey.MODERATION, scope=ProductScope.CHAT,
                chat_id=sim.DEFAULT_CHAT, origin_chat_id=sim.DEFAULT_CHAT,
                duration_seconds=duration,
                directives=(Directive.MODERATION_ACTION,),
                list_price_xtr=0, actual_price_xtr=0, currency="XTR",
                authorization_source=AuthorizationSource.ZERO_PRICE,
                pricing_revision="p1", nonce=oid,
                terms={"params": {"capability": "ban",
                                  "target_user_id": 5005},
                       "indefinite": bool(indefinite)},
                frozen_at=old if indefinite else now_dt,
                indefinite=bool(indefinite))
            stack.shop_store.create(Order(
                order_id=oid, product_key=ProductKey.MODERATION,
                buyer_user_id=sim.DEFAULT_BUYER, chat_id=sim.DEFAULT_CHAT,
                origin_chat_id=sim.DEFAULT_CHAT,
                status=OrderStatus.DELIVERED, quote=quote,
                draft_revision=1, created_at=old, updated_at=old,
                version=2, financial_state=FinancialState.ZERO_PRICE,
                execution_ref="mute:history"))
        restarted = await sim.restart(stack)
        stack = restarted
        fresh_vote = stack.vote_store.get(vote.vote_id)
        assert fresh_vote.state == votes.VOTE_OPEN
        assert fresh_vote.closes_at == closes_at
        active_ids = {o.order_id for o in stack.shop_store.active_slot_orders(
            hydrate_meta=False)}
        assert {"active-indef", "active-finite"} <= active_ids
        indefinite = stack.shop_store.get("active-indef")
        finite = stack.shop_store.get("active-finite")
        assert indefinite.quote.indefinite is True
        assert finite.quote.indefinite is False
        assert finite.quote.duration_seconds == 10 * 365 * 86400
        # A recovery/reconcile pass does not drop or reset either obligation.
        stack.advance(10)
        await stack.run_vote_worker()
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_OPEN
        assert stack.vote_store.get(vote.vote_id).closes_at == closes_at
        assert {"active-indef", "active-finite"} <= {
            o.order_id for o in stack.shop_store.active_slot_orders(
                hydrate_meta=False)}
    finally:
        await stack.close()



# ── Follow-up review fixes: B1/B2/B3 + nonblocking spool findings ──────────
async def _ambiguous_then_applied(stack, vote, *, capability="mute",
                                  duration=3600):
    """Timeout before local confirmation, then Telegram proves applied."""
    original = stack.bot.restrict_chat_member
    attempts = {"n": 0}

    async def timeout_once(**kwargs):
        attempts["n"] += 1
        raise RuntimeError("telegram timeout after request")

    stack.bot.restrict_chat_member = timeout_once
    assert await stack.lifecycle._apply_moderation(
        vote, {"approved": True, "yes": 2, "no": 0},
        stack.clock["now"]) is False
    ambiguous = stack.vote_store.get(vote.vote_id)
    assert ambiguous.state == VOTE_EXECUTING
    assert ambiguous.result["execution_attention"]["reason"] == (
        "outcome_unknown")
    stack.bot.restrict_chat_member = original
    if capability == "ban":
        stack.bot.seed_member(sim.DEFAULT_TARGET, banned=True)
    else:
        stack.bot.seed_member(
            sim.DEFAULT_TARGET, muted=True,
            until=stack.clock["now"] + int(duration))
    stack.clock["now"] += 120
    await stack.lifecycle.recover_stale(limit=10)
    done = stack.vote_store.get(vote.vote_id)
    assert done.state == VOTE_EXECUTED, done.failure_reason
    assert attempts["n"] == 1
    assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
    return done


@pytest.mark.asyncio
async def test_b1_paid_ambiguous_applied_clears_attention_and_no_refund(
        tmp_path):
    from services import shop_panel
    stack = await _build_stateful(tmp_path, name="b1-paid.db")
    try:
        order, vote = await _make_vote(
            stack, vote_id="b1-paid", capability="mute", duration=3600,
            paid=True)
        original = stack.bot.restrict_chat_member
        attempts = {"n": 0}

        async def timeout_once(**kwargs):
            attempts["n"] += 1
            raise RuntimeError("telegram timeout after request")

        stack.bot.restrict_chat_member = timeout_once
        assert await stack.lifecycle._apply_moderation(
            vote, {"approved": True, "yes": 2, "no": 0},
            stack.clock["now"]) is False
        waiting = stack.shop_store.get(order.order_id)
        assert waiting.status is OrderStatus.EXECUTING
        assert waiting.financial_state is FinancialState.REFUND_ATTENTION
        assert waiting.refund is not None
        assert waiting.refund.status == "attention"
        assert any(e.refund_state == "attention"
                   for e in stack.shop_store.entries_for_order(order.order_id))
        assert stack.shop_store.outbox_entries() == []
        assert shop_panel.status_text(waiting) == "Проверяю состояние платежа"
        stack.bot.restrict_chat_member = original
        stack.bot.seed_member(
            sim.DEFAULT_TARGET, muted=True,
            until=stack.clock["now"] + 3600)
        stack.clock["now"] += 120
        await stack.lifecycle.recover_stale(limit=10)
        done_vote = stack.vote_store.get(vote.vote_id)
        assert done_vote.state == VOTE_EXECUTED, done_vote.failure_reason
        done_order = stack.shop_store.get(order.order_id)
        assert done_order.status is OrderStatus.DELIVERED
        assert done_order.financial_state is FinancialState.STARS_PAID
        assert done_order.refund is None
        assert done_order.payment is not None
        entries = stack.shop_store.entries_for_order(order.order_id)
        assert not any(e.refund_state == "attention" for e in entries)
        assert stack.shop_store.outbox_entries() == []
        panel_status = shop_panel.status_text(done_order)
        assert "Проверяю состояние платежа" not in panel_status
        assert "Возвращаю звёзды" not in panel_status
        assert stack.lifecycle._refund_state(done_order) == "not_applicable"
        public = [c[1].get("text", "") for c in stack.bot.calls
                  if c[0] == "send"]
        assert public
        assert not any("ручной проверки" in text.lower()
                       for text in public), public
        # Exactly one logical native attempt (the read-back proved the
        # timed-out attempt had applied; no blind repeat/no refund API call).
        assert attempts["n"] == 1
        assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
    finally:
        await _close_stateful(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("mode", ["free", "owner_free"])
async def test_b1_free_and_owner_free_ambiguous_applied_deliver_no_refund(
        tmp_path, mode):
    from services import shop_panel
    stack = await _build_stateful(tmp_path, name=f"b1-{mode}.db")
    try:
        order, vote = await _make_vote(
            stack, vote_id=f"b1-{mode}", capability="mute", duration=3600,
            admin_bypass=(mode == "owner_free"))
        done = await _ambiguous_then_applied(stack, vote)
        assert done.state == VOTE_EXECUTED
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status is OrderStatus.DELIVERED
        expected_financial = (FinancialState.ADMIN_BYPASS
                              if mode == "owner_free"
                              else FinancialState.ZERO_PRICE)
        assert fresh.financial_state is expected_financial
        assert fresh.refund is None
        assert fresh.payment is None
        assert stack.shop_store.outbox_entries() == []
        assert "Проверяю состояние платежа" not in shop_panel.status_text(fresh)
        assert stack.lifecycle._refund_state(fresh) == "not_paid"
        assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
        public = [c[1].get("text", "") for c in stack.bot.calls
                  if c[0] == "send"]
        assert public
        assert not any("ручной проверки" in text.lower()
                       for text in public), public
    finally:
        await _close_stateful(stack)


@pytest.mark.asyncio
async def test_b1_reconcile_orders_clears_paid_attention_on_delivery(
        tmp_path):
    from services import shop_panel
    stack = await _build_stateful(tmp_path, name="b1-reconcile.db")
    try:
        order, vote = await _make_vote(
            stack, vote_id="b1-reconcile", capability="mute", duration=3600,
            paid=True)
        stack.lifecycle._record_attention(order, "moderation_outcome_unknown")
        assert stack.vote_store.transition(
            vote.vote_id, expected=(VOTE_EXECUTING,), state=VOTE_EXECUTED,
            result={"approved": True, "yes": 2, "no": 0},
            execution_ref=f"mute:{sim.DEFAULT_TARGET}:1")
        settled = stack.lifecycle.reconcile_orders(limit=10)
        assert vote.vote_id in settled
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status is OrderStatus.DELIVERED
        assert fresh.financial_state is FinancialState.STARS_PAID
        assert fresh.refund is None
        assert not any(e.refund_state == "attention"
                       for e in stack.shop_store.entries_for_order(
                           order.order_id))
        assert "Проверяю состояние платежа" not in shop_panel.status_text(fresh)
        assert stack.shop_store.outbox_entries() == []
    finally:
        await _close_stateful(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("message,expected_reason", [
    ("Bad Request: can't remove chat owner", "bot_cannot_restrict"),
    ("Bad Request: some future permanent rejection", "telegram_rejected"),
])
async def test_b2_generic_bad_request_is_permanent_refund_not_unknown(
        tmp_path, message, expected_reason):
    stack = await _build_stateful(
        tmp_path, name=f"b2-{expected_reason}.db")
    try:
        order, vote = await _make_vote(
            stack, vote_id=f"b2-{expected_reason}", capability="mute",
            duration=3600, paid=True)
        stack.bot.restrict_error = TelegramBadRequest(
            method=None, message=message)
        assert await stack.lifecycle._apply_moderation(
            vote, {"approved": True, "yes": 2, "no": 0},
            stack.clock["now"]) is False
        failed = stack.vote_store.get(vote.vote_id)
        assert failed.state == votes.VOTE_FAILED
        assert failed.failure_reason == expected_reason
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status is OrderStatus.EXECUTING
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        assert stack.shop_store.outbox_entries()
        assert not any(e.refund_state == "attention"
                       for e in stack.shop_store.entries_for_order(
                           order.order_id))
        assert [c for c in stack.bot.calls if c[0] == "restrict"] == []
        # The journal/directive boundary treats the same reason as permanent.
        from services import managed_directives
        assert expected_reason in (
            moderation.PERMANENT_TELEGRAM_FAILURE_REASONS)
        assert expected_reason in (
            managed_directives.PERMANENT_MODERATION_REASONS)
    finally:
        await _close_stateful(stack)


@pytest.mark.asyncio
async def test_b2_classification_distinguishes_permanent_and_transient():
    assert moderation.classify_telegram_failure(
        TelegramBadRequest(method=None,
                           message="Bad Request: unfamiliar rejection"),
        moderation.CAP_MUTE) == "telegram_rejected"
    assert moderation.classify_telegram_failure(
        TelegramBadRequest(method=None,
                           message="Bad Request: can't remove chat owner"),
        moderation.CAP_KICK) == "bot_cannot_restrict"
    assert moderation.classify_telegram_failure(
        TelegramForbiddenError(method=None,
                               message="Forbidden: not enough rights"),
        moderation.CAP_DELETE_MESSAGE) == "bot_cannot_delete"
    assert moderation.classify_telegram_failure(
        TelegramNetworkError(method=None, message="timeout"),
        moderation.CAP_MUTE) == "telegram_failed"
    assert moderation.classify_telegram_failure(
        TelegramRetryAfter(method=None, message="Too Many Requests",
                           retry_after=3),
        moderation.CAP_MUTE) == "telegram_failed"
    assert moderation.classify_telegram_failure(
        RuntimeError("unknown transport timeout"), moderation.CAP_MUTE
    ) == "telegram_failed"


@pytest.mark.asyncio
async def test_b3_closed_update_survives_lock_and_loop_stays_responsive(
        tmp_path):
    import threading
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        for uid in (100, 101, 102):
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        stack.vote_store._conn.execute("PRAGMA busy_timeout=50")
        blocker = sqlite3.connect(
            stack.path, timeout=0, isolation_level=None,
            check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")
        release = threading.Timer(0.55, blocker.rollback)
        release.start()
        loop = asyncio.get_running_loop()
        gaps: list[float] = []
        stop = asyncio.Event()

        async def heartbeat():
            last = loop.time()
            while not stop.is_set():
                await asyncio.sleep(0.005)
                now = loop.time()
                gaps.append((now - last) * 1000.0)
                last = now

        hb = asyncio.create_task(heartbeat())
        try:
            feed_task = asyncio.create_task(stack.feed_closed_poll(
                vote.vote_id))
            spool = stack.vote_store._ballot_spool_dir()
            deadline = time.monotonic() + 2.0
            while time.monotonic() < deadline:
                if spool is not None and any(spool.glob("*.json")):
                    break
                assert not feed_task.done(), (
                    "closed update returned/failed while DB lock held")
                await asyncio.sleep(0.01)
            assert spool is not None and any(spool.glob("*.json"))
            await asyncio.sleep(0.15)
            assert not feed_task.done()
            await asyncio.sleep(0.2)
            max_gap = max(gaps) if gaps else 0.0
            assert max_gap < 250.0, f"closed handler froze loop {max_gap:.1f}ms"
        finally:
            release.cancel()
            try:
                blocker.rollback()
            except Exception:
                pass
            blocker.close()
            await asyncio.wait_for(feed_task, 5.0)
            stop.set()
            await hb
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.result["closed"] is True
        assert fresh.result["native_total"] == 3
        assert not any(spool.glob("*.json"))
        # The authoritative closed snapshot is used when stopPoll fails.
        stack.session.stop_poll_raises = True
        stack.advance(601)
        await stack.run_vote_worker()
        done = stack.vote_store.get(vote.vote_id)
        assert done.state == votes.VOTE_EXECUTED, done.failure_reason
        assert done.result["yes"] == 3
        assert done.result["native_total"] == 3
        assert done.result["closed_source"] == "closed_update"
        metrics = stack.vote_store.metrics()
        assert metrics["poll_closed_lock_retries"] >= 1
        assert metrics["poll_closed_spooled"] >= 1
        assert metrics["ballot_spooled"] == 0
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_b3_closed_update_spool_replays_after_restart_before_finalize(
        tmp_path):
    import threading
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        for uid in (100, 101, 102):
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        stack.vote_store._conn.execute("PRAGMA busy_timeout=50")
        blocker = sqlite3.connect(
            stack.path, timeout=0, isolation_level=None,
            check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")
        try:
            with pytest.raises(sqlite3.OperationalError):
                stack.vote_store.record_poll_closed_update(
                    vote.poll_id, native_total=3,
                    received_at=int(vote.closes_at) - 5,
                    retry_on_lock=False)
        finally:
            blocker.rollback()
            blocker.close()
        spool = stack.vote_store._ballot_spool_dir()
        assert spool is not None and len(list(spool.glob("*.json"))) == 1
        restarted = await sim.restart(stack)
        stack = restarted
        flushed = await stack.lifecycle.flush_pending_ballots(limit=50)
        assert flushed["drained"] >= 1
        replayed = stack.vote_store.get(vote.vote_id)
        assert replayed.result["closed"] is True
        assert replayed.result["native_total"] == 3
        spool2 = stack.vote_store._ballot_spool_dir()
        assert spool2 is None or not any(spool2.glob("*.json"))
        stack.session.stop_poll_raises = True
        stack.advance(601)
        await stack.run_vote_worker()
        done = stack.vote_store.get(vote.vote_id)
        assert done.state == votes.VOTE_EXECUTED, done.failure_reason
        assert done.result["native_total"] == 3
        assert done.result["closed_source"] == "closed_update"
        assert done.result["yes"] == 3
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_b3_flush_quarantines_corrupt_and_never_duplicates_spool(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        spool = stack.vote_store._ballot_spool_dir()
        assert spool is not None
        spool.mkdir(parents=True, exist_ok=True)
        (spool / "000_corrupt.json").write_text("{broken", encoding="utf-8")
        valid = {
            "kind": "ballot", "vote_id": vote.vote_id, "user_id": 102,
            "option_ids": [votes.OPTION_YES],
            "update_order": stack.clock["now"],
            "received_at": int(vote.closes_at) - 5,
        }
        (spool / "001_ballot.json").write_text(
            json.dumps(valid), encoding="utf-8")
        blocker = sqlite3.connect(
            stack.path, timeout=0, isolation_level=None,
            check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")
        try:
            started = time.perf_counter()
            flushed = stack.vote_store.flush_ballot_spool()
            elapsed = time.perf_counter() - started
        finally:
            blocker.rollback()
            blocker.close()
        assert elapsed < 1.0, f"flush blocked under lock {elapsed:.2f}s"
        assert flushed["corrupt"] >= 1
        assert flushed["retries"] >= 1
        assert flushed["remaining"] == 1
        assert len(list(spool.glob("*.json"))) == 1, (
            "replay must not create a duplicate spool entry")
        assert not list(spool.glob("000_corrupt.json"))
        assert list(spool.glob("*.corrupt"))
        # Lock released: the single durable entry replays exactly once.
        flushed2 = stack.vote_store.flush_ballot_spool()
        assert flushed2["drained"] == 1
        assert flushed2["remaining"] == 0
        assert not any(spool.glob("*.json"))
        flushed3 = stack.vote_store.flush_ballot_spool()
        assert flushed3["drained"] == 0
        ballots = {b.user_id: b.choice
                   for b in stack.vote_store.ballots(vote.vote_id)}
        assert ballots == {102: votes.OPTION_YES}
        assert stack.vote_store.metrics()["spool_corrupt"] >= 1
        # A corrupted spool never blocks finalization.
        stack.session.stop_poll_raises = True
        stack.advance(601)
        await stack.run_vote_worker()
        done = stack.vote_store.get(vote.vote_id)
        assert done.state in (votes.VOTE_EXECUTED, votes.VOTE_REJECTED)
        assert done.state != votes.VOTE_OPEN
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_b3_flush_under_long_lock_is_fast_with_many_spool_files(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, members=_many_voters())
    try:
        _order, vote = await _sim_open_moderation(stack)
        spool = stack.vote_store._ballot_spool_dir()
        assert spool is not None
        spool.mkdir(parents=True, exist_ok=True)
        now = stack.clock["now"]
        (spool / "0000.json").write_text(json.dumps({
            "kind": "poll_closed", "poll_id": vote.poll_id,
            "native_total": 3, "received_at": now - 1,
        }), encoding="utf-8")
        for index in range(1, 50):
            payload = {
                "kind": "ballot", "vote_id": vote.vote_id,
                "user_id": 1000 + index, "option_ids": [0],
                "update_order": now, "received_at": now - 1,
            }
            (spool / f"{index:04d}.json").write_text(
                json.dumps(payload), encoding="utf-8")
        blocker = sqlite3.connect(
            stack.path, timeout=0, isolation_level=None,
            check_same_thread=False)
        blocker.execute("BEGIN IMMEDIATE")
        try:
            stack.vote_store._conn.execute("PRAGMA busy_timeout=5000")
            started = time.perf_counter()
            flushed = stack.vote_store.flush_ballot_spool(limit=50)
            elapsed = time.perf_counter() - started
        finally:
            blocker.rollback()
            blocker.close()
        # Must not spend ~15s per file on the held lock; fail fast and keep
        # all durable entries unchanged.
        assert elapsed < 1.0, elapsed
        assert flushed["retries"] >= 1
        assert flushed["remaining"] == 50
        assert len(list(spool.glob("*.json"))) == 50
        busy = stack.vote_store._conn.execute(
            "PRAGMA busy_timeout").fetchone()[0]
        assert int(busy) == 5000
        flushed2 = stack.vote_store.flush_ballot_spool(limit=50)
        assert flushed2["remaining"] == 0
        assert len(list(spool.glob("*.json"))) == 0
        closed = stack.vote_store.get(vote.vote_id)
        assert closed.result["closed"] is True
        assert closed.result["native_total"] == 3
    finally:
        await stack.close()
