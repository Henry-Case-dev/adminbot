#!/usr/bin/env python3
"""Extra natural-language real-model populated-simulator scenarios for LP.

Complements the prepared acceptance runners with fresh real-configured-LLM
user paths on the current candidate:

* personality_vote: /shop -> Личность -> Через голосование -> natural
  description -> content confirm -> tariff -> owner-free order -> real native
  poll -> ballots -> approval -> BotPersonaPort -> Writer <Persona> block ->
  expiry restores baseline;
* avatar: natural request starts avatar checkout -> no order before an image
  -> real photo message -> preview/confirm -> real avatar effect applies the
  source bytes to the profile boundary -> controlled-clock lifecycle sweep
  restores the baseline;
* image generation: real pack purchase (virtual Stars boundary) -> durable
  credit lot -> two natural chat requests -> only the EXTERNAL image provider
  is simulated per AGENTS §5.1 (image_provider_sim) -> durable artifact and
  exactly one photo delivery each -> paid credits consumed only after delivery;
* auction/active/cancel: two member buyers natural personality purchases with
  virtual Stars -> first applied -> second sees the outbid price, pays it,
  replaces the first effect -> previous buyer refunded through the real
  refund outbox/Telegram refund boundary; active view shows canonical deadline
  and natural cancel stops the live effect and restores the base core;
* commercial pricing: owner-free vs member tariff/checkout price, disabled
  product hidden, global/chat inheritance shown from the server catalog;
* moderation deferred exit-return: natural mute request on a present target,
  target leaves during the open vote, approved vote defers enforcement until
  the target returns through the real membership join handler, then the
  original authorized finite term is applied; unrelated/no target state is
  never fabricated.

Only external boundaries are simulated: Telegram transport/membership/polls
(VirtualTelegramSession), Stars balance/refund API, the external image
provider (services.image_provider_sim trusted context), the avatar profile API
port, and the database location (temporary SQLite).  Product Dispatcher,
handlers, Direct L1/Writer, ToolRouter, ShopPaymentService/orders/ledger,
persona/avatar/image/moderation effects, vote lifecycle, auction/claims and
refund outbox are real product code; the language model is the real configured
product LLM loaded read-only in the isolated VPS process.  Secrets are never
printed or written.
"""
from __future__ import annotations

import argparse
import asyncio
import copy
import hashlib
import json
import os
import shutil
import struct
import sys
import tempfile
import time
import traceback
import zlib
from collections.abc import Mapping
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="")
    parser.add_argument("--cases", default="all")
    parser.add_argument("--env-file",
                        default=os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", ""))
    parser.add_argument("--work-root", default="")
    parser.add_argument("--run-root", default="")
    parser.add_argument("--commit", default="")
    parser.add_argument("--base-commit", default="")
    parser.add_argument("--tree", default="")
    return parser.parse_args()


ARGS = _parse_args()
if ARGS.env_file:
    try:
        from dotenv import load_dotenv
        load_dotenv(ARGS.env_file, override=False)
    except Exception:
        pass

if ARGS.work_root:
    _WORK_ROOT = Path(ARGS.work_root).expanduser().resolve()
    _WORK_ROOT.mkdir(parents=True, exist_ok=True)
    _OWNS_WORK = False
else:
    _WORK_ROOT = Path(tempfile.mkdtemp(prefix="lp-sem-extra-"))
    _OWNS_WORK = True
_RUN_ROOT = (Path(ARGS.run_root).expanduser().resolve()
             if ARGS.run_root else _WORK_ROOT / "runs")
_RUN_ROOT.mkdir(parents=True, exist_ok=True)

os.environ["DB_PATH"] = str(_WORK_ROOT / "local_database.db")
os.environ["IMAGE_ARTIFACT_DIR"] = str(_WORK_ROOT / "artifacts")
Path(os.environ["IMAGE_ARTIFACT_DIR"]).mkdir(parents=True, exist_ok=True)
os.environ["TELEGRAM_LOCAL"] = "0"
os.environ.pop("SUMMARY_EMERGENCY_DISABLE", None)

from aiogram import Bot  # noqa: E402
from aiogram.types import (  # noqa: E402
    CallbackQuery, Chat, ChatMemberLeft, ChatMemberMember,
    ChatMemberUpdated, Message, PhotoSize, SuccessfulPayment, Update, User,
)

from config.settings import settings  # noqa: E402
import config.settings as _settings_module  # noqa: E402
from handlers import direct_chat as _direct_chat  # noqa: E402
from handlers import shop as _shop_handler  # noqa: E402
from handlers import shop_avatar as _shop_avatar_handler  # noqa: E402
from handlers import shop_panel as panel_handler  # noqa: E402
from handlers import shop_votes as _votes_handler  # noqa: E402
from services import addressee_resolution  # noqa: E402
from services import bot_persona as bp  # noqa: E402
from services import chat_params  # noqa: E402
from services import free_tasks  # noqa: E402
from services import shop_task_plan as stp  # noqa: E402
from services import tool_schemas  # noqa: E402
from services import hot_config as hot  # noqa: E402
from services import image_credits, image_generation  # noqa: E402
from services import image_provider_sim as image_sim  # noqa: E402
from services import managed_directives as md  # noqa: E402
from services import prompt_composer  # noqa: E402
from services import shop_votes as votes  # noqa: E402
from services import worker_budget  # noqa: E402
from services import shop_vote_lifecycle as lifecycle_module  # noqa: E402
from services.config_cache import normalize_value  # noqa: E402
from services.direct_chat_service import (  # noqa: E402
    DirectChatService, DirectChatThrottle,
)
from services.llm_client import LLMClient  # noqa: E402
from services.shop_avatar import (  # noqa: E402
    AvatarAssetStore, AvatarProfileError, ProfilePhoto, SQLiteAvatarStore,
)
from services.shop_avatar_effect import (  # noqa: E402
    AvatarLifecycle, AvatarPurchaseService, build_avatar_effect_handler,
)
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_image_effect import build_image_generation_handler  # noqa: E402
from services.shop_moderation_effect import (  # noqa: E402
    build_moderation_effect, set_default_effect as set_moderation_effect,
)
from services.shop_orders import OrderStatus  # noqa: E402
from services.shop_panel_store import SQLitePanelDraftStore  # noqa: E402
from services.shop_personality_effect import (  # noqa: E402
    PersonalityEffect, set_default_effect as set_personality_effect,
)
from services.shop_store import TelegramRefundAPI, reconcile_refunds_async  # noqa: E402
from services.shop_task_effect import (  # noqa: E402
    TaskEffect, set_default_effect as set_task_effect,
)
from services.shop_vote_effects import (  # noqa: E402
    build_moderation_handler, build_personality_vote_handler,
)
from services.shop_vote_lifecycle import BotPersonaPort  # noqa: E402
from services.summary_aliases import AliasResolver  # noqa: E402
from services.tool_router import ToolContext, ToolDeps, ToolRouter  # noqa: E402
from tests.support import virtual_telegram_sim as vts  # noqa: E402
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    BOT_USERNAME, EmptyMemorySeam, ProductLLMUnavailable,
    build_product_llm, has_product_llm, load_product_config_cache,
    model_identity, seed_identity_directory,
)
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from scripts.run_shop_personality_group_semantic import (  # noqa: E402
    Driver, MemoryOverrides, OwnerFreeAccess, RecordingLLM, _card_text,
    _check, _git_head, _start_shop_personality, _summarize_calls,
    _system_text, _values, _wait_worker,
)
from tests.test_bot_persona import _FakeDB, _FakePool  # noqa: E402

CHAT = int(vts.DEFAULT_CHAT)
OWNER = 9001
ADMIN_CHAT = 9002
BUYER = 7001
BUYER2 = 7002
TARGET = 5005
VOTER1, VOTER2, VOTER3 = 11, 12, 13
BOT = 30000

PARTICIPANTS = (
    vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                           username="owner"),
    vts.VirtualParticipant(ADMIN_CHAT, "administrator",
                           first_name="Администратор",
                           username="chat_admin"),
    vts.VirtualParticipant(BUYER, "member", first_name="Ирина",
                           username="irina_test"),
    vts.VirtualParticipant(BUYER2, "member", first_name="Олег",
                           username="oleg_test"),
    vts.VirtualParticipant(TARGET, "member", first_name="Алексей",
                           last_name="Петров", username="alex_petrov"),
    vts.VirtualParticipant(VOTER1, "member", first_name="Голос Первый",
                           username="voter1"),
    vts.VirtualParticipant(VOTER2, "member", first_name="Голос Второй",
                           username="voter2"),
    vts.VirtualParticipant(VOTER3, "member", first_name="Голос Третий",
                           username="voter3"),
    vts.VirtualParticipant(BOT, "bot", first_name="Adminbot",
                           username=BOT_USERNAME),
)

BASELINE_PNG = b"\x89PNG\r\n\x1a\n" + b"LP-AVATAR-BASELINE-SIMULATED" * 8


def _make_png(width: int = 64, height: int = 64, color=(20, 90, 160)) -> bytes:
    raw = bytearray()
    for _y in range(height):
        raw.append(0)
        for _x in range(width):
            raw.extend(color)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data +
                struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) +
            _chunk(b"IDAT", zlib.compress(bytes(raw), 6)) +
            _chunk(b"IEND", b""))


SOURCE_PNG = _make_png(96, 96, (210, 60, 40))


_SOURCE_SNAPSHOT: Any = None


class SimpleConfigCache:
    """Read-only isolated hot-config cache (no production PG writes).

    Starts from the product's read-only effective settings snapshot (so real
    model/provider routing keys stay intact), then applies only the scenario's
    explicit isolated overrides.  No method here writes PostgreSQL.
    """

    def __init__(self, values: Mapping[str, Any] | None = None) -> None:
        now = datetime.now(timezone.utc).isoformat()
        source = _SOURCE_SNAPSHOT
        self._settings = copy.deepcopy(
            getattr(source, "_settings", {}) if source is not None else {})
        self._settings_updated_at = copy.deepcopy(
            getattr(source, "_settings_updated_at", {})
            if source is not None else {})
        self._roles = copy.deepcopy(
            getattr(source, "_roles", {}) if source is not None else {})
        self._permissions = dict(
            getattr(source, "_permissions", {}) if source is not None else {})
        self._admins = dict(
            getattr(source, "_admins", {}) if source is not None else {})
        self._admins_full = copy.deepcopy(
            getattr(source, "_admins_full", {})
            if source is not None else {})
        # Synthetic owner identity for the isolated chat (same role canon as
        # production global admin; never the production owner id).
        from services.permissions import Permissions
        self._roles.setdefault("global_admin", {
            "permissions": {"wildcard": True}, "is_custom": False,
            "role_type": "global_admin"})
        self._roles.setdefault("user", {
            "permissions": {}, "is_custom": False, "role_type": "user"})
        self._permissions.setdefault(
            "global_admin", Permissions.from_dict({"wildcard": True}))
        self._permissions.setdefault(
            "user", Permissions.from_dict({}))
        self._admins[OWNER] = "global_admin"
        self._admins_full[OWNER] = {
            "telegram_id": OWNER, "role_name": "global_admin",
            "added_by": None, "created_at": now}
        # Never carry production owner chat aliases into the isolated chat.
        self._settings.pop("limits.summary_aliases", None)
        self._settings.update({
            "flags.budgets_enabled": False,
            "flags.persona_enabled": True,
            "flags.image_generation_module_enabled": True,
            "flags.download_enabled": True,
            "flags.summary_enabled": True,
            "shop.votes.poll_seconds": 600,
            "shop.votes.quorum": 0,
            "shop.votes.session_ttl_seconds": 3600,
            "models.image_base_url": "https://sim.invalid/v1",
            "models.image_model": "sim-model",
            # Non-secret dummy value required by the capability gate; the
            # external provider call is served by image_provider_sim below.
            "keys.image_api_key": "sim-test-key",
            "models.image_get_mode": False,
            "limits.image_free_per_user_per_chat_daily": 1,
            "billing.image_paid_pack_size": 3,
        })
        if isinstance(values, Mapping):
            self._settings.update(dict(values))
        self._loaded_at = now
        self._initialized = True
        self._pg_available = True
        self.pg = None

    @property
    def pg_available(self) -> bool:
        return bool(self._pg_available)

    @property
    def is_initialized(self) -> bool:
        return bool(self._initialized)

    @property
    def loaded_at(self) -> str | None:
        return self._loaded_at

    def get(self, key: str, default: Any = None) -> Any:
        return self._settings.get(key, default)

    def get_all(self) -> dict:
        return dict(self._settings)

    def get_role(self, telegram_id: int) -> str | None:
        return self._admins.get(int(telegram_id))

    def get_permissions(self, role_name: str):
        return self._permissions.get(role_name)

    def get_permissions_by_telegram_id(self, telegram_id: int):
        role = self._admins.get(int(telegram_id))
        return self._permissions.get(role) if role else None

    def roles(self) -> dict:
        return dict(self._roles)

    def admins(self) -> dict:
        return dict(self._admins)

    def admins_full(self) -> list[dict]:
        return sorted(self._admins_full.values(),
                      key=lambda item: item.get("telegram_id", 0))

    def get_updated_at(self, key: str) -> str | None:
        return self._settings_updated_at.get(key)

    async def set(self, key: str, value: Any, category: str = "") -> None:
        self._settings[key] = normalize_value(key, value)

    async def set_many(self, items, **kwargs) -> None:
        for key, value, _category in items:
            await self.set(key, value, _category)

    async def init(self) -> None:
        return None

    async def reload(self) -> None:
        return None


class SimAvatarProfile:
    """External Telegram profile-photo boundary with independent state."""

    def __init__(self, baseline: bytes = BASELINE_PNG) -> None:
        self.content = bytes(baseline)
        self.unique = "baseline-unique"
        self.set_calls: list[dict[str, Any]] = []

    async def current_photo(self, *, with_bytes: bool = True) -> ProfilePhoto | None:
        if self.unique is None:
            return None
        return ProfilePhoto(
            file_unique_id=self.unique, file_id=f"fid:{self.unique}",
            content=self.content if with_bytes else b"",
            mime="image/png")

    async def set_photo(self, content: bytes, mime: str) -> bool:
        blob = bytes(content)
        self.set_calls.append({
            "bytes": len(blob),
            "sha256": hashlib.sha256(blob).hexdigest(),
            "mime": str(mime or ""),
        })
        self.content = blob
        self.unique = "profile-" + hashlib.sha256(blob).hexdigest()[:12]
        return True

    async def remove_photo(self) -> bool:
        self.unique = None
        self.content = b""
        return True


class RecordingRouter(ToolRouter):
    def __init__(self, deps: ToolDeps, recorder: RecordingLLM) -> None:
        super().__init__(deps)
        self.recorder = recorder
        self.calls: list[dict[str, Any]] = []

    async def dispatch(self, name: str, arguments: dict, ctx) -> str:
        started = time.monotonic()
        result = await super().dispatch(name, arguments, ctx)
        text = result if isinstance(result, str) else str(result)
        try:
            parsed = json.loads(text)
        except Exception:
            parsed = None
        entry = {
            "tool": str(name), "arguments": arguments,
            "duration_ms": int((time.monotonic() - started) * 1000),
            "result_chars": len(text), "result": text[:4000],
            "parsed": parsed if isinstance(parsed, dict) else None,
        }
        self.calls.append(entry)
        return result


class ExtraDriver(Driver):
    """Driver that records participant/button actions in the viewer run log."""

    def __init__(self, stack, chat_id: int, events: list[dict[str, Any]], *,
                 run_log: Any = None) -> None:
        super().__init__(stack, chat_id, events)
        self.run_log = run_log

    async def send_text(self, user_id: int, text: str, **kwargs) -> Message:
        message = await super().send_text(user_id, text, **kwargs)
        if self.run_log is not None:
            self.run_log.event(
                "user_message", source="virtual_participant",
                user_id=int(user_id), message_id=int(message.message_id),
                text=str(text))
        return message

    async def click(self, user_id: int, data: str, *, card_id: int,
                    message_thread_id: int | None = None) -> None:
        before_answers = len(self.stack.session.callback_answers)
        await super().click(user_id, data, card_id=card_id,
                            message_thread_id=message_thread_id)
        new_answers = self.stack.session.callback_answers[before_answers:]
        if new_answers:
            self.events.append({
                "kind": "callback_answers", "user_id": int(user_id),
                "data": str(data), "answers": list(new_answers),
            })
        if self.run_log is not None:
            self.run_log.event(
                "button_pressed", source="virtual_participant",
                user_id=int(user_id), message_id=int(card_id),
                data=str(data))

    async def send_photo(self, user_id: int, file_id: str, *,
                         caption: str = "") -> Message:
        mid = self.next_incoming_id + 1
        self.next_incoming_id = mid
        message = Message(
            message_id=mid, date=self._now(), chat=self._chat(),
            from_user=self._user(user_id),
            photo=[PhotoSize(
                file_id=file_id, file_unique_id=f"uniq-{file_id}",
                width=96, height=96)],
            caption=caption or None)
        self.events.append({
            "kind": "participant_photo", "user_id": int(user_id),
            "message_id": int(mid), "file_id": file_id,
            "caption": caption,
        })
        if self.run_log is not None:
            self.run_log.event(
                "user_message", source="virtual_participant",
                user_id=int(user_id), message_id=int(mid),
                text=caption or "[photo]",
                photo={"file_id": file_id})
        await self.stack.feed(message=message)
        return message


class Runtime:
    def __init__(self, *, stack, driver, recording, panel_store, overrides,
                 events, run_log, profile=None, avatar_store=None,
                 avatar_lifecycle=None, router=None) -> None:
        self.stack = stack
        self.driver = driver
        self.recording = recording
        self.panel_store = panel_store
        self.overrides = overrides
        self.events = events
        self.run_log = run_log
        self.profile = profile
        self.avatar_store = avatar_store
        self.avatar_lifecycle = avatar_lifecycle
        self.router = router

    def now(self) -> datetime:
        return datetime.fromtimestamp(int(self.stack.clock["now"]),
                                      tz=timezone.utc)

    def panel(self, user_id: int) -> Any:
        return panel_handler._sessions.get(int(self.stack.session.chat_id),
                                           int(user_id))

    def card_text(self) -> str:
        return _card_text(self.driver.latest_card())

    def all_cards_text(self) -> str:
        return "\n".join(_card_text(card) for card in self.driver.cards())


def _base_values(duration: int = 3600) -> dict[str, Any]:
    values = _values(duration)
    # Keep personality_vote and all other products explicitly enabled.
    for product in ProductKey:
        values.setdefault(f"shop.products.{product.value}.enabled", True)
    values["shop.products.personality_vote.enabled"] = True
    values["shop.products.avatar.enabled"] = True
    values["shop.products.image_generation.enabled"] = True
    values["shop.products.personality_vote.pricing_mode"] = "fixed"
    values["shop.products.personality_vote.price_xtr"] = 150
    values["shop.products.image_generation.pack_size"] = 3
    values["billing.image_paid_pack_size"] = 3
    return values


def _catalog(chat_id: int, values: Mapping[str, Any] | None = None,
             overrides: Mapping[str, Any] | None = None):
    merged = _base_values()
    if values:
        merged.update(dict(values))
    return test_catalog(merged, chat_id=int(chat_id),
                        overrides=overrides,
                        migration_state="applied")


async def _reset_globals() -> None:
    try:
        _direct_chat.setup_direct_chat(None, None, None)
    except Exception:
        pass
    try:
        panel_handler.reset_shop_panel_state()
    except Exception:
        pass
    try:
        from services import shop_panel as panel_module
        panel_handler._sessions = panel_module.SessionStore()
    except Exception:
        pass
    try:
        _shop_avatar_handler.setup_avatar_shop(None)
    except Exception:
        pass
    try:
        _shop_handler.setup_shop(None)
    except Exception:
        pass
    try:
        _votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    except Exception:
        pass
    try:
        free_tasks.reset()
    except Exception:
        pass
    try:
        set_personality_effect(None)
    except Exception:
        pass
    try:
        set_moderation_effect(None)
    except Exception:
        pass


async def build_runtime(
        case_name: str, *, llm: Any, mutter: dict[str, Any] | None = None,
        config_values: Mapping[str, Any] | None = None,
        catalog_values: Mapping[str, Any] | None = None,
        catalog_overrides: Mapping[str, Any] | None = None,
        participants: tuple[vts.VirtualParticipant, ...] = PARTICIPANTS,
        members: Mapping[int, str] | None = None,
        persona_port: Any | None = None,
        enable_tools: bool = False,
        enable_avatar: bool = True,
        enable_image: bool = True,
        enable_auction: bool = False,
        enable_moderation_intake: bool = False,
        enable_tasks: bool = False,
        run_log: Any | None = None) -> Runtime:
    case_dir = _WORK_ROOT / "cases" / case_name
    if case_dir.exists():
        shutil.rmtree(case_dir, ignore_errors=True)
    case_dir.mkdir(parents=True, exist_ok=True)
    os.environ["IMAGE_ARTIFACT_DIR"] = str(case_dir / "artifacts")
    Path(os.environ["IMAGE_ARTIFACT_DIR"]).mkdir(parents=True, exist_ok=True)

    cache = SimpleConfigCache(config_values)
    hot.set_config_cache(cache)
    # Isolated chat_params cache: no production PG reads/writes.
    chat_params.set_chat_params_cache(chat_params.ChatParamsCache(None))
    try:
        from services import capability_registry as _caps
        _caps.reset_cache()
    except Exception:
        pass

    now = datetime.now(timezone.utc).replace(microsecond=0)
    panel_handler.reset_shop_panel_state()
    stack = await vts.build_stack(
        case_dir, price=0, member_count=len(participants),
        members=dict(members) if members is not None else {
            p.user_id: p.status for p in participants if not p.is_bot},
        participants=participants, owner_id=OWNER,
        catalog=_catalog(CHAT, catalog_values, catalog_overrides),
        access_port=OwnerFreeAccess(OWNER), now=now, strict=False,
        persona=persona_port)
    await seed_identity_directory(stack, participants, chat_id=CHAT)
    if run_log is not None:
        run_log.attach_session(stack.session)
        stack.run_log = run_log

    # ── real product effect wiring ───────────────────────────────────────
    overrides = MemoryOverrides()

    async def _chat_override(cid, key):
        from services import shop_personality_session as personality_session
        if key == personality_session.PERSONALITY_OVERRIDE_KEY:
            return await overrides.get(int(cid))
        return None

    prompt_composer._chat_override = _chat_override
    personality_effect = PersonalityEffect(
        db=stack.db, overrides=overrides, now_fn=lambda: stack.now)
    personality_effect.order_lookup = stack.orders.store.get
    stack.effects.register(ProductKey.PERSONALITY, personality_effect.handler)
    set_personality_effect(personality_effect)

    # Moderation effect uses the real lifecycle + model for its intent lane.
    recording = RecordingLLM(llm)
    stack.effects.register(
        ProductKey.MODERATION,
        build_moderation_handler(
            bot=stack.bot, store=stack.vote_store,
            lifecycle=stack.lifecycle, llm=recording,
            on_published=stack.worker.notify_outcome))
    set_moderation_effect(build_moderation_effect(lifecycle=stack.lifecycle))

    from services.shop_moderation_intake import ShopModerationIntake
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=recording,
        db=stack.db, now_fn=lambda: int(stack.clock["now"]))
    _votes_handler.setup_shop_votes(
        intake=intake, lifecycle=stack.lifecycle)

    if enable_auction:
        from services.shop_context import ClaimContextPort, ShopContextProvider
        provider = stack.service.context_provider
        clock_now = lambda: datetime.fromtimestamp(
            int(stack.clock["now"]), tz=timezone.utc)
        claim_port = ClaimContextPort(
            stack.shop_store,
            legacy=getattr(provider, "_slots", None),
            allow_replacement=True, catalog=stack.catalog,
            now_fn=clock_now)
        new_provider = ShopContextProvider(
            catalog=stack.catalog,
            access_port=provider._access,
            slot_port=claim_port,
            vote_port=provider._votes,
            effects=provider._effects,
            module_gate=getattr(provider, "_module_gate", None),
            claim_port=claim_port,
            moderation_state_port=getattr(
                provider, "_moderation_state_port", None),
            now_fn=provider._now_fn)
        stack.service.context_provider = new_provider
        stack.context_provider = new_provider

    if enable_image:
        stack.effects.register(
            ProductKey.IMAGE_GENERATION,
            build_image_generation_handler(bot=stack.bot, db=stack.db))
        image_generation.set_entitlement_db(stack.db)
        stack.service._image_credits_db = stack.db

    profile = None
    avatar_store = None
    avatar_lifecycle = None
    if enable_avatar:
        profile = SimAvatarProfile(BASELINE_PNG)
        avatar_store = SQLiteAvatarStore(stack.path)
        avatar_store.ensure_schema()
        assets = AvatarAssetStore(directory=case_dir / "avatar-assets")
        stack.effects.register(
            ProductKey.AVATAR,
            build_avatar_effect_handler(
                store=avatar_store, assets=assets, profile=profile,
                db=stack.db, bot=stack.bot,
                now_fn=lambda: datetime.fromtimestamp(
                    int(stack.clock["now"]), tz=timezone.utc)))
        avatar_lifecycle = AvatarLifecycle(
            store=avatar_store, assets=assets, profile=profile,
            db=stack.db, orders=stack.orders,
            now_fn=lambda: datetime.fromtimestamp(
                int(stack.clock["now"]), tz=timezone.utc))
        avatar_service = AvatarPurchaseService(
            shop=stack.service, store=avatar_store, assets=assets,
            profile=profile, db=stack.db,
            now_fn=lambda: datetime.fromtimestamp(
                int(stack.clock["now"]), tz=timezone.utc))
        stack.service.set_checkout_preflight(avatar_service.preflight_order)
        stack.service.set_checkout_abort(avatar_service.abandon_checkout)
        stack.service.set_checkout_target_validator(
            avatar_service.validate_target)
        _shop_avatar_handler.setup_avatar_shop(avatar_service)
        stack.avatar_store = avatar_store
        stack.avatar_assets = assets
        stack.avatar_profile = profile
        stack.avatar_lifecycle = avatar_lifecycle

    panel_store = SQLitePanelDraftStore(
        str(case_dir / "panel-drafts.sqlite"),
        now_fn=lambda: datetime.fromtimestamp(
            int(stack.clock["now"]), tz=timezone.utc))
    panel_handler.setup_shop_panel(stack.service, store=panel_store)
    _shop_handler.setup_shop(stack.service, llm=None)

    router = None
    if enable_tools:
        deps = ToolDeps(
            search=None, memory=EmptyMemorySeam(), aliases=AliasResolver("{}"),
            db=stack.db, downloader=None, download_cooldown=None,
            llm=recording, extractor=None)
        router = RecordingRouter(deps, recording)

    direct = DirectChatService(
        EmptyMemorySeam(), stack.db, recording, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(100, 0.0), tool_router=router,
        pending_session=panel_handler.try_pending_session,
        service_request=_panel_handler_executor())
    _direct_chat.setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)

    if enable_tasks:
        async def _tools(chat_id):
            return await tool_schemas.active_tools_for_chat(chat_id)

        async def _roster(chat_id):
            return await addressee_resolution.build_roster(
                chat_id=int(chat_id), db=stack.db, bot=stack.bot)

        compiler = stp.build_llm_compiler(
            recording, tools_provider=_tools, roster_provider=_roster)
        stack.service.set_task_planner(compiler)
        task_eff = TaskEffect(
            db=stack.db, compiler=compiler,
            order_reader=stack.orders.store.get, now_fn=lambda: stack.now)
        stack.effects.register(
            ProductKey.TASK, task_eff.handler, timeout_seconds=240,
            cancel=task_eff.cancel)
        set_task_effect(task_eff)
        stack._extra_task_effect = task_eff

    events: list[dict[str, Any]] = []
    driver = ExtraDriver(stack, int(stack.session.chat_id), events,
                         run_log=run_log)
    return Runtime(stack=stack, driver=driver, recording=recording,
                   panel_store=panel_store, overrides=overrides,
                   events=events, run_log=run_log, profile=profile,
                   avatar_store=avatar_store,
                   avatar_lifecycle=avatar_lifecycle, router=router)


def _panel_handler_executor():
    # Imported lazily so the module can be described before handlers load.
    from handlers.shop_service_cancel import execute_service_request
    return execute_service_request


async def close_runtime(rt: Runtime) -> None:
    try:
        if rt.avatar_store is not None:
            rt.avatar_store.close()
    except Exception:
        pass
    try:
        if rt.run_log is not None:
            try:
                rt.run_log.finish(
                    "PASS" if getattr(rt, "report", {}).get("verdict") == "PASS"
                    else getattr(rt, "report", {}).get("verdict", "FAIL"),
                    virtual_state=rt.stack.session.export_state(),
                    notes=str(getattr(rt, "report", {}).get("fail") or ""))
            except Exception:
                pass
    finally:
        pass
    try:
        await rt.stack.close()
    except Exception:
        pass
    await _reset_globals()
    hot.set_config_cache(None)
    try:
        image_generation.set_entitlement_db(None)
    except Exception:
        pass
    try:
        bp.reset_persona_pool()
    except Exception:
        pass
    try:
        chat_params.set_chat_params_cache(None)
    except Exception:
        pass


def _finish_report(rt: Runtime, report: dict[str, Any]) -> None:
    checks = report.get("checks") or []
    passed = bool(checks) and all(c.get("ok") for c in checks)
    report["verdict"] = "PASS" if passed else "FAIL"
    report["failed_checks"] = [c for c in checks if not c.get("ok")]
    report["llm_calls"] = _summarize_calls(rt.recording.calls)
    if rt.router is not None:
        report["tool_calls"] = [
            {"tool": c.get("tool"), "arguments": c.get("arguments"),
             "parsed": c.get("parsed"),
             "result_preview": str(c.get("result") or "")[:1500]}
            for c in rt.router.calls]
    rt.report = report
    if rt.run_log is not None:
        for check in checks:
            rt.run_log.check(
                f"{report.get('case')}:{check.get('name')}",
                expected=check.get("expected"), actual=check.get("actual"),
                ok=bool(check.get("ok")))
        rt.run_log.finish(
            report["verdict"],
            virtual_state=rt.stack.session.export_state(),
            notes=str(report.get("fail") or ""))


def _panel_buttons(card: dict[str, Any]) -> list[tuple[str, str]]:
    return Driver.buttons(card)


def _find_button(driver: Driver, prefix: str):
    return driver.find_button(prefix)


async def _click_button(driver: ExtraDriver, user_id: int,
                        prefix: str) -> bool:
    found = driver.find_button(prefix)
    if found is None:
        return False
    await driver.click(user_id, found[1], card_id=found[0])
    return True


async def _simulate_payment(rt: Runtime, buyer: int, invoice: Mapping[str, Any],
                            *, charge_id: str) -> None:
    payment = SuccessfulPayment(
        currency="XTR", total_amount=int(invoice.get("amount") or 0),
        invoice_payload=str(invoice.get("payload") or ""),
        telegram_payment_charge_id=str(charge_id),
        provider_payment_charge_id=str(charge_id),
        shipping_option_id=None)
    message = Message(
        message_id=rt.driver.next_incoming_id + 1,
        date=rt.driver._now(),
        chat=Chat(id=CHAT, type="supergroup"),
        from_user=User(id=int(buyer), is_bot=False, first_name="Buyer"),
        successful_payment=payment)
    await _shop_handler.shop_successful_payment(message)


async def _purchase_current_preview(rt: Runtime, buyer: int, *,
                                    expect_price: int | None = None,
                                    charge_id: str) -> dict[str, Any]:
    stack = rt.stack
    before_orders = len(stack.orders.store.list_by_user(buyer))
    before_invoices = len(stack.session.invoices)
    confirm = rt.driver.find_button("sp:c:")
    if confirm is None:
        return {"ok": False, "reason": "no_confirm_button",
                "cards": rt.driver.cards()[-2:]}
    await rt.driver.click(buyer, confirm[1], card_id=confirm[0])
    orders = stack.orders.store.list_by_user(buyer)
    invoices = stack.session.invoices[before_invoices:]
    result = {
        "ok": True, "orders": orders, "invoices": invoices,
        "new_orders": len(orders) - before_orders,
        "confirm_label": confirm[2],
    }
    if invoices:
        result["amount"] = int(invoices[-1].get("amount") or 0)
        if expect_price is not None:
            result["price_matches"] = result["amount"] == int(expect_price)
    return result


async def case_personality_vote_writer(llm: Any, run_log: Any) -> dict[str, Any]:
    report: dict[str, Any] = {"case": "personality_vote_writer", "checks": [],
                              "events": []}
    fake_db = _FakeDB()
    fake_db.personas[CHAT] = {
        "name": "Тестовый бот",
        "biography": "",
        "system_prompt_overrides": "исходная личность",
        "is_aware_ai": True,
        "updated_at": datetime(2026, 12, 1, 12, 0, tzinfo=timezone.utc),
    }
    pool = _FakePool(fake_db)
    bp.set_persona_pool(pool)
    orig_ensure = chat_params.ensure_scope_profile

    async def _noop_ensure(*_a, **_k):
        return False

    chat_params.ensure_scope_profile = _noop_ensure
    orig_policy = votes.vote_policy
    orig_lifecycle_policy = lifecycle_module.vote_policy
    policy = votes.VotePolicy(poll_seconds=600, quorum=0)

    def _policy(*_a, **_k):
        return policy

    votes.vote_policy = _policy
    lifecycle_module.vote_policy = _policy
    rt = None
    try:
        rt = await build_runtime(
            "personality_vote_writer", llm=llm,
            persona_port=BotPersonaPort(),
            config_values={"flags.persona_enabled": True},
            catalog_values={
                "shop.products.personality_vote.pricing_mode": "tiers",
                "shop.products.personality_vote.tiers": [{
                    "tier_id": "vote-hour", "name": "1 час",
                    "label": "1 час", "duration_seconds": 3600,
                    "price_xtr": 150, "order": 0,
                }],
            },
            run_log=run_log)
        stack = rt.stack
        description = (
            "Ты загадочный астроном: говори о звёздах и загадывай "
            "короткие загадки.")
        await rt.driver.send_text(OWNER, "/shop@adminbot")
        await _click_button(rt.driver, OWNER, "sp:per")
        choice = rt.driver.latest_card()
        report["events"].append({
            "kind": "choice_card", "text": _card_text(choice)[:800],
            "buttons": _panel_buttons(choice or {}),
        })
        _check(report["checks"], "personality_choice_offers_vote",
               expected=True,
               actual=any(data.startswith("sp:start:personality_vote:")
                          for _lbl, data in _panel_buttons(choice or {})))
        await _click_button(rt.driver, OWNER, "sp:start:personality_vote:")
        session = rt.panel(OWNER)
        _check(report["checks"], "vote_checkout_awaits_description",
               expected="awaiting_description",
               actual=str(getattr(session, "stage", "")))
        token = str(getattr(session, "token", ""))
        rt.recording.reset()
        await rt.driver.send_text(OWNER, description)
        fresh = rt.panel_store.by_token_any(token)
        _check(report["checks"], "natural_description_reaches_content_confirm",
               expected="awaiting_content_confirm",
               actual=str(getattr(fresh, "stage", "")))
        _check(report["checks"], "description_saved",
               expected=True,
               actual=bool(fresh is not None
                           and len(str(fresh.description).strip()) >= 8
                           and any(word in str(fresh.description).lower()
                                   for word in (
                                       "астроном", "звезд", "звёзд",
                                       "загадк", "космос"))))
        report["events"].append({
            "kind": "saved_description",
            "text": str(getattr(fresh, "description", "") or "")[:400],
        })
        _check(report["checks"], "no_writer_during_checkout_answer",
               expected=0,
               actual=sum(1 for c in rt.recording.calls
                          if c.get("step") == "l2_writer"))
        _check(report["checks"], "content_confirm_card_for_vote",
               expected=True,
               actual=bool(rt.driver.latest_text_containing(
                   "Предлагаем эту личность?")))
        await _click_button(rt.driver, OWNER, "sp:cc:")
        await _click_button(rt.driver, OWNER, "sp:nd:")
        preview_card = rt.driver.latest_card()
        report["events"].append({
            "kind": "preview_card", "text": _card_text(preview_card)[:1200],
            "buttons": _panel_buttons(preview_card or {}),
        })
        purchase = await _confirm_intake_card(rt, OWNER)
        _check(report["checks"], "owner_free_order_created",
               expected=1, actual=purchase.get("new_orders"))
        orders = stack.orders.store.list_by_user(OWNER)
        order = orders[-1] if orders else None
        _check(report["checks"], "no_invoice_for_owner_free",
               expected=0, actual=len(purchase.get("invoices") or []))
        if order is not None:
            await _wait_worker(stack)
            rows = stack.vote_store.list_for_order(order.order_id)
            _check(report["checks"], "native_poll_published",
                   expected=1, actual=len(rows))
            if rows:
                vote = rows[-1]
                poll = stack.session.poll_snapshot(vote.poll_id)
                report["events"].append({
                    "kind": "poll", "question": poll.get("question"),
                    "closes_at": poll.get("closes_at"),
                })
                _check(report["checks"],
                       "poll_question_is_personality_acceptance",
                       expected=True,
                       actual=bool("личност" in str(poll.get("question")
                                                    or "").lower()
                                   and "1" in str(poll.get("question")
                                                  or "")))
                for voter in (VOTER1, VOTER2, VOTER3):
                    await stack.cast(vote.vote_id, voter, votes.OPTION_YES)
                closes_at = int(poll.get("closes_at") or 0)
                current = int(stack.clock["now"])
                stack.advance(max(1, closes_at - current + 1)
                              if closes_at > current else 601)
                await stack.run_vote_worker()
                row = stack.vote_store.get(vote.vote_id)
                _check(report["checks"], "vote_executed",
                       expected=votes.VOTE_EXECUTED,
                       actual=getattr(row, "state", ""))
                _check(report["checks"], "order_delivered",
                       expected=OrderStatus.DELIVERED,
                       actual=stack.orders.store.get(order.order_id).status)
                persona = await bp.resolve_bot_persona(CHAT)
                report["events"].append({
                    "kind": "persona_after_vote",
                    "overrides": str(persona.overrides)[:500],
                })
                _check(report["checks"], "bot_persona_has_voted_character",
                       expected=True,
                       actual="астроном" in str(persona.overrides).lower())
                block = bp.build_persona_prompt_block(persona, enabled=True)
                _check(report["checks"], "writer_persona_block_has_character",
                       expected=True,
                       actual="Характер:" in block
                       and "астроном" in block.lower())

                # Real Writer turn: the model system payload carries the
                # voted persona block.
                rt.recording.reset()
                await rt.driver.send_text(BUYER, "Бот, ты кто такой?")
                writer_calls = [c for c in rt.recording.calls
                                if c.get("step") == "l2_writer"]
                _check(report["checks"], "writer_called_after_vote",
                       expected=True, actual=bool(writer_calls))
                writer_sys = "\n".join(
                    _system_text(c.get("messages") or [])
                    for c in writer_calls)
                _check(report["checks"],
                       "writer_system_includes_voted_persona",
                       expected=True,
                       actual="Характер:" in writer_sys
                       and "астроном" in writer_sys.lower())

                # Controlled expiry restores the original persona row.
                stack.advance(3601)
                await stack.run_vote_worker()
                expired_row = stack.vote_store.get(vote.vote_id)
                _check(report["checks"], "vote_expired_after_term",
                       expected=votes.VOTE_EXPIRED,
                       actual=getattr(expired_row, "state", ""))
                restored = await bp.resolve_bot_persona(CHAT)
                report["events"].append({
                    "kind": "persona_after_expiry",
                    "overrides": str(restored.overrides)[:500],
                })
                _check(report["checks"],
                       "baseline_persona_restored_after_expiry",
                       expected="исходная личность",
                       actual=str(restored.overrides))
        _finish_report(rt, report)
    except Exception as exc:
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-3000:]
        if rt is not None:
            _finish_report(rt, report)
        else:
            report["verdict"] = "ERROR"
    finally:
        votes.vote_policy = orig_policy
        lifecycle_module.vote_policy = orig_lifecycle_policy
        chat_params.ensure_scope_profile = orig_ensure
        if rt is not None:
            await close_runtime(rt)
    return report


async def case_avatar_purchase_restore(llm: Any, run_log: Any) -> dict[str, Any]:
    report: dict[str, Any] = {"case": "avatar_purchase_restore", "checks": [],
                              "events": []}
    rt = None
    try:
        rt = await build_runtime(
            "avatar_purchase_restore", llm=llm,
            catalog_values={
                "shop.products.avatar.pricing_mode": "tiers",
                "shop.products.avatar.tiers": [{
                    "tier_id": "avatar-hour", "name": "1 час",
                    "duration_seconds": 3600, "price_xtr": 80, "order": 0,
                }],
            }, run_log=run_log)
        stack = rt.stack
        # Natural request without an image: the bot must ask for the image and
        # must not create an order, invoice or profile change.
        await rt.driver.send_text(
            OWNER, "Бот, смени аватар на час, пожалуйста")
        session = rt.panel(OWNER)
        cards_text = rt.all_cards_text()
        report["events"].append({
            "kind": "after_natural_no_photo",
            "stage": str(getattr(session, "stage", "")),
            "card": _card_text(rt.driver.latest_card())[:1000],
        })
        _check(report["checks"], "natural_request_opens_image_wait",
               expected="awaiting_image",
               actual=str(getattr(session, "stage", "")))
        _check(report["checks"], "no_order_before_image",
               expected=0,
               actual=len(stack.orders.store.list_by_user(OWNER)))
        _check(report["checks"], "prompt_asks_for_image_human",
               expected=True,
               actual=("изображение" in cards_text.lower()
                       or "фото" in cards_text.lower()))
        _check(report["checks"], "avatar_profile_unchanged_before_purchase",
               expected="baseline-unique",
               actual=rt.profile.unique)

        # Another participant's message must not complete the owner's draft.
        foreign_id = "fid-avatar-foreign"
        stack.session.register_file(
            foreign_id, SOURCE_PNG, file_path="photos/foreign.png",
            mime="image/png")
        await rt.driver.send_photo(BUYER, foreign_id, caption="")
        session_owner = rt.panel(OWNER)
        session_foreign = rt.panel(BUYER)
        report["events"].append({
            "kind": "after_foreign_photo",
            "owner_stage": str(getattr(session_owner, "stage", "")),
            "foreign_stage": str(getattr(session_foreign, "stage", "")),
        })
        _check(report["checks"], "foreign_photo_does_not_take_owner_draft",
               expected="awaiting_image",
               actual=str(getattr(session_owner, "stage", "")))
        _check(report["checks"], "foreign_photo_creates_no_foreign_draft",
               expected=None, actual=session_foreign)

        # Valid photo completes the same open checkout (real file_id download).
        source_id = "fid-avatar-source"
        stack.session.register_file(
            source_id, SOURCE_PNG, file_path="photos/avatar.png",
            mime="image/png")
        await rt.driver.send_photo(OWNER, source_id, caption="")
        session = rt.panel(OWNER)
        preview_card = rt.driver.latest_card()
        report["events"].append({
            "kind": "avatar_preview",
            "stage": str(getattr(session, "stage", "")),
            "card": _card_text(preview_card)[:1200],
            "buttons": _panel_buttons(preview_card or {}),
        })
        _check(report["checks"], "valid_photo_reaches_preview",
               expected="preview",
               actual=str(getattr(session, "stage", "")))
        preview_text = rt.all_cards_text()
        _check(report["checks"], "preview_shows_global_scope_warning",
               expected=True,
               actual="во всех чатах" in preview_text.lower())
        _check(report["checks"], "preview_shows_public_price_80_and_owner_free",
               expected=True,
               actual="80 ★" in preview_text
               and "бесплатно" in preview_text.lower())
        _check(report["checks"], "preview_no_order_before_confirm",
               expected=0,
               actual=len(stack.orders.store.list_by_user(OWNER)))

        # Foreign confirm callback on the owner's card is rejected before any
        # order/invoice/profile effect.
        foreign_confirm = rt.driver.find_button("sp:c:")
        owner_orders_before = len(stack.orders.store.list_by_user(OWNER))
        foreign_orders_before = len(stack.orders.store.list_by_user(BUYER))
        if foreign_confirm is not None:
            await rt.driver.click(BUYER, foreign_confirm[1],
                                  card_id=foreign_confirm[0])
        report["events"].append({
            "kind": "after_foreign_confirm",
            "answers": rt.stack.session.callback_answers[-2:],
            "owner_orders": len(stack.orders.store.list_by_user(OWNER)),
            "foreign_orders": len(stack.orders.store.list_by_user(BUYER)),
        })
        _check(report["checks"], "foreign_confirm_creates_no_order",
               expected=(owner_orders_before, foreign_orders_before),
               actual=(len(stack.orders.store.list_by_user(OWNER)),
                       len(stack.orders.store.list_by_user(BUYER))))
        _check(report["checks"], "foreign_confirm_leaves_profile_baseline",
               expected="baseline-unique", actual=rt.profile.unique)

        purchase = await _purchase_current_preview(
            rt, OWNER, charge_id="avatar-owner-free")
        _check(report["checks"], "avatar_order_created",
               expected=1, actual=purchase.get("new_orders"))
        orders = stack.orders.store.list_by_user(OWNER)
        order = orders[-1] if orders else None
        if order is not None:
            _check(report["checks"], "owner_free_no_invoice",
                   expected=0, actual=len(purchase.get("invoices") or []))
            await _wait_worker(stack)
            delivered = stack.orders.store.get(order.order_id)
            _check(report["checks"], "avatar_order_delivered",
                   expected=OrderStatus.DELIVERED, actual=delivered.status)
            _check(report["checks"], "profile_applied_source_bytes",
                   expected=hashlib.sha256(SOURCE_PNG).hexdigest(),
                   actual=hashlib.sha256(rt.profile.content).hexdigest())
            _check(report["checks"], "profile_changed_from_baseline",
                   expected=False,
                   actual=rt.profile.unique == "baseline-unique")
            session_row = await rt.avatar_store.get(order.order_id)
            _check(report["checks"], "avatar_session_applied",
                   expected="applied",
                   actual=str(getattr(getattr(session_row, "status", None),
                                      "value",
                                      getattr(session_row, "status", ""))))
            report["events"].append({
                "kind": "avatar_applied",
                "profile_unique": rt.profile.unique,
                "sets": rt.profile.set_calls,
            })
            # Controlled expiry: the real lifecycle sweep restores baseline.
            stack.advance(3601)
            results = await rt.avatar_lifecycle.sweep(now=rt.now())
            report["events"].append({
                "kind": "avatar_lifecycle_sweep", "results": results,
            })
            _check(report["checks"], "lifecycle_restored_baseline",
                   expected=hashlib.sha256(BASELINE_PNG).hexdigest(),
                   actual=hashlib.sha256(rt.profile.content).hexdigest())
            restored_row = await rt.avatar_store.get(order.order_id)
            _check(report["checks"], "avatar_session_restored",
                   expected="restored",
                   actual=str(getattr(getattr(restored_row, "status", None),
                                      "value",
                                      getattr(restored_row, "status", ""))))
        _finish_report(rt, report)
    except Exception as exc:
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-3000:]
        if rt is not None:
            _finish_report(rt, report)
        else:
            report["verdict"] = "ERROR"
    finally:
        if rt is not None:
            await close_runtime(rt)
    return report


async def case_image_credits_artifact(llm: Any, run_log: Any) -> dict[str, Any]:
    report: dict[str, Any] = {"case": "image_credits_artifact",
                              "checks": [], "events": []}
    rt = None
    from config.settings import Settings
    orig_enabled = bool(Settings.IMAGE_PROVIDER_SIMULATION_ENABLED)
    orig_state = str(Settings.IMAGE_PROVIDER_SIMULATION_STATE or "")
    try:
        rt = await build_runtime(
            "image_credits_artifact", llm=llm, enable_tools=True,
            config_values={
                "flags.budgets_enabled": False,
                "flags.image_generation_module_enabled": True,
                "models.image_base_url": "https://sim.invalid/v1",
                "models.image_model": "sim-model",
                "keys.image_api_key": "sim-test-key",
                "models.image_get_mode": False,
                "billing.image_paid_pack_size": 3,
            },
            catalog_values={
                "shop.products.image_generation.pricing_mode": "fixed",
                "shop.products.image_generation.price_xtr": 20,
                "shop.products.image_generation.pack_size": 3,
            },
            run_log=run_log)
        stack = rt.stack
        day = worker_budget.image_day(CHAT)
        # Buy a generation pack through the real /shop product card and
        # virtual Stars payment; the real worker grants a durable 3-credit lot.
        await rt.driver.send_text(BUYER, "/shop@adminbot")
        await _click_button(rt.driver, BUYER, "sp:p:image_generation")
        product_card = rt.driver.latest_card()
        report["events"].append({
            "kind": "image_product_card",
            "text": _card_text(product_card)[:1200],
            "buttons": _panel_buttons(product_card or {}),
        })
        _check(report["checks"], "product_card_has_pack_start",
               expected=True,
               actual=any(data.startswith("sp:start:image_generation:")
                          for _lbl, data in _panel_buttons(product_card or {})))
        await _click_button(rt.driver, BUYER, "sp:start:image_generation:")
        session = rt.panel(BUYER)
        _check(report["checks"], "pack_checkout_has_no_prompt_field",
               expected="preview",
               actual=str(getattr(session, "stage", "")))
        purchase = await _purchase_current_preview(
            rt, BUYER, expect_price=20, charge_id="image-pack-1")
        _check(report["checks"], "pack_order_created",
               expected=1, actual=purchase.get("new_orders"))
        _check(report["checks"], "pack_invoice_amount_20",
               expected=20, actual=purchase.get("amount"))
        invoices = purchase.get("invoices") or []
        if invoices:
            await _simulate_payment(
                rt, BUYER, invoices[-1], charge_id="image-pack-charge-1")
            await _wait_worker(stack)
            orders = stack.orders.store.list_by_user(BUYER)
            order = orders[-1] if orders else None
            _check(report["checks"], "pack_order_delivered",
                   expected="delivered",
                   actual=str(getattr(getattr(order, "status", None), "value",
                                      getattr(order, "status", ""))))
            lot = (await image_credits.lot_for_order(stack.db, order.order_id)
                   if order is not None else None)
            _check(report["checks"], "durable_pack_lot_quantity_3",
                   expected=3,
                   actual=None if lot is None else int(lot["quantity"]))
            bal = await image_credits.balance(
                stack.db, chat_id=CHAT, user_id=BUYER, day=day, free_limit=0)
            _check(report["checks"], "paid_balance_3_after_purchase",
                   expected=3, actual=int(bal.get("paid_available") or 0))

        # Only the external image provider boundary is simulated (§5.1).
        Settings.IMAGE_PROVIDER_SIMULATION_ENABLED = True
        Settings.IMAGE_PROVIDER_SIMULATION_STATE = ""
        image_sim.reset()
        token = image_sim.activate(image_sim.SimulationContext(
            operation="generate", scenario="success", chat_id=CHAT,
            model="sim-model", width=64, height=64, response_form="b64"))
        try:
            prompts = [
                "Бот, сделай картинку с котом-космонавтом в стиле ретро",
                "Бот, а теперь сделай картинку с собакой на велосипеде",
            ]
            delivered_bytes: list[bytes] = []
            for index, phrase in enumerate(prompts, 1):
                before_media = len(stack.session.media_sent)
                before_calls = len(image_sim.calls())
                rt.recording.reset()
                if rt.router is not None:
                    rt.router.calls.clear()
                await rt.driver.send_text(BUYER, phrase)
                sent = stack.session.media_sent[before_media:]
                sim_calls = image_sim.calls()[before_calls:]
                tool_names = [c.get("tool") for c in (rt.router.calls
                                                      if rt.router else [])]
                report["events"].append({
                    "kind": f"image_turn_{index}",
                    "phrase": phrase,
                    "tools": tool_names,
                    "media_sent": [{
                        "kind": m.get("kind"), "size": m.get("size"),
                        "sha256": m.get("sha256"),
                        "caption": m.get("caption"),
                    } for m in sent],
                    "provider_sim_calls": len(sim_calls),
                    "llm_steps": [c.get("step") for c in rt.recording.calls],
                })
                _check(report["checks"], f"turn{index}_natural_request_llm_called",
                       expected=True,
                       actual=any(c.get("step") in ("l1_planner", "l2_writer")
                                  for c in rt.recording.calls))
                _check(report["checks"], f"turn{index}_image_tool_called",
                       expected=True,
                       actual="generate_image" in tool_names
                       or bool(sent))
                _check(report["checks"], f"turn{index}_provider_sim_called_once",
                       expected=1, actual=len(sim_calls))
                _check(report["checks"], f"turn{index}_one_photo_delivered",
                       expected=1, actual=len(sent))
                if sent:
                    data = bytes(sent[0].get("data") or b"")
                    delivered_bytes.append(data)
                    _check(report["checks"],
                           f"turn{index}_photo_contains_simulated_test_bytes",
                           expected=True,
                           actual=b"TEST/SIMULATED" in data)
                    artifact_path = image_generation.artifact_dir()
                    files = [p for p in artifact_path.glob("*")
                             if p.is_file() and p.read_bytes() == data]
                    _check(report["checks"],
                           f"turn{index}_durable_artifact_matches_sent_bytes",
                           expected=True, actual=bool(files))
                bal_after = await image_credits.balance(
                    stack.db, chat_id=CHAT, user_id=BUYER, day=day,
                    free_limit=0)
                report["events"].append({
                    "kind": f"balance_after_turn_{index}",
                    "balance": {k: bal_after.get(k)
                                for k in ("paid_available", "reserved",
                                          "free_remaining")},
                })
                expected_paid = 3 - index
                _check(report["checks"],
                       f"turn{index}_paid_credit_consumed_after_delivery",
                       expected=expected_paid,
                       actual=int(bal_after.get("paid_available") or 0))
                _check(report["checks"], f"turn{index}_no_open_reservation",
                       expected=0,
                       actual=int(bal_after.get("reserved") or 0))
            _check(report["checks"], "both_prompts_delivered_one_photo_each",
                   expected=True,
                   actual=len(delivered_bytes) == 2
                   and len(image_sim.calls()) == 2)
        finally:
            image_sim.deactivate(token)
        _finish_report(rt, report)
    except Exception as exc:
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-3000:]
        if rt is not None:
            _finish_report(rt, report)
        else:
            report["verdict"] = "ERROR"
    finally:
        Settings.IMAGE_PROVIDER_SIMULATION_ENABLED = orig_enabled
        Settings.IMAGE_PROVIDER_SIMULATION_STATE = orig_state
        image_sim.reset()
        if rt is not None:
            await close_runtime(rt)
    return report


async def _confirm_intake_card(rt: Runtime, buyer: int, *,
                               expect_price: int | None = None) -> dict[str, Any]:
    stack = rt.stack
    found = rt.driver.find_button("sp:ic:")
    if found is None:
        return {"ok": False, "reason": "no_intake_confirm_button",
                "cards": [_card_text(c)[:400]
                          for c in rt.driver.cards()[-2:]]}
    before_orders = len(stack.orders.store.list_by_user(buyer))
    before_invoices = len(stack.session.invoices)
    await rt.driver.click(buyer, found[1], card_id=found[0])
    orders = stack.orders.store.list_by_user(buyer)
    invoices = stack.session.invoices[before_invoices:]
    result = {
        "ok": True, "orders": orders, "invoices": invoices,
        "new_orders": len(orders) - before_orders,
        "label": found[2],
    }
    if invoices:
        result["amount"] = int(invoices[-1].get("amount") or 0)
        if expect_price is not None:
            result["price_matches"] = result["amount"] == int(expect_price)
    return result


async def _natural_personality_purchase(
        rt: Runtime, buyer: int, description: str, *,
        expected_price: int, charge_id: str) -> dict[str, Any]:
    stack = rt.stack
    await rt.driver.send_text(buyer, "/shop@adminbot")
    if rt.driver.find_button("sp:per") is not None:
        await _click_button(rt.driver, buyer, "sp:per")
    started = await _click_button(rt.driver, buyer, "sp:start:personality:")
    if not started:
        return {"ok": False, "reason": "no_personality_start_button"}
    session = rt.panel(buyer)
    token = str(getattr(session, "token", ""))
    if getattr(session, "stage", "") != "awaiting_description":
        return {"ok": False, "reason": "unexpected_start_stage",
                "stage": str(getattr(session, "stage", "")),
                "card": _card_text(rt.driver.latest_card())[:500]}
    await rt.driver.send_text(buyer, description)
    fresh = rt.panel_store.by_token_any(token)
    if fresh is None or getattr(fresh, "stage", "") != "awaiting_content_confirm":
        return {"ok": False, "reason": "description_not_continued",
                "stage": str(getattr(fresh, "stage", ""))}
    await _click_button(rt.driver, buyer, "sp:cc:")
    await _click_button(rt.driver, buyer, "sp:nd:")
    preview_card = rt.driver.latest_card()
    preview_text = _card_text(preview_card)
    before_invoices = len(stack.session.invoices)
    before_orders = len(stack.orders.store.list_by_user(buyer))
    confirm = rt.driver.find_button("sp:c:")
    if confirm is None:
        return {"ok": False, "reason": "no_confirm_button",
                "preview": preview_text[:1000]}
    await rt.driver.click(buyer, confirm[1], card_id=confirm[0])
    orders = stack.orders.store.list_by_user(buyer)
    invoices = stack.session.invoices[before_invoices:]
    order = orders[-1] if len(orders) > before_orders else None
    result: dict[str, Any] = {
        "ok": True,
        "preview_text": preview_text,
        "preview_buttons": _panel_buttons(preview_card or {}),
        "order": order,
        "invoices": invoices,
        "new_orders": len(orders) - before_orders,
        "amount": int(invoices[-1].get("amount") or 0) if invoices else None,
    }
    if order is None or not invoices:
        result["ok"] = False
        result["reason"] = "no_order_or_invoice"
        return result
    invoice = invoices[-1]
    result["price_matches"] = result["amount"] == int(expected_price)
    await _simulate_payment(rt, buyer, invoice, charge_id=charge_id)
    worker_results = await _wait_worker(stack)
    result["worker_statuses"] = [
        getattr(item, "status", "") for item in worker_results]
    refreshed = stack.orders.store.get(order.order_id)
    result["order_status"] = getattr(
        getattr(refreshed, "status", None), "value",
        str(getattr(refreshed, "status", "")))
    result["charge_id"] = charge_id
    return result


async def case_auction_outbid_refund_cancel(
        llm: Any, run_log: Any) -> dict[str, Any]:
    report: dict[str, Any] = {"case": "auction_outbid_refund_cancel",
                              "checks": [], "events": []}
    rt = None
    try:
        from services import shop_auction
        from services import shop_claims
        rt = await build_runtime(
            "auction_outbid_refund_cancel", llm=llm,
            enable_auction=True,
            catalog_values={
                "shop.auction.enabled": True,
                "shop.products.personality.pricing_mode": "fixed",
                "shop.products.personality.price_xtr": 10,
                "shop.products.personality.tiers": [],
            },
            run_log=run_log)
        stack = rt.stack
        # Verify auction/claims schema exists on the isolated DB.
        active_claims0 = stack.shop_store.live_claims(
            [shop_claims.personality_key(CHAT)],
            now=int(stack.clock["now"]))
        _check(report["checks"], "isolated_claims_schema_ready",
               expected=(), actual=active_claims0)

        desc1 = "Ты весёлый пират: шути, говори дерзко и уверенно."
        first = await _natural_personality_purchase(
            rt, BUYER, desc1, expected_price=10, charge_id="auction-charge-a")
        report["events"].append({
            "kind": "first_purchase", "ok": first.get("ok"),
            "reason": first.get("reason"),
            "preview": str(first.get("preview_text") or "")[:800],
            "amount": first.get("amount"),
            "status": first.get("order_status"),
        })
        _check(report["checks"], "first_natural_purchase_ok",
               expected=True, actual=bool(first.get("ok")))
        _check(report["checks"], "first_invoice_amount_10",
               expected=10, actual=first.get("amount"))
        _check(report["checks"], "first_order_delivered",
               expected="delivered", actual=first.get("order_status"))
        first_order = first.get("order")
        overlay1 = await rt.overrides.get(CHAT)
        _check(report["checks"], "first_personality_applied",
               expected=True,
               actual=bool(overlay1 and "пират" in json.dumps(
                   overlay1, ensure_ascii=False).lower()))
        claims1 = stack.shop_store.live_claims(
            [shop_claims.personality_key(CHAT)],
            now=int(stack.clock["now"]))
        _check(report["checks"], "first_claim_held_by_order",
               expected=(1, getattr(first_order, "order_id", "")),
               actual=(len(claims1), claims1[0].holder_order_id
                       if claims1 else ""))

        desc2 = ("Притворись мудрым старым библиотекарем: говори неспешно и "
                 "с сухим юмором.")
        second = await _natural_personality_purchase(
            rt, BUYER2, desc2, expected_price=20,
            charge_id="auction-charge-b")
        report["events"].append({
            "kind": "second_purchase", "ok": second.get("ok"),
            "reason": second.get("reason"),
            "preview": str(second.get("preview_text") or "")[:1200],
            "buttons": second.get("preview_buttons"),
            "amount": second.get("amount"),
            "status": second.get("order_status"),
            "worker_statuses": second.get("worker_statuses"),
        })
        _check(report["checks"], "outbid_natural_purchase_ok",
               expected=True, actual=bool(second.get("ok")))
        preview2 = str(second.get("preview_text") or "")
        _check(report["checks"], "outbid_preview_shows_replacement_price_20",
               expected=True,
               actual="20 ★" in preview2
               and ("перебит" in preview2.lower()
                    or "замен" in preview2.lower()
                    or "ставк" in preview2.lower()))
        _check(report["checks"], "outbid_invoice_amount_20",
               expected=20, actual=second.get("amount"))
        _check(report["checks"], "outbid_order_delivered",
               expected="delivered", actual=second.get("order_status"))
        second_order = second.get("order")
        if second_order is not None:
            rows = stack.shop_store.replacements_for_new(
                second_order.order_id)
            report["events"].append({
                "kind": "replacement_rows",
                "rows": [r.__dict__ for r in rows],
            })
            _check(report["checks"], "replacement_row_created_once",
                   expected=1, actual=len(rows))
            if rows:
                _check(report["checks"], "replacement_displaces_first_order",
                       expected=getattr(first_order, "order_id", ""),
                       actual=rows[0].replaced_order_id)
                _check(report["checks"],
                       "replacement_refund_queued_after_effect",
                       expected=True, actual=bool(rows[0].refund_queued))
            # Refund outbox processed via the real Telegram refund boundary.
            refund_api = TelegramRefundAPI(stack.bot, stack.shop_store)
            now_dt = datetime.fromtimestamp(
                int(stack.clock["now"]), tz=timezone.utc)
            refund_results = await reconcile_refunds_async(
                stack.shop_store, stack.orders, refund_api, now=now_dt)
            report["events"].append({
                "kind": "refund_reconcile",
                "results": refund_results,
                "virtual_refunds": list(stack.session.refunds),
            })
            _check(report["checks"], "refund_api_called_once_for_first",
                   expected=1, actual=len(stack.session.refunds))
            if stack.session.refunds:
                _check(report["checks"], "refund_charge_is_first_not_second",
                       expected="auction-charge-a",
                       actual=stack.session.refunds[0].get("charge_id"))
            _check(report["checks"], "refund_outbox_empty_after_confirm",
                   expected=[], actual=list(stack.shop_store.outbox_entries()))
            refunded_first = stack.orders.store.get(first_order.order_id)
            _check(report["checks"],
                   "first_order_refund_confirmed",
                   expected=True,
                   actual=bool(refunded_first.refund is not None
                               and refunded_first.refund.confirmed_at
                               is not None))
            _check(report["checks"],
                   "second_order_not_refunded",
                   expected=False,
                   actual=bool(stack.orders.store.get(
                       second_order.order_id).refund is not None))
            overlay2 = await rt.overrides.get(CHAT)
            _check(report["checks"], "second_personality_applied",
                   expected=True,
                   actual=bool(overlay2 and "библиотек" in json.dumps(
                       overlay2, ensure_ascii=False).lower()
                       and "пират" not in json.dumps(
                           overlay2, ensure_ascii=False).lower()))

            # Active services screen: one canonical deadline and an
            # obligation-bound stop control for the live order.
            await rt.driver.send_text(BUYER2, "/shop@adminbot")
            active_clicked = await _click_button(
                rt.driver, BUYER2, "sp:active")
            _check(report["checks"], "active_services_button_opened",
                   expected=True, actual=active_clicked)
            active_card = next(
                (card for card in reversed(rt.driver.cards())
                 if "активные услуги" in _card_text(card).lower()), None)
            active_text = _card_text(active_card)
            active_buttons = _panel_buttons(active_card or {})
            report["events"].append({
                "kind": "active_surface", "text": active_text[:1200],
                "buttons": active_buttons,
            })
            _check(report["checks"], "active_surface_lists_live_personality",
                   expected=True,
                   actual="личность" in active_text.lower()
                   and ("библиотек" in active_text.lower()
                        or "действует" in active_text.lower()))
            _check(report["checks"], "active_surface_has_deadline_and_left",
                   expected=True,
                   actual=("действует до" in active_text.lower()
                           or "осталось" in active_text.lower()))
            stop_button = next(
                ((label, data) for label, data in active_buttons
                 if data.startswith("sp:oc:")), None)
            _check(report["checks"], "active_surface_has_order_bound_stop",
                   expected=True,
                   actual=bool(stop_button
                               and getattr(second_order, "order_id", "")
                               in stop_button[1]))
            if stop_button is not None and active_card is not None:
                await rt.driver.click(
                    BUYER2, stop_button[1], card_id=active_card["message_id"])
            stopped_current = stack.orders.store.get(second_order.order_id)
            _check(report["checks"], "stop_button_cancels_active_session",
                   expected=True,
                   actual=bool(getattr(stopped_current, "cancel_reason", "")
                               == "active_session_cancelled"
                               or not await _personality_live(rt, stacked=stack,
                                                              order=stopped_current)))
            ref_after = await prompt_composer.resolve_core_ref(CHAT)
            _check(report["checks"], "stop_restores_base_personality",
                   expected=True,
                   actual=(not bool(str(getattr(ref_after, "text", "") or "")
                                    .lower().count("библиотек"))
                           and await rt.overrides.get(CHAT) is None))
        _finish_report(rt, report)
    except Exception as exc:
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-3000:]
        if rt is not None:
            _finish_report(rt, report)
        else:
            report["verdict"] = "ERROR"
    finally:
        if rt is not None:
            await close_runtime(rt)
    return report


async def _personality_live(rt: Runtime, *, stacked, order) -> bool:
    from services import shop_personality_effect as module
    effect = module.default_effect()
    if effect is None or order is None:
        return False
    try:
        return bool(await effect.session_live(order))
    except Exception:
        return False


async def case_commercial_pricing(llm: Any, run_log: Any) -> dict[str, Any]:
    report: dict[str, Any] = {"case": "commercial_pricing", "checks": [],
                              "events": []}
    rt = None
    try:
        rt = await build_runtime(
            "commercial_pricing", llm=llm,
            catalog_values={
                "shop.products.personality.pricing_mode": "fixed",
                "shop.products.personality.price_xtr": 40,
                "shop.products.personality.enabled": True,
                "shop.products.personality_vote.enabled": False,
                "shop.products.task.enabled": True,
                "shop.products.task.price_xtr": 500,
                "shop.products.avatar.enabled": True,
                "shop.products.avatar.pricing_mode": "fixed",
                "shop.products.avatar.price_xtr": 80,
                "shop.products.moderation.enabled": True,
                "shop.products.moderation.pricing_mode": "tiers",
                "shop.products.moderation.tiers": [
                    {"tier_id": "m20", "label": "20 минут",
                     "duration_seconds": 1200, "price_xtr": 200, "order": 0},
                    {"tier_id": "m60", "label": "1 час",
                     "duration_seconds": 3600, "price_xtr": 300, "order": 1},
                ],
            },
            catalog_overrides={
                "shop.products.personality.pricing_mode": "fixed",
                "shop.products.personality.price_xtr": 55,
                "shop.products.task.enabled": False,
            },
            run_log=run_log)
        stack = rt.stack
        # OWNER storefront: disabled product hidden, chat override and
        # inherited tariff shown with real public price + personal free note.
        await rt.driver.send_text(OWNER, "/shop@adminbot")
        owner_home = rt.driver.latest_card()
        owner_home_text = _card_text(owner_home)
        owner_home_buttons = [d for _l, d in _panel_buttons(owner_home or {})]
        report["events"].append({
            "kind": "owner_home", "text": owner_home_text[:1200],
            "buttons": owner_home_buttons,
        })
        _check(report["checks"], "disabled_task_hidden_from_owner_home",
               expected=True,
               actual="поручен" not in owner_home_text.lower()
               and not any("task" in d for d in owner_home_buttons))
        _check(report["checks"], "personality_vote_disabled_hidden",
               expected=True,
               actual="через голосование" not in owner_home_text.lower()
               and not any("personality_vote" in d
                           for d in owner_home_buttons))
        await _click_button(rt.driver, OWNER, "sp:p:moderation")
        owner_mod = rt.driver.latest_card()
        owner_mod_text = _card_text(owner_mod)
        report["events"].append({
            "kind": "owner_moderation_card",
            "text": owner_mod_text[:1500],
            "buttons": _panel_buttons(owner_mod or {}),
        })
        _check(report["checks"], "owner_moderation_card_public_tariffs",
               expected=True,
               actual="200 ★" in owner_mod_text and "300 ★" in owner_mod_text)
        _check(report["checks"], "owner_moderation_card_personal_free",
               expected=True,
               actual="для вас бесплатно" in owner_mod_text.lower())
        await _click_button(rt.driver, OWNER, "sp:home")
        await _click_button(rt.driver, OWNER, "sp:p:avatar")
        owner_avatar = rt.driver.latest_card()
        owner_avatar_text = _card_text(owner_avatar)
        report["events"].append({
            "kind": "owner_avatar_card",
            "text": owner_avatar_text[:1200],
            "buttons": _panel_buttons(owner_avatar or {}),
        })
        _check(report["checks"], "avatar_inherits_global_price_80",
               expected=True,
               actual="80 ★" in owner_avatar_text
               and "для вас бесплатно" in owner_avatar_text.lower())

        # Member storefront: same public prices without the owner privilege.
        await rt.driver.send_text(BUYER, "/shop@adminbot")
        member_home = rt.driver.latest_card()
        member_home_buttons = [d for _l, d in _panel_buttons(member_home or {})]
        _check(report["checks"], "disabled_task_hidden_from_member_home",
               expected=True,
               actual="поручен" not in _card_text(member_home).lower()
               and not any("task" in d for d in member_home_buttons))
        await _click_button(rt.driver, BUYER, "sp:p:moderation")
        member_mod = rt.driver.latest_card()
        member_mod_text = _card_text(member_mod)
        report["events"].append({
            "kind": "member_moderation_card",
            "text": member_mod_text[:1500],
            "buttons": _panel_buttons(member_mod or {}),
        })
        _check(report["checks"], "member_moderation_card_public_tariffs",
               expected=True,
               actual="200 ★" in member_mod_text and "300 ★" in member_mod_text)
        _check(report["checks"],
               "member_moderation_card_no_owner_privilege",
               expected=False,
               actual="для вас бесплатно" in member_mod_text.lower())

        # Chat override on personality: member natural checkout preview must
        # show the effective 55 ★, not the global 40 ★.
        await _click_button(rt.driver, BUYER, "sp:home")
        await _click_button(rt.driver, BUYER, "sp:start:personality:")
        session = rt.panel(BUYER)
        _check(report["checks"], "member_personality_checkout_started",
               expected="awaiting_description",
               actual=str(getattr(session, "stage", "")))
        await rt.driver.send_text(
            BUYER,
            "Ты экскурсовод по старинным библиотекам: рассказывай спокойно, "
            "точно и с сухим юмором.")
        await _click_button(rt.driver, BUYER, "sp:cc:")
        await _click_button(rt.driver, BUYER, "sp:nd:")
        preview = rt.driver.latest_card()
        preview_text = _card_text(preview)
        report["events"].append({
            "kind": "member_personality_preview",
            "text": preview_text[:1500],
            "buttons": _panel_buttons(preview or {}),
        })
        _check(report["checks"], "chat_override_personality_price_55",
               expected=True,
               actual="55 ★" in preview_text
               and not any("40 ★" in label
                           for label, _d in _panel_buttons(preview or {})))
        _check(report["checks"], "member_preview_no_owner_free",
               expected=False,
               actual="для вас бесплатно" in preview_text.lower())
        _check(report["checks"], "member_preview_paid_cta",
               expected=True,
               actual=any("оплатить" in label.lower()
                          for label, _d in _panel_buttons(preview or {}))
               and any(":55:" in data
                       for _l, data in _panel_buttons(preview or {})))
        # Cancel the preview without order/invoice.
        await _click_button(rt.driver, BUYER, "sp:x:")
        _check(report["checks"], "member_cancel_leaves_no_order_invoice",
               expected=(0, 0),
               actual=(len(stack.orders.store.list_by_user(BUYER)),
                       len(stack.session.invoices)))
        _finish_report(rt, report)
    except Exception as exc:
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-3000:]
        if rt is not None:
            _finish_report(rt, report)
        else:
            report["verdict"] = "ERROR"
    finally:
        if rt is not None:
            await close_runtime(rt)
    return report


def _member_event(user_id: int, *, joined: bool, at: int) -> ChatMemberUpdated:
    chat = Chat(id=CHAT, type="supergroup", title="Виртуальная тестовая")
    user = User(id=int(user_id), is_bot=False, first_name="Алексей",
                username="alex_petrov")
    old = (ChatMemberLeft(user=user) if joined
           else ChatMemberMember(user=user))
    new = (ChatMemberMember(user=user) if joined
           else ChatMemberLeft(user=user))
    return ChatMemberUpdated(
        chat=chat, from_user=user,
        date=datetime.fromtimestamp(int(at), tz=timezone.utc),
        old_chat_member=old, new_chat_member=new)


async def _target_leave(rt: Runtime) -> None:
    from handlers import moderation_join
    stack = rt.stack
    state = stack.session.member_states.get(TARGET)
    if state is None:
        state = vts.VirtualMemberState(
            user_id=TARGET, status="member", is_member=True,
            first_name="Алексей", last_name="Петров",
            username="alex_petrov", prior_status="member")
        stack.session.member_states[TARGET] = state
    state.status = "left"
    state.is_member = False
    state.permissions = {}
    state.until_date = 0
    state.prior_status = "member"
    moderation_join.setup_moderation_join(stack.db, stack.bot)
    await moderation_join.on_chat_member(
        _member_event(TARGET, joined=False, at=int(stack.clock["now"])))


async def _target_join(rt: Runtime) -> None:
    from handlers import moderation_join
    stack = rt.stack
    state = stack.session.member_states.get(TARGET)
    if state is None:
        state = vts.VirtualMemberState(
            user_id=TARGET, status="member", is_member=True,
            first_name="Алексей", last_name="Петров",
            username="alex_petrov", prior_status="member")
        stack.session.member_states[TARGET] = state
    state.status = "member"
    state.is_member = True
    state.permissions = {}
    state.until_date = 0
    moderation_join.setup_moderation_join(stack.db, stack.bot)
    await moderation_join.on_chat_member(
        _member_event(TARGET, joined=True, at=int(stack.clock["now"])))


def _target_state(rt: Runtime) -> dict[str, Any]:
    state = rt.stack.session.export_state()
    row = next((u for u in state.get("users", [])
                if int(u["user_id"]) == TARGET), {})
    return {
        "status": row.get("status"),
        "is_member": row.get("is_member"),
        "until_date": int(row.get("until_date") or 0),
        "permissions": dict(row.get("permissions") or {}),
    }


async def case_moderation_deferred_join(
        llm: Any, run_log: Any) -> dict[str, Any]:
    report: dict[str, Any] = {"case": "moderation_deferred_join",
                              "checks": [], "events": []}
    rt = None
    try:
        from services import moderation_deferred
        rt = await build_runtime(
            "moderation_deferred_join", llm=llm,
            enable_moderation_intake=True,
            config_values={
                "shop.votes.poll_seconds": 600,
                "shop.votes.quorum": 0,
            },
            catalog_values={
                "shop.products.moderation.enabled": True,
                "shop.products.moderation.pricing_mode": "tiers",
                "shop.products.moderation.tiers": [{
                    "tier_id": "m20", "name": "20 минут",
                    "label": "20 минут", "duration_seconds": 1200,
                    "price_xtr": 75, "order": 0,
                }],
                "shop.moderation.actions.kick.price_xtr": 75,
                "shop.moderation.actions.unmute.price_xtr": 75,
            },
            run_log=run_log)
        stack = rt.stack
        # Target is initially an ordinary member in the virtual chat.
        _check(report["checks"], "target_present_before_request",
               expected="member", actual=_target_state(rt).get("status"))
        await rt.driver.send_text(
            BUYER,
            "Бот, запрети @alex_petrov писать сообщения в этот чат на 20 минут")
        card = rt.driver.latest_card()
        card_text = _card_text(card)
        report["events"].append({
            "kind": "moderation_preview",
            "text": card_text[:1500],
            "buttons": _panel_buttons(card or {}),
            "messages": [str(m.get("text") or "")[:500]
                         for m in stack.session.messages[-4:]],
        })
        _check(report["checks"], "natural_request_builds_moderation_preview",
               expected=True,
               actual=rt.driver.find_button("sp:ic:") is not None)
        _check(report["checks"], "preview_targets_alex_petrov",
               expected=True,
               actual=("алекс" in card_text.lower()
                       or "alex_petrov" in card_text.lower()))
        _check(report["checks"], "preview_term_20_minutes",
               expected=True,
               actual="20 минут" in card_text.lower())
        _check(report["checks"], "preview_price_75_member",
               expected=True, actual="75 ★" in card_text)
        _check(report["checks"], "no_order_before_confirm",
               expected=0,
               actual=len(stack.orders.store.list_by_user(BUYER)))
        purchase = await _confirm_intake_card(rt, BUYER, expect_price=75)
        report["events"].append({
            "kind": "moderation_confirm",
            "ok": purchase.get("ok"), "reason": purchase.get("reason"),
            "amount": purchase.get("amount"),
            "label": purchase.get("label"),
        })
        _check(report["checks"], "confirm_creates_paid_moderation_order",
               expected=(1, 75),
               actual=(purchase.get("new_orders"), purchase.get("amount")))
        orders = purchase.get("orders") or []
        invoices = purchase.get("invoices") or []
        if not orders or not invoices:
            _finish_report(rt, report)
            return report
        order = orders[-1]
        await _simulate_payment(
            rt, BUYER, invoices[-1], charge_id=f"mod-deferred-{order.order_id}")
        for _ in range(4):
            await stack.run_shop_worker()
            if stack.vote_store.list_for_order(order.order_id):
                break
        rows = stack.vote_store.list_for_order(order.order_id)
        _check(report["checks"], "native_poll_published",
               expected=1, actual=len(rows))
        if not rows:
            _finish_report(rt, report)
            return report
        vote = rows[-1]
        poll = stack.session.poll_snapshot(vote.poll_id)
        report["events"].append({
            "kind": "poll", "question": poll.get("question"),
            "closes_at": poll.get("closes_at"),
        })
        _check(report["checks"], "poll_question_names_target_and_term",
               expected=True,
               actual=("алекс" in str(poll.get("question") or "").lower()
                       or "alex_petrov" in str(
                           poll.get("question") or "").lower())
               and "20" in str(poll.get("question") or ""))
        for voter in (OWNER, BUYER, ADMIN_CHAT, BUYER2, VOTER1, VOTER2,
                      VOTER3):
            await stack.cast(vote.vote_id, voter, votes.OPTION_YES)
        # Target leaves while the authorized vote is still open.
        await _target_leave(rt)
        _check(report["checks"], "target_left_before_vote_closed",
               expected=(False, "left"),
               actual=(_target_state(rt).get("is_member"),
                       _target_state(rt).get("status")))
        closes_at = int(poll.get("closes_at") or 0)
        current = int(stack.clock["now"])
        stack.advance(max(1, closes_at - current + 1)
                      if closes_at > current else 601)
        await stack.run_vote_worker()
        try:
            await stack.lifecycle.finalize_due()
        except Exception:
            pass
        row = stack.vote_store.get(vote.vote_id)
        vote_result = dict(getattr(row, "result", {}) or {})
        active = await md.list_directives(
            stack.db, states=(md.STATE_ACTIVE,), limit=None)
        guards = [
            d for d in active
            if str((d.targets or {}).get("kind"))
            == moderation_deferred.KIND]
        report["events"].append({
            "kind": "vote_finalized",
            "state": getattr(row, "state", ""),
            "result": vote_result,
            "guards": [{
                "directive_id": d.directive_id,
                "expires_at": d.expires_at,
                "targets": d.targets,
            } for d in guards],
            "order_status": getattr(
                getattr(stack.orders.store.get(order.order_id), "status", None),
                "value", ""),
        })
        _check(report["checks"], "approved_vote_executed",
               expected=votes.VOTE_EXECUTED,
               actual=getattr(row, "state", ""))
        _check(report["checks"], "deferred_or_guarded_enforcement_recorded",
               expected=True,
               actual=bool(guards)
               or str(vote_result.get("effect_state")) == "deferred")
        _check(report["checks"], "absent_target_not_active_member_after_vote",
               expected=False,
               actual=_target_state(rt).get("is_member"))
        order_after = stack.orders.store.get(order.order_id)
        _check(report["checks"], "order_delivered_payment_preserved",
               expected="delivered",
               actual=getattr(getattr(order_after, "status", None), "value",
                              str(getattr(order_after, "status", ""))))

        # Target returns through the real join handler -> deferred guard applies
        # the originally authorized finite restriction.
        await _target_join(rt)
        joined = _target_state(rt)
        report["events"].append({
            "kind": "target_rejoined", "state": joined,
            "restricted_calls": list(stack.session.restricted),
        })
        _check(report["checks"], "return_applies_real_restriction",
               expected=("restricted", True, False),
               actual=(joined.get("status"), joined.get("is_member"),
                       (joined.get("permissions") or {}).get(
                           "can_send_messages")))
        now_ts = int(stack.clock["now"])
        until = int(joined.get("until_date") or 0)
        _check(report["checks"], "restriction_term_is_finite_and_original",
               expected=True,
               actual=0 < until - now_ts <= 1300)
        # A second return inside the active term preserves the same end.
        first_until = until
        await _target_leave(rt)
        stack.advance(60)
        await _target_join(rt)
        again = _target_state(rt)
        report["events"].append({
            "kind": "target_leave_return_again", "state": again,
        })
        _check(report["checks"], "leave_return_restores_same_finite_end",
               expected=(first_until, "restricted"),
               actual=(int(again.get("until_date") or 0),
                       again.get("status")))
        _finish_report(rt, report)
    except Exception as exc:
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-3000:]
        if rt is not None:
            _finish_report(rt, report)
        else:
            report["verdict"] = "ERROR"
    finally:
        if rt is not None:
            await close_runtime(rt)
    return report


async def case_moderation_ban_unban(
        llm: Any, run_log: Any) -> dict[str, Any]:
    report: dict[str, Any] = {"case": "moderation_ban_unban",
                              "checks": [], "events": []}
    rt = None
    try:
        rt = await build_runtime(
            "moderation_ban_unban", llm=llm,
            enable_moderation_intake=True,
            config_values={
                "shop.votes.poll_seconds": 600,
                "shop.votes.quorum": 0,
            },
            catalog_values={
                "shop.products.moderation.enabled": True,
                "shop.products.moderation.pricing_mode": "tiers",
                "shop.products.moderation.tiers": [{
                    "tier_id": "ban2d", "name": "2 дня",
                    "label": "2 дня", "duration_seconds": 172800,
                    "price_xtr": 75, "order": 0,
                }],
                "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
                "shop.moderation.actions.unban.pricing_mode": "fixed",
                "shop.moderation.actions.unban.price_xtr": 75,
                "shop.moderation.actions.kick.price_xtr": 75,
            },
            run_log=run_log)
        stack = rt.stack

        async def _approve_moderation_request(
                phrase: str, *, prefix: str, charge_id: str) -> dict[str, Any]:
            await rt.driver.send_text(BUYER, phrase)
            card = rt.driver.latest_card()
            text = _card_text(card)
            report["events"].append({
                "kind": f"{prefix}_preview", "text": text[:1200],
                "buttons": _panel_buttons(card or {}),
            })
            has_confirm = rt.driver.find_button("sp:ic:") is not None
            _check(report["checks"], f"{prefix}_natural_preview_has_confirm",
                   expected=True, actual=has_confirm)
            if not has_confirm:
                return {"ok": False}
            _check(report["checks"], f"{prefix}_preview_targets_alex_petrov",
                   expected=True,
                   actual=("алекс" in text.lower()
                           or "alex_petrov" in text.lower()))
            purchase = await _confirm_intake_card(rt, BUYER, expect_price=75)
            report["events"].append({
                "kind": f"{prefix}_confirm",
                "amount": purchase.get("amount"),
                "new_orders": purchase.get("new_orders"),
            })
            _check(report["checks"], f"{prefix}_confirm_creates_order_75",
                   expected=(1, 75),
                   actual=(purchase.get("new_orders"),
                           purchase.get("amount")))
            orders = purchase.get("orders") or []
            invoices = purchase.get("invoices") or []
            if not orders or not invoices:
                return {"ok": False}
            order = orders[-1]
            await _simulate_payment(rt, BUYER, invoices[-1],
                                    charge_id=f"{charge_id}-{order.order_id}")
            for _ in range(4):
                await stack.run_shop_worker()
                if stack.vote_store.list_for_order(order.order_id):
                    break
            rows = stack.vote_store.list_for_order(order.order_id)
            _check(report["checks"], f"{prefix}_poll_published",
                   expected=1, actual=len(rows))
            if not rows:
                return {"ok": False}
            vote = rows[-1]
            poll = stack.session.poll_snapshot(vote.poll_id)
            for voter in (OWNER, BUYER, ADMIN_CHAT, BUYER2, VOTER1,
                          VOTER2, VOTER3):
                await stack.cast(vote.vote_id, voter, votes.OPTION_YES)
            closes_at = int(poll.get("closes_at") or 0)
            current = int(stack.clock["now"])
            stack.advance(max(1, closes_at - current + 1)
                          if closes_at > current else 601)
            await stack.run_vote_worker()
            try:
                await stack.lifecycle.finalize_due()
            except Exception:
                pass
            row = stack.vote_store.get(vote.vote_id)
            result = dict(getattr(row, "result", {}) or {})
            final_order = stack.orders.store.get(order.order_id)
            report["events"].append({
                "kind": f"{prefix}_finalized",
                "question": poll.get("question"),
                "state": getattr(row, "state", ""),
                "result": result,
                "order_status": getattr(
                    getattr(final_order, "status", None), "value", ""),
                "target": _target_state(rt),
            })
            _check(report["checks"], f"{prefix}_vote_executed_approved",
                   expected=(votes.VOTE_EXECUTED, True),
                   actual=(getattr(row, "state", ""),
                           bool(result.get("approved"))))
            _check(report["checks"], f"{prefix}_order_delivered",
                   expected="delivered",
                   actual=getattr(getattr(final_order, "status", None),
                                  "value", ""))
            return {"ok": True, "order": order, "row": row, "result": result}

        ban = await _approve_moderation_request(
            "Бот, забань @alex_petrov в этом чате на два дня",
            prefix="ban", charge_id="mod-ban")
        if ban.get("ok"):
            state = _target_state(rt)
            _check(report["checks"], "ban_actually_removed_target",
                   expected=("kicked", False),
                   actual=(state.get("status"), state.get("is_member")))
        unban = await _approve_moderation_request(
            "Бот, разбань @alex_petrov в этом чате",
            prefix="unban", charge_id="mod-unban")
        if unban.get("ok"):
            after = _target_state(rt)
            _check(report["checks"], "unban_actually_restored_member",
                   expected=("member", True),
                   actual=(after.get("status"), after.get("is_member")))
        _finish_report(rt, report)
    except Exception as exc:
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-3000:]
        if rt is not None:
            _finish_report(rt, report)
        else:
            report["verdict"] = "ERROR"
    finally:
        if rt is not None:
            await close_runtime(rt)
    return report


async def _temporal_task_flow(
        report: dict[str, Any], *, llm: Any, run_log: Any, name: str,
        phrase: str, expected_text: str,
        expect_indefinite: bool) -> None:
    rt = None
    prefix = f"{name}_"
    try:
        rt = await build_runtime(
            name, llm=llm, enable_tools=True, enable_tasks=True,
            catalog_values={
                "shop.products.task.enabled": True,
                "shop.products.task.pricing_mode": "fixed",
                "shop.products.task.price_xtr": 50,
            },
            run_log=run_log)
        stack = rt.stack
        await rt.driver.send_text(OWNER, "/shop@adminbot")
        await _click_button(rt.driver, OWNER, "sp:p:task")
        product_card = rt.driver.latest_card()
        report["events"].append({
            "kind": f"{name}_product_card",
            "text": _card_text(product_card)[:1000],
            "buttons": _panel_buttons(product_card or {}),
        })
        await _click_button(rt.driver, OWNER, "sp:start:task:")
        session = rt.panel(OWNER)
        _check(report["checks"], f"{prefix}opens_description_prompt",
               expected="awaiting_description",
               actual=str(getattr(session, "stage", "")))
        token = str(getattr(session, "token", ""))
        rt.recording.reset()
        await rt.driver.send_text(OWNER, phrase)
        fresh = rt.panel_store.by_token_any(token)
        _check(report["checks"], f"{prefix}natural_request_reaches_preview",
               expected="preview",
               actual=str(getattr(fresh, "stage", "")))
        plan_state = getattr(fresh, "task_plan_state", None)
        plan = {}
        if isinstance(plan_state, dict):
            plan = dict(plan_state.get("plan") or plan_state)
        report["events"].append({
            "kind": f"{name}_plan",
            "trigger": plan.get("trigger"),
            "steps": plan.get("steps"),
            "indefinite": plan.get("indefinite"),
            "expires_at": plan.get("expires_at"),
            "preview": plan.get("preview"),
            "card": _card_text(rt.driver.latest_card())[:1200],
        })
        trigger = plan.get("trigger") if isinstance(plan, dict) else {}
        report["events"][-1]["trigger"] = trigger
        _check(report["checks"], f"{prefix}real_model_compiled_task_plan",
               expected=True,
               actual=bool(plan) and bool(plan.get("steps")))
        _check(report["checks"], f"{prefix}trigger_is_temporal_periodic",
               expected=True,
               actual=str((trigger or {}).get("kind") or "")
               in ("interval", "calendar"))
        if expect_indefinite:
            _check(report["checks"],
                   f"{prefix}plan_marked_indefinite_no_fake_expiry",
                   expected=True,
                   actual=bool(plan.get("indefinite"))
                   and plan.get("expires_at") is None)
        before_orders = len(stack.orders.store.list_by_user(OWNER))
        await _click_button(rt.driver, OWNER, "sp:c:")
        orders = stack.orders.store.list_by_user(OWNER)
        _check(report["checks"], f"{prefix}owner_free_order_created",
               expected=1, actual=len(orders) - before_orders)
        order = orders[-1] if orders else None
        if order is None:
            return
        await _wait_worker(stack)
        directives = await md.list_by_order(stack.db, order.order_id, limit=None)
        report["events"].append({
            "kind": f"{name}_directive",
            "directives": [{
                "id": d.directive_id, "state": d.state,
                "trigger": d.trigger, "steps": d.steps,
                "expires_at": d.expires_at, "indefinite": d.indefinite,
                "next_due_at": d.next_due_at,
            } for d in directives],
        })
        _check(report["checks"], f"{prefix}durable_directive_materialized",
               expected=1, actual=len(directives))
        if not directives:
            return
        directive = directives[0]
        _check(report["checks"], f"{prefix}plan_creation_not_delivery",
               expected="executing",
               actual=getattr(getattr(stack.orders.store.get(order.order_id),
                                      "status", None), "value", ""))
        sender = rt._accept_sender if hasattr(rt, "_accept_sender") else None

        async def _send(chat_id, text, reply_to=None):
            kwargs = {}
            if reply_to is not None:
                kwargs["reply_to_message_id"] = int(reply_to)
            await stack.bot.send_message(int(chat_id), str(text), **kwargs)
            return True

        executor = md.build_tool_executor(
            rt.router, stack.bot, sender=_send, db=stack.db, llm=rt.recording,
            now_fn=lambda: int(stack.clock["now"]))
        runner = md.DirectiveRunner(
            stack.db, executor=executor, worker_id=f"extra-task-{name}",
            settlement=stack.worker.settle_directive,
            clock=lambda: int(stack.clock["now"]))
        delivered_counts: list[int] = []
        for occurrence in (1, 2):
            current = await md.get_directive(stack.db,
                                              directive.directive_id)
            due = int(getattr(current, "next_due_at", 0) or 0)
            _check(report["checks"], f"{prefix}occurrence{occurrence}_has_due",
                   expected=True, actual=due > 0)
            if due > int(stack.clock["now"]):
                stack.advance(due - int(stack.clock["now"]))
            before = len(stack.session.messages)
            await runner.run_once(now=max(due, int(stack.clock["now"])) + 1)
            new_texts = [str(item.get("text") or "")
                         for item in stack.session.messages[before:]]
            matches = sum(1 for text in new_texts if expected_text in text)
            delivered_counts.append(
                sum(1 for item in stack.session.messages
                    if expected_text in str(item.get("text") or "")))
            report["events"].append({
                "kind": f"{name}_occurrence_{occurrence}",
                "new_texts": new_texts[:5],
                "matches": matches,
            })
            _check(report["checks"],
                   f"{prefix}occurrence{occurrence}_delivered_in_chat",
                   expected=True,
                   actual=matches >= 1
                   and any(expected_text in text for text in new_texts))
        after_first = await md.get_directive(stack.db, directive.directive_id)
        _check(report["checks"], f"{prefix}two_real_occurrences_recorded",
               expected=True,
               actual=len(delivered_counts) == 2
               and delivered_counts[1] >= delivered_counts[0] >= 1)
        _check(report["checks"],
               f"{prefix}order_not_prematurely_delivered_while_active",
               expected="executing",
               actual=getattr(getattr(stack.orders.store.get(order.order_id),
                                      "status", None), "value", ""))
        if expect_indefinite:
            _check(report["checks"],
                   f"{prefix}indefinite_directive_stays_active",
                   expected=("active", None),
                   actual=(getattr(after_first, "state", ""),
                           getattr(after_first, "expires_at", None)))
        _finish_report(rt, report)
    except Exception as exc:
        report["fail"] = (report.get("fail") or "") + \
            f"{name}: {type(exc).__name__}: {exc}; "
        report["traceback"] = traceback.format_exc()[-2500:]
        if rt is not None:
            _finish_report(rt, report)
        else:
            report["verdict"] = "ERROR"
    finally:
        if rt is not None:
            await close_runtime(rt)


async def case_task_temporal(llm: Any, run_log: Any) -> dict[str, Any]:
    report: dict[str, Any] = {"case": "task_temporal", "checks": [],
                              "events": []}
    try:
        await _temporal_task_flow(
            report, llm=llm, run_log=run_log, name="periodic",
            phrase=("Каждый час отправляй в этот чат сообщение «Тик» "
                    "в течение двух дней."),
            expected_text="Тик", expect_indefinite=False)
        await _temporal_task_flow(
            report, llm=llm, run_log=run_log, name="indefinite",
            phrase=("Каждый час отправляй в этот чат сообщение «Так», "
                    "пока я не отменю."),
            expected_text="Так", expect_indefinite=True)
        # report verdict over combined checks (each flow wrote its own
        # _finish_report call was avoided: build_runtime run_log is shared)
        checks = report.get("checks") or []
        report["verdict"] = "PASS" if checks and all(
            c.get("ok") for c in checks) else "FAIL"
        report["failed_checks"] = [c for c in checks if not c.get("ok")]
    except Exception as exc:
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-2500:]
        report["verdict"] = "ERROR"
    return report


CASES = {
    "personality_vote_writer": case_personality_vote_writer,
    "avatar_purchase_restore": case_avatar_purchase_restore,
    "image_credits_artifact": case_image_credits_artifact,
    "auction_outbid_refund_cancel": case_auction_outbid_refund_cancel,
    "commercial_pricing": case_commercial_pricing,
    "moderation_deferred_join": case_moderation_deferred_join,
    "moderation_ban_unban": case_moderation_ban_unban,
    "task_temporal": case_task_temporal,
}


async def main() -> int:
    global _SOURCE_SNAPSHOT
    started = datetime.now(timezone.utc).isoformat()
    source = None
    try:
        source = await load_product_config_cache()
    except Exception:
        source = None
    if source is not None:
        _SOURCE_SNAPSHOT = SimpleNamespace(
            _settings=copy.deepcopy(getattr(source, "_settings", {})),
            _settings_updated_at=copy.deepcopy(
                getattr(source, "_settings_updated_at", {})),
            _roles=copy.deepcopy(getattr(source, "_roles", {})),
            _permissions=dict(getattr(source, "_permissions", {})),
            _admins=dict(getattr(source, "_admins", {})),
            _admins_full=copy.deepcopy(
                getattr(source, "_admins_full", {})))
        try:
            await source.pg.close()
        except Exception:
            pass
    model_info: dict[str, Any] = {}
    real_llm = None
    if has_product_llm():
        try:
            real_llm = build_product_llm()
            model_info = model_identity(real_llm)
        except Exception as exc:
            model_info = {"error": type(exc).__name__}
    selected = list(CASES)
    if ARGS.cases and ARGS.cases != "all":
        selected = [x.strip() for x in ARGS.cases.split(",") if x.strip()]
        unknown = [x for x in selected if x not in CASES]
        if unknown:
            raise SystemExit(f"unknown cases: {', '.join(unknown)}")
    run: dict[str, Any] = {
        "task": "LP-SEMANTIC-E2E-ACCEPTANCE-01",
        "kind": "extra-independent-real-model-populated-virtual-telegram",
        "started_at": started,
        "candidate": {
            "commit": ARGS.commit, "base_commit": ARGS.base_commit,
            "tree": ARGS.tree,
            "product_code_version": str(getattr(
                _settings_module, "APP_VERSION",
                getattr(settings, "APP_VERSION", ""))),
        },
        "model": model_info,
        "python": sys.version.split()[0],
        "environment": {
            "telegram": "VirtualTelegramSession (simulated external Telegram)",
            "stars": "virtual ShopPaymentService/ledger + RefundStarPayment",
            "database": "temporary isolated SQLite under work root",
            "avatar_profile": "SimAvatarProfile external profile boundary",
            "image_provider": "services.image_provider_sim (trusted context, "
                              "external provider boundary only, §5.1)",
            "model": "real configured product LLMClient",
        },
        "cases": [],
    }
    for name in selected:
        print(f"[case] {name}", flush=True)
        run_log = start_run(
            scenario=f"extra-{name}", seed=17,
            config={"chat_id": CHAT, "mode": "real-model", "case": name,
                    "participants": [
                        {"user_id": p.user_id, "name": p.display_name,
                         "username": p.username, "role": p.role}
                        for p in PARTICIPANTS]},
            expected="natural real-model E2E for LP capability",
            version={"repo": str(Path(__file__).resolve().parents[3]),
                     "commit": ARGS.commit or _git_head(), "tree": ARGS.tree,
                     "dirty": None},
            root=_RUN_ROOT)
        try:
            if real_llm is None:
                raise ProductLLMUnavailable(
                    "no product LLM configuration (base_url/api_key/model)")
            report = await CASES[name](real_llm, run_log)
        except ProductLLMUnavailable as exc:
            report = {"case": name, "verdict": "UNAVAILABLE",
                      "error": str(exc), "checks": []}
            run_log.error(str(exc))
            run_log.finish("PARTIAL")
        except Exception as exc:
            report = {"case": name, "verdict": "ERROR",
                      "error": f"{type(exc).__name__}: {exc}",
                      "traceback": traceback.format_exc()[-3000:],
                      "checks": []}
            run_log.error(report["error"])
            run_log.finish("FAIL")
        report["simulator_run_id"] = run_log.run_id
        run["cases"].append(report)
        print(f"  -> {report.get('verdict')} "
              f"checks={len(report.get('checks') or [])} "
              f"failed={[c.get('name') for c in report.get('failed_checks') or []]}",
              flush=True)
    run["finished_at"] = datetime.now(timezone.utc).isoformat()
    run["summary"] = {
        "total": len(run["cases"]),
        "passed": sum(1 for c in run["cases"] if c.get("verdict") == "PASS"),
        "failed": sum(1 for c in run["cases"] if c.get("verdict") == "FAIL"),
        "errors": sum(1 for c in run["cases"] if c.get("verdict") == "ERROR"),
        "unavailable": sum(1 for c in run["cases"]
                           if c.get("verdict") == "UNAVAILABLE"),
    }
    text = json.dumps(run, ensure_ascii=False, indent=2, default=str)
    if ARGS.output:
        out = Path(ARGS.output).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    print(json.dumps(run["summary"], ensure_ascii=False), flush=True)
    return 0 if run["summary"]["passed"] == run["summary"]["total"] else 1


if __name__ == "__main__":
    rc = asyncio.run(main())
    if _OWNS_WORK:
        try:
            shutil.rmtree(_WORK_ROOT, ignore_errors=True)
        except Exception:
            pass
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    except Exception:
        pass
    os._exit(int(rc or 0))
