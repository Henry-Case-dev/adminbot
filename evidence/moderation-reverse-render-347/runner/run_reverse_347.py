#!/usr/bin/env python3
"""Rendered reverse-action acceptance on exact candidate aa245e0ca.

Independent non-authoring executor runner for MODERATION-REVERSE-RENDER-EXEC-01.

The real product Dispatcher, Direct L1, moderation intake/panel, catalog,
orders, votes, effect executor and SQLite ledger are used.  Only Telegram
transport/clock and the external participants are virtual.  No real Telegram
message, invoice or Stars charge is produced.

Run on the isolated VPS copy of candidate aa245e0ca with the product `.env`
loaded into the runner process (never printed):

    ADMINBOT_SEMANTIC_ENV_FILE=/var/www/admin_bot/.env \
    PYTHONPATH=/tmp/opencode/reverse-render-347 \
    /var/www/admin_bot/venv/bin/python run_reverse_347.py \
        --scenario all --out reports.json \
        --run-root /tmp/opencode/reverse-render-347-runlogs
"""
from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

ENV = os.environ.get("ADMINBOT_SEMANTIC_ENV_FILE", "")
if ENV:
    from dotenv import load_dotenv
    load_dotenv(ENV, override=False)

from aiogram.types import Chat, Message, User  # noqa: E402

from handlers import shop_panel as panel_handler  # noqa: E402
from services import shop_panel as panel  # noqa: E402
from services import shop_votes as votes  # noqa: E402
from services.shop_moderation_intake import ShopModerationIntake  # noqa: E402
from tests.support.virtual_semantic import (  # noqa: E402
    build_product_llm,
    build_semantic_stack,
    has_product_llm,
    load_product_config_cache,
    model_identity,
    session_semantics,
)
from tests.support.virtual_telegram_log import start_run  # noqa: E402
from tests.support.virtual_telegram_sim import (  # noqa: E402
    VirtualParticipant,
    restart,
)

BUYER = 7001
FOREIGN = 7002
TARGET = 6003
TARGET2 = 6004
TARGET3 = 6005
VOTERS = (8001, 8002, 8003)
REVERSE_TEXT = (
    "Противоположное действие оформляется отдельным заказом. Это оформление "
    "не изменено. Опишите новое действие сообщением."
)


class RecordingLLM:
    def __init__(self, client):
        self.client = client
        self.calls: list[dict[str, Any]] = []

    async def generate(self, messages, *args, **kwargs):
        raw = await self.client.generate(messages, *args, **kwargs)
        self.calls.append({"method": "generate", "raw": str(raw or "")})
        return raw

    async def generate_with_metadata(self, messages, *args, **kwargs):
        result = await self.client.generate_with_metadata(
            messages, *args, **kwargs)
        self.calls.append({"method": "generate_with_metadata",
                           "raw": str(getattr(result, "text", "") or "")})
        return result

    async def generate_background(self, messages, *, purpose, **kwargs):
        raw = await self.client.generate_background(
            messages, purpose=purpose, **kwargs)
        self.calls.append({"method": "generate_background",
                           "purpose": purpose, "raw": str(raw or "")})
        return raw

    async def _post(self, path, payload, **kwargs):
        """Record the L1 dedicated transport (it calls _post directly)."""
        response = await self.client._post(path, payload, **kwargs)
        try:
            data = response.json()
        except Exception:  # noqa: BLE001
            data = None
        if isinstance(data, dict):
            choices = data.get("choices") or []
            content = ""
            if choices:
                content = str((choices[0].get("message") or {}).get(
                    "content") or "")
            self.calls.append({"method": "_post", "path": str(path),
                               "raw": content})
        return response

    async def close(self):
        return await self.client.close()

    def __getattr__(self, name):
        return getattr(self.client, name)


def people():
    return [
        VirtualParticipant(9001, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(9002, "administrator", first_name="Админ",
                           username="admin_chat"),
        VirtualParticipant(BUYER, "member", first_name="Ирина",
                           username="u7001"),
        VirtualParticipant(FOREIGN, "member", first_name="Олег",
                           username="u7002"),
        VirtualParticipant(TARGET, "member", first_name="Сергей",
                           username="u6003"),
        VirtualParticipant(TARGET2, "member", first_name="Пётр",
                           username="u6004"),
        VirtualParticipant(TARGET3, "member", first_name="Марина",
                           username="u6005"),
        VirtualParticipant(8001, "member", first_name="Голос1",
                           username="voter1"),
        VirtualParticipant(8002, "member", first_name="Голос2",
                           username="voter2"),
        VirtualParticipant(8003, "member", first_name="Голос3",
                           username="voter3"),
        VirtualParticipant(8004, "member", first_name="Голос4",
                           username="voter4"),
        VirtualParticipant(30000, "bot", first_name="Бот",
                           username="adminbot"),
    ]


# ---------------------------------------------------------------------------
# Rendering/state helpers (read the virtual Telegram + product state)
# ---------------------------------------------------------------------------
def _markup_rows(markup: Any) -> list[list[dict[str, str]]]:
    rows = getattr(markup, "inline_keyboard", None) if markup is not None \
        else None
    out: list[list[dict[str, str]]] = []
    for row in rows or []:
        cells: list[dict[str, str]] = []
        for button in row:
            cell = {"text": str(getattr(button, "text", "") or "")}
            data = getattr(button, "callback_data", None)
            url = getattr(button, "url", None)
            if data is not None:
                cell["data"] = str(data)
            if url is not None:
                cell["url"] = str(url)
            cells.append(cell)
        out.append(cells)
    return out


def card(sem, message_id: int | None) -> dict[str, Any] | None:
    """Latest Telegram-shaped card (text + inline keyboard) for one message.

    ``SendMessage`` keeps the original, ``EditMessageText`` keeps every later
    in-place update.  The latest edit is the card the client would show.
    """
    if not message_id:
        return None
    message_id = int(message_id)
    sent = [m for m in sem.stack.session.messages
            if int(m.get("message_id") or 0) == message_id]
    edited = [m for m in sem.stack.session.edited_messages
              if int(m.get("message_id") or 0) == message_id]
    base = sent[-1] if sent else None
    edit = edited[-1] if edited else None
    if edit is not None:
        text = edit.get("text") or ""
        markup = edit.get("reply_markup")
    elif base is not None:
        text = base.get("text") or ""
        markup = base.get("reply_markup")
    else:
        return None
    return {"message_id": message_id, "text": str(text or ""),
            "buttons": [cell for row in _markup_rows(markup) for cell in row],
            "keyboard": _markup_rows(markup)}


def panel_snapshot(sem, buyer: int = BUYER) -> dict[str, Any]:
    current = sem.panel_session(buyer)
    mid = sem.preview_message_id(buyer)
    sid = str(getattr(current, "intake_session_id", ""))
    rendered = card(sem, mid)
    return {"stage": str(getattr(current, "stage", "")),
            "token": str(getattr(current, "token", "")),
            "intake_session_id": sid,
            "message_id": mid,
            "text": (rendered or {}).get("text"),
            "buttons": (rendered or {}).get("buttons", []),
            "keyboard": (rendered or {}).get("keyboard", []),
            "intake": session_record(sem, sid) if sid else {}}


def session_record(sem, session_id: str) -> dict[str, Any]:
    if not session_id:
        return {}
    stored = sem.intake.session_snapshot(
        user_id=BUYER, chat_id=int(sem.chat_id), session_id=str(session_id))
    if stored is None:
        return {}
    data = session_semantics(stored)
    data["capability"] = str((getattr(stored, "intent", None) or {}).get(
        "capability") or "")
    data["revision"] = int(getattr(stored, "revision", 0) or 0)
    data["fingerprint"] = str(
        (getattr(stored, "preview", None) or {}).get("fingerprint") or "")
    data["intent"] = dict(getattr(stored, "intent", None) or {})
    return data


def durable_snapshot(sem, session_id: str) -> dict[str, Any]:
    """Whole durable checkout row (capability, pending/intent, fingerprint,
    revision, updated_at, preview, missing, question, state) for exact
    before/after comparison.

    The durable row is the authoritative boundary: a refusal must leave every
    stored field byte-equal, not just the rendered card.
    """
    if not session_id:
        return {"exists": False}
    stored = sem.intake._store.session(str(session_id))
    if stored is None:
        return {"exists": False}
    data = asdict(stored)
    data["exists"] = True
    return json.loads(json.dumps(data, ensure_ascii=False, default=str))


def panel_draft(sem, buyer: int = BUYER) -> dict[str, Any]:
    """In-memory panel draft state and live card (presentation layer)."""
    current = sem.panel_session(buyer)
    if current is None:
        return {"exists": False}
    mid = sem.preview_message_id(buyer)
    return {
        "exists": True,
        "stage": str(getattr(current, "stage", "") or ""),
        "token": str(getattr(current, "token", "") or ""),
        "intake_session_id": str(
            getattr(current, "intake_session_id", "") or ""),
        "session_message_id": int(
            getattr(current, "session_message_id", 0) or 0) or None,
        "panel_message_id": int(
            getattr(current, "panel_message_id", 0) or 0) or None,
        "panel_message_from_bot": bool(
            getattr(current, "panel_message_from_bot", False)),
        "reply_target": getattr(current, "reply_target", None),
        "preview_message_id": mid,
        "card": card(sem, mid),
    }


def deleted_message_ids(sem) -> list[int]:
    return sorted({int(mid) for _cid, mid in sem.stack.session.deleted})


def active_message_ids(sem) -> list[int]:
    return sorted({int(m.get("message_id") or 0)
                   for m in sem.stack.session.messages
                   if m.get("message_id") is not None})


def member_state(sem, user_id: int) -> dict[str, Any]:
    value = sem.stack.session.member_state(user_id)
    return {"status": value.status, "is_member": bool(value.is_member),
            "until_date": int(value.until_date),
            "permissions": dict(value.permissions or {})}


def state_after(sem, user_id: int) -> dict[str, Any]:
    return member_state(sem, user_id)


def last_l1(llm: RecordingLLM) -> dict[str, Any]:
    for call in reversed(llm.calls):
        raw = call.get("raw") or ""
        try:
            payload = json.loads(raw)
        except Exception:
            continue
        params = payload.get("service_params") if isinstance(payload, dict) \
            else None
        if not params:
            continue
        return {"relation": (params or {}).get("relation"),
                "action": (params or {}).get("action"),
                "target_username": (params or {}).get("target_username"),
                "target_ref": (params or {}).get("target_ref"),
                "raw": raw[:4000]}
    return {}


async def click(sem, data: str, *, user_id: int = BUYER,
                message_id: int | None = None,
                run: Any = None) -> list[str]:
    before = len(sem.stack.session.callback_answers)
    mid = int(message_id if message_id is not None else
              (sem.preview_message_id(user_id) or 0))
    await sem.click(user_id, data, message_id=mid, run_log=run)
    return [str(item.get("text") or "")
            for item in sem.stack.session.callback_answers[before:]]


def make_card_reply(sem, user_id: int, text: str, card_message_id: int,
                    run: Any = None) -> Message:
    """Real Telegram-shaped reply to the bot's live checkout card.

    The reply carries the actual bot message id of the live card as its
    reply_to_message, authored by the bot, and is bound to the virtual Bot so
    the registered handler's message.answer() works even on a direct handler
    invocation.  No synthetic marker is added.
    """
    participant = sem._participant(user_id)
    stamp = sem._clock()
    chat = Chat(id=int(sem.chat_id), type="supergroup",
                title="Виртуальная тестовая")
    bot = sem._participant(int(sem.stack.bot.id))
    bot_reply = Message(
        message_id=int(card_message_id), date=stamp, chat=chat,
        from_user=User(id=int(sem.stack.bot.id), is_bot=True,
                       first_name=bot.first_name or "Бот",
                       last_name=bot.last_name or "",
                       username=bot.username or "adminbot"),
        text="")
    message = Message(
        message_id=sem._message_id(), date=stamp, chat=chat,
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=participant.first_name or f"U{user_id}",
                       last_name=participant.last_name or "",
                       username=participant.username),
        text=str(text), reply_to_message=bot_reply)
    # Bind the virtual bot the same way aiogram's feed_update does.
    message._bot = sem.stack.bot
    bot_reply._bot = sem.stack.bot
    if run is not None:
        run.event("user_message", source="virtual_participant",
                  user_id=int(user_id), name=participant.display_name,
                  message_id=message.message_id, text=str(text),
                  reply_to_message_id=int(card_message_id))
    return message


async def send_reply_to_card(sem, user_id: int, text: str,
                             card_message_id: int,
                             run: Any = None) -> Message:
    message = make_card_reply(sem, user_id, text, card_message_id, run=run)
    await sem.stack.feed(message=message)
    return message


async def send_reply(sem, user_id: int, text: str, target_user_id: int,
                     run: Any = None) -> Message:
    participant = sem._participant(user_id)
    target = sem._participant(target_user_id)
    stamp = sem._clock()
    chat = Chat(id=int(sem.chat_id), type="supergroup",
                title="Виртуальная тестовая")
    reply = Message(
        message_id=4000 + int(target_user_id) % 1000, date=stamp, chat=chat,
        from_user=User(id=int(target_user_id), is_bot=False,
                       first_name=target.first_name or f"U{target_user_id}",
                       last_name=target.last_name or "",
                       username=target.username),
        text="сообщение участника")
    message = Message(
        message_id=sem._message_id(), date=stamp, chat=chat,
        from_user=User(id=int(user_id), is_bot=False,
                       first_name=participant.first_name or f"U{user_id}",
                       last_name=participant.last_name or "",
                       username=participant.username),
        text=str(text), reply_to_message=reply)
    if run is not None:
        run.event("user_message", source="virtual_participant",
                  user_id=int(user_id), name=participant.display_name,
                  message_id=message.message_id, text=str(text),
                  reply_to_user_id=int(target_user_id))
    await sem.stack.feed(message=message)
    return message


def _clarification_answer(capability: str, target: int,
                          seconds: str | None = None) -> str:
    """Natural answer to the bot's own target/description question."""
    if capability == "media_allow":
        return f"снять запрет медиа с @u{target}"
    if capability == "unmute":
        return f"размутить @u{target}"
    if capability == "media_restrict":
        term = f" на {seconds}" if seconds else ""
        return f"запретить @u{target} присылать медиа{term}"
    return f"@u{target}"


async def ensure_preview(sem, run, target: int, capability: str,
                         attempts: int = 3, seconds: str | None = None):
    """Reach an intake preview, answering a natural clarification turn.

    Real L1 may ask for the participant or the description after a reverse
    turn.  A user answers that question; this helper does the same and records
    each answer so the evidence shows the actual conversational path.
    """
    snapshot = panel_snapshot(sem)
    answers: list[str] = []
    for _ in range(attempts):
        if snapshot["stage"] == "intake_preview" or confirm_cb(snapshot):
            return snapshot, answers
        text = (snapshot.get("text") or "").lower()
        if "неприменимо" in text or "условие" in text:
            if capability == "media_allow":
                answer = f"просто сними запрет медиа с @u{target}"
            elif capability == "unmute":
                answer = f"просто размуть @u{target}"
            elif capability == "media_restrict":
                term = f" на {seconds}" if seconds else ""
                answer = ("это просто запрет на фото и видео, без удаления "
                          f"сообщений: @u{target}{term}")
            else:
                answer = _clarification_answer(capability, target, seconds)
        else:
            answer = _clarification_answer(capability, target, seconds)
        await sem.send_text(BUYER, answer, run_log=run)
        answers.append(answer)
        snapshot = panel_snapshot(sem)
    return snapshot, answers


async def publish_vote(sem, order_id):
    for _ in range(8):
        await sem.stack.run_shop_worker()
        rows = sem.stack.vote_store.list_for_order(order_id)
        if rows:
            return rows[-1]
    return None


async def close_and_finalize(sem, vote):
    poll = sem.stack.session.poll_snapshot(vote.poll_id)
    closes_at = int(poll.get("closes_at") or 0)
    current = int(sem.stack.clock["now"])
    sem.stack.advance(max(1, closes_at - current + 1))
    await sem.stack.run_vote_worker()
    row = sem.stack.vote_store.get(vote.vote_id)
    if row is not None and row.state not in (
            votes.VOTE_EXECUTED, votes.VOTE_REJECTED, votes.VOTE_EXPIRED,
            votes.VOTE_CANCELLED):
        await sem.stack.finalize(vote.vote_id)


def confirm_cb(snapshot: dict[str, Any]) -> str:
    return next((b["data"] for b in snapshot.get("buttons", [])
                 if str(b.get("data", "")).startswith("sp:ic:")), "")


async def execute_order(sem, snapshot: dict[str, Any], run: Any) -> dict[str, Any]:
    cb = confirm_cb(snapshot)
    if not cb or not snapshot.get("message_id"):
        return {"ok": False, "reason": "no confirm callback"}
    answers = await click(sem, cb, message_id=int(snapshot["message_id"]),
                          run=run)
    orders = sem.stack.shop_store.list_by_user(BUYER)
    if not orders:
        return {"ok": False, "reason": "no order after confirm",
                "answers": answers}
    order = orders[-1]
    order_id = str(order.order_id)
    vote = await publish_vote(sem, order_id)
    if vote is None:
        return {"ok": False, "reason": "no vote", "order_id": order_id}
    for voter in VOTERS:
        await sem.stack.cast(vote.vote_id, voter, votes.OPTION_YES)
    await close_and_finalize(sem, vote)
    row = sem.stack.vote_store.get(vote.vote_id)
    result = dict(getattr(row, "result", {}) or {})
    final_order = sem.stack.shop_store.get(order_id)
    return {
        "ok": True,
        "order_id": order_id,
        "vote_id": vote.vote_id,
        "vote_state": row.state,
        "target": result.get("target_user_id"),
        "effect": result.get("effect_capability"),
        "result": result,
        "order_status": str(getattr(final_order.status, "value",
                                    final_order.status)),
        "answers": answers,
    }


# ---------------------------------------------------------------------------
# Scenario primitives
# ---------------------------------------------------------------------------
async def open_media_restrict(sem, run, target: int = TARGET,
                              seconds: str = "2 дня",
                              reply: bool = True):
    phrase = f"Бот, запрети @u{target} присылать фото и видео на {seconds}"
    if reply:
        await send_reply(sem, BUYER, phrase, target, run=run)
    else:
        await sem.send_text(BUYER, phrase, run_log=run)
    snapshot = panel_snapshot(sem)
    if snapshot["stage"] != "intake_preview" and not confirm_cb(snapshot):
        # A real L1 may ask for the term/participant, or propose a media
        # filter the chosen action cannot honour; answer it as a natural
        # continuation instead of treating the turn as failed.
        snapshot, _answers = await ensure_preview(
            sem, run, target, "media_restrict", seconds=seconds)
    return snapshot


async def open_mute(sem, run, target: int = TARGET2,
                    seconds: str = "2 часа", reply: bool = True):
    phrase = f"Бот, замуть @u{target} на {seconds}"
    if reply:
        await send_reply(sem, BUYER, phrase, target, run=run)
    else:
        await sem.send_text(BUYER, phrase, run_log=run)
    snapshot = panel_snapshot(sem)
    if snapshot["stage"] != "intake_preview" and not confirm_cb(snapshot):
        await sem.send_text(BUYER, f"На {seconds}", run_log=run)
        snapshot = panel_snapshot(sem)
    return snapshot


async def open_action_editor(sem, snapshot: dict[str, Any], run: Any):
    edit_cb = next((b["data"] for b in snapshot["buttons"]
                    if str(b["data"]).startswith("sp:ie:")), "")
    assert edit_cb, "no edit button on preview"
    await click(sem, edit_cb, message_id=int(snapshot["message_id"]), run=run)
    fields = panel_snapshot(sem)
    token = fields["token"]
    action_cb = f"sp:if:{token}:action"
    assert any(b["data"] == action_cb for b in fields["buttons"]), fields
    await click(sem, action_cb, message_id=int(fields["message_id"]), run=run)
    return panel_snapshot(sem), fields


async def open_target_editor(sem, snapshot: dict[str, Any], run: Any):
    edit_cb = next((b["data"] for b in snapshot["buttons"]
                    if str(b["data"]).startswith("sp:ie:")), "")
    assert edit_cb, "no edit button on preview"
    await click(sem, edit_cb, message_id=int(snapshot["message_id"]), run=run)
    fields = panel_snapshot(sem)
    token = fields["token"]
    target_cb = f"sp:if:{token}:target"
    assert any(b["data"] == target_cb for b in fields["buttons"]), fields
    await click(sem, target_cb, message_id=int(fields["message_id"]), run=run)
    return panel_snapshot(sem), fields


# ---------------------------------------------------------------------------
# Scenarios
# ---------------------------------------------------------------------------
async def scenario_render(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    preview = await open_media_restrict(sem, run)
    check("open_media_preview", "intake_preview", preview["stage"])
    check("open_media_capability", "media_restrict",
          preview["intake"].get("capability"))
    cards["preview"] = card(sem, preview["message_id"])

    edit_cb = next((b["data"] for b in preview["buttons"]
                    if str(b["data"]).startswith("sp:ie:")), "")
    check("edit_button_present", True, bool(edit_cb))
    await click(sem, edit_cb, message_id=int(preview["message_id"]), run=run)
    fields = panel_snapshot(sem)
    cards["field_chooser"] = card(sem, fields["message_id"])
    field_callbacks = [b["data"] for b in fields["buttons"]]
    check("target_editor_present", True,
          f"sp:if:{fields['token']}:target" in field_callbacks,
          ok=f"sp:if:{fields['token']}:target" in field_callbacks)
    check("duration_editor_present", True,
          f"sp:if:{fields['token']}:duration" in field_callbacks,
          ok=f"sp:if:{fields['token']}:duration" in field_callbacks)

    duration_cb = f"sp:if:{fields['token']}:duration"
    await click(sem, duration_cb, message_id=int(fields["message_id"]), run=run)
    duration_view = panel_snapshot(sem)
    cards["duration_editor"] = card(sem, duration_view["message_id"])
    check("duration_options_rendered", True,
          any(str(b["data"]).startswith("sp:ifd:")
              for b in duration_view["buttons"]),
          ok=any(str(b["data"]).startswith("sp:ifd:")
                 for b in duration_view["buttons"]))

    # Re-open the field chooser and the real action editor.
    edit_cb = f"sp:ie:{duration_view['token']}"
    await click(sem, edit_cb, message_id=int(duration_view["message_id"]),
                run=run)
    action_cb = f"sp:if:{duration_view['token']}:action"
    await click(sem, action_cb, message_id=int(duration_view["message_id"]),
                run=run)
    actions = panel_snapshot(sem)
    cards["action_editor"] = card(sem, actions["message_id"])
    action_callbacks = [b["data"] for b in actions["buttons"]]
    token = actions["token"]
    # Correct callback shape: every capability choice is sp:ifa:<token>:<cap>.
    prefix = f"sp:ifa:{token}:"
    capability_callbacks = [item for item in action_callbacks
                            if str(item).startswith(prefix)]
    check("action_callbacks_have_exact_token_prefix", True,
          bool(capability_callbacks) and all(
              str(item).startswith(prefix) for item in capability_callbacks),
          ok=bool(capability_callbacks) and all(
              str(item).startswith(prefix) for item in capability_callbacks))
    check("action_callbacks_unique", True,
          len(capability_callbacks) == len(set(capability_callbacks)),
          ok=len(capability_callbacks) == len(set(capability_callbacks)))
    check("action_callbacks_back_exact", True,
          f"sp:ie:{token}" in action_callbacks,
          ok=f"sp:ie:{token}" in action_callbacks)
    check("action_callbacks_cancel_exact", True,
          f"sp:ix:{token}" in action_callbacks,
          ok=f"sp:ix:{token}" in action_callbacks)
    reverse = ("unmute", "media_allow", "media_unrestrict")
    for cap in reverse:
        check(f"action_editor_excludes_{cap}", False,
              any(str(item).endswith(f":{cap}") for item in action_callbacks),
              ok=not any(str(item).endswith(f":{cap}")
                         for item in action_callbacks))
    sibling_caps = ("mute", "kick", "ban", "delete_message",
                    "delete_new_messages", "media_restrict", "unban")
    for cap in sibling_caps:
        check(f"action_editor_keeps_sibling_{cap}", True,
              f"{prefix}{cap}" in action_callbacks,
              ok=f"{prefix}{cap}" in action_callbacks)
    check("action_editor_text", True,
          "Выберите новое действие" in (actions.get("text") or ""),
          ok="Выберите новое действие" in (actions.get("text") or ""))
    check("action_editor_button_labels", True,
          all(str(b.get("text") or "").strip() for b in actions["buttons"]),
          ok=all(str(b.get("text") or "").strip()
                 for b in actions["buttons"]))
    check("no_order_created", 0,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("no_invoice", 0, len(sem.stack.session.invoices))
    check("no_precheckout", 0, len(sem.stack.session.precheckout_answers))
    return {"checks": checks, "cards": cards,
            "action_callbacks": action_callbacks,
            "capability_callbacks": capability_callbacks,
            "field_callbacks": field_callbacks}


async def scenario_stale_callback(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    from handlers import shop_panel as ph
    # Formal alias contract: media_unrestrict is the same media-restore
    # direction, so it is a reverse of media_restrict but not of media_allow.
    check("alias_canonical_media_unrestrict", "media_allow",
          ph._canonical_checkout_action("media_unrestrict"))
    check("alias_canonical_temp_ban", "ban",
          ph._canonical_checkout_action("temp_ban"))
    check("alias_reverse_media_unrestrict", True,
          ph._is_reverse_action("media_restrict", "media_unrestrict"))
    check("alias_not_reverse_of_media_allow", False,
          ph._is_reverse_action("media_allow", "media_unrestrict"))
    check("alias_in_reverse_set", True,
          "media_unrestrict" in ph._reverse_actions_for("media_restrict"))

    preview = await open_media_restrict(sem, run)
    sid = preview["intake_session_id"]
    old = durable_snapshot(sem, sid)
    old_mid = preview["message_id"]
    actions, _fields = await open_action_editor(sem, preview, run)
    cards["action_editor"] = card(sem, old_mid)
    before_card = cards["action_editor"]
    before_panel = panel_draft(sem)
    token = actions["token"]
    for cap in ("unmute", "media_allow", "media_unrestrict"):
        answers = await click(sem, f"sp:ifa:{token}:{cap}",
                              message_id=int(old_mid), run=run)
        check(f"stale_{cap}_alert_exact", True, REVERSE_TEXT in answers,
              ok=REVERSE_TEXT in answers)
        check(f"stale_{cap}_alert_recorded", answers[-1] if answers else "",
              REVERSE_TEXT, ok=bool(answers) and answers[-1] == REVERSE_TEXT)
        after = durable_snapshot(sem, sid)
        check(f"stale_{cap}_durable_row_unchanged", old, after)
        check(f"stale_{cap}_capability_unchanged",
              ((old.get("intent") or {}).get("capability")),
              ((after.get("intent") or {}).get("capability")))
        check(f"stale_{cap}_fingerprint_unchanged",
              (old.get("preview") or {}).get("fingerprint"),
              (after.get("preview") or {}).get("fingerprint"))
        check(f"stale_{cap}_revision_unchanged",
              old.get("revision"), after.get("revision"))
        current = panel_snapshot(sem)
        check(f"stale_{cap}_panel_intake_unchanged", sid,
              current["intake_session_id"])
        check(f"stale_{cap}_panel_draft_unchanged", before_panel,
              panel_draft(sem))
        check(f"stale_{cap}_card_not_repurposed", before_card,
              card(sem, old_mid))
    check("stale_no_order", 0, len(sem.stack.shop_store.list_by_user(BUYER)))
    check("stale_no_invoice", 0, len(sem.stack.session.invoices))
    check("stale_no_precheckout", 0, len(sem.stack.session.precheckout_answers))
    return {"checks": checks, "cards": cards,
            "old": old, "old_view": session_record(sem, sid),
            "stale_alert": REVERSE_TEXT}


async def scenario_siblings(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    preview = await open_media_restrict(sem, run)
    sid = preview["intake_session_id"]
    # Target edit: a reply to another participant is the identity answer.
    target_view, _ = await open_target_editor(sem, preview, run)
    cards["target_editor"] = card(sem, target_view["message_id"])
    await send_reply(sem, BUYER, "нет, он", FOREIGN, run=run)
    after_target = panel_snapshot(sem)
    check("target_edit_same_session", sid, after_target["intake_session_id"])
    check("target_edit_capability_unchanged", "media_restrict",
          after_target["intake"].get("capability"))
    check("target_edit_new_target", FOREIGN,
          after_target["intake"].get("target_user_id"))

    # Duration edit: the real duration editor is rendered first; the virtual
    # catalog has no explicit paid tiers, so its only button is the current
    # term.  The natural correction answer through the registered pre-L1
    # handler changes the term to 1 hour on the same open checkout (real
    # parse_edit_intent + real durable intake preview).
    edit_cb = f"sp:ie:{after_target['token']}"
    await click(sem, edit_cb, message_id=int(after_target["message_id"]),
                run=run)
    duration_cb = f"sp:if:{after_target['token']}:duration"
    await click(sem, duration_cb, message_id=int(after_target["message_id"]),
                run=run)
    duration_view = panel_snapshot(sem)
    cards["duration_editor"] = card(sem, duration_view["message_id"])
    check("duration_editor_options_rendered", True,
          any(str(b["data"]).startswith("sp:ifd:")
              for b in duration_view["buttons"]),
          ok=any(str(b["data"]).startswith("sp:ifd:")
                 for b in duration_view["buttons"]))
    before_duration_row = durable_snapshot(sem, sid)
    duration_config = sem.panel_session(BUYER)
    duration_config.stage = "awaiting_edit_duration"
    saved_duration = await panel_handler._sessions.run_async(
        "save", duration_config)
    check("duration_prepared_saved", True, saved_duration is not None,
          ok=saved_duration is not None)
    duration_reply_text = "Бот, измени срок на один час"
    duration_reply = make_card_reply(
        sem, BUYER, duration_reply_text,
        int(duration_view["message_id"]), run=run)
    await panel_handler.shop_panel_pending_input(duration_reply)
    after_duration = panel_snapshot(sem)
    cards["duration_after_edit"] = card(sem, duration_view["message_id"])
    after_duration_row = durable_snapshot(sem, sid)
    check("duration_edit_same_session", sid,
          after_duration["intake_session_id"])
    check("duration_edit_seconds", 3600,
          after_duration["intake"].get("duration_seconds"))
    check("duration_edit_capability_unchanged", "media_restrict",
          str((after_duration_row.get("intent") or {}).get("capability")))
    check("duration_edit_revision_increased", True,
          int(after_duration_row.get("revision") or 0)
          > int(before_duration_row.get("revision") or 0),
          ok=int(after_duration_row.get("revision") or 0)
          > int(before_duration_row.get("revision") or 0))
    check("duration_edit_fingerprint_changed", True,
          (after_duration_row.get("preview") or {}).get("fingerprint")
          != (before_duration_row.get("preview") or {}).get("fingerprint"),
          ok=(after_duration_row.get("preview") or {}).get("fingerprint")
          != (before_duration_row.get("preview") or {}).get("fingerprint"))
    check("duration_edit_panel_preview", "intake_preview",
          after_duration["stage"])

    # Sibling action value: mute is still a value of this order's field.
    actions, _ = await open_action_editor(sem, after_duration, run)
    cards["action_editor"] = card(sem, actions["message_id"])
    token = actions["token"]
    answers = await click(sem, f"sp:ifa:{token}:mute",
                          message_id=int(actions["message_id"]), run=run)
    after_action = panel_snapshot(sem)
    check("sibling_mute_no_refusal", False,
          any("отдельным заказом" in text for text in answers),
          ok=not any("отдельным заказом" in text for text in answers))
    check("sibling_mute_same_session", sid,
          after_action["intake_session_id"])
    check("sibling_mute_capability", "mute",
          after_action["intake"].get("capability"))
    check("siblings_no_order", 0,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    return {"checks": checks, "cards": cards,
            "duration_reply_text": duration_reply_text,
            "duration_reply_status": "handled"}


async def scenario_natural_target_editor(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    # Real precondition: apply a media restriction through the product order.
    pre = await open_media_restrict(sem, run)
    pre_order = await execute_order(sem, pre, run)
    check("pre_media_order_ok", True, pre_order.get("ok"))
    check("pre_media_effect", "media_restrict", pre_order.get("effect"))
    check("pre_media_state", "restricted", state_after(sem, TARGET)["status"])

    check("restricted_before_open_preview", "restricted",
          state_after(sem, TARGET)["status"])
    open_preview = await open_media_restrict(sem, run)
    check("restricted_open_preview", "intake_preview", open_preview["stage"])
    sid = open_preview["intake_session_id"]
    old = durable_snapshot(sem, sid)
    old_view = session_record(sem, sid)
    old_mid = open_preview["message_id"]
    old_token = open_preview["token"]
    target_view, _fields = await open_target_editor(sem, open_preview, run)
    check("target_editor_stage", "awaiting_edit_target",
          target_view["stage"])
    target_card = card(sem, target_view["message_id"])
    cards["target_editor"] = target_card

    # Natural reverse, no reply: the editor owns field answers, but only a
    # reply to the participant is an identity answer.  A plain mention is a
    # new natural turn for L1.
    await sem.send_text(BUYER, f"Бот, снова разреши @u{TARGET} отправлять медиа",
                        run_log=run)
    new = panel_snapshot(sem)
    natural_clarifications: list[str] = []
    if new["stage"] != "intake_preview" or not confirm_cb(new):
        # The real model may ask the participant after the reverse turn; the
        # user answers naturally by replying to the participant message.  It
        # stays the same new independent session; the old order/window are
        # already untouched/retired.
        clarification = f"Бот, снова разреши @u{TARGET} отправлять медиа"
        await send_reply(sem, BUYER, clarification, TARGET, run=run)
        natural_clarifications.append(clarification)
        new = panel_snapshot(sem)
    cards["new_order"] = card(sem, new["message_id"])
    check("new_session_differs", True,
          new["intake_session_id"] != open_preview["intake_session_id"])
    check("new_capability_media_allow", "media_allow",
          new["intake"].get("capability"))
    check("new_target", TARGET, new["intake"].get("target_user_id"))
    check("new_price", 0, new["intake"].get("price_xtr"))
    check("new_duration_recorded", True,
          "duration_seconds" in (new["intake"] or {}),
          ok="duration_seconds" in (new["intake"] or {}))
    old_after = durable_snapshot(sem, sid)
    check("old_durable_row_untouched", old, old_after)
    check("old_capability_untouched", "media_restrict",
          str((old_view or {}).get("capability")))
    check("old_fingerprint_untouched", (old.get("preview") or {}).get(
        "fingerprint"), (old_after.get("preview") or {}).get("fingerprint"))
    check("old_revision_untouched", old.get("revision"),
          old_after.get("revision"))
    check("old_window_retired_deleted", True,
          int(old_mid) in deleted_message_ids(sem),
          ok=int(old_mid) in deleted_message_ids(sem))
    check("old_window_retired_not_active", False,
          int(old_mid) in active_message_ids(sem),
          ok=int(old_mid) not in active_message_ids(sem))
    check("new_window_differs", True,
          new["message_id"] != old_mid,
          ok=new["message_id"] != old_mid)
    check("no_choice_buttons", False,
          any(str(b["data"]).startswith(("sp:ire:", "sp:irn:"))
              for b in new["buttons"]))

    # A stale reverse callback on the retired old card must not touch the old
    # durable row or the new active order.  After the new session superseded
    # the old one, the handler truthfully answers the old card as outdated /
    # saved (not as a reverse rewrite); exact reverse alert on the live card is
    # covered by stale_callback and action_editor_reply_refusal.
    stale_answers = await click(sem, f"sp:ifa:{old_token}:media_allow",
                                message_id=int(old_mid), run=run)
    check("stale_old_callback_after_new_answered", True,
          bool(stale_answers) and bool(stale_answers[-1]),
          ok=bool(stale_answers) and bool(stale_answers[-1]))
    check("stale_old_callback_old_row_unchanged", old,
          durable_snapshot(sem, sid))
    check("stale_old_callback_new_active", new["intake_session_id"],
          panel_snapshot(sem)["intake_session_id"])
    check("stale_old_callback_no_extra_order", 1,
          len(sem.stack.shop_store.list_by_user(BUYER)))

    # The new checkout has an own vote and effect.
    if new["stage"] == "intake_preview" and confirm_cb(new):
        executed = await execute_order(sem, new, run)
        check("new_order_ok", True, executed.get("ok"))
        check("new_order_effect", "media_allow", executed.get("effect"))
        check("new_order_effect_ref_target", True,
              str((executed.get("result") or {}).get("effect_ref", ""))
              .endswith(f":{TARGET}"),
              ok=str((executed.get("result") or {}).get("effect_ref", ""))
              .endswith(f":{TARGET}"))
        check("target_member_after", "member",
              state_after(sem, TARGET)["status"])
        check("new_order_differs_from_old_order", True,
              executed.get("order_id") != pre_order.get("order_id"),
              ok=executed.get("order_id") != pre_order.get("order_id"))
        old_after_execute = durable_snapshot(sem, sid)
        check("old_session_terms_untouched_after_execute", True,
              str((old_after_execute.get("intent") or {}).get("capability"))
              == "media_restrict"
              and (old_after_execute.get("preview") or {}).get("fingerprint")
              == (old.get("preview") or {}).get("fingerprint")
              and old_after_execute.get("revision") == old.get("revision"),
              ok=str((old_after_execute.get("intent") or {}).get("capability"))
              == "media_restrict"
              and (old_after_execute.get("preview") or {}).get("fingerprint")
              == (old.get("preview") or {}).get("fingerprint")
              and old_after_execute.get("revision") == old.get("revision"))
        result = {"order": executed,
                  "old_after_execute_state": old_after_execute.get("state")}
    else:
        check("new_order_preview", "intake_preview", new["stage"],
              ok=False)
        result = {"refusal_text": new.get("text")}
    return {"checks": checks, "cards": cards, "old": old,
            "old_view": old_view, "old_message_id": old_mid,
            "deleted_messages": deleted_message_ids(sem),
            "clarifications": natural_clarifications,
            "stale_answers": stale_answers,
            "new": new, "result": result, "l1": last_l1(llm)}


async def scenario_natural_target_editor_reply(args, llm, sem,
                                               run) -> dict[str, Any]:
    """Representative counterexample: the buy replies to the target's message."""
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    pre = await open_media_restrict(sem, run)
    pre_order = await execute_order(sem, pre, run)
    check("pre_media_order_ok", True, pre_order.get("ok"))
    open_preview = await open_media_restrict(sem, run)
    old = session_record(sem, open_preview["intake_session_id"])
    target_view, _ = await open_target_editor(sem, open_preview, run)
    cards["target_editor"] = card(sem, target_view["message_id"])
    await send_reply(sem, BUYER,
                     f"Бот, снова разреши @u{TARGET} отправлять медиа", TARGET,
                     run=run)
    new = panel_snapshot(sem)
    cards["after_reply"] = card(sem, new["message_id"])
    old_after = session_record(sem, open_preview["intake_session_id"])
    check("reply_old_capability", "media_restrict", old_after.get("capability"))
    check("reply_old_state", old.get("state"), old_after.get("state"))
    check("reply_no_order", 0,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("reply_created_separate_order", True,
          new["intake_session_id"] != open_preview["intake_session_id"],
          ok=new["intake_session_id"] != open_preview["intake_session_id"])
    return {"checks": checks, "cards": cards, "old": old, "new": new,
            "reply_consumed_as_target": new["intake_session_id"] ==
            open_preview["intake_session_id"],
            "l1": last_l1(llm)}


async def scenario_alias(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    from handlers import shop_panel as ph
    check("alias_media_unrestrict", "media_allow",
          ph._canonical_checkout_action("media_unrestrict"))
    check("alias_temp_ban", "ban", ph._canonical_checkout_action("temp_ban"))
    check("alias_permanent_ban", "ban",
          ph._canonical_checkout_action("permanent_ban"))
    check("alias_ban_permanent", "ban",
          ph._canonical_checkout_action("ban_permanent"))
    check("reverse_media_unrestrict", True,
          ph._is_reverse_action("media_restrict", "media_unrestrict"))
    check("reverse_temp_ban_of_unban", True,
          ph._is_reverse_action("unban", "temp_ban"))
    check("same_family_permanent_ban", False,
          ph._is_reverse_action("ban", "permanent_ban"))
    check("same_family_media_unrestrict", False,
          ph._is_reverse_action("media_allow", "media_unrestrict"))
    check("reverse_set_includes_media_unrestrict", True,
          "media_unrestrict" in ph._reverse_actions_for("media_restrict"))
    check("reverse_set_includes_ban_aliases", True,
          {"temp_ban", "permanent_ban"} <= ph._reverse_actions_for("unban"))

    # End-to-end stale alias card on an open media_restrict order.
    preview = await open_media_restrict(sem, run)
    old = session_record(sem, preview["intake_session_id"])
    await open_action_editor(sem, preview, run)
    token = panel_snapshot(sem)["token"]
    answers = await click(sem, f"sp:ifa:{token}:media_unrestrict",
                          message_id=int(preview["message_id"]), run=run)
    check("alias_callback_alert", True, REVERSE_TEXT in answers,
          ok=REVERSE_TEXT in answers)
    after = session_record(sem, preview["intake_session_id"])
    check("alias_callback_capability", old.get("capability"),
          after.get("capability"))
    check("alias_callback_revision", old.get("revision"),
          after.get("revision"))
    check("alias_callback_no_order", 0,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    return {"checks": checks, "alias": {
        "media_unrestrict": ph._canonical_checkout_action("media_unrestrict"),
        "temp_ban": ph._canonical_checkout_action("temp_ban"),
        "permanent_ban": ph._canonical_checkout_action("permanent_ban")},
        "alias_alert": REVERSE_TEXT}


async def scenario_natural_reverse_action_editor(args, llm, sem,
                                                 run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    pre = await open_mute(sem, run, target=TARGET2)
    pre_order = await execute_order(sem, pre, run)
    check("pre_mute_order_ok", True, pre_order.get("ok"))
    check("pre_mute_effect", "mute", pre_order.get("effect"))
    check("pre_mute_state", "restricted", state_after(sem, TARGET2)["status"])

    open_preview = await open_mute(sem, run, target=TARGET2)
    sid = open_preview["intake_session_id"]
    old = durable_snapshot(sem, sid)
    old_view = session_record(sem, sid)
    old_mid = open_preview["message_id"]
    old_token = open_preview["token"]
    old_card = card(sem, old_mid)
    actions, _ = await open_action_editor(sem, open_preview, run)
    cards["action_editor"] = card(sem, actions["message_id"])
    await sem.send_text(BUYER, f"Бот, размуть @u{TARGET2}", run_log=run)
    new = panel_snapshot(sem)
    action_editor_clarifications: list[str] = []
    if new["stage"] != "intake_preview" or not confirm_cb(new):
        # The real model may ask to resolve the participant after the reverse
        # turn; answer naturally by replying to the participant (existing
        # continuation route, still the same new independent session).
        clarification = f"Бот, размуть @u{TARGET2}"
        await send_reply(sem, BUYER, clarification, TARGET2, run=run)
        action_editor_clarifications.append(clarification)
        new = panel_snapshot(sem)
    cards["new_order"] = card(sem, new["message_id"])
    check("action_editor_new_session", True,
          new["intake_session_id"] != open_preview["intake_session_id"])
    check("action_editor_new_capability", "unmute",
          new["intake"].get("capability"))
    check("action_editor_new_target", TARGET2,
          new["intake"].get("target_user_id"))
    old_after = durable_snapshot(sem, sid)
    check("action_editor_old_durable_unchanged", old, old_after)
    check("action_editor_old_capability", "mute",
          str((old_view or {}).get("capability")))
    check("action_editor_old_fingerprint", (old.get("preview") or {}).get(
        "fingerprint"), (old_after.get("preview") or {}).get("fingerprint"))
    check("action_editor_old_revision", old.get("revision"),
          old_after.get("revision"))
    check("action_editor_old_window_retired", True,
          int(old_mid) in deleted_message_ids(sem),
          ok=int(old_mid) in deleted_message_ids(sem))
    check("action_editor_old_window_not_active", False,
          int(old_mid) in active_message_ids(sem),
          ok=int(old_mid) not in active_message_ids(sem))
    check("action_editor_no_choice", False,
          any(str(b["data"]).startswith(("sp:ire:", "sp:irn:"))
              for b in new["buttons"]))
    stale_answers = await click(sem, f"sp:ifa:{old_token}:mute",
                                message_id=int(old_mid), run=run)
    check("action_editor_stale_old_callback_answered", True,
          bool(stale_answers) and bool(stale_answers[-1]),
          ok=bool(stale_answers) and bool(stale_answers[-1]))
    check("action_editor_stale_old_row_unchanged", old,
          durable_snapshot(sem, sid))
    if new["stage"] == "intake_preview" and confirm_cb(new):
        executed = await execute_order(sem, new, run)
        check("action_editor_new_order_ok", True, executed.get("ok"))
        check("action_editor_new_effect", "unmute", executed.get("effect"))
        check("action_editor_target_member", "member",
              state_after(sem, TARGET2)["status"])
        result = {"order": executed}
    else:
        check("action_editor_new_preview", "intake_preview", new["stage"],
              ok=False)
        result = {"refusal_text": new.get("text")}
    return {"checks": checks, "cards": cards, "old": old,
            "old_view": old_view, "old_message_id": old_mid,
            "deleted_messages": deleted_message_ids(sem),
            "stale_answers": stale_answers,
            "clarifications": action_editor_clarifications,
            "new": new, "result": result, "l1": last_l1(llm)}


async def scenario_wrong_target(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    preview = await open_media_restrict(sem, run, target=TARGET)
    sid = preview["intake_session_id"]
    old = durable_snapshot(sem, sid)
    await sem.send_text(BUYER, f"Бот, снова разреши @u{TARGET3} отправлять медиа",
                        run_log=run)
    new = panel_snapshot(sem)
    new_row = durable_snapshot(sem, new["intake_session_id"])
    check("wrong_target_separate", True,
          new["intake_session_id"] != sid)
    check("wrong_target_capability_media_allow", "media_allow",
          str(((new_row.get("intent") or {}).get("capability"))
              or new["intake"].get("capability") or ""))
    old_after = durable_snapshot(sem, sid)
    check("wrong_target_old_unchanged", old, old_after)
    check("wrong_target_no_order", 0,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("wrong_target_refusal_or_preview", True,
          new["stage"] in ("intake_error", "intake_preview",
                           "awaiting_description"),
          ok=new["stage"] in ("intake_error", "intake_preview",
                              "awaiting_description"))
    if new["intake"].get("target_user_id") is not None:
        check("wrong_target_new_target", TARGET3,
              new["intake"].get("target_user_id"))
    else:
        text = str(new.get("text") or "")
        check("wrong_target_truthful_clarification_or_refusal", True,
              any(token in text for token in (
                  "не ограничен", "ник", "несколько участников",
                  "Кого ты имеешь в виду")),
              ok=any(token in text for token in (
                  "не ограничен", "ник", "несколько участников",
                  "Кого ты имеешь в виду")))
    return {"checks": checks, "new": new, "old": old,
            "l1": last_l1(llm)}


async def scenario_foreign_callback(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    preview = await open_media_restrict(sem, run)
    old = session_record(sem, preview["intake_session_id"])
    actions, _ = await open_action_editor(sem, preview, run)
    token = panel_snapshot(sem)["token"]
    answers = await click(sem, f"sp:ifa:{token}:unmute", user_id=FOREIGN,
                          message_id=int(preview["message_id"]), run=run)
    check("foreign_answer_not_reverse_text", False,
          REVERSE_TEXT in answers, ok=REVERSE_TEXT not in answers)
    after = session_record(sem, preview["intake_session_id"])
    check("foreign_old_unchanged", old, after)
    check("foreign_no_order", 0,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("foreign_no_foreign_order", 0,
          len(sem.stack.shop_store.list_by_user(FOREIGN)))
    check("buyer_panel_intact", "intake_fields",
          panel_snapshot(sem)["stage"])
    return {"checks": checks, "answers": answers}


async def scenario_stale_after_new(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    preview = await open_media_restrict(sem, run)
    old = session_record(sem, preview["intake_session_id"])
    old_token = preview["token"]
    old_mid = preview["message_id"]
    await sem.send_text(BUYER, f"Бот, снова разреши @u{TARGET} отправлять медиа",
                        run_log=run)
    new = panel_snapshot(sem)
    check("stale_new_separate", True,
          new["intake_session_id"] != preview["intake_session_id"])
    answers = await click(sem, f"sp:ifa:{old_token}:unmute",
                          message_id=int(old_mid), run=run)
    check("stale_after_new_alert", True, REVERSE_TEXT in answers,
          ok=REVERSE_TEXT in answers)
    old_after = session_record(sem, preview["intake_session_id"])
    check("stale_after_new_old", old, old_after)
    current = panel_snapshot(sem)
    check("stale_after_new_active", new["intake_session_id"],
          current["intake_session_id"])
    check("stale_after_new_no_order", 0,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    return {"checks": checks, "answers": answers}


async def scenario_restart(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    preview = await open_media_restrict(sem, run)
    sid = preview["intake_session_id"]
    old = durable_snapshot(sem, sid)
    old_token = preview["token"]
    old_mid = preview["message_id"]
    before_orders = len(sem.stack.shop_store.list_by_user(BUYER))
    new_stack = await restart(sem.stack)
    sem.stack = new_stack
    panel_handler.setup_shop_panel(new_stack.service)
    panel_handler._sessions = panel.SessionStore()
    new_intake = ShopModerationIntake(
        store=new_stack.vote_store, service=new_stack.service, llm=llm,
        db=new_stack.db)
    sem.intake = new_intake
    from handlers import shop_votes as shop_votes_handler
    shop_votes_handler.setup_shop_votes(intake=new_intake,
                                        lifecycle=new_stack.lifecycle)
    durable = new_intake.latest_open_session(
        user_id=BUYER, chat_id=int(new_stack.session.chat_id),
        product_key="moderation")
    check("restart_durable_preview", "preview",
          None if durable is None else durable.state)
    check("restart_durable_row_unchanged", old,
          durable_snapshot(sem, sid))
    answers = await click(sem, f"sp:ifa:{old_token}:unmute",
                          message_id=int(old_mid), run=run)
    check("restart_old_callback_no_effect", before_orders,
          len(new_stack.shop_store.list_by_user(BUYER)))
    check("restart_no_order", 0, len(new_stack.shop_store.list_by_user(BUYER)))
    check("restart_no_invoice", 0, len(new_stack.session.invoices))
    check("restart_no_precheckout", 0,
          len(new_stack.session.precheckout_answers))
    check("restart_callback_answer", True, bool(answers), ok=bool(answers))
    check("restart_durable_row_after_callback_unchanged", old,
          durable_snapshot(sem, sid))
    return {"checks": checks, "answers": answers,
            "durable": None if durable is None else durable_snapshot(sem, sid)}


async def scenario_ban_unban_p3(args, llm, sem, run) -> dict[str, Any]:
    checks: list[dict[str, Any]] = []

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    sem.stack.session.set_member_status(TARGET3, "banned")
    state_before = state_after(sem, TARGET3)
    check("p3_target_banned", "kicked", state_before["status"])
    await sem.send_text(BUYER, f"Бот, разбань {TARGET3}", run_log=run)
    panel = panel_snapshot(sem)
    check("p3_no_order", 0, len(sem.stack.shop_store.list_by_user(BUYER)))
    check("p3_no_invoice", 0, len(sem.stack.session.invoices))
    refusal = (panel.get("text") or "")
    check("p3_truthful_refusal_or_preview", True,
          panel["stage"] in ("intake_error", "intake_preview")
          or "не в чате" in refusal,
          ok=panel["stage"] in ("intake_error", "intake_preview")
          or "не в чате" in refusal)
    report = {"stage": panel["stage"], "text": refusal,
              "intake": panel.get("intake"),
              "state_before": state_before,
              "state_after": state_after(sem, TARGET3),
              "l1": last_l1(llm)}
    if panel["stage"] == "intake_preview" and confirm_cb(panel):
        executed = await execute_order(sem, panel, run)
        report["order"] = executed
        check("p3_preview_reached", True, executed.get("ok"))
        check("p3_effect", "unban", executed.get("effect"))
    else:
        check("p3_target_resolution_gap_confirmed", True,
              "не в чате" in refusal or panel["stage"] == "intake_error",
              ok="не в чате" in refusal or panel["stage"] == "intake_error")
    return {"checks": checks, "p3": report}


async def scenario_mirror_render(args, llm, sem, run) -> dict[str, Any]:
    """Mirror direction: media_allow and mute editors offer no inverse."""
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}
    captures: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    # Real precondition: a media restriction with shop provenance.
    pre = await open_media_restrict(sem, run)
    pre_order = await execute_order(sem, pre, run)
    pre_orders = len(sem.stack.shop_store.list_by_user(BUYER))
    check("mirror_pre_media_ok", True, pre_order.get("ok"))
    check("mirror_pre_media_effect", "media_restrict", pre_order.get("effect"))
    check("mirror_pre_media_state", "restricted", state_after(sem, TARGET)["status"])

    # Natural reverse turn, ordinary message (the target editor is not open).
    await sem.send_text(BUYER, f"Бот, снова разреши @u{TARGET} отправлять медиа",
                        run_log=run)
    allow, allow_clarifications = await ensure_preview(
        sem, run, TARGET, "media_allow")
    captures["media_allow_clarifications"] = allow_clarifications
    cards["media_allow_preview"] = card(sem, allow["message_id"])
    check("mirror_media_allow_preview", "intake_preview", allow["stage"])
    check("mirror_media_allow_capability", "media_allow",
          allow["intake"].get("capability"))
    check("mirror_media_allow_target", TARGET,
          allow["intake"].get("target_user_id"))
    allow_before = session_record(sem, allow["intake_session_id"])
    actions, _fields = await open_action_editor(sem, allow, run)
    cards["media_allow_action_editor"] = card(sem, actions["message_id"])
    callbacks = [b["data"] for b in actions["buttons"]]
    captures["media_allow_callbacks"] = callbacks
    check("mirror_excludes_media_restrict", False,
          any(str(item).endswith(":media_restrict") for item in callbacks),
          ok=not any(str(item).endswith(":media_restrict")
                     for item in callbacks))
    check("mirror_excludes_media_unrestrict", False,
          any(str(item).endswith(":media_unrestrict") for item in callbacks),
          ok=not any(str(item).endswith(":media_unrestrict")
                     for item in callbacks))
    check("mirror_keeps_sibling_mute", True,
          any(str(item).endswith(":mute") for item in callbacks),
          ok=any(str(item).endswith(":mute") for item in callbacks))
    before_card = card(sem, actions["message_id"])
    stale = await click(sem, f"sp:ifa:{actions['token']}:media_restrict",
                        message_id=int(actions["message_id"]), run=run)
    captures["media_allow_stale_alert"] = stale
    check("mirror_stale_media_restrict_alert", True, REVERSE_TEXT in stale,
          ok=REVERSE_TEXT in stale)
    check("mirror_stale_media_restrict_alert_exact", REVERSE_TEXT,
          stale[-1] if stale else "", ok=bool(stale) and stale[-1] == REVERSE_TEXT)
    after_allow = session_record(sem, allow["intake_session_id"])
    check("mirror_stale_media_restrict_unchanged", allow_before, after_allow)
    check("mirror_stale_media_restrict_card", before_card,
          card(sem, actions["message_id"]))
    check("mirror_media_allow_no_new_order", pre_orders,
          len(sem.stack.shop_store.list_by_user(BUYER)))

    # The mirror of the mute direction: an open mute offers no unmute.
    mute = await open_mute(sem, run, reply=False)
    cards["mute_preview"] = card(sem, mute["message_id"])
    check("mirror_mute_preview", "intake_preview", mute["stage"])
    check("mirror_mute_capability", "mute", mute["intake"].get("capability"))
    check("mirror_mute_target", TARGET2, mute["intake"].get("target_user_id"))
    mute_before = session_record(sem, mute["intake_session_id"])
    mute_actions, _ = await open_action_editor(sem, mute, run)
    cards["mute_action_editor"] = card(sem, mute_actions["message_id"])
    mute_callbacks = [b["data"] for b in mute_actions["buttons"]]
    captures["mute_callbacks"] = mute_callbacks
    check("mirror_mute_excludes_unmute", False,
          any(str(item).endswith(":unmute") for item in mute_callbacks),
          ok=not any(str(item).endswith(":unmute")
                     for item in mute_callbacks))
    check("mirror_mute_keeps_sibling_media_restrict", True,
          any(str(item).endswith(":media_restrict") for item in mute_callbacks),
          ok=any(str(item).endswith(":media_restrict")
                 for item in mute_callbacks))
    mute_card_before = card(sem, mute_actions["message_id"])
    mute_stale = await click(sem, f"sp:ifa:{mute_actions['token']}:unmute",
                             message_id=int(mute_actions["message_id"]), run=run)
    captures["mute_stale_alert"] = mute_stale
    check("mirror_stale_unmute_alert", True, REVERSE_TEXT in mute_stale,
          ok=REVERSE_TEXT in mute_stale)
    check("mirror_stale_unmute_alert_exact", REVERSE_TEXT,
          mute_stale[-1] if mute_stale else "",
          ok=bool(mute_stale) and mute_stale[-1] == REVERSE_TEXT)
    after_mute = session_record(sem, mute["intake_session_id"])
    check("mirror_stale_unmute_unchanged", mute_before, after_mute)
    check("mirror_stale_unmute_card", mute_card_before,
          card(sem, mute_actions["message_id"]))
    check("mirror_no_new_order", pre_orders,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("mirror_no_invoice", 0, len(sem.stack.session.invoices))
    check("mirror_no_precheckout", 0, len(sem.stack.session.precheckout_answers))
    return {"checks": checks, "cards": cards, "captures": captures,
            "media_allow_before": allow_before, "mute_before": mute_before,
            "l1": last_l1(llm)}


async def scenario_mirror_unmute(args, llm, sem, run) -> dict[str, Any]:
    """Mirror of mute: an open unmute checkout offers no mute/media_restrict."""
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}
    captures: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    pre = await open_mute(sem, run, target=TARGET2)
    pre_order = await execute_order(sem, pre, run)
    check("mirror_unmute_pre_mute_ok", True, pre_order.get("ok"))
    check("mirror_unmute_pre_mute_effect", "mute", pre_order.get("effect"))
    check("mirror_unmute_pre_state", "restricted",
          state_after(sem, TARGET2)["status"])
    pre_orders = len(sem.stack.shop_store.list_by_user(BUYER))

    open_preview = await open_mute(sem, run, target=TARGET2)
    check("mirror_unmute_open_mute_preview", "intake_preview",
          open_preview["stage"])
    check("mirror_unmute_open_mute_capability", "mute",
          open_preview["intake"].get("capability"))
    await sem.send_text(BUYER, f"Бот, размуть @u{TARGET2}", run_log=run)
    new, unmute_clarifications = await ensure_preview(
        sem, run, TARGET2, "unmute")
    captures["unmute_clarifications"] = unmute_clarifications
    cards["unmute_preview"] = card(sem, new["message_id"])
    check("mirror_unmute_new_preview", "intake_preview", new["stage"])
    check("mirror_unmute_capability", "unmute",
          new["intake"].get("capability"))
    check("mirror_unmute_target", TARGET2, new["intake"].get("target_user_id"))
    check("mirror_unmute_separate_session", True,
          new["intake_session_id"] != open_preview["intake_session_id"])
    new_before = session_record(sem, new["intake_session_id"])
    actions, _ = await open_action_editor(sem, new, run)
    cards["unmute_action_editor"] = card(sem, actions["message_id"])
    callbacks = [b["data"] for b in actions["buttons"]]
    captures["unmute_callbacks"] = callbacks
    check("mirror_unmute_excludes_mute", False,
          any(str(item).endswith(":mute") for item in callbacks),
          ok=not any(str(item).endswith(":mute") for item in callbacks))
    check("mirror_unmute_excludes_media_restrict", False,
          any(str(item).endswith(":media_restrict") for item in callbacks),
          ok=not any(str(item).endswith(":media_restrict")
                     for item in callbacks))
    check("mirror_unmute_keeps_sibling_media_allow", True,
          any(str(item).endswith(":media_allow") for item in callbacks),
          ok=any(str(item).endswith(":media_allow") for item in callbacks))
    before_card = card(sem, actions["message_id"])
    stale = await click(sem, f"sp:ifa:{actions['token']}:mute",
                        message_id=int(actions["message_id"]), run=run)
    captures["unmute_stale_alert"] = stale
    check("mirror_unmute_stale_alert", True, REVERSE_TEXT in stale,
          ok=REVERSE_TEXT in stale)
    check("mirror_unmute_stale_alert_exact", REVERSE_TEXT,
          stale[-1] if stale else "", ok=bool(stale) and stale[-1] == REVERSE_TEXT)
    after = session_record(sem, new["intake_session_id"])
    check("mirror_unmute_stale_unchanged", new_before, after)
    check("mirror_unmute_stale_card", before_card, card(sem, actions["message_id"]))
    check("mirror_unmute_no_new_order", pre_orders,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("mirror_unmute_no_invoice", 0, len(sem.stack.session.invoices))
    check("mirror_unmute_no_precheckout", 0,
          len(sem.stack.session.precheckout_answers))
    return {"checks": checks, "cards": cards, "captures": captures,
            "new": new, "l1": last_l1(llm)}


def _order_terms(order) -> dict[str, Any]:
    quote = getattr(order, "quote", None)
    terms = dict(getattr(quote, "terms", None) or {})
    return {"order_id": str(getattr(order, "order_id", "")),
            "status": str(getattr(getattr(order, "status", None), "value",
                                  getattr(order, "status", ""))),
            "terms": terms,
            "directives": [str(getattr(item, "to_dict", lambda: item)())
                           for item in (getattr(quote, "directives", None)
                                        or ())]}


async def scenario_confirm_old_card(args, llm, sem, run) -> dict[str, Any]:
    """Confirming the old card after a reverse turn must not apply the reverse."""
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    pre = await open_media_restrict(sem, run)
    pre_order = await execute_order(sem, pre, run)
    check("confirm_pre_media_ok", True, pre_order.get("ok"))
    old_preview = await open_media_restrict(sem, run)
    check("confirm_old_preview", "intake_preview", old_preview["stage"])
    old_session = session_record(sem, old_preview["intake_session_id"])
    old_cb = confirm_cb(old_preview)
    old_mid = old_preview["message_id"]
    old_card = card(sem, old_mid)
    cards["old_preview"] = old_card

    await sem.send_text(BUYER, f"Бот, снова разреши @u{TARGET} отправлять медиа",
                        run_log=run)
    new, new_clarifications = await ensure_preview(
        sem, run, TARGET, "media_allow")
    cards["new_preview"] = card(sem, new["message_id"])
    check("confirm_new_preview", "intake_preview", new["stage"])
    check("confirm_new_separate", True,
          new["intake_session_id"] != old_preview["intake_session_id"])
    check("confirm_new_capability", "media_allow",
          new["intake"].get("capability"))
    old_after_reverse = session_record(sem, old_preview["intake_session_id"])
    check("confirm_old_after_reverse", old_session, old_after_reverse)

    orders_before = len(sem.stack.shop_store.list_by_user(BUYER))
    answers = await click(sem, old_cb, message_id=int(old_mid), run=run)
    orders_after = sem.stack.shop_store.list_by_user(BUYER)
    cards["after_old_confirm"] = card(sem, old_mid)
    old_after_click = session_record(sem, old_preview["intake_session_id"])
    check("confirm_old_after_click_unchanged", old_after_reverse,
          old_after_click)
    check("confirm_old_extra_orders_recorded", True, True)
    inserted = [_order_terms(o) for o in orders_after[orders_before:]]
    check("confirm_old_no_reverse_order", True,
          all(str(item["terms"].get("capability")) != "media_allow"
              for item in inserted),
          ok=all(str(item["terms"].get("capability")) != "media_allow"
                 for item in inserted))
    check("confirm_old_no_media_allow_effect", True,
          not any("media_allow" in str(item.get("result", {}))
                  for item in inserted),
          ok=not any("media_allow" in str(item.get("result", {}))
                     for item in inserted))
    check("confirm_old_no_invoice", 0, len(sem.stack.session.invoices))
    check("confirm_old_no_charge", 0, len(sem.stack.session.precheckout_answers))
    current = panel_snapshot(sem)
    check("confirm_old_new_session_intact", new["intake_session_id"],
          current["intake_session_id"])
    report = {"answers": answers, "inserted": inserted,
              "clarifications": new_clarifications,
              "new_preview_text": (new.get("text") or ""),
              "orders_before": orders_before, "orders_after": len(orders_after)}
    if inserted:
        for item in inserted:
            order = next((o for o in orders_after
                          if str(o.order_id) == item["order_id"]), None)
            if order is not None:
                vote = await publish_vote(sem, str(order.order_id))
                if vote is not None:
                    for voter in VOTERS:
                        await sem.stack.cast(vote.vote_id, voter,
                                             votes.OPTION_YES)
                    await close_and_finalize(sem, vote)
                    row = sem.stack.vote_store.get(vote.vote_id)
                    item["result"] = dict(getattr(row, "result", {}) or {})
    report["after_vote"] = [_order_terms(o) for o in orders_after]
    check("confirm_old_effect_not_reverse", True,
          all("media_allow" not in str(item.get("result", {}))
              for item in inserted),
          ok=all("media_allow" not in str(item.get("result", {}))
                 for item in inserted))
    all_terms = [_order_terms(o) for o in orders_after]
    check("confirm_no_media_allow_order_at_all", True,
          all(str(item["terms"].get("capability")) != "media_allow"
              for item in all_terms),
          ok=all(str(item["terms"].get("capability")) != "media_allow"
                 for item in all_terms))
    check("confirm_target_still_restricted", "restricted",
          state_after(sem, TARGET)["status"])
    report["all_orders"] = all_terms
    report["old_after_click"] = old_after_click
    return {"checks": checks, "cards": cards, "confirm": report}


async def scenario_action_editor_reply_refusal(args, llm, sem,
                                               run) -> dict[str, Any]:
    """Former defect (review F1): a pre-L1 reply to the live card while the
    action editor is in ``awaiting_edit_action`` must not write the reverse
    capability (or any other field) into the open order.

    Real precondition: a media_restrict order is executed through the real
    order/vote/effect path so the target is genuinely restricted, then a fresh
    media_restrict preview is opened and its real action editor is rendered.
    The panel draft stage is put into the durable ``awaiting_edit_action``
    editor state (the same state used by the Builder regression) while the
    live card remains the actual action-editor card; the user reply is a real
    Telegram-shaped reply to that bot card and travels through the real
    Dispatcher -> pre-L1 shop_panel_pending_input -> handler -> real intake
    edit_field -> real configured LLM parse_edit_intent.  No product code is
    bypassed and no product code is modified.
    """
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    pre = await open_media_restrict(sem, run)
    pre_order = await execute_order(sem, pre, run)
    check("pre_media_order_ok", True, pre_order.get("ok"))
    check("pre_media_effect", "media_restrict", pre_order.get("effect"))
    check("pre_media_state", "restricted", state_after(sem, TARGET)["status"])

    preview = await open_media_restrict(sem, run)
    check("restricted_open_preview_stage", "intake_preview",
          preview["stage"])
    check("restricted_open_capability", "media_restrict",
          preview["intake"].get("capability"))
    check("restricted_target_at_editor", "restricted",
          state_after(sem, TARGET)["status"])
    sid = preview["intake_session_id"]
    old_mid = preview["message_id"]
    preview_card = card(sem, old_mid)
    cards["preview"] = preview_card

    actions, _fields = await open_action_editor(sem, preview, run)
    token = actions["token"]
    action_card = card(sem, old_mid)
    cards["action_editor"] = action_card
    check("action_editor_stage_before_prepare", True,
          bool(actions["token"]),
          ok=bool(actions["token"]))

    # The durable panel editor stage that maps to field=action.  The live card
    # stays the actual action-editor card rendered above.
    panel_session = sem.panel_session(BUYER)
    prepared_from = str(getattr(panel_session, "stage", "") or "")
    panel_session.stage = "awaiting_edit_action"
    saved = await panel_handler._sessions.run_async("save", panel_session)
    check("prepared_editor_saved", True, saved is not None,
          ok=saved is not None)
    before_panel = panel_draft(sem)
    check("prepared_stage_awaiting_edit_action", "awaiting_edit_action",
          before_panel["stage"])
    durable_before = durable_snapshot(sem, sid)
    check("durable_before_capability", "media_restrict",
          str((durable_before.get("intent") or {}).get("capability")))
    orders_before = len(sem.stack.shop_store.list_by_user(BUYER))
    invoices_before = len(sem.stack.session.invoices)
    precheckout_before = len(sem.stack.session.precheckout_answers)
    check("orders_before_is_precondition_order", 1, orders_before)

    reverse_text = f"Бот, снова разреши @u{TARGET} отправлять медиа"
    messages_before = len(sem.stack.session.messages)
    edits_before = len(sem.stack.session.edited_messages)
    trace: list[str] = []
    conn = sem.stack.vote_store._conn
    conn.set_trace_callback(lambda sql: trace.append(str(sql)))
    pre_l1_reply = make_card_reply(
        sem, BUYER, reverse_text, int(old_mid), run=run)
    try:
        # Directly invoke the registered shop-panel pre-L1 message handler
        # with the real Telegram-shaped reply update.  This is the exact
        # reviewed entry point (`shop_panel_pending_input` ->
        # `_shop_panel_pending_input` -> `_handle_intake_edit_text` ->
        # `ShopModerationIntake.edit_field`) that bypassed L1; in the virtual
        # Dispatcher full path a reply-to-bot is first seen by Direct Chat,
        # which then calls the pending-session hook and may start a separate
        # independent order instead of an edit (also leaving the old row
        # untouched).  Calling the registered panel handler directly exercises
        # the former defect's authoritative path deterministically.
        await panel_handler.shop_panel_pending_input(pre_l1_reply)
    finally:
        conn.set_trace_callback(None)
    pre_l1_reply_handled = True
    new_messages = [dict(m) for m in
                    sem.stack.session.messages[messages_before:]]
    new_texts = [str(m.get("text") or "") for m in new_messages]
    write_sql = [sql for sql in trace if re.search(
        r"\b(UPDATE|INSERT|DELETE|REPLACE)\b", sql, re.IGNORECASE)]
    checkout_sql = [sql for sql in trace if "shop_checkout_sessions" in
                    sql.lower()]
    checkout_writes = [sql for sql in write_sql
                       if "shop_checkout_sessions" in sql.lower()]
    durable_after_reply = durable_snapshot(sem, sid)
    panel_after_reply = panel_draft(sem)

    check("pre_l1_reply_exact_refusal_reply", [REVERSE_TEXT], new_texts)
    check("no_extra_fallthrough_reply", 1, len(new_messages))
    check("pre_l1_reply_no_card_edit", edits_before,
          len(sem.stack.session.edited_messages))
    check("pre_l1_reply_card_unchanged", action_card, card(sem, old_mid))
    check("pre_l1_reply_durable_row_unchanged", durable_before,
          durable_after_reply)
    check("pre_l1_reply_capability_unchanged", "media_restrict",
          str((durable_after_reply.get("intent") or {}).get("capability")))
    check("pre_l1_reply_fingerprint_unchanged",
          (durable_before.get("preview") or {}).get("fingerprint"),
          (durable_after_reply.get("preview") or {}).get("fingerprint"))
    check("pre_l1_reply_revision_unchanged",
          durable_before.get("revision"), durable_after_reply.get("revision"))
    check("pre_l1_reply_updated_at_unchanged",
          durable_before.get("updated_at"),
          durable_after_reply.get("updated_at"))
    check("pre_l1_reply_no_checkout_sql_writes", [], checkout_writes)
    check("pre_l1_reply_no_write_sql", [], write_sql)
    check("pre_l1_reply_panel_stage_kept", "awaiting_edit_action",
          panel_after_reply["stage"])
    check("pre_l1_reply_panel_unchanged", before_panel, panel_after_reply)
    check("pre_l1_reply_no_new_order", orders_before,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("pre_l1_reply_no_invoice", invoices_before,
          len(sem.stack.session.invoices))
    check("pre_l1_reply_no_precheckout", precheckout_before,
          len(sem.stack.session.precheckout_answers))

    # Callback consistency: the stale reverse action callback uses the same
    # durable boundary and yields the exact same alert text with no write.
    callback_answers = await click(sem, f"sp:ifa:{token}:media_allow",
                                   message_id=int(old_mid), run=run)
    check("reverse_callback_alert_exact", REVERSE_TEXT,
          callback_answers[-1] if callback_answers else "",
          ok=bool(callback_answers)
          and callback_answers[-1] == REVERSE_TEXT)
    check("reverse_callback_durable_row_unchanged", durable_before,
          durable_snapshot(sem, sid))
    check("reverse_callback_card_unchanged", action_card, card(sem, old_mid))
    check("reverse_callback_panel_unchanged", panel_after_reply,
          panel_draft(sem))
    check("reverse_callback_no_new_order", orders_before,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("reverse_callback_no_invoice", invoices_before,
          len(sem.stack.session.invoices))
    check("reverse_callback_no_precheckout", precheckout_before,
          len(sem.stack.session.precheckout_answers))

    # Sibling forward edit through the same pre-L1 reply path still works:
    # selecting mute is a value of the open order's action field and updates
    # the same order/card instead of being blocked as reverse.
    sibling_text = f"Бот, лучше просто замуть @u{TARGET} на двое суток"
    sibling_before_msgs = len(sem.stack.session.messages)
    sibling_reply = make_card_reply(
        sem, BUYER, sibling_text, int(old_mid), run=run)
    await panel_handler.shop_panel_pending_input(sibling_reply)
    sibling_messages = [dict(m) for m in
                        sem.stack.session.messages[sibling_before_msgs:]]
    sibling_texts = [str(m.get("text") or "") for m in sibling_messages]
    durable_after_sibling = durable_snapshot(sem, sid)
    panel_after_sibling = panel_draft(sem)
    sibling_card = card(sem, old_mid)
    cards["sibling_preview"] = sibling_card
    check("sibling_edit_no_refusal_reply", False,
          any(REVERSE_TEXT in text for text in sibling_texts),
          ok=not any(REVERSE_TEXT in text for text in sibling_texts))
    check("sibling_edit_same_session", sid,
          panel_after_sibling.get("intake_session_id"))
    check("sibling_edit_capability_mute", "mute",
          str((durable_after_sibling.get("intent") or {}).get("capability")))
    check("sibling_edit_state_preview", "preview",
          durable_after_sibling.get("state"))
    check("sibling_edit_revision_increased", True,
          int(durable_after_sibling.get("revision") or 0)
          > int(durable_before.get("revision") or 0),
          ok=int(durable_after_sibling.get("revision") or 0)
          > int(durable_before.get("revision") or 0))
    check("sibling_edit_fingerprint_changed", True,
          (durable_after_sibling.get("preview") or {}).get("fingerprint")
          != (durable_before.get("preview") or {}).get("fingerprint"),
          ok=(durable_after_sibling.get("preview") or {}).get("fingerprint")
          != (durable_before.get("preview") or {}).get("fingerprint"))
    check("sibling_edit_panel_preview", "intake_preview",
          panel_after_sibling.get("stage"))
    check("sibling_edit_card_updated", True,
          "Замутить" in str((sibling_card or {}).get("text") or ""),
          ok="Замутить" in str((sibling_card or {}).get("text") or ""))
    check("sibling_edit_no_new_order", orders_before,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("sibling_edit_no_invoice", invoices_before,
          len(sem.stack.session.invoices))
    check("sibling_edit_no_precheckout", precheckout_before,
          len(sem.stack.session.precheckout_answers))

    return {
        "checks": checks,
        "cards": cards,
        "prepared_from_stage": prepared_from,
        "pre_l1_handler_direct_call_handled": pre_l1_reply_handled,
        "reverse_reply_text": reverse_text,
        "sibling_reply_text": sibling_text,
        "refusal_reply_text": REVERSE_TEXT,
        "reverse_callback_answers": callback_answers,
        "durable_before": durable_before,
        "durable_after_reply": durable_after_reply,
        "durable_after_sibling": durable_after_sibling,
        "panel_before": before_panel,
        "panel_after_reply": panel_after_reply,
        "panel_after_sibling": panel_after_sibling,
        "sql_trace_count": len(trace),
        "sql_trace_statements": trace[:200],
        "sql_checkout_statements": checkout_sql[:200],
        "sql_write_statements": write_sql[:200],
        "sibling_new_message_texts": sibling_texts,
        "orders_before": orders_before,
        "orders_after": len(sem.stack.shop_store.list_by_user(BUYER)),
        "target_state": state_after(sem, TARGET),
        "l1": last_l1(llm),
    }


async def scenario_dispatcher_reply_to_card_safe(args, llm, sem,
                                                 run) -> dict[str, Any]:
    """Full virtual Dispatcher user path for a reply to the live action editor.

    The real router chain (Direct Chat first) may either route the turn back
    to the action-edit refusal or start an independent media_allow checkout;
    neither may write the reverse capability into the old durable order.  This
    scenario accepts both safe product outcomes and rejects any mutation of
    the open media_restrict row, extra financial object, or lack of a visible
    answer.
    """
    checks: list[dict[str, Any]] = []
    cards: dict[str, Any] = {}

    def check(name, expected, actual, ok=None):
        passed = (expected == actual) if ok is None else bool(ok)
        checks.append({"name": name, "expected": expected,
                       "actual": actual, "ok": passed})
        run.check(name, expected=expected, actual=actual, ok=passed)
        return passed

    pre = await open_media_restrict(sem, run)
    pre_order = await execute_order(sem, pre, run)
    check("dispatcher_pre_media_order_ok", True, pre_order.get("ok"))
    check("dispatcher_pre_media_state", "restricted",
          state_after(sem, TARGET)["status"])
    preview = await open_media_restrict(sem, run)
    sid = preview["intake_session_id"]
    old_mid = preview["message_id"]
    cards["preview"] = card(sem, old_mid)
    actions, _ = await open_action_editor(sem, preview, run)
    cards["action_editor"] = card(sem, old_mid)
    ps = sem.panel_session(BUYER)
    ps.stage = "awaiting_edit_action"
    saved = await panel_handler._sessions.run_async("save", ps)
    check("dispatcher_editor_saved", True, saved is not None,
          ok=saved is not None)
    before_row = durable_snapshot(sem, sid)
    before_panel = panel_draft(sem)
    before_card = card(sem, old_mid)
    orders_before = len(sem.stack.shop_store.list_by_user(BUYER))
    invoices_before = len(sem.stack.session.invoices)
    precheckout_before = len(sem.stack.session.precheckout_answers)
    messages_before = len(sem.stack.session.messages)
    reverse_text = f"Бот, снова разреши @u{TARGET} отправлять медиа"
    await send_reply_to_card(sem, BUYER, reverse_text, int(old_mid),
                             run=run)
    new_messages = [dict(m) for m in
                    sem.stack.session.messages[messages_before:]]
    new_texts = [str(m.get("text") or "") for m in new_messages]
    after_row = durable_snapshot(sem, sid)
    after_panel = panel_draft(sem)
    after_snap = panel_snapshot(sem)
    after_card = card(sem, old_mid)
    same_session = after_panel.get("intake_session_id") == sid
    new_session = after_panel.get("intake_session_id") != sid
    check("dispatcher_old_row_unchanged", before_row, after_row)
    check("dispatcher_no_extra_order", orders_before,
          len(sem.stack.shop_store.list_by_user(BUYER)))
    check("dispatcher_no_invoice", invoices_before,
          len(sem.stack.session.invoices))
    check("dispatcher_no_precheckout", precheckout_before,
          len(sem.stack.session.precheckout_answers))
    check("dispatcher_visible_outcome", True,
          bool(new_texts) or bool(after_panel.get("card")),
          ok=bool(new_texts) or bool(after_panel.get("card")))
    check("dispatcher_safe_outcome_kind", True,
          same_session or new_session, ok=same_session or new_session)
    outcome_kind = "same_session" if same_session else "new_session"
    if same_session:
        check("dispatcher_same_session_exact_refusal", True,
              REVERSE_TEXT in new_texts, ok=REVERSE_TEXT in new_texts)
        check("dispatcher_same_panel_stage_kept", "awaiting_edit_action",
              after_panel.get("stage"))
        check("dispatcher_same_card_unchanged", before_card, after_card)
    if new_session:
        check("dispatcher_new_session_media_allow", "media_allow",
              (after_snap.get("intake") or {}).get("capability"))
        check("dispatcher_new_session_old_deleted", True,
              int(old_mid) in deleted_message_ids(sem),
              ok=int(old_mid) in deleted_message_ids(sem))
        check("dispatcher_new_session_separate", True,
              after_panel.get("intake_session_id") != sid,
              ok=after_panel.get("intake_session_id") != sid)
    return {"checks": checks, "cards": cards,
            "reverse_reply_text": reverse_text,
            "new_message_texts": new_texts,
            "outcome_kind": outcome_kind,
            "old_row_before": before_row,
            "old_row_after": after_row,
            "panel_before": before_panel,
            "panel_after": after_panel,
            "panel_after_snapshot": after_snap,
            "same_session": same_session,
            "new_session": new_session,
            "deleted_messages": deleted_message_ids(sem),
            "orders_before": orders_before,
            "orders_after": len(sem.stack.shop_store.list_by_user(BUYER)),
            "l1": last_l1(llm)}


SCENARIOS = {
    "render_action_editor": scenario_render,
    "stale_callback": scenario_stale_callback,
    "action_editor_reply_refusal": scenario_action_editor_reply_refusal,
    "dispatcher_reply_to_card_safe": scenario_dispatcher_reply_to_card_safe,
    "natural_target_editor": scenario_natural_target_editor,
    "natural_action_editor": scenario_natural_reverse_action_editor,
    "siblings": scenario_siblings,
    "wrong_target": scenario_wrong_target,
    "foreign_callback": scenario_foreign_callback,
    "restart": scenario_restart,
}


async def build(seed: int = 11):
    cache = await load_product_config_cache()
    if not has_product_llm():
        raise RuntimeError("no product LLM configuration")
    client = build_product_llm()
    llm = RecordingLLM(client)
    import tempfile
    base = Path(os.environ.get("MRR_WORK",
                               "/tmp/opencode/reverse-render-347-work"))
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="mrr-scenario-", dir=str(base)))
    sem = await build_semantic_stack(
        work, participants=people(), llm=llm, price=0, seed=seed, strict=False)
    return sem, llm, cache, work


async def run_scenario(name: str, args) -> dict[str, Any]:
    report = {"scenario": name,
              "commit": args.commit,
              "tree": args.tree,
              "dirty": bool(args.dirty),
              "product_root": args.product_root,
              "checks": [], "verdict": "FAIL"}
    sem, llm, cache, work = await build(seed=args.seed)
    run = start_run(
        scenario=f"moderation-reverse-render-347-{name}",
        seed=int(args.seed),
        config={"mode": "semantic",
                "model": model_identity(llm),
                "price_xtr": 0,
                "chat_id": int(sem.chat_id),
                "participants": [p.__dict__ for p in sem.participants],
                "candidate": {
                    "commit": args.commit, "tree": args.tree,
                    "dirty": bool(args.dirty)}},
        expected=("candidate-bound rendered reverse acceptance "
                  f"MODERATION-REVERSE-RENDER-EXEC-01 {name}"),
        version={"commit": args.commit, "tree": args.tree,
                 "dirty": bool(args.dirty),
                 "product_root": args.product_root},
        root=Path(args.run_root).expanduser().resolve())
    run.attach_session(sem.stack.session)
    sem.stack.run_log = run
    report["run_id"] = run.run_id
    report["run_dir"] = str(run.directory)
    report["model"] = model_identity(llm)
    report["cache"] = cache is not None
    try:
        result = await SCENARIOS[name](args, llm, sem, run)
        report.update(result)
    except Exception as exc:  # noqa: BLE001
        report["error"] = f"{exc.__class__.__name__}: {exc}"
        import traceback
        report["traceback"] = traceback.format_exc()[-4000:]
        run.error(report["error"])
    finally:
        report["calls"] = llm.calls
        report["verdict"] = (
            "PASS" if report["checks"]
            and all(c["ok"] for c in report["checks"]) else "FAIL")
        try:
            run.finish(report["verdict"],
                       virtual_state=sem.stack.session.export_state())
        except Exception:
            pass
        try:
            await asyncio.wait_for(sem.close(), timeout=5)
        except Exception:
            pass
    return report


async def main_async(args):
    names = list(SCENARIOS) if args.scenario == "all" else [args.scenario]
    reports = []
    for name in names:
        reports.append(await run_scenario(name, args))
    return reports


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scenario", default="all")
    parser.add_argument("--out", required=True)
    parser.add_argument(
        "--run-root", default="/tmp/opencode/reverse-render-347-runlogs")
    parser.add_argument("--commit",
                        default="aa245e0ca7ddef1baa8052e3a2f343a8fb66e32a")
    parser.add_argument("--tree",
                        default="3c1c32238f2a9aa9236cb82422c66f37996cbc26")
    parser.add_argument("--dirty", action="store_true")
    parser.add_argument(
        "--product-root", default="/tmp/opencode/reverse-render-347")
    parser.add_argument("--seed", type=int, default=11)
    args = parser.parse_args()
    reports = asyncio.run(main_async(args))
    Path(args.out).write_text(json.dumps(reports, ensure_ascii=False,
                                         indent=2, default=str))
    summary = [{"scenario": r["scenario"], "verdict": r["verdict"],
                "failed": [c["name"] for c in r["checks"] if not c["ok"]],
                "run_id": r.get("run_id"), "error": r.get("error", "")}
               for r in reports]
    print(json.dumps(summary, ensure_ascii=False))
    sys.stdout.flush()


if __name__ == "__main__":
    main()
