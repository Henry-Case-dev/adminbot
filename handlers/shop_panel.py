"""SHOP-NATIVE-PANEL — Telegram-адаптер нативной панели магазина.

Тонкий слой: только aiogram-клавиатуры, вызовы ``ShopPaymentService`` и
безопасное редактирование сообщений. Коммерческие расчёты и тексты живут в
``services.shop_panel``; здесь нет собственных цен, тарифов или reason codes.

Регистрация: ``setup_shop_panel(service)`` (или fallback на ``handlers.shop``)
+ ``shop_panel_router`` ДО legacy ``shop_router``, чтобы голый ``/shop``
открывал панель, а ``/shop buy`` продолжал работать по-старому.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any

from aiogram import F, Router, types
from aiogram.exceptions import (
    TelegramBadRequest,
    TelegramForbiddenError,
    TelegramMigrateToChat,
    TelegramNetworkError,
    TelegramNotFound,
    TelegramRetryAfter,
    TelegramServerError,
    TelegramUnauthorizedError,
)
from aiogram.dispatcher.event.bases import SkipHandler
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from handlers.shop import get_shop_service
from services import command_prefix
from services import shop_catalog
from services import shop_checkout_claim as checkout_claim
from services import shop_panel as panel
from services import shop_window_delivery as window_delivery
from services.shop_panel import (
    preview_free_state as _preview_free_state,
    tier_wait_displayed_terms_match as _tier_wait_displayed_terms_match,
    tier_wait_is_free_vote as _tier_wait_is_free_vote,
)
from services import shop_outcome_reaction as outcome_reaction
# One formal source for the direction/alias semantics of moderation
# capabilities.  The private names keep the existing handler-facing API; the
# data itself lives beside ``MODERATION_CAPABILITIES`` so the intake can apply
# the same rule to a specialized parse without importing this handler.
from services.shop_moderation_intent import (
    CHECKOUT_ACTION_ALIASES as _CHECKOUT_ACTION_ALIASES,
    MODERATION_CAPABILITIES as _MODERATION_CAPABILITIES,
    REVERSE_ACTION_REASON as _REVERSE_ACTION_REASON,
    REVERSE_CHECKOUT_ACTIONS as _REVERSE_CHECKOUT_ACTIONS,
    canonical_checkout_action as _canonical_checkout_action,
    is_reverse_action as _is_reverse_action,
    reverse_actions_for as _reverse_actions_for,
)
from services.direct_l1 import (
    INTAKE_RELATION_CONTINUE,
    INTAKE_RELATION_EDIT,
    INTAKE_RELATION_NEW,
    REQUEST_KIND_ADMIN_ACTION,
    SERVICE_ACTION_UNUSABLE,
)
from services.shop_catalog import (
    NATURAL_PRODUCT_VALUES,
    PAYMENT_MODE_FREE,
    PricingMode,
    ProductKey,
    duration_is_representable,
    nearest_finite_tier,
)
from services.shop_panel_store import (
    PANEL_TIER_RESOLVING_STAGE,
    PANEL_TIER_WAIT_STAGE,
    active_checkout_processing_tokens as _store_active_checkout_processing,
    begin_checkout_processing as _store_begin_checkout_processing,
    clear_checkout_processing as _store_clear_checkout_processing,
    finish_checkout_processing as _store_finish_checkout_processing,
    resolve_panel_session_ttl,
    resolve_panel_tier_wait_seconds,
    resolve_panel_window_ttl,
)
from services.shop_orders import (
    ACTIVE_SESSION_CANCELLED_REASON,
    IllegalTransition,
    OrderStatus,
    OrderVersionConflict,
    RefundRequiredError,
    invoice_sent,
)
from services.shop_service import (
    PaymentConfigError,
    PurchaseClaimLost,
    ShopPaymentService,
    StaleCheckoutMaterial,
)
from services.shop_task_plan import (
    PlanClarification,
    PlanClarificationRequired,
)
from services.shop_moderation_intake import (
    STATUS_CANCELLED as INTAKE_CANCELLED,
    STATUS_NO_ACTION as INTAKE_NO_ACTION,
    STATUS_CLARIFICATION as INTAKE_CLARIFICATION,
    STATUS_EXPIRED as INTAKE_EXPIRED,
    STATUS_NOT_OWNER as INTAKE_NOT_OWNER,
    STATUS_PREVIEW as INTAKE_PREVIEW,
    STATUS_PURCHASED as INTAKE_PURCHASED,
    STATUS_UNAVAILABLE as INTAKE_UNAVAILABLE,
    has_source_unavailable_target,
    is_target_scoped_missing,
    numeric_user_id_token,
)

logger = logging.getLogger(__name__)

INTAKE_PRODUCTS = frozenset({ProductKey.MODERATION,
                             ProductKey.PERSONALITY_VOTE})

#: Personality ways share one content-first sequence (owner 2026-12-09).
PERSONALITY_PRODUCTS = frozenset({ProductKey.PERSONALITY,
                                  ProductKey.PERSONALITY_VOTE})

shop_panel_router = Router(name="shop_panel")
_panel_service: ShopPaymentService | None = None
_sessions = panel.SessionStore()

_MISSING_ATTR = object()


def _main_logical(chat_id: int, user_id: int, thread_id: int | None) -> str:
    topic = int(thread_id) if thread_id is not None else 0
    return f"main:{int(chat_id)}:{int(user_id)}:{topic}"


def _session_logical(session) -> str:
    return f"panel:{getattr(session, 'token', '')}"


def _is_callback_like(target) -> bool:
    return isinstance(getattr(target, "data", None), str)


def _unique_owner_private_delivery(user_id: int):
    """The owner's unambiguous active private checkout/main delivery."""
    getter = getattr(_sessions, "active_owner_private_deliveries", None)
    if not callable(getter):
        return None
    try:
        rows = getter(int(user_id))
    except Exception:      # noqa: BLE001 — unreadable store = no binding
        return None
    now = _store_now()
    rows = [row for row in rows
            if row.purpose == "owner_interactive"
            and str(row.logical_window).startswith(
                ("panel:", "main:", "private:"))
            and (row.expires_at is None or row.expires_at > now)]
    panel_rows = [row for row in rows
                  if str(row.logical_window).startswith("panel:")]
    if len(panel_rows) == 1:
        return panel_rows[0]
    if not panel_rows and len(rows) == 1:
        return rows[0]
    return None


def _private_dm_delivery(target):
    """Resolve an own private-chat message to its active source delivery."""
    message = (getattr(target, "message", None)
               if _is_callback_like(target) else target)
    if message is None:
        return None
    chat = getattr(message, "chat", None)
    if chat is None or str(getattr(chat, "type", "")) == "supergroup":
        return None
    try:
        chat_id = int(getattr(chat, "id", 0) or 0)
    except (TypeError, ValueError):
        return None
    user = getattr(target, "from_user", None) or getattr(
        message, "from_user", None)
    uid = int(getattr(user, "id", 0) or 0) if user is not None else 0
    if chat_id <= 0 or (uid and chat_id != uid):
        return None
    if uid <= 0:
        return None
    if str(getattr(message, "text", "") or "").lstrip().startswith("/"):
        return None
    return _unique_owner_private_delivery(uid)


def _source_chat_id(target) -> int:
    override = getattr(target, "_shop_source_chat_id", _MISSING_ATTR)
    if isinstance(override, (int, str)) and not isinstance(override, bool):
        try:
            return int(override)
        except (TypeError, ValueError):
            pass
    message = target
    if _is_callback_like(target):
        message = getattr(target, "message", None) or target
    chat = getattr(message, "chat", None)
    raw = getattr(chat, "id", 0)
    try:
        current = int(raw or 0)
    except (TypeError, ValueError):
        current = 0
    if current > 0:
        delivery = _private_dm_delivery(target)
        if delivery is not None:
            try:
                for holder in (target, message):
                    if holder is None:
                        continue
                    holder._shop_source_chat_id = int(delivery.source_chat_id)
                    holder._shop_source_thread_id = delivery.source_thread_id
                    holder._shop_delivery = delivery
                    holder._shop_delivery_fallback = True
                return int(delivery.source_chat_id)
            except Exception:      # noqa: BLE001 — keep raw DM scope
                pass
    return current


def _session_live_for_text(session) -> bool:
    """Server-side liveness/revocation gate for text continuations."""
    if session is None:
        return False
    if getattr(session, "superseded", False):
        return False
    if str(getattr(session, "stage", "") or "") in _TERMINAL_DRAFT_STAGES:
        return False
    deadline = getattr(session, "expires_at", None)
    if deadline is None:
        deadline = _session_deadline(session, now=getattr(
            session, "updated_at", None))
    if deadline is not None and deadline <= _store_now():
        return False
    if getattr(session, "window_revoked", False):
        if _owner_delivery_for(_session_logical(session)) is None:
            return False
    return True


def _resolve_dm_context_scope(chat_id, user_id, thread_id):
    try:
        cid = int(chat_id)
        uid = int(user_id)
    except (TypeError, ValueError):
        return chat_id, thread_id
    if cid > 0 and cid == uid:
        delivery = _unique_owner_private_delivery(uid)
        if delivery is not None and int(delivery.source_chat_id) != cid:
            return int(delivery.source_chat_id), delivery.source_thread_id
    return cid, thread_id


def _source_event(target):
    if target is None:
        return None
    if _is_callback_like(target):
        return target
    if getattr(target, "chat", None) is not None \
            and getattr(target, "from_user", None) is not None:
        return target
    original = getattr(target, "_original", None)
    if original is not None:
        return original
    return None


def _force_private_event(event) -> bool:
    if event is None:
        return False
    if bool(getattr(event, "_shop_force_private", False)):
        return True
    message = (getattr(event, "message", None)
               if _is_callback_like(event) else event)
    return bool(getattr(message, "_shop_force_private", False))


def _display_name_of(user_or_event) -> str:
    if user_or_event is None:
        return ""
    user = user_or_event
    if getattr(user_or_event, "from_user", None) is not None:
        user = user_or_event.from_user
    username = str(getattr(user, "username", "") or "").strip().lstrip("@")
    first = str(getattr(user, "first_name", "") or "").strip()
    last = str(getattr(user, "last_name", "") or "").strip()
    name = " ".join(part for part in (first, last) if part).strip()
    if name and username:
        return f"{name} (@{username})"
    if name:
        return name
    if username:
        return f"@{username}"
    uid = getattr(user, "id", None)
    return f"Участник {uid}" if uid is not None else ""


async def _bind_event_delivery(event):
    """Resolve delivery binding and attach source-chat/topic overrides."""
    if event is None:
        return None
    existing = getattr(event, "_shop_delivery", None)
    if existing is not None:
        return existing
    try:
        delivery = await window_delivery.lookup_event_delivery(
            _sessions, event)
    except Exception:      # noqa: BLE001 — unresolved event stays unbound
        delivery = None
    if delivery is None:
        # Private-chat plain continuation (e.g. after /start in DM): bind to
        # the owner's active checkout draft window when one exists, otherwise
        # to the single active private buyer window.
        message = event
        chat = getattr(message, "chat", None)
        user = getattr(message, "from_user", None)
        text = str(getattr(message, "text", "") or "")
        if (chat is not None and int(getattr(chat, "id", 0) or 0) > 0
                and user is not None and not text.startswith("/")):
            rows = _sessions.active_owner_private_deliveries(int(user.id))
            rows = [row for row in rows
                    if row.purpose == "owner_interactive"
                    and str(row.logical_window).startswith(
                        ("panel:", "main:", "private:"))]
            panel_rows = [row for row in rows
                          if str(row.logical_window).startswith("panel:")]
            if len(panel_rows) == 1:
                delivery = panel_rows[0]
            elif not panel_rows and len(rows) == 1:
                delivery = rows[0]
            if delivery is not None:
                # Remember that this binding is only a source-chat fallback:
                # a plain DM message is not a reply to the live card.
                try:
                    event._shop_delivery_fallback = True
                except Exception:      # noqa: BLE001
                    pass
    if delivery is None:
        return None
    try:
        event._shop_delivery = delivery
        event._shop_source_chat_id = int(delivery.source_chat_id)
        event._shop_source_thread_id = delivery.source_thread_id
        message = (getattr(event, "message", None)
                   if _is_callback_like(event) else event)
        if message is not None and message is not event:
            message._shop_delivery = delivery
            message._shop_source_chat_id = int(delivery.source_chat_id)
            message._shop_source_thread_id = delivery.source_thread_id
            if getattr(event, "_shop_delivery_fallback", False):
                message._shop_delivery_fallback = True
    except Exception:      # noqa: BLE001
        pass
    return delivery


def _session_deadline(session, *, now: datetime | None = None) -> datetime:
    current = _store_now()
    base = now or getattr(session, "updated_at", None) or current
    try:
        base = base if base.tzinfo is not None else base.replace(
            tzinfo=timezone.utc)
    except Exception:      # noqa: BLE001
        base = now or current
    deadline = base + resolve_panel_window_ttl(session.chat_id)
    stage = str(getattr(session, "stage", "") or "")
    if stage in (PANEL_TIER_WAIT_STAGE, PANEL_TIER_RESOLVING_STAGE):
        try:
            wait_seconds = int(resolve_panel_tier_wait_seconds(session.chat_id))
        except Exception:      # noqa: BLE001
            wait_seconds = 30
        deadline = max(deadline, current + timedelta(
            seconds=max(1, wait_seconds) + 5))
    elif stage == "submitting":
        deadline = max(deadline, current + timedelta(minutes=10))
    return deadline


def _delivery_message_id(delivery) -> int:
    if delivery is None:
        return 0
    value = (delivery.telegram_message_id
             if delivery.transport == "private"
             else delivery.ephemeral_message_id)
    return int(value or 0)


def _owns_this_chat_event(delivery, user_id: int) -> bool:
    return bool(delivery is not None
                and delivery.recipient_role == "buyer"
                and int(delivery.owner_user_id) == int(user_id))


def _delivery_scope_conflict(chat_id, message_id) -> bool:
    """True when this ordinary message id was created in another chat.

    A delivery row is durable scope evidence: legacy window/session pointers
    may only be edited/deleted/keyboard-neutralized in the exact chat where
    their own delivery created the message.  Unreadable evidence fails closed.
    """
    if message_id is None:
        return False
    try:
        mid = int(message_id)
    except (TypeError, ValueError):
        return True
    if mid <= 0:
        return False
    try:
        cid = int(chat_id)
    except (TypeError, ValueError):
        return True
    getter = getattr(_sessions, "telegram_id_scope_conflict", None)
    if callable(getter):
        try:
            return bool(getter(cid, mid))
        except Exception:      # noqa: BLE001 — unknown ownership = no action
            logger.info("[shop-panel] delivery scope lookup failed",
                        exc_info=True)
            return True
    rows_getter = getattr(_sessions, "deliveries_by_telegram_id", None)
    if not callable(rows_getter):
        return False
    try:
        rows = rows_getter(mid)
    except Exception:      # noqa: BLE001
        logger.info("[shop-panel] delivery scope lookup failed", exc_info=True)
        return True
    if rows is None:
        return True
    try:
        for row in rows:
            if str(getattr(row, "transport", "") or "") == "ephemeral":
                continue
            row_mid = int(getattr(row, "telegram_message_id", 0) or 0)
            row_chat = int(getattr(row, "delivery_chat_id", 0) or 0)
            if row_mid != mid or row_chat == 0 or row_chat != cid:
                return True
    except Exception:      # noqa: BLE001
        return True
    return False


def _delivery_registry_scope(delivery, fallback_chat_id: int,
                             fallback_thread_id: int | None
                             ) -> tuple[int, int | None]:
    """Registry/retirement scope of the message a delivery actually created."""
    fallback_chat = int(fallback_chat_id)
    if delivery is None:
        return fallback_chat, fallback_thread_id
    try:
        transport = str(getattr(delivery, "transport", "") or "")
        delivery_chat = int(getattr(delivery, "delivery_chat_id", 0) or 0)
    except (TypeError, ValueError):
        return fallback_chat, fallback_thread_id
    if transport == "private":
        return (delivery_chat or fallback_chat), None
    if transport in ("ephemeral", "public_incident"):
        source_thread = getattr(delivery, "source_thread_id", None)
        thread = (source_thread if source_thread is not None
                  else fallback_thread_id)
        return (delivery_chat or fallback_chat), thread
    return (delivery_chat or fallback_chat), fallback_thread_id


async def _retire_old_message(bot, chat_id: int,
                              message_id: int | None) -> None:
    """Close a legacy/public bot card by its registered id, never id 0."""
    if message_id is None or int(message_id) <= 0:
        return
    if _delivery_scope_conflict(chat_id, message_id):
        logger.info("[shop-panel] legacy retire skipped: delivery scope "
                    "conflict | chat=%s | message=%s", chat_id, message_id)
        return
    await _retire_message(bot, int(chat_id), int(message_id))


async def close_legacy_public_windows(*, now=None) -> dict[str, int]:
    """Startup/migration pass: close registered old public bot windows.

    Drafts, orders and terms stay untouched; only registered public message
    bindings are closed.  New private/ephemeral deliveries are left alone and
    keep their personal window usable, but the old public clone/token is
    always retired/revoked — the mere existence of a private delivery never
    skips closing an old public window.
    """
    counts = {"closed": 0, "keyboard_removed": 0, "deferred": 0,
              "skipped": 0}
    service = get_shop_panel_service()
    bot = getattr(service, "bot", None)
    reader = getattr(_sessions, "legacy_public_windows", None)
    if bot is None or not callable(reader):
        return counts
    try:
        try:
            entries = await asyncio.to_thread(reader, include_conflicts=True)
        except TypeError:
            entries = await asyncio.to_thread(reader)
    except Exception:      # noqa: BLE001 — unreadable registry = no action
        logger.info("[shop-panel] legacy window read failed", exc_info=True)
        return counts

    def _entry_scope_conflict(entry: dict) -> bool:
        if entry.get("scope_conflict"):
            return True
        chat_id = int(entry.get("chat_id", 0) or 0)
        for key in ("message_id", "session_message_id", "panel_message_id"):
            mid = entry.get(key)
            if mid is not None and _delivery_scope_conflict(chat_id, mid):
                return True
        return False

    def _has_active_delivery(logical_window: str) -> bool:
        try:
            return bool(_sessions.active_deliveries(str(logical_window)))
        except Exception:      # noqa: BLE001 — unknown = no active proof
            return False

    async def _revoke_old_public_token(token: str, *, has_live: bool) -> None:
        revoke = getattr(_sessions, "mark_window_revoked", None)
        if not callable(revoke):
            return
        try:
            await asyncio.to_thread(revoke, token, mark_lost=not has_live)
        except Exception:      # noqa: BLE001
            logger.info("[shop-panel] legacy token revoke failed",
                        exc_info=True)

    async def _clear_legacy_links(token: str, message_id: int | None, *,
                                  clear_panel_anchor: bool,
                                  has_live: bool) -> None:
        clear = getattr(_sessions, "clear_session_window", None)
        if not callable(clear):
            return
        try:
            await asyncio.to_thread(
                clear, token, message_id,
                clear_panel_anchor=clear_panel_anchor,
                revoked=True, mark_lost=not has_live)
        except TypeError:
            try:
                await asyncio.to_thread(
                    clear, token, message_id,
                    clear_panel_anchor=clear_panel_anchor, revoked=True)
            except Exception:      # noqa: BLE001
                pass
        except Exception:      # noqa: BLE001
            logger.info("[shop-panel] legacy link clear failed", exc_info=True)

    for entry in entries or ():
        kind = str(entry.get("kind") or "")
        chat_id = int(entry.get("chat_id", 0) or 0)
        if chat_id >= 0:
            continue
        if _entry_scope_conflict(entry):
            # A persisted pointer whose message id belongs to another chat
            # (e.g. old private DM id under a group window) stays inert.
            counts["skipped"] += 1
            continue
        if kind == "window":
            user_id = int(entry.get("user_id", 0) or 0)
            logical = _main_logical(chat_id, user_id, entry.get("thread_id"))
            has_live = _has_active_delivery(logical)
            session = None
            try:
                session = _sessions.get(chat_id, user_id)
                if session is not None and not _session_thread_scope_ok(
                        entry.get("thread_id"), session):
                    session = None
            except Exception:      # noqa: BLE001
                session = None
            if session is not None:
                await _revoke_old_public_token(
                    session.token, has_live=has_live)
            message_id = int(entry.get("message_id", 0) or 0)
            outcome, _ra = await _retire_message_outcome(
                bot, chat_id, message_id, deactivate_first=True)
            if outcome == _RETIRE_RETRY:
                counts["deferred"] += 1
                continue
            if outcome == _RETIRE_KEYBOARD_REMOVED:
                counts["keyboard_removed"] += 1
            if outcome in (_RETIRE_OK, _RETIRE_KEYBOARD_REMOVED,
                           _RETIRE_PERMANENT):
                try:
                    await asyncio.to_thread(
                        _sessions.close_window, chat_id, user_id,
                        kind="main", thread_id=entry.get("thread_id"))
                except Exception:      # noqa: BLE001
                    pass
                if session is not None:
                    await _clear_legacy_links(
                        session.token, None, clear_panel_anchor=True,
                        has_live=has_live)
                counts["closed"] += 1
            continue
        if kind == "draft":
            token = str(entry.get("token") or "")
            if not token:
                continue
            logical = _session_logical_for(token)
            has_live = _has_active_delivery(logical)
            # Revoke the old public token before any Telegram cleanup attempt:
            # a retryable delete failure must not leave its button usable.
            await _revoke_old_public_token(token, has_live=has_live)
            handled = False
            session_message_id = entry.get("session_message_id")
            if session_message_id:
                outcome, _ra = await _retire_message_outcome(
                    bot, chat_id, int(session_message_id),
                    deactivate_first=True)
                if outcome == _RETIRE_RETRY:
                    counts["deferred"] += 1
                    continue
                if outcome == _RETIRE_KEYBOARD_REMOVED:
                    counts["keyboard_removed"] += 1
                await _clear_legacy_links(
                    token, int(session_message_id), clear_panel_anchor=False,
                    has_live=has_live)
                handled = True
            panel_message_id = entry.get("panel_message_id")
            if panel_message_id:
                outcome, _ra = await _retire_message_outcome(
                    bot, chat_id, int(panel_message_id),
                    deactivate_first=True)
                if outcome == _RETIRE_RETRY:
                    counts["deferred"] += 1
                    continue
                if outcome == _RETIRE_KEYBOARD_REMOVED:
                    counts["keyboard_removed"] += 1
                clearer = getattr(_sessions, "clear_legacy_panel_anchor", None)
                if callable(clearer):
                    try:
                        await asyncio.to_thread(
                            clearer, token, int(panel_message_id))
                    except Exception:      # noqa: BLE001
                        pass
                # Revoke the session's legacy token even when only the panel
                # anchor existed (no separate session id): an old public
                # button must never create/confirm an order after closure.
                await _clear_legacy_links(
                    token, None, clear_panel_anchor=True, has_live=has_live)
                handled = True
            if handled:
                counts["closed"] += 1
    return counts

def _session_logical_for(token: str) -> str:
    return f"panel:{str(token or '')}"


async def _revoke_session_deliveries(bot, session, *,
                                     keep_generation: int | None = None
                                     ) -> dict[str, int]:
    return await window_delivery.revoke_logical_window(
        _sessions, bot, _session_logical(session), keep_generation=keep_generation,
        delete_now=True)


async def _retire_one_delivery(store, bot, delivery) -> None:
    if delivery is None:
        return
    await window_delivery.delete_delivery_row(
        store, bot, delivery, deactivate_first=True)

async def _close_session_surface(bot, session, *, clear_panel: bool = False
                                 ) -> None:
    """Revoke/delete the checkout window and all observer copies."""
    if session is None:
        return
    logical = _session_logical(session)
    before = _sessions.active_deliveries(logical)
    await window_delivery.revoke_logical_window(
        _sessions, bot, logical, delete_now=True)
    legacy_id = getattr(session, "session_message_id", None)
    if (not before and legacy_id is not None and int(legacy_id) > 0
            and not _protected_user_anchor(session, legacy_id)):
        await _retire_old_message(bot, session.chat_id, legacy_id)
    await _detach_session_window_async(
        session, legacy_id, clear_panel_anchor=clear_panel)


async def _close_main_surface(bot, chat_id: int, user_id: int,
                              thread_id: int | None,
                              legacy_message_id: int | None = None,
                              legacy_chat_id: int | None = None) -> None:
    logical = _main_logical(chat_id, user_id, thread_id)
    before = _sessions.active_deliveries(logical)
    await window_delivery.revoke_logical_window(
        _sessions, bot, logical, delete_now=True)
    if not before and legacy_message_id is not None \
            and int(legacy_message_id) > 0:
        target_chat = (int(legacy_chat_id) if legacy_chat_id is not None
                       else int(chat_id))
        await _retire_old_message(bot, target_chat, legacy_message_id)
#: Optional LLM for the shop outcome-reaction contour (LP-SHOP-REACTION-01).
#: The model's L1 plan classifies requests; this client is only the
#: in-character line next to a confirmed shop outcome and never authorizes.
_natural_llm = None

#: Callback kinds that address one durable draft by token.
_SESSION_ACTIONS = frozenset({
    "confirm", "edit", "cancel_session", "back", "intake_confirm",
    "intake_edit", "intake_edit_field", "intake_edit_duration",
    "intake_edit_action", "intake_cancel", "resume", "refresh",
    "tier_wait", "content_confirm", "content_edit", "content_cancel",
    "task_select_target",
})
#: These actions are allowed to revive a superseded/expired draft.
_RECOVERY_ACTIONS = frozenset({"resume", "refresh", "cancel_session"})
#: Actions whose callback target is the shared main shop window (not a
#: personal checkout message).  A stale main-panel button is rejected when a
#: newer window is registered.
_MAIN_WINDOW_ACTIONS = frozenset({
    "home", "product", "start", "history", "mine", "active", "balance",
    "personality",
})


# ---------------------------------------------------------------------------
# per-owner serialisation and the chat/topic "last message" cursor
# ---------------------------------------------------------------------------
#: What the bot last saw or sent per chat/topic.  This is the existing update
#: stream extended with one integer, not a second registry: the window must
#: move to the bottom exactly when a newer message already exists after it.
#: Monotonic per chat; ``None`` (unknown, e.g. after a restart) means "assume
#: the window is current" so a restart never mass-reposts every menu.
_CHAT_LAST_MESSAGE: dict[tuple[int, int | None], int] = {}


def _note_chat_message(chat_id, thread_id, message_id) -> None:
    """Advance the chat/topic bottom cursor; only an id is stored."""
    if chat_id is None or message_id is None:
        return
    try:
        chat = int(chat_id)
        mid = int(message_id)
        topic = int(thread_id) if thread_id is not None else None
    except (TypeError, ValueError):
        return
    if mid <= 0:
        return
    key = (chat, topic)
    if _CHAT_LAST_MESSAGE.get(key, 0) < mid:
        _CHAT_LAST_MESSAGE[key] = mid


def note_incoming_message(message) -> None:
    """Record any incoming chat message for the floating-window bottom check.

    Called from the existing update-observation middleware after identity
    observation, so a foreign message after the window is known on the owner's
    next interaction.  Fail-open: the panel never depends on this hook.
    """
    if message is None:
        return
    chat = getattr(message, "chat", None)
    if chat is None:
        return
    _note_chat_message(getattr(chat, "id", None), _thread_id_of(message),
                       getattr(message, "message_id", None))


def _chat_bottom(chat_id, thread_id) -> int | None:
    try:
        return _CHAT_LAST_MESSAGE.get(
            (int(chat_id), int(thread_id) if thread_id is not None else None))
    except (TypeError, ValueError):
        return None


def _window_at_bottom(chat_id, user_id, thread_id, message_id) -> bool:
    """True unless a newer message than the window is known in this topic."""
    if message_id is None:
        return True
    bottom = _chat_bottom(chat_id, thread_id)
    if bottom is None:
        return True
    try:
        return int(message_id) >= int(bottom)
    except (TypeError, ValueError):
        return True


class _OwnerGate:
    """Re-entrant per-window-owner lock (A never waits for B).

    Only the same ``(chat, user, topic)`` operations serialise, so a slow
    checkout for one participant cannot block another participant's menu.
    """

    def __init__(self) -> None:
        self._locks: dict[tuple[int, int, int | None], asyncio.Lock] = {}
        self._holders: dict[tuple[int, int, int | None], object] = {}

    def _lock_for(self, key) -> asyncio.Lock:
        lock = self._locks.get(key)
        if lock is None:
            lock = asyncio.Lock()
            self._locks[key] = lock
        return lock

    @contextlib.asynccontextmanager
    async def hold(self, chat_id, user_id, thread_id):
        try:
            key = (int(chat_id), int(user_id),
                   int(thread_id) if thread_id is not None else None)
        except (TypeError, ValueError):
            yield
            return
        task = asyncio.current_task()
        if task is not None and self._holders.get(key) is task:
            yield
            return
        lock = self._lock_for(key)
        await lock.acquire()
        self._holders[key] = task
        try:
            yield
        finally:
            self._holders.pop(key, None)
            lock.release()

    def clear(self) -> None:
        self._locks.clear()
        self._holders.clear()


_OWNER_GATE = _OwnerGate()


#: One-field correction stage -> formal field id understood by the intake.
_EDIT_STAGES = {
    "awaiting_edit_target": "target",
    "awaiting_edit_duration": "duration",
    "awaiting_edit_action": "action",
    "awaiting_edit_proposal": "proposal",
}

#: Stages of an open draft that a later L1 turn of the same product continues
#: instead of starting a second intake (the established parameters stay).
_CONTINUABLE_STAGES = frozenset({
    "awaiting_description", "awaiting_clarification", "awaiting_duration",
    PANEL_TIER_WAIT_STAGE, "awaiting_image", *_EDIT_STAGES,
})

#: Stages in which a duration/action edit callback is the live question.  A
#: callback on an older card after a target rejection (``awaiting_edit_target``)
#: is stale and must not rebuild a preview for the rejected participant.
_INTAKE_DURATION_CALLBACK_STAGES = frozenset({
    "intake_preview", "intake_fields", "awaiting_edit_duration",
})
_INTAKE_ACTION_CALLBACK_STAGES = frozenset({
    "intake_preview", "intake_fields", "awaiting_edit_action",
})

class PanelUnavailable(Exception):
    """Магазин/каталог недоступен; текст уже человеческий."""


@dataclass(frozen=True)
class SendOutcome:
    """Why a checkout message was or was not delivered.

    ``revision_conflict`` is a legitimate concurrent save of the same draft
    (for example the user typed a description while the first prompt was in
    flight); it must not cancel the draft.  ``superseded`` is a confirmed
    replacement by another checkout.  ``transport_error`` is a Telegram/network
    failure.
    """

    ok: bool
    reason: str = ""

    def __bool__(self) -> bool:
        return self.ok


def _delivery_outcome(session: panel.PanelSession,
                      ok: bool) -> SendOutcome:
    """Classify a render/send failure from the current durable state."""
    if ok:
        return SendOutcome(True, "sent")
    fresh = _sessions.by_token_any(session.token)
    active = _sessions.get(session.chat_id, session.user_id)
    if fresh is None or (fresh.superseded
                         and fresh.stage not in _TERMINAL_DRAFT_STAGES) \
            or (active is not None and active.token != session.token):
        return SendOutcome(False, "superseded")
    return SendOutcome(False, "transport_error")


def _is_store_busy(exc: BaseException) -> bool:
    """True only for a transient SQLite writer-lock error.

    The panel draft store is written from a worker thread; this classifier
    covers the residual case after ``busy_timeout``.  It must not turn a real
    storage/schema defect into "try again".
    """
    text = str(exc).lower()
    return ("database is locked" in text
            or "database table is locked" in text
            or "database is busy" in text)


def _intake_failure_text(exc: BaseException) -> str:
    if _is_store_busy(exc):
        return "Сейчас не получается сохранить оформление. Попробуй ещё раз."
    return ("Не удалось подготовить оформление. Параметры сохранены — "
            "попробуй ещё раз.")


async def _reply_intake_failure(message, exc: BaseException) -> None:
    logger.warning("[shop-panel] intake storage failure", exc_info=True)
    await _reply(message, _intake_failure_text(exc))


async def _persist_intake_request(message, *, user_id: int, chat_id: int,
                                  product, text: str,
                                  duration_seconds: int | None,
                                  established: Mapping | None) -> bool:
    """Best-effort durable persistence after a panel-draft create failure.

    The durable intake session is a different store from the panel draft.  If
    it accepts the request, the next turn can reattach to the same session id
    instead of asking the user to re-enter the original goal.
    """
    intake = _get_intake()
    if intake is None:
        return False
    try:
        await intake.describe(
            user_id=int(user_id), chat_id=int(chat_id),
            product_key=product.value, text=text,
            reply=_reply_target(message), session_id="",
            duration_seconds=duration_seconds, established=established,
            thread_id=_thread_id_of(message),
            entities=getattr(message, "entities", None))
        return True
    except Exception:      # noqa: BLE001 — persistence is best effort
        logger.warning("[shop-panel] intake persistence after create failure "
                       "failed", exc_info=True)
        return False


def setup_shop_panel(service: ShopPaymentService,
                     *, store=None, llm=None) -> None:
    """Wire the panel service, the durable draft store and the reaction client.

    The panel does not classify a purchase: the model's L1 plan carries
    ``request_kind``/``service_id`` and the moderation intent lane of an
    already-started order lives in ``handlers.shop_votes``. ``store`` is the
    restart-safe checkout-draft store (interface lifecycle); ``llm`` is only
    the optional outcome-reaction client. Both may be absent so unit callers
    keep a plain in-memory panel.
    """
    global _panel_service, _sessions, _natural_llm
    _panel_service = service
    _cancel_all_tier_wait_wakes()
    _sessions = store if store is not None else panel.SessionStore()
    provider = getattr(_sessions, "set_window_ttl_provider", None)
    if callable(provider):
        provider(resolve_panel_window_ttl)
    session_provider = getattr(_sessions, "set_session_ttl_provider", None)
    if callable(session_provider):
        session_provider(resolve_panel_session_ttl)
    _natural_llm = llm
    # A restart loses no durable warning: re-arm the one-shot wake for every
    # delivered, unresolved wait.  Past deadlines fire immediately.
    reader = getattr(_sessions, "warned_tier_waits", None)
    if callable(reader):
        try:
            for waiting in reader():
                wait = waiting.tier_wait or {}
                epoch = wait.get("deadline_epoch")
                if epoch:
                    _schedule_tier_wait_wake(
                        waiting.token,
                        datetime.fromtimestamp(int(epoch), timezone.utc))
        except Exception:      # noqa: BLE001 — startup stays usable
            logger.info("[shop-panel] tier wait re-arm skipped", exc_info=True)
    _schedule_next_window_wake()
    try:
        loop = asyncio.get_running_loop()
        reader = getattr(_sessions, "next_delivery_deadline", None)
        nxt = reader(_store_now()) if callable(reader) else None
        if nxt is not None and nxt <= _store_now():
            loop.create_task(sweep_shop_windows(now=_store_now()))
    except Exception:      # noqa: BLE001 — startup stays usable
        pass


def get_shop_panel_service() -> ShopPaymentService | None:
    return _panel_service or get_shop_service()


async def command_available(chat_id=None, viewer_user_id=None):
    """Canonical /shop gate: panel handler requires the shop service."""
    if get_shop_panel_service() is None:
        return False, "shop_service_unavailable", "shop_service_not_initialized"
    return True, "", ""


def reset_shop_panel_state() -> None:
    """Тестовый/сервисный сброс короткоживущих сессий и поверхностей."""
    global _natural_llm
    _cancel_all_tier_wait_wakes()
    _cancel_window_sweep_wake()
    _sessions.clear()
    _ACTIVE_SURFACES.clear()
    _CHAT_LAST_MESSAGE.clear()
    _OWNER_GATE.clear()
    _store_clear_checkout_processing()
    _natural_llm = None


def _get_intake():
    """Общий semantic intake lane; панель не дублирует парсер/опрос."""
    try:
        from handlers.shop_votes import get_shop_intake
        return get_shop_intake()
    except Exception:      # noqa: BLE001 — lane отсутствует = честный отказ
        return None


# ── MODERATION-INDEPENDENT-REQUEST-01 ─────────────────────────────────────
#: Terminal draft/intake states are not an open request and must not be shown
#: to L1 as one.
_CHECKOUT_TERMINAL_STAGES = frozenset({
    "cancelled", "done", "expired", "intake_error",
})
_CHECKOUT_TERMINAL_INTAKE = frozenset({
    "cancelled", "expired", "purchased",
})


def _checkout_intent_fields(intent) -> dict:
    """Read established fields from the one durable intent shape.

    Flat keys and nested ``params`` are the same effective request; only
    values the checkout actually established are returned.  No text or action
    is inferred from the current message here.
    """
    if not isinstance(intent, Mapping):
        return {}
    fields: dict = {}
    params = intent.get("params")
    if isinstance(params, Mapping):
        fields.update({key: value for key, value in params.items()
                       if value not in (None, "", False, 0, {}, [])})
    for key in ("capability", "action", "duration_seconds", "indefinite",
                "target_user_id", "target_username", "target_label"):
        value = intent.get(key)
        if value not in (None, "", False, 0, {}, []):
            fields[key] = value
    return fields


def _checkout_product_key(value) -> ProductKey | None:
    if isinstance(value, ProductKey):
        return value
    try:
        return ProductKey(str(value or ""))
    except (TypeError, ValueError):
        return None


def _checkout_canonical_question(stage: str, product) -> str:
    """Canonical question the shop actually asked for this product/stage."""
    if stage == "awaiting_image":
        return panel.IMAGE_PROMPT_UI
    if stage == "awaiting_description":
        key = _checkout_product_key(product)
        if key is not None:
            prompt = str(panel.PROMPT_UI.get(key, "") or "").strip()
            if prompt:
                return prompt
    return ""


def _checkout_stage_purpose(stage: str, product) -> str:
    canonical = _checkout_canonical_question(stage, product)
    if canonical:
        return canonical
    return _PENDING_STAGE_PURPOSE.get(stage, "")


def _checkout_plan_service_id(product: str) -> str:
    """Natural service_id the L1 plan can name for this open product.

    Products present in ``NATURAL_PRODUCTS`` keep their canonical id
    (including ``personality_vote`` and ``avatar``).  The executor still binds
    ``relation=continue|edit`` to the actual open product, so an older/alias
    personality-way id (``personality``) keeps working through the same
    ``managed_service`` relation contract.  A non-natural product without a
    personality binding hint returns an empty hint instead of inventing an
    invalid id.
    """
    value = str(product or "").strip()
    if value in NATURAL_PRODUCT_VALUES:
        return value
    key = _checkout_product_key(value)
    if key in PERSONALITY_PRODUCTS:
        return ProductKey.PERSONALITY.value
    return ""


def _checkout_relation_guidance(product: str) -> str:
    service_id = _checkout_plan_service_id(product)
    service_part = f', service_id="{service_id}"' if service_id else ""
    return ("У этого покупателя прямо сейчас активно открытое оформление: "
            "бот ждёт ответ на вопрос выше. Если текущее сообщение по смыслу "
            "является ответом на этот вопрос или дополняет оформление (даже "
            "если оно сформулировано как описание желаемого поведения, роли "
            "или обычная просьба), это продолжение того же оформления: "
            "выбери action=\"reply\", request_kind=\"managed_service\""
            f"{service_part}, service_params.relation=\"continue\" "
            "(или \"edit\" при исправлении уже указанного) — не выбирай "
            "для такого ответа request_kind=\"ordinary\" или обычную "
            "реакцию/реплику Writer. Если сообщение прямо отвечает на вопрос "
            "оформления, но по смыслу не даёт пригодных для него данных "
            "(бессвязно, шутка вместо ответа, противоречие или совсем не по "
            "вопросу) и при этом не является новой просьбой, отменой или "
            "обычной перепиской — всё равно выбери request_kind=\"managed_service\""
            f"{service_part}, service_params.relation=\"continue\" и "
            "service_action=\"unusable\"; не додумывай смысл за пользователя "
            "и не добавляй такой текст в description (если из текста нельзя "
            "понять конкретный характер, действие, участника или срок — это "
            "unusable). Сервер сам кратко переспросит, а после нескольких "
            "таких ответов подряд корректно завершит это оформление. Только "
            "если сообщение не отвечает на заданный вопрос и не меняет "
            "параметры оформления (посторонняя тема, реплика или новая "
            "просьба) — relation=\"new\" и обычный ответ; открытое "
            "оформление тогда не меняй.")


def open_checkout_summary(chat_id: int, user_id: int, *,
                          thread_id: int | None = None) -> str:
    """Read-only scoped summary of this buyer's open checkout for L1.

    Source of truth is the existing panel draft + durable intake
    ``session_view``.  If the panel draft is gone after a restart, the same
    durable open session is read directly.  No writes, no second registry, no
    phrase matching; the model decides relation from factual state + meaning.
    ``thread_id`` scopes both the panel draft and the durable fallback to the
    event's forum topic (``None`` is the non-forum/General scope), so a
    checkout opened in another topic is never shown as this topic's state.
    """
    try:
        intake = _get_intake()
        session = _sessions.get(int(chat_id), int(user_id))
        if session is not None and not _session_thread_scope_ok(
                thread_id, session):
            session = None
        durable = None
        product = ""
        stage = ""
        intake_id = ""
        if session is not None:
            stage = str(getattr(session, "stage", "") or "")
            if stage in _CHECKOUT_TERMINAL_STAGES:
                return ""
            product = str(getattr(getattr(session, "product_key", None),
                                  "value", "") or "")
            intake_id = str(getattr(session, "intake_session_id", "") or "")
        else:
            if intake is None:
                return ""
            getter = getattr(intake, "latest_open_session", None)
            if not callable(getter):
                return ""
            durable = getter(user_id=int(user_id), chat_id=int(chat_id),
                             product_key=None, thread_id=thread_id)
            if durable is None:
                return ""
            stage = str(getattr(durable, "state", "") or "")
            if stage in _CHECKOUT_TERMINAL_STAGES:
                return ""
            product = str(getattr(durable, "product_key", "") or "")
            intake_id = str(getattr(durable, "session_id", "") or "")
        view = None
        snapshot = None
        if intake is not None and intake_id:
            try:
                view = intake.session_view(
                    user_id=int(user_id), chat_id=int(chat_id),
                    session_id=intake_id)
            except Exception:      # noqa: BLE001 — context is best effort
                view = None
            try:
                snapshot = intake.session_snapshot(
                    user_id=int(user_id), chat_id=int(chat_id),
                    session_id=intake_id)
            except Exception:      # noqa: BLE001 — context is best effort
                snapshot = None
        if view is not None and str(getattr(view, "status", "") or "") \
                in _CHECKOUT_TERMINAL_INTAKE:
            return ""
        preview = (dict(getattr(view, "preview", None) or {})
                   if view is not None else {})
        intent = preview.get("intent")
        if not isinstance(intent, Mapping) and snapshot is not None:
            intent = getattr(snapshot, "intent", None)
        fields = _checkout_intent_fields(intent)
        action = str(preview.get("action")
                     or fields.get("capability")
                     or fields.get("action") or "").strip()
        target = str(preview.get("target") or "").strip()
        username = str(fields.get("target_username") or "").strip().lstrip("@")
        label = str(fields.get("target_label") or "").strip()
        if not target:
            if username and label and label != username:
                target = f"@{username} ({label})"
            elif username:
                target = f"@{username}"
            elif label:
                target = label
            elif fields.get("target_user_id") is not None:
                target = str(fields.get("target_user_id"))
        duration = preview.get("duration_seconds")
        if duration is None:
            duration = fields.get("duration_seconds")
        if duration is None:
            duration = getattr(session or durable, "duration_seconds", None)
        question = str(getattr(view, "question", "") or "") \
            if view is not None else str(
                getattr(durable, "question", "") or "")
        missing = tuple(getattr(view, "missing", ()) or ()) \
            if view is not None else tuple(
                getattr(durable, "missing", ()) or ())
        lines = [f"Стадия: {stage}"
                 + (f" (оформление: {getattr(view, 'status', '')})"
                    if view is not None
                    and getattr(view, "status", "") else "")]
        if product:
            lines.append(f"услуга: {product}")
        if action:
            lines.append(f"Действие: {action}")
        if target:
            lines.append(f"Участник: {target}")
        if bool(fields.get("indefinite")):
            lines.append("Срок: бессрочно")
        elif duration is not None:
            try:
                duration_value = int(duration)
            except (TypeError, ValueError):
                duration_value = 0
            if duration_value > 0:
                lines.append(f"Срок: {duration_value} с")
        if question:
            lines.append(f"Текущий вопрос: {question}")
        # The actual question the shop asked is the canonical product prompt
        # (for example «Напиши обычным сообщением, каким я должен стать.»),
        # not a task-specific placeholder, so L1 sees what the answer means.
        canonical_question = ""
        if not question:
            canonical_question = _checkout_canonical_question(stage, product)
            if canonical_question:
                lines.append(f"Вопрос бота: {canonical_question}")
        # Panel stage purpose is factual data for generic stages that do not
        # have a canonical product prompt; it never replaces the real prompt.
        purpose = (_checkout_stage_purpose(stage, product)
                   if session is not None and not question
                   and not canonical_question else "")
        if purpose and stage != "awaiting_description":
            lines.append(f"Бот ждёт: {purpose}")
        if missing:
            lines.append("Не хватает: " + ", ".join(
                str(item) for item in missing))
        if session is not None:
            attempts = _clarify_guard_count(session)
            if attempts:
                lines.append(f"Безуспешных ответов подряд: {attempts} из "
                             f"{MAX_CLARIFY_FAILURES}")
        if len(lines) <= 1:
            return ""
        if product:
            lines.append(_checkout_relation_guidance(product))
        return ("Фактическое состояние открытого оформления этого "
                "покупателя; relation определяется по нему и смыслу "
                "текущего сообщения.\n" + "\n".join(lines))
    except Exception:      # noqa: BLE001 — context must never break the turn
        logger.warning("[shop-panel] open checkout summary failed | chat=%s",
                       chat_id, exc_info=True)
        return ""


_CHECKOUT_CHOICE_STAGE = "awaiting_checkout_choice"
_CHECKOUT_CHOICE_APPLYING_STAGE = "checkout_choice_applying"
_CHECKOUT_CHOICE_KEY = "_checkout_choice"
_INTAKE_RETRY_KEY = "_intake_retry"


def _drop_intake_retry_marker(session: panel.PanelSession) -> None:
    """Abandon a pending failed correction at an owning transition."""
    if not isinstance(getattr(session, "reply_target", None), Mapping):
        return
    reply_target = dict(session.reply_target)
    if _INTAKE_RETRY_KEY not in reply_target:
        return
    reply_target.pop(_INTAKE_RETRY_KEY, None)
    session.reply_target = reply_target or None


def _checkout_choice_pending(params, *, product: ProductKey,
                             description: str, raw_seconds: int | None,
                             old_intake_id: str,
                             old_established: Mapping,
                             old_revision: int) -> dict:
    """Everything needed to apply the attempted correction to one order."""
    return {
        "old_intake_id": str(old_intake_id or ""),
        "old_intake_revision": int(old_revision or 0),
        "product": product.value,
        "duration_seconds": raw_seconds,
        "description": str(description or ""),
        "action": str(getattr(params, "action", "") or ""),
        "target_username": str(getattr(params, "target_username", "") or ""),
        "target_label": str(getattr(params, "target_label", "") or ""),
        "target_ref": str(getattr(params, "target_ref", "") or ""),
        "old_target_username": str(
            old_established.get("target_username") or ""),
        "indefinite": bool(getattr(params, "indefinite", False)),
        "schedule": (dict(getattr(params, "schedule", None))
                     if isinstance(getattr(params, "schedule", None), Mapping)
                     else None),
        "match_media": str(getattr(params, "match_media", "") or ""),
        "cadence": getattr(params, "cadence", None),
        "effect_duration_seconds": getattr(
            params, "effect_duration_seconds", None),
    }


def _checkout_choice_established(pending: Mapping, *,
                                 include_target: bool = False) -> dict:
    out = {}
    for key in ("action", "duration_seconds", "indefinite", "schedule",
                "match_media", "cadence", "effect_duration_seconds"):
        value = pending.get(key)
        if key == "duration_seconds":
            if value is not None:
                out[key] = value
            continue
        if value not in (None, "", False, 0, {}, []):
            out[key] = value
    # A same-target action correction keeps the already verified target in
    # the durable intake; it must not be re-resolved from a username.  Only a
    # genuinely different named participant is passed as a new target.
    old_target = str(pending.get("old_target_username") or "").strip().lstrip("@").lower()
    new_target = str(pending.get("target_username") or "").strip().lstrip("@").lower()
    if include_target or (new_target and new_target != old_target):
        for key in ("target_username", "target_label", "target_ref"):
            value = pending.get(key)
            if value not in (None, "", False, 0, {}, []):
                out[key] = value
    return out


def _checkout_action_text(action: str) -> str:
    try:
        from services.shop_moderation_intent import capability_action_text
        return capability_action_text(str(action or ""))
    except Exception:      # noqa: BLE001 — display fallback only
        return str(action or "")


def _checkout_choice_view(session: panel.PanelSession,
                          old_view, pending: Mapping) -> panel.PanelView:
    old_text = ""
    if old_view is not None:
        old_text = str(getattr(old_view, "text", "")
                       or getattr(old_view, "question", "") or "").strip()
    if not old_text:
        old_text = "сохранённое оформление"
    new_action = _checkout_action_text(str(pending.get("action") or ""))
    target = str(pending.get("target_username")
                 or pending.get("target_label") or "").strip().lstrip("@")
    new_line = new_action
    if target:
        new_line += f" · @{target}"
    text = ("Уже открыто оформление:\n" + old_text
            + "\n\nНовый запрос меняет его: " + new_line + "."
            + "\n\nИсправить открытое оформление или начать отдельное?")
    rows = (
        (panel.PanelButton(
            "Изменить открытое",
            f"{panel.PANEL_CALLBACK_PREFIX}:ire:{session.token}"),),
        (panel.PanelButton(
            "Создать отдельное",
            f"{panel.PANEL_CALLBACK_PREFIX}:irn:{session.token}"),),
        (panel.PanelButton(
            "Оставить как есть",
            f"{panel.PANEL_CALLBACK_PREFIX}:r:{session.token}"),),
    )
    return panel.PanelView(text, rows)


def _intake_failure_view(session: panel.PanelSession,
                         outcome) -> panel.PanelView:
    """Technical re-parse failure: explicit failure, old order preserved.

    The old proposal/question is shown as preserved material, never as a
    successful new card.  There is deliberately no confirm button here: the
    buyer must retry the correction or explicitly return to the old preview.
    """
    preview = dict(getattr(outcome, "preview", None) or {})
    old_text = str(preview.get("conditions")
                   or getattr(outcome, "question", "") or "").strip()
    text = "Не удалось применить изменение. Прежнее оформление сохранено."
    if old_text:
        text += "\n\n" + old_text
    text += "\n\nПовтори изменение одним сообщением или вернись к сохранённому."
    rows = ((
        panel.PanelButton(
            "Вернуться к оформлению",
            f"{panel.PANEL_CALLBACK_PREFIX}:r:{session.token}"),
    ),)
    return panel.PanelView(text, rows)


def _open_checkout_capability(previous, *, user_id: int, chat_id: int,
                              product: ProductKey,
                              thread_id: int | None) -> str:
    """The capability established by the currently open checkout, if any.

    Reads only the same durable intake snapshot the checkout itself uses.  A
    missing panel draft falls back to the scoped durable open session, exactly
    like the summary/choice paths; no new state or classifier is introduced.
    """
    intake = _get_intake()
    if intake is None:
        return ""
    snapshot = None
    session_id = str(getattr(previous, "intake_session_id", "") or "")
    if session_id:
        try:
            snapshot = intake.session_snapshot(
                user_id=int(user_id), chat_id=int(chat_id),
                session_id=session_id)
        except Exception:      # noqa: BLE001 — a read miss is not a target
            snapshot = None
    if snapshot is None:
        try:
            snapshot = intake.latest_open_session(
                user_id=int(user_id), chat_id=int(chat_id),
                product_key=product.value, thread_id=thread_id)
        except Exception:      # noqa: BLE001 — a read miss is not a target
            snapshot = None
    fields = _checkout_intent_fields(getattr(snapshot, "intent", None))
    return _canonical_checkout_action(fields.get("capability")
                                      or fields.get("action") or "")


def _is_reverse_checkout_request(previous, params, *, user_id: int,
                                 chat_id: int, product: ProductKey,
                                 thread_id: int | None) -> bool:
    """Whether this turn asks for the opposite action of the open checkout.

    A reverse action is a distinct order by the product's own capability
    model (each direction has its own pricing and vote lifecycle), so it is
    never applied as an edit of the open order's action field.  The old order
    stays untouched and the normal independent-checkout path takes over.
    """
    if product not in INTAKE_PRODUCTS:
        return False
    stage = str(getattr(previous, "stage", "")) if previous is not None else ""
    if stage in (_CHECKOUT_CHOICE_STAGE, _CHECKOUT_CHOICE_APPLYING_STAGE):
        # The explicit edit-vs-new choice (and its in-flight apply) owns this
        # turn.  That stage is not a continuable field editor: a reverse turn
        # leaves it through the ordinary new-order path below, never through
        # the open order's action field.
        return False
    action = str(getattr(params, "action", "") or "").strip().lower()
    if not action:
        return False
    capability = _open_checkout_capability(
        previous, user_id=user_id, chat_id=chat_id, product=product,
        thread_id=thread_id)
    return _is_reverse_action(capability, action)


def _material_checkout_mismatch(established: Mapping, params) -> bool:
    """True only for a materially different action/target.

    A duration/term change is an edit of the same service.  A different
    action or a different named participant is exactly the ambiguous case
    where the model's ``relation=edit`` alone cannot say whether the user is
    correcting the open order or starting another one.  Existing state makes
    the choice explicit; no word/action-equivalence classifier is used.
    """
    old_action = str(established.get("capability")
                     or established.get("action") or "").strip().lower()
    new_action = str(getattr(params, "action", "") or "").strip().lower()
    if old_action and new_action and old_action != new_action:
        return True
    old_user = str(established.get("target_username")
                   or "").strip().lstrip("@").lower()
    new_user = str(getattr(params, "target_username", "")
                   or "").strip().lstrip("@").lower()
    if old_user and new_user:
        return old_user != new_user
    old_label = str(established.get("target_label")
                    or "").strip().lower()
    new_label = str(getattr(params, "target_label", "") or "").strip().lower()
    return bool(old_label and new_label and old_label != new_label)


async def _present_checkout_choice(message, session, *,
                                   product: ProductKey, params,
                                   description: str,
                                   raw_seconds: int | None,
                                   old_intake_id: str,
                                   old_established: Mapping,
                                   old_revision: int,
                                   old_view) -> bool:
    """Show a specific edit-vs-new choice without mutating the old order."""
    pending = _checkout_choice_pending(
        params, product=product, description=description,
        raw_seconds=raw_seconds, old_intake_id=old_intake_id,
        old_established=old_established, old_revision=old_revision)
    if session is None:
        try:
            session = await _sessions.run_async(
                "create", chat_id=_source_chat_id(message),
                user_id=int(message.from_user.id), product_key=product,
                duration_seconds=raw_seconds,
                stage=_CHECKOUT_CHOICE_STAGE,
                panel_message_id=getattr(message, "message_id", None),
                thread_id=_thread_id_of(message))
        except Exception:      # noqa: BLE001 — keep the old order untouched
            logger.warning("[shop-panel] choice draft create failed",
                           exc_info=True)
            await _reply(message, "Не удалось показать выбор. Повтори "
                                  "просьбу одним сообщением.")
            return True
        session.intake_session_id = str(old_intake_id or "")
    else:
        session.stage = _CHECKOUT_CHOICE_STAGE
        if old_intake_id:
            session.intake_session_id = str(old_intake_id)
    reply_target = dict(session.reply_target or {})
    reply_target[_CHECKOUT_CHOICE_KEY] = pending
    session.reply_target = reply_target
    if await _sessions.run_async("save", session) is None:
        await _reply(message, "Не удалось показать выбор. Повтори просьбу "
                              "одним сообщением.")
        return True
    view = _checkout_choice_view(session, old_view, pending)
    ok = await _edit_session_message(message, session, view)
    if not ok:
        await _reply(message, "Не удалось показать выбор. Открой /shop, "
                              "чтобы продолжить.")
    return True


async def _handle_checkout_choice(callback, raw: str) -> None:
    """Apply the explicit edit/new choice for a restored or current preview."""
    parts = str(raw or "").split(":")
    if (len(parts) != 3
            or parts[0] != panel.PANEL_CALLBACK_PREFIX
            or parts[1] not in ("ire", "irn")):
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    token = parts[2]
    if not re.fullmatch(r"[0-9a-f]{8,32}", token):
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    message = getattr(callback, "message", None)
    user = getattr(callback, "from_user", None)
    chat = getattr(message, "chat", None) if message is not None else None
    if message is None or user is None or chat is None:
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    user_id = int(user.id)
    chat_id = _source_chat_id(callback)
    session = _sessions.by_token(token, chat_id, user_id)
    current = _sessions.get(chat_id, user_id)
    # Owner/chat is checked by by_token; stage, superseded, active-token and
    # old-intake revision are the formal freshness guards for every choice
    # action.  A stale replay must not create/supersede anything.
    if (session is None or session.superseded
            or current is None or current.token != token
            or session.stage != _CHECKOUT_CHOICE_STAGE):
        await _answer(callback, "Выбор устарел. Открой /shop заново.",
                      alert=True)
        return
    pending = None
    if isinstance(session.reply_target, Mapping):
        pending = session.reply_target.get(_CHECKOUT_CHOICE_KEY)
    if not isinstance(pending, Mapping):
        await _answer(callback, "Выбор устарел. Открой /shop заново.",
                      alert=True)
        return
    old_id = str(pending.get("old_intake_id") or "")
    old_revision = int(pending.get("old_intake_revision") or 0)
    intake = _get_intake()
    old_snapshot = None
    if intake is not None and old_id:
        try:
            old_snapshot = intake.session_snapshot(
                user_id=user_id, chat_id=chat_id, session_id=old_id)
        except Exception:      # noqa: BLE001 — stale choice
            old_snapshot = None
    if (old_snapshot is None
            or str(getattr(old_snapshot, "state", "") or "")
            not in ("preview", "collecting")
            or int(getattr(old_snapshot, "revision", 0) or 0) != old_revision):
        await _answer(callback, "Выбор устарел. Открой /shop заново.",
                      alert=True)
        return
    if parts[1] == "ire":
        session.intake_session_id = old_id
        session.stage = "awaiting_description"
        # The durable intake already owns the verified target; do not pass an
        # empty ReplyTarget reconstructed from the choice payload.
        session.reply_target = None
        # CAS: a concurrent/replayed edit loses here and mutates nothing.
        if await _sessions.run_async("save", session) is None:
            await _answer(callback, "Выбор устарел. Открой /shop заново.",
                          alert=True)
            return
        await _answer(callback)
        await _handle_intake_describe(
            message, session, str(pending.get("description") or ""),
            established=_checkout_choice_established(pending),
            replace_proposal=True, expected_revision=old_revision,
            consume_retry=True)
        return
    # irn: claim the choice once, then start the independent order.  The old
    # intake stays untouched; a replay/parallel click loses the CAS.
    previous_stage = session.stage
    session.stage = _CHECKOUT_CHOICE_APPLYING_STAGE
    if await _sessions.run_async("save", session) is None:
        await _answer(callback, "Выбор устарел. Открой /shop заново.",
                      alert=True)
        return
    product = _natural_product(str(pending.get("product") or ""))
    if product is None:
        session.stage = previous_stage
        await _sessions.run_async("save", session)
        await _answer(callback, "Услуга больше недоступна.", alert=True)
        return
    try:
        new_session = await _sessions.run_async(
            "create", chat_id=chat_id, user_id=user_id,
            product_key=product,
            duration_seconds=pending.get("duration_seconds"),
            stage="awaiting_description",
            panel_message_id=getattr(message, "message_id", None),
            thread_id=_thread_id_of(callback))
    except Exception:      # noqa: BLE001 — old order remains untouched
        logger.warning("[shop-panel] choice new-order create failed",
                       exc_info=True)
        session.stage = previous_stage
        await _sessions.run_async("save", session)
        await _answer(callback, "Не удалось открыть новое оформление. "
                                "Повтори позже.", alert=True)
        return
    await _answer(callback)
    await _handle_intake_describe(
        message, new_session, str(pending.get("description") or ""),
        established=_checkout_choice_established(
            pending, include_target=True))


def _reply_target(message: types.Message):
    reply = getattr(message, "reply_to_message", None)
    if reply is None:
        return None
    user = getattr(reply, "from_user", None)
    name = " ".join(filter(None, [
        str(getattr(user, "first_name", "") or ""),
        str(getattr(user, "last_name", "") or "")])).strip()
    # Forwarded authorship, a channel post or an anonymous admin does not
    # attest a personal Telegram user id in this source group.
    untrusted = bool(
        getattr(reply, "sender_chat", None) is not None
        or getattr(reply, "forward_origin", None) is not None
        or getattr(reply, "forward_from", None) is not None
        or getattr(reply, "forward_from_chat", None) is not None
        or getattr(reply, "is_automatic_forward", False))
    try:
        from services.shop_moderation_intent import ReplyTarget
    except Exception:      # noqa: BLE001
        return None
    return ReplyTarget(
        user_id=(int(user.id) if user is not None
                 and getattr(user, "id", None) and not untrusted else None),
        username=("" if untrusted else str(getattr(user, "username", "") or "")),
        name=("" if untrusted else name),
        message_id=int(getattr(reply, "message_id", 0) or 0) or None,
        message_date=(int(reply.date.timestamp())
                      if getattr(reply, "date", None) is not None
                      and callable(getattr(reply.date, "timestamp", None))
                      else None),
        thread_id=(int(getattr(reply, "message_thread_id", 0) or 0) or None),
        is_bot=bool(getattr(user, "is_bot", False)))


# ---------------------------------------------------------------------------
# filters
# ---------------------------------------------------------------------------
def _is_bare_shop(message: types.Message) -> bool:
    return panel.is_bare_shop_command(getattr(message, "text", None))


def _message_body_text(message) -> str:
    """Own message text, or its caption for a media message (text first)."""
    for attr in ("text", "caption"):
        value = getattr(message, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _session_awaits_media(session) -> bool:
    """True when the planner's formal clarification asks for media."""
    if session is None:
        return False
    if getattr(session, "product_key", None) is not ProductKey.TASK:
        return False
    if str(getattr(session, "stage", "") or "") != "awaiting_clarification":
        return False
    return panel.clarification_parameter(session) == "media"


def _clarification_answer_hint(session) -> str:
    if _session_awaits_media(session):
        return "Пришли нужное фото или напиши, какое медиа имеешь в виду."
    if panel.clarification_parameter(session) in (
            "addressee", "target", "event_author"):
        return "Выбери участника из списка или напиши @username."
    return "Ответь обычным сообщением."


MAX_CLARIFY_FAILURES = 3


def _clarification_question_text(session: panel.PanelSession) -> str:
    """The concrete question the buyer must answer next (no phrase matching)."""
    stage = str(getattr(session, "stage", "") or "")
    if stage == "awaiting_clarification":
        error = panel.session_task_plan_error(session) or {}
        question = str(error.get("question") or "").strip()
        if question:
            return question
    if stage == "awaiting_image":
        return panel.IMAGE_PROMPT_UI
    if stage in ("awaiting_description",):
        key = getattr(session, "product_key", None)
        prompt = str(panel.PROMPT_UI.get(key, "") or "").strip()
        if prompt:
            return prompt
        if key is not None:
            spec = shop_catalog.PRODUCT_SPECS.get(key)
            if spec is not None and getattr(spec, "how_to", ""):
                return str(spec.how_to)
    if stage in _EDIT_STAGES:
        try:
            view = panel.intake_edit_prompt_view(session, _EDIT_STAGES[stage])
            lines = [line.strip() for line in panel.plain_text(view.text).splitlines()
                     if line.strip()]
            if lines:
                return lines[-1]
        except Exception:      # noqa: BLE001 — fallback below
            pass
    if stage == "awaiting_duration":
        return "Выбери срок кнопкой или напиши его обычным сообщением."
    if stage in (PANEL_TIER_WAIT_STAGE,):
        return "Выбери подходящий срок кнопкой или напиши его обычным сообщением."
    return "Опиши, что нужно оформить, обычным сообщением или нажми «Отмена»."


def _clarify_guard_key(session: panel.PanelSession) -> str:
    stage = str(getattr(session, "stage", "") or "")
    product = str(getattr(getattr(session, "product_key", None),
                          "value", "") or "")
    detail = ""
    if stage == "awaiting_clarification":
        error = panel.session_task_plan_error(session) or {}
        detail = f"{error.get('parameter') or ''}|{error.get('question') or ''}"
    elif stage in _EDIT_STAGES:
        detail = str(_EDIT_STAGES.get(stage) or "")
    return f"{stage}|{product}|{detail}"


def _clarify_guard_count(session: panel.PanelSession) -> int:
    guard = getattr(session, "clarify_guard", None)
    if not isinstance(guard, Mapping):
        return 0
    if str(guard.get("key") or "") != _clarify_guard_key(session):
        return 0
    try:
        return max(0, int(guard.get("count") or 0))
    except (TypeError, ValueError):
        return 0


def _reset_clarify_guard(session: panel.PanelSession) -> None:
    if getattr(session, "clarify_guard", None):
        session.clarify_guard = None


def _reset_task_role_selections(session: panel.PanelSession) -> None:
    """Discard role choices bound to a previous request text edition."""
    if getattr(session, "task_addressee_user_id", None) is not None:
        session.task_addressee_user_id = None
    if getattr(session, "task_author_user_id", None) is not None:
        session.task_author_user_id = None


async def _touch_session_activity(session: panel.PanelSession | None) -> bool:
    """Renew the checkout wait only for this buyer's meaningful action."""
    if session is None:
        return False
    toucher = getattr(_sessions, "touch_activity", None)
    if not callable(toucher):
        return True
    try:
        expires = await _sessions.run_async("touch_activity", session.token)
    except Exception:      # noqa: BLE001 — store read/write stays best effort
        logger.info("[shop-panel] activity touch failed | token=%s",
                    session.token, exc_info=True)
        return True
    if expires is None:
        return False
    session.expires_at = expires
    try:
        deadline = _store_now() + resolve_panel_window_ttl(session.chat_id)
        await window_delivery.refresh_delivery_deadline(
            _sessions, _session_logical(session), deadline)
        _schedule_window_wake(deadline)
    except Exception:      # noqa: BLE001 — UI deadline refresh is best effort
        logger.info("[shop-panel] delivery deadline refresh failed",
                    exc_info=True)
    return True


async def _note_clarify_failure(message, session: panel.PanelSession
                                ) -> str:
    """Handle one semantically unusable/no-progress answer to the same question.

    Returns ``reask`` / ``cancelled`` / ``stale`` / ``busy``.  It never
    extends the waiting deadline and never uses a phrase dictionary: the model
    decided the answer is unusable, this only enforces bounded dialog repair
    (up to three attempts on the same question, then a graceful terminal end).
    """
    fresh = _sessions.by_token(session.token, session.chat_id,
                               session.user_id)
    if fresh is None or fresh.superseded or fresh.stage in (
            "expired", "cancelled", "done"):
        return "stale"
    session = fresh
    key = _clarify_guard_key(session)
    previous = getattr(session, "clarify_guard", None)
    prior_count = 0
    if isinstance(previous, Mapping)             and str(previous.get("key") or "") == key:
        try:
            prior_count = max(0, int(previous.get("count") or 0))
        except (TypeError, ValueError):
            prior_count = 0
    count = prior_count + 1
    if count >= MAX_CLARIFY_FAILURES:
        status, payload = await _cancel_checkout_session(
            session, user_id=int(session.user_id),
            chat_id=int(session.chat_id))
        if status == "cancelled":
            text = ("Не удалось разобрать ответы. Оформление отменено. "
                    "Начать заново: /shop.")
            await _discard_session_window(
                _bot_of(message), payload, panel.PanelView(text))
            await _reply(message, text)
            return "cancelled"
        if status == "done":
            await _reply(message, "Заказ уже оформлен. Он в «Моих покупках».")
            return "busy"
        await _reply(message, "Не получилось продолжить оформление. "
                              "Проверь текущее окно или открой /shop.")
        return "busy"
    session.clarify_guard = {"key": key, "count": count}
    if await _sessions.run_async("save", session) is None:
        return "stale"
    question = _clarification_question_text(session)
    prefix = ("Пока не получается разобрать ответ."
              if count >= 2 else "Не получилось использовать этот ответ.")
    await _reply(message, f"{prefix} {question}")
    return "reask"


#: In-flight checkout turns (Direct L1 / semantic compile) protected from the
#: clarification timeout while a real model/external call is running.  This is
#: a process-local crash lease, never a user goal/task budget; a restart clears
#: it and the sweep completes expired sessions instead of reactivating them.
CHECKOUT_PROCESSING_LEASE_SECONDS = 900


def _begin_checkout_processing(session: panel.PanelSession | None) -> str:
    if session is None:
        return ""
    token = str(session.token)
    until = _store_now() + timedelta(
        seconds=CHECKOUT_PROCESSING_LEASE_SECONDS)
    _store_begin_checkout_processing(token, until)
    return token


def _finish_checkout_processing(token: str | None = None) -> None:
    _store_finish_checkout_processing(token)


def _active_checkout_processing(moment: datetime) -> set[str]:
    return _store_active_checkout_processing(moment)


async def _save_pending_transition(
        session: panel.PanelSession, *, expect_stage: str,
        touch_activity: bool = True) -> panel.PanelSession | None:
    """CAS-save one buyer continuation, retrying on a same-draft send save.

    A panel send that was already awaiting Telegram can persist its
    ``session_message_id`` while the buyer's answer is in progress.  A losing
    CAS is not a new checkout; when the same owner/token is still in the same
    awaited stage, re-apply the answer to the fresh revision and save once.
    """
    saved = await _sessions.run_async(
        "save", session, touch_activity=touch_activity)
    if saved is not None:
        return saved
    fresh = _sessions.by_token(session.token, session.chat_id,
                               session.user_id)
    active = _sessions.get(session.chat_id, session.user_id)
    if fresh is None or fresh.superseded or fresh.stage != expect_stage \
            or active is None or active.token != session.token:
        return None
    for name in ("description", "image_file_id", "stage", "content_required",
                 "content_confirmed", "duration_seconds", "tier_id",
                 "tariff_deadline_epoch", "clarify_guard", "preview_text",
                 "reply_target", "task_plan_state", "media_refs",
                 "task_addressee_user_id", "task_author_user_id",
                 "observer_text", "window_lost",
                 "window_revoked", "tier_wait"):
        if hasattr(session, name):
            setattr(fresh, name, getattr(session, name))
    return await _sessions.run_async(
        "save", fresh, touch_activity=touch_activity)


def _has_pending_session(message: types.Message) -> bool:
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        return False
    session = _active_session_for_message(message)
    if session is None:
        return False
    if session.stage not in ("awaiting_description", "awaiting_image",
                             *_EDIT_STAGES, "awaiting_clarification"):
        return False
    text = _message_body_text(message)
    if text.startswith("/"):
        return False
    # Same acceptance rule the handler uses: an open draft must not swallow a
    # new independent turn before L1 sees it.
    if not _pending_session_accepts_text(message, session):
        return False
    if session.stage == "awaiting_image":
        return _extract_image_file_id(message) is not None
    if _session_awaits_media(session):
        return bool(text) or _extract_image_file_id(message) is not None
    return bool(text)


# ---------------------------------------------------------------------------
# durable draft resolution
# ---------------------------------------------------------------------------
def _lookup_any(token: str | None):
    if not token:
        return None
    getter = getattr(_sessions, "by_token_any", None)
    if callable(getter):
        return getter(token)
    # Fallback for an older in-memory store object.
    for session in getattr(_sessions, "_items", {}).values():
        if session.token == token:
            return session
    return None


def _owned_session(token: str | None, chat_id: int, user_id: int):
    """Return (session, status) where status is missing/foreign/ok."""
    session = _lookup_any(token)
    if session is None:
        return None, "missing"
    if (int(session.chat_id) != int(chat_id)
            or int(session.user_id) != int(user_id)):
        return session, "foreign"
    return session, "ok"


async def _show_superseded(callback, session) -> None:
    rendered = await _edit_message(callback.message,
                                   panel.superseded_view(session),
                                   allow_resend=False)
    if not rendered:
        await _close_session_surface(_bot_of(callback), session)
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    await _answer(callback, "Оформление сохранено. Нажми «Продолжить».")


async def _show_expired(callback, session) -> None:
    rendered = await _edit_message(callback.message, panel.expired_view(session),
                                   allow_resend=False)
    if not rendered:
        await _close_session_surface(_bot_of(callback), session)
        await _answer(callback, "Оформление отменено: не было ответа. "
                                "Открой /shop заново.", alert=True)
        return
    await _answer(callback, "Оформление отменено: не было ответа. "
                            "Открой /shop заново.")


async def _show_cancelled(callback) -> None:
    rendered = await _edit_message(callback.message,
                                   panel.cancelled_session_view(),
                                   allow_resend=False)
    if not rendered:
        await _answer(callback, "Оформление уже отменено.", alert=True)
        return
    await _answer(callback, "Оформление уже отменено.")


def _owned_order(service: ShopPaymentService, order_id: str | None,
                 user_id: int, chat_id: int):
    """Order lookup used by both status cards; owner/chat checked."""
    if not order_id:
        return None
    try:
        order = service.orders.store.get(order_id)
    except Exception:      # noqa: BLE001
        return None
    if order is None or int(order.buyer_user_id) != int(user_id):
        return None
    allowed = {int(value) for value in (order.chat_id, order.origin_chat_id)
               if value is not None}
    if (allowed and int(chat_id) not in allowed
            and int(chat_id) != int(user_id)):
        return None
    return order


def _released_checkout(order, product_key) -> bool:
    """True for a cancelled attempt of this draft that never carried a fact.

    A failed checkout cancels its own order before any invoice/authorization
    exists, and that id can never be resumed. The next confirm is the next
    generation; a paid, invoiced or authorized order is never skipped.
    """
    if order is None or order.product_key != product_key:
        return False
    if order.status is not OrderStatus.CANCELLED:
        return False
    return order.payment is None and not invoice_sent(order) \
        and not getattr(order, "invoice_link", None)


async def _show_done_order(callback, service, session) -> None:
    order = _owned_order(service, session.order_id,
                         session.user_id, session.chat_id)
    replaced = (_replaced_orders(service, [order]).get(order.order_id)
                if order is not None else None)
    view = (panel.order_card_view(
        order, late_refund_state=_late_refund_state(service, order),
        replaced_at=replaced, chat_id=_order_chat_id(order, session.chat_id),
        now=_now())
        if order is not None else panel.cancelled_session_view())
    rendered = await _edit_message(callback.message, view, allow_resend=False)
    if not rendered:
        await _answer(callback, "Заказ уже оформлен. Открой «Мои покупки».",
                      alert=True)
        return
    await _answer(callback, "Заказ уже оформлен. Открой «Мои покупки».")


# ---------------------------------------------------------------------------
# live state assembly (SHOP-DYNAMIC-PANEL-01)
# ---------------------------------------------------------------------------
def _now() -> datetime:
    """Single clock seam for live remaining-time/recency rendering."""
    return datetime.now(timezone.utc)


def _order_in_chat(order, chat_id: int) -> bool:
    allowed = {int(value) for value in
               (getattr(order, "chat_id", None),
                getattr(order, "origin_chat_id", None))
               if value is not None}
    return int(chat_id) in allowed


def _chat_orders(service, chat_id: int) -> list:
    """Durable chat orders, newest first; no technical id is rendered."""
    store = getattr(getattr(service, "orders", None), "store", None)
    reader = getattr(store, "list_by_chat", None)
    try:
        if callable(reader):
            return list(reader(int(chat_id)))
        # Test double without the chat read: filter the durable journal.
        all_orders = getattr(store, "list_all", None)
        if callable(all_orders):
            return [order for order in all_orders()
                    if _order_in_chat(order, chat_id)]
    except Exception:      # noqa: BLE001 — panel stays readable without it
        logger.warning("[shop-panel] chat orders read failed", exc_info=True)
    return []


def _late_refund_states(service, orders) -> dict[str, str]:
    """Ledger status for late payments and refunds of displaced purchases."""
    store = getattr(getattr(service, "orders", None), "store", None)
    return panel.late_refund_states_for(store, orders)


def _late_refund_state(service, order) -> str | None:
    if order is None:
        return None
    return _late_refund_states(service, [order]).get(str(order.order_id))


def _order_chat_id(order, fallback: int | None = None) -> int | None:
    for candidate in (getattr(order, "chat_id", None),
                      getattr(order, "origin_chat_id", None)):
        if candidate is not None:
            try:
                return int(candidate)
            except (TypeError, ValueError):
                continue
    return int(fallback) if fallback is not None else None


def _vote_store():
    try:
        from handlers.shop_votes import get_shop_intake, get_shop_lifecycle
    except Exception:      # noqa: BLE001 — votes unavailable = no vote rows
        return None
    store = getattr(get_shop_lifecycle(), "store", None)
    if store is None:
        intake = get_shop_intake()
        store = getattr(intake, "store", None) or getattr(
            intake, "_store", None)
    return store


def _votes_for_orders(orders) -> dict[str, object]:
    """Latest durable vote row per order, regardless of chat scope.

    The active-services surface is personal and spans chats, so reading only
    the callback chat's open votes would miss another chat's poll.  The rows
    are keyed by the user's own order ids; an unreadable store returns an
    empty map and the surface stays honest without inventing a deadline.
    """
    ids = [str(order.order_id) for order in orders or ()]
    if not ids:
        return {}
    store = _vote_store()
    if store is None:
        return {}
    try:
        batch = getattr(store, "latest_for_orders", None)
        if callable(batch):
            return dict(batch(ids) or {})
        list_for_order = getattr(store, "list_for_order", None)
        if not callable(list_for_order):
            return {}
        out: dict[str, object] = {}
        for order_id in ids:
            records = list(list_for_order(order_id) or ())
            if records:
                out[order_id] = records[-1]
        return out
    except Exception:      # noqa: BLE001 — unknown vote state is not invented
        logger.info("[shop-panel] order vote state read failed", exc_info=True)
        return {}


def _open_votes(chat_id: int) -> tuple:
    store = _vote_store()
    reader = getattr(store, "open_for_scope", None)
    if not callable(reader):
        return ()
    try:
        records = list(reader(f"chat:{int(chat_id)}"))
        records += list(reader("global"))
    except Exception:      # noqa: BLE001 — no vote state = no vote rows
        logger.info("[shop-panel] vote state read failed", exc_info=True)
        return ()
    unique: list = []
    seen: set[str] = set()
    for record in records:
        vote_id = str(getattr(record, "vote_id", "") or "")
        if not vote_id or vote_id in seen:
            continue
        seen.add(vote_id)
        unique.append(record)
    return tuple(unique)


def _slot_holders(views) -> dict[str, str]:
    """Claim holder per product from the server-computed conflict view."""
    holders: dict[str, str] = {}
    for view in views:
        for offer in view.offers:
            conflict = getattr(offer, "conflict", None)
            holder = str(getattr(conflict, "holder_order_id", "") or "")
            if holder:
                holders[view.product.key.value] = holder
                break
    return holders


def _replaced_orders(service, orders) -> dict[str, datetime]:
    """Old order id → confirmed displacement moment (durable replacement rows).

    This is the authoritative replacement signal for history: a replaced
    service must appear there immediately and never later become "Выполнено".
    """
    store = getattr(getattr(service, "orders", None), "store", None)
    return panel.replacement_moments_for(store, orders)


def _source_chat_info(source) -> tuple[int | None, str]:
    message = getattr(source, "message", None) or source
    chat = getattr(message, "chat", None) if message is not None else None
    if chat is None:
        return None, ""
    try:
        chat_id = _source_chat_id(source) or None
    except (AttributeError, TypeError, ValueError):
        chat_id = None
    title = _target_chat_label(source) or ""
    return chat_id, str(title).strip()


async def _chat_titles(bot, chat_ids, *, source=None) -> dict[int, str]:
    """Best-effort human titles for personal obligations across chats."""
    ids = set()
    for value in chat_ids or ():
        if value is None:
            continue
        try:
            ids.add(int(value))
        except (TypeError, ValueError):
            continue
    labels: dict[int, str] = {}
    source_id, source_title = _source_chat_info(source)
    if source_id is not None and source_id in ids and source_title:
        labels[source_id] = source_title
    if bot is None:
        return labels
    for chat_id in sorted(ids):
        if chat_id in labels:
            continue
        try:
            chat = await bot.get_chat(chat_id)
        except Exception:      # noqa: BLE001 — scope fact falls back honestly
            continue
        title = str(getattr(chat, "title", "") or "").strip()
        if not title:
            title = " ".join(filter(None, [
                str(getattr(chat, "first_name", "") or ""),
                str(getattr(chat, "last_name", "") or "")])).strip()
        if not title:
            title = str(getattr(chat, "username", "") or "").strip()
        if title:
            labels[chat_id] = title
    return labels


async def _member_names(bot, chat_id: int,
                        user_ids) -> dict[int, str]:
    """Human initiator labels; a failed lookup never becomes a numeric id."""
    names: dict[int, str] = {}
    if bot is None:
        return names
    for user_id in sorted({int(value) for value in user_ids
                           if value is not None}):
        try:
            member = await bot.get_chat_member(
                chat_id=int(chat_id), user_id=user_id)
        except Exception:      # noqa: BLE001 — fallback label is used
            continue
        user = getattr(member, "user", None)
        name = " ".join(filter(None, [
            str(getattr(user, "first_name", "") or ""),
            str(getattr(user, "last_name", "") or "")])).strip()
        if not name:
            name = str(getattr(user, "username", "") or "").strip()
        if name:
            names[user_id] = name
    return names


async def _load_live(service, views, bot, user_id: int,
                     chat_id: int, *, full: bool = False,
                     source=None) -> panel.PanelLive:
    """Assemble live state.

    ``full`` lifts the presentation sample cap for a single product card: the
    card must never inherit a wrong state from the truncated main-panel sample.
    """
    orders = _chat_orders(service, chat_id)
    live_ids = await _live_effect_ids(orders)
    votes = _open_votes(chat_id)
    holders = _slot_holders(views)
    replaced = _replaced_orders(service, orders)
    moment = _now()
    sample = max(1, len(orders)) if full else 8
    recent_sample = (max(1, len(orders)) if full
                     else panel.RECENT_SAMPLE_LIMIT)
    chat_ids = {_order_chat_id(order, chat_id) for order in orders}
    chat_labels = await _chat_titles(bot, chat_ids, source=source)
    kwargs = dict(
        live_order_ids=live_ids, votes=votes, slot_holders=holders,
        replaced_at=replaced,
        late_refund_states=_late_refund_states(service, orders),
        chat_labels=chat_labels,
        viewer_user_id=user_id, now=moment,
        limit=sample, recent_limit=recent_sample)
    state = panel.live_state(orders, **kwargs)
    user_ids = {entry.user_id for entry in
                (*state.active, *state.in_process, *state.recent)}
    names = await _member_names(bot, chat_id, user_ids)
    if names:
        state = panel.live_state(orders, names=names, **kwargs)
    return state


# ---------------------------------------------------------------------------
# command
# ---------------------------------------------------------------------------
def _start_shop_payload(message) -> str | None:
    text = str(getattr(message, "text", "") or "").strip()
    if not text.startswith("/"):
        return None
    parts = text.split(maxsplit=1)
    head = parts[0].split("@", 1)[0].lower()
    if head != "/start":
        return None
    return parts[1].strip() if len(parts) > 1 else ""


def _is_shop_start(message) -> bool:
    chat = getattr(message, "chat", None)
    if chat is None or str(getattr(chat, "type", "")) != "private":
        return False
    payload = _start_shop_payload(message)
    if payload is None:
        return False
    return payload.lower() == "shop" or payload.lower().startswith("shop_")


def _raw_event_chat_id(target) -> int:
    message = (getattr(target, "message", None)
               if _is_callback_like(target) else target)
    chat = getattr(message, "chat", None)
    try:
        return int(getattr(chat, "id", 0) or 0)
    except (TypeError, ValueError):
        return 0


async def _private_neutral(message, text: str) -> None:
    bot = _bot_of(message)
    user = getattr(message, "from_user", None)
    if bot is None or user is None:
        return
    # Explicit DM-started paths only; a group event must never silently open
    # or write into the private chat here.
    if _raw_event_chat_id(message) < 0:
        return
    try:
        await bot.send_message(chat_id=int(user.id), text=text)
    except Exception:      # noqa: BLE001
        pass


async def _resume_session_in_private(message, session) -> bool:
    service = get_shop_panel_service()
    if service is None:
        await _private_neutral(message, "Магазин временно недоступен.")
        return False
    if session.stage == "preview":
        return bool(await _render_session_preview_outcome(
            message, session, mention=False))
    if session.stage == "awaiting_duration":
        return bool(await _send_duration_choice_outcome(message, session))
    if session.stage == "awaiting_content_confirm":
        return bool(await _edit_session_message(
            message, session, panel.content_confirm_view(session)))
    intake = _get_intake()
    if (session.product_key in INTAKE_PRODUCTS
            and session.intake_session_id and intake is not None):
        try:
            outcome = intake.session_view(
                user_id=session.user_id, chat_id=session.chat_id,
                session_id=session.intake_session_id)
        except Exception:      # noqa: BLE001
            outcome = None
        if outcome is not None:
            return bool(await _edit_session_message(
                message, session, panel.intake_view(session, outcome)))
    return bool(await _edit_session_message(
        message, session, panel.prompt_view(session)))


def _session_link_valid(session, *, user_id: int,
                        source_chat_id: int | None = None,
                        source_thread_id: int | None = None) -> bool:
    if session is None:
        return False
    if int(getattr(session, "user_id", 0) or 0) != int(user_id):
        return False
    if bool(getattr(session, "superseded", False)):
        return False
    stage = str(getattr(session, "stage", "") or "")
    if stage in ("done", "cancelled", "expired"):
        return False
    deadline = (session.expires_at if session.expires_at is not None
                else _session_deadline(session))
    if deadline is not None and deadline <= _store_now():
        return False
    if source_chat_id is not None \
            and int(session.chat_id) != int(source_chat_id):
        return False
    if _thread_id_or_none(getattr(session, "thread_id", None)) \
            != _thread_id_or_none(source_thread_id):
        return False
    return True


def _link_usable(link, user_id: int) -> bool:
    if link is None:
        return False
    if int(link.owner_user_id) != int(user_id):
        return False
    if link.consumed_at is not None:
        return False
    if link.expires_at is not None and link.expires_at <= _store_now():
        return False
    return True


async def _reissue_owner_link(message, *, user_id: int, source_chat_id: int,
                              source_thread_id: int | None,
                              session_token: str = "",
                              generation: int = 1) -> None:
    """Offer a fresh owner-only key after a post-consume delivery failure."""
    if _raw_event_chat_id(message) < 0:
        return
    # Reuse an already-created active key for the same exact draft (a
    # private-send failure may create one before this retry) instead of
    # accumulating duplicate continuation links.
    active_getter = getattr(_sessions, "active_links", None)
    link = None
    if callable(active_getter):
        try:
            existing_links = await asyncio.to_thread(
                active_getter, int(user_id), _store_now())
        except Exception:      # noqa: BLE001
            existing_links = ()
        for item in existing_links or ():
            if (str(item.session_token or "") == str(session_token or "")
                    and int(item.source_chat_id) == int(source_chat_id)
                    and _thread_id_or_none(item.source_thread_id)
                    == _thread_id_or_none(source_thread_id)):
                link = item
                break
    if link is None:
        link = await window_delivery.create_link(
            _sessions, owner_user_id=int(user_id),
            source_chat_id=int(source_chat_id),
            source_thread_id=source_thread_id,
            session_token=str(session_token or ""),
            generation=max(1, int(generation or 1)))
    if link is None:
        await _private_neutral(
            message, "Не удалось открыть оформление. Открой /shop заново.")
        return
    bot = _bot_of(message)
    if bot is None:
        return
    url = await window_delivery.deep_link(bot, link.token)
    keyboard = None
    if url:
        try:
            keyboard = InlineKeyboardMarkup(inline_keyboard=[[
                InlineKeyboardButton(text="Продолжить оформление", url=url)]])
        except Exception:      # noqa: BLE001
            keyboard = None
    kwargs = {"chat_id": int(user_id),
              "text": "Не удалось показать оформление. Нажми, чтобы "
                      "повторить."}
    if keyboard is not None:
        kwargs["reply_markup"] = keyboard
    try:
        await bot.send_message(**kwargs)
    except Exception:      # noqa: BLE001
        await _private_neutral(
            message, "Не удалось открыть оформление. Открой /shop заново.")


async def _send_private_chooser(message, *, user_id: int, entries) -> bool:
    bot = _bot_of(message)
    if bot is None or _raw_event_chat_id(message) < 0:
        return False
    labels: list[tuple[str, str]] = []
    used: dict[str, int] = {}
    for entry in entries:
        session = entry.get("session")
        chat_id = int(entry.get("source_chat_id") or 0)
        thread_id = entry.get("source_thread_id")
        title = ""
        try:
            chat = await bot.get_chat(chat_id)
            title = str(getattr(chat, "title", "") or
                        getattr(chat, "first_name", "") or
                        getattr(chat, "username", "") or "").strip()
        except Exception:      # noqa: BLE001 — label falls back to id-free text
            title = ""
        if not title:
            title = "Группа"
        where = title[:32]
        if thread_id is not None:
            where += f" · тема {int(thread_id)}"
        if session is not None:
            where += f" · {panel.product_label(session.product_key)}"
            token = str(session.token or "")
        else:
            token = ""
        label = where[:52]
        base = label
        count = used.get(base.casefold(), 0) + 1
        used[base.casefold()] = count
        if count > 1:
            label = f"{base[:46]} #{count}"
        if token:
            labels.append((label, f"{panel.PANEL_CALLBACK_PREFIX}:pk:{token}"))
    rows: list[list[Any]] = []
    for label, data in labels:
        rows.append([InlineKeyboardButton(
            text=label[:64], callback_data=data)])
    if not rows:
        return False
    rows.append([InlineKeyboardButton(
        text="Отмена", callback_data=f"{panel.PANEL_CALLBACK_PREFIX}:close")])
    keyboard = InlineKeyboardMarkup(inline_keyboard=rows)
    try:
        await bot.send_message(
            chat_id=int(user_id),
            text="Открыто несколько оформлений. Выбери нужное:",
            reply_markup=keyboard)
        return True
    except Exception:      # noqa: BLE001
        return False


async def _private_start_contexts(user_id: int) -> list[dict]:
    now = _store_now()
    entries: list[dict] = []
    seen: set[tuple[str, str]] = set()
    links = ()
    getter = getattr(_sessions, "active_links", None)
    if callable(getter):
        try:
            links = await asyncio.to_thread(getter, int(user_id), now)
        except Exception:      # noqa: BLE001
            links = ()
    for link in links or ():
        if not _link_usable(link, int(user_id)):
            continue
        session = None
        if link.session_token:
            session = await _sessions_call(
                "by_token_any", str(link.session_token))
            if not _session_link_valid(
                    session, user_id=int(user_id),
                    source_chat_id=int(link.source_chat_id),
                    source_thread_id=link.source_thread_id):
                continue
            key = ("s", str(session.token))
        else:
            key = ("l", str(link.token))
        if key in seen:
            continue
        seen.add(key)
        entries.append({
            "session": session, "link": link,
            "source_chat_id": int(link.source_chat_id),
            "source_thread_id": link.source_thread_id})
    sessions = ()
    getter2 = getattr(_sessions, "active_sessions_for_user", None)
    if callable(getter2):
        try:
            sessions = await asyncio.to_thread(getter2, int(user_id), now)
        except Exception:      # noqa: BLE001
            sessions = ()
    for session in sessions or ():
        if not _session_link_valid(
                session, user_id=int(user_id),
                source_chat_id=int(session.chat_id),
                source_thread_id=getattr(session, "thread_id", None)):
            continue
        key = ("s", str(session.token))
        if key in seen:
            continue
        seen.add(key)
        entries.append({
            "session": session, "link": None,
            "source_chat_id": int(session.chat_id),
            "source_thread_id": getattr(session, "thread_id", None)})
    return entries


async def _resume_with_retry(message, *, user_id: int, session, link=None) -> bool:
    if session is not None:
        try:
            message._shop_source_chat_id = int(session.chat_id)
            message._shop_source_thread_id = session.thread_id
            message._shop_force_private = True
        except Exception:      # noqa: BLE001
            pass
        existing = _owner_delivery_for(_session_logical(session))
        if existing is not None and existing.transport != "private":
            await window_delivery.retire_delivery(
                _sessions, _bot_of(message), existing, delete_now=True)
        ok = await _resume_session_in_private(message, session)
        if ok:
            await _clear_public_hint(
                _bot_of(message), chat_id=int(session.chat_id),
                user_id=int(user_id),
                thread_id=getattr(session, "thread_id", None))
        else:
            await _reissue_owner_link(
                message, user_id=int(user_id),
                source_chat_id=int(session.chat_id),
                source_thread_id=session.thread_id,
                session_token=str(session.token),
                generation=int(getattr(link, "generation", 1) or 1) + 1)
        return bool(ok)
    if link is not None:
        try:
            message._shop_source_chat_id = int(link.source_chat_id)
            message._shop_source_thread_id = link.source_thread_id
            message._shop_force_private = True
        except Exception:      # noqa: BLE001
            pass
    return False


@shop_panel_router.message(Command("start"), _is_shop_start)
async def shop_start_command(message: types.Message) -> None:
    """Redeem an opaque private continuation link after /start."""
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None or int(getattr(chat, "id", 0) or 0) <= 0:
        return
    user_id = int(user.id)
    payload = str(_start_shop_payload(message) or "").strip()
    token = payload[len("shop_"):] if payload.lower().startswith("shop_") \
        else ""
    if token:
        link = await window_delivery.lookup_link(_sessions, token)
        if not _link_usable(link, int(user_id)):
            # Foreign/invalid/expired key: no content, no consumption.
            await _private_neutral(
                message, "Ссылка недействительна или истекла. Открой /shop "
                         "в личке со мной.")
            return
        session = None
        if link.session_token:
            session = await _sessions_call(
                "by_token_any", str(link.session_token))
            if not _session_link_valid(
                    session, user_id=int(user_id),
                    source_chat_id=int(link.source_chat_id),
                    source_thread_id=link.source_thread_id):
                # Validate owner/session/group/topic BEFORE consuming.
                await _private_neutral(
                    message, "Оформление уже недоступно. Открой /shop заново.")
                return
        consumed = await window_delivery.consume_link(
            _sessions, token, owner_user_id=int(user_id))
        if consumed is None:
            await _private_neutral(
                message, "Ссылка недействительна или истекла.")
            return
        link = consumed
        if session is not None:
            await _resume_with_retry(
                message, user_id=int(user_id), session=session, link=link)
            return
        if link.source_chat_id:
            try:
                message._shop_source_chat_id = int(link.source_chat_id)
                message._shop_source_thread_id = link.source_thread_id
                message._shop_force_private = True
            except Exception:      # noqa: BLE001
                pass
        await open_shop_panel(message)
        return
    contexts = await _private_start_contexts(int(user_id))
    if len(contexts) > 1:
        if await _send_private_chooser(
                message, user_id=int(user_id), entries=contexts):
            return
        await _private_neutral(
            message, "Открыто несколько оформлений. Открой /shop заново.")
        return
    if len(contexts) == 1:
        entry = contexts[0]
        link = entry.get("link")
        if link is not None:
            consumed = await window_delivery.consume_link(
                _sessions, link.token, owner_user_id=int(user_id))
            if consumed is None:
                await _private_neutral(
                    message, "Ссылка недействительна или истекла.")
                return
            link = consumed
        session = entry.get("session")
        if session is not None:
            await _resume_with_retry(
                message, user_id=int(user_id), session=session, link=link)
            return
        src_chat = entry.get("source_chat_id")
        if src_chat:
            try:
                message._shop_source_chat_id = int(src_chat)
                message._shop_source_thread_id = entry.get("source_thread_id")
                message._shop_force_private = True
            except Exception:      # noqa: BLE001
                pass
    # No active checkout: open a fresh unlinked shop entry.
    await open_shop_panel(message)


def _thread_id_or_none(value):
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


@shop_panel_router.message(Command("shop"), _is_bare_shop)
async def shop_panel_command(message: types.Message) -> None:
    await open_shop_panel(message)


async def open_shop_panel(message: types.Message) -> None:
    """Открыть/обновить единственное личное окно магазина пользователя."""
    await _bind_event_delivery(message)
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        await _reply(message, "Не удалось определить чат магазина.")
        return
    user_id = int(user.id)
    chat_id = _source_chat_id(message)
    thread_id = _thread_id_of(message)
    async with _OWNER_GATE.hold(chat_id, user_id, thread_id):
        # The /shop command is itself the newest message: the menu belongs
        # below it, not on an older card above it.
        _note_chat_message(chat_id, thread_id,
                           getattr(message, "message_id", None))
        service = get_shop_panel_service()
        try:
            views = await _load_views(service, user_id, chat_id)
        except PanelUnavailable as exc:
            await _reply(message, str(exc))
            return
        # The main menu is a shared surface: it must not personalise another
        # participant's unpaid orders/finances.  Personal data lives in the
        # DM surfaces reached from «Мои покупки»/«Мои активные услуги».
        live = await _load_live(service, views, getattr(message, "bot", None),
                                None, chat_id, source=message)
        view = panel.home_view(views, showcase_url=_showcase_url(),
                               live=live, now=_now(),
                               bot_name=await _character_name(message),
                               chat_id=chat_id)
        draft = _sessions.get(chat_id, user_id)
        if draft is not None and draft.stage != "expired" \
                and draft.stage not in ("done", "cancelled") \
                and not _draft_has_visible_window(draft):
            view = panel.with_resume(view, draft.token)
        bot = _bot_of(message) or getattr(message, "bot", None)
        window = _main_window(chat_id, user_id, thread_id)
        delivered_id = None
        if window is not None:
            delivered_id = await _render_main_window(
                message, bot, chat_id, user_id, window.message_id, view)
            if delivered_id is not None:
                return
        sent_id, _prev = await _send_main_panel(
            message, bot, chat_id, user_id, view)


async def _foreign_binding_delivery(callback, user_id: int):
    """Detect a callback pointing at another user's real delivery binding."""
    message = getattr(callback, "message", None)
    if message is None:
        return None
    chat = getattr(message, "chat", None)
    chat_id = int(getattr(chat, "id", 0) or 0)
    eph = int(getattr(message, "ephemeral_message_id", 0) or 0)
    mid = int(getattr(message, "message_id", 0) or 0)
    lookup = getattr(_sessions, "delivery_by_event", None)
    if not callable(lookup):
        return None
    try:
        if eph:
            row = await asyncio.to_thread(
                lookup, delivery_chat_id=chat_id, ephemeral_message_id=eph,
                recipient_user_id=None)
        elif chat_id > 0 and mid:
            row = await asyncio.to_thread(
                lookup, delivery_chat_id=chat_id, telegram_message_id=mid,
                recipient_user_id=None)
        else:
            row = None
    except Exception:      # noqa: BLE001
        return None
    if row is None:
        return None
    if (row.recipient_role != "buyer"
            or int(row.owner_user_id) != int(user_id)):
        return row
    return None


def _history_rejection_message(history, user_id: int) -> str:
    if not history:
        return ""
    if any(row.recipient_role != "buyer" for row in history):
        return "Это копия для администратора."
    if any(int(row.owner_user_id) != int(user_id) for row in history):
        return "Это окно другого участника."
    return "Кнопка устарела. Открой /shop заново."


async def callback_delivery_rejection(callback, user_id: int) -> str:
    """Universal server-side delivery/deadline/revocation guard.

    Independent of whether an active delivery row still exists: active rows
    are checked for role/owner/deadline, and historical rows (deleted, revoked,
    cleaned-up) reject stale buttons for every store.
    """
    delivery = await _bind_event_delivery(callback)
    if delivery is not None:
        if delivery.recipient_role != "buyer":
            return "Это копия для администратора."
        if int(delivery.owner_user_id) != int(user_id):
            return "Это окно другого участника."
        if (delivery.expires_at is not None
                and delivery.expires_at <= _store_now()):
            return "Время окна истекло. Открой /shop заново."
        return ""
    try:
        history = await window_delivery.lookup_event_deliveries(
            _sessions, callback)
    except Exception:      # noqa: BLE001 — unreadable history stays unknown
        history = ()
    return _history_rejection_message(history, int(user_id))


# ---------------------------------------------------------------------------
# callbacks
# ---------------------------------------------------------------------------
async def _handle_pick_session(callback, user_id: int, token: str) -> None:
    """Open the owner-chosen private checkout from the disambiguation list."""
    session = await _sessions_call("by_token_any", str(token))
    if not _session_link_valid(
            session, user_id=int(user_id),
            source_chat_id=int(getattr(session, "chat_id", 0) or 0)
            if session is not None else None,
            source_thread_id=getattr(session, "thread_id", None)
            if session is not None else None):
        await _answer(callback, "Оформление уже недоступно.", alert=True)
        return
    # Consume a matching active continuation key only for this chosen draft.
    links = ()
    getter = getattr(_sessions, "active_links", None)
    if callable(getter):
        try:
            links = await asyncio.to_thread(
                getter, int(user_id), _store_now())
        except Exception:      # noqa: BLE001
            links = ()
    for link in links or ():
        if str(link.session_token or "") != str(session.token):
            continue
        if not _link_usable(link, int(user_id)):
            continue
        consumed = await window_delivery.consume_link(
            _sessions, link.token, owner_user_id=int(user_id))
        if consumed is None:
            await _answer(callback, "Ссылка уже использована. Открой /shop.",
                          alert=True)
            return
    message = getattr(callback, "message", None)
    for holder in (callback, message):
        if holder is None:
            continue
        try:
            holder._shop_source_chat_id = int(session.chat_id)
            holder._shop_source_thread_id = session.thread_id
            holder._shop_force_private = True
        except Exception:      # noqa: BLE001
            pass
    ok = await _resume_with_retry(
        callback, user_id=int(user_id), session=session)
    if ok:
        await _clear_public_hint(
            _bot_of(callback), chat_id=int(session.chat_id),
            user_id=int(user_id),
            thread_id=getattr(session, "thread_id", None))
        await _answer(callback)
        mid = int(getattr(message, "message_id", 0) or 0)
        bot = _bot_of(callback)
        chat = getattr(message, "chat", None)
        cid = int(getattr(chat, "id", 0) or 0)
        if mid > 0 and cid > 0 and bot is not None:
            if _delivery_scope_conflict(cid, mid):
                logger.info("[shop-panel] menu cleanup skipped: delivery "
                            "scope conflict | chat=%s | message=%s",
                            cid, mid)
            else:
                try:
                    await bot.delete_message(chat_id=cid, message_id=mid)
                except Exception:      # noqa: BLE001
                    pass
    else:
        await _answer(callback, "Не удалось открыть оформление.",
                      alert=True)


async def _handle_neutral_retry(callback, raw_data: str) -> None:
    """Re-open the same state from the neutral fallback button."""
    parts = str(raw_data or "").split(":", 2)
    token = parts[2] if len(parts) == 3 else ""
    user = getattr(callback, "from_user", None)
    message = getattr(callback, "message", None)
    chat = getattr(message, "chat", None) if message is not None else None
    if user is None or chat is None:
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    user_id = int(user.id)
    chat_id = int(getattr(chat, "id", 0) or 0)
    thread_id = _thread_id_of(callback)
    link = await window_delivery.lookup_link(_sessions, token)
    if link is not None and int(link.owner_user_id) != int(user_id):
        await _answer(callback, "Это меню другого участника. Открой своё "
                                "через /shop.", alert=True)
        return
    if link is None or not _link_usable(link, user_id):
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    if (int(link.source_chat_id) != chat_id
            or _thread_id_or_none(link.source_thread_id)
            != _thread_id_or_none(thread_id)):
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    session = None
    if link.session_token.startswith("intake:"):
        sid = link.session_token.split(":", 1)[1]
        intake = _get_intake()
        outcome = None
        if intake is not None and sid:
            try:
                outcome = intake.session_view(
                    user_id=user_id, chat_id=chat_id, session_id=sid)
            except Exception:      # noqa: BLE001 — expired/unreadable = stale
                outcome = None
        if outcome is None:
            await _answer(callback, "Оформление уже недоступно. Открой "
                                    "/shop заново.", alert=True)
            return
        if (getattr(outcome, "status", "") in ("cancelled", "expired")
                or not getattr(outcome, "session_id", "")):
            await _answer(callback, "Оформление уже недоступно. Открой "
                                    "/shop заново.", alert=True)
            return
        from handlers import shop_votes as _svh
        await _svh._send_outcome(callback, outcome)
        await _clear_public_hint(
            _bot_of(callback), chat_id=chat_id, user_id=user_id,
            thread_id=thread_id)
        await _answer(callback, "Оформление открыто.")
        return
    if link.session_token:
        session = await _sessions_call(
            "by_token_any", str(link.session_token))
        if not _session_link_valid(
                session, user_id=user_id, source_chat_id=chat_id,
                source_thread_id=thread_id):
            await _answer(callback, "Оформление уже недоступно. Открой "
                                    "/shop заново.", alert=True)
            return
    if session is not None:
        ok = await _resume_session_in_private(callback, session)
        if ok:
            await _clear_public_hint(
                _bot_of(callback), chat_id=chat_id, user_id=user_id,
                thread_id=thread_id)
            await _answer(callback)
        else:
            await _answer(callback, "Не получилось открыть меню здесь.",
                          alert=True)
        return
    service = get_shop_panel_service()
    if service is None:
        await _answer(callback, "Магазин временно недоступен.", alert=True)
        return
    ok = await _handle_home(callback, service, user_id, chat_id)
    if ok:
        await _clear_public_hint(
            _bot_of(callback), chat_id=chat_id, user_id=user_id,
            thread_id=thread_id)


@shop_panel_router.callback_query(
    F.data.startswith(panel.PANEL_CALLBACK_PREFIX + ":"))
async def shop_panel_callback(callback: types.CallbackQuery) -> None:
    raw_data = str(getattr(callback, "data", None) or "")
    if raw_data.startswith(panel.PANEL_CALLBACK_PREFIX + ":open:"):
        await _handle_neutral_retry(callback, raw_data)
        return
    early_delivery = await _bind_event_delivery(callback)
    if early_delivery is not None and early_delivery.recipient_role != "buyer":
        await _answer(callback, "Это копия для администратора.", alert=True)
        return
    _early_uid = getattr(getattr(callback, "from_user", None), "id", None)
    if _early_uid is not None:
        _foreign_row = await _foreign_binding_delivery(
            callback, int(_early_uid))
        if _foreign_row is not None:
            _msg = ("Это копия для администратора."
                    if _foreign_row.recipient_role != "buyer"
                    else "Это окно другого участника.")
            await _answer(callback, _msg, alert=True)
            return
        rejected = await callback_delivery_rejection(
            callback, int(_early_uid))
        if rejected:
            await _answer(callback, rejected, alert=True)
            return
    if raw_data.startswith(panel.PANEL_CALLBACK_PREFIX + ":ir"):
        # MODERATION-INDEPENDENT-REQUEST-01: the explicit edit-vs-new choice
        # for an ambiguous restored/current preview.  It is handled before the
        # generic parser so the existing callback grammar remains closed.
        await _handle_checkout_choice(callback, raw_data)
        return
    action = panel.parse_callback(raw_data)
    user = getattr(callback, "from_user", None)
    message = getattr(callback, "message", None)
    chat = getattr(message, "chat", None) if message is not None else None
    if action is None or user is None or message is None or chat is None:
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    service = get_shop_panel_service()
    if service is None:
        await _answer(callback, "Магазин временно недоступен.", alert=True)
        return
    user_id = int(user.id)
    _foreign_uid = user_id
    event_delivery = await _bind_event_delivery(callback)
    if event_delivery is not None:
        if event_delivery.recipient_role == "observer":
            await _answer(callback, "Это копия для администратора.",
                          alert=True)
            return
        if not _owns_this_chat_event(event_delivery, user_id):
            await _answer(callback, "Это окно другого участника.",
                          alert=True)
            return
        if (event_delivery.expires_at is not None
                and event_delivery.expires_at <= _store_now()):
            await _answer(callback, "Время окна истекло. Открой /shop "
                                    "заново.", alert=True)
            return
    elif _foreign_uid is not None:
        foreign_row = await _foreign_binding_delivery(
            callback, int(_foreign_uid))
        if foreign_row is not None:
            await _answer(callback, "Это окно другого участника.",
                          alert=True)
            return
    if event_delivery is None:
        # A callback from a deleted/revoked/expired delivery must stay stale
        # even though the active lookup no longer returns its row.
        try:
            history = await window_delivery.lookup_event_deliveries(
                _sessions, callback)
        except Exception:      # noqa: BLE001 — unreadable history stays unknown
            history = ()
        if history:
            _hist_uid = int(getattr(user, "id", 0) or 0)
            if any(row.recipient_role != "buyer"
                   or int(row.owner_user_id) != _hist_uid for row in history):
                msg = ("Это копия для администратора."
                       if any(row.recipient_role != "buyer" for row in history)
                       else "Это окно другого участника.")
                await _answer(callback, msg, alert=True)
                return
            await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                          alert=True)
            return
    if action.kind == "pick":
        await _handle_pick_session(callback, user_id, action.token)
        return
    chat_id = _source_chat_id(callback)
    if action.kind in _MAIN_WINDOW_ACTIONS:
        ownership = _window_ownership(callback, chat_id, user_id)
        if ownership == "foreign":
            await _answer(callback, "Это меню другого участника. Открой "
                                    "своё через /shop.", alert=True)
            return
        if ownership == "legacy":
            # A legacy/unregistered keyboard may only open a fresh own window;
            # it is never edited in place as if it belonged to this user.
            await _open_own_window_from_callback(
                callback, service, user_id, chat_id)
            return
    try:
        if action.kind in _SESSION_ACTIONS:
            session, status = _owned_session(action.token, chat_id, user_id)
            if status == "missing":
                await _answer(callback, "Кнопка устарела. Открой /shop "
                                        "заново.", alert=True)
                return
            if status == "foreign":
                await _answer(callback, "Это оформление другого участника.",
                              alert=True)
                return
            if (session.superseded
                    and session.stage not in _TERMINAL_DRAFT_STAGES
                    and action.kind not in _RECOVERY_ACTIONS):
                await _show_superseded(callback, session)
                return
            if session.stage == "expired":
                # Expiry is terminal for this checkout: every stale callback
                # (confirm/edit/duration/cancel/refresh/resume) explains the
                # ended checkout and never revives or mutates it.
                await _show_expired(callback, session)
                return
            _session_deadline_at = (
                session.expires_at
                if session.expires_at is not None
                else _session_deadline(
                    session, now=session.updated_at))
            if _session_deadline_at is not None \
                    and _session_deadline_at <= _store_now():
                await _answer(callback, "Время окна истекло. Открой /shop "
                                        "заново.", alert=True)
                return
            if getattr(session, "window_revoked", False) \
                    and event_delivery is None:
                await _answer(callback, "Кнопка устарела. Открой /shop "
                                        "заново.", alert=True)
                return
            if (session.stage == "cancelled"
                    and action.kind not in _RECOVERY_ACTIONS):
                await _show_cancelled(callback)
                return
            if action.kind not in _RECOVERY_ACTIONS:
                await _touch_session_activity(session)
                processing_token = _begin_checkout_processing(session)
    except Exception:      # noqa: BLE001 — draft store unavailable
        logger.warning("[shop-panel] draft lookup failed", exc_info=True)
        await _answer(callback, "Не получилось. Попробуй ещё раз.",
                      alert=True)
        return
    try:
        if action.kind == "home":
            await _handle_home(callback, service, user_id, chat_id)
        elif action.kind == "personality":
            await _handle_personality(callback, service, user_id, chat_id)
        elif action.kind == "product":
            await _handle_product(callback, service, user_id, chat_id,
                                  action.product_key)
        elif action.kind == "start":
            await _handle_start(callback, service, user_id, chat_id,
                                action.product_key, action.duration_seconds,
                                action.tier_id)
        elif action.kind == "confirm":
            await _handle_confirm(callback, service, user_id, chat_id,
                                  action.token, action.price_xtr,
                                  action.fingerprint)
        elif action.kind == "edit":
            await _handle_edit(callback, service, user_id, chat_id,
                               action.token)
        elif action.kind == "cancel_session":
            await _handle_cancel_session(callback, user_id, chat_id,
                                         action.token)
        elif action.kind == "content_confirm":
            await _handle_content_confirm(callback, service, user_id, chat_id,
                                          action.token)
        elif action.kind == "content_edit":
            await _handle_content_edit(callback, user_id, chat_id,
                                       action.token)
        elif action.kind == "content_cancel":
            await _handle_cancel_session(callback, user_id, chat_id,
                                         action.token)
        elif action.kind == "tier_wait":
            await _handle_tier_wait(callback, service, user_id, chat_id,
                                    action.token, action.duration_seconds,
                                    action.tier_id)
        elif action.kind == "duration":
            await _handle_duration(callback, service, user_id, chat_id,
                                   action.token, action.duration_seconds,
                                   action.tier_id)
        elif action.kind == "back":
            await _handle_back(callback, service, user_id, chat_id,
                               action.token)
        elif action.kind in ("resume", "refresh"):
            await _handle_recover(callback, service, user_id, chat_id,
                                  action.token)
        elif action.kind == "order_refresh":
            await _handle_order_refresh(callback, service, user_id, chat_id,
                                        action.order_id)
        elif action.kind == "intake_confirm":
            await _handle_intake_confirm(callback, service, user_id, chat_id,
                                         action.token, action.fingerprint)
        elif action.kind == "intake_edit":
            await _handle_intake_edit(callback, service, user_id, chat_id,
                                      action.token)
        elif action.kind == "intake_edit_field":
            await _handle_intake_edit_field(callback, user_id, chat_id,
                                            action.token, action.field)
        elif action.kind == "intake_edit_duration":
            await _handle_intake_edit_duration(
                callback, user_id, chat_id, action.token,
                action.duration_seconds, action.tier_id,
                revision=action.revision)
        elif action.kind == "intake_edit_action":
            await _handle_intake_edit_action(
                callback, user_id, chat_id, action.token, action.capability,
                revision=action.revision)
        elif action.kind == "intake_select_target":
            await _handle_intake_select_target(
                callback, user_id, chat_id, action.token,
                action.target_user_id, revision=action.revision)
        elif action.kind == "intake_term_mode":
            await _handle_intake_term_mode(
                callback, user_id, chat_id, action.token, action.term_mode,
                revision=action.revision)
        elif action.kind == "task_select_target":
            await _handle_task_select_target(
                callback, user_id, chat_id, action.token,
                action.target_user_id)
        elif action.kind == "intake_cancel":
            await _handle_intake_cancel(callback, user_id, chat_id,
                                        action.token)
        elif action.kind in ("balance", "bal"):
            await _handle_balance(callback, service, user_id, chat_id)
        elif action.kind == "status":
            await _handle_status(callback, service, user_id, chat_id,
                                 action.order_id)
        elif action.kind == "mine":
            await _handle_mine(callback, service, user_id, chat_id)
        elif action.kind == "history":
            await _handle_history(callback, service, user_id, chat_id,
                                  action.page)
        elif action.kind == "active":
            await _handle_active(callback, service, user_id)
        elif action.kind == "cancel_order":
            await _handle_cancel_order(callback, service, user_id, chat_id,
                                       action.order_id)
        elif action.kind == "close":
            await _handle_close(callback)
        else:
            await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                          alert=True)
    except PanelUnavailable as exc:
        await _answer(callback, str(exc), alert=True)
    except Exception:      # noqa: BLE001 — не оставляем callback без ответа
        logger.warning("[shop-panel] callback failed | kind=%s",
                       getattr(action, "kind", "?"), exc_info=True)
        await _answer(callback, "Не получилось. Попробуй ещё раз.",
                      alert=True)
    finally:
        if 'processing_token' in locals() and processing_token:
            _finish_checkout_processing(processing_token)


async def _handle_home(callback, service, user_id: int,
                       chat_id: int) -> bool:
    views = await _load_views(service, user_id, chat_id)
    # Shared surface: never personalise another participant's orders/finances.
    live = await _load_live(service, views, _bot_of(callback), None, chat_id,
                            source=callback)
    view = panel.home_view(views, showcase_url=_showcase_url(),
                           live=live, now=_now(),
                           bot_name=await _character_name(callback),
                           chat_id=chat_id)
    draft = _sessions.get(chat_id, user_id)
    if draft is not None and draft.stage != "expired" \
            and draft.stage not in ("done", "cancelled") \
            and not _draft_has_visible_window(draft):
        view = panel.with_resume(view, draft.token)
    ok = await _show_main_panel(callback, chat_id, user_id, view)
    if ok:
        await _answer(callback)
    else:
        await _answer(callback, "Не получилось открыть меню здесь.",
                      alert=True)
    return ok


def _image_balance_text(summary) -> str:
    if not summary or not summary.get("available"):
        return "сейчас недоступен"
    paid = int(summary.get("paid_available") or 0)
    if summary.get("free_unlimited"):
        free = "без ограничения"
    else:
        free = (f"{int(summary.get('free_remaining') or 0)} из "
                f"{int(summary.get('free_limit') or 0)}")
    return (f"куплено {paid}, бесплатных сегодня {free}")


async def _handle_personality(callback, service, user_id: int,
                              chat_id: int) -> None:
    """One «Личность» section: immediate and/or vote, never a third product."""
    views = await _load_views(service, user_id, chat_id)
    by_key = {view.product.key: view for view in views}

    def _way_available(key: ProductKey) -> bool:
        view = by_key.get(key)
        if view is None:
            return False
        if not bool(getattr(getattr(view, "effective", None),
                            "enabled", True)):
            return False
        return bool(panel.action_possible(view))

    immediate = _way_available(ProductKey.PERSONALITY)
    vote = _way_available(ProductKey.PERSONALITY_VOTE)
    if not immediate and not vote:
        await _answer(callback, "Личность сейчас недоступна.", alert=True)
        return
    await _show_main_panel(
        callback, chat_id, user_id,
        panel.personality_choice_view(
            immediate=immediate, vote=vote,
            vote_cheaper=panel.personality_vote_cheaper(views)
            if immediate and vote else False))
    await _answer(callback)


async def _handle_product(callback, service, user_id: int, chat_id: int,
                          key: ProductKey | None) -> None:
    if key is None:
        await _answer(callback, "Услуга не найдена. Открой /shop заново.",
                      alert=True)
        return
    views = await _load_views(service, user_id, chat_id)
    view = next((item for item in views if item.product.key is key), None)
    if view is None:
        await _answer(callback, "Услуга не найдена. Открой /shop заново.",
                      alert=True)
        return
    live = await _load_live(service, views, _bot_of(callback), None,
                            chat_id, full=True, source=callback)
    balance_text = None
    if key is ProductKey.IMAGE_GENERATION:
        summary = None
        getter = getattr(service, "image_credits_summary", None)
        if callable(getter):
            try:
                summary = await getter(user_id=user_id, chat_id=chat_id)
            except Exception:      # noqa: BLE001 — honest unavailable below
                summary = None
        balance_text = _image_balance_text(summary)
    await _show_main_panel(
        callback, chat_id, user_id,
        panel.product_view(view, live=live, viewer_user_id=None, now=_now(),
                           chat_id=chat_id, balance_text=balance_text))
    await _answer(callback)


async def _handle_history(callback, service, user_id: int, chat_id: int,
                          page: int | None = None) -> None:
    orders = _chat_orders(service, chat_id)
    live_ids = await _live_effect_ids(orders)
    replaced = _replaced_orders(service, orders)
    moment = _now()
    entries = panel.history_entries(
        orders, live_order_ids=live_ids, replaced_at=replaced,
        late_refund_states=_late_refund_states(service, orders),
        viewer_user_id=user_id, now=moment)
    items, index, pages = panel.history_page(entries, page or 0)
    names = await _member_names(_bot_of(callback), chat_id,
                                {entry.user_id for entry in items})
    view = panel.history_view(items, page=index, pages=pages,
                              names=names, viewer_user_id=None,
                              now=moment)
    await _show_main_panel(
        callback, chat_id, user_id, view,
        observer_override="Открыт раздел «История».")
    await _answer(callback)


async def _handle_start(callback, service, user_id: int, chat_id: int,
                        key: ProductKey | None,
                        duration_seconds: int | None,
                        tier_id: str | None = None) -> None:
    if key is None:
        await _answer(callback, "Услуга не найдена. Открой /shop заново.",
                      alert=True)
        return
    views = await _load_views(service, user_id, chat_id)
    view = next((item for item in views if item.product.key is key), None)
    if view is None:
        await _answer(callback, "Услуга не найдена. Открой /shop заново.",
                      alert=True)
        return
    reason = panel.unavailable_reason(view)
    if reason is not None:
        await _answer(callback, panel._sentence(reason)
                      if reason else "Услуга временно недоступна.", alert=True)
        return
    offers = list(view.offers)
    personality_no_term = (
        key in PERSONALITY_PRODUCTS and not duration_seconds)
    semantic_no_term = (
        key in panel.SEMANTIC_PRODUCTS and not duration_seconds)
    avatar_no_term = (
        key is ProductKey.AVATAR and not duration_seconds)
    deferred_term = semantic_no_term or avatar_no_term
    chosen_by_id = None
    if deferred_term:
        # Content/image first: no tariff/offer is resolved until the prompt
        # material is supplied and confirmed (or the term is asked next).
        duration_seconds = 0
    else:
        if tier_id:
            chosen_by_id = next(
                (offer for offer in offers
                 if getattr(getattr(offer, "tier", None), "tier_id", None)
                 == tier_id), None)
            if chosen_by_id is None or not chosen_by_id.can_purchase:
                await _answer(callback, "Этот тариф больше недоступен. "
                                        "Открой карточку заново.",
                              alert=True)
                return
            duration_seconds = chosen_by_id.duration_seconds
        elif duration_seconds is None:
            chosen = next((offer for offer in offers if offer.can_purchase),
                          offers[0] if offers else None)
            duration_seconds = chosen.duration_seconds if chosen else None
        if (duration_seconds is None
                and (chosen_by_id is None
                     or not getattr(chosen_by_id, "indefinite", False))
                ):
            await _answer(callback, "Этот тариф больше недоступен. "
                                    "Открой карточку заново.", alert=True)
            return
        if not any((tier_id is not None and offer.tier is not None
                    and offer.tier.tier_id == tier_id)
                   or (tier_id is None
                       and offer.duration_seconds == duration_seconds)
                   for offer in offers):
            await _answer(callback, "Этот тариф больше недоступен. "
                                    "Открой карточку заново.", alert=True)
            return
    existing = _sessions.get(chat_id, user_id)
    stale_existing = None
    if existing is not None and existing.stage in ("expired", "cancelled"):
        # A timed-out/cancelled checkout is terminal: a new explicit service
        # click starts a fresh checkout instead of reviving the old one.
        stale_existing = existing
        existing = None
    if existing is not None:
        if existing.stage == "submitting":
            await _answer(callback, "Уже оформляю заказ.")
            return
        same_open_service = (
            deferred_term and existing.product_key is key
            and existing.stage != "done")
        if same_open_service or (
                not deferred_term
                and existing.product_key is key
                and existing.duration_seconds == int(duration_seconds or 0)
                and (not tier_id or existing.tier_id == tier_id)
                and existing.stage != "done"):
            if not _draft_has_visible_window(existing):
                # The visual window was cleaned as idle; resume the same
                # durable draft through the current panel instead of pointing
                # at a deleted message.
                await _handle_recover(callback, service, user_id, chat_id,
                                      existing.token)
                return
            await _answer(callback, "Оформление уже открыто. Продолжи "
                                    "в сообщении выше.")
            return
    replaced_draft = bool(existing is not None)
    if personality_no_term or key in panel.SEMANTIC_PRODUCTS:
        stage = "awaiting_description"
    elif panel.needs_image(key):
        stage = "awaiting_image"
    else:
        stage = "preview"
    thread_id = _thread_id_of(callback)
    async with _OWNER_GATE.hold(chat_id, user_id, thread_id):
        session = await _sessions.run_async("create",
            chat_id=chat_id, user_id=user_id, product_key=key,
            duration_seconds=int(duration_seconds or 0), stage=stage,
            panel_message_id=getattr(callback.message, "message_id", None),
            panel_message_from_bot=True, tier_id=tier_id,
            thread_id=thread_id)
        if personality_no_term:
            session.content_required = True
            session.content_confirmed = False
            await _sessions.run_async("save", session)
        if key in PERSONALITY_PRODUCTS:
            session.target_chat_label = _target_chat_label(callback)
            await _sessions.run_async("save", session)
        if existing is not None:
            # Any non-terminal draft is replaced, including early
            # awaiting_description/image/duration/clarification stages with no
            # typed data yet.  The durable row is superseded by create(); its
            # visual window must not survive as a second interactive checkout.
            await _close_session_surface(callback.bot, existing)
        if stale_existing is not None \
                and stale_existing.session_message_id is not None:
            await _close_session_surface(callback.bot, stale_existing)
        # A checkout is the user's single interactive surface: the main menu
        # card this callback was clicked on is replaced, not kept alongside it.
        old_surface = getattr(callback.message, "message_id", None)
        await asyncio.to_thread(
            _forget_main_window, chat_id, user_id, thread_id)
        if stage == "preview":
            outcome = await _render_session_preview_outcome(
                callback, session, mention=False)
            if not outcome:
                current = _sessions.get(chat_id, user_id)
                if current is not None and current.token == session.token \
                        and outcome.reason != "superseded":
                    await _answer(callback, "Не удалось отправить окно "
                                            "оформления. Открой /shop, чтобы "
                                            "продолжить.", alert=True)
                else:
                    await _answer(callback, "Оформление устарело. Открой "
                                            "/shop заново.", alert=True)
                return
        else:
            outcome = await _send_session_message(
                callback, session, panel.prompt_view(session), mention=True)
            if not outcome:
                current = _sessions.get(chat_id, user_id)
                if outcome.reason == "superseded" or current is None \
                        or current.token != session.token:
                    # A concurrent newer start owns the window; do not cancel.
                    await _answer(callback, "Оформление устарело. Открой "
                                            "/shop заново.", alert=True)
                elif outcome.reason == "revision_conflict":
                    # The user already entered data and another handler saved
                    # the same draft.  Keep it and do not post a second prompt.
                    await _answer(callback)
                else:
                    await _answer(callback, "Не удалось отправить оформление. "
                                            "Открой /shop, чтобы продолжить.",
                                  alert=True)
                return
        # Remove the replaced main-menu card only after the checkout surface
        # was delivered and confirmed.
        current = _sessions.get(chat_id, user_id)
        new_surface = (current.session_message_id if current is not None
                       and current.token == session.token else None)
        await _close_main_surface(
            callback.bot, chat_id, user_id, thread_id,
            old_surface if (old_surface is not None
                            and int(old_surface) > 0) else None)
        await _answer(
            callback,
            ("Предыдущее оформление заменено новым. Его данные сохранены; "
             "актуально только текущее окно." if replaced_draft else None))


# ---------------------------------------------------------------------------
# free-text / image collection
# ---------------------------------------------------------------------------
@shop_panel_router.message(_has_pending_session)
async def shop_panel_pending_input(message: types.Message) -> None:
    try:
        handled = await _shop_panel_pending_input(message)
    except Exception as exc:      # noqa: BLE001 — a storage failure must be
        # reported as a typed retry, not lost in the aiogram error middleware.
        await _reply_intake_failure(message, exc)
        return
    if not handled:
        # The accepted-looking continuation did not deliver a panel update.
        # Do not let aiogram mark the update handled; later handlers/Direct
        # must be able to answer it.
        raise SkipHandler


async def _shop_panel_pending_input(message: types.Message) -> bool:
    delivery = await _bind_event_delivery(message)
    if (delivery is not None and delivery.recipient_role == "buyer"
            and delivery.expires_at is not None
            and delivery.expires_at <= _store_now()):
        return False
    if delivery is None:
        try:
            history = await window_delivery.lookup_event_deliveries(
                _sessions, message)
        except Exception:      # noqa: BLE001
            history = ()
        if history:
            return False
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        return False
    user_id = int(user.id)
    chat_id = _source_chat_id(message)
    session = _active_session_for_message(message)
    if session is None or not _session_live_for_text(session):
        return False
    if not _pending_session_accepts_text(message, session):
        # An open checkout is not a global text mode: a non-reply message is a
        # new turn for the normal (L1) path, not an answer to this draft.
        return False
    if not await _touch_session_activity(session):
        return False
    processing_token = _begin_checkout_processing(session)
    try:
        return await _shop_panel_pending_input_active(message, session)
    finally:
        _finish_checkout_processing(processing_token)


async def _shop_panel_pending_input_active(message, session: panel.PanelSession
                                          ) -> bool:
    if session.stage in _EDIT_STAGES:
        text = _message_body_text(message)
        if not text:
            return False
        return await _handle_intake_edit_text(message, session, text)
    if session.stage == "awaiting_clarification":
        text = _message_body_text(message)
        if not text and not (
                _session_awaits_media(session)
                and _extract_image_file_id(message) is not None):
            return False
        return await _consume_pending_session(message, session, text)
    if session.stage == "awaiting_description":
        text = _message_body_text(message)
        if not text:
            return False
        if session.content_required:
            session.description = text
            _reset_task_role_selections(session)
            session.stage = "awaiting_content_confirm"
            session.content_confirmed = False
            session.duration_seconds = 0
            session.tier_id = None
            session.tariff_deadline_epoch = None
            _reset_clarify_guard(session)
            saved = await _save_pending_transition(
                session, expect_stage="awaiting_description")
            if saved is None:
                logger.info("[shop-panel] stale content save ignored | "
                            "token=%s", session.token)
                return False
            session = saved
            return bool(await _edit_session_message(
                message, saved, panel.content_confirm_view(saved)))
        if session.product_key in INTAKE_PRODUCTS:
            return bool(await _handle_intake_describe(message, session, text))
        session.description = text
        _reset_task_role_selections(session)
        session.stage = "preview"
        _reset_clarify_guard(session)
        saved = await _save_pending_transition(
            session, expect_stage="awaiting_description")
        if saved is None:
            logger.info("[shop-panel] stale description save ignored | "
                        "token=%s", session.token)
            return False
        session = saved
        return await _render_session_preview(message, session, mention=False)
    if session.stage == "awaiting_image":
        file_id = _extract_image_file_id(message)
        if not file_id:
            return await _edit_session_message(
                message, session, panel.prompt_view(session))
        session.image_file_id = file_id
        needs_term = (session.product_key is ProductKey.AVATAR
                      and int(session.duration_seconds or 0) <= 0)
        session.stage = "awaiting_duration" if needs_term else "preview"
        _reset_clarify_guard(session)
        saved = await _save_pending_transition(
            session, expect_stage="awaiting_image")
        if saved is None:
            logger.info("[shop-panel] stale image save ignored | token=%s",
                        session.token)
            return False
        session = saved
        if needs_term:
            return bool(await _send_duration_choice_outcome(message, session))
        return await _render_session_preview(message, session, mention=False)
    return False


def _extract_image_file_id(message: types.Message) -> str | None:
    photo = getattr(message, "photo", None)
    if photo:
        try:
            return str(photo[-1].file_id)
        except (IndexError, AttributeError):
            return None
    document = getattr(message, "document", None)
    if document is not None:
        mime = str(getattr(document, "mime_type", "") or "").lower()
        if mime.startswith("image/"):
            file_id = getattr(document, "file_id", None)
            return str(file_id) if file_id else None
    reply = getattr(message, "reply_to_message", None)
    if reply is not None:
        return _extract_image_file_id(reply)
    return None


# ---------------------------------------------------------------------------
# shop service request (contract P6a/P6b): state continuation pre-L1 and the
# post-L1 `managed_service` executor. No semantic classification lives here.
# ---------------------------------------------------------------------------
def _is_reply_to_session(message, session: panel.PanelSession) -> bool:
    """True only when the message replies to the *live* checkout surface."""
    delivery = getattr(message, "_shop_delivery", None)
    if delivery is not None and not getattr(
            message, "_shop_delivery_fallback", False):
        return (delivery.recipient_role == "buyer"
                and delivery.logical_window == _session_logical(session))
    reply = getattr(message, "reply_to_message", None)
    if reply is None:
        return False
    ephemeral_id = getattr(reply, "ephemeral_message_id", None)
    if ephemeral_id:
        # Zero ordinary ids cannot prove a session; bind by concrete delivery.
        try:
            bound = _sessions.delivery_by_event(
                delivery_chat_id=_source_chat_id(message),
                ephemeral_message_id=int(ephemeral_id),
                recipient_user_id=int(session.user_id))
        except Exception:      # noqa: BLE001
            bound = None
        return (bound is not None
                and bound.logical_window == _session_logical(session))
    reply_id = int(getattr(reply, "message_id", 0) or 0)
    if not reply_id:
        return False
    ids: set[int] = set()
    if session.session_message_id is not None \
            and int(session.session_message_id) > 0:
        ids.add(int(session.session_message_id))
    delivery_row = _owner_delivery_for(_session_logical(session))
    if (delivery_row is not None and delivery_row.transport == "private"
            and delivery_row.telegram_message_id):
        ids.add(int(delivery_row.telegram_message_id))
    elif session.panel_message_from_bot and session.panel_message_id is not None:
        ids.add(int(session.panel_message_id))
    return reply_id in ids


def _continuable_session(previous, product: ProductKey):
    """Return the open draft this turn continues, if it is one.

    A pending question for the same product is a state to continue, not a
    reason to start a second intake and lose the established parameters. A
    completed preview is not continued here: a later turn is a new request and
    is superseded by the caller.
    """
    if previous is None or previous.product_key is not product:
        return None
    if previous.stage not in _CONTINUABLE_STAGES:
        return None
    return previous


def _session_expects_target(session: panel.PanelSession) -> bool:
    """True when the open draft's next answer is the participant identity."""
    if session.product_key is not ProductKey.MODERATION:
        return False
    if not session.intake_session_id:
        return session.stage == "awaiting_description"
    intake = _get_intake()
    if intake is None:
        return False
    try:
        view = intake.session_view(
            user_id=session.user_id, chat_id=session.chat_id,
            session_id=session.intake_session_id)
    except Exception:      # noqa: BLE001 — a read failure must not swallow text
        return False
    if view is None:
        return False
    # Every typed identity-waiting reason means the next correct reply is the
    # participant.  This is the same public reason contract the intake returns;
    # there is no second parallel list.  A final protected/own-bot refusal is
    # not a waiting state and is not included.
    return bool(set(view.missing or ()) & {
        "target", "target_required", "target_unresolved",
        "target_unresolved_reply", "target_ambiguous",
        "target_source_unavailable", "target_unavailable",
        "target_not_member", "target_not_a_user",
        "target_identity_changed"})


def _reply_to_participant(message) -> bool:
    """True when the message replies to a real non-bot participant."""
    reply = getattr(message, "reply_to_message", None)
    if reply is None:
        return False
    author = getattr(reply, "from_user", None)
    if author is None or bool(getattr(author, "is_bot", False)):
        return False
    return getattr(author, "id", None) is not None


def _session_thread_scope_ok(thread_id, session: panel.PanelSession) -> bool:
    """True when the event's forum topic is the draft's own topic.

    Telegram delivers ``message_thread_id`` per forum topic.  A session is
    keyed by chat/user only, so without this check the same author could
    continue the checkout from another topic of the same supergroup.  ``None``
    is a real scope (private chat, non-forum chat, General topic), so both
    sides must agree exactly.
    """
    try:
        expected = (int(session.thread_id)
                    if getattr(session, "thread_id", None) is not None
                    else None)
    except (TypeError, ValueError):
        return False
    try:
        actual = int(thread_id) if thread_id is not None else None
    except (TypeError, ValueError):
        return False
    return actual == expected


def _active_session_for_message(message):
    """Owner's open draft only when the event belongs to its topic.

    The persistent store itself is keyed by chat/user; this handler-level
    scope check is the single authoritative gate for text that can continue a
    draft.  Callbacks and explicit card replies carry the token/topic, so they
    keep using the store directly.
    """
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        return None
    session = _sessions.peek(_source_chat_id(message), int(user.id))
    if session is None:
        return None
    if not _session_thread_scope_ok(_thread_id_of(message), session):
        return None
    return session


def _pending_session_accepts_text(message, session: panel.PanelSession) -> bool:
    """Only an explicit answer/edit continues the open checkout pre-L1.

    A checkout session is not a global text mode.  A reply to its own live
    question, a photo for an image request, a reply to the intended person's
    message (when the bot asked whom), or a bare formal numeric Telegram id
    while the durable moderation checkout waits for that participant is an
    explicit continuation.  Any other plain text — private or group — can also
    be an unrelated question or a new independent request, so it is left to the
    existing L1: with the open draft's goal as data, the model chooses
    ``relation=continue|edit|new`` and only then does the checkout executor
    persist the answer.  This keeps the ordinary reply-free path working
    without blindly storing unrelated text.
    """
    if not _session_thread_scope_ok(_thread_id_of(message), session):
        return False
    if _session_awaits_media(session) \
            and _extract_image_file_id(message) is not None:
        # A media clarification is formally answered by the image itself
        # (current message or replied image), with or without a caption.
        return True
    if _is_reply_to_session(message, session):
        return True
    if session.stage in _EDIT_STAGES:
        # A reply to the intended participant while editing the target is an
        # unambiguous identity answer.  Any other text (also in a private
        # chat) may be an ordinary turn or a new request, so the existing L1
        # decides and routes `relation=edit` back to the same editor.
        return (_EDIT_STAGES.get(session.stage) == "target"
                and _reply_to_participant(message))
    if session.stage == "awaiting_image":
        return bool(_extract_image_file_id(message))
    if session.stage == "awaiting_description" \
            and session.product_key is ProductKey.MODERATION \
            and session.intake_session_id \
            and _session_expects_target(session) \
            and numeric_user_id_token(getattr(message, "text", None)):
        # The bot asked for the participant and the durable checkout already
        # waits for that identity.  A bare Telegram id is a formal key, not
        # free text: consume it by state/identity contract exactly once,
        # without depending on the model selecting relation=continue or
        # echoing the number in a description.  Unrelated numbers in other
        # stages, other users' messages and multi-number text stay on the
        # ordinary L1 path.
        return True
    if _reply_to_participant(message):
        # The bot asked whom to act on: replying to the person's message is the
        # explicit answer (§1/§5 owner input).
        return _session_expects_target(session)
    return False


def pending_input_trigger(message, text: str | None = None):
    """Trigger kind for a plain message that may continue an open draft.

    Called by the Direct handler only after no keyword/mention/reply trigger
    matched.  In a group such text is ambiguous: it must reach the existing L1,
    which decides from the current goal/context whether it answers the open
    question (`relation=continue|edit`) or is unrelated chat (`new`).  The
    handler itself never consumes it here.  Returns ``None`` when no open draft
    awaits input, so unrelated participants and closed drafts are untouched.
    """
    try:
        user = getattr(message, "from_user", None)
        chat = getattr(message, "chat", None)
        if user is None or chat is None:
            return None
        if bool(getattr(user, "is_bot", False)):
            return None
        body = str(text if text is not None else "").strip() \
            or _message_body_text(message)
        if body.startswith("/"):
            return None
        session = _active_session_for_message(message)
        if session is None or session.stage not in _CONTINUABLE_STAGES \
                or not _session_live_for_text(session):
            return None
        if _session_awaits_media(session) \
                and _extract_image_file_id(message) is not None:
            # A bare/replied image is a formal answer to the planner's media
            # clarification (owner/chat/topic already resolved above).
            return command_prefix.TRIGGER_PENDING_INPUT
        if not body:
            return None
        if _reply_to_participant(message):
            # A reply to another participant is a different conversation; the
            # target-answer case is already handled by the panel filter. Do
            # not hijack it here.
            return None
        return command_prefix.TRIGGER_PENDING_INPUT
    except Exception:      # noqa: BLE001 — a store read must never break Direct
        logger.info("[shop-panel] pending input trigger read failed",
                    exc_info=True)
        return None


def _foreign_moderation_card(message, *, user_id: int):
    """A live moderation card, replied to by someone other than its owner.

    A reply to a shop card is a formal reference to that checkout surface.
    The card is context (the product/action already shown); it never grants
    its owner's target, identity or order to the replier.
    """
    reply = getattr(message, "reply_to_message", None)
    if reply is None:
        return None
    author = getattr(reply, "from_user", None)
    if author is None or not bool(getattr(author, "is_bot", False)):
        return None
    chat = getattr(message, "chat", None)
    if chat is None:
        return None
    try:
        card = _sessions.by_card(int(chat.id), int(reply.message_id))
    except Exception:      # noqa: BLE001 — a read miss is not a card
        return None
    if (card is None or card.product_key is not ProductKey.MODERATION
            or card.stage not in ("intake_preview", "intake_fields")
            or int(card.user_id) == int(user_id)
            or not _session_thread_scope_ok(_thread_id_of(message), card)):
        return None
    return card


async def _continue_foreign_moderation_card(message, card, body: str) -> bool:
    """Ask the existing moderation lane about a reply to another's card.

    The reply text is the current message; the card contributes only its
    already-established action (never its target).  If the semantic read asks
    for the participant, the replier gets that clarification.  Anything else
    (ordinary remark, unrelated request, a complete request of its own with a
    different action, model failure) falls through to the normal L1/Writer
    path and nothing is consumed.
    """
    intake = _get_intake()
    if intake is None or not body:
        return False
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        return False
    user_id = int(user.id)
    chat_id = _source_chat_id(message)
    action = ""
    snapshot = None
    if card.intake_session_id:
        try:
            snapshot = intake.session_snapshot(
                user_id=int(card.user_id), chat_id=chat_id,
                session_id=card.intake_session_id)
        except Exception:      # noqa: BLE001 — card context is best effort
            snapshot = None
    if snapshot is not None:
        fields = _checkout_intent_fields(getattr(snapshot, "intent", None))
        action = _canonical_checkout_action(
            fields.get("capability") or fields.get("action") or "")
    meta = _MODERATION_CAPABILITIES.get(action)
    if meta is None:
        return False
    established = {"action": action}
    try:
        outcome = await intake.describe(
            user_id=user_id, chat_id=chat_id, product_key="moderation",
            text=body, established=established, context_action=action,
            thread_id=_thread_id_of(message), user_text=body,
            entities=getattr(message, "entities", None))
    except Exception:      # noqa: BLE001 — never break the ordinary turn
        logger.info("[shop-panel] foreign-card reply parse failed",
                    exc_info=True)
        return False
    suitable = (outcome.status == INTAKE_PREVIEW
                or (outcome.status == INTAKE_CLARIFICATION
                    and _intake_target_scope(outcome)))
    parsed_parameter = False
    observed_action = ""
    if suitable and outcome.session_id:
        try:
            parsed_snapshot = intake.session_snapshot(
                user_id=user_id, chat_id=chat_id,
                session_id=outcome.session_id)
        except Exception:      # noqa: BLE001 — best-effort confirmation
            parsed_snapshot = None
        if parsed_snapshot is not None:
            fields = _checkout_intent_fields(
                getattr(parsed_snapshot, "intent", None))
            observed_action = _canonical_checkout_action(
                fields.get("capability") or fields.get("action") or "")
            parsed_parameter = any(
                fields.get(key) not in (None, "", False, 0, {}, [])
                for key in ("duration_seconds", "indefinite", "match_media",
                            "cadence", "schedule",
                            "effect_duration_seconds", "target_user_id",
                            "target_username", "target_mention",
                            "target_label"))
    if observed_action and observed_action != action:
        # The reply completed a request of its own with another action (for
        # example an explicitly named reverse direction).  It is an ordinary
        # user turn, not a continuation of this card's checkout.
        suitable = False
    if not suitable or (outcome.status == INTAKE_CLARIFICATION
                        and not parsed_parameter):
        if outcome.session_id:
            try:
                await intake.cancel(
                    user_id=user_id, chat_id=chat_id,
                    session_id=outcome.session_id)
            except Exception:      # noqa: BLE001 — disposable draft
                pass
        return False
    try:
        session = await _sessions.run_async(
            "create", chat_id=chat_id, user_id=user_id,
            product_key=ProductKey.MODERATION,
            duration_seconds=None, stage="awaiting_description",
            panel_message_id=getattr(message, "message_id", None),
            thread_id=_thread_id_of(message))
    except Exception:      # noqa: BLE001 — leave the ordinary path intact
        await intake.cancel(
            user_id=user_id, chat_id=chat_id,
            session_id=outcome.session_id)
        return False
    session.intake_session_id = outcome.session_id
    session.description = body
    if await _sessions.run_async("save", session) is None:
        await _discard_foreign_card_draft(
            intake, session, outcome, user_id=user_id, chat_id=chat_id)
        return False
    # A failed panel edit/send must not swallow the turn: return the actual
    # delivery result so the caller falls through to the ordinary L1/Writer
    # path instead of pretending the reply was handled.  The draft created
    # for this reply must not survive without its card either: otherwise the
    # next unrelated reply would answer an invisible question.
    delivered = bool(await _apply_intake_edit(message, session, outcome))
    if not delivered:
        await _discard_foreign_card_draft(
            intake, session, outcome, user_id=user_id, chat_id=chat_id)
    return delivered


async def _discard_foreign_card_draft(intake, session, outcome, *,
                                     user_id: int, chat_id: int) -> None:
    """Cancel both halves of a foreign-card draft that has no visible card.

    The panel row was created only for this reply and its card was never
    delivered (or was superseded).  Leaving it durable would make a later
    unrelated message look like the answer to a question the user cannot see.
    Best effort: the current turn already falls through to the ordinary
    L1/Writer path and a cleanup failure must not change that.
    """
    session_id = str(getattr(outcome, "session_id", "") or "")
    if session_id:
        try:
            await intake.cancel(
                user_id=user_id, chat_id=chat_id, session_id=session_id)
        except Exception:      # noqa: BLE001 — disposable draft
            logger.info("[shop-panel] foreign-card intake cancel failed",
                        exc_info=True)
    try:
        await _sessions.run_async("cancel", session.token)
    except Exception:      # noqa: BLE001 — disposable draft
        logger.info("[shop-panel] foreign-card panel cancel failed",
                    exc_info=True)


async def try_pending_session(bot, message, text: str) -> bool:
    """Pre-L1: continue an ALREADY OPEN checkout session (state, not intent).

    The model's category arrives later in the L1 plan; this pre-L1 hook only
    consumes the user's answer to a question the shop already asked
    (description/duration/image). It never classifies a new request.
    """
    service = get_shop_panel_service()
    if service is None:
        return False
    await _bind_event_delivery(message)
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        return False
    if bot is not None and int(getattr(user, "id", 0)) == int(
            getattr(bot, "id", 0) or 0):
        return False
    body = _message_body_text(message) or str(text or "").strip()
    session = _active_session_for_message(message)
    if session is not None and not _session_live_for_text(session):
        session = None
    if session is None or session.stage not in _CONTINUABLE_STAGES:
        card = _foreign_moderation_card(message, user_id=int(user.id))
        if card is not None and await _continue_foreign_moderation_card(
                message, card, body):
            return True
    if session is None:
        return False
    if not _pending_session_accepts_text(message, session):
        return False
    try:
        return await _consume_pending_session(message, session, body)
    except Exception as exc:      # noqa: BLE001 — keep the open order and
        # report the storage/transport failure instead of falling through to
        # an unrelated L1 answer.
        await _reply_intake_failure(message, exc)
        return True


#: One line per open-draft stage: what question the bot actually asked.  This
#: is L1 decision data, not user-facing copy.
_PENDING_STAGE_PURPOSE = {
    "awaiting_description": "ответить на вопрос оформления",
    "awaiting_clarification": "ответить на уточняющий вопрос поручения",
    "awaiting_duration": "назвать срок услуги",
    PANEL_TIER_WAIT_STAGE: "выбрать ближайший доступный срок",
    "awaiting_image": "прислать изображение",
    "awaiting_edit_target": "изменить участника оформления",
    "awaiting_edit_duration": "изменить срок оформления",
    "awaiting_edit_action": "изменить действие оформления",
    "awaiting_edit_proposal": "изменить текст оформления",
}


def pending_input_context(chat_id, user_id, thread_id=None, *, snapshot=False):
    """Current goal/question of the caller's open draft, as L1 context.

    The L1 planner only sees this amount of the shop state: which service is
    open, what the bot asked and what is already established.  It stays DATA:
    the model still decides meaning (`relation=continue|edit|new`); the server
    re-validates identity, price and executability.  Empty when no draft awaits
    input in this forum topic, so ordinary turns get no extra context bytes.
    """
    try:
        peek_chat, scope_thread = _resolve_dm_context_scope(
            chat_id, user_id, thread_id)
        session = _sessions.peek(int(peek_chat), int(user_id))
        if session is None or session.stage not in _CONTINUABLE_STAGES \
                or not _session_live_for_text(session):
            return ""
        if not _session_thread_scope_ok(scope_thread, session):
            return ""
        product = getattr(session.product_key, "value", session.product_key)
        canonical = _checkout_canonical_question(session.stage, product)
        purpose = (canonical or _PENDING_STAGE_PURPOSE.get(
            session.stage, "ответить на вопрос оформления"))
        parts = [f"услуга: {product}", f"бот ждёт: {purpose}"]
        description = str(getattr(session, "description", "") or "").strip()
        if description:
            parts.append(f"уже указано: {description}")
        duration = int(getattr(session, "duration_seconds", 0) or 0)
        if duration > 0:
            parts.append(f"срок: {duration} с")
        attempts = _clarify_guard_count(session)
        if attempts:
            parts.append(
                f"безуспешных ответов подряд: {attempts} из "
                f"{MAX_CLARIFY_FAILURES}")
        if session.product_key is ProductKey.TASK and session.stage in (
                "awaiting_description", "awaiting_clarification"):
            question = (panel.session_task_plan_error(session) or {}).get("question")
            if question:
                parts.append(f"вопрос: {question}")
            context = ("Покупатель уже выбрал поручение в магазине. "
                       + "; ".join(parts) + ". Полное описание задачи тоже может "
                       "быть ответом без reply и обращения. Для ответа или правки "
                       "выбери action=reply, request_kind=managed_service, "
                       "service_id=task, service_params.relation=continue или edit "
                       "даже при бесплатном тарифе. Для отмены именно черновика "
                       "выбери continue и service_action=cancel. Независимая просьба, "
                       "отмена действующей задачи или посторонняя реплика: relation=new.")
            if snapshot:
                _begin_checkout_processing(session)
                return (session.token, session.revision), context, product
            return context
        context = ("Открытое оформление магазина: " + "; ".join(parts) + ". "
                   + _checkout_relation_guidance(product))
        if snapshot:
            _begin_checkout_processing(session)
            return (session.token, session.revision), context, product
        return context
    except Exception:      # noqa: BLE001 — context must never break the turn
        logger.info("[shop-panel] pending input context read failed",
                    exc_info=True)
        return ""


#: Exposed through the existing ``pending_session`` DI hook (bot.py and the
#: isolated journeys already pass this function), so the Direct L1 can see the
#: open draft's current goal without a second registry or model stage.
try_pending_session.pending_context = pending_input_context


try_pending_session.pending_snapshot = pending_input_context
try_pending_session.finish_processing = _finish_checkout_processing
try_pending_session.begin_processing = _begin_checkout_processing


async def _report_execute_outcome(message, session: panel.PanelSession,
                                  outcome: SendOutcome) -> bool:
    """Translate a checkout-window failure into a visible /shop path."""
    if outcome:
        return True
    current = _sessions.get(session.chat_id, session.user_id)
    same = current is not None and current.token == session.token
    if same and outcome.reason != "superseded":
        await _reply(message, "Не удалось отправить окно оформления. "
                              "Открой /shop, чтобы продолжить.")
    return current is not None


def _merge_session_media_refs(session, refs) -> None:
    """Merge model-visible media refs into the durable panel draft."""
    incoming = []
    for raw in refs or ():
        if not isinstance(raw, Mapping):
            continue
        try:
            from services import media_references as _media_refs
            public = _media_refs.public_candidate(raw)
        except Exception:
            public = {k: raw.get(k) for k in (
                "asset_id", "kind", "mime", "filename", "source",
                "message_id", "bytes", "stored") if raw.get(k) is not None}
        asset_id = str(public.get("asset_id") or "")
        if not asset_id:
            continue
        public["asset_id"] = asset_id
        incoming.append(public)
    if not incoming:
        return
    current = [dict(item) for item in (getattr(session, "media_refs", None)
                                       or []) if isinstance(item, Mapping)]
    seen = {str(item.get("asset_id") or "") for item in current}
    for item in incoming:
        asset_id = str(item.get("asset_id") or "")
        if asset_id and asset_id not in seen:
            seen.add(asset_id)
            current.append(item)
    session.media_refs = current


async def _collect_task_media_refs(message, session=None, service=None
                                   ) -> list[dict]:
    """Extract/persist attachments for a task checkout request.

    Sources: current attachment, replied attachment, previously saved chat
    resources already offered to the model (or supplied by the tool adapter).
    Persists actual bytes when the bot transport is usable and always stores a
    durable Telegram file_id descriptor fallback; never invents media.
    """
    if message is None:
        return []
    try:
        from services import media_references as _media_refs
    except Exception:
        return []
    chat = getattr(message, "chat", None)
    chat_id = getattr(chat, "id", None)
    if chat_id is None:
        return []
    chat_id = int(chat_id)
    bot = _bot_of(message) or (
        getattr(service, "bot", None) if service is not None else None)
    db = getattr(service, "_image_credits_db", None) if service is not None \
        else None
    refs: list[dict] = []
    seen: set[str] = set()
    # Tool adapter path may carry internal candidates registered earlier in the
    # same turn (already includes current/reply/saved refs).
    for raw in getattr(message, "media_refs", None) or []:
        if not isinstance(raw, Mapping):
            continue
        desc = raw.get("_descriptor") if isinstance(
            raw.get("_descriptor"), Mapping) else raw
        persisted = await _media_refs.persist_descriptor(
            chat_id, desc, bot=bot, db=db,
            source=str(raw.get("source") or "current"), download=True)
        if persisted:
            public = _media_refs.public_candidate(persisted)
            asset_id = str(public.get("asset_id") or "")
            if asset_id and asset_id not in seen:
                seen.add(asset_id)
                refs.append(public)
    # Real aiogram message or FakeMessage with direct attachments.
    try:
        direct = await _media_refs.persist_message_media_async(
            chat_id, message, bot=bot, db=db, download=True)
    except Exception:
        direct = []
    for item in direct:
        asset_id = str(item.get("asset_id") or "")
        if asset_id and asset_id not in seen:
            seen.add(asset_id)
            refs.append(item)
    # Previously saved allowed chat resources are also reference candidates
    # (model chooses by asset id / asks when material ambiguity exists).
    try:
        saved = await _media_refs.collect_saved_candidates_async(
            chat_id, db=db)
    except Exception:
        saved = []
    for item in saved:
        public = _media_refs.public_candidate(item)
        asset_id = str(public.get("asset_id") or "")
        if asset_id and asset_id not in seen:
            seen.add(asset_id)
            refs.append(public)
    if session is not None:
        _merge_session_media_refs(session, refs)
    return refs


async def execute_service_request(plan, message) -> bool:
    """Post-L1: start the existing shop checkout for a `managed_service` plan.

    Input is the validated structured plan (`service_id` / `service_params`),
    not a second semantic detector. Returns True when the shop already handled
    the turn (offer / clarification / refusal); nothing is charged or executed
    until the buyer confirms in the existing panel session.
    """
    service = get_shop_panel_service()
    if service is None:
        return False
    await _bind_event_delivery(message)
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        return False
    user_id = int(user.id)
    chat_id = _source_chat_id(message)
    if str(getattr(plan, "request_kind", "") or "") == \
            REQUEST_KIND_ADMIN_ACTION:
        # Contract B.2: the only implemented admin effect is the existing
        # moderation vote/grant lifecycle (`shop_votes` → `action_grants`).
        # The plan cannot grant authority and the text is not a permission:
        # this call only starts the same durable moderation checkout/vote as
        # the `/shop` path, and `action_grants` applies the real effect in its
        # own runtime. Any future model-callable admin tool must carry an
        # explicit `auth_class` tag; none is reachable from here.
        product = ProductKey.MODERATION
    else:
        product = _natural_product(
            str(getattr(plan, "service_id", "") or ""))
    params = getattr(plan, "service_params", None)
    if (product in (ProductKey.TASK, ProductKey.PERSONALITY,
                    ProductKey.AVATAR, ProductKey.PERSONALITY_VOTE)
            and _plan_carries_moderation_fields(params)):
        # A moderation action/target is not a task or personality parameter.
        # The canonical moderation resolver remains the authority over the
        # model's labels; this only prevents a contradictory plan from
        # bypassing its own service contract.
        product = ProductKey.MODERATION
    relation = str(getattr(params, "relation", "") or "").strip().lower()
    relation_continues = relation in (INTAKE_RELATION_CONTINUE,
                                      INTAKE_RELATION_EDIT)
    raw_seconds = (getattr(params, "duration_seconds", None)
                   if params is not None else None)
    description = (str(getattr(params, "description", "") or "")
                   if params is not None else "")
    body = _message_body_text(message)
    previous = _active_session_for_message(message)
    binding = getattr(plan, 'pending_checkout_binding', None)
    if binding:
        if not relation_continues:
            return False
        if (previous is None
                or (previous.token, previous.revision) != binding
                or previous.stage not in _CONTINUABLE_STAGES):
            # The model result belongs to a checkout that has been cancelled,
            # expired or replaced while the call was in flight.  Never apply
            # it to a newer checkout and never answer with a stale refusal.
            logger.info("[shop-panel] stale checkout binding ignored | "
                        "stage=%s", getattr(previous, "stage", "none"))
            return True
        if getattr(plan, 'service_action', '') == 'cancel':
            status, result = await _cancel_checkout_session(
                previous, user_id=user_id, chat_id=chat_id)
            if status != 'cancelled':
                return False
            await _discard_session_window(message.bot, result, panel.cancelled_session_view())
            await _reply(message, 'Оформление поручения отменено.'
                         if previous.product_key is ProductKey.TASK else 'Оформление отменено.')
            return True
    if (relation_continues and previous is not None
            and previous.stage in _CONTINUABLE_STAGES
            and (getattr(plan, 'service_action', '') == SERVICE_ACTION_UNUSABLE
                 or bool(getattr(plan, 'needs_clarification', False)))):
        # The model owns the semantic decision: either an explicit unusable
        # answer or needs_clarification about the open question means the
        # text cannot be stored as a parameter/description.  Re-ask briefly,
        # then degrade gracefully through the same bounded guard.
        await _note_clarify_failure(message, previous)
        return True
    if (relation_continues and previous is not None
            and previous.stage in _CONTINUABLE_STAGES):
        if not await _touch_session_activity(previous):
            return True
        # `relation=continue|edit` names the checkout that is already open,
        # so its product (not a generic/unknown plan label) is the target.
        # In particular the vote way has no natural-start id in
        # ``NATURAL_PRODUCTS``, but its open content-confirmation draft is a
        # real state the buyer answers in ordinary text.
        product = previous.product_key
    if (relation_continues and product is not None
            and _is_reverse_checkout_request(
                previous, params, user_id=user_id, chat_id=chat_id,
                product=product, thread_id=_thread_id_of(message))):
        # The opposite direction of an open restriction is a new independent
        # order (own capability, price and vote), not an edit of this one —
        # also while a one-field editor is open: choosing "change the target/
        # term/action" never turns the direction around.  The old intake stays
        # untouched; the normal independent path below creates its own preview
        # and confirmation.
        logger.info("[shop-panel] reverse action starts new checkout | "
                    "previous_stage=%s product=%s",
                    getattr(previous, "stage", ""), getattr(product, "value", ""))
        relation = INTAKE_RELATION_NEW
        relation_continues = False
    if product is None:
        return False
    _pending_task_media: list[dict] = []
    _media_captured = False
    if product is ProductKey.TASK:
        try:
            _pending_task_media = await _collect_task_media_refs(
                message, service=service)
            _media_captured = True
        except Exception:
            logger.debug("[shop-panel] task media capture failed",
                         exc_info=True)
            _pending_task_media = []
    if raw_seconds is not None and not duration_is_representable(raw_seconds):
        # Never persist an unrepresentable term in the SQLite panel draft just
        # to fail later at grant/order time. This is a storage/format guard.
        await _reply(message, "Такой срок слишком велик. Назови реальный срок.")
        return True
    _continue_edit_allowed = bool(
        relation_continues and previous is not None
        and previous.product_key is product
        and previous.stage in _EDIT_STAGES
        and previous.intake_session_id)
    if (_continue_edit_allowed
            and relation != INTAKE_RELATION_EDIT
            and previous.stage == "awaiting_edit_target"):
        # relation=continue answers the open target editor when the model
        # also supplied a concrete new target identity.  A term-only
        # continuation (no target fields) keeps the existing reset-to-
        # description / typed-clarification contract.
        _continue_edit_allowed = any(
            str(getattr(params, key, "") or "").strip()
            for key in ("target_username", "target_label", "target_ref")
        ) if params is not None else False
    if _continue_edit_allowed:
        # L1 classified this turn as continuing/correcting the open checkout
        # (either relation=edit or relation=continue) while its one-field
        # editor is open.  Route it to that existing editor: the stage itself
        # already states what answer is expected, and a plain correction must
        # not reset the durable intake just because the model chose
        # "continue" rather than "edit" (LP-SEMANTIC-E2E DEF-1).
        # Ordinary chat (relation=new or no open draft) never reaches this
        # branch and is answered by the Writer without touching the draft.
        # The edit parser must see the user's actual wording, not a model
        # paraphrase of it.
        text = body or description.strip()
        if not text:
            return True
        return bool(await _handle_intake_edit_text(message, previous, text))
    continued = (_continuable_session(previous, product)
                 if relation_continues else None)
    if (continued is not None and product is ProductKey.AVATAR
            and continued.stage == "awaiting_image"):
        if raw_seconds is not None:
            continued.duration_seconds = raw_seconds
        if description.strip() and not continued.description:
            continued.description = description.strip()
        sent = await _send_session_message(
            message, continued, panel.prompt_view(continued), mention=False)
        return await _report_execute_outcome(message, continued, sent)
    if continued is not None and product not in INTAKE_PRODUCTS \
            and continued.stage != "awaiting_image":
        # The same open draft continues: this L1-classified turn answers its
        # open question rather than starting a second order, so a Telegram
        # reply is not mandatory for a legitimate continuation.
        if product is ProductKey.TASK and _pending_task_media:
            _merge_session_media_refs(continued, _pending_task_media)
        if raw_seconds is not None:
            continued.duration_seconds = raw_seconds
        if continued.stage == PANEL_TIER_WAIT_STAGE \
                and raw_seconds is not None:
            # A named term in the next L1 turn is the manual pick inside the
            # nearest-term warning; the same CAS decides against timeout/cancel.
            try:
                resolved = await _sessions_call(
                    "resolve_tier_wait",
                    continued.token, _store_now(), tier_id="",
                    duration_seconds=int(raw_seconds))
            except Exception as exc:      # noqa: BLE001 — keep the open order
                await _reply_intake_failure(message, exc)
                return True
            if resolved is not None:
                _cancel_tier_wait_wake(resolved.token)
                await _continue_tier_wait(
                    message, service, resolved, manual=True)
                return True
        if continued.stage == "awaiting_duration":
            duration = await _resolve_natural_duration_scoped(
                service, product, raw_seconds, chat_id=chat_id)
            if duration is not None:
                continued.duration_seconds = duration
                if description.strip() and not continued.description:
                    continued.description = description.strip()
                if product in (ProductKey.PERSONALITY, ProductKey.TASK) \
                        and not continued.description.strip():
                    continued.stage = "awaiting_description"
                    sent = await _send_session_message(
                        message, continued, panel.prompt_view(continued),
                        mention=False)
                elif product is ProductKey.AVATAR \
                        and not continued.image_file_id:
                    continued.stage = "awaiting_image"
                    sent = await _send_session_message(
                        message, continued, panel.prompt_view(continued),
                        mention=False)
                else:
                    continued.stage = "preview"
                    sent = await _render_session_preview_outcome(
                        message, continued, mention=False)
            else:
                sent = await _send_duration_choice_outcome(message, continued)
            return await _report_execute_outcome(message, continued, sent)
        if continued.stage in ("awaiting_description",
                               "awaiting_clarification"):
            text = body if product is ProductKey.TASK else description.strip() or body
            media_answer = (
                _session_awaits_media(continued)
                and _extract_image_file_id(message) is not None)
            if text or media_answer:
                return bool(await _consume_pending_session(
                    message, continued, text,
                    capture_media=not _media_captured))
    if continued is not None and product in INTAKE_PRODUCTS \
            and continued.stage == PANEL_TIER_WAIT_STAGE \
            and raw_seconds is not None:
        try:
            resolved = await _sessions_call(
                "resolve_tier_wait",
                continued.token, _store_now(), tier_id="",
                duration_seconds=int(raw_seconds))
        except Exception as exc:      # noqa: BLE001 — keep the open order
            await _reply_intake_failure(message, exc)
            return True
        if resolved is not None:
            _cancel_tier_wait_wake(resolved.token)
            await _continue_tier_wait(
                message, service, resolved, manual=True)
            return True
    if product in INTAKE_PRODUCTS:
        # Same durable intake and same panel callbacks as /shop: the
        # moderation executor stays the single execution path. The moderation
        # intent parser is the plan of an already-started order (contract E5).
        established_params: dict = {}
        if params is not None:
            for key in ("action", "duration_seconds", "target_username",
                        "target_label", "target_ref", "indefinite", "cadence",
                        "schedule", "match_media", "effect_duration_seconds"):
                value = getattr(params, key, None)
                if value not in (None, "", False, 0, {}, []):
                    established_params[key] = value
        intake = _get_intake()
        session = (_continuable_session(previous, product)
                   if relation_continues else None)
        recovered_intake_id = ""

        def _established_for(session_id: str) -> dict:
            if intake is None or not session_id:
                return {}
            try:
                snapshot = intake.session_snapshot(
                    user_id=user_id, chat_id=chat_id,
                    session_id=session_id)
            except Exception:      # noqa: BLE001 — choice is best effort
                snapshot = None
            return _checkout_intent_fields(
                getattr(snapshot, "intent", None))

        def _old_view_for(session_id: str):
            if intake is None or not session_id:
                return None
            try:
                return intake.session_view(
                    user_id=user_id, chat_id=chat_id,
                    session_id=session_id)
            except Exception:      # noqa: BLE001 — choice is best effort
                return None

        def _old_revision_for(session_id: str) -> int:
            if intake is None or not session_id:
                return 0
            try:
                snapshot = intake.session_snapshot(
                    user_id=user_id, chat_id=chat_id,
                    session_id=session_id)
            except Exception:      # noqa: BLE001 — choice is best effort
                return 0
            return int(getattr(snapshot, "revision", 0) or 0)

        preview_edit_revision = None
        if (session is None and previous is not None
                and previous.product_key is product
                and previous.stage in ("preview", "intake_preview")
                and previous.intake_session_id and intake is not None
                and relation_continues):
            # Current preview: a materially different action/target is the
            # exact ambiguity where relation=edit alone cannot say whether the
            # person corrects this order or starts another.  Keep the old
            # intake untouched and ask a specific, truthful choice.
            old_id = str(previous.intake_session_id)
            old_established = _established_for(old_id)
            if relation == INTAKE_RELATION_EDIT:
                if _material_checkout_mismatch(old_established, params):
                    return await _present_checkout_choice(
                        message, previous, product=product, params=params,
                        description=description or body,
                        raw_seconds=raw_seconds, old_intake_id=old_id,
                        old_established=old_established,
                        old_revision=_old_revision_for(old_id),
                        old_view=_old_view_for(old_id))
                # Same action/target: this is a true correction of the current
                # preview (for example a new term), not a new order.
                session = previous
                preview_edit_revision = _old_revision_for(old_id)

        if (session is None and previous is None and relation_continues
                and intake is not None):
            # A missing panel draft may still have its durable order.  A
            # materially different action/target is not silently applied: the
            # specific edit-vs-new choice is shown and the old intake is left
            # untouched.  Same-action corrections continue normally.
            recovered = intake.latest_open_session(
                user_id=user_id, chat_id=chat_id,
                product_key=product.value, thread_id=_thread_id_of(message))
            if recovered is not None:
                old_id = str(recovered.session_id)
                old_established = _established_for(old_id)
                mismatch = _material_checkout_mismatch(
                    old_established, params)
                if mismatch and relation == INTAKE_RELATION_EDIT:
                    return await _present_checkout_choice(
                        message, None, product=product, params=params,
                        description=description or body,
                        raw_seconds=raw_seconds, old_intake_id=old_id,
                        old_established=old_established,
                        old_revision=_old_revision_for(old_id),
                        old_view=_old_view_for(old_id))
                if mismatch:
                    # "continue" cannot silently change the established
                    # action; a different action starts a distinct order.
                    recovered_intake_id = ""
                else:
                    recovered_intake_id = old_id
        if (session is not None and relation_continues
                and session.stage == "awaiting_description"):
            # One continuation mechanism for every product and for plain and
            # reply text alike: the existing consumer owns content
            # confirmation (`content_required`) before any intake/preview.
            # The structured L1 parameters of this turn (duration, action,
            # target) are the authoritative read of the current message; they
            # must reach the same intake instead of being dropped before the
            # specialized parser.  The raw turn text is the identity source.
            text = description.strip() or body
            if text:
                if await _consume_pending_session(
                        message, session, text,
                        established=established_params, user_text=body):
                    return True
                # The same consumer did run; a no-progress clarification must
                # not fall through to a second describe.  The turn is still
                # handled while its draft exists (the old direct call reported
                # the same state), otherwise Direct may answer normally.
                current = _sessions.get(chat_id, user_id)
                return bool(current is not None
                            and current.token == session.token)
        if session is None:
            try:
                session = await _sessions.run_async("create",
                    chat_id=chat_id, user_id=user_id, product_key=product,
                    duration_seconds=raw_seconds,
                    stage="awaiting_description",
                    panel_message_id=getattr(message, "message_id", None),
                    thread_id=_thread_id_of(message))
            except Exception as exc:      # noqa: BLE001 — live 2.58.325:
                # a transient SQLite writer lock in `_sessions.create` used to
                # escape to Direct and became the misleading generic "only via
                # vote" refusal.  Keep the turn handled and say the concrete
                # condition; nothing was charged or executed.
                logger.warning("[shop-panel] draft create failed",
                               exc_info=True)
                persisted = bool(recovered_intake_id)
                if not persisted:
                    persisted = await _persist_intake_request(
                        message, user_id=user_id, chat_id=chat_id,
                        product=product, text=description or body,
                        duration_seconds=raw_seconds,
                        established=established_params or None)
                if _is_store_busy(exc):
                    text = ("Сейчас не получается сохранить оформление. ")
                else:
                    text = "Не удалось открыть оформление. "
                text += ("Запрос не исполнен — "
                         + ("запрос сохранён, повтори, чтобы продолжить."
                            if persisted else
                            "повтори просьбу."))
                await _reply(message, text)
                return True
            if recovered_intake_id:
                session.intake_session_id = recovered_intake_id
            if previous is not None:
                await _close_session_surface(_bot_of(message), previous)
        else:
            # Continue the same durable intake so its session id and stored
            # parameters are not thrown away; new values from this turn still
            # win during parsing.
            if raw_seconds is not None:
                session.duration_seconds = raw_seconds
            # The checkout anchor is the message that *started* the checkout.
            # A later answer must never turn this user message into the
            # shop-owned panel pointer: ``panel_message_from_bot`` would stay
            # true and the temporary-window sweep could delete the user's
            # conversational message as if it were a disposable bot card.
            # The live window is tracked separately by ``session_message_id``.
        try:
            outcome = await _handle_intake_describe(
                message, session, description or body,
                established=established_params or None,
                expected_revision=preview_edit_revision,
                consume_retry=preview_edit_revision is not None,
                # The L1 description is a semantic paraphrase and may omit
                # the identity the user actually typed.  The raw turn text is
                # the authoritative source for an explicit target key.
                user_text=body)
        except Exception as exc:      # noqa: BLE001 — never lose the turn to
            # the generic Direct refusal: keep the durable draft and report the
            # concrete failure so the user can retry the same order.
            logger.warning("[shop-panel] intake start failed", exc_info=True)
            await _reply(
                message,
                ("Сейчас не получается сохранить оформление. "
                 "Повтори попытку."
                 if _is_store_busy(exc) else
                 "Не удалось подготовить оформление. Параметры сохранены — "
                 "попробуй ещё раз."))
            return True
        try:
            return await _report_execute_outcome(message, session, outcome)
        except Exception:      # noqa: BLE001 — the checkout result was already
            # rendered by `_handle_intake_describe`; a post-render read failure
            # must not be replaced by Direct's generic refusal.
            logger.warning("[shop-panel] intake report failed", exc_info=True)
            return True
    if product is ProductKey.TASK and not description.strip():
        # A task is the user's own wording; never invent a shorter paraphrase.
        description = body
    duration = await _resolve_natural_duration_scoped(
        service, product, raw_seconds, chat_id=chat_id)
    nearest_offers = []
    nearest = None
    exact_offers = []
    if duration is None and raw_seconds is not None:
        # Owner 2026-12-08: a named term with no exact finite tier must offer
        # the nearest real term with an explicit warning, not a silent default
        # and not only a generic chooser.  Offers come from the same scoped
        # catalog/pricing path as the buy buttons.
        try:
            views = await _load_views(service, user_id, chat_id)
            view = next((item for item in views
                         if item.product.key is product), None)
            nearest_offers = list(view.offers) if view is not None else []
            exact_offers = [
                offer for offer in nearest_offers
                if offer.can_purchase and not offer.indefinite
                and int(offer.duration_seconds or 0) == int(raw_seconds)
            ]
            nearest = _nearest_offer(nearest_offers, raw_seconds)
        except PanelUnavailable:
            nearest = None
    if len(exact_offers) > 1:
        # Two real tiers share the requested duration.  This is not "no such
        # tariff": keep the established duplicate-duration chooser so the user
        # picks the stable tier id and the price is never silently assumed.
        duration = None
        stage = "awaiting_duration"
    elif len(exact_offers) == 1:
        # The scoped offer set has one exact term even if the metadata helper
        # could not commit it; continue with the normal preview path.
        duration = int(raw_seconds)
        if product is ProductKey.AVATAR:
            stage = "awaiting_image"
        else:
            stage = ("awaiting_description"
                     if product in (ProductKey.PERSONALITY, ProductKey.TASK)
                     and not description.strip() else "preview")
    elif nearest is not None:
        duration = int(nearest.duration_seconds or 0)
        stage = PANEL_TIER_WAIT_STAGE
    elif duration is None:
        # Only when the catalog has real tiers and the request did not name a
        # valid one: ask for the term instead of silently picking a tariff.
        stage = "awaiting_duration"
    elif product in (ProductKey.PERSONALITY, ProductKey.TASK) \
            and not description.strip():
        stage = "awaiting_description"
    elif product is ProductKey.AVATAR:
        stage = "awaiting_image"
    else:
        stage = "preview"
    session = await _sessions.run_async("create",
        chat_id=chat_id, user_id=user_id, product_key=product,
        duration_seconds=duration, stage=stage,
        panel_message_id=getattr(message, "message_id", None),
        thread_id=_thread_id_of(message))
    if previous is not None:
        await _close_session_surface(_bot_of(message), previous)
    session.description = description.strip() if description else ""
    if product is ProductKey.TASK and _pending_task_media:
        _merge_session_media_refs(session, _pending_task_media)
    if stage == PANEL_TIER_WAIT_STAGE:
        rendered = await _begin_tier_wait(
            message, session, nearest_offers,
            requested_seconds=int(raw_seconds or 0))
        sent = SendOutcome(rendered, "sent" if rendered else "transport_error")
    elif stage == "preview":
        sent = await _render_session_preview_outcome(
            message, session, mention=False)
    elif stage == "awaiting_duration":
        sent = await _send_duration_choice_outcome(message, session)
    else:
        sent = await _send_session_message(
            message, session, panel.prompt_view(session), mention=False)
    return await _report_execute_outcome(message, session, sent)


def _plan_carries_moderation_fields(params) -> bool:
    """True when the plan uses the moderation parameter contract.

    ``action``/``target_*``/``match_media`` belong to the moderation service
    schema.  A plan that names one of them is a moderation read even when the
    model put the service label in another bucket (live final-accept S2: a
    bare numeric target arrived as ``service_id=task``; ``@adminbot`` as
    ``personality``).  This is plan-shape validation, not a second semantic
    classifier: the action/target still go through the canonical moderation
    resolver, and the server verifies identity and permission.
    """
    if params is None:
        return False
    for key in ("action", "target_username", "target_label", "target_ref",
                "match_media"):
        value = getattr(params, key, None)
        if isinstance(value, str) and value.strip():
            return True
        if value not in (None, "", False, 0, {}, []):
            return True
    return False


def _natural_product(value: str) -> ProductKey | None:
    try:
        product = ProductKey(str(value))
    except (TypeError, ValueError):
        return None
    # F9: `shop_catalog.NATURAL_PRODUCTS` is the single source of truth for
    # the service ids the L1 plan may name.
    return product if product.value in NATURAL_PRODUCT_VALUES else None


def _duration_from_catalog(service, product: ProductKey,
                           raw_seconds: int | None, catalog) -> int | None:
    if product is ProductKey.IMAGE_GENERATION:
        return 0
    spec = catalog.get_spec(product)
    effective = catalog.effective(product)
    free_mode = (str(getattr(effective, "payment_mode", "") or "").lower()
                 == PAYMENT_MODE_FREE
                 or effective.pricing_mode is PricingMode.FREE)
    if effective.tiers and not free_mode:
        # Only finite, purchasable, exactly matching terms can be committed
        # from a natural request. Indefinite is never coerced to a number, and
        # two tiers sharing the same duration must not silently resolve to the
        # first one — the real term chooser (which carries the stable tier id)
        # is used instead.  In free mode saved tariffs are not conditions of
        # the term: any supported duration is accepted without a matching tier.
        if raw_seconds is None:
            return None
        matches = [
            tier for tier in effective.tiers
            if not tier.indefinite
            and effective.tier_supported(tier)
            and tier.duration_seconds == int(raw_seconds)
        ]
        return int(raw_seconds) if len(matches) == 1 else None
    if raw_seconds is None:
        return int(spec.default_duration_seconds or 0)
    return int(raw_seconds)


def _resolve_natural_duration(service, product: ProductKey,
                              raw_seconds: int | None,
                              chat_id: int | None = None) -> int | None:
    """Срок из просьбы; ``None`` только когда нужен выбор реального тарифа.

    Sync helper for legacy callers/tests; production async path below uses the
    scoped catalog. No user term is silently clamped to an example tier.
    """
    getter = getattr(service, "catalog_for", None)
    if callable(getter):
        # Production contract: scope resolution is async. A sync caller must
        # use the metadata catalog only for spec defaults; price tiers are
        # handled by the async path.
        return _duration_from_catalog(
            service, product, raw_seconds, service.catalog)
    return _duration_from_catalog(
        service, product, raw_seconds, service.catalog)


async def _resolve_natural_duration_scoped(service, product: ProductKey,
                                           raw_seconds: int | None,
                                           chat_id: int | None = None
                                           ) -> int | None:
    getter = getattr(service, "catalog_for", None)
    catalog = await getter(chat_id) if callable(getter) else service.catalog
    return _duration_from_catalog(service, product, raw_seconds, catalog)


def _nearest_offer(offers, requested_seconds: int | None):
    """Nearest real finite purchasable offer; tie wins the shorter term."""
    try:
        requested = int(requested_seconds or 0)
    except (TypeError, ValueError):
        return None
    if requested <= 0:
        return None
    usable = [
        offer for offer in offers
        if getattr(offer, "can_purchase", False)
        and not getattr(offer, "indefinite", False)
        and int(getattr(offer, "duration_seconds", 0) or 0) > 0
    ]
    if not usable:
        return None
    return min(usable, key=lambda offer: (
        abs(int(offer.duration_seconds) - requested),
        int(offer.duration_seconds),
    ))


def _store_now() -> datetime:
    """Use the durable store's clock so tests/deadlines agree with the sweep."""
    clock = (getattr(_sessions, "_now_fn", None)
             or getattr(_sessions, "_now", None))
    if callable(clock):
        try:
            return clock()
        except Exception:      # noqa: BLE001 — fall back to the handler seam
            pass
    return _now()


async def _begin_tier_wait(target, session: panel.PanelSession, offers, *,
                           requested_seconds: int) -> bool:
    """Persist + render the explicit nearest-term warning for one draft."""
    chosen = _nearest_offer(offers, requested_seconds)
    if chosen is None:
        return False
    timeout = resolve_panel_tier_wait_seconds(session.chat_id)
    session.stage = PANEL_TIER_WAIT_STAGE
    session.tier_wait = {
        **_tier_wait_storage(
            session.chat_id, requested_seconds=int(requested_seconds),
            chosen=chosen, deadline=_store_now()),
        "warned": False,
        "deadline_epoch": 0,
    }
    if await _sessions.run_async("save", session) is None:
        return False
    view = panel.tier_wait_view(
        session, list(offers), requested_seconds=int(requested_seconds),
        chosen_tier_id=session.tier_wait.get("chosen_tier_id"),
        chosen_duration_seconds=session.tier_wait.get(
            "chosen_duration_seconds"),
        timeout_seconds=int(timeout),
        vote=session.product_key in INTAKE_PRODUCTS)
    rendered = bool(await _edit_session_message(target, session, view))
    if rendered:
        # The editable window starts only after the warning was delivered.
        # A failed transport keeps it unwarned for the /shop resume path.
        deadline = _store_now() + timedelta(seconds=max(1, int(timeout)))
        session.tier_wait = {
            **session.tier_wait,
            "warned": True,
            "deadline_epoch": int(deadline.timestamp()),
        }
        await _sessions.run_async("save", session)
        _schedule_tier_wait_wake(session.token, deadline)
    return rendered


def _tier_wait_storage(chat_id: int | None, *,
                       requested_seconds: int,
                       chosen: object,
                       deadline: datetime) -> dict:
    tier = getattr(chosen, "tier", None)
    return {
        "requested_seconds": int(requested_seconds),
        "chosen_tier_id": str(getattr(tier, "tier_id", "") or ""),
        "chosen_duration_seconds": int(
            getattr(chosen, "duration_seconds", 0) or 0),
        "deadline_epoch": int(deadline.timestamp()),
        "resolved": "",
    }


async def _send_duration_choice_outcome(
        target, session: panel.PanelSession) -> SendOutcome:
    service = get_shop_panel_service()
    if service is None:
        ok = await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session, "магазин недоступен"))
        return _delivery_outcome(session, ok)
    try:
        views = await _load_views(service, session.user_id, session.chat_id)
    except PanelUnavailable as exc:
        ok = await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session, str(exc)))
        return _delivery_outcome(session, ok)
    view = next((item for item in views
                 if item.product.key is session.product_key), None)
    offers = list(view.offers) if view is not None else []
    ok = await _edit_session_message(
        target, session, panel.duration_choice_view(session, offers))
    return _delivery_outcome(session, ok)


async def _send_duration_choice(target, session: panel.PanelSession) -> bool:
    return bool(await _send_duration_choice_outcome(target, session))


async def _consume_pending_session(message, session: panel.PanelSession,
                                   text: str, *,
                                   established: Mapping | None = None,
                                   user_text: str = "",
                                   capture_media: bool = True) -> bool:
    """Ответ на уже заданный вопрос сессии (в т.ч. reply на сообщение бота)."""
    if not await _touch_session_activity(session):
        return False
    if session.product_key is ProductKey.TASK \
            and session.stage != "awaiting_clarification" and capture_media:
        try:
            await _collect_task_media_refs(
                message, session=session,
                service=get_shop_panel_service())
        except Exception:
            logger.debug("[shop-panel] pending task media capture failed",
                         exc_info=True)
    if session.stage == "awaiting_clarification":
        body = str(text or "").strip()
        if session.product_key is not ProductKey.TASK:
            return False
        media_answer = (_session_awaits_media(session)
                        and _extract_image_file_id(message) is not None)
        if not body and not media_answer:
            return False
        return await _recompile_clarified_task(
            message, session, body, capture_media=capture_media)
    if session.stage == "awaiting_description":
        body = str(text or "").strip()
        if not body:
            return False
        if session.content_required:
            session.description = body
            _reset_task_role_selections(session)
            session.stage = "awaiting_content_confirm"
            session.content_confirmed = False
            session.duration_seconds = 0
            session.tier_id = None
            session.tariff_deadline_epoch = None
            _reset_clarify_guard(session)
            saved = await _save_pending_transition(
                session, expect_stage="awaiting_description")
            if saved is None:
                session.stage = "awaiting_description"
                return False
            session = saved
            return bool(await _edit_session_message(
                message, session, panel.content_confirm_view(session)))
        if session.product_key in INTAKE_PRODUCTS:
            delivered = await _handle_intake_describe(
                message, session, body, established=established,
                user_text=user_text)
            # A panel edit/send can fail for an old or removed prompt.  Do not
            # swallow the turn: falling through lets Direct answer the current
            # message instead of leaving it silent.
            return bool(delivered)
        previous_stage = session.stage
        session.description = body
        _reset_task_role_selections(session)
        session.stage = "preview"
        _reset_clarify_guard(session)
        saved = await _save_pending_transition(
            session, expect_stage=previous_stage)
        if saved is None:
            session.stage = previous_stage
            return False
        session = saved
        if not await _render_session_preview(message, session, mention=False):
            session.stage = "awaiting_description"
            return False
        return True
    if session.stage == "awaiting_image":
        file_id = _extract_image_file_id(message)
        if not file_id:
            return False
        previous_stage = session.stage
        session.image_file_id = file_id
        needs_term = (session.product_key is ProductKey.AVATAR
                      and int(session.duration_seconds or 0) <= 0)
        session.stage = "awaiting_duration" if needs_term else "preview"
        _reset_clarify_guard(session)
        saved = await _save_pending_transition(
            session, expect_stage=previous_stage)
        if saved is None:
            session.stage = previous_stage
            return False
        session = saved
        if needs_term:
            if not await _send_duration_choice(message, session):
                session.stage = "awaiting_image"
                await _sessions.run_async("save", session)
                return False
            return True
        if not await _render_session_preview(message, session, mention=False):
            session.stage = "awaiting_image"
            return False
        return True
    return False


def _merge_clarification(description: str, answer: str) -> str:
    """Keep the whole proposal and append the user's answer for re-planning."""
    base = str(description or "").strip()
    extra = str(answer or "").strip()
    if not base:
        return extra
    if not extra:
        return base
    return f"{base}\n\nУточнение: {extra}"


async def _clarification_offer(service, session: panel.PanelSession):
    """Current real offer for the question card; never invented."""
    try:
        _view, offer, _error = await panel.preview_for_session(service, session)
        return offer
    except Exception:      # noqa: BLE001 — card still asks without a price
        logger.info("[shop-panel] clarification offer unavailable",
                    exc_info=True)
        return None


async def _ask_task_clarification(target, session: panel.PanelSession,
                                  offer, exc: PlanClarificationRequired) -> bool:
    """Persist the question state and render exactly the missing parameter."""
    session.stage = "awaiting_clarification"
    panel.set_session_task_plan_error(
        session, kind="clarification", parameter=exc.parameter,
        question=exc.question, options=getattr(exc, "options", ()) or ())
    guard = getattr(session, "clarify_guard", None)
    if isinstance(guard, Mapping) \
            and str(guard.get("key") or "") != _clarify_guard_key(session):
        _reset_clarify_guard(session)
    if await _sessions.run_async("save", session) is None:
        logger.info("[shop-panel] stale clarification save ignored | token=%s",
                    session.token)
        return False
    await _edit_session_message(
        target, session,
        panel.clarification_view(session, offer, exc.question))
    return True


async def _recompile_clarified_task(target, session: panel.PanelSession,
                                    answer: str, *,
                                    capture_media: bool = True) -> bool:
    """Apply the answer and re-run the *same* planner before any charge.

    A still-missing parameter is asked again; a complete plan returns to the
    normal preview where the buyer explicitly confirms. The answer never
    creates an order by itself. A media answer may carry no text (bare photo):
    the stored attachment is supplied to the planner through media_refs.
    """
    service = get_shop_panel_service()
    session.description = _merge_clarification(session.description, answer)
    if capture_media:
        try:
            extra_refs = await _collect_task_media_refs(
                target, session=session, service=service)
            del extra_refs
        except Exception:
            logger.debug("[shop-panel] clarification media capture failed",
                         exc_info=True)
    planner = getattr(service, "task_planner_available", None)
    if service is None or not callable(planner) or not planner():
        session.stage = "preview"
        if await _sessions.run_async("save", session) is None:
            return False
        return await _render_session_preview(target, session, mention=False)
    try:
        plan = await service.compile_task_plan(
            chat_id=session.chat_id, text=session.description,
            duration_seconds=session.duration_seconds,
            buyer_user_id=session.user_id,
            media_refs=getattr(session, "media_refs", None),
            selected_addressee_user_id=getattr(
                session, "task_addressee_user_id", None),
            selected_author_user_id=getattr(
                session, "task_author_user_id", None),
            reply_target=getattr(session, "reply_target", None),
            thread_id=getattr(session, "thread_id", None))
    except PlanClarificationRequired as exc:
        panel.set_session_task_plan_error(
            session, kind="clarification", parameter=exc.parameter,
            question=exc.question, options=getattr(exc, "options", ()) or ())
        offer = await _clarification_offer(service, session)
        await _ask_task_clarification(target, session, offer, exc)
        return True
    except Exception:      # noqa: BLE001 — honest retry, never a silent plan
        logger.warning("[shop-panel] clarification recompile failed",
                       exc_info=True)
        panel.set_session_task_plan_error(
            session, kind="unavailable", reason="task_plan_unavailable")
        session.stage = "preview"
        if await _sessions.run_async("save", session) is None:
            return False
        view, _offer, _error = await panel.preview_for_session(service, session)
        if view is None:
            view = panel.unavailable_session_view(
                session, "не удалось проверить поручение")
        else:
            free = panel.is_free_offer(_offer)
            view = panel.with_notice(
                view, "Не удалось проверить поручение. "
                      "Попробуй подтвердить ещё раз.")
        await _edit_session_message(target, session, view)
        return True
    if isinstance(plan, Mapping) and plan:
        panel.set_session_task_plan(session, plan)
    session.stage = "preview"
    _reset_clarify_guard(session)
    if await _sessions.run_async("save", session) is None:
        return False
    if not await _render_session_preview(target, session, mention=False):
        session.stage = "awaiting_clarification"
        await _sessions.run_async("save", session)
        return False
    return True


async def open_task_clarification(target, *, text: str,
                                  duration_seconds: int | None,
                                  question: str, parameter: str = "",
                                  options=()) -> bool:
    """Open a durable panel question for a non-panel checkout path.

    The legacy ``/shop buy`` command still calls ``start_purchase`` directly;
    when the pre-payment planner asks for a parameter, it resumes in the same
    durable panel session instead of replying with a dead-end error.
    """
    service = get_shop_panel_service()
    await _bind_event_delivery(target)
    user = getattr(target, "from_user", None)
    chat = getattr(target, "chat", None)
    if service is None or user is None or chat is None:
        return False
    source_chat = _source_chat_id(target)
    previous = _sessions.get(source_chat, int(user.id))
    session = await _sessions.run_async("create",
        chat_id=source_chat, user_id=int(user.id),
        product_key=ProductKey.TASK,
        duration_seconds=(int(duration_seconds)
                          if duration_seconds is not None else 0),
        stage="awaiting_clarification",
        panel_message_id=getattr(target, "message_id", None),
        thread_id=_thread_id_of(target))
    if previous is not None:
        await _close_session_surface(_bot_of(target), previous)
    session.description = str(text or "").strip()
    if parameter:
        panel.set_session_task_plan_error(
            session, kind="clarification", parameter=parameter,
            question=question, options=options)
    try:
        await _collect_task_media_refs(target, session=session,
                                       service=service)
    except Exception:
        logger.debug("[shop-panel] open clarification media capture failed",
                     exc_info=True)
    if await _sessions.run_async("save", session) is None:
        return False
    offer = await _clarification_offer(service, session)
    view = panel.clarification_view(session, offer, question)
    return bool(await _send_session_message(target, session, view,
                                            mention=False))


# ---------------------------------------------------------------------------
# semantic intake (moderation / personality_vote)
# ---------------------------------------------------------------------------
def _session_reply_target(session: panel.PanelSession):
    data = session.reply_target
    if not data:
        return None
    try:
        from services.shop_moderation_intent import ReplyTarget
        return ReplyTarget(
            user_id=data.get("user_id"), username=data.get("username", ""),
            name=data.get("name", ""), message_id=data.get("message_id"),
            message_date=data.get("message_date"),
            thread_id=data.get("thread_id"),
            is_bot=bool(data.get("is_bot", False)))
    except Exception:      # noqa: BLE001
        return None


def _intake_clarification_made_progress(before, after, outcome) -> bool:
    """True when a clarification would visibly change the panel.

    The only effect of a repeated clarification is rendering the panel.  A
    re-parse can change a durable parameter (for example the parser returns a
    different ``duration_seconds`` on the appended text) while the rendered
    question stays byte-identical; Telegram then answers "message is not
    modified" and the turn was silently swallowed.  Compare the *rendered*
    clarification (status/question/missing category/preview/text), not the raw
    parameter fingerprint, so an unchanged card falls through to Direct and a
    genuinely changed card (or a preview) still renders.
    """
    if before is None or after is None:
        return True
    if getattr(outcome, "status", "") != INTAKE_CLARIFICATION:
        return True

    def _missing_category(value) -> str:
        token = str(value or "")
        if token.startswith("target"):
            return "target"
        if token.startswith("duration"):
            return "duration"
        return token

    def _shape(item):
        return (
            str(getattr(item, "status", "") or ""),
            str(getattr(item, "question", "") or ""),
            tuple(sorted(
                _missing_category(value)
                for value in (getattr(item, "missing", ()) or ()))),
            json.dumps(dict(getattr(item, "preview", {}) or {}),
                       sort_keys=True, ensure_ascii=False, default=str),
            str(getattr(item, "text", "") or ""),
        )

    return _shape(before) != _shape(after)


async def _handle_intake_describe(message, session: panel.PanelSession,
                                  text: str,
                                  established: Mapping | None = None,
                                  replace_proposal: bool = False,
                                  expected_revision: int | None = None,
                                  consume_retry: bool = False,
                                  user_text: str = ""
                                  ) -> SendOutcome:
    if not await _touch_session_activity(session):
        return SendOutcome(False, "expired")
    intake = _get_intake()
    if intake is None:
        ok = await _edit_session_message(
            message, session,
            panel.unavailable_session_view(session,
                                           "сервис предложений недоступен"))
        return _delivery_outcome(session, ok)
    before = None
    snapshot = None
    durable_target_absent = False
    if session.intake_session_id:
        try:
            before = intake.session_view(
                user_id=session.user_id, chat_id=session.chat_id,
                session_id=session.intake_session_id)
            snapshot = intake.session_snapshot(
                user_id=session.user_id, chat_id=session.chat_id,
                session_id=session.intake_session_id)
        except Exception:      # noqa: BLE001 — drift falls back to old render
            logger.warning("[shop-panel] intake pre-read failed | token=%s",
                           session.token, exc_info=True)
            before, snapshot = None, None
        if snapshot is not None and not _session_thread_scope_ok(
                session.thread_id, snapshot):
            # The panel pointer names a durable checkout opened in another
            # forum topic.  It is not this turn's state: start a fresh session
            # in this topic instead of reading/restoring the other one.
            logger.info("[shop-panel] intake topic scope mismatch | token=%s",
                        session.token)
            session.intake_session_id = ""
            before, snapshot = None, None
        durable_target_scoped = bool(
            snapshot is not None
            and is_target_scoped_missing(
                getattr(snapshot, "missing", ()) or ()))
        durable_target_absent = bool(
            durable_target_scoped
            and not has_source_unavailable_target(snapshot))
        if durable_target_scoped:
            # The durable checkout itself is waiting for a participant
            # (generic ``target`` or a typed ``target*`` clarification).
            # A saved panel pointer is stale provenance, not an identity; the
            # typed source-unavailable pending answer lives in the durable
            # intent and is re-read from there when the card is answered.
            session.reply_target = None
    previous_reply_target = (
        dict(session.reply_target)
        if isinstance(getattr(session, "reply_target", None), Mapping)
        else None)
    previous_description = getattr(session, "description", "")
    retry = None
    if consume_retry:
        # A newly supplied edit owns the current preview; an older failed
        # correction marker must not override its revision/goal.
        _drop_intake_retry_marker(session)
    elif isinstance(getattr(session, "reply_target", None), Mapping):
        retry = session.reply_target.get(_INTAKE_RETRY_KEY)
    if (isinstance(retry, Mapping)
            and isinstance(retry.get("established"), Mapping)):
        # A retry after a technical failure keeps the correction's typed
        # goal; only the fresh user text is re-read, not the old proposal.
        if established is None:
            established = dict(retry["established"])
        marker_revision = int(retry.get("expected_revision") or 0)
        if expected_revision is None and marker_revision > 0:
            expected_revision = marker_revision
        replace_proposal = True
    reply = _reply_target(message)
    # Real transport provenance: only a reply to the exact live card is "the
    # question being answered".  Any other Telegram reply (a human's message
    # or an ordinary own-bot message) is an explicit source of this turn.
    reply_is_current_card = bool(
        reply is not None and _is_reply_to_session(message, session))
    if durable_target_absent and reply is not None \
            and getattr(reply, "is_bot", False):
        # No established participant: replying to a bot message (including
        # the live question card) is not a new identity.
        reply = None
        reply_is_current_card = False
    if reply is not None and not getattr(reply, "is_bot", False):
        session.reply_target = {
            "user_id": reply.user_id, "username": reply.username,
            "name": reply.name, "message_id": reply.message_id,
            "is_bot": bool(reply.is_bot),
        }
    elif reply_is_current_card:
        # The card asked the question; it is not an identity.  The established
        # person (not a fake reply) stands in for this answer.
        if isinstance(getattr(session, "reply_target", None), Mapping) \
                and any(session.reply_target.get(key)
                        for key in ("user_id", "username", "message_id")):
            reply = _session_reply_target(session)
    elif reply is None and isinstance(
            getattr(session, "reply_target", None), Mapping) \
            and any(session.reply_target.get(key)
                    for key in ("user_id", "username", "message_id")):
        # No fresh reply: an established addressee survives the clarification.
        reply = _session_reply_target(session)
    # An ordinary non-card bot reply is passed through unchanged: it is an
    # actual target choice and must not be overwritten by the stored human.
    try:
        outcome = await intake.describe(
            user_id=session.user_id, chat_id=session.chat_id,
            product_key=session.product_key.value, text=text,
            reply=reply, reply_is_current_card=reply_is_current_card,
            session_id=session.intake_session_id or "",
            duration_seconds=session.duration_seconds,
            established=established, thread_id=session.thread_id,
            replace_proposal=replace_proposal,
            expected_revision=expected_revision,
            user_text=user_text,
            entities=getattr(message, "entities", None))
    except Exception:      # noqa: BLE001 — a storage/transport failure here
        # is not a parse failure: let the caller classify it (busy vs generic)
        # instead of silently replacing it with "не удалось разобрать
        # действие".  The durable intake session is unchanged on failure.
        logger.warning("[shop-panel] intake describe failed", exc_info=True)
        raise
    if outcome.session_id:
        session.intake_session_id = outcome.session_id
    if getattr(outcome, "reason", "") == "target_own_bot":
        # The target is the bot itself: a real server prohibition, not an
        # unknown/ambiguous participant.  Finish the checkout cleanly, remove
        # the open window and send exactly one truthful reply; no order,
        # invoice, vote or other obligation is created.
        session.stage = "cancelled"
        session.tier_wait = None
        saved = await _sessions.run_async("save", session)
        if saved is None:
            # A newer panel owns the surface; do not delete its card or emit
            # an obsolete terminal refusal.  Durable intake state and UI now
            # disagree only if we proceed.
            return SendOutcome(False, "superseded")
        await _close_session_surface(_bot_of(message), session)
        session.session_message_id = None
        await _reply(message, outcome.text or
                     "Это действие относится к самому боту: так нельзя. "
                     "Ничего не исполнено.")
        return SendOutcome(True, "own_bot_refused")
    after = None
    if outcome.session_id:
        try:
            after = intake.session_view(
                user_id=session.user_id, chat_id=session.chat_id,
                session_id=outcome.session_id)
        except Exception:      # noqa: BLE001 — a read failure is not progress
            logger.warning("[shop-panel] intake post-read failed | token=%s",
                           session.token, exc_info=True)
            after = None
    if not _intake_clarification_made_progress(before, after, outcome):
        # The reply did not resolve the expected target/parameter: the same
        # clarification would be a no-op.  The reparse already wrote its
        # params, so restore the pre-turn durable snapshot first (CAS-guarded
        # by the exact revision this parse wrote) or the next target-only
        # reply would preview the drifted term.  Then leave the panel draft
        # untouched and let the caller fall through to Direct.
        restored = False
        if snapshot is not None and getattr(outcome, "written_revision", 0):
            try:
                restored = await intake.restore_session_snapshot(
                    snapshot,
                    written_revision=int(outcome.written_revision))
            except Exception:      # noqa: BLE001 — keep the turn alive
                logger.warning("[shop-panel] no-progress restore failed | "
                               "token=%s", session.token, exc_info=True)
        if not restored and getattr(outcome, "written_revision", 0):
            logger.info("[shop-panel] no-progress restore skipped "
                        "(concurrent) | token=%s", session.token)
        # The panel draft object is shared in memory; do not leave this turn's
        # reply target/description visible without a durable save.  A
        # target-scoped clarification still rejects the stale pointer.
        if _intake_target_scope(outcome):
            session.reply_target = None
        else:
            session.reply_target = previous_reply_target
        session.description = previous_description
        logger.info("[shop-panel] clarification made no progress | token=%s",
                    session.token)
        # A card that could not visibly advance is not swallowed here: the
        # current message still reaches the ordinary Direct/Writer path, which
        # keeps unrelated conversation working.  The bounded unusable-answer
        # guard is driven by the model's explicit service_action="unusable".
        return SendOutcome(False, "no_progress")
    session.description = text
    technical_failure = (
        outcome.status == INTAKE_UNAVAILABLE
        and bool(getattr(outcome, "retryable", False))
        and str(getattr(outcome, "reason", "") or "") in (
            "llm_unavailable", "parse_invalid"))
    if technical_failure:
        retry_established = dict(established or {})
        if (not retry_established and isinstance(retry, Mapping)
                and isinstance(retry.get("established"), Mapping)):
            retry_established = dict(retry["established"])
        marker_revision = int(expected_revision or 0)
        if marker_revision <= 0:
            marker_revision = int(getattr(snapshot, "revision", 0) or 0)
        if marker_revision <= 0 and isinstance(retry, Mapping):
            marker_revision = int(retry.get("expected_revision") or 0)
        reply_target = dict(session.reply_target or {})
        reply_target[_INTAKE_RETRY_KEY] = {
            "description": text,
            "established": retry_established,
            "intake_session_id": session.intake_session_id,
            "expected_revision": marker_revision,
        }
        session.reply_target = reply_target
    elif not technical_failure:
        # A successful retry (preview/clarification/purchased), or a different
        # resolved outcome, consumes the marker.  The next edit starts from
        # the current durable revision, not the failure's old revision.
        _drop_intake_retry_marker(session)
    previous_guard_key = _clarify_guard_key(session)
    if outcome.status == INTAKE_PREVIEW:
        session.stage = "intake_preview"
        session.tier_wait = None
    elif outcome.status == INTAKE_CLARIFICATION:
        wait = (outcome.preview or {}).get("tier_wait")
        if isinstance(wait, dict) and not wait.get("resolved"):
            session.stage = PANEL_TIER_WAIT_STAGE
            session.tier_wait = dict(wait)
            session.duration_seconds = int(
                wait.get("chosen_duration_seconds") or 0) or None
            session.tier_id = (str(wait.get("chosen_tier_id") or "")
                               or session.tier_id)
        elif "long_term_mode" in set(outcome.missing or ()):
            session.stage = "awaiting_description"
        elif (outcome.preview or {}).get("target_options"):
            session.stage = "awaiting_description"
        elif (outcome.preview or {}).get("action_options") or (
                "capability" in set(outcome.missing or ())):
            session.stage = "awaiting_edit_action"
        elif ("duration" in set(outcome.missing or ())
              and (outcome.preview or {}).get("duration_options")):
            session.stage = "awaiting_edit_duration"
        else:
            session.stage = "awaiting_description"
        if _intake_target_scope(outcome):
            # Target-scoped clarification parity with the field editor: the
            # durable checkout rejected/left the addressee, so the panel
            # pointer must not revive it on a later term-only continuation.
            session.reply_target = None
    elif outcome.status == INTAKE_PURCHASED:
        session.stage = "done"
        session.order_id = outcome.order_id or None
    elif outcome.status == INTAKE_NO_ACTION:
        session.stage = "cancelled"
        session.tier_wait = None
    elif (outcome.status == INTAKE_UNAVAILABLE
          and bool(getattr(outcome, "retryable", False))):
        # The typed intent is durable in the intake session; keep the panel
        # prompt open so the next message continues the same checkout instead
        # of forcing the user to re-describe it or pay again.
        session.stage = "awaiting_description"
    else:
        session.stage = "intake_error"
    new_guard_key = _clarify_guard_key(session)
    if (outcome.status in (INTAKE_PREVIEW, INTAKE_CLARIFICATION,
                           INTAKE_PURCHASED, INTAKE_CANCELLED,
                           INTAKE_UNAVAILABLE, INTAKE_EXPIRED,
                           INTAKE_NOT_OWNER)
            or new_guard_key != previous_guard_key):
        _reset_clarify_guard(session)
    session.observer_text = _intake_observer_text(session, outcome)
    if await _sessions.run_async("save", session) is None:
        logger.info("[shop-panel] stale intake describe save ignored | "
                    "token=%s", session.token)
        return _delivery_outcome(session, False)
    view = (_intake_failure_view(session, outcome)
            if technical_failure
            else panel.intake_view(session, outcome))
    ok = await _edit_session_message(message, session, view)
    if (ok and session.stage == PANEL_TIER_WAIT_STAGE
            and isinstance(session.tier_wait, dict)):
        # Only a delivered warning may continue automatically on timeout;
        # the 30-second editable window starts at actual delivery.
        timeout = resolve_panel_tier_wait_seconds(session.chat_id)
        deadline = _store_now() + timedelta(seconds=max(1, int(timeout)))
        session.tier_wait = {
            **session.tier_wait,
            "warned": True,
            "deadline_epoch": int(deadline.timestamp()),
        }
        await _sessions.run_async("save", session)
        _schedule_tier_wait_wake(session.token, deadline)
    return _delivery_outcome(session, ok)


def _foreign_session_text(token: str | None, chat_id: int, user_id: int, *,
                          default: str) -> str:
    """Distinct, honest answer for a button that belongs to someone else.

    A foreign card is not a changed commercial condition.  The durable draft
    the user pressed exists, but its initiator/chat does not match the actor.
    """
    if not token:
        return default
    try:
        other = _sessions.by_token_any(str(token))
    except Exception:      # noqa: BLE001 — lookup failure keeps the default
        return default
    if other is None:
        return default
    if int(other.chat_id) != int(chat_id):
        return "Это предложение относится к другому чату."
    if int(other.user_id) != int(user_id):
        return ("Это предложение создал другой участник. "
                "Подтвердить его может только автор.")
    return default


async def _handle_intake_confirm(callback, service, user_id: int,
                                 chat_id: int, token: str | None,
                                 fingerprint: str | None = None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id, default=(
                "Оформление устарело. Открой /shop заново.")), alert=True)
        return
    if session.stage in (PANEL_TIER_WAIT_STAGE, PANEL_TIER_RESOLVING_STAGE):
        await _answer(callback, "Сначала выбери срок.", alert=True)
        return
    if session.stage == "done":
        await _show_done_order(callback, service, session)
        return
    if session.content_required and not session.content_confirmed:
        await _edit_session_message(
            callback.bot, session, panel.content_confirm_view(session))
        await _answer(callback, "Сначала подтверди описание.", alert=True)
        return
    if session.stage == "cancelled":
        await _show_cancelled(callback)
        return
    deadline = getattr(session, "tariff_deadline_epoch", None)
    if deadline and int(deadline) <= int(_store_now().timestamp()):
        expire = getattr(_sessions, "expire_tariff_selection", None)
        if callable(expire):
            await _sessions_call(
                "expire_tariff_selection", session.token, _store_now())
        await _deactivate_message(callback.bot, session.chat_id,
                                  session.session_message_id)
        await _answer(callback, "Время выбора тарифа истекло. Оформи заново.",
                      alert=True)
        return
    panel_claim_key = checkout_claim.key_panel(session.token)
    if session.stage == "submitting":
        # A live same-process executor owns the claim; age alone must never
        # steal it.  After a restart the registry is empty and the durable
        # orphan recovery below still runs.
        if checkout_claim.is_active(panel_claim_key):
            await _answer(callback, "Уже оформляю заказ.")
            return
        # Same stale-claim recovery as _handle_confirm: a crash between the
        # claim and mark_done must not leave the draft submitting forever.
        if await _sessions.run_async("release_stale_claim", session.token, seconds=120):
            session = _sessions.by_token(session.token, chat_id, user_id) \
                or session
        else:
            await _answer(callback, "Уже оформляю заказ.")
            return
    intake = _get_intake()
    if intake is None or not session.intake_session_id:
        await _answer(callback, "Сервис предложений недоступен.", alert=True)
        return
    if not await _sessions.run_async("claim_confirm", session.token):
        fresh = _sessions.by_token(session.token, chat_id, user_id)
        if fresh is not None and fresh.stage == "cancelled":
            # A concurrent cancel won the same boundary: report the committed
            # terminal state instead of claiming an order is being created.
            await _show_cancelled(callback)
            return
        if fresh is not None and fresh.stage == "done":
            await _show_done_order(callback, service, fresh)
            return
        await _answer(callback, "Уже оформляю заказ.")
        return
    # claim_confirm advanced the durable revision; refresh before any later
    # CAS save so a successful edit is not mistaken for a stale one.
    session = _sessions.by_token(session.token, chat_id, user_id) or session
    session.stage = "submitting"
    panel_claim_revision = int(session.revision or 0)
    panel_claim_token = checkout_claim.begin(panel_claim_key)
    try:
        try:
            outcome = await intake.confirm(
                user_id=user_id, chat_id=chat_id,
                session_id=session.intake_session_id,
                expected_fingerprint=str(fingerprint or ""))
        except Exception:      # noqa: BLE001
            await _sessions.run_async(
                "release_claim", session.token,
                expected_revision=panel_claim_revision)
            session.stage = "intake_preview"
            logger.warning("[shop-panel] intake confirm failed", exc_info=True)
            free = False
            try:
                stored = intake.session_view(
                    user_id=user_id, chat_id=chat_id,
                    session_id=session.intake_session_id)
                preview = dict(getattr(stored, "preview", None) or {})
                free = bool(preview.get("free")) or int(
                    preview.get("price_xtr") or 1) <= 0
            except Exception:      # noqa: BLE001 — unknown stays paid wording
                free = False
            await _answer(callback, "Не удалось создать покупку.",
                          alert=True)
            return
        if (outcome.status == INTAKE_UNAVAILABLE
                and outcome.reason in ("preview_changed", "price_changed",
                                       "offer_changed")):
            # The user confirmed an outdated card: show the current server
            # preview instead of charging, and require a fresh confirmation.
            fresh = await intake.refresh_preview(
                user_id=user_id, chat_id=chat_id,
                session_id=session.intake_session_id)
            if fresh is not None:
                await _apply_intake_edit(callback, session, fresh)
                await _answer(callback, outcome.text or "Условия изменились.",
                              alert=True)
                return
        if outcome.status == INTAKE_PURCHASED:
            completed = await _sessions.run_async(
                "complete_claim", session.token, outcome.order_id or None,
                expected_revision=panel_claim_revision)
            if not completed:
                # A real order exists; never leave a contradictory terminal
                # draft behind.  The order/payment fact wins over a stale
                # claim transition.
                logger.warning(
                    "[shop-panel] panel claim changed after intake purchase | "
                    "token=%s", session.token)
                await _sessions.run_async(
                    "mark_done", session.token, outcome.order_id or None)
            session.stage = "done"
            session.order_id = outcome.order_id or None
        elif outcome.status in (INTAKE_CANCELLED, INTAKE_NO_ACTION):
            session.stage = "cancelled"
            if await _sessions.run_async("save", session) is None:
                logger.info("[shop-panel] stale intake cancel save ignored | "
                            "token=%s", session.token)
                return
        elif outcome.status == INTAKE_NOT_OWNER:
            # A foreign caller must not turn the initiator's card into an
            # error state.  Keep the open proposal untouched and explain the
            # ownership fact.
            session.stage = "intake_preview"
            await _sessions.run_async("save", session)
            await _answer(callback, outcome.text or (
                "Это предложение создал другой участник. Подтвердить его "
                "может только автор."), alert=True)
            return
        elif outcome.status in (INTAKE_UNAVAILABLE, INTAKE_EXPIRED,
                                INTAKE_NOT_OWNER):
            session.stage = "intake_error"
            if await _sessions.run_async("save", session) is None:
                logger.info("[shop-panel] stale intake outcome save ignored | "
                            "token=%s", session.token)
                return
        else:
            session.stage = "intake_preview"
            if await _sessions.run_async("save", session) is None:
                logger.info("[shop-panel] stale intake outcome save ignored | "
                            "token=%s", session.token)
                return
    finally:
        checkout_claim.end(panel_claim_key, panel_claim_token)
    await _edit_session_message(callback.bot, session,
                                panel.intake_view(session, outcome))
    await _answer(callback, outcome.text[:190] if outcome.text else None,
                  alert=outcome.status != INTAKE_PURCHASED)
    if outcome.status == INTAKE_PURCHASED and outcome.order_id:
        try:
            order = service.orders.store.get(outcome.order_id)
        except Exception:      # noqa: BLE001 — reaction stays optional
            order = None
        await _react_to_purchase(callback.bot, order)

async def _handle_intake_edit(callback, service, user_id: int, chat_id: int,
                              token: str | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id, default=(
                "Оформление устарело. Открой /shop заново.")),
            alert=True)
        return
    if session.stage == "done":
        await _show_done_order(callback, service, session)
        return
    intake = _get_intake()
    if intake is None or not session.intake_session_id:
        await _answer(callback, "Сервис предложений недоступен.", alert=True)
        return
    outcome = intake.session_view(
        user_id=user_id, chat_id=chat_id,
        session_id=session.intake_session_id)
    if outcome is None or outcome.status != INTAKE_PREVIEW:
        # No editable live preview (published/expired/unknown): never reopen
        # a stale description form that could diverge from the real state.
        if outcome is not None and outcome.status == INTAKE_PURCHASED:
            await _sessions.run_async("mark_done", session.token, outcome.order_id or None)
            session.stage = "done"
            session.order_id = outcome.order_id or None
            await _show_done_order(callback, service, session)
            return
        await _answer(callback, "Предложение уже нельзя изменить.", alert=True)
        return
    session.stage = "intake_fields"
    if await _sessions.run_async("save", session) is None:
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    await _edit_session_message(callback.bot, session,
                                panel.intake_fields_view(session, outcome))
    await _answer(callback)

async def _handle_intake_edit_field(callback, user_id: int, chat_id: int,
                                    token: str | None,
                                    field: str | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id, default=(
                "Оформление устарело. Открой /shop заново.")),
            alert=True)
        return
    if field not in ("target", "duration", "action", "proposal"):
        await _answer(callback, "Это поле нельзя изменить.", alert=True)
        return
    intake = _get_intake()
    if intake is None or not session.intake_session_id:
        await _answer(callback, "Сервис предложений недоступен.", alert=True)
        return
    outcome = intake.session_view(
        user_id=user_id, chat_id=chat_id,
        session_id=session.intake_session_id)
    if outcome is None or outcome.status != INTAKE_PREVIEW:
        await _answer(callback, "Предложение уже нельзя изменить.", alert=True)
        return
    if field == "target":
        session.stage = "awaiting_edit_target"
        view = panel.intake_edit_prompt_view(session, field)
    elif field == "proposal":
        session.stage = "awaiting_edit_proposal"
        view = panel.intake_edit_prompt_view(session, field)
    elif field == "duration":
        view = panel.intake_duration_view(session, outcome)
    else:
        # The action editor lists values of the action field, not the opposite
        # direction: an unmute/unban/media restore is its own order with its
        # own price and vote.  The filter is formal capability data, and the
        # callback guard below refuses a stale card that still carries one.
        opened = _open_checkout_capability(
            session, user_id=user_id, chat_id=chat_id,
            product=session.product_key, thread_id=_thread_id_of(callback))
        view = panel.intake_action_view(
            session, outcome, excluded_actions=_reverse_actions_for(opened))
    if await _sessions.run_async("save", session) is None:
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    await _edit_session_message(callback.bot, session, view)
    await _answer(callback)

async def _handle_intake_edit_duration(callback, user_id: int, chat_id: int,
                                       token: str | None,
                                       duration_seconds: int | None,
                                       tier_id: str | None = None,
                                       revision: int | None = None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id, default=(
                "Оформление устарело. Открой /shop заново.")),
            alert=True)
        return
    if session.stage == PANEL_TIER_RESOLVING_STAGE:
        # A timeout/manual CAS that already moved the durable state to
        # ``tier_resolving`` owns the transition; its old warning buttons must
        # never fall through to intake.edit_field and overwrite the winner.
        await _answer(callback, "Срок уже выбран. Проверь новое окно.",
                      alert=True)
        return
    if session.stage == PANEL_TIER_WAIT_STAGE:
        # Intake warnings are target/action-scoped: revalidating them through
        # the product-level panel offers loses the target and rejects an
        # option that was just shown.  The intake edit path revalidates the
        # real tier; the CAS below still gives manual/timeout/cancel exactly
        # one winner.
        try:
            resolved = await _sessions_call(
                "resolve_tier_wait",
                session.token, _store_now(), tier_id=str(tier_id or ""),
                duration_seconds=duration_seconds)
        except Exception as exc:      # noqa: BLE001 - keep the open order
            await _reply_intake_failure(callback, exc)
            return
        if resolved is None:
            await _answer(callback, "Срок уже выбран. Проверь новое окно.",
                          alert=True)
            return
        _cancel_tier_wait_wake(resolved.token)
        await _continue_tier_wait(
            callback, get_shop_panel_service(), resolved, manual=True)
        await _answer(callback)
        return
    if session.stage in ("cancelled", "done"):
        await _answer(callback, "Срок уже выбран. Проверь новое окно.",
                      alert=True)
        return
    if session.stage not in _INTAKE_DURATION_CALLBACK_STAGES:
        # A delayed/replayed old duration button is not the live question.  In
        # particular after a target rejection the card asks for the participant
        # and must not return to a proposal for the rejected one.
        await _answer(callback,
                      "Этот срок уже неактуален. Сначала выбери участника.",
                      alert=True)
        return
    intake = _get_intake()
    if intake is None or not session.intake_session_id:
        await _answer(callback, "Сервис предложений недоступен.", alert=True)
        return
    try:
        indefinite = duration_seconds is not None and int(duration_seconds) == 0
        outcome = await intake.edit_field(
            user_id=user_id, chat_id=chat_id,
            session_id=session.intake_session_id, field="duration",
            duration_seconds=(None if indefinite else duration_seconds),
            tier_id=tier_id, indefinite=indefinite,
            expected_revision=revision,
            thread_id=_thread_id_of(callback))
    except Exception:      # noqa: BLE001 — no stack trace to chat
        logger.warning("[shop-panel] intake duration edit failed",
                       exc_info=True)
        await _answer(callback, "Не удалось изменить срок. Попробуй ещё раз.",
                      alert=True)
        return
    await _apply_intake_edit(callback, session, outcome)
    await _answer(callback)

async def _handle_intake_edit_action(callback, user_id: int, chat_id: int,
                                     token: str | None,
                                     capability: str | None,
                                     revision: int | None = None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id, default=(
                "Оформление устарело. Открой /shop заново.")),
            alert=True)
        return
    if session.stage not in _INTAKE_ACTION_CALLBACK_STAGES:
        # A delayed/replayed old action button is not the live question.  After
        # a target rejection the only valid next answer is the participant.
        await _answer(callback,
                      "Это действие уже неактуально. Сначала выбери "
                      "участника.", alert=True)
        return
    intake = _get_intake()
    if intake is None or not session.intake_session_id:
        await _answer(callback, "Сервис предложений недоступен.", alert=True)
        return
    opened = _open_checkout_capability(
        session, user_id=user_id, chat_id=chat_id,
        product=session.product_key, thread_id=_thread_id_of(callback))
    if _is_reverse_action(opened, capability):
        # The opposite direction is a separate order with its own price and
        # vote, never a value of this order's action field.  This also covers
        # a stale/replayed card rendered before the editor was filtered; the
        # open order is left exactly as it is and nothing is charged.
        await _answer(callback, panel.REVERSE_EDIT_ACTION_TEXT, alert=True)
        return
    try:
        outcome = await intake.edit_field(
            user_id=user_id, chat_id=chat_id,
            session_id=session.intake_session_id, field="action",
            capability=capability, expected_revision=revision,
            thread_id=_thread_id_of(callback))
    except Exception:      # noqa: BLE001
        logger.warning("[shop-panel] intake action edit failed", exc_info=True)
        await _answer(callback, "Не удалось изменить действие. Попробуй ещё "
                                "раз.", alert=True)
        return
    if getattr(outcome, "reason", "") == _REVERSE_ACTION_REASON:
        # Same formal boundary as the pre-checks above; the durable intake is
        # authoritative and refuses without touching the open row or card.
        await _answer(callback, outcome.text or panel.REVERSE_EDIT_ACTION_TEXT,
                      alert=True)
        return
    await _apply_intake_edit(callback, session, outcome)
    await _answer(callback)


async def _handle_task_select_target(callback, user_id: int, chat_id: int,
                                     token: str | None,
                                     target_user_id: int | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id, default=(
                "Оформление устарело. Открой /shop заново.")), alert=True)
        return
    if target_user_id is None:
        await _answer(callback, "Участник не выбран.", alert=True)
        return
    parameter = panel.clarification_parameter(session)
    if (session.stage != "awaiting_clarification"
            or parameter not in ("addressee", "target", "event_author")):
        await _answer(callback, "Этот выбор уже не нужен. Обнови карточку.",
                      alert=True)
        return
    error = panel.session_task_plan_error(session) or {}
    allowed_ids = {
        str(item.get("id") or "") for item in (error.get("options") or ())
        if isinstance(item, Mapping)}
    if str(int(target_user_id)) not in allowed_ids:
        await _answer(callback, "Участник не найден среди предложенных. "
                                "Напиши @username.", alert=True)
        return
    service = get_shop_panel_service()
    bot = _bot_of(callback)
    intake = _get_intake()
    db = getattr(intake, "_db", None)
    try:
        from services import addressee_resolution as addrs
        candidate, status = await addrs.resolve_explicit_identity(
            str(int(target_user_id)), "user_id",
            chat_id=int(session.chat_id), db=db, bot=bot)
    except Exception:      # noqa: BLE001 — verification unavailable = no guess
        candidate, status = None, "source_unavailable"
    if candidate is None or candidate.user_id is None:
        await _answer(callback, "Не удалось подтвердить участника. "
                                "Попробуй ещё раз или напиши @username.",
                      alert=True)
        return
    if parameter == "event_author":
        session.task_author_user_id = int(candidate.user_id)
    else:
        session.task_addressee_user_id = int(candidate.user_id)
    panel.set_session_task_plan_error(
        session, kind="clarification",
        parameter=("event_author" if parameter == "event_author"
                   else "addressee"),
        question=error.get("question") or "")
    if service is None:
        await _answer(callback, "Сервис предложений недоступен.", alert=True)
        return
    await _recompile_clarified_task(
        callback, session, answer="", capture_media=False)
    await _answer(callback)


async def _handle_intake_select_target(callback, user_id: int, chat_id: int,
                                       token: str | None,
                                       target_user_id: int | None,
                                       revision: int | None = None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id, default=(
                "Оформление устарело. Открой /shop заново.")), alert=True)
        return
    if target_user_id is None:
        await _answer(callback, "Участник не выбран.", alert=True)
        return
    intake = _get_intake()
    if intake is None or not session.intake_session_id:
        await _answer(callback, "Сервис предложений недоступен.", alert=True)
        return
    selector = getattr(intake, "select_target", None)
    if not callable(selector):
        await _answer(callback, "Выбор участника сейчас недоступен.",
                      alert=True)
        return
    try:
        outcome = await selector(
            user_id=user_id, chat_id=chat_id,
            session_id=session.intake_session_id,
            target_user_id=int(target_user_id),
            expected_revision=revision,
            thread_id=_thread_id_of(callback))
    except Exception:      # noqa: BLE001
        logger.warning("[shop-panel] intake target select failed",
                       exc_info=True)
        await _answer(callback, "Не удалось выбрать участника. Попробуй ещё "
                                "раз.", alert=True)
        return
    await _apply_intake_edit(callback, session, outcome)
    await _answer(callback)


async def _handle_intake_term_mode(callback, user_id: int, chat_id: int,
                                   token: str | None,
                                   mode: str | None,
                                   revision: int | None = None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id, default=(
                "Оформление устарело. Открой /shop заново.")), alert=True)
        return
    intake = _get_intake()
    if intake is None or not session.intake_session_id:
        await _answer(callback, "Сервис предложений недоступен.", alert=True)
        return
    selector = getattr(intake, "select_term_mode", None)
    if not callable(selector):
        await _answer(callback, "Выбор срока сейчас недоступен.", alert=True)
        return
    try:
        outcome = await selector(
            user_id=user_id, chat_id=chat_id,
            session_id=session.intake_session_id, mode=str(mode or ""),
            expected_revision=revision,
            thread_id=_thread_id_of(callback))
    except Exception:      # noqa: BLE001
        logger.warning("[shop-panel] intake term mode failed", exc_info=True)
        await _answer(callback, "Не удалось выбрать срок. Попробуй ещё раз.",
                      alert=True)
        return
    await _apply_intake_edit(callback, session, outcome)
    await _answer(callback)


async def _handle_intake_edit_text(message, session: panel.PanelSession,
                                   text: str) -> bool:
    """Natural-language correction of exactly one chosen field.

    The meaning is parsed by the existing semantic moderation planner; the
    handler never matches words. Identity comes from the explicitly named
    participant (resolved by the intake) or from a replied message, whichever
    the buyer supplied. Returns whether a visible panel update was actually
    delivered.
    """
    if not await _touch_session_activity(session):
        return False
    _drop_intake_retry_marker(session)
    field = _EDIT_STAGES.get(session.stage)
    if not field:
        return False
    intake = _get_intake()
    if intake is None or not session.intake_session_id:
        return bool(await _edit_session_message(
            message, session,
            panel.unavailable_session_view(session,
                                           "сервис предложений недоступен")))
    reply = _reply_target(message)
    # Real transport provenance, not message-id presence: only a reply to the
    # exact live checkout card is "the question being answered".  Any other
    # Telegram reply also carries a message id, so it cannot be classified
    # that way.
    reply_is_current_card = bool(
        reply is not None and _is_reply_to_session(message, session))
    if reply is not None and not getattr(reply, "is_bot", False):
        session.reply_target = {
            "user_id": reply.user_id, "username": reply.username,
            "name": reply.name, "message_id": reply.message_id,
            "is_bot": bool(reply.is_bot),
        }
    elif reply_is_current_card:
        # A reply to the live question card is not an identity.  For a target
        # edit it is not even a reason to keep the previous addressee: the
        # buyer chose "change the target", so only a fresh human identity (a
        # replied participant or a named person in the text) may become the
        # new target.  Other fields keep the established addressee.
        if field != "target" and session.reply_target is not None:
            reply = _session_reply_target(session)
        else:
            reply = None
    elif reply is None and session.reply_target is not None:
        # No fresh reply: an established addressee survives a non-target
        # clarification.  A target edit without a new human identity must ask
        # for the participant instead of silently reusing the rejected one.
        # A reply to some other bot message is an explicit target choice and is
        # passed through unchanged, so the intake refuses the own bot instead
        # of silently restoring the stored human; a foreign bot remains a
        # clarification under the canonical resolver.
        if field != "target":
            reply = _session_reply_target(session)
    try:
        outcome = await intake.edit_field(
            user_id=session.user_id, chat_id=session.chat_id,
            session_id=session.intake_session_id, field=field, text=text,
            reply=reply, reply_is_current_card=reply_is_current_card,
            entities=getattr(message, "entities", None))
    except Exception:      # noqa: BLE001 — no stack trace to chat
        logger.warning("[shop-panel] intake field edit failed", exc_info=True)
        return bool(await _edit_session_message(
            message, session,
            panel.unavailable_session_view(session,
                                           "не удалось изменить предложение")))
    if getattr(outcome, "reason", "") == _REVERSE_ACTION_REASON:
        # A reverse direction expressed while a field editor is open is a
        # separate order, never a rewrite of this checkout.  The intake refuses
        # it without touching the row, fingerprint, revision or card; this
        # pre-L1 reply path has no callback to alert, so answer the turn with
        # the same truthful text and keep the open checkout as it was.
        await _reply(message, outcome.text or panel.REVERSE_EDIT_ACTION_TEXT)
        return True
    if getattr(outcome, "reason", "") == "target_own_bot":
        # The target is the bot itself: finish the checkout cleanly, remove
        # the open window and send one truthful reason.  No order, invoice,
        # vote or other obligation is created (mirrors the describe path).
        session.stage = "cancelled"
        session.tier_wait = None
        await _sessions.run_async("save", session)
        await _close_session_surface(_bot_of(message), session)
        session.session_message_id = None
        await _reply(message, outcome.text or
                     "Это действие относится к самому боту: так нельзя. "
                     "Ничего не исполнено.")
        return True
    return await _apply_intake_edit(message, session, outcome)


def _intake_target_scope(outcome) -> bool:
    """True when a clarification is asking for the participant.

    Every typed target code (``target``/``target_ambiguous``/
    ``target_unavailable``/``target_not_member``/``target_source_unavailable``
    ...) means the next answer is the addressee.  The shared predicate is used
    by the field editor, the describe path and the reply-to-another-card
    handoff so a typed code cannot silently fall through to a different editor
    or to the Writer.
    """
    missing = tuple(getattr(outcome, "missing", ()) or ())
    reason = str(getattr(outcome, "reason", "") or "")
    return is_target_scoped_missing(missing) or reason.startswith("target")


async def _apply_intake_edit(target, session: panel.PanelSession,
                             outcome) -> bool:
    """Persist the edit result and update the same personal card in place.

    Returns whether the visible update was delivered; a stale save or a failed
    panel edit must stay visible to the caller so the turn is not swallowed.
    """
    _drop_intake_retry_marker(session)
    status = getattr(outcome, "status", "")
    previous_guard_key = _clarify_guard_key(session)
    if status == INTAKE_PREVIEW:
        session.stage = "intake_preview"
    elif status == INTAKE_CLARIFICATION:
        missing = set(getattr(outcome, "missing", ()) or ())
        reason = str(getattr(outcome, "reason", "") or "")
        # Any target-scoped clarification keeps the *target* editor open.  The
        # typed codes (target_ambiguous / target_source_unavailable /
        # target_unavailable / target_not_member ...) all mean the next answer
        # is the participant, exactly like the generic "target" category.  A
        # limited list here used to route them to the action editor, so the
        # user's natural answer was parsed as an action change and the
        # clarification could only be escaped by cancelling the draft.
        target_scope = _intake_target_scope(outcome)
        if target_scope:
            # The durable checkout just said the addressee is not established
            # (rejected, ambiguous, unavailable or still pending a source
            # retry).  The panel pointer is the same fact and must not survive
            # as a hidden identity for a later term-only relation=continue
            # turn; a typed pending candidate stays in the durable intent and
            # is re-read from there when the buyer answers the target card.
            session.reply_target = None
        preview = dict(getattr(outcome, "preview", None) or {})
        if target_scope or reason == "reply_required":
            session.stage = "awaiting_edit_target"
        elif "long_term_mode" in missing:
            session.stage = "awaiting_description"
        elif ("duration" in missing
                or reason.startswith("duration_")):
            session.stage = "awaiting_edit_duration"
        elif preview.get("action_options") or "capability" in missing:
            session.stage = "awaiting_edit_action"
        else:
            session.stage = "awaiting_edit_action"
    elif status == INTAKE_PURCHASED:
        session.stage = "done"
        session.order_id = getattr(outcome, "order_id", None) or None
    elif status in (INTAKE_CANCELLED, INTAKE_NO_ACTION):
        session.stage = "cancelled"
    elif (status == INTAKE_UNAVAILABLE
          and bool(getattr(outcome, "retryable", False))):
        session.stage = "awaiting_description"
    else:
        session.stage = "intake_error"
    if status in (INTAKE_PREVIEW, INTAKE_PURCHASED, INTAKE_CANCELLED,
                  INTAKE_UNAVAILABLE) \
            or _clarify_guard_key(session) != previous_guard_key:
        _reset_clarify_guard(session)
    session.observer_text = _intake_observer_text(session, outcome)
    if await _sessions.run_async(
            "save", session, touch_activity=True) is None:
        logger.info("[shop-panel] stale intake edit save ignored | token=%s",
                    session.token)
        return False
    if status == INTAKE_CANCELLED:
        return await _discard_session_window(
            _bot_of(target), session, panel.intake_view(session, outcome))
    return await _edit_session_message(target, session,
                                       panel.intake_view(session, outcome))


def _protected_user_anchor(session: panel.PanelSession,
                           message_id: int | None) -> bool:
    """True when ``message_id`` is the checkout anchor but not provably bot UI.

    A row started from a user's own message (the normal natural-request path)
    or a legacy row with unknown anchor provenance must never have that anchor
    deleted by a window helper, even if a caller passes it by mistake.
    """
    if message_id is None or session.panel_message_id is None:
        return False
    if int(message_id) != int(session.panel_message_id):
        return False
    # Only a creation-time bot anchor is disposable shop UI.  "user" and the
    # legacy/unknown marker are both protected.
    return getattr(session, "panel_anchor_provenance", "") != "bot"


async def _discard_session_window(bot, session: panel.PanelSession,
                                  view: panel.PanelView) -> bool:
    """End a cancelled checkout and remove its window plus observer copies."""
    del view
    logical = _session_logical(session)
    before = _sessions.active_deliveries(logical)
    message_id = session.session_message_id
    counts = await window_delivery.revoke_logical_window(
        _sessions, bot, logical, delete_now=True)
    if not before and message_id is not None and int(message_id) > 0:
        if _protected_user_anchor(session, message_id):
            logger.warning("[shop-panel] refused to delete user anchor | "
                           "token=%s | message=%s", session.token, message_id)
        else:
            await _retire_old_message(bot, session.chat_id, message_id)
    await _detach_session_window_async(
        session, message_id, clear_panel_anchor=True)
    return bool(counts.get("revoked") or counts.get("deleted")
                or counts.get("already_gone") or counts.get("keyboard_removed")
                or (message_id is None and not before))


async def _cancel_checkout_session(
        session: panel.PanelSession, *, user_id: int, chat_id: int
) -> tuple[str, panel.PanelSession | str]:
    """Resolve the cancel/confirm race at the authoritative boundary.

    Returns ``("cancelled", draft)`` only when the atomic transition really
    happened; ``("done", draft)`` when a purchase already owns the draft; and
    ``("busy", text)``/``("error", text)`` *without* mutating the card or
    detaching its window when cancel lost.

    For a semantic intake product the purchase boundary is its
    ``SESSION_PREVIEW -> SESSION_PURCHASING`` CAS.  Only a truthful
    ``cancelled`` outcome proves no order can be created; a purchasing/claimed
    state must never be rendered as cancelled.  Direct products use the panel
    draft's own ``claim_confirm`` CAS as the same boundary.
    """
    intake = _get_intake()
    if intake is not None and session.intake_session_id:
        try:
            outcome = await intake.cancel(
                user_id=user_id, chat_id=chat_id,
                session_id=session.intake_session_id)
        except Exception:      # noqa: BLE001 — cannot arbitrate: keep card
            logger.info("[shop-panel] intake cancel failed", exc_info=True)
            return "error", "Не удалось отменить. Попробуй ещё раз."
        status = str(getattr(outcome, "status", "") or "")
        text = str(getattr(outcome, "text", "") or "").strip()
        if status == INTAKE_CANCELLED:
            # The intake CAS proved confirm cannot create an order anymore.
            # A panel claim left by the losing confirm may be retired too.
            cancelled = await _sessions.run_async(
                "cancel", session.token, allow_submitting=True)
            if cancelled is not None:
                return "cancelled", cancelled
            fresh = _sessions.by_token(session.token, chat_id, user_id)
            if fresh is not None and fresh.stage == "done":
                return "done", fresh
            if fresh is not None and fresh.stage == "cancelled":
                return "cancelled", fresh
            return "busy", "Оформление уже изменено. Обнови экран."
        if status == INTAKE_PURCHASED:
            await _sessions.run_async(
                "mark_done", session.token,
                getattr(outcome, "order_id", None) or None)
            fresh = _sessions.by_token(session.token, chat_id, user_id) \
                or session
            return "done", fresh
        # Purchasing/claimed or an unarbitrated failure: cancellation did not
        # win. Keep the in-progress card/window and report the honest state.
        return "busy", (text or "Подтверждение уже обрабатывается.")
    # No intake owns this checkout: the panel draft claim is the boundary.
    cancelled = await _sessions.run_async("cancel", session.token)
    if cancelled is not None:
        return "cancelled", cancelled
    fresh = _sessions.by_token(session.token, chat_id, user_id)
    if fresh is not None and fresh.stage == "done":
        return "done", fresh
    if fresh is not None and fresh.stage == "cancelled":
        return "cancelled", fresh
    return "busy", "Подтверждение уже обрабатывается."


async def _cancel_waiting_intake(session: panel.PanelSession, *,
                                 user_id: int, chat_id: int
                                 ) -> tuple[str, panel.PanelSession | str]:
    """End the durable intake before the panel warning is retired.

    The wait view has no confirm button, so no order can own it; still, the
    same ``intake.cancel`` CAS is the authoritative boundary.  A later
    relation-continue turn must not reattach a collecting intake after the
    user cancelled the panel.
    """
    intake = _get_intake()
    if intake is None or not session.intake_session_id:
        return "cancelled", session
    try:
        outcome = await intake.cancel(
            user_id=user_id, chat_id=chat_id,
            session_id=session.intake_session_id)
    except Exception:      # noqa: BLE001 — never show a false cancellation
        logger.info("[shop-panel] tier-wait intake cancel failed",
                    exc_info=True)
        return "error", "Не удалось отменить. Попробуй ещё раз."
    status = str(getattr(outcome, "status", "") or "")
    text = str(getattr(outcome, "text", "") or "").strip()
    if status == INTAKE_CANCELLED:
        return "cancelled", session
    if status == INTAKE_PURCHASED:
        order_id = getattr(outcome, "order_id", None) or None
        await _sessions.run_async("mark_done", session.token, order_id)
        fresh = _sessions.by_token(session.token, chat_id, user_id) or session
        return "done", fresh
    return "busy", (text or "Подтверждение уже обрабатывается.")

async def _handle_intake_cancel(callback, user_id: int, chat_id: int,
                                token: str | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id,
            default="Оформление уже отменено."))
        return
    if session.stage == "done":
        await _answer(callback, "Заказ уже оформлен. Открой «Мои покупки».",
                      alert=True)
        return
    if session.stage in (PANEL_TIER_WAIT_STAGE, PANEL_TIER_RESOLVING_STAGE):
        status, payload = await _cancel_waiting_intake(
            session, user_id=user_id, chat_id=chat_id)
        if status == "done":
            await _show_done_order(callback, get_shop_panel_service(), payload)
            return
        if status != "cancelled":
            await _answer(callback, str(payload), alert=True)
            return
        cancel = getattr(_sessions, "cancel_tier_wait", None)
        cancelled = (await _sessions_call(
            "cancel_tier_wait", session.token, _store_now())
            if callable(cancel) else None)
        if cancelled is None:
            await _answer(callback, "Срок уже выбран. Проверь новое окно.",
                          alert=True)
            return
        _cancel_tier_wait_wake(cancelled.token)
        await _discard_session_window(callback.bot, cancelled,
                                      panel.cancelled_session_view())
        await _answer(callback)
        return
    status, payload = await _cancel_checkout_session(
        session, user_id=user_id, chat_id=chat_id)
    if status == "cancelled":
        await _discard_session_window(callback.bot, payload,
                                      panel.cancelled_session_view())
        await _answer(callback)
        return
    if status == "done":
        await _show_done_order(callback, get_shop_panel_service(), payload)
        return
    await _answer(callback, str(payload), alert=True)


async def _handle_back(callback, service, user_id: int, chat_id: int,
                       token: str | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, _foreign_session_text(
            token, chat_id, user_id, default=(
                "Оформление устарело. Открой /shop заново.")),
            alert=True)
        return
    if session.stage == "done":
        await _show_done_order(callback, service, session)
        return
    status, payload = await _cancel_checkout_session(
        session, user_id=user_id, chat_id=chat_id)
    if status == "done":
        await _show_done_order(callback, service, payload)
        return
    if status != "cancelled":
        # Back is a cancellation of the open checkout; if confirm owns the
        # transition, keep the live card instead of hiding it.
        await _answer(callback, str(payload), alert=True)
        return
    session = payload
    # Return to the shop by reusing the current checkout surface as the main
    # window, then detach the cancelled draft window pointer.  The draft row
    # stays as evidence; the message is no longer a checkout control.
    surface_id = getattr(getattr(callback, "message", None), "message_id", None)
    try:
        views = await _load_views(service, user_id, chat_id)
        view = next((item for item in views
                     if item.product.key is session.product_key), None)
        if view is not None:
            live = await _load_live(service, views, _bot_of(callback),
                                    None, chat_id, full=True, source=callback)
            card = panel.product_view(view, live=live,
                                      viewer_user_id=None, now=_now(),
                                      chat_id=chat_id)
            await _show_main_panel(callback, chat_id, user_id, card)
    except Exception:      # noqa: BLE001
        logger.info("[shop-panel] back panel refresh failed", exc_info=True)
    clearer = getattr(_sessions, "clear_session_window", None)
    if callable(clearer):
        try:
            await _sessions_call(
                "clear_session_window", session.token, surface_id)
        except TypeError:
            await _sessions_call("clear_session_window", session.token)
        except Exception:      # noqa: BLE001
            logger.info("[shop-panel] session window detach failed",
                        exc_info=True)
    await _answer(callback)


async def _handle_balance(callback, service, user_id: int,
                          chat_id: int) -> None:
    summary = None
    getter = getattr(service, "image_credits_summary", None)
    if callable(getter):
        try:
            summary = await getter(user_id=user_id, chat_id=chat_id)
        except Exception:      # noqa: BLE001
            summary = None
    await _answer(callback, f"Твой баланс: {_image_balance_text(summary)}.",
                  alert=True)


# ---------------------------------------------------------------------------
# session actions
# ---------------------------------------------------------------------------
async def _handle_content_confirm(callback, service, user_id: int,
                                  chat_id: int,
                                  token: str | None) -> None:
    """«Да» confirms the exact description, not a purchase (owner §8)."""
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    if not session.content_required:
        await _answer(callback, "Это оформление уже не требует подтверждения.",
                      alert=True)
        return
    if session.stage != "awaiting_content_confirm":
        await _answer(callback, "Описание уже изменилось. Проверь заново.",
                      alert=True)
        return
    if not str(session.description or "").strip():
        await _answer(callback, "Сначала опиши личность обычным сообщением.",
                      alert=True)
        return
    session.content_confirmed = True
    if session.product_key in INTAKE_PRODUCTS:
        # Content confirmed first; the tariff is chosen next, and only then the
        # existing intake creates its commercial preview/vote step.
        session.stage = "awaiting_duration"
        session.duration_seconds = 0
        session.tier_id = None
        wait_seconds = resolve_panel_tier_wait_seconds(chat_id)
        session.tariff_deadline_epoch = (
            int(_store_now().timestamp()) + int(wait_seconds))
        if await _sessions.run_async("save", session) is None:
            logger.info("[shop-panel] stale content confirm ignored | token=%s",
                        session.token)
            return
        await _send_duration_choice(callback, session)
        await _answer(callback)
        return
    if int(session.duration_seconds or 0) > 0:
        # An already-given term is kept; show its matching commercial card.
        session.stage = "preview"
        session.tariff_deadline_epoch = None
        if await _sessions.run_async("save", session) is None:
            logger.info("[shop-panel] stale content confirm ignored | token=%s",
                        session.token)
            return
        await _render_session_preview(callback, session, mention=False)
        await _answer(callback)
        return
    session.stage = "awaiting_duration"
    session.duration_seconds = 0
    session.tier_id = None
    wait_seconds = resolve_panel_tier_wait_seconds(chat_id)
    session.tariff_deadline_epoch = (
        int(_store_now().timestamp()) + int(wait_seconds))
    if await _sessions.run_async("save", session) is None:
        logger.info("[shop-panel] stale content confirm ignored | token=%s",
                    session.token)
        return
    await _send_duration_choice(callback, session)
    await _answer(callback)


async def _handle_content_edit(callback, user_id: int, chat_id: int,
                               token: str | None) -> None:
    """Editing the description invalidates the old content confirmation."""
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None or session.stage not in ("awaiting_content_confirm",
                                                "awaiting_duration",
                                                "preview"):
        await _answer(callback, "Это оформление уже изменилось.", alert=True)
        return
    session.content_confirmed = False
    _reset_task_role_selections(session)
    session.stage = "awaiting_description"
    session.duration_seconds = 0
    session.tier_id = None
    session.tariff_deadline_epoch = None
    if await _sessions.run_async("save", session) is None:
        await _answer(callback, "Оформление уже изменилось.", alert=True)
        return
    await _edit_session_message(callback, session,
                                panel.prompt_view(session))
    await _answer(callback)


async def _handle_confirm(callback, service, user_id: int, chat_id: int,
                          token: str | None,
                          price_xtr: int | None = None,
                          fingerprint: str | None = None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    if session.stage in (PANEL_TIER_WAIT_STAGE, PANEL_TIER_RESOLVING_STAGE):
        await _answer(callback, "Сначала выбери срок.", alert=True)
        return
    if session.product_key in INTAKE_PRODUCTS:
        await _handle_intake_confirm(callback, service, user_id, chat_id,
                                     token)
        return
    if session.stage == "done":
        await _show_done_order(callback, service, session)
        return
    claim_key = checkout_claim.key_panel(session.token)
    if session.stage == "submitting":
        # A live same-process executor owns the claim; age alone must never
        # steal it.  After a restart the registry is empty and the durable
        # orphan recovery below still runs.
        if checkout_claim.is_active(claim_key):
            await _answer(callback, "Уже оформляю заказ.")
            return
        if await _sessions.run_async("release_stale_claim", session.token, seconds=120):
            session = _sessions.by_token(session.token, chat_id, user_id) \
                or session
        else:
            await _answer(callback, "Уже оформляю заказ.")
            return
    if session.stage == "awaiting_image":
        await _answer(callback, "Сначала пришли изображение.")
        return
    if session.stage == "awaiting_description":
        await _answer(callback, "Сначала опиши действие обычным сообщением.")
        return
    if session.stage == "awaiting_clarification":
        await _answer(
            callback,
            "Сначала пришли нужное фото или ответь на уточняющий "
            "вопрос." if _session_awaits_media(session) else
            "Сначала ответь на уточняющий вопрос обычным сообщением.")
        return
    if session.stage == "expired":
        await _show_expired(callback, session)
        return
    if session.stage == "awaiting_duration":
        await _answer(callback, "Сначала выбери срок.")
        return
    if session.stage != "preview":
        if session.stage == "awaiting_content_confirm":
            await _edit_session_message(
                callback.bot, session, panel.content_confirm_view(session))
            await _answer(callback, "Сначала подтверди описание.",
                          alert=True)
            return
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    if session.content_required and not session.content_confirmed:
        # An old/manual confirm cannot skip the content step.
        await _edit_session_message(
            callback.bot, session, panel.content_confirm_view(session))
        await _answer(callback, "Сначала подтверди описание.", alert=True)
        return
    if session.product_key in panel.SEMANTIC_PRODUCTS and not session.description:
        await _answer(callback, "Сначала опиши действие обычным сообщением.")
        return
    if session.product_key is ProductKey.AVATAR and not session.image_file_id:
        await _answer(callback, "Сначала пришли изображение.")
        return
    view, offer, error = await panel.preview_for_session(
        service, session, task_plan=panel.session_task_plan(session))
    if error is not None:
        await _edit_session_message(callback.bot, session,
                                    panel.unavailable_session_view(session,
                                                                   error))
        await _answer(callback, error, alert=True)
        return
    if offer is None or view is None:
        if view is not None:
            await _edit_session_message(callback.bot, session, view)
            await _answer(callback, panel.alert_text(view.text), alert=True)
        else:
            await _answer(callback, "Услуга временно недоступна.", alert=True)
        return
    free = panel.is_free_offer(offer)
    # SHOP-PREVIEW-TERM-01: a long-open preview may outlive its plan's absolute
    # bound. Never charge a schedule the buyer did not see; re-render it first.
    cached_plan = panel.session_task_plan(session)
    if cached_plan is not None and not panel.task_plan_is_current(cached_plan):
        panel.clear_session_task_plan(session)
        if await _sessions.run_async("save", session) is None:
            await _answer(callback, "Оформление устарело. Открой /shop "
                                    "заново.", alert=True)
            return
        await _render_session_preview(callback.bot, session, mention=False)
        await _answer(callback,
                      "Условия поручения обновились. Проверь новую карточку "
                      "и подтверди ещё раз.",
                      alert=True)
        return
    # Editable-preconfirmation: the clicked card is only valid for the exact
    # material state it showed. Any edit updates the same card and this
    # fingerprint, so an old button cannot confirm an unseen addressee/term.
    current_fp = panel.confirmation_fingerprint(session, offer)
    if fingerprint and str(fingerprint) != current_fp:
        await _edit_session_message(callback.bot, session, view)
        await _answer(callback,
                      "Условия изменились. Проверь новую карточку и "
                      "подтверди ещё раз.",
                      alert=True)
        return
    # SHOP-AUCTION-01: the card the user clicked may be older than live state.
    # A bid/price change is shown again for a new confirmation, never charged.
    current_price = (int(offer.price_xtr)
                     if offer.price_xtr is not None else None)
    if price_xtr is not None and current_price != price_xtr:
        await _edit_session_message(callback.bot, session, view)
        await _answer(callback,
                      "Цена изменилась. Проверь новые условия.",
                      alert=True)
        return
    # SHOP-PREPAY-CLARIFY-01: compile the real plan *before* claiming the
    # draft. A question or an impossible plan therefore never enters the
    # claimed section and never creates an order; the exact plan is passed to
    # start_purchase so the claimed section does not wait on the model and a
    # re-entry cannot re-plan a different task.
    session.duration_seconds = int(offer.duration_seconds or 0)
    tier = getattr(offer, "tier", None)
    session.tier_id = str(getattr(tier, "tier_id", "") or "") or None
    task_plan = panel.session_task_plan(session)
    if task_plan is not None and not panel.task_plan_is_current(task_plan):
        panel.clear_session_task_plan(session)
        task_plan = None
    if session.product_key is ProductKey.TASK \
            and service.task_planner_available():
        plan_error = panel.session_task_plan_error(
            session, duration_seconds=int(offer.duration_seconds))
        if plan_error is not None \
                and str(plan_error.get("kind") or "") == "clarification":
            exc = PlanClarificationRequired(PlanClarification(
                str(plan_error.get("parameter") or ""),
                str(plan_error.get("question") or ""),
                options=tuple(
                    dict(item) for item in (plan_error.get("options") or ())
                    if isinstance(item, Mapping))))
            await _ask_task_clarification(callback.bot, session, offer, exc)
            hint = "Нужно уточнить одну деталь. " + \
                _clarification_answer_hint(session)
            await _answer(callback, hint)
            return
        if task_plan is None:
            try:
                task_plan = await service.compile_task_plan(
                    chat_id=chat_id, text=session.description,
                    duration_seconds=int(offer.duration_seconds),
                    buyer_user_id=user_id,
                    media_refs=getattr(session, "media_refs", None),
                    selected_addressee_user_id=getattr(
                        session, "task_addressee_user_id", None),
                    selected_author_user_id=getattr(
                        session, "task_author_user_id", None),
                    reply_target=getattr(session, "reply_target", None),
                    thread_id=getattr(session, "thread_id", None))
            except PlanClarificationRequired as exc:
                await _ask_task_clarification(callback.bot, session, offer, exc)
                hint = "Нужно уточнить одну деталь. " + \
                    _clarification_answer_hint(session)
                await _answer(callback, hint)
                return
            except Exception as exc:  # noqa: BLE001 — honest pre-claim refusal
                message = panel.checkout_error_text(exc, free=free)
                retry_view, _, _ = await panel.preview_for_session(
                    service, session,
                    task_plan=panel.session_task_plan(session))
                if retry_view is not None:
                    retry_view = panel.with_notice(retry_view, message)
                else:
                    retry_view = panel.unavailable_session_view(session, message)
                await _edit_session_message(callback.bot, session, retry_view)
                await _answer(callback, message, alert=True)
                return
            if isinstance(task_plan, Mapping) and task_plan:
                panel.set_session_task_plan(session, task_plan)
    # SHOP-CALENDAR-ESTIMATE-01 (§7 informed consent): the card the buyer
    # clicked must have shown this exact plan, including its scale estimate.
    # If the plan was compiled only on this click (a transient preview compile
    # failure) or otherwise changed, re-render and require a fresh
    # confirmation instead of charging conditions the buyer never saw.
    if fingerprint:
        refreshed_fp = panel.confirmation_fingerprint(session, offer)
        if str(fingerprint) != refreshed_fp:
            await _render_session_preview(
                callback.bot, session, mention=False)
            await _answer(callback,
                          "Условия поручения обновились. Проверь новую "
                          "карточку и подтверди ещё раз.",
                          alert=True)
            return
    # A release of the previous generation (failed attempt with no invoice and
    # no authorization) leaves a terminal order id that can never be resumed.
    # The next confirm continues from the next stable generation so an
    # immediate retry really starts a new checkout.
    purchase_order_id = checkout_claim.order_id_panel(session.token)
    existing = _owned_order(service, purchase_order_id, user_id, chat_id)
    while _released_checkout(existing, session.product_key):
        purchase_order_id = checkout_claim.retry_order_id(
            purchase_order_id)
        existing = _owned_order(service, purchase_order_id, user_id, chat_id)
    # CAS on the durable draft: only one confirm may create an order.
    if not await _sessions.run_async("claim_confirm", session.token):
        fresh = _sessions.by_token(session.token, chat_id, user_id)
        if fresh is not None and fresh.stage == "cancelled":
            await _show_cancelled(callback)
            return
        if fresh is not None and fresh.stage == "done":
            await _show_done_order(callback, service, fresh)
            return
        await _answer(callback, "Уже оформляю заказ.")
        return
    # Refresh the exact claim generation (claim_confirm changed revision) and
    # fence every order-creating path with it.
    session = _sessions.by_token(session.token, chat_id, user_id) or session
    claim_revision = int(session.revision or 0)
    session.stage = "submitting"
    session.duration_seconds = int(offer.duration_seconds or 0)
    tier = getattr(offer, "tier", None)
    session.tier_id = str(getattr(tier, "tier_id", "") or "") or None
    existing = _owned_order(service, purchase_order_id, user_id, chat_id)
    if existing is not None and existing.product_key != session.product_key:
        existing = None
    if existing is not None and existing.status not in (
            OrderStatus.DRAFT, OrderStatus.QUOTED):
        if existing.status is OrderStatus.AWAITING_PAYMENT \
                and not invoice_sent(existing) \
                and not getattr(existing, "invoice_link", None):
            # Checkout started but the interrupted attempt never confirmed an
            # invoice send.  Never resend/invent a payable invoice: expose the
            # explicit non-payable/ambiguous state and require a fresh start.
            released = await _sessions.run_async(
                "release_claim", session.token,
                expected_revision=claim_revision)
            fresh = _sessions.by_token(session.token, chat_id, user_id) \
                or session
            if not released:
                if fresh.stage == "cancelled":
                    await _show_cancelled(callback)
                    return
                if fresh.stage == "done":
                    await _show_done_order(callback, service, fresh)
                    return
                await _answer(callback, "Уже оформляю заказ.")
                return
            session.stage = "preview"
            message = ("Не удалось подтвердить отправку счёта. Начните "
                       "оформление заново.")
            await _edit_session_message(
                callback.bot, session,
                panel.unavailable_session_view(session, message))
            await _answer(callback, message, alert=True)
            return
        # The interrupted attempt already reached a durable checkout/payment
        # state. Link and show that exact order; never create a second one or
        # send a second invoice.
        completed = await _sessions.run_async(
            "complete_claim", session.token, existing.order_id,
            expected_revision=claim_revision)
        if not completed:
            await _sessions.run_async(
                "mark_done", session.token, existing.order_id)
        session.stage = "done"
        session.order_id = existing.order_id
        await _edit_session_message(
            callback.bot, session,
            panel.order_card_view(
                existing,
                late_refund_state=_late_refund_state(service, existing),
                replaced_at=_replaced_orders(
                    service, [existing]).get(existing.order_id),
                chat_id=_order_chat_id(existing, chat_id)))
        await _answer(callback)
        return
    claim_token = checkout_claim.begin(claim_key)
    try:
        try:
            result = await service.start_purchase(
                session.product_key,
                user_id=user_id, chat_id=chat_id,
                duration_seconds=session.duration_seconds,
                tier_id=session.tier_id,
                target=panel.session_target(session),
                expected_conflict=(offer.conflict
                                   if price_xtr is not None else None),
                expected_price_xtr=price_xtr,
                task_plan=task_plan,
                checkout_confirmation={
                    "revision": int(claim_revision) - 1,
                    "action": _canonical_checkout_action(
                        session.product_key.value),
                },
                claim_guard=lambda: _sessions.claim_current(
                    session.token, claim_revision),
                order_id=purchase_order_id)
        except PurchaseClaimLost:
            # Another confirm/cancel won the claim before any order existed.
            fresh = _sessions.by_token(session.token, chat_id, user_id)
            if fresh is not None and fresh.stage == "cancelled":
                await _show_cancelled(callback)
                return
            if fresh is not None and fresh.stage == "done":
                await _show_done_order(callback, service, fresh)
                return
            await _answer(callback, "Оформление уже изменилось. "
                                    "Обновите экран.", alert=True)
            return
        except PlanClarificationRequired as exc:
            # The real planner asked for exactly one user-known parameter before
            # any draft/quote/invoice existed. Keep the proposal, ask in the
            # same card, and commit nothing.
            released = await _sessions.run_async(
                "release_claim", session.token,
                expected_revision=claim_revision)
            fresh = _sessions.by_token(session.token, chat_id, user_id) or session
            if not released:
                if fresh.stage == "cancelled":
                    await _show_cancelled(callback)
                    return
                if fresh.stage == "done":
                    await _show_done_order(callback, service, fresh)
                    return
                await _answer(callback, "Уже оформляю заказ.")
                return
            fresh.stage = "preview"
            await _ask_task_clarification(callback.bot, fresh, offer, exc)
            hint = "Нужно уточнить одну деталь. " + \
                _clarification_answer_hint(fresh)
            await _answer(callback, hint)
            return
        except StaleCheckoutMaterial:
            # The frozen quote belongs to different material (an interrupted
            # confirm followed by an edit).  It was cancelled; never invoice
            # it or silently revive the old content.
            released = await _sessions.run_async(
                "release_claim", session.token,
                expected_revision=claim_revision)
            fresh = _sessions.by_token(session.token, chat_id, user_id) or session
            if not released:
                if fresh.stage == "cancelled":
                    await _show_cancelled(callback)
                    return
                if fresh.stage == "done":
                    await _show_done_order(callback, service, fresh)
                    return
                await _answer(callback, "Уже оформляю заказ.")
                return
            session.stage = "preview"
            message = panel.stale_material_text(
                panel.is_free_offer(offer))
            retry_view, _, _ = await panel.preview_for_session(
                service, session,
                task_plan=panel.session_task_plan(session))
            if retry_view is not None:
                retry_view = panel.with_notice(retry_view, message)
            else:
                retry_view = panel.unavailable_session_view(session, message)
            await _edit_session_message(callback.bot, session, retry_view)
            await _answer(callback, message, alert=True)
            return
        except Exception as exc:      # noqa: BLE001 — no stack trace to chat
            released = await _sessions.run_async(
                "release_claim", session.token,
                expected_revision=claim_revision)
            fresh = _sessions.by_token(session.token, chat_id, user_id) or session
            if not released:
                if fresh.stage == "cancelled":
                    await _show_cancelled(callback)
                    return
                if fresh.stage == "done":
                    await _show_done_order(callback, service, fresh)
                    return
                await _answer(callback, "Уже оформляю заказ.")
                return
            session.stage = "preview"
            message = panel.checkout_error_text(exc, free=free)
            retry_view, _, _ = await panel.preview_for_session(
                service, session,
                task_plan=panel.session_task_plan(session))
            if retry_view is not None:
                retry_view = panel.with_notice(retry_view, message)
            else:
                retry_view = panel.unavailable_session_view(session, message)
            await _edit_session_message(callback.bot, session, retry_view)
            await _answer(callback, message, alert=True)
            return
        completed = await _sessions.run_async(
            "complete_claim", session.token, result.order.order_id,
            expected_revision=claim_revision)
        if not completed:
            # The order is a real fact; never leave a contradictory terminal
            # draft behind.
            logger.warning(
                "[shop-panel] panel claim changed after purchase | token=%s",
                session.token)
            await _sessions.run_async(
                "mark_done", session.token, result.order.order_id)
        session.stage = "done"
        session.order_id = result.order.order_id
    finally:
        checkout_claim.end(claim_key, claim_token)
    await _edit_session_message(callback.bot, session,
                                panel.purchase_view(result))
    await _answer(callback)
    await _react_to_purchase(callback.bot, result.order)


async def _handle_edit(callback, service, user_id: int, chat_id: int,
                       token: str | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    if session.stage == "done":
        await _show_done_order(callback, service, session)
        return
    if session.product_key in INTAKE_PRODUCTS:
        await _handle_intake_edit(callback, service, user_id, chat_id, token)
        return
    if session.stage == "submitting":
        # The confirm generation owns the frozen material; editing now would
        # let a stale quote resume with different content.  Wait for the
        # current attempt (or its truthful recovery) instead.
        await _answer(callback, "Уже оформляю заказ.")
        return
    if session.product_key is ProductKey.PERSONALITY \
            and session.content_required:
        # Editing the agreed content invalidates the old confirmation and any
        # commercial selection.
        session.content_confirmed = False
        session.duration_seconds = 0
        session.tier_id = None
        session.tariff_deadline_epoch = None
    _reset_task_role_selections(session)
    session.stage = ("awaiting_image"
                     if session.product_key is ProductKey.AVATAR
                     else "awaiting_description")
    if await _sessions.run_async("save", session) is None:
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    await _edit_session_message(callback.bot, session,
                                panel.prompt_view(session))
    await _answer(callback)


async def _handle_duration(callback, service, user_id: int, chat_id: int,
                           token: str | None,
                           duration_seconds: int | None,
                           tier_id: str | None = None) -> None:
    """SHOP-NATURAL-PURCHASE-01: выбран срок для распознанной просьбы."""
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    if session.stage != "awaiting_duration":
        await _answer(callback, "Этот выбор уже неактуален.", alert=True)
        return
    try:
        views = await _load_views(service, user_id, chat_id)
    except PanelUnavailable as exc:
        await _answer(callback, str(exc), alert=True)
        return
    view = next((item for item in views
                 if item.product.key is session.product_key), None)
    offers = list(view.offers) if view is not None else []
    chosen = None
    def _selectable(offer):
        if offer.can_purchase:
            return True
        if session.product_key in INTAKE_PRODUCTS \
                and getattr(session, "content_confirmed", False):
            return all(
                reason is panel.UnavailableReason.TARGET_UNAVAILABLE
                for reason in offer.reasons)
        return False
    if tier_id:
        chosen = next(
            (offer for offer in offers
             if getattr(getattr(offer, "tier", None), "tier_id", None)
             == tier_id and _selectable(offer)), None)
    elif duration_seconds is not None:
        chosen = next(
            (offer for offer in offers
             if offer.duration_seconds == int(duration_seconds)
             and _selectable(offer)), None)
    if chosen is None:
        await _answer(callback, "Этот тариф больше недоступен. "
                                "Открой карточку заново.", alert=True)
        return
    session.duration_seconds = int(chosen.duration_seconds or 0)
    tier = getattr(chosen, "tier", None)
    # Resolve by the chosen tariff's stable id for every case (finite repeated
    # durations and indefinite), so preview/quote/checkout cannot fall back to
    # the first tariff with the same duration.
    session.tier_id = str(getattr(tier, "tier_id", "") or "") or None
    if session.product_key in INTAKE_PRODUCTS:
        # Vote way: the chosen tariff is the acquired-service term; the intake
        # now builds the vote preview/commercial step.  The deadline stays.
        session.stage = "awaiting_description"
        if await _sessions.run_async("save", session) is None:
            await _answer(callback, "Оформление устарело. Открой /shop "
                                    "заново.", alert=True)
            return
        await _handle_intake_describe(
            callback, session, str(session.description or ""))
        await _answer(callback)
        return
    session.tariff_deadline_epoch = None
    if session.product_key is ProductKey.AVATAR and not session.image_file_id:
        session.stage = "awaiting_image"
        if await _sessions.run_async("save", session) is None:
            await _answer(callback, "Оформление устарело. Открой /shop "
                                    "заново.", alert=True)
            return
        await _edit_session_message(callback.bot, session,
                                    panel.prompt_view(session))
        await _answer(callback)
        return
    session.stage = "preview"
    await _render_session_preview(callback, session, mention=False)
    await _answer(callback)


async def _handle_tier_wait(callback, service, user_id: int, chat_id: int,
                            token: str | None,
                            duration_seconds: int | None,
                            tier_id: str | None = None) -> None:
    """Manual pick inside the nearest-term warning (one CAS winner)."""
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    if session.stage != PANEL_TIER_WAIT_STAGE:
        await _answer(callback, "Срок уже выбран. Проверь новое окно.",
                      alert=True)
        return
    try:
        views = await _load_views(service, user_id, chat_id)
    except PanelUnavailable as exc:
        await _answer(callback, str(exc), alert=True)
        return
    view = next((item for item in views
                 if item.product.key is session.product_key), None)
    offers = list(view.offers) if view is not None else []
    chosen = None
    if tier_id:
        chosen = next(
            (offer for offer in offers
             if offer.can_purchase and not offer.indefinite
             and str(getattr(getattr(offer, "tier", None), "tier_id", ""))
             == str(tier_id)), None)
    elif duration_seconds is not None:
        chosen = next(
            (offer for offer in offers
             if offer.can_purchase and not offer.indefinite
             and int(offer.duration_seconds or 0)
             == int(duration_seconds)), None)
    if chosen is None:
        await _answer(callback, "Этот тариф больше недоступен. "
                                "Открой карточку заново.", alert=True)
        return
    resolved = await _sessions_call(
        "resolve_tier_wait",
        session.token, _store_now(),
        tier_id=(str(getattr(getattr(chosen, "tier", None), "tier_id", "") or "")),
        duration_seconds=int(chosen.duration_seconds or 0))
    if resolved is None:
        await _answer(callback, "Срок уже выбран. Проверь новое окно.",
                      alert=True)
        return
    _cancel_tier_wait_wake(resolved.token)
    await _continue_tier_wait(callback, service, resolved, manual=True)
    await _answer(callback)


async def _continue_tier_wait(target, service, session: panel.PanelSession,
                              *, manual: bool) -> bool:
    """Continue the single winning choice; paid never auto-charges."""
    await _touch_session_activity(session)
    if session.product_key in INTAKE_PRODUCTS and session.intake_session_id:
        intake = _get_intake()
        if intake is None:
            await _edit_session_message(
                target, session,
                panel.unavailable_session_view(
                    session, "сервис предложений недоступен"))
            return False
        try:
            outcome = await intake.edit_field(
                user_id=session.user_id, chat_id=session.chat_id,
                session_id=session.intake_session_id, field="duration",
                duration_seconds=int(session.duration_seconds or 0),
                tier_id=session.tier_id)
        except Exception:      # noqa: BLE001 — keep the durable draft
            logger.warning("[shop-panel] tier-wait continuation failed | "
                           "token=%s", session.token, exc_info=True)
            return False
        if (not manual and outcome.status == INTAKE_PREVIEW
                and await _tier_wait_is_free_vote(outcome)):
            # Owner 2026-12-08: a FREE vote may proceed to its poll only after
            # the explicit warning.  The continuation is allowed only when the
            # fresh preview is materially identical to the warning the user
            # actually saw; otherwise the changed terms must be rendered and
            # explicitly confirmed.  Never synthesize consent from the fresh
            # preview's new hash.
            if _tier_wait_displayed_terms_match(
                    session.tier_wait, outcome.preview or {}):
                fingerprint = str(
                    (outcome.preview or {}).get("fingerprint") or "")
                confirm = await intake.confirm(
                    user_id=session.user_id, chat_id=session.chat_id,
                    session_id=session.intake_session_id,
                    expected_fingerprint=fingerprint)
                try:
                    return await _apply_intake_edit(target, session, confirm)
                except Exception as exc:      # noqa: BLE001 — keep the order
                    await _reply_intake_failure(target, exc)
                    return True
            logger.info("[shop-panel] tier-wait terms changed after warning | "
                        "token=%s", session.token)
        try:
            return await _apply_intake_edit(target, session, outcome)
        except Exception as exc:      # noqa: BLE001 — keep the order
            await _reply_intake_failure(target, exc)
            return True
    if session.product_key in (ProductKey.PERSONALITY, ProductKey.TASK) \
            and not str(session.description or "").strip():
        session.stage = "awaiting_description"
        if await _sessions.run_async(
                "save", session, touch_activity=True) is None:
            return False
        return bool(await _edit_session_message(
            target, session, panel.prompt_view(session)))
    if session.product_key is ProductKey.AVATAR and not session.image_file_id:
        session.stage = "awaiting_image"
        if await _sessions.run_async(
                "save", session, touch_activity=True) is None:
            return False
        return bool(await _edit_session_message(
            target, session, panel.prompt_view(session)))
    session.stage = "preview"
    if await _sessions.run_async(
            "save", session, touch_activity=True) is None:
        return False
    return bool(await _render_session_preview(target, session, mention=False))


async def _handle_cancel_session(callback, user_id: int, chat_id: int,
                                 token: str | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление уже отменено.")
        return
    if session.stage == "done":
        await _answer(callback, "Заказ уже оформлен. Открой «Мои покупки».",
                      alert=True)
        return
    if session.stage in (PANEL_TIER_WAIT_STAGE, PANEL_TIER_RESOLVING_STAGE):
        status, payload = await _cancel_waiting_intake(
            session, user_id=user_id, chat_id=chat_id)
        if status == "done":
            await _show_done_order(callback, get_shop_panel_service(), payload)
            return
        if status != "cancelled":
            await _answer(callback, str(payload), alert=True)
            return
        cancel = getattr(_sessions, "cancel_tier_wait", None)
        cancelled = (await _sessions_call(
            "cancel_tier_wait", session.token, _store_now())
            if callable(cancel) else None)
        if cancelled is None:
            await _answer(callback, "Срок уже выбран. Проверь новое окно.",
                          alert=True)
            return
        _cancel_tier_wait_wake(cancelled.token)
        await _discard_session_window(callback.bot, cancelled,
                                      panel.cancelled_session_view())
        await _answer(callback)
        return
    status, payload = await _cancel_checkout_session(
        session, user_id=user_id, chat_id=chat_id)
    if status == "cancelled":
        await _discard_session_window(callback.bot, payload,
                                      panel.cancelled_session_view())
        await _answer(callback)
        return
    if status == "done":
        await _show_done_order(callback, get_shop_panel_service(), payload)
        return
    await _answer(callback, str(payload), alert=True)


def _intake_owns_term(session: panel.PanelSession) -> bool:
    """The semantic intake lane owns the term of moderation/vote purchases.

    Those drafts are created with the detector's duration (often ``None``) and
    their typed target lives in the intake session, not in the panel draft, so
    the panel must never offer them the catalog term chooser: it has no valid
    target for it and would render an unavailable screen instead of resuming
    the intake preview (or asking the user to describe the action again).
    """
    return (session.product_key in INTAKE_PRODUCTS
            or bool(session.intake_session_id))


def _duration_choice_needed(service, session: panel.PanelSession) -> bool:
    """True only when the draft never committed a real catalog term.

    A draft saved with ``awaiting_duration`` has ``duration_seconds=None``
    until the user presses a real tariff button.  Such a draft must always be
    re-offered the catalog term chooser: never a default tariff, because a
    silent default could later invoice a term the buyer never chose.
    """
    if session.duration_seconds is not None:
        return False
    if _intake_owns_term(session):
        return False
    if service is None or session.product_key is ProductKey.IMAGE_GENERATION:
        return False
    effective = getattr(getattr(service, "catalog", None), "effective", None)
    if not callable(effective):
        return False
    try:
        tiers = getattr(effective(session.product_key), "tiers", ()) or ()
    except Exception:      # noqa: BLE001 — unknown catalog is not a default
        return False
    return bool(tiers)


async def _handle_recover(callback, service, user_id: int, chat_id: int,
                          token: str | None) -> None:
    """«Продолжить»/«Обновить»: revive a superseded/expired durable draft."""
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    if session.stage == "done":
        await _show_done_order(callback, service, session)
        return
    if session.stage == "expired":
        # Expiry is terminal for this checkout; a stale «Обновить»/«Продолжить»
        # button only explains it and never revives the old deal.
        await _show_expired(callback, session)
        return
    if session.stage == "cancelled":
        # A stale «Продолжить оформление» button may still sit on the live main
        # shop window (the durable draft survived its checkout).  Pressing it
        # must return the main surface to home, not overwrite that window with
        # the terminal «Оформление отменено» text.
        message = getattr(callback, "message", None)
        message_id = getattr(message, "message_id", None)
        window = _main_window(chat_id, user_id, _thread_id_of(callback))
        on_main = (
            message_id is not None
            and ((window is not None
                  and int(window.message_id) == int(message_id))
                 or (session.panel_message_from_bot
                     and session.panel_message_id is not None
                     and int(session.panel_message_id) == int(message_id))))
        if on_main:
            await _handle_home(callback, service, user_id, chat_id)
            return
        await _show_cancelled(callback)
        return
    current = _sessions.get(chat_id, user_id)
    if session.superseded and current is not None \
            and current.token != session.token \
            and (current.description or current.image_file_id
                 or current.stage in ("preview", "intake_preview")):
        # An explicit old-token resume must not evict a newer checkout that
        # already has material user data.  An empty newer draft may be replaced.
        await _answer(callback, "Оформление устарело. Открой /shop заново.",
                      alert=True)
        return
    session = await _sessions.run_async("activate", session.token) or session
    if session.stage == "awaiting_content_confirm":
        await _edit_session_message(callback.bot, session,
                                    panel.content_confirm_view(session))
        await _answer(callback)
        return
    if session.stage == "awaiting_duration":
        expire = getattr(_sessions, "expire_tariff_selection", None)
        deadline = getattr(session, "tariff_deadline_epoch", None)
        if deadline and callable(expire) \
                and int(deadline) <= int(_store_now().timestamp()):
            expired = await _sessions_call(
                "expire_tariff_selection", session.token, _store_now())
            if expired is not None:
                session = expired
        if session.stage == "awaiting_content_confirm":
            await _edit_session_message(callback.bot, session,
                                        panel.content_confirm_view(session))
            await _answer(callback, "Время выбора тарифа истекло. "
                                    "Подтверди личность заново.",
                          alert=True)
            return
        await _send_duration_choice(callback, session)
        await _answer(callback)
        return
    if session.stage == PANEL_TIER_WAIT_STAGE:
        wait = dict(session.tier_wait or {})
        try:
            views = await _load_views(service, user_id, chat_id)
            view = next((item for item in views
                         if item.product.key is session.product_key), None)
            offers = list(view.offers) if view is not None else []
        except PanelUnavailable:
            offers = []
        view = panel.tier_wait_view(
            session, offers,
            requested_seconds=int(wait.get("requested_seconds") or 0),
            chosen_tier_id=str(wait.get("chosen_tier_id") or ""),
            chosen_duration_seconds=int(
                wait.get("chosen_duration_seconds") or 0),
            timeout_seconds=resolve_panel_tier_wait_seconds(chat_id),
            vote=session.product_key in INTAKE_PRODUCTS)
        ok = await _edit_session_message(callback.bot, session, view)
        if ok:
            # A re-delivered warning is a delivered warning.  Give it a new,
            # coherent wait from now; the old deadline (possibly consumed by
            # the failed send) must not silently continue or never fire.
            timeout = resolve_panel_tier_wait_seconds(chat_id)
            deadline = _store_now() + timedelta(
                seconds=max(1, int(timeout)))
            session.tier_wait = {
                **wait,
                "warned": True,
                "deadline_epoch": int(deadline.timestamp()),
            }
            await _sessions.run_async("save", session)
            _schedule_tier_wait_wake(session.token, deadline)
        await _answer(callback, "Продолжаем оформление." if ok else None,
                      alert=not ok)
        return
    if session.stage == "awaiting_duration" and not _intake_owns_term(session):
        # Both a superseded and an expired draft that still lacks its term
        # must resume at the same real catalog question, never at a default
        # preview (which would make confirm fail or invoice a hidden term).
        # Intake products are excluded: their term is owned by the intake lane
        # handled below, and the panel has no typed target for a chooser here.
        ok = await _send_duration_choice(callback, session)
        await _answer(
            callback,
            "Выбери срок — тарифы показаны заново." if ok else
            "Не удалось обновить. Попробуй позже.", alert=not ok)
        return
    if session.product_key in INTAKE_PRODUCTS and session.intake_session_id:
        # "Вернуться к оформлению" after a technical failure must open the
        # SAVED durable terms, not a generic description question.  A genuine
        # missing-field clarification keeps its own question.
        intake = _get_intake()
        outcome = None
        if intake is not None:
            refresher = getattr(intake, "refresh_preview", None)
            try:
                if callable(refresher):
                    outcome = await refresher(
                        user_id=user_id, chat_id=chat_id,
                        session_id=session.intake_session_id)
                if outcome is None:
                    outcome = intake.session_view(
                        user_id=user_id, chat_id=chat_id,
                        session_id=session.intake_session_id)
            except Exception:      # noqa: BLE001 — fall back to prompt
                outcome = None
        if outcome is not None and outcome.status == INTAKE_PREVIEW:
            # Explicit return abandons the failed correction; a later edit
            # starts from the current preview revision, not the old marker.
            _drop_intake_retry_marker(session)
            session.stage = "intake_preview"
            if await _sessions.run_async("save", session) is None:
                await _answer(callback, "Оформление устарело. Открой /shop "
                                        "заново.", alert=True)
                return
            await _edit_session_message(callback.bot, session,
                                        panel.intake_view(session, outcome))
            await _answer(callback, "Оформление обновлено.")
            return
        if outcome is not None and outcome.status == INTAKE_CLARIFICATION:
            _drop_intake_retry_marker(session)
            session.stage = "awaiting_description"
            if await _sessions.run_async("save", session) is None:
                await _answer(callback, "Оформление устарело. Открой /shop "
                                        "заново.", alert=True)
                return
            await _edit_session_message(callback.bot, session,
                                        panel.intake_view(session, outcome))
            await _answer(callback, "Продолжаем оформление.")
            return
    if session.stage in ("awaiting_description", "awaiting_image"):
        await _edit_session_message(callback.bot, session,
                                    panel.prompt_view(session))
        await _answer(callback, "Продолжаем оформление.")
        return
    if session.product_key in INTAKE_PRODUCTS and not session.intake_session_id:
        session.stage = "awaiting_description"
        if await _sessions.run_async("save", session) is None:
            await _answer(callback, "Оформление устарело. Открой /shop "
                                    "заново.", alert=True)
            return
        await _edit_session_message(callback.bot, session,
                                    panel.prompt_view(session))
        await _answer(callback, "Опиши действие ещё раз одним сообщением.")
        return
    if session.product_key in INTAKE_PRODUCTS and session.intake_session_id:
        intake = _get_intake()
        outcome = None
        if intake is not None:
            try:
                outcome = intake.session_view(
                    user_id=user_id, chat_id=chat_id,
                    session_id=session.intake_session_id)
            except Exception:      # noqa: BLE001
                outcome = None
        if outcome is not None and outcome.status == INTAKE_PREVIEW:
            # Explicit return abandons the failed correction; a later edit
            # starts from the current preview revision, not the old marker.
            _drop_intake_retry_marker(session)
            session.stage = "intake_preview"
            if await _sessions.run_async("save", session) is None:
                await _answer(callback, "Оформление устарело. Открой /shop "
                                        "заново.", alert=True)
                return
            await _edit_session_message(callback.bot, session,
                                        panel.intake_view(session, outcome))
            await _answer(callback, "Оформление обновлено.")
            return
        session.stage = "awaiting_description"
        if await _sessions.run_async("save", session) is None:
            await _answer(callback, "Оформление устарело. Открой /shop "
                                    "заново.", alert=True)
            return
        await _edit_session_message(callback.bot, session,
                                    panel.prompt_view(session))
        await _answer(callback, "Опиши действие ещё раз одним сообщением.")
        return
    ok = await _render_session_preview(callback, session, mention=False)
    await _answer(callback,
                  "Оформление обновлено." if ok else
                  "Не удалось обновить. Попробуй позже.", alert=not ok)


async def _handle_order_refresh(callback, service, user_id: int, chat_id: int,
                                order_id: str | None) -> None:
    """Edit the same order message with the current read-only status."""
    order = _owned_order(service, order_id, user_id, chat_id)
    if order is None:
        await _answer(callback, "Заказ не найден.", alert=True)
        return
    replaced = _replaced_orders(service, [order]).get(order.order_id)
    view = panel.order_card_view(
        order, late_refund_state=_late_refund_state(service, order),
        replaced_at=replaced, chat_id=_order_chat_id(order, chat_id),
        now=_now())
    rendered = await _edit_message(callback.message, view)
    if not rendered:
        # A legacy/unbound old card must never be edited publicly; refresh the
        # buyer's personal window instead.
        await _show_main_panel(callback, chat_id, user_id, view)
    await _answer(callback)


# ---------------------------------------------------------------------------
# personal surfaces
# ---------------------------------------------------------------------------
async def _handle_status(callback, service, user_id: int, chat_id: int,
                         order_id: str | None) -> None:
    order = _owned_order(service, order_id, user_id, chat_id)
    if order is None:
        await _answer(callback, "Заказ не найден.", alert=True)
        return
    late_state = _late_refund_state(service, order)
    replaced = _replaced_orders(service, [order]).get(order.order_id)
    text = panel.financial_status(
        order, late_refund_state=late_state, replaced_at=replaced,
        now=_now(), chat_id=_order_chat_id(order, chat_id))
    if order.status is OrderStatus.AWAITING_PAYMENT \
            and order.payment is None \
            and late_state is None \
            and replaced is None:
        # Only a confirmed absence of any ledger refund fact invites payment.
        # An unknown/failed ledger read shows "Проверяю состояние платежа"
        # and never a second-payment invitation.
        text += " Оплата проходит в личном чате с ботом."
    await _answer(callback, text, alert=True)


async def _handle_mine(callback, service, user_id: int,
                       chat_id: int | None = None) -> None:
    try:
        orders = service.orders.list_by_user(int(user_id))
    except Exception:      # noqa: BLE001
        await _answer(callback, "Не удалось получить покупки. Попробуй позже.",
                      alert=True)
        return
    chat_ids = {_order_chat_id(order, chat_id) for order in orders}
    chat_labels = await _chat_titles(
        _bot_of(callback), chat_ids, source=callback)
    live_ids = await _live_effect_ids(orders)
    text = panel.purchases_text(
        orders, late_refund_states=_late_refund_states(service, orders),
        replaced_at=_replaced_orders(service, orders),
        live_order_ids=live_ids,
        chat_id=chat_id, chat_labels=chat_labels, now=_now())
    if await _send_private(callback, panel.PanelView(text)):
        await _answer(callback)
    else:
        await _answer(callback, panel.alert_text(text), alert=True)


async def _effect_for(order):
    """Live-эффект личности/поручения из общего ``default_effect`` seam."""
    return await panel.order_effect(order)


async def _effect_live(order) -> bool:
    """Подтверждённая живая directive/overlay, а не догадка по сроку."""
    return await panel.order_effect_live(order)


async def _live_effect_ids(orders) -> set[str]:
    return await panel.live_effect_order_ids(orders)


def _active_with_live(orders, live_ids: set[str], *,
                      now: datetime | None = None,
                      replaced_at: dict | None = None):
    """Активные по сроку + доставленные заказы с живой directive/overlay.

    A formally replaced obligation is terminated by the new service and is
    never an active row even when its old quote term has not elapsed yet.
    """
    replaced_ids = {str(key) for key in (replaced_at or {})}
    active = []
    for order in panel.active_orders(orders, now=now):
        if str(order.order_id) in replaced_ids:
            continue
        if (order.product_key in panel.EFFECT_SESSION_PRODUCTS
                and order.status is OrderStatus.DELIVERED
                and str(order.order_id) not in live_ids):
            # A delivered effect session whose live directive/overlay is no
            # longer present is terminal now even while its quote term runs.
            continue
        active.append(order)
    seen = {order.order_id for order in active}
    for order in orders:
        if (order.order_id in live_ids
                and order.status is OrderStatus.DELIVERED
                and order.order_id not in seen
                and str(order.order_id) not in replaced_ids):
            active.append(order)
            seen.add(order.order_id)
    return active


#: Последняя отправленная пользователю поверхность «Мои активные услуги»:
#: user_id → (chat_id, message_id). Позволяет обновлять её на месте из
#: callback другого чата, не плодя дубликаты приватных списков.
_ACTIVE_SURFACES: dict[int, tuple[int, int]] = {}


def _remember_active_surface(user_id: int, chat_id: int,
                             message_id: int | None) -> None:
    if message_id is None:
        return
    _ACTIVE_SURFACES[int(user_id)] = (int(chat_id), int(message_id))


async def _handle_active(callback, service, user_id: int,
                         chat_id: int | None = None) -> None:
    if chat_id is None:
        chat_id = _source_chat_id(callback) or int(user_id)
    try:
        orders = service.orders.list_by_user(int(user_id))
    except Exception:      # noqa: BLE001
        await _answer(callback, "Не удалось получить активные услуги. "
                                "Попробуй позже.", alert=True)
        return
    live_ids = await _live_effect_ids(orders)
    replaced = _replaced_orders(service, orders)
    active = _active_with_live(orders, live_ids, now=_now(),
                               replaced_at=replaced)
    if not active:
        await _answer(callback, "Активных услуг пока нет.", alert=True)
        return
    chat_ids = {_order_chat_id(order, chat_id) for order in active}
    chat_labels = await _chat_titles(
        _bot_of(callback), chat_ids, source=callback)
    view = panel.active_view(
        active, now=_now(), stoppable_order_ids=live_ids,
        late_refund_states=_late_refund_states(service, active),
        replaced_at=replaced, chat_id=chat_id, chat_labels=chat_labels,
        votes=_votes_for_orders(active))
    sent = await _send_private(callback, view)
    if sent is not None:
        _remember_active_surface(user_id, int(user_id),
                                 getattr(sent, "message_id", None))
        await _answer(callback)
    else:
        await _answer(callback, panel.alert_text(view.text), alert=True)


async def _effect_cancel(order, user_id: int) -> bool:
    """Остановить live-эффект личности/поручения через общий seam."""
    return await panel.cancel_effect_for_order(
        order, user_id=user_id, actor_source="shop_panel")


async def _edit_private_surface(bot, user_id: int, message_id: int,
                                view: panel.PanelView) -> bool:
    if bot is None:
        return False
    if _delivery_scope_conflict(int(user_id), int(message_id)):
        return False
    kwargs: dict[str, Any] = {
        "chat_id": int(user_id), "message_id": int(message_id),
        "text": view.text, "parse_mode": "HTML",
    }
    keyboard = _keyboard(view)
    if keyboard is not None:
        kwargs["reply_markup"] = keyboard
    try:
        await bot.edit_message_text(**kwargs)
        return True
    except Exception as exc:      # noqa: BLE001
        return "message is not modified" in str(exc).lower()


async def _refresh_active_surface(callback, service, user_id: int,
                                  chat_id: int) -> None:
    """Обновить персональную поверхность, не публикуя её в общий чат."""
    try:
        orders = service.orders.list_by_user(int(user_id))
        live_ids = await _live_effect_ids(orders)
        replaced = _replaced_orders(service, orders)
        active = _active_with_live(orders, live_ids, now=_now(),
                                   replaced_at=replaced)
        chat_ids = {_order_chat_id(order, chat_id) for order in active}
        chat_labels = await _chat_titles(
            _bot_of(callback), chat_ids, source=callback)
        view = panel.active_view(
            active, now=_now(), stoppable_order_ids=live_ids,
            late_refund_states=_late_refund_states(service, active),
            replaced_at=replaced, chat_id=chat_id, chat_labels=chat_labels,
            votes=_votes_for_orders(active))
        if int(chat_id) == int(user_id):
            await _edit_message(callback.message, view)
            _remember_active_surface(
                user_id, chat_id,
                getattr(getattr(callback, "message", None),
                        "message_id", None))
            return
        surface = _ACTIVE_SURFACES.get(int(user_id))
        if surface is not None and await _edit_private_surface(
                _bot_of(callback), user_id, surface[1], view):
            return
        sent = await _send_private(callback, view)
        if sent is not None:
            _remember_active_surface(user_id, int(user_id),
                                     getattr(sent, "message_id", None))
    except Exception:      # noqa: BLE001 — подтверждение уже отправлено
        logger.info("[shop-panel] active surface refresh failed", exc_info=True)


async def _handle_stop_active_session(callback, service, order, user_id: int,
                                      chat_id: int) -> None:
    """Досрочно закрыть доставленную активную личность/поручение владельца."""
    outcome = await panel.buyer_cancel_or_stop(
        service, order, user_id=user_id, actor_source="shop_panel",
        chat_id=chat_id)
    await _answer(callback, outcome.message, alert=outcome.alert)
    if outcome.ok:
        await _refresh_active_surface(callback, service, user_id, chat_id)


async def _handle_cancel_order(callback, service, user_id: int, chat_id: int,
                               order_id: str | None) -> None:
    order = _owned_order(service, order_id, user_id, chat_id)
    if order is None:
        await _answer(callback, "Заказ не найден.", alert=True)
        return
    outcome = await panel.buyer_cancel_or_stop(
        service, order, user_id=user_id, actor_source="shop_panel",
        chat_id=chat_id)
    await _answer(callback, outcome.message, alert=outcome.alert)
    if outcome.ok:
        await _refresh_active_surface(callback, service, user_id, chat_id)


async def _handle_close(callback) -> None:
    message = getattr(callback, "message", None)
    chat = getattr(message, "chat", None)
    user = getattr(callback, "from_user", None)
    message_id = getattr(message, "message_id", None)
    if chat is None or user is None:
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    chat_id = _source_chat_id(callback)
    user_id = int(user.id)
    message_id = getattr(message, "message_id", None)
    actual_chat_id = int(getattr(chat, "id", 0) or 0)
    thread_id = _thread_id_of(callback)
    ownership = _window_ownership(callback, chat_id, user_id)
    if ownership == "foreign":
        # A foreign close must not delete/edit anything, clear another owner's
        # registry, close this user's window, or cancel an order.
        await _answer(callback, "Это меню другого участника. Открой своё "
                                "через /shop.", alert=True)
        return
    if ownership != "own":
        # An unregistered/legacy keyboard cannot prove ownership: never delete.
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    async with _OWNER_GATE.hold(chat_id, user_id, thread_id):
        window = _main_window(chat_id, user_id, thread_id)
        session = _sessions.get(chat_id, user_id)
        delivery = getattr(callback, "_shop_delivery", None)
        is_main = bool(
            (window is not None and int(window.message_id) == int(message_id or 0)
             and int(message_id or 0) > 0)
            or (delivery is not None
                and str(delivery.logical_window).startswith("main:")))
        is_checkout = bool(
            (session is not None
             and session.session_message_id is not None
             and int(message_id or 0) > 0
             and int(session.session_message_id) == int(message_id))
            or (delivery is not None
                and str(delivery.logical_window).startswith("panel:")))
        bot = _bot_of(callback)
        if is_main:
            if delivery is not None:
                registry_chat, registry_thread = _delivery_registry_scope(
                    delivery, chat_id, thread_id)
            else:
                registry_chat, registry_thread = chat_id, thread_id
            await asyncio.to_thread(
                _forget_main_window, registry_chat, user_id, registry_thread)
            await _close_main_surface(
                bot, chat_id, user_id, thread_id, message_id,
                legacy_chat_id=actual_chat_id)
            if session is not None and session.session_message_id is not None \
                    and not (delivery is not None
                             and str(delivery.logical_window).startswith(
                                 "panel:")):
                await _close_session_surface(bot, session)
        elif is_checkout:
            await _close_session_surface(bot, session)
        else:
            await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                          alert=True)
            return
    await _answer(callback)


def _detach_session_window(session, message_id: int | None, *,
                           clear_panel_anchor: bool = False) -> None:
    clearer = getattr(_sessions, "clear_session_window", None)
    if not callable(clearer):
        return
    try:
        clearer(session.token, message_id,
                clear_panel_anchor=clear_panel_anchor)
    except TypeError:
        try:
            clearer(session.token, message_id)
        except TypeError:
            try:
                clearer(session.token)
            except Exception:      # noqa: BLE001 — draft row stays untouched
                logger.info("[shop-panel] session window detach failed",
                            exc_info=True)
        except Exception:      # noqa: BLE001
            logger.info("[shop-panel] session window detach failed",
                        exc_info=True)
    except Exception:      # noqa: BLE001
        logger.info("[shop-panel] session window detach failed", exc_info=True)


async def _detach_session_window_async(session, message_id: int | None, *,
                                       clear_panel_anchor: bool = False
                                       ) -> None:
    """Offloaded window detach: never acquire the write gate on the loop."""
    clearer = getattr(_sessions, "clear_session_window", None)
    if not callable(clearer):
        return
    try:
        await _sessions_call(
            "clear_session_window", session.token, message_id,
            clear_panel_anchor=clear_panel_anchor)
    except TypeError:
        try:
            await _sessions_call(
                "clear_session_window", session.token, message_id)
        except TypeError:
            try:
                await _sessions_call("clear_session_window", session.token)
            except Exception:      # noqa: BLE001 — draft row stays untouched
                logger.info("[shop-panel] session window detach failed",
                            exc_info=True)
        except Exception:      # noqa: BLE001
            logger.info("[shop-panel] session window detach failed",
                        exc_info=True)
    except Exception:      # noqa: BLE001
        logger.info("[shop-panel] session window detach failed", exc_info=True)


# ---------------------------------------------------------------------------
# rendering helpers
# ---------------------------------------------------------------------------
async def _load_views(service: ShopPaymentService | None, user_id: int,
                      chat_id: int):
    if service is None:
        raise PanelUnavailable("Магазин временно недоступен.")
    try:
        return await service.list_offers(
            user_id=int(user_id), chat_id=int(chat_id))
    except PaymentConfigError as exc:
        raise PanelUnavailable("Платёжная система не настроена.") from exc
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-panel] listing failed", exc_info=True)
        raise PanelUnavailable("Не удалось открыть магазин. "
                               "Попробуй позже.") from exc


def _keyboard(view: panel.PanelView) -> InlineKeyboardMarkup | None:
    rows: list[list[InlineKeyboardButton]] = []
    for row in view.rows:
        buttons: list[InlineKeyboardButton] = []
        for button in row:
            if button.url:
                buttons.append(InlineKeyboardButton(text=button.text,
                                                    url=button.url))
            elif button.data:
                buttons.append(InlineKeyboardButton(text=button.text,
                                                    callback_data=button.data))
        if buttons:
            rows.append(buttons)
    return InlineKeyboardMarkup(inline_keyboard=rows) if rows else None


_TERMINAL_DRAFT_STAGES = frozenset({"done", "cancelled", "expired"})


def _supports_windows(store) -> bool:
    return callable(getattr(store, "register_window", None))


async def _sessions_call(op: str, /, *args, **kwargs):
    """Run a panel-store operation off the event loop when the store blocks.

    SQLitePanelDraftStore shares the DB single-writer gate with the rest of
    the process. A sync gate wait on the event-loop thread would prevent the
    task holding the gate from releasing it; handlers therefore offload
    panel-store calls through the existing ``run_async`` seam.
    """
    runner = getattr(_sessions, "run_async", None)
    if callable(runner):
        return await runner(op, *args, **kwargs)
    return await asyncio.to_thread(getattr(_sessions, op), *args, **kwargs)


def _target_chat_label(source) -> str | None:
    """Human target-chat label for a checkout; never a numeric id."""
    message = getattr(source, "message", None) or source
    chat = getattr(message, "chat", None)
    if chat is None:
        return None
    title = str(getattr(chat, "title", "") or "").strip()
    chat_type = str(getattr(chat, "type", "") or "").lower()
    if chat_type in ("group", "supergroup", "channel") and title:
        return title
    if chat_type == "private":
        return "личные сообщения"
    return title or None


def thread_scope_of(source) -> int | None:
    """Actual Telegram forum topic of a Message/CallbackQuery/source.

    In a non-forum supergroup Telegram also sets ``message_thread_id`` on
    messages in a reply chain (the root message id).  That is a reply-thread
    metadata field, not a forum topic: treating it as a topic scope made a
    reply to the bot's checkout prompt fail the exact match against the
    session opened in the General/non-forum scope.  Only a real forum topic
    (``is_topic_message`` or a forum chat) carries a topic scope; otherwise
    ``None`` is the non-forum/General scope.
    """
    if source is None:
        return None
    override = getattr(source, "_shop_source_thread_id", _MISSING_ATTR)
    if override is not _MISSING_ATTR:
        try:
            return int(override) if override is not None else None
        except (TypeError, ValueError):
            return None
    if getattr(source, "_thread_scope_normalized", False):
        value = getattr(source, "message_thread_id", None)
        try:
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None
    message = getattr(source, "message", None)
    if message is None:
        message = source
    value = getattr(message, "message_thread_id", None)
    if value is None:
        return None
    chat = (getattr(message, "chat", None)
            or getattr(source, "chat", None))
    is_forum = getattr(chat, "is_forum", None) if chat is not None else None
    is_topic = getattr(message, "is_topic_message", None)
    if is_topic is True or is_forum is True:
        try:
            return int(value)
        except (TypeError, ValueError):
            return None
    return None


#: Backward-compatible private name used by the panel module.
_thread_id_of = thread_scope_of


def _raw_main_window(chat_id: int, user_id: int,
                     thread_id: int | None = None):
    if not _supports_windows(_sessions):
        return None
    try:
        return _sessions.window(int(chat_id), int(user_id), kind="main",
                                thread_id=thread_id)
    except Exception:      # noqa: BLE001 — panel stays usable without registry
        logger.info("[shop-panel] window lookup failed", exc_info=True)
        return None


def _main_window(chat_id: int, user_id: int,
                 thread_id: int | None = None):
    window = _raw_main_window(chat_id, user_id, thread_id)
    if window is None:
        return None
    try:
        mid = int(getattr(window, "message_id", 0) or 0)
    except (TypeError, ValueError):
        return None
    if mid <= 0:
        return None
    if _delivery_scope_conflict(chat_id, mid):
        return None
    return window


def _register_main_window(chat_id: int, user_id: int, message_id: int | None,
                          thread_id: int | None = None):
    if message_id is None or not _supports_windows(_sessions):
        return None
    try:
        mid = int(message_id)
    except (TypeError, ValueError):
        return None
    if mid <= 0:
        return None
    if _delivery_scope_conflict(chat_id, mid):
        logger.info("[shop-panel] window register skipped: delivery scope "
                    "conflict | chat=%s | message=%s", chat_id, mid)
        return None
    try:
        return _sessions.register_window(
            int(chat_id), int(user_id), mid, kind="main",
            thread_id=thread_id)
    except Exception:      # noqa: BLE001
        logger.info("[shop-panel] window register failed", exc_info=True)
        return None


def _touch_main_window(chat_id: int, user_id: int, message_id: int | None,
                       thread_id: int | None = None) -> None:
    if message_id is None or not _supports_windows(_sessions):
        return
    try:
        mid = int(message_id)
    except (TypeError, ValueError):
        return
    if mid <= 0 or _delivery_scope_conflict(chat_id, mid):
        return
    try:
        _sessions.touch_window(
            int(chat_id), int(user_id), mid, kind="main",
            thread_id=thread_id)
    except Exception:      # noqa: BLE001
        logger.info("[shop-panel] window touch failed", exc_info=True)


def _forget_main_window(chat_id: int, user_id: int,
                        thread_id: int | None = None):
    if not _supports_windows(_sessions):
        return None
    try:
        return _sessions.close_window(int(chat_id), int(user_id), kind="main",
                                      thread_id=thread_id)
    except Exception:      # noqa: BLE001
        logger.info("[shop-panel] window close failed", exc_info=True)
        return None


def _window_owner(chat_id: int, thread_id: int | None,
                  message_id: int | None) -> int | None:
    if message_id is None or not _supports_windows(_sessions):
        return None
    try:
        mid = int(message_id)
    except (TypeError, ValueError):
        return None
    if mid <= 0 or _delivery_scope_conflict(chat_id, mid):
        return None
    getter = getattr(_sessions, "window_owner", None)
    if not callable(getter):
        return None
    try:
        return getter(int(chat_id), thread_id, mid)
    except Exception:      # noqa: BLE001 — unknown owner ≠ foreign
        logger.info("[shop-panel] window owner lookup failed", exc_info=True)
        return None


def _session_owns_message(chat_id: int, user_id: int,
                          message_id: int | None) -> bool:
    if message_id is None:
        return False
    try:
        mid = int(message_id)
    except (TypeError, ValueError):
        return False
    if mid <= 0 or _delivery_scope_conflict(chat_id, mid):
        return False
    session = _sessions.get(chat_id, user_id)
    return (session is not None
            and session.session_message_id is not None
            and int(session.session_message_id) == mid)


def _window_ownership(callback, chat_id: int, user_id: int) -> str:
    """Classify a main-panel button as own / foreign / legacy.

    Only ``own`` may edit the message.  A confirmed foreign registration gets a
    personal toast; an unregistered (legacy) keyboard may only open a new own
    window, never be edited as the current user's surface.
    """
    thread_id = _thread_id_of(callback)
    message = getattr(callback, "message", None)
    message_id = getattr(message, "message_id", None)
    actual_chat = getattr(message, "chat", None)
    try:
        actual_chat_id = int(getattr(actual_chat, "id", 0) or 0)
    except (TypeError, ValueError):
        actual_chat_id = 0
    delivery = getattr(callback, "_shop_delivery", None)
    if delivery is not None:
        if delivery.recipient_role != "buyer":
            return "foreign"
        try:
            delivery_chat = int(getattr(delivery, "delivery_chat_id", 0) or 0)
        except (TypeError, ValueError):
            delivery_chat = 0
        if int(delivery.owner_user_id) == int(user_id) \
                and int(delivery.source_chat_id) == int(chat_id) \
                and (not actual_chat_id or not delivery_chat
                     or delivery_chat == actual_chat_id):
            if str(delivery.logical_window).startswith("main:"):
                return "own"
            if str(delivery.logical_window).startswith("panel:"):
                return "own"
    window = _main_window(chat_id, user_id, thread_id)
    if window is not None and message_id is not None \
            and int(message_id) > 0 \
            and int(window.message_id) == int(message_id) > 0:
        return "own"
    if message_id is not None and int(message_id) > 0 \
            and _session_owns_message(chat_id, user_id, message_id):
        return "own"
    if message_id is not None and int(message_id) > 0:
        owner = _window_owner(chat_id, thread_id, message_id)
        if owner is not None and int(owner) != int(user_id):
            return "foreign"
    return "legacy"


def _window_allows(callback, chat_id: int, user_id: int) -> bool:
    """True only when the clicked message is this user's current surface."""
    return _window_ownership(callback, chat_id, user_id) == "own"


class _CallbackSource:
    """Message-like send source for a callback-driven fresh window."""

    def __init__(self, callback):
        self._original = callback
        self.bot = _bot_of(callback)
        self.from_user = getattr(callback, "from_user", None)
        message = getattr(callback, "message", None)
        self.chat = getattr(message, "chat", None)
        self.message_thread_id = _thread_id_of(callback)
        self._thread_scope_normalized = True
        self._shop_source_chat_id = getattr(
            callback, "_shop_source_chat_id", None)
        self._shop_source_thread_id = getattr(
            callback, "_shop_source_thread_id", None)
        if self._shop_source_chat_id is not None:
            self._chat_id = int(self._shop_source_chat_id)
        else:
            self._chat_id = getattr(self.chat, "id", None)

    async def answer(self, text: str, **kwargs):
        return await self.bot.send_message(chat_id=int(self._chat_id),
                                           text=text, **kwargs)


async def _open_own_window_from_callback(callback, service, user_id: int,
                                         chat_id: int) -> None:
    """Open a fresh own window below the interaction without editing legacy."""
    try:
        source = _CallbackSource(callback)
    except Exception:      # noqa: BLE001 — no bot: nothing safe to open
        await _answer(callback, "Кнопка устарела. Открой /shop заново.",
                      alert=True)
        return
    try:
        await open_shop_panel(source)
        await _answer(callback)
    except Exception:      # noqa: BLE001 — toast stays truthful
        logger.warning("[shop-panel] legacy window open failed", exc_info=True)
        await _answer(callback, "Открой /shop, чтобы продолжить.", alert=True)


#: Outcome classes for one Telegram retire attempt.
_RETIRE_OK = "ok"            # message deleted / already gone
_RETIRE_KEYBOARD_REMOVED = "keyboard_removed"  # keys gone, text remained
_RETIRE_PERMANENT = "permanent"   # gone, no rights, wrong chat — do not retry
_RETIRE_RETRY = "retry"      # FloodWait/RetryAfter, network, timeout

#: Fallback retry gap for a retryable failure without ``retry_after`` (network
#: drop, server 5xx, transport timeout, unknown).  Basis: the existing 300 s
#: shop maintenance cycle; the whole pass stops, so this is the next attempt
#: time, not a product limit.
SWEEP_RETRY_FALLBACK_SECONDS = 300.0


def _telegram_retry_after(exc) -> float | None:
    value = getattr(exc, "retry_after", None)
    if value is None:
        return None
    try:
        return max(0.0, float(value))
    except (TypeError, ValueError):
        return None


def _classify_retire_error(exc) -> tuple[str, float | None]:
    """Map a Telegram transport error to a retire outcome.

    ``message is not modified`` means the keyboard is already absent, i.e. the
    deactivation succeeded on an earlier (interrupted) attempt.  FloodWait and
    transient transport errors keep the message id for a later cycle.  Client
    errors about a missing/foreign message are permanent: retrying them would
    only create an error storm.
    """
    if "message is not modified" in str(exc).lower():
        return _RETIRE_OK, None
    retry_after = _telegram_retry_after(exc)
    if retry_after is not None:
        return _RETIRE_RETRY, retry_after
    if isinstance(exc, (asyncio.TimeoutError, TimeoutError,
                        TelegramRetryAfter, TelegramNetworkError,
                        TelegramServerError)):
        return _RETIRE_RETRY, None
    if isinstance(exc, (TelegramBadRequest, TelegramForbiddenError,
                        TelegramNotFound, TelegramMigrateToChat,
                        TelegramUnauthorizedError)):
        return _RETIRE_PERMANENT, None
    # Unknown transport failure: keep the id and retry next cycle.  Logged at
    # INFO without a traceback so a mass failure never becomes an ERROR storm.
    return _RETIRE_RETRY, None


async def _disable_keyboard(bot, chat_id: int,
                            message_id: int | None
                            ) -> tuple[str, float | None]:
    """Remove an inline keyboard and classify the outcome."""
    if bot is None or message_id is None or int(message_id) <= 0:
        return _RETIRE_PERMANENT, None
    if _delivery_scope_conflict(chat_id, message_id):
        return _RETIRE_PERMANENT, None
    deactivator = getattr(bot, "edit_message_reply_markup", None)
    if not callable(deactivator):
        return _RETIRE_PERMANENT, None
    try:
        await deactivator(chat_id=int(chat_id), message_id=int(message_id),
                          reply_markup=None)
        return _RETIRE_OK, None
    except Exception as exc:      # noqa: BLE001 — classified, never re-raised
        outcome, retry_after = _classify_retire_error(exc)
        if outcome != _RETIRE_OK:
            logger.info("[shop-panel] window deactivate %s | message=%s | %s",
                        outcome, message_id, type(exc).__name__)
        return outcome, retry_after


async def _delete_message_outcome(bot, chat_id: int,
                                  message_id: int | None
                                  ) -> tuple[str, float | None]:
    """Delete a shop window and classify the outcome."""
    if bot is None or message_id is None or int(message_id) <= 0:
        return _RETIRE_PERMANENT, None
    if _delivery_scope_conflict(chat_id, message_id):
        return _RETIRE_PERMANENT, None
    try:
        await bot.delete_message(chat_id=int(chat_id),
                                 message_id=int(message_id))
        return _RETIRE_OK, None
    except Exception as exc:      # noqa: BLE001 — classified, never re-raised
        outcome, retry_after = _classify_retire_error(exc)
        if outcome == _RETIRE_OK:
            return _RETIRE_OK, None
        logger.info("[shop-panel] window delete %s | message=%s | %s",
                    outcome, message_id, type(exc).__name__)
        return outcome, retry_after


async def _replace_with_neutral(bot, chat_id: int,
                                message_id: int | None) -> bool:
    """Replace an undeletable public bot card with brief neutral text."""
    if bot is None or message_id is None or int(message_id) <= 0:
        return False
    if _delivery_scope_conflict(chat_id, message_id):
        return False
    editor = getattr(bot, "edit_message_text", None)
    if not callable(editor):
        return False
    try:
        await editor(chat_id=int(chat_id), message_id=int(message_id),
                     text="Окно магазина закрыто.", reply_markup=None)
        return True
    except Exception as exc:      # noqa: BLE001 — best effort, never masks
        logger.info("[shop-panel] neutral replacement failed | message=%s | %s",
                    message_id, type(exc).__name__)
        return False


async def _retire_message_outcome(bot, chat_id: int, message_id: int | None, *,
                                  deactivate_first: bool) -> tuple[str, float | None]:
    """Deactivate/delete with an explicit retry verdict.

    ``deactivate_first`` keeps the required "buttons first, then delete" order
    for cancelled/superseded windows.  A keyboard that is already gone
    (``message is not modified``) counts as repeatable, but a permanent delete
    refusal is never reported as successful deletion: keyboard removal and
    neutral text replacement are separate outcomes.
    """
    if message_id is None or int(message_id) <= 0:
        return _RETIRE_PERMANENT, None
    if _delivery_scope_conflict(chat_id, message_id):
        return _RETIRE_PERMANENT, None
    keyboard_gone = False
    if deactivate_first and bot is not None:
        outcome, retry_after = await _disable_keyboard(
            bot, chat_id, message_id)
        if outcome == _RETIRE_RETRY:
            return outcome, retry_after
        keyboard_gone = outcome == _RETIRE_OK
    outcome, retry_after = await _delete_message_outcome(
        bot, chat_id, message_id)
    if outcome in (_RETIRE_OK, _RETIRE_RETRY):
        return outcome, retry_after
    if deactivate_first:
        if not keyboard_gone and bot is not None:
            kb_outcome, kb_retry = await _disable_keyboard(
                bot, chat_id, message_id)
            if kb_outcome == _RETIRE_RETRY:
                return _RETIRE_RETRY, kb_retry
            keyboard_gone = kb_outcome == _RETIRE_OK
        if keyboard_gone:
            await _replace_with_neutral(bot, chat_id, message_id)
            return _RETIRE_KEYBOARD_REMOVED, None
        return _RETIRE_PERMANENT, None
    # Legacy path: no explicit deactivate-first, so try the keyboard now.
    outcome, retry_after = await _disable_keyboard(bot, chat_id, message_id)
    if outcome == _RETIRE_OK:
        await _replace_with_neutral(bot, chat_id, message_id)
        return _RETIRE_KEYBOARD_REMOVED, None
    if outcome == _RETIRE_RETRY:
        return _RETIRE_RETRY, retry_after
    return _RETIRE_PERMANENT, None


async def _deactivate_message(bot, chat_id: int,
                              message_id: int | None) -> bool:
    """Remove a message's inline keyboard without deleting the message."""
    outcome, _retry_after = await _disable_keyboard(bot, chat_id, message_id)
    return outcome == _RETIRE_OK


async def _retire_message(bot, chat_id: int, message_id: int | None, *,
                          message=None,
                          deactivate_first: bool = False) -> bool:
    """Delete a temporary shop window; if impossible, remove its keyboard.

    Only shop-owned interface messages reach this helper.  ``deactivate_first``
    is used by the legacy-window sweep: the inline keyboard must disappear even
    when Telegram later refuses the delete (too old / no rights).  Returns True
    when the message was deleted or its interactive keyboard was successfully
    removed; False only means Telegram rejected both actions.
    """
    if message_id is None or int(message_id) <= 0:
        return False
    if _delivery_scope_conflict(chat_id, message_id):
        logger.info("[shop-panel] retire skipped: delivery scope conflict | "
                    "chat=%s | message=%s", chat_id, message_id)
        return False
    deactivated = False
    if deactivate_first and bot is not None:
        deactivated = await _deactivate_message(bot, chat_id, message_id)
    if message is not None:
        try:
            await message.delete()
            return True
        except Exception:      # noqa: BLE001 — fall through to bot delete
            pass
    if bot is None:
        return deactivated
    try:
        await bot.delete_message(chat_id=int(chat_id),
                                 message_id=int(message_id))
        return True
    except Exception:      # noqa: BLE001 - may be too old or already gone
        logger.info("[shop-panel] window delete failed | message=%s",
                    message_id, exc_info=True)
    return deactivated or await _deactivate_message(bot, chat_id, message_id)


def _registry_message_id(delivery) -> int:
    """Registry holds only a real ordinary message id, never an ephemeral id."""
    if delivery is None:
        return 0
    if delivery.transport == "private":
        return int(delivery.telegram_message_id or 0)
    return 0


def _session_safe_target_label(session) -> str:
    reply = getattr(session, "reply_target", None)
    if not isinstance(reply, Mapping):
        return ""
    username = str(reply.get("username") or "").strip().lstrip("@")
    if username:
        return "@" + username[:32]
    name = " ".join(str(reply.get("name") or "").split())
    return name[:80]


def _observer_allowed_summary(session, *, intent=None,
                              status: str = "", stage: str = "") -> str:
    """Build observer copy from allowed structured fields only.

    Allowed: initiator (prepended by sync), service, stage, a definite chosen
    target, chosen action and duration, and next expected step.  Never raw
    task/proposal text, closed admin aliases, attachments, payment data,
    launch links or buttons.
    """
    from services import shop_moderation_intent as moderation
    product_key = getattr(session, "product_key", None)
    lines = [f"Услуга: {panel.product_label(product_key)}."]
    intent = intent if isinstance(intent, Mapping) else {}
    target = ""
    if intent.get("target_user_id") is not None:
        username = str(intent.get("target_username") or "").strip().lstrip("@")
        label = " ".join(str(intent.get("target_label") or "").split())
        target = ("@" + username) if username else label[:80]
    if product_key is ProductKey.MODERATION and target:
        lines.append(f"Цель: {target}.")
    if product_key is ProductKey.MODERATION and intent:
        cap = moderation.canonical_checkout_action(str(
            intent.get("capability") or intent.get("action") or ""))
        meta = moderation.MODERATION_CAPABILITIES.get(cap)
        if meta is not None:
            bits = [str(meta.title or "").strip() or cap]
            if target:
                bits.append(f"для {target}")
            if meta.needs_duration:
                if bool(intent.get("indefinite")):
                    bits.append("бессрочно")
                elif intent.get("duration_seconds") is not None:
                    seconds = moderation._int_or_none(
                        intent.get("duration_seconds"))
                    if seconds:
                        bits.append(f"на {moderation.natural_duration(seconds)}")
            lines.append(" ".join(bits) + ".")
    stage_key = str(status or stage or getattr(session, "stage", "") or "")
    stage_map = {
        "preview": "Условия выбраны. Ожидается подтверждение.",
        "intake_preview": "Условия выбраны. Ожидается подтверждение.",
        "clarification": "Ожидается уточнение условий.",
        "awaiting_description": "Ожидается уточнение условий.",
        "awaiting_clarification": "Ожидается ответ на уточняющий вопрос.",
        "awaiting_duration": "Ожидается выбор срока.",
        "awaiting_image": "Ожидается изображение.",
        "awaiting_edit_target": "Изменяется участник.",
        "awaiting_edit_duration": "Изменяется срок.",
        "awaiting_edit_action": "Изменяется действие.",
        "awaiting_edit_proposal": "Изменяется описание.",
        "awaiting_content_confirm": "Ожидается подтверждение описания.",
        "intake_fields": "Выбирается поле для изменения.",
        "unavailable": "Оформление временно недоступно.",
        "no_action": "Действие не требуется.",
        "purchased": "Оформление завершено.",
        "done": "Оформление завершено.",
        "cancelled": "Оформление отменено.",
        "expired": "Оформление истекло.",
    }
    lines.append(stage_map.get(stage_key, "Оформление обновлено."))
    return "\n".join(lines)


def _session_observer_text(session, *, override: str | None = None) -> str:
    """Read-only observer copy with only allowed structured facts."""
    if override and override in (
            "Оформление завершено.", "Оформление отменено.",
            "Оформление истекло."):
        # Terminal observer copies are revoked by the caller; no raw override
        # is ever used as content.
        return _observer_allowed_summary(
            session, stage=str(getattr(session, "stage", "") or ""))
    if override and str(override).startswith("Открыт раздел"):
        return str(override)
    stored = str(getattr(session, "observer_text", "") or "").strip()
    if stored:
        return stored
    return _observer_allowed_summary(session)


def _intake_observer_text(session, outcome) -> str:
    status = str(getattr(outcome, "status", "") or "")
    preview = (outcome.preview if isinstance(
        getattr(outcome, "preview", None), Mapping) else {})
    intent = preview.get("intent") if isinstance(
        preview.get("intent"), Mapping) else None
    if session.product_key is ProductKey.MODERATION and not intent:
        # Confirmed address only when the card actually established it.
        reply = getattr(session, "reply_target", None)
        if isinstance(reply, Mapping) and reply.get("user_id") is not None \
                and not any(str(item).startswith("target")
                            for item in (getattr(outcome, "missing", ()) or ())):
            intent = {
                "target_user_id": reply.get("user_id"),
                "target_username": reply.get("username"),
                "target_label": reply.get("name"),
            }
    return _observer_allowed_summary(
        session, intent=intent, status=status)


async def _sync_main_observers(event, bot, *, chat_id: int, user_id: int,
                               thread_id: int | None, view: panel.PanelView,
                               delivery=None, deadline: datetime | None = None,
                               observer_override: str | None = None) -> None:
    if chat_id >= 0 or bot is None:
        return
    initiator = _display_name_of(event)
    if not initiator:
        initiator = f"Участник {user_id}"
    await window_delivery.sync_observers(
        _sessions, bot, logical_window=_main_logical(chat_id, user_id, thread_id),
        generation=int(getattr(delivery, "generation", 1) or 1),
        state_version=int(getattr(delivery, "state_version", 1) or 1),
        source_chat_id=int(chat_id), source_thread_id=thread_id,
        owner_user_id=int(user_id), owner_view=view,
        initiator_name=initiator,
        observer_override=(observer_override
                           or "Открыт раздел магазина."),
        deadline=deadline, event=event, allow_new=True)


async def _deliver_main_view(source, bot, chat_id: int, user_id: int,
                             view: panel.PanelView, *,
                             event=None, deadline: datetime | None = None,
                             observer_override: str | None = None,
                             allow_new_observers: bool = True
                             ) -> tuple[int | None, object | None, object | None]:
    """Create/edit the buyer's personal main window in the current context.

    Transport/channel is resolved from the source event before any window
    lookup: a group request never edits a previously opened private window.
    """
    thread_id = _thread_id_of(source)
    logical = _main_logical(chat_id, user_id, thread_id)
    deadline = deadline or (_store_now() + resolve_panel_window_ttl(chat_id))
    event = event if event is not None else _source_event(source)
    force_private = bool(_force_private_event(event))
    outcome = await window_delivery.deliver_owner(
        _sessions, bot, logical_window=logical,
        generation=1, state_version=1, source_chat_id=int(chat_id),
        source_thread_id=thread_id, owner_user_id=int(user_id),
        text=view.text, reply_markup=_keyboard(view), parse_mode="HTML",
        event=event, deadline=deadline, purpose="owner_interactive",
        force_private=force_private, create_link_on_failure=True)
    if not outcome.ok or outcome.delivery is None:
        logger.info("[shop-panel] main window delivery failed | reason=%s",
                    outcome.reason)
        return None, None, None
    delivery = outcome.delivery
    new_id = _registry_message_id(delivery)
    registry_chat, registry_thread = _delivery_registry_scope(
        delivery, chat_id, thread_id)
    if new_id:
        _note_chat_message(registry_chat, registry_thread, new_id)
    previous = None
    if new_id:
        existing = await asyncio.to_thread(
            _raw_main_window, registry_chat, user_id, registry_thread)
        if existing is not None:
            try:
                old_mid = int(getattr(existing, "message_id", 0) or 0)
            except (TypeError, ValueError):
                old_mid = 0
            if old_mid > 0 and _delivery_scope_conflict(
                    registry_chat, old_mid):
                # A stale pointer to a message created in another chat is
                # dropped internally (no Telegram action on that message).
                await asyncio.to_thread(
                    _forget_main_window, registry_chat, user_id,
                    registry_thread)
        previous = await asyncio.to_thread(
            _register_main_window, registry_chat, user_id, new_id,
            registry_thread)
        await asyncio.to_thread(
            _touch_main_window, registry_chat, user_id, new_id,
            registry_thread)
    else:
        # Ephemeral/ordinary-zero delivery: never register id 0.  Close a
        # genuine same-scope legacy row once; leave a conflicting pointer
        # (private DM id under a group key) completely inert.
        existing = await asyncio.to_thread(
            _raw_main_window, registry_chat, user_id, registry_thread)
        if existing is not None:
            try:
                old_mid = int(getattr(existing, "message_id", 0) or 0)
            except (TypeError, ValueError):
                old_mid = 0
            if old_mid <= 0:
                await asyncio.to_thread(
                    _forget_main_window, registry_chat, user_id,
                    registry_thread)
            elif not _delivery_scope_conflict(registry_chat, old_mid):
                previous = await asyncio.to_thread(
                    _forget_main_window, registry_chat, user_id,
                    registry_thread)
    await _sync_main_observers(
        event, bot, chat_id=chat_id, user_id=user_id, thread_id=thread_id,
        view=view, delivery=delivery, deadline=deadline,
        observer_override=observer_override)
    _schedule_window_wake(deadline)
    return new_id, previous, delivery


async def _send_main_panel(source, bot, chat_id: int, user_id: int,
                           view: panel.PanelView, *,
                           observer_override: str | None = None
                           ) -> tuple[int | None, int | None]:
    """Send and register the personal main window; retire a displaced one."""
    thread_id = _thread_id_of(source)
    async with _OWNER_GATE.hold(chat_id, user_id, thread_id):
        message_id, previous, _delivery = await _deliver_main_view(
            source, bot, chat_id, user_id, view,
            observer_override=observer_override)
        if message_id is None:
            return None, None
        previous_id = (getattr(previous, "message_id", None)
                       if previous is not None else None)
        if (previous_id is not None and int(previous_id) > 0
                and int(previous_id) != int(message_id)):
            previous_chat, _ = _delivery_registry_scope(
                _delivery, chat_id, thread_id)
            await _retire_old_message(bot, previous_chat, previous_id)
        return message_id, previous_id


async def _render_main_window(source, bot, chat_id: int, user_id: int,
                              message_id: int | None,
                              view: panel.PanelView, *,
                              retire_on_failure: bool = True,
                              observer_override: str | None = None
                              ) -> int | None:
    """Edit the personal window in place; replace only its own binding."""
    thread_id = _thread_id_of(source)
    async with _OWNER_GATE.hold(chat_id, user_id, thread_id):
        new_id, previous, delivery = await _deliver_main_view(
            source, bot, chat_id, user_id, view,
            observer_override=observer_override)
        if new_id is None and delivery is None:
            return None
        # A legacy public old window registered before the private delivery
        # migration is closed after the new private window is delivered; it
        # never receives personal content again.
        previous_id = (getattr(previous, "message_id", None)
                       if previous is not None else None)
        if (retire_on_failure and previous_id is not None
                and int(previous_id) > 0
                and int(previous_id) != int(new_id or 0)):
            previous_chat, _ = _delivery_registry_scope(
                delivery, chat_id, thread_id)
            await _retire_old_message(bot, previous_chat, previous_id)
        return new_id if new_id is not None else 0


async def _show_main_panel(callback, chat_id: int, user_id: int,
                           view: panel.PanelView, *,
                           observer_override: str | None = None) -> bool:
    """Render a personal main-panel callback target in the buyer window."""
    message = getattr(callback, "message", None)
    if message is None:
        return False
    thread_id = _thread_id_of(callback)
    message_id = getattr(message, "message_id", None)
    async with _OWNER_GATE.hold(chat_id, user_id, thread_id):
        _new_id, previous, delivery = await _deliver_main_view(
            callback, _bot_of(callback), chat_id, user_id, view,
            event=callback, observer_override=observer_override)
        if delivery is None:
            return False
        previous_id = (getattr(previous, "message_id", None)
                       if previous is not None else None)
        if (previous_id is not None and int(previous_id) > 0
                and int(previous_id) != int(_registry_message_id(delivery))):
            previous_chat, _ = _delivery_registry_scope(
                delivery, chat_id, thread_id)
            await _retire_old_message(
                _bot_of(callback), previous_chat, previous_id)
        new_id = _registry_message_id(delivery)
        await _release_checkout_surface(chat_id, user_id, new_id, message_id)
        return True


async def _release_checkout_surface(chat_id: int, user_id: int,
                                    new_id: int | None,
                                    old_id: int | None) -> None:
    """Detach a checkout pointer once its message became the main surface."""
    session = await _sessions_call("get", chat_id, user_id)
    if session is None or session.session_message_id is None:
        return
    sid = session.session_message_id
    if sid is not None and int(sid) > 0 and (
            (new_id is not None and int(new_id) > 0
             and int(sid) == int(new_id))
            or (old_id is not None and int(old_id) > 0
                and int(sid) == int(old_id))):
        await _detach_session_window_async(session, sid)


async def _edit_message(message, view: panel.PanelView, *,
                        allow_resend: bool = True) -> int | None:
    """Edit a bound personal window; never append personal text to old group UI."""
    if message is None:
        return None
    delivery = getattr(message, "_shop_delivery", None)
    if delivery is None:
        try:
            delivery = await window_delivery.lookup_event_delivery(
                _sessions, message)
        except Exception:      # noqa: BLE001
            delivery = None
    if delivery is not None:
        if delivery.recipient_role != "buyer":
            return None
        bot = _bot_of(message) or None
        if bot is None:
            try:
                bot = _bot_of(message.reply_to_message)
            except Exception:      # noqa: BLE001
                bot = None
        if bot is None:
            return None
        outcome = await window_delivery.edit_delivery(
            _sessions, bot, delivery, text=view.text,
            reply_markup=_keyboard(view), parse_mode="HTML",
            state_version=int(getattr(delivery, "state_version", 1) or 1) + 1)
        if not outcome.ok:
            return None
        observer_text = "Оформление обновлено."
        logical = str(delivery.logical_window or "")
        if logical.startswith("panel:"):
            try:
                bound = _lookup_any(logical.split(":", 1)[1])
            except Exception:      # noqa: BLE001
                bound = None
            if bound is not None:
                observer_text = _session_observer_text(bound)
        await window_delivery.sync_observers(
            _sessions, bot, logical_window=delivery.logical_window,
            generation=int(delivery.generation or 1),
            state_version=int((outcome.delivery or delivery).state_version or 1),
            source_chat_id=int(delivery.source_chat_id),
            source_thread_id=delivery.source_thread_id,
            owner_user_id=int(delivery.owner_user_id),
            owner_view=view,
            initiator_name="Участник",
            heading="", observer_override=observer_text,
            event=None, allow_new=False)
        _schedule_window_wake((outcome.delivery or delivery).expires_at)
        return (_registry_message_id(outcome.delivery or delivery) or True)
    # Legacy unbound message: never edit a public group card with personal UI.
    chat = getattr(message, "chat", None)
    chat_id = int(getattr(chat, "id", 0) or 0)
    if chat_id < 0:
        return None
    message_id = getattr(message, "message_id", None)
    if message_id is not None and _delivery_scope_conflict(chat_id,
                                                           message_id):
        return None
    try:
        await message.edit_text(view.text, parse_mode="HTML",
                                reply_markup=_keyboard(view))
        return message_id
    except Exception as exc:      # noqa: BLE001
        if "message is not modified" in str(exc).lower():
            return message_id
        logger.warning("[shop-panel] panel edit failed", exc_info=True)
    if not allow_resend:
        return None
    try:
        sent = await (_bot_of(message) or getattr(message, "bot", None)).send_message(
            chat_id=chat_id, text=view.text, parse_mode="HTML",
            reply_markup=_keyboard(view))
        return getattr(sent, "message_id", None)
    except Exception:      # noqa: BLE001
        return None


def _mention(user) -> str:
    username = getattr(user, "username", None)
    return f"@{username}, " if isinstance(username, str) and username else ""


def _bot_of(target):
    if target is None:
        return None
    if callable(getattr(target, "send_message", None)) or callable(
            getattr(target, "edit_message_text", None)):
        return target
    bot = getattr(target, "bot", None)
    if bot is None:
        message = getattr(target, "message", None)
        bot = getattr(message, "bot", None)
    return bot


async def _react_to_purchase(bot, order) -> None:
    """Optional in-character line after a confirmed purchase.

    Only a real payment fact or a free authorization qualifies; an invoice
    awaiting payment stays a checkout and is not announced as a purchase.  The
    deterministic panel text above is already shown and is never replaced.
    """
    if order is None or _natural_llm is None \
            or not outcome_reaction.purchase_reaction_allowed(order) \
            or not outcome_reaction.purchase_confirmed(order):
        return
    try:
        await outcome_reaction.react_to_outcome(
            bot, order, outcome_reaction.OUTCOME_PURCHASED,
            llm=_natural_llm)
    except Exception:      # noqa: BLE001 — reaction is optional
        logger.info("[shop-panel] outcome reaction skipped", exc_info=True)


async def _character_name(target) -> str | None:
    """Имя характера из существующего источника — профиля бота.

    Панель не хранит собственный бренд и не хардкодит имя персонажа:
    используется публичное имя Telegram-профиля (``Bot.me().first_name``,
    «Базовичок»). При недоступности источника заголовок остаётся нейтральным
    «Магазин», а не техническим «Adminbot».
    """
    bot = _bot_of(target)
    if bot is None:
        return None
    me = getattr(bot, "_me", None)
    if me is None:
        getter = getattr(bot, "me", None)
        if callable(getter):
            try:
                me = getter()
                if hasattr(me, "__await__"):
                    me = await me
            except Exception:      # noqa: BLE001 — имя не критично
                logger.info("[shop-panel] character name unavailable")
                return None
        else:
            me = getter
    for attr in ("first_name", "full_name"):
        value = getattr(me, attr, None)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


async def _sync_session_observers(target, session, view: panel.PanelView,
                                   *, deadline: datetime | None = None,
                                   event=None,
                                   observer_override: str | None = None
                                   ) -> None:
    if int(getattr(session, "chat_id", 0) or 0) >= 0:
        return
    bot = _bot_of(target)
    if bot is None:
        return
    if str(getattr(session, "stage", "") or "") in (
            "done", "cancelled", "expired"):
        await window_delivery.revoke_observers(
            _sessions, bot, _session_logical(session), delete_now=True)
        return
    initiator = _display_name_of(event or target)
    if not initiator:
        initiator = f"Участник {session.user_id}"
    safe_text = _session_observer_text(
        session, override=observer_override)
    await window_delivery.sync_observers(
        _sessions, bot, logical_window=_session_logical(session),
        generation=1, state_version=int(getattr(session, "revision", 1) or 1),
        source_chat_id=int(session.chat_id),
        source_thread_id=getattr(session, "thread_id", None),
        owner_user_id=int(session.user_id), owner_view=view,
        initiator_name=initiator, observer_override=safe_text,
        deadline=deadline or _session_deadline(session),
        event=event if _source_event(event or target) is not None
        else _source_event(target), allow_new=True)


def _session_delivery_marker(delivery) -> int:
    """Non-null legacy presence marker; ephemeral id is not stored here."""
    if delivery is None:
        return 0
    if delivery.transport == "private":
        return int(delivery.telegram_message_id or 0)
    return 0


def _owner_delivery_for(logical_window: str):
    rows = _sessions.active_deliveries(
        logical_window, purpose="owner_interactive", recipient_role="buyer")
    for row in reversed(rows):
        if row.transport in ("ephemeral", "private"):
            return row
    return None


def _draft_has_visible_window(session) -> bool:
    """True while this draft owns a live personal window.

    A private/ephemeral delivery is the transport authority; the legacy
    public ``session_message_id`` is only a fallback for pre-delivery drafts.
    The ephemeral marker is ``0`` (never a real Telegram id), so checking the
    marker alone would hide the resume path after idle cleanup.
    """
    if session is None or getattr(session, "window_lost", False):
        return False
    if _owner_delivery_for(_session_logical(session)) is not None:
        return True
    legacy = getattr(session, "session_message_id", None)
    try:
        return legacy is not None and int(legacy) > 0
    except (TypeError, ValueError):
        return False


async def _send_session_message(callback, session: panel.PanelSession,
                                view: panel.PanelView, *,
                                mention: bool) -> SendOutcome:
    thread_id = (session.thread_id if session.thread_id is not None
                 else _thread_id_of(callback))
    async with _OWNER_GATE.hold(session.chat_id, session.user_id, thread_id):
        return await _send_session_message_locked(
            callback, session, view, mention=mention)


async def _send_session_message_locked(callback, session: panel.PanelSession,
                                       view: panel.PanelView, *,
                                       mention: bool) -> SendOutcome:
    bot = _bot_of(callback)
    if bot is None:
        return SendOutcome(False, "transport_error")
    fresh = await _sessions_call("by_token_any", session.token)
    if fresh is None:
        return SendOutcome(False, "superseded")
    if fresh.superseded and fresh.stage not in _TERMINAL_DRAFT_STAGES:
        logger.info("[shop-panel] stale session send ignored | token=%s",
                    session.token)
        return SendOutcome(False, "superseded")
    active = await _sessions_call("get", session.chat_id, session.user_id)
    if active is not None and active.token != session.token:
        logger.info("[shop-panel] superseded session send ignored | token=%s",
                    session.token)
        return SendOutcome(False, "superseded")
    session.revision = int(fresh.revision or 0)
    session.superseded = bool(fresh.superseded)
    text = (_mention(getattr(callback, "from_user", None)) + view.text
            if mention else view.text)
    thread_id = (session.thread_id if session.thread_id is not None
                 else _thread_id_of(callback))
    deadline = _session_deadline(session)
    event = _source_event(callback)
    logical = _session_logical(session)
    force_private = bool(_force_private_event(event))
    outcome = await window_delivery.deliver_owner(
        _sessions, bot, logical_window=logical, generation=1,
        state_version=int(session.revision or 1),
        source_chat_id=int(session.chat_id), source_thread_id=thread_id,
        owner_user_id=int(session.user_id), text=text,
        reply_markup=_keyboard(view), parse_mode="HTML", event=event,
        deadline=deadline, purpose="owner_interactive",
        force_private=force_private, create_link_on_failure=True,
        session_token=session.token)
    if not outcome.ok:
        logger.info("[shop-panel] checkout message failed | reason=%s",
                    outcome.reason)
        return SendOutcome(False, "transport_error")
    delivery = outcome.delivery
    sent_id = _session_delivery_marker(delivery)
    _note_chat_message(session.chat_id, thread_id, sent_id or None)
    session.session_message_id = sent_id
    session.window_lost = False
    session.sweep_not_before = None
    session.sweep_lease_until = None
    if await _sessions.run_async("save", session) is None:
        current = await _sessions_call("by_token_any", session.token)
        active_after = await _sessions_call(
            "get", session.chat_id, session.user_id)
        superseded = bool(
            session.superseded
            or (current is not None and current.superseded)
            or (active_after is not None
                and active_after.token != session.token))
        if delivery is not None:
            await window_delivery.retire_delivery(
                _sessions, bot, delivery, delete_now=True)
        session.session_message_id = None
        reason = "superseded" if superseded else "revision_conflict"
        logger.info("[shop-panel] late session send retired | token=%s | "
                    "reason=%s", session.token, reason)
        return SendOutcome(False, reason)
    await _sync_session_observers(
        callback, session, view, deadline=deadline, event=event,
        observer_override=("Оформление завершено."
                           if session.stage in _TERMINAL_DRAFT_STAGES
                           else None))
    _schedule_window_wake(deadline)
    return SendOutcome(True, "sent")


async def _notify_resume(target) -> None:
    """Tell a callback user how to continue when the window could not move."""
    if target is None:
        return
    if getattr(target, "data", None) is None:
        return
    if not callable(getattr(target, "answer", None)):
        return
    await _answer(target, "Не удалось обновить окно оформления. "
                          "Открой /shop, чтобы продолжить.", alert=True)


async def _preserve_old_surface_after_failed_replacement(bot, delivery
                                                          ) -> None:
    """Keep the old surface readable but buttonless when replacement failed."""
    if delivery is None:
        return
    disabled = await window_delivery.disable_delivery_keyboard(
        _sessions, bot, delivery)
    if not disabled:
        try:
            await asyncio.to_thread(
                _sessions.update_delivery, delivery.id,
                cleanup_state="unavailable", sweep_not_before=None,
                sweep_lease_until=None)
        except Exception:      # noqa: BLE001
            pass


async def _edit_session_message(target, session: panel.PanelSession,
                                view: panel.PanelView) -> bool:
    bot = _bot_of(target)
    if bot is None:
        return False
    thread_id = (session.thread_id if session.thread_id is not None
                 else _thread_id_of(target))
    async with _OWNER_GATE.hold(session.chat_id, session.user_id, thread_id):
        fresh = await _sessions_call("by_token_any", session.token)
        if fresh is None:
            return False
        active = await _sessions_call("get", session.chat_id, session.user_id)
        if active is not None and active.token != session.token:
            logger.info("[shop-panel] superseded session render ignored | "
                        "token=%s", session.token)
            return False
        if fresh.superseded and fresh.stage not in _TERMINAL_DRAFT_STAGES:
            logger.info("[shop-panel] stale session render ignored | token=%s",
                        session.token)
            return False
        if fresh.session_message_id is not None:
            session.session_message_id = fresh.session_message_id
        if fresh.stage in _TERMINAL_DRAFT_STAGES:
            session.stage = fresh.stage
        logical = _session_logical(session)
        other_private_marker = any(
            str(row.transport) == "private"
            for row in _sessions.active_deliveries(logical))
        event = _source_event(target)
        transport = window_delivery.desired_owner_transport(
            source_chat_id=int(session.chat_id),
            owner_user_id=int(session.user_id), event=event,
            force_private=_force_private_event(event))
        delivery = window_delivery.matching_owner_delivery(
            _sessions, logical_window=logical,
            purpose="owner_interactive",
            owner_user_id=int(session.user_id),
            source_chat_id=int(session.chat_id),
            source_thread_id=thread_id, transport=transport)
        had_delivery = delivery is not None
        terminal = (fresh.stage in _TERMINAL_DRAFT_STAGES
                    or session.stage in _TERMINAL_DRAFT_STAGES)
        deadline = _session_deadline(session)
        if delivery is not None:
            outcome = await window_delivery.edit_delivery(
                _sessions, bot, delivery, text=view.text,
                reply_markup=_keyboard(view), parse_mode="HTML",
                state_version=int(fresh.revision or 1), deadline=deadline)
            if outcome.ok:
                current = await _sessions_call("by_token_any", session.token)
                active_after = await _sessions_call(
                    "get", session.chat_id, session.user_id)
                stage_after = (current.stage if current is not None
                               else session.stage)
                if stage_after not in _TERMINAL_DRAFT_STAGES and (
                        (current is not None and current.superseded)
                        or (active_after is not None
                            and active_after.token != session.token)):
                    await _revoke_session_deliveries(bot, session)
                    return False
                if stage_after == "done":
                    # Paid/result confirmations are durable evidence; keep
                    # text and let the done-window pass only strip keyboard.
                    try:
                        await asyncio.to_thread(
                            _sessions.update_delivery, delivery.id,
                            expires_at=None, delete_due_at=None)
                    except Exception:      # noqa: BLE001
                        pass
                await _sync_session_observers(
                    target, session, view,
                    deadline=(None if stage_after == "done" else deadline),
                    event=event,
                    observer_override=("Оформление завершено."
                                       if stage_after in _TERMINAL_DRAFT_STAGES
                                       else None))
                _schedule_window_wake(deadline)
                return True
            if session.superseded:
                return False
            if terminal:
                await window_delivery.disable_delivery_keyboard(
                    _sessions, bot, delivery)
                await _notify_resume(target)
                return False
            # Non-terminal: prepare a replacement binding without deleting the
            # current surface until the replacement is actually delivered.  The
            # old row is hidden from active delivery selection while the new
            # message is sent; on success it is retired, on failure its
            # keyboard is disabled and the draft stays resumable via /shop.
            await window_delivery.retire_delivery(
                _sessions, bot, delivery, delete_now=False)
        else:
            # A legacy public group window is closed by its registered id and
            # never receives personal content again.  A marker belonging to
            # another active private delivery is only detached, never deleted
            # as if it were a public group message.
            old_legacy = session.session_message_id
            if old_legacy is not None and int(old_legacy) > 0:
                if int(session.chat_id) < 0 and not other_private_marker:
                    await _retire_old_message(bot, session.chat_id,
                                              old_legacy)
                if not (terminal and other_private_marker):
                    session.session_message_id = None
        source = target if _source_event(target) is not None else \
            _SimpleSource(bot, session.chat_id, thread_id)
        outcome = await _send_session_message(source, session, view,
                                              mention=False)
        if outcome.ok:
            if had_delivery:
                await window_delivery.delete_delivery_row(
                    _sessions, bot, delivery, deactivate_first=True)
            if session.stage == "done":
                for row in _sessions.active_deliveries(_session_logical(session)):
                    try:
                        await asyncio.to_thread(
                            _sessions.update_delivery, row.id,
                            expires_at=None, delete_due_at=None)
                    except Exception:      # noqa: BLE001
                        pass
            _schedule_window_wake(deadline)
            return True
        if outcome.reason == "superseded":
            if had_delivery:
                await _preserve_old_surface_after_failed_replacement(
                    bot, delivery)
            if (not had_delivery
                    and not other_private_marker
                    and int(session.session_message_id or 0) > 0):
                await _deactivate_message(
                    bot, session.chat_id, session.session_message_id)
            return False
        if had_delivery:
            await _preserve_old_surface_after_failed_replacement(
                bot, delivery)
        if (not had_delivery and not other_private_marker
                and int(session.session_message_id or 0) > 0):
            await _deactivate_message(
                bot, session.chat_id, session.session_message_id)
        if terminal and other_private_marker:
            await _notify_resume(target)
            return False
        await _detach_session_window_async(
            session, session.session_message_id)
        session.session_message_id = None
        session.window_lost = True
        await _notify_resume(target)
        return False


class _SimpleSource:
    """Минимальный источник bot/from_user для переиспользования отправки."""

    def __init__(self, bot, chat_id: int, thread_id: int | None = None):
        self.bot = bot
        self.from_user = None
        self.message = None
        self.chat_id = chat_id
        self.message_thread_id = thread_id
        self._thread_scope_normalized = True


async def _ensure_task_plan(service, session: panel.PanelSession):
    """Best-effort plan for the preview, cached for the exact shown terms.

    The preview must show the real periodic/term shape of a task, so the plan
    is compiled through the same planner seat the paid effect and confirmation
    use.  A clarification/failure is remembered for this exact text/term (and
    retried only on an explicit confirmation, where the existing asking/refusal
    path applies); it is never turned into a guessed term.
    """
    if session.product_key is not ProductKey.TASK:
        return None
    if not str(session.description or "").strip():
        return None
    planner = getattr(service, "task_planner_available", None)
    if not callable(planner) or not planner():
        return None
    cached = panel.session_task_plan(session)
    if cached is not None:
        if panel.task_plan_is_current(cached):
            return cached
        panel.clear_session_task_plan(session)
        await _sessions.run_async("save", session)
    if panel.session_task_plan_error(session) is not None:
        return None
    try:
        plan = await service.compile_task_plan(
            chat_id=session.chat_id, text=session.description,
            duration_seconds=session.duration_seconds,
            buyer_user_id=session.user_id,
            media_refs=getattr(session, "media_refs", None),
            selected_addressee_user_id=getattr(
                session, "task_addressee_user_id", None),
            selected_author_user_id=getattr(
                session, "task_author_user_id", None),
            reply_target=getattr(session, "reply_target", None),
            thread_id=getattr(session, "thread_id", None))
    except PlanClarificationRequired as exc:
        panel.set_session_task_plan_error(
            session, kind="clarification", parameter=exc.parameter,
            question=exc.question, options=getattr(exc, "options", ()) or ())
        await _sessions.run_async("save", session)
        return None
    except Exception as exc:      # noqa: BLE001 — honest fallback, no guess
        logger.info("[shop-panel] preview task plan unavailable | %s",
                    type(exc).__name__)
        panel.set_session_task_plan_error(
            session, kind="unavailable", reason=type(exc).__name__)
        await _sessions.run_async("save", session)
        return None
    if isinstance(plan, Mapping) and plan:
        panel.set_session_task_plan(session, plan)
        await _sessions.run_async("save", session)
        return dict(plan)
    panel.set_session_task_plan_error(
        session, kind="unavailable", reason="task_plan_unavailable")
    await _sessions.run_async("save", session)
    return None


async def _render_session_preview_outcome(
        target, session: panel.PanelSession, *,
        mention: bool) -> SendOutcome:
    service = get_shop_panel_service()
    fresh = await _sessions_call("by_token_any", session.token)
    active = await _sessions_call("get", session.chat_id, session.user_id)
    if fresh is None or fresh.superseded \
            or (active is not None and active.token != session.token):
        logger.info("[shop-panel] stale preview ignored | token=%s",
                    session.token)
        return SendOutcome(False, "superseded")
    if service is None:
        ok = await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session, "магазин недоступен"))
        return _delivery_outcome(session, ok)
    task_plan = await _ensure_task_plan(service, session)
    try:
        view, offer, error = await panel.preview_for_session(
            service, session, task_plan=task_plan)
    except PaymentConfigError:
        ok = await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session,
                                           "платёжная система не настроена"))
        return _delivery_outcome(session, ok)
    except Exception:      # noqa: BLE001
        logger.warning("[shop-panel] preview failed", exc_info=True)
        ok = await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session,
                                           "не удалось проверить условия"))
        return _delivery_outcome(session, ok)
    if error is not None or view is None:
        ok = await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session, error or "товар недоступен"))
        return _delivery_outcome(session, ok)
    if offer is not None:
        panel.apply_offer_selection(session, offer)
    session.preview_text = view.text
    session.window_lost = False
    if await _sessions.run_async("save", session) is None:
        logger.info("[shop-panel] stale preview save ignored | token=%s",
                    session.token)
        return _delivery_outcome(session, False)
    ok = await _edit_session_message(target, session, view)
    return _delivery_outcome(session, ok)


async def _render_session_preview(target, session: panel.PanelSession, *,
                                  mention: bool) -> bool:
    return bool(await _render_session_preview_outcome(
        target, session, mention=mention))


async def _send_private(callback, view: panel.PanelView):
    """Отправить приватную персональную поверхность (история/платежи) в ЛС.

    Used for explicitly private personal sections such as «Мои покупки» and
    «Мои активные услуги»; the group menu itself and public actions stay in
    the source group/topic.
    """
    bot = _bot_of(callback)
    user = getattr(callback, "from_user", None)
    if bot is None or user is None:
        return None
    deadline = _store_now() + resolve_panel_window_ttl(int(user.id))
    outcome = await window_delivery.deliver_owner(
        _sessions, bot, logical_window=f"private:{int(user.id)}",
        generation=1, state_version=1, source_chat_id=int(user.id),
        source_thread_id=None, owner_user_id=int(user.id), text=view.text,
        reply_markup=_keyboard(view), parse_mode="HTML", event=callback,
        deadline=deadline, purpose="owner_interactive", force_private=True,
        create_link_on_failure=False)
    if not outcome.ok or outcome.delivery is None:
        logger.info("[shop-panel] private surface unavailable")
        return None
    return SimpleNamespace(
        message_id=int(outcome.delivery.telegram_message_id or 0),
        ephemeral_message_id=0)


async def send_personal_message(target, text: str, *,
                                 reply_markup=None,
                                 logical_suffix: str = "",
                                 observer_text: str | None = None):
    """Send one personal shop message/keyboard via the shared private delivery."""
    delivery_bind = await _bind_event_delivery(target)
    bot = _bot_of(target)
    user = getattr(target, "from_user", None)
    if bot is None or user is None:
        return None
    chat_id = _source_chat_id(target) or int(user.id)
    event = _source_event(target)
    thread_id = (
        delivery_bind.source_thread_id if delivery_bind is not None
        else _thread_id_of(target))
    deadline = _store_now() + resolve_panel_window_ttl(
        int(chat_id) if int(chat_id) < 0 else int(user.id))
    suffix = str(logical_suffix or _event_delivery_key(target))
    logical = f"legacy:{int(chat_id)}:{int(user.id)}:{suffix}"
    retry_session_token = ""
    logical_bind = str(getattr(delivery_bind, "logical_window", "") or "")
    if logical_bind.startswith("panel:"):
        retry_session_token = logical_bind.split(":", 1)[1]
    elif suffix.startswith("moderation:") and suffix.split(":", 1)[1]:
        retry_session_token = f"intake:{suffix.split(':', 1)[1]}"
    outcome = await window_delivery.deliver_owner(
        _sessions, bot, logical_window=logical, generation=1,
        state_version=1, source_chat_id=int(chat_id),
        source_thread_id=thread_id,
        owner_user_id=int(user.id), text=str(text),
        reply_markup=reply_markup, parse_mode="HTML", event=event,
        deadline=deadline, purpose="owner_interactive",
        create_link_on_failure=True, session_token=retry_session_token)
    if not outcome.ok or outcome.delivery is None:
        return None
    if int(chat_id) < 0 and observer_text:
        initiator = _display_name_of(event or target) or \
            f"Участник {int(user.id)}"
        try:
            await window_delivery.sync_observers(
                _sessions, bot, logical_window=logical, generation=1,
                state_version=1, source_chat_id=int(chat_id),
                source_thread_id=thread_id, owner_user_id=int(user.id),
                owner_view=panel.PanelView(str(text), ()),
                initiator_name=initiator,
                observer_override=str(observer_text), deadline=deadline,
                event=event, allow_new=True)
        except Exception:      # noqa: BLE001 — copy failure never blocks buyer
            logger.info("[shop-panel] personal observer sync failed",
                        exc_info=True)
    _schedule_window_wake(deadline)
    return SimpleNamespace(
        message_id=int(outcome.delivery.telegram_message_id or 0),
        ephemeral_message_id=int(outcome.delivery.ephemeral_message_id or 0))


async def clear_personal_buttons(target) -> None:
    delivery = getattr(target, "_shop_delivery", None)
    if delivery is None:
        delivery = await _bind_event_delivery(target)
    bot = _bot_of(target)
    if delivery is not None:
        if bot is None or delivery.recipient_role != "buyer":
            return
        await window_delivery.disable_delivery_keyboard(
            _sessions, bot, delivery)
        return
    # Legacy unbound public card: only strip its stale keyboard, never edit
    # it with personal content.  This is a neutral cleanup, not a delivery.
    holder = getattr(target, "message", None) or target
    message_id = getattr(holder, "message_id", None)
    chat = getattr(holder, "chat", None)
    chat_id = int(getattr(chat, "id", 0) or 0)
    if message_id is not None and _delivery_scope_conflict(chat_id,
                                                           message_id):
        return
    marker = getattr(holder, "edit_reply_markup", None)
    if callable(marker):
        try:
            await marker(reply_markup=None)
        except Exception:      # noqa: BLE001 — message may be gone
            pass
        return
    if bot is None:
        return
    if not chat_id or not message_id:
        return
    try:
        await bot.edit_message_reply_markup(
            chat_id=chat_id, message_id=int(message_id), reply_markup=None)
    except Exception:      # noqa: BLE001
        pass


async def _answer(callback, text: str | None = None, *,
                  alert: bool = False) -> None:
    try:
        if text is None:
            await callback.answer()
        else:
            await callback.answer(text, show_alert=alert)
    except Exception:      # noqa: BLE001 — Telegram мог уже закрыть callback
        logger.warning("[shop-panel] callback answer failed", exc_info=True)


async def _send_neutral_shop_entry(target) -> None:
    """Public neutral entry when no personal channel is available.

    One neutral reply in the source topic to the source message, with a
    short-lived owner/chat/topic-bound retry button when retry is technically
    possible.  No target, order, price, personal action token or payment data.
    """
    bot = _bot_of(target)
    if bot is None:
        return
    event = _source_event(target) or target
    chat_id = _source_chat_id(target)
    if int(chat_id or 0) >= 0:
        return
    owner = getattr(target, "from_user", None)
    owner_id = int(getattr(owner, "id", 0) or 0)
    if owner_id <= 0:
        return
    await window_delivery.send_group_unavailable(
        _sessions, bot, event=event, source_chat_id=int(chat_id),
        source_thread_id=_thread_id_of(target), owner_user_id=owner_id)


async def _clear_public_hint(bot, *, chat_id: int, user_id: int,
                             thread_id: int | None) -> bool:
    """Remove the neutral public hint once the personal path works."""
    if bot is None:
        return False
    try:
        cid = int(chat_id)
        uid = int(user_id)
    except (TypeError, ValueError):
        return False
    if cid >= 0 or uid <= 0:
        return False
    reader = getattr(_sessions, "window", None)
    closer = getattr(_sessions, "close_window", None)
    window = None
    if callable(reader):
        try:
            window = await asyncio.to_thread(
                reader, cid, uid, kind="public_hint", thread_id=thread_id)
        except Exception:      # noqa: BLE001
            window = None
    if window is None or int(getattr(window, "message_id", 0) or 0) <= 0:
        return False
    mid = int(window.message_id)
    if _delivery_scope_conflict(cid, mid):
        return False
    ok = False
    try:
        deleter = getattr(bot, "delete_message", None)
        if callable(deleter):
            await deleter(chat_id=cid, message_id=mid)
            ok = True
    except Exception:      # noqa: BLE001 — keyboard strip fallback
        ok = await _deactivate_message(bot, cid, mid)
    if ok and callable(closer):
        try:
            await asyncio.to_thread(
                closer, cid, uid, kind="public_hint", thread_id=thread_id)
        except Exception:      # noqa: BLE001
            pass
    return ok


def _event_delivery_key(target) -> str:
    """Stable per-event key for an ephemeral shop notice/legacy card.

    Telegram message/callback identities are stable across duplicate delivery
    and unique across separate user events.  A Python object address is never
    used: CPython reuses addresses after GC and would merge unrelated notices.
    Synthetic transport-less doubles without Telegram ids get a fresh server
    nonce, so they can never collide either.
    """
    if _is_callback_like(target):
        callback_id = str(
            getattr(target, "id", "") or
            getattr(target, "callback_query_id", "") or "").strip()
        if callback_id:
            digest = hashlib.sha256(
                callback_id.encode("utf-8")).hexdigest()[:24]
            return f"q{digest}"
        message = getattr(target, "message", None)
    else:
        message = target
    if message is not None:
        for name, prefix in (("message_id", "m"),
                             ("ephemeral_message_id", "e")):
            raw = getattr(message, name, None)
            try:
                value = int(raw) if raw is not None else 0
            except (TypeError, ValueError):
                value = 0
            if value > 0:
                return f"{prefix}{value}"
    for holder in (message, target):
        if holder is None:
            continue
        raw = getattr(holder, "update_id", None)
        try:
            value = int(raw) if raw is not None else 0
        except (TypeError, ValueError):
            value = 0
        if value > 0:
            return f"u{value}"
    return f"n{uuid.uuid4().hex}"


async def _reply(message: types.Message, text: str) -> None:
    """Short personal reply through the same private delivery mechanism."""
    bot = _bot_of(message)
    user = getattr(message, "from_user", None)
    if bot is None or user is None:
        return
    source_event = _source_event(message)
    chat_id = _source_chat_id(message) or int(getattr(user, "id", 0) or 0)
    event_key = _event_delivery_key(message)
    logical = f"notice:{int(chat_id)}:{int(user.id)}:{event_key}"
    deadline = _store_now() + resolve_panel_window_ttl(
        int(chat_id) if int(chat_id) < 0 else int(user.id))
    outcome = await window_delivery.deliver_owner(
        _sessions, bot, logical_window=logical, generation=1,
        state_version=1, source_chat_id=int(chat_id), source_thread_id=None,
        owner_user_id=int(user.id), text=str(text), reply_markup=None,
        parse_mode=None, event=source_event, deadline=deadline,
        purpose="notice", create_link_on_failure=False)
    if outcome.ok:
        _schedule_window_wake(deadline)
    if not outcome.ok:
        logger.info("[shop-panel] reply delivery failed | reason=%s",
                    outcome.reason)


def _showcase_url() -> str | None:
    """Компактная витрина Mini App.

    В текущей поставке отдельный рабочий shop-Mini-App URL не сконфигурирован;
    кнопка «Открыть витрину ↗» не показывается, чтобы не вести в тяжёлую
    админку или нерабочую ссылку. Значение подключается снаружи, когда
    витрина реально появится.
    """
    return None


async def _defer_window_attempt(defer, session, moment: datetime,
                                retry_after: float | None) -> bool:
    """Persist a real retry gap for one window without losing its id.

    A retryable failure without ``retry_after`` (network/timeout/unknown) uses
    the next maintenance cycle, and the caller stops the pass, so one outage
    cannot fan out into one hanging call per due card.
    """
    if not callable(defer):
        return False
    delay = (float(retry_after) if retry_after is not None
             else SWEEP_RETRY_FALLBACK_SECONDS)
    until = moment + timedelta(seconds=max(0.0, delay))
    try:
        return bool(await asyncio.to_thread(
            defer, session.token, session.session_message_id, until, moment))
    except Exception:      # noqa: BLE001 — a defer write never kills the pass
        logger.info("[shop-panel] window defer failed | token=%s",
                    getattr(session, "token", "?"), exc_info=True)
        return False


async def _defer_remaining_windows(defer, sessions, start: int,
                                   moment: datetime, retry_delay: float,
                                   result: dict[str, int]) -> None:
    """Postpone the rest of a stopped pass; ids are kept and retried."""
    if not callable(defer):
        return
    for pending in sessions[start:]:
        if await _defer_window_attempt(defer, pending, moment, retry_delay):
            result["deferred"] += 1


#: One retained one-shot handle per warning token.  It is lifecycle state of
#: the existing panel, not a scheduler/registry: repeated setup/recover of the
#: same durable wait retires the old handle before arming the new one.
_TIER_WAIT_WAKE_HANDLES: dict[str, asyncio.TimerHandle] = {}


def _cancel_tier_wait_wake(token: str | None) -> None:
    handle = _TIER_WAIT_WAKE_HANDLES.pop(str(token or ""), None)
    if handle is not None and not handle.cancelled():
        handle.cancel()


def _cancel_all_tier_wait_wakes() -> None:
    for token in tuple(_TIER_WAIT_WAKE_HANDLES):
        _cancel_tier_wait_wake(token)


def _schedule_tier_wait_wake(token: str | None,
                             deadline: datetime) -> None:
    """Wake the existing sweep at the durable warning deadline.

    The long shop maintenance cycle is too coarse for the promised 30-second
    editable window.  This is one retained one-shot handle on the running
    loop, not a new scheduler; the durable deadline remains the authority.
    Rescheduling the same token replaces its handle, so repeated setup or
    recovery cannot multiply wake-ups.  Cancellation/manual/timeout retire it.
    """
    key = str(token or "")
    if not key:
        return
    _cancel_tier_wait_wake(key)
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    delay = max(0.0, (deadline - _store_now()).total_seconds())
    handle: asyncio.TimerHandle | None = None

    def _fire() -> None:
        # Only the handle currently owning this token may consume the wake or
        # start a sweep.  A superseded one-shot that somehow still runs (test
        # or loop edge) must never retire the replacement.
        if _TIER_WAIT_WAKE_HANDLES.get(key) is not handle:
            return
        _TIER_WAIT_WAKE_HANDLES.pop(key, None)
        try:
            loop.create_task(sweep_shop_windows(now=_store_now()))
        except Exception:      # noqa: BLE001 — maintenance stays alive
            logger.info("[shop-panel] tier wait wake failed", exc_info=True)

    try:
        handle = loop.call_later(delay, _fire)
        _TIER_WAIT_WAKE_HANDLES[key] = handle
    except Exception:      # noqa: BLE001 — loop closing/binding
        logger.info("[shop-panel] tier wait wake skipped", exc_info=True)


_WINDOW_SWEEP_WAKE_HANDLE: asyncio.TimerHandle | None = None
_WINDOW_SWEEP_WAKE_AT: datetime | None = None


def _cancel_window_sweep_wake() -> None:
    global _WINDOW_SWEEP_WAKE_HANDLE, _WINDOW_SWEEP_WAKE_AT
    handle = _WINDOW_SWEEP_WAKE_HANDLE
    _WINDOW_SWEEP_WAKE_HANDLE = None
    _WINDOW_SWEEP_WAKE_AT = None
    if handle is not None and not handle.cancelled():
        handle.cancel()


def _schedule_window_wake(deadline: datetime | None) -> None:
    """One retained wake for the nearest delivery/window deadline.

    Rescheduling moves the single handle only to an earlier/current deadline;
    later deadlines do not push out an already armed earlier wake.  This is a
    one-shot on the existing loop (not a per-message task).
    """
    global _WINDOW_SWEEP_WAKE_HANDLE, _WINDOW_SWEEP_WAKE_AT
    if deadline is None:
        return
    moment = deadline if deadline.tzinfo is not None else deadline.replace(
        tzinfo=timezone.utc)
    if _WINDOW_SWEEP_WAKE_HANDLE is not None \
            and not _WINDOW_SWEEP_WAKE_HANDLE.cancelled() \
            and _WINDOW_SWEEP_WAKE_AT is not None \
            and _WINDOW_SWEEP_WAKE_AT <= moment:
        return
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return
    _cancel_window_sweep_wake()
    delay = max(0.0, (moment - _store_now()).total_seconds())
    handle: asyncio.TimerHandle | None = None

    def _fire() -> None:
        global _WINDOW_SWEEP_WAKE_HANDLE, _WINDOW_SWEEP_WAKE_AT
        if _WINDOW_SWEEP_WAKE_HANDLE is not handle:
            return
        _WINDOW_SWEEP_WAKE_HANDLE = None
        _WINDOW_SWEEP_WAKE_AT = None
        try:
            loop.create_task(sweep_shop_windows(now=_store_now()))
        except Exception:      # noqa: BLE001 — maintenance stays alive
            logger.info("[shop-panel] window wake failed", exc_info=True)

    try:
        handle = loop.call_later(delay, _fire)
        _WINDOW_SWEEP_WAKE_HANDLE = handle
        _WINDOW_SWEEP_WAKE_AT = moment
    except Exception:      # noqa: BLE001
        logger.info("[shop-panel] window wake schedule skipped", exc_info=True)


def _schedule_next_window_wake() -> None:
    reader = getattr(_sessions, "next_delivery_deadline", None)
    if callable(reader):
        try:
            nxt = reader(_store_now())
        except Exception:      # noqa: BLE001
            nxt = None
        if nxt is not None:
            _schedule_window_wake(nxt)


_SWEEP_RUN_LOCK: asyncio.Lock | None = None
_SWEEP_RUN_LOCK_LOOP = None


def _sweep_run_lock() -> asyncio.Lock:
    global _SWEEP_RUN_LOCK, _SWEEP_RUN_LOCK_LOOP
    loop = asyncio.get_running_loop()
    if _SWEEP_RUN_LOCK is None or _SWEEP_RUN_LOCK_LOOP is not loop:
        _SWEEP_RUN_LOCK = asyncio.Lock()
        _SWEEP_RUN_LOCK_LOOP = loop
    return _SWEEP_RUN_LOCK


async def sweep_shop_windows(*, now=None) -> dict[str, int]:
    """Serialize maintenance sweeps on the running event loop.

    A startup/deadline wake can overlap an explicit maintenance pass.  Two
    concurrent sweeps would observe/clear the same rows in different orders;
    the single lock makes the second pass a no-op after the first completed.
    """
    async with _sweep_run_lock():
        return await _sweep_shop_windows_impl(now=now)


async def _sweep_shop_windows_impl(*, now=None) -> dict[str, int]:
    """Clean idle shop interface windows on the existing maintenance cycle.

    Only transport messages are removed; durable drafts keep their 24h
    lifetime and are resumable from ``/shop``.  Returns observed counts.
    """
    moment = now if now is not None else _now()
    result = {"windows": 0, "drafts": 0, "stale": 0, "panels": 0,
              "done": 0, "tiers": 0, "retired": 0, "deferred": 0,
              "retried": 0, "expired": 0, "timed_out": 0, "skipped": 0,
              "deliveries": 0, "already_gone": 0, "keyboard_removed": 0,
              "unavailable": 0}
    service = get_shop_panel_service()
    bot = getattr(service, "bot", None)
    if bot is None or not _supports_windows(_sessions):
        return result
    delivery_counts = await window_delivery.cleanup_due_deliveries(
        _sessions, bot, moment)
    result["deliveries"] = int(delivery_counts.get("due", 0))
    result["already_gone"] = int(delivery_counts.get("already_gone", 0))
    result["keyboard_removed"] = int(
        delivery_counts.get("keyboard_removed", 0))
    result["unavailable"] = int(delivery_counts.get("unavailable", 0))
    result["retired"] += (int(delivery_counts.get("deleted", 0))
                          + result["already_gone"])
    try:
        observer_counts = await window_delivery.revalidate_observers(
            _sessions, bot)
    except Exception:      # noqa: BLE001 — maintenance stays alive
        logger.info("[shop-panel] observer revalidation failed", exc_info=True)
        observer_counts = {}
    try:
        terminal_observer_counts = (
            await window_delivery.cleanup_terminal_observers(
                _sessions, bot))
    except Exception:      # noqa: BLE001 — maintenance stays alive
        terminal_observer_counts = {}
    result["observers_revoked"] = int(
        observer_counts.get("revoked", 0)
        + terminal_observer_counts.get("revoked", 0))

    def _has_session_delivery(session) -> bool:
        reader = getattr(_sessions, "logical_deliveries", None)
        if not callable(reader):
            return False
        try:
            return bool(reader(_session_logical(session)))
        except Exception:      # noqa: BLE001
            return False
    # Abandoned checkout clarification timeout: terminal expiry, never a
    # delayed model/action cancellation while a real operation is in flight.
    skip_tokens = await asyncio.to_thread(_active_checkout_processing, moment)
    expire_reader = getattr(_sessions, "expire_due_drafts", None)
    if callable(expire_reader):
        try:
            timed_out = tuple(await _sessions_call(
                "expire_due_drafts", moment, skip_tokens=skip_tokens))
        except TypeError:
            timed_out = tuple(await _sessions_call(
                "expire_due_drafts", moment))
        except Exception:      # noqa: BLE001 — maintenance stays alive
            logger.info("[shop-panel] checkout expiry sweep read failed",
                        exc_info=True)
            timed_out = ()
        for expired in timed_out:
            intake = _get_intake()
            if intake is not None and expired.intake_session_id:
                try:
                    snapshot = await asyncio.to_thread(
                        intake.session_snapshot,
                        user_id=expired.user_id, chat_id=expired.chat_id,
                        session_id=expired.intake_session_id)
                except Exception:      # noqa: BLE001
                    snapshot = None
                state = str(getattr(snapshot, "state", "") or "")
                if state == "purchased":
                    await _sessions.run_async(
                        "mark_done", expired.token,
                        getattr(snapshot, "order_id", None) or None)
                    continue
                if state == "purchasing":
                    # A real server purchase is still executing; never cancel
                    # it because of the clarification wait.
                    continue
                try:
                    outcome = await intake.cancel(
                        user_id=expired.user_id, chat_id=expired.chat_id,
                        session_id=expired.intake_session_id)
                    cancel_status = str(
                        getattr(outcome, "status", "") or "")
                    if cancel_status == INTAKE_PURCHASED:
                        await _sessions.run_async(
                            "mark_done", expired.token,
                            getattr(outcome, "order_id", None) or None)
                        continue
                except Exception:      # noqa: BLE001 — keep terminal expiry
                    logger.info("[shop-panel] intake cancel on timeout failed",
                                exc_info=True)
            message_id = expired.session_message_id
            if _has_session_delivery(expired):
                await _close_session_surface(bot, expired, clear_panel=True)
            elif message_id is not None:
                source = _SimpleSource(bot, expired.chat_id,
                                       expired.thread_id)
                await _edit_session_message(source, expired,
                                            panel.expired_view(expired))
                await _detach_session_window_async(
                    expired, message_id, clear_panel_anchor=True)
            result["timed_out"] += 1
    # Owner 2026-12-08: the editable nearest-term warning continues on the
    # existing maintenance loop.  The CAS claim is the single winner; a paid
    # term stops at its normal Stars confirmation, never an automatic charge.
    tier_reader = getattr(_sessions, "tier_waits_due", None)
    tier_resolver = getattr(_sessions, "resolve_tier_wait", None)
    if callable(tier_reader) and callable(tier_resolver):
        try:
            due_waits = tuple(await _sessions_call("tier_waits_due", moment))
        except Exception:      # noqa: BLE001 — maintenance stays alive
            logger.info("[shop-panel] tier wait read failed", exc_info=True)
            due_waits = ()
        for waiting in due_waits:
            resolved = await asyncio.to_thread(
                tier_resolver, waiting.token, moment)
            if resolved is None:
                continue
            _cancel_tier_wait_wake(resolved.token)
            try:
                await _continue_tier_wait(
                    _SimpleSource(bot, resolved.chat_id, resolved.thread_id),
                    service, resolved, manual=False)
            except Exception:      # noqa: BLE001 — retry on the next cycle
                logger.warning("[shop-panel] tier wait continue failed | "
                               "token=%s", waiting.token, exc_info=True)
                continue
            result["tiers"] += 1
    # An old bot offer card (``panel_message_from_bot``) may have been replaced
    # as the owner's main window without being deleted, leaving its inline
    # keyboard behind (the legacy «Подарить цветы» offer in the test chat).
    # This runs before the expired-main pass so the live window registry is
    # still present for the "not the current main" comparison.  Only a panel
    # that is no longer the registered main window qualifies; missing registry
    # data is treated as unknown and left untouched.
    # SHOP-UX-FINAL-OVERHAUL-01: the tariff selection carries a displayed
    # deadline.  On expiry the incomplete draft returns to content confirm and
    # the old interface window is retired; no automatic tariff/order/effect.
    tariff_reader = getattr(_sessions, "tariff_selections_due", None)
    expire_tariff = getattr(_sessions, "expire_tariff_selection", None)
    if callable(tariff_reader) and callable(expire_tariff):
        try:
            tariff_due = tuple(await _sessions_call("tariff_selections_due", moment))
        except Exception:      # noqa: BLE001 — maintenance stays alive
            logger.info("[shop-panel] tariff deadline read failed",
                        exc_info=True)
            tariff_due = ()
        for session in tariff_due:
            old_id = session.session_message_id
            expired = await asyncio.to_thread(
                expire_tariff, session.token, moment)
            if expired is None:
                continue
            if expired.intake_session_id:
                intake = _get_intake()
                if intake is not None:
                    try:
                        await intake.cancel(
                            user_id=expired.user_id,
                            chat_id=expired.chat_id,
                            session_id=expired.intake_session_id)
                    except Exception:      # noqa: BLE001 — expiry stays honest
                        logger.info("[shop-panel] intake cancel on tariff "
                                    "expiry failed", exc_info=True)
            if _has_session_delivery(expired):
                await _close_session_surface(bot, expired, clear_panel=True)
            elif old_id is not None:
                await _retire_message(bot, expired.chat_id, old_id)
            result["expired"] += 1
    panel_reader = getattr(_sessions, "stale_main_panels_due", None)
    claim_panel = getattr(_sessions, "claim_stale_main_panel", None)
    if callable(panel_reader) and callable(claim_panel):
        try:
            panels = tuple(await _sessions_call("stale_main_panels_due", moment))
        except Exception:      # noqa: BLE001
            logger.info("[shop-panel] stale panel sweep read failed",
                        exc_info=True)
            panels = ()
        for session in panels:
            if _has_session_delivery(session):
                continue
            message_id = session.panel_message_id
            if not await asyncio.to_thread(
                    claim_panel, session.token, message_id, moment):
                continue
            # Only a provably bot-owned anchor may be deleted.  A row created
            # before the anchor-provenance rule (empty marker) may have a user
            # message in ``panel_message_id``; strip its keyboard instead of
            # erasing conversational history.
            if getattr(session, "panel_anchor_provenance", "") == "bot":
                outcome, _ra = await _retire_message_outcome(
                    bot, session.chat_id, message_id, deactivate_first=True)
                if outcome == _RETIRE_OK:
                    result["retired"] += 1
                elif outcome == _RETIRE_KEYBOARD_REMOVED:
                    result["keyboard_removed"] += 1
            elif await _deactivate_message(bot, session.chat_id, message_id):
                result["keyboard_removed"] += 1
            result["panels"] += 1
    windows_reader = getattr(_sessions, "expired_windows", None)
    claim_window = getattr(_sessions, "claim_expired_window", None)
    defer_window = getattr(_sessions, "defer_expired_window", None)
    finish_window = getattr(_sessions, "finish_expired_window", None)
    if callable(windows_reader):
        try:
            windows = tuple(await _sessions_call("expired_windows", moment))
        except Exception:      # noqa: BLE001 — maintenance stays alive
            logger.info("[shop-panel] window sweep read failed", exc_info=True)
            windows = ()
        for index, window in enumerate(windows):
            if not callable(claim_window):
                claimed = window
            else:
                # Re-check expiry/message id atomically; a button press that
                # just touched the window wins and is left alone.
                claimed = await asyncio.to_thread(
                    claim_window, window.chat_id, window.user_id,
                    window.message_id, moment,
                    thread_id=window.thread_id)
            if claimed is None:
                continue
            if _delivery_scope_conflict(claimed.chat_id,
                                        claimed.message_id):
                # A persisted pointer to a message created in another chat
                # must never trigger a Telegram action here; drop only the
                # stale registry pointer.
                if callable(finish_window):
                    await asyncio.to_thread(
                        finish_window, claimed.chat_id, claimed.user_id,
                        claimed.message_id, thread_id=claimed.thread_id)
                result["skipped"] += 1
                continue
            main_logical = _main_logical(
                claimed.chat_id, claimed.user_id, claimed.thread_id)
            exact_lookup = getattr(_sessions, "delivery_by_event", None)
            exact_delivery = None
            if callable(exact_lookup):
                try:
                    exact_delivery = await asyncio.to_thread(
                        exact_lookup,
                        delivery_chat_id=int(claimed.chat_id),
                        telegram_message_id=int(claimed.message_id))
                except Exception:      # noqa: BLE001
                    exact_delivery = None
            if exact_delivery is not None:
                counts = await window_delivery.revoke_logical_window(
                    _sessions, bot, str(exact_delivery.logical_window),
                    delete_now=True)
                if callable(finish_window):
                    await asyncio.to_thread(
                        finish_window, claimed.chat_id, claimed.user_id,
                        claimed.message_id, thread_id=claimed.thread_id)
                result["windows"] += 1
                if counts.get("deleted") or counts.get("already_gone"):
                    result["retired"] += 1
                if counts.get("keyboard_removed"):
                    result["keyboard_removed"] += 1
                continue
            logical_rows = getattr(_sessions, "logical_deliveries", None)
            has_main_delivery = False
            if callable(logical_rows):
                try:
                    has_main_delivery = bool(logical_rows(main_logical))
                except Exception:      # noqa: BLE001
                    has_main_delivery = False
            if has_main_delivery:
                counts = await window_delivery.revoke_logical_window(
                    _sessions, bot, main_logical, delete_now=True)
                if callable(finish_window):
                    await asyncio.to_thread(
                        finish_window, claimed.chat_id, claimed.user_id,
                        claimed.message_id, thread_id=claimed.thread_id)
                result["windows"] += 1
                if counts.get("deleted") or counts.get("already_gone"):
                    result["retired"] += 1
                if counts.get("keyboard_removed"):
                    result["keyboard_removed"] += 1
                continue
            outcome, retry_after = await _retire_message_outcome(
                bot, claimed.chat_id, claimed.message_id,
                deactivate_first=True)
            if outcome == _RETIRE_RETRY:
                # Keep the registration (and its message id) for a later pass;
                # never drop the only retry handle before Telegram confirmed.
                delay = (retry_after if retry_after is not None
                         else SWEEP_RETRY_FALLBACK_SECONDS)
                not_before = moment + timedelta(seconds=max(0.0, delay))
                if callable(defer_window):
                    await asyncio.to_thread(
                        defer_window, claimed.chat_id, claimed.user_id,
                        claimed.message_id, not_before,
                        thread_id=claimed.thread_id)
                    for pending in windows[index + 1:]:
                        await asyncio.to_thread(
                            defer_window, pending.chat_id, pending.user_id,
                            pending.message_id, not_before,
                            thread_id=pending.thread_id)
                result["deferred"] += 1
                logger.info(
                    "[shop-panel] window sweep stopped | retry_after=%s "
                    "| delay=%s | remaining=%s", retry_after, delay,
                    len(windows) - index - 1)
                break
            if callable(finish_window):
                await asyncio.to_thread(
                    finish_window, claimed.chat_id, claimed.user_id,
                    claimed.message_id, thread_id=claimed.thread_id)
            elif callable(getattr(_sessions, "close_window", None)):
                await asyncio.to_thread(
                    _sessions.close_window, claimed.chat_id, claimed.user_id,
                    kind="main", thread_id=claimed.thread_id)
            result["windows"] += 1
            if outcome == _RETIRE_OK:
                result["retired"] += 1
            elif outcome == _RETIRE_KEYBOARD_REMOVED:
                result["keyboard_removed"] += 1
    drafts_reader = getattr(_sessions, "draft_windows_due", None)
    claim_draft = getattr(_sessions, "claim_draft_window", None)
    defer_draft = getattr(_sessions, "defer_draft_window", None)
    finish_draft = getattr(_sessions, "finish_session_window_retirement", None)
    clearer = getattr(_sessions, "clear_session_window", None)
    if callable(drafts_reader) and (callable(claim_draft) or callable(clearer)):
        try:
            drafts = tuple(await _sessions_call("draft_windows_due", moment))
        except Exception:      # noqa: BLE001
            logger.info("[shop-panel] draft sweep read failed", exc_info=True)
            drafts = ()
        for index, session in enumerate(drafts):
            message_id = session.session_message_id
            if _has_session_delivery(session):
                await window_delivery.revoke_logical_window(
                    _sessions, bot, _session_logical(session),
                    delete_now=True)
                if callable(finish_draft):
                    await asyncio.to_thread(
                        finish_draft, session.token, message_id)
                elif callable(clearer):
                    await asyncio.to_thread(
                        clearer, session.token, message_id)
                session.window_lost = True
                result["drafts"] += 1
                continue
            if callable(claim_draft):
                if not await asyncio.to_thread(
                        claim_draft, session.token, message_id, moment):
                    continue
            else:
                try:
                    await asyncio.to_thread(
                        clearer, session.token, message_id)
                except TypeError:
                    await asyncio.to_thread(clearer, session.token)
            outcome, retry_after = await _retire_message_outcome(
                bot, session.chat_id, message_id, deactivate_first=True)
            if outcome == _RETIRE_RETRY:
                delay = (retry_after if retry_after is not None
                         else SWEEP_RETRY_FALLBACK_SECONDS)
                not_before = moment + timedelta(seconds=max(0.0, delay))
                if callable(defer_draft):
                    await asyncio.to_thread(
                        defer_draft, session.token, message_id, not_before,
                        moment)
                    for pending in drafts[index + 1:]:
                        if pending.session_message_id is not None:
                            await asyncio.to_thread(
                                defer_draft, pending.token,
                                pending.session_message_id, not_before, moment)
                result["deferred"] += 1
                logger.info(
                    "[shop-panel] draft sweep stopped | retry_after=%s "
                    "| delay=%s | remaining=%s", retry_after, delay,
                    len(drafts) - index - 1)
                break
            if callable(finish_draft):
                await asyncio.to_thread(finish_draft, session.token, message_id)
            elif callable(clearer):
                await asyncio.to_thread(clearer, session.token, message_id)
            result["drafts"] += 1
            if outcome == _RETIRE_OK:
                result["retired"] += 1
            elif outcome == _RETIRE_KEYBOARD_REMOVED:
                result["keyboard_removed"] += 1
    # SHOP-WINDOW-CLEANUP-03 — terminal cancelled drafts and old superseded
    # drafts keep a registered bot checkout window after the normal cancel path
    # or an interrupted replacement.  The existing sweep ignored them because
    # ``draft_windows_due`` only returns non-terminal drafts.  They are
    # shop-owned transport messages (``session_message_id``); the user's own
    # message (``panel_message_id``) is never touched.  Keyboard first, then
    # delete, so Telegram refusing the delete still removes the buttons.
    stale_reader = getattr(_sessions, "stale_session_windows_due", None)
    claim_stale = getattr(_sessions, "claim_stale_session_window", None)
    defer_stale = getattr(_sessions, "defer_session_window", None)
    finish_stale = getattr(_sessions,
                           "finish_session_window_retirement", None)
    if callable(stale_reader) and callable(claim_stale):
        try:
            stale = tuple(await _sessions_call("stale_session_windows_due", moment))
        except Exception:      # noqa: BLE001 — maintenance stays alive
            logger.info("[shop-panel] stale window sweep read failed",
                        exc_info=True)
            stale = ()
        for index, session in enumerate(stale):
            message_id = session.session_message_id
            if _has_session_delivery(session):
                counts = await window_delivery.revoke_logical_window(
                    _sessions, bot, _session_logical(session),
                    delete_now=True)
                if callable(finish_stale):
                    await asyncio.to_thread(
                        finish_stale, session.token, message_id)
                elif callable(clearer):
                    await asyncio.to_thread(
                        clearer, session.token, message_id)
                result["stale"] += 1
                if counts.get("deleted") or counts.get("already_gone"):
                    result["retired"] += 1
                if counts.get("keyboard_removed"):
                    result["keyboard_removed"] += 1
                continue
            if not await asyncio.to_thread(
                    claim_stale, session.token, message_id, moment):
                continue
            if getattr(session, "sweep_not_before", None) is not None:
                result["retried"] += 1
            outcome, retry_after = await _retire_message_outcome(
                bot, session.chat_id, message_id, deactivate_first=True)
            if outcome == _RETIRE_RETRY:
                if await _defer_window_attempt(
                        defer_stale, session, moment, retry_after):
                    result["deferred"] += 1
                delay = (retry_after if retry_after is not None
                         else SWEEP_RETRY_FALLBACK_SECONDS)
                await _defer_remaining_windows(
                    defer_stale, stale, index + 1, moment, delay, result)
                logger.info(
                    "[shop-panel] stale sweep stopped | retry_after=%s "
                    "| delay=%s | remaining=%s", retry_after, delay,
                    len(stale) - index - 1)
                # Any retryable failure (FloodWait, network, timeout, unknown)
                # stops the pass: the remaining due cards are deferred with a
                # real delay instead of issuing one hanging call per card.
                return result
            if callable(finish_stale):
                await asyncio.to_thread(finish_stale, session.token, message_id)
            elif callable(clearer):
                await asyncio.to_thread(clearer, session.token, message_id)
            result["stale"] += 1
            if outcome == _RETIRE_OK:
                result["retired"] += 1
            elif outcome == _RETIRE_KEYBOARD_REMOVED:
                result["keyboard_removed"] += 1
    # A done purchase/result confirmation is durable evidence: never delete it.
    # Only an old keyboard is stripped (the text/photo/receipt stays in chat).
    done_reader = getattr(_sessions, "done_session_windows_due", None)
    claim_done = getattr(_sessions, "claim_done_session_window", None)
    defer_done = getattr(_sessions, "defer_session_window", None)
    finish_done = getattr(_sessions,
                          "finish_session_window_retirement", None)
    if callable(done_reader) and callable(claim_done):
        try:
            done = tuple(await _sessions_call("done_session_windows_due", moment))
        except Exception:      # noqa: BLE001
            logger.info("[shop-panel] done window sweep read failed",
                        exc_info=True)
            done = ()
        for index, session in enumerate(done):
            message_id = session.session_message_id
            if _has_session_delivery(session):
                logical = _session_logical(session)
                rows = _sessions.active_deliveries(logical)
                for row in rows:
                    await window_delivery.disable_delivery_keyboard(
                        _sessions, bot, row)
                if callable(finish_done):
                    await asyncio.to_thread(
                        finish_done, session.token, message_id)
                elif callable(clearer):
                    await asyncio.to_thread(
                        clearer, session.token, message_id)
                result["done"] += 1
                continue
            if not await asyncio.to_thread(
                    claim_done, session.token, message_id, moment):
                continue
            if getattr(session, "sweep_not_before", None) is not None:
                result["retried"] += 1
            outcome, retry_after = await _disable_keyboard(
                bot, session.chat_id, message_id)
            if outcome == _RETIRE_RETRY:
                if await _defer_window_attempt(
                        defer_done, session, moment, retry_after):
                    result["deferred"] += 1
                delay = (retry_after if retry_after is not None
                         else SWEEP_RETRY_FALLBACK_SECONDS)
                await _defer_remaining_windows(
                    defer_done, done, index + 1, moment, delay, result)
                logger.info(
                    "[shop-panel] done sweep stopped | retry_after=%s "
                    "| delay=%s | remaining=%s", retry_after, delay,
                    len(done) - index - 1)
                # Any retryable failure stops the pass; the remaining cards
                # keep their ids and are retried after the delay.
                break
            if callable(finish_done):
                await asyncio.to_thread(finish_done, session.token, message_id)
            elif callable(clearer):
                await asyncio.to_thread(clearer, session.token, message_id)
            result["done"] += 1
    _schedule_next_window_wake()
    # Neutral public hint cleanup by its own registered expiry.
    if callable(windows_reader):
        try:
            hint_windows = tuple(await _sessions_call(
                "expired_windows", moment, kind="public_hint"))
        except Exception:      # noqa: BLE001
            hint_windows = ()
        for window in hint_windows:
            if callable(claim_window):
                claimed = await asyncio.to_thread(
                    claim_window, window.chat_id, window.user_id,
                    window.message_id, moment, kind="public_hint",
                    thread_id=window.thread_id)
                if claimed is None:
                    continue
            else:
                claimed = window
            outcome, retry_after = await _retire_message_outcome(
                bot, claimed.chat_id, claimed.message_id,
                deactivate_first=True)
            if outcome == _RETIRE_RETRY:
                if callable(defer_window):
                    delay = (retry_after if retry_after is not None
                             else SWEEP_RETRY_FALLBACK_SECONDS)
                    await asyncio.to_thread(
                        defer_window, claimed.chat_id, claimed.user_id,
                        claimed.message_id,
                        moment + timedelta(seconds=max(0.0, delay)),
                        kind="public_hint", thread_id=claimed.thread_id)
                continue
            if callable(finish_window):
                await asyncio.to_thread(
                    finish_window, claimed.chat_id, claimed.user_id,
                    claimed.message_id, kind="public_hint",
                    thread_id=claimed.thread_id)
            result["windows"] += 1

    return result


__all__ = [
    "PanelUnavailable",
    "close_legacy_public_windows",
    "get_shop_panel_service",
    "open_shop_panel",
    "open_task_clarification",
    "reset_shop_panel_state",
    "setup_shop_panel",
    "shop_panel_router",
    "shop_start_command",
    "send_personal_message",
    "clear_personal_buttons",
    "sweep_shop_windows",
    "thread_scope_of",
    "try_pending_session",
    "execute_service_request",
    "open_checkout_summary",
]
