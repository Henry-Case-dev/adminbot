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
import json
import logging
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from handlers.shop import get_shop_service
from services import action_grants as grants
from services.param_catalog import CATEGORY_LIMITS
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
    OrderService,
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
    "awaiting_owner": "Ожидает подтверждения владельца группы",
    "owner_rejected": "Отклонено владельцем группы",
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
    "awaiting_owner": "info",
    "owner_rejected": "warn",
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


class _FreePriceSettings:
    """Owner correction 2026-12-04: unset price means free.

    The canonical catalog still reports ``price_missing`` (admin diagnostics
    need to distinguish NULL from 0). The web checkout uses this read-only
    wrapper so a free product can be quoted without an invoice. Saved
    non-zero prices pass through unchanged.
    """

    def __init__(self, base: Any) -> None:
        self._base = base

    def get(self, key: str, default: Any = None) -> Any:
        from services.shop_catalog import _MISSING
        value = self._base.get(key, default)
        missing = value is _MISSING or value is None or value == ""
        if key.endswith(".price_xtr") and missing:
            return 0
        if key.endswith(".tiers") and missing:
            return None
        return value


def _free_price_catalog(catalog: ShopCatalog) -> ShopCatalog | None:
    base = getattr(catalog, "_settings", None)
    if base is None:
        return None
    return ShopCatalog(settings=_FreePriceSettings(base))


def _price_semantics(effective: Any) -> str:
    if effective.price_state is PriceState.INVALID:
        return "invalid"
    if effective.price_state is PriceState.MISSING:
        return "free_unset"
    if effective.has_tiers:
        return "paid" if any(int(t.price_xtr) > 0 for t in effective.tiers) \
            else "free_zero"
    if effective.price_xtr is None:
        return "free_unset"
    return "paid" if int(effective.price_xtr) > 0 else "free_zero"


#: Products whose free-text/media input is stored as ``quote.terms["payload"]``
#: by the corrected commercial catalog (candidate b8aeda00e). The web layer
#: must send the shared payload keys, not its own legacy field names.
_PAYLOAD_PRODUCTS = frozenset({"personality", "task", "avatar"})
_PAYLOAD_KEYS = ("text", "description", "file_id", "asset_id", "media_ref",
                 "mime_type")


def _map_web_payload(target: Any) -> Any:
    """Accept both web-legacy and shared commercial payload keys.

    Legacy web fields: personality ``core_text``, task ``request``, avatar
    ``avatar_name``. Shared keys: ``text``, ``description``, ``file_id``,
    ``asset_id``, ``media_ref``, ``mime_type``. Keeping both is required for
    the transition: the web bundle can run before the corrected commercial
    catalog is merged.
    """
    if not isinstance(target, Mapping):
        return target
    mapped = dict(target)
    if "core_text" in mapped and "text" not in mapped:
        mapped["text"] = mapped["core_text"]
    if "request" in mapped and "text" not in mapped:
        mapped["text"] = mapped["request"]
    if "avatar_name" in mapped and "description" not in mapped:
        mapped["description"] = mapped["avatar_name"]
    if ("avatar_name" in mapped and "file_id" not in mapped
            and "asset_id" not in mapped and "media_ref" not in mapped):
        # Legacy web avatar field carried the Telegram/server-side image id;
        # the merged avatar executor needs a real media reference.
        mapped["file_id"] = mapped["avatar_name"]
    return mapped


def _normalize_product_payload_compat(target: Any, *,
                                      chat_id: int | None) -> dict | None:
    """Use the shared normalizer when present, else a compatible fallback.

    The commercial candidate ``b8aeda00e`` adds
    ``services.shop_catalog.normalize_product_payload``. This branch may be
    assembled before that candidate, so the web adapter keeps the same
    contract locally: arbitrary-length non-empty text is preserved; only
    primitive/media keys are accepted; a claimed ``chat_id`` must match.
    """
    try:
        from services.shop_catalog import normalize_product_payload
    except ImportError:
        normalize_product_payload = None
    if normalize_product_payload is not None:
        return normalize_product_payload(target, chat_id=chat_id)
    if not isinstance(target, Mapping) or not target:
        return None
    result: dict[str, Any] = {}
    for key in _PAYLOAD_KEYS:
        value = target.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            return None
        text = value.strip()
        if not text:
            return None
        result[key] = value if key in ("text", "description") else text
    reply = target.get("reply_to_message_id")
    if reply is not None:
        if isinstance(reply, bool) or not isinstance(reply, int) or reply <= 0:
            return None
        result["reply_to_message_id"] = int(reply)
    claimed_chat = target.get("chat_id")
    if claimed_chat is not None:
        if isinstance(claimed_chat, bool) or not isinstance(claimed_chat, int):
            return None
        if chat_id is None or int(claimed_chat) != int(chat_id):
            return None
    return result or None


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
    # Owner correction 2026-12-04: unset/NULL price is free, not "cannot buy".
    if effective.price_state is PriceState.MISSING:
        return "Бесплатно"
    if effective.price_state is PriceState.INVALID:
        return "Цена настроена некорректно"
    if effective.has_tiers:
        return "Выберите тариф"
    if effective.price_xtr == 0:
        return "Бесплатно"
    if effective.price_xtr is not None:
        return f"{effective.price_xtr} ★"
    return "Бесплатно"


def _product_availability(effective, spec, chat_id: int | None) -> dict[str, Any]:
    reasons: list[str] = []
    if not effective.enabled:
        reasons.append(UnavailableReason.PRODUCT_DISABLED.value)
    # Missing price is a valid free product (owner correction 2026-12-04).
    # Only an invalid stored value is a configuration error.
    if effective.price_state is PriceState.INVALID:
        reasons.append(UnavailableReason.INVALID_PRICE.value)
    if spec.scope is ProductScope.CHAT and chat_id is None:
        reasons.append(UnavailableReason.INVALID_SCOPE.value)
    if UnavailableReason.INVALID_PRICE.value in reasons:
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
        "price_semantics": _price_semantics(effective),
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


def _executor_available(service: Any, product_key: str) -> bool | None:
    """Real executor availability, or ``None`` when this process cannot tell.

    The catalog is a read-only surface; it must not claim a product is
    purchasable when no effect handler is registered. The process-wide
    registry is authoritative for the real bot; a test/alternate provider
    without the registry leaves the field unknown (``None``) instead of
    inventing ``False``.
    """
    provider = getattr(service, "context_provider", None)
    checker = getattr(provider, "_executor_available", None)
    if callable(checker):
        try:
            return bool(checker(product_key))
        except Exception:      # noqa: BLE001 — unknown, not a fake success
            return None
    return None


def _raw_price_view(request: Request, spec: Any) -> dict[str, Any]:
    """F3: raw saved price/tier state for the admin editor.

    The corrected commercial ``effective()`` collapses NULL to CONFIGURED 0.
    The admin surface must still distinguish "never set" from "explicit 0" so
    a no-op save cannot write 0 over NULL. Raw config is the only source that
    preserves that distinction.
    """
    cache = getattr(request.app.state, "cache", None)
    sentinel = object()
    raw_price = sentinel
    raw_tiers = sentinel
    # IMAGE-STARS-CREDITS-20261107 canonical package price. The commercial
    # candidate stores it in billing.image_pack_price_xtr; legacy shop price
    # remains a fallback for older configs.
    price_keys = [spec.price_setting_key]
    if getattr(spec, "key", None) is ProductKey.IMAGE_GENERATION \
            or str(getattr(spec, "key", "")) == "image_generation":
        price_keys.insert(0, "billing.image_pack_price_xtr")
    if cache is not None and hasattr(cache, "get"):
        try:
            saw_explicit_null = False
            for key in price_keys:
                value = cache.get(key, sentinel)
                if value is sentinel or value == "":
                    continue
                if value is None:
                    saw_explicit_null = True
                    continue
                raw_price = value
                break
            if raw_price is sentinel and saw_explicit_null:
                raw_price = None
            raw_tiers = cache.get(spec.tiers_setting_key, sentinel)
        except Exception:      # noqa: BLE001 — unavailable raw view, not 0
            raw_price = sentinel
            raw_tiers = sentinel
    if raw_price is sentinel:
        state = "unset"
        raw_value = None
    elif raw_price is None:
        state = "null"
        raw_value = None
    elif isinstance(raw_price, bool):
        state = "invalid"
        raw_value = None
    elif isinstance(raw_price, int):
        state = "zero" if raw_price == 0 else "paid"
        raw_value = int(raw_price)
    elif isinstance(raw_price, str):
        text = raw_price.strip()
        if not text:
            state = "unset"
            raw_value = None
        elif text.lstrip("+").isdigit():
            parsed = int(text)
            state = "zero" if parsed == 0 else "paid"
            raw_value = parsed
        else:
            state = "invalid"
            raw_value = None
    else:
        state = "invalid"
        raw_value = None
    tiers_present = (raw_tiers is not sentinel
                     and raw_tiers not in (None, "", [], {}))
    return {
        "price_state_raw": state,
        "price_xtr_raw": raw_value,
        "tiers_raw_present": bool(tiers_present),
    }


def _enrich_product(payload: dict[str, Any], *,
                    executor_available: bool | None) -> dict[str, Any]:
    """Add honest readiness fields without changing the canonical price data."""
    out = dict(payload)
    out["executor_available"] = executor_available
    availability = dict(out.get("availability") or {})
    price_ok = out.get("price_state") == PriceState.CONFIGURED.value
    service_ok = executor_available is not False
    out["purchasable"] = bool(
        price_ok and service_ok
        and availability.get("state") == "available")
    # Admin free run bypasses the commercial price, but never the executor.
    out["admin_run_available"] = bool(service_ok)
    return out


async def _catalog_payload(request: Request, user,
                           chat_id: int | None) -> dict[str, Any]:
    service = get_shop_service()
    catalog = _catalog_for(service)
    admin_flag = _is_global_admin(request, user)
    products = []
    for spec in catalog.products:
        payload = _product_payload(catalog.effective(spec.key), chat_id)
        products.append(_enrich_product(
            payload,
            executor_available=_executor_available(service, spec.key.value)))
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
    return await _catalog_payload(request, user, _chat_id_or_none(x_chat_id))


def _cancel_draft(service: Any, draft: Order, reason: str,
                  *, orders: Any = None) -> None:
    """Не оставлять ``draft``-заказ, если provider/quote не состоялись.

    Денег на этом этапе ещё нет; отмена — штатный переход DRAFT→CANCELLED.
    Ошибку cleanup логируем, но не подменяем ею исходную причину отказа.
    """
    try:
        order_service = orders or service.orders
        current = order_service.store.get(draft.order_id)
        if current is None or current.status is OrderStatus.CANCELLED:
            return
        order_service.cancel(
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
    orders = service.orders
    try:
        spec = catalog.get_spec(product_key)
    except ShopCatalogError:
        return None, "unknown_product", None
    effective = catalog.effective(spec.key)
    if effective.price_state is PriceState.MISSING:
        # Owner correction 2026-12-04: NULL/unset price means free. Quote
        # through a read-only zero-price view so no invoice is ever created.
        free_catalog = _free_price_catalog(catalog)
        if free_catalog is None:
            return None, "price_missing", None
        catalog = free_catalog
        effective = catalog.effective(spec.key)
        orders = OrderService(
            service.orders.store, catalog,
            reservation_ttl=getattr(service.orders, "reservation_ttl", None)
            or timedelta(minutes=15),
            now_fn=getattr(service.orders, "_now_fn", None))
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
        if spec.key.value in _PAYLOAD_PRODUCTS:
            # F1/F2: personality/task/avatar free text and media refs use the
            # shared commercial payload contract, not the 256-char typed-grant
            # params. Legacy web keys are mapped to the shared keys.
            normalized_target = _normalize_product_payload_compat(
                _map_web_payload(target), chat_id=chat_id)
            if normalized_target is None:
                return None, "payload_invalid", None
            # The real provider decides the order scope (GLOBAL products such
            # as avatar have no chat scope); bind the payload chat only after
            # the provider context is known, below.
        elif spec.key is ProductKey.IMAGE_GENERATION:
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
        draft = orders.create_draft(
            buyer_user_id=user_id, product_key=spec.key, chat_id=chat_id)
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-web] draft rejected | %s", exc.__class__.__name__)
        return None, "order_rejected", None

    context = await _provider_context(service, draft)
    if context is None:
        _cancel_draft(service, draft, "provider_unavailable", orders=orders)
        return None, "context_provider_missing", None
    if spec.scope is ProductScope.CHAT and (
            context.chat_id is None or int(context.chat_id) != int(chat_id)):
        _cancel_draft(service, draft, "scope_mismatch", orders=orders)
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
        if spec.key.value in _PAYLOAD_PRODUCTS:
            if context.chat_id is not None:
                normalized_target["chat_id"] = int(context.chat_id)
            else:
                # GLOBAL lane: the payload belongs to the origin chat, but the
                # checked order scope has no chat id, so no claim is frozen.
                normalized_target.pop("chat_id", None)
        context = replace(context, target=normalized_target)

    try:
        quoted = orders.freeze_quote(
            draft.order_id, context=context, expected_version=draft.version,
            idempotency_key=f"web-quote:{draft.order_id}",
            duration_seconds=duration_seconds)
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-web] quote rejected | %s | %s",
                    exc.__class__.__name__, str(exc)[:160])
        _cancel_draft(service, draft, "quote_rejected", orders=orders)
        return None, "offer_unavailable", {
            "detail": exc.__class__.__name__,
            "reasons": [r.value for r in getattr(exc, "reasons", ())],
            "context": context,
        }
    return quoted, None, {"context": context, "orders": orders}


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
    if error == "payload_invalid":
        return {"status": "target_invalid", "reason": "payload_invalid",
                "message": "Не удалось сохранить описание действия. "
                           "Проверьте текст и повторите."}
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


# ═══════════════════════════════════════════════════════════════════════════
# Compact Mini App / web storefront balance + admin management surface.
# These routes are thin adapters over the same durable store, ledger, grants
# and config cache. They never create a second payment path.
# ═══════════════════════════════════════════════════════════════════════════

class CatalogUpdateRequest(BaseModel):
    enabled: bool | None = None
    price_xtr: int | None = Field(default=None, ge=0, le=10_000_000)
    tiers: list[dict[str, Any]] | None = None
    reset: bool = False


def _scope_key(chat_id: int | None) -> str:
    return grants.scope_key_for(chat_id)


def _scope_label(chat_id: int | None) -> str:
    return "Весь бот" if chat_id is None else f"Чат {chat_id}"


async def _control_state(scope_key: str) -> dict[str, Any]:
    """Durable emergency-stop state; unknown store is not a fake "off"."""
    try:
        db = grants.get_control_db()
    except grants.ControlDatabaseUnavailable:
        return {"available": False, "stopped": None, "generation": None,
                "note": "Состояние аварийной остановки недоступно: хранилище "
                        "управления не подключено."}
    try:
        stopped = await grants.is_stopped(db, scope_key)
        generation = await grants.control_generation(db, scope_key)
    except Exception:      # noqa: BLE001 — unknown, not a fake success
        return {"available": False, "stopped": None, "generation": None,
                "note": "Не удалось прочитать состояние аварийной остановки."}
    return {"available": True, "stopped": bool(stopped),
            "generation": int(generation) if generation is not None else None,
            "note": ""}


def _row_value(row: Any, key: str, default: Any = None) -> Any:
    try:
        value = row[key]
    except (KeyError, IndexError, TypeError):
        value = getattr(row, key, default)
    return default if value is None else value


async def _admin_actions(chat_id: int | None) -> tuple[list[dict[str, Any]], str]:
    """Active grants + queued/running managed actions from the durable store."""
    try:
        db = grants.get_control_db()
    except grants.ControlDatabaseUnavailable:
        return [], ("Активные действия недоступны: хранилище управления "
                    "не подключено.")
    conn = getattr(db, "db", db)
    if not hasattr(conn, "execute"):
        return [], "Активные действия недоступны: хранилище не читается."
    actions: list[dict[str, Any]] = []
    try:
        if chat_id is None:
            cur = await conn.execute(
                "SELECT grant_id, kind, owner_user_id, chat_id, scope_key, "
                "capabilities, source_kind, order_id, expires_at, issued_at, "
                "state FROM action_grants WHERE state='active' "
                "ORDER BY issued_at DESC LIMIT 50")
        else:
            cur = await conn.execute(
                "SELECT grant_id, kind, owner_user_id, chat_id, scope_key, "
                "capabilities, source_kind, order_id, expires_at, issued_at, "
                "state FROM action_grants WHERE state='active' "
                "AND (scope_key=? OR scope_key='global') "
                "ORDER BY issued_at DESC LIMIT 50",
                (_scope_key(chat_id),))
        for row in await cur.fetchall():
            caps = _row_value(row, "capabilities", "[]")
            try:
                caps_list = json.loads(caps) if isinstance(caps, str) else list(caps)
            except (TypeError, ValueError):
                caps_list = []
            actions.append({
                "id": str(_row_value(row, "grant_id", "")),
                "kind": "grant",
                "title": str(_row_value(row, "kind", "Действие")),
                "capabilities": caps_list,
                "owner_user_id": _row_value(row, "owner_user_id"),
                "chat_id": _row_value(row, "chat_id"),
                "scope_key": str(_row_value(row, "scope_key", "global")),
                "source_kind": str(_row_value(row, "source_kind", "")),
                "order_id": _row_value(row, "order_id"),
                "started_at": _row_value(row, "issued_at"),
                "ends_at": _row_value(row, "expires_at"),
                "state": str(_row_value(row, "state", "active")),
                "can_cancel": True,
            })
        if chat_id is None:
            cur = await conn.execute(
                "SELECT action_ref, grant_id, scope_key, state, created_at, "
                "updated_at FROM action_managed_actions "
                "WHERE state IN ('queued','running') "
                "ORDER BY created_at DESC LIMIT 50")
        else:
            cur = await conn.execute(
                "SELECT action_ref, grant_id, scope_key, state, created_at, "
                "updated_at FROM action_managed_actions "
                "WHERE state IN ('queued','running') "
                "AND (scope_key=? OR scope_key='global') "
                "ORDER BY created_at DESC LIMIT 50",
                (_scope_key(chat_id),))
        for row in await cur.fetchall():
            actions.append({
                "id": str(_row_value(row, "action_ref", "")),
                "kind": "managed_action",
                "title": "Управляемое действие",
                "capabilities": [],
                "owner_user_id": None,
                "chat_id": None,
                "scope_key": str(_row_value(row, "scope_key", "global")),
                "source_kind": "",
                "order_id": None,
                "started_at": _row_value(row, "created_at"),
                "ends_at": None,
                "state": str(_row_value(row, "state", "queued")),
                "can_cancel": False,
            })
    except Exception as exc:      # noqa: BLE001 — honest unavailable
        logger.warning("[shop-web] admin actions read failed | %s",
                       exc.__class__.__name__)
        return [], "Не удалось прочитать активные действия."
    return actions, ""


def _finance_payload(service: Any) -> dict[str, Any]:
    store = getattr(getattr(service, "orders", None), "store", None)
    ledger = getattr(service, "ledger", None)
    source = (ledger
              if hasattr(ledger, "confirmed_refunds")
              and hasattr(ledger, "outbox_entries") else store)
    if source is None:
        return {"available": False, "note": "Финансовый журнал недоступен."}
    try:
        balance = source.balance_xtr()
        confirmed = list(source.confirmed_refunds())
        outbox = list(source.outbox_entries())
    except Exception as exc:      # noqa: BLE001 — honest unavailable
        logger.warning("[shop-web] finance read failed | %s",
                       exc.__class__.__name__)
        return {"available": False, "note": "Финансовый журнал не читается."}
    refunds_total = sum(int(getattr(e, "amount_xtr", 0) or 0)
                        for e in confirmed)
    pending = [e for e in outbox
               if bool(getattr(e, "requires_refund", False))
               or getattr(e, "refund_state", None) == "pending"]
    pending_total = sum(int(getattr(e, "amount_xtr", 0) or 0)
                        for e in pending)
    net = int(balance)
    gross = net + refunds_total
    return {
        "available": True,
        "gross_xtr": gross,
        "refunds_xtr": refunds_total,
        "net_xtr": net,
        "pending_refunds": len(pending),
        "pending_refunds_xtr": pending_total,
        "confirmed_refunds": len(confirmed),
        "paid_orders": None,
        "free_orders": None,
        "admin_runs": None,
        "source": "ledger",
        "note": ("По данным финансового журнала приложения. Баланс Telegram "
                 "может отличаться; количество всех заказов и бесплатных "
                 "запусков требует отдельного admin-list API."),
    }


async def _admin_overview(request: Request, user,
                          chat_id: int | None) -> dict[str, Any]:
    service = get_shop_service()
    catalog = _catalog_for(service)
    checkout = _checkout_state(service)
    products = []
    for spec in catalog.products:
        effective = catalog.effective(spec.key)
        payload = _product_payload(effective, chat_id)
        payload.update(_raw_price_view(request, spec))
        executor = _executor_available(service, spec.key.value)
        products.append(_enrich_product(
            payload, executor_available=executor))
    actions, actions_note = await _admin_actions(chat_id)
    active_orders: list[dict[str, Any]] = []
    orders_note = ""
    store = getattr(getattr(service, "orders", None), "store", None)
    if store is None:
        orders_note = "Заказы недоступны: хранилище не подключено."
    else:
        try:
            orders = list(store.active_slot_orders())
        except Exception as exc:      # noqa: BLE001
            logger.warning("[shop-web] admin orders read failed | %s",
                           exc.__class__.__name__)
            orders_note = "Не удалось прочитать активные заказы."
        else:
            for order in orders:
                if chat_id is not None and order.chat_id not in (None, chat_id):
                    continue
                try:
                    active_orders.append(await _order_payload(
                        service, order, viewer_id=int(user.id),
                        viewer_is_admin=True))
                except _LedgerUnavailable:
                    orders_note = ("Не удалось проверить статус возвратов — "
                                   "часть заказов скрыта.")
                    break
            orders_note = orders_note or (
                "Показаны активные и исполняемые заказы. Полный журнал всех "
                "заказов требует отдельного admin-list API.")
    finance = _finance_payload(service)
    kpi = {
        "revenue_xtr": finance.get("gross_xtr"),
        "purchases": None,
        "active_actions": len(actions) + len(active_orders),
        "refunds_xtr": finance.get("refunds_xtr"),
        "note": finance.get("note", ""),
    }
    emergency = {
        "scope_key": _scope_key(chat_id),
        "scope_label": _scope_label(chat_id),
        "global": await _control_state(grants.SCOPE_GLOBAL),
        "chat": (await _control_state(_scope_key(chat_id))
                 if chat_id is not None else None),
    }
    settings = {
        "checkout": checkout,
        "payment_secret_configured": bool(
            getattr(service, "payload_secret", None) is not None),
        "context_provider_configured": bool(
            getattr(service, "context_provider", None) is not None),
        "scope_mode": "chat" if chat_id is not None else "global",
        "scope_label": _scope_label(chat_id),
        "native_panel": {
            "available": None,
            "note": ("Нативная панель работает в Telegram; веб-интерфейс "
                     "пока не получает её состояние."),
        },
        "voting": {
            "available": False,
            "note": ("Параметры голосований появятся после подключения "
                     "соответствующего раздела."),
        },
        "inheritance": {
            "note": ("Цены и доступность товаров — глобальные настройки. "
                     "Выбранный чат влияет на чатовые товары и активные "
                     "действия."),
        },
        "executors": [
            {"key": p["key"], "title": p["title"],
             "available": p.get("executor_available")}
            for p in products
        ],
    }
    return {
        "ok": True,
        "currency": "XTR",
        "chat_id": chat_id,
        "scope": {"chat_id": chat_id, "label": _scope_label(chat_id)},
        "checkout": checkout,
        "products": products,
        "orders": active_orders,
        "orders_available": store is not None,
        "orders_note": orders_note,
        "actions": actions,
        "actions_available": not actions_note,
        "actions_note": actions_note,
        "finance": finance,
        "kpi": kpi,
        "emergency": emergency,
        "settings": settings,
        "note": ("Обычная покупка списывает Stars как у любого пользователя. "
                 "Административный запуск Stars не списывает и не попадает в "
                 "выручку; он использует тот же контур исполнения."),
    }


@shop_router.get("/balance")
async def shop_balance(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Compact generation balance block.

    The package-credit ledger is not part of the current shop service. The
    endpoint reports the real daily/free quota state and marks purchased
    credits as unavailable instead of inventing a number.
    """
    chat_id = _chat_id_or_none(x_chat_id)
    free_state: dict[str, Any] = {
        "available": False, "status": "unknown", "note": ""}
    try:
        from services.capability_registry import image_quota_state
        status, detail = await image_quota_state(chat_id)
        free_state = {
            "available": True,
            "status": status or "available",
            "detail": detail,
            "note": "",
        }
    except Exception as exc:      # noqa: BLE001 — honest unknown
        logger.warning("[shop-web] image quota read failed | %s",
                       exc.__class__.__name__)
        free_state = {
            "available": False, "status": "unknown",
            "note": "Бесплатные генерации временно не удалось проверить.",
        }
    return {
        "ok": True,
        "chat_id": chat_id,
        "credits": None,
        "credits_available": False,
        "free": free_state,
        "packages": None,
        "note": ("Купленные пакеты генераций появятся после подключения "
                 "учёта кредитов."),
    }


@shop_router.get("/admin/overview")
async def shop_admin_overview(
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Admin surface data: catalog readiness, active orders/actions, ledger."""
    return await _admin_overview(request, user, _chat_id_or_none(x_chat_id))


def _validate_tiers(spec: Any, tiers: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not isinstance(tiers, list) or not tiers:
        raise HTTPException(status_code=422, detail="Добавьте хотя бы один тариф.")
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for row in tiers:
        if not isinstance(row, dict):
            raise HTTPException(status_code=422, detail="Тариф должен быть объектом.")
        duration = row.get("duration_seconds")
        if isinstance(duration, str) and duration.strip().isdigit():
            duration = int(duration.strip())
        if isinstance(duration, bool) or not isinstance(duration, int):
            raise HTTPException(status_code=422, detail="Укажите срок тарифа.")
        if duration <= 0 or duration in seen:
            raise HTTPException(status_code=422,
                                detail="Срок тарифа должен быть уникальным и больше нуля.")
        if (spec.min_duration_seconds and duration < spec.min_duration_seconds) \
                or (spec.max_duration_seconds
                    and duration > spec.max_duration_seconds):
            raise HTTPException(
                status_code=422,
                detail="Срок тарифа выходит за допустимые границы товара.")
        price = row.get("price_xtr")
        if isinstance(price, bool) or not isinstance(price, int) or price < 0:
            raise HTTPException(status_code=422,
                                detail="Цена тарифа должна быть целым числом ≥ 0.")
        label = str(row.get("label") or "").strip()
        if len(label) > 64:
            raise HTTPException(status_code=422,
                                detail="Название тарифа слишком длинное.")
        seen.add(duration)
        out.append({"duration_seconds": duration,
                    "price_xtr": int(price),
                    "label": label})
    return out


@shop_router.post("/admin/catalog/{product_key}")
async def shop_admin_catalog_update(
    product_key: str,
    body: CatalogUpdateRequest,
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
) -> dict[str, Any]:
    """Save one product's enabled/price/tiers through the existing config cache.

    This is the single writer of the shop settings; it never computes prices
    on the client and never writes a fake payment.
    """
    service = get_shop_service()
    catalog = _catalog_for(service)
    try:
        spec = catalog.get_spec(product_key)
    except (ShopCatalogError, ValueError):
        raise HTTPException(status_code=404, detail="Товар не найден.")
    cache = getattr(request.app.state, "cache", None)
    if cache is None or not getattr(cache, "pg_available", False):
        raise HTTPException(
            status_code=503,
            detail="Настройки магазина доступны только при подключённой базе.")
    items: list[tuple[str, Any, str]] = []
    if body.reset:
        items = [
            (spec.enabled_setting_key, True, CATEGORY_LIMITS),
            (spec.price_setting_key, None, CATEGORY_LIMITS),
            (spec.tiers_setting_key, None, CATEGORY_LIMITS),
        ]
    else:
        if "enabled" in body.model_fields_set and body.enabled is not None:
            items.append((spec.enabled_setting_key, bool(body.enabled),
                          CATEGORY_LIMITS))
        if "price_xtr" in body.model_fields_set:
            items.append((spec.price_setting_key, body.price_xtr,
                          CATEGORY_LIMITS))
        if "tiers" in body.model_fields_set:
            if body.tiers is None:
                items.append((spec.tiers_setting_key, None, CATEGORY_LIMITS))
            else:
                items.append((spec.tiers_setting_key,
                              _validate_tiers(spec, body.tiers),
                              CATEGORY_LIMITS))
    if not items:
        raise HTTPException(status_code=422, detail="Нет изменений.")
    try:
        await cache.set_many(items)
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-web] catalog write failed | product=%s | %s",
                       product_key, exc.__class__.__name__)
        raise HTTPException(
            status_code=503,
            detail="Не удалось сохранить настройки магазина.") from exc
    effective = catalog.effective(spec.key)
    payload = _product_payload(effective, _chat_id_or_none(None))
    payload = _enrich_product(
        payload, executor_available=_executor_available(
            service, spec.key.value))
    return {"ok": True, "product": payload, "note": "Настройки сохранены."}


@shop_router.post("/admin/actions/{action_id}/cancel")
async def shop_admin_cancel_action(
    action_id: str,
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
) -> dict[str, Any]:
    """Cancel one active grant; managed actions are stopped via the stop API."""
    try:
        db = grants.get_control_db()
    except grants.ControlDatabaseUnavailable:
        raise HTTPException(
            status_code=503,
            detail="Хранилище активных действий не подключено.")
    ok = await grants.revoke_grant(
        db, action_id, reason="admin_cancel", actor_user_id=user.id)
    if not ok:
        raise HTTPException(
            status_code=404,
            detail="Действие не найдено или уже отменено.")
    return {"ok": True, "action_id": action_id, "state": "cancelled"}


__all__ = ["shop_router"]
