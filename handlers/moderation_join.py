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


def _presence_state(member) -> str:
    status = _status(member)
    if status in ("member", "administrator", "creator"):
        return "present"
    if status == "restricted":
        raw = getattr(member, "is_member", None)
        if isinstance(raw, bool):
            return "present" if raw else "absent"
        return "unknown"
    if status in ("left", "kicked", "banned"):
        return "absent"
    return "unknown"


def _is_present(member) -> bool:
    return _presence_state(member) == "present"


async def _persist_chat_member(event) -> None:
    """Persist membership facts even when the target is leaving/changing."""
    if _db is None:
        return
    try:
        from services import participant_directory
        runtime = participant_directory.get_runtime()
        if runtime is not None and getattr(runtime, "db", None) is not None:
            # The production observation middleware already records this
            # update before routers run; avoid a duplicate write.
            return
        bot = _bot or getattr(event, "bot", None)
        directory = participant_directory.ParticipantDirectory(_db, bot=bot)
        await directory.observe_chat_member(event, is_my=False)
    except Exception:      # noqa: BLE001 — observation never breaks updates
        logger.debug("[moderation-join] membership persist failed",
                     exc_info=True)


async def _persist_member_status(user, *, chat_id: int, status: str,
                                 is_member: bool, stamp: int = 0) -> None:
    if _db is None or user is None or getattr(user, "id", None) is None:
        return
    try:
        from services import participant_directory
        directory = participant_directory.ParticipantDirectory(_db, bot=_bot)
        await directory.observe_user(
            user, chat_id=int(chat_id), status=str(status),
            is_member=bool(is_member), clear_rights=not bool(is_member),
            source=participant_directory.SOURCE_BOT_EVENT,
            confidence=0.95)
    except Exception:      # noqa: BLE001 — observation never breaks updates
        logger.debug("[moderation-join] status persist failed", exc_info=True)


async def _active_moderation_obligation(chat_id: int, user_id: int) -> bool:
    """True when a live authorized obligation owns this target.

    A service-message ``new_chat_members`` update can race with the actual
    moderation effect (for example a delayed join message arriving after the
    fresh ``chat_member`` event already triggered a confirmed kick).  Do not
    overwrite the canonical membership row with ``member`` while such an
    obligation is live; the guard/effect and real Telegram state decide the
    final membership, and a later confirmed Telegram update records it.
    """
    if _db is None:
        return False
    try:
        from services import moderation_deferred
        return await moderation_deferred.active_obligation_exists(
            _db, chat_id=int(chat_id), user_id=int(user_id))
    except Exception:      # noqa: BLE001 — observation must not break join
        logger.debug("[moderation-join] active obligation check failed",
                     exc_info=True)
        return False


async def _record_vote_join(*, chat_id: int, user_id: int,
                            stamp: int) -> None:
    """Record durable join evidence for an active vote (frozen policy)."""
    try:
        from handlers.shop_votes import get_shop_lifecycle
        lifecycle = get_shop_lifecycle()
        if lifecycle is None:
            return
        await lifecycle.record_member_join(
            chat_id=int(chat_id), user_id=int(user_id),
            at=(int(stamp) if int(stamp or 0) > 0 else None))
    except Exception:      # noqa: BLE001 — audit evidence is spooled by store
        logger.debug("[moderation-join] vote join evidence failed",
                     exc_info=True)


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
        now = None
        try:
            from handlers.shop_votes import get_shop_lifecycle
            lifecycle = get_shop_lifecycle()
            if lifecycle is not None and callable(
                    getattr(lifecycle, "_now", None)):
                now = int(lifecycle._now())
        except Exception:      # noqa: BLE001 — handler never breaks updates
            now = None
        await moderation_deferred.trigger_deferred_for_target(
            _db, bot, chat_id=int(chat_id), user_id=int(user_id),
            event_key=event_key, now=now)
        try:
            from services.shop_vote_lifecycle import (
                resume_deferred_moderation_continuations,
            )
            await resume_deferred_moderation_continuations(_db)
        except Exception:
            logger.warning("[moderation-join] continuation resume failed",
                           exc_info=True)
    except Exception:      # noqa: BLE001 — join handler never breaks updates
        logger.warning("[moderation-join] trigger failed", exc_info=True)


async def _observe_external_admin_change(event) -> None:
    """Honor a real admin-authored ``ChatMemberUpdated`` restriction lift.

    Telegram puts the real initiator in ``from_user``.  A change made by the
    target itself is a voluntary join/leave (the exit must not cancel an
    obligation); a change by another admin/bot that restores rights is an
    authorized external decision and cancels matching active obligations.
    """
    if _db is None:
        return
    actor = getattr(event, "from_user", None) \
        or getattr(event, "from", None)
    actor_id = getattr(actor, "id", None)
    old_member = getattr(event, "old_chat_member", None)
    new_member = getattr(event, "new_chat_member", None)
    if actor_id is None or old_member is None or new_member is None:
        return
    target = (getattr(new_member, "user", None)
              or getattr(old_member, "user", None))
    user_id = getattr(target, "id", None)
    chat = getattr(event, "chat", None)
    chat_id = getattr(chat, "id", None)
    if user_id is None or chat_id is None:
        return
    bot = _bot or getattr(event, "bot", None)
    actor_is_bot = bool(getattr(bot, "id", None) == int(actor_id))
    try:
        from services import moderation_deferred
        await moderation_deferred.observe_external_admin_change(
            _db, chat_id=int(chat_id), user_id=int(user_id),
            actor_user_id=int(actor_id), old_member=old_member,
            new_member=new_member,
            actor_source=("telegram_bot" if actor_is_bot
                          else "telegram_admin"), bot=bot)
        try:
            from services.shop_vote_lifecycle import (
                resume_deferred_moderation_continuations,
            )
            await resume_deferred_moderation_continuations(_db)
        except Exception:
            logger.warning("[moderation-join] continuation resume failed",
                           exc_info=True)
    except Exception:      # noqa: BLE001 — event handling must not break
        logger.warning(
            "[moderation-join] external admin change observation failed | "
            "chat=%s | target=%s | actor=%s",
            chat_id, user_id, actor_id, exc_info=True)


@moderation_join_router.chat_member()
async def on_chat_member(event: types.ChatMemberUpdated):
    old_member = getattr(event, "old_chat_member", None)
    new_member = getattr(event, "new_chat_member", None)
    if old_member is None or new_member is None:
        return UNHANDLED
    await _persist_chat_member(event)
    await _observe_external_admin_change(event)
    if (_presence_state(old_member) != "absent"
            or _presence_state(new_member) != "present"):
        return UNHANDLED
    user = getattr(new_member, "user", None)
    user_id = getattr(user, "id", None)
    if user_id is None:
        return UNHANDLED
    date = getattr(event, "date", None)
    stamp = int(getattr(date, "timestamp", lambda: 0)()) \
        if date is not None and callable(getattr(date, "timestamp", None)) \
        else 0
    await _record_vote_join(
        chat_id=int(event.chat.id), user_id=int(user_id), stamp=stamp)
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
    date = getattr(message, "date", None)
    stamp = int(getattr(date, "timestamp", lambda: 0)()) \
        if date is not None and callable(
            getattr(date, "timestamp", None)) else 0
    for user in members:
        user_id = getattr(user, "id", None)
        if user_id is None:
            continue
        if not await _active_moderation_obligation(
                int(message.chat.id), int(user_id)):
            await _persist_member_status(
                user, chat_id=int(message.chat.id), status="member",
                is_member=True, stamp=stamp)
        await _record_vote_join(
            chat_id=int(message.chat.id), user_id=int(user_id), stamp=stamp)
        await _run(message, int(user_id),
                   event_key=f"join:{int(message.chat.id)}:{int(user_id)}:{stamp}")
    return UNHANDLED


@moderation_join_router.message(F.left_chat_member)
async def on_left_chat_member(message: types.Message):
    user = getattr(message, "left_chat_member", None)
    user_id = getattr(user, "id", None)
    if user_id is None:
        return UNHANDLED
    await _persist_member_status(
        user, chat_id=int(message.chat.id), status="left",
        is_member=False)
    return UNHANDLED


__all__ = ["moderation_join_router", "setup_moderation_join"]
