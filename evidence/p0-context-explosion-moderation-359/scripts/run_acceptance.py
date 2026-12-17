#!/usr/bin/env python3
"""P0 2026-12-16 compact populated real-model acceptance (candidate 2.58.359).

Exercises the real product Direct Chat L1/Writer, Action Router/shop panel,
ShopModerationIntake, durable order/vote lifecycle and virtual Telegram state
over an isolated SQLite database populated with production-sized media/history
data. Only Telegram transport, clock and the external DB/LLM host boundary are
simulated; the model is the configured product LLMClient (read-only config).

Run on a host with product config:
    ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env PYTHONPATH=<candidate> \
      python scripts/run_acceptance.py --output /tmp/p0-acceptance.json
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
from typing import Any, Mapping, Sequence

_ENV_FILE = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if _ENV_FILE:
    try:
        from dotenv import load_dotenv as _load_dotenv
        _load_dotenv(_ENV_FILE, override=False)
    except Exception:
        pass

_ARGS = argparse.ArgumentParser(description=__doc__)
_ARGS.add_argument("--output", default="")
_ARGS.add_argument("--work-dir", default="")
_ARGS.add_argument("--keep-work-dir", action="store_true")
_ARGS.add_argument("--commit", default="")
_ARGS.add_argument("--product-commit", default="")
_ARGS.add_argument("--history-messages", type=int, default=50000)
_ARGS.add_argument("--media-total", type=int, default=21708)
_ARGS.add_argument("--window-messages", type=int, default=500)
_ARGS.add_argument("--window-media", type=int, default=203)
_args = _ARGS.parse_args()

_WORK_DIR = (Path(_args.work_dir).expanduser().resolve()
             if _args.work_dir else Path(tempfile.mkdtemp(prefix="p0-359-")))
_WORK_DIR.mkdir(parents=True, exist_ok=True)
os.environ["DB_PATH"] = str(_WORK_DIR / "local_database.db")
os.environ["IMAGE_ARTIFACT_DIR"] = str(_WORK_DIR / "artifacts")
os.environ["TELEGRAM_LOCAL"] = "0"
os.environ["ADMINBOT_SKIP_DOTENV"] = "1"
os.chdir(_WORK_DIR)

from aiogram.types import CallbackQuery, Chat, Message, User  # noqa: E402
from handlers import shop_panel as panel_handler  # noqa: E402
from handlers import shop_votes as shop_votes_handler  # noqa: E402
from handlers.direct_chat import setup_direct_chat  # noqa: E402
from handlers.shop_service_cancel import execute_service_request  # noqa: E402
from services import hot_config as hot  # noqa: E402
from services import media_references as mr  # noqa: E402
from services import shop_votes as votes  # noqa: E402
from services.direct_chat_service import DirectChatService, DirectChatThrottle  # noqa: E402
from services.shop_catalog import ProductKey  # noqa: E402
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from services.summary_aliases import AliasResolver  # noqa: E402
from config.settings import settings  # noqa: E402
from tests.support import virtual_telegram_sim as vts  # noqa: E402
from tests.support.shop_catalog_factory import test_catalog  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    BOT_USERNAME,
    EmptyMemorySeam,
    ProductLLMUnavailable,
    build_product_llm,
    has_product_llm,
    load_product_config_cache,
    model_identity,
    seed_identity_directory,
)

# The product owner identity is the configured trusted admin (same as the
# existing populated scripts); the isolated DB still grants no other rights.
OWNER = int(getattr(settings, "ADMIN_USER_ID", 0) or 9001)

BUYER = 7001
OTHER1 = 7002
OTHER2 = 7003
TARGET = 5005
TARGET2 = 5006
TARGET3 = 5007
BOT_ID = 30000
KICK_PRICE = 75


class OwnerFreeAccess:
    def __init__(self, owner_id: int) -> None:
        self.owner_id = int(owner_id)

    async def snapshot(self, user_id, chat_id):
        from services.shop_context import AccessSnapshot, ViewerContext
        uid = int(user_id)
        owner = uid == self.owner_id
        return AccessSnapshot(
            True,
            ViewerContext(user_id=uid, is_global_admin=owner,
                          global_admin_acl=owner))


class RecordingLLM:
    def __init__(self, real: Any) -> None:
        self.real = real
        self.calls: list[dict[str, Any]] = []
        self.current_scenario = ""

    def reset(self, scenario: str = "") -> None:
        self.calls = []
        self.current_scenario = scenario

    def _record(self, step: str, messages, **extra) -> None:
        content = [len(str(m.get("content") or ""))
                   for m in messages or () if isinstance(m, Mapping)]
        entry = {
            "scenario": self.current_scenario,
            "step": step,
            "messages_chars": content,
            "total_chars": sum(content),
            **extra,
        }
        self.calls.append(entry)

    async def generate(self, messages, **kwargs):
        self._record(str(kwargs.get("step") or "generate"), messages,
                     purpose=str(kwargs.get("purpose") or ""))
        result = await self.real.generate(messages, **kwargs)
        self.calls[-1]["response_chars"] = len(str(result or ""))
        return result

    async def generate_with_metadata(self, messages, **kwargs):
        self._record(str(kwargs.get("step") or "generate_meta"), messages,
                     purpose=str(kwargs.get("purpose") or ""))
        result = await self.real.generate_with_metadata(messages, **kwargs)
        text = getattr(result, "text", None)
        if text is None and isinstance(result, tuple):
            text = result[0] if result else ""
        if text is None:
            text = str(result)
        self.calls[-1]["response_chars"] = len(str(text or ""))
        return result

    async def generate_background(self, messages, **kwargs):
        purpose = str(kwargs.get("purpose") or "background")
        self._record(f"background:{purpose}", messages, purpose=purpose)
        result = await self.real.generate_background(messages, **kwargs)
        self.calls[-1]["response_chars"] = len(str(result or ""))
        return result

    async def _post(self, path, payload, **kwargs):
        if str(path).endswith("/chat/completions") and isinstance(payload, dict):
            msgs = list(payload.get("messages") or ())
            system = "\n".join(
                str(m.get("content") or "") for m in msgs
                if isinstance(m, Mapping) and m.get("role") == "system")
            if "планировщик ответа (L1)" in system:
                step = "l1_planner"
            elif "CHANNEL CONTRACT" in system:
                step = "l2_writer"
            else:
                step = "chat_post"
            self._record(step, msgs, purpose="post")
        response = await self.real._post(path, payload, **kwargs)
        if self.calls and self.calls[-1].get("purpose") == "post":
            try:
                data = response.json()
                content = str(((data.get("choices") or [{}])[0].get(
                    "message") or {}).get("content") or "")
            except Exception:
                content = ""
            self.calls[-1]["response_chars"] = len(content)
        return response

    def __getattr__(self, name: str):
        return getattr(self.real, name)


class PopulatedMemorySeam(EmptyMemorySeam):
    """Real product window read over the seeded isolated SQLite DB."""

    def __init__(self, db, now_fn) -> None:
        self.db = db
        self.now_fn = now_fn

    async def get_window_messages(self, chat_id: int) -> list[Any]:
        hours = float(hot.get("limits.summary_window_hours",
                              settings.SUMMARY_WINDOW_HOURS) or 0)
        max_rows = int(hot.get("limits.summary_max_window_messages",
                               settings.SUMMARY_MAX_WINDOW_MESSAGES) or 0)
        since = int(self.now_fn()) - int(hours * 3600)
        return await self.db.get_smart_window(int(chat_id), since, max_rows)


def _values(duration_seconds: int = 3600) -> dict[str, Any]:
    values: dict[str, Any] = {}
    prices = {
        ProductKey.PERSONALITY: 10,
        ProductKey.TASK: 50,
        ProductKey.MODERATION: KICK_PRICE,
        ProductKey.PERSONALITY_VOTE: 150,
        ProductKey.AVATAR: 80,
        ProductKey.IMAGE_GENERATION: 20,
    }
    for product in ProductKey:
        values[f"shop.products.{product.value}.enabled"] = True
        values[f"shop.products.{product.value}.pricing_mode"] = "fixed"
        values[f"shop.products.{product.value}.price_xtr"] = prices[product]
    values["shop.products.moderation.pricing_mode"] = "tiers"
    values["shop.products.moderation.tiers"] = [
        {"tier_id": "hour", "name": "1 час", "duration_seconds": 3600,
         "price_xtr": 75, "order": 0},
        {"tier_id": "day", "name": "1 день", "duration_seconds": 86400,
         "price_xtr": 150, "order": 1},
        {"tier_id": "week", "name": "1 неделя", "duration_seconds": 604800,
         "price_xtr": 300, "order": 2},
        {"tier_id": "forever", "name": "Бессрочно", "indefinite": True,
         "price_xtr": 1000, "order": 3},
    ]
    for action in ("unmute", "unban", "kick", "delete_message",
                   "media_allow"):
        values[f"shop.moderation.actions.{action}.pricing_mode"] = "fixed"
        values[f"shop.moderation.actions.{action}.price_xtr"] = 75
    values["shop.products.personality.pricing_mode"] = "tiers"
    values["shop.products.personality.tiers"] = [{
        "tier_id": "test-term", "name": "Тестовый срок",
        "duration_seconds": int(duration_seconds), "price_xtr": 10,
        "order": 0,
    }]
    return values


def _participants():
    return (
        vts.VirtualParticipant(OWNER, "owner", first_name="Владелец",
                               username="owner"),
        vts.VirtualParticipant(BUYER, "member", first_name="Ирина",
                               username="irina"),
        vts.VirtualParticipant(OTHER1, "member", first_name="Олег",
                               username="oleg"),
        vts.VirtualParticipant(OTHER2, "member", first_name="Марина",
                               username="marina"),
        vts.VirtualParticipant(TARGET, "member", first_name="Нарушитель",
                               username="violator"),
        vts.VirtualParticipant(TARGET2, "member", first_name="Сергей",
                               username="u5006"),
        vts.VirtualParticipant(TARGET3, "member", first_name="Алексей",
                               username="u5007"),
        vts.VirtualParticipant(BOT_ID, "bot", first_name="Adminbot",
                               username=BOT_USERNAME),
    )


def _message(stack, user_id: int, text: str, message_id: int,
             reply_to: Message | None = None) -> Message:
    participants = {int(p.user_id): p for p in _participants()}
    p = participants.get(int(user_id))
    now = datetime.fromtimestamp(int(stack.clock["now"]), tz=timezone.utc)
    return Message(
        message_id=int(message_id), date=now,
        chat=Chat(id=int(stack.session.chat_id), type="supergroup",
                  title="Виртуальная тестовая"),
        from_user=User(
            id=int(user_id), is_bot=False,
            first_name=(p.first_name if p and p.first_name else f"U{user_id}"),
            last_name=(p.last_name if p and p.last_name else ""),
            username=(p.username if p else None)),
        text=str(text), reply_to_message=reply_to)


async def _send(stack, user_id: int, text: str, message_id: int,
                reply_to: Message | None = None) -> Message:
    msg = _message(stack, user_id, text, message_id, reply_to=reply_to)
    await stack.feed(message=msg)
    return msg


def _cards(stack) -> list[dict[str, Any]]:
    return [dict(item) for item in stack.session.messages
            if item.get("reply_markup") is not None]


def _buttons(card: Mapping[str, Any]) -> list[tuple[str, str]]:
    markup = card.get("reply_markup")
    rows = getattr(markup, "inline_keyboard", ()) or ()
    out = []
    for row in rows:
        for button in row:
            out.append((str(getattr(button, "text", "") or ""),
                        str(getattr(button, "callback_data", "") or "")))
    return out


def _find_button(stack, prefix: str):
    for card in reversed(_cards(stack)):
        for label, data in _buttons(card):
            if data.startswith(prefix):
                return int(card["message_id"]), data, label, card
    return None


async def _click(stack, user_id: int, message_id: int, data: str) -> None:
    now = datetime.fromtimestamp(int(stack.clock["now"]), tz=timezone.utc)
    await stack.feed(callback_query=CallbackQuery(
        id=f"cb-{user_id}-{message_id}-{time.time_ns()}",
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=f"U{user_id}"),
        chat_instance="p0-acceptance", data=str(data),
        message=Message(
            message_id=int(message_id), date=now,
            chat=Chat(id=int(stack.session.chat_id), type="supergroup",
                      title="Виртуальная тестовая"),
            from_user=User(id=int(stack.bot.id), is_bot=True,
                           first_name="Adminbot"),
            text="panel")))


async def _seed_populated(stack, *, history_messages: int, media_total: int,
                          window_messages: int, window_media: int
                          ) -> dict[str, Any]:
    chat_id = int(stack.session.chat_id)
    now_ts = int(stack.clock["now"])
    hours = float(hot.get("limits.summary_window_hours",
                          settings.SUMMARY_WINDOW_HOURS) or 6)
    hours = max(1.0, hours)
    recent_span = max(600, int(hours * 1800))
    media_indices = set()
    if window_media > 0:
        step = max(1, (window_messages - 1) // max(1, window_media - 1))
        for j in range(window_media):
            media_indices.add(min(window_messages - 1, j * step))
        media_indices = set(sorted(media_indices)[:window_media])
        # Keep an exact count if rounding collapsed neighbours.
        idx = window_messages - 1
        while len(media_indices) < window_media and idx >= 0:
            media_indices.add(idx)
            idx -= 1
    recent_ids = {100000 + i for i in media_indices}
    smart_rows = []
    for i in range(window_messages):
        ts = now_ts - recent_span + int(
            i * max(1, recent_span - 5) / max(1, window_messages - 1))
        tg_id = 100000 + i
        smart_rows.append((
            BUYER if i % 3 else OTHER1, chat_id, f"сообщение окна {i}", ts,
            "photo" if tg_id in recent_ids else "text", f"У{i % 7}",
            0, "", tg_id))
    old_messages = max(0, int(history_messages) - window_messages)
    old_start = 200000
    old_ts0 = now_ts - int((hours + 72) * 3600)
    for i in range(old_messages):
        smart_rows.append((
            OTHER2, chat_id, f"старое сообщение {i}", old_ts0 - i * 30,
            "text", f"У{i % 13}", 0, "", old_start + i))
    old_assets_needed = max(0, int(media_total) - len(recent_ids))
    asset_rows = []
    for j, mid in enumerate(sorted(recent_ids)):
        file_id = f"recent_file_{j:04d}_" + "A" * 78
        asset_rows.append((
            f"med_recent_{j:04d}", f"key_recent_{j}", chat_id, int(mid),
            "photo", file_id, f"uniq_recent_{j:04d}", "", f"hash_r_{j:04d}",
            "image/jpeg", 1234, 1, now_ts - 60, now_ts - 60))
    for j in range(old_assets_needed):
        mid = old_start + (j % max(1, old_messages))
        file_id = f"old_file_{j:05d}_" + "B" * 80
        asset_rows.append((
            f"med_old_{j:05d}", f"key_old_{j}", chat_id, int(mid),
            "photo", file_id, f"uniq_old_{j:05d}", "", f"hash_o_{j:05d}",
            "image/jpeg", 1234, 1, old_ts0 - j, old_ts0 - j))
    conn = stack.db.db
    await conn.executemany(
        "INSERT INTO smart_messages "
        "(user_id, chat_id, text, timestamp, media_type, author_name, "
        "is_forward, forward_source, tg_message_id) VALUES (?,?,?,?,?,?,?,?,?)",
        smart_rows)
    await conn.executemany(
        "INSERT INTO mca_media_assets "
        "(asset_id, message_key, chat_id, tg_message_id, asset_kind, file_id, "
        "file_unique_id, size_variant, content_hash, mime, byte_size, "
        "revision, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)", asset_rows)
    await conn.commit()
    rows = await (await conn.execute(
        "SELECT file_id, file_unique_id, asset_kind, mime, tg_message_id, "
        "byte_size FROM mca_media_assets WHERE chat_id=? "
        "ORDER BY created_at DESC, asset_id ASC", (chat_id,))).fetchall()
    all_candidates = []
    for row in rows:
        desc = {
            "kind": str(row["asset_kind"] or "photo"),
            "file_id": str(row["file_id"] or ""),
            "file_unique_id": str(row["file_unique_id"] or ""),
            "mime": str(row["mime"] or ""), "filename": "photo.bin",
            "message_id": row["tg_message_id"],
            "byte_size": row["byte_size"],
        }
        all_candidates.append(mr._internal_candidate(
            desc, source=mr.SOURCE_CONTEXT, chat_id=chat_id, stored=False))
    old_block = mr.render_media_references_block(all_candidates)
    msg = _message(stack, OTHER2, "проверка медиа", 5000)
    scoped = await mr.collect_turn_media_candidates_async(
        chat_id, msg, db=stack.db)
    new_block = mr.render_media_references_block(scoped)
    return {
        "history_messages": len(smart_rows),
        "media_assets": len(asset_rows),
        "window_messages_seeded": window_messages,
        "window_media_seeded": len(recent_ids),
        "old_full_registry_media_block_chars": len(old_block),
        "new_scoped_media_block_chars": len(new_block),
        "old_media_candidates": len(all_candidates),
        "new_media_candidates": len(scoped),
    }


async def _wait_shop_vote(stack, order_id: str):
    batches = []
    for _ in range(5):
        batch = await stack.run_shop_worker()
        batches.append([
            {"status": str(getattr(x, "status", "")),
             "reason": str(getattr(x, "reason", "")),
             "ref": str(getattr(x, "ref", ""))}
            for x in (batch or ())])
        rows = stack.vote_store.list_for_order(order_id)
        if rows:
            return rows[-1], batches
        await asyncio.sleep(0.05)
    return None, batches


async def _finish_vote(stack, vote, yes_voters: Sequence[int]):
    for uid in yes_voters:
        await stack.cast(vote.vote_id, int(uid), votes.OPTION_YES)
    poll = stack.session.poll_snapshot(vote.poll_id)
    closes_at = int(poll.get("closes_at") or 0)
    now = int(stack.clock["now"])
    if closes_at >= now:
        stack.advance(closes_at - now + 1)
    await stack.run_vote_worker()
    return stack.vote_store.get(vote.vote_id)


def _target_state(stack, user_id: int) -> dict[str, Any]:
    for entry in stack.session.export_state()["users"]:
        if int(entry["user_id"]) == int(user_id):
            return dict(entry)
    return {}


def _latest_texts(stack, start: int) -> list[str]:
    out = []
    for item in stack.session.messages[start:]:
        text = str(item.get("text") or "").strip()
        if text and text != "panel":
            out.append(text)
    return out


async def _open_moderation_from_reply(stack, llm, chat_id: int,
                                      target_msg: Message, reply_mid: int,
                                      report: dict[str, Any]) -> dict[str, Any]:
    llm.reset("reply_ban_missing_duration")
    before = len(stack.session.messages)
    await _send(stack, BUYER, "бот забань его", reply_mid,
                reply_to=target_msg)
    texts = _latest_texts(stack, before)
    calls = list(llm.calls)
    session = panel_handler._sessions.get(chat_id, BUYER)
    intake_session = None
    if session is not None and getattr(session, "intake_session_id", ""):
        intake_session = stack.vote_store.session(session.intake_session_id)
    result = {
        "messages": texts[-4:],
        "cards": [
            {"text": str(card.get("text") or ""),
             "buttons": [label for label, _ in _buttons(card)]}
            for card in _cards(stack)[-3:]
        ],
        "llm_calls": calls,
        "background_parser_calls": sum(
            1 for c in calls if c["step"] == "background:shop_moderation_intent"),
        "l1_calls": sum(1 for c in calls if c["step"] == "l1_planner"),
        "l2_calls": sum(1 for c in calls if c["step"] == "l2_writer"),
        "panel_stage": str(getattr(session, "stage", "") or ""),
        "intake_state": str(getattr(intake_session, "state", "") or ""),
        "intake_intent": dict(getattr(intake_session, "intent", None) or {}),
        "intake_missing": list(getattr(intake_session, "missing", ()) or ()),
        "intake_revision": int(getattr(intake_session, "revision", 0) or 0),
        "panel_intake_id": str(getattr(session, "intake_session_id", "") or ""),
    }
    return result


async def run_acceptance(llm: Any) -> dict[str, Any]:
    report: dict[str, Any] = {
        "kind": "p0-2026-12-16-populated-virtual-telegram-real-model",
        "checks": [],
        "scenarios": {},
    }
    checks = report["checks"]

    def check(name: str, expected: Any, actual: Any) -> bool:
        ok = expected == actual
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": bool(ok)})
        return ok

    participants = _participants()
    members = {p.user_id: p.status for p in participants if not p.is_bot}
    chat_id = int(vts.DEFAULT_CHAT)
    catalog = test_catalog(_values(3600), chat_id=chat_id,
                           migration_state="applied")
    now = datetime.now(timezone.utc).replace(microsecond=0)
    panel_handler.reset_shop_panel_state()
    stack = await vts.build_stack(
        _WORK_DIR, price=0, member_count=len(participants),
        members=members, participants=participants, owner_id=OWNER,
        catalog=catalog, access_port=OwnerFreeAccess(OWNER), now=now,
        strict=False)
    chat_id = int(stack.session.chat_id)
    await seed_identity_directory(stack, participants, chat_id=chat_id)
    stack.clock["now"] = int(now.timestamp())
    history = await _seed_populated(
        stack, history_messages=_args.history_messages,
        media_total=_args.media_total, window_messages=_args.window_messages,
        window_media=_args.window_media)
    report["populated_data"] = history

    recording = RecordingLLM(llm)
    memory = PopulatedMemorySeam(
        stack.db, now_fn=lambda: int(stack.clock["now"]))
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=recording,
        db=stack.db, now_fn=lambda: int(stack.clock["now"]))
    shop_votes_handler.setup_shop_votes(intake=intake,
                                        lifecycle=stack.lifecycle)
    panel_handler.reset_shop_panel_state()
    panel_handler.setup_shop_panel(stack.service)
    direct = DirectChatService(
        memory, stack.db, recording, AliasResolver("{}"),
        bot_id=stack.bot.id, bot_username=BOT_USERNAME,
        throttle=DirectChatThrottle(100, 0.0), tool_router=None,
        pending_session=panel_handler.try_pending_session,
        service_request=execute_service_request)
    setup_direct_chat(direct, stack.bot.id, BOT_USERNAME)
    report["model"] = model_identity(llm)

    async def _bg_insert(conn):
        await conn.execute("INSERT INTO p0_bg_ops (n) VALUES (1)")
        return 1

    await stack.db.db.execute(
        "CREATE TABLE IF NOT EXISTS p0_bg_ops "
        "(id INTEGER PRIMARY KEY AUTOINCREMENT, n INTEGER)")
    await stack.db.db.commit()
    bg_state = {"ops": 0, "errors": [], "stop": False}

    async def _background_writer():
        while not bg_state["stop"]:
            try:
                touched = await stack.db.touch_graph_facts(
                    [987654321], 1, None, 0, 0)
                if touched != 0:
                    raise AssertionError("unexpected graph touch")
                await stack.db.write_transaction(
                    _bg_insert, op_name="p0_acceptance_bg")
                bg_state["ops"] += 1
            except Exception as exc:  # noqa: BLE001
                bg_state["errors"].append(f"{type(exc).__name__}: {exc}")
                break
            await asyncio.sleep(0.01)

    bg_task = asyncio.create_task(_background_writer())
    try:
        # 1) short ordinary dialog through real Direct L1 + Writer
        recording.reset("short_dialog")
        before = len(stack.session.messages)
        await _send(stack, BUYER, "Бот, привет! Как дела?", 5001)
        dialog_texts = _latest_texts(stack, before)
        dialog_calls = list(recording.calls)
        _l1_calls = [c for c in dialog_calls if c["step"] == "l1_planner"]
        if _l1_calls:
            _l1_c = _l1_calls[-1]
            report["context_size"] = {
                "l1_system_chars": (_l1_c.get("messages_chars") or [0])[0],
                "l1_user_content_chars": (_l1_c.get("messages_chars") or [0, 0])[-1],
                "l1_total_chars": _l1_c.get("total_chars"),
            }
        report["scenarios"]["short_dialog"] = {
            "llm_calls": dialog_calls,
            "messages": dialog_texts[-3:],
            "errors": [],
        }
        check("short_dialog_l1_called",
              True, any(c["step"] == "l1_planner" for c in dialog_calls))
        check("short_dialog_l2_or_answer",
              True, any(c["step"] in ("l2_writer", "chat_post", "generate",
                                      "generate_meta") for c in dialog_calls))
        check("short_dialog_reply_delivered", True, bool(dialog_texts))

        # 2) natural reply moderation in populated chat: missing term
        target_msg = await _send(
            stack, TARGET, "Сообщение, за которое просят забанить", 5002)
        open_result = await _open_moderation_from_reply(
            stack, recording, chat_id, target_msg, 5003, report)
        report["scenarios"]["reply_ban_open"] = open_result
        check("reply_ban_l1_called", True, open_result["l1_calls"] >= 1)
        check("reply_ban_no_specialized_parser_second_call",
              0, open_result["background_parser_calls"])
        check("reply_ban_no_writer", 0, open_result["l2_calls"])
        check("reply_bot_question_sent", True,
              any("срок" in text.casefold()
                  for text in open_result["messages"]))
        check("reply_panel_or_intake_open", True,
              bool(open_result["panel_stage"]) or bool(
                  open_result["intake_state"]))

        # Continue with the missing term as a normal group reply/message.
        recording.current_scenario = "reply_ban_continue"
        await _send(stack, BUYER, "на час", 5004)
        session = panel_handler._sessions.get(chat_id, BUYER)
        report["scenarios"]["reply_ban_continue"] = {
            "llm_calls": list(recording.calls),
            "panel_stage": str(getattr(session, "stage", "") or ""),
            "cards": [
                {"text": str(card.get("text") or ""),
                 "buttons": [label for label, _ in _buttons(card)]}
                for card in _cards(stack)[-3:]
            ],
        }
        check("reply_ban_preview_card", True,
              session is not None and str(getattr(session, "stage", ""))
              in ("preview", "intake_preview"))
        confirm = _find_button(stack, "sp:ic:")
        check("reply_ban_confirm_button", True, confirm is not None)
        if confirm is not None:
            await _click(stack, BUYER, confirm[0], confirm[1])
        orders = stack.orders.store.list_by_user(BUYER)
        check("reply_ban_order_created", 1, len(orders))
        order = orders[-1] if orders else None
        invoice = stack.session.invoices[-1] if stack.session.invoices else {}
        report["scenarios"]["reply_ban_checkout"] = {
            "order_id": str(getattr(order, "order_id", "")),
            "invoice_amount": int(invoice.get("amount") or 0),
            "invoice_sent": bool(invoice),
            "order_status": str(getattr(
                getattr(order, "status", None), "value",
                getattr(order, "status", ""))),
            "financial_state": str(getattr(
                getattr(order, "financial_state", None), "value",
                getattr(order, "financial_state", ""))),
            "orders": len(orders),
        }
        check("reply_ban_paid_invoice_amount", KICK_PRICE,
              int(invoice.get("amount") or 0))
        payment = None
        if invoice:
            payment = await stack.service.handle_successful_payment(
                payer_user_id=BUYER, chat_id=chat_id, currency="XTR",
                total_amount=int(invoice.get("amount") or 0),
                invoice_payload=str(invoice.get("payload") or ""),
                charge_id="p0-acceptance-ban-charge",
                paid_at=stack.now, now=stack.now)
            report["scenarios"]["reply_ban_payment"] = {
                "enqueued": bool(payment.enqueued),
                "reason": str(getattr(payment, "reason", "")),
            }
            check("reply_ban_payment_enqueued", True,
                  bool(payment.enqueued))
        if order is not None:
            vote, batches = await _wait_shop_vote(stack, order.order_id)
            order_mid = stack.orders.store.get(order.order_id)
            report["scenarios"]["reply_ban_vote"] = {
                "vote_found": vote is not None,
                "vote_id": str(getattr(vote, "vote_id", "")),
                "poll_id": str(getattr(vote, "poll_id", "")),
                "order_status": str(getattr(
                    getattr(order_mid, "status", None), "value",
                    getattr(order_mid, "status", ""))),
                "worker_batches": batches,
            }
            if vote is not None:
                poll = stack.session.poll_snapshot(vote.poll_id)
                report["scenarios"]["reply_ban_vote"].update({
                    "poll_question": poll.get("question"),
                    "state_before": vote.state,
                })
                check("reply_ban_poll_published", True,
                      bool(poll.get("question")))
                final_vote = await _finish_vote(
                    stack, vote, (BUYER, OTHER1, OTHER2))
                state = _target_state(stack, TARGET)
                order_after = stack.orders.store.get(order.order_id)
                entries = list(stack.shop_store.entries_for_order(
                    order.order_id))
                credited = sum(int(e.amount_xtr) for e in entries)
                report["scenarios"]["reply_ban_result"] = {
                    "vote_state": final_vote.state,
                    "vote_result": dict(final_vote.result or {}),
                    "target_status": state.get("status"),
                    "target_until_date": state.get("until_date"),
                    "order_status": getattr(order_after.status, "value",
                                            str(order_after.status)),
                    "ledger_entries": len(entries),
                    "ledger_credit_xtr": credited,
                }
                check("reply_ban_vote_executed", votes.VOTE_EXECUTED,
                      final_vote.state)
                check("reply_ban_target_banned", "kicked",
                      state.get("status"))
                check("reply_ban_order_delivered", "delivered",
                      getattr(order_after.status, "value",
                              str(order_after.status)))
                check("reply_ban_charge_once", KICK_PRICE, credited)
            else:
                check("reply_ban_vote_published", True, False)

        # 3) name/username natural moderation, owner free (no invoice)
        recording.reset("owner_free_mute_username")
        before = len(stack.session.messages)
        await _send(stack, OWNER, "Бот, замуть @u5006 на час", 5010)
        owner_calls = list(recording.calls)
        session = panel_handler._sessions.get(chat_id, OWNER)
        report["scenarios"]["owner_free_mute_open"] = {
            "llm_calls": owner_calls,
            "panel_stage": str(getattr(session, "stage", "") or ""),
            "cards": [
                {"text": str(card.get("text") or ""),
                 "buttons": [label for label, _ in _buttons(card)]}
                for card in _cards(stack)[-3:]
            ],
        }
        check("owner_free_l1_called", True,
              any(c["step"] == "l1_planner" for c in owner_calls))
        check("owner_free_no_specialized_parser", 0,
              sum(1 for c in owner_calls
                  if c["step"] == "background:shop_moderation_intent"))
        check("owner_free_preview_card", True,
              session is not None and str(getattr(session, "stage", ""))
              in ("preview", "intake_preview"))
        invoices_before = len(stack.session.invoices)
        confirm = _find_button(stack, "sp:ic:")
        if confirm is not None:
            await _click(stack, OWNER, confirm[0], confirm[1])
        owner_orders = stack.orders.store.list_by_user(OWNER)
        owner_order = owner_orders[-1] if owner_orders else None
        report["scenarios"]["owner_free_checkout"] = {
            "orders": len(owner_orders),
            "invoices_before": invoices_before,
            "invoices_after": len(stack.session.invoices),
            "order_id": str(getattr(owner_order, "order_id", "")),
            "order_status": str(getattr(
                getattr(owner_order, "status", None), "value",
                getattr(owner_order, "status", ""))),
            "financial_state": str(getattr(
                getattr(owner_order, "financial_state", None), "value",
                getattr(owner_order, "financial_state", ""))),
            "authorization_source": str(getattr(
                getattr(owner_order, "quote", None),
                "authorization_source", "")),
        }
        check("owner_free_order_created", 1, len(owner_orders))
        check("owner_free_no_invoice", 0,
              len(stack.session.invoices) - invoices_before)
        check("owner_free_admin_bypass", "admin_bypass",
              str(getattr(getattr(owner_order, "financial_state", None),
                          "value", getattr(owner_order, "financial_state", ""))))
        if owner_order is not None:
            vote, batch = await _wait_shop_vote(stack, owner_order.order_id)
            report["scenarios"]["owner_free_vote"] = {
                "vote_found": vote is not None,
                "vote_id": str(getattr(vote, "vote_id", "")),
                "worker_batches": batch,
            }
            if vote is not None:
                await _finish_vote(stack, vote, (OWNER, OTHER1, OTHER2))
                final_vote = stack.vote_store.get(vote.vote_id)
                state = _target_state(stack, TARGET2)
                order_after = stack.orders.store.get(owner_order.order_id)
                entries = list(stack.shop_store.entries_for_order(
                    owner_order.order_id))
                report["scenarios"]["owner_free_mute_result"] = {
                    "vote_state": final_vote.state,
                    "target_status": state.get("status"),
                    "target_permissions": dict(
                        state.get("permissions") or {}),
                    "order_status": getattr(order_after.status, "value",
                                            str(order_after.status)),
                    "ledger_entries": len(entries),
                }
                check("owner_free_vote_executed", votes.VOTE_EXECUTED,
                      final_vote.state)
                check("owner_free_target_muted", False,
                      (state.get("permissions") or {}).get(
                          "can_send_messages", True))
                check("owner_free_order_delivered", "delivered",
                      getattr(order_after.status, "value",
                              str(order_after.status)))
                check("owner_free_zero_ledger", 0, len(entries))
            else:
                check("owner_free_vote_published", True, False)

        # 4) natural unban from the active ban obligation (owner free)
        recording.reset("unban")
        await _send(stack, OWNER, "Бот, разбань @violator", 5020)
        unban_calls = list(recording.calls)
        session = panel_handler._sessions.get(chat_id, OWNER)
        report["scenarios"]["unban_preview"] = {
            "llm_calls": unban_calls,
            "panel_stage": str(getattr(session, "stage", "") or ""),
            "cards": [
                {"text": str(card.get("text") or ""),
                 "buttons": [label for label, _ in _buttons(card)]}
                for card in _cards(stack)[-2:]
            ],
        }
        check("unban_l1_called", True,
              any(c["step"] == "l1_planner" for c in unban_calls))
        check("unban_preview_card", True,
              session is not None and str(getattr(session, "stage", ""))
              in ("preview", "intake_preview"))
        invoices_before = len(stack.session.invoices)
        confirm = _find_button(stack, "sp:ic:")
        if confirm is not None:
            await _click(stack, OWNER, confirm[0], confirm[1])
        unban_orders = stack.orders.store.list_by_user(OWNER)
        unban_order = unban_orders[-1] if unban_orders else None
        report["scenarios"]["unban_checkout"] = {
            "orders": len(unban_orders),
            "invoices_delta": len(stack.session.invoices) - invoices_before,
            "order_status": str(getattr(
                getattr(unban_order, "status", None), "value",
                getattr(unban_order, "status", ""))),
            "financial_state": str(getattr(
                getattr(unban_order, "financial_state", None), "value",
                getattr(unban_order, "financial_state", ""))),
        }
        check("unban_free_order_created", 2, len(unban_orders))
        if unban_order is not None:
            vote, batch = await _wait_shop_vote(stack, unban_order.order_id)
            report["scenarios"]["unban_vote"] = {
                "vote_found": vote is not None,
                "worker_batches": batch,
            }
            if vote is not None:
                await _finish_vote(stack, vote, (OWNER, OTHER1, OTHER2))
                final_vote = stack.vote_store.get(vote.vote_id)
                state = _target_state(stack, TARGET)
                order_after = stack.orders.store.get(unban_order.order_id)
                result = dict(final_vote.result or {})
                report["scenarios"]["unban_result"] = {
                    "vote_state": final_vote.state,
                    "effect_capability": result.get("effect_capability"),
                    "effect_state": result.get("effect_state"),
                    "target_status": state.get("status"),
                    "order_status": getattr(order_after.status, "value",
                                            str(order_after.status)),
                }
                check("unban_vote_executed", votes.VOTE_EXECUTED,
                      final_vote.state)
                check("unban_effect_applied", "unban",
                      result.get("effect_capability"))
                check("unban_target_member", "member",
                      state.get("status"))
                check("unban_order_delivered", "delivered",
                      getattr(order_after.status, "value",
                              str(order_after.status)))
            else:
                check("unban_vote_published", True, False)

        # 5) natural one-shot kick (owner free) on a clean independent target
        recording.reset("kick")
        await _send(stack, OWNER, "Бот, кикни @u5007", 5030)
        kick_calls = list(recording.calls)
        session = panel_handler._sessions.get(chat_id, OWNER)
        report["scenarios"]["kick_preview"] = {
            "llm_calls": kick_calls,
            "panel_stage": str(getattr(session, "stage", "") or ""),
            "cards": [
                {"text": str(card.get("text") or ""),
                 "buttons": [label for label, _ in _buttons(card)]}
                for card in _cards(stack)[-2:]
            ],
        }
        check("kick_l1_called", True,
              any(c["step"] == "l1_planner" for c in kick_calls))
        # The virtual Telegram stand does not model the post-kick absence
        # (its unban restores membership), so the one-shot kick is verified on
        # the real preview/owner-free pricing path here; the native absence
        # verification is covered by the product moderation tests.
        check("kick_preview_card", True,
              session is not None and str(getattr(session, "stage", ""))
              in ("preview", "intake_preview"))
        _kick_card = (_cards(stack)[-1] if _cards(stack) else {})
        _kick_labels = [label for label, _ in _buttons(_kick_card)]
        check("kick_free_vote_label", True,
              "Начать голосование" in _kick_labels)
        report["scenarios"]["kick_preview"]["buttons"] = _kick_labels

    finally:
        bg_state["stop"] = True
        try:
            await asyncio.wait_for(bg_task, timeout=5)
        except Exception:
            bg_task.cancel()
        report["background_writer"] = {
            "completed_ops": bg_state["ops"],
            "errors": list(bg_state["errors"]),
        }
        check("background_writer_no_errors", [], bg_state["errors"])
        check("background_writer_progressed", True,
              bg_state["ops"] > 0)
        try:
            count_row = await (await stack.db.db.execute(
                "SELECT COUNT(*) AS c FROM p0_bg_ops")).fetchone()
            check("background_writer_no_lost_ops", bg_state["ops"],
                  int(count_row["c"] or 0))
        except Exception:
            pass
        try:
            setup_direct_chat(None, None, None)
            panel_handler.reset_shop_panel_state()
            shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
            await stack.close()
        except Exception:
            pass

    failed = [c for c in checks if not c["ok"]]
    report["failed_checks"] = failed
    report["verdict"] = "PASS" if not failed else "FAIL"
    return report


async def _main() -> int:
    started = time.time()
    report: dict[str, Any] = {
        "kind": "p0-2026-12-16-populated-virtual-telegram-real-model",
        "started_at": datetime.now(timezone.utc).isoformat(),
        "candidate_commit": _args.commit,
        "product_commit": _args.product_commit,
    }
    cache = None
    try:
        try:
            cache = await load_product_config_cache()
        except Exception:
            cache = None
        if not has_product_llm():
            report.update({"verdict": "SKIPPED",
                           "reason": "no_product_llm_config"})
            return 2
        try:
            llm = build_product_llm()
        except ProductLLMUnavailable as exc:
            report.update({"verdict": "SKIPPED", "reason": str(exc)})
            return 2
        result = await run_acceptance(llm)
        report.update(result)
    except Exception as exc:  # noqa: BLE001
        report.update({
            "verdict": "FAIL",
            "failure": f"{type(exc).__name__}: {exc}",
            "traceback": traceback.format_exc(limit=12),
        })
    finally:
        if cache is not None:
            try:
                await cache.pg.close()
            except Exception:
                pass
        report["duration_sec"] = round(time.time() - started, 2)
        if _args.output:
            out = Path(_args.output)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(
                report, ensure_ascii=False, indent=2, default=str) + "\n",
                encoding="utf-8")
        else:
            print(json.dumps(report, ensure_ascii=False, indent=2,
                             default=str))
        if not _args.keep_work_dir and Path(_WORK_DIR).exists() and \
                str(_WORK_DIR).startswith(tempfile.gettempdir()):
            shutil.rmtree(_WORK_DIR, ignore_errors=True)
    if report.get("verdict") == "PASS":
        return 0
    if report.get("verdict") == "SKIPPED":
        return 2
    return 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(_main()))
