"""Independent executor bootstrap for the real shop web/Mini App backend.

This is *evidence tooling*, not product code.  It mounts the real
``web.app.create_app`` with the real shop routers and the real
``ShopPaymentService`` / ``ShopModerationIntake`` / ``OrderService`` /
``SQLiteShopStore`` / ``ShopVoteStore``.  Only external boundaries are
simulated (Telegram Bot API invoice/member calls, the Stars payment result,
the effect queue/grants, the task-plan compiler and the moderation L1
transport) exactly as the product's own commercial-path tests do; prices, ACL,
orders, preview material and statuses stay server-side and real.

No network, no real Stars, no production storage: the database lives under a
throw-away run root supplied by the caller.
"""
from __future__ import annotations

import json
import os
import sys
import types
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# The real get_tma_user verifies initData against settings.API_TOKEN.  An
# isolated fake token is used only inside this throw-away process.
TEST_BOT_TOKEN = "123456:EXECUTOR_ISOLATED_TOKEN"
from config.settings import settings  # noqa: E402

from services.permissions import Permissions  # noqa: E402
from services import hot_config as hot  # noqa: E402
from services import chat_access  # noqa: E402
from services.database import DatabaseService  # noqa: E402
from services.shop_catalog import MappingSettings, ShopCatalog, ProductKey  # noqa: E402
from services.shop_context import (  # noqa: E402
    AccessSnapshot,
    SlotState,
    ViewerContext,
    ShopContextProvider,
)
from services.shop_execution import ShopEffectRegistry  # noqa: E402
from services.shop_orders import OrderService  # noqa: E402
from services.shop_service import ShopPaymentService  # noqa: E402
from services.shop_store import SQLiteShopStore  # noqa: E402
from services.shop_votes import ShopVoteStore  # noqa: E402
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from handlers import shop as handlers_shop  # noqa: E402
from handlers import shop_votes as handlers_votes  # noqa: E402

CHAT_ID = -1005778012842
OWNER_ID = int(settings.ADMIN_USER_ID)  # trusted owner canon (no client data)
MEMBER_ID = 7001
TARGET_ID = 5005
BOT_ID = 40000
OTHER_MEMBER = 7002

INIT_NOW = datetime(2026, 12, 13, 9, 0, tzinfo=timezone.utc)


def make_init_data(user_id: int, *, token: str = TEST_BOT_TOKEN,
                   auth_date: int | None = None) -> str:
    """Signed Telegram WebApp initData for the isolated executor."""
    import hashlib
    import hmac
    import time
    import urllib.parse

    ts = int(auth_date if auth_date is not None else time.time())
    fields = {
        "auth_date": str(ts),
        "query_id": "AAHexecutor",
        "user": json.dumps({"id": int(user_id), "first_name": f"U{user_id}",
                            "username": f"u{user_id}"},
                           separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc}"


class IsolatedCache:
    """ConfigCache-compatible RBAC snapshot used by the real app factory.

    ``get_role``/``roles`` are the same canon ``chat_access.is_admin_with_cache``
    consumes, so owner-free is decided by the real server predicate, never by
    client data.
    """

    is_initialized = True
    # The real admin global-save path deliberately refuses to write without a
    # connected settings store.  This isolated cache *is* the settings store
    # for the stand (values live in memory); no production DB is touched.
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
        return "admin" if int(telegram_id) == OWNER_ID else "user"

    def get_permissions(self, role_name: str):
        return self._roles.get(role_name, Permissions())

    def get_permissions_by_telegram_id(self, telegram_id: int):
        return self._roles.get(self.get_role(telegram_id), Permissions())

    def roles(self):
        return {
            "admin": {"role_type": "global_admin"},
            "user": {"role_type": "user"},
        }


class CacheAccessPort:
    """AccessPort over the real owner canon + a synthetic member membership.

    The group membership of the ordinary test participant is an external
    Telegram fact simulated here; the owner/global-admin decision is the real
    ``chat_access.is_admin_with_cache`` used by the web router.
    """

    def __init__(self, cache: IsolatedCache) -> None:
        self._cache = cache

    async def snapshot(self, user_id: int, chat_id) -> AccessSnapshot:
        uid = int(user_id)
        owner = bool(chat_access.is_admin_with_cache(uid, self._cache))
        viewer = ViewerContext(
            user_id=uid,
            is_global_admin=owner,
            global_admin_acl=owner,
            is_chat_admin=False,
        )
        return AccessSnapshot(True, viewer)


class FakeSlot:
    async def slot_state(self, **_kwargs) -> SlotState:
        return SlotState(True)


class FakeVote:
    """Telegram poll capability boundary (the real lifecycle runs later)."""

    async def available(self, chat_id) -> bool:
        return True


class FakeQueue:
    def __init__(self) -> None:
        self.jobs: list[dict] = []

    async def enqueue(self, order, grant_id):
        self.jobs.append({"order_id": order.order_id, "grant_id": grant_id})
        return f"job:{order.order_id}"


class FakeGrants:
    available = True

    def __init__(self, cache: IsolatedCache) -> None:
        self._cache = cache
        self.issued: list[str] = []

    async def issue_for_order(self, order):
        self.issued.append(order.order_id)
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return bool(chat_access.is_admin_with_cache(int(user_id), self._cache))


class FakeBot:
    """Telegram external boundary: invoices, members and delivery only."""

    id = BOT_ID

    def __init__(self) -> None:
        self.invoices: list[dict] = []
        self.messages: list[dict] = []
        self.polls: list[dict] = []

    async def create_invoice_link(self, **kwargs):
        self.invoices.append(kwargs)
        return "https://t.me/$executor-test-invoice"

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
        poll_id = f"poll{len(self.polls)}"
        return types.SimpleNamespace(
            message_id=600 + len(self.polls),
            poll=types.SimpleNamespace(id=poll_id))

    async def stop_poll(self, chat_id, message_id):
        return types.SimpleNamespace(is_closed=True, total_voter_count=0)

    async def get_chat(self, chat_id):
        return types.SimpleNamespace(id=int(chat_id), type="supergroup")

    async def get_chat_member(self, chat_id, user_id):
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
                id=uid, username=f"u{uid}", first_name=f"У{uid}",
                last_name="", is_bot=False))

    async def get_chat_member_count(self, chat_id):
        return 5

    async def get_chat_administrators(self, chat_id, return_bots=False):
        return [types.SimpleNamespace(
            status="creator",
            user=types.SimpleNamespace(id=OWNER_ID, username="owner",
                                       first_name="Owner", last_name=""))]


class FrozenIntentLLM:
    """Model transport boundary only (no model key in this container).

    ``ShopModerationIntake`` still performs the real target resolution,
    pricing, preview material, session CAS and order creation.
    """

    def __init__(self, payload: str) -> None:
        self.payload = payload
        self.calls: list[list[dict]] = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        return self.payload


MODERATION_INTENT = json.dumps({
    "capability": "mute",
    "duration_seconds": 3600,
    "target_mention": "u5005",
    "needs_clarification": False,
})
VOTE_INTENT = json.dumps({
    "capability": "personality_vote",
    "proposal_text": "Говори коротко и по делу.",
    "duration_seconds": 3600,
    "needs_clarification": False,
})


class _SelectingIntentLLM:
    def __init__(self) -> None:
        self.calls = 0

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls += 1
        text = " ".join(
            str(m.get("content", "")) if isinstance(m, dict) else str(m)
            for m in (messages or []))
        if "личн" in text.lower() and "предлож" in text.lower():
            return VOTE_INTENT
        return MODERATION_INTENT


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


def catalog_values() -> dict:
    return {
        # fixed / tiered personality and avatar (chat-scoped)
        "shop.products.personality.pricing_mode": "tiers",
        "shop.products.personality.tiers": [
            {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
            {"duration_seconds": 21600, "price_xtr": 25, "label": "6 часов"},
            {"duration_seconds": 86400, "price_xtr": 50, "label": "24 часа"},
        ],
        "shop.products.avatar.pricing_mode": "tiers",
        "shop.products.avatar.tiers": [
            {"duration_seconds": 3600, "price_xtr": 5, "label": "1 час"},
            {"duration_seconds": 86400, "price_xtr": 15, "label": "24 часа"},
        ],
        # fixed free task (the plan compiler is the external LLM boundary)
        "shop.products.task.pricing_mode": "free",
        "shop.products.task.price_xtr": 0,
        # moderation + personality vote (paid for members, owner-free)
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 3600, "price_xtr": 25, "label": "1 час"},
            {"duration_seconds": 86400, "price_xtr": 100, "label": "24 часа"},
        ],
        "shop.products.personality_vote.enabled": True,
        "shop.products.personality_vote.pricing_mode": "fixed",
        "shop.products.personality_vote.price_xtr": 25,
        # generation pack: real pack size + real pack price settings
        "shop.products.image_generation.enabled": True,
        "shop.products.image_generation.pricing_mode": "fixed",
        "billing.image_stars_enabled": True,
        "billing.image_paid_pack_size": 5,
        "billing.image_pack_price_xtr": 100,
        "shop.votes.poll_seconds": 600,
    }


async def seed_identity(database, chat_id: int = CHAT_ID) -> None:
    """Seed the real participant directory (external membership fact)."""
    await database.initialize()
    for uid, username, first_name in (
            (OWNER_ID, "owner", "Владелец"),
            (MEMBER_ID, "member", "Участник"),
            (TARGET_ID, "u5005", "Лёха"),
            (OTHER_MEMBER, "u7002", "Второй")):
        await database.upsert_tg_identity(
            uid, username=username, first_name=first_name, last_name="",
            source="bot_get_member", confidence=0.95)
        await database.upsert_tg_membership(
            chat_id, uid, status="member", is_member=True,
            source="bot_get_member", confidence=0.95)


async def build_app(run_root: Path):
    run_root = Path(run_root)
    run_root.mkdir(parents=True, exist_ok=True)

    cache = IsolatedCache(catalog_values())
    hot.set_config_cache(cache)

    # Production catalog factory: global settings live in the (isolated)
    # cache; the test chat inherits them (no chat override), so the admin UI
    # shows the real inheritance/source labels.  Only the external chat_params
    # storage is in-memory.
    from services.shop_config import ShopConfigResolver

    async def _chat_params_reader(chat_id: int):
        return {"overrides": {}}, None, True

    resolver = ShopConfigResolver(
        settings=cache, chat_params_reader=_chat_params_reader)

    # get_tma_user validates initData against settings.API_TOKEN; the frozen
    # product settings object cannot be mutated, so only the auth dependency
    # receives the isolated fake token (no other product setting changes).
    import web.api.deps as deps_mod
    deps_mod.settings = types.SimpleNamespace(API_TOKEN=TEST_BOT_TOKEN)

    database = DatabaseService(str(run_root / "adminbot-executor.db"))
    await seed_identity(database)

    shop_store = SQLiteShopStore(str(run_root / "shop-executor.db"))
    vote_store = ShopVoteStore(str(run_root / "vote-executor.db"))
    catalog = resolver.catalog_for(resolver.scope_global())
    orders = OrderService(shop_store, catalog)
    bot = FakeBot()
    queue = FakeQueue()
    grants = FakeGrants(cache)
    effects = ShopEffectRegistry()
    for key in (ProductKey.PERSONALITY, ProductKey.TASK,
                ProductKey.MODERATION, ProductKey.PERSONALITY_VOTE,
                ProductKey.AVATAR, ProductKey.IMAGE_GENERATION):
        async def handler(order, *, grant_id, job_id, action_key,
                          _key=key):
            return f"effect:{_key.value}:{order.order_id}"
        effects.register(key, handler)
    provider = ShopContextProvider(
        catalog=catalog,
        access_port=CacheAccessPort(cache),
        slot_port=FakeSlot(),
        vote_port=FakeVote(),
        effects=effects,
        now_fn=lambda: datetime.now(timezone.utc),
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
    intake = ShopModerationIntake(
        store=vote_store, service=service, llm=_SelectingIntentLLM(),
        now_fn=lambda: int(datetime.now(timezone.utc).timestamp()),
        db=database,
    )
    handlers_shop.setup_shop(service)
    handlers_votes.setup_shop_votes(intake=intake, lifecycle=None)

    from web.app import create_app
    app = create_app(cache)

    # ── Boot shim (labelled in evidence) ────────────────────────────────
    # The real app derives the chat selector from the production PG pool; this
    # isolated stand has no PG.  Only the *external chat directory* is supplied
    # here (the synthetic test supergroup).  The owner/global-admin flag still
    # comes from the real ``chat_access.is_admin_with_cache`` canon; prices,
    # availability, orders and payment never pass through this shim.
    from fastapi.responses import JSONResponse
    from starlette.requests import Request as StarletteRequest

    async def _executor_boot_shim(request: StarletteRequest, call_next):
        path = request.url.path
        if path == "/api/config" and request.method == "GET":
            # The real /api/config is the admin configuration surface (PG
            # chat_params/prompts), not a shop endpoint; it is unavailable in
            # this isolated stand.  A labelled empty shell keeps page boot
            # quiet.  It never supplies shop prices/availability/orders/ACL.
            response = JSONResponse({
                "ok": True, "items": [], "sections": [], "values": {},
                "note": "isolated executor boot shell (not a product response)",
            })
            response.headers["X-Executor-Shim"] = "config-boot"
            return response
        if path in ("/api/access/me", "/api/access/chats"):
            init_data = request.headers.get("x-telegram-init-data") or ""
            user_id = 0
            try:
                from aiogram.utils.web_app import safe_parse_webapp_init_data
                parsed = safe_parse_webapp_init_data(
                    token=TEST_BOT_TOKEN, init_data=init_data)
                user_id = int(parsed.user.id) if parsed.user else 0
            except Exception:       # noqa: BLE001 — unauthenticated boot
                user_id = 0
            is_admin = bool(user_id and chat_access.is_admin_with_cache(
                user_id, cache))
            response = JSONResponse(({
                "role_global": "global_admin" if is_admin else "user",
                "role_chat": None,
                "is_global_admin": is_admin,
                "is_local_admin": False,
                "rank": 4 if is_admin else 1,
                "chats": [
                    {"chat_id": CHAT_ID,
                     "role": "global_admin" if is_admin else "member"},
                    {"chat_id": user_id, "role": "dm"},
                ],
            } if path == "/api/access/me" else [{
                "chat_id": CHAT_ID,
                "title": "Тестовая (isolated executor)",
                "photo_file_id": None,
                "is_active": True,
                "access": "global_admin" if is_admin else "member",
            }, {
                "chat_id": user_id,
                "title": "Личные сообщения",
                "photo_file_id": None,
                "is_active": True,
                "access": "dm",
                "is_dm": True,
            }]))
            response.headers["X-Executor-Shim"] = "access-boot"
            return response
        return await call_next(request)

    app.middleware("http")(_executor_boot_shim)
    app.state.executor = {
        "shop_store": shop_store,
        "vote_store": vote_store,
        "service": service,
        "bot": bot,
        "queue": queue,
        "cache": cache,
        "catalog": catalog,
        "intake": intake,
        "database": database,
        "resolver": resolver,
    }

    # ── Executor evidence/control endpoints (stand-only) ────────────────
    # These read the real store and drive the *real* order transitions used by
    # the bot worker (start_execution/mark_delivered) or the real Stars payment
    # boundary (handle_successful_payment).  They are not product routes and
    # exist only in this throw-away acceptance process.
    from fastapi import Body
    from fastapi.encoders import jsonable_encoder

    def _order_state(order) -> dict:
        quote = getattr(order, "quote", None)
        payment = getattr(order, "payment", None)
        return {
            "order_id": order.order_id,
            "product_key": getattr(order.product_key, "value",
                                   order.product_key),
            "status": getattr(order.status, "value", order.status),
            "financial_state": getattr(order.financial_state, "value",
                                       order.financial_state),
            "buyer_user_id": order.buyer_user_id,
            "chat_id": order.chat_id,
            "version": order.version,
            "execution_ref": order.execution_ref,
            "created_at": getattr(order, "created_at", None),
            "payment": (None if payment is None else {
                "amount_xtr": payment.amount_xtr,
                "currency": payment.currency,
                "payer_user_id": payment.payer_user_id,
                "charge_id": payment.charge_id,
            }),
            "quote": (None if quote is None else {
                "actual_price_xtr": quote.actual_price_xtr,
                "list_price_xtr": quote.list_price_xtr,
                "authorization_source": getattr(
                    quote.authorization_source, "value",
                    quote.authorization_source),
            }),
        }

    def _state_payload() -> dict:
        orders = shop_store.list_all(limit=500)
        ledger = {}
        for order in orders:
            entries = shop_store.entries_for_order(order.order_id)
            ledger[order.order_id] = [
                {"kind": getattr(e.kind, "value", str(e.kind)),
                 "amount_xtr": int(e.amount_xtr),
                 "refund_state": getattr(e, "refund_state", None)}
                for e in entries
            ]
        invoices = []
        for item in bot.invoices:
            prices = item.get("prices") or []
            amount = item.get("amount")
            if amount is None and prices:
                try:
                    amount = sum(int(getattr(p, "amount", 0)) for p in prices)
                except Exception:       # noqa: BLE001
                    amount = None
            invoices.append({
                "title": item.get("title"),
                "description": item.get("description"),
                "payload": item.get("payload"),
                "currency": item.get("currency"),
                "amount": amount,
            })
        return jsonable_encoder({
            "chat_id": CHAT_ID,
            "owner_id": OWNER_ID,
            "member_id": MEMBER_ID,
            "orders": [_order_state(o) for o in orders],
            "ledger": ledger,
            "balance_xtr": shop_store.balance_xtr(),
            "invoices": invoices,
            "queue_jobs": queue.jobs,
            "grants": grants.issued,
            "intake_bound": handlers_votes.get_shop_intake() is not None,
        })

    @app.get("/__executor__/state")
    async def executor_state():
        return _state_payload()

    @app.post("/__executor__/intake")
    async def executor_intake(body: dict = Body(default_factory=dict)):
        enabled = bool(body.get("enabled", True))
        handlers_votes.setup_shop_votes(
            intake=(intake if enabled else None), lifecycle=None)
        return {"enabled": enabled}

    async def _invoice_for(order_id: str) -> dict | None:
        secret = service._secret  # evidence tool only; standalone process
        from services.stars_payments import decode_invoice_payload
        for item in reversed(bot.invoices):
            payload = item.get("payload")
            if not payload:
                continue
            try:
                decoded = decode_invoice_payload(str(payload), secret=secret)
            except Exception:       # noqa: BLE001
                continue
            if decoded.order_id == order_id:
                return item
        return None

    @app.post("/__executor__/pay")
    async def executor_pay(body: dict = Body(...)):
        """Inject the official Stars successful-payment result (no real spend)."""
        order_id = str(body.get("order_id") or "")
        order = shop_store.get(order_id)
        if order is None:
            return JSONResponse({"ok": False, "reason": "order_not_found"},
                                status_code=404)
        invoice = await _invoice_for(order_id)
        if invoice is None:
            return JSONResponse({"ok": False, "reason": "invoice_not_found"},
                                status_code=409)
        from services.stars_payments import decode_invoice_payload
        decoded = decode_invoice_payload(str(invoice["payload"]),
                                         secret=service._secret)
        result = await service.handle_successful_payment(
            payer_user_id=int(order.buyer_user_id),
            chat_id=int(order.chat_id),
            currency="XTR",
            total_amount=int(decoded.amount_xtr),
            invoice_payload=str(invoice["payload"]),
            charge_id=str(body.get("charge_id")
                          or f"executor-charge-{order_id[:8]}"),
            paid_at=datetime.now(timezone.utc),
            now=datetime.now(timezone.utc),
        )
        return {"ok": True, "enqueued": bool(result.enqueued),
                "reason": result.reason}

    @app.post("/__executor__/start")
    async def executor_start(body: dict = Body(...)):
        order_id = str(body.get("order_id") or "")
        order = shop_store.get(order_id)
        if order is None:
            return JSONResponse({"ok": False, "reason": "order_not_found"},
                                status_code=404)
        updated = orders.start_execution(
            order_id, expected_version=order.version,
            idempotency_key=f"executor-start:{order_id}",
            now=datetime.now(timezone.utc))
        return {"ok": True, "status": updated.status.value,
                "version": updated.version}

    @app.post("/__executor__/deliver")
    async def executor_deliver(body: dict = Body(...)):
        order_id = str(body.get("order_id") or "")
        order = shop_store.get(order_id)
        if order is None:
            return JSONResponse({"ok": False, "reason": "order_not_found"},
                                status_code=404)
        updated = orders.mark_delivered(
            order_id, expected_version=order.version,
            idempotency_key=f"executor-deliver:{order_id}",
            execution_ref=str(order.execution_ref or f"exec:{order_id}"),
            now=datetime.now(timezone.utc))
        return {"ok": True, "status": updated.status.value,
                "version": updated.version}

    return app, app.state.executor
