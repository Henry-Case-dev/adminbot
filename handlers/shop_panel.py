"""SHOP-NATIVE-PANEL — Telegram-адаптер нативной панели магазина.

Тонкий слой: только aiogram-клавиатуры, вызовы ``ShopPaymentService`` и
безопасное редактирование сообщений. Коммерческие расчёты и тексты живут в
``services.shop_panel``; здесь нет собственных цен, тарифов или reason codes.

Регистрация: ``setup_shop_panel(service)`` (или fallback на ``handlers.shop``)
+ ``shop_panel_router`` ДО legacy ``shop_router``, чтобы голый ``/shop``
открывал панель, а ``/shop buy`` продолжал работать по-старому.
"""
from __future__ import annotations

import logging
from typing import Any

from aiogram import F, Router, types
from aiogram.filters import Command
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from handlers.shop import get_shop_service
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_orders import (
    IllegalTransition,
    OrderStatus,
    OrderVersionConflict,
    RefundRequiredError,
)
from services.shop_service import PaymentConfigError, ShopPaymentService

logger = logging.getLogger(__name__)

shop_panel_router = Router(name="shop_panel")
_panel_service: ShopPaymentService | None = None
_sessions = panel.SessionStore()


class PanelUnavailable(Exception):
    """Магазин/каталог недоступен; текст уже человеческий."""


def setup_shop_panel(service: ShopPaymentService) -> None:
    global _panel_service
    _panel_service = service


def get_shop_panel_service() -> ShopPaymentService | None:
    return _panel_service or get_shop_service()


def reset_shop_panel_state() -> None:
    """Тестовый/сервисный сброс короткоживущих сессий."""
    _sessions.clear()


# ---------------------------------------------------------------------------
# filters
# ---------------------------------------------------------------------------
def _is_bare_shop(message: types.Message) -> bool:
    return panel.is_bare_shop_command(getattr(message, "text", None))


def _has_pending_session(message: types.Message) -> bool:
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        return False
    session = _sessions.peek(int(chat.id), int(user.id))
    if session is None:
        return False
    if session.stage not in ("awaiting_description", "awaiting_image"):
        return False
    text = getattr(message, "text", None)
    if isinstance(text, str) and text.startswith("/"):
        return False
    if session.stage == "awaiting_description":
        return bool(isinstance(text, str) and text.strip())
    return _extract_image_file_id(message) is not None


# ---------------------------------------------------------------------------
# command
# ---------------------------------------------------------------------------
@shop_panel_router.message(Command("shop"), _is_bare_shop)
async def shop_panel_command(message: types.Message) -> None:
    await open_shop_panel(message)


async def open_shop_panel(message: types.Message) -> None:
    """Опубликовать компактную панель; общий вход для /shop и legacy alias."""
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        await _reply(message, "Не удалось определить чат магазина.")
        return
    service = get_shop_panel_service()
    try:
        views = await _load_views(service, int(user.id), int(chat.id))
    except PanelUnavailable as exc:
        await _reply(message, str(exc))
        return
    view = panel.home_view(views, showcase_url=_showcase_url())
    try:
        await message.answer(view.text, parse_mode="HTML",
                             reply_markup=_keyboard(view))
    except Exception:      # noqa: BLE001
        logger.warning("[shop-panel] panel send failed", exc_info=True)


# ---------------------------------------------------------------------------
# callbacks
# ---------------------------------------------------------------------------
@shop_panel_router.callback_query(
    F.data.startswith(panel.PANEL_CALLBACK_PREFIX + ":"))
async def shop_panel_callback(callback: types.CallbackQuery) -> None:
    action = panel.parse_callback(getattr(callback, "data", None))
    user = getattr(callback, "from_user", None)
    message = getattr(callback, "message", None)
    chat = getattr(message, "chat", None) if message is not None else None
    if action is None or user is None or message is None or chat is None:
        await _answer(callback, "Кнопка устарела. Откройте /shop заново.",
                      alert=True)
        return
    service = get_shop_panel_service()
    if service is None:
        await _answer(callback, "Магазин временно недоступен.", alert=True)
        return
    user_id = int(user.id)
    chat_id = int(chat.id)
    try:
        if action.kind == "home":
            await _handle_home(callback, service, user_id, chat_id)
        elif action.kind == "product":
            await _handle_product(callback, service, user_id, chat_id,
                                  action.product_key)
        elif action.kind == "start":
            await _handle_start(callback, service, user_id, chat_id,
                                action.product_key, action.duration_seconds)
        elif action.kind == "confirm":
            await _handle_confirm(callback, service, user_id, chat_id,
                                  action.token)
        elif action.kind == "edit":
            await _handle_edit(callback, service, user_id, chat_id,
                               action.token)
        elif action.kind == "cancel_session":
            await _handle_cancel_session(callback, user_id, chat_id,
                                         action.token)
        elif action.kind == "status":
            await _handle_status(callback, service, user_id, chat_id,
                                 action.order_id)
        elif action.kind == "mine":
            await _handle_mine(callback, service, user_id)
        elif action.kind == "active":
            await _handle_active(callback, service, user_id)
        elif action.kind == "cancel_order":
            await _handle_cancel_order(callback, service, user_id, chat_id,
                                       action.order_id)
        elif action.kind == "close":
            await _handle_close(callback)
        else:
            await _answer(callback, "Кнопка устарела. Откройте /shop заново.",
                          alert=True)
    except PanelUnavailable as exc:
        await _answer(callback, str(exc), alert=True)
    except Exception:      # noqa: BLE001 — не оставляем callback без ответа
        logger.warning("[shop-panel] callback failed | kind=%s",
                       getattr(action, "kind", "?"), exc_info=True)
        await _answer(callback, "Не получилось. Попробуйте ещё раз.",
                      alert=True)


async def _handle_home(callback, service, user_id: int, chat_id: int) -> None:
    views = await _load_views(service, user_id, chat_id)
    view = panel.home_view(views, showcase_url=_showcase_url())
    await _edit_message(callback.message, view)
    await _answer(callback)


async def _handle_product(callback, service, user_id: int, chat_id: int,
                          key: ProductKey | None) -> None:
    if key is None:
        await _answer(callback, "Товар не найден. Откройте /shop заново.",
                      alert=True)
        return
    views = await _load_views(service, user_id, chat_id)
    view = next((item for item in views if item.product.key is key), None)
    if view is None:
        await _answer(callback, "Товар не найден. Откройте /shop заново.",
                      alert=True)
        return
    await _edit_message(callback.message, panel.product_view(view))
    await _answer(callback)


async def _handle_start(callback, service, user_id: int, chat_id: int,
                        key: ProductKey | None,
                        duration_seconds: int | None) -> None:
    if key is None:
        await _answer(callback, "Товар не найден. Откройте /shop заново.",
                      alert=True)
        return
    views = await _load_views(service, user_id, chat_id)
    view = next((item for item in views if item.product.key is key), None)
    if view is None:
        await _answer(callback, "Товар не найден. Откройте /shop заново.",
                      alert=True)
        return
    reason = panel.unavailable_reason(view)
    if reason is not None:
        await _answer(callback, f"Услуга временно недоступна: {reason}.",
                      alert=True)
        return
    offers = [offer for offer in view.offers if offer.price_xtr is not None]
    if duration_seconds is None:
        chosen = next((offer for offer in offers if offer.can_purchase),
                      offers[0] if offers else None)
        duration_seconds = chosen.duration_seconds if chosen else None
    if (duration_seconds is None
            or not any(offer.duration_seconds == duration_seconds
                       for offer in offers)):
        await _answer(callback, "Этот тариф больше недоступен. "
                                "Откройте карточку заново.", alert=True)
        return
    existing = _sessions.get(chat_id, user_id)
    if existing is not None:
        if existing.stage == "submitting":
            await _answer(callback, "Уже оформляю заказ.")
            return
        if (existing.product_key is key
                and existing.duration_seconds == int(duration_seconds)
                and existing.stage != "done"):
            await _answer(callback, "Оформление уже открыто. Продолжите "
                                    "в сообщении выше.")
            return
    if key in panel.SEMANTIC_PRODUCTS:
        stage = "awaiting_description"
    elif panel.needs_image(key):
        stage = "awaiting_image"
    else:
        stage = "preview"
    session = _sessions.create(
        chat_id=chat_id, user_id=user_id, product_key=key,
        duration_seconds=int(duration_seconds), stage=stage,
        panel_message_id=getattr(callback.message, "message_id", None))
    if stage == "preview":
        ok = await _render_session_preview(callback, session, mention=False)
    else:
        ok = await _send_session_message(
            callback, session, panel.prompt_view(session), mention=True)
    if not ok:
        _sessions.pop(chat_id, user_id)
        await _answer(callback, "Не удалось открыть оформление. "
                                "Попробуйте ещё раз.", alert=True)
        return
    await _answer(callback)


# ---------------------------------------------------------------------------
# free-text / image collection
# ---------------------------------------------------------------------------
@shop_panel_router.message(_has_pending_session)
async def shop_panel_pending_input(message: types.Message) -> None:
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        return
    user_id = int(user.id)
    chat_id = int(chat.id)
    session = _sessions.get(chat_id, user_id)
    if session is None:
        return
    if session.stage == "awaiting_description":
        text = (getattr(message, "text", None) or "").strip()
        if not text:
            return
        session.description = text
        session.stage = "preview"
        await _render_session_preview(message, session, mention=False)
        return
    if session.stage == "awaiting_image":
        file_id = _extract_image_file_id(message)
        if not file_id:
            await _edit_session_message(message, session,
                                        panel.prompt_view(session))
            return
        session.image_file_id = file_id
        session.stage = "preview"
        await _render_session_preview(message, session, mention=False)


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
# session actions
# ---------------------------------------------------------------------------
async def _handle_confirm(callback, service, user_id: int, chat_id: int,
                          token: str | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление устарело. Откройте /shop заново.",
                      alert=True)
        return
    if session.stage == "submitting":
        await _answer(callback, "Уже оформляю заказ.")
        return
    if session.stage == "done":
        await _answer(callback, "Заказ уже оформлен. Откройте «Мои покупки».",
                      alert=True)
        return
    if session.stage == "awaiting_image":
        await _answer(callback, "Сначала пришлите изображение.")
        return
    if session.stage == "awaiting_description":
        await _answer(callback, "Сначала опишите действие обычным сообщением.")
        return
    if session.stage != "preview":
        await _answer(callback, "Оформление устарело. Откройте /shop заново.",
                      alert=True)
        return
    if session.product_key in panel.SEMANTIC_PRODUCTS and not session.description:
        await _answer(callback, "Сначала опишите действие обычным сообщением.")
        return
    if session.product_key is ProductKey.AVATAR and not session.image_file_id:
        await _answer(callback, "Сначала пришлите изображение.")
        return
    view, offer, error = await panel.preview_for_session(service, session)
    if error is not None:
        await _edit_session_message(callback.bot, session,
                                    panel.unavailable_session_view(session,
                                                                   error))
        await _answer(callback, error, alert=True)
        return
    if offer is None or view is None:
        await _answer(callback, "Услуга временно недоступна. "
                                "Звёзды не списаны.", alert=True)
        return
    session.stage = "submitting"
    session.duration_seconds = int(offer.duration_seconds)
    try:
        result = await service.start_purchase(
            session.product_key,
            user_id=user_id, chat_id=chat_id,
            duration_seconds=session.duration_seconds,
            target=panel.session_target(session))
    except Exception as exc:      # noqa: BLE001 — no stack trace to chat
        session.stage = "preview"
        message = panel.checkout_error_text(exc)
        retry_view, _, _ = await panel.preview_for_session(service, session)
        if retry_view is not None:
            retry_view = panel.with_notice(retry_view, message)
        else:
            retry_view = panel.unavailable_session_view(session, message)
        await _edit_session_message(callback.bot, session, retry_view)
        await _answer(callback, message, alert=True)
        return
    session.stage = "done"
    session.order_id = result.order.order_id
    await _edit_session_message(callback.bot, session,
                                panel.purchase_view(result))
    await _answer(callback)


async def _handle_edit(callback, service, user_id: int, chat_id: int,
                       token: str | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление устарело. Откройте /shop заново.",
                      alert=True)
        return
    if session.stage == "done":
        await _answer(callback, "Заказ уже оформлен. Откройте «Мои покупки».",
                      alert=True)
        return
    session.stage = ("awaiting_image"
                     if session.product_key is ProductKey.AVATAR
                     else "awaiting_description")
    await _edit_session_message(callback.bot, session,
                                panel.prompt_view(session))
    await _answer(callback)


async def _handle_cancel_session(callback, user_id: int, chat_id: int,
                                 token: str | None) -> None:
    session = _sessions.by_token(token or "", chat_id, user_id)
    if session is None:
        await _answer(callback, "Оформление уже отменено.")
        return
    _sessions.pop(chat_id, user_id)
    await _edit_session_message(callback.bot, session,
                                panel.cancelled_session_view())
    await _answer(callback)


# ---------------------------------------------------------------------------
# personal surfaces
# ---------------------------------------------------------------------------
def _owned_order(service: ShopPaymentService, order_id: str | None,
                 user_id: int, chat_id: int):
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
    # Личная поверхность (ЛС покупателя) допустима без принудительного
    # перехода в неё; групповая проверка остаётся строгой.
    if (allowed and int(chat_id) not in allowed
            and int(chat_id) != int(user_id)):
        return None
    return order


async def _handle_status(callback, service, user_id: int, chat_id: int,
                         order_id: str | None) -> None:
    order = _owned_order(service, order_id, user_id, chat_id)
    if order is None:
        await _answer(callback, "Заказ не найден.", alert=True)
        return
    text = panel.status_text(order)
    if order.status is OrderStatus.AWAITING_PAYMENT:
        text += " Счёт можно оплатить в этом чате."
    await _answer(callback, text, alert=True)


async def _handle_mine(callback, service, user_id: int) -> None:
    try:
        orders = service.orders.list_by_user(int(user_id))
    except Exception:      # noqa: BLE001
        await _answer(callback, "Не удалось получить покупки. Попробуйте позже.",
                      alert=True)
        return
    text = panel.purchases_text(orders)
    if await _send_private(callback, panel.PanelView(text)):
        await _answer(callback)
    else:
        await _answer(callback, panel.alert_text(text), alert=True)


async def _handle_active(callback, service, user_id: int) -> None:
    try:
        orders = service.orders.list_by_user(int(user_id))
    except Exception:      # noqa: BLE001
        await _answer(callback, "Не удалось получить активные действия. "
                                "Попробуйте позже.", alert=True)
        return
    active = panel.active_orders(orders)
    if not active:
        await _answer(callback, "Активных действий пока нет.", alert=True)
        return
    view = panel.active_view(active)
    if await _send_private(callback, view):
        await _answer(callback)
    else:
        await _answer(callback, panel.alert_text(view.text), alert=True)


async def _handle_cancel_order(callback, service, user_id: int, chat_id: int,
                               order_id: str | None) -> None:
    order = _owned_order(service, order_id, user_id, chat_id)
    if order is None:
        await _answer(callback, "Заказ не найден.", alert=True)
        return
    if not panel.cancellable(order):
        if order.has_payment_fact:
            await _answer(callback, "Оплаченный заказ нельзя отменить "
                                    "кнопкой. Напишите /paysupport — проверим "
                                    "возврат.", alert=True)
        else:
            await _answer(callback, panel.status_text(order), alert=True)
        return
    try:
        service.orders.cancel(
            order.order_id, expected_version=order.version,
            idempotency_key=f"panel-cancel:{order.order_id}:{order.version}",
            reason="buyer_cancelled_from_panel")
    except RefundRequiredError:
        await _answer(callback, "Оплаченный заказ нельзя отменить кнопкой. "
                                "Напишите /paysupport — проверим возврат.",
                      alert=True)
        return
    except (IllegalTransition, OrderVersionConflict):
        await _answer(callback, "Заказ уже изменился. Откройте «Активные "
                                "действия» заново.", alert=True)
        return
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-panel] cancel failed", exc_info=True)
        await _answer(callback, panel.checkout_error_text(exc), alert=True)
        return
    await _answer(callback, "Отменено.")
    try:
        orders = service.orders.list_by_user(int(user_id))
        view = panel.active_view(panel.active_orders(orders))
        await _edit_message(callback.message, view)
    except Exception:      # noqa: BLE001 — подтверждение уже отправлено
        logger.warning("[shop-panel] active list refresh failed", exc_info=True)


async def _handle_close(callback) -> None:
    try:
        await callback.message.delete()
    except Exception:      # noqa: BLE001 — старое/недоступное сообщение
        try:
            await callback.message.edit_text(panel.close_view().text)
        except Exception:      # noqa: BLE001
            logger.warning("[shop-panel] close failed", exc_info=True)
    await _answer(callback)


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
                               "Попробуйте позже.") from exc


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


async def _edit_message(message, view: panel.PanelView) -> bool:
    if message is None:
        return False
    try:
        await message.edit_text(view.text, parse_mode="HTML",
                                reply_markup=_keyboard(view))
        return True
    except Exception as exc:      # noqa: BLE001
        if "message is not modified" in str(exc).lower():
            return True
        logger.warning("[shop-panel] panel edit failed", exc_info=True)
        try:
            await message.answer(view.text, parse_mode="HTML",
                                 reply_markup=_keyboard(view))
            return True
        except Exception:      # noqa: BLE001
            logger.warning("[shop-panel] panel resend failed", exc_info=True)
            return False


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


async def _send_session_message(callback, session: panel.PanelSession,
                                view: panel.PanelView, *,
                                mention: bool) -> bool:
    bot = _bot_of(callback)
    if bot is None:
        return False
    text = (_mention(getattr(callback, "from_user", None)) + view.text
            if mention else view.text)
    kwargs: dict[str, Any] = {
        "chat_id": session.chat_id, "text": text, "parse_mode": "HTML",
    }
    keyboard = _keyboard(view)
    if keyboard is not None:
        kwargs["reply_markup"] = keyboard
    if session.panel_message_id:
        kwargs["reply_to_message_id"] = session.panel_message_id
    try:
        sent = await bot.send_message(**kwargs)
    except Exception:      # noqa: BLE001 — reply мог устареть
        kwargs.pop("reply_to_message_id", None)
        try:
            sent = await bot.send_message(**kwargs)
        except Exception:      # noqa: BLE001
            logger.warning("[shop-panel] checkout message failed",
                           exc_info=True)
            return False
    session.session_message_id = getattr(sent, "message_id", None)
    return True


async def _edit_session_message(target, session: panel.PanelSession,
                                view: panel.PanelView) -> bool:
    bot = _bot_of(target)
    if bot is None:
        return False
    if session.session_message_id is None:
        fake = _SimpleSource(bot, session.chat_id)
        return await _send_session_message(fake, session, view, mention=False)
    kwargs: dict[str, Any] = {
        "chat_id": session.chat_id, "message_id": session.session_message_id,
        "text": view.text, "parse_mode": "HTML",
    }
    keyboard = _keyboard(view)
    if keyboard is not None:
        kwargs["reply_markup"] = keyboard
    try:
        await bot.edit_message_text(**kwargs)
        return True
    except Exception as exc:      # noqa: BLE001
        if "message is not modified" in str(exc).lower():
            return True
        logger.warning("[shop-panel] checkout edit failed", exc_info=True)
        fake = _SimpleSource(bot, session.chat_id)
        return await _send_session_message(fake, session, view, mention=False)


class _SimpleSource:
    """Минимальный источник bot/from_user для переиспользования отправки."""

    def __init__(self, bot, chat_id: int):
        self.bot = bot
        self.from_user = None
        self.message = None
        self.chat_id = chat_id


async def _render_session_preview(target, session: panel.PanelSession, *,
                                  mention: bool) -> bool:
    service = get_shop_panel_service()
    if service is None:
        return await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session, "магазин недоступен"))
    try:
        view, offer, error = await panel.preview_for_session(service, session)
    except PaymentConfigError:
        return await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session,
                                           "платёжная система не настроена"))
    except Exception:      # noqa: BLE001
        logger.warning("[shop-panel] preview failed", exc_info=True)
        return await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session,
                                           "не удалось проверить условия"))
    if error is not None or view is None:
        return await _edit_session_message(
            target, session,
            panel.unavailable_session_view(session, error or "товар недоступен"))
    if offer is not None:
        session.duration_seconds = int(offer.duration_seconds)
    return await _edit_session_message(target, session, view)


async def _send_private(callback, view: panel.PanelView) -> bool:
    bot = _bot_of(callback)
    user = getattr(callback, "from_user", None)
    if bot is None or user is None:
        return False
    kwargs: dict[str, Any] = {
        "chat_id": int(user.id), "text": view.text, "parse_mode": "HTML",
    }
    keyboard = _keyboard(view)
    if keyboard is not None:
        kwargs["reply_markup"] = keyboard
    try:
        await bot.send_message(**kwargs)
        return True
    except Exception:      # noqa: BLE001 — ЛС не открыта/бот заблокирован
        logger.info("[shop-panel] private surface unavailable")
        return False


async def _answer(callback, text: str | None = None, *,
                  alert: bool = False) -> None:
    try:
        if text is None:
            await callback.answer()
        else:
            await callback.answer(text, show_alert=alert)
    except Exception:      # noqa: BLE001 — Telegram мог уже закрыть callback
        logger.warning("[shop-panel] callback answer failed", exc_info=True)


async def _reply(message: types.Message, text: str) -> None:
    try:
        await message.answer(text)
    except Exception:      # noqa: BLE001
        logger.warning("[shop-panel] reply failed", exc_info=True)


def _showcase_url() -> str | None:
    """Компактная витрина Mini App.

    В текущей поставке отдельный рабочий shop-Mini-App URL не сконфигурирован;
    кнопка «Открыть витрину ↗» не показывается, чтобы не вести в тяжёлую
    админку или нерабочую ссылку. Значение подключается снаружи, когда
    витрина реально появится.
    """
    return None


__all__ = [
    "PanelUnavailable",
    "get_shop_panel_service",
    "open_shop_panel",
    "reset_shop_panel_state",
    "setup_shop_panel",
    "shop_panel_router",
]
