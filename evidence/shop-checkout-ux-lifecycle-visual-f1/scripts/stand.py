#!/usr/bin/env python3
"""Independent isolated local Web/Mini App stand for SHOP-CHECKOUT-UX-LIFECYCLE-01.

Runs the *real* product code of exact candidate
03a96c7668faac93c9f19e7712f8e3fdf9e83ad5:
- real web.app.create_app (FastAPI), real web/shop.html, web/index.html,
  web/app.js and web/static assets;
- real shop API routers, ShopPaymentService, ShopConfigResolver, OrderService,
  SQLiteShopStore, ShopModerationIntake, ShopVoteStore, ShopVoteLifecycle;
- real product metadata PRODUCT_SPECS rendered by the real UI.

Only external boundaries are simulated in this throw-away process and are
labelled as such:
- Telegram initData token / Bot API / membership is a local synthetic identity;
- payment is an isolated simulated Stars success (no real spend);
- the semantic intent model boundary returns a fixed JSON intent;
- external personality/task/moderation effect liveness is a controllable map
  (an external Telegram-effect fact), while order/store/API/UI stay real;
- external global bot_settings/chat_params storage is an in-memory cache that
  can be changed through a stand-only control endpoint to prove the UI follows
  server configuration instead of hardcoded prices;
- stand-only delay/fail controls simulate external transport failure/loading
  to inspect real UI loading/error states.

The SQLite databases live under the throw-away run root.  No production
storage, network, Telegram or real Stars are used.  This is not an official
Telegram client and not a production deployment.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import json
import os
import sys
import types
from datetime import datetime, timedelta, timezone
from pathlib import Path

import hashlib
import hmac
import time
import urllib.parse

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("ADMINBOT_SKIP_DOTENV", "1")
TEST_BOT_TOKEN = "123456:ISOLATED_VISUAL_STAND_TOKEN"

from config.settings import settings  # noqa: E402
from services.permissions import Permissions  # noqa: E402
from services import hot_config as hot  # noqa: E402
from services import chat_params as chat_params_mod  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.shop_config import ShopConfigResolver  # noqa: E402
from services.shop_catalog import ProductKey, MappingSettings  # noqa: E402
from services.shop_context import (  # noqa: E402
    AccessSnapshot,
    RestrictionState,
    ShopContextProvider,
    SlotState,
    ViewerContext,
)
from services.shop_execution import ShopEffectRegistry  # noqa: E402
from services.shop_orders import (  # noqa: E402
    OrderService,
    OrderStatus,
    PaymentRecord,
)
from services.shop_service import ShopPaymentService  # noqa: E402
from services.shop_store import SQLiteShopStore  # noqa: E402
from services.shop_votes import (  # noqa: E402
    KIND_PERSONALITY,
    VOTE_OPEN,
    ShopVoteStore,
    VoteRecord,
)
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from services.shop_vote_lifecycle import ShopVoteLifecycle  # noqa: E402
from services import shop_personality_effect as personality_effect_mod  # noqa: E402
from services import shop_task_effect as task_effect_mod  # noqa: E402
from services import shop_moderation_effect as moderation_effect_mod  # noqa: E402
from services import shop_config as shop_config_mod  # noqa: E402
from handlers import shop as handlers_shop  # noqa: E402
from handlers import shop_votes as handlers_votes  # noqa: E402

CANDIDATE = "03a96c7668faac93c9f19e7712f8e3fdf9e83ad5"
CANDIDATE_TREE = "69e0e0ccde165f225ffebafa24241d4a2dfa1117"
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


def make_init_data(user_id: int, *, token: str = TEST_BOT_TOKEN,
                   auth_date: int | None = None) -> str:
    ts = int(auth_date if auth_date is not None else time.time())
    fields = {
        "auth_date": str(ts),
        "query_id": "AAHvisualstand",
        "user": json.dumps({"id": int(user_id),
                            "first_name": f"U{user_id}",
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


class IsolatedCache:
    """ConfigCache-compatible in-memory external bot_settings boundary."""

    is_initialized = True
    pg_available = True
    pg = None

    def __init__(self, values: dict | None = None) -> None:
        self._roles = {
            "admin": Permissions(wildcard=True),
            "user": Permissions(),
        }
        self.values: dict = dict(values or {})
        self.written: list = []

    def get(self, key, default=None):
        return self.values.get(key, default)

    async def set_many(self, items, **_kwargs) -> None:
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
        return self._roles.get(role_name, Permissions())

    def get_permissions_by_telegram_id(self, telegram_id: int):
        return self.get_permissions(self.get_role(telegram_id))

    def roles(self):
        return {
            "admin": {"role_type": "global_admin"},
            "user": {"role_type": "user"},
        }


class InMemoryChatParamsCache:
    """External chat_params storage boundary (no PostgreSQL in this stand)."""

    def __init__(self) -> None:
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

    def write(self, chat_id, patch, *, expected_updated_at=None):
        key = int(chat_id)
        root = self._root(key)
        for ns in ("overrides", "gates", "keys", "perm_overrides"):
            if ns in patch and isinstance(patch[ns], dict):
                root[ns] = copy.deepcopy(patch[ns])
        self.docs[key] = root
        self.updated[key] = self._stamp()
        return {"ok": True, "updated_at": self.updated[key]}


class CacheAccessPort:
    async def snapshot(self, user_id: int, chat_id) -> AccessSnapshot:
        return AccessSnapshot(
            True,
            ViewerContext(
                user_id=int(user_id),
                is_global_admin=False,
                global_admin_acl=False,
                is_chat_admin=False,
            ),
        )


class FakeSlot:
    async def slot_state(self, **_kwargs) -> SlotState:
        return SlotState(True)


class FakeVote:
    async def available(self, chat_id) -> bool:
        return True


class FreshRestrictionPort:
    async def remaining(self, **_kwargs):
        return RestrictionState(indefinite=False, remaining_seconds=0,
                                revision=0)


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[dict] = []

    async def enqueue(self, order, grant_id):
        self.jobs.append({"order_id": order.order_id, "grant_id": grant_id})
        return f"job:{order.order_id}"


class FakeGrants:
    available = True

    def __init__(self) -> None:
        self.issued: list[str] = []

    async def issue_for_order(self, order):
        self.issued.append(order.order_id)
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return False


class FakeBot:
    """Telegram external boundary: invoices/members/messages only."""

    id = BOT_ID

    def __init__(self) -> None:
        self.invoices: list[dict] = []
        self.messages: list[dict] = []
        self.polls: list[dict] = []

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(kwargs)
        return "https://t.me/$isolated-visual-test-invoice"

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
        titles = {int(c["chat_id"]): c["title"] for c in CHATS}
        cid = int(chat_id)
        return types.SimpleNamespace(
            id=cid, type="supergroup",
            title=titles.get(cid, f"Чат {cid}"))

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
            user=types.SimpleNamespace(id=1, username="owner",
                                       first_name="Owner", last_name="",
                                       is_bot=False))]


class SwitchableIntentLLM:
    """External semantic-model boundary only (no model key in this process)."""

    def __init__(self, payload: str) -> None:
        self.payload = payload
        self.calls: list[list[dict]] = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        return self.payload


class TaskPlannerStub:
    """External task-plan compiler boundary (real planner is an LLM)."""

    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def __call__(self, *, order, text):
        self.calls.append({"text": str(text or "")})
        return {
            "steps": [{"action": "deliver", "text": "готово"}],
            "trigger": {"kind": "at", "at": 4102444800},
            "limits": {"max_runs": 1},
        }


class LiveEffectMap:
    """External Telegram effect-liveness boundary (controllable per order).

    This models only whether the external applied Telegram directive/overlay
    is still live; order lifecycle, store, API and UI remain real.
    """

    def __init__(self, live: dict[str, bool] | None = None) -> None:
        self.live: dict[str, bool] = dict(live or {})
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



def finalize_order(orders, order, *, now):
    if order.status is OrderStatus.AWAITING_PAYMENT and order.quote is not None:
        quote = order.quote
        if int(quote.actual_price_xtr or 0) > 0:
            payment = PaymentRecord(
                charge_id=f"isolated-charge-{order.order_id}",
                amount_xtr=int(quote.actual_price_xtr), currency="XTR",
                payer_user_id=BUYER_ID, payload_nonce=quote.nonce,
                paid_at=now)
            order = orders.mark_paid(order.order_id, payment, now=now)
        else:
            order = orders.authorize_free(
                order.order_id, expected_version=order.version,
                idempotency_key=f"isolated-free-{order.order_id}", now=now)
    if order.status is OrderStatus.PAID:
        order = orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key=f"isolated-exec-{order.order_id}", now=now)
    elif order.status is OrderStatus.AUTHORIZED_UNPAID:
        order = orders.start_execution(
            order.order_id, expected_version=order.version,
            idempotency_key=f"isolated-exec-{order.order_id}", now=now)
    if order.status is OrderStatus.EXECUTING:
        order = orders.mark_delivered(
            order.order_id, expected_version=order.version,
            idempotency_key=f"isolated-deliver-{order.order_id}",
            execution_ref=f"isolated-directive:{order.order_id}", now=now)
    return order


async def create_delivered(service, orders, *, key, chat_id, duration,
                           target, now, price_paid=True, direct=False,
                           start_only=False):
    result = await service.start_purchase(
        key, user_id=BUYER_ID, chat_id=chat_id, duration_seconds=duration,
        target=target, now=now)
    order = result.order
    if start_only:
        if order.status is OrderStatus.AWAITING_PAYMENT and order.quote is not None:
            if int(order.quote.actual_price_xtr or 0) > 0:
                payment = PaymentRecord(
                    charge_id=f"isolated-charge-{order.order_id}",
                    amount_xtr=int(order.quote.actual_price_xtr),
                    currency="XTR", payer_user_id=BUYER_ID,
                    payload_nonce=order.quote.nonce, paid_at=now)
                order = orders.mark_paid(order.order_id, payment, now=now)
            else:
                order = orders.authorize_free(
                    order.order_id, expected_version=order.version,
                    idempotency_key=f"isolated-free-{order.order_id}", now=now)
        if order.status is OrderStatus.PAID or order.status is OrderStatus.AUTHORIZED_UNPAID:
            order = orders.start_execution(
                order.order_id, expected_version=order.version,
                idempotency_key=f"isolated-judge-{order.order_id}", now=now)
        return order
    return finalize_order(orders, order, now=now)


async def build_app(run_root: Path, *, seed_delay_ms: int = 0,
                    seed_fail: str = ""):
    run_root = Path(run_root)
    run_root.mkdir(parents=True, exist_ok=True)

    cache = IsolatedCache(catalog_values())
    hot.set_config_cache(cache)
    chat_cache = InMemoryChatParamsCache()
    chat_params_mod.set_chat_params_cache(chat_cache)

    resolver = ShopConfigResolver(
        settings=cache,
        chat_params_reader=lambda cid: chat_cache.get_chat_params_full_checked(cid))
    shop_config_mod.set_shop_config_resolver(resolver)

    import web.api.deps as deps_mod
    deps_mod.settings = types.SimpleNamespace(API_TOKEN=TEST_BOT_TOKEN)

    database = DatabaseService(str(run_root / "adminbot.db"))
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

    shop_store = SQLiteShopStore(str(run_root / "shop.db"))
    import sqlite3 as _sqlite3
    from services import shop_claims as _shop_claims
    _claim_conn = _sqlite3.connect(str(run_root / "shop.db"))
    try:
        for statement in _shop_claims.SHOP_CLAIMS_DDL:
            _claim_conn.execute(statement)
        _claim_conn.commit()
    finally:
        _claim_conn.close()
    vote_store = ShopVoteStore(str(run_root / "vote.db"))
    catalog = resolver.catalog_for(resolver.scope_global())
    orders = OrderService(shop_store, catalog)
    bot = FakeBot()
    queue = FakeQueue()
    grants = FakeGrants()
    effects = ShopEffectRegistry()
    for key in ProductKey:
        async def handler(order, *, grant_id, job_id, action_key, _key=key):
            return f"effect:{_key.value}:{order.order_id}"
        effects.register(key, handler)
    provider = ShopContextProvider(
        catalog=catalog,
        access_port=CacheAccessPort(),
        slot_port=FakeSlot(),
        vote_port=FakeVote(),
        effects=effects,
        now_fn=touch_ts,
    )
    service = ShopPaymentService(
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
    service.context_provider._moderation_state_port = FreshRestrictionPort()
    handlers_shop.setup_shop(service)
    intent_llm = SwitchableIntentLLM(json.dumps({
        "capability": "mute", "duration_seconds": 3600,
        "target_mention": "u5005", "needs_clarification": False,
    }))
    intake = ShopModerationIntake(
        store=vote_store, service=service, llm=intent_llm,
        now_fn=lambda: int(time.time()), db=database)
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=orders, bot=bot, grants=grants,
        db=database, now_fn=lambda: int(time.time()))
    handlers_votes.setup_shop_votes(intake=intake, lifecycle=lifecycle)

    live_effects = LiveEffectMap()
    personality_effect_mod.set_default_effect(live_effects)
    task_effect_mod.set_default_effect(live_effects)
    moderation_effect_mod.set_default_effect(live_effects)

    now = touch_ts()
    seeded: dict[str, str] = {}

    async def deliver(key, chat, text, duration, target=None, *, at=None,
                      paid=True, now_key=None):
        moment = at or now
        if target is None:
            if key is ProductKey.PERSONALITY:
                target = {"chat_id": chat, "text": text}
            elif key is ProductKey.TASK:
                target = {"chat_id": chat, "text": text}
            elif key is ProductKey.AVATAR:
                target = {"chat_id": chat, "file_id": "isolated-avatar-photo",
                          "description": text}
            else:
                target = {"chat_id": chat, "text": text}
        order = await create_delivered(
            service, orders, key=key, chat_id=chat, duration=duration,
            target=target, now=moment, price_paid=paid)
        if now_key:
            seeded[now_key] = order.order_id
        return order

    # 1) Active personality in CHAT_A (live)
    p_a = await deliver(ProductKey.PERSONALITY, CHAT_A,
                        "Доисторический человек", 604800,
                        now_key="personality_chat_a")
    # 2) Active personality in another chat (same category, different scope)
    p_b = await deliver(ProductKey.PERSONALITY, CHAT_B,
                        "Космонавт-экскурсовод", 604800,
                        now_key="personality_chat_b")
    # 3) Active task in CHAT_A (live, duration term)
    task_order = await deliver(ProductKey.TASK, CHAT_A,
                               "Отвечать Лёхе на латинском", 604800,
                               now_key="task_active")
    # 4) Active moderation in CHAT_A (live) via real semantic intake
    intent_llm.payload = json.dumps({
        "capability": "mute", "duration_seconds": 86400,
        "target_mention": "u5005", "needs_clarification": False,
    })
    mod_out = await intake.describe(
        user_id=BUYER_ID, chat_id=CHAT_A, product_key="moderation",
        text="Замутить Лёху на день")
    if mod_out.status != "preview":
        raise RuntimeError(f"moderation seed expected preview: {mod_out.status} {mod_out.text}")
    mod_confirm = await intake.confirm(
        user_id=BUYER_ID, chat_id=CHAT_A, session_id=mod_out.session_id,
        expected_fingerprint=str(mod_out.preview.get("fingerprint") or ""))
    mod_order = order_service_get = orders.store.get(mod_confirm.order_id)
    if mod_order is None:
        raise RuntimeError("moderation seed order missing")
    mod_order = finalize_order(orders, mod_order, now=now)
    seeded["moderation_active"] = mod_order.order_id

    # 5) Active avatar (global scope) in CHAT_A origin
    avatar_order = await deliver(ProductKey.AVATAR, CHAT_A, "Ночной город",
                                 86400, now_key="avatar_active")

    # 6) Pending open vote (personality vote) — real vote store row.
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
        raise RuntimeError(f"vote seed expected preview: {vote_out.status} {vote_out.text}")
    vote_confirm = await intake.confirm(
        user_id=BUYER_ID, chat_id=CHAT_A, session_id=vote_out.session_id,
        expected_fingerprint=str(vote_out.preview.get("fingerprint") or ""))
    vote_order = orders.store.get(vote_confirm.order_id)
    if vote_order.status is OrderStatus.AWAITING_PAYMENT and vote_order.quote is not None:
        qv = vote_order.quote
        if int(qv.actual_price_xtr or 0) > 0:
            payment_v = PaymentRecord(
                charge_id=f"isolated-charge-{vote_order.order_id}",
                amount_xtr=int(qv.actual_price_xtr), currency="XTR",
                payer_user_id=BUYER_ID, payload_nonce=qv.nonce, paid_at=now)
            vote_order = orders.mark_paid(vote_order.order_id, payment_v, now=now)
        else:
            vote_order = orders.authorize_free(
                vote_order.order_id, expected_version=vote_order.version,
                idempotency_key=f"isolated-free-{vote_order.order_id}", now=now)
    if vote_order.status in (OrderStatus.PAID, OrderStatus.AUTHORIZED_UNPAID):
        vote_order = orders.start_execution(
            vote_order.order_id, expected_version=vote_order.version,
            idempotency_key=f"isolated-exec-{vote_order.order_id}", now=now)
    vote_record = VoteRecord(
        vote_id=f"isolated-vote-{vote_order.order_id}",
        kind=KIND_PERSONALITY,
        order_id=vote_order.order_id,
        grant_id=f"isolated-grant-{vote_order.order_id}",
        chat_id=CHAT_A,
        scope_key=f"chat:{CHAT_A}",
        buyer_user_id=BUYER_ID,
        revision=1,
        state=VOTE_OPEN,
        intent={"effective_quorum": 2, "eligible_voters": 5,
                "decision_mode": "poll"},
        question="Принять предложенную личность на 1 день?",
        proposal_text="Мудрый библиотекарь",
        description="Мудрый библиотекарь",
        closes_at=int(now.timestamp()) + 600,
        created_at=int(now.timestamp()),
        updated_at=int(now.timestamp()),
    )
    vote_store.create(vote_record)
    seeded["vote_open"] = vote_order.order_id

    # 7) Expired delivered personality (hidden from active, appears purchases)
    expired = await deliver(ProductKey.PERSONALITY, CHAT_A,
                            "Василиса Премудрая", 3600,
                            at=now - timedelta(hours=3),
                            now_key="personality_expired")
    # 8) Stopped delivered personality (cancelled active session)
    stopped_initial = await deliver(ProductKey.PERSONALITY, CHAT_B,
                                    "Робот-учитель", 604800,
                                    at=now - timedelta(days=1))
    stopped = orders.cancel_active_session(
        stopped_initial.order_id, expected_version=stopped_initial.version,
        idempotency_key=f"isolated-stop-{stopped_initial.order_id}",
        reason="buyer_cancelled_active_session", now=now)
    seeded["personality_stopped"] = stopped.order_id
    # 9) Replaced/superseded personality in CHAT_C:
    #    old delivered order + formal replacement row; new active order.
    old_replaced = await deliver(ProductKey.PERSONALITY, CHAT_C,
                                 "Старый сторож", 604800,
                                 at=now - timedelta(days=1))
    new_holder = await deliver(ProductKey.PERSONALITY, CHAT_C,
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

    # 10) Image generation pack purchase (purchases only, no active service)
    img_order = None
    try:
        res = await service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=BUYER_ID, chat_id=CHAT_A,
            target=None, now=now)
        img_order = finalize_order(orders, res.order, now=now)
        seeded["image_pack"] = img_order.order_id
    except Exception as exc:  # pragma: no cover — reported in state
        seeded["image_pack_error"] = f"{type(exc).__name__}: {exc}"

    # Effect liveness boundary: active delivered personality/task/moderation live
    live_effects.live.update({
        p_a.order_id: True,
        p_b.order_id: True,
        task_order.order_id: True,
        mod_order.order_id: True,
        new_holder.order_id: True,
        expired.order_id: False,
        stopped.order_id: False,
        old_replaced.order_id: False,
    })
    # Avatar/generation and vote activity are decided by real order/status
    # fields; moderation active uses the controllable external effect map.

    from web.app import create_app
    app = create_app(cache)

    # Boot shim: only external chat directory/config shell (not shop prices,
    # orders, payment or auth).  Real initData auth still runs in deps.
    from fastapi.responses import JSONResponse, HTMLResponse
    from starlette.requests import Request as StarletteRequest

    controls = {
        "delay_ms": int(seed_delay_ms),
        "delay_cancel_ms": 0,
        "fail_catalog": False,
        "fail_orders": False,
        "fail_balance": False,
        "fail_shop": False,
        "fail_cancel": False,
    }

    async def _boot_shim(request: StarletteRequest, call_next):
        path = request.url.path
        if path == "/api/config" and request.method == "GET":
            response = JSONResponse({
                "ok": True, "items": [], "sections": [], "values": {},
                "note": "isolated visual stand boot shell (not a product response)",
            })
            response.headers["X-Stand-Shim"] = "config-boot"
            return response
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
                response = JSONResponse({
                    "role_global": "user",
                    "role_chat": None,
                    "is_global_admin": False,
                    "is_local_admin": False,
                    "rank": 1,
                    "chats": [
                        {"chat_id": c["chat_id"], "role": "member"}
                        for c in CHATS
                    ],
                })
            else:
                response = JSONResponse([
                    {
                        "chat_id": c["chat_id"],
                        "title": c["title"],
                        "photo_file_id": None,
                        "is_active": True,
                        "access": "member",
                    }
                    for c in CHATS
                ] + [{
                    "chat_id": user_id,
                    "title": "Личные сообщения",
                    "photo_file_id": None,
                    "is_active": True,
                    "access": "dm",
                    "is_dm": True,
                }])
            response.headers["X-Stand-Shim"] = "access-boot"
            return response
        if path == "/__stand__/blank":
            return HTMLResponse("<!doctype html><title>stand blank</title>ok")
        if controls["delay_ms"] and path in (
                "/api/shop/catalog", "/api/shop/orders", "/api/shop/balance"):
            await asyncio.sleep(controls["delay_ms"] / 1000.0)
        if controls["fail_catalog"] and path == "/api/shop/catalog":
            return JSONResponse({"detail": "Магазин временно недоступен. Повторите попытку позже."},
                                status_code=503)
        if controls["fail_orders"] and path == "/api/shop/orders":
            return JSONResponse({"detail": "Не удалось прочитать ваши покупки — статус покупок неизвестен. Повторите позже."},
                                status_code=503)
        if controls["fail_balance"] and path == "/api/shop/balance":
            return JSONResponse({"detail": "Баланс генераций временно недоступен. Повторите позже."},
                                status_code=503)
        if (request.method == "POST"
                and path.startswith("/api/shop/orders/")
                and path.endswith("/cancel")):
            if controls["delay_cancel_ms"]:
                await asyncio.sleep(controls["delay_cancel_ms"] / 1000.0)
            if controls["fail_cancel"]:
                return JSONResponse(
                    {"detail": "Не удалось изменить заказ. Попробуйте позже."},
                    status_code=503)
        if controls["fail_shop"] and path.startswith("/api/shop/"):
            return JSONResponse({"detail": "Магазин временно недоступен. Повторите попытку позже."},
                                status_code=503)
        return await call_next(request)

    app.middleware("http")(_boot_shim)

    from fastapi import Body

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
            "quote_terms": (copy.deepcopy(order.quote.terms)
                            if order.quote is not None else None),
            "quote_duration_seconds": (order.quote.duration_seconds
                                       if order.quote is not None else None),
            "live": live_effects.live.get(order.order_id),
        }

    @app.get("/__stand__/state")
    async def stand_state():
        all_orders = shop_store.list_all(limit=500)
        vote_rows = []
        for _order in all_orders:
            try:
                _rows = vote_store.list_for_order(str(_order.order_id))
            except Exception:
                _rows = []
            for _vote in _rows:
                vote_rows.append({
                    "vote_id": _vote.vote_id,
                    "order_id": str(_vote.order_id),
                    "state": _vote.state,
                    "closes_at": int(_vote.closes_at),
                    "created_at": int(_vote.created_at),
                    "scope_key": _vote.scope_key,
                })
        try:
            replacement_rows = [
                {"replacement_id": r.replacement_id,
                 "old_order_id": r.replaced_order_id,
                 "new_order_id": r.new_order_id,
                 "state": r.state, "kind": r.kind,
                 "created_at": r.created_at}
                for r in shop_store.list_replacements(limit=100)]
        except Exception:
            replacement_rows = []
        return {
            "ok": True,
            "candidate": CANDIDATE,
            "candidate_tree": CANDIDATE_TREE,
            "chats": CHATS,
            "buyer_id": BUYER_ID,
            "seeded": seeded,
            "values": dict(cache.values),
            "chat_overrides": copy.deepcopy(chat_cache.docs),
            "live_effects": dict(live_effects.live),
            "effect_cancel_calls": list(live_effects.calls),
            "controls": dict(controls),
            "orders": [_order_summary(o) for o in all_orders],
            "votes": vote_rows,
            "replacements": replacement_rows,
            "invoices_count": len(bot.invoices),
            "intake_calls": len(intent_llm.calls),
            "task_planner_calls": len(planner.calls)
            if (planner := getattr(service, "_task_planner", None)) else 0,
        }

    @app.post("/__stand__/config")
    async def stand_config(body: dict = Body(default_factory=dict)):
        for key in body.get("delete") or []:
            cache.values.pop(str(key), None)
        for key, value in (body.get("set") or {}).items():
            cache.values[str(key)] = value
        await resolver.invalidate(None)
        return {"ok": True, "values": dict(cache.values)}

    @app.post("/__stand__/chat_config")
    async def stand_chat_config(body: dict = Body(default_factory=dict)):
        chat_id = int(body.get("chat_id"))
        overrides = body.get("overrides") or {}
        root = chat_cache.docs.setdefault(chat_id, {"overrides": {}})
        root.setdefault("overrides", {}).update(overrides)
        chat_cache.updated[chat_id] = datetime.now(timezone.utc).isoformat()
        await resolver.invalidate(chat_id)
        return {"ok": True, "chat_overrides": copy.deepcopy(chat_cache.docs)}

    @app.post("/__stand__/effect")
    async def stand_effect(body: dict = Body(default_factory=dict)):
        order_id = str(body.get("order_id") or "")
        if not order_id:
            return {"ok": False, "reason": "order_id_required"}
        live_effects.live[order_id] = bool(body.get("live", True))
        return {"ok": True, "order_id": order_id,
                "live": live_effects.live[order_id]}

    @app.post("/__stand__/controls")
    async def stand_controls(body: dict = Body(default_factory=dict)):
        for key in ("delay_ms", "delay_cancel_ms", "fail_catalog",
                    "fail_orders", "fail_balance", "fail_shop", "fail_cancel"):
            if key in body:
                controls[key] = (
                    int(body[key]) if key in ("delay_ms", "delay_cancel_ms")
                    else bool(body[key]))
        return {"ok": True, "controls": dict(controls)}

    @app.post("/__stand__/intent")
    async def stand_intent(body: dict = Body(default_factory=dict)):
        if isinstance(body.get("payload"), (dict, list)):
            intent_llm.payload = json.dumps(body["payload"], ensure_ascii=False)
        elif isinstance(body.get("payload"), str):
            intent_llm.payload = body["payload"]
        return {"ok": True}

    app.state.executor = {
        "shop_store": shop_store,
        "vote_store": vote_store,
        "service": service,
        "orders": orders,
        "bot": bot,
        "cache": cache,
        "catalog": catalog,
        "intake": intake,
        "lifecycle": lifecycle,
        "database": database,
        "resolver": resolver,
        "live_effects": live_effects,
        "seeded": seeded,
    }
    meta = {
        "surface": "local isolated real FastAPI/Web/Mini App stand",
        "not_official_client": True,
        "product_candidate": CANDIDATE,
        "product_candidate_tree": CANDIDATE_TREE,
        "worktree": str(ROOT),
        "head_commit": subprocess_git("rev-parse", "HEAD"),
        "head_tree": subprocess_git("rev-parse", "HEAD^{tree}"),
        "chat_id": CHAT_A,
        "chats": CHATS,
        "buyer_id": BUYER_ID,
        "other_id": OTHER_ID,
        "init_data": make_init_data(BUYER_ID),
        "init_data_other": make_init_data(OTHER_ID),
        "seeded": seeded,
        "initial_values": catalog_values(),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    (run_root / "meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return app, app.state.executor


def subprocess_git(*cmd: str) -> str:
    import subprocess
    try:
        return subprocess.check_output(
            ["git", "-C", str(ROOT), *cmd], text=True).strip()
    except Exception:
        return ""


async def main_async(args) -> None:
    root = Path(args.root)
    root.mkdir(parents=True, exist_ok=True)
    os.environ["IMAGE_ARTIFACT_DIR"] = str(root / "image_artifacts")
    app, state = await build_app(root, seed_delay_ms=args.delay_ms)
    import uvicorn
    print(f"SHOP_UX_VISUAL_STAND_READY http://127.0.0.1:{args.port}", flush=True)
    config = uvicorn.Config(app, host="127.0.0.1", port=int(args.port),
                            log_level="warning", access_log=False)
    await uvicorn.Server(config).serve()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--port", default=47981, type=int)
    ap.add_argument("--delay-ms", default=0, type=int)
    args = ap.parse_args()
    asyncio.run(main_async(args))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
