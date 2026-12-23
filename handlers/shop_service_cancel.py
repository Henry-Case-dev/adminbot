"""SHOP-CANCEL-INTENT-01: structured stop of an already-bought active service.

The model's L1 plan carries ``service_action`` (``start``/``cancel``) for a
``managed_service`` request. This module is the post-L1 execution seam for
``cancel``: it reuses the existing buyer-owned order lookup and the same
``PersonalityEffect``/``TaskEffect`` cancel seam as the panel's
``ACTIVE_SESSION_CANCELLED_REASON`` stop, then records the session stop through
``orders.cancel_active_session``. There is no second semantic classifier and no
phrase table here: the input is the validated plan, and ownership/state checks
are deterministic.

``start`` keeps the existing ``handlers.shop_panel.execute_service_request``
checkout unchanged.
"""
from __future__ import annotations

import asyncio
import logging

from services import shop_catalog as catalog
from services import shop_panel as panel
from services.direct_l1 import (
    CANCEL_TARGET_FREE,
    REQUEST_KIND_MANAGED_SERVICE,
    SERVICE_ACTION_CANCEL,
    SERVICE_ACTION_START,
)
from services.shop_catalog import ProductKey
from services.shop_orders import (
    ACTIVE_SESSION_CANCELLED_REASON,
    IllegalTransition,
    OrderStatus,
    OrderVersionConflict,
    active_session_cancelled,
)

logger = logging.getLogger(__name__)

_PRODUCT_LABELS = {
    ProductKey.PERSONALITY: "смена личности",
    ProductKey.TASK: "поручение",
    ProductKey.MODERATION: "модерация",
}


def _plan_action(plan) -> str:
    value = str(getattr(plan, "service_action", "") or "").strip().lower()
    return value or SERVICE_ACTION_START


def _plan_product(plan) -> ProductKey | None:
    try:
        product = ProductKey(str(getattr(plan, "service_id", "") or ""))
    except (TypeError, ValueError):
        return None
    return product if product.value in catalog.NATURAL_PRODUCT_VALUES else None


def _effect_for(product: ProductKey):
    """Same per-product effect seam the panel uses; never a second path."""
    module = None
    if product is ProductKey.PERSONALITY:
        from services import shop_personality_effect as module
    elif product is ProductKey.TASK:
        from services import shop_task_effect as module
    elif product is ProductKey.MODERATION:
        from services import shop_moderation_effect as module
    if module is None:
        return None
    try:
        return module.default_effect()
    except Exception:      # noqa: BLE001 — effect not wired
        logger.info("[shop-cancel] effect lookup failed", exc_info=True)
        return None


def _owned_orders(service, user_id: int, product: ProductKey,
                  chat_id: int, target) -> list:
    if getattr(target, "kind", None) == CANCEL_TARGET_FREE:
        return []
    order_id = getattr(target, "order_id", "")
    orders = service.orders.list_by_user(int(user_id))
    return [order for order in orders
            if order.product_key is product and order.buyer_user_id == user_id
            and order.chat_id == chat_id
            and (not order_id or order.order_id == order_id)]


async def _pick_order(orders, effect, obligation_id=""):
    """Never guess between multiple active tasks in the same chat."""
    ordered = sorted(orders, key=lambda item: item.updated_at, reverse=True)
    scope = {"obligation_id": obligation_id} if obligation_id else {}
    selected = None
    for order in ordered:
        pending = (order.product_key is ProductKey.TASK
                   and order.status is OrderStatus.EXECUTING)
        if ((order.status is OrderStatus.DELIVERED or pending)
                and not active_session_cancelled(order)):
            live = await effect.session_live(order, **scope)
            if not isinstance(live, bool):
                raise ValueError("unknown service activity")
            if not live:
                continue
            if selected is not None:
                return None, True
            selected = order
    if selected is not None or obligation_id:
        return selected, selected is not None
    for order in ordered:
        if active_session_cancelled(order):
            return order, False
    for order in ordered:
        if order.status is OrderStatus.DELIVERED:
            return order, False
    return (ordered[0], False) if ordered else (None, False)


async def _record_stop(service, order) -> bool:
    """Paid pending directives are reconciled by the worker after cancellation."""
    latest = order
    try:
        getter = getattr(service.orders.store, "get", None)
        if callable(getter):
            current = getter(order.order_id)
            if current is not None:
                latest = current
    except Exception:      # noqa: BLE001 — use the read snapshot
        pass
    if active_session_cancelled(latest):
        return True
    try:
        if latest.status is OrderStatus.EXECUTING:
            if not latest.has_payment_fact:
                await asyncio.to_thread(
                    service.orders.cancel,
                    latest.order_id, expected_version=latest.version,
                    idempotency_key=f"direct-stop:{latest.order_id}:{latest.version}",
                    reason="buyer_cancelled_from_chat")
            return True
        await asyncio.to_thread(
            service.orders.cancel_active_session,
            latest.order_id, expected_version=latest.version,
            idempotency_key=(
                f"direct-stop:{latest.order_id}:{latest.version}"),
            reason=ACTIVE_SESSION_CANCELLED_REASON)
        return True
    except OrderVersionConflict:
        # A concurrent cancel won the CAS; re-read and treat the committed
        # marker as success. No second order and no second effect call.
        try:
            current = service.orders.store.get(latest.order_id)
        except Exception:      # noqa: BLE001
            current = None
        return bool(current is not None and active_session_cancelled(current))
    except IllegalTransition:
        return bool(active_session_cancelled(latest))
    except Exception:      # noqa: BLE001
        logger.warning("[shop-cancel] active-session record failed | "
                       "order=%s", getattr(latest, "order_id", "?"),
                       exc_info=True)
        return False


async def _reply(message, text: str) -> None:
    try:
        try:
            from services import prompt_composer as _pc
            protected = tuple(getattr(text, "protected", ()) or ())
            if "/paysupport" in str(text):
                # Server outcome plus the support command is one exact
                # deterministic record, even when a caller passed only
                # partial ProtectedText spans.
                protected = (str(text),)
            text = await _pc.authorial_template(
                chat_id=getattr(getattr(message, "chat", None), "id", None),
                template=text,
                instruction=("Передай короткую реплику об остановке услуги "
                             "в действующей роли, сохранив факты: название "
                             "услуги и что именно выполнено или не выполнено."),
                situation=str(text), protected=protected)
        except Exception:
            pass
        from handlers.shop_panel import _bot_of, _reply as _personal_reply
        if getattr(message, "from_user", None) is None \
                or _bot_of(message) is None:
            # Minimal test doubles without transport still receive the exact
            # (already voiced) status text.
            await message.answer(text)
        else:
            await _personal_reply(message, text)
    except Exception:      # noqa: BLE001
        logger.warning("[shop-cancel] reply failed", exc_info=True)


async def cancel_active_service(plan, message) -> bool:
    """Execute the model's ``service_action=cancel`` plan.

    Returns True when this turn is handled (including the honest "nothing to
    stop" answer). It never creates a draft, order or invoice.
    """
    from handlers.shop_panel import get_shop_panel_service

    service = get_shop_panel_service()
    if service is None:
        await _reply(message, "Сервис услуг сейчас недоступен.")
        return True
    product = _plan_product(plan)
    if product is None:
        await _reply(message, "Не понял, какую услугу остановить. "
                              "Назови её.")
        return True
    label = _PRODUCT_LABELS.get(product)
    if label is None:
        # Cancelling a non-session product (moderation vote, image pack) is
        # not this seam. Do not start or buy anything.
        await _reply(message, "Сейчас нечего останавливать: эта услуга не "
                              "является активной сессией.")
        return True
    user = getattr(message, "from_user", None)
    chat = getattr(message, "chat", None)
    if user is None or chat is None:
        return False
    user_id = int(user.id)
    target = getattr(plan, "cancel_target", None)
    absent = ("Активного поручения сейчас нет." if product is ProductKey.TASK
              else f"Активной {label} сейчас нет.")
    unavailable = "Не удалось проверить активные услуги. Попробуй позже."
    try:
        orders = _owned_orders(service, user_id, product, int(chat.id), target)
        if not orders:
            await _reply(message, absent)
            return True
        effect = _effect_for(product)
        if effect is None:
            await _reply(message, unavailable)
            return True
        order, live = await _pick_order(
            orders, effect, getattr(target, "obligation_id", ""))
    except Exception:      # noqa: BLE001 — partial results cannot identify a unique order
        logger.warning("[shop-cancel] activity lookup failed | user=%s",
                       user_id, exc_info=True)
        await _reply(message, unavailable)
        return True
    if order is None and live:
        await _reply(message, "Уточни, какое действие остановить.")
        return True
    stopped_word = "остановлено" if product is ProductKey.TASK else "остановлена"
    if not live and order is not None and active_session_cancelled(order):
        await _reply(message, f"{label.capitalize()} уже {stopped_word}.")
        return True
    if not live:
        await _reply(message, absent)
        return True
    try:
        stopped = bool(await effect.cancel(
            order, actor_user_id=user_id, actor_source="direct_chat",
            reason=ACTIVE_SESSION_CANCELLED_REASON))
    except Exception:      # noqa: BLE001 — no stack trace to chat
        logger.warning("[shop-cancel] effect cancel failed | order=%s",
                       getattr(order, "order_id", "?"), exc_info=True)
        stopped = False
    if not stopped:
        await _reply(message, "Не удалось остановить действие. "
                              "Попробуй позже.")
        return True
    if not await _record_stop(service, order):
        from services.prompt_composer import ProtectedText
        _update_failed = (
            "Действие остановлено, но заказ не удалось обновить. "
            "Напиши /paysupport.")
        await _reply(message, ProtectedText(
            _update_failed, protected=(_update_failed,)))
        return True
    logger.info("[shop-cancel] stopped | user=%s | product=%s | order=%s",
                user_id, product.value, getattr(order, "order_id", "?"))
    await _reply(message, f"{label.capitalize()} {stopped_word}.")
    return True


async def execute_service_request(plan, message) -> bool:
    """Post-L1 dispatch: cancel uses this seam, start keeps checkout."""
    if (str(getattr(plan, "request_kind", "") or "")
            == REQUEST_KIND_MANAGED_SERVICE
            and _plan_action(plan) == SERVICE_ACTION_CANCEL
            and not getattr(plan, 'pending_checkout_binding', None)):
        return await cancel_active_service(plan, message)
    from handlers.shop_panel import execute_service_request as _start
    return await _start(plan, message)


__all__ = ["cancel_active_service", "execute_service_request"]
