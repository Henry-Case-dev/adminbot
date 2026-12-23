"""EPIC-LIVING-PERSONALITY §7.1-§7.3 — семантический checkout модерации.

Проверяем пользовательский путь: свободный текст → уточнения → предпросмотр →
подтверждение/отмена, привязку сеанса к покупателю и чату, бесплатную покупку
без invoice/секрета, и веб-эндпоинты Mini App (замена ручной формы).
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import time
import types
import urllib.parse
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from aiogram.types import (
    ChatMemberAdministrator,
    ChatMemberBanned,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberOwner,
    ChatMemberRestricted,
    ChatPermissions,
    User,
)
from fastapi.testclient import TestClient

from handlers import shop as handlers_shop
from handlers import shop_votes as handlers_shop_votes
from services import shop_moderation_intent as mi
from services import shop_outcome_reaction as reaction
from services import shop_votes as votes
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
from services.shop_execution import ShopEffectRegistry
from services.shop_moderation_intake import (
    STATUS_CLARIFICATION,
    STATUS_ERROR,
    STATUS_NOT_OWNER,
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    STATUS_UNAVAILABLE,
    ShopModerationIntake,
    bot_member_rights,
)
from services.shop_orders import OrderService, OrderStatus
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.shop_votes import ShopVoteStore
from web.api import deps as deps_mod
from web.app import create_app

TEST_TOKEN = "123456:TEST_TOKEN_FOR_SHOP_VOTES"
CHAT = -1005778012842
BUYER = 7001
OTHER = 7002
TARGET = 5005
BOT_ID = 42
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)


class FakeBot:
    id = BOT_ID

    def __init__(self, *, statuses=None, usernames=None, names=None):
        self.invoices = []
        self.statuses = dict(statuses or {})
        self.usernames = dict(usernames or {})
        self.names = dict(names or {})

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return SimpleNamespace(message_id=1)

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(kwargs)
        return "https://t.me/$invoice"

    async def answer_pre_checkout_query(self, *args, **kwargs):
        return True

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=chat_id, type="supergroup")

    async def get_chat_member_count(self, chat_id):
        # A normal (non-micro) chat: new votes choose the ordinary poll only
        # from verified chat facts, never from a missing count.
        return 5

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == BOT_ID:
            # Real aiogram type: ChatMemberAdministrator has no
            # ``can_send_polls`` field at all.  Poll creation for an
            # administrator must not depend on an invented attribute.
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
        status = self.statuses.get(uid, "member")
        return SimpleNamespace(
            status=status, is_member=status != "left",
            user=SimpleNamespace(
                id=uid, username=self.usernames.get(uid, f"u{uid}"),
                first_name=self.names.get(uid, f"У{uid}"), last_name=""))


class FakeAccess:
    async def snapshot(self, user_id, chat_id):
        return AccessSnapshot(True, ViewerContext(user_id=user_id))


class FakeSlot:
    async def slot_state(self, **_kwargs):
        return SlotState(True)


class FakeVote:
    async def available(self, chat_id):
        return True


class FakeGrants:
    available = True

    def __init__(self):
        self.issued = []

    async def issue_for_order(self, order):
        self.issued.append(order.order_id)
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return False

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        return True, ""

    async def consume_for_action(self, grant_id, action_key):
        return SimpleNamespace(ok=True, reason_code="")


class FakeQueue:
    def __init__(self):
        self.jobs = []

    async def enqueue(self, order, grant_id):
        self.jobs.append((order.order_id, grant_id))
        return f"job:{order.order_id}"


class FakeLLM:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        if callable(self.payload):
            return self.payload(messages)
        return self.payload


MUTE_JSON = json.dumps({
    "capability": "mute", "duration_seconds": 86400,
    "target_ref": "reply", "target_mention": "Лёху",
    "needs_clarification": False})


def _catalog(*, price=75, tiers=None, vote_tiers=None,
             moderation_mode=None):
    values = {"shop.products.personality_vote.price_xtr": price}
    if vote_tiers is not None:
        values["shop.products.personality_vote.tiers"] = vote_tiers
    if moderation_mode is not None:
        values["shop.products.moderation.pricing_mode"] = moderation_mode
    if tiers is not None:
        values["shop.products.moderation.tiers"] = tiers
    else:
        values["shop.products.moderation.price_xtr"] = price
    return ShopCatalog(settings=MappingSettings(values))


def _stack(tmp_path, *, price=75, secret=b"x" * 32, llm_payload=MUTE_JSON,
           tiers=None, vote_tiers=None, moderation_mode=None,
           bot=None, db=None, aliases=None):
    tmp_path.mkdir(parents=True, exist_ok=True)
    path = str(tmp_path / "intake.db")
    shop_store = SQLiteShopStore(path)
    catalog = _catalog(price=price, tiers=tiers, vote_tiers=vote_tiers,
                       moderation_mode=moderation_mode)
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    vote_store = ShopVoteStore(path,
                               now_fn=lambda: int(NOW.timestamp()))
    bot = bot or FakeBot()
    grants = FakeGrants()
    effects = ShopEffectRegistry()
    for product in (ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE):
        effects.register(product, lambda *a, **k: "ok")
    provider = ShopContextProvider(
        catalog=catalog, access_port=FakeAccess(), slot_port=FakeSlot(),
        vote_port=FakeVote(), effects=effects, now_fn=lambda: NOW)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=shop_store, bot=bot,
        execution_queue=FakeQueue(), grant_port=grants,
        secret=secret, now_fn=lambda: NOW, context_provider=provider)
    llm = FakeLLM(llm_payload)
    intake = ShopModerationIntake(store=vote_store, service=service, llm=llm,
                                  now_fn=lambda: int(NOW.timestamp()),
                                  db=db, aliases=aliases)
    if db is not None:
        # These fixtures use a lightweight participant DB for name/reply
        # resolution; the deterministic planner needs a verified electorate.
        intake._profile_service = _FakeProfileService()
    return SimpleNamespace(
        path=path, shop_store=shop_store, catalog=catalog, orders=orders,
        vote_store=vote_store, bot=bot, grants=grants, service=service,
        intake=intake, llm=llm)


def _close(stack):
    stack.vote_store.close()
    stack.shop_store.close()


def _reply(user_id=TARGET, message_id=77, username="u5005", name="Лёха"):
    return mi.ReplyTarget(user_id=user_id, username=username, name=name,
                          message_id=message_id)


@pytest.mark.asyncio
async def test_reverse_action_preview_names_the_specific_action(
        tmp_path, monkeypatch):
    # Live 2.58.339: unmute/unban previews rendered the generic
    # "модерационное действие" because the intake-local label map lacked the
    # reverse capabilities.  The single shared mapping must name them.  The
    # vote/reverse-origin gate is unrelated to the label under test, so the
    # plan is stubbed to render the preview card itself.
    import uuid as _uuid

    async def _shop_origin(*_args, **_kwargs):
        return True
    monkeypatch.setattr(mi, "reverse_has_shop_origin", _shop_origin)

    async def _applicable_assessment(*_args, **_kwargs):
        return mi.ModerationAssessment(applicable=True)
    monkeypatch.setattr(mi, "assess_intent_detailed",
                        _applicable_assessment)
    for capability, expected, title in (
            ("unmute", "снять мут", "Размутить"),
            ("unban", "разбанить", "Разбанить")):
        stack = _stack(tmp_path / capability)
        try:
            async def _no_plan(**_kwargs):
                return None, None, ""
            monkeypatch.setattr(stack.intake, "_plan_vote", _no_plan)
            intent = mi.IntentDraft(
                capability=capability, target_user_id=TARGET,
                target_label="Лёха")
            outcome = await stack.intake._finalize_moderation(
                session_id=_uuid.uuid4().hex, user_id=BUYER, chat_id=CHAT,
                product=ProductKey.MODERATION, proposal_text="reverse",
                intent=intent)
            assert outcome.status == STATUS_PREVIEW, outcome
            assert outcome.text.startswith(f"{title} @u5005?")
            assert "Действие:" not in outcome.text
            assert "модерационное действие" not in outcome.text
            assert outcome.preview["action"] == expected
        finally:
            _close(stack)


@pytest.mark.asyncio
async def test_describe_shows_preview_without_creating_payment(tmp_path):
    stack = _stack(tmp_path)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert outcome.status == STATUS_PREVIEW
        assert outcome.text.startswith("Замутить @u5005 на 1 день?")
        assert "Действие:" not in outcome.text
        assert "Участник:" not in outcome.text
        assert "75 ★. При отклонении голосования — возврат." in outcome.text
        assert "оплата не списывалась" not in outcome.text
        assert outcome.preview["price_xtr"] == 75
        labels = [b["label"] for b in outcome.preview["buttons"]]
        assert labels == ["Оплатить 75 ★", "Изменить", "Отмена"]
        # Ни заказа, ни счёта до подтверждения.
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_missing_target_or_mismatch_asks_only_for_reply(tmp_path):
    stack = _stack(tmp_path)
    try:
        no_reply = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=None)
        assert no_reply.status == STATUS_CLARIFICATION
        # An unresolved explicit name asks for the reply to that person; it
        # does not repeat the same username/name instruction.
        assert "ответь на" in no_reply.question.lower()
        assert "назовите @username" not in no_reply.question.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)

    mismatch_payload = json.dumps({
        "capability": "mute", "duration_seconds": 86400,
        "target_mention": "Алину", "needs_clarification": False})
    other = _stack(tmp_path / "mismatch", llm_payload=mismatch_payload)
    try:
        mismatch = await other.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Алину на день",
            reply=_reply(username="other", name="Лёха"))
        assert mismatch.status == STATUS_CLARIFICATION
        # An unknown explicit name is not silently replaced by the reply.
        assert "не нашёл" in mismatch.question.lower()
        assert other.orders.store.list_by_user(BUYER) == []
    finally:
        _close(other)


@pytest.mark.asyncio
async def test_confirm_creates_invoice_for_owner_only(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        stranger = await stack.intake.confirm(
            user_id=OTHER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert stranger.status == STATUS_NOT_OWNER
        assert stack.orders.store.list_by_user(BUYER) == []

        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED
        assert confirmed.invoice_sent is True
        assert confirmed.order_id
        order = stack.orders.store.get(confirmed.order_id)
        assert order.status is OrderStatus.AWAITING_PAYMENT
        assert order.buyer_user_id == BUYER
        params = order.quote.terms["params"]
        assert params["capability"] == "mute"
        assert params["target_user_id"] == TARGET
        assert params["proposal_ref"] == preview.session_id
        assert len(stack.bot.invoices) == 1
        # Повторное подтверждение не создаёт вторую покупку.
        again = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert again.status == STATUS_PURCHASED
        assert len(stack.bot.invoices) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("username,name", [
    ("u5005", "Лёха"),   # display name + username
    ("", "Лёха"),        # display name only
])
async def test_confirmed_display_name_reaches_reaction_facts(
        tmp_path, username, name):
    slug = "with-user" if username else "name-only"
    bot = FakeBot(names={TARGET: "Лёха"}, usernames={TARGET: username})
    stack = _stack(tmp_path / slug, bot=bot)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день",
            reply=_reply(username=username, name=name))
        assert preview.status == STATUS_PREVIEW
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED
        order = stack.orders.store.get(confirmed.order_id)
        params = order.quote.terms["params"]
        assert params.get("target_label") == "Лёха"
        assert (params.get("target_username") or "") == username

        facts = reaction.facts_for_order(order, reaction.OUTCOME_STARTED)
        assert facts.target_label == "Лёха"
        assert not facts.target_label.startswith("@")
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_cancel_and_edit_keep_single_session(tmp_path):
    def dynamic(messages):
        text = str(messages[-1].get("content") or "")
        user_text = text.rsplit("Просьба пользователя:", 1)[-1]
        if "два часа" in user_text:
            return json.dumps({"capability": "mute",
                               "duration_seconds": 7200,
                               "target_ref": "reply",
                               "needs_clarification": False})
        return MUTE_JSON

    stack = _stack(tmp_path, llm_payload=dynamic)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert await stack.intake.begin_edit(
            user_id=OTHER, chat_id=CHAT,
            session_id=preview.session_id) is None
        edited = await stack.intake.begin_edit(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id)
        assert edited.status == STATUS_CLARIFICATION
        # Уточнение приходит ответом на вопрос бота и продолжает тот же сеанс.
        await stack.intake.set_prompt_message(preview.session_id, 900)
        refined = await stack.intake.continue_reply(
            chat_id=CHAT, prompt_message_id=900, user_id=BUYER,
            text="на два часа", reply=_reply())
        assert refined.status == STATUS_PREVIEW
        assert refined.session_id == preview.session_id
        assert "2 ч" in refined.text
        assert stack.vote_store.session(preview.session_id).revision >= 2

        cancelled = await stack.intake.cancel(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id)
        assert cancelled.status == "cancelled"
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_free_moderation_checkout_needs_no_invoice_or_secret(tmp_path):
    # §price-semantics: цена 0 (и отсутствующая) = бесплатно, без invoice,
    # Stars и платёжного секрета; тот же grant/очередь/исполнитель.
    stack = _stack(tmp_path, price=0, secret=None)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        assert "Бесплатно" in preview.text
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED
        assert confirmed.invoice_sent is False
        assert confirmed.free_authorized is True
        assert stack.bot.invoices == []
        order = stack.orders.store.get(confirmed.order_id)
        assert order.status is OrderStatus.AUTHORIZED_UNPAID
        assert order.payment is None
        assert stack.grants.issued == [order.order_id]
        assert stack.service.execution_queue.jobs[0][0] == order.order_id
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_personality_vote_preview_and_free_confirm(tmp_path):
    stack = _stack(tmp_path, price=0, secret=None)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="personality_vote",
            text="Сделай бота спокойным и ироничным")
        assert preview.status == STATUS_PREVIEW
        assert "Предложение новой личности" in preview.text
        assert "Сделай бота спокойным и ироничным" in preview.text
        # A free operation has no payment to describe anywhere in the card.
        lowered = preview.text.lower()
        for word in ("оплат", "звёзд", "списан", "счёт", "возврат"):
            assert word not in lowered, (word, preview.text)
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.free_authorized is True
        order = stack.orders.store.get(confirmed.order_id)
        params = order.quote.terms["params"]
        assert params["proposal_ref"] == preview.session_id
        session = stack.vote_store.session(preview.session_id)
        assert "Сделай бота спокойным" in session.proposal_text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unavailable_executor_is_honest_and_creates_no_order(tmp_path):
    stack = _stack(tmp_path)
    try:
        stack.service.context_provider._effects = ShopEffectRegistry()
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert outcome.status == STATUS_UNAVAILABLE
        assert "недоступна" in outcome.text.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_provider_target_unavailable_blocks_preview(tmp_path):
    from dataclasses import replace

    stack = _stack(tmp_path)
    try:
        provider = stack.service.context_provider
        original = provider.context_for_offer

        async def unavailable(*args, **kwargs):
            context = await original(*args, **kwargs)
            return replace(context, target_available=False)

        provider.context_for_offer = unavailable
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert outcome.status == STATUS_UNAVAILABLE
        assert "участника" in outcome.text.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_private_chat_is_rejected_before_any_payment(tmp_path):
    stack = _stack(tmp_path)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=BUYER, product_key="moderation",
            text="Заткнуть Лёху", reply=_reply())
        assert outcome.status == "error"
        assert "групповом чате" in outcome.text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_session_view_restores_actual_vote_state(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        order = stack.orders.store.get(confirmed.order_id)
        now = int(NOW.timestamp())
        vote = votes.VoteRecord(
            vote_id="v-view", kind=votes.KIND_MODERATION,
            order_id=order.order_id, grant_id="g", chat_id=CHAT,
            scope_key=f"chat:{CHAT}", buyer_user_id=BUYER,
            revision=order.quote.revision, state=votes.VOTE_OPEN,
            closes_at=now + 600, created_at=now, updated_at=now)
        assert stack.vote_store.create(vote)
        view = stack.intake.session_view(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id)
        assert "Идёт голосование" in view.text
        stack.vote_store.transition(
            "v-view", expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_REJECTED)
        view = stack.intake.session_view(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id)
        assert "Голосование отклонено" in view.text
        # Чужой пользователь не восстанавливает чужой сеанс.
        assert stack.intake.session_view(
            user_id=OTHER, chat_id=CHAT,
            session_id=preview.session_id) is None
    finally:
        _close(stack)


# ── addressee resolution without reply/alias preconditions ────────────────
class FakeParticipantsDb:
    def __init__(self, participants):
        self.participants = list(participants)

    async def get_active_participants(self, chat_id, since_ts, cap):
        return list(self.participants)

    async def list_tg_identity_chat_rows(self, chat_id, limit=None):
        rows = []
        for row in self.participants:
            item = dict(row)
            if "display_name" not in item and "first_name" not in item:
                name = str(item.get("author_name") or "").strip()
                first, _, last = name.partition(" ")
                item["first_name"] = first
                item["last_name"] = last
            item.setdefault("membership_status", "member")
            rows.append(item)
        return rows[:int(limit)] if limit is not None else rows

    async def get_users_meta(self, chat_id, user_ids=None, limit=None):
        return []

    async def get_tg_chat_sync_state(self, chat_id):
        return {"completeness": "full", "known_count": len(self.participants),
                "telegram_count": len(self.participants),
                "last_sync_at": 1, "reason": "", "retry_after_at": 0}

    async def get_tg_membership(self, chat_id, user_id):
        for row in self.participants:
            if int(row.get("user_id") or 0) == int(user_id):
                status = str(row.get("membership_status") or "member")
                return {"chat_id": int(chat_id), "user_id": int(user_id),
                        "status": status,
                        "is_member": status not in ("left", "kicked"),
                        "source": "test", "generation": 0, "updated_at": 0}
        return None

    async def get_tg_identity(self, user_id):
        for row in self.participants:
            if int(row.get("user_id") or 0) == int(user_id):
                item = dict(row)
                item.setdefault("first_name", item.get("author_name", ""))
                item.setdefault("last_name", "")
                item.setdefault("username", "")
                return item
        return None

    async def find_tg_identities_by_username(self, username):
        token = str(username or "").lstrip("@").casefold()
        return [dict(row) for row in self.participants
                if token and str(row.get("username") or "").casefold() == token]

    async def find_tg_chat_identities_by_name(self, chat_id, name):
        token = " ".join(str(name or "").split()).casefold()
        out = []
        for row in self.participants:
            full = " ".join(str(row.get("author_name")
                                or row.get("first_name") or "").split())
            if full.casefold() == token:
                item = dict(row)
                item.setdefault("first_name", full)
                item.setdefault("last_name", "")
                out.append(item)
        return out

    async def upsert_tg_identity(self, *args, **kwargs):
        return None

    async def upsert_tg_membership(self, *args, **kwargs):
        return True


class _FakeProfileService:
    """Deterministic electorate for legacy address-resolution fixtures.

    Those tests exercise target resolution, not the participation source.  The
    engine now always requires a verified profile (no LLM planner/legacy
    shortcut), so the fake DB needs a concrete roster view.
    """

    async def profile(self, bot, *, chat_id, initiator_user_id,
                      target_user_id=None):
        return SimpleNamespace(
            eligible_voters=3, participant_count=4, confirmed_people=3,
            known_bots=1, voter_upper_bound=3, eligible_source="registry",
            data_quality="confirmed", confidence="high", unknown_reasons=(),
            active_votes=(), computed_at=0, window_days=30)


def _ref_payload(ref, *, duration=86400, **extra):
    body = {"capability": "mute", "duration_seconds": duration,
            "target_ref": ref, "needs_clarification": False}
    body.update(extra)
    return json.dumps(body)


@pytest.mark.asyncio
async def test_alias_resolves_target_without_reply(tmp_path, monkeypatch):
    from services.summary_aliases import AliasResolver

    async def _alias_resolver(chat_id):
        return AliasResolver({str(TARGET): "Лёха"})

    monkeypatch.setattr("services.summary_aliases.build_alias_resolver",
                        _alias_resolver)
    db = FakeParticipantsDb([
        {"user_id": TARGET, "author_name": "Алексей", "cnt": 4}])
    stack = _stack(
        tmp_path, llm_payload=_ref_payload("p1", target_mention="Лёха"),
        db=db)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёха на день", reply=None)
        assert outcome.status == STATUS_PREVIEW
        assert outcome.preview["intent"]["target_user_id"] == TARGET
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_history_name_resolves_target_when_no_aliases(tmp_path):
    db = FakeParticipantsDb([
        {"user_id": TARGET, "author_name": "Лёха", "cnt": 4}])
    stack = _stack(
        tmp_path, llm_payload=_ref_payload("p1", target_mention="Лёха"),
        db=db)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёха на день", reply=None)
        assert outcome.status == STATUS_PREVIEW
        assert outcome.preview["intent"]["target_user_id"] == TARGET
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_explicit_username_resolves_never_active_member_end_to_end(
        tmp_path):
    # MODERATION-MTPROTO-IDENTITY-01 §6/§8: an explicit @username known only
    # from MTProto must become a verified target and reach preview, even when
    # the participant never wrote a message and is absent from the roster.
    from services import participant_directory as pdir

    db = FakeParticipantsDb([])  # no activity at all
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 86400,
        "target_username": "leha", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload, db=db,
                   bot=FakeBot(usernames={TARGET: "leha"}))

    class _FakeMt:
        available = True

        def resolve_username(self, username):
            async def _go():
                return {"kind": "user", "user_id": TARGET,
                        "username": "leha", "first_name": "Лёха",
                        "last_name": "", "is_bot": False,
                        "access_hash": 1}
            return _go()

    pdir.set_runtime(pdir.ParticipantDirectory(
        db, bot=stack.bot, mtproto=_FakeMt()))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть @leha на день", reply=None)
        assert outcome.status == STATUS_PREVIEW
        assert outcome.preview["intent"]["target_user_id"] == TARGET
        assert outcome.preview["intent"]["target_username"] == "leha"
        assert "@leha" in outcome.text
        assert "У5005" not in outcome.text
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_explicit_username_outage_reports_reason_not_reask(tmp_path):
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    db = FakeParticipantsDb([])
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 86400,
        "target_username": "leha", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload, db=db)

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        db, bot=stack.bot, mtproto=_FakeMt()))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть @leha на день", reply=None)
        assert outcome.status == STATUS_CLARIFICATION
        assert "не удалось проверить участника" in outcome.question
        # The same stale username is not requested again as if it were valid.
        assert "Назовите @username" not in outcome.question
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_source_unavailable_status_survives_clarification_without_requery(
        tmp_path):
    # Live 2.58.321: the first answer said "не удалось проверить участника",
    # then a clarification turn replaced it with "Не нашёл участника" when the
    # identity source stayed unavailable.  The typed status must survive and
    # the same @username must not be queried twice.
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    payloads = [
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_username": "leha",
                    "needs_clarification": False}),
        # The model may repeat the same username in the clarification answer.
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_username": "leha",
                    "needs_clarification": False}),
    ]
    calls = {"n": 0}

    def dynamic(_messages):
        index = min(calls["n"], len(payloads) - 1)
        calls["n"] += 1
        return payloads[index]

    stack = _stack(tmp_path, llm_payload=dynamic)
    telegram_calls = {"n": 0}

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            telegram_calls["n"] += 1
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @leha на час", reply=None)
        assert first.status == STATUS_CLARIFICATION
        assert "не удалось проверить" in first.question
        # A clarification answer that does not change the target keeps the
        # same typed reason instead of turning it into "not found".
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="ну да, @leha", reply=None, session_id=first.session_id)
        assert second.status == STATUS_CLARIFICATION
        assert "не удалось проверить" in second.question
        assert "Не нашёл" not in second.question
        assert telegram_calls["n"] == 1   # the same username is not re-queried
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_source_unavailable_survives_mention_only_clarification(tmp_path):
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    payloads = [
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_username": "leha",
                    "needs_clarification": False}),
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_mention": "Леха", "needs_clarification": False}),
    ]
    calls = {"n": 0}

    def dynamic(_messages):
        index = min(calls["n"], len(payloads) - 1)
        calls["n"] += 1
        return payloads[index]

    stack = _stack(tmp_path, llm_payload=dynamic)
    telegram_calls = {"n": 0}

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            telegram_calls["n"] += 1
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @leha на час", reply=None)
        assert "не удалось проверить" in first.question
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="ну да, Леха", reply=None, session_id=first.session_id)
        assert second.status == STATUS_CLARIFICATION
        assert "не удалось проверить" in second.question
        assert "Не нашёл" not in second.question
        assert "Владельца чата" not in second.question
        assert telegram_calls["n"] == 1
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_source_unavailable_survives_reply_to_bot_question(tmp_path):
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    payloads = [
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_username": "leha",
                    "needs_clarification": False}),
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_ref": "reply", "target_mention": "Леха",
                    "needs_clarification": False}),
    ]
    calls = {"n": 0}

    def dynamic(_messages):
        index = min(calls["n"], len(payloads) - 1)
        calls["n"] += 1
        return payloads[index]

    stack = _stack(tmp_path, llm_payload=dynamic)
    bot_reply = mi.ReplyTarget(
        user_id=BOT_ID, username="permsoc_bot", name="Бот", message_id=77,
        is_bot=True)
    telegram_calls = {"n": 0}

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            telegram_calls["n"] += 1
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @leha на час", reply=None)
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="на час", reply=bot_reply, reply_is_current_card=True,
            session_id=first.session_id)
        assert second.status == STATUS_CLARIFICATION
        assert "не удалось проверить" in second.question
        assert "Не нашёл" not in second.question
        assert "Владельца чата" not in second.question
        assert telegram_calls["n"] == 1
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_matching_reply_restores_target_after_source_unavailable(
        tmp_path):
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    payloads = [
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_username": "leha",
                    "needs_clarification": False}),
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_ref": "reply", "target_mention": "Леха",
                    "needs_clarification": False}),
    ]
    calls = {"n": 0}

    def dynamic(_messages):
        index = min(calls["n"], len(payloads) - 1)
        calls["n"] += 1
        return payloads[index]

    stack = _stack(tmp_path, llm_payload=dynamic)
    live_reply = mi.ReplyTarget(
        user_id=TARGET, username="leha", name="Леха", message_id=88,
        is_bot=False)
    telegram_calls = {"n": 0}

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            telegram_calls["n"] += 1
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @leha на час", reply=None)
        assert first.status == STATUS_CLARIFICATION
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="вот он", reply=live_reply, session_id=first.session_id)
        assert second.status == STATUS_PREVIEW
        assert second.preview["intent"]["target_user_id"] == TARGET
        assert telegram_calls["n"] == 1
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_roster_ref_restores_target_after_source_unavailable(tmp_path):
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    payloads = [
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_username": "leha",
                    "needs_clarification": False}),
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_ref": "p1", "needs_clarification": False}),
    ]
    calls = {"n": 0}

    def dynamic(_messages):
        index = min(calls["n"], len(payloads) - 1)
        calls["n"] += 1
        return payloads[index]

    db = FakeParticipantsDb([
        {"user_id": TARGET, "author_name": "Леха", "cnt": 2}])
    stack = _stack(tmp_path, llm_payload=dynamic, db=db)
    telegram_calls = {"n": 0}

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            telegram_calls["n"] += 1
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        db, bot=stack.bot, mtproto=_FakeMt()))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @leha на час", reply=None)
        assert first.status == STATUS_CLARIFICATION
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="вот этот", reply=None, session_id=first.session_id)
        # A model ref alone is not identity evidence: source stays unavailable
        # and the target is not silently restored from the roster handle.
        assert second.status == STATUS_CLARIFICATION, second
        assert not (second.preview or {}).get("intent")
        assert telegram_calls["n"] == 1
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_source_unavailable_username_never_substitutes_mismatched_reply(
        tmp_path):
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_username": "alice", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload)

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @alice на час", reply=_reply(
                user_id=TARGET, username="bob", name="Боб"))
        assert outcome.status == STATUS_CLARIFICATION
        assert "alice" in outcome.question
        assert "ответь на" in outcome.question.lower()
        assert outcome.preview == {}
        # Bob must not become the target as a reply fallback.
        assert "боб" not in outcome.question.lower()
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_unknown_username_never_substitutes_mismatched_reply(tmp_path):
    from services import participant_directory as pdir

    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_username": "alice", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload)

    class _FakeMt:
        available = True

        async def resolve_username(self, username):
            return {"kind": "none", "username": ""}

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @alice на час", reply=_reply(
                user_id=TARGET, username="bob", name="Боб"))
        assert outcome.status == STATUS_CLARIFICATION
        assert "alice" in outcome.question
        assert "ответь на" in outcome.question.lower()
        assert outcome.preview == {}
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_source_unavailable_username_accepts_matching_reply(tmp_path):
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_username": "alice", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload,
                   bot=FakeBot(usernames={TARGET: "alice"}))

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @alice на час", reply=_reply(
                user_id=TARGET, username="alice", name="Алиса"))
        assert outcome.status == STATUS_PREVIEW
        assert outcome.preview["intent"]["target_user_id"] == TARGET
        assert "@alice" in outcome.text
        assert "У5005" not in outcome.text
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_mention_does_not_use_model_roster_ref_as_identity(tmp_path):
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "p1", "target_mention": "Алиса",
        "needs_clarification": False})
    db = FakeParticipantsDb([
        {"user_id": TARGET, "author_name": "Кэрол", "cnt": 2}])
    stack = _stack(tmp_path, llm_payload=payload, db=db)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить Алису на час", reply=None)
        assert outcome.status == STATUS_CLARIFICATION, outcome
        assert not (outcome.preview or {}).get("intent")
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_mention_uses_model_reply_ref_as_semantic_resolution(tmp_path):
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "reply", "target_mention": "Алиса",
        "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить Алису на час",
            reply=_reply(user_id=TARGET, username="bob", name="Боб"))
        assert outcome.status == STATUS_PREVIEW
        assert outcome.preview["intent"]["target_user_id"] == TARGET
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_mention_without_ref_does_not_use_unselected_reply(tmp_path):
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_mention": "Алиса", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить Алису на час",
            reply=_reply(user_id=TARGET, username="bob", name="Боб"))
        assert outcome.status == STATUS_CLARIFICATION
        assert outcome.preview == {}
        assert "ответь на" in outcome.question.lower()
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_matching_mention_with_reply_ref_reaches_preview(tmp_path):
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "reply", "target_mention": "Алиса",
        "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить Алису на час",
            reply=_reply(user_id=TARGET, username="alice", name="Алиса"))
        assert outcome.status == STATUS_PREVIEW
        assert outcome.preview["intent"]["target_user_id"] == TARGET
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unknown_username_asks_reply_without_repeating_instruction(tmp_path):
    from services import participant_directory as pdir

    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_username": "nobody_here", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload)

    class _FakeMt:
        available = True

        async def resolve_username(self, username):
            return {"kind": "none", "username": ""}

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @nobody_here на час", reply=None)
        assert outcome.status == STATUS_CLARIFICATION
        assert "nobody_here" in outcome.question
        assert "ответь на" in outcome.question.lower()
        assert "назовите @username" not in outcome.question.lower()
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_short_unknown_ref_does_not_fall_back_through_intake(tmp_path):
    db = FakeParticipantsDb([
        {"user_id": TARGET, "author_name": "Лёха",
         "username": "leha", "cnt": 4},
        {"user_id": 5006, "author_name": "Борис",
         "username": "boris", "cnt": 3},
    ])

    def dynamic(messages):
        text = str(messages[-1].get("content") or "")
        user_text = text.rsplit("Просьба пользователя:", 1)[-1]
        if "семёрка" in user_text:
            return _ref_payload("p7")
        return _ref_payload("p1", target_username="leha")

    stack = _stack(
        tmp_path, llm_payload=dynamic, db=db,
        bot=FakeBot(usernames={TARGET: "leha", 5006: "boris"},
                    names={TARGET: "Лёха", 5006: "Борис"}))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть @leha на день", reply=None)
        assert first.status == STATUS_PREVIEW
        assert first.preview["intent"]["target_user_id"] == TARGET

        # A hallucinated short ref must ask, not reuse the previous target.
        poisoned = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="нет, семёрка, на день", reply=None,
            session_id=first.session_id)
        assert poisoned.status == STATUS_CLARIFICATION
        # The invented ref is not a person; ask for the real identity instead
        # of reusing the previous target.
        assert "ник" in poisoned.question.lower() or "нашёл" in poisoned.question.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_cadence_overflow_is_rejected_before_payment(tmp_path):
    payload = json.dumps({
        "capability": "delete_new_messages", "duration_seconds": 3600,
        "cadence": 2 ** 63, "target_ref": "reply",
        "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="удаляй каждое N-е сообщение Лёхи час", reply=_reply())
        assert outcome.status == STATUS_CLARIFICATION
        assert "шаг" in outcome.question.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_model_wrong_target_can_be_corrected_by_user(tmp_path):
    other = 5006
    db = FakeParticipantsDb([
        {"user_id": TARGET, "author_name": "Лёха",
         "username": "leha", "cnt": 4},
        {"user_id": other, "author_name": "Борис",
         "username": "boris", "cnt": 3},
    ])

    def dynamic(messages):
        text = str(messages[-1].get("content") or "")
        user_text = text.rsplit("Просьба пользователя:", 1)[-1]
        if "борис" in user_text.lower():
            return _ref_payload("p2", target_username="boris")
        return _ref_payload("p1", target_username="leha")

    stack = _stack(
        tmp_path, llm_payload=dynamic, db=db,
        bot=FakeBot(usernames={TARGET: "leha", other: "boris"},
                    names={TARGET: "Лёха", other: "Борис"}))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть @leha на день", reply=None)
        assert first.preview["intent"]["target_user_id"] == TARGET

        corrected = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Нет, @boris на день", reply=None,
            session_id=first.session_id)
        assert corrected.status == STATUS_PREVIEW
        assert corrected.preview["intent"]["target_user_id"] == other

        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=corrected.session_id,
            expected_fingerprint=corrected.preview["fingerprint"])
        order = stack.orders.store.get(confirmed.order_id)
        assert order.quote.terms["params"]["target_user_id"] == other
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_protected_corrected_target_never_creates_order(tmp_path):
    admin = 5006
    db = FakeParticipantsDb([
        {"user_id": TARGET, "author_name": "Лёха",
         "username": "leha", "cnt": 4},
        {"user_id": admin, "author_name": "Борис",
         "username": "boris", "cnt": 3},
    ])

    def dynamic(messages):
        text = str(messages[-1].get("content") or "")
        user_text = text.rsplit("Просьба пользователя:", 1)[-1]
        if "борис" in user_text.lower():
            return _ref_payload("p2", target_username="boris")
        return _ref_payload("p1", target_username="leha")

    stack = _stack(
        tmp_path, llm_payload=dynamic, db=db,
        bot=FakeBot(statuses={admin: "administrator"},
                    usernames={TARGET: "leha", admin: "boris"},
                    names={TARGET: "Лёха", admin: "Борис"}))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть @leha на день", reply=None)
        assert first.status == STATUS_PREVIEW
        blocked = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Нет, @boris на день", reply=None,
            session_id=first.session_id)
        assert blocked.status == STATUS_CLARIFICATION
        assert "нельзя" in blocked.question.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_established_target_is_not_reasked_for_duration(tmp_path):
    db = FakeParticipantsDb([
        {"user_id": TARGET, "author_name": "Лёха",
         "username": "leha", "cnt": 4}])
    calls = {"count": 0}

    def dynamic(messages):
        calls["count"] += 1
        if calls["count"] == 1:
            return json.dumps({"capability": "mute",
                               "target_username": "leha"})
        return json.dumps({"capability": "mute", "duration_seconds": 86400})

    stack = _stack(
        tmp_path, llm_payload=dynamic, db=db,
        bot=FakeBot(usernames={TARGET: "leha"},
                    names={TARGET: "Лёха"}))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть @leha", reply=None)
        assert first.status == STATUS_CLARIFICATION
        assert "срок" in first.question.lower()

        refined = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="на день", reply=None, session_id=first.session_id)
        assert refined.status == STATUS_PREVIEW
        assert refined.preview["intent"]["target_user_id"] == TARGET
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_missing_target_does_not_reask_a_known_term(tmp_path):
    """Live «замуть на час»: the term is known, only the addressee is missing.

    ``missing_parameters`` is the shared reason for every absent field, so the
    clarification must read the real missing tuple: a target-only miss asks
    for the addressee and nothing else, while a missing term (and a request
    missing both) still asks for the term.
    """
    term_known = json.dumps({
        "capability": "mute", "duration_seconds": 86_400,
        "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=term_known)
    try:
        target_only = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Замуть на час", reply=None)
        assert target_only.status == STATUS_CLARIFICATION, target_only
        assert "кого замутить" in target_only.question.lower()
        assert "@username" in target_only.question.lower()
        assert "срок" not in target_only.question.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)

    term_missing = json.dumps({
        "capability": "mute", "needs_clarification": False})
    duration_only = _stack(tmp_path / "duration", llm_payload=term_missing)
    try:
        asks_term = await duration_only.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Замуть Лёху", reply=_reply())
        assert asks_term.status == STATUS_CLARIFICATION, asks_term
        assert "на какой срок" in asks_term.question.lower()
        assert "кого замутить" not in asks_term.question.lower()
        assert duration_only.orders.store.list_by_user(BUYER) == []
    finally:
        _close(duration_only)

    both_missing = _stack(tmp_path / "both", llm_payload=term_missing)
    try:
        asks_both = await both_missing.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Замуть кого-нибудь", reply=None)
        assert asks_both.status == STATUS_CLARIFICATION, asks_both
        assert "на какой срок" in asks_both.question.lower()
        assert ("ник" in asks_both.question.lower()
                or "ответь на" in asks_both.question.lower())
        assert both_missing.orders.store.list_by_user(BUYER) == []
    finally:
        _close(both_missing)


@pytest.mark.asyncio
async def test_confirm_revalidates_target_membership(tmp_path):
    bot = FakeBot()
    stack = _stack(tmp_path, bot=bot)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        bot.statuses[TARGET] = "left"
        outcome = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert outcome.status == STATUS_CLARIFICATION
        assert "не в чате" in outcome.question.lower()
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


# ── Mini App endpoints ────────────────────────────────────────────────────
def _init_data(user_id: int) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHkFg",
        "user": json.dumps({"id": user_id, "first_name": "U",
                            "username": "u"}, separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", TEST_TOKEN.encode(),
                      hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc}"


def _headers(user_id: int, chat_id: int = CHAT) -> dict:
    return {"X-Telegram-Init-Data": _init_data(user_id),
            "X-Chat-Id": str(chat_id)}


class _Cache:
    is_initialized = True
    pg_available = False

    def get_role(self, telegram_id: int):
        return "user"

    def get_permissions(self, role_name: str):
        return None

    def get_permissions_by_telegram_id(self, telegram_id: int):
        return None

    def roles(self):
        return {}


@pytest.fixture
def web(tmp_path, monkeypatch):
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))
    stack = _stack(tmp_path)
    handlers_shop.setup_shop(stack.service)
    handlers_shop_votes.setup_shop_votes(intake=stack.intake, lifecycle=None)
    with TestClient(create_app(_Cache())) as client:
        client.stack = stack
        yield client
    handlers_shop.setup_shop(None)
    handlers_shop_votes.setup_shop_votes(intake=None, lifecycle=None)
    _close(stack)


def test_web_describe_confirm_cancel_and_isolation(web):
    stack = web.stack
    described = web.post("/api/shop/describe", headers=_headers(BUYER),
                         json={"product_key": "moderation",
                               "text": "Заткнуть Лёху на день"})
    assert described.status_code == 200, described.text
    body = described.json()
    assert body["status"] == STATUS_CLARIFICATION
    assert "ответь на" in body["message"].lower()
    assert "назовите @username" not in body["message"].lower()

    # Чужой пользователь не видит и не подтверждает чужой сеанс.
    session_id = body["session_id"]
    foreign = web.get(f"/api/shop/session/{session_id}",
                      headers=_headers(OTHER))
    assert foreign.status_code == 200
    assert foreign.json()["status"] == "not_found"
    denied = web.post("/api/shop/confirm", headers=_headers(OTHER),
                      json={"session_id": session_id})
    assert denied.json()["status"] == STATUS_NOT_OWNER

    # Ручная форма checkout для модерации заменена семантическим вводом.
    legacy = web.post("/api/shop/checkout", headers=_headers(BUYER),
                      json={"product_key": "moderation",
                            "target": {"action": "mute", "target_user_id": 5}})
    assert legacy.json()["status"] == "semantic_intake_required"
    assert stack.orders.store.list_by_user(BUYER) == []


def test_web_free_personality_vote_confirm_without_invoice(web):
    stack = web.stack
    # price=75 в этом стенде, поэтому проверяем платный preview→invoice путь
    # и отдельно бесплатный подтверждён в unit-тесте выше.
    described = web.post("/api/shop/describe", headers=_headers(BUYER),
                         json={"product_key": "personality_vote",
                               "text": "Более спокойная и ироничная личность"})
    body = described.json()
    assert body["status"] == STATUS_PREVIEW, body
    assert "Предложение новой личности" in body["message"]
    confirmed = web.post("/api/shop/confirm", headers=_headers(BUYER),
                         json={"session_id": body["session_id"],
                               "fingerprint": body["preview"]["fingerprint"]})
    assert confirmed.json()["status"] == STATUS_PURCHASED
    assert confirmed.json()["invoice_sent"] is True
    assert len(stack.bot.invoices) == 1

    cancelled = web.post("/api/shop/cancel", headers=_headers(BUYER),
                         json={"session_id": body["session_id"]})
    assert cancelled.json()["status"] == STATUS_PURCHASED
    assert "уже создан" in cancelled.json()["message"]


@pytest.fixture
def web_targets(tmp_path, monkeypatch):
    """Mini App stack whose roster has two real same-price targets (p1/p2)."""
    monkeypatch.setattr(deps_mod, "settings",
                        types.SimpleNamespace(API_TOKEN=TEST_TOKEN))

    def payload(messages):
        text = str(messages[-1].get("content") or "")
        is_boris = "boris" in text.lower()
        return json.dumps({
            "capability": "mute", "duration_seconds": 86400,
            "target_ref": "p2" if is_boris else "p1",
            "target_username": "boris" if is_boris else "leha",
            "needs_clarification": False})

    db = FakeParticipantsDb([
        {"user_id": TARGET, "author_name": "Лёха",
         "username": "leha", "cnt": 4},
        {"user_id": 5006, "author_name": "Борис",
         "username": "boris", "cnt": 3},
    ])
    stack = _stack(
        tmp_path, llm_payload=payload, db=db,
        bot=FakeBot(usernames={TARGET: "leha", 5006: "boris"},
                    names={TARGET: "Лёха", 5006: "Борис"}))
    handlers_shop.setup_shop(stack.service)
    handlers_shop_votes.setup_shop_votes(intake=stack.intake, lifecycle=None)
    with TestClient(create_app(_Cache())) as client:
        client.stack = stack
        yield client
    handlers_shop.setup_shop(None)
    handlers_shop_votes.setup_shop_votes(intake=None, lifecycle=None)
    _close(stack)


def _web_preview(web, text: str, session_id: str = "") -> dict:
    body = {"product_key": "moderation", "text": text}
    if session_id:
        body["session_id"] = session_id
    described = web.post("/api/shop/describe", headers=_headers(BUYER),
                         json=body)
    assert described.status_code == 200, described.text
    payload = described.json()
    assert payload["status"] == STATUS_PREVIEW, payload
    return payload


def _web_confirm(web, session_id: str, fingerprint: str | None,
                 *, user_id: int = BUYER) -> dict:
    body = {"session_id": session_id}
    if fingerprint is not None:
        body["fingerprint"] = fingerprint
    confirmed = web.post("/api/shop/confirm", headers=_headers(user_id),
                         json=body)
    assert confirmed.status_code == 200, confirmed.text
    return confirmed.json()


def test_web_confirm_missing_fingerprint_refreshes_without_charge(web_targets):
    """A Mini App confirm without the shown material version must not buy."""
    stack = web_targets.stack
    preview = _web_preview(web_targets, "замуть @leha на день")

    refused = _web_confirm(web_targets, preview["session_id"], None)
    assert refused["status"] == STATUS_PREVIEW, refused
    assert refused["refreshed"] is True
    assert refused["preview"]["fingerprint"]
    assert "изменились" in refused["message"].lower()
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    # The refreshed card can be confirmed explicitly, exactly once.
    confirmed = _web_confirm(web_targets, preview["session_id"],
                             refused["preview"]["fingerprint"])
    assert confirmed["status"] == STATUS_PURCHASED, confirmed
    orders = stack.orders.store.list_by_user(BUYER)
    assert len(orders) == 1
    assert orders[0].quote.terms["params"]["target_user_id"] == TARGET
    assert len(stack.bot.invoices) == 1


def test_web_confirm_same_price_target_edit_requires_fresh_fingerprint(
        web_targets):
    """An old Mini App button cannot approve a changed target at same price."""
    stack = web_targets.stack
    first = _web_preview(web_targets, "замуть @leha на день")
    old_fp = first["preview"]["fingerprint"]

    edited = _web_preview(web_targets, "Нет, @boris на день",
                          first["session_id"])
    new_fp = edited["preview"]["fingerprint"]
    assert edited["preview"]["price_xtr"] == first["preview"]["price_xtr"] == 75
    assert edited["preview"]["intent"]["target_user_id"] == 5006
    assert new_fp != old_fp

    stale = _web_confirm(web_targets, first["session_id"], old_fp)
    assert stale["status"] == STATUS_PREVIEW, stale
    assert stale["refreshed"] is True
    assert "изменились" in stale["message"].lower()
    assert stale["preview"]["fingerprint"] == new_fp
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    confirmed = _web_confirm(web_targets, first["session_id"], new_fp)
    assert confirmed["status"] == STATUS_PURCHASED, confirmed
    orders = stack.orders.store.list_by_user(BUYER)
    assert len(orders) == 1
    assert orders[0].quote.terms["params"]["target_user_id"] == 5006
    assert len(stack.bot.invoices) == 1


def test_web_confirm_wrong_fingerprint_refreshes_without_charge(web_targets):
    stack = web_targets.stack
    preview = _web_preview(web_targets, "замуть @leha на день")
    refused = _web_confirm(web_targets, preview["session_id"],
                           "deadbeef1234")
    assert refused["status"] == STATUS_PREVIEW, refused
    assert refused["refreshed"] is True
    assert refused["preview"]["fingerprint"] != "deadbeef1234"
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []


def test_web_confirm_foreign_session_cannot_use_the_fingerprint(web_targets):
    stack = web_targets.stack
    preview = _web_preview(web_targets, "замуть @leha на день")
    fingerprint = preview["preview"]["fingerprint"]

    denied = _web_confirm(web_targets, preview["session_id"], fingerprint,
                          user_id=OTHER)
    assert denied["status"] == STATUS_NOT_OWNER, denied
    assert stack.orders.store.list_by_user(OTHER) == []
    assert stack.bot.invoices == []

    # The owner's card remains valid and confirms exactly once.
    confirmed = _web_confirm(web_targets, preview["session_id"], fingerprint)
    assert confirmed["status"] == STATUS_PURCHASED, confirmed
    assert len(stack.orders.store.list_by_user(BUYER)) == 1
    assert len(stack.bot.invoices) == 1
def test_web_stale_confirm_refreshes_via_describe_with_current_price(web):
    """Real server path: a stale token never buys and shows current terms."""
    stack = web.stack
    text = "Более спокойная и ироничная личность"
    described = web.post(
        "/api/shop/describe", headers=_headers(BUYER),
        json={"product_key": "personality_vote", "text": text})
    first = described.json()
    assert first["status"] == STATUS_PREVIEW, first
    session_id = first["session_id"]
    old_fp = first["preview"]["fingerprint"]
    old_price = first["preview"]["price_xtr"]
    assert old_price > 0

    # A real material change between the shown card and confirm.
    stack.catalog._settings.values[
        "shop.products.personality_vote.price_xtr"] = old_price + 25

    stale = web.post("/api/shop/confirm", headers=_headers(BUYER),
                     json={"session_id": session_id,
                           "fingerprint": old_fp})
    stale_body = stale.json()
    # The canonical endpoint returns the current preview with a new token and
    # creates no order/invoice; the shown material must never be charged as-is.
    assert stale_body["status"] == STATUS_PREVIEW, stale_body
    assert stale_body.get("refreshed") is True
    assert stale_body["preview"]["price_xtr"] == old_price + 25
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    # Re-running the same durable session through describe returns the same
    # current server preview and token (the web client refresh path).
    refreshed = web.post(
        "/api/shop/describe", headers=_headers(BUYER),
        json={"product_key": "personality_vote", "text": text,
              "session_id": session_id})
    fresh = refreshed.json()
    assert fresh["status"] == STATUS_PREVIEW, fresh
    assert fresh["preview"]["price_xtr"] == old_price + 25
    new_fp = fresh["preview"]["fingerprint"]
    assert new_fp and new_fp != old_fp

    confirmed = web.post("/api/shop/confirm", headers=_headers(BUYER),
                         json={"session_id": session_id,
                               "fingerprint": new_fp})
    confirmed_body = confirmed.json()
    assert confirmed_body["status"] == STATUS_PURCHASED, confirmed_body
    assert confirmed_body["invoice_sent"] is True
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[-1]["prices"][0].amount == old_price + 25


def test_web_intake_unavailable_message_keeps_no_debit():
    from web.api import shop_votes as web_votes
    message = web_votes._UNAVAILABLE["message"]
    assert "Магазин временно недоступен" in message
    assert "не списан" not in message.lower()


def test_web_free_stale_confirm_refreshes_via_describe(web):
    """Free stale confirm refreshes the same session and stays free."""
    stack = web.stack
    stack.catalog._settings.values[
        "shop.products.personality_vote.price_xtr"] = 0
    text = "Более спокойная и ироничная личность"
    described = web.post(
        "/api/shop/describe", headers=_headers(BUYER),
        json={"product_key": "personality_vote", "text": text})
    first = described.json()
    assert first["status"] == STATUS_PREVIEW, first
    assert first["preview"]["free"] is True
    session_id = first["session_id"]
    old_fp = first["preview"]["fingerprint"]

    stale = web.post("/api/shop/confirm", headers=_headers(BUYER),
                     json={"session_id": session_id,
                           "fingerprint": "stale-free-token"})
    stale_body = stale.json()
    # The canonical endpoint refreshes the same durable session; a stale free
    # token still creates no order/invoice and demands a fresh confirmation.
    assert stale_body["status"] == STATUS_PREVIEW, stale_body
    assert stale_body.get("refreshed") is True
    assert stale_body["preview"]["free"] is True
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    refreshed = web.post(
        "/api/shop/describe", headers=_headers(BUYER),
        json={"product_key": "personality_vote", "text": text,
              "session_id": session_id})
    fresh = refreshed.json()
    assert fresh["status"] == STATUS_PREVIEW, fresh
    assert fresh["preview"]["free"] is True
    # Unchanged material keeps the same token; the point is that a free stale
    # confirm can refresh the same session without an order or a paid leak.
    assert fresh["preview"]["fingerprint"]


def test_web_confirm_uses_the_displayed_material_fingerprint(web):
    """A stale Mini App token cannot create an order; the shown one can."""
    stack = web.stack
    described = web.post(
        "/api/shop/describe", headers=_headers(BUYER),
        json={"product_key": "personality_vote",
              "text": "Более спокойная и ироничная личность"})
    body = described.json()
    assert body["status"] == STATUS_PREVIEW, body
    fingerprint = body["preview"]["fingerprint"]
    assert fingerprint, "preview must expose its material token"
    session_id = body["session_id"]

    stale = web.post("/api/shop/confirm", headers=_headers(BUYER),
                     json={"session_id": session_id,
                           "fingerprint": "stale-token"})
    stale_body = stale.json()
    # The merged server refreshes the shown card instead of dead-ending; an
    # old token still creates no order/invoice and demands a fresh confirm.
    assert stale_body["status"] == STATUS_PREVIEW, stale_body
    assert stale_body.get("refreshed") is True
    assert stale_body["preview"]["fingerprint"]
    assert stack.orders.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    confirmed = web.post("/api/shop/confirm", headers=_headers(BUYER),
                         json={"session_id": session_id,
                               "fingerprint": stale_body["preview"]["fingerprint"]})
    confirmed_body = confirmed.json()
    assert confirmed_body["status"] == STATUS_PURCHASED, confirmed_body
    assert confirmed_body["invoice_sent"] is True


# ── idempotency / freshness / cleanup (B3) ────────────────────────────────
@pytest.mark.asyncio
async def test_concurrent_confirm_creates_exactly_one_order(tmp_path):
    import asyncio

    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        original = stack.intake._service.start_purchase

        async def slow_start(*args, **kwargs):
            # Реалистичный yield (invoice/sqlite) между claim и созданием.
            await asyncio.sleep(0.05)
            return await original(*args, **kwargs)

        stack.intake._service.start_purchase = slow_start
        results = await asyncio.gather(*[
            stack.intake.confirm(user_id=BUYER, chat_id=CHAT,
                                 session_id=preview.session_id,
                                 expected_fingerprint=preview.preview["fingerprint"])
            for _ in range(5)])
        orders = stack.orders.store.list_by_user(BUYER)
        assert len(orders) == 1, [o.order_id for o in orders]
        assert len(stack.bot.invoices) == 1
        assert sum(1 for r in results if r.status == STATUS_PURCHASED) >= 1
        # Проигравшие конкурента не создают второй заказ/счёт.
        assert all(r.status in (STATUS_PURCHASED, "error") for r in results)
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_concurrent_cancel_and_describe_do_not_break_claim(tmp_path):
    import asyncio

    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        original = stack.intake._service.start_purchase
        gate = asyncio.Event()

        async def gated_start(*args, **kwargs):
            gate.set()
            await asyncio.sleep(0.05)
            return await original(*args, **kwargs)

        stack.intake._service.start_purchase = gated_start
        confirm = asyncio.create_task(stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"]))
        await gate.wait()
        cancel = await stack.intake.cancel(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id)
        described = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply(),
            session_id=preview.session_id)
        outcome = await confirm
        assert outcome.status == STATUS_PURCHASED
        assert cancel.status == STATUS_ERROR
        assert "обрабатывается" in cancel.text
        assert described.status in (STATUS_ERROR, STATUS_PURCHASED)
        assert len(stack.orders.store.list_by_user(BUYER)) == 1
        assert len(stack.bot.invoices) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_price_change_between_preview_and_confirm_blocks_purchase(
        tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        stack.catalog._settings.values[
            "shop.products.moderation.price_xtr"] = 90
        outcome = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert outcome.status == STATUS_UNAVAILABLE
        assert "Цена изменилась" in outcome.text
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


# ---------------------------------------------------------------------------
# editable pre-confirmation (owner directive §6)
# ---------------------------------------------------------------------------
def _tier(duration, price, label=""):
    return {"duration_seconds": duration, "price_xtr": price,
            "label": label or f"{duration}s"}


@pytest.mark.asyncio
async def test_edit_addressee_keeps_action_and_term_and_reverifies_target(
        tmp_path):
    def dynamic(messages):
        return json.dumps({"capability": "mute", "duration_seconds": 86400,
                           "target_ref": "reply",
                           "needs_clarification": False})

    stack = _stack(tmp_path, llm_payload=dynamic,
                   bot=FakeBot(usernames={6006: "alina"}))
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="нет, Алину",
            reply=_reply(user_id=6006, message_id=88, username="alina",
                         name="Алина"))
        assert edited.status == STATUS_PREVIEW
        assert edited.session_id == preview.session_id
        assert edited.text.startswith("Замутить @alina на 1 день?")
        assert "@alina" in edited.text
        assert "Действие:" not in edited.text
        assert "Срок действия:" not in edited.text
        assert edited.preview["price_xtr"] == 75
        assert edited.preview["fingerprint"] != preview.preview["fingerprint"]
        assert stack.orders.store.list_by_user(BUYER) == []
        stored = stack.vote_store.session(preview.session_id)
        assert stored.intent["params"]["target_user_id"] == 6006
        assert stored.revision > 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_duration_recomputes_price_and_old_fingerprint_is_rejected(
        tmp_path):
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "reply", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload,
                   tiers=[_tier(3600, 50), _tier(7200, 90)])
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на час", reply=_reply())
        assert preview.preview["price_xtr"] == 50
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=7200)
        assert edited.status == STATUS_PREVIEW
        assert edited.preview["price_xtr"] == 90
        assert "2 ч" in edited.text
        # The card showing 50 ★ can no longer confirm the 90 ★ proposal.
        stale = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert stale.status == STATUS_UNAVAILABLE
        assert stale.reason == "preview_changed"
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        # The refreshed card confirms exactly the shown term/price.
        fresh = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=edited.preview["fingerprint"])
        assert fresh.status == STATUS_PURCHASED
        assert len(stack.bot.invoices) == 1
        assert stack.bot.invoices[0]["prices"][0].amount == 90
        order = stack.orders.store.get(fresh.order_id)
        assert order.quote.duration_seconds == 7200
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_action_revalidates_incompatible_target_and_asks_only_it(
        tmp_path):
    delete_json = json.dumps({
        "capability": "delete_message", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=delete_json)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Удали это сообщение", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        assert "Удалить сообщение" in preview.text
        # delete_message does not carry a verified target user, so switching
        # to mute must ask for the addressee instead of inventing identity.
        need_target = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="action", capability="mute")
        assert need_target.status == STATUS_CLARIFICATION
        assert "target" in need_target.missing
        # The switch also left the term unset; both genuinely missing fields
        # are asked, identity is never invented.
        asked = need_target.question.lower()
        assert "ответь на" in asked
        assert "на какой срок" in asked
        assert "какое действие" not in asked
        assert stack.orders.store.list_by_user(BUYER) == []
        # Only the missing parameter is supplied; the chosen action survives.
        after_target = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", reply=_reply())
        assert after_target.status == STATUS_CLARIFICATION
        assert "duration" in after_target.missing
        assert "на какой срок" in after_target.question.lower()
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=3600)
        assert edited.status == STATUS_PREVIEW
        assert edited.text.startswith("Замутить @u5005 на 1 час?")
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_conflicting_active_service_invalidates_previous_preview(
        tmp_path):
    class ToggleVote:
        available = True

        async def available(self, chat_id):
            return self.available

    stack = _stack(tmp_path)
    vote = ToggleVote()
    stack.service.context_provider._votes = vote
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        vote.available = False
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=7200)
        assert edited.status == STATUS_UNAVAILABLE
        assert stack.orders.store.list_by_user(BUYER) == []
        stale = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert stale.status == STATUS_UNAVAILABLE
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_personality_vote_proposal_keeps_single_session(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="personality_vote",
            text="Сделай бота пиратом")
        assert preview.status == STATUS_PREVIEW
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="proposal", text="Сделай бота добрым капитаном")
        assert edited.status == STATUS_PREVIEW
        assert edited.session_id == preview.session_id
        assert "добрым капитаном" in edited.text
        assert edited.preview["fingerprint"] != preview.preview["fingerprint"]
        assert stack.orders.store.list_by_user(BUYER) == []
        stored = stack.vote_store.session(preview.session_id)
        assert "добрым капитаном" in stored.proposal_text
        assert stored.revision > 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_published_proposal_is_immutable(tmp_path):
    stack = _stack(tmp_path, price=0)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED
        stored_before = stack.vote_store.session(preview.session_id)
        attempt = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", reply=_reply(user_id=6006, message_id=88,
                                         username="alina", name="Алина"))
        assert attempt.status == STATUS_PURCHASED
        assert "уже опубликовано" in attempt.text
        stored_after = stack.vote_store.session(preview.session_id)
        assert stored_after.state == stored_before.state
        assert stored_after.proposal_text == stored_before.proposal_text
        assert len(stack.orders.store.list_by_user(BUYER)) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_cancel_after_edit_creates_no_order_or_charge(tmp_path):
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_ref": "reply", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload,
                   tiers=[_tier(3600, 50), _tier(7200, 90)])
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=7200)
        assert edited.status == STATUS_PREVIEW
        cancelled = await stack.intake.cancel(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id)
        assert cancelled.status == "cancelled"
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


def _gate_edit_offer(stack, duration):
    entered = asyncio.Event()
    release = asyncio.Event()
    original = stack.intake._offer

    async def gated(**kwargs):
        if (kwargs.get("duration_seconds") == duration
                and not entered.is_set()):
            entered.set()
            await release.wait()
        return await original(**kwargs)

    stack.intake._offer = gated
    return entered, release


@pytest.mark.asyncio
async def test_edit_vs_confirm_cas_prevents_second_order(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        entered, release = _gate_edit_offer(stack, 7200)
        edit = asyncio.create_task(stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=7200))
        await asyncio.wait_for(entered.wait(), timeout=2)
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED
        assert len(stack.orders.store.list_by_user(BUYER)) == 1
        assert len(stack.bot.invoices) == 1
        release.set()
        late = await asyncio.wait_for(edit, timeout=2)
        # The in-flight edit lost the CAS and must not reopen the purchase.
        assert late.status in (STATUS_PURCHASED, STATUS_ERROR)
        assert stack.vote_store.session(preview.session_id).state \
            == votes.SESSION_PURCHASED
        assert len(stack.orders.store.list_by_user(BUYER)) == 1
        assert len(stack.bot.invoices) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_edit_vs_cancel_cas_keeps_the_draft_cancelled(tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        entered, release = _gate_edit_offer(stack, 7200)
        edit = asyncio.create_task(stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=7200))
        await asyncio.wait_for(entered.wait(), timeout=2)
        cancelled = await stack.intake.cancel(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id)
        assert cancelled.status == "cancelled"
        release.set()
        late = await asyncio.wait_for(edit, timeout=2)
        assert late.status == "cancelled"
        assert stack.vote_store.session(preview.session_id).state \
            == votes.SESSION_CANCELLED
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_refresh_preview_reoffers_current_price_and_fingerprint(
        tmp_path):
    stack = _stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на день", reply=_reply())
        stack.catalog._settings.values[
            "shop.products.moderation.price_xtr"] = 90
        refreshed = await stack.intake.refresh_preview(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id)
        assert refreshed.status == STATUS_PREVIEW
        assert refreshed.preview["price_xtr"] == 90
        assert refreshed.preview["fingerprint"] \
            != preview.preview["fingerprint"]
        assert "90 ★" in refreshed.text
        stale = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert stale.status == STATUS_UNAVAILABLE
        assert stack.orders.store.list_by_user(BUYER) == []
        fresh = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=refreshed.preview["fingerprint"])
        assert fresh.status == STATUS_PURCHASED
        assert stack.bot.invoices[0]["prices"][0].amount == 90
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_personality_vote_uses_selected_tier_and_can_edit_term(
        tmp_path):
    stack = _stack(tmp_path, vote_tiers=[_tier(3600, 50),
                                         _tier(604800, 300)])
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="personality_vote",
            text="Сделай бота пиратом", duration_seconds=604800)
        assert preview.status == STATUS_PREVIEW
        assert "7 сут" in preview.text
        assert "300 ★" in preview.text
        field_ids = [item["id"] for item in preview.preview["fields"]]
        assert "duration" in field_ids
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=3600)
        assert edited.status == STATUS_PREVIEW
        assert "1 ч" in edited.text
        assert "50 ★" in edited.text
        stale = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert stale.status == STATUS_UNAVAILABLE
        fresh = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=edited.preview["fingerprint"])
        assert fresh.status == STATUS_PURCHASED
        assert stack.bot.invoices[0]["prices"][0].amount == 50
        order = stack.orders.store.get(fresh.order_id)
        assert order.quote.duration_seconds == 3600
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_expired_sessions_are_closed_and_purged(tmp_path):
    stack = _stack(tmp_path)
    try:
        now = int(NOW.timestamp())
        for sid, state in (("s-old", votes.SESSION_PREVIEW),
                           ("s-claim", votes.SESSION_PURCHASING)):
            session = votes.CheckoutSession(
                session_id=sid, user_id=BUYER, chat_id=CHAT,
                product_key="moderation", state=state,
                proposal_text="старое", expires_at=now - 10,
                created_at=now - 20, updated_at=now - 20)
            assert stack.vote_store.create_session(session)
        # Таймер ожидания закрывает collecting/preview, но не реально
        # выполняющуюся серверную покупку (purchasing).
        assert stack.vote_store.expire_sessions(now) == 1
        assert stack.vote_store.session("s-old").state \
            == votes.SESSION_EXPIRED
        assert stack.vote_store.session("s-claim").state \
            == votes.SESSION_PURCHASING
        assert stack.vote_store.purge_sessions(now + 1) == 1
        assert stack.vote_store.session("s-old") is None
        assert stack.vote_store.session("s-claim").state \
            == votes.SESSION_PURCHASING
    finally:
        _close(stack)


# ── duration refusal texts reflect the live configured range ───────────────

def _mute_payload(seconds: int) -> str:
    # The mention must identify a real candidate: ADDRESSEE-RESOLUTION-01 asks
    # (target_unresolved) for an unresolved display name instead of falling
    # back to the reply author, and this test is about the duration refusal.
    return json.dumps({
        "capability": "mute", "duration_seconds": int(seconds),
        "target_mention": "Лёха", "needs_clarification": False})


@pytest.mark.asyncio
@pytest.mark.parametrize("seconds", [20, 30])
async def test_short_duration_refusal_states_configured_minimum(
        tmp_path, seconds):
    stack = _stack(tmp_path, llm_payload=_mute_payload(seconds))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху ненадолго", reply=_reply())
        assert outcome.status == STATUS_CLARIFICATION
        # Catalog minimum is 60 s (safe 30 s margin above Telegram's floor).
        assert "1 мин" in outcome.question
        assert "7 дней" not in outcome.question
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_long_duration_refusal_states_platform_maximum(tmp_path):
    stack = _stack(tmp_path, llm_payload=_mute_payload(400 * 86400))
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на 400 дней", reply=_reply())
        assert outcome.status == STATUS_CLARIFICATION
        assert "366 дн" in outcome.question
        assert "7 дней" not in outcome.question
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)

@pytest.mark.asyncio
async def test_missing_exact_tier_warns_with_nearest_and_real_options(tmp_path):
    """Owner 2026-12-08: explicit nearest warning + real editable terms."""
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 7200,
        "target_ref": "reply", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload,
                   tiers=[_tier(3600, 50), _tier(6 * 3600, 90)])
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Заткнуть Лёху на два часа", reply=_reply())
        assert outcome.status == STATUS_CLARIFICATION
        assert "Тарифа на 2 ч нет." in outcome.question
        # 1h is nearer than 6h; its real single price is named explicitly.
        assert "1 ч" in outcome.question
        assert "50 ★" in outcome.question
        options = outcome.preview.get("duration_options") or []
        assert {int(item.get("seconds") or 0) for item in options} >= {
            3600, 6 * 3600}
        wait = outcome.preview.get("tier_wait") or {}
        assert int(wait.get("chosen_duration_seconds") or 0) == 3600
        assert int(wait.get("deadline_epoch") or 0) > int(NOW.timestamp())
        # No charge/order before the editable window actually resolves.
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        stored = stack.vote_store.session(outcome.session_id)
        assert stored is not None and stored.question == outcome.question
        # The requested term is kept as the user's intent; it is not replaced
        # by a neighbouring tariff and no order exists yet.
        assert stored.intent.get("duration_seconds") == 7200
        assert stored.intent.get("params", {}).get("duration_seconds") == 7200
    finally:
        _close(stack)

@pytest.mark.asyncio
async def test_conditional_media_delete_is_explicit_before_purchase(tmp_path):
    """§7: "only photos" is shown as a condition, never widened to all."""
    payload = json.dumps({
        "capability": "delete_new_messages", "duration_seconds": 3600,
        "cadence": 1, "match_media": "photo", "target_ref": "reply",
        "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload, tiers=[_tier(3600, 50)])
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Удаляй его сообщения с фотографиями сутки",
            reply=_reply())
        assert outcome.status == STATUS_PREVIEW
        assert "только фото" in outcome.text
        assert outcome.preview["intent"]["match_media"] == "photo"
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)

@pytest.mark.asyncio
async def test_editing_term_keeps_conditional_delete_filter(tmp_path):
    """A duration edit must not silently widen "only photos" to all messages."""
    payload = json.dumps({
        "capability": "delete_new_messages", "duration_seconds": 3600,
        "cadence": 1, "match_media": "photo", "target_ref": "reply",
        "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload,
                   tiers=[_tier(3600, 50), _tier(7200, 90)])
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Удаляй его фото в течение часа", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="duration", duration_seconds=7200)
        assert edited.status == STATUS_PREVIEW
        assert "только фото" in edited.text
        assert edited.preview["intent"]["match_media"] == "photo"
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)

@pytest.mark.asyncio
async def test_periodic_moderation_preview_shows_schedule_and_effect(tmp_path):
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 86400,
        "schedule": {"kind": "interval", "every": 3600},
        "effect_duration_seconds": 600,
        "target_ref": "reply", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload, tiers=[_tier(86400, 0)])
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Каждый час мут на десять минут на сутки", reply=_reply())
        assert outcome.status == STATUS_PREVIEW, (outcome.reason, outcome.text)
        assert "Расписание:" in outcome.text
        assert "каждые 1 ч" in outcome.text
        assert "10 мин" in outcome.text
        assert outcome.preview["intent"]["schedule"] == {
            "kind": "interval", "every": 3600}
        assert outcome.preview["intent"]["effect_duration_seconds"] == 600
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


def _request_text(messages) -> str:
    content = str(messages[-1].get("content") or "")
    marker = "Просьба пользователя:"
    return content.rsplit(marker, 1)[-1].strip() if marker in content else content


@pytest.mark.asyncio
async def test_clarification_answer_keeps_established_action_and_term(tmp_path):
    """A missing-term answer must not make the bot forget the chosen action.

    The second model call sees only the short answer, so the established
    action/target have to travel through the durable intake session instead of
    being guessed again (no cyclic clarification).
    """

    def payload(messages):
        request = _request_text(messages)
        if "на час" in request:
            # The answer alone carries only the term: the action must come
            # from the established parameters, not from another guess.
            return json.dumps({
                "capability": None, "duration_seconds": 3600,
                "needs_clarification": False})
        return json.dumps({
            "capability": "ban", "duration_seconds": None,
            "indefinite": False, "needs_clarification": True,
            "question": "На какой срок?"})

    stack = _stack(tmp_path, llm_payload=payload)
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Забань его навсегда?", reply=_reply())
        assert first.status == STATUS_CLARIFICATION
        assert "срок" in first.question.lower()
        answer = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="на час", session_id=first.session_id)
        assert answer.status == STATUS_PREVIEW, (answer.reason, answer.text)
        # Action came from the established parameter, not from "на час".
        assert answer.text.startswith("Забанить @u5005 на 1 час?")
        assert "Действие:" not in answer.text
        assert stack.orders.store.list_by_user(BUYER) == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_kick_does_not_ask_for_a_term_and_is_not_a_mute(tmp_path):
    payload = json.dumps({
        "capability": "kick", "needs_clarification": False,
        "target_ref": "reply"})
    stack = _stack(tmp_path, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Кикни его из чата", reply=_reply())
        assert outcome.status == STATUS_PREVIEW, (outcome.reason, outcome.text)
        assert outcome.text.startswith("Кикнуть @u5005?")
        assert "ограничить отправку" not in outcome.text
        assert "На какой срок" not in outcome.text
        assert outcome.preview["intent"]["capability"] == "kick"
        assert outcome.preview["intent"].get("duration_seconds") is None
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_fixed_action_missing_price_names_action_with_short_reason(
        tmp_path):
    """A fixed-only action without a compatible price is a short concrete
    user reason, not the generic error or admin UI instructions."""
    payload = json.dumps({
        "capability": "kick", "needs_clarification": False,
        "target_ref": "reply"})
    stack = _stack(
        tmp_path, llm_payload=payload, moderation_mode="tiers",
        tiers=[{"tier_id": "h1", "name": "1 час",
                "duration_seconds": 3600, "price_xtr": 10}])
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Кикни его из чата", reply=_reply())
        assert outcome.status == STATUS_UNAVAILABLE, (outcome.reason,
                                                      outcome.text)
        assert outcome.text == "Для действия «Кик» сейчас не настроена цена."
        assert "Цена настроена некорректно" not in outcome.text
        assert "админ" not in outcome.text.lower()
        assert "Магазин" not in outcome.text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_kick_with_model_indefinite_artifact_still_reaches_preview(tmp_path):
    # Live 2.58.322 (msg 809): the model filled `indefinite` for a kick and
    # the turn dead-ended at `indefinite_not_available`.
    payload = json.dumps({
        "capability": "kick", "indefinite": True,
        "duration_seconds": 86400, "needs_clarification": False,
        "target_ref": "reply"})
    stack = _stack(tmp_path, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="кикни LightNight33", reply=_reply())
        assert outcome.status == STATUS_PREVIEW, (outcome.reason, outcome.text)
        assert outcome.preview["intent"]["capability"] == "kick"
        assert outcome.preview["intent"].get("duration_seconds") is None
        assert outcome.preview["intent"].get("indefinite") is not True
        assert "Опишите действие иначе" not in outcome.text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_finite_mute_with_effect_artifact_asks_no_schedule(tmp_path):
    # Live 2.58.322 (msg 812): a plain 6-hour mute arrived with
    # effect_duration_seconds and no schedule; the bot asked "how often".
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 21600,
        "effect_duration_seconds": 21600, "target_ref": "reply",
        "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замуть LightNight34 на 6 часов", reply=_reply())
        assert outcome.status == STATUS_PREVIEW, (outcome.reason, outcome.text)
        intent = outcome.preview["intent"]
        assert intent["capability"] == "mute"
        assert intent["duration_seconds"] == 21600
        assert intent.get("schedule") is None
        assert intent.get("effect_duration_seconds") is None
        assert "как часто повторять" not in outcome.text.lower()
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_schedule_clarification_clears_missing_and_reaches_preview(
        tmp_path):
    # A real periodic request still asks for the occurrence length once; the
    # answer must remove the missing parameter and reach preview, not loop.
    def payload(messages):
        request = _request_text(messages)
        if "полчаса" in request or "30 мин" in request:
            return json.dumps({
                "capability": "mute", "duration_seconds": 86400,
                "schedule": {"kind": "interval", "every": 3600},
                "effect_duration_seconds": 1800,
                "needs_clarification": False})
        return json.dumps({
            "capability": "mute", "duration_seconds": 86400,
            "schedule": {"kind": "interval", "every": 3600},
            "needs_clarification": False})

    stack = _stack(tmp_path, llm_payload=payload, tiers=[_tier(86400, 0)])
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Каждый час мут на сутки", reply=_reply())
        assert first.status == STATUS_CLARIFICATION
        assert "сколько времени" in first.question.lower()
        answer = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="на полчаса", reply=_reply(), session_id=first.session_id)
        assert answer.status == STATUS_PREVIEW, (answer.reason, answer.text)
        assert answer.preview["intent"]["schedule"] == {
            "kind": "interval", "every": 3600}
        assert answer.preview["intent"]["effect_duration_seconds"] == 1800
        assert not answer.missing
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_unresolved_username_asks_for_reply_not_same_username_again(
        tmp_path):
    payload = json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_username": "nobody_here", "needs_clarification": False})
    stack = _stack(tmp_path, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @nobody_here на час", reply=None)
        assert outcome.status == STATUS_CLARIFICATION
        question = outcome.question.lower()
        assert "ответь на" in question
        assert "nobody_here" in outcome.question
        # The action and term are already established and must not be asked.
        assert "какое действие" not in question
        assert "на какой срок" not in question
    finally:
        _close(stack)


# ── bot rights: real aiogram member types ───────────────────────────────────
def _admin_member(**overrides):
    fields = dict(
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
    fields.update(overrides)
    return ChatMemberAdministrator(**fields)


def _restricted_member(**overrides):
    fields = dict(
        user=User(id=TARGET, is_bot=False, first_name="Target"),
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


def test_administrator_without_invented_poll_field_is_allowed():
    member = _admin_member(can_pin_messages=True)
    # The real type has no such field; polling must not require one.
    assert not hasattr(member, "can_send_polls")
    rights = bot_member_rights(member)
    assert rights["rights_known"] is True
    assert rights["can_send_polls"] is True
    assert rights["can_pin_messages"] is True
    assert rights["can_restrict_members"] is True


def test_administrator_pin_denial_keeps_poll_allowed():
    rights = bot_member_rights(_admin_member(can_pin_messages=False))
    assert rights["rights_known"] is True
    assert rights["can_send_polls"] is True
    assert rights["can_pin_messages"] is False


def test_restricted_member_real_poll_flag_is_honoured():
    denied = bot_member_rights(_restricted_member(can_send_polls=False))
    allowed = bot_member_rights(_restricted_member(can_send_polls=True))
    assert denied["rights_known"] is True
    assert denied["can_send_polls"] is False
    assert allowed["can_send_polls"] is True
    assert denied["member_status"] == "restricted"


def test_owner_has_full_rights():
    rights = bot_member_rights(ChatMemberOwner(
        user=User(id=1, is_bot=False, first_name="Owner"),
        is_anonymous=False))
    assert rights["rights_known"] is True
    assert rights["can_send_polls"] is True
    assert rights["can_pin_messages"] is True
    assert rights["can_restrict_members"] is True
    assert rights["can_delete_messages"] is True


def test_regular_member_uses_chat_permissions_and_unknown_is_not_denial():
    member = ChatMemberMember(
        user=User(id=5, is_bot=False, first_name="Member"))
    denied = bot_member_rights(
        member, chat_permissions=ChatPermissions(can_send_polls=False),
        chat_permissions_known=True)
    allowed = bot_member_rights(
        member, chat_permissions=None, chat_permissions_known=True)
    implicit = bot_member_rights(
        member, chat_permissions=ChatPermissions(), chat_permissions_known=True)
    unknown = bot_member_rights(member, chat_permissions_known=False)
    assert denied["can_send_polls"] is False
    assert allowed["can_send_polls"] is True
    assert implicit["can_send_polls"] is True
    assert unknown["rights_known"] is False
    assert unknown["can_send_polls"] is None
    assert unknown["unknown_reason"] == "chat_permissions_unavailable"


def test_banned_and_left_are_real_denials():
    banned = bot_member_rights(ChatMemberBanned(
        user=User(id=6, is_bot=False, first_name="Banned"), until_date=0))
    left = bot_member_rights(ChatMemberLeft(
        user=User(id=7, is_bot=False, first_name="Left")))
    for rights in (banned, left):
        assert rights["rights_known"] is True
        assert rights["can_send_polls"] is False
        assert rights["can_pin_messages"] is False


def test_member_read_failure_is_unknown_not_no_right():
    rights = bot_member_rights(None, member_error=True)
    assert rights["rights_known"] is False
    assert rights["unknown_reason"] == "get_chat_member_failed"
    assert rights["can_send_polls"] is None
    assert rights["can_pin_messages"] is None


@pytest.mark.asyncio
async def test_intake_bot_rights_read_error_is_recoverable(tmp_path):
    bot = FakeBot()

    async def boom(chat_id, user_id):
        raise RuntimeError("telegram read failed")

    bot.get_chat_member = boom
    stack = _stack(tmp_path, bot=bot)
    try:
        rights = await stack.intake._bot_rights(CHAT)
    finally:
        _close(stack)
    assert rights["rights_known"] is False
    assert rights["unknown_reason"] == "get_chat_member_failed"
    assert rights["can_send_polls"] is None
    assert rights["can_pin_messages"] is None


@pytest.mark.asyncio
async def test_resolved_target_identity_overrides_wrong_model_username(tmp_path):
    """The poll/control target must be the resolved member, not a model string.

    A model/established username (for example the initiator's @handle) cannot
    leak into the target mention when the server resolved a different member.
    """
    stack = _stack(tmp_path)
    try:
        intent = mi.IntentDraft(
            capability=mi.CAP_MUTE,
            target_user_id=TARGET,
            target_label="Чужое имя",
            target_username="wrong_user",
            duration_seconds=3600)
        outcome = await stack.intake._finalize_moderation(
            session_id="target-identity-session", user_id=BUYER,
            chat_id=CHAT, product=ProductKey.MODERATION,
            proposal_text="Заткнуть Лёху на час", intent=intent)
        assert outcome.status == STATUS_PREVIEW, (outcome.reason,
                                                  outcome.text)
        assert outcome.preview["intent"]["target_username"] == "u5005"
        assert "@u5005" in outcome.text
        assert "wrong_user" not in outcome.text
        assert outcome.preview["intent"]["target_label"] != "Чужое имя"
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_message_only_target_keeps_user_label(tmp_path):
    """A message-only action has no member resolution; keep the user label."""
    stack = _stack(tmp_path)
    try:
        intent = mi.IntentDraft(
            capability=mi.CAP_DELETE_MESSAGE,
            target_user_id=None,
            target_message_id=77,
            target_label="@legit_handle",
            target_username="legit_handle")
        outcome = await stack.intake._finalize_moderation(
            session_id="message-only-target-session", user_id=BUYER,
            chat_id=CHAT, product=ProductKey.MODERATION,
            proposal_text="Удали это сообщение", intent=intent)
        assert outcome.status == STATUS_PREVIEW, (outcome.reason,
                                                  outcome.text)
        assert outcome.preview["intent"]["target_username"] == "legit_handle"
        assert outcome.preview["intent"]["target_label"] == "legit_handle"
        assert "@legit_handle" in outcome.text
        assert "Удалить сообщение" in outcome.text
    finally:
        _close(stack)


def test_web_clarification_choice_endpoints_forward_canonical_selection(web):
    from tests.test_shop_moderation_intake import handlers_shop_votes
    from services.shop_moderation_intake import IntakeOutcome

    calls = []

    def outcome(status="preview"):
        return IntakeOutcome(
            status=status, session_id="s1", text="ok", question="",
            preview={"fingerprint": "fp-1"}, missing=())

    class _Stub:
        async def select_target(self, **kwargs):
            calls.append(("target", kwargs))
            return outcome()

        async def select_term_mode(self, **kwargs):
            calls.append(("mode", kwargs))
            return outcome("clarification")

        async def edit_field(self, **kwargs):
            calls.append(("edit", kwargs))
            return outcome()

    handlers_shop_votes.setup_shop_votes(intake=_Stub(), lifecycle=None)
    target = web.post("/api/shop/select-target", headers=_headers(BUYER),
                      json={"session_id": "s1", "target_user_id": 5005})
    assert target.status_code == 200, target.text
    assert target.json()["status"] == "preview"
    mode = web.post("/api/shop/select-term-mode", headers=_headers(BUYER),
                    json={"session_id": "s1", "mode": "exact"})
    assert mode.status_code == 200, mode.text
    assert mode.json()["status"] == "clarification"
    action = web.post("/api/shop/select-action", headers=_headers(BUYER),
                      json={"session_id": "s1", "capability": "mute"})
    assert action.status_code == 200, action.text
    duration = web.post("/api/shop/select-duration", headers=_headers(BUYER),
                        json={"session_id": "s1",
                              "duration_seconds": 86400,
                              "tier_id": "tier-1"})
    assert duration.status_code == 200, duration.text
    assert calls[0] == ("target", {
        "user_id": BUYER, "chat_id": CHAT, "session_id": "s1",
        "target_user_id": 5005, "expected_revision": None,
        "expected_question": ""})
    assert calls[1] == ("mode", {
        "user_id": BUYER, "chat_id": CHAT, "session_id": "s1",
        "mode": "exact", "expected_revision": None,
        "expected_question": ""})
    assert calls[2][0] == "edit"
    assert calls[2][1]["field"] == "action"
    assert calls[2][1]["capability"] == "mute"
    assert calls[2][1]["expected_revision"] is None
    assert calls[2][1]["expected_question"] == ""
    assert calls[3][1]["field"] == "duration"
    assert calls[3][1]["duration_seconds"] == 86400
    assert calls[3][1]["tier_id"] == "tier-1"
    assert calls[3][1]["expected_revision"] is None
    assert calls[3][1]["expected_question"] == ""
