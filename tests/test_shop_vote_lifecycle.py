"""EPIC-LIVING-PERSONALITY §7.4/§8.1 — durable native vote lifecycle.

Реальные SQLite-заказы/ledger, fake Telegram и grants: проверяем публикацию,
голоса, кворум/большинство, исполнение только после положительного результата,
возвраты/отсутствие возврата, отмену покупателем, аварийную остановку,
restart-replay и срок роли личности.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services import shop_moderation_intent as mi
from services import shop_votes as votes
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_orders import (
    FinancialState,
    OrderService,
    OrderStatus,
    PaymentRecord,
)
from services.shop_store import SQLiteShopStore
from services.shop_vote_lifecycle import (
    PersonaConflict,
    ShopVoteLifecycle,
    ShopVoteLifecycleWorker,
)
from services.shop_votes import ShopVoteStore

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
CLOCK = {"now": 1_800_000_000}
CHAT = -1005778012842
BUYER = 7001
TARGET = 5005
BOT_ID = 42
PRICE = 75


def _now() -> int:
    return CLOCK["now"]


class FakeVoteBot:
    id = BOT_ID

    def __init__(self, *, chat_type="supergroup", can_restrict=True,
                 can_delete=True):
        self.chat_type = chat_type
        self.can_restrict = can_restrict
        self.can_delete = can_delete
        self.polls = []
        self.messages = []
        self.deleted = []
        self.stopped = []
        self.pinned = []
        self.members = {TARGET: "member", BUYER: "member"}
        self.native_total = 0
        self.fail_stop = False
        self.fail_delete = False
        self.fail_pin = False
        self.fail_send = False
        self.restricted = []
        self.banned = []
        self.unbanned = []
        self.member_permissions: dict[int, dict[str, bool]] = {}
        self.member_until: dict[int, int] = {}

    async def send_poll(self, **kwargs):
        poll_id = f"poll{len(self.polls) + 1}"
        self.polls.append({"poll_id": poll_id, **kwargs})
        return SimpleNamespace(
            message_id=100 + len(self.polls),
            poll=SimpleNamespace(id=poll_id))

    async def send_message(self, **kwargs):
        if self.fail_send:
            raise RuntimeError("telegram send failed")
        self.messages.append(kwargs)
        return SimpleNamespace(message_id=500 + len(self.messages))

    async def stop_poll(self, chat_id, message_id):
        if self.fail_stop:
            raise RuntimeError("message to stop_poll not found")
        self.stopped.append((chat_id, message_id))
        return SimpleNamespace(is_closed=True,
                               total_voter_count=self.native_total)

    async def delete_message(self, chat_id, message_id):
        if self.fail_delete:
            raise RuntimeError("message can't be deleted")
        self.deleted.append((chat_id, message_id))

    async def pin_chat_message(self, chat_id, message_id,
                               disable_notification=False):
        if self.fail_pin:
            raise RuntimeError("not enough rights to pin a message")
        self.pinned.append((chat_id, message_id))

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=chat_id, type=self.chat_type)

    async def get_chat_member_count(self, chat_id):
        # A normal chat fact for the deterministic microgroup check.
        return 5

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == BOT_ID:
            return SimpleNamespace(
                status="administrator",
                can_restrict_members=self.can_restrict,
                can_delete_messages=self.can_delete)
        status = self.members.get(uid, "member")
        permissions = dict(self.member_permissions.get(uid) or {})
        return SimpleNamespace(
            status=status, is_member=status in ("member", "restricted"),
            until_date=int(self.member_until.get(uid, 0) or 0),
            user=SimpleNamespace(id=uid, username=f"u{uid}",
                                 first_name=f"У{uid}", last_name=""),
            **permissions)

    async def restrict_chat_member(self, **kwargs):
        self.restricted.append(kwargs)
        uid = int(kwargs["user_id"])
        raw = kwargs.get("permissions")
        permissions = {}
        for name in (
                "can_send_messages", "can_send_audios", "can_send_documents",
                "can_send_photos", "can_send_videos", "can_send_video_notes",
                "can_send_voice_notes", "can_send_polls",
                "can_send_other_messages", "can_add_web_page_previews"):
            value = getattr(raw, name, None) if raw is not None else None
            if value is not None:
                permissions[name] = bool(value)
        self.member_permissions[uid] = permissions
        self.member_until[uid] = int(kwargs.get("until_date", 0) or 0)
        if self.members.get(uid) in ("member", "restricted"):
            self.members[uid] = "restricted"

    async def ban_chat_member(self, **kwargs):
        self.banned.append(kwargs)
        uid = int(kwargs["user_id"])
        if self.members.get(uid) in ("member", "restricted"):
            self.members[uid] = "kicked"
            self.member_until[uid] = int(kwargs.get("until_date", 0) or 0)

    async def unban_chat_member(self, **kwargs):
        self.unbanned.append(kwargs)
        uid = int(kwargs["user_id"])
        if self.members.get(uid) in ("kicked", "banned"):
            self.members[uid] = "left"


class FakeGrants:
    def __init__(self):
        self.stopped = False
        self.gate = True
        self.consume = True
        self.registered = []
        self.consumed = []
        self.revoked = []

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        self.registered.append((action_ref, grant_id, scope_key))
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        if self.stopped:
            return False, "emergency_stop"
        return (self.gate, "" if self.gate else "grant_revoked")

    async def consume_for_action(self, grant_id, action_key):
        if not self.consume:
            return SimpleNamespace(ok=False, reason_code="grant_consumed")
        self.consumed.append((grant_id, action_key))
        return SimpleNamespace(ok=True, reason_code="")

    async def is_stopped(self, scope_key):
        return self.stopped

    async def revoke_grant(self, grant_id, reason):
        self.revoked.append((grant_id, reason))
        return True


class FakePersona:
    def __init__(self):
        self.overrides = "исходная личность"
        self.updated = "2026-12-04T00:00:00Z"
        self.conflict = False
        self.writes = []

    async def read(self, chat_id):
        return self.overrides, self.updated

    async def write(self, chat_id, overrides, expected_updated_at):
        if self.conflict:
            raise PersonaConflict()
        self.writes.append((chat_id, overrides, expected_updated_at))
        self.overrides = overrides
        self.updated = f"2026-12-04T00:00:{len(self.writes):02d}Z"
        return self.updated


def _stack(tmp_path, *, price=PRICE, persona=None, writer=None):
    path = str(tmp_path / "vote.db")
    db = sqlite3.connect(path)
    votes.ensure_schema(db)
    db.close()
    shop_store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings(
        {"shop.products.moderation.price_xtr": price,
         "shop.products.personality_vote.price_xtr": price}))
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    vote_store = ShopVoteStore(path, now_fn=_now)
    bot = FakeVoteBot()
    grants = FakeGrants()
    persona = persona or FakePersona()
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=orders, bot=bot, grants=grants, db=None,
        persona=persona, writer=writer, now_fn=_now)
    return SimpleNamespace(
        path=path, shop_store=shop_store, catalog=catalog, orders=orders,
        store=vote_store, bot=bot, grants=grants, persona=persona,
        lifecycle=lifecycle)


def _close(stack):
    stack.store.close()
    stack.shop_store.close()


def _context(params):
    return OfferContext(
        chat_id=CHAT, viewer=ViewerContext(user_id=BUYER),
        target=params, executor_available=True, vote_available=True,
        slot_available=True)


def make_order(stack, *, product=ProductKey.MODERATION, paid=True,
               params=None, duration=86400):
    if params is None:
        params = {"capability": mi.CAP_MUTE, "target_user_id": TARGET,
                  "duration_seconds": duration, "chat_id": CHAT,
                  "proposal": "заткнуть на день"}
    draft = stack.orders.create_draft(
        buyer_user_id=BUYER, product_key=product, chat_id=CHAT, now=NOW)
    quoted = stack.orders.freeze_quote(
        draft.order_id, context=_context(params),
        expected_version=draft.version,
        idempotency_key=f"q:{draft.order_id}", duration_seconds=duration,
        now=NOW)
    checkout = stack.orders.begin_checkout(
        quoted.order_id, expected_version=quoted.version,
        idempotency_key=f"c:{draft.order_id}", now=NOW)
    if not paid:
        authorized = stack.orders.authorize_free(
            checkout.order_id, expected_version=checkout.version,
            idempotency_key=f"free:{draft.order_id}", now=NOW)
        return stack.orders.start_execution(
            authorized.order_id, expected_version=authorized.version,
            idempotency_key=f"exec:{draft.order_id}", now=NOW)
    paid_order = stack.orders.mark_paid(
        checkout.order_id,
        PaymentRecord(charge_id=f"charge:{draft.order_id}",
                      amount_xtr=int(quoted.quote.actual_price_xtr),
                      currency="XTR", payer_user_id=BUYER,
                      payload_nonce=quoted.quote.nonce, paid_at=NOW),
        expected_version=checkout.version,
        idempotency_key=f"paid:{draft.order_id}", now=NOW)
    return stack.orders.start_execution(
        paid_order.order_id, expected_version=paid_order.version,
        idempotency_key=f"exec:{draft.order_id}", now=NOW)


def _intent(capability=mi.CAP_MUTE, duration=86400, user_id=TARGET,
            message_id=None):
    return mi.IntentDraft(
        capability=capability, target_user_id=user_id,
        target_username=f"u{user_id}" if user_id else "",
        target_message_id=message_id, duration_seconds=duration,
        cadence=1, proposal_text="заткнуть на день", revision="sha256:test")


async def _publish(stack, *, product=ProductKey.MODERATION, paid=True,
                   intent=None, duration=86400, policy_document=None):
    order = make_order(stack, product=product, paid=paid, duration=duration)
    if product is ProductKey.MODERATION:
        result = await stack.lifecycle.publish_moderation(
            order=order, grant_id=f"grant:{order.order_id}",
            intent=intent or _intent(duration=duration),
            target_facts=SimpleNamespace(ok=True),
            policy_document=policy_document)
    else:
        result = await stack.lifecycle.publish_personality(
            order=order, grant_id=f"grant:{order.order_id}",
            proposal_text="новая спокойная личность",
            policy_document=policy_document)
    return order, result


def _cast(stack, poll_id, voters):
    for user_id, option in voters:
        assert stack.lifecycle.record_ballot(
            poll_id, user_id=user_id, option_ids=[option],
            update_order=CLOCK["now"])
    stack.bot.native_total = len(voters)


# ── publication ───────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_publish_creates_native_open_poll_and_control_message(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        assert result.ok and result.ref.startswith("vote:")
        poll = stack.bot.polls[0]
        assert poll["is_anonymous"] is False
        assert poll["options"] == ["За", "Против"]
        assert poll["allows_multiple_answers"] is False
        assert poll["open_period"] == 600
        assert "u5005" in poll["question"]
        assert "@u5005" not in poll["question"]
        assert "1 день" in poll["question"]
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_OPEN
        assert row.poll_id == poll["poll_id"]
        assert row.closes_at == CLOCK["now"] + 600
        control = stack.bot.messages[0]
        assert "кворум" not in control["text"].lower()
        assert "больше" in control["text"].lower()
        assert control["reply_markup"] is not None
        assert order.status is OrderStatus.EXECUTING
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_positive_vote_marks_delivered_only_after_action(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        # Публикация опроса — не доставка: заказ остаётся executing.
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.EXECUTING
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status is OrderStatus.DELIVERED
        assert fresh.execution_ref.startswith("mute:")
        assert stack.bot.restricted
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_publish_replay_and_duplicate_prevention(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, first = await _publish(stack)
        again = await stack.lifecycle.publish_moderation(
            order=order, grant_id="grant:x", intent=_intent(),
            target_facts=SimpleNamespace(ok=True))
        assert again.ok and again.duplicate
        assert again.vote_id == first.vote_id
        assert len(stack.bot.polls) == 1
        # Запись в publishing без подтверждения — второй send запрещён.
        stuck = stack.store.get(first.vote_id)
        stack.store.transition(stuck.vote_id,
                               expected=(votes.VOTE_OPEN,),
                               state=votes.VOTE_PUBLISHING)
        unknown = await stack.lifecycle.publish_moderation(
            order=order, grant_id="grant:x", intent=_intent(),
            target_facts=SimpleNamespace(ok=True))
        assert not unknown.ok and unknown.reason == "delivery_unknown"
        assert len(stack.bot.polls) == 1
    finally:
        _close(stack)


# ── positive result executes the approved capability ──────────────────────
@pytest.mark.asyncio
async def test_positive_vote_executes_mute_and_cleans_poll(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        assert await stack.lifecycle.finalize_due() == [result.vote_id]
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert stack.bot.restricted[0]["user_id"] == TARGET
        assert stack.bot.restricted[0]["until_date"] == CLOCK["now"] + 86400
        assert stack.bot.stopped == [(CHAT, 101)]
        assert (CHAT, 101) in stack.bot.deleted
        assert (CHAT, 501) in stack.bot.deleted
        assert stack.grants.consumed[0][1].endswith(":execute")
        # Санкция не превращается в бан/кик.
        assert stack.bot.banned == []
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_legacy_30s_mute_fails_closed_instead_of_permanent(tmp_path):
    """A frozen 30 s intent must never reach Telegram as a timed restriction.

    Telegram turns ``until_date`` less than 30 s away into a permanent one.
    The catalog minimum is 60 s, but a legacy/frozen 30 s intent can still
    exist; execution fails closed and refunds instead of banning forever.
    """
    stack = _stack(tmp_path)
    try:
        # The quote itself is valid (60 s); only the frozen intent is legacy.
        order, result = await _publish(
            stack, duration=60, intent=_intent(duration=30))
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "duration_too_short"
        assert stack.bot.restricted == []
        assert stack.shop_store.outbox_entries()[0].requires_refund is True
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_sixty_second_minimum_executes_with_full_term(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(
            stack, duration=60, intent=_intent(duration=60))
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        assert stack.store.get(result.vote_id).state == votes.VOTE_EXECUTED
        assert stack.bot.restricted[0]["until_date"] == CLOCK["now"] + 60
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_until_date_is_computed_after_verification_latency(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(
            stack, duration=60, intent=_intent(duration=60))
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        original = stack.bot.get_chat_member
        advanced = {"done": False}

        async def delayed_get_member(chat_id, user_id):
            # Delay only the *target* re-check inside _apply_moderation, i.e.
            # after finalization has captured its start time.
            if int(user_id) == TARGET and not advanced["done"]:
                advanced["done"] = True
                CLOCK["now"] += 45      # verification/network latency
            return await original(chat_id, user_id)

        stack.bot.get_chat_member = delayed_get_member
        await stack.lifecycle.finalize_due()
        assert stack.store.get(result.vote_id).state == votes.VOTE_EXECUTED
        # The term must be anchored to the send moment, not the earlier
        # finalization start; otherwise only 15 s would remain at the call.
        assert stack.bot.restricted[0]["until_date"] == CLOCK["now"] + 60
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_negative_vote_refunds_paid_moderation_and_never_executes(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_NO),
                               (13, votes.OPTION_NO)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert stack.bot.restricted == []
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        outbox = stack.shop_store.outbox_entries()
        assert len(outbox) == 1 and outbox[0].requires_refund is True
        assert outbox[0].amount_xtr == PRICE
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_yes_majority_approves_and_free_order_is_delivered(tmp_path):
    stack = _stack(tmp_path, price=0)
    try:
        order, result = await _publish(stack, paid=False)
        assert order.payment is None
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["yes"] == 2 and row.result["no"] == 0
        assert stack.bot.restricted
        assert stack.shop_store.outbox_entries() == []
        assert stack.shop_store.get(order.order_id).status is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unknown_result_never_executes_late_sanction(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        stack.bot.native_total = 5          # пропущенные poll_answer
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.failure_reason == "incomplete_ballots"
        assert stack.bot.restricted == []
        assert stack.shop_store.outbox_entries()[0].requires_refund is True
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_result_and_execution_are_announced_after_vote(tmp_path):
    stack = _stack(tmp_path)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        assert any("Действие выполнено" in str(m.get("text"))
                   for m in stack.bot.messages)
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_rejection_announcement_states_outcome_and_refund(tmp_path):
    stack = _stack(tmp_path)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_NO),
                               (13, votes.OPTION_NO)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        texts = [str(m.get("text")) for m in stack.bot.messages]
        assert any("Голосование не прошло" in text
                   and "Оплата возвращается" in text for text in texts)
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_closed_update_snapshot_survives_failed_stop_poll(tmp_path):
    """open_period закрывает опрос сам: closed update — достоверный итог."""
    stack = _stack(tmp_path)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        stack.bot.fail_stop = True
        assert stack.lifecycle.record_poll_closed("poll1", native_total=3)
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert stack.bot.restricted[0]["user_id"] == TARGET
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_poll_unavailable_before_self_close_is_honest_rejection(tmp_path):
    """stopPoll failing before ``closes_at`` leaves the poll state unknown.

    There is no self-close guarantee yet (for example the poll message was
    deleted), so no tally is invented and the announcement never claims
    "0 за, 0 против" while real ballots exist.
    """
    stack = _stack(tmp_path)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        stack.bot.fail_stop = True
        assert await stack.lifecycle.finalize_vote(result.vote_id) is True
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.failure_reason == "poll_unavailable"
        assert stack.bot.restricted == []
        texts = [str(m.get("text") or "") for m in stack.bot.messages]
        assert not any("0 за" in text for text in texts), texts
        assert any("Не удалось достоверно определить итог" in text
                   for text in texts), texts
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_self_closed_poll_finalizes_recorded_ballots(tmp_path):
    """A poll closed by its own timer is tallied, not rejected (VOTE-SELFCLOSE-01).

    ``open_period`` closes the poll at ``closes_at``; ``stopPoll`` then raises
    and no closed update exists. The three recorded yes ballots are the
    authoritative result and the sanctioned action executes once.
    """
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        stack.bot.fail_stop = True
        CLOCK["now"] += 601
        assert await stack.lifecycle.finalize_due() == [result.vote_id]
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["yes"] == 3 and row.result["no"] == 0
        assert row.result["stopped"] is False
        assert stack.bot.restricted[0]["user_id"] == TARGET
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_self_closed_poll_reports_real_tally_without_quorum(tmp_path):
    """The live shape: one recorded yes is a real 1/0 (never 0/0)."""
    stack = _stack(tmp_path, price=0)
    try:
        order, result = await _publish(stack, paid=False)
        _cast(stack, "poll1", [(11, votes.OPTION_YES)])
        stack.bot.fail_stop = True
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.result["yes"] == 1 and row.result["no"] == 0
        assert row.result["approved"] is True
        assert stack.bot.restricted
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_membership_unverifiable_blocks_execution(tmp_path):
    stack = _stack(tmp_path)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        original = stack.bot.get_chat_member

        async def flaky(chat_id, user_id):
            if int(user_id) == 12:
                raise RuntimeError("telegram unavailable")
            return await original(chat_id, user_id)

        stack.bot.get_chat_member = flaky
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.failure_reason == "membership_unverified"
        assert stack.bot.restricted == []
    finally:
        _close(stack)


# ── authorization / stop / cancel ─────────────────────────────────────────
@pytest.mark.asyncio
async def test_emergency_stop_blocks_execution_and_refunds(tmp_path):
    stack = _stack(tmp_path)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        stack.grants.gate = False
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason.startswith("gate:")
        assert stack.bot.restricted == []
        assert stack.shop_store.outbox_entries()[0].requires_refund is True
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_revoked_grant_blocks_execution(tmp_path):
    stack = _stack(tmp_path)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        stack.grants.consume = False
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason.startswith("grant:")
        assert stack.bot.restricted == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_buyer_cancel_refunds_and_others_cannot_cancel(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        stranger = await stack.lifecycle.cancel(
            result.vote_id, actor_user_id=9999)
        assert not stranger.ok and stranger.reason == "not_owner"
        assert stack.store.get(result.vote_id).state == votes.VOTE_OPEN
        buyer = await stack.lifecycle.cancel(result.vote_id,
                                             actor_user_id=BUYER)
        assert buyer.ok and buyer.refunded
        assert stack.store.get(result.vote_id).state == votes.VOTE_CANCELLED
        assert (CHAT, 101) in stack.bot.deleted
        assert stack.grants.revoked[0][0].startswith("grant:")
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.financial_state is FinancialState.REFUND_PENDING
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_emergency_stop_deactivates_open_proposal_as_attention(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        stack.grants.stopped = True
        cancelled = await stack.lifecycle.cancel_stopped()
        assert cancelled == [result.vote_id]
        assert stack.store.get(result.vote_id).state == votes.VOTE_CANCELLED
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.financial_state is FinancialState.REFUND_ATTENTION
        assert stack.shop_store.outbox_entries() == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_restart_replays_durable_state_without_second_poll(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        # Новый инстанс на тех же durable-строках (рестарт процесса).
        restarted = ShopVoteLifecycle(
            store=stack.store, orders=stack.orders, bot=stack.bot,
            grants=stack.grants, db=None, persona=stack.persona,
            now_fn=_now)
        replay = await restarted.publish_moderation(
            order=order, grant_id="grant:x", intent=_intent(),
            target_facts=SimpleNamespace(ok=True))
        assert replay.ok and replay.duplicate
        assert len(stack.bot.polls) == 1
        CLOCK["now"] += 601
        assert await restarted.finalize_due() == [result.vote_id]
        assert stack.bot.restricted[0]["user_id"] == TARGET
    finally:
        _close(stack)


# ── personality vote ──────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_personality_vote_applies_and_restores_baseline(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack, product=ProductKey.PERSONALITY_VOTE)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert stack.persona.overrides == "новая спокойная личность"
        assert row.role_until == CLOCK["now"] + 86400
        # Истечение роли возвращает исходную личность.
        CLOCK["now"] += 86401
        assert await stack.lifecycle.expire_roles() == [result.vote_id]
        assert stack.persona.overrides == "исходная личность"
        assert stack.store.get(result.vote_id).state == votes.VOTE_EXPIRED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_personality_loss_does_not_refund_but_publication_failure_does(
        tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack, product=ProductKey.PERSONALITY_VOTE)
        _cast(stack, "poll1", [(11, votes.OPTION_NO), (12, votes.OPTION_NO),
                               (13, votes.OPTION_NO)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        assert stack.store.get(result.vote_id).state == votes.VOTE_REJECTED
        assert stack.shop_store.outbox_entries() == []
        assert stack.shop_store.get(order.order_id).financial_state \
            is not FinancialState.REFUND_PENDING
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_personality_admin_change_is_not_overwritten_on_expiry(tmp_path):
    stack = _stack(tmp_path)
    try:
        _, result = await _publish(stack, product=ProductKey.PERSONALITY_VOTE)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        stack.persona.conflict = True     # админ изменил личность вручную
        CLOCK["now"] += 86401
        assert await stack.lifecycle.expire_roles() == [result.vote_id]
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXPIRED
        assert row.failure_reason == "role_restore_conflict"
        assert stack.persona.overrides == "новая спокойная личность"
    finally:
        _close(stack)


# ── worker ────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_worker_tick_finalizes_and_expires_without_background_loop(
        tmp_path):
    stack = _stack(tmp_path)
    try:
        _, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        CLOCK["now"] += 601
        worker = ShopVoteLifecycleWorker(stack.lifecycle, interval_seconds=0.2,
                                         now_fn=_now)
        report = await worker.tick()
        assert report["finalized"] == [result.vote_id]
        assert stack.store.get(result.vote_id).state == votes.VOTE_EXECUTED
    finally:
        _close(stack)


# ── restart recovery (B2) ─────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_recovery_finishes_finalizing_after_restart(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        # Crash после CAS open->finalizing, до stop/tally.
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_FINALIZING)
        CLOCK["now"] += 120
        report = await stack.lifecycle.recover_stale()
        assert result.vote_id in report["finalizing"]
        assert stack.store.get(result.vote_id).state == votes.VOTE_EXECUTED
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert stack.bot.restricted
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_recovery_retries_approved_execution_after_restart(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES), (12, votes.OPTION_YES),
                               (13, votes.OPTION_YES)])
        # Crash после tally approval, до исполнения.
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_APPROVED,
            result={"yes": 3, "no": 0, "approved": True})
        CLOCK["now"] += 120
        report = await stack.lifecycle.recover_stale()
        assert result.vote_id in report["approved"]
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED, row.failure_reason
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert stack.bot.restricted
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_recovery_expires_approved_window_and_refunds(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_APPROVED, result={"yes": 3})
        CLOCK["now"] += 901          # больше объявленного окна исполнения
        report = await stack.lifecycle.recover_stale()
        assert result.vote_id in report["approved"]
        assert stack.store.get(result.vote_id).state == votes.VOTE_FAILED
        assert stack.store.get(result.vote_id).failure_reason \
            == "execution_window_expired"
        assert stack.bot.restricted == []
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_recovery_unknown_executing_is_attention_not_blind_retry(
        tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_EXECUTING, result={"yes": 3})
        CLOCK["now"] += 120
        report = await stack.lifecycle.recover_stale()
        assert result.vote_id in report["executing"]
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "outcome_unknown"
        assert stack.bot.restricted == []      # без слепого повтора
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_ATTENTION
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_recovery_personality_executing_proved_applied(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack,
                                       product=ProductKey.PERSONALITY_VOTE)
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_EXECUTING, result={"yes": 3})
        stack.persona.overrides = "новая спокойная личность"
        CLOCK["now"] += 120
        report = await stack.lifecycle.recover_stale()
        assert result.vote_id in report["executing"]
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert row.role_until is not None
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_recovery_reconciles_terminal_vote_left_executing(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        # Crash после терминального перехода, до подтверждения delivery.
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_EXECUTED, execution_ref="mute:5005:1")
        report = await stack.lifecycle.recover_stale()
        assert result.vote_id in report["settled"]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_pending_guard_defers_orphan_sweep_until_settlement(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        assert stack.lifecycle.has_pending_vote(order) is True
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_EXECUTED, execution_ref="mute:5005:1")
        # Терминальный, но ещё не подтверждённый delivery заказ — не orphan.
        assert stack.lifecycle.has_pending_vote(order) is True
        assert stack.lifecycle.reconcile_orders() == [result.vote_id]
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status is OrderStatus.DELIVERED
        assert stack.lifecycle.has_pending_vote(fresh) is False
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_reconcile_settles_expired_role_left_undelivered(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(
            stack, product=ProductKey.PERSONALITY_VOTE)
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_EXECUTED, execution_ref="persona:1")
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_EXECUTED,),
            state=votes.VOTE_EXPIRED)
        # Истёкшая роль не должна оставить оплаченный заказ без delivery.
        assert stack.lifecycle.has_pending_vote(order) is True
        assert stack.lifecycle.reconcile_orders() == [result.vote_id]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_reconcile_rejected_moderation_refunds_order(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(stack)
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_REJECTED, failure_reason="vote_not_passed")
        assert stack.lifecycle.reconcile_orders() == [result.vote_id]
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.financial_state is FinancialState.REFUND_PENDING
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_reconcile_lost_personality_closes_order_without_refund(
        tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(
            stack, product=ProductKey.PERSONALITY_VOTE)
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_REJECTED, failure_reason="vote_not_passed")
        assert stack.lifecycle.reconcile_orders() == [result.vote_id]
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status is OrderStatus.FAILED
        assert fresh.financial_state is FinancialState.STARS_PAID
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_recovery_personality_keeps_baseline_restore_token(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish(
            stack, product=ProductKey.PERSONALITY_VOTE)
        original_token = stack.persona.updated
        assert stack.store.transition(
            result.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_EXECUTING, result={"yes": 3},
            baseline={"overrides": "исходная личность",
                      "updated_at": original_token, "applied_token": None})
        stack.persona.overrides = "новая спокойная личность"
        stack.persona.updated = "2026-12-04T00:00:01Z"
        CLOCK["now"] += 120
        await stack.lifecycle.recover_stale()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        # Токен восстановлен из доказанной ревизии, а не потерян.
        assert row.baseline["applied_token"] == "2026-12-04T00:00:01Z"
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        CLOCK["now"] += 86401
        await stack.lifecycle.expire_roles()
        assert stack.persona.overrides == "исходная личность"
    finally:
        _close(stack)
