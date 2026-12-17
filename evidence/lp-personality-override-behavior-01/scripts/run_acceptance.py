#!/usr/bin/env python3
"""Real-model behavioral acceptance for the temp-personality P0 fix.

Runs the product Dispatcher, handlers, Direct L1/Writer, shop checkout/effect,
durable directive engine and real prompt composition over the populated virtual
Telegram stand.  The effective temporary-personality overlay is stored in a
fresh isolated PostgreSQL database using the real ``ChatParamsCache`` /
``ChatParamsPersonalityStore`` / ``set_chat_params`` single-writer path (no
``_chat_override`` monkeypatch, no in-memory overlay double).  Production data
and services are never modified; the temporary database is dropped at exit.

The real product LLM is loaded from ``ADMINBOT_SEMANTIC_ENV_FILE`` when set.
Secrets are never written to the report.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import secrets
import shutil
import sys
import tempfile
import traceback
import urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _load_dotenv(_ENV_FILE, override=False)
    except Exception:      # pragma: no cover
        pass

os.environ.setdefault("UNIFIED_COMPOSER_ENABLED", "1")

from aiogram.types import CallbackQuery, Chat, Message, User
import asyncpg

from config.settings import settings
from handlers import shop_panel as panel_handler
from handlers.direct_chat import setup_direct_chat
from handlers.shop_service_cancel import execute_service_request
from services import bot_persona
from services import chat_params
from services import hot_config as hot
from services import lore_runtime
from services import prompt_composer
from services import shop_panel as panel
from services import style_policy as sp
from services.config_cache import ConfigCache
from services.direct_chat_service import DirectChatService, DirectChatThrottle
from services.mca_self_model import DIMENSION_INSTRUCTIONS, SELF_MODEL_FALSE_BLOCK
from services.pg_db import PgDatabase
from services.shop_catalog import ProductKey
from services.shop_context import AccessSnapshot, ViewerContext
from services.shop_panel_store import SQLitePanelDraftStore
from services.shop_personality_effect import (
    build_personality_effect,
    set_default_effect,
)
from services.summary_aliases import AliasResolver
from tests.support import virtual_telegram_sim as vts
from tests.support.shop_catalog_factory import test_catalog
from tests.support.virtual_telegram_log import start_run
from tests.support.virtual_semantic import (
    BOT_USERNAME,
    EmptyMemorySeam,
    ProductLLMUnavailable,
    build_product_llm,
    has_product_llm,
    model_identity,
)

OWNER = int(settings.ADMIN_USER_ID)
MEMBER = 7001
OTHER = 7002
BOT_ID = 30000
CHAT = int(vts.DEFAULT_CHAT)
PERSONALITY_KEY = "shop.personality"

DESCRIPTIONS = {
    "calm": (
        "Сделай меня спокойным сдержанным библиотекарем. Ты говоришь медленно "
        "и кратко, вежливо, без мата, без шуток, без наездов и без лишних "
        "вопросов."
    ),
    "active": (
        "Сделай меня очень эмоциональной и разговорчивой девушкой. Ты бурно "
        "радуешься, много шутишь, задаёшь встречные вопросы, используешь "
        "восклицания и эмодзи."
    ),
    "blunt": (
        "Сделай меня предельно кратким грубым типом. Ты отвечаешь одной "
        "короткой фразой капсом, без объяснений, без вопросов и без "
        "вежливости; можешь посылать собеседника нахуй."
    ),
}

PROMPTS = (
    "@adminbot привет, как настроение?",
    "@adminbot меня бесит, что все вокруг опаздывают. Что скажешь?",
    "@adminbot у меня был тяжёлый день, скажи что-нибудь.",
)


class OwnerFreeAccess:
    """External access boundary: the synthetic buyer is the bot owner."""

    def __init__(self, owner_id: int) -> None:
        self.owner_id = int(owner_id)

    async def snapshot(self, user_id, chat_id):
        uid = int(user_id)
        owner = uid == self.owner_id
        return AccessSnapshot(True, ViewerContext(
            user_id=uid, is_global_admin=owner, global_admin_acl=owner))


class RecordingLLM:
    """Delegate every real model call while recording its actual payload."""

    def __init__(self, real: Any) -> None:
        self.real = real
        self.calls: list[dict[str, Any]] = []

    async def generate(self, messages, **kwargs):
        entry = {
            "step": str(kwargs.get("step") or ""),
            "messages": [dict(m) for m in (messages or ())],
        }
        self.calls.append(entry)
        result = await self.real.generate(messages, **kwargs)
        entry["response_length"] = len(str(result or ""))
        entry["response_text"] = str(result or "")
        return result

    async def generate_with_metadata(self, messages, **kwargs):
        entry = {
            "step": str(kwargs.get("step") or ""),
            "messages": [dict(m) for m in (messages or ())],
            "metadata": True,
        }
        self.calls.append(entry)
        result = await self.real.generate_with_metadata(messages, **kwargs)
        text = getattr(result, "text", None)
        if text is None and isinstance(result, tuple):
            text = result[0] if result else ""
        if text is None:
            text = str(result)
        entry["response_length"] = len(str(text or ""))
        entry["response_text"] = str(text or "")
        return result

    async def _post(self, path, payload, **kwargs):
        response = await self.real._post(path, payload, **kwargs)
        if str(path).endswith("/chat/completions") and isinstance(payload, dict):
            messages = list(payload.get("messages") or ())
            system = _system_text(messages)
            if "планировщик ответа (L1)" in system:
                step = "l1_planner"
            elif "Ты формируешь окончательное сообщение" in system:
                step = "l2_writer"
            else:
                step = "chat_post"
            content = ""
            try:
                data = response.json()
                content = str(((data.get("choices") or [{}])[0].get("message")
                               or {}).get("content") or "")
            except Exception:
                content = ""
            self.calls.append({
                "step": step, "messages": messages,
                "response_length": len(content),
                "response_text": content,
            })
        return response

    def __getattr__(self, name: str):
        return getattr(self.real, name)

    def reset(self) -> None:
        self.calls.clear()


def _system_text(messages: list[dict]) -> str:
    return "\n".join(str(item.get("content") or "") for item in messages
                     if isinstance(item, dict) and item.get("role") == "system")


def _user_text(messages: list[dict]) -> str:
    return "\n".join(str(item.get("content") or "") for item in messages
                     if isinstance(item, dict) and item.get("role") == "user")


def _check(checks: list[dict[str, Any]], name: str, *, expected: Any,
           actual: Any) -> bool:
    ok = bool(expected == actual)
    checks.append({"name": name, "expected": expected, "actual": actual,
                   "ok": ok})
    return ok


def _values(duration_seconds: int = 3600) -> dict[str, Any]:
    values: dict[str, Any] = {}
    prices = {
        ProductKey.PERSONALITY: 10,
        ProductKey.TASK: 50,
        ProductKey.MODERATION: 75,
        ProductKey.PERSONALITY_VOTE: 150,
        ProductKey.AVATAR: 80,
        ProductKey.IMAGE_GENERATION: 20,
    }
    for product in ProductKey:
        values[f"shop.products.{product.value}.enabled"] = True
        values[f"shop.products.{product.value}.pricing_mode"] = "fixed"
        values[f"shop.products.{product.value}.price_xtr"] = prices[product]
    values["shop.products.personality.pricing_mode"] = "tiers"
    values["shop.products.personality.tiers"] = [{
        "tier_id": "test-term", "name": "Тестовый срок",
        "duration_seconds": int(duration_seconds), "price_xtr": 10,
        "order": 0,
    }]
    values["shop.products.image_generation.pack_size"] = 3
    return values


class Driver:
    def __init__(self, stack, chat_id: int, events: list[dict[str, Any]], *,
                 run_log: Any = None) -> None:
        self.stack = stack
        self.chat_id = int(chat_id)
        self.events = events
        self.run_log = run_log
        self.next_incoming_id = 200
        self.participants = {p.user_id: p for p in stack.session.people.values()}

    def _user(self, user_id: int) -> User:
        participant = self.participants.get(int(user_id))
        return User(
            id=int(user_id), is_bot=False,
            first_name=(participant.first_name if participant is not None
                        and participant.first_name else f"U{int(user_id)}"),
            username=(participant.username if participant is not None
                      else f"u{int(user_id)}"))

    def _chat(self):
        return Chat(id=self.chat_id, type="supergroup",
                    title="Виртуальная тестовая")

    def _now(self) -> datetime:
        return datetime.fromtimestamp(int(self.stack.clock["now"]),
                                      tz=timezone.utc)

    def message(self, user_id: int, text: str, *,
                message_id: int | None = None, reply_to: Message | None = None,
                message_thread_id: int | None = None) -> Message:
        if message_id is None:
            self.next_incoming_id += 1
            message_id = self.next_incoming_id
        message = Message(
            message_id=int(message_id), date=self._now(), chat=self._chat(),
            from_user=self._user(user_id), text=str(text),
            reply_to_message=reply_to,
            message_thread_id=message_thread_id)
        self.events.append({
            "kind": "participant_message", "user_id": int(user_id),
            "message_id": int(message_id), "text": str(text),
        })
        if self.run_log is not None:
            self.run_log.event(
                "user_message", source="virtual_participant",
                user_id=int(user_id), message_id=int(message_id),
                text=str(text))
        return message

    async def send_text(self, user_id: int, text: str) -> Message:
        message = self.message(user_id, text)
        await self.stack.feed(message=message)
        return message

    async def click(self, user_id: int, data: str, *, card_id: int) -> None:
        callback = CallbackQuery(
            id=f"cb-{user_id}-{card_id}-{data}"[:64],
            from_user=self._user(user_id), chat_instance="lp-p0-accept",
            data=str(data),
            message=Message(
                message_id=int(card_id), date=self._now(), chat=self._chat(),
                from_user=User(id=int(self.stack.bot.id), is_bot=True,
                               first_name="Adminbot"),
                text="panel"))
        self.events.append({
            "kind": "button", "user_id": int(user_id),
            "message_id": int(card_id), "data": str(data),
        })
        if self.run_log is not None:
            self.run_log.event(
                "button_pressed", source="virtual_participant",
                user_id=int(user_id), message_id=int(card_id),
                data=str(data))
        await self.stack.feed(callback_query=callback)

    def cards(self) -> list[dict[str, Any]]:
        return [dict(item) for item in self.stack.session.messages
                if item.get("reply_markup") is not None]

    @staticmethod
    def buttons(card: dict[str, Any]) -> list[tuple[str, str]]:
        markup = card.get("reply_markup")
        rows = getattr(markup, "inline_keyboard", ()) or ()
        out: list[tuple[str, str]] = []
        for row in rows:
            for button in row:
                out.append((str(getattr(button, "text", "") or ""),
                            str(getattr(button, "callback_data", "") or "")))
        return out

    def find_button(self, prefix: str) -> tuple[int, str, str, dict] | None:
        for card in reversed(self.cards()):
            for label, data in self.buttons(card):
                if data.startswith(prefix):
                    return (int(card["message_id"]), data, label, card)
        return None

    def latest_card(self) -> dict | None:
        cards = self.cards()
        return cards[-1] if cards else None

    def latest_text_containing(self, needle: str) -> dict | None:
        for card in reversed(self.cards()):
            if needle in str(card.get("text") or ""):
                return card
        return None


def _card_text(card: dict | None) -> str:
    return str((card or {}).get("text") or "")


async def _wait_worker(stack, *, attempts: int = 8) -> list[Any]:
    results: list[Any] = []
    for _ in range(attempts):
        batch = await stack.run_shop_worker()
        if batch:
            results.extend(batch)
            if any(getattr(item, "status", "") == "completed"
                   for item in batch):
                return results
        await asyncio.sleep(0.05)
    return results


class IsolatedPG:
    """Temporary real PostgreSQL database cloned from product settings."""

    def __init__(self, prod_dsn: str) -> None:
        self.prod_dsn = prod_dsn
        self.admin = None
        self.dbname = ""
        self.temp_dsn = ""
        self.pg: PgDatabase | None = None
        self.cache: ConfigCache | None = None

    async def create(self) -> None:
        self.admin = await asyncpg.connect(self.prod_dsn)
        for r in await self.admin.fetch(
                "SELECT datname FROM pg_database WHERE datname LIKE $1",
                "adminbot_lp_personality_%"):
            await self.admin.execute(
                f'DROP DATABASE IF EXISTS "{r["datname"]}"')
        self.dbname = "adminbot_lp_personality_" + secrets.token_hex(5)
        await self.admin.execute(f'CREATE DATABASE "{self.dbname}"')
        parsed = urllib.parse.urlsplit(self.prod_dsn)
        self.temp_dsn = urllib.parse.urlunsplit(
            (parsed.scheme, parsed.netloc, "/" + self.dbname,
             parsed.query, parsed.fragment))
        os.environ["POSTGRES_DSN"] = self.temp_dsn
        self.pg = PgDatabase(dsn=self.temp_dsn)
        await self.pg.connect()
        await self.pg.init(seed_settings=False)
        async with self.pg.pool.acquire() as conn:
            rows = await self.admin.fetch(
                "SELECT key, value::text AS value, category, updated_at "
                "FROM bot_settings")
            await conn.executemany(
                "INSERT INTO bot_settings(key,value,category,updated_at) "
                "VALUES($1,$2::jsonb,$3,$4) ON CONFLICT (key) DO UPDATE "
                "SET value=EXCLUDED.value, category=EXCLUDED.category, "
                "updated_at=EXCLUDED.updated_at",
                [(r["key"], r["value"], r["category"], r["updated_at"])
                 for r in rows])
            roles = await self.admin.fetch(
                "SELECT role_name, permissions::text AS permissions, "
                "is_custom, role_type FROM bot_roles")
            await conn.executemany(
                "INSERT INTO bot_roles(role_name,permissions,is_custom,"
                "role_type) VALUES($1,$2::jsonb,$3,$4) ON CONFLICT "
                "(role_name) DO UPDATE SET permissions=EXCLUDED.permissions, "
                "is_custom=EXCLUDED.is_custom, role_type=EXCLUDED.role_type",
                [(r["role_name"], r["permissions"], r["is_custom"],
                  r["role_type"]) for r in roles])
            admins = await self.admin.fetch(
                "SELECT telegram_id, role_name, added_by, created_at "
                "FROM bot_admins")
            await conn.executemany(
                "INSERT INTO bot_admins(telegram_id,role_name,added_by,"
                "created_at) VALUES($1,$2,$3,$4) ON CONFLICT (telegram_id) "
                "DO NOTHING",
                [(r["telegram_id"], r["role_name"], r["added_by"],
                  r["created_at"]) for r in admins])
            # Seed a chat persona row matching production's in-character flag.
            await conn.execute(
                "INSERT INTO chat_profiles(chat_id) VALUES($1) "
                "ON CONFLICT (chat_id) DO NOTHING", CHAT)
            await conn.execute(
                "DELETE FROM personas WHERE chat_id=$1 AND is_global=false",
                CHAT)
            await conn.execute(
                "INSERT INTO personas(chat_id,is_global,name,biography,"
                "system_prompt_overrides,is_aware_ai) "
                "VALUES($1,false,'','','',false)", CHAT)
        self.cache = ConfigCache(pg=self.pg)
        await self.cache._load_all()
        hot.set_config_cache(self.cache)
        chat_params.set_chat_params_cache(chat_params.ChatParamsCache(self.pg))

    async def drop(self) -> None:
        try:
            chat_params.set_chat_params_cache(None)
        except Exception:
            pass
        try:
            hot.set_config_cache(None)
        except Exception:
            pass
        try:
            if self.pg is not None:
                await self.pg.close()
        except Exception:
            pass
        try:
            if self.admin is not None and self.dbname:
                await self.admin.execute(
                    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                    "WHERE datname=$1 AND pid <> pg_backend_pid()",
                    self.dbname)
                await self.admin.execute(
                    f'DROP DATABASE IF EXISTS "{self.dbname}"')
        finally:
            if self.admin is not None:
                await self.admin.close()


async def _seed_baseline_character(stack) -> None:
    """Seed the populated virtual chat's baseline personality (external state)."""
    now = int(stack.clock["now"])
    dims = (
        "прямота", "склонность спорить", "сарказм", "резкость",
        "инициативность", "любопытство", "теплота", "краткость",
    )
    conn = stack.db.db
    await conn.execute("DELETE FROM mca_behavior_rules")
    await conn.execute("DELETE FROM mca_self_identity")
    await conn.execute(
        "INSERT INTO mca_self_identity(id, agent_id, bot_user_id, bound_at, "
        "note, updated_at) VALUES(1,?,?,?,?,?)",
        ("lp-accept-agent", int(stack.bot.id), now, None, now))
    for idx, dimension in enumerate(dims, 1):
        await conn.execute(
            "INSERT INTO mca_behavior_rules(id, agent_id, dimension, "
            "target_value, strength, confidence_basis, scope, applicability, "
            "exclusions, expiry_at, review_at, examples, counterexamples, "
            "status, status_reason, source_observation_ids, version, "
            "event_dedup_hash, updated_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (idx, "lp-accept-agent", dimension, 1.0, None, None, "chat",
             json.dumps([f"chat:{stack.session.chat_id}"]), None, None, None,
             None, None, "active", None, "[]", 5, f"lp-accept-{idx}", now))
    await conn.commit()
    lore_runtime.set_lore_components(db=stack.db)


def _writer_snapshot(manifest, temp_text: str, old_markers: tuple[str, ...],
                     owner_core: str) -> dict[str, Any]:
    layers = []
    for layer in (manifest.layers if manifest is not None else ()):
        layers.append({
            "layer": layer.layer,
            "block_id": layer.block_id,
            "rendered": bool(layer.rendered),
            "skip_reason": layer.skip_reason,
            "source": layer.source,
            "revision": layer.revision,
        })
    return {
        "manifest_id": str(getattr(manifest, "manifest_id", "") or ""),
        "core_lineage": dict(getattr(manifest, "core_lineage", {}) or {}),
        "layers": layers,
        "versions": dict(getattr(manifest, "versions", {}) or {}),
        "temp_in_system": 0,
        "expected_temp_text": temp_text,
        "owner_core_in_system": bool(owner_core),
        "old_rule_markers": list(old_markers),
    }


def _prompt_scan(messages: list[dict], *, temp_text: str,
                 old_rule: str) -> dict[str, Any]:
    system = _system_text(messages)
    user = _user_text(messages)
    return {
        "system_chars": len(system),
        "user_chars": len(user),
        "temp_count_system": system.count(temp_text) if temp_text else 0,
        "temp_count_user": user.count(temp_text) if temp_text else 0,
        "old_rule_in_system": bool(old_rule and old_rule in system),
        "old_rule_in_user": bool(old_rule and old_rule in user),
        "expression_marker": "<Expression_Settings>" in system,
        "expression_final_contract": (
            "ПРАВИЛО РЕЧИ (действует поверх остальных инструкций" in system),
        "style_hint_marker": "<Style_Policy_Hint>" in system,
        "speech_base_marker": "<Speech_Base>" in system,
        "self_model_disclosure": SELF_MODEL_FALSE_BLOCK in system,
        "legacy_disclosure": bot_persona._NO_AI_DISCLOSURE_BLOCK in system,
        "l1_profile_temp": ("источник: временная личность" in user),
    }


def _summarize_calls(calls: list[dict[str, Any]], *, temp_text: str,
                     old_rule: str) -> dict[str, Any]:
    out: list[dict[str, Any]] = []
    for entry in calls:
        messages = entry.get("messages") or []
        messages = [dict(m) for m in messages if isinstance(m, dict)]
        step = str(entry.get("step") or "")
        if not step:
            system = _system_text(messages)
            if "планировщик ответа (L1)" in system:
                step = "l1_planner"
            elif "Ты формируешь окончательное сообщение" in system:
                step = "l2_writer"
        system = _system_text(messages)
        user = _user_text(messages)
        out.append({
            "step": step,
            "system_chars": len(system),
            "user_chars": len(user),
            "scan": _prompt_scan(messages, temp_text=temp_text,
                                 old_rule=old_rule),
            "response_text": str(entry.get("response_text") or ""),
            "response_length": int(entry.get("response_length") or 0),
            "system": system if step in ("l1_planner", "l2_writer") else "",
            "user": user if step in ("l1_planner", "l2_writer") else "",
        })
    return {"calls": out, "steps": [e["step"] for e in out]}


async def _send_dialogue_turn(driver: Driver, stack, recording: RecordingLLM,
                              actor: int, text: str, *, temp_text: str,
                              old_rule: str) -> dict[str, Any]:
    before_messages = len(stack.session.messages)
    recording.reset()
    await driver.send_text(actor, text)
    new_messages = [dict(item) for item in stack.session.messages[before_messages:]]
    replies = [str(item.get("text") or "") for item in new_messages
               if str(item.get("text") or "").strip()]
    calls = _summarize_calls(recording.calls, temp_text=temp_text,
                             old_rule=old_rule)
    manifest = prompt_composer.get_manifest(CHAT)
    layered = _writer_snapshot(manifest, temp_text, (old_rule,), "")
    l1 = [c for c in calls["calls"] if c["step"] == "l1_planner"]
    writer = [c for c in calls["calls"] if c["step"] == "l2_writer"]
    return {
        "prompt": text,
        "actor": actor,
        "replies": replies,
        "new_messages": len(new_messages),
        "l1_calls": l1,
        "writer_calls": writer,
        "manifest": {
            "manifest_id": layered["manifest_id"],
            "core_lineage": layered["core_lineage"],
            "layers": layered["layers"],
            "versions": layered["versions"],
        },
    }


async def _start_shop_personality(driver: Driver, stack) -> Any:
    await driver.send_text(OWNER, "/shop@adminbot")
    card = driver.find_button("sp:per")
    if card is None:
        raise AssertionError("shop menu has no personality button")
    await driver.click(OWNER, card[1], card_id=card[0])
    start = driver.find_button("sp:start:personality:")
    if start is None:
        raise AssertionError("personality choice has no start button")
    await driver.click(OWNER, start[1], card_id=start[0])
    session = panel_handler._sessions.get(CHAT, OWNER)
    if session is None:
        raise AssertionError("no panel draft after start")
    return session


async def _complete_purchase(driver: Driver, stack, *,
                             description: str) -> dict[str, Any]:
    session = await _start_shop_personality(driver, stack)
    if session.stage != "awaiting_description":
        raise AssertionError(f"unexpected start stage {session.stage}")
    token = session.token
    prompt_text = _card_text(driver.latest_card())
    if "каким я должен стать" not in prompt_text.lower():
        raise AssertionError(f"personality prompt missing: {prompt_text!r}")
    await driver.send_text(OWNER, description)
    fresh = panel_handler._sessions.by_token_any(token)
    if fresh is None:
        raise AssertionError("draft disappeared after description")
    if fresh.stage != "awaiting_content_confirm":
        raise AssertionError(
            f"plain description did not continue checkout: "
            f"stage={fresh.stage}, token_same={fresh.token == token}")
    if not str(fresh.description or "").strip():
        raise AssertionError("description not stored")
    yes = driver.find_button("sp:cc:")
    if yes is None:
        raise AssertionError("content confirmation card not rendered")
    await driver.click(OWNER, yes[1], card_id=yes[0])
    confirmed = panel_handler._sessions.by_token_any(token)
    if confirmed is None or confirmed.stage != "awaiting_duration" \
            or not confirmed.content_confirmed:
        raise AssertionError(
            f"Да did not confirm content: stage={getattr(confirmed, 'stage', '')}")
    duration_button = driver.find_button("sp:nd:")
    if duration_button is None:
        raise AssertionError("tariff choice button not rendered")
    await driver.click(OWNER, duration_button[1],
                       card_id=duration_button[0])
    preview = panel_handler._sessions.by_token_any(token)
    if preview is None or preview.stage != "preview":
        raise AssertionError(
            f"tariff did not reach preview: stage={getattr(preview, 'stage', '')}")
    confirm_button = driver.find_button("sp:c:")
    if confirm_button is None:
        raise AssertionError("preview has no confirm button")
    await driver.click(OWNER, confirm_button[1],
                       card_id=confirm_button[0])
    results = await _wait_worker(stack)
    orders = stack.orders.store.list_by_user(OWNER)
    order = orders[-1] if orders else None
    saved_description = str(
        getattr(preview, "description", "") or fresh.description or "").strip()
    return {"preview": preview, "results": results, "order": order,
            "requested_description": description,
            "saved_description": saved_description}


async def _cancel_via_active_panel(driver: Driver, stack, *,
                                   order_id: str) -> dict[str, Any]:
    await driver.send_text(OWNER, "/shop@adminbot")
    active = driver.find_button("sp:active")
    if active is None:
        raise AssertionError("shop menu has no active services button")
    await driver.click(OWNER, active[1], card_id=active[0])
    active_card = next(
        (card for card in reversed(driver.cards())
         if "активные услуги" in _card_text(card).lower()), None)
    if active_card is None:
        raise AssertionError("active services card not rendered")
    stop = None
    for label, data in driver.buttons(active_card):
        if data.startswith("sp:oc:") and order_id in data:
            stop = (label, data)
            break
    if stop is None:
        raise AssertionError(
            f"no order-bound stop button for {order_id}: "
            f"{driver.buttons(active_card)}")
    await driver.click(OWNER, stop[1], card_id=active_card["message_id"])
    return {"active_text": _card_text(active_card), "stop_data": stop[1]}


async def _canonical_overlay(temp_pg: PgDatabase) -> dict | None:
    root, _updated_at, _present = await chat_params.read_chat_params_strict(
        CHAT, pg=temp_pg)
    return (root.get("overrides") or {}).get(PERSONALITY_KEY)


async def run_scenario(args: argparse.Namespace, llm: Any,
                       isolated_pg: IsolatedPG) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    report: dict[str, Any] = {
        "checks": checks, "events": events,
        "storage": {
            "kind": "isolated PostgreSQL database via real ChatParamsCache/"
                    "ChatParamsPersonalityStore/set_chat_params",
            "monkeypatched_effective_resolver": False,
        },
        "descriptions": dict(DESCRIPTIONS),
        "prompts": list(PROMPTS),
    }
    work_dir = Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(
        prefix="lp-personality-accept-", dir="/tmp"))
    work_dir.mkdir(parents=True, exist_ok=True)
    stack = None
    run_log = None
    try:
        participants = (
            vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                                   username="owner"),
            vts.VirtualParticipant(MEMBER, "member", first_name="Ирина",
                                   username=f"u{MEMBER}"),
            vts.VirtualParticipant(OTHER, "member", first_name="Олег",
                                   username=f"u{OTHER}"),
            vts.VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                                   username=BOT_USERNAME),
        )
        members = {p.user_id: p.status for p in participants
                   if not p.is_bot}
        now = datetime.now(timezone.utc).replace(microsecond=0)
        panel_handler.reset_shop_panel_state()
        catalog = test_catalog(_values(args.duration), chat_id=CHAT,
                               migration_state="applied")
        stack = await vts.build_stack(
            work_dir, price=0, member_count=len(participants), members=members,
            participants=participants, owner_id=OWNER, catalog=catalog,
            access_port=OwnerFreeAccess(OWNER), now=now, strict=False)
        await _seed_baseline_character(stack)
        run_log = start_run(
            scenario="lp-personality-override-behavior",
            seed=17,
            config={"chat_id": CHAT, "mode": "real-model",
                    "product": "personality",
                    "storage": "isolated-postgresql",
                    "participants": [
                        {"user_id": p.user_id, "name": p.display_name,
                         "username": p.username, "role": p.role}
                        for p in participants]},
            expected=("temporary personality replaces effective character in "
                      "real replies; panel cancel restores baseline"),
            version={"repo": str(Path(__file__).resolve().parents[3]),
                     "commit": args.commit or "", "tree": "", "dirty": None})
        run_log.attach_session(stack.session)
        stack.run_log = run_log
        report["simulator_run_id"] = run_log.run_id
        report["simulator_run_dir"] = run_log.directory.name

        effect = build_personality_effect(
            db=stack.db, pg=isolated_pg.pg, now_fn=lambda: stack.now,
            order_reader=stack.orders.store.get,
            order_lookup=stack.orders.store.get)
        stack.effects.register(ProductKey.PERSONALITY, effect.handler)
        set_default_effect(effect)

        panel_store = SQLitePanelDraftStore(
            str(work_dir / "panel-drafts.sqlite"),
            now_fn=lambda: datetime.fromtimestamp(
                int(stack.clock["now"]), tz=timezone.utc))
        panel_handler.setup_shop_panel(stack.service, store=panel_store)

        recording = RecordingLLM(llm)
        direct = DirectChatService(
            EmptyMemorySeam(), stack.db, recording, AliasResolver("{}"),
            bot_id=stack.bot.id, bot_username=BOT_USERNAME,
            throttle=DirectChatThrottle(100, 0.0), tool_router=None,
            pending_session=panel_handler.try_pending_session,
            service_request=execute_service_request)
        setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
        driver = Driver(stack, CHAT, events, run_log=run_log)
        report["model"] = model_identity(llm)
        report["candidate_commit"] = args.commit

        # Baseline prompt/context from the seeded old character.
        base_ref = await prompt_composer.resolve_core_ref(CHAT)
        owner_core = str(getattr(base_ref, "text", "") or "")
        old_rule = DIMENSION_INSTRUCTIONS["прямота"]
        report["baseline_core_revision"] = str(
            getattr(base_ref, "revision", "") or "")
        _check(checks, "baseline_core_not_temporary", expected=False,
               actual=bool(getattr(base_ref, "source", "") == "temporary"))
        _check(checks, "composer_enabled_in_acceptance", expected=True,
               actual=bool(prompt_composer.composer_enabled_now(
                   prompt_composer.gates_from_config())))

        # --- baseline replies ---
        baseline_turns = []
        for prompt in PROMPTS:
            turn = await _send_dialogue_turn(
                driver, stack, recording, OTHER, prompt,
                temp_text="", old_rule=old_rule)
            baseline_turns.append(turn)
        report["baseline_turns"] = baseline_turns
        _check(checks, "baseline_replies_delivered", expected=len(PROMPTS),
               actual=sum(1 for t in baseline_turns if t["replies"]))
        first_base_writer = next(
            (c for t in baseline_turns for c in t["writer_calls"]), None)
        base_scan = (first_base_writer or {}).get("scan") or {}
        _check(checks, "baseline_old_rule_present", expected=True,
               actual=bool(base_scan.get("old_rule_in_system")))
        _check(checks, "baseline_expression_present", expected=True,
               actual=bool(base_scan.get("expression_marker")))
        _check(checks, "baseline_self_model_disclosure_present", expected=True,
               actual=bool(base_scan.get("self_model_disclosure")))
        _check(checks, "baseline_legacy_disclosure_absent", expected=False,
               actual=bool(base_scan.get("legacy_disclosure")))
        first_base_l1 = next(
            (c for t in baseline_turns for c in t["l1_calls"]), None)
        base_l1_scan = (first_base_l1 or {}).get("scan") or {}
        _check(checks, "baseline_l1_old_profile_not_temp", expected=False,
               actual=bool(base_l1_scan.get("l1_profile_temp")))

        # Save full payloads for the first baseline turn (evidence).
        if first_base_writer:
            report["baseline_payload"] = {
                "system": first_base_writer.get("system", ""),
                "user": first_base_writer.get("user", ""),
            }
        if first_base_l1:
            report["baseline_l1_payload"] = {
                "system": first_base_l1.get("system", ""),
                "user": first_base_l1.get("user", ""),
            }

        # --- three contrasting temporary personalities through the real shop ---
        restored_turns_all: list[dict[str, Any]] = []
        for idx, (key, description) in enumerate(DESCRIPTIONS.items()):
            recording.reset()
            purchase = await _complete_purchase(
                driver, stack, description=description)
            stored_description = str(
                purchase.get("saved_description") or description)
            report.setdefault("stored_descriptions", {})[key] = {
                "requested": description,
                "stored": stored_description,
            }
            doc = await _canonical_overlay(isolated_pg.pg)
            order_id = str((doc or {}).get("order_id") or "")
            order = (stack.orders.store.get(order_id) if order_id
                     else None) or purchase["order"]
            order_id = str(getattr(order, "order_id", "") or order_id)
            _check(checks, f"{key}:order_delivered", expected="delivered",
                   actual=str(getattr(getattr(order, "status", None), "value",
                                      getattr(order, "status", ""))))
            _check(checks, f"{key}:canonical_overlay_applied", expected=True,
                   actual=bool(doc and str(doc.get("core_text") or "")
                               == stored_description))
            _check(checks, f"{key}:canonical_storage_readable", expected=True,
                   actual=bool(doc and doc.get("order_id") == order_id))
            ref = await prompt_composer.resolve_core_ref(CHAT)
            _check(checks, f"{key}:resolver_temporary", expected="temporary",
                   actual=str(getattr(ref, "source", "") or ""))
            _check(checks, f"{key}:resolver_text_matches", expected=True,
                   actual=bool(stored_description in
                               str(getattr(ref, "text", "") or "")))
            if not (doc and str(doc.get("core_text") or "")
                    == stored_description
                    and str(getattr(ref, "source", "") or "") == "temporary"):
                raise AssertionError(
                    f"{key}: purchase/effect did not produce the canonical "
                    f"temporary Core: status="
                    f"{getattr(getattr(order, 'status', None), 'value', '')}, "
                    f"doc={bool(doc)}, source={getattr(ref, 'source', '')}")

            turns = []
            for prompt in PROMPTS:
                turn = await _send_dialogue_turn(
                    driver, stack, recording, OTHER, prompt,
                    temp_text=stored_description, old_rule=old_rule)
                turns.append(turn)
            report[f"{key}_turns"] = turns
            _check(checks, f"{key}:replies_delivered", expected=len(PROMPTS),
                   actual=sum(1 for t in turns if t["replies"]))
            first_writer = next(
                (c for t in turns for c in t["writer_calls"]), None)
            scan = (first_writer or {}).get("scan") or {}
            _check(checks, f"{key}:temp_in_writer_system_once", expected=1,
                   actual=int(scan.get("temp_count_system") or 0))
            _check(checks, f"{key}:old_rule_absent_from_writer", expected=False,
                   actual=bool(scan.get("old_rule_in_system")))
            _check(checks, f"{key}:old_expression_absent", expected=False,
                   actual=bool(scan.get("expression_marker")))
            _check(checks, f"{key}:old_expression_final_absent", expected=False,
                   actual=bool(scan.get("expression_final_contract")))
            _check(checks, f"{key}:old_style_hint_absent", expected=False,
                   actual=bool(scan.get("style_hint_marker")
                               if "style_hint_marker" in scan
                               else False))
            _check(checks, f"{key}:old_speech_base_absent", expected=False,
                   actual=bool(scan.get("speech_base_marker")))
            _check(checks, f"{key}:self_model_disclosure_preserved",
                   expected=True,
                   actual=bool(scan.get("self_model_disclosure")))
            _check(checks, f"{key}:legacy_disclosure_absent", expected=False,
                   actual=bool(scan.get("legacy_disclosure")))
            manifest = (turns[0].get("manifest") or {}) if turns else {}
            layer_rows = manifest.get("layers") or []
            skipped = {row["layer"]: row.get("skip_reason", "")
                       for row in layer_rows if not row.get("rendered")}
            report[f"{key}_manifest_layers"] = layer_rows
            if layer_rows:
                _check(checks, f"{key}:manifest_core_temporary",
                       expected="temporary",
                       actual=str((manifest.get("core_lineage") or {}).get(
                           "source", "")))
                for layer in ("self_model_traits", "expression", "humor_craft",
                              "style_policy_hint"):
                    _check(checks, f"{key}:manifest_{layer}_skipped",
                           expected="replaced_by_temporary_personality",
                           actual=str(skipped.get(layer, "")))
            first_l1 = next(
                (c for t in turns for c in t["l1_calls"]), None)
            l1_scan = (first_l1 or {}).get("scan") or {}
            _check(checks, f"{key}:temp_in_l1_profile", expected=True,
                   actual=bool(l1_scan.get("l1_profile_temp")
                               and l1_scan.get("temp_count_user", 0) >= 1))
            _check(checks, f"{key}:old_rule_absent_from_l1", expected=False,
                   actual=bool(l1_scan.get("old_rule_in_user")))
            if idx == 0 and first_writer:
                report["calm_payload"] = {
                    "system": first_writer.get("system", ""),
                    "user": first_writer.get("user", ""),
                }
            if idx == 0 and first_l1:
                report["calm_l1_payload"] = {
                    "system": first_l1.get("system", ""),
                    "user": first_l1.get("user", ""),
                }

            # Cancel through the ordinary owner panel active-services control.
            cancel = await _cancel_via_active_panel(
                driver, stack, order_id=order_id)
            report[f"{key}_cancel"] = cancel
            doc_after = await _canonical_overlay(isolated_pg.pg)
            _check(checks, f"{key}:cancel_clears_canonical_overlay",
                   expected=None, actual=doc_after)
            live = await effect.session_live(order)
            _check(checks, f"{key}:cancel_session_not_live", expected=False,
                   actual=bool(live))
            ref_after = await prompt_composer.resolve_core_ref(CHAT)
            _check(checks, f"{key}:cancel_restores_base_resolver",
                   expected=False,
                   actual=bool(getattr(ref_after, "source", "") ==
                               "temporary"))

            # Verify actual restoration with another real dialogue turn.
            restored = await _send_dialogue_turn(
                driver, stack, recording, OTHER, PROMPTS[0],
                temp_text=stored_description, old_rule=old_rule)
            restored_turns_all.append(restored)
            rscan = ((restored.get("writer_calls") or [{}])[0]
                     .get("scan") or {})
            _check(checks, f"{key}:restored_baseline_old_rule", expected=True,
                   actual=bool(rscan.get("old_rule_in_system")))
            _check(checks, f"{key}:restored_no_temp_text", expected=0,
                   actual=int(rscan.get("temp_count_system") or 0))
            _check(checks, f"{key}:restored_reply_delivered", expected=True,
                   actual=bool(restored.get("replies")))
        report["restored_turns"] = restored_turns_all

        report["verdict"] = "PASS" if all(c["ok"] for c in checks) else "FAIL"
        report["failed_checks"] = [c for c in checks if not c["ok"]]
        return report
    except Exception as exc:      # noqa: BLE001
        report["fail"] = f"{type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-4000:]
        if "recording" in locals():
            report["last_llm_calls"] = _summarize_calls(
                recording.calls, temp_text="", old_rule="")["calls"]
        if "driver" in locals():
            report["last_cards"] = [
                _card_text(card)[:800] for card in driver.cards()[-4:]]
        report["verdict"] = "FAIL"
        return report
    finally:
        try:
            if run_log is not None:
                for c in checks:
                    run_log.check(
                        f"personality-p0:{c['name']}",
                        expected=c.get("expected"), actual=c.get("actual"),
                        ok=bool(c.get("ok")))
                state = None
                try:
                    if stack is not None:
                        state = stack.session.export_state()
                except Exception:
                    state = None
                run_log.finish(report.get("verdict", "FAIL"),
                               virtual_state=state,
                               notes=str(report.get("fail") or ""))
        except Exception:
            pass
        try:
            if stack is not None:
                await stack.close()
        except Exception:
            pass
        if args.keep_work_dir:
            report["work_dir_retained"] = str(work_dir)
        else:
            shutil.rmtree(work_dir, ignore_errors=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default="")
    parser.add_argument("--commit", default="")
    parser.add_argument("--duration", type=int, default=3600)
    parser.add_argument("--work-dir", default="")
    parser.add_argument("--keep-work-dir", action="store_true")
    return parser


async def _main(args: argparse.Namespace) -> int:
    prod_dsn = os.getenv("POSTGRES_DSN", "")
    if not prod_dsn:
        report = {"verdict": "SKIPPED", "reason": "postgres_dsn_missing"}
        _write(args, report)
        print("SKIPPED: POSTGRES_DSN missing", file=sys.stderr)
        return 2
    isolated = IsolatedPG(prod_dsn)
    try:
        await isolated.create()
        report = {}
        if not has_product_llm():
            report = {"verdict": "SKIPPED", "reason": "no_product_llm_config"}
            _write(args, report)
            print("SKIPPED: no effective product LLM configuration",
                  file=sys.stderr)
            return 2
        try:
            real_llm = build_product_llm()
        except ProductLLMUnavailable as exc:
            report = {"verdict": "SKIPPED", "reason": str(exc)}
            _write(args, report)
            print(f"SKIPPED: {exc}", file=sys.stderr)
            return 2
        report = await run_scenario(args, real_llm, isolated)
        report["candidate_commit"] = args.commit or report.get(
            "candidate_commit", "")
        report["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
        _write(args, report)
        print(json.dumps({
            "verdict": report.get("verdict"),
            "checks": len(report.get("checks") or ()),
            "failed": [c["name"] for c in report.get("failed_checks") or ()],
            "fail": report.get("fail"),
        }, ensure_ascii=False))
        return 0 if report.get("verdict") == "PASS" else 1
    finally:
        await isolated.drop()


def _write(args: argparse.Namespace, report: dict[str, Any]) -> None:
    if not args.output:
        return
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2,
                              default=str), encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main(_parser().parse_args())))
