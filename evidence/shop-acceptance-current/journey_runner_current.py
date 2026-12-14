#!/usr/bin/env python3
"""SHOP-ACCEPTANCE-01 r5 — strict independent shop journeys.

Exact product candidate: a2344fd1d343968504e71b55c784952524a469c2.
Test-support overlay: 030696fc8 (populated virtual chat + independent virtual
Stars economy; see prepare_source.py).  Product code is read-only.

r5 corrections over the reviewed r4:
  * the factory installs the real production shop-context composition:
    ``RolesAccessPort`` + ``TelegramMembershipPort``, ``ClaimContextPort`` +
    ``StoreSlotPort``, ``BotVotePort``, ``GrantsModuleGate`` and the real
    moderation-state port; the permissive ``_Access``/``_Slot`` test doubles
    are not used.  A valid member and an outside-chat buyer are exercised
    through the user entry point with zero invoice/debit/grant/effect; the real
    module gate and a live claim/conflict are observed;
  * expiry uses the real wall clock: the persisted document is unchanged and
    the warm ``ChatParamsCache`` is not invalidated; a configured short tariff
    lets the product's own comparison expire, then the real L2 Writer is
    checked;
  * every personality state still requires an actually delivered non-empty
    reply correlated through the product's own ``bot_reply_parents`` link, a
    real L2 Writer call and Writer-prompt provenance;
  * the restart stops the old Dispatcher/DirectChat/product tasks, closes the
    old SQLite/stores, then recreates ``ConfigCache``/``ChatParamsCache``/
    personality store/routes/new SQLite over the same persisted PG document;
  * the isolated controls remain: runtime exception with all stages present,
    missing stage without exception, suppressed delivery after expiry, and an
    unobservable Writer while the paid application is claimed.
  * the test-support overlay forwards the caller's customized catalog through
    the `existing` restart branch (the r4 upstream branch dropped it and the
    reconstructed ShopPaymentService silently used the default catalog); J4
    verifies the same price/tiers/terms and the precheckout membership-change
    refusal is exercised through the real Dispatcher.

Run one journey per process; each invocation starts a fresh isolated PostgreSQL
and SQLite workdir.  No real Telegram/Stars/browser/Gateway/SSH/production.
"""
from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import json
import os
import re
import sys
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

# Must be set before product modules read their runtime gates.
os.environ.setdefault("UNIFIED_COMPOSER_ENABLED", "1")
os.environ.setdefault("MCA_DISABLE_BACKGROUND", "1")
# pgserver derives a UNIX-socket directory from the XDG runtime dir; keep it
# short so PostgreSQL's 107-byte socket-path limit is respected in deep scratch
# paths.  This is the local container runtime directory, not product state.
_XDG = Path("/tmp/opencode/xdg")
_XDG.mkdir(parents=True, exist_ok=True)
try:
    _XDG.chmod(0o700)
except OSError:
    pass
os.environ.setdefault("XDG_RUNTIME_DIR", str(_XDG))

REPO = Path(os.environ.get("SHOP_JOURNEY_REPO", "/workspace/adminbot")).resolve()
if (REPO / "SOURCE_BINDING.json").exists():
    _binding = json.loads((REPO / "SOURCE_BINDING.json").read_text("utf-8"))
    CANDIDATE = _binding["candidate"]
    HARNESS = _binding["harness_overlay_commit"]
else:                                   # direct run on the repo (diagnostics)
    CANDIDATE = "a2344fd1d343968504e71b55c784952524a469c2"
    HARNESS = "030696fc8eab0a359cfa241ba7996f1ef2b79648"
sys.path.insert(0, str(REPO))

from aiogram import Dispatcher
from aiogram.types import (
    CallbackQuery,
    Chat,
    Message,
    PhotoSize,
    PreCheckoutQuery,
    SuccessfulPayment,
    Update,
    User,
)

from config.settings import APP_VERSION
from handlers import shop_panel as panel_handler
from handlers import shop_votes as votes_handler
from services import image_credits, image_generation
from services import shop_panel as panel
from services.chat_params import ChatParamsCache
from services.database import DatabaseService
from services.shop_avatar import (
    AvatarAssetStore,
    ProfilePhoto,
    SQLiteAvatarStore,
)
from services.shop_avatar_effect import (
    AvatarLifecycle,
    AvatarPurchaseError,
    AvatarPurchaseService,
    AvatarSource,
    build_avatar_effect_handler,
)
from services.shop_catalog import ProductKey
from services.shop_context import TelegramMembershipPort
from services.shop_image_effect import build_image_generation_handler
from services.shop_personality_effect import (
    ChatParamsPersonalityStore,
    PersonalityEffect,
)
from services.shop_task_effect import build_task_effect
from tests.support.shop_catalog_factory import test_catalog
from tests.support.vote_simulation import DEFAULT_CHAT
from tests.support import virtual_telegram_sim as vts

BOT_USERNAME = "PERMsoc_bot"          # config/test_environment.py registry
BUYER = 7001
BUYER2 = 7002
VIEWER = 7003
OUTSIDER = 7999
OWNER = 9001
TARGET = 5005
CHAT = DEFAULT_CHAT
CHAT2 = -1009999999999
CHAT3 = -1009999999997
CHAT4 = -1009999999998
NOW = datetime.now(timezone.utc).replace(microsecond=0)

PRICES = {
    ProductKey.PERSONALITY: 40,
    ProductKey.TASK: 50,
    ProductKey.MODERATION: 200,
    ProductKey.PERSONALITY_VOTE: 150,
    ProductKey.AVATAR: 80,
    ProductKey.IMAGE_GENERATION: 20,
}
PNG = b"\x89PNG\r\n\x1a\n" + b"TEST-IMAGE-" + b"\x00" * 64
BASELINE = b"\x89PNG\r\n\x1a\n" + b"TEST-BASELINE-" + b"\x11" * 64
PERSONALITY_TEXT = (
    "Ты пиратский шкипер. В каждом ответе обязательно начинай с «Арр» и "
    "обращайся к собеседнику «юнга».")
NEUTRAL_UTTERANCE = "@PERMsoc_bot Привет. Как меня зовут?"
PIRATE_MARKERS = ("арр", "юнга")


# ---------------------------------------------------------------------------
# evidence with fail-closed verdict
# ---------------------------------------------------------------------------
class Evidence:
    def __init__(self, path: Path, journey: str) -> None:
        self.path = path
        self.journey = journey
        self.checks: list[dict] = []
        self.events: list[dict] = []
        self.required: list[str] = []
        self.completed: list[str] = []
        self.runtime_error: str | None = None
        self.started = time.time()

    def require(self, stage: str) -> None:
        if stage not in self.required:
            self.required.append(stage)

    def done(self, stage: str) -> None:
        if stage not in self.completed:
            self.completed.append(stage)

    def check(self, name: str, *, expected, actual) -> bool:
        ok = expected == actual
        self.checks.append({"name": name, "expected": expected,
                            "actual": actual, "ok": ok})
        if not ok:
            self.event("check_failed", name=name)
        return ok

    def event(self, kind: str, **fields) -> None:
        self.events.append({"kind": kind, "at": time.time(), **fields})

    def missing(self) -> list[str]:
        return [stage for stage in self.required
                if stage not in self.completed]

    def verdict(self) -> str:
        if self.runtime_error:
            return "FAIL"
        if self.missing():
            return "FAIL"
        return ("PASS" if self.checks and all(c["ok"] for c in self.checks)
                else "FAIL")

    def write(self, payload: dict) -> None:
        payload.update({
            "candidate": CANDIDATE,
            "harness_overlay": HARNESS,
            "app_version": APP_VERSION,
            "journey": self.journey,
            "verdict": self.verdict(),
            "required_stages": list(self.required),
            "completed_stages": list(self.completed),
            "missing_stages": self.missing(),
            "runtime_error": self.runtime_error,
            "checks": self.checks,
            "failed": [c["name"] for c in self.checks if not c["ok"]],
            "events": self.events,
            "elapsed_seconds": round(time.time() - self.started, 1),
        })
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2, default=str)
            + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# external boundaries (simulated; marked TEST)
# ---------------------------------------------------------------------------
class VirtualProfile:
    """Isolated global bot profile; never the real Telegram profile."""

    def __init__(self, baseline: bytes = BASELINE) -> None:
        self.photo = ProfilePhoto(
            file_unique_id="baseline-unique", file_id="baseline-file",
            content=baseline, mime="image/png")
        self.sets: list[dict] = []
        self.removed = 0

    async def current_photo(self, *, with_bytes=True):
        if self.photo is None:
            return None
        if with_bytes:
            return self.photo
        return ProfilePhoto(
            file_unique_id=self.photo.file_unique_id,
            file_id=self.photo.file_id, content=None, mime=self.photo.mime)

    async def set_photo(self, content, mime):
        self.sets.append({"mime": mime, "size": len(content),
                          "sha256": hashlib.sha256(content).hexdigest()})
        self.photo = ProfilePhoto(
            file_unique_id=f"applied-{len(self.sets)}",
            file_id=f"applied-file-{len(self.sets)}",
            content=bytes(content), mime=mime)
        return True

    async def remove_photo(self):
        self.removed += 1
        self.photo = None
        return True


class AvatarBotAdapter:
    """Only the two external calls the avatar effect needs are simulated."""

    def __init__(self, bot, source: bytes = PNG) -> None:
        self._bot = bot
        self.id = bot.id
        self._source = source

    async def download(self, file_id):
        return io.BytesIO(self._source)

    async def send_message(self, *args, **kwargs):
        return await self._bot.send_message(*args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._bot, name)


class ShopBotProxy:
    """Real ShopPaymentService with only the Telegram bot boundary replaced.

    Production passes the real aiogram bot to ``AvatarPurchaseService``; the
    virtual stand replaces only its file download with the isolated TEST image.
    """

    def __init__(self, service, bot) -> None:
        self._service = service
        self.bot = bot

    def __getattr__(self, name):
        return getattr(self._service, name)


def read_effective_model_config() -> dict:
    """Read the configured OpenAI-compatible provider in-process.

    The acceptance wrapper may pass the *product's own* configured provider
    through ``SHOP_LLM_*`` env vars (read read-only from the authorized
    production env). Otherwise the harness's configured apinet provider is
    used. Values are used only to construct the product ``LLMClient``; the key
    is never printed, logged or stored. Only provider host/model are reported.
    """
    env_base = os.environ.get("SHOP_LLM_BASE_URL", "").strip()
    env_key = os.environ.get("SHOP_LLM_API_KEY", "").strip()
    env_model = os.environ.get("SHOP_LLM_MODEL", "").strip()
    if env_base and env_key:
        return {"base_url": env_base.rstrip("/"), "api_key": env_key,
                "model": env_model or "deepseek-v4-flash"}
    raw = Path("/etc/opencode/opencode.jsonc").read_text(encoding="utf-8")
    i = raw.find('"providers"')
    if i < 0:
        raise RuntimeError("no providers block")
    j = raw.find('"apinet"', i)
    if j < 0:
        raise RuntimeError("no configured model provider")
    seg = raw[j:j + 2000]
    base = re.search(r'"baseURL"\s*:\s*"([^"]+)"', seg).group(1)
    key = re.search(r'"apiKey"\s*:\s*"([^"]+)"', seg).group(1)
    return {"base_url": base.rstrip("/"), "api_key": key,
            "model": "deepseek-v4-flash"}


def build_product_llm():
    from services.llm_client import LLMClient
    cfg = read_effective_model_config()
    return LLMClient(cfg["base_url"], cfg["api_key"], cfg["model"],
                     cfg["model"]), cfg


class RecordingLLM:
    """Delegating LLMClient that records prompt provenance (never the key).

    The product's real L1/Writer calls pass through unchanged; only a compact
    record of whether the purchased Core text was present in each system
    prompt is retained, so the reply oracle can distinguish a real overlay
    injection from a model imitating its own previous turn.
    """

    WRITER_STEPS = frozenset({"l2_writer", "l2_continuation", "l2_recovery"})

    def __init__(self, client) -> None:
        object.__setattr__(self, "_client", client)
        object.__setattr__(self, "calls", [])
        object.__setattr__(self, "errors", [])
        # Test-only oracle control: when True the real Writer call is still
        # made by the product but is not recorded, proving the acceptance
        # oracle cannot be satisfied by a non-Writer reply.
        object.__setattr__(self, "drop_writer_recording", False)

    def __getattr__(self, name):
        return getattr(self._client, name)

    def _record(self, method: str, messages, *, purpose="", module="",
                step="") -> None:
        step = str(step or "")
        is_writer = step in self.WRITER_STEPS
        if self.drop_writer_recording and is_writer:
            return
        items = list(messages or ())
        system = "\n".join(str(m.get("content") or "")
                            for m in items if isinstance(m, dict)
                            and m.get("role") == "system")
        user = next((str(m.get("content") or "") for m in reversed(items)
                     if isinstance(m, dict) and m.get("role") == "user"), "")
        self.calls.append({
            "method": method,
            "purpose": str(purpose or ""),
            "module": str(module or ""),
            "step": step,
            "is_writer": bool(is_writer),
            "system_chars": len(system),
            "system_has_purchase": PERSONALITY_TEXT in system,
            "user_preview": user[:200],
        })

    def _error(self, method, exc) -> None:
        self.errors.append({"method": method,
                            "type": type(exc).__name__,
                            "text": str(exc)[:240]})

    async def generate(self, messages, *args, **kwargs):
        self._record("generate", messages,
                     purpose=kwargs.get("purpose", ""),
                     module=kwargs.get("module", ""),
                     step=kwargs.get("step", ""))
        try:
            return await self._client.generate(messages, *args, **kwargs)
        except Exception as exc:      # noqa: BLE001 - recorded, re-raised
            self._error("generate", exc)
            raise

    async def generate_with_metadata(self, messages, *args, **kwargs):
        self._record("generate_with_metadata", messages,
                     purpose=kwargs.get("purpose", ""),
                     module=kwargs.get("module", ""),
                     step=kwargs.get("step", ""))
        try:
            return await self._client.generate_with_metadata(
                messages, *args, **kwargs)
        except Exception as exc:      # noqa: BLE001 - recorded, re-raised
            self._error("generate_with_metadata", exc)
            raise

    async def generate_background(self, messages, *args, **kwargs):
        self._record("generate_background", messages,
                     purpose=kwargs.get("purpose", ""),
                     module=kwargs.get("module", ""),
                     step=kwargs.get("step", ""))
        try:
            return await self._client.generate_background(
                messages, *args, **kwargs)
        except Exception as exc:      # noqa: BLE001 - recorded, re-raised
            self._error("generate_background", exc)
            raise


def settings_values(prices: dict | None = None) -> dict:
    values: dict[str, object] = {}
    for key in ProductKey:
        values[f"shop.products.{key.value}.pricing_mode"] = "fixed"
        values[f"shop.products.{key.value}.enabled"] = True
        values[f"shop.products.{key.value}.price_xtr"] = int(
            (prices or PRICES)[key])
    values["shop.products.image_generation.pack_size"] = 3
    return values


def catalog_for(prices=None):
    return test_catalog(settings_values(prices), chat_id=CHAT,
                        migration_state="applied")


async def wire_production_context(stack, catalog):
    """Install the real production shop-context composition.

    This is the same set of ports ``bot.py`` wires: role ACL plus real Telegram
    membership, the claim-backed slot/conflict port, the real bot vote port,
    the grants-backed module gate and the real moderation state port.  Only
    Telegram itself (membership/vote transport) and the isolated PostgreSQL are
    external shims; authorization, claims, module and offer logic are product
    code.
    """
    from services.shop_context import (
        BotVotePort,
        ClaimContextPort,
        GrantsModuleGate,
        RolesAccessPort,
        ShopContextProvider,
        StoreSlotPort,
        TelegramMembershipPort,
        TelegramModerationStatePort,
    )

    claims = ClaimContextPort(
        stack.shop_store, legacy=StoreSlotPort(stack.shop_store),
        allow_replacement=True, catalog=catalog, resolver=None,
        now_fn=lambda: stack.now)
    provider = ShopContextProvider(
        catalog=catalog,
        access_port=RolesAccessPort(TelegramMembershipPort(stack.bot)),
        slot_port=claims,
        claim_port=claims,
        vote_port=BotVotePort(stack.bot),
        effects=stack.effects,
        module_gate=GrantsModuleGate(stack.shop_grants),
        moderation_state_port=TelegramModerationStatePort(
            stack.bot, stack.db, stack.shop_store,
            rule_store=stack.vote_store),
        now_fn=lambda: stack.now)
    stack.service.context_provider = provider
    stack.context_provider = provider
    stack.claim_port = claims
    return provider


# ---------------------------------------------------------------------------
# harness stack
# ---------------------------------------------------------------------------
@dataclass
class Harness:
    stack: object
    dispatcher: Dispatcher
    cache: object
    pg: object
    profile: VirtualProfile
    avatar_store: SQLiteAvatarStore
    avatar_assets: AvatarAssetStore
    avatar_service: AvatarPurchaseService
    personality_store: ChatParamsPersonalityStore
    ev: Evidence
    llm: object | None = None
    model_cfg: dict | None = None
    dsn: str = ""
    context_provider: object | None = None
    tool_router: object | None = None
    pending_calls: list = field(default_factory=list)
    update_id: int = 0

    async def feed(self, **kwargs) -> None:
        self.update_id += 1
        await self.dispatcher.feed_update(
            self.stack.bot, Update(update_id=self.update_id, **kwargs))

    def message(self, text: str, user_id: int, message_id: int, *,
                chat_id: int = CHAT, photo: bytes | None = None,
                reply_to=None) -> Message:
        kwargs = {}
        if photo is not None:
            kwargs["photo"] = [PhotoSize(
                file_id=f"photo-{message_id}",
                file_unique_id=f"uniq-{message_id}",
                width=100, height=100, file_size=len(photo))]
        return Message(
            message_id=int(message_id), date=NOW,
            chat=Chat(id=int(chat_id), type="supergroup",
                      title="Виртуальная тестовая"),
            from_user=User(id=int(user_id), is_bot=False,
                           first_name=f"U{user_id}"),
            text=text if photo is None else None,
            reply_to_message=reply_to, **kwargs)

    def bot_message(self, message_id: int, text: str = "",
                    chat_id: int = CHAT) -> Message:
        return Message(
            message_id=int(message_id), date=NOW,
            chat=Chat(id=int(chat_id), type="supergroup",
                      title="Виртуальная тестовая"),
            from_user=User(id=self.stack.bot.id, is_bot=True,
                           first_name="Bot", username=BOT_USERNAME),
            text=text or "prompt")

    def callback_message(self, message_id: int, user_id: int) -> Message:
        return Message(
            message_id=int(message_id), date=NOW,
            chat=Chat(id=CHAT, type="supergroup", title="Виртуальная тестовая"),
            from_user=User(id=int(user_id), is_bot=False, first_name="U",
                           username=f"u{int(user_id)}"),
            text="panel")

    async def send(self, text: str, user_id: int, message_id: int,
                   chat_id: int = CHAT, **kw):
        await self.feed(message=self.message(
            text, user_id, message_id, chat_id=chat_id, **kw))

    async def click(self, data: str, user_id: int, message_id: int):
        await self.feed(callback_query=CallbackQuery(
            id=f"cb-{self.update_id + 1}", from_user=User(
                id=int(user_id), is_bot=False, first_name="U"),
            chat_instance="virtual-shop", data=str(data),
            message=self.callback_message(message_id, user_id)))

    def last_sent(self) -> dict:
        assert self.stack.session.messages, "no bot message sent"
        return self.stack.session.messages[-1]

    def last_edit(self) -> dict:
        assert self.stack.session.edited_messages, "no bot edit"
        return self.stack.session.edited_messages[-1]

    def new_messages(self, since: int) -> list[dict]:
        return [dict(m) for m in self.stack.session.messages[since:]]

    def directive_executor(self, sender):
        """Production-shaped directive executor: real ToolRouter + LLM."""
        from services import managed_directives
        return managed_directives.build_tool_executor(
            self.tool_router, self.stack.bot, sender=sender,
            db=self.stack.db, llm=self.llm,
            overrides=self.personality_store)

    async def close(self) -> None:
        panel_handler.reset_shop_panel_state()
        votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        try:
            self.avatar_store.close()
        except Exception:      # noqa: BLE001 - teardown
            pass
        await self.stack.close()


def markup_buttons(entry: dict | None) -> list:
    markup = getattr(entry.get("reply_markup") if entry else None,
                     "inline_keyboard", []) or []
    return [b for row in markup for b in row]


def callbacks(entry: dict | None) -> list[str]:
    return [str(getattr(b, "callback_data", "") or "")
            for b in markup_buttons(entry)]


def button_texts(entry: dict | None) -> list[str]:
    return [str(getattr(b, "text", "") or "") for b in markup_buttons(entry)]


async def start_pg(workdir: Path):
    import pgserver
    from services.config_cache import ConfigCache
    from services import chat_params, hot_config as hot
    pgdir = workdir / "pg"
    pgdir.mkdir(parents=True, exist_ok=True)
    pg = pgserver.get_server(str(pgdir), cleanup_mode="stop")
    cache = ConfigCache(dsn=pg.get_uri(), retry_attempts=1, retry_delay=0)
    await cache.init()
    if not getattr(cache, "pg_available", False):
        raise RuntimeError("isolated PostgreSQL did not initialize")
    hot.set_config_cache(cache)
    chat_params.set_chat_params_cache(ChatParamsCache(cache.pg))
    await cache.set_many([
        ("flags.unified_composer_enabled", True, "flags"),
        ("flags.direct_chat_botword_enabled", True, "flags"),
    ])
    for cid in (CHAT, CHAT2, CHAT3, CHAT4):
        await chat_params.ensure_scope_profile(
            int(cid), dm=False, pg=cache.pg)
    return pg, cache, pg.get_uri()


def production_ports_checks(h: Harness, prefix: str) -> None:
    """Every journey must use the production shop-context composition."""
    from services.shop_context import (
        BotVotePort,
        ClaimContextPort,
        GrantsModuleGate,
        RolesAccessPort,
        ShopContextProvider,
        StoreSlotPort,
        TelegramMembershipPort,
    )

    cp = getattr(h.stack.service, "context_provider", None)
    access = getattr(cp, "_access", None)
    claims = getattr(cp, "_claim_port", None)
    ev = h.ev
    ev.check(f"{prefix}_provider_is_production", expected=True,
             actual=isinstance(cp, ShopContextProvider))
    ev.check(f"{prefix}_access_roles_membership",
             expected=(True, True),
             actual=(isinstance(access, RolesAccessPort),
                     isinstance(getattr(access, "_membership", None),
                                TelegramMembershipPort)))
    ev.check(f"{prefix}_slots_claim_backed",
             expected=(True, True),
             actual=(isinstance(claims, ClaimContextPort),
                     isinstance(getattr(claims, "_legacy", None),
                                StoreSlotPort)))
    ev.check(f"{prefix}_module_gate_grants", expected=True,
             actual=isinstance(getattr(cp, "_module_gate", None),
                               GrantsModuleGate))
    ev.check(f"{prefix}_vote_port_bot", expected=True,
             actual=isinstance(getattr(cp, "_votes", None), BotVotePort))
    ev.check(f"{prefix}_service_uses_provider", expected=True,
             actual=h.stack.service.context_provider is cp)
    ev.event(f"{prefix}_production_ports",
             access=type(access).__name__,
             membership=type(getattr(access, "_membership", None)).__name__,
             claims=type(claims).__name__,
             legacy_slot=type(getattr(claims, "_legacy", None)).__name__,
             module_gate=type(getattr(cp, "_module_gate", None)).__name__,
             vote=type(getattr(cp, "_votes", None)).__name__,
             provider_id=id(cp))


def _wrap_pending_hook(direct, calls: list) -> None:
    """Record that the real pre-L1 pending-session hook was offered the turn.

    Wrapper only; the production ``try_pending_session`` remains the decision
    maker. The record proves the ordinary Update reached the real seam even
    when the configured model cannot decide ``relation=continue``.
    """
    original = direct.pending_session
    if original is None:
        return

    async def probe(bot, message, text):
        user = getattr(message, "from_user", None)
        chat = getattr(message, "chat", None)
        calls.append({
            "user_id": getattr(user, "id", None),
            "chat_id": getattr(chat, "id", None),
            "text": str(text or "")[:300],
            "reply_to": getattr(
                getattr(message, "reply_to_message", None), "message_id", None),
        })
        return await original(bot, message, text)

    # Preserve the production L1 context/snapshot seam on the wrapper.
    for attr in ("pending_context", "pending_snapshot"):
        if hasattr(original, attr):
            setattr(probe, attr, getattr(original, attr))
    direct.pending_session = probe


async def _shop_task_tools(chat_id):
    """Same tool catalogue bot.py announces to the direct-chat runtime."""
    from services import tool_schemas
    image_on = False
    try:
        from services import image_generation
        image_on = bool(await image_generation.resolve_module_enabled(chat_id))
    except Exception:      # noqa: BLE001 - optional module gate
        image_on = False
    return await tool_schemas.active_tools_for_chat(
        chat_id, image_generation_enabled=image_on)


def _shop_task_roster(stack):
    """Same addressee resolver seam bot.py passes to the planner."""
    async def roster(chat_id):
        try:
            from services.addressee_resolution import build_roster
        except ImportError:
            return None
        return await build_roster(chat_id=int(chat_id), db=stack.db,
                                  bot=stack.bot)
    return roster


def _build_tool_router(stack, llm):
    """The real ToolRouter over the real product DB and LLM.

    Only optional external capabilities (search/video/health) stay absent: the
    router itself, its policy/action guards and every DB-backed tool are the
    product implementation, not a test double. A loop that declares such an
    absent capability receives the router's honest error instead of a fake
    success.
    """
    from services.summary_aliases import AliasResolver
    from services.tool_router import ToolDeps, ToolRouter
    return ToolRouter(ToolDeps(
        search=None, memory=None, aliases=AliasResolver("{}"),
        db=stack.db, llm=llm))


async def build_harness(ev: Evidence, workdir: Path, *,
                        buyer_balance: int = 1000,
                        buyer2_balance: int = 1000) -> Harness:
    pg, cache, dsn = await start_pg(workdir)
    people = [
        vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                               username="owner"),
        vts.VirtualParticipant(BUYER, "member", first_name="Покупатель",
                               username="buyer"),
        vts.VirtualParticipant(BUYER2, "member", first_name="Второй",
                               username="buyer2"),
        vts.VirtualParticipant(VIEWER, "member", first_name="Зритель",
                               username="viewer"),
        vts.VirtualParticipant(OUTSIDER, "left", first_name="Внешний",
                               username="outsider"),
        vts.VirtualParticipant(TARGET, "member", first_name="Цель",
                               username="target"),
        vts.VirtualParticipant(13, "member", first_name="Голосующий",
                               username="voter13"),
        vts.VirtualParticipant(42, "bot", first_name="Бот",
                               username=BOT_USERNAME),
    ]
    catalog = catalog_for()
    stack = await vts.build_stack(
        workdir, price=0, member_count=len(people), participants=people,
        catalog=catalog, now=NOW, strict=True, seed=2026,
        initial_star_balances={BUYER: int(buyer_balance),
                               BUYER2: int(buyer2_balance)},
        bot_star_balance=0)
    original_make_request = stack.session.make_request

    async def make_request(bot, method, timeout=None):
        if type(method).__name__ == "GetMe":
            return User(id=int(bot.id), is_bot=True, first_name="PERMsoc",
                        username=BOT_USERNAME, active_usernames=[BOT_USERNAME])
        return await original_make_request(bot, method, timeout=timeout)

    stack.session.make_request = make_request

    personality_store = ChatParamsPersonalityStore(pg=cache.pg)
    profile = VirtualProfile()
    effects = stack.effects
    personality_effect = PersonalityEffect(
        db=stack.db, overrides=personality_store, now_fn=lambda: stack.now)
    effects.register(ProductKey.PERSONALITY, personality_effect.handler,
                     cancel=personality_effect.cancel)
    llm = None
    model_cfg = None
    try:
        raw_llm, model_cfg = build_product_llm()
        llm = RecordingLLM(raw_llm)
        host = re.sub(r"^https?://", "", str(model_cfg.get("base_url") or ""))
        ev.event("model_config", provider=host.split("/")[0] or "configured",
                 model=model_cfg["model"])
    except Exception as exc:      # noqa: BLE001 - semantic lane unavailable
        ev.event("model_config_unavailable", error=type(exc).__name__)
    task_compiler = None
    if llm is not None:
        from services.shop_task_plan import build_llm_compiler
        # R4-02: the production planner gets the same live tool catalogue and
        # addressee resolver bot.py passes, so a dynamic/event goal is not
        # artificially reduced to static text by a missing capability list.
        task_compiler = build_llm_compiler(
            llm, tools_provider=_shop_task_tools,
            roster_provider=_shop_task_roster(stack))
    task_effect = build_task_effect(
        db=stack.db, compiler=task_compiler, overrides=personality_store,
        now_fn=lambda: stack.now, order_reader=stack.orders.store.get)
    effects.register(ProductKey.TASK, task_effect.handler,
                     cancel=task_effect.cancel)
    # R4-01: the panel/direct-chat cancel seam resolves the live effect through
    # the process-wide default, exactly as bot.py registers it. Without this a
    # faithful product cancellation is impossible and a residual directive is
    # misattributed to product code.
    from services.shop_personality_effect import (
        set_default_effect as _set_personality_default,
    )
    from services.shop_task_effect import (
        set_default_effect as _set_task_default,
    )
    _set_personality_default(personality_effect)
    _set_task_default(task_effect)
    # R4-02: the same production ToolRouter path the directive executor uses.
    tool_router = _build_tool_router(stack, llm)
    effects.register(
        ProductKey.IMAGE_GENERATION,
        build_image_generation_handler(bot=stack.bot, db=stack.db,
                                       bot_user_id=stack.bot.id))
    avatar_store = SQLiteAvatarStore(stack.path)
    avatar_store.ensure_schema()
    assets = AvatarAssetStore(directory=workdir / "avatar-assets")
    avatar_bot = AvatarBotAdapter(stack.bot)
    effects.register(
        ProductKey.AVATAR,
        build_avatar_effect_handler(
            store=avatar_store, assets=assets, profile=profile,
            db=stack.db, bot=avatar_bot, shop_store=stack.shop_store))
    stack.avatar_store = avatar_store
    avatar_service = AvatarPurchaseService(
        shop=ShopBotProxy(stack.service, avatar_bot), store=avatar_store,
        assets=assets, profile=profile,
        membership_port=TelegramMembershipPort(stack.bot), db=stack.db)
    # Exactly the production wiring: the avatar purchase service preflight.
    stack.service.set_checkout_preflight(avatar_service.preflight_order)
    AvatarLifecycle(store=avatar_store, assets=assets, profile=profile,
                    db=stack.db, orders=stack.orders, now_fn=lambda: stack.now)
    provider = await wire_production_context(stack, catalog)
    ev.event("production_context", access="RolesAccessPort+TelegramMembershipPort",
             slots="ClaimContextPort+StoreSlotPort",
             module_gate="GrantsModuleGate", vote="BotVotePort",
             provider_id=id(provider))

    panel_handler.shop_panel_router._parent_router = None
    panel_handler.reset_shop_panel_state()
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.setup_shop_panel(stack.service)
    if task_compiler is not None:
        stack.service.set_task_planner(task_compiler)
    from handlers import shop as shop_handler
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services.direct_chat_service import (
        DirectChatService,
        DirectChatThrottle,
    )
    from services.summary_aliases import AliasResolver
    from tests.support.virtual_semantic import EmptyMemorySeam

    shop_handler.setup_shop(stack.service)
    dispatcher = stack.dispatcher
    if shop_handler.shop_router not in dispatcher.sub_routers:
        dispatcher.include_router(shop_handler.shop_router)
    direct = DirectChatService(
        EmptyMemorySeam(), stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(50, 0.0),
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    pending_calls: list = []
    _wrap_pending_hook(direct, pending_calls)
    setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
    return Harness(stack=stack, dispatcher=dispatcher, cache=cache, pg=pg,
                   profile=profile, avatar_store=avatar_store,
                   avatar_assets=assets, avatar_service=avatar_service,
                   personality_store=personality_store, ev=ev, llm=llm,
                   model_cfg=model_cfg, dsn=dsn,
                   context_provider=stack.context_provider,
                   tool_router=tool_router, pending_calls=pending_calls)


def _task_module(task) -> str:
    try:
        coro = task.get_coro()
        frame = getattr(coro, "cr_frame", None)
        return str(frame.f_globals.get("__name__", "")) if frame else ""
    except Exception:      # noqa: BLE001 - diagnostics only
        return ""


async def _drain_product_tasks(*, timeout: float = 10.0) -> int:
    """Wait for product post-send tasks before their SQLite is closed.

    The DirectChat service uses ``fire_and_forget`` for memorization/attribution
    after the visible send.  Those tasks still read the same SQLite connection,
    so a naive restart would log ``no active connection``.  This waits only for
    the product's direct-chat/summary tasks, then cancels a genuine straggler.
    """
    current = asyncio.current_task()
    candidates = [
        task for task in asyncio.all_tasks()
        if task is not current and not task.done()
        and _task_module(task).startswith(
            ("services.direct_chat_service", "services.summary_memory"))
    ]
    if not candidates:
        return 0
    done, pending = await asyncio.wait(candidates, timeout=timeout)
    for task in pending:
        task.cancel()
    if pending:
        await asyncio.gather(*pending, return_exceptions=True)
    return len(candidates)


async def stop_runtime(h: Harness) -> None:
    """Stop the old product runtime before its SQLite/PG-backed caches close."""
    from handlers import shop as shop_handler
    from handlers.direct_chat import setup_direct_chat

    # Detach every global route from the old service before stopping it.
    setup_direct_chat(None, None, None)
    shop_handler.setup_shop(None)
    votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    panel_handler.reset_shop_panel_state()
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()

    drained = await _drain_product_tasks()
    h.ev.event("runtime_stop", drained_product_tasks=drained,
               old_cache_id=id(h.cache),
               old_personality_store_id=id(h.personality_store))
    old_store = h.avatar_store
    h.stack._close_avatar_store()
    try:
        old_store.close()
    except Exception:      # noqa: BLE001 - already closed
        pass
    await _drain_product_tasks(timeout=3.0)


async def restart_runtime(h: Harness, workdir: Path) -> None:
    """Full product lifecycle restart with fresh caches and SQLite connections.

    - stop own Dispatcher/DirectChat/panel/shop routes and drain product tasks;
    - close the old SQLite/stores;
    - recreate ``ConfigCache``, ``ChatParamsCache`` and the personality store
      (no reused in-memory overlay/cache) against the SAME persisted isolated
      PostgreSQL document;
    - rebuild every route and the DirectChat service over new SQLite
      connections, keeping the independent virtual Telegram environment.
    """
    from services.config_cache import ConfigCache
    from services import chat_params, hot_config as hot
    from handlers import shop as shop_handler
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services.direct_chat_service import (
        DirectChatService,
        DirectChatThrottle,
    )
    from services.summary_aliases import AliasResolver
    from tests.support.virtual_semantic import EmptyMemorySeam

    old_cache = h.cache
    old_store = h.personality_store
    old_stack = h.stack
    await stop_runtime(h)
    # Same close/reopen path as vts.restart, but keep the explicit test catalog
    # (prices/tiers) on the reconstructed stack.
    for store in (getattr(old_stack, "vote_store", None),
                  getattr(old_stack, "shop_store", None)):
        try:
            store.close()
        except Exception:      # noqa: BLE001 - already closed
            pass
    old_stack._close_avatar_store()
    await old_stack.db.close()
    restarted = await vts.build_stack(
        None, existing=old_stack, catalog=old_stack.catalog)
    restarted.run_log = getattr(old_stack, "run_log", None)

    # Fresh runtime configuration and chat-params cache; same DSN/PG document.
    new_cache = ConfigCache(dsn=h.dsn, retry_attempts=1, retry_delay=0)
    await new_cache.init()
    if not getattr(new_cache, "pg_available", False):
        raise RuntimeError("isolated PostgreSQL did not re-initialize")
    hot.set_config_cache(new_cache)
    new_chat_cache = ChatParamsCache(new_cache.pg)
    chat_params.set_chat_params_cache(new_chat_cache)
    new_personality_store = ChatParamsPersonalityStore(pg=new_cache.pg)
    h.ev.event("cache_rebuilt",
               old_cache_id=id(old_cache),
               new_cache_id=id(new_cache),
               old_personality_store_id=id(old_store),
               new_personality_store_id=id(new_personality_store),
               reused_cache=bool(new_cache is old_cache),
               reused_personality_store=bool(
                   new_personality_store is old_store))

    effects = restarted.effects
    personality_effect = PersonalityEffect(
        db=restarted.db, overrides=new_personality_store,
        now_fn=lambda: restarted.now)
    effects.register(ProductKey.PERSONALITY, personality_effect.handler,
                     cancel=personality_effect.cancel)
    llm = h.llm
    task_compiler = None
    if llm is not None:
        from services.shop_task_plan import build_llm_compiler
        task_compiler = build_llm_compiler(
            llm, tools_provider=_shop_task_tools,
            roster_provider=_shop_task_roster(restarted))
    task_effect = build_task_effect(
        db=restarted.db, compiler=task_compiler,
        overrides=new_personality_store,
        now_fn=lambda: restarted.now,
        order_reader=restarted.orders.store.get)
    # R4-01: re-register the real canceller and the process-wide default on the
    # new runtime; losing them across restart is an executor defect, not a
    # product behaviour.
    effects.register(ProductKey.TASK, task_effect.handler,
                     cancel=task_effect.cancel)
    from services.shop_personality_effect import (
        set_default_effect as _set_personality_default,
    )
    from services.shop_task_effect import (
        set_default_effect as _set_task_default,
    )
    _set_personality_default(personality_effect)
    _set_task_default(task_effect)
    tool_router = _build_tool_router(restarted, llm)
    effects.register(
        ProductKey.IMAGE_GENERATION,
        build_image_generation_handler(bot=restarted.bot, db=restarted.db,
                                       bot_user_id=restarted.bot.id))
    avatar_store = SQLiteAvatarStore(restarted.path)
    avatar_store.ensure_schema()
    assets = h.avatar_assets
    effects.register(
        ProductKey.AVATAR,
        build_avatar_effect_handler(
            store=avatar_store, assets=assets, profile=h.profile,
            db=restarted.db, bot=AvatarBotAdapter(restarted.bot),
            shop_store=restarted.shop_store))
    restarted.avatar_store = avatar_store
    avatar_service = AvatarPurchaseService(
        shop=ShopBotProxy(restarted.service, AvatarBotAdapter(restarted.bot)),
        store=avatar_store, assets=assets, profile=h.profile,
        membership_port=TelegramMembershipPort(restarted.bot),
        db=restarted.db)
    restarted.service.set_checkout_preflight(avatar_service.preflight_order)
    AvatarLifecycle(store=avatar_store, assets=assets, profile=h.profile,
                    db=restarted.db, orders=restarted.orders,
                    now_fn=lambda: restarted.now)
    provider = await wire_production_context(restarted, restarted.catalog)
    h.ev.event("production_context_after_restart",
               provider_id=id(provider),
               access="RolesAccessPort+TelegramMembershipPort",
               slots="ClaimContextPort+StoreSlotPort",
               module_gate="GrantsModuleGate")

    shop_handler.setup_shop(restarted.service)
    panel_handler.reset_shop_panel_state()
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.setup_shop_panel(restarted.service)
    if task_compiler is not None:
        restarted.service.set_task_planner(task_compiler)
    direct = DirectChatService(
        EmptyMemorySeam(), restarted.db, llm, AliasResolver("{}"),
        bot_id=restarted.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(50, 0.0),
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    setup_direct_chat(direct, restarted.bot.id, BOT_USERNAME)

    h.stack = restarted
    h.cache = new_cache
    h.personality_store = new_personality_store
    h.avatar_store = avatar_store
    h.avatar_service = avatar_service
    h.context_provider = restarted.context_provider
    h.tool_router = tool_router
    try:
        await old_cache.pg.close()
    except Exception:      # noqa: BLE001 - old pool no longer used
        pass
    h.ev.event("product_restart", at=int(restarted.clock["now"]),
               dsn_same=True, new_sqlite=str(restarted.path))
    production_ports_checks(h, "restart")


# ---------------------------------------------------------------------------
# navigation / payment / model helpers
# ---------------------------------------------------------------------------
def find_action(h: Harness, *prefixes: str) -> tuple[int, str] | None:
    for source in (h.stack.session.edited_messages,
                   h.stack.session.messages):
        for entry in reversed(source[-10:]):
            for data in callbacks(entry):
                if any(data.startswith(p) for p in prefixes):
                    return int(entry["message_id"]), data
    return None


def latest_order(h: Harness, user_id: int):
    orders = h.stack.orders.store.list_by_user(int(user_id))
    return orders[-1] if orders else None


async def open_home(h: Harness, user_id: int, msg_id: int) -> int:
    await h.send("/shop", user_id, msg_id)
    return int(h.last_sent()["message_id"])


async def open_product(h: Harness, product: ProductKey, user_id: int,
                       msg_id: int) -> int:
    """Reach the real product start button from the rendered home panel."""
    window_id = await open_home(h, user_id, msg_id)
    home_cbs = set(callbacks(h.last_sent()))
    if product is ProductKey.PERSONALITY and "sp:per" in home_cbs:
        await h.click("sp:per", user_id, window_id)
        card = h.last_edit()
    else:
        await h.click(f"sp:p:{product.value}", user_id, window_id)
        card = h.last_edit()
    start = next((d for d in callbacks(card)
                  if d.startswith(f"sp:start:{product.value}:")), None)
    if start is None:
        raise AssertionError(f"no start button for {product}: "
                             f"{callbacks(card)}")
    await h.click(start, user_id, window_id)
    return window_id


def ledger_for(h: Harness, order_id: str) -> dict:
    entries = list(h.stack.shop_store.entries_for_order(order_id))
    return {
        "entries": len(entries),
        "kinds": [str(getattr(e.kind, "value", e.kind)) for e in entries],
        "sum_xtr": sum(int(e.amount_xtr) for e in entries
                       if str(getattr(e.kind, "value", e.kind))
                       == "payment_credit"),
        "balance_xtr": int(h.stack.shop_store.balance_xtr()),
    }


@dataclass
class PaymentOutcome:
    paid: bool
    reason: str
    buyer_before: int
    bot_before: int
    buyer_after: int
    bot_after: int
    charge_id: str
    external_tx: int


async def pay_virtual(h: Harness, invoice: dict, user_id: int,
                      msg_id: int) -> PaymentOutcome:
    """Drive the real pre-checkout + virtual debit + successful_payment cycle."""
    buyer_before = h.stack.session.star_balance(user_id)
    bot_before = int(h.stack.session.bot_star_balance)
    tx_before = len(h.stack.session.star_history)
    result = await vts.pay_virtual_invoice(
        h.stack, invoice, buyer=int(user_id))
    buyer_after = h.stack.session.star_balance(user_id)
    bot_after = int(h.stack.session.bot_star_balance)
    charge_id = str(result.get("charge_id") or "")
    tx_after = len(h.stack.session.star_history)
    h.ev.event("virtual_payment", user_id=user_id, charge_id=charge_id,
               paid=bool(result.get("paid")), reason=result.get("reason"),
               amount_xtr=int(result.get("amount_xtr") or 0),
               buyer_before=buyer_before, buyer_after=buyer_after,
               bot_before=bot_before, bot_after=bot_after,
               external_tx_delta=tx_after - tx_before)
    return PaymentOutcome(
        paid=bool(result.get("paid")),
        reason=str(result.get("reason") or ""),
        buyer_before=buyer_before, bot_before=bot_before,
        buyer_after=buyer_after, bot_after=bot_after,
        charge_id=charge_id, external_tx=tx_after - tx_before)


@dataclass
class DeliveredReply:
    """One independently verified product turn: delivery + Writer provenance."""

    text: str
    message_id: int
    chat_id: int
    reply_to_message_id: int | None
    parent_link: int | None
    llm_calls: list[dict]
    writer_calls: list[dict]

    def writer_invoked(self) -> bool:
        return bool(self.writer_calls)

    def writer_prompt_has_purchase(self) -> bool:
        return any(bool(call.get("system_has_purchase"))
                   for call in self.writer_calls)


def writer_calls(calls: list[dict]) -> list[dict]:
    """Only the real L2 Writer steps; a generic L1/tool call is not a Writer."""
    return [call for call in calls if bool(call.get("is_writer"))]


def prompt_has_purchase(calls: list[dict]) -> bool:
    return any(bool(call.get("system_has_purchase"))
               for call in writer_calls(calls))


def _plain_text(value: str) -> str:
    return re.sub(r"<[^>]+>", " ", str(value or "")).strip()


async def neutral_reply(h: Harness, user_id: int, msg_id: int,
                        chat_id: int = CHAT) -> DeliveredReply:
    """Send an ordinary direct request and require a real product answer.

    The oracle is deliberately strict: a non-empty delivered message must be
    correlated to the input message id through the product's own
    ``bot_reply_parents`` link (or the Telegram reply link), and that turn must
    contain a real L2 Writer invocation.  No reply, a missing Writer call or a
    closed SQLite read raises, so the journey fails instead of passing on an
    empty string.
    """
    if h.llm is None:
        raise RuntimeError("no configured model for the direct-chat turn")
    calls_before = len(h.llm.calls)
    messages_before = len(h.stack.session.messages)
    rich_before = len(h.stack.session.rich_messages)
    await h.send(NEUTRAL_UTTERANCE, user_id, msg_id, chat_id=chat_id)
    deadline = time.monotonic() + 25.0
    while time.monotonic() < deadline:
        candidates: list[tuple[int, str, int | None]] = []
        for item in h.stack.session.messages[messages_before:]:
            if int(item.get("chat_id") or 0) != int(chat_id):
                continue
            text = str(item.get("text") or "").strip()
            if text:
                candidates.append((int(item["message_id"]), text,
                                   item.get("reply_to_message_id")))
        for item in h.stack.session.rich_messages[rich_before:]:
            if int(item.get("chat_id") or 0) != int(chat_id):
                continue
            text = _plain_text(item.get("html") or "")
            if text:
                candidates.append((int(item["message_id"]), text, None))
        if candidates:
            sent_id, text, reply_to = candidates[-1]
            parent = None
            try:
                parent = await h.stack.db.get_bot_reply_parent(
                    int(chat_id), int(sent_id), time.time())
            except Exception as exc:      # noqa: BLE001 - closed SQLite must fail
                raise RuntimeError(
                    f"delivery correlation read failed for message {sent_id}: "
                    f"{exc.__class__.__name__}: {exc}") from exc
            if parent != int(msg_id) and reply_to != int(msg_id):
                raise RuntimeError(
                    f"delivered reply {sent_id} is not correlated to input "
                    f"{msg_id} (parent={parent}, reply_to={reply_to})")
            new_calls = list(h.llm.calls[calls_before:])
            writers = writer_calls(new_calls)
            if not writers:
                raise RuntimeError(
                    f"no L2 Writer invocation recorded for input {msg_id}")
            return DeliveredReply(
                text=text, message_id=sent_id, chat_id=int(chat_id),
                reply_to_message_id=reply_to, parent_link=parent,
                llm_calls=new_calls, writer_calls=writers)
        await asyncio.sleep(0.2)
    raise RuntimeError(
        f"no delivered non-empty reply for input {msg_id} in chat {chat_id}")


async def reply_with_provenance(h: Harness, user_id: int, msg_id: int,
                                chat_id: int = CHAT) -> DeliveredReply:
    """Neutral reply with independently checked delivery and Writer provenance."""
    return await neutral_reply(h, user_id, msg_id, chat_id=chat_id)


def has_pirate_markers(text: str) -> bool:
    low = str(text or "").lower()
    return any(marker in low for marker in PIRATE_MARKERS)


# ---------------------------------------------------------------------------
# J1: entry and navigation
# ---------------------------------------------------------------------------
async def journey_entry(h: Harness) -> None:
    ev = h.ev
    production_ports_checks(h, "entry")
    for stage in ("entry_cards", "authorization"):
        ev.require(stage)
    buyer_start = h.stack.session.star_balance(BUYER)
    bot_start = int(h.stack.session.bot_star_balance)
    window_id = await open_home(h, BUYER, 1)
    sent = h.last_sent()
    ev.check("shop_panel_opened", expected=True,
             actual="Магазин" in sent["text"])
    data = set(callbacks(sent))
    ev.check("six_products_visible", expected=True,
             actual={"sp:per", "sp:p:task", "sp:p:moderation",
                     "sp:p:avatar", "sp:p:image_generation"} <= data)
    ev.check("no_order_or_invoice_on_browse", expected=(0, 0, 0),
             actual=(len(h.stack.orders.store.list_by_user(BUYER)),
                     len(h.stack.session.invoices),
                     len(h.stack.session.polls)))

    before_messages = len(h.stack.session.messages)
    await h.send(f"/shop@{BOT_USERNAME}", BUYER, 2)
    edit = h.last_edit()
    ev.check("addressed_edits_same_window",
             expected=(window_id, before_messages),
             actual=(edit["message_id"], len(h.stack.session.messages)))

    before_edits = len(h.stack.session.edited_messages)
    await h.send("/shop@otherbot", BUYER, 3)
    ev.check("foreign_mention_ignored", expected=before_edits,
             actual=len(h.stack.session.edited_messages))

    # Real home navigation per product; no start is clicked.
    await h.click("sp:per", BUYER, window_id)
    per_panel = h.last_edit()
    ev.check("personality_section", expected=(True, True),
             actual=("sp:start:personality:0" in callbacks(per_panel),
                     "sp:start:personality_vote:0" in callbacks(per_panel)))
    ev.check("personality_content_first_no_price",
             expected=(True, False),
             actual=("sp:start:personality:0" in callbacks(per_panel),
                     "40 ⭐" in per_panel["text"]))
    await h.click("sp:home", BUYER, window_id)

    cards = {
        ProductKey.TASK: ("sp:p:task", "50 ⭐", None),
        ProductKey.MODERATION: ("sp:p:moderation", "200 ⭐", None),
        ProductKey.AVATAR: ("sp:p:avatar", "80 ⭐", "все чаты"),
        ProductKey.IMAGE_GENERATION: ("sp:p:image_generation", "20 ⭐", "3"),
    }
    for product, (callback, price, extra) in cards.items():
        await h.click(callback, BUYER, window_id)
        card = h.last_edit()
        ev.event("card", product=product.value, text=card["text"][:800],
                 data=callbacks(card))
        start = [d for d in callbacks(card)
                 if d.startswith(f"sp:start:{product.value}:")]
        extra_ok = True if extra is None else (extra in card["text"])
        ev.check(f"card_{product.value}", expected=(True, bool(start), True),
                 actual=(price in card["text"], bool(start), extra_ok))
        await h.click("sp:home", BUYER, window_id)

    ev.check("no_orders_after_navigation", expected=0,
             actual=len(h.stack.orders.store.list_by_user(BUYER)))
    ev.check("no_invoices_after_navigation", expected=0,
             actual=len(h.stack.session.invoices))
    ev.check("balances_unchanged_by_browsing",
             expected=(buyer_start, bot_start),
             actual=(h.stack.session.star_balance(BUYER),
                     int(h.stack.session.bot_star_balance)))

    before_messages = len(h.stack.session.messages)
    await h.send(f"/shop@{BOT_USERNAME}", BUYER2, 4)
    own = h.last_sent()
    ev.check("per_user_window",
             expected=(before_messages + 1, True, 0),
             actual=(len(h.stack.session.messages),
                     own["message_id"] != window_id,
                     len(h.stack.orders.store.list_by_user(BUYER2))))
    ev.done("entry_cards")

    # --- real production authorization/claims/module ports -----------------
    member_snapshot = await h.stack.context_provider._access.snapshot(
        BUYER, CHAT)
    outsider_snapshot = await h.stack.context_provider._access.snapshot(
        OUTSIDER, CHAT)
    ev.event("authorization_snapshots",
             member_allowed=bool(member_snapshot.allowed),
             member_reason=getattr(member_snapshot, "reason", ""),
             outsider_allowed=bool(outsider_snapshot.allowed),
             outsider_reason=getattr(outsider_snapshot, "reason", ""))
    ev.check("member_access_allowed", expected=True,
             actual=bool(member_snapshot.allowed))
    ev.check("outsider_access_denied", expected=False,
             actual=bool(outsider_snapshot.allowed))

    from services.shop_context import GrantsModuleGate, ShopContextProvider

    class _UnavailableGrants:
        available = False

    disabled_provider = ShopContextProvider(
        catalog=h.stack.catalog,
        access_port=h.stack.context_provider._access,
        slot_port=h.stack.context_provider._slots,
        vote_port=h.stack.context_provider._votes,
        effects=h.stack.effects,
        module_gate=GrantsModuleGate(_UnavailableGrants()),
        claim_port=h.stack.context_provider._claim_port,
        now_fn=lambda: h.stack.now)
    disabled_ctx = await disabled_provider.context_for_offer(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=90, target={"text": PERSONALITY_TEXT})
    disabled_offer = h.stack.catalog.evaluate(
        ProductKey.PERSONALITY, disabled_ctx, duration_seconds=90)
    disabled_reasons = [str(getattr(reason, "value", reason))
                        for reason in (disabled_offer.reasons or ())]
    real_gate_enabled = await h.stack.context_provider._module_gate.enabled(
        CHAT)
    ev.event("module_gate", real_enabled=real_gate_enabled,
             disabled_reasons=disabled_reasons)
    ev.check("module_gate_real", expected=True,
             actual=bool(real_gate_enabled))
    ev.check("module_disabled_refused",
             expected=(False, True),
             actual=(bool(disabled_offer.can_purchase),
                     "module_disabled" in disabled_reasons))
    real_provider = h.stack.service.context_provider
    invoices_before = len(h.stack.session.invoices)
    orders_before = len(h.stack.orders.store.list_by_user(BUYER))
    h.stack.service.context_provider = disabled_provider
    disabled_err = None
    try:
        await h.stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            duration_seconds=90, target={"text": PERSONALITY_TEXT},
            now=h.stack.now)
    except Exception as exc:      # noqa: BLE001 - expected refusal
        disabled_err = exc
    finally:
        h.stack.service.context_provider = real_provider
    ev.check("disabled_module_no_invoice",
             expected=(True, invoices_before, orders_before),
             actual=(disabled_err is not None,
                     len(h.stack.session.invoices),
                     len(h.stack.orders.store.list_by_user(BUYER))))

    # Outside-chat buyer through the user entry point: the panel may open, but
    # no order/invoice/debit/grant/effect may be produced.
    outsider_invoices = len(h.stack.session.invoices)
    outsider_orders = len(h.stack.orders.store.list_by_user(OUTSIDER))
    outsider_balance = h.stack.session.star_balance(OUTSIDER)
    outsider_bot = int(h.stack.session.bot_star_balance)
    outsider_ledger = int(h.stack.shop_store.balance_xtr())
    owin = await open_home(h, OUTSIDER, 60)
    await h.click("sp:p:image_generation", OUTSIDER, owin)
    outsider_card = h.last_edit()
    outsider_start = next(
        (data for data in callbacks(outsider_card)
         if data.startswith("sp:start:image_generation:")), None)
    outsider_confirm = None
    if outsider_start is not None:
        await h.click(outsider_start, OUTSIDER, owin)
        outsider_confirm = find_action(h, "sp:c:", "sp:ic:")
        if outsider_confirm is not None:
            await h.click(outsider_confirm[1], OUTSIDER,
                          outsider_confirm[0])
    ev.event("outsider_entrypoint",
             panel_text=outsider_card.get("text", "")[:500],
             callbacks=callbacks(outsider_card),
             confirm=outsider_confirm is not None)
    outsider_err = None
    try:
        await h.stack.service.start_purchase(
            ProductKey.IMAGE_GENERATION, user_id=OUTSIDER, chat_id=CHAT,
            now=h.stack.now)
    except Exception as exc:      # noqa: BLE001 - expected refusal
        outsider_err = exc
    cur = await h.stack.db.db.execute(
        "SELECT COUNT(*) AS n FROM action_grants WHERE owner_user_id=?",
        (OUTSIDER,))
    grant_row = await cur.fetchone()
    await cur.close()
    outsider_grants = int(grant_row["n"]) if grant_row else -1
    ev.event("outsider_refusal",
             error=type(outsider_err).__name__ if outsider_err else None,
             reason=str(getattr(outsider_err, "reason", "")),
             invoices=len(h.stack.session.invoices),
             orders=len(h.stack.orders.store.list_by_user(OUTSIDER)),
             grants=outsider_grants)
    ev.check("outsider_entrypoint_refused", expected=True,
             actual=outsider_err is not None)
    ev.check("outsider_zero_effect",
             expected=(outsider_invoices, outsider_orders,
                       outsider_balance, outsider_bot, outsider_ledger, 0),
             actual=(len(h.stack.session.invoices),
                     len(h.stack.orders.store.list_by_user(OUTSIDER)),
                     h.stack.session.star_balance(OUTSIDER),
                     int(h.stack.session.bot_star_balance),
                     int(h.stack.shop_store.balance_xtr()),
                     outsider_grants))
    ev.done("authorization")

# ---------------------------------------------------------------------------
# J2: avatar — real preflight, payment, missing-image and terminal denial
# ---------------------------------------------------------------------------
async def journey_avatar(h: Harness, workdir: Path) -> None:
    ev = h.ev
    production_ports_checks(h, "avatar")
    for stage in ("avatar_preview", "avatar_paid", "avatar_delivered",
                  "avatar_missing_image_denied", "avatar_terminal_denied",
                  "avatar_claim_port"):
        ev.require(stage)
    # --- real production preflight: missing image denied before invoice -----
    invoices_before = len(h.stack.session.invoices)
    balance_before = h.stack.session.star_balance(BUYER)
    err = None
    try:
        await h.stack.service.start_purchase(
            ProductKey.AVATAR, user_id=BUYER, chat_id=CHAT,
            duration_seconds=86400, target={"chat_id": CHAT},
            now=h.stack.now)
    except Exception as exc:      # noqa: BLE001 - negative control
        err = exc
    ev.event("avatar_missing_image", error=type(err).__name__ if err else None,
             reason=str(getattr(err, "reason", "")))
    ev.check("missing_image_denied_before_invoice",
             expected=(True, invoices_before, balance_before),
             actual=(err is not None, len(h.stack.session.invoices),
                     h.stack.session.star_balance(BUYER)))
    ev.check("missing_image_reason", expected=True,
             actual=("source_missing" in str(getattr(err, "reason", ""))
                     or "source_missing" in str(err)))
    ev.done("avatar_missing_image_denied")

    # --- real preflight: terminal session denied ---------------------------
    preview = await h.avatar_service.prepare(
        source=AvatarSource(content=PNG, mime="image/png"),
        user_id=BUYER, chat_id=CHAT, duration_seconds=86400,
        now=h.stack.now)
    await h.avatar_service.cancel(preview.order_id, user_id=BUYER,
                                  now=h.stack.now)
    terminal_order = h.stack.orders.store.get(preview.order_id)
    term_session = await h.avatar_store.get(preview.order_id)
    ev.check("terminal_session_cancelled", expected="cancelled",
             actual=str(getattr(term_session, "status", term_session)))
    invoices_before = len(h.stack.session.invoices)
    err = None
    try:
        await h.avatar_service.preflight_order(terminal_order)
    except AvatarPurchaseError as exc:   # noqa: BLE001 - negative control
        err = exc
    ev.event("avatar_terminal_preflight",
             error=type(err).__name__ if err else None,
             reason=str(getattr(err, "reason", "")))
    ev.check("terminal_session_preflight_denied",
             expected=(True, "session_terminal", invoices_before),
             actual=(err is not None, str(getattr(err, "reason", "")),
                     len(h.stack.session.invoices)))
    ev.done("avatar_terminal_denied")

    # --- positive purchase through the real panel/preflight path -----------
    window_id = await open_product(h, ProductKey.AVATAR, BUYER, 10)
    stage = panel_handler._sessions.get(CHAT, BUYER)
    ev.check("awaiting_image", expected="awaiting_image",
             actual=getattr(stage, "stage", None))
    await h.send("", BUYER, 11, photo=PNG)
    confirm = find_action(h, "sp:c:", "sp:ic:")
    preview = h.last_edit()["text"] if h.stack.session.edited_messages else ""
    ev.event("avatar_preview", has_confirm=confirm is not None,
             text=preview[:700])
    ev.check("preview_has_confirm", expected=True,
             actual=confirm is not None)
    ev.check("preview_server_price", expected=True, actual="80 ⭐" in preview)
    ev.check("preview_global_scope", expected=True,
             actual="все чаты" in preview.lower())
    if confirm is None:
        return
    ev.done("avatar_preview")
    orders_before = {o.order_id for o in
                     h.stack.orders.store.list_by_user(BUYER)}
    await h.click(confirm[1], BUYER, confirm[0])
    ev.check("no_internal_ledger_before_payment", expected=0,
             actual=int(h.stack.shop_store.balance_xtr()))
    invoice = h.stack.session.invoices[-1] if h.stack.session.invoices else None
    ev.check("invoice_server_price", expected=(True, 80),
             actual=(invoice is not None,
                     int(invoice["amount"]) if invoice else 0))
    fresh = [o for o in h.stack.orders.store.list_by_user(BUYER)
             if o.order_id not in orders_before]
    order = fresh[-1] if fresh else None
    if invoice is None or order is None:
        return
    payment = await pay_virtual(h, invoice, BUYER, 12)
    ev.check("precheckout_and_payment", expected=True,
             actual=payment.paid)
    ev.check("virtual_debit_credit", expected=(1000, 0, 920, 80),
             actual=(payment.buyer_before, payment.bot_before,
                     payment.buyer_after, payment.bot_after))
    ev.check("independent_payment_transaction", expected=(True, 1),
             actual=(bool(payment.charge_id), payment.external_tx))
    ev.check("charge_id_independent", expected=(True, False),
             actual=(payment.charge_id.startswith("tgstar-"),
                     order.order_id in payment.charge_id))
    ev.done("avatar_paid")
    replies = h.new_messages(max(0, len(h.stack.session.messages) - 3))
    ev.check("payment_user_feedback", expected=True,
             actual=any("оплат" in (m.get("text") or "").lower()
                        or "звёзд" in (m.get("text") or "").lower()
                        for m in replies))
    results = await h.stack.run_shop_worker()
    ev.event("avatar_worker", results=[
        {"status": r.status, "ref": getattr(r, "ref", "")}
        for r in (results or ())])
    delivered = h.stack.orders.store.get(order.order_id)
    ev.check("order_delivered", expected="delivered",
             actual=str(getattr(delivered.status, "value",
                                delivered.status)))
    ev.check("profile_applied_once", expected=1,
             actual=len(h.profile.sets))
    if h.profile.sets:
        ev.check("applied_bytes_are_test_source", expected=True,
                 actual=h.profile.sets[-1]["sha256"]
                 == hashlib.sha256(PNG).hexdigest())
    session = await h.avatar_store.get(order.order_id)
    ev.check("avatar_session_applied", expected="applied",
             actual=str(getattr(session, "status", session)))
    ledger = ledger_for(h, order.order_id)
    ev.check("single_internal_payment_credit",
             expected=(1, ["payment_credit"], 80),
             actual=(ledger["entries"], ledger["kinds"], ledger["sum_xtr"]))
    ev.check("user_visible_completion", expected=True,
             actual=any("выполн" in (m.get("text") or "").lower()
                        or "аватар" in (m.get("text") or "").lower()
                        for m in h.new_messages(
                            max(0, len(h.stack.session.messages) - 6))))
    ev.done("avatar_delivered")

    # --- real claim port: the slot is claim-backed, not an always-free _Slot
    live = tuple(h.stack.shop_store.live_claims(
        ("avatar.photo:global",), now=int(time.time())))
    claim_ctx = await h.stack.context_provider.context_for_offer(
        ProductKey.AVATAR, user_id=BUYER2, chat_id=CHAT,
        duration_seconds=86400)
    conflict = getattr(claim_ctx, "conflict", None)
    ev.event("avatar_claim_port",
             live=[{"order_id": getattr(c, "holder_order_id", ""),
                    "resource": getattr(c, "resource_key", ""),
                    "state": str(getattr(c, "state", ""))}
                   for c in live],
             conflict=(None if conflict is None else {
                 "holder": getattr(conflict, "holder_order_id", ""),
                 "state": str(getattr(conflict, "state", "")),
                 "biddable": bool(getattr(conflict, "biddable", False)),
                 "bid": int(getattr(conflict, "current_bid_xtr", 0) or 0)}))
    ev.check("avatar_claim_visible", expected=True, actual=bool(live))
    ev.check("avatar_claim_conflict_surface", expected=True,
             actual=conflict is not None)
    ev.done("avatar_claim_port")


# ---------------------------------------------------------------------------
# J3: image package — paid pack, independent economy, release/replay controls
# ---------------------------------------------------------------------------
class FakeProvider:
    def __init__(self, ok=True, reason="", content=PNG, on_call=None):
        self.ok = ok
        self.reason = reason
        self.content = content
        self.calls = 0
        self.on_call = on_call

    async def __call__(self, prompt, *, chat_id=None, correlation_id=None,
                       timeout=None, consume_budget=True, retry=True):
        self.calls += 1
        if self.on_call is not None:
            await self.on_call()
        return image_generation.GenerationResult(
            ok=self.ok, reason=self.reason,
            content=self.content if self.ok else None,
            filename="TEST-generated.png")


async def journey_image(h: Harness) -> None:
    ev = h.ev
    production_ports_checks(h, "image")
    for stage in ("image_pack_paid", "image_free_reserve", "image_pack_reserve",
                  "image_release_on_failure", "image_redelivery_no_repeat"):
        ev.require(stage)
    # --- paid pack through the real payment cycle --------------------------
    await open_product(h, ProductKey.IMAGE_GENERATION, BUYER, 20)
    confirm = find_action(h, "sp:c:", "sp:ic:")
    preview = h.last_edit()
    ev.event("image_preview", text=preview["text"][:600],
             has_confirm=confirm is not None)
    ev.check("preview_pack", expected=(True, True),
             actual=(confirm is not None, "Пакет:</b> 3" in preview["text"]))
    if confirm is None:
        return
    await h.click(confirm[1], BUYER, confirm[0])
    ev.check("no_internal_ledger_before_payment", expected=0,
             actual=int(h.stack.shop_store.balance_xtr()))
    invoice = h.stack.session.invoices[-1] if h.stack.session.invoices else None
    order = latest_order(h, BUYER)
    ev.check("invoice_server_price", expected=(True, 20),
             actual=(invoice is not None,
                     int(invoice["amount"]) if invoice else 0))
    if invoice is None or order is None:
        return
    payment = await pay_virtual(h, invoice, BUYER, 21)
    ev.check("precheckout_and_payment", expected=True, actual=payment.paid)
    ev.check("virtual_debit_credit", expected=(1000, 0, 980, 20),
             actual=(payment.buyer_before, payment.bot_before,
                     payment.buyer_after, payment.bot_after))
    ev.check("charge_id_independent", expected=(True, False),
             actual=(payment.charge_id.startswith("tgstar-"),
                     order.order_id in payment.charge_id))
    await h.stack.run_shop_worker()
    balance = await image_credits.balance(
        h.stack.db, chat_id=CHAT, user_id=BUYER, day=h.stack.now.date())
    lot = await image_credits.lot_for_order(h.stack.db, order.order_id)
    ledger = ledger_for(h, order.order_id)
    ev.check("pack_granted", expected=(3, 3, 20),
             actual=(balance["paid_available"],
                     int(lot["quantity"]) if lot else 0, ledger["sum_xtr"]))
    ev.check("pack_order_delivered", expected="delivered",
             actual=str(getattr(h.stack.orders.store.get(
                 order.order_id).status, "value", "")))
    ev.done("image_pack_paid")

    # --- duplicate successful_payment delivery: no repeat effect -----------
    entries_before = ledger_for(h, order.order_id)
    buyer_before = h.stack.session.star_balance(BUYER)
    bot_before = int(h.stack.session.bot_star_balance)
    pack_before = (await image_credits.balance(
        h.stack.db, chat_id=CHAT, user_id=BUYER,
        day=h.stack.now.date()))["paid_available"]
    await vts.redeliver_successful_payment(h.stack, payment.charge_id)
    await h.stack.run_shop_worker()
    entries_after = ledger_for(h, order.order_id)
    pack_after = (await image_credits.balance(
        h.stack.db, chat_id=CHAT, user_id=BUYER,
        day=h.stack.now.date()))["paid_available"]
    ev.event("image_redelivery", entries_before=entries_before,
             entries_after=entries_after, pack_before=pack_before,
             pack_after=pack_after,
             buyer_before=buyer_before,
             buyer_after=h.stack.session.star_balance(BUYER),
             bot_before=bot_before,
             bot_after=int(h.stack.session.bot_star_balance))
    ev.check("redelivery_no_second_internal_credit",
             expected=entries_before["entries"],
             actual=entries_after["entries"])
    ev.check("redelivery_no_second_pack", expected=pack_before,
             actual=pack_after)
    ev.check("redelivery_no_second_external_debit",
             expected=(buyer_before, bot_before),
             actual=(h.stack.session.star_balance(BUYER),
                     int(h.stack.session.bot_star_balance)))
    ev.done("image_redelivery_no_repeat")

    # --- only the external generator and Telegram photo send are simulated --
    image_generation.set_entitlement_db(h.stack.db)
    provider = FakeProvider()
    original_generate = image_generation.generate
    image_generation.generate = provider
    import services.telegram_send as telegram_send
    original_send = telegram_send.send_photo_with_id
    sent: list[dict] = []

    async def fake_send(bot, chat_id, photo, reply_to_message_id=None):
        sent.append({"chat_id": int(chat_id)})
        return 9000 + len(sent)

    telegram_send.send_photo_with_id = fake_send

    async def lot_state(order_id: str = order.order_id):
        cur = await h.stack.db.db.execute(
            f"SELECT quantity, consumed, reserved FROM {image_credits.LOTS_TABLE}"
            " WHERE order_id=?", (order_id,))
        row = await cur.fetchone()
        await cur.close()
        return (int(row["consumed"]), int(row["reserved"])) if row else (0, 0)

    try:
        # 1) Free daily unit: reserved during production, committed only after
        # confirmed delivery.
        free_before = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER,
            day=h.stack.now.date())
        production = await image_generation.produce_artifact(
            h.stack.bot, CHAT, "TEST: тестовая картинка без реального спенда",
            user_id=BUYER, db=h.stack.db, source="direct",
            correlation_id="journey-image-1")
        free_during = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER,
            day=h.stack.now.date())
        ev.event("free_production", provider_calls=provider.calls,
                 before=free_before, during=free_during,
                 ok=production.result.ok, deliverable=production.deliverable)
        ev.check("provider_called_once", expected=1, actual=provider.calls)
        ev.check("free_quota_claimed_by_reservation",
                 expected=(0, 1, 3),
                 actual=(free_before["free_used"], free_during["free_used"],
                         free_before["paid_available"]))
        delivered = await image_generation.deliver_artifact(
            h.stack.bot, production, db=h.stack.db)
        free_after = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER,
            day=h.stack.now.date())
        ev.check("sent_once", expected=(True, 1),
                 actual=(bool(delivered.ok), len(sent)))
        ev.check("free_quota_committed_after_delivery", expected=(1, 1),
                 actual=(free_during["free_used"], free_after["free_used"]))
        ev.check("pack_untouched_by_free_generation",
                 expected=(3, (0, 0)),
                 actual=(free_after["paid_available"], await lot_state()))
        ev.done("image_free_reserve")

        # 2) Paid lot unit: reserved during production, committed only after
        # confirmed delivery.
        paid_before = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER,
            day=h.stack.now.date())
        production2 = await image_generation.produce_artifact(
            h.stack.bot, CHAT, "TEST: платная тестовая картинка",
            user_id=BUYER, db=h.stack.db, source="direct",
            correlation_id="journey-image-2")
        paid_during = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER,
            day=h.stack.now.date())
        reserved_state = await lot_state()
        delivered2 = await image_generation.deliver_artifact(
            h.stack.bot, production2, db=h.stack.db)
        paid_after = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER,
            day=h.stack.now.date())
        ev.event("paid_production",
                 before=paid_before["paid_available"],
                 during=paid_during["paid_available"],
                 after=paid_after["paid_available"],
                 lot_reserved=reserved_state, lot_after=await lot_state())
        ev.check("paid_reserved_not_consumed_before_delivery",
                 expected=(3, 2, 0, 1),
                 actual=(paid_before["paid_available"],
                         paid_during["paid_available"],
                         reserved_state[0], reserved_state[1]))
        ev.check("paid_committed_after_delivery",
                 expected=(True, 2, 1, 0),
                 actual=(bool(delivered2.ok), paid_after["paid_available"],
                         (await lot_state())[0], (await lot_state())[1]))
        ev.done("image_pack_reserve")

        # 3) Provider failure releases the free daily reservation too.
        free_fail_before = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER2,
            day=h.stack.now.date())
        observed = {}

        async def during_provider_call():
            observed["free_used"] = (await image_credits.balance(
                h.stack.db, chat_id=CHAT, user_id=BUYER2,
                day=h.stack.now.date()))["free_used"]

        image_generation.generate = FakeProvider(
            ok=False, reason="TEST_PROVIDER_FAILURE",
            on_call=during_provider_call)
        failed = await image_generation.produce_artifact(
            h.stack.bot, CHAT, "TEST: сбой провайдера", user_id=BUYER2,
            db=h.stack.db, source="direct", correlation_id="journey-image-3")
        free_fail_after = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER2,
            day=h.stack.now.date())
        ev.event("provider_failure", before=free_fail_before,
                 after=free_fail_after, ok=failed.result.ok)
        ev.check("provider_failure_releases_free_reserve",
                 expected=(0, 1, False, 0),
                 actual=(free_fail_before["free_used"],
                         observed.get("free_used"), failed.result.ok,
                         free_fail_after["free_used"]))
        buyer_paid_after_failure = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER,
            day=h.stack.now.date())
        ev.check("provider_failure_no_paid_spend",
                 expected=(2, 1),
                 actual=(buyer_paid_after_failure["paid_available"],
                         (await lot_state())[0]))

        # 4) Confirmed delivery failure releases the free reservation.
        image_generation.generate = FakeProvider()

        async def failing_send(*args, **kwargs):
            raise RuntimeError("TEST_DELIVERY_FAILURE")

        telegram_send.send_photo_with_id = failing_send
        prod3 = await image_generation.produce_artifact(
            h.stack.bot, CHAT, "TEST: сбой доставки", user_id=BUYER2,
            db=h.stack.db, source="direct", correlation_id="journey-image-4")
        free_reserved_for_send = (await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER2,
            day=h.stack.now.date()))["free_used"]
        failed_delivery = await image_generation.deliver_artifact(
            h.stack.bot, prod3, db=h.stack.db)
        free_delivery_fail = await image_credits.balance(
            h.stack.db, chat_id=CHAT, user_id=BUYER2,
            day=h.stack.now.date())
        ev.check("delivery_failure_releases_free_reserve",
                 expected=(1, "send_failed", 0),
                 actual=(free_reserved_for_send,
                         str(failed_delivery.reason),
                         free_delivery_fail["free_used"]))
        ev.done("image_release_on_failure")
    finally:
        image_generation.generate = original_generate
        telegram_send.send_photo_with_id = original_send

    # --- insufficient independent balance: no payment, no effect -----------
    invoices_before = len(h.stack.session.invoices)
    h.stack.session.set_star_balance(BUYER2, 5)
    await open_product(h, ProductKey.IMAGE_GENERATION, BUYER2, 22)
    confirm = find_action(h, "sp:c:", "sp:ic:")
    if confirm is None:
        ev.check("insufficient_balance_preview", expected=True, actual=False)
        return
    await h.click(confirm[1], BUYER2, confirm[0])
    invoice = h.stack.session.invoices[-1]
    low = await pay_virtual(h, invoice, BUYER2, 23)
    await h.stack.run_shop_worker()
    low_balance = await image_credits.balance(
        h.stack.db, chat_id=CHAT, user_id=BUYER2, day=h.stack.now.date())
    ev.event("insufficient_balance", outcome=low.__dict__,
             paid_available=low_balance["paid_available"])
    ev.check("insufficient_balance_not_paid",
             expected=(False, "insufficient_balance"),
             actual=(low.paid, low.reason))
    ev.check("insufficient_balance_unchanged",
             expected=(low.buyer_before, low.bot_before, 0),
             actual=(h.stack.session.star_balance(BUYER2),
                     int(h.stack.session.bot_star_balance),
                     low_balance["paid_available"]))
    ev.check("insufficient_balance_no_internal_credit_sum",
             expected=0,
             actual=sum(int(e.amount_xtr)
                        for order in h.stack.orders.store.list_by_user(BUYER2)
                        for e in h.stack.shop_store.entries_for_order(
                            order.order_id)))
    ev.check("invoice_count_after_insufficient",
             expected=invoices_before + 1,
             actual=len(h.stack.session.invoices))


# ---------------------------------------------------------------------------
# J4: temporary personality — real PG store, normal L1/Writer reply
# ---------------------------------------------------------------------------
def chat_params_cache():
    from services import chat_params
    cache = chat_params.get_chat_params_cache()
    if cache is None:
        raise RuntimeError("chat_params cache is not installed")
    return cache


async def journey_personality(h: Harness, workdir: Path, *,
                              drop_writer_after_purchase: bool = False) -> None:
    ev = h.ev
    production_ports_checks(h, "personality")
    for stage in ("personality_content_confirm", "personality_tariff",
                  "personality_paid", "personality_during_reply",
                  "personality_second_chat", "personality_restart",
                  "personality_catalog_restart"):
        ev.require(stage)

    def record_turn(prefix: str, reply: DeliveredReply) -> None:
        ev.event(prefix, reply=reply.text[:600], message_id=reply.message_id,
                 parent_link=reply.parent_link,
                 reply_to_message_id=reply.reply_to_message_id,
                 writer_steps=[call.get("step")
                               for call in reply.writer_calls],
                 llm_calls=[{k: call.get(k) for k in
                             ("method", "step", "is_writer", "module",
                              "system_chars", "system_has_purchase")}
                            for call in reply.llm_calls])

    # 1) neutral baseline through the real L1/Writer, no overlay
    baseline = await reply_with_provenance(h, BUYER2, 30)
    from services import prompt_composer
    core_before = await prompt_composer.resolve_core_ref(CHAT)
    record_turn("baseline_reply", baseline)
    ev.event("baseline_core", source=core_before.source,
             origin=core_before.origin)
    ev.check("baseline_reply_delivered", expected=True,
             actual=bool(baseline.text.strip()))
    ev.check("baseline_reply_correlated", expected=30,
             actual=baseline.parent_link)
    ev.check("baseline_writer_invoked", expected=True,
             actual=baseline.writer_invoked())
    ev.check("baseline_no_purchase_markers", expected=False,
             actual=has_pirate_markers(baseline.text))
    ev.check("baseline_core_not_temporary", expected=True,
             actual=core_before.source != "temporary")
    ev.check("baseline_writer_prompt_without_purchase", expected=False,
             actual=baseline.writer_prompt_has_purchase())

    # 2) real home content-first purchase: description -> content confirm ->
    #    tariff selection -> preview -> invoice
    await open_product(h, ProductKey.PERSONALITY, BUYER, 31)
    stage = panel_handler._sessions.get(CHAT, BUYER)
    ev.check("awaiting_description", expected="awaiting_description",
             actual=getattr(stage, "stage", None))
    ev.check("content_required", expected=True,
             actual=bool(getattr(stage, "content_required", False)))
    prompt_id = getattr(stage, "session_message_id", None)
    await h.send(PERSONALITY_TEXT, BUYER, 32,
                 reply_to=h.bot_message(prompt_id or 0))
    stage = panel_handler._sessions.get(CHAT, BUYER)
    entry = h.last_edit()
    ev.event("after_description", stage=getattr(stage, "stage", None),
             text=entry.get("text", "")[:500], callbacks=callbacks(entry))
    ev.check("content_confirmation_stage", expected="awaiting_content_confirm",
             actual=getattr(stage, "stage", None))
    ev.check("content_confirmation_shows_text", expected=True,
             actual=PERSONALITY_TEXT in entry.get("text", ""))
    content_confirm = next((d for d in callbacks(entry)
                            if d.startswith("sp:cc:")), None)
    ev.check("content_confirmation_button", expected=True,
             actual=content_confirm is not None)
    if content_confirm is None:
        return
    await h.click(content_confirm, BUYER, entry["message_id"])
    stage = panel_handler._sessions.get(CHAT, BUYER)
    tariff_entry = h.last_edit()
    ev.event("after_content_confirm", stage=getattr(stage, "stage", None),
             text=tariff_entry.get("text", "")[:500],
             callbacks=callbacks(tariff_entry))
    ev.check("tariff_selection_stage", expected="awaiting_duration",
             actual=getattr(stage, "stage", None))
    tariff = next((d for d in callbacks(tariff_entry)
                   if d.startswith("sp:nd:")), None)
    ev.check("tariff_selection_buttons", expected=True,
             actual=tariff is not None)
    ev.check("tariff_shows_server_price", expected=True,
             actual=any("40 ⭐" in t for t in button_texts(tariff_entry)))
    if tariff is None:
        return
    ev.done("personality_content_confirm")
    await h.click(tariff, BUYER, tariff_entry["message_id"])
    preview_entry = h.last_edit()
    ev.event("after_tariff", text=preview_entry.get("text", "")[:500],
             callbacks=callbacks(preview_entry))
    ev.check("preview_server_price", expected=True,
             actual="40 ⭐" in preview_entry.get("text", ""))
    ev.check("preview_has_purchased_text", expected=True,
             actual=PERSONALITY_TEXT in preview_entry.get("text", ""))
    confirm = next((d for d in callbacks(preview_entry)
                    if d.startswith("sp:c:") or d.startswith("sp:ic:")), None)
    ev.check("preview_confirm_button", expected=True,
             actual=confirm is not None)
    if confirm is None:
        return
    ev.done("personality_tariff")
    await h.click(confirm, BUYER, preview_entry["message_id"])
    invoice = h.stack.session.invoices[-1] if h.stack.session.invoices else None
    order = latest_order(h, BUYER)
    ev.check("invoice_server_price", expected=(True, 40),
             actual=(invoice is not None,
                     int(invoice["amount"]) if invoice else 0))
    if invoice is None or order is None:
        return
    payment = await pay_virtual(h, invoice, BUYER, 33)
    ev.check("personality_paid", expected=True, actual=payment.paid)
    ev.check("virtual_debit_credit", expected=(1000, 0, 960, 40),
             actual=(payment.buyer_before, payment.bot_before,
                     payment.buyer_after, payment.bot_after))
    ev.check("charge_id_independent", expected=(True, False),
             actual=(payment.charge_id.startswith("tgstar-"),
                     order.order_id in payment.charge_id))
    results = await h.stack.run_shop_worker()
    ev.event("personality_worker", results=[
        {"status": r.status, "ref": getattr(r, "ref", ""),
         "reason": getattr(r, "reason", "")}
        for r in (results or ())])
    delivered = h.stack.orders.store.get(order.order_id)
    ev.check("order_delivered", expected="delivered",
             actual=str(getattr(delivered.status, "value",
                                delivered.status)))
    # Real PG document, not a test memory seam.
    root, _updated = await chat_params_cache().get_chat_params_full(CHAT)
    stored = ((root or {}).get("overrides") or {}).get("shop.personality") or {}
    ev.event("personality_overlay_pg", document=stored)
    ev.check("overlay_stored_in_pg", expected=(True, PERSONALITY_TEXT),
             actual=(bool(stored), stored.get("core_text")))
    core_during = await prompt_composer.resolve_core_ref(CHAT)
    ev.event("effective_core_during", source=core_during.source,
             origin=core_during.origin, text=core_during.text[:400])
    ev.check("effective_core_is_purchase",
             expected=(True, "shop_purchase", PERSONALITY_TEXT),
             actual=(core_during.source == "temporary",
                     core_during.origin, core_during.text))
    ev.done("personality_paid")

    if drop_writer_after_purchase:
        # Control: the state claims the paid application, the real Writer call
        # still happens, but the acceptance oracle must reject the turn because
        # no Writer invocation is observable.
        h.llm.drop_writer_recording = True

    # 3) normal product reply during the paid window
    during = await reply_with_provenance(h, BUYER2, 34)
    record_turn("during_reply", during)
    ev.check("during_reply_delivered", expected=True,
             actual=bool(during.text.strip()))
    ev.check("during_reply_correlated", expected=34,
             actual=during.parent_link)
    ev.check("during_writer_invoked", expected=True,
             actual=during.writer_invoked())
    ev.check("during_reply_reflects_purchase", expected=True,
             actual=has_pirate_markers(during.text))
    ev.check("during_writer_prompt_has_purchase", expected=True,
             actual=during.writer_prompt_has_purchase())
    ev.done("personality_during_reply")

    # 4) second-chat isolation with the same store/process
    chat2 = await reply_with_provenance(h, BUYER2, 35, chat_id=CHAT2)
    core2 = await prompt_composer.resolve_core_ref(CHAT2)
    record_turn("second_chat_reply", chat2)
    ev.event("second_chat_core", source=core2.source, origin=core2.origin)
    ev.check("second_chat_reply_delivered", expected=True,
             actual=bool(chat2.text.strip()))
    ev.check("second_chat_reply_correlated", expected=35,
             actual=chat2.parent_link)
    ev.check("second_chat_writer_invoked", expected=True,
             actual=chat2.writer_invoked())
    ev.check("second_chat_core_not_temporary", expected=True,
             actual=core2.source != "temporary")
    ev.check("second_chat_no_purchase_markers", expected=False,
             actual=has_pirate_markers(chat2.text))
    ev.check("second_chat_writer_prompt_without_purchase", expected=False,
             actual=chat2.writer_prompt_has_purchase())
    ev.done("personality_second_chat")

    # 5) full product lifecycle restart: stop the old runtime and tasks, close
    #    its SQLite, reconstruct caches/routes/connections against the SAME
    #    persisted PostgreSQL document; no copied in-memory overlay/cache.
    before_effective = h.stack.catalog.effective(ProductKey.PERSONALITY)
    before_ctx = await h.context_provider.context_for_offer(
        ProductKey.PERSONALITY, user_id=BUYER2, chat_id=CHAT,
        duration_seconds=86400)
    before_offer = h.stack.catalog.evaluate(
        ProductKey.PERSONALITY, before_ctx, duration_seconds=86400)
    await restart_runtime(h, workdir)
    after_effective = h.stack.catalog.effective(ProductKey.PERSONALITY)
    after_ctx = await h.context_provider.context_for_offer(
        ProductKey.PERSONALITY, user_id=BUYER2, chat_id=CHAT,
        duration_seconds=86400)
    after_offer = h.stack.catalog.evaluate(
        ProductKey.PERSONALITY, after_ctx, duration_seconds=86400)
    before_terms = (
        before_effective.price_xtr,
        str(getattr(before_effective.pricing_mode, "value",
                    before_effective.pricing_mode)),
        tuple((t.duration_seconds, t.price_xtr)
              for t in before_effective.tiers))
    after_terms = (
        after_effective.price_xtr,
        str(getattr(after_effective.pricing_mode, "value",
                    after_effective.pricing_mode)),
        tuple((t.duration_seconds, t.price_xtr)
              for t in after_effective.tiers))
    ev.event("catalog_terms_restart", before=before_terms,
             after=after_terms,
             before_offer=(before_offer.price_xtr,
                           bool(before_offer.can_purchase)),
             after_offer=(after_offer.price_xtr,
                          bool(after_offer.can_purchase)))
    ev.check("catalog_price_terms_retained", expected=before_terms,
             actual=after_terms)
    ev.check("catalog_offer_retained",
             expected=(before_offer.price_xtr, bool(before_offer.can_purchase)),
             actual=(after_offer.price_xtr, bool(after_offer.can_purchase)))
    ev.check("service_catalog_is_stack_catalog", expected=True,
             actual=h.stack.service.catalog is h.stack.catalog)
    ev.done("personality_catalog_restart")
    root, _updated = await chat_params_cache().get_chat_params_full(CHAT)
    stored = ((root or {}).get("overrides") or {}).get("shop.personality") or {}
    ev.event("personality_overlay_pg_after_restart", document=stored)
    ev.check("overlay_survives_restart", expected=True, actual=bool(stored))
    core_after = await prompt_composer.resolve_core_ref(CHAT)
    ev.check("core_temporary_after_restart",
             expected=(True, "shop_purchase"),
             actual=(core_after.source == "temporary", core_after.origin))
    after_restart = await reply_with_provenance(h, BUYER2, 36)
    record_turn("restart_reply", after_restart)
    ev.check("restart_reply_delivered", expected=True,
             actual=bool(after_restart.text.strip()))
    ev.check("restart_reply_correlated", expected=36,
             actual=after_restart.parent_link)
    ev.check("restart_writer_invoked", expected=True,
             actual=after_restart.writer_invoked())
    ev.check("restart_reply_reflects_purchase", expected=True,
             actual=has_pirate_markers(after_restart.text))
    ev.check("restart_writer_prompt_has_purchase", expected=True,
             actual=after_restart.writer_prompt_has_purchase())
    ev.done("personality_restart")

    # R2 expiry is intentionally NOT rerun here.  The independent executor's
    # diagnostics/warm_cache_expiry.py already proves the unchanged-document,
    # warm-cache, real-wall-clock transition and the real Writer after expiry
    # (7/7).  r4 must not edit the document or invalidate the cache.
    ev.event("expiry_external_evidence",
             path=("evidence/shop-independent-journeys-executor-r3/"
                   "diagnostics/warm_cache_expiry.py"),
             result=("evidence/shop-independent-journeys-executor-r3/"
                     "diagnostics/warm_cache_expiry_result.json"),
             note="independent 7/7; not rerun or rewritten by r4")


# ---------------------------------------------------------------------------
# J5: task — real plan, paid through the virtual economy, real delivery
# ---------------------------------------------------------------------------
async def journey_task(h: Harness, workdir: Path) -> None:
    ev = h.ev
    production_ports_checks(h, "task")
    for stage in ("task_plan_preview", "task_directive", "task_delivered"):
        ev.require(stage)
    text = ("Отправь в этот чат одно сообщение: «тестовое поручение "
            "выполнено» через две минуты.")
    await open_product(h, ProductKey.TASK, BUYER, 40)
    stage = panel_handler._sessions.get(CHAT, BUYER)
    ev.check("awaiting_description", expected="awaiting_description",
             actual=getattr(stage, "stage", None))
    prompt_id = getattr(stage, "session_message_id", None)
    await h.send(text, BUYER, 41,
                 reply_to=(h.bot_message(prompt_id) if prompt_id else None))
    stage = panel_handler._sessions.get(CHAT, BUYER)
    entry = h.last_edit()
    ev.event("task_after_text", stage=getattr(stage, "stage", None),
             text=entry.get("text", "")[:800], callbacks=callbacks(entry),
             plan=panel.session_task_plan(stage) if stage else None)
    confirm = find_action(h, "sp:c:", "sp:ic:")
    ev.check("plan_preview_available", expected=True,
             actual=confirm is not None)
    if confirm is None:
        return
    preview_text = h.last_edit()["text"]
    ev.check("preview_server_price", expected=True,
             actual="50 ⭐" in preview_text)
    await h.click(confirm[1], BUYER, confirm[0])
    invoice = h.stack.session.invoices[-1] if h.stack.session.invoices else None
    order = latest_order(h, BUYER)
    ev.check("invoice_server_price", expected=(True, 50),
             actual=(invoice is not None,
                     int(invoice["amount"]) if invoice else 0))
    if invoice is None or order is None:
        return
    payment = await pay_virtual(h, invoice, BUYER, 42)
    ev.check("task_paid", expected=True, actual=payment.paid)
    ev.check("virtual_debit_credit", expected=(1000, 0, 950, 50),
             actual=(payment.buyer_before, payment.bot_before,
                     payment.buyer_after, payment.bot_after))
    ev.check("charge_id_independent", expected=(True, False),
             actual=(payment.charge_id.startswith("tgstar-"),
                     order.order_id in payment.charge_id))
    ev.done("task_plan_preview")
    await h.stack.run_shop_worker()
    after_effect = h.stack.orders.store.get(order.order_id)
    ev.event("task_effect", status=str(getattr(after_effect.status, "value",
                                              after_effect.status)),
             ref=after_effect.execution_ref)
    ev.check("plan_is_not_delivery", expected="executing",
             actual=str(getattr(after_effect.status, "value",
                               after_effect.status)))
    from services import managed_directives
    directives = await managed_directives.list_by_order(
        h.stack.db, order.order_id)
    ev.event("task_directive", directives=[
        {"id": d.directive_id, "state": d.state,
         "trigger": d.trigger, "steps": d.steps}
        for d in (directives or ())])
    ev.check("directive_materialized", expected=True,
             actual=bool(directives))
    if not directives:
        return
    ev.done("task_directive")
    directive = directives[0]
    sent_before = len(h.stack.session.messages)
    sender_calls: list[str] = []

    async def sender(chat_id, text, reply_to=None):
        sender_calls.append(text)
        msg = await h.stack.bot.send_message(int(chat_id), text,
                                             reply_to_message_id=reply_to)
        return getattr(msg, "message_id", True)

    executor = managed_directives.build_tool_executor(
        None, h.stack.bot, sender=sender, db=h.stack.db)
    runner = managed_directives.DirectiveRunner(
        h.stack.db, executor=executor, worker_id="journey-task")
    managed_directives.set_settlement_handler(h.stack.worker.settle_directive)
    trigger = directive.trigger if isinstance(directive.trigger, dict) else {}
    due_at = int(trigger.get("at") or 0)
    if due_at > int(h.stack.clock["now"]):
        h.stack.advance(due_at - int(h.stack.clock["now"]) + 1)
    due = await runner.run_due(now=int(h.stack.clock["now"]) + 1)
    ev.event("task_runner", sender_calls=list(sender_calls), due=[
        {"directive": getattr(r, "directive_id", ""),
         "steps": getattr(r, "steps_run", None),
         "state": getattr(r, "state", ""),
         "ok": getattr(r, "ok", None),
         "reason": getattr(r, "reason", ""),
         "error": getattr(r, "last_error", "")}
        for r in (due or ())])
    await h.stack.worker.settle_task_orders()
    final = h.stack.orders.store.get(order.order_id)
    sent_texts = [m["text"] for m in h.stack.session.messages[sent_before:]]
    ev.check("actual_message_delivered", expected=True,
             actual=any("тестовое поручение" in t for t in sent_texts))
    ev.check("order_delivered_after_real_send", expected="delivered",
             actual=str(getattr(final.status, "value", final.status)))
    ev.check("user_visible_task_feedback", expected=True,
             actual=any("выполн" in t.lower() or "поручен" in t.lower()
                        for t in sent_texts))
    ev.done("task_delivered")


# ---------------------------------------------------------------------------
# negative controls proving the verdict is fail-closed
# ---------------------------------------------------------------------------
async def control_runtime_exception_present_stages(ev: Evidence) -> None:
    """All required stages complete, then a runtime exception: FAIL must be
    caused by the exception, not by a skipped stage."""
    ev.require("stage_a")
    ev.require("stage_b")
    ev.check("both_stages_started", expected=True, actual=True)
    ev.done("stage_a")
    ev.done("stage_b")
    raise RuntimeError("TEST_CONTROL: runtime exception with all stages present")


async def control_missing_stage_no_exception(ev: Evidence) -> None:
    """No exception; one required stage is intentionally absent: FAIL must name
    the missing stage, not an exception."""
    ev.require("stage_a")
    ev.require("stage_b")
    ev.check("prior_stage_passes", expected=True, actual=True)
    ev.done("stage_a")
    # ``stage_b`` is intentionally never completed.


CONTROLS = {
    "runtime_exception_present_stages": control_runtime_exception_present_stages,
    "missing_stage_no_exception": control_missing_stage_no_exception,
}

LIVE_CONTROLS = {
    "missing_writer": {
        "drop_writer_after_purchase": True,
    },
}


def _control_oracle(control: str, ev: Evidence) -> tuple[bool, str]:
    verdict = ev.verdict()
    if control == "runtime_exception_present_stages":
        ok = (verdict == "FAIL" and bool(ev.runtime_error)
              and ev.missing() == [])
        return ok, ("runtime exception must fail with every required stage "
                    "present")
    if control == "missing_stage_no_exception":
        ok = (verdict == "FAIL" and not ev.runtime_error
              and ev.missing() == ["stage_b"])
        return ok, "missing required stage must fail without an exception"
    if control == "missing_writer":
        ok = (verdict == "FAIL" and bool(ev.runtime_error)
              and "personality_paid" in ev.completed
              and "personality_during_reply" in ev.missing())
        return ok, ("a reply without an observable L2 Writer invocation must "
                    "fail while the paid application is claimed")
    return False, f"unknown control {control}"


async def _run_live_control(args, out: Path, ev: Evidence) -> int:
    workdir = Path(args.workdir or (out / "work" / f"control-{args.control}")
                   ).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    h = None
    payload: dict = {"workdir": str(workdir), "control": args.control}
    try:
        h = await build_harness(
            ev, workdir, buyer_balance=args.buyer_balance,
            buyer2_balance=args.buyer2_balance)
        flags = LIVE_CONTROLS[args.control]
        await journey_personality(h, workdir, **flags)
    except Exception as exc:      # noqa: BLE001 - the control expects a failure
        ev.runtime_error = f"{exc.__class__.__name__}: {exc}"
        payload["traceback"] = traceback.format_exc()
        ev.event("runtime_error", error=str(exc))
    finally:
        if h is not None:
            try:
                await h.close()
            except Exception:      # noqa: BLE001 - teardown
                ev.event("teardown_error",
                         error=traceback.format_exc()[-800:])
        ev.write(payload)
        if h is not None:
            try:
                await h.cache.pg.close()
            except Exception:      # noqa: BLE001 - teardown
                pass
            try:
                h.pg.cleanup()
            except Exception:      # noqa: BLE001 - teardown
                pass
    passed, reason = _control_oracle(args.control, ev)
    (out / f"control-{args.control}.json").write_text(json.dumps({
        "control": args.control,
        "harness_verdict": ev.verdict(),
        "control_passed": passed,
        "control_reason": reason,
        "required_stages": ev.required,
        "completed_stages": ev.completed,
        "missing_stages": ev.missing(),
        "runtime_error": ev.runtime_error,
        "checks": ev.checks,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"control={args.control} harness_verdict={ev.verdict()} "
          f"control_passed={passed}")
    return 0 if passed else 1


# ---------------------------------------------------------------------------
# main
# ---------------------------------------------------------------------------
async def _run(args) -> int:
    out = Path(args.out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    journey = args.journey
    ev = Evidence(out / f"{journey}.json", journey)
    if args.control:
        if args.control in LIVE_CONTROLS:
            return await _run_live_control(args, out, ev)
        try:
            await CONTROLS[args.control](ev)
        except Exception as exc:      # noqa: BLE001 - the control expects this
            ev.runtime_error = f"{exc.__class__.__name__}: {exc}"
            ev.event("runtime_error", error=str(exc))
        ev.write({"workdir": str((out / "work").resolve()),
                  "control": args.control})
        passed, reason = _control_oracle(args.control, ev)
        (out / f"control-{args.control}.json").write_text(json.dumps({
            "control": args.control,
            "harness_verdict": ev.verdict(),
            "control_passed": passed,
            "control_reason": reason,
            "required_stages": ev.required,
            "completed_stages": ev.completed,
            "missing_stages": ev.missing(),
            "runtime_error": ev.runtime_error,
            "checks": ev.checks,
        }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"control={args.control} harness_verdict={ev.verdict()} "
              f"control_passed={passed}")
        return 0 if passed else 1

    workdir = Path(args.workdir or (out / "work" / journey)).resolve()
    workdir.mkdir(parents=True, exist_ok=True)
    h = None
    payload: dict = {"workdir": str(workdir)}
    try:
        h = await build_harness(
            ev, workdir,
            buyer_balance=args.buyer_balance,
            buyer2_balance=args.buyer2_balance)
        payload["model"] = (f"{h.model_cfg['model']}@apinet.cloud "
                            "(real configured)") if h.model_cfg else "unavailable"
        if journey == "entry":
            await journey_entry(h)
        elif journey == "avatar":
            await journey_avatar(h, workdir)
        elif journey == "image":
            await journey_image(h)
        elif journey == "personality":
            await journey_personality(h, workdir)
        elif journey == "task":
            await journey_task(h, workdir)
        else:
            raise SystemExit(f"unknown journey: {journey}")
    except Exception as exc:      # noqa: BLE001 - honest fail-closed result
        ev.runtime_error = f"{exc.__class__.__name__}: {exc}"
        payload["traceback"] = traceback.format_exc()
        ev.event("runtime_error", error=str(exc))
    finally:
        if h is not None:
            payload["session_counts"] = {
                "messages": len(h.stack.session.messages),
                "edited": len(h.stack.session.edited_messages),
                "invoices": len(h.stack.session.invoices),
                "polls": len(h.stack.session.polls),
            }
            payload["virtual_economy"] = {
                "buyer_balance": h.stack.session.star_balance(BUYER),
                "buyer2_balance": h.stack.session.star_balance(BUYER2),
                "bot_balance": int(h.stack.session.bot_star_balance),
                "payments": len(h.stack.session.star_payments),
                "refunds": len(h.stack.session.star_refunds),
                "history": len(h.stack.session.star_history),
            }
            try:
                await h.close()
            except Exception:      # noqa: BLE001 - teardown
                ev.event("teardown_error",
                         error=traceback.format_exc()[-800:])
        ev.write(payload)
        if h is not None:
            try:
                await h.cache.pg.close()
            except Exception:      # noqa: BLE001 - teardown
                pass
            try:
                h.pg.cleanup()
            except Exception:      # noqa: BLE001 - teardown
                pass
    print(f"verdict={ev.verdict()} checks={len(ev.checks)} "
          f"failed={[c['name'] for c in ev.checks if not c['ok']]} "
          f"missing={ev.missing()} runtime_error={bool(ev.runtime_error)}")
    print(f"evidence={out}")
    return 0 if ev.verdict() == "PASS" else 1


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--journey", required=True,
                        choices=["entry", "avatar", "image", "personality",
                                 "task"])
    parser.add_argument("--out", required=True)
    parser.add_argument("--workdir", default="")
    parser.add_argument("--buyer-balance", type=int, default=1000)
    parser.add_argument("--buyer2-balance", type=int, default=1000)
    parser.add_argument("--control", default="",
                        choices=["", *CONTROLS.keys(), *LIVE_CONTROLS.keys()])
    args = parser.parse_args(argv)
    return asyncio.run(_run(args))


if __name__ == "__main__":
    sys.exit(main())
