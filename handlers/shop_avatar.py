"""EPIC-LIVING-PERSONALITY §8.2 / SHOP-UI-UX-CONTRACT §9 — avatar UI.

Thin Telegram adapter for the avatar product: preview the chosen image with
the global-scope warning, duration and price, then confirm/cancel through the
existing shop service.  No price, scope or identifier is invented here.
"""
from __future__ import annotations

import logging

from aiogram import F, Router, types
from aiogram.types import (
    BufferedInputFile,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
)

from services.shop_avatar import failure_text, order_is_free
from services.shop_avatar_effect import (
    AvatarPreview,
    AvatarPurchaseError,
    AvatarPurchaseService,
    AvatarSourceMissing,
)

logger = logging.getLogger(__name__)

avatar_router = Router(name="shop_avatar")
_avatar_service: AvatarPurchaseService | None = None


def setup_avatar_shop(service: AvatarPurchaseService | None) -> None:
    global _avatar_service
    _avatar_service = service


def get_avatar_shop() -> AvatarPurchaseService | None:
    return _avatar_service


def _source_filename(preview: AvatarPreview) -> str:
    return "avatar.png" if preview.source_mime == "image/png" else "avatar.jpg"


def _confirm_keyboard(preview: AvatarPreview) -> InlineKeyboardMarkup:
    order_id = preview.order_id
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(
            text=preview.confirm_label,
            callback_data=f"avatar:confirm:{order_id}"),
        InlineKeyboardButton(
            text="Отменить",
            callback_data=f"avatar:cancel:{order_id}"),
    ]])


async def send_avatar_preview(message: types.Message,
                              preview: AvatarPreview) -> bool:
    """Deliver the preview to the buyer's personal window, never publicly."""
    from handlers import shop_panel as panel_handler
    from services import shop_window_delivery as delivery
    from services import shop_panel as panel
    from services.shop_panel_store import resolve_panel_window_ttl
    bot = getattr(message, "bot", None)
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if bot is None or user is None or chat is None:
        return False
    owner_user_id = int(user.id)
    source_chat_id = int(chat.id)
    thread_id = panel_handler._thread_id_of(message)
    store = panel_handler._sessions
    logical = f"avatar:{preview.order_id}"
    deadline = panel_handler._store_now() + resolve_panel_window_ttl(
        source_chat_id)
    outcome = await delivery.deliver_owner_photo(
        store, bot, logical_window=logical,
        source_chat_id=source_chat_id, source_thread_id=thread_id,
        owner_user_id=owner_user_id,
        photo=BufferedInputFile(preview.source_content,
                                filename=_source_filename(preview)),
        caption=preview.caption(), reply_markup=_confirm_keyboard(preview),
        event=message, deadline=deadline, purpose="avatar_preview")
    if not outcome.ok:
        logger.warning("[avatar] preview private delivery failed | reason=%s",
                       outcome.reason)
        return False
    if source_chat_id < 0:
        initiator = panel_handler._display_name_of(message) or \
            f"Участник {owner_user_id}"
        await delivery.sync_observers(
            store, bot, logical_window=logical, generation=1, state_version=1,
            source_chat_id=source_chat_id, source_thread_id=thread_id,
            owner_user_id=owner_user_id,
            owner_view=panel.PanelView(preview.caption(), ()),
            initiator_name=initiator, deadline=deadline, event=message,
            allow_new=True)
    panel_handler._schedule_window_wake(deadline)
    return True


@avatar_router.callback_query(F.data.startswith("avatar:"))
async def avatar_callback(query: types.CallbackQuery) -> None:
    service = _avatar_service
    if service is None:
        await query.answer("Магазин временно недоступен", show_alert=True)
        return
    parts = str(query.data or "").split(":", 2)
    if len(parts) != 3 or parts[1] not in ("confirm", "cancel"):
        await query.answer("Действие недоступно", show_alert=True)
        return
    action, order_id = parts[1], parts[2]
    user_id = int(query.from_user.id) if query.from_user else 0
    chat_id = int(query.message.chat.id) if query.message else None
    try:
        if action == "confirm":
            result = await service.confirm(
                order_id, user_id=user_id, chat_id=chat_id)
            short = {
                "invoice": "Ожидаю оплату",
                "free": "Запускаю",
                "already_started": "Уже начато",
                "expired": "Предложение истекло",
            }.get(result.kind, "Готово")
        else:
            result = await service.cancel(
                order_id, user_id=user_id, chat_id=chat_id)
            short = "Отменено" if result.kind == "cancelled" else "Уже начато"
    except AvatarPurchaseError as exc:
        await query.answer(exc.message or "Не удалось", show_alert=True)
        return
    except Exception:      # noqa: BLE001 — no stack trace / ids to chat
        logger.warning("[avatar] callback failed | action=%s", action,
                       exc_info=True)
        free = False
        try:
            order = service.shop.orders.store.get(str(order_id))
            free = bool(order is not None and order_is_free(order))
        except Exception:      # noqa: BLE001 — unreadable means paid wording
            free = False
        await query.answer(failure_text(free), show_alert=True)
        return
    try:
        await query.answer(short)
    except Exception:      # noqa: BLE001
        pass
    try:
        from handlers import shop_panel as panel_handler
        from services import shop_window_delivery as delivery
        from services.shop_panel_store import resolve_panel_window_ttl
        store = panel_handler._sessions
        bot = getattr(query, "bot", None) or getattr(query.message, "bot", None)
        chat = getattr(getattr(query, "message", None), "chat", None)
        source_chat = int(getattr(chat, "id", 0) or 0)
        if source_chat > 0 and query.from_user is not None \
                and int(source_chat) == int(query.from_user.id):
            # A private-chat preview keeps the DM as its source scope.
            source_chat = int(chat.id)
        logical = f"avatar:{order_id}"
        await delivery.revoke_logical_window(
            store, bot, logical, delete_now=True)
        if bot is not None and query.from_user is not None:
            deadline = panel_handler._store_now() + resolve_panel_window_ttl(
                source_chat or int(query.from_user.id))
            status_outcome = await delivery.deliver_owner(
                store, bot, logical_window=f"{logical}:status",
                generation=2, state_version=2,
                source_chat_id=(source_chat or int(query.from_user.id)),
                source_thread_id=panel_handler._thread_id_of(query),
                owner_user_id=int(query.from_user.id), text=result.text,
                reply_markup=None, parse_mode=None, event=query,
                deadline=deadline, purpose="avatar_status",
                force_private=(source_chat >= 0),
                allow_private_fallback=True, create_link_on_failure=False)
            if status_outcome.ok:
                panel_handler._schedule_window_wake(deadline)
    except Exception:      # noqa: BLE001 — status is best effort
        logger.warning("[avatar] status reply failed", exc_info=True)


__all__ = [
    "avatar_router",
    "get_avatar_shop",
    "send_avatar_preview",
    "setup_avatar_shop",
]
