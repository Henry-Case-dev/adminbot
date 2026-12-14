#!/usr/bin/env python3
"""Test-only harness for MODERATION-FINAL-ACCEPT-01 / MODERATION-MEDIA-RELEASE-01
on exact product 1fa059a40d4d141e78821edc6cba1ba034c58bac (2.58.348).

Only the outside world is simulated: Telegram transport/state, its members,
ballots and Stars invoices/payments.  The product Dispatcher, Direct L1/Writer,
ShopModerationIntake, panel callbacks, pricing, order/ledger, vote lifecycle,
moderation effects and SQLite stores are real candidate code from the isolated
exact-1fa worktree; the model is the real configured product LLM.

This file modifies no product or test source; it only wires existing candidate
modules together and records observed behaviour.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import os
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if ENV_FILE:
    try:
        from dotenv import load_dotenv
        load_dotenv(ENV_FILE, override=False)
    except Exception:  # pragma: no cover - product dependency present on VPS
        pass

from aiogram.types import (  # noqa: E402
    Chat,
    Message,
    PreCheckoutQuery,
    SuccessfulPayment,
    User,
)

from services import shop_votes as votes  # noqa: E402
from services.shop_moderation_intake import (  # noqa: E402
    STATUS_PREVIEW,
    STATUS_PURCHASED,
)
from services.stars_payments import decode_invoice_payload  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    BOT_USERNAME,
    EmptyMemorySeam,
    PRODUCT_KEY,
    SemanticStack,
    build_product_llm,
    has_product_llm,
    json_safe,
    load_product_config_cache,
    model_identity,
    seed_identity_directory,
    session_semantics,
)
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from tests.support.virtual_telegram_sim import (  # noqa: E402
    DEFAULT_CHAT,
    VirtualParticipant,
    build_stack,
    restart,
)

EXPECTED_CANDIDATE = "1fa059a40d4d141e78821edc6cba1ba034c58bac"
EXPECTED_PRODUCT_CODE = "0e2edcdda0adadb97ca119e54da4aecea3046df9"
EXPECTED_CANDIDATE_TREE = "d2c0688fcff0e81d217373e378ddde69105a63bb"
EXPECTED_PRODUCT_TREE = "6865f72d18183cf0b5cf73a5c9ef5f8f9349be77"
EXPECTED_APP_VERSION = "2.58.348"
EXPECTED_ROOT = "/tmp/opencode/moderation-final-348"

PRODUCT_FILE_HASHES = {
    "services/shop_moderation_intent.py":
        "646d788ac26a34de8a0f27d58a768d6af9fcafc9cb2f8a9179e00e10f597cbe6",
    "services/shop_moderation_intake.py":
        "f8b87d96654ce0382f9629d3718f5e661da098f8178c575c7e3c7789aacf07fc",
    "handlers/shop_panel.py":
        "77eb3f59be9b3ab69d44f38edbe193b01ba0daa404dd0115b19704f800a4b6fd",
    "handlers/shop.py":
        "0f541a47b666ce86775ebc0fc0f58e0edd3662fa416b7aadd2c0b24a733149c0",
    "config/settings.py":
        "68f7d30458373ffd8e85ead120eba905cb4f945cd3e1d70040ba8c48e86e4c9d",
    "services/shop_store.py":
        "8e3ef2fc24b5f61320426cb52821269a36b25ac10a30c680a7356a30b9f3c94a",
    "services/shop_service.py":
        "63751028ef53efac5b4eaf69688219d435af1e03533020aabbb4c4eb89cb4ca8",
    "services/shop_votes.py":
        "1f158ab6fec38a7b9e7854c5defb581a7ea85f0d2462e54ba6a320f4830f593d",
    "services/shop_vote_lifecycle.py":
        "bce99f1f11f79160aaff1e49d365badd6629777548914e6025aaad21e56daeb5",
    "services/shop_vote_effects.py":
        "f41b79f6cb6a3257068bb2faffb5feabee5768814a8d6b3eb419ac2c67ea8565",
    "services/direct_l1.py":
        "1792d88a590525c228475a807325ad100362b38e85745c33fafb21bb643bcab2",
    "services/direct_chat_service.py":
        "0b985796a47acf89346ee1e2c2e89871b83974c8768fa6a21ad535fbd9a5ca0f",
    "services/shop_catalog.py":
        "15c68872216903dc47b1e624a75985bc45b0597492a9559366abce5e70351db7",
    "services/shop_panel.py":
        "2ac2f83b8181f105c7a6e8bf67350caddfa08291a903e26707b061a3b88758ea",
    "tests/support/virtual_semantic.py":
        "b4e6d1ceaf5efa47dace3c705a9b4682740dce8b656a1cb84cbd68ac26d89a78",
    "tests/support/virtual_semantic_scenario.py":
        "616bb71ef0dab0f0a2d90dc18ede366484195b1eb84a32472efbaa538c5a1745",
    "tests/support/virtual_telegram_sim.py":
        "595e4c18bf69ce5e62c049a6cf142d7bbbce47ff1aafe446d67745382e1e199e",
    "tests/support/virtual_telegram_log.py":
        "03562c8989731d56874181842c79b1689c274ce1cc67a695830a18226d89a1aa",
    "tests/support/vote_simulation.py":
        "e8978e07c212fa4663d2bece22ae45cb36a4b7eba714d47ad6741ec176d4244e",
    "tests/support/grant_clock.py":
        "8066b9ba0c124abab9776e0465a8401bd719a0d40c5b1490cb97fdd1a991fc3f",
}

SEND_PERMISSIONS = (
    "can_send_messages", "can_send_audios", "can_send_documents",
    "can_send_photos", "can_send_videos", "can_send_video_notes",
    "can_send_voice_notes", "can_send_polls", "can_send_other_messages",
    "can_add_web_page_previews",
)
MEDIA_PERMISSIONS = (
    "can_send_audios", "can_send_documents", "can_send_photos",
    "can_send_videos", "can_send_video_notes", "can_send_voice_notes",
    "can_send_other_messages",
)
MUTE_PERMISSIONS = {name: False for name in SEND_PERMISSIONS}
MEDIA_RESTRICT_PERMISSIONS = {
    **{name: False for name in MEDIA_PERMISSIONS},
    "can_send_messages": True,
    "can_send_polls": True,
    "can_add_web_page_previews": True,
}
MEDIA_ALLOWED_PERMISSIONS = {name: True for name in SEND_PERMISSIONS}

_SHOP_ROUTER_ATTACHED = False


# ── identity ──────────────────────────────────────────────────────────────
def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def candidate_identity() -> dict[str, Any]:
    import config.settings as settings
    root = Path(settings.__file__).resolve().parents[1]
    def git(*args: str) -> str:
        return subprocess.check_output(
            ["git", "-C", str(root), *args], text=True).strip()
    hashes = {}
    for relative, expected in PRODUCT_FILE_HASHES.items():
        path = root / relative
        actual = sha256_file(path) if path.exists() else ""
        hashes[relative] = {"expected": expected, "actual": actual,
                            "ok": actual == expected}
    identity = {
        "settings_root": str(root),
        "expected_root": EXPECTED_ROOT,
        "app_version": str(getattr(settings, "APP_VERSION", "")),
        "head": git("rev-parse", "HEAD"),
        "tree": git("rev-parse", "HEAD^{tree}"),
        "product_code_tree": git("rev-parse",
                                 f"{EXPECTED_PRODUCT_CODE}^{{tree}}"),
        "status_porcelain": git("status", "--porcelain"),
        "expected_candidate": EXPECTED_CANDIDATE,
        "expected_product_code": EXPECTED_PRODUCT_CODE,
        "expected_candidate_tree": EXPECTED_CANDIDATE_TREE,
        "expected_product_tree": EXPECTED_PRODUCT_TREE,
        "files": hashes,
    }
    identity["ok"] = bool(
        identity["settings_root"] == EXPECTED_ROOT
        and identity["app_version"] == EXPECTED_APP_VERSION
        and identity["head"] == EXPECTED_CANDIDATE
        and identity["tree"] == EXPECTED_CANDIDATE_TREE
        and identity["product_code_tree"] == EXPECTED_PRODUCT_TREE
        and identity["status_porcelain"] == ""
        and all(item["ok"] for item in hashes.values())
    )
    if not identity["ok"]:
        raise RuntimeError(f"identity gate failed: {identity}")
    return identity


# ── model recording ───────────────────────────────────────────────────────
class RecordingLLM:
    """Pass-through wrapper recording real model calls without secrets."""

    def __init__(self, client: Any) -> None:
        self.client = client
        self.calls: list[dict[str, Any]] = []
        self.case = ""

    @staticmethod
    def _last_user(messages: Any) -> str:
        for item in reversed(list(messages or [])):
            if isinstance(item, Mapping) and item.get("role") == "user":
                return str(item.get("content") or "")[:1600]
        return ""

    def _record(self, method: str, started: float, raw: Any,
                messages: Any, kwargs: Mapping[str, Any], *,
                error: str = "") -> None:
        rec = {
            "case": self.case,
            "method": method,
            "step": str(kwargs.get("step") or ""),
            "module": str(kwargs.get("module") or ""),
            "purpose": str(kwargs.get("purpose") or ""),
            "duration_ms": int((time.monotonic() - started) * 1000),
            "out_chars": len(str(raw or "")),
            "raw": str(raw or ""),
            "last_user": self._last_user(messages),
        }
        model = kwargs.get("model")
        if model:
            rec["model"] = str(model)
        finish = kwargs.get("finish_reason")
        if finish:
            rec["finish_reason"] = str(finish)
        if error:
            rec["error"] = error
        self.calls.append(rec)

    async def generate(self, messages, *args, **kwargs):
        started = time.monotonic()
        try:
            raw = await self.client.generate(messages, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001 - evidence records real failure
            self._record("generate", started, "", messages, kwargs,
                         error=f"{exc.__class__.__name__}: {exc}")
            raise
        self._record("generate", started, raw, messages, kwargs)
        return raw

    async def generate_with_metadata(self, messages, *args, **kwargs):
        started = time.monotonic()
        try:
            completion = await self.client.generate_with_metadata(
                messages, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            self._record("generate_with_metadata", started, "", messages,
                         kwargs, error=f"{exc.__class__.__name__}: {exc}")
            raise
        self._record(
            "generate_with_metadata", started,
            getattr(completion, "text", ""), messages,
            {**dict(kwargs),
             "finish_reason": getattr(completion, "finish_reason", "")})
        return completion

    async def generate_background(self, messages, *, purpose, **kwargs):
        started = time.monotonic()
        try:
            raw = await self.client.generate_background(
                messages, purpose=purpose, **kwargs)
        except Exception as exc:  # noqa: BLE001
            self._record("generate_background", started, "", messages,
                         {"purpose": purpose, **kwargs},
                         error=f"{exc.__class__.__name__}: {exc}")
            raise
        self._record("generate_background", started, raw, messages,
                     {"purpose": purpose, **kwargs})
        return raw

    async def _post(self, path, payload, *args, **kwargs):
        started = time.monotonic()
        try:
            response = await self.client._post(
                path, payload, *args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            if str(path).endswith("/chat/completions"):
                self._record(
                    "_post_dedicated", started, "",
                    (payload or {}).get("messages") or [],
                    {"step": "l1_planner",
                     "model": (payload or {}).get("model", "")},
                    error=f"{exc.__class__.__name__}: {exc}")
            raise
        if str(path).endswith("/chat/completions"):
            raw = ""
            finish = ""
            try:
                data = response.json()
                choices = data.get("choices") or []
                message = (choices[0].get("message") or {}) if choices else {}
                raw = str(message.get("content") or "")
                finish = str(
                    (choices[0].get("finish_reason") or "") if choices else "")
            except Exception:  # noqa: BLE001
                pass
            self._record(
                "_post_dedicated", started, raw,
                (payload or {}).get("messages") or [],
                {"step": "l1_planner",
                 "model": str((payload or {}).get("model") or ""),
                 "finish_reason": finish})
        return response

    async def close(self):
        return await self.client.close()

    def __getattr__(self, name):
        return getattr(self.client, name)


def llm_errors(llm: RecordingLLM) -> list[dict[str, Any]]:
    return [{"case": c.get("case"), "method": c.get("method"),
             "error": c.get("error")}
            for c in llm.calls if c.get("error")]


# ── virtual Telegram external boundary helpers ─────────────────────────────
def install_virtual_boundary_helpers() -> None:
    from tests.support.virtual_telegram_sim import VirtualTelegramSession
    if not hasattr(VirtualTelegramSession, "_virtual_SendChatAction"):
        async def _virtual_SendChatAction(self, bot, method):
            entry = {
                "chat_id": int(getattr(method, "chat_id", 0) or 0),
                "action": str(getattr(method, "action", "") or ""),
                "at": int(self.clock["now"]),
            }
            if not hasattr(self, "chat_actions"):
                self.chat_actions = []
            self.chat_actions.append(entry)
            return True
        VirtualTelegramSession._virtual_SendChatAction = \
            _virtual_SendChatAction


def attach_shop_router(stack) -> None:
    global _SHOP_ROUTER_ATTACHED
    from handlers import shop as shop_handler
    shop_handler.setup_shop(stack.service)
    if _SHOP_ROUTER_ATTACHED:
        return
    from handlers.shop import shop_router
    try:
        stack.dispatcher.include_router(shop_router)
    except RuntimeError:
        pass
    _SHOP_ROUTER_ATTACHED = True


def set_vote_policy() -> None:
    policy = votes.VotePolicy(poll_seconds=60, quorum=0)
    votes.vote_policy = lambda *a, **k: policy
    import services.shop_vote_lifecycle as lifecycle_module
    lifecycle_module.vote_policy = lambda *a, **k: policy


def make_catalog():
    from services.shop_catalog import MappingSettings, ShopCatalog
    values = {
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.products.moderation.tiers": [
            {"duration_seconds": 600, "price_xtr": 75, "label": "10 минут"},
            {"duration_seconds": 1800, "price_xtr": 75, "label": "30 минут"},
            {"duration_seconds": 3600, "price_xtr": 75, "label": "1 час"},
            {"duration_seconds": 7200, "price_xtr": 75, "label": "2 часа"},
            {"duration_seconds": 172800, "price_xtr": 75, "label": "2 дня"},
        ],
        "shop.moderation.actions.mute.enabled": True,
        "shop.moderation.actions.media_restrict.enabled": True,
        "shop.moderation.actions.media_allow.enabled": True,
        "shop.moderation.actions.media_allow.price_xtr": 75,
    }
    return ShopCatalog(settings=MappingSettings(values)), values


def make_people(settings_owner_id: int) -> tuple[list[VirtualParticipant], dict]:
    buyer = 7001
    if buyer == int(settings_owner_id):
        buyer = 7004
    voters = [v for v in (7002, 7003, 7005, 7006) if v != buyer][:3]
    target = 6003
    target2 = 6004
    if target == int(settings_owner_id):
        target = 6007
    ambiguous = (6101, 6102)
    left = 7201
    people = [
        VirtualParticipant(9001, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(buyer, "member", first_name="Ирина",
                           username=f"u{buyer}"),
        VirtualParticipant(voters[0], "member", first_name="Олег",
                           username=f"u{voters[0]}"),
        VirtualParticipant(voters[1], "member", first_name="Марина",
                           username=f"u{voters[1]}"),
        VirtualParticipant(voters[2], "member", first_name="Кирилл",
                           username=f"u{voters[2]}"),
        VirtualParticipant(target, "member", first_name="Диего",
                           username=f"u{target}"),
        VirtualParticipant(target2, "member", first_name="Мари",
                           username=f"u{target2}"),
        VirtualParticipant(ambiguous[0], "member", first_name="Тони",
                           username="toni1"),
        VirtualParticipant(ambiguous[1], "member", first_name="Тони",
                           username="toni2"),
        VirtualParticipant(left, "left", first_name="Ушедший",
                           username=f"u{left}"),
        VirtualParticipant(30000, "bot", first_name="Бот",
                           username="adminbot"),
    ]
    meta = {
        "buyer": buyer,
        "voters": voters,
        "target": target,
        "target_name": "Диего",
        "target2": target2,
        "target2_name": "Мари",
        "ambiguous": list(ambiguous),
        "left": left,
        "bot": 30000,
        "chat_owner": 9001,
        "settings_owner_id_sha256": hashlib.sha256(
            str(settings_owner_id).encode()).hexdigest(),
        "buyer_is_settings_owner": buyer == int(settings_owner_id),
        "buyer_is_stand_chat_owner": False,
    }
    return people, meta


# ── wiring/restart ─────────────────────────────────────────────────────────
async def build_stand(work: Path, *, llm: Any,
                      participants: Sequence[VirtualParticipant],
                      catalog: Any, seed: int = 348) -> SemanticStack:
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services import shop_panel as panel
    from services.direct_chat_service import (
        DirectChatService, DirectChatThrottle)
    from services.shop_moderation_intake import ShopModerationIntake
    from services.summary_aliases import AliasResolver

    install_virtual_boundary_helpers()
    work = Path(work)
    work.mkdir(parents=True, exist_ok=True)
    people = tuple(participants)
    stack = await build_stack(
        work, price=0, member_count=len(people), participants=people,
        seed=seed, strict=True, catalog=catalog)
    await seed_identity_directory(stack, people, chat_id=DEFAULT_CHAT)
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=llm,
        db=stack.db, now_fn=lambda: int(stack.clock["now"]))
    shop_votes_handler.setup_shop_votes(intake=intake,
                                        lifecycle=stack.lifecycle)
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    panel_handler._sessions = panel.SessionStore()
    direct = DirectChatService(
        EmptyMemorySeam(), stack.db, llm, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(50, 0.0),
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
    attach_shop_router(stack)
    set_vote_policy()
    return SemanticStack(
        stack=stack, intake=intake, direct=direct, llm=llm,
        participants=people, chat_id=int(DEFAULT_CHAT))


async def rebuild_after_restart(sem: SemanticStack, *, llm: Any,
                                participants: Sequence[VirtualParticipant],
                                catalog: Any) -> SemanticStack:
    from handlers import shop_panel as panel_handler
    from handlers import shop_votes as shop_votes_handler
    from handlers.direct_chat import setup_direct_chat
    from handlers.shop_service_cancel import execute_service_request
    from services import shop_panel as panel
    from services.direct_chat_service import (
        DirectChatService, DirectChatThrottle)
    from services.shop_moderation_intake import ShopModerationIntake
    from services.summary_aliases import AliasResolver

    old_stack = sem.stack
    new_stack = await restart(old_stack)
    # restart() rebuilds services without the custom stand catalog; reattach
    # the same immutable test catalog to every consumer.
    new_stack.catalog = catalog
    new_stack.service.catalog = catalog
    new_stack.orders.catalog = catalog
    provider = getattr(new_stack.service, "context_provider", None)
    if provider is not None:
        provider._catalog = catalog
    intake = ShopModerationIntake(
        store=new_stack.vote_store, service=new_stack.service, llm=llm,
        db=new_stack.db, now_fn=lambda: int(new_stack.clock["now"]))
    shop_votes_handler.setup_shop_votes(intake=intake,
                                        lifecycle=new_stack.lifecycle)
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(new_stack.service)
    panel_handler._sessions = panel.SessionStore()
    direct = DirectChatService(
        EmptyMemorySeam(), new_stack.db, llm, AliasResolver("{}"),
        bot_id=new_stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(50, 0.0),
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    setup_direct_chat(direct, new_stack.bot.id, BOT_USERNAME)
    attach_shop_router(new_stack)
    set_vote_policy()
    return SemanticStack(
        stack=new_stack, intake=intake, direct=direct, llm=llm,
        participants=tuple(participants), chat_id=int(sem.chat_id))


# ── product state reads / event capture ────────────────────────────────────
def _buttons(message: Mapping[str, Any] | None) -> list[dict[str, str]]:
    if not message:
        return []
    markup = message.get("reply_markup")
    rows = getattr(markup, "inline_keyboard", None)
    if rows is None and isinstance(markup, Mapping):
        rows = markup.get("inline_keyboard") or []
    out: list[dict[str, str]] = []
    for row in rows or []:
        for button in row:
            if isinstance(button, Mapping):
                text = button.get("text")
                data = button.get("callback_data") or button.get("url") or ""
            else:
                text = getattr(button, "text", "")
                data = (getattr(button, "callback_data", "")
                        or getattr(button, "url", "") or "")
            out.append({"text": str(text or ""), "data": str(data or "")})
    return out


def find_card(sem: SemanticStack, message_id: int | None
              ) -> dict[str, Any] | None:
    if not message_id:
        return None
    for source in (sem.stack.session.messages,
                   sem.stack.session.rich_messages):
        for item in reversed(source):
            if int(item.get("message_id") or 0) == int(message_id):
                return dict(item)
    return None


def messages_between(sem: SemanticStack, before: int,
                     before_rich: int) -> list[dict[str, Any]]:
    out = [dict(item) for item in sem.stack.session.messages[before:]]
    out += [dict(item) for item in sem.stack.session.rich_messages[before_rich:]]
    return out


def panel_button(sem: SemanticStack, user_id: int, prefix: str
                 ) -> tuple[int, str, str] | None:
    """Current panel button matching prefix and current panel token."""
    panel = sem.panel_session(user_id)
    if panel is None:
        return None
    token = str(getattr(panel, "token", "") or "")
    message_id = getattr(panel, "session_message_id", None)
    if not token or message_id is None:
        return None
    for source in (sem.stack.session.messages,
                   sem.stack.session.rich_messages):
        for item in reversed(source):
            if int(item.get("message_id") or 0) != int(message_id):
                continue
            for button in _buttons(item):
                data = button["data"]
                parts = data.split(":")
                if (data.startswith(prefix + ":") and len(parts) >= 3
                        and parts[2] == token):
                    return int(message_id), data, button["text"]
    return None


def confirm_button(sem: SemanticStack, user_id: int):
    return panel_button(sem, user_id, "sp:ic")


def cancel_button(sem: SemanticStack, user_id: int):
    return panel_button(sem, user_id, "sp:ix")


def preview_snapshot(sem: SemanticStack, user_id: int) -> dict[str, Any]:
    panel = sem.panel_session(user_id)
    session_id = str(getattr(panel, "intake_session_id", "") or "")
    snapshot = (sem.session_snapshot_by_id(user_id, session_id)
                if session_id else sem.session_snapshot(user_id))
    observed = session_semantics(snapshot)
    intent = dict(getattr(snapshot, "intent", None) or {}) if snapshot else {}
    params = dict(intent.get("params") or {})
    raw_preview = dict(getattr(snapshot, "preview", None) or {})
    capability = (str(intent.get("capability") or "")
                  or str(params.get("capability") or "")
                  or str(params.get("action") or ""))
    observed.update({
        "capability": capability,
        "session_id": str(getattr(snapshot, "session_id", "") or ""),
        "order_id": str(getattr(snapshot, "order_id", "") or ""),
        "revision": int(getattr(snapshot, "revision", 0) or 0),
        "indefinite": bool(
            params.get("indefinite") or intent.get("indefinite")),
        "match_media": str(
            params.get("match_media") or intent.get("match_media") or ""),
        "intent_action": str(params.get("action") or ""),
        "price_text": raw_preview.get("price_text"),
        "conditions": raw_preview.get("conditions"),
        "owner_privilege": raw_preview.get("owner_privilege"),
        "effective_price_xtr": raw_preview.get("effective_price_xtr"),
        "base_price_xtr": raw_preview.get("base_price_xtr"),
        "authorization": raw_preview.get("authorization"),
        "fingerprint": raw_preview.get("fingerprint"),
        "restriction_state": raw_preview.get("restriction_state"),
        "tier_id": raw_preview.get("tier_id"),
        "missing": list(getattr(snapshot, "missing", ()) or ()),
        "question": str(getattr(snapshot, "question", "") or ""),
        "panel_stage": str(getattr(panel, "stage", "") or ""),
        "panel_token": str(getattr(panel, "token", "") or ""),
        "preview_message_id": sem.preview_message_id(user_id),
    })
    return observed


def target_state(stack, user_id: int) -> dict[str, Any]:
    state = stack.session.member_state(int(user_id))
    return {
        "status": state.status,
        "is_member": bool(state.is_member),
        "until_date": int(state.until_date),
        "permissions": dict(state.permissions or {}),
        "prior_status": getattr(state, "prior_status", ""),
    }


def order_snapshot(order: Any) -> dict[str, Any]:
    quote = getattr(order, "quote", None)
    terms = dict(getattr(quote, "terms", {}) or {}) if quote else {}
    return {
        "order_id": str(getattr(order, "order_id", "")),
        "buyer_user_id": getattr(order, "buyer_user_id", None),
        "status": str(getattr(getattr(order, "status", None), "value",
                              getattr(order, "status", ""))),
        "financial_state": str(getattr(
            getattr(order, "financial_state", None), "value",
            getattr(order, "financial_state", ""))),
        "quote_duration_seconds": getattr(quote, "duration_seconds", None)
        if quote else None,
        "quote_actual_price_xtr": getattr(quote, "actual_price_xtr", None)
        if quote else None,
        "quote_list_price_xtr": getattr(quote, "list_price_xtr", None)
        if quote else None,
        "authorization_source": str(getattr(
            getattr(quote, "authorization_source", None), "value",
            getattr(quote, "authorization_source", "")) if quote else ""),
        "terms_params": json_safe(terms.get("params") or {}),
        "target": json_safe(getattr(order, "target", None)),
    }


def ledger_snapshot(stack, order_id: str) -> dict[str, Any]:
    entries = list(stack.shop_store.entries_for_order(order_id))
    return {
        "entries": len(entries),
        "sum_xtr": sum(int(e.amount_xtr) for e in entries),
        "kinds": [str(getattr(e.kind, "value", e.kind)) for e in entries],
        "amounts": [int(e.amount_xtr) for e in entries],
        "balance_xtr": int(stack.shop_store.balance_xtr()),
    }


def refunds_snapshot(stack) -> list[dict[str, Any]]:
    return [dict(item) for item in getattr(stack.session, "refunds", [])]


def all_buyer_orders(stack, buyer: int) -> list[dict[str, Any]]:
    return [order_snapshot(o)
            for o in stack.shop_store.list_by_user(int(buyer))]


async def send_natural(sem: SemanticStack, run: Any, *, case_id: str,
                       actor: int, text: str) -> dict[str, Any]:
    sem.llm.case = case_id
    before = sem.bot_messages_count()
    before_rich = len(sem.stack.session.rich_messages)
    await sem.send_text(int(actor), text, run_log=run)
    await asyncio.sleep(0)
    replies = messages_between(sem, before, before_rich)
    return {
        "case_id": case_id,
        "actor": int(actor),
        "text": str(text),
        "replies": [
            {"message_id": m.get("message_id"),
             "text": m.get("text"),
             "buttons": _buttons(m)}
            for m in replies],
    }


async def send_reply_to_card(sem: SemanticStack, run: Any, *, case_id: str,
                             actor: int, text: str, card_message_id: int,
                             card_text: str = "") -> dict[str, Any]:
    sem.llm.case = case_id
    participant = sem._participant(actor)
    bot_message = Message(
        message_id=int(card_message_id), date=sem._clock(),
        chat=Chat(id=int(sem.chat_id), type="supergroup",
                  title="Виртуальная тестовая"),
        from_user=User(id=int(sem.stack.bot.id), is_bot=True,
                       first_name="Бот", username=BOT_USERNAME),
        text=str(card_text or ""))
    message = Message(
        message_id=sem._message_id(), date=sem._clock(),
        chat=Chat(id=int(sem.chat_id), type="supergroup",
                  title="Виртуальная тестовая"),
        from_user=User(
            id=int(actor), is_bot=False,
            first_name=participant.first_name or f"U{int(actor)}",
            username=participant.username),
        text=str(text), reply_to_message=bot_message)
    before = sem.bot_messages_count()
    before_rich = len(sem.stack.session.rich_messages)
    run.event("user_message", source="virtual_participant",
              user_id=int(actor), name=participant.display_name,
              message_id=message.message_id, text=str(text),
              reply_to=card_message_id)
    await sem.stack.feed(message=message)
    await asyncio.sleep(0)
    replies = messages_between(sem, before, before_rich)
    return {
        "case_id": case_id,
        "actor": int(actor),
        "text": str(text),
        "reply_to": int(card_message_id),
        "replies": [
            {"message_id": m.get("message_id"), "text": m.get("text"),
             "buttons": _buttons(m)}
            for m in replies],
    }


async def cleanup_open_draft(sem: SemanticStack, buyer: int,
                             *, run: Any = None) -> dict[str, Any]:
    """Cancel a leftover negative-control draft using the current product
    cancel callback first (no charge), then durable intake cancel if needed."""
    info: dict[str, Any] = {"had_panel": sem.panel_session(buyer) is not None}
    panel = sem.panel_session(buyer)
    if panel is None:
        return info
    btn = cancel_button(sem, buyer)
    if btn is not None and run is not None:
        info["cancel_button"] = btn
        info["cancel_click"] = await click_callback(
            sem, run, actor=int(buyer), data=btn[1], message_id=int(btn[0]))
    session = sem.session(buyer)
    if session is not None and str(getattr(session, "state", "")) not in (
            "cancelled", "purchased", "expired"):
        try:
            outcome = await sem.intake.cancel(
                user_id=int(buyer), chat_id=int(sem.chat_id),
                session_id=str(session.session_id))
            info["intake_cancel_status"] = str(getattr(
                outcome, "status", outcome))
        except Exception as exc:  # noqa: BLE001
            info["intake_cancel_error"] = f"{exc.__class__.__name__}: {exc}"
    from handlers import shop_panel as panel_handler
    store = getattr(panel_handler, "_sessions", None)
    if store is not None and hasattr(store, "by_token_any"):
        try:
            fresh = store.by_token_any(str(panel.token))
            if fresh is not None and str(getattr(fresh, "stage", "")) not in (
                    "done", "cancelled"):
                fresh.stage = "cancelled"
                fresh.superseded = True
        except Exception:  # noqa: BLE001
            pass
    session_after = sem.session(buyer)
    info["panel_after"] = sem.panel_session(buyer)
    info["session_state_after"] = str(getattr(
        session_after, "state", "") or "")
    return info


async def click_callback(sem: SemanticStack, run: Any, *, actor: int,
                         data: str, message_id: int) -> dict[str, Any]:
    before_answers = len(sem.stack.session.callback_answers)
    before_msgs = sem.bot_messages_count()
    before_rich = len(sem.stack.session.rich_messages)
    await sem.click(int(actor), data, message_id=int(message_id),
                    run_log=run)
    await asyncio.sleep(0)
    new_answers = [dict(a) for a in
                   sem.stack.session.callback_answers[before_answers:]]
    new_messages = messages_between(sem, before_msgs, before_rich)
    return {
        "callback_answers": new_answers,
        "messages": [
            {"message_id": m.get("message_id"), "text": m.get("text"),
             "buttons": _buttons(m)}
            for m in new_messages],
    }


def parse_l1_for_case(llm: RecordingLLM, case_id: str) -> dict[str, Any]:
    for call in reversed(llm.calls):
        if call.get("case") != case_id:
            continue
        step = str(call.get("step") or "")
        if step != "l1_planner":
            continue
        raw = str(call.get("raw") or "").strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        try:
            return json.loads(raw)
        except Exception:  # noqa: BLE001
            return {"_raw": raw, "_parse_error": True}
    return {}


def parse_intent_calls_for_case(llm: RecordingLLM,
                                case_id: str) -> list[dict[str, Any]]:
    out = []
    for call in llm.calls:
        if call.get("case") != case_id:
            continue
        if call.get("purpose") != "shop_moderation_intent":
            continue
        raw = str(call.get("raw") or "").strip()
        if raw.startswith("```"):
            raw = raw.split("\n", 1)[-1].rsplit("```", 1)[0].strip()
        try:
            parsed = json.loads(raw)
        except Exception:  # noqa: BLE001
            parsed = {"_raw": raw, "_parse_error": True}
        out.append(parsed)
    return out


def _invoice_payload(invoice: Any) -> str:
    if isinstance(invoice, Mapping):
        payload = invoice.get("payload") or invoice.get("invoice_payload")
    else:
        payload = getattr(invoice, "payload", None)
    if not payload:
        raise ValueError("invoice has no payload")
    return str(payload)


def _invoice_amount(invoice: Any) -> int:
    if isinstance(invoice, Mapping):
        amount = invoice.get("amount_xtr", invoice.get("amount"))
    else:
        amount = getattr(invoice, "amount_xtr", None)
    if amount is None:
        raise ValueError("invoice amount is unknown")
    return int(amount)


async def pay_invoice_via_updates(stack, run: Any, invoice: Any, *,
                                  buyer: int, chat_id: int,
                                  charge_id: str,
                                  case_id: str) -> dict[str, Any]:
    """Drive one real PreCheckoutQuery + successful_payment Update cycle."""
    payload = _invoice_payload(invoice)
    amount = _invoice_amount(invoice)
    stack.update_id += 1
    query = PreCheckoutQuery(
        id=f"pcq-{chat_id}-{stack.update_id}-{charge_id}",
        from_user=User(id=int(buyer), is_bot=False,
                       first_name="Ирина", username=f"u{buyer}"),
        currency="XTR", total_amount=amount, invoice_payload=payload)
    before_answers = len(stack.session.precheckout_answers)
    await stack.feed(pre_checkout_query=query)
    answers = [answer for answer in stack.session.precheckout_answers
               if answer.get("pre_checkout_query_id") == query.id]
    answer = answers[-1] if answers else None
    result: dict[str, Any] = {
        "invoice_payload": payload,
        "amount_xtr": amount,
        "pre_checkout_query_id": query.id,
        "precheckout_answers_delta": [
            dict(a) for a in stack.session.precheckout_answers[before_answers:]
        ],
        "pre_checkout_ok": bool(answer["ok"]) if answer else False,
        "precheckout_error": (answer.get("error_message")
                              if answer else "no_answer"),
        "paid": False,
    }
    if not answer or not answer["ok"]:
        result["reason"] = "pre_checkout_rejected"
        return result
    try:
        decoded = decode_invoice_payload(
            payload, secret=stack.service.payload_secret)
        result["decode"] = {"order_id": decoded.order_id,
                            "nonce": decoded.nonce,
                            "amount_xtr": decoded.amount_xtr}
    except Exception as exc:  # noqa: BLE001
        result["decode"] = {"error": f"{exc.__class__.__name__}: {exc}"}
    before_msgs = stack.session.messages.__len__()
    before_rich = len(stack.session.rich_messages)
    stack.update_id += 1
    message = Message(
        message_id=int(stack.session._next_id()),
        date=datetime.fromtimestamp(int(stack.clock["now"]),
                                    tz=timezone.utc),
        chat=Chat(id=int(chat_id), type="supergroup"),
        from_user=User(id=int(buyer), is_bot=False,
                       first_name="Ирина", username=f"u{buyer}"),
        successful_payment=SuccessfulPayment(
            currency="XTR", total_amount=amount, invoice_payload=payload,
            telegram_payment_charge_id=str(charge_id),
            provider_payment_charge_id=f"provider:{charge_id}",
            shipping_option_id=None))
    await stack.feed(message=message)
    await asyncio.sleep(0)
    new_msgs = messages_between_from(stack, before_msgs, before_rich)
    result["paid"] = True
    result["charge_id"] = str(charge_id)
    result["payment_reply_messages"] = [
        {"message_id": m.get("message_id"), "text": m.get("text")}
        for m in new_msgs]
    run.event("stars_payment", source="product_payment_boundary",
              case=case_id, amount_xtr=amount, paid=True,
              pre_checkout_ok=True,
              order_id=(result.get("decode") or {}).get("order_id"),
              charge_id=str(charge_id))
    return result


def messages_between_from(stack, before: int, before_rich: int
                          ) -> list[dict[str, Any]]:
    out = [dict(item) for item in stack.session.messages[before:]]
    out += [dict(item) for item in stack.session.rich_messages[before_rich:]]
    return out


async def confirm_pay_and_vote(
        sem: SemanticStack, run: Any, *, case_id: str, buyer: int,
        preview: Mapping[str, Any], target_user_id: int,
        yes_voters: Sequence[int], no_voters: Sequence[int] = (),
        charge_id: str) -> dict[str, Any]:
    """Click the current panel confirm, pay XTR invoice via real Updates,
    publish/cast/close the real vote, execute the real effect and snapshot
    order/ledger/refunds/target state."""
    stack = sem.stack
    record: dict[str, Any] = {"case_id": case_id}
    button = confirm_button(sem, buyer)
    if button is None:
        record["error"] = "no_current_confirm_button"
        return record
    message_id, callback_data, button_text = button
    record["confirm_button"] = {
        "message_id": int(message_id),
        "data": callback_data,
        "text": button_text,
        "panel_token": str(getattr(sem.panel_session(buyer), "token", "")),
    }
    invoices_before = len(stack.session.invoices)
    orders_before = len(stack.shop_store.list_by_user(int(buyer)))
    click_res = await click_callback(
        sem, run, actor=int(buyer), data=callback_data,
        message_id=int(message_id))
    record["confirm_click"] = click_res
    preview_session_id = str(preview.get("session_id") or "")
    after_confirm = preview_snapshot(sem, buyer)
    if (not after_confirm.get("state") or not after_confirm.get("order_id")) \
            and preview_session_id:
        stored = sem.session_snapshot_by_id(int(buyer), preview_session_id)
        if stored is not None:
            sem_after = session_semantics(stored)
            after_confirm.update({
                "state": sem_after.get("state"),
                "capability": sem_after.get("capability")
                or after_confirm.get("capability", ""),
                "target_user_id": sem_after.get("target_user_id"),
                "duration_seconds": sem_after.get("duration_seconds"),
                "price_xtr": sem_after.get("price_xtr"),
                "session_id": preview_session_id,
                "order_id": str(getattr(stored, "order_id", "") or ""),
            })
    record["after_confirm"] = after_confirm
    order_id = str(after_confirm.get("order_id") or "")
    record["order_id"] = order_id
    if not order_id:
        # Panel session may store order id only in panel; check orders delta.
        orders_now = stack.shop_store.list_by_user(int(buyer))
        if len(orders_now) > orders_before:
            order_id = str(orders_now[-1].order_id)
            record["order_id"] = order_id
    record["orders_after_confirm"] = all_buyer_orders(stack, buyer)
    record["order_after_confirm"] = (
        order_snapshot(stack.shop_store.get(order_id))
        if order_id and stack.shop_store.get(order_id) else None)
    new_invoices = [dict(inv) if isinstance(inv, Mapping) else inv
                    for inv in stack.session.invoices[invoices_before:]]
    record["invoices_delta"] = new_invoices
    record["invoice"] = new_invoices[-1] if new_invoices else None
    if not order_id or not new_invoices:
        record["error"] = "no_order_or_invoice_after_confirm"
        return record
    invoice = stack.session.invoices[-1]
    record["payment"] = await pay_invoice_via_updates(
        stack, run, invoice, buyer=int(buyer), chat_id=int(sem.chat_id),
        charge_id=charge_id, case_id=case_id)
    record["order_after_payment"] = order_snapshot(
        stack.shop_store.get(order_id))
    record["ledger_after_payment"] = ledger_snapshot(stack, order_id)
    record["refunds_after_payment"] = refunds_snapshot(stack)
    vote = await publish_vote_for_order(stack, order_id)
    if vote is None:
        record["error"] = "no_vote_published"
        return record
    poll = stack.session.poll_snapshot(vote.poll_id)
    record["vote_published"] = {
        "vote_id": vote.vote_id,
        "poll_id": vote.poll_id,
        "state": str(vote.state),
        "question": poll.get("question"),
        "closes_at": int(poll.get("closes_at") or 0),
        "poll_id_virtual": poll.get("poll_id"),
        "message_id": poll.get("message_id"),
        "options": [getattr(opt, "text", str(opt))
                    for opt in []],
    }
    run.event("vote_published", source="product_lifecycle", case=case_id,
              vote_id=vote.vote_id, poll_id=vote.poll_id,
              question=poll.get("question"))
    for voter in yes_voters:
        await stack.cast(vote.vote_id, int(voter), votes.OPTION_YES)
    for voter in no_voters:
        await stack.cast(vote.vote_id, int(voter), votes.OPTION_NO)
    poll_after_cast = stack.session.poll_snapshot(vote.poll_id)
    record["poll_after_cast"] = {
        "ballots": {str(k): list(v) for k, v in
                    (poll_after_cast.get("ballots") or {}).items()},
        "total_voter_count": poll_after_cast.get("total_voter_count"),
    }
    result_before = sem.bot_messages_count()
    result_before_rich = len(stack.session.rich_messages)
    await close_and_finalize_vote(stack, vote)
    # One more idempotent worker tick must not duplicate the result.
    await stack.run_vote_worker()
    effect_clock = int(stack.clock["now"])
    result_messages = messages_between(
        sem, result_before, result_before_rich)
    row = stack.vote_store.get(vote.vote_id)
    result = dict(getattr(row, "result", {}) or {})
    vote_events = [dict(item) for item in stack.vote_store.events(vote.vote_id)]
    result_events = [e for e in vote_events
                     if e.get("action") == "public_result_sent"]
    result_mid = (_result_message_id(result_events)
                  if result_events else None)
    result_card = find_card(sem, result_mid)
    record.update({
        "vote_final_state": str(row.state) if row is not None else "",
        "vote_result": {
            "yes": result.get("yes"),
            "no": result.get("no"),
            "approved": result.get("approved"),
            "effect_capability": result.get("effect_capability"),
            "effect_state": result.get("effect_state"),
            "effect_reason": (result.get("effect_reason")
                              or result.get("reason")),
            "duration": result.get("duration"),
        },
        "vote_events": vote_events,
        "public_result_sent_events": result_events,
        "public_result_message_id": result_mid,
        "public_result_message": (
            {"message_id": result_card.get("message_id"),
             "text": result_card.get("text"),
             "buttons": _buttons(result_card)} if result_card else None),
        "result_messages": [
            {"message_id": m.get("message_id"), "text": m.get("text"),
             "buttons": _buttons(m)} for m in result_messages],
        "effect_clock": effect_clock,
        "order": order_snapshot(stack.shop_store.get(order_id)),
        "ledger_entries": ledger_snapshot(stack, order_id),
        "refunds": refunds_snapshot(stack),
        "target_state": target_state(stack, int(target_user_id)),
        "until_minus_effect_clock": (
            int(target_state(stack, int(target_user_id)).get("until_date")
                or 0) - int(effect_clock)
            if int(target_state(stack, int(target_user_id)).get("until_date")
                   or 0) > 0 else None),
        "restricted_calls": [
            dict(item) for item in stack.session.restricted
            if int(item.get("user_id") or 0) == int(target_user_id)],
    })
    run.event("vote_finalized", source="product_lifecycle", case=case_id,
              vote_id=vote.vote_id, state=str(row.state) if row else "",
              yes=result.get("yes"), no=result.get("no"),
              approved=result.get("approved"),
              effect_capability=result.get("effect_capability"),
              effect_state=result.get("effect_state"))
    return record


async def publish_vote_for_order(stack, order_id: str,
                                 attempts: int = 8) -> Any:
    for _ in range(int(attempts)):
        await stack.run_shop_worker()
        rows = stack.vote_store.list_for_order(str(order_id))
        if rows:
            return rows[-1]
    return None


async def close_and_finalize_vote(stack, vote) -> None:
    poll = stack.session.poll_snapshot(vote.poll_id)
    closes_at = int(poll.get("closes_at") or 0)
    current = int(stack.clock["now"])
    delta = max(1, closes_at - current + 1) if closes_at > current else 601
    stack.advance(delta)
    await stack.run_vote_worker()
    row = stack.vote_store.get(vote.vote_id)
    if row is not None and str(row.state) not in (
            votes.VOTE_EXECUTED, votes.VOTE_REJECTED,
            votes.VOTE_EXPIRED, votes.VOTE_CANCELLED):
        await stack.finalize(vote.vote_id)
    # Let the existing pending-result delivery finish; it must be idempotent.
    await stack.run_vote_worker()


def _result_message_id(events: Sequence[Mapping[str, Any]]) -> int | None:
    for event in events:
        detail = str(event.get("detail") or "")
        for part in detail.split(";"):
            if part.startswith("message="):
                try:
                    return int(part.split("=", 1)[1])
                except (TypeError, ValueError):
                    return None
    return None


async def ask_question(sem: SemanticStack, run: Any, *, case_id: str,
                       actor: int, text: str) -> dict[str, Any]:
    return await send_natural(sem, run, case_id=case_id, actor=actor,
                              text=text)


def internal_token_hits(text: str) -> list[str]:
    import re
    pattern = re.compile(
        r"\b(media_restrict|media_allow|target_user_id|until_date|"
        r"stars_paid|delivered|admin_bypass|sp:ic|sp:ix|sp:ie|"
        r"intake_preview|condition_not_applicable|target_not_member|"
        r"target_source_unavailable|applied|enum|null|None)\b", re.I)
    return sorted({m.group(0) for m in pattern.finditer(str(text or ""))})


__all__ = [name for name in globals() if not name.startswith("__")]
