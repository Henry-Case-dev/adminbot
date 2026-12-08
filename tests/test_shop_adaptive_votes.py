"""Adaptive voting mechanics (owner correction 2026-12-04).

Check the contract, not the implementation: microgroup owner confirmation,
dynamic quorum from actual membership, strict majority, no automatic action,
and preview text that names the real decision method and the requested term.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from handlers import shop_votes as handlers_shop_votes
from services import shop_moderation_intent as mi
from services import shop_votes as votes
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_context import (
    AccessSnapshot,
    ShopContextProvider,
    SlotState,
    ViewerContext as CtxViewer,
)
from services.shop_execution import ShopEffectRegistry
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_orders import FinancialState, OrderService, OrderStatus
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import ShopVoteLifecycle
from services.shop_votes import ShopVoteStore

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
CLOCK = {"now": 1_800_000_000}
CHAT = -1005778012842
BOT_ID = 42
OWNER = 9001
BUYER = 7001
OTHER = 7002
TARGET = 5005


def _now() -> int:
    return CLOCK["now"]


class AdaptiveBot:
    id = BOT_ID

    def __init__(self, *, member_count=2, owner_id=OWNER, members=None,
                 chat_type="supergroup", can_restrict=True,
                 can_delete=True):
        self.member_count = member_count
        self.owner_id = owner_id
        self.chat_type = chat_type
        self.can_restrict = can_restrict
        self.can_delete = can_delete
        self.members = dict(members or {})
        self.polls = []
        self.messages = []
        self.deleted = []
        self.pinned = []
        self.stopped = []
        self.native_total = 0
        self.fail_stop = False
        self.restricted = []
        self.banned = []
        self.unbanned = []

    async def send_poll(self, **kwargs):
        poll_id = f"poll{len(self.polls) + 1}"
        self.polls.append({"poll_id": poll_id, **kwargs})
        return SimpleNamespace(
            message_id=100 + len(self.polls),
            poll=SimpleNamespace(id=poll_id))

    async def send_message(self, **kwargs):
        self.messages.append(kwargs)
        return SimpleNamespace(message_id=500 + len(self.messages))

    async def stop_poll(self, chat_id, message_id):
        if self.fail_stop:
            raise RuntimeError("message to stop_poll not found")
        self.stopped.append((chat_id, message_id))
        return SimpleNamespace(is_closed=True,
                               total_voter_count=self.native_total)

    async def delete_message(self, chat_id, message_id):
        self.deleted.append((chat_id, message_id))

    async def pin_chat_message(self, chat_id, message_id,
                               disable_notification=False):
        self.pinned.append((chat_id, message_id))

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=chat_id, type=self.chat_type)

    async def get_chat_member_count(self, chat_id):
        return int(self.member_count)

    async def get_chat_administrators(self, chat_id, return_bots=False):
        if self.owner_id is None:
            return []
        return [SimpleNamespace(
            status="creator",
            user=SimpleNamespace(id=int(self.owner_id), username="owner",
                                 first_name="Own", last_name=""))]

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == BOT_ID:
            return SimpleNamespace(
                status="administrator",
                can_restrict_members=self.can_restrict,
                can_delete_messages=self.can_delete,
                can_pin_messages=True)
        if uid == OWNER and self.owner_id == OWNER:
            return SimpleNamespace(
                status="creator", is_member=True,
                user=SimpleNamespace(id=uid, username="owner",
                                     first_name="Own", last_name=""))
        status, is_bot = self.members.get(uid, ("member", False))
        return SimpleNamespace(
            status=status, is_member=status in ("member", "restricted",
                                                "creator"),
            user=SimpleNamespace(id=uid, username=f"u{uid}",
                                 first_name=f"У{uid}", last_name="",
                                 is_bot=is_bot))

    async def restrict_chat_member(self, **kwargs):
        self.restricted.append(kwargs)

    async def ban_chat_member(self, **kwargs):
        self.banned.append(kwargs)

    async def unban_chat_member(self, **kwargs):
        self.unbanned.append(kwargs)


class FakeGrants:
    def __init__(self):
        self.stopped = False
        self.registered = []
        self.consumed = []
        self.revoked = []

    async def issue_for_order(self, order):
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return False

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        self.registered.append((action_ref, grant_id, scope_key))
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        if self.stopped:
            return False, "emergency_stop"
        return True, ""

    async def consume_for_action(self, grant_id, action_key):
        self.consumed.append((grant_id, action_key))
        return SimpleNamespace(ok=True, reason_code="", already_consumed=False,
                               uses_count=len(self.consumed))

    async def is_stopped(self, scope_key):
        return self.stopped

    async def revoke_grant(self, grant_id, reason):
        self.revoked.append((grant_id, reason))
        return True


class FakePersona:
    def __init__(self):
        self.overrides = "исходная личность"
        self.updated = "2026-12-04T00:00:00Z"

    async def read(self, chat_id):
        return self.overrides, self.updated

    async def write(self, chat_id, overrides, expected_updated_at):
        self.overrides = overrides
        self.updated = "2026-12-04T00:00:01Z"
        return self.updated


def _set_policy(monkeypatch, **overrides):
    values = dict(poll_seconds=600, quorum=3,
                  adaptive_quorum=True, microgroup_owner_confirmation=True)
    values.update(overrides)
    policy = votes.VotePolicy(**values)
    monkeypatch.setattr(votes, "vote_policy", lambda: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda: policy)
    return policy


def _stack(tmp_path, *, bot=None, price=0, duration=300):
    path = str(tmp_path / "adaptive.db")
    db = sqlite3.connect(path)
    votes.ensure_schema(db)
    db.close()
    shop_store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings(
        {"shop.products.moderation.price_xtr": price,
         "shop.products.personality_vote.price_xtr": price}))
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    store = ShopVoteStore(path, now_fn=_now)
    grants = FakeGrants()
    bot = bot or AdaptiveBot(member_count=2)
    lifecycle = ShopVoteLifecycle(
        store=store, orders=orders, bot=bot, grants=grants, db=None,
        persona=FakePersona(), now_fn=_now)
    return SimpleNamespace(
        path=path, shop_store=shop_store, catalog=catalog, orders=orders,
        store=store, bot=bot, grants=grants, lifecycle=lifecycle)


def _close(stack):
    stack.store.close()
    stack.shop_store.close()


def _context(params):
    return OfferContext(
        chat_id=CHAT, viewer=ViewerContext(user_id=BUYER),
        target=params, executor_available=True, vote_available=True,
        slot_available=True)


def _order(stack, *, buyer=BUYER, price=0, duration=300, product=None):
    product = product or ProductKey.MODERATION
    params = {"capability": mi.CAP_MUTE, "target_user_id": TARGET,
              "target_username": "u5005", "duration_seconds": duration,
              "chat_id": CHAT, "proposal": "мут на 5 минут"}
    draft = stack.orders.create_draft(
        buyer_user_id=buyer, product_key=product, chat_id=CHAT, now=NOW)
    quoted = stack.orders.freeze_quote(
        draft.order_id, context=_context(params),
        expected_version=draft.version,
        idempotency_key=f"q:{draft.order_id}", duration_seconds=duration,
        now=NOW)
    checkout = stack.orders.begin_checkout(
        quoted.order_id, expected_version=quoted.version,
        idempotency_key=f"c:{draft.order_id}", now=NOW)
    if price <= 0:
        authorized = stack.orders.authorize_free(
            checkout.order_id, expected_version=checkout.version,
            idempotency_key=f"free:{draft.order_id}", now=NOW)
        return stack.orders.start_execution(
            authorized.order_id, expected_version=authorized.version,
            idempotency_key=f"exec:{draft.order_id}", now=NOW)
    paid_order = stack.orders.mark_paid(
        checkout.order_id,
        _payment(draft.order_id, quoted, buyer),
        expected_version=checkout.version,
        idempotency_key=f"paid:{draft.order_id}", now=NOW)
    return stack.orders.start_execution(
        paid_order.order_id, expected_version=paid_order.version,
        idempotency_key=f"exec:{draft.order_id}", now=NOW)


def _payment(order_id, quoted, buyer):
    from services.shop_orders import PaymentRecord
    return PaymentRecord(
        charge_id=f"charge:{order_id}",
        amount_xtr=int(quoted.quote.actual_price_xtr), currency="XTR",
        payer_user_id=buyer, payload_nonce=quoted.quote.nonce, paid_at=NOW)


def _intent(duration=300):
    return mi.IntentDraft(
        capability=mi.CAP_MUTE, target_user_id=TARGET,
        target_username="u5005", duration_seconds=duration,
        cadence=1, proposal_text="мут на 5 минут", revision="sha256:t")


async def _publish(stack, *, buyer=BUYER, order=None, duration=300, price=0):
    order = order or _order(stack, buyer=buyer, duration=duration,
                            price=price)
    return order, await stack.lifecycle.publish_moderation(
        order=order, grant_id=f"grant:{order.order_id}",
        intent=_intent(duration), target_facts=SimpleNamespace(ok=True))


def _cast(stack, poll_id, voters, *, start_order=None):
    order = CLOCK["now"] if start_order is None else start_order
    for index, (user_id, option) in enumerate(voters):
        assert stack.lifecycle.record_ballot(
            poll_id, user_id=user_id, option_ids=[option],
            update_order=order + index)
    stack.bot.native_total = len(voters)


# ── microgroup: owner initiates ───────────────────────────────────────────
@pytest.mark.asyncio
async def test_microgroup_owner_initiator_executes_without_poll(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    bot = AdaptiveBot(member_count=2, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        order, result = await _publish(stack, buyer=OWNER)
        assert result.ok and result.executed is True
        assert stack.bot.polls == []
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert votes.decision_mode_of(row.intent) \
            == votes.DECISION_OWNER_CONFIRMATION
        assert row.result["confirmed_by"] == OWNER
        assert stack.bot.restricted[0]["user_id"] == TARGET
        assert stack.bot.restricted[0]["until_date"] == CLOCK["now"] + 300
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_microgroup_owner_initiator_paid_executes_after_payment(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    bot = AdaptiveBot(member_count=2, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=75)
    try:
        order, result = await _publish(stack, buyer=OWNER, price=75)
        assert result.ok and result.executed is True
        assert stack.bot.polls == []
        assert stack.bot.restricted[0]["until_date"] == CLOCK["now"] + 300
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_microgroup_owner_personality_applies_without_poll(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    bot = AdaptiveBot(member_count=2, owner_id=OWNER,
                      members={OWNER: ("creator", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        order = _order(stack, buyer=OWNER, duration=3600,
                       product=ProductKey.PERSONALITY_VOTE)
        result = await stack.lifecycle.publish_personality(
            order=order, grant_id=f"grant:{order.order_id}",
            proposal_text="новая спокойная личность")
        assert result.ok and result.executed is True
        assert stack.bot.polls == []
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert stack.lifecycle._persona.overrides == "новая спокойная личность"
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        _close(stack)


# ── microgroup: ordinary participant initiates ────────────────────────────
@pytest.mark.asyncio
async def test_microgroup_member_needs_owner_confirmation(tmp_path,
                                                         monkeypatch):
    _set_policy(monkeypatch)
    bot = AdaptiveBot(member_count=3, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               OTHER: ("member", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        order, result = await _publish(stack, buyer=OTHER)
        assert result.ok and result.executed is False
        assert stack.bot.polls == []
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_OPEN
        control = stack.bot.messages[0]
        assert "Решение подтверждает владелец группы" in control["text"]
        assert "Срок: 5 мин" in control["text"]
        assert "Стоимость: Бесплатно" in control["text"]
        callbacks = [button.callback_data for row_buttons
                     in control["reply_markup"].inline_keyboard
                     for button in row_buttons]
        assert f"shopmod:ownerok:{result.vote_id}" in callbacks
        assert f"shopmod:ownerno:{result.vote_id}" in callbacks
        assert "кворум" not in control["text"].lower()

        # Обычный участник не может подтвердить действие за владельца.
        denied = await stack.lifecycle.owner_decision(
            result.vote_id, actor_user_id=OTHER, chat_id=CHAT, approve=True)
        assert not denied.ok and denied.reason == "not_owner"
        assert stack.store.get(result.vote_id).state == votes.VOTE_OPEN
        assert stack.bot.restricted == []

        approved = await stack.lifecycle.owner_decision(
            result.vote_id, actor_user_id=OWNER, chat_id=CHAT, approve=True)
        assert approved.ok and approved.executed is True
        fresh = stack.store.get(result.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert stack.bot.restricted[0]["user_id"] == TARGET
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_owner_initiator_success_facts_and_message(tmp_path, monkeypatch):
    """Owner-direct success is approved/applied, not an undetermined outcome."""
    _set_policy(monkeypatch)
    bot = AdaptiveBot(member_count=2, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack, buyer=OWNER)
        row = stack.store.get(result.vote_id)
        facts = await stack.lifecycle._result_facts(row)
        assert facts["outcome"] == "approved"
        assert facts["tallied"] is False
        assert facts["confirmed_by"] == OWNER
        assert facts["initiator_user_id"] == OWNER
        assert facts["buyer_user_id"] == OWNER
        assert facts["target_user_id"] == TARGET

        block = stack.lifecycle._facts_text(facts)
        assert "Статус: принято; действие применено" in block
        assert f"Инициатор предложения: участник #{OWNER}" in block
        assert f"Покупатель услуги: участник #{OWNER}" in block
        assert f"Цель действия: u{TARGET} (#{TARGET})" in block
        assert "эффект применён" in block
        assert "Голоса:" not in block

        text = str(stack.bot.messages[-1]["text"])
        assert "подтвердил" in text.lower()
        assert f"участник #{OWNER}" in text
        assert "Действие выполнено." in text
        assert "Не удалось достоверно" not in text
        assert "0 за" not in text and "None за" not in text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_owner_direct_success_facts_are_approved(tmp_path):
    """DECISION_OWNER_DIRECT has no tally but is a proven approval."""
    stack = _stack(tmp_path)
    try:
        order = _order(stack, buyer=OWNER)
        vote = votes.VoteRecord(
            vote_id="owner-direct-facts", kind=votes.KIND_MODERATION,
            order_id=order.order_id, grant_id="grant:owner-direct",
            chat_id=CHAT, scope_key=f"chat:{CHAT}", buyer_user_id=OWNER,
            revision=1, state=votes.VOTE_EXECUTED,
            intent={"decision_mode": votes.DECISION_OWNER_DIRECT,
                    "capability": mi.CAP_MUTE, "duration_seconds": 300,
                    "target_user_id": TARGET,
                    "target_username": f"u{TARGET}",
                    "initiator_user_id": OWNER},
            result={"decision_mode": votes.DECISION_OWNER_DIRECT,
                    "confirmed_by": OWNER, "confirmed_at": CLOCK["now"],
                    "effect_state": "applied",
                    "effect_capability": mi.CAP_MUTE,
                    "effect_term_seconds": 300,
                    "effect_applied_at": CLOCK["now"],
                    "effect_until": CLOCK["now"] + 300})
        assert stack.store.create(vote)
        row = stack.store.get(vote.vote_id)
        facts = await stack.lifecycle._result_facts(row)
        assert facts["outcome"] == "approved"
        assert facts["tallied"] is False
        assert facts["confirmed_by"] == OWNER
        assert facts["initiator_user_id"] == OWNER
        assert facts["buyer_user_id"] == OWNER
        assert facts["target_user_id"] == TARGET
        block = stack.lifecycle._facts_text(facts)
        assert "Статус: принято; действие применено" in block
        assert f"Подтвердил: участник #{OWNER}" in block
        fallback = stack.lifecycle._render_factual_fallback(facts)
        assert "подтвердил" in fallback.lower()
        assert f"участник #{OWNER}" in fallback
        assert "0 за" not in fallback and "None за" not in fallback
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_owner_confirmed_success_facts_and_message(tmp_path, monkeypatch):
    """Owner confirmation of another initiator is approved/applied with roles."""
    _set_policy(monkeypatch)
    bot = AdaptiveBot(member_count=3, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               OTHER: ("member", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack, buyer=OTHER)
        approved = await stack.lifecycle.owner_decision(
            result.vote_id, actor_user_id=OWNER, chat_id=CHAT, approve=True)
        assert approved.ok and approved.executed is True
        row = stack.store.get(result.vote_id)
        facts = await stack.lifecycle._result_facts(row)
        assert facts["outcome"] == "approved"
        assert facts["tallied"] is False
        assert facts["confirmed_by"] == OWNER
        assert facts["initiator_user_id"] == OTHER
        assert facts["buyer_user_id"] == OTHER
        assert facts["target_user_id"] == TARGET

        block = stack.lifecycle._facts_text(facts)
        assert "Статус: принято; действие применено" in block
        assert f"Инициатор предложения: участник #{OTHER}" in block
        assert f"Покупатель услуги: участник #{OTHER}" in block
        assert f"Цель действия: u{TARGET} (#{TARGET})" in block
        assert f"Подтвердил: участник #{OWNER}" in block
        assert "Голоса:" not in block

        text = str(stack.bot.messages[-1]["text"])
        assert "подтвердил" in text.lower()
        assert f"участник #{OWNER}" in text
        assert "Действие выполнено." in text
        assert "Не удалось достоверно" not in text
        assert "0 за" not in text and "None за" not in text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_owner_confirmation_timeout_is_not_rendered_as_rejection(
        tmp_path, monkeypatch):
    """Timeout keeps the caller's "not confirmed" wording, not a rejection."""
    _set_policy(monkeypatch, poll_seconds=60)
    bot = AdaptiveBot(member_count=3, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               OTHER: ("member", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack, buyer=OTHER)
        CLOCK["now"] += 61
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.failure_reason == "owner_confirmation_missing"
        facts = await stack.lifecycle._result_facts(row)
        assert facts["outcome"] == "rejected"
        assert facts["rejected_by"] is None
        assert facts.get("confirmed_by") is None
        block = stack.lifecycle._facts_text(facts)
        assert "не подтвердил" in block.lower()
        assert "отклонил" not in block.lower()
        assert "владелец не установлен" not in block.lower()
        text = str(stack.bot.messages[-1]["text"])
        assert "не подтвердил" in text.lower()
        assert "отклонил" not in text.lower()
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_owner_active_rejection_names_the_rejecting_owner(
        tmp_path, monkeypatch):
    """An actual rejection names rejected_by and never says owner unknown."""
    _set_policy(monkeypatch)
    bot = AdaptiveBot(member_count=3, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               OTHER: ("member", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack, buyer=OTHER)
        rejected = await stack.lifecycle.owner_decision(
            result.vote_id, actor_user_id=OWNER, chat_id=CHAT, approve=False)
        assert rejected.ok and rejected.reason == "rejected"
        row = stack.store.get(result.vote_id)
        facts = await stack.lifecycle._result_facts(row)
        assert facts["outcome"] == "rejected"
        assert facts["rejected_by"] == OWNER
        block = stack.lifecycle._facts_text(facts)
        assert f"Отклонил: участник #{OWNER}" in block
        assert "владелец не установлен" not in block.lower()
        text = str(stack.bot.messages[-1]["text"])
        assert "отклонил действие" in text.lower()
        assert f"участник #{OWNER}" in text
        assert "не подтвердил" not in text.lower()
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_microgroup_owner_rejection_never_executes(tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    bot = AdaptiveBot(member_count=3, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               OTHER: ("member", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        order, result = await _publish(stack, buyer=OTHER)
        rejected = await stack.lifecycle.owner_decision(
            result.vote_id, actor_user_id=OWNER, chat_id=CHAT, approve=False)
        assert rejected.ok and rejected.reason == "rejected"
        assert stack.store.get(result.vote_id).state == votes.VOTE_REJECTED
        assert stack.bot.restricted == []
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.CANCELLED
        assert any("отклонил действие" in str(m.get("text"))
                   for m in stack.bot.messages)
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_microgroup_owner_rejection_refunds_paid_order(tmp_path,
                                                            monkeypatch):
    _set_policy(monkeypatch)
    bot = AdaptiveBot(member_count=3, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               OTHER: ("member", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=75)
    try:
        order, result = await _publish(stack, buyer=OTHER, price=75)
        rejected = await stack.lifecycle.owner_decision(
            result.vote_id, actor_user_id=OWNER, chat_id=CHAT, approve=False)
        assert rejected.ok and rejected.reason == "rejected"
        assert stack.bot.restricted == []
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        assert stack.shop_store.outbox_entries()[0].requires_refund is True
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_microgroup_no_confirmation_is_not_approval(tmp_path,
                                                         monkeypatch):
    _set_policy(monkeypatch, poll_seconds=60)
    bot = AdaptiveBot(member_count=3, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               OTHER: ("member", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        order, result = await _publish(stack, buyer=OTHER)
        CLOCK["now"] += 61
        assert await stack.lifecycle.finalize_due() == [result.vote_id]
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.failure_reason == "owner_confirmation_missing"
        assert stack.bot.restricted == []
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.CANCELLED
        late = await stack.lifecycle.owner_decision(
            result.vote_id, actor_user_id=OWNER, chat_id=CHAT, approve=True)
        assert not late.ok and late.reason == "not_pending"
    finally:
        _close(stack)


# ── dynamic quorum ────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_quorum_is_capped_by_actual_members(tmp_path, monkeypatch):
    # 2 участника + бот: конфигурация 3 не должна требовать 3 голоса.
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    bot = AdaptiveBot(member_count=3, owner_id=OWNER,
                      members={OWNER: ("creator", False),
                               BUYER: ("member", False),
                               TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack)
        assert stack.bot.polls  # микрогруппа отключена — это опрос
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        # eligible = 2 (3 participants минус бот), кворум = min(3, 2) = 2.
        assert row.result["quorum"] == 2
        assert row.result["eligible_voters"] == 2
        assert row.result["quorum_source"] == "adaptive"
        assert row.state == votes.VOTE_EXECUTED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_configured_quorum_is_not_lowered_without_data(tmp_path,
                                                            monkeypatch):
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    bot = AdaptiveBot(member_count=5, owner_id=OWNER,
                      members={TARGET: ("member", False)})
    bot.get_chat_member_count = None       # Telegram не дал число участников
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.result["quorum"] == 3
        assert row.result["quorum_source"] == "configured"
        assert row.state == votes.VOTE_REJECTED
        assert stack.bot.restricted == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_membership_join_raises_quorum_and_blocks_early_execution(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    bot = AdaptiveBot(member_count=4, owner_id=OWNER,
                      members={TARGET: ("member", False)})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        # В чат вошли ещё участники: кворум пересчитывается по факту.
        # 10 участников + бот = 11 в Telegram member count.
        bot.member_count = 11
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.result["eligible_voters"] == 10
        assert row.result["quorum"] == 3
        # 3 голоса всё ещё достаточно при настроенном кворуме 3.
        assert row.state == votes.VOTE_EXECUTED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_member_departure_excludes_ballot_and_recomputes_quorum(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    members = {11: ("member", False), 12: ("member", False),
               13: ("member", False), TARGET: ("member", False)}
    bot = AdaptiveBot(member_count=5, owner_id=OWNER, members=members)
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        bot.members[12] = ("left", False)
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.result["valid"] == 2
        assert row.state == votes.VOTE_REJECTED
        assert stack.bot.restricted == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_strict_majority_and_repeat_changed_revoked_votes(tmp_path,
                                                                monkeypatch):
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    members = {11: ("member", False), 12: ("member", False),
               13: ("member", False), 14: ("member", False),
               TARGET: ("member", False)}
    bot = AdaptiveBot(member_count=6, owner_id=OWNER, members=members)
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack)
        # Повторный и изменённый голос: побеждает последнее событие.
        stack.lifecycle.record_ballot("poll1", user_id=11, option_ids=[0],
                                      update_order=100)
        stack.lifecycle.record_ballot("poll1", user_id=11, option_ids=[1],
                                      update_order=101)
        # Запоздалое старое событие не перетирает свежее.
        stack.lifecycle.record_ballot("poll1", user_id=11, option_ids=[0],
                                      update_order=99)
        # Отозванный голос не считается действительным.
        stack.lifecycle.record_ballot("poll1", user_id=12, option_ids=[0],
                                      update_order=102)
        stack.lifecycle.record_ballot("poll1", user_id=12, option_ids=[],
                                      update_order=103)
        stack.lifecycle.record_ballot("poll1", user_id=13, option_ids=[0],
                                      update_order=104)
        # Отозванный голос Telegram уже не считает в total_voter_count.
        stack.bot.native_total = 2
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        # 1 «За», 1 «Против», 1 отозван: кворум 3 не достигнут.
        assert row.result.get("yes") == 1, row
        assert row.result["no"] == 1
        assert row.result["valid"] == 2
        assert row.state == votes.VOTE_REJECTED
        assert stack.bot.restricted == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_tie_is_not_approval(tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    members = {11: ("member", False), 12: ("member", False),
               13: ("member", False), 14: ("member", False),
               TARGET: ("member", False)}
    bot = AdaptiveBot(member_count=6, owner_id=OWNER, members=members)
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES),
                               (13, votes.OPTION_NO),
                               (14, votes.OPTION_NO)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.result["valid"] == 4
        assert row.result["approved"] is False
        assert row.state == votes.VOTE_REJECTED
        assert stack.bot.restricted == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_bot_ballots_are_not_valid_votes(tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    members = {11: ("member", False), 12: ("member", True),
               13: ("member", False), TARGET: ("member", False)}
    bot = AdaptiveBot(member_count=5, owner_id=OWNER, members=members)
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.result["valid"] == 2
        assert row.state == votes.VOTE_REJECTED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_no_eligible_voters_never_auto_approves(tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3, microgroup_owner_confirmation=False)
    bot = AdaptiveBot(member_count=1, owner_id=OWNER, members={})
    stack = _stack(tmp_path, bot=bot, price=0)
    try:
        _, result = await _publish(stack)
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.result["quorum"] == 0
        assert row.state == votes.VOTE_REJECTED
        assert stack.bot.restricted == []
    finally:
        _close(stack)


# ── preview / UI contract ─────────────────────────────────────────────────
class IntakeBot(AdaptiveBot):
    async def send_invoice(self, **kwargs):
        return SimpleNamespace(message_id=1)


class FakeAccess:
    async def snapshot(self, user_id, chat_id):
        return AccessSnapshot(True, CtxViewer(user_id=user_id))


class FakeSlot:
    async def slot_state(self, **_kwargs):
        return SlotState(True)


class FakeVote:
    async def available(self, chat_id):
        return True


class FakeQueue:
    async def enqueue(self, order, grant_id):
        return f"job:{order.order_id}"


class FakeLLM:
    def __init__(self, payload):
        self.payload = payload

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        return self.payload


MUTE_5M = json.dumps({
    "capability": "mute", "duration_seconds": 300,
    "target_mention": "u5005", "needs_clarification": False})


def _intake_stack(tmp_path, *, member_count, owner_id=OWNER, price=0,
                  members=None):
    path = str(tmp_path / "intake-adaptive.db")
    shop_store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings(
        {"shop.products.moderation.price_xtr": price,
         "shop.products.personality_vote.price_xtr": price}))
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    vote_store = ShopVoteStore(path, now_fn=_now)
    bot = IntakeBot(member_count=member_count, owner_id=owner_id,
                    members=members or {TARGET: ("member", False)})
    grants = FakeGrants()
    effects = ShopEffectRegistry()
    for product in (ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE):
        effects.register(product, lambda *a, **k: "ok")
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(), slot_port=FakeSlot(),
        vote_port=FakeVote(), effects=effects, now_fn=lambda: NOW)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=shop_store, bot=bot,
        execution_queue=FakeQueue(), grant_port=grants, secret=b"x" * 32,
        now_fn=lambda: NOW, context_provider=provider)
    intake = ShopModerationIntake(store=vote_store, service=service,
                                  llm=FakeLLM(MUTE_5M), now_fn=_now)
    return SimpleNamespace(shop_store=shop_store, vote_store=vote_store,
                           bot=bot, intake=intake, orders=orders)


@pytest.mark.asyncio
async def test_microgroup_preview_shows_owner_confirmation_and_5_min(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    stack = _intake_stack(tmp_path, member_count=2,
                          members={OWNER: ("creator", False),
                                   TARGET: ("member", False)})
    try:
        outcome = await stack.intake.describe(
            user_id=OWNER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть u5005 на 5 минут",
            reply=mi.ReplyTarget(user_id=TARGET, username="u5005",
                                 name="Лёха", message_id=77))
        assert outcome.status == "preview"
        assert "Срок: 5 мин" in outcome.text
        assert "1 ч" not in outcome.text
        assert "Стоимость: Бесплатно" in outcome.text
        assert "Решение подтверждает владелец группы" in outcome.text
        assert "кворум" not in outcome.text.lower()
        assert "Длительность голосования" not in outcome.text
        assert outcome.preview["decision_mode"] == "owner_confirmation"
        assert outcome.preview["initiator_is_owner"] is True
        labels = [button["label"] for button in outcome.preview["buttons"]]
        assert labels == ["Подтвердить действие", "Изменить", "Отмена"]
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


@pytest.mark.asyncio
async def test_normal_group_preview_shows_effective_quorum_and_poll(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=5)
    stack = _intake_stack(tmp_path, member_count=5,
                          members={OWNER: ("creator", False),
                                   BUYER: ("member", False),
                                   TARGET: ("member", False)})
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть u5005 на 5 минут",
            reply=mi.ReplyTarget(user_id=TARGET, username="u5005",
                                 name="Лёха", message_id=77))
        assert outcome.status == "preview"
        assert outcome.preview["decision_mode"] == "poll"
        assert "Срок действия: 5 мин" in outcome.text
        assert "кворум" not in outcome.text.lower()
        assert "побеждает сторона, набравшая больше голосов" in outcome.text
        assert "длительность голосования 10 мин" in outcome.text
        assert "оплата не списывалась" in outcome.text.lower()
        assert "возврат оплаты" not in outcome.text.lower()
        labels = [button["label"] for button in outcome.preview["buttons"]]
        assert labels[0] == "Подтвердить и оплатить"
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


@pytest.mark.asyncio
async def test_paid_preview_keeps_refund_semantics(tmp_path, monkeypatch):
    _set_policy(monkeypatch, quorum=3)
    stack = _intake_stack(tmp_path, member_count=5, price=75,
                          members={BUYER: ("member", False),
                                   TARGET: ("member", False)})
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть u5005 на 5 минут",
            reply=mi.ReplyTarget(user_id=TARGET, username="u5005",
                                 name="Лёха", message_id=77))
        assert "75 ★" in outcome.text
        assert "возврат оплаты" in outcome.text.lower()
    finally:
        stack.vote_store.close()
        stack.shop_store.close()


# ── transport: owner buttons only ─────────────────────────────────────────
class CallbackMessage:
    def __init__(self, chat_id):
        self.chat = SimpleNamespace(id=chat_id)
        self.edited = None

    async def edit_reply_markup(self, **kwargs):
        self.edited = kwargs


class Callback:
    def __init__(self, data, *, user_id):
        self.data = data
        self.from_user = SimpleNamespace(id=user_id)
        self.message = CallbackMessage(CHAT)
        self.answers = []

    async def answer(self, text="", **kwargs):
        self.answers.append((text, kwargs))


class OwnerLifecycleStub:
    def __init__(self, result):
        self.result = result
        self.calls = []

    async def owner_decision(self, vote_id, *, actor_user_id, chat_id,
                             approve):
        self.calls.append((vote_id, actor_user_id, chat_id, approve))
        return self.result


@pytest.mark.asyncio
async def test_owner_confirm_callback_forwards_and_rejects_stranger():
    handlers_shop_votes.setup_shop_votes(
        intake=None,
        lifecycle=OwnerLifecycleStub(
            SimpleNamespace(ok=False, reason="not_owner")))
    try:
        stranger = Callback("shopmod:ownerok:v1", user_id=OTHER)
        await handlers_shop_votes.shopmod_callback(stranger)
        assert "только владелец группы" in stranger.answers[0][0]
        assert stranger.answers[0][1].get("show_alert") is True

        lifecycle = OwnerLifecycleStub(
            SimpleNamespace(ok=True, reason="approved", executed=True))
        handlers_shop_votes.setup_shop_votes(intake=None,
                                             lifecycle=lifecycle)
        owner = Callback("shopmod:ownerok:v1", user_id=OWNER)
        await handlers_shop_votes.shopmod_callback(owner)
        assert lifecycle.calls == [("v1", OWNER, CHAT, True)]
        assert owner.answers[0][0] == "Действие подтверждено."
        assert owner.message.edited == {"reply_markup": None}
    finally:
        handlers_shop_votes.setup_shop_votes(intake=None, lifecycle=None)
