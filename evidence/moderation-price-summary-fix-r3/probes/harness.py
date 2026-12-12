"""Isolated full-app harness for COMMERCIAL-CONSENT-UI-ACCEPT-01.

Runs the exact frozen candidate 60a5ebbb code (FastAPI web app + real
ShopPaymentService + real ShopModerationIntake + real SQLite order/ledger +
real PostgreSQL-backed ShopConfigResolver/scoped chat price).  Only external
boundaries are doubles:

  * Telegram transport (invoice/message/member reads) -> fake bot;
  * LLM intent parsing -> deterministic local fake;
  * executor effects -> registered availability markers (admin acceptance).

No real Telegram, Stars, production DB/config, SSH, Gateway or queue is used.
Price changes in the UI scenario go through the *real* authenticated admin
catalog endpoint (global-admin ACL + real scoped chat write), not a fake
"always succeed" product route.

Artifacts: invoices are appended to INVOICES_JSONL (transport effect oracle);
orders/grants live in the real SQLite DB read by the driver.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import os
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any

RUN = Path(__file__).resolve().parent
CANDIDATE = Path(os.environ.get("CANDIDATE_DIR", str(RUN / "candidate")))
if str(CANDIDATE) not in os.sys.path:
    os.sys.path.insert(0, str(CANDIDATE))
# The frozen app serves its own `web/` and `info_text.md` by relative path;
# run with the candidate tree as CWD.  All harness paths above are absolute.
os.chdir(CANDIDATE)

# Deterministic synthetic isolated identities (never real Telegram IDs).
ADMIN_ID = 7001
USER_ID = 7002
LOCAL_ADMIN_ID = 7003
CHAT_ID = -1005778012842
FOREIGN_CHAT_ID = -1000000001
TARGET_A = 5005
TARGET_B = 5006
BOT_ID = 42

API_TOKEN = "123456:TEST_TOKEN_FOR_CONSENT_UI"
PAYLOAD_SECRET = "consent-ui-test-payload-secret"
STATE = Path(os.environ.get("STATE_DIR", str(RUN / "state")))
DB_PATH = str(STATE / "shop.sqlite")
INVOICES_JSONL = STATE / "invoices.jsonl"
PGDATA = STATE / "pg"

os.environ["API_TOKEN"] = API_TOKEN
os.environ["ADMIN_USER_ID"] = str(ADMIN_ID)
os.environ["SHOP_PAYLOAD_SECRET"] = PAYLOAD_SECRET
os.environ.setdefault("TMA_AUTH_MAX_AGE", "0")
os.environ["DB_PATH"] = DB_PATH
os.environ.setdefault("MCA_DISABLE_BACKGROUND", "1")
# A short runtime dir keeps the PostgreSQL unix-socket path within the OS
# limit; pgdata itself stays under the managed scratch directory.
_RUNTIME = "/tmp/opencode/consent-ui-rt"
Path(_RUNTIME).mkdir(parents=True, exist_ok=True)
os.chmod(_RUNTIME, 0o700)
os.environ["XDG_RUNTIME_DIR"] = _RUNTIME
STATE.mkdir(parents=True, exist_ok=True)


def make_init_data(user_id: int, token: str = API_TOKEN) -> str:
    fields = {
        "auth_date": str(int(time.time())),
        "query_id": "AAHkFg",
        "user": json.dumps({"id": int(user_id), "first_name": "U",
                            "username": "u"}, separators=(",", ":")),
    }
    data_check = "\n".join(f"{k}={v}" for k, v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    calc = hmac.new(secret, data_check.encode(), hashlib.sha256).hexdigest()
    return urllib.parse.urlencode(sorted(fields.items())) + f"&hash={calc}"


def headers(user_id: int, chat_id: int | None = CHAT_ID) -> dict[str, str]:
    out = {"X-Telegram-Init-Data": make_init_data(user_id)}
    if chat_id is not None:
        out["X-Chat-Id"] = str(chat_id)
    return out


class MembershipResult:
    pass


@dataclass
class FakeMembership:
    verified: bool = True
    status: str = "member"
    reason: str = ""

    async def verify(self, *, user_id: int, chat_id: int):
        from services.shop_context import MembershipResult as MR
        return MR(self.verified, self.status, self.reason)


class FakeVote:
    async def available(self, chat_id):
        return True


class FakeGrantPort:
    available = True

    def __init__(self):
        self.issued = []

    async def issue_for_order(self, order):
        self.issued.append(order.order_id)
        return f"grant:{order.order_id}"

    async def is_global_admin(self, user_id, chat_id=None):
        return int(user_id) == ADMIN_ID

    async def register_managed_action(self, action_ref, grant_id, scope_key):
        return True

    async def managed_action_gate(self, action_ref, scope_key):
        return True, ""

    async def consume_for_action(self, grant_id, action_key):
        from services.shop_grants import ConsumeOutcome
        return ConsumeOutcome(True)


class FakeQueue:
    def __init__(self):
        self.jobs = []

    async def enqueue(self, order, grant_id):
        if not grant_id:
            return None
        job_id = f"job:{order.order_id}"
        self.jobs.append((order.order_id, grant_id, job_id))
        return job_id


class FakeBot:
    """Telegram transport double. Records invoices to a JSONL oracle."""

    id = BOT_ID
    character_name = "Базовичок"

    def __init__(self):
        self.invoices: list[dict] = []
        self.sent: list[dict] = []
        self.edited: list[dict] = []
        self.deleted: list[tuple] = []
        self._next = 9000

    def _mid(self) -> int:
        self._next += 1
        return self._next

    async def me(self):
        from types import SimpleNamespace
        return SimpleNamespace(id=self.id, username="consent_bot",
                               first_name=self.character_name,
                               full_name=self.character_name)

    async def get_chat(self, chat_id):
        from types import SimpleNamespace
        return SimpleNamespace(id=int(chat_id), type="supergroup",
                               title="Тестовая")

    async def get_chat_member_count(self, chat_id):
        return 5

    async def get_chat_member(self, chat_id, user_id):
        from types import SimpleNamespace
        uid = int(user_id)
        if uid == self.id:
            return SimpleNamespace(
                status="administrator", can_restrict_members=True,
                can_delete_messages=True, can_pin_messages=True,
                can_send_polls=True)
        return SimpleNamespace(
            status="member", is_member=True,
            user=SimpleNamespace(id=uid, username=f"u{uid}",
                                 first_name=f"У{uid}", last_name="",
                                 is_bot=False))

    async def send_message(self, **kwargs):
        from types import SimpleNamespace
        self.sent.append(dict(kwargs))
        return SimpleNamespace(message_id=self._mid())

    async def edit_message_text(self, **kwargs):
        self.edited.append(dict(kwargs))
        return True

    async def edit_message_reply_markup(self, **kwargs):
        return True

    async def delete_message(self, *, chat_id, message_id):
        self.deleted.append((int(chat_id), int(message_id)))
        return True

    async def send_invoice(self, **kwargs):
        from types import SimpleNamespace
        self._record_invoice("send_invoice", kwargs)
        return SimpleNamespace(message_id=self._mid())

    async def create_invoice_link(self, **kwargs):
        self._record_invoice("create_invoice_link", kwargs)
        return "https://t.me/$consent-ui-invoice"

    async def answer_pre_checkout_query(self, query_id, **kwargs):
        return True

    async def refund_star_payment(self, *, user_id,
                                  telegram_payment_charge_id,
                                  request_timeout=None):
        return True

    def _record_invoice(self, kind: str, kwargs: dict) -> None:
        item = {"kind": kind, **{k: v for k, v in kwargs.items()}}
        self.invoices.append(item)
        with INVOICES_JSONL.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(item, ensure_ascii=False, default=str) + "\n")


class FakeLLM:
    """Deterministic external-model double for intent parsing only.

    Returns the same JSON shape the real planner produces.  The consent
    fingerprint/price/order validation under test is NOT stubbed.
    """

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        text = " ".join(str(m.get("content") or "") for m in messages)
        ref = "p2" if "второго" in text else "p1"
        return json.dumps({
            "capability": "mute",
            "duration_seconds": 86400,
            "target_ref": ref,
            "needs_clarification": False,
        })


async def _benign_effect(order, *, grant_id, job_id, action_key, **kwargs):
    return None


async def build(*, seed: bool = True):
    import pgserver

    from services.config_cache import ConfigCache
    from services import hot_config as hot
    from services.chat_params import ChatParamsCache, set_chat_params_cache
    from services.database import DatabaseService
    from services import action_grants as grants
    from services import managed_directives
    from services.shop_store import SQLiteShopStore
    from services.shop_config import ShopConfigResolver
    from services.shop_orders import OrderService
    from services.shop_context import (
        ClaimContextPort, RolesAccessPort, ShopContextProvider, StoreSlotPort,
    )
    from services.shop_execution import ShopEffectRegistry
    from services.shop_grants import install_shop_capabilities
    from services.shop_runtime import TaskJobExecutionQueue
    from services.shop_service import ShopPaymentService
    from services.shop_catalog import ProductKey
    from services.shop_votes import ShopVoteStore
    from services.shop_moderation_intake import ShopModerationIntake
    from handlers.shop import setup_shop
    from handlers.shop_votes import setup_shop_votes
    from web.app import create_app

    PGDATA.mkdir(parents=True, exist_ok=True)
    pg = pgserver.get_server(str(PGDATA), cleanup_mode="stop")
    dsn = pg.get_uri()

    cache = ConfigCache(dsn=dsn, retry_attempts=1, retry_delay=0)
    await cache.init()
    if not cache.pg_available:
        raise RuntimeError("isolated PostgreSQL did not initialize")
    hot.set_config_cache(cache)
    set_chat_params_cache(ChatParamsCache(cache.pg))

    db = DatabaseService(DB_PATH)
    await db.initialize()
    grants.set_control_db(db)
    await managed_directives.init_schema(db)

    await cache.upsert_admin(ADMIN_ID, "admin", ADMIN_ID)
    await cache.pg.pool.execute(
        "INSERT INTO chat_admins (chat_id, telegram_id, role_name) "
        "VALUES ($1, $2, $3) ON CONFLICT (chat_id, telegram_id) "
        "DO UPDATE SET role_name=EXCLUDED.role_name",
        CHAT_ID, LOCAL_ADMIN_ID, "local_admin")

    store = SQLiteShopStore(DB_PATH)
    resolver = ShopConfigResolver()
    catalog = await resolver.catalog(CHAT_ID)
    orders = OrderService(store, catalog, reservation_ttl=__import__(
        "datetime").timedelta(minutes=15))
    install_shop_capabilities()

    effects = ShopEffectRegistry()
    effects.register(ProductKey.MODERATION, _benign_effect)
    effects.register(ProductKey.PERSONALITY_VOTE, _benign_effect)
    effects.register(ProductKey.PERSONALITY, _benign_effect)
    effects.register(ProductKey.TASK, _benign_effect)

    grant_port = FakeGrantPort()
    context = ShopContextProvider(
        catalog=catalog,
        access_port=RolesAccessPort(FakeMembership()),
        slot_port=ClaimContextPort(
            store, legacy=StoreSlotPort(store), allow_replacement=False,
            catalog=catalog, resolver=resolver),
        vote_port=FakeVote(),
        effects=effects,
    )
    bot = FakeBot()
    service = ShopPaymentService(
        order_service=orders,
        catalog=catalog,
        resolver=resolver,
        ledger=store,
        bot=bot,
        execution_queue=FakeQueue(),
        grant_port=grant_port,
        secret=PAYLOAD_SECRET,
        context_provider=context,
    )
    setup_shop(service)

    vote_store = ShopVoteStore(DB_PATH)
    intake = ShopModerationIntake(
        store=vote_store, service=service, llm=FakeLLM(),
        db=None, aliases={str(TARGET_A): "Лёха", str(TARGET_B): "Борис"})
    setup_shop_votes(intake=intake, lifecycle=None)

    if seed:
        await seed_state(cache)

    app = create_app(cache)
    return {
        "app": app, "cache": cache, "db": db, "store": store,
        "service": service, "intake": intake, "bot": bot, "pg": pg,
        "resolver": resolver, "vote_store": vote_store,
    }


async def seed_state(cache) -> None:
    from services import chat_params
    # A real chat profile makes the isolated group appear in /api/access/chats
    # (the UI validates the saved active_chat_id against that server list).
    await chat_params.set_chat_params(
        CHAT_ID, {"overrides": {}}, changed_by=ADMIN_ID, pg=cache.pg,
        ensure_profile=True, dm=False)
    # Buyer is an ordinary local moderator of the chat, never a global admin,
    # so the paid path stays paid (owner-free is global-admin only).
    await cache.pg.pool.execute(
        "INSERT INTO chat_admins (chat_id, telegram_id, role_name, added_by) "
        "VALUES ($1, $2, $3, $4) ON CONFLICT (chat_id, telegram_id) "
        "DO UPDATE SET role_name=EXCLUDED.role_name",
        CHAT_ID, USER_ID, "moderator", ADMIN_ID)
    # Global commercial defaults for the isolated chat; the UI scenario then
    # changes price through the real admin API.
    await cache.set_many([
        ("shop.products.moderation.enabled", True, "shop"),
        ("shop.products.moderation.pricing_mode", "tiers", "shop"),
        ("shop.products.moderation.price_xtr", None, "shop"),
        ("shop.products.moderation.tiers", [
            {"tier_id": "d1", "duration_seconds": 86400,
             "price_xtr": 50, "name": "1 день"},
            {"tier_id": "d2", "duration_seconds": 172800,
             "price_xtr": 90, "name": "2 дня"},
        ], "shop"),
        # One-shot moderation actions must be explicitly priced (free here) so
        # the admin editor save is not blocked by their unconfigured state.
        *[(f"shop.moderation.actions.{a}.pricing_mode", "free", "shop")
          for a in ("unmute", "unban", "kick", "delete_message",
                    "media_allow")],
        *[(f"shop.moderation.actions.{a}.price_xtr", 0, "shop")
          for a in ("unmute", "unban", "kick", "delete_message",
                    "media_allow")],
        ("shop.products.personality_vote.enabled", True, "shop"),
        ("shop.products.personality_vote.pricing_mode", "fixed", "shop"),
        ("shop.products.personality_vote.price_xtr", 75, "shop"),
        ("shop.vote.poll_seconds", 3600, "shop"),
        ("shop.vote.quorum", 0, "shop"),
        ("shop.panel.tier_wait_seconds", 30, "shop"),
    ])


async def main(port: int = 8891) -> None:
    import uvicorn
    built = await build(seed=True)
    config = uvicorn.Config(built["app"], host="127.0.0.1", port=port,
                            log_level="warning", access_log=False)
    server = uvicorn.Server(config)
    # keep references alive
    globals()["_BUILT"] = built
    await server.serve()


if __name__ == "__main__":
    import sys
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8891
    asyncio.run(main(port))
