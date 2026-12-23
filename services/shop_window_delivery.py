"""Private shop window delivery (owner audit 2026-12-23).

One delivery record per recipient.  Personal shop steps are delivered either
as Telegram ephemeral group messages (addressed to a receiver_user_id) or in
the recipient's private chat; public group text is never used for personal
content.  Group administrators receive a read-only observer representation
without buttons/action tokens/payment links.  The module owns transport
selection, edit/delete by exact recipient binding, observer authorization and
cleanup classification; callers own commerce/session state.
"""
from __future__ import annotations

import asyncio
import html
import logging
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Mapping

from services.shop_panel_store import (
    WindowDelivery,
    WindowLink,
)
from services.telegram_role_check import (
    ADMIN_STATUSES,
    check_chat_admin,
)

logger = logging.getLogger(__name__)

RETIRE_OK = "ok"
RETIRE_PERMANENT = "permanent"
RETIRE_RETRY = "retry"
RETIRE_DENIED = "denied"

CLEANUP_ACTIVE = "active"
CLEANUP_RETRY = "retry"
CLEANUP_DELETE_REQUESTED = "delete_requested"
CLEANUP_DELETED = "deleted"
CLEANUP_ALREADY_GONE = "already_gone"
CLEANUP_KEYBOARD_REMOVED = "keyboard_removed"
CLEANUP_UNAVAILABLE = "unavailable"
CLEANUP_SUPERSEDED = "superseded"

RETRY_FALLBACK_SECONDS = 300.0
DEFAULT_LINK_TTL = timedelta(minutes=10)

_TAG_RE = re.compile(r"<[^>]+>")
_URL_RE = re.compile(r"(?:https?://|tg://|t\.me/)\S+", re.IGNORECASE)


@dataclass(frozen=True)
class DeliveryOutcome:
    ok: bool
    reason: str = ""
    delivery: WindowDelivery | None = None
    link_token: str = ""

    def __bool__(self) -> bool:
        return self.ok


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _as_utc(moment: datetime | None) -> datetime:
    if moment is None:
        return _now()
    return (moment.replace(tzinfo=timezone.utc)
            if moment.tzinfo is None else moment)


def _store_now(store) -> datetime:
    clock = getattr(store, "_now", None)
    if callable(clock):
        try:
            return _as_utc(clock())
        except Exception:      # noqa: BLE001
            pass
    return _now()


def _moment(store, value: datetime | None) -> datetime:
    return _as_utc(value) if value is not None else _store_now(store)


def observer_plain_text(view, *, initiator_name: str = "",
                        heading: str = "",
                        override: str | None = None) -> str:
    """Sanitized read-only observer copy from the same screen state.

    No reply_markup, callback data, action links, raw user HTML, payment links
    or personal privilege basis are passed to an observer.
    """
    # Observer copy is always built from a structured safe summary; the raw
    # owner view is never used as a fallback (it may contain private input).
    raw = (str(override) if override is not None
           else "Оформление обновлено.")
    text = html.unescape(_TAG_RE.sub("", raw))
    lines: list[str] = []
    for line in text.splitlines():
        # A launch/payment URL is never part of the observer summary; the
        # structured handler copy contains only allowed fields (no raw owner
        # lines are filtered by wording sentinels).
        if _URL_RE.search(line):
            continue
        lines.append(line.rstrip())
    text = "\n".join(lines).strip()
    if heading:
        text = f"{heading}\n{text}".strip()
    if initiator_name:
        text = f"{initiator_name} · {text}".strip(" ·")
    return text or "Оформление обновлено."


def _retry_after(exc: BaseException) -> float | None:
    raw = getattr(exc, "retry_after", None)
    if raw is None:
        raw = getattr(getattr(getattr(exc, "response", None), "parameters",
                              None), "retry_after", None)
    if raw is None:
        return None
    try:
        return max(0.0, float(raw))
    except (TypeError, ValueError):
        return None


def _is_not_modified(exc: BaseException) -> bool:
    return "message is not modified" in str(exc).casefold()


def _is_missing_message(exc: BaseException) -> bool:
    text = str(exc).casefold()
    return any(token in text for token in (
        "message to delete not found", "message to edit not found",
        "message_id_invalid", "message not found", "message can't be found"))


def _is_permission_error(exc: BaseException) -> bool:
    name = exc.__class__.__name__
    text = str(exc).casefold()
    return name in ("TelegramForbiddenError", "TelegramUnauthorizedError") or \
        any(token in text for token in (
            "not enough rights", "message can't be deleted",
            "message can't be edited", "chat_admin_required", "forbidden",
            "bot was blocked",
            "user is deactivated", "have no rights"))


def _is_retryable(exc: BaseException) -> bool:
    name = exc.__class__.__name__
    return _retry_after(exc) is not None or isinstance(
        exc, (asyncio.TimeoutError, TimeoutError)) or name in (
        "TelegramRetryAfter", "TelegramNetworkError",
        "TelegramServerError", "TelegramServiceUnavailable",
        "TelegramConflictError")


def classify_cleanup_error(exc: BaseException) -> tuple[str, float | None]:
    if _is_not_modified(exc):
        return RETIRE_OK, None
    if _is_missing_message(exc):
        return RETIRE_PERMANENT, None
    if _is_permission_error(exc):
        return RETIRE_DENIED, None
    if _is_retryable(exc):
        return RETIRE_RETRY, _retry_after(exc)
    if exc.__class__.__name__ in ("TelegramBadRequest", "BadRequest",
                                  "TelegramNotFound"):
        return RETIRE_PERMANENT, None
    return RETIRE_RETRY, _retry_after(exc)


async def bot_is_group_admin(bot, chat_id: int, bot_id: int | None = None
                             ) -> bool | None:
    """True/False/None (unknown) for the bot's current admin role."""
    if bot is None or int(chat_id or 0) >= 0:
        return False
    if bot_id is None:
        bot_id = int(getattr(bot, "id", 0) or 0)
        if not bot_id:
            me = getattr(bot, "me", None)
            if callable(me):
                try:
                    me_obj = await me()
                    bot_id = int(getattr(me_obj, "id", 0) or 0)
                except Exception:      # noqa: BLE001
                    bot_id = 0
    getter = getattr(bot, "get_chat_member", None)
    if callable(getter) and bot_id:
        try:
            member = await getter(chat_id=int(chat_id), user_id=int(bot_id))
            status = str(getattr(member, "status", "") or "")
            value = getattr(status, "value", status)
            return str(value) in ADMIN_STATUSES
        except Exception:      # noqa: BLE001 — try the admin list fallback
            pass
    lister = getattr(bot, "get_chat_administrators", None)
    if callable(lister) and bot_id:
        try:
            for member in await lister(int(chat_id)) or ():
                user = getattr(member, "user", None)
                if int(getattr(user, "id", 0) or 0) != int(bot_id):
                    continue
                status = getattr(member, "status", "")
                value = getattr(status, "value", status)
                return str(value) in ADMIN_STATUSES
        except Exception:      # noqa: BLE001
            return None
    return None


async def group_admin_ids(bot, chat_id: int, *, exclude=()) -> list[int] | None:
    """Current human administrators of the source group, or None unknown."""
    if bot is None or int(chat_id or 0) >= 0:
        return []
    getter = getattr(bot, "get_chat_administrators", None)
    if not callable(getter):
        return None
    try:
        administrators = await getter(int(chat_id))
    except Exception:      # noqa: BLE001 — unknown role = no new copies
        return None
    excluded = {int(item) for item in exclude if item is not None}
    bot_id = int(getattr(bot, "id", 0) or 0)
    out: list[int] = []
    for member in administrators or ():
        status = str(getattr(member, "status", "") or "")
        value = getattr(status, "value", status)
        if str(value) not in ADMIN_STATUSES:
            continue
        user = getattr(member, "user", None)
        uid = int(getattr(user, "id", 0) or 0)
        if not uid or uid in excluded or uid == bot_id:
            continue
        if bool(getattr(user, "is_bot", False)):
            continue
        if uid not in out:
            out.append(uid)
    return out


async def verify_observer_role(bot, chat_id: int, user_id: int) -> bool:
    check = await check_chat_admin(bot, int(chat_id), int(user_id),
                                   fresh=True)
    return bool(check.is_admin)


def _ephemeral_params(*, receiver_user_id: int,
                      callback_query_id: str | None = None,
                      replace_callback_query_message: bool | None = None):
    try:
        from aiogram.types import EphemeralMessageParameters
        kwargs = {"receiver_user_id": int(receiver_user_id)}
        if callback_query_id:
            kwargs["callback_query_id"] = str(callback_query_id)
        if replace_callback_query_message is not None:
            kwargs["replace_callback_query_message"] = bool(
                replace_callback_query_message)
        return EphemeralMessageParameters(**kwargs)
    except Exception:      # pragma: no cover - minimal environments
        return {"receiver_user_id": int(receiver_user_id),
                **({"callback_query_id": str(callback_query_id)}
                   if callback_query_id else {}),
                **({"replace_callback_query_message": bool(
                    replace_callback_query_message)}
                   if replace_callback_query_message is not None else {})}


def _reply_parameters_ephemeral(ephemeral_id: int):
    try:
        from aiogram.types import ReplyParameters
        return ReplyParameters(ephemeral_message_id=int(ephemeral_id))
    except Exception:      # pragma: no cover
        return {"ephemeral_message_id": int(ephemeral_id)}


def _event_info(event) -> dict[str, Any]:
    if event is None:
        return {}
    callback_like = isinstance(getattr(event, "data", None), str)
    message = (getattr(event, "message", None) or event
               if callback_like else event)
    chat = getattr(message, "chat", None) if message is not None else None
    reply_to = (getattr(message, "reply_to_message", None)
                if message is not None else None)
    ephemeral_reply = getattr(reply_to, "ephemeral_message_id", None) \
        if reply_to is not None else None
    reply_message_id = getattr(reply_to, "message_id", None) \
        if reply_to is not None else None
    callback_id = getattr(event, "id", None) if callback_like else None
    try:
        chat_id = int(getattr(chat, "id", 0) or 0)
    except (TypeError, ValueError):
        chat_id = 0
    return {
        "chat_id": chat_id,
        "chat_type": str(getattr(chat, "type", "") or ""),
        "thread_id": _source_thread(event, message),
        "message_id": (int(getattr(message, "message_id", 0) or 0)
                       if message is not None else 0),
        "ephemeral_message_id": (int(getattr(message,
                                             "ephemeral_message_id", 0) or 0)
                                 if message is not None else 0),
        "reply_ephemeral_message_id": (int(ephemeral_reply)
                                       if ephemeral_reply else None),
        "reply_message_id": (int(reply_message_id)
                             if reply_message_id else None),
        "callback_id": str(callback_id) if callback_id is not None else None,
        "message": message,
    }


def _source_thread(event, message) -> int | None:
    holder = message if message is not None else event
    thread = getattr(holder, "message_thread_id", None)
    if thread is None:
        return None
    chat = getattr(holder, "chat", None)
    is_forum = getattr(chat, "is_forum", None)
    is_topic = getattr(holder, "is_topic_message", None)
    if is_topic is True or is_forum is True:
        try:
            return int(thread)
        except (TypeError, ValueError):
            return None
    return None


def _norm_thread(value) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _event_is_private_dm(info: dict[str, Any], owner_user_id: int) -> bool:
    chat_id = int(info.get("chat_id") or 0)
    if chat_id <= 0:
        return False
    chat_type = str(info.get("chat_type") or "")
    if chat_type == "private":
        return True
    return chat_id == int(owner_user_id or 0)


def desired_owner_transport(*, source_chat_id: int, owner_user_id: int,
                            event=None, force_private: bool = False) -> str:
    """Choose the interaction channel before looking up a window row.

    Group commands/callbacks always start on the group ephemeral channel even
    when an old private delivery exists; a private chat event or an explicit
    DM continuation chooses private.  ``force_private`` never overrides an
    actual group event.
    """
    info = _event_info(event)
    event_chat = int(info.get("chat_id") or 0)
    if int(source_chat_id or 0) > 0:
        return "private"
    if _event_is_private_dm(info, owner_user_id):
        return "private"
    if event_chat < 0:
        return "ephemeral"
    if force_private:
        return "private"
    return "ephemeral"


def matching_owner_delivery(store, *, logical_window: str, purpose: str,
                            owner_user_id: int, source_chat_id: int,
                            source_thread_id: int | None,
                            transport: str) -> WindowDelivery | None:
    """Return only a binding matching this exact channel recipient scope."""
    if store is None:
        return None
    rows = getattr(store, "active_deliveries", lambda *a, **k: ())(
        logical_window, purpose=purpose, recipient_role="buyer")
    want_thread = _norm_thread(source_thread_id)
    for row in rows or ():
        if int(row.recipient_user_id) != int(owner_user_id):
            continue
        if row.recipient_role != "buyer":
            continue
        if str(row.transport) != str(transport):
            continue
        if int(row.source_chat_id) != int(source_chat_id):
            continue
        if _norm_thread(row.source_thread_id) != want_thread:
            continue
        return row
    return None


async def _ephemeral_send_context(bot, *, source_chat_id: int,
                                  event=None) -> dict[str, Any]:
    """Current Telegram capability + per-event ephemeral send permission."""
    info = _event_info(event)
    supported = _ephemeral_supported(bot)
    admin = bool(await bot_is_group_admin(bot, source_chat_id)
                 if supported and int(source_chat_id or 0) < 0 else False)
    callback_id = info.get("callback_id")
    event_chat = int(info.get("chat_id") or 0)
    incoming_eph = int(info.get("ephemeral_message_id") or 0)
    reply_eph = int(info.get("reply_ephemeral_message_id") or 0)
    reply_target = 0
    if not callback_id:
        if incoming_eph > 0:
            reply_target = incoming_eph
        elif reply_eph > 0 and event_chat == int(source_chat_id):
            reply_target = reply_eph
    can_send = bool(
        supported and (
            admin
            or bool(callback_id)
            or (reply_target > 0 and event_chat == int(source_chat_id))
        ))
    return {
        "supported": supported,
        "admin": admin,
        "callback_id": callback_id if callback_id else None,
        "reply_target": reply_target or None,
        "replace_callback_query_message": (
            (False if info.get("ephemeral_message_id") else True)
            if callback_id and not admin else None),
        "can_send": can_send,
    }


async def send_group_unavailable(store, bot, *, event=None,
                                 source_chat_id: int = 0,
                                 source_thread_id: int | None = None,
                                 owner_user_id: int = 0,
                                 session_token: str = "",
                                 generation: int = 1) -> int:
    """One neutral reply in the source topic when no personal channel works.

    Contains no target/order/price/personal action token/payment data.  The
    optional «Открыть меню» button is bound by an opaque short-lived owner,
    chat/topic, session and revision key; a foreign click cannot open or
    consume another participant's session.  If even the group write fails,
    the factual non-delivery is logged/recorded without any DM attempt.
    """
    if bot is None:
        return 0
    info = _event_info(event)
    if not info or info.get("callback_id"):
        return 0
    source_chat_id = int(source_chat_id or info.get("chat_id") or 0)
    if source_chat_id >= 0 or int(info.get("chat_id") or 0) != source_chat_id:
        return 0
    source_message_id = int(info.get("message_id") or 0)
    if source_message_id <= 0:
        return 0
    source_thread_id = _norm_thread(
        source_thread_id if source_thread_id is not None
        else info.get("thread_id"))
    owner_user_id = int(owner_user_id or getattr(
        getattr(event, "from_user", None), "id", 0) or 0)
    text = "Не получилось открыть меню здесь."
    keyboard = None
    try:
        from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
    except Exception:      # noqa: BLE001 — plain neutral text still works
        InlineKeyboardButton = InlineKeyboardMarkup = None
    if _ephemeral_supported(bot):
        link = await create_link(
            store, owner_user_id=owner_user_id,
            source_chat_id=source_chat_id,
            source_thread_id=source_thread_id,
            session_token=str(session_token or ""),
            generation=max(1, int(generation or 1)))
        if link is not None and InlineKeyboardMarkup is not None:
            try:
                from services.shop_panel import PANEL_CALLBACK_PREFIX
                prefix = str(PANEL_CALLBACK_PREFIX or "sp")
            except Exception:      # noqa: BLE001
                prefix = "sp"
            keyboard = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(
                    text="Открыть меню",
                    callback_data=f"{prefix}:open:{link.token}")]])
    if keyboard is None:
        url = await deep_link(bot, "")
        if url and InlineKeyboardMarkup is not None:
            text = ("Не получилось открыть меню здесь. Открой меню в "
                    "личных сообщениях.")
            keyboard = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="Открыть меню", url=url)]])
        else:
            text = "Меню здесь сейчас недоступно."
    kwargs: dict[str, Any] = {
        "chat_id": int(source_chat_id),
        "text": text,
        "reply_to_message_id": int(source_message_id),
    }
    if source_thread_id is not None:
        kwargs["message_thread_id"] = int(source_thread_id)
    if keyboard is not None:
        kwargs["reply_markup"] = keyboard
    sent = None
    try:
        sent = await bot.send_message(**kwargs)
    except Exception as exc:      # noqa: BLE001
        error_text = str(exc).casefold()
        if "repl" in error_text or "thread" in error_text:
            kwargs.pop("reply_to_message_id", None)
            try:
                sent = await bot.send_message(**kwargs)
            except Exception:      # noqa: BLE001
                sent = None
        if sent is None:
            logger.warning(
                "[shop-delivery] neutral group reply failed | chat=%s | %s",
                source_chat_id, type(exc).__name__)
            if store is not None:
                await _record_delivery(
                    store,
                    logical_window=(f"public_hint:{source_chat_id}:"
                                    f"{source_thread_id or 0}:"
                                    f"{source_message_id}"),
                    generation=1, state_version=1,
                    purpose="public_hint", source_chat_id=source_chat_id,
                    source_thread_id=source_thread_id,
                    owner_user_id=owner_user_id,
                    recipient_user_id=owner_user_id,
                    recipient_role="buyer", transport="undelivered",
                    delivery_chat_id=source_chat_id,
                    telegram_message_id=None, ephemeral_message_id=None,
                    deadline=None, cleanup_state=CLEANUP_UNAVAILABLE)
            return 0
    mid = int(getattr(sent, "message_id", 0) or 0)
    if mid > 0 and store is not None:
        register = getattr(store, "register_window", None)
        if callable(register):
            try:
                await asyncio.to_thread(
                    register, int(source_chat_id), int(owner_user_id),
                    int(mid), kind="public_hint",
                    thread_id=source_thread_id)
            except Exception:      # noqa: BLE001 — hint cleanup registration
                pass
    return mid


def _delivery_event_scope_ok(row, info: dict[str, Any]) -> bool:
    if row is None:
        return False
    chat_id = int(info.get("chat_id") or 0)
    if chat_id < 0:
        return (str(row.transport) == "ephemeral"
                and int(row.delivery_chat_id) == chat_id
                and int(row.source_chat_id) == chat_id
                and _norm_thread(row.source_thread_id)
                == _norm_thread(info.get("thread_id")))
    if chat_id > 0:
        return str(row.transport) == "private"
    return False


async def lookup_event_delivery(store, event) -> WindowDelivery | None:
    """Resolve the unique delivery record for an incoming callback/message."""
    if store is None or event is None:
        return None
    info = _event_info(event)
    recipient = getattr(getattr(event, "from_user", None), "id", None)
    recipient = int(recipient) if recipient is not None else None
    chat_id = info["chat_id"]
    lookup = getattr(store, "delivery_by_event", None)
    if not callable(lookup):
        return None
    try:
        if info["ephemeral_message_id"]:
            found = lookup(
                delivery_chat_id=chat_id,
                ephemeral_message_id=info["ephemeral_message_id"],
                recipient_user_id=recipient)
            if _delivery_event_scope_ok(found, info):
                return found
        # A private-chat continuation callback/message binds by its real id.
        if chat_id > 0 and info["message_id"]:
            found = lookup(
                delivery_chat_id=chat_id,
                telegram_message_id=info["message_id"],
                recipient_user_id=recipient)
            if _delivery_event_scope_ok(found, info):
                return found
        # A reply to an ephemeral or private shop window binds to that window.
        if info.get("reply_ephemeral_message_id"):
            found = lookup(
                delivery_chat_id=chat_id,
                ephemeral_message_id=info["reply_ephemeral_message_id"],
                recipient_user_id=recipient)
            if _delivery_event_scope_ok(found, info):
                return found
        if chat_id > 0 and info.get("reply_message_id"):
            found = lookup(
                delivery_chat_id=chat_id,
                telegram_message_id=info["reply_message_id"],
                recipient_user_id=recipient)
            if _delivery_event_scope_ok(found, info):
                return found
    except Exception:      # noqa: BLE001 — ambiguity/unreadable = no match
        logger.info("[shop-delivery] event lookup failed", exc_info=True)
    return None


async def lookup_event_deliveries(store, event) -> tuple[WindowDelivery, ...]:
    """Every historical delivery binding for an incoming event surface.

    A stale callback must stay recognizable even after its delivery row was
    marked deleted/revoked or its deadline passed.
    """
    if store is None or event is None:
        return ()
    lookup = getattr(store, "event_deliveries", None)
    if not callable(lookup):
        return ()
    info = _event_info(event)
    recipient = getattr(getattr(event, "from_user", None), "id", None)
    recipient = int(recipient) if recipient is not None else None
    chat_id = info["chat_id"]
    seen: dict[int, WindowDelivery] = {}
    try:
        calls = []
        if info["ephemeral_message_id"]:
            calls.append(dict(
                delivery_chat_id=chat_id,
                ephemeral_message_id=info["ephemeral_message_id"],
                recipient_user_id=recipient))
        if info["message_id"] and not info["ephemeral_message_id"]:
            calls.append(dict(
                delivery_chat_id=chat_id,
                telegram_message_id=info["message_id"],
                recipient_user_id=recipient))
        if info.get("reply_ephemeral_message_id"):
            calls.append(dict(
                delivery_chat_id=chat_id,
                ephemeral_message_id=info["reply_ephemeral_message_id"],
                recipient_user_id=recipient))
        if chat_id > 0 and info.get("reply_message_id"):
            calls.append(dict(
                delivery_chat_id=chat_id,
                telegram_message_id=info["reply_message_id"],
                recipient_user_id=recipient))
        for args in calls:
            for row in await asyncio.to_thread(lookup, **args) or ():
                if row.id and _delivery_event_scope_ok(row, info):
                    seen[int(row.id)] = row
    except Exception:      # noqa: BLE001 — unreadable history = no match
        logger.info("[shop-delivery] historical event lookup failed",
                    exc_info=True)
    return tuple(seen.values())


def _ephemeral_supported(bot) -> bool:
    """Whether this client/transport actually carries ephemeral parameters.

    Capability is checked against the installed Telegram method models and
    the callable surface, not an aiogram release number: aiogram 3.31 already
    serializes ``ephemeral_message_parameters`` and implements the paired
    ephemeral edit/delete methods, while a version string alone proves
    neither.  Only a proven capability may send personal content as an
    ephemeral group message; a transport double must explicitly declare
    support or implement the same callable surface.  Uncertainty falls back
    to the permitted private channel, never to a public post.
    """
    if bot is None:
        return False
    explicit = getattr(bot, "supports_ephemeral", None)
    if isinstance(explicit, bool):
        return explicit
    try:
        from aiogram.methods import SendMessage
        from aiogram.types import EphemeralMessageParameters
        fields = getattr(SendMessage, "model_fields", {})
        if "ephemeral_message_parameters" not in fields:
            return False
        param_fields = getattr(EphemeralMessageParameters, "model_fields", {})
        if "receiver_user_id" not in param_fields:
            return False
    except Exception:      # noqa: BLE001 — non-aiogram transport
        pass
    return bool(callable(getattr(bot, "edit_ephemeral_message_text", None))
                and callable(getattr(bot, "delete_ephemeral_message", None))
                and callable(getattr(bot, "send_message", None)))


def _ephemeral_response_check(sent, *, recipient_user_id: int,
                              source_chat_id: int,
                              source_thread_id: int | None) -> tuple[str, int, int, int | None]:
    """Classify a returned Message for an ephemeral send.

    Returns ``(kind, message_id, ephemeral_id, actual_receiver_id)`` where
    ``kind`` is ``"ok"``/``"public"``/``"invalid"``/``"wrong_receiver"``/
    ``"wrong_chat"``/``"wrong_topic"``.  A plain non-zero message_id is never
    accepted as personal delivery.
    """
    if sent is None:
        return "invalid", 0, 0, 0
    try:
        mid = int(getattr(sent, "message_id", 0) or 0)
    except (TypeError, ValueError):
        mid = 0
    try:
        eph = int(getattr(sent, "ephemeral_message_id", 0) or 0)
    except (TypeError, ValueError):
        eph = 0
    receiver = getattr(sent, "receiver_user", None)
    recv_raw = (receiver.get("id") if isinstance(receiver, Mapping)
                else getattr(receiver, "id", receiver))
    try:
        recv_id = int(recv_raw) if recv_raw is not None else 0
    except (TypeError, ValueError):
        recv_id = 0
    chat = getattr(sent, "chat", None)
    chat_raw = (chat.get("id") if isinstance(chat, Mapping)
                else getattr(chat, "id", None))
    try:
        chat_id = int(chat_raw) if chat_raw is not None else 0
    except (TypeError, ValueError):
        chat_id = 0
    # An ordinary message id returned for an ephemeral request is an
    # unexpected public post (confirmed own message, still needs cleanup).
    if mid > 0 and eph <= 0:
        return "public", mid, 0, recv_id
    if mid != 0 or eph <= 0:
        return "invalid", mid, eph, recv_id
    if recv_id != int(recipient_user_id):
        return "wrong_receiver", mid, eph, recv_id
    if chat_id != int(source_chat_id):
        return "wrong_chat" if chat_id else "invalid", mid, eph, recv_id
    if source_thread_id is not None:
        topic = getattr(sent, "message_thread_id", None)
        if topic is None:
            topic = getattr(sent, "thread_id", None)
        try:
            topic_id = int(topic) if topic is not None else 0
        except (TypeError, ValueError):
            topic_id = 0
        if topic_id != int(source_thread_id):
            return "wrong_topic", mid, eph, recv_id
    return "ok", mid, eph, recv_id


async def _neutralize_unexpected_ephemeral(
        store, bot, *, kind: str, sent, source_chat_id: int,
        source_thread_id: int | None, recipient_user_id: int,
        purpose: str, logical_window: str, generation: int,
        state_version: int, owner_user_id: int) -> None:
    """Remove/neutralize an unexpected public post and record cleanup work.

    Never logs content or personal data; never deletes a message whose id is
    not the confirmed result of our own send call.
    """
    middle = _ephemeral_response_check(
        sent, recipient_user_id=recipient_user_id,
        source_chat_id=source_chat_id, source_thread_id=source_thread_id)
    _, mid, eph, actual_receiver = middle
    cleaned = "none"
    if mid > 0:
        # Confirm this id came back from our send to the source group.
        try:
            editor = getattr(bot, "edit_message_reply_markup", None)
            if callable(editor):
                await editor(chat_id=int(source_chat_id),
                             message_id=int(mid), reply_markup=None)
        except Exception:      # noqa: BLE001
            pass
        try:
            deleter = getattr(bot, "delete_message", None)
            if callable(deleter):
                await deleter(chat_id=int(source_chat_id),
                              message_id=int(mid))
                cleaned = "deleted"
        except Exception:      # noqa: BLE001
            cleaned = "delete_failed"
            logger.warning(
                "[shop-delivery] unexpected public post incident | chat=%s "
                "message_id=%s purpose=%s cleanup=delete_failed",
                source_chat_id, mid, purpose)
        # Keep a content-free cleanup row so the sweep retries deletion; never
        # duplicate the personal content into another surface.
        if store is not None:
            await _record_delivery(
                store, logical_window=logical_window, generation=generation,
                state_version=state_version, purpose=str(purpose),
                source_chat_id=int(source_chat_id),
                source_thread_id=source_thread_id,
                owner_user_id=int(owner_user_id),
                recipient_user_id=int(recipient_user_id),
                recipient_role="buyer", transport="public_incident",
                delivery_chat_id=int(source_chat_id),
                telegram_message_id=int(mid), ephemeral_message_id=None,
                deadline=_store_now(store) + timedelta(minutes=30),
                cleanup_state=(CLEANUP_DELETED if cleaned == "deleted"
                               else CLEANUP_DELETE_REQUESTED))
    elif eph > 0:
        try:
            deleter = getattr(bot, "delete_ephemeral_message", None)
            if callable(deleter):
                await deleter(
                    chat_id=int(source_chat_id),
                    receiver_user_id=int(actual_receiver or recipient_user_id),
                    ephemeral_message_id=int(eph))
        except Exception:      # noqa: BLE001
            logger.warning(
                "[shop-delivery] ephemeral incident cleanup failed | kind=%s "
                "chat=%s purpose=%s", kind, source_chat_id, purpose)
    logger.warning(
        "[shop-delivery] unexpected ephemeral classification | kind=%s "
        "chat=%s message_id=%s ephemeral=%s purpose=%s",
        kind, source_chat_id, mid, eph, purpose)


async def _send_private(bot, *, recipient_user_id: int, text: str,
                        reply_markup=None, parse_mode: str | None = "HTML"):
    kwargs: dict[str, Any] = {"chat_id": int(recipient_user_id), "text": text}
    if parse_mode:
        kwargs["parse_mode"] = parse_mode
    if reply_markup is not None:
        kwargs["reply_markup"] = reply_markup
    return await bot.send_message(**kwargs)


async def _send_ephemeral(bot, *, source_chat_id: int,
                          source_thread_id: int | None,
                          recipient_user_id: int, text: str,
                          reply_markup=None, parse_mode: str | None = "HTML",
                          callback_query_id: str | None = None,
                          reply_ephemeral_message_id: int | None = None,
                          replace_callback_query_message: bool | None = None):
    kwargs: dict[str, Any] = {
        "chat_id": int(source_chat_id), "text": text,
        "ephemeral_message_parameters": _ephemeral_params(
            receiver_user_id=recipient_user_id,
            callback_query_id=callback_query_id,
            replace_callback_query_message=(
                replace_callback_query_message
                if callback_query_id else None)),
    }
    if parse_mode:
        kwargs["parse_mode"] = parse_mode
    if reply_markup is not None:
        kwargs["reply_markup"] = reply_markup
    if source_thread_id is not None:
        kwargs["message_thread_id"] = int(source_thread_id)
    if reply_ephemeral_message_id:
        kwargs["reply_parameters"] = _reply_parameters_ephemeral(
            reply_ephemeral_message_id)
    return await bot.send_message(**kwargs)


async def _record_delivery(store, *, logical_window: str, generation: int,
                           state_version: int, purpose: str,
                           source_chat_id: int, source_thread_id: int | None,
                           owner_user_id: int, recipient_user_id: int,
                           recipient_role: str, transport: str,
                           delivery_chat_id: int,
                           telegram_message_id: int | None,
                           ephemeral_message_id: int | None,
                           deadline: datetime | None,
                           cleanup_state: str = CLEANUP_ACTIVE
                           ) -> WindowDelivery | None:
    if store is None:
        return None
    register = getattr(store, "register_delivery", None)
    if not callable(register):
        return None
    row = WindowDelivery(
        logical_window=str(logical_window), generation=int(generation or 1),
        state_version=int(state_version or 1), purpose=str(purpose),
        source_chat_id=int(source_chat_id),
        source_thread_id=(int(source_thread_id)
                          if source_thread_id is not None else None),
        owner_user_id=int(owner_user_id),
        recipient_user_id=int(recipient_user_id),
        recipient_role=str(recipient_role), transport=str(transport),
        delivery_chat_id=int(delivery_chat_id),
        telegram_message_id=telegram_message_id,
        ephemeral_message_id=ephemeral_message_id,
        delete_due_at=deadline, expires_at=deadline,
        cleanup_state=cleanup_state)
    try:
        return await asyncio.to_thread(register, row)
    except Exception:      # noqa: BLE001 — record loss must not fake success
        logger.warning("[shop-delivery] delivery record failed", exc_info=True)
        return None


async def deliver_owner(store, bot, *, logical_window: str, generation: int = 1,
                        state_version: int = 1,
                        source_chat_id: int, source_thread_id: int | None,
                        owner_user_id: int, text: str, reply_markup=None,
                        parse_mode: str | None = "HTML", event=None,
                        deadline: datetime | None = None,
                        purpose: str = "owner_interactive",
                        force_private: bool = False,
                        allow_private_fallback: bool = True,
                        create_link_on_failure: bool = False,
                        session_token: str = "") -> DeliveryOutcome:
    """Send or edit the buyer's single interactive window.

    The channel is chosen BEFORE looking up a window row.  Group requests
    stay in their source chat/topic via ephemeral delivery even when an older
    private window exists; private fallback is permitted only when the group
    personal channel is technically unavailable, never as an edit shortcut.
    Public group messages/votes/results are owned by their existing services.
    """
    if bot is None or store is None:
        return DeliveryOutcome(False, "transport_missing")
    info = _event_info(event)
    event_chat = int(info.get("chat_id") or 0)
    source_chat_id = int(source_chat_id or event_chat)
    if source_thread_id is None:
        source_thread_id = info.get("thread_id")
    source_thread_id = _norm_thread(source_thread_id)
    owner_user_id = int(owner_user_id)
    desired = desired_owner_transport(
        source_chat_id=source_chat_id, owner_user_id=owner_user_id,
        event=event, force_private=force_private)
    group_scenario = bool(desired == "ephemeral" and source_chat_id < 0)

    async def _final_failure(reason: str, *, link_token: str = "") -> DeliveryOutcome:
        if group_scenario:
            await send_group_unavailable(
                store, bot, event=event, source_chat_id=source_chat_id,
                source_thread_id=source_thread_id,
                owner_user_id=owner_user_id,
                session_token=session_token,
                generation=max(int(generation or 1),
                               int(state_version or 1)))
        return DeliveryOutcome(False, reason, link_token=link_token)

    async def _edit_matching(transport: str) -> DeliveryOutcome | None:
        existing = matching_owner_delivery(
            store, logical_window=logical_window, purpose=purpose,
            owner_user_id=owner_user_id, source_chat_id=source_chat_id,
            source_thread_id=source_thread_id, transport=transport)
        if existing is None:
            return None
        edit_version = int(state_version or 1)
        if edit_version <= int(existing.state_version or 1):
            edit_version = int(existing.state_version or 1) + 1
        edited = await edit_delivery(
            store, bot, existing, text=text, reply_markup=reply_markup,
            parse_mode=parse_mode, state_version=edit_version,
            deadline=deadline)
        if edited.ok:
            return edited
        if edited.reason != "not_modified":
            # Keep the old surface readable but buttonless until a replacement
            # is actually delivered; never delete it on a failed edit.
            keyboard_gone = False
            try:
                kb_outcome, _ra = await _disable_delivery_keyboard(
                    bot, existing)
                keyboard_gone = kb_outcome == RETIRE_OK
            except Exception:      # noqa: BLE001
                keyboard_gone = False
            await _update_delivery(
                store, existing.id,
                cleanup_state=(CLEANUP_KEYBOARD_REMOVED if keyboard_gone
                               else CLEANUP_UNAVAILABLE),
                sweep_not_before=None, sweep_lease_until=None)
        return None

    if group_scenario:
        failure_reason = ""
        abort_fallback = False
        ephemeral_ctx = await _ephemeral_send_context(
            bot, source_chat_id=source_chat_id, event=event)
        if ephemeral_ctx["supported"]:
            edited = await _edit_matching("ephemeral")
            if edited is not None:
                return edited
        if not ephemeral_ctx["supported"]:
            failure_reason = "ephemeral_unsupported"
        elif not ephemeral_ctx["can_send"]:
            failure_reason = "ephemeral_right_missing"
        else:
            sent = None
            transport = None
            delivery_chat_id = source_chat_id
            ephemeral_id = None
            try:
                sent = await _send_ephemeral(
                    bot, source_chat_id=source_chat_id,
                    source_thread_id=source_thread_id,
                    recipient_user_id=owner_user_id, text=text,
                    reply_markup=reply_markup, parse_mode=parse_mode,
                    callback_query_id=(
                        ephemeral_ctx["callback_id"]
                        if not ephemeral_ctx["admin"] else None),
                    replace_callback_query_message=(
                        ephemeral_ctx["replace_callback_query_message"]
                        if not ephemeral_ctx["admin"] else None),
                    reply_ephemeral_message_id=(
                        ephemeral_ctx["reply_target"]
                        if not ephemeral_ctx["admin"]
                        and not ephemeral_ctx["callback_id"] else None))
                cls, _mid, eph, _recv = _ephemeral_response_check(
                    sent, recipient_user_id=owner_user_id,
                    source_chat_id=source_chat_id,
                    source_thread_id=source_thread_id)
                if cls == "ok":
                    transport = "ephemeral"
                    delivery_chat_id = source_chat_id
                    ephemeral_id = int(eph)
                else:
                    await _neutralize_unexpected_ephemeral(
                        store, bot, kind=cls, sent=sent,
                        source_chat_id=source_chat_id,
                        source_thread_id=source_thread_id,
                        recipient_user_id=owner_user_id,
                        purpose=purpose, logical_window=logical_window,
                        generation=generation, state_version=state_version,
                        owner_user_id=owner_user_id)
                    sent = None
                    failure_reason = f"ephemeral_{cls}"
                    abort_fallback = cls in (
                        "public", "wrong_receiver", "wrong_chat",
                        "wrong_topic")
            except Exception as exc:      # noqa: BLE001 — no public retry
                logger.info("[shop-delivery] ephemeral owner send failed | "
                            "chat=%s | %s", source_chat_id,
                            type(exc).__name__)
                sent = None
                failure_reason = "ephemeral_failed"
            if transport == "ephemeral":
                row = await _record_delivery(
                    store, logical_window=logical_window,
                    generation=generation, state_version=state_version,
                    purpose=purpose, source_chat_id=source_chat_id,
                    source_thread_id=source_thread_id,
                    owner_user_id=owner_user_id,
                    recipient_user_id=owner_user_id,
                    recipient_role="buyer", transport=transport,
                    delivery_chat_id=delivery_chat_id,
                    telegram_message_id=None,
                    ephemeral_message_id=ephemeral_id, deadline=deadline)
                if row is None:
                    try:
                        deleter = getattr(
                            bot, "delete_ephemeral_message", None)
                        if callable(deleter) and ephemeral_id:
                            await deleter(
                                chat_id=int(source_chat_id),
                                receiver_user_id=owner_user_id,
                                ephemeral_message_id=int(ephemeral_id))
                    except Exception:      # noqa: BLE001
                        logger.warning(
                            "[shop-delivery] orphan ephemeral cleanup failed")
                    return await _final_failure("record_failed")
                return DeliveryOutcome(True, "", delivery=row)
        if abort_fallback:
            return await _final_failure(
                failure_reason or "ephemeral_unexpected")
        if not allow_private_fallback:
            return await _final_failure(
                failure_reason or "ephemeral_unavailable")
        # Group personal delivery is technically unavailable: the permitted
        # private fallback below is chosen as a whole channel, not by editing
        # a stale private window before transport selection.

    edited = await _edit_matching("private")
    if edited is not None:
        return edited
    transport = "private"
    delivery_chat_id = owner_user_id
    telegram_id = None
    try:
        sent = await _send_private(
            bot, recipient_user_id=owner_user_id, text=text,
            reply_markup=reply_markup, parse_mode=parse_mode)
        mid = getattr(sent, "message_id", None)
        telegram_id = int(mid) if mid not in (None, 0) else None
    except Exception as exc:      # noqa: BLE001 — no public fallback
        logger.info("[shop-delivery] private owner send failed | %s",
                    type(exc).__name__)
        token = ""
        if create_link_on_failure:
            link = await create_link(
                store, owner_user_id=owner_user_id,
                source_chat_id=source_chat_id,
                source_thread_id=source_thread_id,
                session_token=session_token)
            token = link.token if link is not None else ""
        await _record_delivery(
            store, logical_window=logical_window, generation=generation,
            state_version=state_version, purpose=purpose,
            source_chat_id=source_chat_id, source_thread_id=source_thread_id,
            owner_user_id=owner_user_id, recipient_user_id=owner_user_id,
            recipient_role="buyer", transport="undelivered",
            delivery_chat_id=owner_user_id,
            telegram_message_id=None, ephemeral_message_id=None,
            deadline=deadline, cleanup_state=CLEANUP_UNAVAILABLE)
        return await _final_failure("private_unavailable",
                                    link_token=token)
    row = await _record_delivery(
        store, logical_window=logical_window, generation=generation,
        state_version=state_version, purpose=purpose,
        source_chat_id=source_chat_id, source_thread_id=source_thread_id,
        owner_user_id=owner_user_id, recipient_user_id=owner_user_id,
        recipient_role="buyer", transport=transport,
        delivery_chat_id=delivery_chat_id,
        telegram_message_id=telegram_id,
        ephemeral_message_id=None, deadline=deadline)
    if row is None:
        try:
            if telegram_id:
                deleter = getattr(bot, "delete_message", None)
                if callable(deleter):
                    await deleter(chat_id=owner_user_id,
                                  message_id=int(telegram_id))
        except Exception:      # noqa: BLE001 — sanitized incident only
            logger.warning(
                "[shop-delivery] orphan delivery cleanup failed | transport=%s",
                transport)
        return await _final_failure("record_failed")
    return DeliveryOutcome(True, "", delivery=row)


async def deliver_owner_photo(store, bot, *, logical_window: str,
                              source_chat_id: int,
                              source_thread_id: int | None,
                              owner_user_id: int, photo, caption: str = "",
                              reply_markup=None, event=None,
                              deadline: datetime | None = None,
                              purpose: str = "avatar_preview",
                              force_private: bool = False,
                              allow_private_fallback: bool = True
                              ) -> DeliveryOutcome:
    """Send a personal owner photo preview; group primary, DM fallback only
    when the group personal channel is technically unavailable."""
    if bot is None or store is None:
        return DeliveryOutcome(False, "transport_missing")
    info = _event_info(event)
    source_chat_id = int(source_chat_id or info.get("chat_id") or 0)
    if source_thread_id is None:
        source_thread_id = info.get("thread_id")
    source_thread_id = _norm_thread(source_thread_id)
    owner_user_id = int(owner_user_id)
    desired = desired_owner_transport(
        source_chat_id=source_chat_id, owner_user_id=owner_user_id,
        event=event, force_private=force_private)
    group_scenario = bool(desired == "ephemeral" and source_chat_id < 0)
    transport = None
    delivery_chat_id = int(owner_user_id)
    telegram_id = None
    ephemeral_id = None
    abort_fallback = False
    if group_scenario:
        ctx = await _ephemeral_send_context(
            bot, source_chat_id=source_chat_id, event=event)
        if ctx["supported"] and ctx["can_send"]:
            try:
                kwargs: dict[str, Any] = {
                    "chat_id": int(source_chat_id),
                    "photo": photo,
                    "caption": caption,
                    "ephemeral_message_parameters": _ephemeral_params(
                        receiver_user_id=owner_user_id,
                        callback_query_id=(
                            ctx["callback_id"] if not ctx["admin"] else None),
                        replace_callback_query_message=(
                            ctx["replace_callback_query_message"]
                            if not ctx["admin"] else None)),
                }
                if reply_markup is not None:
                    kwargs["reply_markup"] = reply_markup
                if source_thread_id is not None:
                    kwargs["message_thread_id"] = int(source_thread_id)
                if (ctx["reply_target"] and not ctx["admin"]
                        and not ctx["callback_id"]):
                    kwargs["reply_parameters"] = _reply_parameters_ephemeral(
                        int(ctx["reply_target"]))
                sent = await bot.send_photo(**kwargs)
                cls, _mid, eph, _recv = _ephemeral_response_check(
                    sent, recipient_user_id=owner_user_id,
                    source_chat_id=source_chat_id,
                    source_thread_id=source_thread_id)
                if cls == "ok":
                    transport = "ephemeral"
                    delivery_chat_id = source_chat_id
                    ephemeral_id = int(eph)
                    telegram_id = None
                else:
                    await _neutralize_unexpected_ephemeral(
                        store, bot, kind=cls, sent=sent,
                        source_chat_id=source_chat_id,
                        source_thread_id=source_thread_id,
                        recipient_user_id=owner_user_id,
                        purpose=purpose, logical_window=logical_window,
                        generation=1, state_version=1,
                        owner_user_id=owner_user_id)
                    abort_fallback = cls in (
                        "public", "wrong_receiver", "wrong_chat",
                        "wrong_topic")
            except Exception:      # noqa: BLE001 — no public retry
                logger.info("[shop-delivery] ephemeral photo failed | chat=%s",
                            source_chat_id)
        if transport is None:
            if abort_fallback:
                return DeliveryOutcome(False, "ephemeral_unexpected")
            if not allow_private_fallback:
                return DeliveryOutcome(False, "ephemeral_unavailable")
    if transport is None:
        try:
            kwargs = {"chat_id": owner_user_id, "photo": photo,
                      "caption": caption}
            if reply_markup is not None:
                kwargs["reply_markup"] = reply_markup
            sent = await bot.send_photo(**kwargs)
            transport = "private"
            delivery_chat_id = owner_user_id
            mid = getattr(sent, "message_id", None)
            telegram_id = int(mid) if mid not in (None, 0) else None
        except Exception:      # noqa: BLE001 — no public fallback
            logger.info("[shop-delivery] private photo failed | user=%s",
                        owner_user_id)
            return DeliveryOutcome(False, "private_unavailable")
    row = await _record_delivery(
        store, logical_window=logical_window, generation=1, state_version=1,
        purpose=purpose, source_chat_id=source_chat_id,
        source_thread_id=source_thread_id, owner_user_id=owner_user_id,
        recipient_user_id=owner_user_id, recipient_role="buyer",
        transport=transport, delivery_chat_id=delivery_chat_id,
        telegram_message_id=telegram_id, ephemeral_message_id=ephemeral_id,
        deadline=deadline)
    if row is None:
        try:
            if transport == "ephemeral" and ephemeral_id:
                deleter = getattr(bot, "delete_ephemeral_message", None)
                if callable(deleter):
                    await deleter(chat_id=int(source_chat_id),
                                  receiver_user_id=owner_user_id,
                                  ephemeral_message_id=int(ephemeral_id))
            elif transport == "private" and telegram_id:
                deleter = getattr(bot, "delete_message", None)
                if callable(deleter):
                    await deleter(chat_id=owner_user_id,
                                  message_id=int(telegram_id))
        except Exception:      # noqa: BLE001
            logger.warning("[shop-delivery] orphan photo cleanup failed")
    return DeliveryOutcome(row is not None,
                           "" if row else "record_failed", delivery=row)


async def _rebound_to_other_active(store, delivery: WindowDelivery) -> bool:
    """True when another active binding owns this same Telegram message id.

    Telegram may reuse an ephemeral message id (and a stale row can point at a
    newer window).  Context/recipient/generation are compared before any edit
    or delete so an old timer can never touch the replacement window.
    """
    if delivery is None:
        return False
    reader = getattr(store, "event_deliveries", None)
    if not callable(reader):
        return False
    try:
        rows = await asyncio.to_thread(
            reader, delivery_chat_id=int(delivery.delivery_chat_id),
            telegram_message_id=delivery.telegram_message_id,
            ephemeral_message_id=delivery.ephemeral_message_id,
            recipient_user_id=None)
    except Exception:      # noqa: BLE001 — unreadable = keep own row only
        return False
    for row in rows or ():
        if int(row.id) == int(delivery.id):
            continue
        if row.cleanup_state not in (CLEANUP_ACTIVE, CLEANUP_RETRY):
            continue
        same_surface = (
            row.transport == delivery.transport
            and int(row.delivery_chat_id) == int(delivery.delivery_chat_id)
            and ((delivery.transport == "ephemeral"
                  and int(row.ephemeral_message_id or 0)
                  == int(delivery.ephemeral_message_id or 0))
                 or (delivery.transport == "private"
                     and int(row.telegram_message_id or 0)
                     == int(delivery.telegram_message_id or 0))))
        if not same_surface:
            continue
        if (int(row.id) > int(delivery.id)
                or int(row.generation) != int(delivery.generation)
                or int(row.recipient_user_id)
                != int(delivery.recipient_user_id)
                or int(row.source_chat_id) != int(delivery.source_chat_id)
                or (int(row.source_thread_id or 0)
                    != int(delivery.source_thread_id or 0))):
            return True
    return False


async def edit_delivery(store, bot, delivery: WindowDelivery, *, text: str,
                        reply_markup=None, parse_mode: str | None = "HTML",
                        state_version: int | None = None,
                        deadline: datetime | None = None) -> DeliveryOutcome:
    """Edit one existing delivery by its exact transport binding."""
    if bot is None or delivery is None:
        return DeliveryOutcome(False, "transport_missing")
    # Refresh row: never edit a revoked/superseded generation.
    getter = getattr(store, "get_delivery", None)
    fresh = None
    if callable(getter):
        try:
            fresh = await asyncio.to_thread(getter, int(delivery.id))
        except Exception:      # noqa: BLE001
            fresh = None
    if fresh is not None:
        delivery = fresh
    if delivery.cleanup_state not in (CLEANUP_ACTIVE, CLEANUP_RETRY):
        return DeliveryOutcome(False, "revoked", delivery=delivery)
    if await _rebound_to_other_active(store, delivery):
        await _update_delivery(store, delivery.id,
                               cleanup_state=CLEANUP_SUPERSEDED)
        return DeliveryOutcome(False, "superseded", delivery=delivery)
    if delivery.transport == "ephemeral":
        if not delivery.ephemeral_message_id:
            return DeliveryOutcome(False, "missing_ephemeral_id",
                                   delivery=delivery)
        try:
            kwargs: dict[str, Any] = {
                "chat_id": int(delivery.delivery_chat_id),
                "receiver_user_id": int(delivery.recipient_user_id),
                "ephemeral_message_id": int(delivery.ephemeral_message_id),
                "text": text,
            }
            if parse_mode:
                kwargs["parse_mode"] = parse_mode
            if reply_markup is not None:
                kwargs["reply_markup"] = reply_markup
            else:
                kwargs["reply_markup"] = None
            await bot.edit_ephemeral_message_text(**kwargs)
        except Exception as exc:      # noqa: BLE001
            if _is_not_modified(exc):
                return DeliveryOutcome(True, "not_modified", delivery=delivery)
            code, _ = classify_cleanup_error(exc)
            if code != RETIRE_RETRY:
                await _update_delivery(
                    store, delivery.id,
                    cleanup_state=CLEANUP_DELETE_REQUESTED,
                    delete_due_at=_store_now(store))
            return DeliveryOutcome(False, f"edit_failed:{code}",
                                   delivery=delivery)
    else:
        if delivery.transport != "private":
            return DeliveryOutcome(False, "unsupported_transport",
                                   delivery=delivery)
        if not delivery.telegram_message_id:
            return DeliveryOutcome(False, "missing_message_id",
                                   delivery=delivery)
        try:
            kwargs = {
                "chat_id": int(delivery.delivery_chat_id),
                "message_id": int(delivery.telegram_message_id),
                "text": text,
            }
            if parse_mode:
                kwargs["parse_mode"] = parse_mode
            kwargs["reply_markup"] = reply_markup
            await bot.edit_message_text(**kwargs)
        except Exception as exc:      # noqa: BLE001
            if _is_not_modified(exc):
                return DeliveryOutcome(True, "not_modified", delivery=delivery)
            code, _ = classify_cleanup_error(exc)
            if code != RETIRE_RETRY:
                await _update_delivery(
                    store, delivery.id,
                    cleanup_state=CLEANUP_DELETE_REQUESTED,
                    delete_due_at=_store_now(store))
            return DeliveryOutcome(False, f"edit_failed:{code}",
                                   delivery=delivery)
    updates: dict[str, Any] = {"cleanup_state": CLEANUP_ACTIVE}
    if state_version is not None:
        updates["state_version"] = int(state_version)
    if deadline is not None:
        updates["expires_at"] = deadline
        updates["delete_due_at"] = deadline
    updated = await _update_delivery(store, delivery.id, **updates)
    return DeliveryOutcome(True, "edited", delivery=updated or delivery)


async def _update_delivery(store, delivery_id: int, **fields
                           ) -> WindowDelivery | None:
    updater = getattr(store, "update_delivery", None)
    if not callable(updater):
        return None
    try:
        return await asyncio.to_thread(updater, int(delivery_id), **fields)
    except Exception:      # noqa: BLE001
        logger.warning("[shop-delivery] update failed | id=%s", delivery_id,
                       exc_info=True)
        return None


async def deliver_observer(store, bot, *, logical_window: str,
                           generation: int, state_version: int,
                           source_chat_id: int, source_thread_id: int | None,
                           owner_user_id: int, recipient_user_id: int,
                           text: str, deadline: datetime | None = None,
                           event=None) -> DeliveryOutcome:
    """Deliver/update one read-only administrator copy (never public).

    Ephemeral in the source group when the bot has the admin right; the DM
    fallback is retained only when group ephemeral delivery is technically
    unavailable.  No controls/payment data are ever included.
    """
    if bot is None or store is None:
        return DeliveryOutcome(False, "transport_missing")
    source_chat_id = int(source_chat_id)
    source_thread_id = _norm_thread(source_thread_id)
    recipient_user_id = int(recipient_user_id)

    async def _find(transport: str):
        rows = getattr(store, "active_deliveries", lambda *a, **k: ())(
            logical_window, purpose="observer", recipient_role="observer")
        want_thread = _norm_thread(source_thread_id)
        for row in rows or ():
            if int(row.recipient_user_id) != recipient_user_id:
                continue
            if str(row.transport) != transport:
                continue
            if int(row.source_chat_id) != source_chat_id:
                continue
            if _norm_thread(row.source_thread_id) != want_thread:
                continue
            return row
        return None

    group_channel = int(source_chat_id) < 0
    ephemeral_ok = False
    if group_channel and _ephemeral_supported(bot):
        admin = await bot_is_group_admin(bot, source_chat_id)
        ephemeral_ok = bool(admin)
    if ephemeral_ok:
        existing = await _find("ephemeral")
        if existing is not None:
            edited = await edit_delivery(
                store, bot, existing, text=text, reply_markup=None,
                parse_mode=None, state_version=state_version,
                deadline=deadline)
            if edited.ok:
                return edited
            await _retire_row(store, bot, existing, reason="replaced")
        abort_fallback = False
        transport = None
        delivery_chat_id = source_chat_id
        ephemeral_id = None
        try:
            sent = await _send_ephemeral(
                bot, source_chat_id=source_chat_id,
                source_thread_id=source_thread_id,
                recipient_user_id=recipient_user_id, text=text,
                reply_markup=None, parse_mode=None)
            cls, _mid, eph, _recv = _ephemeral_response_check(
                sent, recipient_user_id=recipient_user_id,
                source_chat_id=source_chat_id,
                source_thread_id=source_thread_id)
            if cls == "ok":
                transport = "ephemeral"
                delivery_chat_id = source_chat_id
                ephemeral_id = int(eph)
            else:
                await _neutralize_unexpected_ephemeral(
                    store, bot, kind=cls, sent=sent,
                    source_chat_id=source_chat_id,
                    source_thread_id=source_thread_id,
                    recipient_user_id=recipient_user_id,
                    purpose="observer", logical_window=logical_window,
                    generation=generation, state_version=state_version,
                    owner_user_id=owner_user_id)
                abort_fallback = cls in (
                    "public", "wrong_receiver", "wrong_chat", "wrong_topic")
        except Exception as exc:      # noqa: BLE001 — fall through only if DM allowed
            logger.info("[shop-delivery] observer ephemeral failed | %s",
                        type(exc).__name__)
        if abort_fallback:
            return DeliveryOutcome(False, "observer_unexpected")
        if transport == "ephemeral":
            row = await _record_delivery(
                store, logical_window=logical_window, generation=generation,
                state_version=state_version, purpose="observer",
                source_chat_id=source_chat_id,
                source_thread_id=source_thread_id,
                owner_user_id=owner_user_id,
                recipient_user_id=recipient_user_id,
                recipient_role="observer", transport=transport,
                delivery_chat_id=delivery_chat_id,
                telegram_message_id=None,
                ephemeral_message_id=ephemeral_id, deadline=deadline)
            return DeliveryOutcome(row is not None,
                                   "" if row else "record_failed",
                                   delivery=row)
    if group_channel:
        # Observer copies are not the participant's personal menu: when the
        # group ephemeral copy is technically unavailable, record honest
        # non-delivery instead of silently starting/using a private DM.
        row = await _record_delivery(
            store, logical_window=logical_window, generation=generation,
            state_version=state_version, purpose="observer",
            source_chat_id=source_chat_id,
            source_thread_id=source_thread_id,
            owner_user_id=owner_user_id,
            recipient_user_id=recipient_user_id,
            recipient_role="observer", transport="undelivered",
            delivery_chat_id=recipient_user_id,
            telegram_message_id=None, ephemeral_message_id=None,
            deadline=deadline, cleanup_state=CLEANUP_UNAVAILABLE)
        return DeliveryOutcome(False, "observer_undelivered", delivery=row)
    # Non-group observer delivery (legacy/direct) may still use DM.
    existing = await _find("private")
    if existing is not None:
        edited = await edit_delivery(
            store, bot, existing, text=text, reply_markup=None,
            parse_mode=None, state_version=state_version, deadline=deadline)
        if edited.ok:
            return edited
        await _retire_row(store, bot, existing, reason="replaced")
    try:
        sent = await _send_private(
            bot, recipient_user_id=recipient_user_id, text=text,
            reply_markup=None, parse_mode=None)
        transport = "private"
        delivery_chat_id = recipient_user_id
        mid = getattr(sent, "message_id", None)
        telegram_id = int(mid) if mid not in (None, 0) else None
    except Exception as exc:      # noqa: BLE001 — no public disclosure
        logger.info("[shop-delivery] observer private failed | %s",
                    type(exc).__name__)
        row = await _record_delivery(
            store, logical_window=logical_window, generation=generation,
            state_version=state_version, purpose="observer",
            source_chat_id=source_chat_id,
            source_thread_id=source_thread_id,
            owner_user_id=owner_user_id,
            recipient_user_id=recipient_user_id,
            recipient_role="observer", transport="undelivered",
            delivery_chat_id=recipient_user_id,
            telegram_message_id=None, ephemeral_message_id=None,
            deadline=deadline, cleanup_state=CLEANUP_UNAVAILABLE)
        return DeliveryOutcome(False, "observer_undelivered", delivery=row)
    row = await _record_delivery(
        store, logical_window=logical_window, generation=generation,
        state_version=state_version, purpose="observer",
        source_chat_id=source_chat_id, source_thread_id=source_thread_id,
        owner_user_id=owner_user_id, recipient_user_id=recipient_user_id,
        recipient_role="observer", transport=transport,
        delivery_chat_id=delivery_chat_id,
        telegram_message_id=telegram_id,
        ephemeral_message_id=None, deadline=deadline)
    return DeliveryOutcome(row is not None, "" if row else "record_failed",
                           delivery=row)


async def sync_observers(store, bot, *, logical_window: str,
                         generation: int, state_version: int,
                         source_chat_id: int, source_thread_id: int | None,
                         owner_user_id: int, owner_view,
                         initiator_name: str = "", heading: str = "",
                         observer_override: str | None = None,
                         deadline: datetime | None = None,
                         event=None, allow_new: bool = True
                         ) -> dict[str, int]:
    """Refresh administrator copies; revoke stale roles immediately."""
    result = {"updated": 0, "created": 0, "revoked": 0, "failed": 0}
    if store is None or bot is None or int(source_chat_id or 0) >= 0:
        return result
    admins = await group_admin_ids(
        bot, int(source_chat_id), exclude=(int(owner_user_id),))
    existing = getattr(store, "active_deliveries", lambda *a, **k: ())(
        logical_window, purpose="observer", recipient_role="observer")
    admin_set = set(admins) if admins is not None else None
    admin_list_known = admins is not None
    if admin_set is None:
        # Unknown administrator list: verify each already-delivered observer
        # individually through the canonical role check; no new copies.
        kept_ids: set[int] = set()
        for row in existing:
            if await verify_observer_role(
                    bot, int(source_chat_id), int(row.recipient_user_id)):
                kept_ids.add(int(row.recipient_user_id))
        admin_set = kept_ids
        allow_new = False
    text = observer_plain_text(
        owner_view, initiator_name=initiator_name, heading=heading,
        override=observer_override)
    for row in existing:
        uid = int(row.recipient_user_id)
        if uid in admin_set and uid != int(owner_user_id):
            outcome = await deliver_observer(
                store, bot, logical_window=logical_window,
                generation=generation, state_version=state_version,
                source_chat_id=source_chat_id,
                source_thread_id=source_thread_id,
                owner_user_id=owner_user_id, recipient_user_id=uid,
                text=text, deadline=deadline, event=event)
            if outcome.ok:
                result["updated"] += 1
            else:
                result["failed"] += 1
        else:
            await _retire_row(store, bot, row, reason="observer_revoked")
            result["revoked"] += 1
    if allow_new:
        delivered_ids = {int(row.recipient_user_id) for row in existing}
        for uid in sorted(admin_set):
            if uid == int(owner_user_id) or uid in delivered_ids:
                continue
            if not admin_list_known and not await verify_observer_role(
                    bot, int(source_chat_id), uid):
                continue
            outcome = await deliver_observer(
                store, bot, logical_window=logical_window,
                generation=generation, state_version=state_version,
                source_chat_id=source_chat_id,
                source_thread_id=source_thread_id,
                owner_user_id=owner_user_id, recipient_user_id=uid,
                text=text, deadline=deadline, event=event)
            if outcome.ok:
                result["created"] += 1
            else:
                result["failed"] += 1
    return result


async def revoke_observers(store, bot, logical_window: str, *,
                           delete_now: bool = True) -> dict[str, int]:
    """Remove every administrator copy of a finished/cancelled checkout."""
    counts = {"revoked": 0, "deleted": 0, "already_gone": 0,
              "keyboard_removed": 0, "retry": 0, "unavailable": 0}
    if store is None:
        return counts
    rows = getattr(store, "active_deliveries", lambda *a, **k: ())(
        logical_window, purpose="observer", recipient_role="observer")
    for row in rows or ():
        outcome = await _retire_row(store, bot, row, reason="observer_closed")
        counts["revoked"] += 1
        if outcome in counts:
            counts[outcome] += 1
    return counts


async def cleanup_terminal_observers(store, bot) -> dict[str, int]:
    """Restart/sweep cleanup: drop copies whose checkout no longer exists."""
    counts = {"checked": 0, "revoked": 0}
    if store is None or bot is None:
        return counts
    reader = getattr(store, "active_observer_deliveries", None)
    if not callable(reader):
        return counts
    try:
        rows = await asyncio.to_thread(reader)
    except Exception:      # noqa: BLE001
        return counts
    for row in rows or ():
        logical = str(getattr(row, "logical_window", "") or "")
        if not logical.startswith("panel:"):
            continue
        counts["checked"] += 1
        token = logical.split(":", 1)[1]
        getter = getattr(store, "by_token_any", None)
        try:
            session = (await asyncio.to_thread(getter, token)
                       if callable(getter) else None)
        except Exception:      # noqa: BLE001
            session = None
        stage = str(getattr(session, "stage", "") or "")
        if session is not None and stage not in (
                "done", "cancelled", "expired"):
            continue
        await _retire_row(store, bot, row, reason="observer_terminal")
        counts["revoked"] += 1
    return counts


async def revalidate_observers(store, bot) -> dict[str, int]:
    """Re-check current administrator rights of every active observer copy.

    A group administrator who lost rights must lose the already delivered copy
    without waiting for another buyer action.
    """
    counts = {"checked": 0, "revoked": 0, "failed": 0}
    if store is None or bot is None:
        return counts
    reader = getattr(store, "active_observer_deliveries", None)
    if not callable(reader):
        return counts
    try:
        rows = await asyncio.to_thread(reader)
    except Exception:      # noqa: BLE001 — unreadable registry is not proof
        return counts
    by_chat: dict[int, list[WindowDelivery]] = {}
    for row in rows or ():
        by_chat.setdefault(int(row.source_chat_id), []).append(row)
    for source_chat_id, chat_rows in by_chat.items():
        admins = await group_admin_ids(bot, int(source_chat_id))
        admin_set = set(admins) if admins is not None else None
        for row in chat_rows:
            counts["checked"] += 1
            uid = int(row.recipient_user_id)
            allowed = (uid in admin_set) if admin_set is not None else \
                await verify_observer_role(bot, source_chat_id, uid)
            if allowed:
                continue
            try:
                await _update_delivery(
                    store, row.id, cleanup_state=CLEANUP_DELETE_REQUESTED,
                    delete_due_at=_store_now(store))
                outcome, _ra = await delete_delivery_row(
                    store, bot, row, deactivate_first=True)
                counts["revoked"] += 1
                if outcome == CLEANUP_RETRY:
                    counts["failed"] += 1
            except Exception:      # noqa: BLE001 — next sweep retries
                counts["failed"] += 1
                logger.info("[shop-delivery] observer revoke failed | id=%s",
                            row.id, exc_info=True)
    return counts


async def refresh_delivery_deadline(store, logical_window: str,
                                    deadline: datetime | None,
                                    *, generation: int | None = None
                                    ) -> None:
    if store is None or deadline is None:
        return
    rows = getattr(store, "active_deliveries", lambda *a, **k: ())(
        logical_window)
    for row in rows:
        if generation is not None and int(row.generation) != int(generation):
            continue
        await _update_delivery(
            store, row.id, expires_at=deadline, delete_due_at=deadline)


async def revoke_logical_window(store, bot, logical_window: str, *,
                                now: datetime | None = None,
                                keep_generation: int | None = None,
                                delete_now: bool = True) -> dict[str, int]:
    """Invalidate all generations/copies immediately and initiate deletion."""
    counts = {"revoked": 0, "deleted": 0, "already_gone": 0,
              "keyboard_removed": 0, "retry": 0, "unavailable": 0}
    if store is None:
        return counts
    revoker = getattr(store, "revoke_deliveries", None)
    if callable(revoker):
        try:
            changed = await asyncio.to_thread(
                revoker, str(logical_window), keep_generation=keep_generation,
                now=_moment(store, now))
        except Exception:      # noqa: BLE001
            changed = ()
        counts["revoked"] = len(changed)
    if delete_now and bot is not None:
        rows = getattr(store, "active_deliveries", lambda *a, **k: ())(
            logical_window)
        # active_deliveries excludes delete_requested; query due rows.
        due = getattr(store, "due_deliveries", None)
        if callable(due):
            try:
                candidates = await asyncio.to_thread(
                    due, _moment(store, now))
            except Exception:      # noqa: BLE001
                candidates = ()
            for row in candidates:
                if row.logical_window != str(logical_window):
                    continue
                if keep_generation is not None \
                        and int(row.generation) == int(keep_generation):
                    continue
                outcome, _ra = await delete_delivery_row(
                    store, bot, row, deactivate_first=True, now=now)
                key = "deleted" if outcome == CLEANUP_DELETED else outcome
                if key in counts:
                    counts[key] += 1
    return counts


async def _retire_row(store, bot, delivery: WindowDelivery, *,
                      reason: str = "replaced") -> str:
    if store is not None:
        await _update_delivery(
            store, delivery.id, cleanup_state=CLEANUP_DELETE_REQUESTED,
            delete_due_at=_store_now(store))
    if bot is None:
        return CLEANUP_UNAVAILABLE
    outcome, _ = await delete_delivery_row(
        store, bot, delivery, deactivate_first=(reason != "keyboard_only"))
    return outcome


async def _disable_delivery_keyboard(bot, delivery: WindowDelivery
                                     ) -> tuple[str, float | None]:
    try:
        if delivery.transport == "ephemeral":
            if not delivery.ephemeral_message_id:
                return RETIRE_PERMANENT, None
            editor = getattr(bot, "edit_ephemeral_message_reply_markup", None)
            if not callable(editor):
                return RETIRE_PERMANENT, None
            await editor(
                chat_id=int(delivery.delivery_chat_id),
                receiver_user_id=int(delivery.recipient_user_id),
                ephemeral_message_id=int(delivery.ephemeral_message_id),
                reply_markup=None)
        elif delivery.transport in ("private", "public_incident"):
            if not delivery.telegram_message_id:
                return RETIRE_PERMANENT, None
            editor = getattr(bot, "edit_message_reply_markup", None)
            if not callable(editor):
                return RETIRE_PERMANENT, None
            await editor(
                chat_id=int(delivery.delivery_chat_id),
                message_id=int(delivery.telegram_message_id),
                reply_markup=None)
        else:
            return RETIRE_PERMANENT, None
        return RETIRE_OK, None
    except Exception as exc:      # noqa: BLE001
        return classify_cleanup_error(exc)


async def _delete_delivery_message(bot, delivery: WindowDelivery
                                   ) -> tuple[str, float | None]:
    try:
        if delivery.transport == "ephemeral":
            if not delivery.ephemeral_message_id:
                return RETIRE_PERMANENT, None
            deleter = getattr(bot, "delete_ephemeral_message", None)
            if not callable(deleter):
                return RETIRE_PERMANENT, None
            await deleter(
                chat_id=int(delivery.delivery_chat_id),
                receiver_user_id=int(delivery.recipient_user_id),
                ephemeral_message_id=int(delivery.ephemeral_message_id))
        elif delivery.transport in ("private", "public_incident"):
            # Ordinary delete is forbidden for a missing/zero id; a zero never
            # proves ephemeral or private delivery.
            if not delivery.telegram_message_id \
                    or int(delivery.telegram_message_id) <= 0:
                return RETIRE_PERMANENT, None
            deleter = getattr(bot, "delete_message", None)
            if not callable(deleter):
                return RETIRE_PERMANENT, None
            await deleter(
                chat_id=int(delivery.delivery_chat_id),
                message_id=int(delivery.telegram_message_id))
        else:
            return RETIRE_PERMANENT, None
        return RETIRE_OK, None
    except Exception as exc:      # noqa: BLE001
        return classify_cleanup_error(exc)


async def retire_delivery(store, bot, delivery: WindowDelivery, *,
                          delete_now: bool = True) -> str:
    """Mark one delivery revoked and optionally delete it immediately."""
    if delivery is None:
        return CLEANUP_UNAVAILABLE
    await _update_delivery(
        store, delivery.id, cleanup_state=CLEANUP_DELETE_REQUESTED,
        delete_due_at=_store_now(store))
    refreshed = delivery
    getter = getattr(store, "get_delivery", None)
    if callable(getter):
        try:
            refreshed = await asyncio.to_thread(getter, int(delivery.id)) \
                or delivery
        except Exception:      # noqa: BLE001
            refreshed = delivery
    if not delete_now or bot is None:
        return CLEANUP_DELETE_REQUESTED
    outcome, _ = await delete_delivery_row(
        store, bot, refreshed, deactivate_first=True)
    return outcome


async def disable_delivery_keyboard(store, bot, delivery: WindowDelivery
                                    ) -> bool:
    if delivery is None or bot is None:
        return False
    outcome, _ = await _disable_delivery_keyboard(bot, delivery)
    if outcome == RETIRE_OK:
        await _update_delivery(store, delivery.id,
                               cleanup_state=CLEANUP_KEYBOARD_REMOVED)
        return True
    return False


async def delete_delivery_row(store, bot, delivery: WindowDelivery, *,
                              deactivate_first: bool = True,
                              now: datetime | None = None
                              ) -> tuple[str, float | None]:
    """Delete one delivery; never delete a newer binding that reused an id."""
    if delivery is None:
        return CLEANUP_UNAVAILABLE, None
    # Re-read the exact row; a revoked or already handled row is not touched.
    getter = getattr(store, "get_delivery", None)
    fresh = None
    if callable(getter):
        try:
            fresh = await asyncio.to_thread(getter, int(delivery.id))
        except Exception:      # noqa: BLE001
            fresh = None
    if fresh is not None:
        delivery = fresh
    if delivery.cleanup_state in (CLEANUP_DELETED, CLEANUP_ALREADY_GONE,
                                  CLEANUP_KEYBOARD_REMOVED,
                                  CLEANUP_UNAVAILABLE, CLEANUP_SUPERSEDED):
        return delivery.cleanup_state, None
    if bot is None:
        await _update_delivery(store, delivery.id,
                               cleanup_state=CLEANUP_UNAVAILABLE)
        return CLEANUP_UNAVAILABLE, None
    # Telegram may reuse ephemeral_message_id after expiry/deletion.  A late
    # cleanup of the old generation must never delete a newer active binding.
    if await _rebound_to_other_active(store, delivery):
        await _update_delivery(
            store, delivery.id, cleanup_state=CLEANUP_SUPERSEDED,
            sweep_not_before=None, sweep_lease_until=None)
        return CLEANUP_SUPERSEDED, None
    lookup = getattr(store, "delivery_by_event", None)
    if callable(lookup):
        try:
            rebound = await asyncio.to_thread(
                lookup, delivery_chat_id=int(delivery.delivery_chat_id),
                telegram_message_id=delivery.telegram_message_id,
                ephemeral_message_id=delivery.ephemeral_message_id,
                recipient_user_id=int(delivery.recipient_user_id))
        except Exception:      # noqa: BLE001
            rebound = None
        if rebound is not None and int(rebound.id) != int(delivery.id):
            await _update_delivery(
                store, delivery.id, cleanup_state=CLEANUP_SUPERSEDED,
                sweep_not_before=None, sweep_lease_until=None)
            return CLEANUP_SUPERSEDED, None
    keyboard_gone = False
    if deactivate_first:
        outcome, retry_after = await _disable_delivery_keyboard(bot, delivery)
        if outcome == RETIRE_RETRY:
            delay = retry_after if retry_after is not None \
                else RETRY_FALLBACK_SECONDS
            moment = _moment(store, now)
            await _update_delivery(
                store, delivery.id, cleanup_state=CLEANUP_RETRY,
                retry_after=int(retry_after) if retry_after is not None else None,
                sweep_not_before=moment + timedelta(seconds=max(0.0, delay)),
                delete_due_at=moment + timedelta(seconds=max(0.0, delay)),
                sweep_lease_until=None)
            return CLEANUP_RETRY, retry_after
        if outcome in (RETIRE_OK, RETIRE_PERMANENT, RETIRE_DENIED):
            keyboard_gone = outcome == RETIRE_OK
    outcome, retry_after = await _delete_delivery_message(bot, delivery)
    moment = _moment(store, now)
    if outcome == RETIRE_RETRY:
        delay = retry_after if retry_after is not None \
            else RETRY_FALLBACK_SECONDS
        await _update_delivery(
            store, delivery.id, cleanup_state=CLEANUP_RETRY,
            retry_after=int(retry_after) if retry_after is not None else None,
            sweep_not_before=moment + timedelta(seconds=max(0.0, delay)),
            delete_due_at=moment + timedelta(seconds=max(0.0, delay)),
            sweep_lease_until=None)
        return CLEANUP_RETRY, retry_after
    if outcome == RETIRE_OK:
        await _update_delivery(
            store, delivery.id, cleanup_state=CLEANUP_DELETED,
            sweep_not_before=None, sweep_lease_until=None)
        return CLEANUP_DELETED, None
    if outcome == RETIRE_PERMANENT:
        # Distinguish already gone from refused delete when possible.
        await _update_delivery(
            store, delivery.id, cleanup_state=CLEANUP_ALREADY_GONE,
            sweep_not_before=None, sweep_lease_until=None)
        return CLEANUP_ALREADY_GONE, None
    # denied / bad request: remove keyboard separately if possible.
    if not deactivate_first:
        kb_outcome, kb_ra = await _disable_delivery_keyboard(bot, delivery)
        if kb_outcome == RETIRE_OK:
            keyboard_gone = True
        elif kb_outcome == RETIRE_RETRY:
            delay = kb_ra if kb_ra is not None else RETRY_FALLBACK_SECONDS
            await _update_delivery(
                store, delivery.id, cleanup_state=CLEANUP_RETRY,
                sweep_not_before=moment + timedelta(seconds=max(0.0, delay)),
                delete_due_at=moment + timedelta(seconds=max(0.0, delay)))
            return CLEANUP_RETRY, kb_ra
    state = (CLEANUP_KEYBOARD_REMOVED if keyboard_gone
             else CLEANUP_UNAVAILABLE)
    await _update_delivery(
        store, delivery.id, cleanup_state=state,
        sweep_not_before=None, sweep_lease_until=None)
    return state, None


async def cleanup_due_deliveries(store, bot, now: datetime | None = None
                                 ) -> dict[str, int]:
    counts = {"due": 0, "deleted": 0, "already_gone": 0,
              "keyboard_removed": 0, "retry": 0, "unavailable": 0,
              "superseded": 0}
    if store is None or bot is None:
        return counts
    reader = getattr(store, "due_deliveries", None)
    if not callable(reader):
        return counts
    try:
        rows = await asyncio.to_thread(reader, now)
    except Exception:      # noqa: BLE001
        logger.info("[shop-delivery] due read failed", exc_info=True)
        return counts
    for row in rows:
        claim = getattr(store, "claim_delivery_cleanup", None)
        if callable(claim):
            claimed = await asyncio.to_thread(claim, row.id, now)
            if claimed is None:
                continue
            row = claimed
        counts["due"] += 1
        # Before deleting an expired active copy, revoke acceptance first.
        if row.cleanup_state == CLEANUP_ACTIVE:
            await _update_delivery(
                store, row.id, cleanup_state=CLEANUP_DELETE_REQUESTED,
                delete_due_at=_moment(store, now))
            row.cleanup_state = CLEANUP_DELETE_REQUESTED
        outcome, _ra = await delete_delivery_row(
            store, bot, row, deactivate_first=True, now=now)
        if outcome in counts:
            counts[outcome] += 1
    return counts


async def create_link(store, *, owner_user_id: int, source_chat_id: int,
                      source_thread_id: int | None, session_token: str,
                      generation: int = 1,
                      ttl: timedelta = DEFAULT_LINK_TTL) -> WindowLink | None:
    if store is None:
        return None
    now = _store_now(store)
    token = secrets.token_urlsafe(12)
    link = WindowLink(
        token=token, owner_user_id=int(owner_user_id),
        source_chat_id=int(source_chat_id),
        source_thread_id=(int(source_thread_id)
                          if source_thread_id is not None else None),
        session_token=str(session_token or ""), generation=int(generation or 1),
        expires_at=now + ttl, created_at=now)
    keeper = getattr(store, "keep_link", None)
    if not callable(keeper):
        return None
    try:
        return await asyncio.to_thread(keeper, link)
    except Exception:      # noqa: BLE001
        logger.warning("[shop-delivery] link save failed", exc_info=True)
        return None


async def lookup_link(store, token: str) -> WindowLink | None:
    if store is None or not token:
        return None
    getter = getattr(store, "get_link", None)
    if not callable(getter):
        return None
    try:
        return await asyncio.to_thread(getter, str(token))
    except Exception:      # noqa: BLE001
        return None


async def consume_link(store, token: str, *, owner_user_id: int,
                       now: datetime | None = None) -> WindowLink | None:
    consumer = getattr(store, "consume_link", None)
    if store is None or not callable(consumer):
        return None
    try:
        return await asyncio.to_thread(
            consumer, str(token), owner_user_id=int(owner_user_id),
            now=_moment(store, now))
    except Exception:      # noqa: BLE001
        return None


async def bot_username(bot) -> str:
    if bot is None:
        return ""
    try:
        me = getattr(bot, "me", None)
        obj = await me() if callable(me) else getattr(bot, "_me", None)
        username = str(getattr(obj, "username", "") or "").lstrip("@")
        return username
    except Exception:      # noqa: BLE001
        return ""


async def deep_link(bot, token: str = "") -> str:
    username = await bot_username(bot)
    if not username:
        return ""
    return (f"https://t.me/{username}?start=shop_{token}" if token
            else f"https://t.me/{username}?start=shop")


__all__ = [
    "CLEANUP_ACTIVE", "CLEANUP_ALREADY_GONE", "CLEANUP_DELETE_REQUESTED",
    "CLEANUP_DELETED", "CLEANUP_KEYBOARD_REMOVED", "CLEANUP_RETRY",
    "CLEANUP_SUPERSEDED", "CLEANUP_UNAVAILABLE",
    "DEFAULT_LINK_TTL", "DeliveryOutcome",
    "bot_is_group_admin", "bot_username", "classify_cleanup_error",
    "cleanup_due_deliveries", "consume_link", "create_link", "deep_link",
    "delete_delivery_row", "deliver_observer", "deliver_owner",
    "deliver_owner_photo", "desired_owner_transport",
    "disable_delivery_keyboard", "matching_owner_delivery", "retire_delivery",
    "send_group_unavailable",
    "edit_delivery", "group_admin_ids", "lookup_event_delivery",
    "lookup_event_deliveries",
    "lookup_link", "observer_plain_text", "refresh_delivery_deadline",
    "revalidate_observers", "revoke_observers", "cleanup_terminal_observers",
    "revoke_logical_window", "sync_observers", "verify_observer_role",
]
