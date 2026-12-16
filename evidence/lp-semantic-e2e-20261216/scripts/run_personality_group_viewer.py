#!/usr/bin/env python3
"""Isolated populated-group semantic acceptance for natural personality purchase.

This script drives the product's real Dispatcher, handlers, DirectChat L1/Writer
(real configured product LLM), panel draft store, checkout, durable grant/
directive runtime, personality effect and prompt composer over the existing
virtual populated-Telegram stand.  Only Telegram/Stars and the external
storage seams (chat_params overrides, identity/membership) are simulated.

It never touches production runtime or its databases: the script asks for an
isolated temporary directory and builds its own SQLite stores there.  The
product model configuration is loaded inside this process from
``ADMINBOT_SEMANTIC_ENV_FILE`` when supplied; secrets are never printed or
written to evidence.

Run on a host with the product LLM env:

    ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
    PYTHONPATH=/path/to/candidate \
    python scripts/run_shop_personality_group_semantic.py \
        --evidence-dir evidence/shop-natural-purchase-01/real-model
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import tempfile
import time
import traceback
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from typing import Any

_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _load_dotenv(_ENV_FILE, override=False)
    except Exception:      # pragma: no cover
        pass

from aiogram.types import CallbackQuery, Chat, Message, User

from handlers import shop_panel as panel_handler
from handlers.direct_chat import setup_direct_chat
from handlers.shop_service_cancel import execute_service_request
from services import prompt_composer
from services import shop_panel as panel
from services import shop_personality_session as personality_session
from services.direct_chat_service import DirectChatService, DirectChatThrottle
from services.shop_catalog import ProductKey
from services.shop_context import AccessSnapshot, ViewerContext
from services.shop_panel_store import SQLitePanelDraftStore
from services.shop_personality_effect import (
    PersonalityEffect,
    set_default_effect,
)
from services.summary_aliases import AliasResolver
from config.settings import settings
from tests.support import virtual_telegram_sim as vts
from tests.support.shop_catalog_factory import test_catalog
from tests.support.virtual_telegram_log import start_run
from tests.support.virtual_semantic import (
    BOT_USERNAME,
    EmptyMemorySeam,
    ProductLLMUnavailable,
    build_product_llm,
    has_product_llm,
    load_product_config_cache,
    model_identity,
)

BUYER = 7001
OTHER = 7002
OWNER = int(settings.ADMIN_USER_ID)
BOT_ID = 30000


class OwnerFreeAccess:
    """External access boundary: the synthetic buyer is the bot owner."""

    def __init__(self, owner_id: int) -> None:
        self.owner_id = int(owner_id)

    async def snapshot(self, user_id, chat_id):
        uid = int(user_id)
        owner = uid == self.owner_id
        return AccessSnapshot(
            True,
            ViewerContext(
                user_id=uid, is_global_admin=owner,
                global_admin_acl=owner))


class MemoryOverrides:
    """Isolated chat_params.overrides store for the personality overlay."""

    def __init__(self) -> None:
        self.docs: dict[int, dict] = {}

    async def get(self, chat_id: int):
        return self.docs.get(int(chat_id))

    async def apply(self, chat_id: int, document):
        self.docs[int(chat_id)] = dict(document)
        return True

    async def clear(self, chat_id: int, *, order_id: str = "",
                    directive_id: str = "") -> bool:
        current = self.docs.get(int(chat_id))
        if current is None:
            return True
        if order_id and str(current.get("order_id") or "") not in (
                "", str(order_id)):
            return True
        if directive_id and str(current.get("directive_id") or "") \
                and str(current.get("directive_id")) != str(directive_id):
            return True
        self.docs.pop(int(chat_id), None)
        return True


class RecordingLLM:
    """Delegates every real model call while recording request metadata."""

    def __init__(self, real: Any) -> None:
        self.real = real
        self.calls: list[dict[str, Any]] = []

    async def generate(self, messages, **kwargs):
        entry = {
            "step": str(kwargs.get("step") or ""),
            "messages": list(messages or ()),
        }
        self.calls.append(entry)
        result = await self.real.generate(messages, **kwargs)
        entry["response_length"] = len(str(result or ""))
        entry["response_text"] = str(result or "")[:4000]
        return result

    async def generate_with_metadata(self, messages, **kwargs):
        entry = {
            "step": str(kwargs.get("step") or ""),
            "messages": list(messages or ()),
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
        entry["response_text"] = str(text or "")[:4000]
        return result

    async def _post(self, path, payload, **kwargs):
        response = await self.real._post(path, payload, **kwargs)
        if str(path).endswith("/chat/completions")                 and isinstance(payload, dict):
            messages = list(payload.get("messages") or ())
            system = _system_text(messages)
            if "планировщик ответа (L1)" in system:
                step = "l1_planner"
            elif "CHANNEL CONTRACT" in system:
                step = "l2_writer"
            else:
                step = "chat_post"
            content = ""
            try:
                data = response.json()
                content = str(
                    ((data.get("choices") or [{}])[0].get("message") or {})
                    .get("content") or "")
            except Exception:
                content = ""
            self.calls.append({
                "step": step, "messages": messages,
                "response_length": len(content),
                "response_text": content[:4000],
            })
        return response

    def __getattr__(self, name: str):
        return getattr(self.real, name)

    def reset(self) -> None:
        self.calls.clear()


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
        self.participants = {
            p.user_id: p for p in stack.session.people.values()
        }

    def _user(self, user_id: int) -> User:
        participant = self.participants.get(int(user_id))
        return User(
            id=int(user_id), is_bot=False,
            first_name=(participant.first_name
                        if participant is not None and participant.first_name
                        else f"U{int(user_id)}"),
            username=(participant.username if participant is not None
                      else f"u{int(user_id)}"))

    def _chat(self):
        return Chat(id=self.chat_id, type="supergroup",
                    title="Виртуальная тестовая")

    def _now(self) -> datetime:
        return datetime.fromtimestamp(int(self.stack.clock["now"]),
                                      tz=timezone.utc)

    def message(self, user_id: int, text: str, *, message_id: int | None = None,
                reply_to: Message | None = None,
                message_thread_id: int | None = None) -> Message:
        if message_id is None:
            self.next_incoming_id += 1
            message_id = self.next_incoming_id
        message = Message(
            message_id=int(message_id), date=self._now(),
            chat=self._chat(), from_user=self._user(user_id),
            text=str(text), reply_to_message=reply_to,
            message_thread_id=message_thread_id)
        self.events.append({
            "kind": "participant_message", "user_id": int(user_id),
            "message_id": int(message_id), "text": str(text),
            "reply_to_id": (int(reply_to.message_id) if reply_to else None),
            "message_thread_id": message_thread_id,
        })
        if self.run_log is not None:
            self.run_log.event(
                "user_message", source="virtual_participant",
                user_id=int(user_id), message_id=int(message_id),
                text=str(text),
                reply_to_message_id=(int(reply_to.message_id)
                                     if reply_to else None),
                message_thread_id=message_thread_id)
        return message

    async def send_text(self, user_id: int, text: str, *,
                        message_id: int | None = None,
                        reply_to: Message | None = None,
                        message_thread_id: int | None = None) -> Message:
        message = self.message(
            user_id, text, message_id=message_id, reply_to=reply_to,
            message_thread_id=message_thread_id)
        await self.stack.feed(message=message)
        return message

    async def click(self, user_id: int, data: str, *, card_id: int,
                    message_thread_id: int | None = None) -> None:
        callback = CallbackQuery(
            id=f"cb-{user_id}-{card_id}-{data}"[:64],
            from_user=self._user(user_id),
            chat_instance="shop-personality-group",
            data=str(data),
            message=Message(
                message_id=int(card_id), date=self._now(),
                chat=self._chat(),
                from_user=User(id=int(self.stack.bot.id), is_bot=True,
                               first_name="Adminbot"),
                message_thread_id=message_thread_id, text="panel"))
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


def _message_texts(stack, needle: str) -> list[str]:
    found = []
    for item in stack.session.messages:
        text = str(item.get("text") or "")
        if needle in text:
            found.append(text)
    return found


def _system_text(messages: list[dict]) -> str:
    return "\n".join(
        str(item.get("content") or "")
        for item in messages
        if isinstance(item, dict) and item.get("role") == "system")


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


async def _start_shop_personality(driver: Driver, stack) -> Any:
    await driver.send_text(OWNER, "/shop@adminbot")
    card = driver.find_button("sp:per")
    assert card is not None, "shop menu has no personality button"
    await driver.click(OWNER, card[1], card_id=card[0])
    start = driver.find_button("sp:start:personality:")
    assert start is not None, "personality choice has no start button"
    await driver.click(OWNER, start[1], card_id=start[0])
    session = panel_handler._sessions.get(int(stack.session.chat_id), OWNER)
    assert session is not None, "no panel draft after start"
    return session


async def _complete_confirmation(driver: Driver, stack, *,
                                 description: str) -> tuple[Any, list[Any]]:
    session = await _start_shop_personality(driver, stack)
    if session.stage != "awaiting_description":
        raise AssertionError(f"unexpected start stage {session.stage}")
    token = session.token
    prompt_text = _card_text(driver.latest_card())
    if "каким я должен стать" not in prompt_text:
        raise AssertionError(f"personality prompt missing: {prompt_text!r}")
    await driver.send_text(OWNER, description)
    fresh = panel_handler._sessions.by_token_any(token)
    if fresh is None:
        raise AssertionError("draft disappeared after description")
    if fresh.stage != "awaiting_content_confirm":
        raise AssertionError(
            f"plain description did not continue checkout: stage={fresh.stage}"
            f" token_same={fresh.token == token}")
    if not fresh.description.strip():
        raise AssertionError("description not stored")
    confirm_card = driver.latest_text_containing("Меняем личность на эту?")
    if confirm_card is None:
        confirm_card = driver.latest_text_containing("Всё верно?")
    if confirm_card is None:
        raise AssertionError("content confirmation card not rendered")
    yes = next(((label, data) for label, data in driver.buttons(confirm_card)
                if data.startswith("sp:cc:")), None)
    if yes is None:
        raise AssertionError("content confirmation card has no Да")
    await driver.click(OWNER, yes[1], card_id=confirm_card["message_id"])
    confirmed = panel_handler._sessions.by_token_any(token)
    if confirmed is None or confirmed.stage != "awaiting_duration" \
            or not confirmed.content_confirmed:
        raise AssertionError(
            f"Да did not confirm content: stage={getattr(confirmed, 'stage', '')}")
    duration_button = driver.find_button("sp:nd:")
    if duration_button is None:
        raise AssertionError("tariff choice button not rendered")
    await driver.click(OWNER, duration_button[1], card_id=duration_button[0])
    preview = panel_handler._sessions.by_token_any(token)
    if preview is None or preview.stage != "preview":
        raise AssertionError(
            f"tariff did not reach preview: stage={getattr(preview, 'stage', '')}")
    confirm_button = driver.find_button("sp:c:")
    if confirm_button is None:
        raise AssertionError("preview has no confirm button")
    await driver.click(OWNER, confirm_button[1], card_id=confirm_button[0])
    results = await _wait_worker(stack)
    return preview, results


async def run_scenario(args: argparse.Namespace, llm: Any) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    events: list[dict[str, Any]] = []
    report: dict[str, Any] = {"checks": checks, "events": events}
    work_dir = Path(args.work_dir) if args.work_dir else Path(tempfile.mkdtemp(
        prefix="shop-personality-group-", dir="/tmp"))
    work_dir.mkdir(parents=True, exist_ok=True)
    stack = None
    run_log = None
    try:
        participants = (
            vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                                   username="owner"),
            vts.VirtualParticipant(BUYER, "member", first_name="Ирина",
                                   username=f"u{BUYER}"),
            vts.VirtualParticipant(OTHER, "member", first_name="Олег",
                                   username=f"u{OTHER}"),
            vts.VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                                   username=BOT_USERNAME),
        )
        members = {p.user_id: p.status for p in participants
                   if not p.is_bot}
        chat_id = int(vts.DEFAULT_CHAT)
        catalog = test_catalog(
            _values(args.duration), chat_id=chat_id,
            migration_state="applied")
        now = datetime.now(timezone.utc).replace(microsecond=0)
        panel_handler.reset_shop_panel_state()
        stack = await vts.build_stack(
            work_dir, price=0, member_count=len(participants),
            members=members, participants=participants, owner_id=OWNER,
            catalog=catalog, access_port=OwnerFreeAccess(OWNER),
            now=now, strict=False)
        chat_id = int(stack.session.chat_id)
        run_log = start_run(
            scenario="lp-personality-group-viewer", seed=17,
            config={"chat_id": chat_id, "mode": "real-model",
                    "product": "personality",
                    "participants": [
                        {"user_id": p.user_id, "name": p.display_name,
                         "username": p.username, "role": p.role}
                        for p in participants]},
            expected=("natural group personality purchase reaches Writer, "
                      "expiry restores baseline, admin cancel clears a fresh "
                      "purchase" ),
            version={"repo": str(Path(__file__).resolve().parent.parent),
                     "commit": args.commit or _git_head(), "tree": "",
                     "dirty": None})
        run_log.attach_session(stack.session)
        stack.run_log = run_log
        report["simulator_run_id"] = run_log.run_id
        report["simulator_run_dir"] = run_log.directory.name
        overrides = MemoryOverrides()

        async def _chat_override(cid, key):
            if key == personality_session.PERSONALITY_OVERRIDE_KEY:
                return await overrides.get(int(cid))
            return None

        prompt_composer._chat_override = _chat_override
        effect = PersonalityEffect(
            db=stack.db, overrides=overrides,
            now_fn=lambda: stack.now)
        effect.order_lookup = stack.orders.store.get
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
        driver = Driver(stack, chat_id, events, run_log=run_log)
        report["model"] = model_identity(llm)
        report["candidate_commit"] = _git_head()
        report["description_1"] = _DESCRIPTION_ONE
        report["description_2"] = _DESCRIPTION_TWO

        base_ref = await prompt_composer.resolve_core_ref(chat_id)
        _check(checks, "baseline_core_not_purchased",
               expected=False,
               actual=bool(base_ref.source == "temporary"))

        # --- natural purchase #1: plain description -> content confirm -> Да
        recording.reset()
        try:
            preview, results = await _complete_confirmation(
                driver, stack, description=_DESCRIPTION_ONE)
        except Exception as exc:      # noqa: BLE001
            report["verdict"] = "FAIL"
            report["fail"] = f"purchase_flow: {type(exc).__name__}: {exc}"
            report["last_llm_calls"] = _summarize_calls(recording.calls)
            report["last_cards"] = [str(c.get("text") or "")[:500]
                                    for c in driver.cards()[-4:]]
            return report
        report["first_flow_llm_steps"] = [
            c["step"] for c in recording.calls
        ]
        description_saved = str(preview.description or "")
        report["saved_description_1"] = description_saved
        _check(checks, "plain_description_not_answered_by_writer",
               expected=0,
               actual=sum(1 for c in recording.calls
                          if c["step"] == "l2_writer"))
        _check(checks, "natural_l1_called", expected=True,
               actual=any(c["step"] == "l1_planner" for c in recording.calls))
        _check(checks, "content_confirmation_stage",
               expected="preview", actual=preview.stage)
        _check(checks, "no_invoice_owner_free",
               expected=0, actual=len(stack.session.invoices))
        orders1 = stack.orders.store.list_by_user(OWNER)
        _check(checks, "order_created_once", expected=1,
               actual=len(orders1))
        order1 = orders1[-1] if orders1 else None
        _check(checks, "worker_completed_effect", expected=True,
               actual=bool(results) and all(
                   getattr(item, "status", "") == "completed"
                   for item in results))
        if order1 is not None:
            report["order_1"] = {
                "order_id": str(order1.order_id),
                "status": str(getattr(order1.status, "value", order1.status)),
                "product": str(order1.product_key.value),
            }
            _check(checks, "order_delivered", expected="delivered",
                   actual=str(getattr(order1.status, "value",
                                      order1.status)))
        document = await overrides.get(chat_id)
        _check(checks, "overlay_applied", expected=True,
               actual=bool(document and str(document.get("core_text")
                                             or "").strip()))
        if document is not None:
            _check(checks, "overlay_text_matches_confirmed",
                   expected=description_saved,
                   actual=str(document.get("core_text") or ""))
        ref = await prompt_composer.resolve_core_ref(chat_id)
        _check(checks, "core_ref_temporary", expected="temporary",
               actual=str(ref.source))
        _check(checks, "core_ref_purchased_text", expected=True,
               actual=description_saved in str(ref.text))
        _check(checks, "core_ref_order", expected=(order1.order_id
                                                   if order1 else ""),
               actual=str(getattr(ref, "order_id", "") or ""))

        # --- actual Writer behavior change through a real Direct turn
        recording.reset()
        await driver.send_text(
            OTHER, f"@{BOT_USERNAME} расскажи коротко, что ты любишь?")
        report["writer_turn_steps"] = [c["step"] for c in recording.calls]
        writer_calls = [c for c in recording.calls if c["step"] == "l2_writer"]
        _check(checks, "writer_called_on_live_turn", expected=True,
               actual=bool(writer_calls))
        system_has = any(
            description_saved in _system_text(c["messages"])
            for c in writer_calls)
        system_count_ok = all(
            _system_text(c["messages"]).count(description_saved) == 1
            for c in writer_calls) if writer_calls else False
        _check(checks, "writer_system_has_purchased_core", expected=True,
               actual=bool(system_has))
        _check(checks, "writer_system_core_once", expected=True,
               actual=bool(system_count_ok))
        writer_reply_texts = [
            str(item.get("text") or "")
            for item in stack.session.messages
            if int(item.get("chat_id") or 0) == chat_id
        ]
        _check(checks, "writer_reply_delivered", expected=True,
               actual=any(text and text != "panel"
                          for text in writer_reply_texts[-2:]))
        manifest = prompt_composer.get_manifest(chat_id, writer="l2_writer")
        if manifest is not None:
            report["writer_manifest_lineage"] = dict(
                getattr(manifest, "core_lineage", {}) or {})

        # --- expiry restores base core (controlled virtual clock)
        original_time = personality_session.time
        try:
            virtual_now = lambda: int(stack.clock["now"]) + args.duration + 1
            personality_session.time = SimpleNamespace(
                time=staticmethod(virtual_now))
            stack.advance(args.duration + 1)
            cleaned = await effect.maintain()
            report["expiry_maintain"] = list(cleaned)
            expired_doc = await overrides.get(chat_id)
            _check(checks, "expiry_clears_overlay", expected=None,
                   actual=expired_doc)
            restored = await prompt_composer.resolve_core_ref(chat_id)
            _check(checks, "expiry_restores_base_core",
                   expected=False,
                   actual=bool(restored.source == "temporary"))
            _check(checks, "expiry_purchased_text_absent",
                   expected=False,
                   actual=bool(description_saved in str(restored.text)))
        finally:
            personality_session.time = original_time

        # --- second natural purchase then admin/owner cancel restores base
        recording.reset()
        try:
            preview2, results2 = await _complete_confirmation(
                driver, stack, description=_DESCRIPTION_TWO)
        except Exception as exc:      # noqa: BLE001
            report["verdict"] = "FAIL"
            report["fail"] = f"second_purchase_flow: {type(exc).__name__}: {exc}"
            report["last_llm_calls"] = _summarize_calls(recording.calls)
            return report
        description2 = str(preview2.description or "")
        report["saved_description_2"] = description2
        orders2 = stack.orders.store.list_by_user(OWNER)
        order2 = orders2[-1] if orders2 else None
        _check(checks, "second_order_created", expected=2,
               actual=len(orders2))
        doc2 = await overrides.get(chat_id)
        _check(checks, "second_overlay_applied", expected=True,
               actual=bool(doc2))
        ref2 = await prompt_composer.resolve_core_ref(chat_id)
        _check(checks, "second_core_temporary", expected="temporary",
               actual=str(ref2.source))
        cancelled = False
        if order2 is not None:
            cancelled = await effect.cancel(
                order2, actor_user_id=OWNER, reason="owner_cancel",
                actor_source="admin")
        _check(checks, "cancel_confirmed", expected=True, actual=bool(cancelled))
        doc_after_cancel = await overrides.get(chat_id)
        _check(checks, "cancel_clears_overlay", expected=None,
               actual=doc_after_cancel)
        restored2 = await prompt_composer.resolve_core_ref(chat_id)
        _check(checks, "cancel_restores_base_core",
               expected=False,
               actual=bool(restored2.source == "temporary"))
        _check(checks, "cancel_purchased_text_absent", expected=False,
               actual=bool(description2 in str(restored2.text)))

        report["verdict"] = "PASS" if all(c["ok"] for c in checks) else "FAIL"
        report["failed_checks"] = [c for c in checks if not c["ok"]]
        return report
    except Exception as exc:      # noqa: BLE001
        report["fail"] = f"unexpected: {type(exc).__name__}: {exc}"
        report["traceback"] = traceback.format_exc()[-3000:]
        report["verdict"] = "FAIL"
        return report
    finally:
        try:
            if run_log is not None:
                for c in checks:
                    run_log.check(
                        f"personality:{c['name']}",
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
            try:
                shutil.rmtree(work_dir, ignore_errors=True)
            except Exception:
                pass


def _summarize_calls(calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = []
    for entry in calls[-4:]:
        all_text = "\n".join(
            str(m.get("content") or "")
            for m in (entry.get("messages") or [])
            if isinstance(m, dict))
        focused = [
            line for line in all_text.splitlines()
            if any(token in line for token in (
                "ОФОРМЛЕНИЕ", "Напиши обычным", "услуга:",
                "service_id", "relation", "СООБЩЕНИЕ"))
        ]
        out.append({
            "step": entry.get("step"),
            "focused_lines": focused[-40:],
            "response_length": entry.get("response_length"),
            "response_text": entry.get("response_text", "")[:3000],
        })
    return out


def _git_head() -> str:
    try:
        import subprocess
        root = Path(__file__).resolve().parent.parent
        return subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "HEAD"],
            text=True, stderr=subprocess.DEVNULL).strip()
    except Exception:
        return ""


_DESCRIPTION_ONE = (
    "Ты жизнерадостная молодая учительница музыки: говори легко, "
    "шути, мягко подкалывай собеседников и проявляй инициативу в разговоре."
)
_DESCRIPTION_TWO = (
    "Ты спокойный пожилой экскурсовод по старым библиотекам: говори "
    "неспешно, точно и с сухим юмором."
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence-dir", default="")
    parser.add_argument("--commit", default="")
    parser.add_argument("--product-commit", default="")
    parser.add_argument("--duration", type=int, default=3600)
    parser.add_argument("--work-dir", default="")
    parser.add_argument("--keep-work-dir", action="store_true")
    return parser


async def _main(args: argparse.Namespace) -> int:
    cache = None
    try:
        # Read-only effective hot configuration (same production seam the bot
        # uses); _load_all never runs DDL/seeds and never modifies the DB.
        cache = await load_product_config_cache()
    except Exception:
        cache = None
    try:
        if not has_product_llm():
            report = {"verdict": "SKIPPED",
                      "reason": "no_product_llm_config"}
            _write_report(args, report)
            print("SKIPPED: no effective product LLM configuration",
                  file=sys.stderr)
            return 2
        try:
            real_llm = build_product_llm()
        except ProductLLMUnavailable as exc:
            report = {"verdict": "SKIPPED", "reason": str(exc)}
            _write_report(args, report)
            print(f"SKIPPED: {exc}", file=sys.stderr)
            return 2
        report = await run_scenario(args, real_llm)
        report["candidate_commit"] = (
            args.commit or report.get("candidate_commit", ""))
        report["product_commit"] = args.product_commit
        report["timestamp_utc"] = datetime.now(timezone.utc).isoformat()
        _write_report(args, report)
        print(json.dumps({
            "verdict": report.get("verdict"),
            "checks": len(report.get("checks") or ()),
            "failed": [c["name"] for c in report.get("failed_checks") or ()],
            "fail": report.get("fail"),
        }, ensure_ascii=False))
        return 0 if report.get("verdict") == "PASS" else 1
    finally:
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass


def _write_report(args: argparse.Namespace, report: dict[str, Any]) -> None:
    if not args.evidence_dir:
        return
    out_dir = Path(args.evidence_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "real-model-personality-group.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main(_parser().parse_args())))
