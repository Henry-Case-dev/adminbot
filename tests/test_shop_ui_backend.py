"""EPIC-SHOP-01 UI/backend slice: real context, /shop, execution worker.

Offline: SQLite tmp files, fake Telegram port, fake grants for the shop-only
branch. The real-grants union is in ``test_shop_union_grants.py``.
"""
from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio
from aiogram.types import (
    ChatMemberAdministrator,
    ChatMemberMember,
    ChatMemberOwner,
    ChatMemberRestricted,
    ChatPermissions,
    User,
)

from handlers import shop as shop_handler
from services import shop_execution as shop_execution_module
from services.database import DatabaseService
from services.shop_catalog import (
    AuthorizationSource,
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
    ViewerContext,
)
from services.shop_context import (
    AccessSnapshot,
    BotVotePort,
    ShopContextProvider,
    SlotState,
    StoreSlotPort,
)
from services.shop_execution import (
    CHECKPOINT_EFFECT_DONE,
    CHECKPOINT_EFFECT_STARTED,
    ShopEffectRegistry,
    ShopOrderExecuteWorker,
)
from services.shop_grants import ConsumeOutcome
from services.shop_orders import (
    FinancialState,
    OrderService,
    OrderStatus,
)
from services.shop_runtime import (
    SHOP_JOB_KIND,
    SHOP_JOB_OWNER,
    TaskJobExecutionQueue,
)
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.stars_payments import (
    LedgerKind,
    PaymentConfigError,
    encode_invoice_payload,
)
from services.task_supervisor import TaskJobStore

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)
CHAT = -1005778012842
BUYER = 7001
OTHER = 7002
SECRET = b"ui-backend-shop-secret-0123456789"

# Every worker stack owns a real aiosqlite connection; close it deterministically
# instead of relying on the session-level leak detector.
_WORKER_STACKS: list = []


@pytest_asyncio.fixture(autouse=True)
async def _close_worker_stacks():
    yield
    while _WORKER_STACKS:
        stack = _WORKER_STACKS.pop()
        try:
            stack.store.close()
        except Exception:      # noqa: BLE001 — teardown must not mask the test
            pass
        try:
            await stack.db.close()
        except Exception:      # noqa: BLE001
            pass


def settings_values() -> dict:
    return {
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 6 * 3600, "price_xtr": 25, "label": "6 часов"},
        ],
        "shop.products.task.price_xtr": 50,
        "shop.products.moderation.price_xtr": 75,
        "shop.products.personality_vote.price_xtr": 150,
        "shop.products.avatar.price_xtr": 80,
    }


class FakeBot:
    def __init__(self):
        self.invoices = []
        self.precheckout_answers = []
        self.refunds = []
        self.star_pages = []
        self.send_poll = object()

    async def create_invoice_link(self, **kwargs):
        self.invoices.append({"mode": "link", **kwargs})
        return "https://t.me/invoice/test"

    async def send_invoice(self, **kwargs):
        self.invoices.append({"mode": "send", **kwargs})
        return {"invoice_id": "fake"}

    async def answer_pre_checkout_query(self, query_id, **kwargs):
        self.precheckout_answers.append({"query_id": query_id, **kwargs})

    async def refund_star_payment(self, *, user_id, telegram_payment_charge_id,
                                  request_timeout=None):
        self.refunds.append((int(user_id), str(telegram_payment_charge_id)))
        return True

    async def get_star_transactions(self, offset=0, limit=100,
                                    request_timeout=None):
        index = int(offset or 0) // max(1, int(limit or 1))
        pages = self.star_pages or [[]]
        return SimpleNamespace(
            transactions=list(pages[index] if index < len(pages) else []))


class FakeAccess:
    def __init__(self, *, allowed=True, admin=False, fail=False):
        self.allowed = allowed
        self.admin = admin
        self.fail = fail
        self.calls = []

    async def snapshot(self, user_id, chat_id):
        self.calls.append((user_id, chat_id))
        if self.fail:
            raise RuntimeError("acl down")
        return AccessSnapshot(
            self.allowed,
            ViewerContext(user_id=user_id, is_global_admin=self.admin,
                          global_admin_acl=self.admin, is_chat_admin=False))


class FakeSlot:
    def __init__(self, *, available=True, free_at=None):
        self.available = available
        self.free_at = free_at
        self.calls = []

    async def slot_state(self, *, product_key, chat_id, now,
                         exclude_order_id=None):
        self.calls.append((product_key, chat_id, exclude_order_id))
        return SlotState(self.available, self.free_at,
                         "" if self.available else "slot_occupied")


class FakeVote:
    def __init__(self, available=True):
        self.available_value = available

    async def available(self, chat_id):
        return self.available_value


class FakeModuleGate:
    def __init__(self, enabled=True):
        self.value = enabled

    async def enabled(self, chat_id):
        return self.value


class FakeGrants:
    def __init__(self, *, admin=True, gate=(True, ""),
                 consume=ConsumeOutcome(True)):
        self.admin = admin
        self.gate = gate
        self.consume_value = consume
        self.issued = []
        self.managed = []
        self.consumed = []

    async def is_global_admin(self, user_id, chat_id):
        return self.admin

    async def issue_for_order(self, order):
        grant_id = f"grant:{order.order_id}"
        self.issued.append((order.order_id, grant_id))
        return grant_id

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        self.managed.append((action_ref, grant_id, scope_key))
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        return self.gate

    async def consume_for_action(self, grant_id, action_key):
        self.consumed.append((grant_id, action_key))
        return self.consume_value


class FakeQueue:
    def __init__(self):
        self.orders = []

    async def enqueue(self, order, grant_id):
        if not grant_id:
            return None
        job_id = f"job:{order.order_id}"
        self.orders.append((order.order_id, grant_id, job_id))
        return job_id


def make_stack(*, context=True, access=None, slot=None, vote=None,
               effects=None, module_gate=None, grants=None, queue=None,
               values=None):
    store = SQLiteShopStore(":memory:")
    catalog = ShopCatalog(settings=MappingSettings(values or settings_values()))
    orders = OrderService(store, catalog, reservation_ttl=timedelta(minutes=15))
    bot = FakeBot()
    grants = grants or FakeGrants()
    queue = queue or FakeQueue()
    effects = effects if effects is not None else ShopEffectRegistry()
    provider = None
    if context:
        provider = ShopContextProvider(
            catalog=catalog,
            access_port=access or FakeAccess(),
            slot_port=slot or FakeSlot(),
            vote_port=vote or FakeVote(),
            effects=effects,
            module_gate=module_gate,
            now_fn=lambda: NOW)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=bot,
        execution_queue=queue, grant_port=grants, secret=SECRET,
        now_fn=lambda: NOW, context_provider=provider)
    return SimpleNamespace(
        store=store, catalog=catalog, orders=orders, bot=bot, grants=grants,
        queue=queue, effects=effects, provider=provider, service=service)


def add_effect(effects, product=ProductKey.PERSONALITY, calls=None):
    async def handler(order, *, grant_id, job_id, action_key):
        if calls is not None:
            calls.append((order.order_id, grant_id, job_id, action_key))
        return f"effect:{order.order_id}"
    effects.register(product, handler)
    return handler


_FAKE_MESSAGE_SEQ = [700]


def fake_message(text, *, user_id=BUYER, chat_id=CHAT):
    answers = []
    answer_kwargs = []
    _FAKE_MESSAGE_SEQ[0] += 1
    message_id = _FAKE_MESSAGE_SEQ[0]

    async def answer(value, **kwargs):
        answers.append(value)
        answer_kwargs.append(kwargs)

    class _Bot:
        id = 4242

        async def get_chat_member(self, chat, uid):
            return SimpleNamespace(status="member", is_member=True)

        async def send_message(self, **kwargs):
            answers.append(kwargs.get("text", ""))
            answer_kwargs.append(kwargs)
            return SimpleNamespace(message_id=len(answers))

        async def edit_message_text(self, **kwargs):
            return True

        async def me(self):
            return SimpleNamespace(id=self.id, username="test_bot",
                                   first_name="Бот")

    return SimpleNamespace(
        text=text,
        from_user=SimpleNamespace(id=user_id),
        chat=SimpleNamespace(id=chat_id),
        message_id=message_id,
        bot=_Bot(),
        answers=answers,
        answer_kwargs=answer_kwargs,
        answer=answer,
    )


# ---------------------------------------------------------------------------
# context provider
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_context_provider_positive_resolution():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    context = await stack.provider.context_for_offer(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    assert context.user_allowed is True
    assert context.slot_available is True
    assert context.executor_available is True
    assert context.vote_available is True
    assert context.viewer is not None
    assert context.viewer.user_id == BUYER
    offer = stack.catalog.evaluate(ProductKey.PERSONALITY, context,
                                   duration_seconds=3600)
    assert offer.can_purchase is True
    assert offer.price_xtr == 10


@pytest.mark.asyncio
async def test_context_provider_fail_closed_cases():
    effects = ShopEffectRegistry()
    add_effect(effects)

    blocked_access = make_stack(
        access=FakeAccess(allowed=False), effects=effects)
    context = await blocked_access.provider.context_for_offer(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    assert context.user_allowed is False
    assert UnavailableReason.NOT_PERMITTED in blocked_access.catalog.evaluate(
        ProductKey.PERSONALITY, context,
        duration_seconds=3600).reasons

    failed_access = make_stack(access=FakeAccess(fail=True), effects=effects)
    context = await failed_access.provider.context_for_offer(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    assert context.user_allowed is False

    occupied = make_stack(
        slot=FakeSlot(available=False, free_at=NOW + timedelta(hours=2)),
        effects=effects)
    context = await occupied.provider.context_for_offer(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    assert context.slot_available is False
    assert context.slot_free_at == NOW + timedelta(hours=2)
    assert UnavailableReason.SLOT_OCCUPIED in occupied.catalog.evaluate(
        ProductKey.PERSONALITY, context, duration_seconds=3600).reasons

    no_executor = make_stack(effects=ShopEffectRegistry())
    context = await no_executor.provider.context_for_offer(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    assert context.executor_available is False
    assert UnavailableReason.EXECUTOR_UNAVAILABLE in no_executor.catalog.evaluate(
        ProductKey.PERSONALITY, context, duration_seconds=3600).reasons

    no_vote = make_stack(vote=FakeVote(False), effects=effects)
    context = await no_vote.provider.context_for_offer(
        ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600, target={"user_id": 42})
    assert context.vote_available is False
    assert UnavailableReason.VOTE_UNAVAILABLE in no_vote.catalog.evaluate(
        ProductKey.MODERATION, context, duration_seconds=3600).reasons

    no_target = make_stack(effects=effects)
    context = await no_target.provider.context_for_offer(
        ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    assert context.target is None
    assert UnavailableReason.TARGET_UNAVAILABLE in no_target.catalog.evaluate(
        ProductKey.MODERATION, context, duration_seconds=3600).reasons

    module_off = make_stack(module_gate=FakeModuleGate(False), effects=effects)
    context = await module_off.provider.context_for_offer(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600)
    assert context.module_enabled is False
    assert UnavailableReason.MODULE_DISABLED in module_off.catalog.evaluate(
        ProductKey.PERSONALITY, context, duration_seconds=3600).reasons


@pytest.mark.asyncio
async def test_context_provider_target_from_frozen_quote_and_slot_reader():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.MODERATION)
    stack = make_stack(effects=effects)
    draft = stack.orders.create_draft(
        buyer_user_id=BUYER, product_key=ProductKey.MODERATION, chat_id=CHAT,
        now=NOW)
    context = OfferContext(
        chat_id=CHAT, viewer=ViewerContext(user_id=BUYER),
        target={"user_id": 42, "action": "mute"})
    quoted = stack.orders.freeze_quote(
        draft.order_id, context=context, expected_version=draft.version,
        idempotency_key="quote", duration_seconds=3600, now=NOW)
    resolved = await stack.provider.context_for_order(quoted)
    assert resolved.target == {"user_id": 42, "action": "mute"}
    assert resolved.vote_available is True
    assert resolved.executor_available is True

    slot_reader = StoreSlotPort(stack.store)
    state = await slot_reader.slot_state(
        product_key=ProductKey.PERSONALITY, chat_id=CHAT, now=NOW,
        exclude_order_id=quoted.order_id)
    # moderation has SlotKind.NONE, so it cannot occupy a chat slot.
    assert state.available is True


@pytest.mark.asyncio
async def test_service_without_provider_fails_closed_on_paid_invoice():
    stack = make_stack(context=False)
    draft = stack.orders.create_draft(
        buyer_user_id=BUYER, product_key=ProductKey.PERSONALITY,
        chat_id=CHAT, now=NOW)
    quoted = stack.orders.freeze_quote(
        draft.order_id,
        context=OfferContext(chat_id=CHAT, viewer=ViewerContext(user_id=BUYER)),
        expected_version=draft.version, idempotency_key="quote",
        duration_seconds=3600, now=NOW)
    awaiting = stack.orders.begin_checkout(
        quoted.order_id, expected_version=quoted.version,
        idempotency_key="checkout", now=NOW)
    with pytest.raises(PaymentConfigError):
        await stack.service.create_invoice(
            awaiting.order_id, context=None, expected_version=awaiting.version,
            idempotency_key="invoice")
    assert stack.bot.invoices == []
    assert stack.store.get(awaiting.order_id).status is OrderStatus.AWAITING_PAYMENT


# ---------------------------------------------------------------------------
# /shop
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_pre_checkout_uses_real_provider_context():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600, now=NOW)
    invoice = result.invoice
    assert invoice is not None
    ok = await stack.service.handle_pre_checkout(
        query_id="q1", payer_user_id=BUYER, currency="XTR",
        total_amount=invoice.amount_xtr, invoice_payload=invoice.payload,
        now=NOW)
    assert ok.approved is True

    blocked = make_stack(effects=effects, slot=FakeSlot(available=False))
    with pytest.raises(Exception) as excinfo:
        await blocked.service.start_purchase(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            duration_seconds=3600, now=NOW)
    assert "slot_occupied" in str(excinfo.value)
    assert blocked.bot.invoices == []


@pytest.mark.asyncio
async def test_shop_command_routes_to_native_panel():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    shop_handler.setup_shop(stack.service)
    message = fake_message("/shop")
    await shop_handler.shop_command(message)
    text = message.answers[-1]
    # Legacy /shop text list is replaced by the compact native panel. Prices
    # are checked in tests/test_shop_panel.py against the same catalog.
    assert "Магазин" in text
    # The main view is live state; the product navigation lives in the
    # keyboard (asserted below), not in a duplicated static text list.
    assert "Выбери услугу, с оформлением я помогу." in text
    assert "personality" not in text
    assert "цена не задана" not in text.lower()
    assert "Купить: /shop buy" not in text
    markup = message.answer_kwargs[-1].get("reply_markup")
    assert markup is not None
    labels = [button.text for row in markup.inline_keyboard
              for button in row]
    assert "Мои покупки" in labels
    assert "История услуг" in labels
    assert "🧠 Личность" in labels


@pytest.mark.asyncio
async def test_shop_buy_starts_stars_invoice_with_real_context():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects)
    shop_handler.setup_shop(stack.service)
    message = fake_message("/shop buy personality 1")
    await shop_handler.shop_command(message)
    assert "Счёт на 10 ★ выставлен" in message.answers[-1]
    assert len(stack.bot.invoices) == 1
    invoice = stack.bot.invoices[0]
    assert invoice["mode"] == "send"
    assert invoice["currency"] == "XTR"
    assert invoice["prices"][0].amount == 10
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AWAITING_PAYMENT
    assert order.quote.actual_price_xtr == 10


@pytest.mark.asyncio
async def test_shop_buy_zero_price_authorizes_without_stars():
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.TASK)
    stack = make_stack(effects=effects, values=values)
    shop_handler.setup_shop(stack.service)
    message = fake_message("/shop buy task")
    await shop_handler.shop_command(message)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert order.quote.authorization_source is AuthorizationSource.ZERO_PRICE
    assert order.payment is None
    assert stack.queue.orders and stack.queue.orders[0][0] == order.order_id


@pytest.mark.asyncio
async def test_shop_buy_admin_bypass_uses_authorized_unpaid_not_stars():
    effects = ShopEffectRegistry()
    add_effect(effects)
    stack = make_stack(effects=effects, access=FakeAccess(admin=True),
                       grants=FakeGrants(admin=True))
    shop_handler.setup_shop(stack.service)
    message = fake_message("/shop buy personality 1")
    await shop_handler.shop_command(message)
    assert stack.bot.invoices == []
    order = stack.store.list_by_user(BUYER)[0]
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    assert order.quote.authorization_source is AuthorizationSource.ADMIN_BYPASS
    assert order.quote.actual_price_xtr == 0
    assert order.financial_state is FinancialState.ADMIN_BYPASS


@pytest.mark.asyncio
async def test_shop_buy_rejects_unavailable_without_invoice():
    stack = make_stack(effects=ShopEffectRegistry())
    shop_handler.setup_shop(stack.service)
    message = fake_message("/shop buy personality 1")
    await shop_handler.shop_command(message)
    assert stack.bot.invoices == []
    text = message.answers[-1].lower()
    assert "исполнитель" in text or "недоступ" in text
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_bot_vote_port_checks_real_can_send_polls_right():
    def admin(**overrides):
        fields = dict(
            user=User(id=555, is_bot=True, first_name="Adminbot"),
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
        fields.update(overrides)
        return ChatMemberAdministrator(**fields)

    def restricted(**overrides):
        fields = dict(
            user=User(id=555, is_bot=True, first_name="Adminbot"),
            is_member=True,
            can_send_messages=True,
            can_send_audios=True,
            can_send_documents=True,
            can_send_photos=True,
            can_send_videos=True,
            can_send_video_notes=True,
            can_send_voice_notes=True,
            can_send_polls=True,
            can_send_other_messages=True,
            can_add_web_page_previews=True,
            can_react_to_messages=True,
            can_edit_tag=False,
            can_change_info=False,
            can_invite_users=False,
            can_pin_messages=False,
            can_manage_topics=False,
            until_date=0,
        )
        fields.update(overrides)
        return ChatMemberRestricted(**fields)

    class VoteBot:
        def __init__(self, *, member=None, permissions=None, fail=False,
                     send_poll=True):
            self.user = SimpleNamespace(id=555)
            self.member = member
            self.permissions = permissions
            self.fail = fail
            self.calls = []
            if send_poll:
                self.send_poll = self._poll

        async def _poll(self, *args, **kwargs):
            return None

        async def get_chat_member(self, chat_id, user_id):
            self.calls.append(("member", chat_id, user_id))
            if self.fail:
                raise RuntimeError("telegram down")
            return self.member

        async def get_chat(self, chat_id):
            self.calls.append(("chat", chat_id))
            return SimpleNamespace(permissions=self.permissions)

    # A real administrator has no can_send_polls field; a chat default that
    # restricts polls must not override the administrator's status.
    allowed = VoteBot(member=admin(),
                      permissions=ChatPermissions(can_send_polls=False))
    assert await BotVotePort(allowed).available(CHAT) is True
    assert allowed.calls == [("member", CHAT, 555)]

    # Only the real restricted flag is a real denial.
    denied = VoteBot(member=restricted(can_send_polls=False))
    assert await BotVotePort(denied).available(CHAT) is False

    owner = VoteBot(member=ChatMemberOwner(
        user=User(id=555, is_bot=True, first_name="Adminbot"),
        is_anonymous=False))
    assert await BotVotePort(owner).available(CHAT) is True

    # Non-admin member: chat default permissions decide.
    default_on = VoteBot(member=ChatMemberMember(
        user=User(id=555, is_bot=True, first_name="Adminbot")),
        permissions=ChatPermissions(can_send_polls=True))
    assert await BotVotePort(default_on).available(CHAT) is True
    default_off = VoteBot(member=ChatMemberMember(
        user=User(id=555, is_bot=True, first_name="Adminbot")),
        permissions=ChatPermissions(can_send_polls=False))
    assert await BotVotePort(default_off).available(CHAT) is False

    # Unknown/None/API error is not a confirmed denial.
    assert await BotVotePort(VoteBot(fail=True)).available(CHAT) is None
    assert await BotVotePort(VoteBot(member=None)).available(CHAT) is None
    assert await BotVotePort(VoteBot(member=admin())).available(BUYER) is False
    assert await BotVotePort(VoteBot(
        member=admin(), send_poll=False)).available(CHAT) is False


@pytest.mark.asyncio
async def test_shop_context_vote_ready_keeps_unknown_and_admin_true():
    admin = ChatMemberAdministrator(
        user=User(id=555, is_bot=True, first_name="Adminbot"),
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

    class _VoteBot:
        user = SimpleNamespace(id=555)

        def __init__(self, *, member=None, error=False):
            self.member = member
            self.error = error

        async def send_poll(self, *args, **kwargs):
            return None

        async def get_chat_member(self, chat_id, user_id):
            if self.error:
                raise RuntimeError("telegram down")
            return self.member

        async def get_chat(self, chat_id):
            return SimpleNamespace(
                permissions=ChatPermissions(can_send_polls=False))

    admin_provider = ShopContextProvider(
        catalog=None, access_port=None, slot_port=None,
        vote_port=BotVotePort(_VoteBot(member=admin)), effects=None)
    assert await admin_provider.vote_ready(CHAT) is True

    unknown_provider = ShopContextProvider(
        catalog=None, access_port=None, slot_port=None,
        vote_port=BotVotePort(_VoteBot(error=True)), effects=None)
    assert await unknown_provider.vote_ready(CHAT) is None


# ---------------------------------------------------------------------------
# worker
# ---------------------------------------------------------------------------
async def make_worker_stack(tmp_path, *, gate=(True, ""),
                            consume=ConsumeOutcome(True), admin=False):
    db = DatabaseService(str(tmp_path / "runtime.db"))
    await db.initialize()
    store = SQLiteShopStore(str(tmp_path / "runtime.db"))
    catalog = ShopCatalog(settings=MappingSettings(settings_values()))
    orders = OrderService(store, catalog, reservation_ttl=timedelta(minutes=15))
    bot = FakeBot()
    grants = FakeGrants(gate=gate, consume=consume, admin=admin)
    effects = ShopEffectRegistry()
    calls = []
    add_effect(effects, calls=calls)
    queue = TaskJobExecutionQueue(db, grants)
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(), slot_port=FakeSlot(),
        vote_port=FakeVote(), effects=effects, now_fn=lambda: NOW)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=store, bot=bot,
        execution_queue=queue, grant_port=grants, secret=SECRET,
        now_fn=lambda: NOW, context_provider=provider)
    worker = ShopOrderExecuteWorker(
        store=store, orders=orders, grants=grants, effects=effects, db=db,
        poll_seconds=0.05, batch=3, timeout_seconds=5,
        stale_seconds=1, now_fn=lambda: NOW)
    stack = SimpleNamespace(
        db=db, store=store, catalog=catalog, orders=orders, bot=bot,
        grants=grants, effects=effects, calls=calls, queue=queue,
        provider=provider, service=service, worker=worker,
        jobs=TaskJobStore(db))
    _WORKER_STACKS.append(stack)
    return stack


def build_worker(stack, **overrides):
    """Second worker/process on the SAME durable DB (restart/two-worker tests)."""
    kwargs = dict(
        store=stack.store, orders=stack.orders, grants=stack.grants,
        effects=stack.effects, db=stack.db, poll_seconds=0.05, batch=3,
        timeout_seconds=5, stale_seconds=1, now_fn=lambda: NOW)
    kwargs.update(overrides)
    return ShopOrderExecuteWorker(**kwargs)


async def pay_order(stack):
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600, now=NOW)
    order = result.order
    payload = encode_invoice_payload(
        order_id=order.order_id, nonce=order.quote.nonce,
        amount_xtr=order.quote.actual_price_xtr, secret=SECRET)
    paid = await stack.service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
        total_amount=order.quote.actual_price_xtr, invoice_payload=payload,
        charge_id=f"charge:{order.order_id}", paid_at=NOW, now=NOW)
    assert paid.enqueued is True
    return stack.store.get(order.order_id), paid.job_id


@pytest.mark.asyncio
async def test_worker_executes_paid_order_once(tmp_path):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    assert stack.store.get(order.order_id).status is OrderStatus.PAID
    results = await stack.worker.tick()
    assert len(results) == 1 and results[0].executed is True
    fresh = stack.store.get(order.order_id)
    assert fresh.status is OrderStatus.DELIVERED
    assert len(stack.calls) == 1
    assert stack.grants.consumed
    job = await stack.jobs.get(job_id)
    assert job["status"] == "completed"

    # Replayed job / repeated tick must not execute the effect again.
    await stack.worker.tick()
    assert len(stack.calls) == 1
    assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED


@pytest.mark.asyncio
async def test_worker_gate_denied_marks_order_failed_with_refund(tmp_path):
    stack = await make_worker_stack(tmp_path, gate=(False, "emergency_stop"))
    order, job_id = await pay_order(stack)
    results = await stack.worker.tick()
    assert results[0].status == "failed"
    assert stack.calls == []
    fresh = stack.store.get(order.order_id)
    assert fresh.status is OrderStatus.FAILED
    assert fresh.financial_state is FinancialState.REFUND_PENDING
    assert fresh.refund is not None and fresh.refund.status == "pending"
    entries = stack.store.entries_for_order(order.order_id)
    assert any(e.kind is LedgerKind.ADJUSTMENT and e.requires_refund
               for e in entries)
    assert (await stack.jobs.get(job_id))["status"] == "failed"


@pytest.mark.asyncio
async def test_worker_consume_denied_does_not_execute(tmp_path):
    stack = await make_worker_stack(
        tmp_path, consume=ConsumeOutcome(False, "grant_consumed"))
    order, _ = await pay_order(stack)
    results = await stack.worker.tick()
    assert results[0].status == "failed"
    assert stack.calls == []
    fresh = stack.store.get(order.order_id)
    assert fresh.status is OrderStatus.FAILED
    assert fresh.financial_state is FinancialState.REFUND_PENDING


@pytest.mark.asyncio
async def test_worker_restart_resumes_queued_job(tmp_path):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    # Simulate a process that claimed the job and died before the effect.
    crashed = build_worker(stack)
    assert await stack.jobs.mark_running(
        job_id, lease=crashed.lease) is True
    crashed.close()
    # Fresh heartbeat must NOT hide the orphan from its own restarted process.
    assert int((await stack.jobs.get(job_id))["heartbeat_at"]) > 0
    restarted = build_worker(stack)
    requeued = await restarted.recover()
    assert job_id in requeued
    assert (await stack.jobs.get(job_id))["status"] == "queued"
    results = await restarted.tick()
    assert results[0].executed is True
    assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED
    assert len(stack.calls) == 1


@pytest.mark.asyncio
async def test_worker_does_not_blindly_repeat_started_effect(tmp_path):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    crashed = build_worker(stack)
    assert await stack.jobs.mark_running(
        job_id, lease=crashed.lease) is True
    await stack.jobs.save_checkpoint(
        job_id, cursor_token=CHECKPOINT_EFFECT_STARTED, processed=0)
    crashed.close()
    restarted = build_worker(stack)
    await restarted.recover()
    results = await restarted.tick()
    assert results[0].status == "failed"
    assert stack.calls == []
    fresh = stack.store.get(order.order_id)
    assert fresh.status is OrderStatus.FAILED
    assert fresh.financial_state is FinancialState.REFUND_PENDING
    assert (await stack.jobs.get(job_id))["status"] == "failed"


@pytest.mark.asyncio
async def test_worker_legacy_running_job_without_lease_uses_heartbeat(
        tmp_path):
    """Старые строки без identity не ломаются: работает heartbeat-порог."""
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    await stack.db.db.execute(
        "UPDATE task_jobs SET status = 'running', heartbeat_at = 0 "
        "WHERE job_id = ?", (job_id,))
    await stack.db.db.commit()
    assert await stack.worker.recover() == [job_id]
    results = await stack.worker.tick()
    assert results[0].executed is True
    assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED


@pytest.mark.asyncio
async def test_two_live_workers_never_steal_each_others_running_job(
        tmp_path):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    live_a = stack.worker                    # registered as a live instance
    live_b = build_worker(stack)             # also alive in this process
    assert await stack.jobs.mark_running(
        job_id, lease=live_a.lease) is True
    assert await live_b.recover() == []
    assert await live_b.tick() == []         # running job is not queued
    job = await stack.jobs.get(job_id)
    assert job["status"] == "running"
    assert stack.calls == []
    assert stack.store.get(order.order_id).status is OrderStatus.PAID


@pytest.mark.asyncio
async def test_live_owner_with_expired_heartbeat_is_adopted(tmp_path):
    """Lost lease (not a live execution) must not keep an order stuck."""
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    assert await stack.jobs.mark_running(
        job_id, lease=stack.worker.lease) is True
    await stack.db.db.execute(
        "UPDATE task_jobs SET heartbeat_at = 0 WHERE job_id = ?", (job_id,))
    await stack.db.db.commit()
    other = build_worker(stack)
    assert await other.recover() == [job_id]
    results = await other.tick()
    assert results[0].executed is True
    assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED


@pytest.mark.asyncio
async def test_foreign_live_process_with_fresh_heartbeat_is_not_stolen(
        tmp_path):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    # Same live OS process, different boot token => the lease is resolved by
    # the real PID identity, not by the in-process worker registry. No manual
    # `started` substitution: the lease identity itself must be trustworthy.
    foreign = dict(stack.worker.lease)
    foreign["process"] = "another-process-token"
    assert await stack.jobs.mark_running(job_id, lease=foreign) is True
    job = await stack.jobs.get(job_id)
    assert int(time.time()) - int(job["heartbeat_at"]) <= 1
    # A long stale window keeps the identity check independent of wall-clock
    # load: a live lease is protected regardless of the heartbeat threshold.
    other = build_worker(stack, stale_seconds=3600)
    assert await other.recover() == []
    assert (await stack.jobs.get(job_id))["status"] == "running"
    assert stack.calls == []


@pytest.mark.asyncio
async def test_live_lease_identity_is_recognized_and_foreign_or_dead_is_not(
        tmp_path):
    """PID identity must never misclassify a live process as dead.

    Regression for the old ``create_time`` ±2 s tolerance: a live same-PID
    process could look dead under a virtualized clock, so its job was stolen.
    """
    stack = await make_worker_stack(tmp_path)
    child = None
    try:
        lease = dict(stack.worker.lease)
        # The current process is live under its own durable identity even when
        # the boot token differs (PID-reuse path, not the worker registry).
        other_boot = dict(lease, process="different-boot-token")
        assert shop_execution_module._pid_alive(
            other_boot["pid"], other_boot["started"]) is True
        # A different live OS process does not match this process identity.
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(30)"])
        assert shop_execution_module._pid_alive(
            child.pid, lease["started"]) is False
        # Once it is gone, liveness is false.
        child.terminate()
        child.wait(timeout=10)
        assert shop_execution_module._pid_alive(child.pid, None) is False
        child = None
    finally:
        if child is not None:
            child.terminate()
            child.wait(timeout=10)


@pytest.mark.asyncio
async def test_genuinely_executing_job_is_not_duplicated(tmp_path):
    stack = await make_worker_stack(tmp_path)
    started = asyncio.Event()
    release = asyncio.Event()

    async def blocking(order, *, grant_id, job_id, action_key):
        started.set()
        await release.wait()
        stack.calls.append(order.order_id)
        return f"blocked:{order.order_id}"

    stack.effects.register(ProductKey.PERSONALITY, blocking)
    order, job_id = await pay_order(stack)
    runner = asyncio.create_task(stack.worker.tick())
    await asyncio.wait_for(started.wait(), timeout=3)
    other = build_worker(stack)
    await other.maintain()                   # recovery + sweep must not steal
    assert await other.tick() == []
    assert stack.calls == []
    assert (await stack.jobs.get(job_id))["status"] == "running"
    release.set()
    results = await runner
    assert results[0].executed is True
    assert len(stack.calls) == 1
    assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED


@pytest.mark.asyncio
async def test_maintenance_recovers_dead_owner_deterministically(tmp_path):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    crashed = build_worker(stack)
    assert await stack.jobs.mark_running(
        job_id, lease=crashed.lease) is True
    crashed.close()
    other = build_worker(stack)
    outcome = await other.maintain()
    assert job_id in outcome["adopted"]
    results = await other.tick()
    assert results[0].executed is True
    assert stack.store.get(order.order_id).status is OrderStatus.DELIVERED


@pytest.mark.asyncio
async def test_worker_heartbeat_is_started_during_execution(tmp_path,
                                                            monkeypatch):
    stack = await make_worker_stack(tmp_path)
    seen = {}

    class FakeHeartbeat:
        @classmethod
        def start(cls, store, job_id, *, fencing_token=None,
                  interval_seconds=None):
            seen.update(job_id=job_id, fencing_token=fencing_token,
                        interval_seconds=interval_seconds)

            class Handle:
                async def stop(self):
                    seen["stopped"] = True
            return Handle()

    monkeypatch.setattr(shop_execution_module, "JobHeartbeat",
                        FakeHeartbeat)
    order, job_id = await pay_order(stack)
    results = await stack.worker.tick()
    assert results[0].executed is True
    assert seen["job_id"] == job_id
    assert seen["stopped"] is True


@pytest.mark.asyncio
async def test_loop_runs_bounded_periodic_maintenance(tmp_path, monkeypatch):
    stack = await make_worker_stack(tmp_path)
    worker = stack.worker
    events: list[str] = []

    async def fake_tick():
        events.append("tick")

    async def fake_maintain():
        events.append("maintain")

    monkeypatch.setattr(worker, "tick", fake_tick)
    monkeypatch.setattr(worker, "maintain", fake_maintain)
    worker._poll_seconds = 0.02
    worker._recovery_interval = 0.0
    worker.start()
    await asyncio.sleep(0.12)
    await worker.stop()
    assert events[0] == "maintain"          # startup recovery runs first
    assert events.count("tick") >= 2
    assert events.count("maintain") >= 2    # periodic, not only startup


@pytest.mark.asyncio
async def test_sweep_fails_executing_order_without_active_job(tmp_path):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    assert await stack.jobs.mark_running(
        job_id, lease=stack.worker.lease) is True
    stack.orders.start_execution(
        order.order_id, expected_version=order.version,
        idempotency_key="sweep-start", now=NOW)
    job = await stack.jobs.get(job_id)
    # Worker died after start_execution but before the terminal order write.
    await stack.jobs.finish(job_id, status="failed", reason_code="worker_lost",
                            fencing_token=job["fencing_token"])
    sweeper = build_worker(
        stack, now_fn=lambda: NOW + timedelta(hours=1),
        executing_sweep_seconds=60)
    swept = await sweeper.sweep_executing()
    assert swept == [order.order_id]
    fresh = stack.store.get(order.order_id)
    assert fresh.status is OrderStatus.FAILED
    assert fresh.financial_state is FinancialState.REFUND_PENDING
    assert fresh.refund is not None and fresh.refund.status == "pending"


@pytest.mark.asyncio
async def test_sweep_keeps_order_with_active_job(tmp_path):
    stack = await make_worker_stack(tmp_path)
    order, _ = await pay_order(stack)
    sweeper = build_worker(
        stack, now_fn=lambda: NOW + timedelta(hours=1),
        executing_sweep_seconds=60)
    assert await sweeper.sweep_executing() == []
    assert stack.store.get(order.order_id).status is OrderStatus.PAID


@pytest.mark.asyncio
async def test_checkpoint_read_error_is_fail_closed(tmp_path, monkeypatch):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    await stack.jobs.save_checkpoint(
        job_id, cursor_token=CHECKPOINT_EFFECT_STARTED, processed=0)
    store = stack.worker._jobs
    original = store.get
    calls = {"n": 0}

    async def flaky(job_id_value):
        calls["n"] += 1
        # first read = claim snapshot; second = fence check; third = checkpoint
        if calls["n"] >= 3:
            raise RuntimeError("database is locked")
        return await original(job_id_value)

    monkeypatch.setattr(store, "get", flaky)
    results = await stack.worker.tick()
    assert results[0].status == "failed"
    assert results[0].reason == "checkpoint_unreadable"
    assert stack.calls == []
    fresh = stack.store.get(order.order_id)
    assert fresh.status is OrderStatus.FAILED
    assert fresh.financial_state is FinancialState.REFUND_ATTENTION
    assert fresh.refund is not None and fresh.refund.status == "attention"
    # F2: attention is audit-only — the refund outbox must not process it.
    entries = stack.store.entries_for_order(order.order_id)
    attention = [entry for entry in entries
                 if entry.kind is LedgerKind.REFUND_ATTENTION]
    assert attention and attention[0].requires_refund is False
    assert attention[0].refund_state == "attention"
    assert stack.store.outbox_entries() == []


@pytest.mark.asyncio
async def test_unsaved_checkpoint_blocks_execution(tmp_path, monkeypatch):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)

    async def refuse(*args, **kwargs):
        return False

    monkeypatch.setattr(stack.worker._jobs, "save_checkpoint", refuse)
    results = await stack.worker.tick()
    assert results[0].status == "failed"
    assert results[0].reason == "checkpoint_unwritable"
    assert stack.calls == []
    fresh = stack.store.get(order.order_id)
    assert fresh.status is OrderStatus.FAILED
    assert fresh.financial_state is FinancialState.REFUND_PENDING


@pytest.mark.asyncio
async def test_stale_fencing_token_never_executes(tmp_path):
    stack = await make_worker_stack(tmp_path)
    order, job_id = await pay_order(stack)
    assert await stack.jobs.mark_running(
        job_id, lease=stack.worker.lease) is True
    stale = dict(await stack.jobs.get(job_id))
    # Another owner/takeover advanced the fence after this claim snapshot.
    await stack.db.db.execute(
        "UPDATE task_jobs SET fencing_token = fencing_token + 1 "
        "WHERE job_id = ?", (job_id,))
    await stack.db.db.commit()
    result = await stack.worker._execute_job(stale)
    assert result.reason == "stale_fencing_token"
    assert stack.calls == []
    assert stack.store.get(order.order_id).status is OrderStatus.PAID


@pytest.mark.asyncio
async def test_refund_status_is_visible_only_to_owner(tmp_path):
    stack = await make_worker_stack(tmp_path, gate=(False, "emergency_stop"))
    order, _ = await pay_order(stack)
    await stack.worker.tick()
    buyer_text = await stack.service.paysupport_text(
        order_id=order.order_id, requesting_user_id=BUYER)
    other_text = await stack.service.paysupport_text(
        order_id=order.order_id, requesting_user_id=OTHER)
    assert "ожидает выполнения" in buyer_text
    assert "Заказ не найден" in other_text
    assert "★" not in other_text


@pytest.mark.asyncio
async def test_free_order_failure_cancels_without_stars_refund(tmp_path):
    stack = await make_worker_stack(tmp_path, gate=(False, "emergency_stop"))
    # Zero-price task order goes through authorized_unpaid and a real job.
    stack.catalog = ShopCatalog(settings=MappingSettings({
        **settings_values(), "shop.products.task.price_xtr": 0}))
    stack.orders.catalog = stack.catalog
    stack.service.catalog = stack.catalog
    stack.provider._catalog = stack.catalog
    add_effect(stack.effects, ProductKey.TASK)
    result = await stack.service.start_purchase(
        ProductKey.TASK, user_id=BUYER, chat_id=CHAT, now=NOW)
    order = result.order
    assert order.status is OrderStatus.AUTHORIZED_UNPAID
    results = await stack.worker.tick()
    assert results[0].status == "failed"
    fresh = stack.store.get(order.order_id)
    assert fresh.status is OrderStatus.CANCELLED
    assert fresh.payment is None
