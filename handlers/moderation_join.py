"""Join-event entry point for durable deferred moderation obligations.

``chat_member`` (bot must be an administrator and subscribed in
``allowed_updates``), ``chat_join_request`` and the service-message
``new_chat_members`` fallback all trigger the same existing directive runner.
No LLM and no second scheduler are involved.
"""
from __future__ import annotations

import logging
from typing import Any

from aiogram import F, Router, types
from aiogram.dispatcher.event.bases import UNHANDLED

logger = logging.getLogger(__name__)

moderation_join_router = Router(name="moderation_join")

_db = None
_bot = None


def setup_moderation_join(db=None, bot=None) -> None:
    global _db, _bot
    _db = db
    _bot = bot


def _status(member) -> str:
    value = getattr(member, "status", "")
    return str(getattr(value, "value", value) or "")


def _is_present(member) -> bool:
    status = _status(member)
    if status in ("member", "administrator", "creator"):
        return True
    if status == "restricted":
        return bool(getattr(member, "is_member", True))
    return False


async def _run(event, user_id: int, *, event_key: str) -> None:
    if _db is None:
        return
    bot = _bot or getattr(event, "bot", None)
    if bot is None:
        return
    try:
        from services import moderation_deferred
        chat = getattr(event, "chat", None)
        chat_id = getattr(chat, "id", None)
        if chat_id is None:
            return
        await moderation_deferred.trigger_deferred_for_target(
            _db, bot, chat_id=int(chat_id), user_id=int(user_id),
            event_key=event_key)
    except Exception:      # noqa: BLE001 — join handler never breaks updates
        logger.warning("[moderation-join] trigger failed", exc_info=True)


@moderation_join_router.chat_member()
async def on_chat_member(event: types.ChatMemberUpdated):
    old_member = getattr(event, "old_chat_member", None)
    new_member = getattr(event, "new_chat_member", None)
    if old_member is None or new_member is None:
        return UNHANDLED
    if _is_present(old_member) or not _is_present(new_member):
        return UNHANDLED
    user = getattr(new_member, "user", None)
    user_id = getattr(user, "id", None)
    if user_id is None:
        return UNHANDLED
    date = getattr(event, "date", None)
    stamp = int(getattr(date, "timestamp", lambda: 0)()) \
        if date is not None and callable(getattr(date, "timestamp", None)) \
        else 0
    event_key = f"join:{int(event.chat.id)}:{int(user_id)}:{stamp}"
    await _run(event, int(user_id), event_key=event_key)
    return UNHANDLED


@moderation_join_router.chat_join_request()
async def on_chat_join_request(event: types.ChatJoinRequest):
    user = getattr(event, "from_user", None)
    user_id = getattr(user, "id", None)
    if user_id is None:
        return UNHANDLED
    date = getattr(event, "date", None)
    stamp = int(getattr(date, "timestamp", lambda: 0)()) \
        if date is not None and callable(getattr(date, "timestamp", None)) \
        else 0
    event_key = f"joinreq:{int(event.chat.id)}:{int(user_id)}:{stamp}"
    await _run(event, int(user_id), event_key=event_key)
    return UNHANDLED


@moderation_join_router.message(F.new_chat_members)
async def on_new_chat_members(message: types.Message):
    members = getattr(message, "new_chat_members", None) or ()
    for user in members:
        user_id = getattr(user, "id", None)
        if user_id is None:
            continue
        date = getattr(message, "date", None)
        stamp = int(getattr(date, "timestamp", lambda: 0)()) \
            if date is not None and callable(
                getattr(date, "timestamp", None)) else 0
        await _run(message, int(user_id),
                   event_key=f"joinmsg:{int(message.chat.id)}:{int(user_id)}:{stamp}")
    return UNHANDLED


__all__ = ["moderation_join_router", "setup_moderation_join"]
