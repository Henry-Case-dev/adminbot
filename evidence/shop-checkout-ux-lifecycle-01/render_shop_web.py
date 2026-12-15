#!/usr/bin/env python3
"""Local rendered Web/Mini App check on the exact candidate product files.

Runs the REAL product FastAPI app (``web.app.create_app``), real shop API
routers, ``ShopPaymentService``, ``OrderService``, ``SQLiteShopStore``,
``ShopModerationIntake``, ``ShopVoteStore``/``ShopVoteLifecycle``, real
``web/shop.html``/``web/index.html``/``web/app.js``/``web/static`` assets and
real ``PRODUCT_SPECS`` metadata.

Only external boundaries are simulated in this throw-away isolated stand:
Telegram initData token/Bot API/membership (synthetic local identity), the
Stars payment success (no real spend), the semantic intent model boundary
(fixed JSON intent), external effect-liveness (controllable map) and external
global bot_settings/chat_params storage (in-memory cache).  Order, store,
catalog, API, UI and SQLite remain real.  No production data/network is used.

The script starts the stand in a subprocess, then drives local Chromium
(Playwright) over both ``/web/shop`` (Mini App) and ``/web/#/shop`` (admin
shell shop tab), capturing screenshots and DOM/API checks into ``rendered/``.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import hmac
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import types
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

OUT = Path(__file__).resolve().parent / "rendered"
OUT.mkdir(parents=True, exist_ok=True)

TEST_BOT_TOKEN = "123456:ISOLATED_RENDER_STAND_TOKEN"
CHAT_A = -1005778012842
CHAT_B = -1005778012843
CHAT_C = -1005778012844
CHATS = [
    {"chat_id": CHAT_A, "title": "Тестовая", "type": "supergroup"},
    {"chat_id": CHAT_B, "title": "Семейный чат", "type": "supergroup"},
    {"chat_id": CHAT_C, "title": "Рабочая группа", "type": "supergroup"},
]
BUYER_ID = 7001
OTHER_ID = 7002
TARGET_ID = 5005
BOT_ID = 40000


def git_value(*args: str) -> str:
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), *args], text=True).strip()
    except Exception:
        return ""


def make_init_data(user_id: int, *, token: str = TEST_BOT_TOKEN) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHrenderexact",
        "user": json.dumps(
            {"id": int(user_id), "first_name": f"U{user_id}",
             "username": f"u{user_id}"},
            separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc}"


def catalog_values() -> dict:
    return {
        "shop.products.personality.enabled": True,
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"tier_id": "p1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 10},
            {"tier_id": "p2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 25},
            {"tier_id": "p3", "name": "7 дней", "duration_seconds": 604800,
             "price_xtr": 50},
        ],
        "shop.products.task.enabled": True,
        "shop.products.task.pricing_mode": "fixed",
        "shop.products.task.price_xtr": 100,
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"tier_id": "m1", "name": "Час", "duration_seconds": 3600,
             "price_xtr": 25},
            {"tier_id": "m2", "name": "День", "duration_seconds": 86400,
             "price_xtr": 100},
        ],
        "shop.moderation.actions.mute.pricing_mode": "free_upto",
        "shop.moderation.actions.mute.free_upto_seconds": 86400,
        "shop.moderation.actions.media_restrict.pricing_mode": "free_upto",
        "shop.moderation.actions.media_restrict.free_upto_seconds": 259200,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        "shop.moderation.actions.unmute.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 321,
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.delete_message.enabled": False,
        "shop.moderation.actions.delete_message.price_xtr": 0,
        "shop.products.personality_vote.enabled": True,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 25,
        "shop.products.avatar.enabled": True,
        "shop.products.avatar.pricing_mode": "tiers",
        "shop.products.avatar.tiers": [
            {"tier_id": "a1", "name": "1 час", "duration_seconds": 3600,
             "price_xtr": 5},
            {"tier_id": "a2", "name": "Сутки", "duration_seconds": 86400,
             "price_xtr": 15},
        ],
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "shop.products.image_generation.price_xtr": 40,
        "billing.image_stars_enabled": True,
        "billing.image_paid_pack_size": 5,
        "billing.image_pack_price_xtr": 40,
        "limits.image_free_per_user_per_chat_daily": 2,
        "shop.votes.poll_seconds": 600,
        "limits.chat_timezone": "Asia/Yekaterinburg",
    }


# ---------------------------------------------------------------------------
# Isolated stand (runs in its own subprocess)
# ---------------------------------------------------------------------------
def _build_stand_modules():
    os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
    from config.settings import settings  # noqa: F401 — validated product config
    from services.permissions import Permissions
    from services import hot_config as hot
    from services import chat_params as chat_params_mod
    from services.database import DatabaseService
    from services.shop_config import ShopConfigResolver
    from services.shop_catalog import ProductKey
    from services.shop_context import (
        AccessSnapshot, RestrictionState, ShopContextProvider, SlotState,
        ViewerContext)
    from services.shop_execution import ShopEffectRegistry
    from services.shop_orders import (
        OrderService, OrderStatus, PaymentRecord)
    from services.shop_service import ShopPaymentService
    from services.shop_store import SQLiteShopStore
    from services.shop_votes import (
        KIND_PERSONALITY, VOTE_OPEN, ShopVoteStore, VoteRecord)
    from services.shop_moderation_intake import ShopModerationIntake
    from services.shop_vote_lifecycle import ShopVoteLifecycle
    from services import shop_personality_effect as personality_effect_mod
    from services import shop_task_effect as task_effect_mod
    from services import shop_moderation_effect as moderation_effect_mod
    from services import shop_config as shop_config_mod
    from handlers import shop as handlers_shop
    from handlers import shop_votes as handlers_votes
    from services import shop_claims

    return types.SimpleNamespace(
        settings=settings, Permissions=Permissions, hot=hot,
        chat_params_mod=chat_params_mod, DatabaseService=DatabaseService,
        ShopConfigResolver=ShopConfigResolver, ProductKey=ProductKey,
        AccessSnapshot=AccessSnapshot, RestrictionState=RestrictionState,
        ShopContextProvider=ShopContextProvider, SlotState=SlotState,
        ViewerContext=ViewerContext, ShopEffectRegistry=ShopEffectRegistry,
        OrderService=OrderService, OrderStatus=OrderStatus,
        PaymentRecord=PaymentRecord, ShopPaymentService=ShopPaymentService,
        SQLiteShopStore=SQLiteShopStore, KIND_PERSONALITY=KIND_PERSONALITY,
        VOTE_OPEN=VOTE_OPEN, ShopVoteStore=ShopVoteStore,
        VoteRecord=VoteRecord, ShopModerationIntake=ShopModerationIntake,
        ShopVoteLifecycle=ShopVoteLifecycle,
        personality_effect_mod=personality_effect_mod,
        task_effect_mod=task_effect_mod,
        moderation_effect_mod=moderation_effect_mod,
        shop_config_mod=shop_config_mod, handlers_shop=handlers_shop,
        handlers_votes=handlers_votes, shop_claims=shop_claims)


class IsolatedCache:
    """ConfigCache-compatible in-memory external bot_settings boundary."""

    is_initialized = True
    pg_available = True
    pg = None

    def __init__(self, m, values):
        self.m = m
        self._roles = {
            "admin": m.Permissions(wildcard=True),
            "user": m.Permissions(),
        }
        self.values = dict(values)
        self.written = []

    def get(self, key, default=None):
        return self.values.get(key, default)

    async def set_many(self, items, **_kwargs):
        entries = list(items)
        self.written.extend(entries)
        for item in entries:
            try:
                self.values[item[0]] = item[1]
            except (TypeError, IndexError):
                continue

    def get_role(self, telegram_id: int):
        return "admin" if int(telegram_id) == 1 else "user"

    def get_permissions(self, role_name: str):
        return self._roles.get(role_name, self.m.Permissions())

    def get_permissions_by_telegram_id(self, telegram_id: int):
        return self.get_permissions(self.get_role(telegram_id))

    def roles(self):
        return {
            "admin": {"role_type": "global_admin"},
            "user": {"role_type": "user"},
        }


class InMemoryChatParamsCache:
    """External chat_params storage boundary (no PostgreSQL in this stand)."""

    def __init__(self):
        self.docs: dict[int, dict] = {}
        self.updated: dict[int, str] = {}
        self._counter = 0

    def _root(self, chat_id: int) -> dict:
        return copy.deepcopy(self.docs.get(int(chat_id), {"overrides": {}}))

    def _stamp(self) -> str:
        self._counter += 1
        return datetime.now(timezone.utc).isoformat() + f"-{self._counter:04d}"

    async def get_chat_params(self, chat_id):
        return self._root(chat_id)

    async def get_chat_params_full(self, chat_id):
        return self._root(chat_id), self.updated.get(int(chat_id))

    async def get_chat_params_full_checked(self, chat_id):
        return self._root(chat_id), self.updated.get(int(chat_id)), True

    async def invalidate_chat(self, chat_id):
        return None

    def peek_chat_params(self, chat_id):
        return self._root(chat_id)


class CacheAccessPort:
    def __init__(self, m):
        self.m = m

    async def snapshot(self, user_id: int, chat_id):
        return self.m.AccessSnapshot(
            True,
            self.m.ViewerContext(
                user_id=int(user_id), is_global_admin=False,
                global_admin_acl=False, is_chat_admin=False))


class FakeSlot:
    def __init__(self, m):
        self.m = m

    async def slot_state(self, **_kwargs):
        return self.m.SlotState(True)


class FakeVote:
    async def available(self, chat_id) -> bool:
        return True


class FreshRestrictionPort:
    def __init__(self, m):
        self.m = m

    async def remaining(self, **_kwargs):
        return self.m.RestrictionState(
            indefinite=False, remaining_seconds=0, revision=0)


class FakeQueue:
    def __init__(self):
        self.jobs = []

    async def enqueue(self, order, grant_id):
        self.jobs.append({"order_id": order.order_id, "grant_id": grant_id})
        return f"job:{order.order_id}"


class FakeGrants:
    available = True

    def __init__(self):
        self.issued = []

    async def issue_for_order(self, order):
        self.issued.append(order.order_id)
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return False


class FakeBot:
    """Telegram external boundary: invoices/members/messages only."""

    id = BOT_ID

    def __init__(self):
        self.invoices: list[dict] = []
        self.messages: list[dict] = []
        self.polls: list[dict] = []

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(kwargs)
        return "https://t.me/$isolated-render-test-invoice"

    async def send_invoice(self, **kwargs):
        self.invoices.append(kwargs)
        return types.SimpleNamespace(message_id=100 + len(self.invoices))

    async def answer_pre_checkout_query(self, *args, **kwargs):
        return True

    async def send_message(self, **kwargs):
        self.messages.append(kwargs)
        return types.SimpleNamespace(message_id=500 + len(self.messages))

    async def send_poll(self, **kwargs):
        self.polls.append(kwargs)
        pid = f"poll{len(self.polls)}"
        return types.SimpleNamespace(
            message_id=600 + len(self.polls),
            poll=types.SimpleNamespace(id=pid))

    async def stop_poll(self, chat_id, message_id):
        return types.SimpleNamespace(is_closed=True, total_voter_count=0)

    async def get_chat(self, chat_id=None, **kwargs):
        title = next((c["title"] for c in CHATS
                      if int(c["chat_id"]) == int(chat_id)), "Тестовая")
        return types.SimpleNamespace(
            id=int(chat_id), type="supergroup", title=title)

    async def get_chat_member(self, chat_id=None, user_id=None, **kwargs):
        uid = int(user_id)
        if uid == BOT_ID:
            return types.SimpleNamespace(
                status="administrator", can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=True,
                can_send_polls=True)
        if uid == TARGET_ID:
            return types.SimpleNamespace(
                status="member", is_member=True,
                user=types.SimpleNamespace(
                    id=uid, username="u5005", first_name="Лёха",
                    last_name="", is_bot=False))
        return types.SimpleNamespace(
            status="member", is_member=True,
            user=types.SimpleNamespace(
                id=uid, username=f"u{uid}", first_name=f"U{uid}",
                last_name="", is_bot=False))

    async def get_chat_member_count(self, chat_id=None, **kwargs):
        return 5

    async def get_chat_administrators(self, chat_id=None, return_bots=False,
                                      **kwargs):
        return [types.SimpleNamespace(
            status="creator",
            user=types.SimpleNamespace(
                id=1, username="owner", first_name="Owner", last_name="",
                is_bot=False))]


class SwitchableIntentLLM:
    """External semantic-model boundary only (no model key in this process)."""

    def __init__(self, payload: str):
        self.payload = payload
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        return self.payload


class TaskPlannerStub:
    """External task-plan compiler boundary (real planner is an LLM)."""

    def __init__(self):
        self.calls = []

    async def __call__(self, *, order, text):
        self.calls.append({"text": str(text or "")})
        return {
            "steps": [{"action": "deliver", "text": "готово"}],
            "trigger": {"kind": "at", "at": 4102444800},
            "limits": {"max_runs": 1},
        }


class LiveEffectMap:
    """External effect-liveness boundary (controllable per order)."""

    def __init__(self):
        self.live: dict[str, bool] = {}
        self.calls: list[dict] = []

    async def session_live(self, order, **kwargs) -> bool:
        return bool(self.live.get(str(order.order_id), False))

    async def cancel(self, order, *, actor_user_id=None, reason="",
                     actor_source=""):
        self.calls.append({
            "order_id": str(order.order_id),
            "actor_user_id": actor_user_id,
            "reason": reason,
            "actor_source": actor_source,
        })
        self.live[str(order.order_id)] = False
        return True


def touch_ts() -> datetime:
    return datetime.now(timezone.utc)


def finalize_order(m, orders, order, *, now):
    if order.status is m.OrderStatus.AWAITING_PAYMENT and order.quote is not None:
        quote = order.quote
        if int(quote.actual_price_xtr or 0) > 0:
            payment = m.PaymentRecord(
                charge_id=f"isolated-charge-{order.order_id}",
                amount_xtr=int(quote.actual_price_xtr), currency="XTR",
                payer_user_id=BUYER_ID, payload_nonce=quote.nonce,
                paid_at=now)
            order = orders.mark_paid(order.order_id, payment, now=now)
        else:
            order = orders.authorize_free(
                order.order_id, expected_version=order.version,
                idempotency_key=f"isolated-free-{order.order_id}", now=now)
    if order.status in (m.OrderStatus.PAID, m.OrderStatus.AUTHORIZED_UNPAID):
        order = orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key=f"isolated-exec-{order.order_id}", now=now)
    if order.status is m.OrderStatus.EXECUTING:
        order = orders.mark_delivered(
            order.order_id, expected_version=order.version,
            idempotency_key=f"isolated-deliver-{order.order_id}",
            execution_ref=f"isolated-directive:{order.order_id}", now=now)
    return order


async def create_delivered(m, service, orders, *, key, chat_id, duration,
                           target, now):
    result = await service.start_purchase(
        key, user_id=BUYER_ID, chat_id=chat_id, duration_seconds=duration,
        target=target, now=now)
    return finalize_order(m, orders, result.order, now=now)


async def build_app(run_root: Path):
    run_root = Path(run_root)
    run_root.mkdir(parents=True, exist_ok=True)
    os.environ["IMAGE_ARTIFACT_DIR"] = str(run_root / "image_artifacts")
    m = _build_stand_modules()

    cache = IsolatedCache(m, catalog_values())
    m.hot.set_config_cache(cache)
    chat_cache = InMemoryChatParamsCache()
    m.chat_params_mod.set_chat_params_cache(chat_cache)
    resolver = m.ShopConfigResolver(
        settings=cache,
        chat_params_reader=lambda cid: chat_cache.get_chat_params_full_checked(cid))
    m.shop_config_mod.set_shop_config_resolver(resolver)

    import web.api.deps as deps_mod
    deps_mod.settings = types.SimpleNamespace(API_TOKEN=TEST_BOT_TOKEN)

    database = m.DatabaseService(str(run_root / "adminbot.db"))
    await database.initialize()
    for uid, username, first_name in (
            (BUYER_ID, "buyer", "Покупатель"),
            (OTHER_ID, "other", "Второй"),
            (TARGET_ID, "u5005", "Лёха"),
            (1, "owner", "Владелец")):
        await database.upsert_tg_identity(
            uid, username=username, first_name=first_name, last_name="",
            source="bot_get_member", confidence=0.95)
        for chat in CHATS:
            await database.upsert_tg_membership(
                chat["chat_id"], uid, status="member", is_member=True,
                source="bot_get_member", confidence=0.95)

    shop_store = m.SQLiteShopStore(str(run_root / "shop.db"))
    conn = sqlite3.connect(str(run_root / "shop.db"))
    try:
        for statement in m.shop_claims.SHOP_CLAIMS_DDL:
            conn.execute(statement)
        conn.commit()
    finally:
        conn.close()
    vote_store = m.ShopVoteStore(str(run_root / "vote.db"))
    catalog = resolver.catalog_for(resolver.scope_global())
    orders = m.OrderService(shop_store, catalog)
    bot = FakeBot()
    queue = FakeQueue()
    grants = FakeGrants()
    effects = m.ShopEffectRegistry()
    for key in m.ProductKey:
        async def handler(order, *, grant_id, job_id, action_key, _key=key):
            return f"effect:{_key.value}:{order.order_id}"
        effects.register(key, handler)
    provider = m.ShopContextProvider(
        catalog=catalog,
        access_port=CacheAccessPort(m),
        slot_port=FakeSlot(m),
        vote_port=FakeVote(),
        effects=effects,
        now_fn=touch_ts,
    )
    service = m.ShopPaymentService(
        order_service=orders,
        catalog=catalog,
        ledger=shop_store,
        bot=bot,
        execution_queue=queue,
        grant_port=grants,
        secret=b"x" * 32,
        context_provider=provider,
        task_planner=TaskPlannerStub(),
        resolver=resolver,
        image_credits_db=database,
    )
    service.context_provider._moderation_state_port = FreshRestrictionPort(m)
    m.handlers_shop.setup_shop(service)
    intent_llm = SwitchableIntentLLM(json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_mention": "u5005", "needs_clarification": False,
    }))
    intake = m.ShopModerationIntake(
        store=vote_store, service=service, llm=intent_llm,
        now_fn=lambda: int(time.time()), db=database)
    lifecycle = m.ShopVoteLifecycle(
        store=vote_store, orders=orders, bot=bot, grants=grants,
        db=database, now_fn=lambda: int(time.time()))
    m.handlers_votes.setup_shop_votes(intake=intake, lifecycle=lifecycle)

    live_effects = LiveEffectMap()
    m.personality_effect_mod.set_default_effect(live_effects)
    m.task_effect_mod.set_default_effect(live_effects)
    m.moderation_effect_mod.set_default_effect(live_effects)

    now = touch_ts()
    seeded: dict[str, str] = {}
    seeded_meta: dict[str, object] = {}

    async def deliver(key, chat, text, duration, target=None, *, at=None,
                      now_key=None):
        moment = at or now
        if target is None:
            if key is m.ProductKey.AVATAR:
                target = {"chat_id": chat, "file_id": "isolated-avatar-photo",
                          "description": text}
            else:
                target = {"chat_id": chat, "text": text}
        order = await create_delivered(
            m, service, orders, key=key, chat_id=chat, duration=duration,
            target=target, now=moment)
        if now_key:
            seeded[now_key] = order.order_id
        return order

    p_a = await deliver(m.ProductKey.PERSONALITY, CHAT_A,
                        "Доисторический человек", 604800,
                        now_key="personality_chat_a")
    p_b = await deliver(m.ProductKey.PERSONALITY, CHAT_B,
                        "Космонавт-экскурсовод", 604800,
                        now_key="personality_chat_b")
    task_order = await deliver(m.ProductKey.TASK, CHAT_A,
                               "Отвечать Лёхе на латинском", 604800,
                               now_key="task_active")
    intent_llm.payload = json.dumps({
        "capability": "mute", "duration_seconds": 86400,
        "target_mention": "u5005", "needs_clarification": False,
    })
    mod_out = await intake.describe(
        user_id=BUYER_ID, chat_id=CHAT_A, product_key="moderation",
        text="Замутить Лёху на день")
    if mod_out.status != "preview":
        raise RuntimeError(f"moderation seed expected preview: {mod_out.status}")
    mod_confirm = await intake.confirm(
        user_id=BUYER_ID, chat_id=CHAT_A, session_id=mod_out.session_id,
        expected_fingerprint=str(mod_out.preview.get("fingerprint") or ""))
    mod_order = orders.store.get(mod_confirm.order_id)
    if mod_order is None:
        raise RuntimeError("moderation seed order missing")
    mod_order = finalize_order(m, orders, mod_order, now=now)
    seeded["moderation_active"] = mod_order.order_id

    avatar_order = await deliver(m.ProductKey.AVATAR, CHAT_A, "Ночной город",
                                 86400, now_key="avatar_active")
    vote_llm_payload = json.dumps({
        "capability": "personality_vote",
        "proposal_text": "Мудрый библиотекарь",
        "duration_seconds": 86400, "needs_clarification": False,
    })
    old_payload = intent_llm.payload
    intent_llm.payload = vote_llm_payload
    vote_out = await intake.describe(
        user_id=BUYER_ID, chat_id=CHAT_A, product_key="personality_vote",
        text="Предложи новую личность: мудрый библиотекарь")
    intent_llm.payload = old_payload
    if vote_out.status != "preview":
        raise RuntimeError(f"vote seed expected preview: {vote_out.status}")
    vote_confirm = await intake.confirm(
        user_id=BUYER_ID, chat_id=CHAT_A, session_id=vote_out.session_id,
        expected_fingerprint=str(vote_out.preview.get("fingerprint") or ""))
    vote_order = orders.store.get(vote_confirm.order_id)
    if vote_order.status is m.OrderStatus.AWAITING_PAYMENT and vote_order.quote is not None:
        qv = vote_order.quote
        if int(qv.actual_price_xtr or 0) > 0:
            payment_v = m.PaymentRecord(
                charge_id=f"isolated-charge-{vote_order.order_id}",
                amount_xtr=int(qv.actual_price_xtr), currency="XTR",
                payer_user_id=BUYER_ID, payload_nonce=qv.nonce, paid_at=now)
            vote_order = orders.mark_paid(
                vote_order.order_id, payment_v, now=now)
        else:
            vote_order = orders.authorize_free(
                vote_order.order_id, expected_version=vote_order.version,
                idempotency_key=f"isolated-free-{vote_order.order_id}", now=now)
    if vote_order.status in (m.OrderStatus.PAID,
                             m.OrderStatus.AUTHORIZED_UNPAID):
        vote_order = orders.start_execution(
            vote_order.order_id, expected_version=vote_order.version,
            idempotency_key=f"isolated-exec-{vote_order.order_id}", now=now)
    vote_created = int(now.timestamp())
    vote_closes = vote_created + 600
    vote_record = m.VoteRecord(
        vote_id=f"isolated-vote-{vote_order.order_id}",
        kind=m.KIND_PERSONALITY,
        order_id=vote_order.order_id,
        grant_id=f"isolated-grant-{vote_order.order_id}",
        chat_id=CHAT_A,
        scope_key=f"chat:{CHAT_A}",
        buyer_user_id=BUYER_ID,
        revision=1,
        state=m.VOTE_OPEN,
        intent={"effective_quorum": 2, "eligible_voters": 5,
                "decision_mode": "poll"},
        question="Принять предложенную личность на 1 день?",
        proposal_text="Мудрый библиотекарь",
        description="Мудрый библиотекарь",
        closes_at=vote_closes,
        created_at=vote_created,
        updated_at=vote_created,
    )
    vote_store.create(vote_record)
    seeded["vote_open"] = vote_order.order_id
    seeded_meta.update({
        "vote_created_at": vote_created,
        "vote_closes_at": vote_closes,
        "vote_role_duration_seconds": 86400,
    })

    await deliver(m.ProductKey.PERSONALITY, CHAT_A,
                  "Василиса Премудрая", 3600,
                  at=now - timedelta(hours=3),
                  now_key="personality_expired")
    stopped_initial = await deliver(m.ProductKey.PERSONALITY, CHAT_B,
                                    "Робот-учитель", 604800,
                                    at=now - timedelta(days=1))
    stopped = orders.cancel_active_session(
        stopped_initial.order_id, expected_version=stopped_initial.version,
        idempotency_key=f"isolated-stop-{stopped_initial.order_id}",
        reason="buyer_cancelled_active_session", now=now)
    seeded["personality_stopped"] = stopped.order_id
    old_replaced = await deliver(m.ProductKey.PERSONALITY, CHAT_C,
                                 "Старый сторож", 604800,
                                 at=now - timedelta(days=1))
    new_holder = await deliver(m.ProductKey.PERSONALITY, CHAT_C,
                               "Новый капитан", 604800,
                               now_key="personality_chat_c")
    from services import shop_auction
    shop_store.insert_replacement(shop_auction.Replacement(
        replacement_id=f"isolated-repl-{old_replaced.order_id}",
        resource_key=f"personality.core:chat:{CHAT_C}",
        kind=shop_auction.KIND_REPLACE,
        new_order_id=new_holder.order_id,
        new_user_id=BUYER_ID,
        new_bid_xtr=50,
        replaced_order_id=old_replaced.order_id,
        replaced_user_id=BUYER_ID,
        replaced_bid_xtr=10,
        replaced_revision=1,
        state=shop_auction.STATE_SWAPPED,
        created_at=int(now.timestamp()) - 60,
        updated_at=int(now.timestamp()) - 60,
        reason="isolated_test_replacement"))
    seeded["personality_replaced_old"] = old_replaced.order_id
    seeded["personality_replaced_new"] = new_holder.order_id

    image_res = await service.start_purchase(
        m.ProductKey.IMAGE_GENERATION, user_id=BUYER_ID, chat_id=CHAT_A,
        target=None, now=now)
    image_order = finalize_order(m, orders, image_res.order, now=now)
    seeded["image_pack"] = image_order.order_id

    live_effects.live.update({
        p_a.order_id: True,
        p_b.order_id: True,
        task_order.order_id: True,
        mod_order.order_id: True,
        new_holder.order_id: True,
        old_replaced.order_id: False,
        stopped.order_id: False,
    })

    from web.app import create_app
    app = create_app(cache)

    from fastapi.responses import JSONResponse
    from starlette.requests import Request as StarletteRequest

    async def _boot_shim(request: StarletteRequest, call_next):
        path = request.url.path
        if path == "/api/config" and request.method == "GET":
            return JSONResponse({
                "ok": True, "items": [], "sections": [], "values": {},
                "note": "isolated render stand boot shell (not a product response)",
            })
        if path in ("/api/access/me", "/api/access/chats"):
            init_data = request.headers.get("x-telegram-init-data") or ""
            user_id = 0
            try:
                from aiogram.utils.web_app import safe_parse_webapp_init_data
                parsed = safe_parse_webapp_init_data(
                    token=TEST_BOT_TOKEN, init_data=init_data)
                user_id = int(parsed.user.id) if parsed.user else 0
            except Exception:
                user_id = 0
            if path == "/api/access/me":
                return JSONResponse({
                    "role_global": "user", "role_chat": None,
                    "is_global_admin": False, "is_local_admin": False,
                    "rank": 1,
                    "chats": [{"chat_id": c["chat_id"], "role": "member"}
                              for c in CHATS],
                })
            return JSONResponse([
                {"chat_id": c["chat_id"], "title": c["title"],
                 "photo_file_id": None, "is_active": True, "access": "member"}
                for c in CHATS
            ] + [{
                "chat_id": user_id, "title": "Личные сообщения",
                "photo_file_id": None, "is_active": True, "access": "dm",
                "is_dm": True,
            }])
        return await call_next(request)

    app.middleware("http")(_boot_shim)

    def _order_summary(order):
        return {
            "order_id": order.order_id,
            "product_key": order.product_key.value,
            "status": order.status.value,
            "financial_state": order.financial_state.value,
            "scope": (order.quote.scope.value if order.quote else None),
            "chat_id": order.chat_id,
            "created_at": order.created_at.isoformat(),
            "failure_reason": order.failure_reason,
            "live": live_effects.live.get(order.order_id),
        }

    @app.get("/__stand__/state")
    async def stand_state():
        all_orders = shop_store.list_all(limit=500)
        return {
            "ok": True,
            "surface": "local isolated real FastAPI/Web/Mini App stand",
            "not_official_client": True,
            "candidate_commit": git_value("rev-parse", "HEAD"),
            "product_tree": git_value("rev-parse", "HEAD^{tree}"),
            "chats": CHATS,
            "buyer_id": BUYER_ID,
            "init_data": make_init_data(BUYER_ID),
            "init_data_other": make_init_data(OTHER_ID),
            "seeded": seeded,
            "seeded_meta": seeded_meta,
            "values": dict(cache.values),
            "live_effects": dict(live_effects.live),
            "effect_cancel_calls": list(live_effects.calls),
            "orders": [_order_summary(o) for o in all_orders],
            "invoices_count": len(bot.invoices),
        }

    @app.post("/__stand__/effect")
    async def stand_effect(body: dict):
        order_id = str(body.get("order_id") or "")
        live_effects.live[order_id] = bool(body.get("live", True))
        return {"ok": True, "order_id": order_id,
                "live": live_effects.live[order_id]}

    app.state.executor = {
        "shop_store": shop_store, "vote_store": vote_store,
        "service": service, "orders": orders, "bot": bot, "cache": cache,
        "catalog": catalog, "intake": intake, "lifecycle": lifecycle,
        "database": database, "resolver": resolver,
        "live_effects": live_effects, "seeded": seeded,
    }
    return app


def serve_mode(args) -> int:
    import uvicorn

    async def _run():
        app = await build_app(Path(args.root))
        print(f"RENDER_STAND_READY http://127.0.0.1:{args.port}", flush=True)
        config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                                log_level="warning", access_log=False)
        await uvicorn.Server(config).serve()

    asyncio.run(_run())
    return 0


# ---------------------------------------------------------------------------
# Rendered checks (parent process, Playwright)
# ---------------------------------------------------------------------------
def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def http_json(url: str, *, method: str = "GET", body: dict | None = None):
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def wait_server(base_url: str, process: subprocess.Popen, log_path: Path) -> None:
    deadline = time.time() + 60
    last_error = ""
    while time.time() < deadline:
        if process.poll() is not None:
            log = log_path.read_text(encoding="utf-8", errors="replace")
            raise RuntimeError(
                f"render stand exited {process.returncode}:\n{log[-3000:]}")
        try:
            http_json(f"{base_url}/__stand__/state")
            return
        except Exception as exc:  # noqa: BLE001 — still booting
            last_error = str(exc)
            time.sleep(0.25)
    log = log_path.read_text(encoding="utf-8", errors="replace")
    raise RuntimeError(f"render stand not ready ({last_error}):\n{log[-3000:]}")


def init_script(init_data: str) -> str:
    return f"""
      localStorage.setItem('adminbot.active_chat_id', '{CHAT_A}');
      sessionStorage.setItem('adminbot.initData', {json.dumps(init_data)});
      window.Telegram = {{ WebApp: {{
        initData: {json.dumps(init_data)},
        initDataUnsafe: {{user:{{id:{BUYER_ID},first_name:'Ирина',username:'u7001'}}}},
        ready(){{}}, expand(){{}}, close(){{}}, onEvent(){{}}, offEvent(){{}},
        setHeaderColor(){{}}, setBackgroundColor(){{}},
        enableClosingConfirmation(){{}}, disableVerticalSwipes(){{}},
        isVersionAtLeast(){{return true;}},
        openInvoice(link, cb){{ window.__openedInvoice = link; }},
        themeParams:{{}}, colorScheme:'dark',
        viewportHeight: window.innerHeight,
        viewportStableHeight: window.innerHeight,
        BackButton:{{show(){{}},hide(){{}},onClick(){{}},offClick(){{}}}},
        HapticFeedback:{{impactOccurred(){{}},notificationOccurred(){{}},
          selectionChanged(){{}}}},
      }}}};
    """


def page_init_data_from_state(state: dict) -> str:
    return str(state.get("init_data") or make_init_data(BUYER_ID))


def api_orders(page) -> list[dict]:
    return page.evaluate(
        """async () => {
          const r = await fetch('/api/shop/orders', {
            headers: {
              'X-Telegram-Init-Data':
                sessionStorage.getItem('adminbot.initData'),
              'X-Chat-Id': '""" + str(CHAT_A) + """'
            }
          });
          const body = await r.json();
          return body.orders || [];
        }""")


def open_page(browser, base_url: str, init_data: str, *, width: int,
              height: int, path: str, pagelog: list):
    ctx = browser.new_context(
        viewport={"width": width, "height": height},
        device_scale_factor=1,
        timezone_id="Asia/Yekaterinburg",
        is_mobile=width < 500, has_touch=width < 500)
    page = ctx.new_page()
    page.on("pageerror", lambda exc: pagelog.append(f"pageerror: {exc}"))
    page.add_init_script(init_script(init_data))
    page.goto(base_url + path, wait_until="networkidle")
    page.wait_for_selector("[data-shop-products]", timeout=20000)
    page.wait_for_timeout(300)
    return ctx, page


def close_modal(page) -> None:
    close = page.locator(".shop-modal__close")
    if close.count() and close.first.is_visible():
        close.first.click()
        page.wait_for_timeout(150)


def run_checks(base_url: str, state: dict) -> dict:
    from playwright.sync_api import sync_playwright

    checks: dict = {}
    init_data = page_init_data_from_state(state)
    seeded = state["seeded"]
    seeded_meta = state.get("seeded_meta") or {}
    errors: list[str] = []
    checkout_requests: list[dict] = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            executable_path="/usr/bin/chromium", headless=True,
            args=["--no-sandbox"])
        try:
            # ── Mini App compact surface, desktop 1280x900 ────────────────
            ctx, page = open_page(
                browser, base_url, init_data, width=1280, height=900,
                path="/web/shop", pagelog=errors)
            page.on(
                "request",
                lambda req: checkout_requests.append(
                    req.post_data_json)
                if req.method == "POST"
                and req.url.rstrip("/").endswith("/api/shop/checkout")
                else None)

            checks["storefront_intro"] = page.locator(
                "[data-shop-intro]").inner_text().strip()
            assert "Выбери услугу" in checks["storefront_intro"]
            checks["product_card_personality"] = page.locator(
                '[data-shop-product="personality"]').inner_text().strip()
            assert "характер" in checks["product_card_personality"]
            page.screenshot(path=str(OUT / "storefront-desktop.png"))

            page.click('[data-shop-product="personality"]')
            page.wait_for_selector("[data-shop-howto]", timeout=8000)
            checks["checkout_howto"] = page.locator(
                "[data-shop-howto]").inner_text().strip()
            checks["checkout_examples"] = page.locator(
                "[data-shop-examples]").inner_text().strip()
            assert "Например" in checks["checkout_examples"]
            checks["personality_prompt_field"] = page.locator(
                "[data-shop-personality-text]").count()
            assert checks["personality_prompt_field"] == 1
            page.screenshot(path=str(OUT / "checkout-personality-desktop.png"))
            close_modal(page)

            # Image package modal: real server metadata says no prompt.
            page.click('[data-shop-product="image_generation"]')
            page.wait_for_selector("[data-shop-pack-size]", timeout=8000)
            checks["image_modal_prompt_fields"] = page.locator(
                "[data-shop-target-prompt]").count()
            assert checks["image_modal_prompt_fields"] == 0
            checks["image_modal_has_prompt_label"] = page.locator(
                "text=Что нарисовать").count()
            assert checks["image_modal_has_prompt_label"] == 0
            checks["image_pack_note"] = page.locator(
                "[data-shop-pack-size]").inner_text().strip()
            assert "5" in checks["image_pack_note"]
            cta = page.locator("[data-shop-confirm]")
            checks["image_cta_disabled"] = cta.is_disabled()
            assert checks["image_cta_disabled"] is False
            checks["image_cta_label"] = cta.inner_text().strip()
            assert "5" in checks["image_cta_label"]
            page.screenshot(
                path=str(OUT / "checkout-image-package-desktop.png"))
            before_state = http_json(f"{base_url}/__stand__/state")
            before_ids = {o["order_id"] for o in before_state["orders"]}
            checkout_requests.clear()
            cta.click()
            page.wait_for_timeout(1500)
            after_state = http_json(f"{base_url}/__stand__/state")
            new_orders = [o for o in after_state["orders"]
                          if o["order_id"] not in before_ids]
            checks["image_checkout_request"] = (
                checkout_requests[-1] if checkout_requests else {})
            checks["image_checkout_new_orders"] = new_orders
            assert checks["image_checkout_request"].get("product_key") == (
                "image_generation")
            assert checks["image_checkout_request"].get("target") is None
            assert len(new_orders) == 1, new_orders
            assert new_orders[0]["product_key"] == "image_generation"
            assert new_orders[0]["status"] == "awaiting_payment"
            close_modal(page)

            # Active tab: real API + rendered rows, vote countdown from
            # shop_votes closes_at, cancel control on each live obligation.
            page.click('[data-shop-tab="active"]')
            page.wait_for_selector("[data-shop-active-order]", timeout=8000)
            orders_api = api_orders(page)
            active_api = [o for o in orders_api if o.get("active")]
            active_rows = page.locator("[data-shop-active-order]")
            checks["active_api"] = [
                {k: o.get(k) for k in (
                    "order_id", "product_key", "detail", "status_label",
                    "active", "active_state", "active_until", "scope",
                    "can_cancel", "cancel_kind", "cancel_label")}
                for o in active_api]
            checks["active_rows"] = [
                {"order_id": active_rows.nth(i).get_attribute(
                    "data-shop-active-order"),
                 "text": active_rows.nth(i).inner_text().strip()}
                for i in range(active_rows.count())]
            assert len(checks["active_rows"]) == len(active_api)
            active_ids = {o["order_id"] for o in checks["active_rows"]}
            for key in ("personality_chat_a", "personality_chat_b", "task_active",
                        "moderation_active", "avatar_active", "vote_open",
                        "personality_chat_c"):
                assert seeded[key] in active_ids, (key, active_ids)
            joined_active = "\n".join(r["text"] for r in checks["active_rows"])
            assert "Доисторический человек" in joined_active
            assert "Идёт голосование" in joined_active
            assert "Во всех чатах" in joined_active
            assert "мут — Лёха" in joined_active
            assert "Выполнено" not in joined_active

            vote_row = page.locator(
                f'[data-shop-active-order="{seeded["vote_open"]}"]').inner_text()
            checks["vote_countdown_text"] = vote_row
            assert "23 ч" not in vote_row and "дн" not in vote_row, vote_row
            assert ("10 мин" in vote_row or "9 мин" in vote_row), vote_row
            vote_api = next(o for o in active_api
                            if o["order_id"] == seeded["vote_open"])
            vote_until = datetime.fromisoformat(
                str(vote_api["active_until"]).replace("Z", "+00:00"))
            checks["vote_active_until_epoch"] = int(vote_until.timestamp())
            checks["vote_expected_closes_at"] = seeded_meta.get(
                "vote_closes_at")
            assert int(vote_until.timestamp()) == int(
                seeded_meta["vote_closes_at"])
            role_ttl_end = int(datetime.fromisoformat(
                str(vote_api["created_at"]).replace("Z", "+00:00")
            ).timestamp()) + int(seeded_meta["vote_role_duration_seconds"])
            checks["vote_role_ttl_end_epoch"] = role_ttl_end
            assert int(vote_until.timestamp()) != role_ttl_end

            cancel_rows = [
                o for o in active_api if o.get("can_cancel")]
            cancel_buttons = page.locator("[data-shop-order-cancel]")
            checks["active_cancel_expected_ids"] = sorted(
                o["order_id"] for o in cancel_rows)
            checks["active_cancel_button_count"] = cancel_buttons.count()
            assert cancel_buttons.count() == len(cancel_rows)
            checks["active_cancel_labels"] = [
                cancel_buttons.nth(i).inner_text().strip()
                for i in range(cancel_buttons.count())]
            assert set(checks["active_cancel_labels"]) == {"Остановить"}
            for row in cancel_rows:
                loc = page.locator(
                    f'[data-shop-active-order="{row["order_id"]}"] '
                    "[data-shop-order-cancel]")
                assert loc.count() == 1, row["order_id"]
            avatar_row = page.locator(
                f'[data-shop-active-order="{seeded["avatar_active"]}"]'
            ).inner_text()
            checks["avatar_row_without_cancel"] = avatar_row
            assert "Остановить" not in avatar_row and "Отменить" not in avatar_row
            page.screenshot(path=str(OUT / "active-services-desktop.png"))

            # ── Mobile 390x844 (same real stand, before cancel) ─────────
            ctx_m, page_m = open_page(
                browser, base_url, init_data, width=390, height=844,
                path="/web/shop", pagelog=errors)
            page_m.screenshot(path=str(OUT / "storefront-mobile-390.png"))
            page_m.click('[data-shop-product="image_generation"]')
            page_m.wait_for_selector("[data-shop-pack-size]", timeout=8000)
            assert page_m.locator("[data-shop-target-prompt]").count() == 0
            assert page_m.locator("[data-shop-confirm]").is_enabled()
            page_m.screenshot(
                path=str(OUT / "checkout-image-package-mobile-390.png"))
            close_modal(page_m)
            page_m.click('[data-shop-tab="active"]')
            page_m.wait_for_selector("[data-shop-active-order]", timeout=8000)
            checks["active_mobile_first_row"] = " | ".join(
                page_m.locator("[data-shop-active-order]").first
                .inner_text().splitlines())
            checks["mobile_cancel_buttons"] = page_m.locator(
                "[data-shop-order-cancel]").count()
            assert checks["mobile_cancel_buttons"] == len(cancel_rows)
            page_m.screenshot(
                path=str(OUT / "active-services-mobile-390.png"))
            page_m.click('[data-shop-tab="orders"]')
            page_m.wait_for_selector("[data-shop-orders-list]", timeout=8000)
            page_m.screenshot(path=str(OUT / "orders-mobile-390.png"))
            overflow = page_m.evaluate(
                "document.documentElement.scrollWidth"
                " - document.documentElement.clientWidth")
            checks["mobile_horizontal_overflow_px"] = int(overflow)
            assert int(overflow) <= 1, overflow
            ctx_m.close()

            # ── Web admin shell /web/#/shop (shared templates, real API) ─
            ctx_a, page_a = open_page(
                browser, base_url, init_data, width=1280, height=900,
                path="/web/#/shop", pagelog=errors)
            checks["web_admin_intro"] = page_a.locator(
                "[data-shop-intro]").inner_text().strip()
            assert "Выбери услугу" in checks["web_admin_intro"]
            page_a.click('[data-shop-product="image_generation"]')
            page_a.wait_for_selector("[data-shop-pack-size]", timeout=8000)
            assert page_a.locator("[data-shop-target-prompt]").count() == 0
            assert page_a.locator("[data-shop-confirm]").is_enabled()
            close_modal(page_a)
            page_a.click('[data-shop-tab="active"]')
            page_a.wait_for_selector("[data-shop-active-order]", timeout=8000)
            checks["web_admin_active_row_count"] = page_a.locator(
                "[data-shop-active-order]").count()
            checks["web_admin_active_cancel_buttons"] = page_a.locator(
                "[data-shop-order-cancel]").count()
            assert checks["web_admin_active_row_count"] == len(active_api)
            assert checks["web_admin_active_cancel_buttons"] == len(cancel_rows)
            page_a.screenshot(
                path=str(OUT / "web-admin-active-desktop.png"))
            page_a.click('[data-shop-tab="orders"]')
            page_a.wait_for_selector("[data-shop-orders-list]", timeout=8000)
            admin_rows = {}
            for i in range(page_a.locator("[data-shop-order]").count()):
                row = page_a.locator("[data-shop-order]").nth(i)
                admin_rows[row.get_attribute("data-shop-order")] = (
                    row.inner_text().strip())
            checks["web_admin_purchase_rows"] = admin_rows
            assert "Заменена новой услугой" in admin_rows[
                seeded["personality_replaced_old"]]
            assert "Отменено" in admin_rows[seeded["personality_stopped"]]
            assert "Выполнено" not in admin_rows[seeded["personality_chat_b"]]
            page_a.screenshot(
                path=str(OUT / "web-admin-orders-desktop.png"))
            ctx_a.close()

            # ── Real stop from rendered Active tab ──────────────────────
            page.on("dialog", lambda dialog: dialog.accept())
            stop_id = seeded["personality_chat_a"]
            stop_button = page.locator(
                f'[data-shop-active-order="{stop_id}"] '
                "[data-shop-order-cancel]")
            assert stop_button.count() == 1
            stop_button.click()
            page.wait_for_selector(
                f'[data-shop-active-order="{stop_id}"]',
                state="detached", timeout=8000)
            page.wait_for_timeout(400)
            checks["after_cancel_active_rows"] = [
                {"order_id": active_rows.nth(i).get_attribute(
                    "data-shop-active-order"),
                 "text": active_rows.nth(i).inner_text().strip()}
                for i in range(active_rows.count())]
            assert all(r["order_id"] != stop_id
                       for r in checks["after_cancel_active_rows"])
            assert any(r["order_id"] == seeded["personality_chat_b"]
                       for r in checks["after_cancel_active_rows"])
            checks["cancel_notice"] = (
                page.locator("[data-shop-notice]").inner_text().strip()
                if page.locator("[data-shop-notice]").count() else "")
            assert "Действие остановлено" in checks["cancel_notice"]
            cancel_state = http_json(f"{base_url}/__stand__/state")
            checks["effect_cancel_calls"] = cancel_state[
                "effect_cancel_calls"]
            assert any(call["order_id"] == stop_id
                       and call["actor_source"] == "shop_web"
                       for call in checks["effect_cancel_calls"])
            page.screenshot(
                path=str(OUT / "active-after-cancel-desktop.png"))

            # Purchases: truthful labels for active/stopped/replaced/completed.
            page.click('[data-shop-tab="orders"]')
            page.wait_for_selector("[data-shop-orders-list]", timeout=8000)
            order_rows = page.locator("[data-shop-order]")
            purchase_rows = {}
            for i in range(order_rows.count()):
                row = order_rows.nth(i)
                purchase_rows[row.get_attribute("data-shop-order")] = (
                    row.inner_text().strip())
            checks["purchase_rows"] = purchase_rows
            orders_after = api_orders(page)
            checks["orders_api_after_cancel"] = [
                {k: o.get(k) for k in (
                    "order_id", "product_key", "detail", "status",
                    "display_status", "status_label", "active",
                    "active_state", "can_cancel")}
                for o in orders_after]
            assert "Отменено" in purchase_rows[stop_id]
            assert "Отменено" in purchase_rows[seeded["personality_stopped"]]
            assert "Заменена новой услугой" in purchase_rows[
                seeded["personality_replaced_old"]]
            assert "Выполнено" in purchase_rows[seeded["personality_expired"]]
            assert "Выполнено" in purchase_rows[seeded["image_pack"]]
            assert "Ожидаю оплату" in purchase_rows[
                new_orders[0]["order_id"]]
            for oid in (seeded["personality_chat_b"], seeded["task_active"],
                        seeded["moderation_active"], seeded["avatar_active"],
                        seeded["vote_open"]):
                assert "Выполнено" not in purchase_rows[oid], (
                    oid, purchase_rows[oid])
            assert "Действует до" in purchase_rows[
                seeded["avatar_active"]]
            assert "Идёт голосование" in purchase_rows[seeded["vote_open"]]
            page.screenshot(path=str(OUT / "orders-desktop.png"))
            ctx.close()
        finally:
            browser.close()
    checks["page_errors"] = errors
    assert not errors, errors
    checks["surface"] = (
        "local isolated real FastAPI/Web/Mini App stand (real product code, "
        "real SQLite/catalog/orders/API/UI; external Telegram/Stars/model/"
        "effect-liveness/config boundaries simulated)")
    checks["not_official_client"] = True
    checks["candidate_commit"] = state.get("candidate_commit")
    checks["product_tree"] = state.get("product_tree")
    checks["seeded"] = seeded
    return checks


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--root", default="")
    parser.add_argument("--port", default=0, type=int)
    args = parser.parse_args()

    if args.serve:
        if not args.root or not args.port:
            parser.error("--serve requires --root and --port")
        return serve_mode(args)

    tmp_root = Path(tempfile.mkdtemp(
        prefix="shop-render-", dir="/tmp/opencode"))
    log_path = tmp_root / "stand.log"
    port = free_port()
    base_url = f"http://127.0.0.1:{port}"
    proc = None
    try:
        env = dict(os.environ)
        env.setdefault("ADMINBOT_SKIP_DOTENV", "1")
        env["PYTHONPATH"] = str(ROOT) + os.pathsep + env.get("PYTHONPATH", "")
        with log_path.open("w", encoding="utf-8") as log_file:
            proc = subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()),
                 "--serve", "--root", str(tmp_root), "--port", str(port)],
                stdout=log_file, stderr=subprocess.STDOUT, env=env)
            wait_server(base_url, proc, log_path)
            state = http_json(f"{base_url}/__stand__/state")
            checks = run_checks(base_url, state)
        (OUT / "rendered-checks.json").write_text(
            json.dumps(checks, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps({
            "candidate": checks.get("candidate_commit"),
            "surface": checks.get("surface"),
            "checks": len(checks),
            "active_rows": len(checks.get("active_rows") or []),
            "purchase_rows": len(checks.get("purchase_rows") or {}),
        }, ensure_ascii=False))
        return 0
    finally:
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=5)
        shutil.rmtree(tmp_root, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
