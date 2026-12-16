"""EPIC-LIVING-PERSONALITY §7/§8.1 — реальные исполнители через registry.

Полный путь без подмены магазина: оплата/бесплатная авторизация →
``TaskJobExecutionQueue`` (реальные grants v52) → ``ShopOrderExecuteWorker`` →
зарегистрированный обработчик → нативный опрос. Проверяем, что второй
планировщик не появился и что бесплатная покупка не требует invoice/секрета.
"""
from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendPoll
from aiogram.types import ChatMemberAdministrator, User

from services import shop_moderation_intent as mi
from services import shop_votes as votes
from services.action_grants import ACTION_GRANTS_TABLE
from services.database import DatabaseService
from services.shop_catalog import (
    MappingSettings,
    ProductKey,
    ShopCatalog,
)
from services.shop_context import (
    AccessSnapshot,
    ShopContextProvider,
    SlotState,
    ViewerContext,
)
from services.shop_execution import (
    CHECKPOINT_EFFECT_DELIVERING_PREFIX,
    CHECKPOINT_EFFECT_PENDING_PREFIX,
    ShopEffectFailed,
    ShopEffectRegistry,
    ShopOrderExecuteWorker,
)
from services.shop_grants import ActionGrantsPort
from services.shop_orders import FinancialState, OrderService, OrderStatus
from services.shop_runtime import TaskJobExecutionQueue
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.shop_vote_effects import (
    build_moderation_handler,
    build_personality_vote_handler,
)
from services.shop_vote_lifecycle import ShopVoteLifecycle
from services.shop_votes import ShopVoteStore
from services.stars_payments import encode_invoice_payload
from tests.support.grant_clock import grant_clock

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
# The paid grant must still cover the native effect at finalize: the vote clock
# and the order/grant calendar are the same instant, not a far-future epoch.
CLOCK = {"now": int(NOW.timestamp())}


@pytest.fixture(autouse=True)
def _frozen_grant_clock():
    """Pin the grants wall-clock seam to the order calendar ``NOW``.

    Order/quote/payment timestamps are fixed at ``NOW``; the 24 h paid term
    therefore expires at ``NOW + 1 day`` while ``action_grants._now`` reads the
    real wall clock.  After that date every grant is already expired at issue
    time.  Vote polling keeps its own controlled ``CLOCK``; only the grant
    expiry seam is pinned here.
    """
    with grant_clock(NOW):
        yield


CHAT = -1005778012842
BUYER = 7001
TARGET = 5005
BOT_ID = 42
SECRET = b"vote-effects-secret-0123456789abc"


class FakeBot:
    id = BOT_ID

    def __init__(self):
        self.invoices = []
        self.polls = []
        self.messages = []
        self.restricted = []
        self.banned = []
        self.unbanned = []
        # Actual external state after an accepted restriction/ban.  The
        # production executor verifies getChatMember, so a fake that always
        # reported an unrestricted member would not model Telegram.
        self.member_state: dict[int, dict] = {}

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return SimpleNamespace(message_id=1)

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(kwargs)
        return "https://t.me/$invoice"

    async def answer_pre_checkout_query(self, *args, **kwargs):
        return True

    async def send_poll(self, **kwargs):
        poll_id = f"poll{len(self.polls) + 1}"
        self.polls.append({"poll_id": poll_id, **kwargs})
        return SimpleNamespace(message_id=100 + len(self.polls),
                               poll=SimpleNamespace(id=poll_id))

    async def send_message(self, **kwargs):
        self.messages.append(kwargs)
        return SimpleNamespace(message_id=500 + len(self.messages))

    async def stop_poll(self, chat_id, message_id):
        return SimpleNamespace(is_closed=True, total_voter_count=3)

    async def delete_message(self, chat_id, message_id):
        return None

    async def pin_chat_message(self, chat_id, message_id,
                               disable_notification=False):
        return None

    _SEND_FIELDS = (
        "can_send_messages", "can_send_audios", "can_send_documents",
        "can_send_photos", "can_send_videos", "can_send_video_notes",
        "can_send_voice_notes", "can_send_polls",
        "can_send_other_messages", "can_add_web_page_previews")

    async def restrict_chat_member(self, **kwargs):
        self.restricted.append(kwargs)
        raw = kwargs.get("permissions")
        perms = {}
        if raw is not None:
            for name in self._SEND_FIELDS:
                value = getattr(raw, name, None)
                if value is not None:
                    perms[name] = bool(value)
        self.member_state[int(kwargs["user_id"])] = {
            "status": ("restricted" if not perms.get(
                "can_send_messages", True) else "member"),
            "until": int(kwargs.get("until_date", 0) or 0),
            "permissions": perms,
        }

    async def ban_chat_member(self, **kwargs):
        self.banned.append(kwargs)
        self.member_state[int(kwargs["user_id"])] = {
            "status": "kicked",
            "until": int(kwargs.get("until_date", 0) or 0),
            "permissions": {},
        }

    async def unban_chat_member(self, **kwargs):
        self.unbanned.append(kwargs)
        self.member_state[int(kwargs["user_id"])] = {
            "status": "member", "until": 0, "permissions": {},
        }

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=chat_id, type="supergroup")

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == BOT_ID:
            return ChatMemberAdministrator(
                user=User(id=BOT_ID, is_bot=True, first_name="Adminbot"),
                can_be_edited=False,
                is_anonymous=False,
                can_manage_chat=True,
                can_delete_messages=True,
                can_manage_video_chats=True,
                can_restrict_members=True,
                can_promote_members=False,
                can_change_info=False,
                can_invite_users=True,
                can_post_stories=False,
                can_edit_stories=False,
                can_delete_stories=False,
                can_send_welcome_messages=False,
                can_pin_messages=True,
            )
        state = dict(self.member_state.get(uid) or {
            "status": "member", "until": 0, "permissions": {}})
        status = str(state["status"])
        if status == "restricted":
            permissions = dict(state.get("permissions") or {})
            return SimpleNamespace(
                status=status, is_member=True, until_date=int(
                    state.get("until") or 0),
                user=SimpleNamespace(id=uid, username=f"u{uid}",
                                     first_name=f"У{uid}", last_name=""),
                **{name: bool(permissions.get(name, True))
                   for name in self._SEND_FIELDS})
        if status in ("kicked", "banned"):
            return SimpleNamespace(
                status=status, is_member=False,
                until_date=int(state.get("until") or 0),
                user=SimpleNamespace(id=uid, username=f"u{uid}",
                                     first_name=f"У{uid}", last_name=""))
        return SimpleNamespace(
            status="member", is_member=True,
            user=SimpleNamespace(id=uid, username=f"u{uid}",
                                 first_name=f"У{uid}", last_name=""))


class FakeAccess:
    async def snapshot(self, user_id, chat_id):
        return AccessSnapshot(True, ViewerContext(user_id=user_id))


class FakeSlot:
    async def slot_state(self, **_kwargs):
        return SlotState(True)


class FakeVote:
    async def available(self, chat_id):
        return True


class FakeLLM:
    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        return json.dumps({"capability": "mute", "duration_seconds": 86400,
                           "target_mention": "Лёху"})


def _params(capability=mi.CAP_MUTE, duration=86400, user_id=TARGET):
    return {"capability": capability, "target_user_id": user_id,
            "duration_seconds": duration, "chat_id": CHAT,
            "proposal": "заткнуть на день"}


async def _stack(tmp_path, *, price=75, secret=SECRET):
    path = str(tmp_path / "effects.db")
    db = DatabaseService(path)
    await db.initialize()
    shop_store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": price,
        "shop.products.personality_vote.price_xtr": price,
    }))
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    vote_store = ShopVoteStore(path, now_fn=lambda: CLOCK["now"])
    bot = FakeBot()
    grants = ActionGrantsPort(db)
    assert grants.available is True
    effects = ShopEffectRegistry()
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=orders, bot=bot, grants=grants, db=db,
        now_fn=lambda: CLOCK["now"])
    effects.register(ProductKey.MODERATION, build_moderation_handler(
        bot=bot, store=vote_store, lifecycle=lifecycle, llm=FakeLLM()))
    effects.register(ProductKey.PERSONALITY_VOTE,
                     build_personality_vote_handler(
                         bot=bot, store=vote_store, lifecycle=lifecycle))
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(), slot_port=FakeSlot(),
        vote_port=FakeVote(), effects=effects, now_fn=lambda: NOW)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=shop_store, bot=bot,
        execution_queue=TaskJobExecutionQueue(db, grants),
        grant_port=grants, secret=secret, now_fn=lambda: NOW,
        context_provider=provider)
    worker = ShopOrderExecuteWorker(
        store=shop_store, orders=orders, grants=grants, effects=effects,
        db=db, poll_seconds=0.05, batch=3, timeout_seconds=5,
        stale_seconds=1, now_fn=lambda: NOW,
        pending_guard=lifecycle.has_pending_vote)
    return SimpleNamespace(
        db=db, path=path, shop_store=shop_store, catalog=catalog,
        orders=orders, vote_store=vote_store, bot=bot, grants=grants,
        effects=effects, lifecycle=lifecycle, service=service, worker=worker)


async def _close(stack):
    stack.vote_store.close()
    stack.shop_store.close()
    await stack.db.close()


async def _paid_job(stack, *, product=ProductKey.MODERATION, params=None):
    result = await stack.service.start_purchase(
        product, user_id=BUYER, chat_id=CHAT, duration_seconds=86400,
        target=params or _params(), now=NOW)
    order = result.order
    quote = order.quote
    payload = encode_invoice_payload(
        order_id=order.order_id, nonce=quote.nonce,
        amount_xtr=quote.actual_price_xtr, secret=SECRET)
    paid = await stack.service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
        total_amount=quote.actual_price_xtr, invoice_payload=payload,
        charge_id=f"charge:{order.order_id}", paid_at=NOW, now=NOW)
    assert paid.enqueued is True
    return order.order_id, paid.job_id


@pytest.mark.asyncio
async def test_paid_moderation_order_publishes_poll_via_existing_worker(tmp_path):
    stack = await _stack(tmp_path)
    try:
        order_id, job_id = await _paid_job(stack)
        results = await stack.worker.tick()
        assert results and results[0].executed is True, results
        order = stack.shop_store.get(order_id)
        # Публикация опроса — принятый эффект, а НЕ доставка.
        assert order.status is OrderStatus.EXECUTING
        assert order.execution_ref.startswith("pending:")
        assert len(stack.bot.polls) == 1
        poll = stack.bot.polls[0]
        assert poll["is_anonymous"] is False
        assert "У5005" in poll["question"]
        assert "@u5005" not in poll["question"]
        row = stack.vote_store.find_by_order(
            order_id, order.quote.revision, votes.KIND_MODERATION)
        assert row is not None and row.state == votes.VOTE_OPEN
        assert row.grant_id
        # Реальный grant потреблён один раз; повторный job не публикует второй.
        again = await stack.worker.tick()
        assert again == []
        assert len(stack.bot.polls) == 1
        # Только после подтверждённого Telegram-действия заказ delivered.
        stack.lifecycle.record_ballot(
            "poll1", user_id=11, option_ids=[0], update_order=1)
        stack.lifecycle.record_ballot(
            "poll1", user_id=12, option_ids=[0], update_order=1)
        stack.lifecycle.record_ballot(
            "poll1", user_id=13, option_ids=[0], update_order=1)
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        fresh = stack.shop_store.get(order_id)
        assert fresh.status is OrderStatus.DELIVERED
        assert fresh.execution_ref.startswith("mute:")
        assert stack.bot.restricted
    finally:
        await _close(stack)


@pytest.mark.asyncio
async def test_pending_poll_order_is_not_orphan_swept_before_vote(tmp_path):
    stack = await _stack(tmp_path)
    try:
        order_id, _job_id = await _paid_job(stack)
        results = await stack.worker.tick()
        assert results and results[0].executed is True, results
        assert stack.shop_store.get(order_id).status is OrderStatus.EXECUTING
        # Заказ «завис» по времени, и job'а больше нет — единственная защита
        # от orphan-возврата, пока идёт голосование, это pending_guard.
        raw = sqlite3.connect(stack.path)
        try:
            raw.execute("UPDATE shop_orders SET updated_at=? WHERE order_id=?",
                        ((NOW - timedelta(hours=1)).isoformat(), order_id))
            raw.commit()
        finally:
            raw.close()
        assert await stack.worker.sweep_executing() == []
        assert stack.shop_store.get(order_id).status is OrderStatus.EXECUTING
        # После терминального голосования reconcile закрывает заказ.
        row = stack.vote_store.list_for_order(order_id)[0]
        assert stack.vote_store.transition(
            row.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_EXECUTED, execution_ref="mute:1:1")
        assert stack.lifecycle.reconcile_orders() == [row.vote_id]
        assert stack.shop_store.get(order_id).status is OrderStatus.DELIVERED
    finally:
        await _close(stack)


@pytest.mark.asyncio
async def test_pending_resume_with_open_vote_returns_pending(tmp_path):
    stack = await _stack(tmp_path)
    try:
        order_id, _job_id = await _paid_job(stack)
        results = await stack.worker.tick()
        assert results and results[0].executed is True, results
        order = stack.shop_store.get(order_id)
        vote = stack.vote_store.find_by_order(
            order_id, order.quote.revision, votes.KIND_MODERATION)
        assert vote.state == votes.VOTE_OPEN
        handler = build_moderation_handler(
            bot=stack.bot, store=stack.vote_store, lifecycle=stack.lifecycle,
            llm=FakeLLM())
        ref = await handler(
            order, grant_id=vote.grant_id, job_id="job:resume",
            action_key="shop:resume",
            resume_cursor=f"{CHECKPOINT_EFFECT_PENDING_PREFIX}{vote.vote_id}")
        # Опубликованный опрос резюмируется как pending, НЕ delivery_unknown.
        assert ref == f"pending:{vote.vote_id}"
        assert len(stack.bot.polls) == 1
        assert stack.shop_store.get(order_id).status is OrderStatus.EXECUTING
        assert stack.shop_store.get(order_id).financial_state \
            is FinancialState.STARS_PAID
    finally:
        await _close(stack)


@pytest.mark.asyncio
async def test_pending_resume_with_unconfirmed_publish_is_unknown(tmp_path):
    stack = await _stack(tmp_path)
    try:
        order_id, _job_id = await _paid_job(stack)
        await stack.worker.tick()
        order = stack.shop_store.get(order_id)
        vote = stack.vote_store.find_by_order(
            order_id, order.quote.revision, votes.KIND_MODERATION)
        assert stack.vote_store.transition(
            vote.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_PUBLISHING)
        handler = build_moderation_handler(
            bot=stack.bot, store=stack.vote_store, lifecycle=stack.lifecycle,
            llm=FakeLLM())
        with pytest.raises(ShopEffectFailed) as exc:
            await handler(
                order, grant_id=vote.grant_id, job_id="job:resume",
                action_key="shop:resume",
                resume_cursor=(
                    f"{CHECKPOINT_EFFECT_PENDING_PREFIX}{vote.vote_id}"))
        assert exc.value.reason_code == "delivery_unknown"
        assert len(stack.bot.polls) == 1
        assert stack.shop_store.get(order_id).status is OrderStatus.EXECUTING
    finally:
        await _close(stack)


@pytest.mark.asyncio
async def test_free_moderation_order_needs_no_invoice_or_secret(tmp_path):
    stack = await _stack(tmp_path, price=0, secret=None)
    try:
        result = await stack.service.start_purchase(
            ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
            duration_seconds=86400, target=_params(), now=NOW)
        assert result.requires_stars is False
        assert stack.bot.invoices == []
        order_id = result.order.order_id
        results = await stack.worker.tick()
        assert results and results[0].executed is True, results
        assert stack.shop_store.get(order_id).status is OrderStatus.EXECUTING
        assert len(stack.bot.polls) == 1
        row = stack.vote_store.find_by_order(
            order_id, result.order.quote.revision, votes.KIND_MODERATION)
        assert row is not None and row.state == votes.VOTE_OPEN
    finally:
        await _close(stack)


@pytest.mark.asyncio
async def test_personality_vote_order_publishes_separate_poll(tmp_path):
    stack = await _stack(tmp_path, price=0, secret=None)
    try:
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY_VOTE, user_id=BUYER, chat_id=CHAT,
            duration_seconds=86400,
            target={"proposal": "спокойная личность", "chat_id": CHAT},
            now=NOW)
        results = await stack.worker.tick()
        assert results and results[0].executed is True, results
        poll = stack.bot.polls[0]
        assert "личность" in poll["question"].lower()
        row = stack.vote_store.find_by_order(
            result.order.order_id, result.order.quote.revision,
            votes.KIND_PERSONALITY)
        assert row is not None and row.state == votes.VOTE_OPEN
    finally:
        await _close(stack)


@pytest.mark.asyncio
async def test_handler_replay_resume_and_authorization_guards(tmp_path):
    stack = await _stack(tmp_path, price=0, secret=None)
    try:
        result = await stack.service.start_purchase(
            ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
            duration_seconds=86400, target=_params(), now=NOW)
        order = stack.shop_store.get(result.order.order_id)
        order = stack.orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key="manual-exec", now=NOW)
        handler = stack.effects.handler_for(ProductKey.MODERATION)

        async def checkpoint(cursor):
            return True

        ref = await handler(order, grant_id="grant:1", job_id="job:1",
                            action_key="shop:o:g", checkpoint=checkpoint)
        assert ref.startswith("pending:")
        # Повтор с тем же order/revision не создаёт второй poll.
        again = await handler(stack.shop_store.get(order.order_id),
                              grant_id="grant:1", job_id="job:2",
                              action_key="shop:o:g", checkpoint=checkpoint)
        assert again == ref
        assert len(stack.bot.polls) == 1
        # Незавершённая публикация не повторяется вслепую.
        with pytest.raises(ShopEffectFailed) as exc:
            await handler(order, grant_id="grant:1", job_id="job:3",
                          action_key="shop:o:g",
                          resume_cursor=f"{CHECKPOINT_EFFECT_DELIVERING_PREFIX}x")
        assert exc.value.reason_code == "delivery_unknown"
    finally:
        await _close(stack)


@pytest.mark.asyncio
async def test_protected_target_fails_order_and_refunds(tmp_path):
    stack = await _stack(tmp_path)
    try:
        # Цель — администратор: handler обязан отказать до публикации.
        original = stack.bot.get_chat_member

        async def admin_target(chat_id, user_id):
            member = await original(chat_id, user_id)
            if int(user_id) == TARGET:
                member.status = "administrator"
            return member

        stack.bot.get_chat_member = admin_target
        order_id, _job_id = await _paid_job(stack)
        results = await stack.worker.tick()
        assert results[0].status == "failed", results
        assert "target" in results[0].reason
        assert stack.bot.polls == []
        fresh = stack.shop_store.get(order_id)
        assert fresh.status is OrderStatus.FAILED
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        assert stack.shop_store.outbox_entries()
    finally:
        await _close(stack)


@pytest.mark.asyncio
async def test_send_poll_telegram_error_refunds(tmp_path):
    stack = await _stack(tmp_path)
    try:
        async def failing_poll(**kwargs):
            raise TelegramBadRequest(
                SendPoll(chat_id=CHAT, question="Голосование?",
                         options=["За", "Против"]),
                "Bad Request: not enough rights to send polls")

        stack.bot.send_poll = failing_poll
        order_id, _job_id = await _paid_job(stack)
        results = await stack.worker.tick()
        assert results[0].status == "failed", results
        assert stack.bot.polls == []
        fresh = stack.shop_store.get(order_id)
        assert fresh.status is OrderStatus.FAILED
        assert fresh.financial_state is FinancialState.REFUND_PENDING
        assert stack.shop_store.outbox_entries()
    finally:
        await _close(stack)


@pytest.mark.asyncio
async def test_emergency_stop_blocks_publication_and_refunds(tmp_path):
    from services import action_grants

    stack = await _stack(tmp_path)
    try:
        order_id, _job_id = await _paid_job(stack)
        stop = await action_grants.engage_emergency_stop(
            stack.db, scope_key=f"chat:{CHAT}", reason="test",
            actor_user_id=1, admin_verified=True, now=CLOCK["now"])
        assert stop.stopped is True
        results = await stack.worker.tick()
        assert results[0].status == "failed"
        assert results[0].reason.startswith("gate:")
        assert stack.bot.polls == []
        assert stack.shop_store.get(order_id).status is OrderStatus.FAILED
    finally:
        await _close(stack)
