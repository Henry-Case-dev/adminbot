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
                              preview: AvatarPreview) -> None:
    caption = preview.caption()
    keyboard = _confirm_keyboard(preview)
    try:
        await message.answer_photo(
            photo=BufferedInputFile(preview.source_content,
                                    filename=_source_filename(preview)),
            caption=caption, reply_markup=keyboard)
    except Exception:      # noqa: BLE001 — text preview is the fallback
        logger.warning("[avatar] preview photo send failed", exc_info=False)
        try:
            await message.answer(caption, reply_markup=keyboard)
        except Exception:      # noqa: BLE001
            logger.warning("[avatar] preview text send failed", exc_info=True)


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
    if query.message is not None:
        try:
            await query.message.edit_reply_markup(reply_markup=None)
        except Exception:      # noqa: BLE001
            pass
        try:
            await query.message.answer(result.text)
        except Exception:      # noqa: BLE001
            logger.warning("[avatar] status reply failed", exc_info=True)


__all__ = [
    "avatar_router",
    "get_avatar_shop",
    "send_avatar_preview",
    "setup_avatar_shop",
]
