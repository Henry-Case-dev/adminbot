"""EPIC-LIVING-PERSONALITY v0.6 §3 — веб-витрина и checkout магазина.

Тонкий UI-адаптер над уже утверждённым денежным путём
(``services.shop_catalog`` / ``services.shop_service``). Здесь нет второго
платёжного механизма и нет собственных цен:

* каталог и тарифы читаются из ``ShopCatalog`` (missing price не становится 0);
* заказ/quote/checkout создаются существующим ``OrderService``;
* Stars-счёт создаётся существующим ``ShopPaymentService.create_invoice``;
* бесплатный/admin-запуск идёт через тот же ``authorize_free``;
* статус возврата берётся из durable-заказа и ledger, а не из клиентского
  «я оплатил»;
* без реального ``context_provider`` платный checkout остаётся закрытым и
  честно сообщает причину — фальшивого успеха нет.

RBAC: все маршруты требуют подписанный Telegram initData (``get_tma_user``);
админский раздел дополнительно требует глобального администратора. Чужие
заказы не отдаются: список фильтруется по buyer/плательщику, а detail без
прав возвращает маску-404 без суммы.
"""
from __future__ import annotations

import inspect
import logging
from dataclasses import replace
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from handlers.shop import get_shop_service
from services.shop_catalog import (
    AuthorizationSource,
    OfferContext,
    PriceState,
    ProductKey,
    ProductScope,
    ShopCatalog,
    ShopCatalogError,
    TARGET_REQUIRED_PRODUCTS,
    TARGET_SCOPED_PRODUCTS,
    UnavailableReason,
    ViewerContext,
    normalize_image_target,
    normalize_target_params,
)
from services.shop_orders import (
    FinancialState,
    Order,
    OrderStatus,
)
from web.api.deps import get_tma_user, requires_global_admin, user_is_global_admin

logger = logging.getLogger(__name__)

shop_router = APIRouter(prefix="/shop", tags=["shop"])

#: Заводские подписи причин недоступности. Держим их на сервере, чтобы UI не
#: придумывал собственную семантику; клиент показывает текст как есть.
_REASON_LABELS: dict[str, str] = {
    UnavailableReason.MODULE_DISABLED.value: "модуль магазина выключен",
    UnavailableReason.PRODUCT_DISABLED.value: "товар выключен владельцем",
    UnavailableReason.PRICE_MISSING.value: "цена не задана",
    UnavailableReason.INVALID_PRICE.value: "цена настроена некорректно",
    UnavailableReason.INVALID_SCOPE.value: "не выбран чат для товара",
    UnavailableReason.INVALID_DURATION.value: "недопустимый срок",
    UnavailableReason.INVALID_TIER.value: "тариф не выбран",
    UnavailableReason.DIRECTIVE_NOT_ALLOWED.value: "недопустимая директива",
    UnavailableReason.NOT_PERMITTED.value: "нет прав на этот товар",
    UnavailableReason.SLOT_OCCUPIED.value: "слот занят",
    UnavailableReason.TARGET_UNAVAILABLE.value: "не выбрана или недоступна цель",
    UnavailableReason.EXECUTOR_UNAVAILABLE.value: "исполнение сейчас недоступно",
    UnavailableReason.VOTE_UNAVAILABLE.value: "голосование сейчас недоступно",
}

_STATUS_LABELS: dict[str, str] = {
    "paid": "Оплачено",
    "authorized_unpaid": "Запуск подтверждён без оплаты",
    "refund_pending": "Возврат Stars ожидает выполнения",
    "refund_confirmed": "Возврат Stars подтверждён",
    "attention": "Требует внимания поддержки",
    "awaiting_payment": "Ожидает оплаты",
    "cancelled": "Отменено",
    "refunded": "Возвращено",
    "delivered": "Выполнено",
    "failed": "Ошибка исполнения",
    "executing": "Выполняется",
    "vote_open": "Идёт голосование",
    "vote_rejected": "Голосование отклонено",
    "vote_failed": "Ошибка исполнения",
    "vote_cancelled": "Отменено",
    "vote_executed": "Выполнено",
    "vote_expired": "Срок роли истёк",
}

_STATUS_TONES: dict[str, str] = {
    "paid": "ok",
    "authorized_unpaid": "ok",
    "refund_confirmed": "ok",
    "refunded": "ok",
    "delivered": "ok",
    "refund_pending": "warn",
    "awaiting_payment": "warn",
    "attention": "err",
    "failed": "err",
    "cancelled": "muted",
    "executing": "info",
    "vote_open": "info",
    "vote_rejected": "warn",
    "vote_failed": "err",
    "vote_cancelled": "muted",
    "vote_executed": "ok",
    "vote_expired": "muted",
}

_CHECKOUT_CLOSED_MESSAGES: dict[str, str] = {
    "service_unavailable": (
        "Магазин временно недоступен на сервере. Stars не списывались."),
    "context_provider_missing": (
        "Платная покупка пока недоступна: сервер ещё не подключил реальную "
        "проверку слота, прав, цели и исполнения. Stars не списывались."),
    "secret_missing": (
        "Оплата Stars временно недоступна: на сервере не настроен секрет "
        "счёта. Бесплатные товары доступны, Stars не списывались."),
    "no_price": "У товара не задана цена — оплата не создаётся.",
}


class CheckoutRequest(BaseModel):
    product_key: str = Field(min_length=1, max_length=64)
    duration_seconds: int | None = Field(default=None, ge=0)
    #: Явная цель для moderation/vote. Сервер принимает только безопасные
    #: JSON-примитивы и обязан сверить chat_id с контекстом заказа.
    target: dict[str, Any] | None = None
    #: user — обычный пользователь (без admin bypass); admin — проверенный
    #: глобальный admin bypass (Stars не списываются).
    kind: str = Field(default="user", pattern="^(user|admin)$")


def _catalog_for(service: Any) -> ShopCatalog:
    catalog = getattr(service, "catalog", None) if service is not None else None
    return catalog if isinstance(catalog, ShopCatalog) else ShopCatalog()


def _chat_id_or_none(raw: str | None) -> int | None:
    if raw is None:
        return None
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return None
    return value if value != 0 else None


def _configured_price_is_paid(service: Any, product_key: str,
                              duration_seconds: int | None) -> bool:
    """Есть ли у товара ДО создания заказа реальная цена > 0.

    Нужно только для fail-fast гейта отсутствующего секрета: платный путь
    без `SHOP_PAYLOAD_SECRET` должен ответить `secret_missing`, не оставляя
    draft/quote-строк. Ошибки/unknown/absent цена → False (дальше решает
    обычная валидация каталога).
    """
    catalog = getattr(service, "catalog", None)
    if not isinstance(catalog, ShopCatalog):
        return False
    try:
        spec = catalog.get_spec(product_key)
        effective = catalog.effective(spec.key)
    except ShopCatalogError:
        return False
    if effective.price_state is not PriceState.CONFIGURED:
        return False
    if effective.has_tiers:
        duration = (duration_seconds if duration_seconds is not None
                    else effective.default_tier_duration)
        if duration is None:
            return False
        tier = effective.tier_for(int(duration))
        return bool(tier is not None and int(tier.price_xtr) > 0)
    return bool(effective.price_xtr is not None
                and int(effective.price_xtr) > 0)


def _is_global_admin(request: Request, user) -> bool:
    cache = getattr(request.app.state, "cache", None)
    if cache is None:
        return False
    try:
        return bool(user_is_global_admin(cache, int(user.id)))
    except Exception:      # noqa: BLE001 — RBAC unavailable = deny
        return False


def _viewer(user_id: int, *, admin_flag: bool,
            admin_bypass: bool) -> ViewerContext:
    # Обычная покупка админа НЕ включает bypass: has_global_bypass требует
    # одновременно титул и действующее ACL, а здесь ACL выставляется только
    # для явного admin-режима.
    return ViewerContext(
        user_id=int(user_id),
        is_global_admin=bool(admin_flag),
        global_admin_acl=bool(admin_flag and admin_bypass),
    )


async def _provider_context(service: Any, order: Order) -> OfferContext | None:
    provider = getattr(service, "context_provider", None)
    if provider is None:
        return None
    try:
        value = provider(order)
        if inspect.isawaitable(value):
            value = await value
    except Exception as exc:      # noqa: BLE001 — закрываем оплату, не врём
        logger.warning("[shop-web] context provider failed | order=%s | %s",
                       getattr(order, "order_id", "?"), exc.__class__.__name__)
        return None
    return value if isinstance(value, OfferContext) else None


def _checkout_state(service: Any) -> dict[str, Any]:
    """Честное состояние checkout: что реально можно начать сейчас."""
    if service is None:
        return {
            "state": "unavailable",
            "paid": False,
            "free": False,
            "admin_bypass": False,
            "reason": "service_unavailable",
            "message": _CHECKOUT_CLOSED_MESSAGES["service_unavailable"],
        }
    provider_ready = getattr(service, "context_provider", None) is not None
    secret_ready = getattr(service, "payload_secret", None) is not None
    if not provider_ready:
        return {
            "state": "closed",
            "paid": False,
            "free": False,
            "admin_bypass": False,
            "reason": "context_provider_missing",
            "message": _CHECKOUT_CLOSED_MESSAGES["context_provider_missing"],
        }
    if not secret_ready:
        return {
            "state": "partial",
            "paid": False,
            "free": True,
            "admin_bypass": True,
            "reason": "secret_missing",
            "message": _CHECKOUT_CLOSED_MESSAGES["secret_missing"],
        }
    return {
        "state": "open",
        "paid": True,
        "free": True,
        "admin_bypass": True,
        "reason": None,
        "message": "",
    }


def _price_label(effective) -> str:
    if effective.price_state is PriceState.MISSING:
        return "Цена не задана"
    if effective.price_state is PriceState.INVALID:
        return "Цена настроена некорректно"
    if effective.has_tiers:
        return "Выберите тариф"
    if effective.price_xtr == 0:
        return "Бесплатно"
    if effective.price_xtr is not None:
        return f"{effective.price_xtr} ★"
    return "Цена не задана"


def _product_availability(effective, spec, chat_id: int | None) -> dict[str, Any]:
    reasons: list[str] = []
    if not effective.enabled:
        reasons.append(UnavailableReason.PRODUCT_DISABLED.value)
    if effective.price_state is PriceState.MISSING:
        reasons.append(UnavailableReason.PRICE_MISSING.value)
    elif effective.price_state is PriceState.INVALID:
        reasons.append(UnavailableReason.INVALID_PRICE.value)
    if spec.scope is ProductScope.CHAT and chat_id is None:
        reasons.append(UnavailableReason.INVALID_SCOPE.value)
    if UnavailableReason.PRICE_MISSING.value in reasons \
            or UnavailableReason.INVALID_PRICE.value in reasons:
        state = "not_configured"
    elif reasons:
        state = "unavailable"
    else:
        # Слот/права/цель/исполнитель проверяются сервером при оформлении.
        # Витрина не выдаёт это за уже подтверждённую доступность.
        state = "available"
    return {
        "state": state,
        "reasons": reasons,
        "reason_labels": [_REASON_LABELS.get(r, r) for r in reasons],
        "runtime_checked": False,
        "note": ("Финальную доступность слота, прав, цели и исполнения "
                 "проверит сервер при оформлении."),
    }


def _product_payload(effective, chat_id: int | None) -> dict[str, Any]:
    spec = effective.spec
    return {
        "key": spec.key.value,
        "title": spec.title,
        "summary": spec.summary,
        "scope": spec.scope.value,
        "scope_label": ("Во всех чатах" if spec.scope is ProductScope.GLOBAL
                        else "В выбранном чате"),
        "slot": spec.slot.value,
        "directives": [d.value for d in spec.allowed_directives],
        "min_duration_seconds": spec.min_duration_seconds,
        "max_duration_seconds": spec.max_duration_seconds,
        "default_duration_seconds": spec.default_duration_seconds,
        "requires_vote": bool(spec.requires_vote),
        # Цель нужна и sensitive-товарам (moderation/vote), и товару
        # генерации изображения (prompt). UI рендерит prompt-поле по
        # requires_prompt; серверная проверка остаётся авторитетной.
        "requires_target": spec.key in TARGET_REQUIRED_PRODUCTS,
        "requires_prompt": spec.key is ProductKey.IMAGE_GENERATION,
        "enabled": bool(effective.enabled),
        "price_state": effective.price_state.value,
        "price_xtr": (effective.price_xtr
                      if effective.price_state is PriceState.CONFIGURED
                      and not effective.has_tiers else None),
        "price_label": _price_label(effective),
        "has_tiers": bool(effective.has_tiers),
        "tiers": [
            {"duration_seconds": t.duration_seconds,
             "price_xtr": t.price_xtr,
             "label": t.label}
            for t in effective.tiers
        ],
        "default_tier_duration": effective.default_tier_duration,
        "availability": _product_availability(effective, spec, chat_id),
    }


def _catalog_payload(request: Request, user, chat_id: int | None) -> dict[str, Any]:
    service = get_shop_service()
    catalog = _catalog_for(service)
    admin_flag = _is_global_admin(request, user)
    products = [_product_payload(catalog.effective(spec.key), chat_id)
                for spec in catalog.products]
    return {
        "ok": True,
        "currency": "XTR",
        "chat_id": chat_id,
        "is_global_admin": admin_flag,
        "checkout": _checkout_state(service),
        "products": products,
    }


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class _LedgerUnavailable(RuntimeError):
    """Ledger read failed: order status/refund fact is not trustworthy."""


def _ledger_entries(service: Any, order_id: str) -> list[Any]:
    """Прочитать ledger-записи заказа.

    Отсутствие ledger-возможности у store (in-memory store в тестах) — это
    не ошибка чтения: состояние заказа остаётся авторитетным. А вот реальный
    сбой чтения нельзя выдавать за пустой список: иначе оплаченный заказ
    мог бы показаться обычным/без возврата.
    """
    store = getattr(getattr(service, "orders", None), "store", None)
    getter = getattr(store, "entries_for_order", None)
    if getter is None:
        return []
    try:
        return list(getter(order_id))
    except Exception as exc:      # noqa: BLE001 — превращаем в честный 503
        logger.warning("[shop-web] ledger read failed | order=%s | %s",
                       order_id, exc.__class__.__name__)
        raise _LedgerUnavailable(order_id) from exc


def _orders_unavailable(message: str) -> JSONResponse:
    """Честный отказ чтения покупок вместо falsy-пустого успеха."""
    return JSONResponse(
        status_code=503,
        content={
            "ok": False,
            "orders": [],
            "shop_available": False,
            "error": "orders_unavailable",
            "detail": message,
        },
    )


def _entry_kind(entry: Any) -> str:
    kind = getattr(entry, "kind", "")
    return getattr(kind, "value", str(kind))


def _vote_display_status(order: Order) -> str:
    """Статус голосования точнее generic-статуса executing/delivered."""
    if order.product_key not in (ProductKey.MODERATION,
                                 ProductKey.PERSONALITY_VOTE):
        return ""
    if order.status is OrderStatus.AWAITING_PAYMENT:
        return ""
    try:
        from handlers.shop_votes import get_shop_lifecycle
        lifecycle = get_shop_lifecycle()
        if lifecycle is None:
            return ""
        return str(lifecycle.vote_status_for_order(order.order_id) or "")
    except Exception:      # noqa: BLE001 — статус не должен ломать список
        return ""


def _refund_state(order: Order, entries: list[Any]) -> str:
    """Refund state из финансового состояния/ledger, не из display_status."""
    kinds = {_entry_kind(e) for e in entries}
    refund_states = {getattr(e, "refund_state", None) for e in entries}
    if (order.financial_state is FinancialState.REFUNDED
            or "refund_confirmed" in kinds
            or bool(order.refund is not None
                    and order.refund.confirmed_at is not None)):
        return "confirmed"
    if (order.financial_state is FinancialState.REFUND_ATTENTION
            or "refund_attention" in kinds
            or "attention" in refund_states):
        return "attention"
    if (order.financial_state is FinancialState.REFUND_PENDING
            or any(bool(getattr(e, "requires_refund", False))
                   and getattr(e, "refund_state", None) == "pending"
                   for e in entries)):
        return "pending"
    return "none"


def _order_display_status(order: Order, entries: list[Any]) -> str:
    vote_status = _vote_display_status(order)
    if vote_status:
        return vote_status
    kinds = {_entry_kind(e) for e in entries}
    refund_states = {getattr(e, "refund_state", None) for e in entries}
    confirmed = (
        "refund_confirmed" in kinds
        or order.financial_state is FinancialState.REFUNDED
        or bool(order.refund is not None
                and order.refund.confirmed_at is not None))
    attention = (
        order.financial_state is FinancialState.REFUND_ATTENTION
        or "refund_attention" in kinds
        or "attention" in refund_states)
    pending = (
        order.financial_state is FinancialState.REFUND_PENDING
        or any(bool(getattr(e, "requires_refund", False))
               and getattr(e, "refund_state", None) == "pending"
               for e in entries))
    if confirmed:
        return "refund_confirmed"
    if attention:
        return "attention"
    if pending:
        return "refund_pending"
    if order.status is OrderStatus.FAILED:
        return "attention"
    if order.status is OrderStatus.CANCELLED:
        return "cancelled"
    if order.status is OrderStatus.REFUNDED:
        return "refunded"
    if order.payment is not None or order.financial_state is FinancialState.STARS_PAID:
        return "paid"
    if order.financial_state in (FinancialState.ZERO_PRICE,
                                 FinancialState.ADMIN_BYPASS) \
            or order.status is OrderStatus.AUTHORIZED_UNPAID:
        return "authorized_unpaid"
    if order.status is OrderStatus.DELIVERED:
        return "paid" if order.payment is not None else "authorized_unpaid"
    if order.status is OrderStatus.AWAITING_PAYMENT:
        return "awaiting_payment"
    return order.status.value


def _order_amount(order: Order, entries: list[Any]) -> int | None:
    if order.payment is not None:
        return int(order.payment.amount_xtr)
    late = [
        int(e.amount_xtr) for e in entries
        if _entry_kind(e) in ("late_payment_credit", "unsolicited_payment",
                              "duplicate_charge")
        and int(getattr(e, "amount_xtr", 0) or 0) > 0
    ]
    if late:
        return late[0]
    quote = order.quote
    if (quote is not None
            and quote.authorization_source is AuthorizationSource.STARS
            and quote.actual_price_xtr > 0):
        return int(quote.actual_price_xtr)
    return None


async def _order_payload(service: Any, order: Order,
                         *, viewer_id: int,
                         viewer_is_admin: bool = False) -> dict[str, Any]:
    entries = _ledger_entries(service, order.order_id)
    status = _order_display_status(order, entries)
    quote = order.quote
    amount = _order_amount(order, entries)
    support_text = ""
    if service is not None:
        try:
            support_text = await service.paysupport_text(
                order_id=order.order_id,
                requesting_user_id=int(order.buyer_user_id))
        except Exception:      # noqa: BLE001 — статус не должен падать
            support_text = ""
    spec_title = None
    if service is not None:
        try:
            spec_title = service.catalog.get_spec(order.product_key).title
        except Exception:      # noqa: BLE001
            spec_title = None
    viewer_is_buyer = int(order.buyer_user_id) == int(viewer_id)
    viewer_is_payer = bool(
        order.payment is not None
        and int(order.payment.payer_user_id) == int(viewer_id))
    return {
        "order_id": order.order_id,
        "product_key": getattr(order.product_key, "value", str(order.product_key)),
        "product_title": spec_title,
        "scope": (quote.scope.value if quote is not None else None),
        "chat_id": order.chat_id,
        "status": order.status.value,
        "financial_state": order.financial_state.value,
        "display_status": status,
        "status_label": _STATUS_LABELS.get(status, status),
        "status_tone": _STATUS_TONES.get(status, "muted"),
        "amount_xtr": amount,
        "currency": "XTR" if amount is not None else None,
        # Сумму видит только покупатель/подтверждённый плательщик (или
        # глобальный admin в пределах своего контракта). Оба пути (list/detail)
        # уже отфильтрованы; флаг выводится из фактической связи, а не
        # захардкожен, чтобы UI не доверял ему слепо.
        "viewer_is_buyer": viewer_is_buyer,
        "viewer_is_payer": viewer_is_payer,
        "can_view_amount": bool(
            viewer_is_buyer or viewer_is_payer or viewer_is_admin),
        "is_free_authorization": bool(order.is_free_authorization),
        "duration_seconds": (quote.duration_seconds if quote is not None
                             else None),
        "tier_label": (quote.tier_label if quote is not None else None),
        "created_at": _iso(order.created_at),
        "updated_at": _iso(order.updated_at),
        "refund": {
            "state": _refund_state(order, entries),
            "amount_xtr": (order.refund.amount_xtr
                           if order.refund is not None else None),
        },
        "support": {
            "command": f"/paysupport {order.order_id}",
            "text": support_text,
            "hint": ("Отправьте команду боту в чате покупки. Сумму и статус "
                     "видит только покупатель или подтверждённый плательщик."),
        },
    }


def _order_visible_to(order: Order, entries: list[Any], user_id: int) -> bool:
    # Требование §3: веб-статус заказа — ТОЛЬКО покупателю. Платёж
    # подтверждённого плательщика при несовпадении с buyer остаётся в
    # поддержке бота (/paysupport), но не раскрывается здесь другому лицу.
    del entries      # сигнатура сохранена для будущих проверок/аудита
    return int(order.buyer_user_id) == int(user_id)


@shop_router.get("/catalog")
async def shop_catalog(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Витрина: реальные названия, описания, цены XTR, тарифы, доступность."""
    return _catalog_payload(request, user, _chat_id_or_none(x_chat_id))


def _cancel_draft(service: Any, draft: Order, reason: str) -> None:
    """Не оставлять ``draft``-заказ, если provider/quote не состоялись.

    Денег на этом этапе ещё нет; отмена — штатный переход DRAFT→CANCELLED.
    Ошибку cleanup логируем, но не подменяем ею исходную причину отказа.
    """
    try:
        current = service.orders.store.get(draft.order_id)
        if current is None or current.status is OrderStatus.CANCELLED:
            return
        service.orders.cancel(
            draft.order_id, expected_version=current.version,
            idempotency_key=f"web-cancel:{draft.order_id}:{reason}",
            reason=reason)
    except Exception as exc:      # noqa: BLE001 — cleanup best-effort
        logger.info("[shop-web] draft cleanup failed | order=%s | %s",
                    draft.order_id, exc.__class__.__name__)


async def _create_order_quote(
    service: Any,
    *,
    product_key: str,
    user_id: int,
    chat_id: int | None,
    duration_seconds: int | None,
    target: dict[str, Any] | None,
    admin_bypass: bool,
    admin_flag: bool,
) -> tuple[Order | None, str | None, dict[str, Any] | None]:
    """Создать draft + замороженный quote.

    Возвращает ``(order, error, extra)``; замороженный ``OfferContext``,
    которым проверялся quote, обязан использоваться и для invoice
    (pre-checkout повторяет те же факты слота/прав/цели/исполнителя).
    """
    catalog = service.catalog
    try:
        spec = catalog.get_spec(product_key)
    except ShopCatalogError:
        return None, "unknown_product", None
    effective = catalog.effective(spec.key)
    if effective.price_state is PriceState.MISSING:
        return None, "price_missing", None
    if effective.price_state is PriceState.INVALID:
        return None, "invalid_price", None
    if spec.scope is ProductScope.CHAT and chat_id is None:
        return None, "chat_required", None
    if spec.key in TARGET_REQUIRED_PRODUCTS and not target:
        if spec.key is ProductKey.IMAGE_GENERATION:
            return None, "prompt_required", None
        return None, "target_required", None
    normalized_target = None
    if target:
        if spec.key is ProductKey.IMAGE_GENERATION:
            # Prompt — свободный текст, а не 256-символьный typed param:
            # не обрезаем его искусственной квотой; сервер проверяет только
            # непустоту/минимальную осмысленность (MIN_IMAGE_PROMPT_CHARS).
            normalized_target = normalize_image_target(target, chat_id=chat_id)
            if normalized_target is None:
                return None, "prompt_invalid", None
        else:
            normalized_target = normalize_target_params(target, chat_id=chat_id)
            if normalized_target is None:
                return None, "target_invalid", None
            if chat_id is not None and "chat_id" not in normalized_target:
                normalized_target["chat_id"] = int(chat_id)

    try:
        draft = service.orders.create_draft(
            buyer_user_id=user_id, product_key=spec.key, chat_id=chat_id)
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-web] draft rejected | %s", exc.__class__.__name__)
        return None, "order_rejected", None

    context = await _provider_context(service, draft)
    if context is None:
        _cancel_draft(service, draft, "provider_unavailable")
        return None, "context_provider_missing", None
    if spec.scope is ProductScope.CHAT and (
            context.chat_id is None or int(context.chat_id) != int(chat_id)):
        _cancel_draft(service, draft, "scope_mismatch")
        return None, "context_scope_mismatch", None
    context = replace(
        context,
        viewer=_viewer(user_id, admin_flag=admin_flag,
                       admin_bypass=admin_bypass))
    if normalized_target is not None:
        # Не подменяем вердикт провайдера: если он говорит, что цель
        # недоступна, quote/evaluate отклонит продажу до оплаты. Мы лишь
        # добавляем типизированные params для grants. Флаг target_available
        # провайдера НЕ подменяем: если он говорит «цель недоступна», продажа
        # отклоняется до оплаты (image_generation проверяет сам prompt).
        context = replace(context, target=normalized_target)

    try:
        quoted = service.orders.freeze_quote(
            draft.order_id, context=context, expected_version=draft.version,
            idempotency_key=f"web-quote:{draft.order_id}",
            duration_seconds=duration_seconds)
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-web] quote rejected | %s | %s",
                    exc.__class__.__name__, str(exc)[:160])
        _cancel_draft(service, draft, "quote_rejected")
        return None, "offer_unavailable", {
            "detail": exc.__class__.__name__,
            "reasons": [r.value for r in getattr(exc, "reasons", ())],
            "context": context,
        }
    return quoted, None, {"context": context}


async def _checkout_response(service: Any, order: Order,
                             *, context: OfferContext,
                             admin_bypass: bool) -> dict[str, Any]:
    quote = order.quote
    if quote is None:
        return {"status": "offer_unavailable",
                "message": "Предложение не сформировано."}
    if quote.authorization_source is AuthorizationSource.STARS and not admin_bypass:
        try:
            result = await service.create_invoice(
                order.order_id, context=context,
                expected_version=order.version,
                idempotency_key=f"web-invoice:{order.order_id}")
        except Exception as exc:      # noqa: BLE001
            logger.info("[shop-web] invoice rejected | %s | %s",
                        exc.__class__.__name__, str(exc)[:160])
            reasons = [r.value for r in getattr(exc, "reasons", ())]
            labels = [_REASON_LABELS.get(r, r) for r in reasons]
            return {
                "status": "offer_unavailable",
                "order_id": order.order_id,
                "message": ("Счёт не создан: "
                            + (", ".join(labels) if labels
                               else "товар сейчас недоступен.")
                            + ". Stars не списывались."),
                "reasons": reasons,
            }
        invoice = result.invoice if isinstance(result.invoice, str) else None
        return {
            "status": "invoice_created",
            "order_id": result.order.order_id,
            "amount_xtr": int(result.amount_xtr),
            "currency": "XTR",
            "invoice_link": invoice,
            "message": ("Счёт создан на {amount} ★. Откройте его в Telegram и "
                        "подтвердите оплату.").format(amount=int(result.amount_xtr)),
        }
    try:
        awaiting = service.orders.begin_checkout(
            order.order_id, expected_version=order.version,
            idempotency_key=f"web-checkout:{order.order_id}")
        result = await service.authorize_free(
            awaiting.order_id, user_id=int(order.buyer_user_id),
            expected_version=awaiting.version,
            idempotency_key=f"web-authorize:{order.order_id}",
            admin_mode=admin_bypass)
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-web] free/admin rejected | %s | %s",
                    exc.__class__.__name__, str(exc)[:160])
        return {
            "status": "offer_unavailable",
            "order_id": order.order_id,
            "message": ("Запуск не подтверждён: " + str(exc)[:160]
                        + ". Stars не списывались."),
        }
    if admin_bypass:
        message = ("Admin-запуск подтверждён. Stars не списаны; покупка не "
                   "попадает в выручку.")
    else:
        message = "Бесплатный запуск подтверждён. Stars не списывались."
    if not result.enqueued:
        message += " Исполнение не поставлено в очередь — напишите в поддержку."
    return {
        "status": "authorized_unpaid",
        "order_id": result.order.order_id if result.order else awaiting.order_id,
        "amount_xtr": None,
        "currency": None,
        "authorization_source": (awaiting.quote.authorization_source.value
                                 if awaiting.quote else None),
        "enqueued": bool(result.enqueued),
        "message": message,
    }


@shop_router.post("/checkout")
async def shop_checkout(
    request: Request,
    body: CheckoutRequest,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Начать покупку. Никакого клиентского amount/price не принимается."""
    service = get_shop_service()
    if service is None:
        return {"status": "unavailable",
                "reason": "service_unavailable",
                "message": _CHECKOUT_CLOSED_MESSAGES["service_unavailable"]}
    state = _checkout_state(service)
    admin_flag = _is_global_admin(request, user)
    admin_bypass = body.kind == "admin"
    if body.product_key in {key.value for key in TARGET_SCOPED_PRODUCTS}:
        # §7.2: ручная форма с mute/kick/delete_message и числовыми id
        # заменена семантическим вводом; заказ здесь не создаётся.
        return {
            "status": "semantic_intake_required",
            "message": ("Опишите действие словами — тип действия и числовые "
                        "идентификаторы больше не нужны."),
            "endpoints": ["/api/shop/describe", "/api/shop/confirm",
                          "/api/shop/cancel"],
        }
    if admin_bypass and not admin_flag:
        raise HTTPException(status_code=403,
                            detail="admin bypass доступен только глобальному админу")
    if admin_bypass and not state["admin_bypass"]:
        return {"status": "closed", "reason": state["reason"],
                "message": state["message"]}
    if not admin_bypass and not state["paid"] and not state["free"]:
        return {"status": "closed", "reason": state["reason"],
                "message": state["message"]}
    if (not admin_bypass and not state["paid"]
            and _configured_price_is_paid(
                service, body.product_key, body.duration_seconds)):
        # Fail-fast: без секрета платный товар закрыт ДО создания заказа,
        # чтобы не оставлять draft/quote-строк и не изображать частичный путь.
        return {"status": "closed", "reason": "secret_missing",
                "message": _CHECKOUT_CLOSED_MESSAGES["secret_missing"]}

    chat_id = _chat_id_or_none(x_chat_id)
    order, error, extra = await _create_order_quote(
        service,
        product_key=body.product_key,
        user_id=int(user.id),
        chat_id=chat_id,
        duration_seconds=body.duration_seconds,
        target=body.target,
        admin_bypass=admin_bypass,
        admin_flag=admin_flag,
    )
    if error == "context_provider_missing":
        return {"status": "closed", "reason": "context_provider_missing",
                "message": _CHECKOUT_CLOSED_MESSAGES["context_provider_missing"]}
    if error == "price_missing":
        return {"status": "not_configured", "reason": "price_missing",
                "message": _CHECKOUT_CLOSED_MESSAGES["no_price"]}
    if error == "invalid_price":
        return {"status": "not_configured", "reason": "invalid_price",
                "message": "Цена товара настроена некорректно — покупка не создаётся."}
    if error == "chat_required":
        return {"status": "chat_required",
                "message": "Выберите чат: этот товар действует в конкретном чате."}
    if error == "target_required":
        return {"status": "target_required",
                "message": "Выберите цель действия (пользователь/сообщение или "
                           "предложение) перед покупкой."}
    if error == "target_invalid":
        return {"status": "target_invalid",
                "message": "Цель указана неверно или относится к другому чату."}
    if error == "prompt_required":
        return {"status": "target_required", "reason": "prompt_required",
                "message": "Опишите запрос для генерации изображения перед "
                           "покупкой."}
    if error == "prompt_invalid":
        return {"status": "target_invalid", "reason": "prompt_invalid",
                "message": "Запрос для генерации пустой или слишком короткий."}
    if error == "unknown_product":
        return {"status": "unknown_product", "message": "Товар не найден."}
    if error == "context_scope_mismatch":
        return {"status": "closed", "reason": "context_scope_mismatch",
                "message": "Сервер не подтвердил область заказа. Stars не списывались."}
    if error == "offer_unavailable":
        reasons = (extra or {}).get("reasons") or []
        labels = [_REASON_LABELS.get(r, r) for r in reasons]
        return {
            "status": "offer_unavailable",
            "message": ("Товар сейчас недоступен"
                        + (": " + ", ".join(labels) if labels else ".")),
            "reasons": reasons,
        }
    if error is not None or order is None:
        return {"status": "offer_unavailable",
                "message": "Не удалось начать покупку. Stars не списывались."}
    context = (extra or {}).get("context")
    if context is None:
        return {"status": "offer_unavailable",
                "message": "Сервер не передал контекст доступности. "
                           "Stars не списывались."}

    quote = order.quote
    price = quote.actual_price_xtr if quote is not None else None
    if (not admin_bypass and quote is not None
            and quote.authorization_source is AuthorizationSource.STARS
            and not state["paid"]):
        # Defense-in-depth (например, цена изменилась между pre-check и quote):
        # закрываем платный путь и убираем уже созданный draft/quote.
        _cancel_draft(service, order, "secret_missing")
        return {"status": "closed", "reason": "secret_missing",
                "message": _CHECKOUT_CLOSED_MESSAGES["secret_missing"]}
    response = await _checkout_response(service, order, context=context,
                                        admin_bypass=admin_bypass)
    response["list_price_xtr"] = (quote.list_price_xtr
                                  if quote is not None else None)
    response["actual_price_xtr"] = price
    response["tier_label"] = quote.tier_label if quote is not None else None
    response["duration_seconds"] = (quote.duration_seconds
                                    if quote is not None else None)
    return response


@shop_router.get("/orders")
async def shop_orders(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
) -> Any:
    """Только собственные заказы покупателя/плательщика; без чужих сумм.

    Если durable-store/ledger не читается, возвращаем честный 503, а не
    пустой успешный список: «покупок нет» и «статус неизвестен» — разные
    состояния.
    """
    service = get_shop_service()
    if service is None:
        return _orders_unavailable(
            "Магазин временно недоступен на сервере — статус покупок "
            "неизвестен.")
    try:
        orders = service.orders.store.list_by_user(int(user.id))
    except Exception as exc:      # noqa: BLE001 — не раскрываем внутренности
        logger.warning("[shop-web] orders read failed | %s",
                       exc.__class__.__name__)
        return _orders_unavailable(
            "Не удалось прочитать ваши покупки — статус покупок неизвестен. "
            "Повторите позже.")
    viewer_is_admin = _is_global_admin(request, user)
    try:
        payload = [await _order_payload(
            service, order, viewer_id=int(user.id),
            viewer_is_admin=viewer_is_admin) for order in orders]
    except _LedgerUnavailable:
        return _orders_unavailable(
            "Не удалось проверить статус возвратов — статус покупок "
            "неизвестен. Повторите позже.")
    payload.sort(key=lambda o: (o.get("created_at") or "", o.get("order_id") or ""),
                 reverse=True)
    return {"ok": True, "orders": payload, "shop_available": True}


@shop_router.get("/orders/{order_id}")
async def shop_order_detail(
    order_id: str,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
) -> dict[str, Any]:
    """Деталь заказа только покупателю/плательщику; иначе маска-404."""
    service = get_shop_service()
    if service is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    try:
        order = service.orders.store.get(order_id)
    except Exception:      # noqa: BLE001
        order = None
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден")
    if not _order_visible_to(order, [], int(user.id)):
        # Маска: не раскрываем существование заказа, сумму или статус.
        raise HTTPException(status_code=404, detail="Заказ не найден")
    try:
        payload = await _order_payload(
            service, order, viewer_id=int(user.id),
            viewer_is_admin=_is_global_admin(request, user))
    except _LedgerUnavailable:
        raise HTTPException(
            status_code=503,
            detail="Статус заказа временно недоступен: проверьте позже.")
    return {"ok": True, "order": payload}


@shop_router.get("/admin")
async def shop_admin(
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
) -> dict[str, Any]:
    """Админский срез: effective-цены/тарифы и честная пометка про Stars."""
    service = get_shop_service()
    catalog = _catalog_for(service)
    products = []
    for spec in catalog.products:
        effective = catalog.effective(spec.key)
        products.append({
            "key": spec.key.value,
            "title": spec.title,
            "enabled": bool(effective.enabled),
            "price_state": effective.price_state.value,
            "price_xtr": (effective.price_xtr
                          if effective.price_state is PriceState.CONFIGURED
                          and not effective.has_tiers else None),
            "price_label": _price_label(effective),
            "has_tiers": bool(effective.has_tiers),
            "tiers": [
                {"duration_seconds": t.duration_seconds,
                 "price_xtr": t.price_xtr, "label": t.label}
                for t in effective.tiers
            ],
            "default_tier_duration": effective.default_tier_duration,
        })
    return {
        "ok": True,
        "currency": "XTR",
        "checkout": _checkout_state(service),
        "products": products,
        "note": ("Обычная покупка списывает Stars как у любого пользователя. "
                 "Запуск с admin bypass (kind=admin) Stars не списывает и не "
                 "попадает в выручку; он использует тот же fulfillment."),
    }


__all__ = ["shop_router"]
