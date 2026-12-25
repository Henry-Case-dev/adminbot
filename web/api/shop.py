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

import asyncio
import hashlib
import inspect
import json
import logging
import time
import uuid
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from handlers.shop import get_shop_service
from services import action_grants as grants
from services import chat_access
from services import shop_checkout_claim as checkout_claim
from services.param_catalog import CATEGORY_LIMITS
from services.shop_commercial_display import (
    moderation_action_display_row,
    moderation_action_views,
    order_price_display,
    product_privilege_label,
    tier_privilege_label,
)
from services.shop_catalog import (
    AuthorizationSource,
    ConfigSource,
    GLOBAL_PAYMENT_MODE_FREE,
    GLOBAL_PAYMENT_MODE_KEY,
    GLOBAL_PAYMENT_MODE_SERVICES,
    PAYMENT_MODE_FREE,
    PAYMENT_MODE_INHERIT,
    PAYMENT_MODE_PAID,
    product_payment_mode_key,
    OfferContext,
    PriceState,
    ProductKey,
    ProductScope,
    PRODUCT_SPECS,
    MODERATION_ACTION_POLICIES,
    MODERATION_ACTION_TITLES,
    MODERATION_ADMIN_ALLOWED_KEY,
    MODERATION_AUTHORITY_PRIORITY_KEY,
    MODERATION_CAPABILITY_ACTION,
    MODERATION_DURATION_ACTIONS,
    MODERATION_ONESHOT_ACTIONS,
    ModerationPricingMode,
    ShopCatalog,
    ShopCatalogError,
    TARGET_REQUIRED_PRODUCTS,
    TARGET_SCOPED_PRODUCTS,
    UnavailableReason,
    ViewerContext,
    action_supports_indefinite,
    canonicalize_tiers,
    duration_is_representable,
    parse_price_xtr,
    PriceInputError,
    moderation_enabled_key,
    moderation_free_upto_key,
    moderation_indefinite_conflict_key,
    moderation_mode_key,
    moderation_price_key,
    normalize_image_target,
    normalize_target_params,
)
from services.shop_orders import (
    FinancialState,
    Order,
    OrderNotFound,
    OrderService,
    OrderStatus,
    RefundNotAllowed,
)
from services.shop_service import TaskScheduleUnreachable, avatar_payload_present
from services.shop_task_plan import (
    CONTENT_QUESTION,
    PlanClarificationRequired,
    TaskPlanUnavailable,
)
from web.api.deps import get_tma_user, requires_global_admin

logger = logging.getLogger(__name__)

shop_router = APIRouter(prefix="/shop", tags=["shop"])

#: Заводские подписи причин недоступности. Держим их на сервере, чтобы UI не
#: придумывал собственную семантику; клиент показывает текст как есть.
_REASON_LABELS: dict[str, str] = {
    UnavailableReason.MODULE_DISABLED.value: "модуль магазина выключен",
    UnavailableReason.PRODUCT_DISABLED.value: "товар выключен владельцем",
    UnavailableReason.PRICE_MISSING.value: "цена не задана",
    UnavailableReason.INVALID_PRICE.value: "цена настроена некорректно",
    UnavailableReason.ACTION_PRICE_MISSING.value:
        "не настроена цена разового действия",
    UnavailableReason.INVALID_SCOPE.value: "не выбран чат для товара",
    UnavailableReason.INVALID_DURATION.value: "недопустимый срок",
    UnavailableReason.INVALID_TIER.value: "тариф не выбран",
    UnavailableReason.INDEFINITE_UNSUPPORTED.value:
        "бессрочный срок пока не поддерживается",
    UnavailableReason.DIRECTIVE_NOT_ALLOWED.value: "недопустимая директива",
    UnavailableReason.NOT_PERMITTED.value: "нет прав на этот товар",
    UnavailableReason.SLOT_OCCUPIED.value: "слот занят",
    UnavailableReason.TARGET_UNAVAILABLE.value: "не выбрана или недоступна цель",
    UnavailableReason.EXECUTOR_UNAVAILABLE.value: "исполнение сейчас недоступно",
    UnavailableReason.VOTE_UNAVAILABLE.value: "голосование сейчас недоступно",
    UnavailableReason.CONFIG_INCOMPLETE.value:
        "не удалось прочитать настройки магазина",
    UnavailableReason.CONFIG_PENDING_MIGRATION.value:
        "настройки магазина ещё обновляются",
}

_STATUS_LABELS: dict[str, str] = {
    "draft": "Не оформлено",
    "quoted": "Предложение не завершено",
    "paid": "Оплачено",
    "authorized_unpaid": "Запущено",
    "refund_pending": "Возвращаю звёзды",
    "refund_confirmed": "Звёзды возвращены",
    "attention": "Требует внимания поддержки",
    "awaiting_payment": "Ожидаю оплату",
    "cancelled": "Отменено",
    "refunded": "Звёзды возвращены",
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
    "draft": "muted",
    "quoted": "muted",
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
    "service_unavailable": "Магазин временно недоступен.",
    "context_provider_missing": (
        "Покупка временно недоступна: сервер ещё не подключил реальную "
        "проверку слота, прав, цели и исполнения."),
    "secret_missing": (
        "Оплата Stars временно недоступна: на сервере не настроен секрет "
        "счёта. Бесплатные товары доступны."),
    "no_price": "У товара не задана цена — оплата не создаётся.",
}


class CheckoutRequest(BaseModel):
    expected_bid: str | None = None
    product_key: str = Field(min_length=1, max_length=64)
    duration_seconds: int | None = Field(default=None, ge=0)
    #: Free no-tariff indefinite term (owner 2026-12-16).  The executor and
    #: product capability still decide whether indefinite is supported.
    indefinite: bool = False
    #: Выбранный тариф (стабильный серверный id). При наличии сервер берёт
    #: цену/срок/бессрочность именно из этого варианта.
    tier_id: str | None = Field(default=None, max_length=64)
    #: CAS-поля из того же снимка каталога, который видел клиент. Любое
    #: расхождение — stale/409 без создания заказа и без списания.
    expected_config_revision: str | None = Field(default=None, max_length=128)
    expected_updated_at: str | None = Field(default=None, max_length=128)
    catalog_version: str | None = Field(default=None, max_length=128)
    #: Явная цель для moderation/vote. Сервер принимает только безопасные
    #: JSON-примитивы и обязан сверить chat_id с контекстом заказа.
    target: dict[str, Any] | None = None
    #: user — обычный пользователь (без admin bypass); admin — проверенный
    #: глобальный admin bypass (для владельца бесплатно).
    kind: str = Field(default="user", pattern="^(user|admin)$")


async def _catalog_for(service: Any, chat_id: int | None = None) -> ShopCatalog:
    """Scoped catalog for a real service; no unscoped production fallback."""
    if service is None:
        raise HTTPException(status_code=503, detail="shop service unavailable")
    getter = getattr(service, "catalog_for", None)
    if callable(getter):
        return await getter(chat_id)
    catalog = getattr(service, "catalog", None)
    if isinstance(catalog, ShopCatalog):
        return catalog
    raise HTTPException(status_code=503, detail="shop catalog unavailable")


def _price_semantics(effective: Any) -> str:
    if effective.price_state is PriceState.INVALID:
        return "invalid"
    if effective.pricing_mode.value == "free":
        return "free_zero"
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
    # A Telegram forum topic is server context from the source message, never
    # a client-supplied web payload field: stripping it keeps an untrusted
    # number from becoming the planner's trusted "this topic" source.
    mapped.pop("thread_id", None)
    if "core_text" in mapped and "text" not in mapped:
        mapped["text"] = mapped["core_text"]
    if "request" in mapped and "text" not in mapped:
        mapped["text"] = mapped["request"]
    if "avatar_name" in mapped and "description" not in mapped:
        mapped["description"] = mapped["avatar_name"]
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


async def _write_scope_items(request: Request, user, chat_id: int | None,
                             items: list[tuple[str, Any, str]],
                             *, removed: frozenset[str] = frozenset(),
                             expected_updated_at: str | None = None
                             ) -> None:
    """Write one commercial unit to exactly the requested scope.

    ``chat_id is None`` — global ``bot_settings``; otherwise
    ``chat_params.overrides`` через канонический ``set_chat_params``. Тело
    запроса не задаёт область — только серверно checked header.
    """
    cache = getattr(request.app.state, "cache", None)
    if cache is None or not getattr(cache, "pg_available", False):
        raise HTTPException(status_code=503,
                            detail="Настройки магазина доступны только при "
                                   "подключённой базе.")
    if chat_id is None:
        from services.shop_config import GLOBAL_CONFIG_LOCK_KEY

        try:
            # The same connection/transaction takes the advisory lock used by
            # the one-time migration, so a startup marker/apply and an admin
            # save cannot interleave. In-memory test caches ignore the keyword.
            await cache.set_many(items,
                                 advisory_lock_key=GLOBAL_CONFIG_LOCK_KEY,
                                 removed=removed)
        except TypeError:
            # Legacy/in-memory cache without the additive keywords: try
            # removal explicitly, then the original items-only contract.
            try:
                try:
                    await cache.set_many(items, removed=removed)
                except TypeError:
                    await cache.set_many(items)
                    deleter = getattr(cache, "delete_many", None)
                    if callable(deleter) and removed:
                        await deleter(tuple(removed))
            except Exception as exc:      # noqa: BLE001
                raise HTTPException(
                    status_code=503,
                    detail="Не удалось сохранить настройки.") from exc
        except Exception as exc:      # noqa: BLE001
            raise HTTPException(status_code=503,
                                detail="Не удалось сохранить настройки.") from exc
        return
    from services import chat_params

    params_cache = chat_params.get_chat_params_cache()
    root: dict[str, Any] = {}
    if params_cache is not None:
        root = await params_cache.get_chat_params(int(chat_id))
    overrides = dict(root.get("overrides") or {})
    for key, value, _category in items:
        overrides[key] = value
    for key in removed:
        overrides.pop(key, None)
    try:
        await chat_params.set_chat_params(
            int(chat_id), {"overrides": overrides},
            changed_by=getattr(user, "id", None), pg=cache.pg,
            expected_updated_at=expected_updated_at,
            ensure_profile=expected_updated_at is None,
            dm=int(chat_id) > 0)
    except Exception as exc:      # noqa: BLE001
        from services.chat_params import ChatParamsConflict
        if isinstance(exc, ChatParamsConflict):
            raise HTTPException(
                status_code=409,
                detail={"code": "conflict",
                        "current_updated_at": exc.current_updated_at}) from exc
        raise HTTPException(status_code=503,
                            detail="Не удалось сохранить настройки чата.") from exc
    resolver = getattr(get_shop_service(), "resolver", None)
    if resolver is not None:
        await resolver.invalidate(int(chat_id))


async def _reconcile_moderation_priority(chat_id: int | None, *,
                                          enabled: bool | None = None) -> None:
    """Run existing moderation reconciliation immediately after setting save.

    Disabling the priority switch must not immediately restore a restriction
    that a manual administrator change already removed; the ON transition (and
    startup reconciliation) restores active obligations.
    """
    if enabled is False:
        return
    try:
        from handlers.shop_votes import get_shop_lifecycle
        from services import moderation_deferred
        lifecycle = get_shop_lifecycle()
        if lifecycle is None:
            return
        db = getattr(lifecycle, "_db", None)
        bot = getattr(lifecycle, "_bot", None)
        if db is None or bot is None:
            return
        now = None
        getter = getattr(lifecycle, "_now", None)
        if callable(getter):
            try:
                now = int(getter())
            except Exception:
                now = None
        await moderation_deferred.reconcile_deferred_obligations(
            db, bot, now=now, lifecycle=lifecycle, chat_id=chat_id)
        try:
            from services.shop_vote_lifecycle import (
                resume_deferred_moderation_continuations,
            )
            await resume_deferred_moderation_continuations(
                db, lifecycle=lifecycle, now=now)
        except Exception:
            logger.warning("[shop-web] deferred continuation resume failed | "
                           "chat=%s", chat_id, exc_info=True)
    except Exception:      # noqa: BLE001 — config save must not fail on reconcile
        logger.warning("[shop-web] moderation priority reconcile failed | "
                       "chat=%s", chat_id, exc_info=True)


def _configured_price_is_paid(catalog: Any, product_key: str,
                              duration_seconds: int | None,
                              tier_id: str | None = None) -> bool:
    """Есть ли у выбранного тарифа ДО создания заказа реальная цена > 0.

    Нужно только для fail-fast гейта отсутствующего секрета: платный путь
    без ``SHOP_PAYLOAD_SECRET`` должен ответить ``secret_missing``, не оставляя
    draft/quote-строк. The caller must pass the catalog scoped to the checkout
    chat (never the global catalog for a chat purchase). The selected tier is
    resolved by its stable ``tier_id`` first, so a free indefinite/repeated
    tier is not mistaken for the paid default one.
    """
    if not isinstance(catalog, ShopCatalog):
        return False
    try:
        spec = catalog.get_spec(product_key)
        effective = catalog.effective(spec.key)
    except ShopCatalogError:
        return False
    if effective.price_state is not PriceState.CONFIGURED:
        return False
    if effective.pricing_mode.value == "free":
        return False
    if effective.has_tiers:
        tier = effective.tier_by_id(tier_id) if tier_id else None
        if tier is None:
            duration = (duration_seconds if duration_seconds is not None
                        else effective.default_tier_duration)
            if duration is None:
                return False
            tier = effective.tier_for(int(duration))
        if tier is None or not effective.tier_supported(tier):
            return False
        eff = effective.tier_effective_price(tier)
        return bool(eff is not None and int(eff) > 0)
    return bool(effective.price_xtr is not None
                and int(effective.price_xtr) > 0)


def _is_global_admin(request: Request, user) -> bool:
    """Owner/global-admin canon for the shop (single trusted identity).

    Uses the same ``chat_access.is_admin_with_cache`` predicate as the bot
    side: the explicitly configured owner (``settings.ADMIN_USER_ID``) or an
    effective global-admin role. This is the owner-free privilege for all shop
    products; a Telegram chat-admin title alone is never enough.
    """
    cache = getattr(request.app.state, "cache", None)
    try:
        return bool(chat_access.is_admin_with_cache(int(user.id), cache))
    except Exception:      # noqa: BLE001 — RBAC unavailable = deny
        return False


def _product_write_keys(spec: Any) -> tuple[str, ...]:
    """All commercial keys one product editor writes in a scope."""
    keys = [
        f"shop.products.{spec.key.value}.pricing_mode",
        spec.price_setting_key,
        spec.tiers_setting_key,
        spec.enabled_setting_key,
        product_payment_mode_key(spec.key),
    ]
    if spec.key is ProductKey.MODERATION:
        for action in (*MODERATION_DURATION_ACTIONS,
                       *MODERATION_ONESHOT_ACTIONS):
            keys.extend(_action_write_keys(action))
        keys.append(moderation_indefinite_conflict_key())
    if spec.key is ProductKey.IMAGE_GENERATION:
        keys.extend([
            "billing.image_pack_price_xtr",
            "billing.image_paid_pack_size",
            "billing.image_stars_enabled",
            "limits.image_free_per_user_per_chat_daily",
            "billing.image_resume_pending_request",
        ])
    return tuple(keys)


def _action_write_keys(action_key: str) -> tuple[str, ...]:
    return (moderation_mode_key(action_key),
            moderation_free_upto_key(action_key),
            moderation_price_key(action_key),
            moderation_enabled_key(action_key))


def _shop_voting_keys() -> tuple[str, ...]:
    #: Only the hot keys the NEW voting config writes plus the canonical
    #: per-chat timer table.  Quorum, adaptive turnout and thresholds are not
    #: part of the new contract; frozen legacy rows keep their stored values.
    return ("shop.votes.poll_seconds", "shop.votes.session_ttl_seconds",
            "shop.votes.timers")


def _shop_auction_keys() -> tuple[str, ...]:
    return ("shop.auction.enabled", "shop.auction.factor_millis",
            "shop.auction.products", "shop.auction.moderation_actions")


async def _shop_access(request: Request, user, chat_id: int | None,
                       ) -> dict[str, Any]:
    """§4.4: global admin OR local chat admin/moderator with chat access.

    Global scope (``chat_id is None``) is explicitly global-admin only. A chat
    scope uses the existing ``roles.access_for`` + ``chat_admins`` grant; no
    second auth system is introduced. Returned ``ctx`` is the canonical
    ``AccessCtx`` used by ``can_access_chat``/``can_edit_param``.
    """
    cache = getattr(request.app.state, "cache", None)
    if cache is None:
        raise HTTPException(status_code=503,
                            detail="Права магазина временно недоступны.")
    try:
        is_global = _is_global_admin(request, user)
    except Exception as exc:      # noqa: BLE001 — RBAC unavailable = deny
        raise HTTPException(status_code=503,
                            detail="Не удалось проверить права магазина.") \
            from exc
    if is_global:
        return {"global": True, "cache": cache, "ctx": None,
                "access": None, "chat_id": chat_id}
    if chat_id is None:
        raise HTTPException(
            status_code=403,
            detail="Настройки всего бота доступны только глобальному админу.")
    from services import access as access_srv
    from services import roles as roles_srv

    try:
        ctx = await roles_srv.access_for(
            int(user.id), int(chat_id), cache=cache)
    except Exception as exc:      # noqa: BLE001 — deny, do not fake access
        raise HTTPException(
            status_code=503,
            detail="Не удалось проверить доступ к чату.") from exc
    if not access_srv.can_access_chat(ctx, int(chat_id)):
        raise HTTPException(status_code=403, detail="нет доступа к чату")
    return {"global": False, "cache": cache, "ctx": ctx,
            "access": access_srv, "chat_id": chat_id}


async def _shop_key_denials(auth: dict[str, Any],
                            keys: Any) -> list[str]:
    if auth["global"]:
        return []
    from services import chat_params

    cache = auth["cache"]
    pg = getattr(cache, "pg", None)
    access_srv = auth["access"]
    try:
        db_overrides = await access_srv.db_override_map(pg)
    except Exception:      # noqa: BLE001 — default matrix is still safe
        db_overrides = {}
    root = await chat_params.get_all_chat_params(int(auth["chat_id"]), pg=pg)
    denied: list[str] = []
    for key in dict.fromkeys(str(item) for item in keys):
        matrix = access_srv.chat_param_matrix(key, db_overrides, root)
        if not access_srv.can_edit_param(auth["ctx"], matrix):
            denied.append(key)
    return denied


async def _require_shop_edit(request: Request, user, chat_id: int | None,
                             keys: Any,
                             auth: dict[str, Any] | None = None
                             ) -> dict[str, Any]:
    """Enforce ``can_access_chat`` + ``can_edit_param`` for every shop key."""
    auth = auth or await _shop_access(request, user, chat_id)
    denied = await _shop_key_denials(auth, keys)
    if denied:
        raise HTTPException(
            status_code=403,
            detail={"code": "denied", "keys": sorted(denied),
                    "message": "нет права на настройки магазина"})
    return auth


def _viewer(user_id: int, *, admin_flag: bool,
            admin_bypass: bool, explicit_admin: bool = False,
            ) -> ViewerContext:
    # Owner/global-admin privilege waives payment only. It is resolved
    # server-side for every checkout of this viewer, not selected by the
    # client `kind`; the same ViewerContext still drives all technical
    # execution/vote/target checks in ShopCatalog. Both normal and explicit
    # admin checkouts use the same verified ADMIN_BYPASS price waiver.
    return ViewerContext(
        user_id=int(user_id),
        is_global_admin=bool(admin_flag or admin_bypass),
        global_admin_acl=bool((admin_flag or admin_bypass) and admin_bypass),
        admin_run=bool(explicit_admin),
    )


async def _provider_context(service: Any, order: Order, *,
                            duration_seconds: int | None = None
                            ) -> OfferContext | None:
    """Real availability context for a fresh draft or an existing order.

    SHOP-AUCTION-01 B1: the claim/replacement price depends on the chosen
    term.  ``context_for_order`` derives the duration from ``order.quote``,
    but a just-created draft has no quote yet, so it would build the claim
    view for the product's **default** tier.  When the caller already knows
    the selected term (web ``/checkout`` body), use the same
    ``context_for_offer`` the panel/Telegram path uses so the offer, the
    invoice and pre-checkout all see the same tier price.
    """
    provider = getattr(service, "context_provider", None)
    if provider is None:
        return None
    try:
        builder = getattr(provider, "context_for_offer", None)
        if callable(builder) and duration_seconds is not None:
            chat_id = (getattr(order, "origin_chat_id", None)
                       or getattr(order, "chat_id", None))
            value = builder(
                order.product_key,
                user_id=int(order.buyer_user_id),
                chat_id=chat_id,
                duration_seconds=int(duration_seconds),
                exclude_order_id=order.order_id)
        else:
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


def _tier_word(count: int) -> str:
    if count % 10 == 1 and count % 100 != 11:
        return "тариф"
    if count % 10 in (2, 3, 4) and count % 100 not in (12, 13, 14):
        return "тарифа"
    return "тарифов"


def _tier_prices(effective, *, only_purchasable: bool = False) -> list[int]:
    tiers = (effective.purchasable_tiers if only_purchasable
             else effective.tiers)
    return [int(tier.price_xtr) for tier in tiers
            if tier.price_xtr is not None]


def _reference_grid_missing(effective) -> bool:
    """A moderation reference row without its shared grid is not free."""
    return (getattr(effective, "pricing_issue", None) == "tiers_empty"
            and not effective.has_tiers)


def _price_label(effective) -> str:
    """Admin-table label (§5.3): explicit range for a tier grid.

    Owner correction 2026-12-04: unset/NULL price is free, not "cannot buy".
    A moderation reference row without a shared grid is a missing commercial
    configuration, not a product-level free price.
    """
    if (effective.price_state is PriceState.CONFIGURED
            and effective.pricing_mode.value == "free"):
        return "Бесплатно"
    if _reference_grid_missing(effective):
        return "Не настроено"
    if effective.price_state is PriceState.MISSING:
        return "Бесплатно"
    if effective.price_state is PriceState.INVALID:
        issue = effective.pricing_issue or "некорректная конфигурация"
        return f"Ошибка конфигурации: {issue}"
    prices = _tier_prices(effective)
    if prices:
        low, high = min(prices), max(prices)
        count = len(prices)
        if low == high == 0:
            return f"Бесплатно · {count} {_tier_word(count)}"
        if low == 0:
            return (f"от 0 ★ · {count} {_tier_word(count)}"
                    " (есть бесплатный)")
        if low == high:
            return f"{low} ★ · 1 тариф"
        return f"{low}–{high} ★ · {count} {_tier_word(count)}"
    if effective.price_xtr == 0:
        return "0 ★ — бесплатно"
    if effective.price_xtr is not None:
        return f"{effective.price_xtr} ★"
    return "Бесплатно"


def _storefront_price_label(effective) -> str:
    """Storefront label (§5.3): visible minimum, free tier is explicit."""
    if effective.price_state is PriceState.INVALID:
        return "Недоступно"
    if (effective.price_state is PriceState.CONFIGURED
            and effective.pricing_mode.value == "free"):
        return "Бесплатно"
    if _reference_grid_missing(effective):
        return "Не настроено"
    prices = _tier_prices(effective, only_purchasable=True)
    if prices:
        low = min(prices)
        if low == 0:
            return "от 0 ★ · есть бесплатный"
        return f"от {low} ★"
    if effective.has_tiers:
        return "Нет доступных тарифов"
    if effective.price_xtr is None or int(effective.price_xtr) == 0:
        return "Бесплатно"
    return f"{int(effective.price_xtr)} ★"


def _enabled_mode(effective, chat_id: int | None) -> str:
    """Editor axis: inherit (no local value) / on / off."""
    if chat_id is not None and effective.enabled_source.value.startswith(
            "global_"):
        return "inherit"
    return "on" if effective.enabled else "off"


def _product_availability(effective, spec, chat_id: int | None, *,
                          vote_ready: bool | None = None) -> dict[str, Any]:
    reasons: list[str] = []
    if not effective.enabled:
        reasons.append(UnavailableReason.PRODUCT_DISABLED.value)
    # Missing price is a valid free product (owner correction 2026-12-04).
    # Only an invalid stored value is a configuration error.
    if effective.price_state is PriceState.INVALID:
        if effective.pricing_issue in ("config_unavailable",
                                       "scope_unavailable"):
            reasons.append(UnavailableReason.CONFIG_INCOMPLETE.value)
        elif effective.pricing_issue == "config_pending_migration":
            reasons.append(UnavailableReason.CONFIG_PENDING_MIGRATION.value)
        elif effective.pricing_issue == "action_price_missing":
            reasons.append(UnavailableReason.ACTION_PRICE_MISSING.value)
        else:
            reasons.append(UnavailableReason.INVALID_PRICE.value)
    elif (effective.price_state is PriceState.MISSING
          and getattr(effective, "pricing_issue", None) == "tiers_empty"):
        # A moderation reference row without a shared grid is a missing
        # commercial configuration, not an intentionally free product.
        reasons.append(UnavailableReason.INVALID_PRICE.value)
    if spec.scope is ProductScope.CHAT and chat_id is None:
        reasons.append(UnavailableReason.INVALID_SCOPE.value)
    if (effective.has_tiers and not effective.purchasable_tiers
            and effective.pricing_mode.value != "free"):
        indefinite_only = bool(effective.tiers) and all(
            tier.indefinite and not action_supports_indefinite(
                effective.spec, effective.action_key)
            for tier in effective.tiers)
        reasons.append(
            UnavailableReason.INDEFINITE_UNSUPPORTED.value
            if indefinite_only else UnavailableReason.TIER_DISABLED.value)
    requires_vote = bool(spec.requires_vote)
    voting_available: bool | None = None
    if requires_vote:
        voting_available = vote_ready
        if vote_ready is False:
            reasons.append(UnavailableReason.VOTE_UNAVAILABLE.value)
    if any(value in reasons for value in (
            UnavailableReason.INVALID_PRICE.value,
            UnavailableReason.ACTION_PRICE_MISSING.value,
            UnavailableReason.CONFIG_INCOMPLETE.value,
            UnavailableReason.CONFIG_PENDING_MIGRATION.value)):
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
        "vote_ready": (voting_available if requires_vote else None),
        "voting": {
            "required": requires_vote,
            "available": voting_available,
            "reasons": [UnavailableReason.VOTE_UNAVAILABLE.value]
                       if requires_vote and voting_available is False else [],
        },
        "note": ("Финальную доступность слота, прав, цели и исполнения "
                 "проверит сервер при оформлении."),
    }


def _tier_payloads(effective, *, owner_privilege: bool = False
                   ) -> list[dict[str, Any]]:
    """Canonical tier rows for every consumer (both ``id`` and ``tier_id``).

    An indefinite tariff stays visible with its stored name/price, but when the
    product's executor cannot represent an unbounded term it is explicitly
    ``available=false`` with a machine reason instead of a buy affordance.
    The public effective price is never rewritten by the owner privilege;
    ``privilege_label``/``payable_price_xtr`` describe the personal waiver.
    """
    rows: list[dict[str, Any]] = []
    for tier in effective.tiers:
        payload = tier.as_payload()
        price = effective.tier_effective_price(tier)
        payload["base_price_xtr"] = payload.get("price_xtr")
        payload["effective_price_xtr"] = price
        payload["effective_free"] = price == 0
        payload["free_reason"] = (effective.free_reason(
            indefinite=bool(tier.indefinite)) if price == 0 else "")
        privilege = tier_privilege_label(
            effective, tier, owner_privilege=owner_privilege)
        payload["privilege_label"] = privilege
        payload["payable_price_xtr"] = (
            0 if privilege else price)
        if tier.indefinite and not action_supports_indefinite(
                effective.spec, effective.action_key):
            payload["available"] = False
            payload["unavailable_reason"] = (
                UnavailableReason.INDEFINITE_UNSUPPORTED.value)
        if tier.indefinite and effective.indefinite_blocked:
            payload["available"] = False
            payload["unavailable_reason"] = (
                UnavailableReason.INDEFINITE_UNSUPPORTED.value)
        rows.append(payload)
    return rows


def _product_payload(effective, chat_id: int | None, *,
                     vote_ready: bool | None = None,
                     updated_at: str | None = None,
                     owner_privilege: bool = False) -> dict[str, Any]:
    spec = effective.spec
    privilege = product_privilege_label(
        effective, owner_privilege=owner_privilege)
    fixed_public = (effective.price_xtr
                    if effective.price_state is PriceState.CONFIGURED
                    and not effective.has_tiers else None)
    return {
        "key": spec.key.value,
        "title": spec.title,
        "summary": spec.summary,
        "explainer": str(getattr(spec, "explainer", "") or spec.summary),
        "how_to": str(getattr(spec, "how_to", "") or ""),
        "examples": list(getattr(spec, "examples", ()) or ()),
        "scope": spec.scope.value,
        "scope_label": ("Во всех чатах" if spec.scope is ProductScope.GLOBAL
                        else "В выбранном чате"),
        "slot": spec.slot.value,
        "directives": [d.value for d in spec.allowed_directives],
        "min_duration_seconds": spec.min_duration_seconds,
        "max_duration_seconds": spec.max_duration_seconds,
        "max_term_seconds": getattr(spec, "max_term_seconds", None),
        "default_duration_seconds": spec.default_duration_seconds,
        "requires_vote": bool(spec.requires_vote),
        # Цель нужна sensitive-товарам (moderation/vote); prompt-поле
        # рендерится и проверяется только по явным метаданным товара
        # (requires_prompt). Пакет генераций промпт для покупки не требует.
        "requires_target": spec.key in TARGET_REQUIRED_PRODUCTS,
        "requires_prompt": bool(spec.requires_prompt),
        "enabled": bool(effective.enabled),
        "enabled_source": effective.enabled_source.value,
        "pricing_mode": effective.pricing_mode.value,
        "pricing_source": effective.pricing_source.value,
        "pricing_issue": effective.pricing_issue,
        "payment_mode": effective.payment_mode,
        "payment_source": effective.payment_source,
        "payment_override": effective.payment_override,
        "payment_issue": effective.payment_issue,
        "global_payment_mode": effective.global_payment_mode,
        "saved_pricing_mode": effective.saved_pricing_mode,
        "saved_price_xtr": effective.saved_price_xtr,
        "inherits": effective.pricing_source.value.startswith("global_"),
        "price_state": effective.price_state.value,
        "price_xtr": (effective.price_xtr
                      if effective.price_state is PriceState.CONFIGURED
                      and not effective.has_tiers else None),
        "price_label": _price_label(effective),
        "storefront_price_label": _storefront_price_label(effective),
        "price_semantics": _price_semantics(effective),
        "privilege_label": privilege,
        "payable_price_xtr": (0 if privilege else fixed_public),
        "enabled_mode": _enabled_mode(effective, chat_id),
        "tiers_supported": bool(spec.tiers_supported),
        "supports_indefinite": bool(spec.supports_indefinite),
        # CAS tokens the accepted r9 client reads: the effective config
        # revision of THIS product and the chat_params updated_at of the
        # current scope. Both are the same values the checkout endpoint
        # compares, so an unchanged save passes and a stale/forged one is 409.
        "revision": effective.revision,
        "config_revision": effective.revision,
        "updated_at": updated_at,
        "has_tiers": bool(effective.has_tiers),
        "tier_count": len(effective.tiers),
        "tier_min_xtr": (min(_tier_prices(effective))
                         if effective.tiers else None),
        "tier_max_xtr": (max(_tier_prices(effective))
                         if effective.tiers else None),
        "tiers": _tier_payloads(
            effective, owner_privilege=owner_privilege),
        "default_tier_duration": effective.default_tier_duration,
        "availability": _product_availability(
            effective, spec, chat_id, vote_ready=vote_ready),
    }


def _catalog_product_effective(catalog: Any, spec: Any) -> Any:
    """Resolve the product row without conflating it with a concrete action.

    Moderation is a single product with one shared duration grid; the catalog
    returns the shared-grid reference when this scope already uses canonical
    action rules (never the legacy product-level mode ``free`` with empty
    tiers).  Legacy scopes keep their historical resolution.  A concrete action
    is resolved separately and keeps its own four-mode rule / one-shot price.
    """
    return catalog.effective(spec.key)


def _moderation_storefront_block(catalog: Any, spec: Any,
                                 chat_id: int | None, *,
                                 reference: Any = None,
                                 vote_ready: bool | None = None,
                                 updated_at: str | None = None,
                                 owner_privilege: bool = False
                                 ) -> dict[str, Any] | None:
    """Server-resolved shared grid + per-action rows for the storefront.

    The UI displays the effective tier names/prices/modes from this payload;
    it never computes a price.  The final price of a concrete action is the
    same value the semantic intake/checkout resolves with ``action_key``.
    ``display_actions`` contains only currently available purchase variants
    with their truthful commercial conditions (free/free-period/grid/fixed).
    """
    if getattr(spec, "key", None) is not ProductKey.MODERATION:
        return None
    if reference is None:
        getter = getattr(catalog, "moderation_reference", None)
        reference = getter() if callable(getter) else None
    actions: list[dict[str, Any]] = []
    for action_key in (*MODERATION_DURATION_ACTIONS,
                       *MODERATION_ONESHOT_ACTIONS):
        effective = catalog.effective(ProductKey.MODERATION,
                                      action_key=action_key)
        actions.append(_action_payload(
            effective, action_key, chat_id, vote_ready=vote_ready,
            updated_at=updated_at, owner_privilege=owner_privilege))
    grid_tiers = (_tier_payloads(
        reference, owner_privilege=owner_privilege)
        if reference is not None and bool(
            getattr(reference, "has_tiers", False)) else [])
    return {
        "shared_tiers": grid_tiers,
        # A fixed-price product has no tier grid even when moderation metadata
        # is present; the frontend must not treat [] as an active empty grid.
        "has_shared_tier_grid": bool(grid_tiers),
        "long_actions": [row for row in actions
                         if row.get("kind") == "duration"],
        "one_shot_actions": [row for row in actions
                             if row.get("kind") == "one_shot"],
        "display_actions": moderation_action_views(
            catalog, owner_privilege=owner_privilege),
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


def _moderation_price_reset_keys(spec: Any) -> tuple[str, ...]:
    """Every local moderation key that "return to global" must delete.

    Availability switches (product/action ``enabled``) are a separate owner
    choice and stay untouched; only the price unit of the scope is removed.
    """
    keys = [
        f"shop.products.{spec.key.value}.pricing_mode",
        spec.price_setting_key,
        spec.tiers_setting_key,
        product_payment_mode_key(spec.key),
    ]
    for action in (*MODERATION_DURATION_ACTIONS,
                   *MODERATION_ONESHOT_ACTIONS):
        keys.extend([
            moderation_mode_key(action),
            moderation_free_upto_key(action),
            moderation_price_key(action),
            f"shop.moderation.actions.{action}.tiers",
        ])
    return tuple(keys)


def _local_pricing_keys(spec: Any) -> tuple[str, ...]:
    """The price keys whose presence means this scope owns its price."""
    if getattr(spec, "key", None) is ProductKey.MODERATION:
        return _moderation_price_reset_keys(spec)
    keys = [
        f"shop.products.{spec.key.value}.pricing_mode",
        spec.price_setting_key,
        spec.tiers_setting_key,
        product_payment_mode_key(spec.key),
    ]
    if getattr(spec, "key", None) is ProductKey.IMAGE_GENERATION \
            or str(getattr(spec, "key", "")) == "image_generation":
        keys.insert(1, "billing.image_pack_price_xtr")
    return tuple(keys)


def _only_dormant_legacy_free_keys(spec: Any, overrides: Mapping[str, Any],
                                   *, payment_marker_key: str,
                                   marker_token: str) -> bool:
    """True when chat overrides only hold an ignored legacy free marker.

    Explicit ``payment_mode='inherit'`` on a paid global layer ignores a
    legacy local ``pricing_mode=free``/zero product pair (no tiers/actions).
    Such preserved rows are not an active local override and must not show a
    false reset button.
    """
    if marker_token != PAYMENT_MODE_INHERIT:
        return False
    product_key = getattr(getattr(spec, "key", None), "value",
                          str(getattr(spec, "key", "")))
    legacy_keys = {
        f"shop.products.{product_key}.pricing_mode",
        spec.price_setting_key,
    }
    if product_key == "image_generation":
        legacy_keys.add("billing.image_pack_price_xtr")
    tiers_key = spec.tiers_setting_key
    relevant = [
        key for key in _local_pricing_keys(spec)
        if key in overrides and key != payment_marker_key
    ]
    if not relevant:
        return False
    for key in relevant:
        value = overrides.get(key)
        if key == tiers_key:
            if value not in (None, "", [], {}):
                return False
            continue
        if key not in legacy_keys:
            return False
        if key.endswith(".pricing_mode"):
            token = str(value).strip().lower() if isinstance(value, str) else ""
            if token != "free":
                return False
        else:
            if isinstance(value, bool):
                return False
            if value not in (None, "", 0, "0"):
                return False
    return True


def _has_active_local_pricing(spec: Any, *, chat_id: int | None,
                              overrides: Mapping[str, Any],
                              catalog: Any = None,
                              effective: Any = None) -> bool:
    """Whether this chat's own price/tier/rule unit is actually applied.

    The ``payment_mode`` marker is independent from saved pricing and is never
    itself a local price override.  Canonical resolver sources decide whether
    the local unit is active (paid/free layer), while dormant legacy free/zero
    markers under explicit inherit stay hidden.
    """
    if chat_id is None or not overrides:
        return False
    payment_marker_key = product_payment_mode_key(spec.key)
    marker_raw = overrides.get(payment_marker_key)
    marker_token = (str(marker_raw).strip().lower()
                    if isinstance(marker_raw, str) else "")
    meaningful = [
        key for key in _local_pricing_keys(spec)
        if key in overrides and key != payment_marker_key
    ]
    if not meaningful:
        return False
    if _only_dormant_legacy_free_keys(
            spec, overrides, payment_marker_key=payment_marker_key,
            marker_token=marker_token):
        return False
    local_sources = (ConfigSource.CHAT_PRODUCT, ConfigSource.CHAT_ACTION)
    if effective is None and catalog is not None:
        try:
            effective = catalog.effective(spec.key)
        except Exception:      # noqa: BLE001 — fall back to raw presence
            effective = None
    if catalog is None and effective is None:
        # Isolated callers without a resolver catalog: a present non-marker
        # local key is the only available signal.
        return True

    def _is_local(eff: Any) -> bool:
        return eff is not None and eff.pricing_source in local_sources

    def _free_layer_saved_local(eff: Any) -> bool:
        return bool(
            eff is not None
            and eff.payment_mode == PAYMENT_MODE_FREE
            and str(getattr(eff, "saved_pricing_source", "") or "")
            in ("chat_product", "chat_action"))

    candidates = []
    if effective is not None:
        candidates.append(effective)
    if spec.key is ProductKey.MODERATION and catalog is not None:
        for action in (*MODERATION_DURATION_ACTIONS,
                       *MODERATION_ONESHOT_ACTIONS):
            try:
                candidates.append(catalog.effective(
                    spec.key, action_key=action))
            except Exception:      # noqa: BLE001 — best-effort admin view
                continue
    if any(_is_local(eff) for eff in candidates):
        return True
    # While a free payment layer (service/global shop) is active, the saved
    # local price unit stays effective when paid returns; the editor must
    # still show its own source/reset for the active saved unit.
    if any(_free_layer_saved_local(eff) for eff in candidates):
        return True
    return False


def _raw_price_view(request: Request, spec: Any,
                    chat_id: int | None = None, *,
                    catalog: Any = None,
                    effective: Any = None) -> dict[str, Any]:
    """Raw saved price/tier state for the admin editor in the same scope."""
    cache = getattr(request.app.state, "cache", None)
    sentinel = object()
    raw_price = sentinel
    raw_tiers = sentinel
    resolver = getattr(get_shop_service(), "resolver", None)
    scope = (resolver.cached_scope(chat_id)
             if resolver is not None and chat_id is not None else None)
    overrides = scope.overrides if scope is not None else {}
    local_pricing_override = _has_active_local_pricing(
        spec, chat_id=chat_id, overrides=overrides, catalog=catalog,
        effective=effective)

    def raw_get(key: str) -> Any:
        if scope is not None and key in overrides:
            return overrides.get(key)
        if cache is not None and hasattr(cache, "get"):
            return cache.get(key, sentinel)
        return sentinel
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
                value = raw_get(key)
                if value is sentinel or value == "":
                    continue
                if value is None:
                    saw_explicit_null = True
                    continue
                raw_price = value
                break
            if raw_price is sentinel and saw_explicit_null:
                raw_price = None
            raw_tiers = raw_get(spec.tiers_setting_key)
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
        "local_pricing_override": local_pricing_override,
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
    # Admin free run bypasses the commercial price, but never a disabled
    # product, an unavailable execution prerequisite or a missing executor.
    out["admin_run_available"] = bool(
        service_ok and out.get("enabled") is not False
        and availability.get("state") != "unavailable")
    return out


def _action_payload(action_eff: Any, action_key: str,
                    chat_id: int | None, *,
                    vote_ready: bool | None = None,
                    updated_at: str | None = None,
                    owner_privilege: bool = False) -> dict[str, Any]:
    """Action-level editor row for the final four-mode/one-shot contract."""
    spec = action_eff.spec
    kind = action_eff.action_kind or (
        "duration" if action_key in MODERATION_DURATION_ACTIONS
        else "one_shot")
    mode = action_eff.pricing_mode.value
    display_row = moderation_action_display_row(
        action_eff, action_key, owner_privilege=owner_privilege)
    return {
        "key": action_key,
        "title": MODERATION_ACTION_TITLES.get(action_key, action_key),
        "kind": kind,
        "duration_policy": ("tiers" if kind == "duration" else "fixed_only"),
        "needs_action_price": bool(
            kind == "one_shot"
            and action_eff.price_state is not PriceState.CONFIGURED
            and not (
                action_eff.saved_price_state is not None
                and action_eff.saved_price_state is PriceState.CONFIGURED)
            and action_eff.saved_pricing_issue != "action_price_missing"),
        "needs_action_price_saved": bool(
            kind == "one_shot"
            and (
                (action_eff.saved_price_state is not None
                 and action_eff.saved_price_state is not PriceState.CONFIGURED)
                or action_eff.saved_pricing_issue == "action_price_missing")),
        "price_parameter": (moderation_price_key(action_key)
                            if kind == "one_shot" else None),
        "mode_parameter": (moderation_mode_key(action_key)
                           if kind == "duration" else None),
        "free_upto_parameter": (moderation_free_upto_key(action_key)
                                if kind == "duration" else None),
        "tiers_supported": bool(kind == "duration"),
        "supports_indefinite": bool(
            kind == "duration"
            and action_supports_indefinite(spec, action_key)),
        "min_duration_seconds": int(spec.min_duration_seconds or 0),
        "max_duration_seconds": spec.max_duration_seconds,
        "max_term_seconds": getattr(spec, "max_term_seconds", None),
        "pricing_mode": mode,
        "mode": mode,
        "payment_mode": action_eff.payment_mode,
        "payment_source": action_eff.payment_source,
        "payment_override": action_eff.payment_override,
        "saved_pricing_mode": action_eff.saved_pricing_mode,
        "saved_pricing_source": action_eff.saved_pricing_source,
        "saved_price_xtr": action_eff.saved_price_xtr,
        "saved_price_state": (
            action_eff.saved_price_state.value
            if action_eff.saved_price_state is not None else None),
        "saved_pricing_issue": action_eff.saved_pricing_issue,
        "saved_free_upto_seconds": action_eff.saved_free_upto_seconds,
        "free_upto_seconds": action_eff.free_upto_seconds,
        "pricing_source": action_eff.pricing_source.value,
        "pricing_issue": action_eff.pricing_issue,
        "price_state": action_eff.price_state.value,
        "price_xtr": action_eff.price_xtr,
        "price_label": _price_label(action_eff),
        "storefront_price_label": _storefront_price_label(action_eff),
        "condition_label": (display_row.get("condition_label", "")
                            if display_row else ""),
        "display_available": display_row is not None,
        "privilege_label": (display_row.get("privilege_label", "")
                            if display_row else ""),
        "inherits": action_eff.pricing_source.value.startswith("global_"),
        "revision": action_eff.revision,
        "config_revision": action_eff.revision,
        "updated_at": updated_at,
        "tiers": _tier_payloads(
            action_eff, owner_privilege=owner_privilege),
        "enabled": bool(action_eff.enabled),
        "enabled_source": action_eff.enabled_source.value,
        "enabled_mode": _enabled_mode(action_eff, chat_id),
        "indefinite_blocked": bool(action_eff.indefinite_blocked),
        "availability": _product_availability(
            action_eff, spec, chat_id, vote_ready=vote_ready),
    }


def _bid_revision(conflict: Any) -> str | None:
    if not conflict or conflict.state.value not in ('exclusive', 'blocked'):
        return None
    # A new holder can have the same revision and price as its predecessor.
    facts = (conflict.holder_order_id, conflict.revision, conflict.active_until,
             conflict.current_bid_xtr, conflict.required_xtr, conflict.biddable)
    return hashlib.sha256(json.dumps(facts).encode()).hexdigest()


def _conflict_payload(offer: Any) -> dict[str, Any] | None:
    """SHOP-AUCTION-01: live holder/bid/replacement price for the storefront."""
    conflict = getattr(offer, "conflict", None)
    if conflict is None:
        return None
    state = str(getattr(getattr(conflict, "state", ""), "value",
                        getattr(conflict, "state", "")) or "")
    required = getattr(conflict, "required_xtr", None)
    return {
        "state": state,
        "resource_key": conflict.resource_key,
        "holder_user_id": conflict.holder_user_id,
        "holder_label": conflict.holder_label,
        "bid_revision": _bid_revision(conflict),
        "active_until": _ts_iso(conflict.active_until),
        "current_bid_xtr": int(conflict.current_bid_xtr or 0),
        "required_xtr": required,
        "factor_millis": int(conflict.factor_millis or 0),
        "tier_price_xtr": getattr(conflict, "tier_price_xtr", None),
        "biddable": bool(conflict.biddable),
        "protected": bool(conflict.protected),
        "protected_reason": conflict.protected_reason,
        "revision": int(conflict.revision or 0),
        "price_label": (None if required is None else
                        ("Бесплатно" if int(required) == 0
                         else f"{int(required)} ★")),
    }


async def _catalog_conflict(service: Any, user, product_key: Any,
                            chat_id: int | None, *, tiers=()) -> dict[str, Any] | None:
    provider = getattr(service, "context_provider", None)
    builder = getattr(provider, "context_for_offer", None)
    if not callable(builder):
        return None
    try:
        context = builder(product_key, user_id=int(user.id), chat_id=chat_id)
        if hasattr(context, "__await__"):
            context = await context
        if context is None:
            return None
        conflict = context.conflict
        if not conflict:
            return None
        payload = _conflict_payload(context)
        uid = conflict.holder_user_id
        if uid == int(user.id):
            payload['holder_label'] = 'Вы'
        elif uid and not conflict.holder_label:
            names = await _identity_labels([uid])
            payload['holder_label'] = names.get(uid, 'Другой участник')
        if conflict.biddable:
            # Use the same typed provider as checkout, including self/owner
            # pricing. Never combine tariff rows from two different holders.
            for tier in tiers:
                if tier.get('available') is False or tier.get('enabled') is False:
                    continue
                selected = builder(product_key, user_id=int(user.id), chat_id=chat_id,
                                   duration_seconds=tier.get('duration_seconds'))
                if inspect.isawaitable(selected):
                    selected = await selected
                view = selected.conflict
                if not view or not view.biddable or (
                        view.holder_order_id, view.revision, view.current_bid_xtr
                ) != (conflict.holder_order_id, conflict.revision, conflict.current_bid_xtr):
                    return {'state': 'unavailable'}
                tier['required_xtr'] = view.required_xtr
                tier['bid_revision'] = _bid_revision(view)
    except Exception:      # noqa: BLE001 — storefront shows no live bid
        logger.info("[shop-web] conflict view unavailable | product=%s | %s",
                    getattr(product_key, "value", product_key),
                    "error")
        return {'state': 'unavailable'}
    return payload


async def _catalog_payload(request: Request, user,
                           chat_id: int | None) -> dict[str, Any]:
    service = get_shop_service()
    catalog = await _catalog_for(service, chat_id)
    admin_flag = _is_global_admin(request, user)
    vote_ready = await _service_vote_ready(service, chat_id)
    products = []
    scope_updated = getattr(catalog.scope, "updated_at", None)
    for spec in catalog.products:
        effective = _catalog_product_effective(catalog, spec)
        # Disabled products disappear from the user storefront; the admin
        # management overview keeps the full catalog (owner directive §2).
        if not bool(getattr(effective, "enabled", True)):
            continue
        payload = _product_payload(
            effective, chat_id,
            vote_ready=vote_ready, updated_at=scope_updated,
            owner_privilege=admin_flag)
        payload["conflict"] = await _catalog_conflict(
            service, user, spec.key, chat_id, tiers=payload['tiers'])
        moderation = _moderation_storefront_block(
            catalog, spec, chat_id, reference=effective,
            vote_ready=vote_ready, updated_at=scope_updated,
            owner_privilege=admin_flag)
        if moderation is not None:
            payload["moderation"] = moderation
            # The product row is a reference grid; a concrete action (and its
            # final price) is selected before checkout.
            payload["requires_action"] = True
        products.append(_enrich_product(
            payload,
            executor_available=_executor_available(service, spec.key.value)))
    from services import shop_auction
    global_pm = catalog.global_payment_mode()
    return {
        "ok": True,
        "currency": "XTR",
        "chat_id": chat_id,
        "catalog_version": _catalog_version(catalog),
        "updated_at": scope_updated,
        "is_global_admin": admin_flag,
        # One server-resolved owner-free privilege for the storefront and the
        # checkout modal; ordinary members in the same chat get false and pay
        # the scoped per-chat price.
        "owner_privilege": admin_flag,
        "payment_mode": _payment_mode_payload(
            global_pm, can_edit=admin_flag),
        "checkout": _checkout_state(service),
        "auction": shop_auction.auction_settings(catalog).as_payload(),
        "products": products,
    }


async def _service_vote_ready(service: Any,
                              chat_id: int | None) -> bool | None:
    """Единый runtime-источник готовности голосования для всех потребителей."""
    checker = getattr(service, "vote_ready", None)
    if not callable(checker):
        return None
    try:
        return await checker(chat_id)
    except Exception:      # noqa: BLE001 — неизвестно, не «доступно»
        return None


def _catalog_version(catalog: Any) -> str | None:
    getter = getattr(catalog, "catalog_version", None)
    if not callable(getter):
        return None
    try:
        return str(getter())
    except Exception:      # noqa: BLE001 — версия недоступна, не подделываем
        return None


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _ts_iso(value: Any) -> str | None:
    """Epoch seconds → ISO-8601 UTC (durable directive/vote timestamps)."""
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError):
        return None
    if numeric <= 0:
        return None
    return datetime.utcfromtimestamp(numeric).replace(
        tzinfo=None).isoformat() + "Z"


def _image_billing_view(catalog: Any = None) -> dict[str, Any] | None:
    """Canonical image package settings for the product editor (scoped)."""
    try:
        from services import image_credits
        if catalog is not None:
            effective = catalog.effective(ProductKey.IMAGE_GENERATION)
            price = (effective.price_xtr
                     if effective.price_state is PriceState.CONFIGURED
                     else None)
            state = ("invalid" if effective.price_state is PriceState.INVALID
                     else ("missing" if price is None else "configured"))
            pack_size = int(effective.pack_size or 1)
            free_daily = catalog.setting(
                "limits.image_free_per_user_per_chat_daily", 1)
            stars_enabled = bool(effective.enabled)
        else:
            state, price = image_credits.pack_price_state()
            pack_size = image_credits.pack_size()
            free_daily = image_credits.free_daily_limit()
            stars_enabled = image_credits.stars_enabled()
        if state == "invalid":
            label = "Цена настроена некорректно"
        elif price is None:
            label = "Цена не задана — бесплатно"
        elif int(price) == 0:
            label = "Бесплатно"
        else:
            label = f"{int(price)} ★"
        return {
            "pack_size": pack_size,
            "free_daily": free_daily,
            "stars_enabled": stars_enabled,
            "resume_pending": image_credits.resume_pending_request(),
            "price_state": state,
            "price_xtr": price,
            "price_label": label,
        }
    except Exception:      # noqa: BLE001 — honest unknown, not fake defaults
        return None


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


def _vote_closes_at(order: Order) -> datetime | None:
    """Actual vote end from durable ``shop_votes`` (not the role quote TTL)."""
    try:
        from handlers.shop_votes import get_shop_intake, get_shop_lifecycle
        from services import shop_panel as _shop_panel
        store = getattr(get_shop_lifecycle(), "store", None)
        if store is None:
            intake = get_shop_intake()
            store = getattr(intake, "store", None) or getattr(
                intake, "_store", None)
        latest = None
        batch = getattr(store, "latest_for_orders", None)
        if callable(batch):
            latest = (batch([str(order.order_id)]) or {}).get(
                str(order.order_id))
        if latest is None:
            list_for_order = getattr(store, "list_for_order", None)
            if not callable(list_for_order):
                return None
            votes = list(list_for_order(str(order.order_id)))
            if not votes:
                return None
            latest = votes[-1]
        return _shop_panel.vote_deadline(latest)
    except Exception:      # noqa: BLE001 — vote time absent is not invented
        return None


def _order_status_tone(status: str, *, active: bool,
                       status_label: str) -> str:
    if status_label == "Отменено":
        return "muted"
    if status_label.startswith("Заменена новой услугой"):
        return "warn"
    if active:
        return "ok"
    return _STATUS_TONES.get(status, "muted")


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
    # Execution is a real subsequent state for free and paid orders, not a
    # permanent "launched"/"paid" flag. Check it before the payment branch.
    if order.status is OrderStatus.DELIVERED:
        return "delivered"
    if order.status is OrderStatus.EXECUTING:
        return "executing"
    if order.payment is not None or order.financial_state is FinancialState.STARS_PAID:
        return "paid"
    free_authorized = (
        order.financial_state in (FinancialState.ZERO_PRICE,
                                  FinancialState.ADMIN_BYPASS)
        or order.status is OrderStatus.AUTHORIZED_UNPAID)
    if free_authorized:
        return "authorized_unpaid"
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
            # Support text is buyer finance. Resolve it for the actual viewer
            # so paysupport_text applies its own ACL; a local chat admin must
            # not inherit the buyer's "Подтверждено Stars" line.
            support_text = await service.paysupport_text(
                order_id=order.order_id,
                requesting_user_id=int(viewer_id))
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
    can_view_amount = bool(
        viewer_is_buyer or viewer_is_payer or viewer_is_admin)
    # The payable invoice URL belongs only to the buyer or confirmed payer.
    # A global admin may inspect order amounts/history, but not reopen the
    # buyer's Stars invoice from the admin journal.
    can_view_invoice = bool(viewer_is_buyer or viewer_is_payer)
    amount_out = amount if can_view_amount else None
    price_display = order_price_display(order)
    detail = ""
    active = False
    active_state = "inactive"
    active_until_iso = None
    indefinite = False
    status_label = _STATUS_LABELS.get(status, status)
    status_tone = _STATUS_TONES.get(status, "muted")
    can_cancel = False
    cancel_kind: str | None = None
    cancel_label: str | None = None
    try:
        from services import shop_panel as _shop_panel
        detail = _shop_panel.order_detail(order)
        indefinite = _shop_panel.order_indefinite(order)
        store = getattr(getattr(service, "orders", None), "store", None)
        late_state = _shop_panel.late_refund_states_for(store, [order]).get(
            str(order.order_id))
        replaced_at = _shop_panel.replacement_moments_for(
            store, [order]).get(str(order.order_id))
        moment_chat = (order.chat_id if order.chat_id is not None
                       else getattr(order, "origin_chat_id", None))
        now = datetime.now(timezone.utc)
        effect_product = bool(
            order.product_key in (
                _shop_panel.EFFECT_SESSION_PRODUCTS | {ProductKey.MODERATION}))
        cancelled = _shop_panel.is_cancelled_session(order)
        live_effect = False
        if (effect_product and order.status is OrderStatus.DELIVERED
                and not cancelled and replaced_at is None):
            live_effect = await _shop_panel.order_effect_live(order)
        if replaced_at is None:
            if status == "delivered":
                if effect_product:
                    if not cancelled and live_effect:
                        active = True
                        active_state = "active"
                elif not cancelled:
                    until = _shop_panel.order_active_until(order, now=now)
                    if indefinite or until is not None:
                        active = True
                        active_state = "active"
            elif status in ("vote_open", "awaiting_owner"):
                active = True
                active_state = "pending"
            elif status in ("paid", "authorized_unpaid", "executing"):
                duration = int(getattr(quote, "duration_seconds", 0) or 0) \
                    if quote is not None else 0
                until = _shop_panel.order_active_until(order, now=now)
                if until is not None or duration <= 0:
                    active = True
                    active_state = "pending"
        if active:
            if status in ("vote_open", "awaiting_owner"):
                until = _vote_closes_at(order)
                if until is None:
                    until = _shop_panel.order_active_until(order, now=now)
            else:
                until = _shop_panel.order_active_until(order, now=now)
            if until is not None:
                active_until_iso = _iso(until)
        vote_status = status in (
            "vote_open", "awaiting_owner", "owner_rejected", "vote_rejected",
            "vote_failed", "vote_cancelled", "vote_executed", "vote_expired")
        if replaced_at is not None:
            status_label = _shop_panel.replacement_aware_status(
                order, replaced_at=replaced_at,
                late_refund_state=late_state, now=now,
                chat_id=moment_chat)
            status_tone = _order_status_tone(
                status, active=False, status_label=status_label)
        elif order.status is OrderStatus.DELIVERED and not vote_status:
            if cancelled:
                status_label = "Отменено"
                status_tone = "muted"
            elif active:
                status_label = _shop_panel.presentation_status(
                    order, live=(live_effect if effect_product else None),
                    late_refund_state=late_state, now=now,
                    chat_id=moment_chat)
                status_tone = "ok"
            else:
                status_label = _STATUS_LABELS.get(status, status)
                status_tone = _order_status_tone(
                    status, active=False, status_label=status_label)
        else:
            status_label = _STATUS_LABELS.get(status, status)
            status_tone = _order_status_tone(
                status, active=active, status_label=status_label)
        if replaced_at is None and not cancelled:
            if (effect_product and order.status is OrderStatus.DELIVERED
                    and live_effect):
                can_cancel = True
                cancel_kind = "stop"
                cancel_label = "Остановить"
            elif _shop_panel.cancellable(order):
                can_cancel = True
                cancel_kind = "cancel"
                cancel_label = "Отменить"
    except Exception:      # noqa: BLE001 — presentation enrichment is safe
        detail = detail if isinstance(detail, str) else ""
    return {
        "order_id": order.order_id,
        "product_key": getattr(order.product_key, "value", str(order.product_key)),
        "product_title": spec_title,
        "detail": detail,
        "scope": (quote.scope.value if quote is not None else None),
        "chat_id": order.chat_id,
        "status": order.status.value,
        "financial_state": order.financial_state.value,
        "display_status": status,
        "active": active,
        "active_state": active_state,
        "active_until": active_until_iso,
        "indefinite": indefinite,
        "can_cancel": can_cancel,
        "cancel_kind": cancel_kind,
        "cancel_label": cancel_label,
        "status_label": status_label,
        "status_tone": status_tone,
        "amount_xtr": amount_out,
        "currency": "XTR" if amount_out is not None else None,
        # Purchase-time commercial snapshot (frozen quote/list price), never
        # recalculated from the current catalog. Only the order's buyer,
        # confirmed payer or global admin may see the amounts.
        "price_display_label": (price_display.display_label
                                if can_view_amount else None),
        "list_price_xtr": (price_display.public_price_xtr
                           if can_view_amount else None),
        "payable_price_xtr": (price_display.payable_price_xtr
                              if can_view_amount else None),
        "privilege_label": (price_display.privilege_label
                            if can_view_amount else ""),
        # Сумму видит только покупатель/подтверждённый плательщик (или
        # глобальный admin в пределах своего контракта). Оба пути (list/detail)
        # уже отфильтрованы; флаг выводится из фактической связи, а не
        # захардкожен, чтобы UI не доверял ему слепо.
        "viewer_is_buyer": viewer_is_buyer,
        "viewer_is_payer": viewer_is_payer,
        "can_view_amount": can_view_amount,
        "is_free_authorization": bool(order.is_free_authorization),
        "duration_seconds": (quote.duration_seconds if quote is not None
                             else None),
        "tier_label": (quote.tier_label if quote is not None else None),
        "created_at": _iso(order.created_at),
        "updated_at": _iso(order.updated_at),
        "refund": {
            "state": _refund_state(order, entries),
            # The refund amount is buyer finance and follows the same
            # can_view_amount gate as the order amount.
            "amount_xtr": (order.refund.amount_xtr
                           if can_view_amount and order.refund is not None
                           else None),
        },
        "invoice_link": (
            order.invoice_link
            if (can_view_invoice
                and order.status is OrderStatus.AWAITING_PAYMENT
                and order.payment is None and order.invoice_link)
            else None),
        "invoice_reopenable": bool(
            can_view_invoice
            and order.status is OrderStatus.AWAITING_PAYMENT
            and order.payment is None and order.invoice_link),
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


def _cancel_unstarted_quote(service: Any, order: Order, reason: str) -> None:
    """Cancel a quote that never advanced to a real checkout.

    A failed preflight/invoice validation must not leave a ``quoted`` row in
    the buyer's purchase history or the active count. If the order already
    moved to ``awaiting_payment``, an invoice may exist: leave it to the
    payment/refund lifecycle instead of cancelling a payable order.
    """
    try:
        current = service.orders.store.get(order.order_id)
    except Exception:      # noqa: BLE001 — cleanup is best-effort
        return
    if current is None or current.status is not OrderStatus.QUOTED:
        return
    _cancel_draft(service, current, reason)


def _cancel_failed_free_authorization(service: Any, order: Order,
                                      reason: str) -> None:
    """Release an unconfirmed free/admin run (no Stars invoice exists).

    The free path moves ``quoted`` -> ``awaiting_payment`` before
    ``authorize_free`` validates availability/avatar payload. A failure there
    would otherwise leave a false "Ожидаю оплату" order. A real payment or a
    completed authorization is never cancelled.
    """
    try:
        current = service.orders.store.get(order.order_id)
    except Exception:      # noqa: BLE001 — cleanup is best-effort
        return
    if current is None:
        return
    if current.status is OrderStatus.QUOTED:
        _cancel_draft(service, current, reason)
        return
    if current.status is not OrderStatus.AWAITING_PAYMENT:
        return
    if current.payment is not None:
        return
    if current.financial_state not in (FinancialState.NONE,
                                       FinancialState.AWAITING_PAYMENT):
        return
    _cancel_draft(service, current, reason)


def _clarification_response(parameter: str, question: str | None) -> dict[str, Any]:
    """Typed pre-payment question for a web TASK checkout (no order/invoice)."""
    prompt = str(question or "").strip() or CONTENT_QUESTION
    return {
        "status": "clarification_required",
        "parameter": str(parameter or "other"),
        "question": prompt,
        "message": (
            f"Уточните поручение: {prompt} "
            "Добавьте ответ к описанию и повторите покупку или уточните "
            "в чате."),
    }


def _plan_unavailable(reason: str, message: str | None = None) -> dict[str, Any]:
    return {
        "status": "plan_unavailable",
        "reason": str(reason or "task_plan_unavailable"),
        "message": message or (
            "Не удалось собрать поручение. Измените описание и повторите."),
    }


async def _prepare_task_plan(
    service: Any,
    *,
    product_key: str,
    target: dict[str, Any] | None,
    chat_id: int | None,
    user_id: int,
    duration_seconds: int | None,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
    """Compile a web TASK plan before any draft/quote/invoice.

    ``(plan, None)`` freezes a real plan; ``(None, response)`` is a typed
    question or an honest refusal and no order exists. Non-task products are
    untouched. A web TASK checkout never proceeds on an unplanned payload:
    without the shared planner it closes with a chat instruction instead of
    charging and relying on the post-payment refund net.
    """
    try:
        spec = service.catalog.get_spec(product_key)
    except Exception:      # noqa: BLE001 — unknown_product is handled below
        return None, None
    if spec.key is not ProductKey.TASK:
        return None, None
    if spec.scope is ProductScope.CHAT and chat_id is None:
        # Let _create_order_quote return the existing chat_required response;
        # no model call and no order are needed.
        return None, None
    normalized = _normalize_product_payload_compat(
        _map_web_payload(target), chat_id=chat_id)
    if normalized is None:
        if not target:
            return None, _clarification_response("content", CONTENT_QUESTION)
        # A malformed payload keeps the existing payload_invalid response.
        return None, None
    text = str(normalized.get("text") or normalized.get("description")
               or "").strip()
    if not text:
        return None, _clarification_response("content", CONTENT_QUESTION)

    compile_plan = getattr(service, "compile_task_plan", None)
    planner_available = getattr(service, "task_planner_available", None)
    if not callable(compile_plan) or not callable(planner_available) \
            or not planner_available():
        return None, _plan_unavailable(
            "planner_unavailable",
            "Собрать поручение в Mini App пока нельзя: уточните параметры "
            "в чате.")
    compile_duration = duration_seconds
    if compile_duration is None:
        try:
            compile_duration = int(spec.default_duration_seconds)
        except (TypeError, ValueError):
            compile_duration = None
    try:
        plan = await compile_plan(
            chat_id=chat_id, text=text,
            duration_seconds=compile_duration, buyer_user_id=user_id)
    except PlanClarificationRequired as exc:
        return None, _clarification_response(exc.parameter, exc.question)
    except TaskPlanUnavailable as exc:
        logger.info("[shop-web] task plan unavailable | reason=%s", exc.reason)
        return None, _plan_unavailable("task_plan_unavailable")
    except Exception as exc:      # noqa: BLE001 — no stack trace to the client
        logger.warning("[shop-web] task plan compile failed | %s",
                       exc.__class__.__name__)
        return None, _plan_unavailable("task_plan_unavailable")
    if not isinstance(plan, Mapping) or not plan:
        return None, _plan_unavailable("task_plan_unavailable")
    return dict(plan), None


class CheckoutStale(HTTPException):
    """409 CAS/доступность: клиент видел другой снимок каталога."""

    def __init__(self, code: str, current: dict[str, Any] | None = None):
        detail: dict[str, Any] = {"code": code, "status": "stale"}
        if current:
            detail.update(current)
        super().__init__(status_code=409, detail=detail)


async def _assert_checkout_cas(
    service: Any,
    catalog: ShopCatalog,
    body: "CheckoutRequest",
    *,
    chat_id: int | None,
) -> None:
    """Enforce tier_id + catalog_version + config_revision + updated_at.

    Runs against the authoritative scoped snapshot *before* a draft/quote
    exists; a stale/forged/replayed request never charges.
    """
    current_version = _catalog_version(catalog)
    if body.catalog_version and current_version \
            and str(body.catalog_version) != current_version:
        raise CheckoutStale("catalog_version_conflict",
                            {"current_catalog_version": current_version})
    scope = getattr(catalog, "scope", None)
    current_updated = getattr(scope, "updated_at", None)
    if body.expected_updated_at is not None:
        expected = body.expected_updated_at.strip() or None
        if (expected or None) != (current_updated or None):
            raise CheckoutStale(
                "config_conflict",
                {"current_updated_at": current_updated})
    try:
        effective = catalog.effective(body.product_key)
    except Exception as exc:      # noqa: BLE001 — unknown product is not stale
        raise HTTPException(status_code=404, detail="Товар не найден.") from exc
    if body.expected_config_revision and \
            str(body.expected_config_revision) != effective.revision:
        raise CheckoutStale(
            "config_revision_conflict",
            {"current_config_revision": effective.revision})
    if body.tier_id:
        tier = effective.tier_by_id(body.tier_id)
        if tier is None:
            raise CheckoutStale(
                "tier_not_found",
                {"current_config_revision": effective.revision,
                 "current_catalog_version": current_version})
        if not tier.is_purchasable:
            raise CheckoutStale(
                "tier_disabled",
                {"current_config_revision": effective.revision,
                 "current_catalog_version": current_version})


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
    explicit_admin: bool = False,
    task_plan: dict[str, Any] | None = None,
    tier_id: str | None = None,
    catalog: ShopCatalog | None = None,
    expected_bid: str | None = None,
    check_bid: bool = False,
    indefinite: bool = False,
    order_id: str | None = None,
) -> tuple[Order | None, str | None, dict[str, Any] | None]:
    """Создать draft + замороженный quote.

    Возвращает ``(order, error, extra)``; замороженный ``OfferContext``,
    которым проверялся quote, обязан использоваться и для invoice
    (pre-checkout повторяет те же факты слота/прав/цели/исполнителя).
    ``catalog`` — тот же снимок области, что прошёл CAS/оплату.
    """
    catalog = catalog or await service.catalog_for(chat_id)
    orders = service.orders
    try:
        spec = catalog.get_spec(product_key)
    except ShopCatalogError:
        return None, "unknown_product", None
    effective = catalog.effective(spec.key)
    # A required public price that is missing/invalid is an explicit
    # configuration error for the owner and an ordinary member alike. Only an
    # explicit administrative run keeps its separate waiver; a normal owner
    # purchase still goes through the shared configured-price contract.
    if effective.price_state is PriceState.INVALID and not explicit_admin:
        return None, "invalid_price", None
    if spec.scope is ProductScope.CHAT and chat_id is None:
        return None, "chat_required", None
    if (spec.key in TARGET_REQUIRED_PRODUCTS or spec.requires_prompt) and not target:
        if spec.requires_prompt or spec.key is ProductKey.IMAGE_GENERATION:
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
            if spec.key is ProductKey.AVATAR:
                if not avatar_payload_present(normalized_target):
                    # A file name/description is not an image. Refuse before a
                    # draft/quote exists: the avatar executor needs a real
                    # file_id/asset_id/MediaRef, and the Mini App has no user
                    # upload seam. The chat flow (sent/reply image) remains the
                    # canonical source; never fabricate an id from the name.
                    return None, "avatar_image_required", None
                # A non-empty string is not a resolved media reference. The
                # web boundary must have the product's server-side resolver and
                # its later preflight; on the real service they are the avatar
                # owner (same rule, no second media engine). Without them no
                # avatar checkout opens.
                preflight_ready = getattr(
                    service, "has_checkout_preflight", None)
                validator_ready = getattr(
                    service, "has_checkout_target_validator", None)
                validate_target = getattr(
                    service, "validate_checkout_target", None)
                if not (callable(preflight_ready) and preflight_ready()
                        and callable(validator_ready) and validator_ready()
                        and callable(validate_target)):
                    return None, "avatar_unavailable", None
                try:
                    await validate_target(
                        product_key=spec.key, target=normalized_target,
                        chat_id=chat_id)
                except Exception as exc:      # noqa: BLE001 — no order yet
                    logger.info(
                        "[shop-web] avatar target unresolved | %s",
                        exc.__class__.__name__)
                    return None, "avatar_image_required", None
            if task_plan is not None and spec.key is ProductKey.TASK:
                # Server-compiled plan: freeze it into the same payload/target
                # the paid TaskEffect reads, so execution never recompiles.
                normalized_target["plan"] = dict(task_plan)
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
        draft = await asyncio.to_thread(
            orders.create_draft,
            buyer_user_id=user_id, product_key=spec.key, chat_id=chat_id,
            order_id=order_id)
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-web] draft rejected | %s", exc.__class__.__name__)
        return None, "order_rejected", None

    context = await _provider_context(
        service, draft, duration_seconds=duration_seconds)
    if context is None:
        await asyncio.to_thread(
            _cancel_draft, service, draft, "provider_unavailable",
            orders=orders)
        return None, "context_provider_missing", None
    # A stale-bid guard applies only when the client confirmed a specific
    # displayed revision.  Without an explicit ``expected_bid`` the server
    # still recomputes the live replacement price below, so the old web
    # contract (tier price for the selected term) keeps working.
    if (check_bid and expected_bid is not None
            and expected_bid != _bid_revision(context.conflict)):
        await asyncio.to_thread(
            _cancel_draft, service, draft, 'bid_changed', orders=orders)
        raise CheckoutStale('bid_changed', {
            'message': 'Условия замены изменились. Проверьте новое предложение.'})
    if spec.scope is ProductScope.CHAT and (
            context.chat_id is None or int(context.chat_id) != int(chat_id)):
        await asyncio.to_thread(
            _cancel_draft, service, draft, "scope_mismatch", orders=orders)
        return None, "context_scope_mismatch", None
    context = replace(
        context,
        viewer=_viewer(user_id, admin_flag=admin_flag,
                       admin_bypass=admin_bypass,
                       explicit_admin=explicit_admin))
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
        quoted = await asyncio.to_thread(
            orders.freeze_quote,
            draft.order_id, context=context, expected_version=draft.version,
            idempotency_key=f"web-quote:{draft.order_id}",
            duration_seconds=duration_seconds, tier_id=tier_id,
            indefinite=bool(indefinite),
            catalog=catalog)
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-web] quote rejected | %s | %s",
                    exc.__class__.__name__, str(exc)[:160])
        await asyncio.to_thread(
            _cancel_draft, service, draft, "quote_rejected", orders=orders)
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
        except TaskScheduleUnreachable as exc:
            # The schedule fit when the card was compiled and no longer fits
            # at this instant. This is a refusal before any checkout attempt,
            # not a failed invoice: the quoted order and its version stay as
            # they are, so the buyer re-confirms an updated schedule instead
            # of losing the quote (calendar review F2-M1). No Stars move.
            logger.info("[shop-web] schedule unreachable | order=%s | "
                        "%s of %s", order.order_id, exc.available,
                        exc.promised)
            from services import shop_panel as _shop_panel
            return {
                "status": "offer_unavailable",
                "reason": "schedule_unreachable",
                "order_id": order.order_id,
                "message": _shop_panel.checkout_error_text(exc),
                "reasons": [],
            }
        except Exception as exc:      # noqa: BLE001
            logger.info("[shop-web] invoice rejected | %s | %s",
                        exc.__class__.__name__, str(exc)[:160])
            # The order row and the product's own session/slot must both
            # reflect that no payable invoice exists (one shared boundary).
            await service.abandon_checkout(
                order.order_id, reason="invoice_rejected")
            await asyncio.to_thread(
                _cancel_unstarted_quote, service, order, "invoice_rejected")
            reasons = [r.value for r in getattr(exc, "reasons", ())]
            labels = [_REASON_LABELS.get(r, r) for r in reasons]
            avatar_reason = str(getattr(exc, "reason", "") or "")
            if order.product_key is ProductKey.AVATAR and (
                    reasons == [UnavailableReason.TARGET_UNAVAILABLE.value]
                    or avatar_reason in ("source_missing", "source_invalid")):
                # The real AvatarPurchaseService raises AvatarPurchaseError
                # (``.reason``, no ``.reasons``). Route it to the same honest
                # chat-image instruction instead of a generic unavailable text.
                message = ("Аватар меняется в чате. Отправьте боту фотографию "
                           "или ответьте ею на сообщение с просьбой. "
                           "Заказ не создан.")
            else:
                detail = (", ".join(labels) if labels else "")
                if detail:
                    message = f"Счёт не создан: {detail}."
                elif hasattr(exc, "reasons"):
                    # A real offer refusal without a typed reason.
                    message = "Счёт не создан: товар сейчас недоступен."
                else:
                    # Transport/config failure, not an offer refusal.
                    message = "Не удалось создать счёт. Повторите попытку."
            return {
                "status": "offer_unavailable",
                "order_id": order.order_id,
                "message": message,
                "reasons": reasons,
            }
        invoice = result.invoice if isinstance(result.invoice, str) else None
        if invoice is not None and not invoice.strip():
            invoice = None
        if invoice is None:
            # Never answer «Счёт создан» without a link the buyer can open.
            # The service already refuses a non-raising empty transport
            # result; this keeps the response contract true independently.
            logger.info("[shop-web] invoice created without a link | %s",
                        order.order_id)
            await service.abandon_checkout(
                order.order_id, reason="invoice_link_missing")
            return {
                "status": "offer_unavailable",
                "order_id": order.order_id,
                "message": "Не удалось создать счёт. Повторите попытку.",
                "reasons": [],
            }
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
        awaiting = await asyncio.to_thread(
            service.orders.begin_checkout,
            order.order_id, expected_version=order.version,
            idempotency_key=f"web-checkout:{order.order_id}")
        result = await service.authorize_free(
            awaiting.order_id, user_id=int(order.buyer_user_id),
            expected_version=awaiting.version,
            idempotency_key=f"web-authorize:{order.order_id}",
            admin_mode=admin_bypass)
    except TaskScheduleUnreachable as exc:
        # A free/admin run has no Stars path, but its plan is just as
        # unreachable: refuse before authorization and release the
        # unconfirmed attempt through the same boundary every other free
        # failure uses (the service already ran it; these calls are
        # idempotent). The buyer gets the concrete schedule text, not a
        # generic transport error.
        logger.info("[shop-web] schedule unreachable | order=%s | %s of %s",
                    order.order_id, exc.available, exc.promised)
        await service.abandon_checkout(
            order.order_id, reason="free_schedule_unreachable")
        await asyncio.to_thread(
            _cancel_failed_free_authorization, service, order,
            "free_schedule_unreachable")
        from services import shop_panel as _shop_panel
        return {
            "status": "offer_unavailable",
            "reason": "schedule_unreachable",
            "order_id": order.order_id,
            "message": _shop_panel.checkout_error_text(exc, free=True),
        }
    except Exception as exc:      # noqa: BLE001
        logger.info("[shop-web] free/admin rejected | %s | %s",
                    exc.__class__.__name__, str(exc)[:160])
        await service.abandon_checkout(
            order.order_id, reason="free_rejected")
        await asyncio.to_thread(
            _cancel_failed_free_authorization, service, order, "free_rejected")
        return {
            "status": "offer_unavailable",
            "order_id": order.order_id,
            # Never echo the transport/exception text: "authorize down" is
            # not a user-facing reason and this branch moves no Stars.
            "message": ("Не удалось подтвердить запуск. "
                        "Повторите попытку."),
        }
    if admin_bypass:
        message = "Административный запуск подтверждён: для вас бесплатно."
    else:
        message = "Запуск подтверждён."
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


def _web_invoice_response(order: Order) -> dict[str, Any]:
    quote = order.quote
    amount = (int(quote.actual_price_xtr)
              if quote is not None and quote.actual_price_xtr is not None
              else None)
    link = str(getattr(order, "invoice_link", "") or "")
    return {
        "status": "invoice_created",
        "order_id": order.order_id,
        "amount_xtr": amount,
        "currency": "XTR",
        "invoice_link": link,
        "message": ("Счёт уже создан на {amount} ★. Откройте его в Telegram "
                    "и подтвердите оплату.").format(amount=amount or 0),
        "reopened": True,
    }


def _attach_quote_fields(response: dict[str, Any], order: Order
                         ) -> dict[str, Any]:
    quote = order.quote
    price = quote.actual_price_xtr if quote is not None else None
    response["list_price_xtr"] = (quote.list_price_xtr
                                  if quote is not None else None)
    response["actual_price_xtr"] = price
    response["tier_label"] = quote.tier_label if quote is not None else None
    response["tier_id"] = (quote.terms.get("tier_id")
                           if quote is not None
                           and isinstance(quote.terms, Mapping) else None)
    response["tier"] = ((quote.terms.get("pricing") or {}).get("tier")
                        if quote is not None
                        and isinstance(quote.terms, Mapping) else None)
    response["duration_seconds"] = (quote.duration_seconds
                                    if quote is not None else None)
    return response


async def _resume_existing_web_order(
    service: Any, order: Order, *, body: CheckoutRequest,
    user_id: int, chat_id: int | None, admin_bypass: bool, admin_flag: bool,
    explicit_admin: bool,
) -> dict[str, Any] | None:
    """Return the same order/invoice for a repeated identical checkout.

    ``None`` means the existing row was only an unquoted draft and should be
    released for the next deterministic attempt.
    """
    if order.status is OrderStatus.AWAITING_PAYMENT:
        if order.invoice_link:
            return _attach_quote_fields(
                _web_invoice_response(order), order)
        return {
            "status": "offer_unavailable",
            "order_id": order.order_id,
            "message": ("Счёт по этому заказу уже создан. Откройте его в "
                        "Telegram."),
            "reasons": [],
        }
    if order.status in (OrderStatus.AUTHORIZED_UNPAID, OrderStatus.PAID,
                        OrderStatus.EXECUTING, OrderStatus.DELIVERED):
        return {
            "status": "authorized_unpaid",
            "order_id": order.order_id,
            "amount_xtr": None,
            "currency": None,
            "enqueued": False,
            "message": "Запуск уже подтверждён.",
            "reopened": True,
        }
    if order.status is OrderStatus.QUOTED:
        context = await _provider_context(
            service, order, duration_seconds=body.duration_seconds)
        if context is None:
            return {
                "status": "closed",
                "reason": "context_provider_missing",
                "message": _CHECKOUT_CLOSED_MESSAGES[
                    "context_provider_missing"],
            }
        context = replace(
            context,
            viewer=_viewer(user_id, admin_flag=admin_flag,
                           admin_bypass=admin_bypass,
                           explicit_admin=explicit_admin))
        response = await _checkout_response(
            service, order, context=context, admin_bypass=admin_bypass)
        if isinstance(response, dict) and response.get("order_id"):
            current = None
            try:
                current = service.orders.store.get(
                    str(response.get("order_id")))
            except Exception:      # noqa: BLE001
                current = None
            if current is not None:
                return _attach_quote_fields(response, current)
        return response
    return None


@shop_router.post("/checkout")
async def shop_checkout(
    request: Request,
    body: CheckoutRequest,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Начать покупку. Никакого клиентского amount/price не принимается."""
    admin_flag = _is_global_admin(request, user)
    service = get_shop_service()
    if service is None:
        # No service means no order/invoice was created.
        return {"status": "unavailable",
                "reason": "service_unavailable",
                "message": "Магазин временно недоступен."}
    state = _checkout_state(service)
    # Owner/global-admin privilege applies to the normal purchase flow too:
    # the client `kind` is only an intent hint and is never an authorization.
    # A member without the trusted identity still pays the per-chat price.
    admin_bypass = bool(admin_flag)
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
    if body.kind == "admin" and not admin_flag:
        raise HTTPException(status_code=403,
                            detail="привилегия владельца доступна только "
                                   "владельцу/глобальному администратору")
    explicit_admin = bool(body.kind == "admin" and admin_flag)
    chat_id = _chat_id_or_none(x_chat_id)
    try:
        checkout_catalog = await _catalog_for(service, chat_id)
    except HTTPException:
        checkout_catalog = None
    if admin_bypass and not state["admin_bypass"]:
        return {"status": "closed", "reason": state["reason"],
                "message": state["message"]}
    if not admin_bypass and not state["paid"] and not state["free"]:
        return {"status": "closed", "reason": state["reason"],
                "message": state["message"]}
    if checkout_catalog is not None:
        # One authoritative snapshot for CAS + quote freeze. A stale/forged
        # catalog_version/tier_id/revision fails closed before any draft.
        await _assert_checkout_cas(service, checkout_catalog, body,
                                   chat_id=chat_id)
    if not admin_bypass and not state["paid"]:
        # The paid/secret fail-fast uses the same scoped catalog as checkout;
        # a chat override can change whether this purchase is paid.
        price_catalog = checkout_catalog
        if _configured_price_is_paid(
                price_catalog, body.product_key, body.duration_seconds,
                body.tier_id):
            # Fail-fast: без секрета платный товар закрыт ДО создания заказа,
            # чтобы не оставлять draft/quote-строк и не изображать частичный
            # путь.
            return {"status": "closed", "reason": "secret_missing",
                    "message": _CHECKOUT_CLOSED_MESSAGES["secret_missing"]}

    # Repeated identical web checkout (lost response, navigation away, retry)
    # must reopen the same order/invoice instead of creating a duplicate.
    material = json.dumps({
        "product_key": body.product_key,
        "duration_seconds": body.duration_seconds,
        "tier_id": body.tier_id,
        "indefinite": bool(body.indefinite),
        "target": body.target,
        "chat_id": chat_id,
        "admin_bypass": bool(admin_bypass),
    }, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    web_order_id = checkout_claim.order_id_web(
        f"u{int(user.id)}:{material}")
    order_store = getattr(getattr(service, "orders", None), "store", None)
    getter = getattr(order_store, "get", None)
    existing = None
    if callable(getter):
        try:
            existing = await asyncio.to_thread(getter, web_order_id)
        except Exception:      # noqa: BLE001 — lookup failure means new attempt
            existing = None
    reusable_statuses = (OrderStatus.AWAITING_PAYMENT, OrderStatus.QUOTED,
                         OrderStatus.DRAFT)
    while existing is not None and existing.status not in reusable_statuses:
        web_order_id = checkout_claim.retry_order_id(web_order_id)
        try:
            existing = await asyncio.to_thread(getter, web_order_id)
        except Exception:      # noqa: BLE001
            existing = None
    if existing is not None and existing.status is OrderStatus.DRAFT:
        await asyncio.to_thread(
            _cancel_draft, service, existing, "web_retry_unquoted",
            orders=service.orders)
        web_order_id = checkout_claim.retry_order_id(web_order_id)
        existing = None
    if existing is not None:
        resumed = await _resume_existing_web_order(
            service, existing, body=body, user_id=int(user.id),
            chat_id=chat_id, admin_bypass=admin_bypass,
            admin_flag=admin_flag, explicit_admin=explicit_admin)
        if resumed is not None:
            return resumed

    task_plan, plan_error = await _prepare_task_plan(
        service,
        product_key=body.product_key,
        target=body.target,
        chat_id=chat_id,
        user_id=int(user.id),
        duration_seconds=body.duration_seconds,
    )
    if plan_error is not None:
        # A missing parameter or an unplannable task never reaches a draft,
        # quote or invoice: the client asks/retries or is sent to the chat.
        return plan_error
    order, error, extra = await _create_order_quote(
        service,
        product_key=body.product_key,
        user_id=int(user.id),
        chat_id=chat_id,
        duration_seconds=body.duration_seconds,
        target=body.target,
        admin_bypass=admin_bypass,
        admin_flag=admin_flag,
        explicit_admin=explicit_admin,
        task_plan=task_plan,
        tier_id=body.tier_id,
        catalog=checkout_catalog,
        expected_bid=body.expected_bid,
        check_bid=True,
        indefinite=bool(body.indefinite),
        order_id=web_order_id,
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
    if error == "avatar_image_required":
        return {
            "status": "target_required",
            "reason": "avatar_image_required",
            "message": (
                "Аватар меняется в чате. Отправьте боту фотографию или "
                "ответьте ею на сообщение с просьбой. Заказ не создан."),
        }
    if error == "avatar_unavailable":
        return {
            "status": "offer_unavailable",
            "reason": "avatar_unavailable",
            "message": (
                "Смена аватара сейчас недоступна. Попробуйте позже. "
                "Заказ не создан."),
        }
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
                "message": "Сервер не подтвердил область заказа."}
    if error == "offer_unavailable":
        reasons = (extra or {}).get("reasons") or []
        labels = [_REASON_LABELS.get(r, r) for r in reasons]
        return {
            "status": "offer_unavailable",
            "message": (
                "Товар сейчас недоступен"
                + (": " + ", ".join(labels) if labels else ".")),
            "reasons": reasons,
        }
    if error is not None or order is None:
        return {"status": "offer_unavailable",
                "message": "Не удалось начать покупку."}
    context = (extra or {}).get("context")
    if context is None:
        return {"status": "offer_unavailable",
                "message": "Сервер не передал контекст доступности."}

    quote = order.quote
    price = quote.actual_price_xtr if quote is not None else None
    if (not admin_bypass and quote is not None
            and quote.authorization_source is AuthorizationSource.STARS
            and not state["paid"]):
        # Defense-in-depth (например, цена изменилась между pre-check и quote):
        # закрываем платный путь и убираем уже созданный draft/quote.
        await asyncio.to_thread(
            _cancel_draft, service, order, "secret_missing")
        return {"status": "closed", "reason": "secret_missing",
                "message": _CHECKOUT_CLOSED_MESSAGES["secret_missing"]}
    response = await _checkout_response(service, order, context=context,
                                        admin_bypass=admin_bypass)
    return _attach_quote_fields(response, order)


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
    # A draft/quoted row is an unfinished offer, not a purchase. It must not
    # appear in "Мои покупки" or count as an active service; a real attempt
    # either becomes awaiting_payment (invoice) or is cancelled.
    orders = [order for order in orders
              if order.status not in (OrderStatus.DRAFT, OrderStatus.QUOTED)]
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


@shop_router.post("/orders/{order_id}/cancel")
async def shop_cancel_order(
    order_id: str,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
) -> dict[str, Any]:
    """Stop/cancel one owned active obligation through the canonical seam."""
    service = get_shop_service()
    if service is None:
        raise HTTPException(status_code=503,
                            detail="Магазин временно недоступен.")
    try:
        order = service.orders.store.get(order_id)
    except Exception:      # noqa: BLE001
        order = None
    if order is None or not _order_visible_to(order, [], int(user.id)):
        raise HTTPException(status_code=404, detail="Заказ не найден")
    from services import shop_panel as _shop_panel
    try:
        outcome = await _shop_panel.buyer_cancel_or_stop(
            service, order, user_id=int(user.id), actor_source="shop_web",
            chat_id=(order.chat_id if order.chat_id is not None
                     else getattr(order, "origin_chat_id", None)))
    except Exception as exc:      # noqa: BLE001 — no internal text to client
        logger.warning("[shop-web] order cancel failed | order=%s | %s",
                       order_id, exc.__class__.__name__)
        raise HTTPException(
            status_code=503,
            detail="Не удалось изменить заказ. Попробуйте позже.") from exc
    if not outcome.ok:
        code = (409 if outcome.action in ("not_cancellable", "conflict")
                else 503)
        raise HTTPException(status_code=code, detail=outcome.message)
    try:
        fresh = service.orders.store.get(order_id) or order
        payload = await _order_payload(
            service, fresh, viewer_id=int(user.id),
            viewer_is_admin=_is_global_admin(request, user))
    except Exception:      # noqa: BLE001 — action committed; refresh list
        logger.warning("[shop-web] order payload after cancel failed | %s",
                       order_id)
        payload = None
    return {
        "ok": True,
        "action": outcome.action,
        "message": outcome.message,
        "order": payload,
    }


@shop_router.get("/admin/task-scope")
async def shop_admin_task_scope(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Dynamic task-service scope catalog + global/chat/effective state."""
    from services import task_scope

    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    denied = await _shop_key_denials(auth, [task_scope.SETTING_KEY])
    payload = await task_scope.admin_payload(chat_id)
    payload["scope"].update({
        "label": _scope_label(chat_id),
        "can_edit": not bool(denied),
    })
    return payload


@shop_router.get("/admin")
async def shop_admin(
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
) -> dict[str, Any]:
    """Админский срез: effective-цены/тарифы и честная пометка про Stars."""
    service = get_shop_service()
    catalog = await _catalog_for(service, None)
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
                {"tier_id": t.tier_id, "id": t.tier_id,
                 "duration_seconds": t.duration_seconds,
                 "price_xtr": t.price_xtr, "label": t.label,
                 "name": t.display_name, "indefinite": bool(t.indefinite)}
                for t in effective.tiers
            ],
            "default_tier_duration": effective.default_tier_duration,
        })
    return {
        "ok": True,
        "currency": "XTR",
        "checkout": _checkout_state(service),
        "products": products,
        "note": ("Обычная покупка оплачивается Stars как у любого "
                 "пользователя. Запуск с admin bypass (kind=admin) "
                 "выполняется для владельца бесплатно и не попадает в "
                 "выручку; он использует тот же fulfillment."),
    }


# ═══════════════════════════════════════════════════════════════════════════
# Compact Mini App / web storefront balance + admin management surface.
# These routes are thin adapters over the same durable store, ledger, grants
# and config cache. They never create a second payment path.
# ═══════════════════════════════════════════════════════════════════════════

class CatalogUpdateRequest(BaseModel):
    enabled: bool | None = None
    price_xtr: Any = None

    @field_validator("price_xtr", mode="before")
    @classmethod
    def _canonical_price(cls, value: Any) -> Any:
        # One domain parser: empty/NULL/whitespace is free (0); negative,
        # fractional, scientific/non-numeric and out-of-range are rejected
        # with the exact owner-facing message.
        try:
            return parse_price_xtr(value)
        except PriceInputError as exc:
            raise ValueError(str(exc)) from exc
    tiers: list[dict[str, Any]] | None = None
    reset: bool = False
    mode: str | None = Field(default=None, pattern="^(set|inherit)$")
    pricing_mode: str | None = Field(
        default=None, pattern="^(inherit|free|fixed|tiers|free_upto|disabled)$")
    #: Payment-mode layer (owner 2026-12-16): free/paid/inherit.  It never
    #: rewrites the saved tariffs/prices/action rules.
    payment_mode: str | None = Field(
        default=None, pattern="^(inherit|free|paid)$")
    free_upto_seconds: int | None = Field(default=None, ge=1)
    pricing: dict[str, Any] | None = None
    #: Per-action commercial settings for duration-less moderation actions.
    #: ``{action_key: {"mode": "inherit"|"free"|"fixed", "price_xtr": int}}``.
    #: A product-level duration grid can never price these actions.
    action_pricing: dict[str, dict[str, Any]] | None = None
    #: Explicit owner acknowledgement that the migration-only indefinite-ban
    #: price conflict has been resolved. Never implied by another save.
    resolve_indefinite_conflict: bool = False
    expected_updated_at: str | None = None
    expected_config_revision: str | None = None
    # Image-generation package parameters (canonical billing/image limits).
    pack_size: int | None = Field(default=None, ge=1, le=10_000)
    free_daily: int | None = Field(default=None, ge=0, le=10_000)
    stars_enabled: bool | None = None
    resume_pending: bool | None = None

    @field_validator("pack_size", mode="before")
    @classmethod
    def _canonical_pack_size(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("Размер пакета — целое число больше нуля.")
        if isinstance(value, str):
            text = value.strip()
            if not text.lstrip("+").isdigit():
                raise ValueError("Размер пакета — целое число больше нуля.")
            value = int(text)
        if not isinstance(value, int) or value < 1 or value > 10_000:
            raise ValueError("Размер пакета — целое число больше нуля.")
        return value

    @field_validator("free_daily", mode="before")
    @classmethod
    def _canonical_free_daily(cls, value: Any) -> Any:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("Суточная квота — целое число ≥ 0.")
        if isinstance(value, str):
            text = value.strip()
            if not text.lstrip("+").isdigit():
                raise ValueError("Суточная квота — целое число ≥ 0.")
            value = int(text)
        if not isinstance(value, int) or value < 0 or value > 10_000:
            raise ValueError("Суточная квота — целое число ≥ 0.")
        return value
    #: Per-chat «Разрешить модерацию администраторов» toggle (owner §19).
    #: Chat scope only; global writes are rejected.
    allow_admin_moderation: bool | None = None
    #: Global + per-chat «Приоритет над администраторами» toggle (default ON).
    #: Restores active authorized restrictions after manual admin changes.
    authority_priority: bool | None = None
    #: Chat scope only: remove the local priority override and inherit global.
    authority_priority_reset: bool = False
    #: SHOP-UNIVERSAL-SCOPE-01: dynamic task-service delegation scope for
    #: «Дать поручение». Written together with the product unit in the exact
    #: server-checked global/chat scope (canonical bot_settings/chat_params).
    task_scope: dict[str, Any] | None = None
    task_scope_reset: bool = False
    #: Atomic companion unit for the combined «Личность» editor: the existing
    #: separate personality_vote product stays canonical but is written in the
    #: same scope transaction as the immediate personality unit.
    personality_vote: dict[str, Any] | None = None


class RefundRequest(BaseModel):
    reason: str | None = Field(default=None, max_length=64)


class VotingUpdateRequest(BaseModel):
    #: NEW voting configuration has no quorum/threshold/turnout knobs.  Extra
    #: fields are rejected so an old client cannot silently re-introduce one.
    model_config = ConfigDict(extra="forbid")

    poll_seconds: int | None = Field(default=None, ge=5, le=2_628_000)
    session_ttl_seconds: int | None = Field(default=None, ge=60, le=7 * 86400)


class AvatarUploadRequest(BaseModel):
    """Admin avatar upload over JSON (no python-multipart dependency)."""
    filename: str | None = Field(default=None, max_length=200)
    mime: str | None = Field(default=None, max_length=100)
    data_base64: str = Field(min_length=1, max_length=14_000_000)
    chat_id: int | None = None


def _scope_key(chat_id: int | None) -> str:
    return grants.scope_key_for(chat_id)


def _scope_label(chat_id: int | None) -> str:
    return "Весь бот" if chat_id is None else f"Чат {chat_id}"


def _payment_mode_payload(mode: str, *, can_edit: bool = False) -> dict[str, Any]:
    value = (GLOBAL_PAYMENT_MODE_FREE if mode == GLOBAL_PAYMENT_MODE_FREE
             else GLOBAL_PAYMENT_MODE_SERVICES)
    return {
        "mode": value,
        "label": ("Полностью бесплатно"
                  if value == GLOBAL_PAYMENT_MODE_FREE
                  else "По настройкам услуг"),
        "can_edit": bool(can_edit),
        "options": [
            {"value": GLOBAL_PAYMENT_MODE_SERVICES,
             "label": "По настройкам услуг"},
            {"value": GLOBAL_PAYMENT_MODE_FREE,
             "label": "Полностью бесплатно"},
        ],
    }


def _voting_payload(catalog: Any = None, *,
                    chat_id: int | None = None,
                    can_access_chat: bool = True,
                    can_edit_param: bool = True) -> dict[str, Any]:
    """Real editable voting policy (same scoped keys the vote engine reads)."""
    scope_payload = {
        "scope": "chat" if chat_id is not None else "global",
        "chat_id": chat_id,
        "can_access_chat": bool(can_access_chat),
        "can_edit_param": bool(can_edit_param),
    }
    try:
        from services import shop_votes
        policy = shop_votes.vote_policy(source=catalog)
        return {
            **scope_payload,
            "available": True,
            "poll_seconds": policy.poll_seconds,
            "session_ttl_seconds": policy.session_ttl_seconds,
            "cleanup_guaranteed": policy.cleanup_guaranteed,
            "defaults": {
                "poll_seconds": shop_votes.DEFAULT_POLL_SECONDS,
                "session_ttl_seconds": shop_votes.DEFAULT_SESSION_TTL_SECONDS,
            },
            "limits": {
                "poll_seconds_min": shop_votes.MIN_POLL_SECONDS,
                "poll_seconds_max": shop_votes.MAX_POLL_SECONDS,
                "session_ttl_min": 60,
                "session_ttl_max": 7 * 86400,
            },
            "note": ("Общие параметры голосований магазина. Решение "
                     "принимается фактическим большинством; кворум и пороги "
                     "не настраиваются. poll_seconds — только fallback для "
                     "старых legacy-строк: следующие опросы берут таймер из "
                     "per-chat таблицы shop.votes.timers (редактор таймеров)."),
        }
    except Exception:      # noqa: BLE001 — honest unavailable, not defaults
        return {**scope_payload,
                "available": False,
                "note": "Параметры голосований недоступны: модуль не загружен."}


def _poll_link(chat_id: int | None, message_id: int | None) -> str | None:
    """Canonical Telegram link to the poll message when one is available.

    Supergroups use the internal ``/c/<id>/<message>`` form; ordinary groups
    have no stable public link without a username, so they honestly get None.
    """
    if chat_id is None or message_id is None:
        return None
    try:
        cid = int(chat_id)
        mid = int(message_id)
    except (TypeError, ValueError):
        return None
    if mid <= 0:
        return None
    if cid < -1_000_000_000_000:
        return f"https://t.me/c/{abs(cid) - 1_000_000_000_000}/{mid}"
    return None


_VOTE_ACTION_LABELS = {
    "mute": "Мут",
    "ban": "Бан",
    "kick": "Кик",
    "delete_message": "Удаление сообщения",
    "delete_new": "Удаление новых сообщений",
    "delete_new_messages": "Удаление новых сообщений",
    "media_restrict": "Запрет медиа",
    "restrict_media": "Запрет медиа",
    "media_ban": "Запрет медиа",
    "unmute": "Снятие мута",
    "unban": "Разбан",
    "stop_delete": "Прекращение автоудаления",
    "media_unrestrict": "Снятие запрета медиа",
    "stop_periodic": "Отмена периодического ограничения",
    "personality_change": "Смена личности",
}

_MEDIA_LABELS = {
    "photo": "фото", "video": "видео", "document": "документы",
    "animation": "анимации", "audio": "аудио", "voice": "голосовые",
    "video_note": "видеосообщения", "sticker": "стикеры", "text": "текст",
}

_VOTE_STATE_LABELS = {
    "publishing": "Публикуется",
    "open": "Идёт голосование",
    "finalizing": "Подсчёт голосов",
    "approved": "Одобрено, ожидает исполнения",
    "executing": "Исполняется",
    "executed": "Исполнено",
    "rejected": "Отклонено",
    "cancelled": "Отменено",
    "failed": "Не исполнено",
    "expired": "Истекло",
}


def _human_term(seconds: Any, indefinite: bool = False) -> str:
    """Effect term for the admin UI (never raw seconds/enums)."""
    if indefinite:
        return "бессрочно"
    try:
        total = int(seconds)
    except (TypeError, ValueError):
        return "—"
    if total <= 0:
        return "—"
    days, rest = divmod(total, 86400)
    hours, rest = divmod(rest, 3600)
    minutes, secs = divmod(rest, 60)
    parts: list[str] = []
    if days:
        parts.append(f"{days} д")
    if hours:
        parts.append(f"{hours} ч")
    if minutes:
        parts.append(f"{minutes} мин")
    if not parts:
        parts.append(f"{secs} с")
    return " ".join(parts)


def _vote_conditions(intent: Mapping[str, Any]) -> list[str]:
    """Formal task conditions stored with the vote (presentation only)."""
    parts: list[str] = []
    cadence = intent.get("cadence")
    try:
        cadence_int = int(cadence or 0)
    except (TypeError, ValueError):
        cadence_int = 0
    if cadence_int > 1:
        parts.append(f"каждое {cadence_int}-е сообщение")
    media = str(intent.get("match_media") or "")
    if media:
        capability = str(intent.get("capability")
                         or intent.get("action") or "").strip().lower()
        media_text = ""
        if capability == "media_restrict":
            from services.shop_moderation_intent import (
                media_restriction_phrase_for,
            )
            media_text = media_restriction_phrase_for(media)
        if not media_text:
            tokens = [part.strip().lower() for part in media.split(",")
                      if part.strip()]
            labels = [_MEDIA_LABELS.get(token, token) for token in tokens]
            if len(labels) == 1:
                media_text = labels[0]
            elif len(labels) == 2:
                media_text = f"{labels[0]} и {labels[1]}"
            elif labels:
                media_text = ", ".join(labels[:-1]) + " и " + labels[-1]
        if media_text:
            parts.append("только " + media_text)
    effect = intent.get("effect_duration_seconds")
    if effect is not None:
        parts.append("одно срабатывание: " + _human_term(effect))
    schedule = intent.get("schedule")
    if isinstance(schedule, Mapping):
        kind = str(schedule.get("kind") or "")
        if kind == "interval":
            parts.append("каждые " + _human_term(schedule.get("every")))
        elif kind == "calendar":
            when = {"daily": "ежедневно", "weekly": "еженедельно",
                    "monthly": "ежемесячно"}.get(
                        str(schedule.get("freq") or ""), "по расписанию")
            at = str(schedule.get("at") or "")
            parts.append(when + (f" в {at}" if at else ""))
    return parts


def _vote_outcome(vote: Any) -> str:
    """Distinct decision/execution outcome for the history badge."""
    state = str(getattr(vote, "state", "") or "")
    result = getattr(vote, "result", {}) or {}
    reason = str(result.get("reason") or "")
    if state == "rejected":
        if reason == "tie":
            return "tie"
        if reason in ("no_votes", "quorum_short"):
            # A zero-vote close is shown as its own honest result.  A legacy
            # quorum-short close is still a lost vote, not "no votes".
            if reason == "no_votes":
                return "no_votes"
            return "rejected"
        return "rejected"
    if state == "cancelled":
        return "cancelled"
    if state == "expired":
        return "cancelled"
    if state == "failed":
        return "failed"
    if state == "executed":
        return "executed"
    if state == "executing":
        return "approved_pending"
    if state == "approved":
        return "approved_pending"
    if state == "finalizing":
        return "finalizing"
    return "open"


def _vote_action_label(intent: Mapping[str, Any], kind: str) -> str:
    raw = str(intent.get("capability") or intent.get("action") or "")
    if not raw and kind == "personality":
        raw = "personality_change"
    return _VOTE_ACTION_LABELS.get(raw, raw or "Административное действие")


def _vote_target_label(intent: Mapping[str, Any]) -> str:
    from services.shop_moderation_intent import sanitize_target_label

    label = sanitize_target_label(intent.get("target_label"))
    if label:
        return label
    username = sanitize_target_label(intent.get("target_username"))
    if username:
        return username
    target_user = intent.get("target_user_id")
    if target_user is not None:
        return f"участник #{int(target_user)}"
    message_id = intent.get("message_id")
    if message_id is not None:
        return f"сообщение #{int(message_id)}"
    return ""


async def _identity_labels(user_ids: Any) -> dict[int, str]:
    """Best-effort @username / display name from the canonical identity table."""
    ids = sorted({int(item) for item in user_ids
                  if item is not None and str(item).strip()})
    if not ids:
        return {}
    try:
        from services import lore_runtime
        db = lore_runtime.get_lore_db()
        if db is None:
            return {}
        marks = ",".join("?" * len(ids))
        cursor = await db.db.execute(
            "SELECT user_id, username, first_name, last_name "
            "FROM tg_identity WHERE user_id IN (" + marks + ")",
            tuple(ids))
        rows = await cursor.fetchall()
    except Exception:      # noqa: BLE001 — names are enrichment, not authority
        logger.debug("[shop-web] identity labels unavailable", exc_info=True)
        return {}
    labels: dict[int, str] = {}
    for row in rows or ():
        item = dict(row)
        uid = int(item.get("user_id") or 0)
        username = str(item.get("username") or "").strip()
        full = " ".join((str(item.get("first_name") or ""),
                         str(item.get("last_name") or ""))).strip()
        labels[uid] = ("@" + username if username else (full or f"ID {uid}"))
    return labels


async def _chat_titles(chat_ids: Any) -> dict[int, str]:
    """Best-effort real chat titles for the history scope column."""
    titles: dict[int, str] = {}
    try:
        from web.api.avatars import chat_display_info
    except Exception:      # noqa: BLE001
        return titles
    for chat_id in dict.fromkeys(int(item) for item in chat_ids
                                 if item is not None):
        try:
            info = await chat_display_info(chat_id)
            title = str((info or {}).get("title") or "").strip()
        except Exception:      # noqa: BLE001 — title is cosmetic
            title = ""
        if title:
            titles[chat_id] = title
    return titles


def _vote_commercial(service: Any, order_id: str) -> dict[str, Any]:
    """Commercial/refund facts from the durable order and ledger."""
    order = None
    if service is not None and order_id:
        try:
            order = service.orders.store.get(order_id)
        except Exception:      # noqa: BLE001 — store absent
            order = None
    if order is None:
        return {"price_xtr": None, "financial_state": "unknown",
                "refund_state": "unknown", "order_status": None}
    entries: list[Any] = []
    try:
        entries = _ledger_entries(service, order.order_id)
    except Exception:      # noqa: BLE001 — ledger unavailable keeps order facts
        entries = []
    return {
        "price_xtr": _order_amount(order, entries),
        "financial_state": str(getattr(order.financial_state, "value",
                                       order.financial_state)),
        "refund_state": _refund_state(order, entries),
        "order_status": str(getattr(order.status, "value", order.status)),
    }


def _vote_admin_view(vote: Any, *, service: Any,
                     names: Mapping[int, str] | None = None,
                     chat_titles: Mapping[int, str] | None = None,
                     votes_for: int | None = None,
                     votes_against: int | None = None
                     ) -> dict[str, Any]:
    """One durable vote as the admin reads it (active and history)."""
    intent = vote.intent if isinstance(vote.intent, Mapping) else {}
    result = vote.result if isinstance(vote.result, Mapping) else {}
    state = str(vote.state or "")
    outcome = _vote_outcome(vote)
    if votes_for is None:
        votes_for = result.get("yes")
    if votes_against is None:
        votes_against = result.get("no")
    commercial = _vote_commercial(service, str(vote.order_id or ""))
    labels = names or {}
    from services.shop_moderation_intent import sanitize_target_label
    initiator = sanitize_target_label(
        labels.get(int(vote.buyer_user_id or 0), ""))
    if not initiator:
        initiator = f"ID {int(vote.buyer_user_id or 0)}"
    duration = intent.get("duration_seconds")
    indefinite = bool(intent.get("indefinite"))
    created = int(getattr(vote, "created_at", 0) or 0)
    closes = int(getattr(vote, "closes_at", 0) or 0)
    now = int(time.time())
    return {
        "vote_id": str(vote.vote_id),
        "kind": str(vote.kind),
        "chat_id": int(vote.chat_id),
        "chat_title": (chat_titles or {}).get(
            int(vote.chat_id), f"Чат {int(vote.chat_id)}"),
        "scope_key": str(getattr(vote, "scope_key", "")),
        "initiator_user_id": int(vote.buyer_user_id or 0),
        "initiator_label": initiator,
        "action": str(intent.get("capability")
                      or intent.get("action")
                      or ("personality_change"
                          if str(vote.kind) == "personality" else "")),
        "action_label": _vote_action_label(intent, str(vote.kind)),
        "target_label": _vote_target_label(intent),
        "duration_seconds": (int(duration)
                             if duration is not None else None),
        "duration_label": _human_term(duration, indefinite),
        "indefinite": indefinite,
        "effect_duration_seconds": intent.get("effect_duration_seconds"),
        "conditions": _vote_conditions(intent),
        "question": str(getattr(vote, "question", "") or ""),
        "proposal_text": str(getattr(vote, "proposal_text", "") or ""),
        "created_at": _ts_iso(created),
        "closes_at": _ts_iso(closes),
        "remaining_seconds": (max(0, closes - now)
                              if closes > now and state in
                              ("publishing", "open", "finalizing")
                              else 0),
        "votes_for": (int(votes_for) if votes_for is not None else None),
        "votes_against": (int(votes_against)
                          if votes_against is not None else None),
        "state": state,
        "state_label": _VOTE_STATE_LABELS.get(state, state or "—"),
        "outcome": outcome,
        "result_reason": str(result.get("reason") or ""),
        "execution_ref": str(getattr(vote, "execution_ref", "") or ""),
        "failure_reason": str(getattr(vote, "failure_reason", "") or ""),
        "grant_id": str(getattr(vote, "grant_id", "") or ""),
        "order_id": str(getattr(vote, "order_id", "") or ""),
        "price_xtr": commercial["price_xtr"],
        "financial_state": commercial["financial_state"],
        "refund_state": commercial["refund_state"],
        "order_status": commercial["order_status"],
        "poll_message_id": (int(vote.message_id)
                            if getattr(vote, "message_id", None) else None),
        "pinned_message_id": (int(vote.pinned_message_id)
                              if getattr(vote, "pinned_message_id", None)
                              else None),
        "poll_link": _poll_link(
            int(vote.chat_id),
            int(vote.message_id) if getattr(vote, "message_id", None) else None),
    }


def _vote_ballot_counts(store: Any, vote_id: str) -> tuple[int | None, int | None]:
    yes = no = 0
    try:
        from services import shop_votes
        for ballot in store.ballots(vote_id):
            if ballot.retracted:
                continue
            if ballot.choice == shop_votes.OPTION_YES:
                yes += 1
            elif ballot.choice == shop_votes.OPTION_NO:
                no += 1
    except Exception:      # noqa: BLE001 — unknown is not zero
        return None, None
    return yes, no


def _native_panel_payload(catalog: ShopCatalog) -> dict[str, Any]:
    """Real state of the in-chat native shop panel."""
    from services import shop_panel
    service_available = False
    try:
        from handlers.shop_panel import get_shop_panel_service
        service_available = get_shop_panel_service() is not None
    except Exception:      # noqa: BLE001 — panel module unavailable
        service_available = False
    return {
        "available": service_available,
        "callback_prefix": shop_panel.PANEL_CALLBACK_PREFIX,
        "products": len(getattr(catalog, "products", ()) or ()),
        "showcase_url": None,
        "showcase_available": False,
        "note": ("Нативная панель открывается командой /shop в Telegram-чате. "
                 "Отдельный Mini App-URL витрины пока не сконфигурирован."),
    }


def _image_billing_state(service: Any,
                         catalog: Any = None) -> dict[str, Any] | None:
    """Image package + free quota state used by KPI/editor (read-only)."""
    view = _image_billing_view(catalog)
    if view is None:
        return None
    checkout = _checkout_state(service)
    return {
        **view,
        "sales_open": bool(checkout.get("paid")),
    }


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


def _is_internal_admin_restore_grant(row: Any) -> bool:
    """The restoration duty's dedicated grant is not a user-facing action."""
    raw = _row_value(row, "scope_json", "{}")
    try:
        scope = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return False
    params = (scope.get("params") if isinstance(scope, Mapping) else None)
    return isinstance(params, Mapping) and bool(params.get("admin_restore"))


async def _directive_actions(chat_id: int | None, db: Any
                             ) -> tuple[list[dict[str, Any]], str]:
    """Long-running logical directives (temporary personality, tasks)."""
    try:
        from services import managed_directives
        states = tuple(managed_directives.LIVE_STATES)
        if chat_id is None:
            rows = await managed_directives.list_directives(
                db, states=states, limit=100)
        else:
            rows = await managed_directives.list_for_chat(
                db, chat_id, states=states, limit=100)
    except Exception as exc:      # noqa: BLE001 — honest unavailable
        logger.warning("[shop-web] directives read failed | %s",
                       exc.__class__.__name__)
        return [], "Не удалось прочитать активные поручения."
    from services import obligations_admin
    from services import shop_personality_effect
    effect = shop_personality_effect.default_effect()
    actions: list[dict[str, Any]] = []
    for directive in rows:
        source_kind = str(getattr(directive, "source_kind", "") or "")
        targets = (getattr(directive, "targets", {})
                   if isinstance(getattr(directive, "targets", {}), Mapping)
                   else {})
        product_kind = str(targets.get("kind") or "")
        title = {
            "shop_personality": "Временная личность",
            "personality": "Временная личность",
            "task": "Поручение",
            "parameter_override": "Изменение настройки",
            "avatar": "Смена аватара",
            "moderation_admin_restore": "Восстановление прав администратора",
        }.get(product_kind) or {
            "shop_order": "Поручение",
            "personality": "Временная личность",
            "task": "Поручение",
        }.get(source_kind, "Действие")
        try:
            entry = obligations_admin.entry_from_directive(directive)
        except Exception:      # noqa: BLE001 — canonical read-model label only
            entry = None
        human_target = (
            "" if entry is None
            or str(entry.target_label or "") in (
                "", obligations_admin.NO_TARGET_LABEL)
            else str(entry.target_label))
        if product_kind == "moderation_admin_restore":
            title = "Восстановление прав администратора"
        excerpt = str(getattr(directive, "source_text", "") or "").strip()
        state = str(getattr(directive, "state", ""))
        if product_kind == "shop_personality":
            observed = await effect.overlay_state(
                directive.chat_id, directive.order_id, directive.directive_id
            ) if effect else "unknown"
            if observed == "unknown":
                state = "unknown"
                title = "Временная личность. Состояние неизвестно"
            elif observed != "active":
                state = "inactive"
                title = "Временная личность не действует"
        actions.append({
            "id": str(directive.directive_id),
            "kind": "directive",
            "title": title,
            "product": product_kind or source_kind,
            "capabilities": [],
            "owner_user_id": getattr(directive, "owner_user_id", None),
            "chat_id": getattr(directive, "chat_id", None),
            "scope_key": str(getattr(directive, "scope_key", "global")),
            "source_kind": source_kind,
            "order_id": getattr(directive, "order_id", None),
            "started_at": (getattr(directive, "starts_at", None)
                           or getattr(directive, "created_at", None)),
            "ends_at": getattr(directive, "expires_at", None),
            "next_due_at": getattr(directive, "next_due_at", None),
            "state": state,
            "state_label": (str(entry.state_label or "") if entry else ""),
            "human_target_label": human_target,
            "target_label": (human_target
                             if product_kind == "parameter_override"
                             else ""),
            "recurrence_label": (str(entry.recurrence_label or "")
                                 if entry else ""),
            "end_label": str(entry.end_label or "") if entry else "",
            "summary": excerpt[:200],
            "run_count": int(getattr(directive, "run_count", 0) or 0),
            "completed_steps": int(
                getattr(directive, "completed_steps", 0) or 0),
            "can_cancel": str(getattr(directive, "state", "")) in (
                "active", "paused", "stopped"),
            "cancel_kind": "directive",
        })
    return actions, ""


async def _vote_actions(chat_id: int | None, *,
                        include_global: bool = True
                        ) -> tuple[list[dict[str, Any]], str]:
    """Open/finalizing native votes (moderation, collective personality)."""
    try:
        from handlers.shop_votes import get_shop_lifecycle
        lifecycle = get_shop_lifecycle()
        store = getattr(lifecycle, "store", None) if lifecycle is not None else None
        if store is None:
            return [], ("Активные голосования недоступны: модуль голосований "
                        "не подключён в этом процессе.")
        rows = store.open_for_scope_all(limit=100)
    except Exception as exc:      # noqa: BLE001 — honest unavailable
        logger.warning("[shop-web] votes read failed | %s",
                       exc.__class__.__name__)
        return [], "Не удалось прочитать активные голосования."
    scope = _scope_key(chat_id)
    actions: list[dict[str, Any]] = []
    for vote in rows:
        if chat_id is not None:
            allowed = {scope}
            if include_global:
                allowed.add(grants.SCOPE_GLOBAL)
            if vote.scope_key not in allowed:
                continue
        actions.append({
            "id": str(vote.vote_id),
            "kind": "vote",
            "title": ("Голосование по модерации"
                      if vote.kind == "moderation"
                      else "Голосование по личности"),
            "capabilities": [],
            "owner_user_id": getattr(vote, "buyer_user_id", None),
            "chat_id": getattr(vote, "chat_id", None),
            "scope_key": str(getattr(vote, "scope_key", "global")),
            "source_kind": str(getattr(vote, "kind", "")),
            "order_id": getattr(vote, "order_id", None),
            "started_at": getattr(vote, "created_at", None),
            "ends_at": getattr(vote, "closes_at", None),
            "state": str(getattr(vote, "state", "")),
            "summary": str(getattr(vote, "question", "") or "")[:200],
            "can_cancel": True,
            "cancel_kind": "vote",
        })
    return actions, ""


def _grant_order_is_terminal(order_id: Any) -> bool:
    """A grant for a delivered/refunded/cancelled order is not active work."""
    if not order_id:
        return False
    service = get_shop_service()
    store = getattr(getattr(service, "orders", None), "store", None)
    if store is None:
        return False
    try:
        order = store.get(str(order_id))
    except Exception:      # noqa: BLE001 — unknown is not terminal
        return False
    return (order is not None and order.status in (
        OrderStatus.DELIVERED, OrderStatus.REFUNDED, OrderStatus.CANCELLED))


async def _admin_actions(chat_id: int | None, *,
                         include_global: bool = True
                         ) -> tuple[list[dict[str, Any]], str]:
    """Active grants, managed actions, directives and open votes.

    One logical entry per real durable object; low-level scheduler jobs are
    not exposed separately. Missing stores are reported, never faked empty.
    """
    try:
        db = grants.get_control_db()
    except grants.ControlDatabaseUnavailable:
        return [], ("Активные действия недоступны: хранилище управления "
                    "не подключено.")
    conn = getattr(db, "db", db)
    if not hasattr(conn, "execute"):
        return [], "Активные действия недоступны: хранилище не читается."
    actions: list[dict[str, Any]] = []
    notes: list[str] = []
    # Owner Law 11 K/O: an active list must not advertise effective authority
    # that has already elapsed.  Filter before ORDER/LIMIT in every scope so an
    # expired row cannot occupy a page slot and hide a valid one.  NULL means
    # true indefinite; exactly expires_at is already expired.
    effective_now = int(time.time())
    try:
        if chat_id is None:
            cur = await conn.execute(
                "SELECT grant_id, kind, owner_user_id, chat_id, scope_key, "
                "scope_json, capabilities, source_kind, order_id, expires_at, "
                "issued_at, state FROM action_grants WHERE state='active' "
                "AND (expires_at IS NULL OR expires_at > ?) "
                "ORDER BY issued_at DESC LIMIT 50", (effective_now,))
        elif include_global:
            cur = await conn.execute(
                "SELECT grant_id, kind, owner_user_id, chat_id, scope_key, "
                "scope_json, capabilities, source_kind, order_id, expires_at, "
                "issued_at, state FROM action_grants WHERE state='active' "
                "AND (scope_key=? OR scope_key='global') "
                "AND (expires_at IS NULL OR expires_at > ?) "
                "ORDER BY issued_at DESC LIMIT 50",
                (_scope_key(chat_id), effective_now))
        else:
            cur = await conn.execute(
                "SELECT grant_id, kind, owner_user_id, chat_id, scope_key, "
                "scope_json, capabilities, source_kind, order_id, expires_at, "
                "issued_at, state FROM action_grants WHERE state='active' "
                "AND scope_key=? "
                "AND (expires_at IS NULL OR expires_at > ?) "
                "ORDER BY issued_at DESC LIMIT 50",
                (_scope_key(chat_id), effective_now))
        for row in await cur.fetchall():
            if _is_internal_admin_restore_grant(row):
                # The visible restoration duty is the directive below; this
                # internal authority has no independent owner-facing action.
                continue
            if _grant_order_is_terminal(_row_value(row, "order_id")):
                # A terminal order's leftover grant is not active work; the
                # directive (if any) remains the visible logical action.
                continue
            caps = _row_value(row, "capabilities", "[]")
            try:
                caps_list = json.loads(caps) if isinstance(caps, str) else list(caps)
            except (TypeError, ValueError):
                caps_list = []
            raw_scope = _row_value(row, "scope_json", "{}")
            try:
                scope_doc = (json.loads(raw_scope)
                             if isinstance(raw_scope, str) else raw_scope)
            except (TypeError, ValueError):
                scope_doc = {}
            scope_params = (scope_doc.get("params")
                            if isinstance(scope_doc, Mapping) else None)
            if not isinstance(scope_params, Mapping):
                scope_params = {}
            moderation_action = str(
                scope_params.get("capability") or "").strip()
            target_user_id = scope_params.get("target_user_id")
            actions.append({
                "id": str(_row_value(row, "grant_id", "")),
                "kind": "grant",
                "title": str(_row_value(row, "kind", "Действие")),
                "product": str(_row_value(row, "kind", "")),
                "moderation_action": moderation_action,
                "target_user_id": target_user_id,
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
                "cancel_kind": "grant",
            })
        if chat_id is None:
            cur = await conn.execute(
                "SELECT action_ref, grant_id, scope_key, state, created_at, "
                "updated_at FROM action_managed_actions "
                "WHERE state IN ('queued','running') "
                "ORDER BY created_at DESC LIMIT 50")
        elif include_global:
            cur = await conn.execute(
                "SELECT action_ref, grant_id, scope_key, state, created_at, "
                "updated_at FROM action_managed_actions "
                "WHERE state IN ('queued','running') "
                "AND (scope_key=? OR scope_key='global') "
                "ORDER BY created_at DESC LIMIT 50",
                (_scope_key(chat_id),))
        else:
            cur = await conn.execute(
                "SELECT action_ref, grant_id, scope_key, state, created_at, "
                "updated_at FROM action_managed_actions "
                "WHERE state IN ('queued','running') "
                "AND scope_key=? ORDER BY created_at DESC LIMIT 50",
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
                "can_cancel": True,
                "cancel_kind": "managed_action",
            })
    except Exception as exc:      # noqa: BLE001 — honest unavailable
        logger.warning("[shop-web] admin actions read failed | %s",
                       exc.__class__.__name__)
        return [], "Не удалось прочитать активные действия."
    directives, directive_note = await _directive_actions(chat_id, db)
    actions.extend(directives)
    if directive_note:
        notes.append(directive_note)
    votes, vote_note = await _vote_actions(
        chat_id, include_global=include_global)
    actions.extend(votes)
    if vote_note:
        notes.append(vote_note)
    # Resolve the initiator from the canonical identity store. The frontend
    # previously compared this user id with accessChats ids, which either hid
    # the initiator or labelled the action with an unrelated chat title.
    labels = await _identity_labels(
        [action.get("owner_user_id") for action in actions]
        + [action.get("target_user_id") for action in actions])
    for action in actions:
        uid = action.get("owner_user_id")
        action["owner_label"] = (
            labels.get(int(uid), "") if uid is not None else "")
        target_uid = action.get("target_user_id")
        if target_uid is not None:
            action["target_label"] = (
                labels.get(int(target_uid), "") or f"ID {int(target_uid)}")
    return actions, " ".join(notes)


async def _finance_payload(service: Any) -> dict[str, Any]:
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
    # Order counts: admin free runs and 0-Stars purchases are NOT revenue.
    paid_orders = free_orders = admin_runs = None
    lister = getattr(store, "list_all", None)
    if callable(lister):
        try:
            all_orders = list(lister(limit=5000))
        except Exception as exc:      # noqa: BLE001 — count unknown, not 0
            logger.warning("[shop-web] finance order count failed | %s",
                           exc.__class__.__name__)
        else:
            paid_orders = sum(1 for order in all_orders
                              if order.payment is not None)
            free_orders = sum(
                1 for order in all_orders
                if order.payment is None
                and order.financial_state is FinancialState.ZERO_PRICE)
            admin_runs = sum(
                1 for order in all_orders
                if order.financial_state is FinancialState.ADMIN_BYPASS)
    operations: list[dict[str, Any]] = []
    for entry in confirmed:
        operations.append({
            "order_id": getattr(entry, "order_id", None),
            "amount_xtr": int(getattr(entry, "amount_xtr", 0) or 0),
            "state": "confirmed",
            "created_at": _iso(getattr(entry, "created_at", None)),
        })
    for entry in pending:
        operations.append({
            "order_id": getattr(entry, "order_id", None),
            "amount_xtr": int(getattr(entry, "amount_xtr", 0) or 0),
            "state": "pending",
            "created_at": _iso(getattr(entry, "created_at", None)),
        })
    operations.sort(key=lambda row: row.get("created_at") or "", reverse=True)
    return {
        "available": True,
        "gross_xtr": gross,
        "refunds_xtr": refunds_total,
        "net_xtr": net,
        "pending_refunds": len(pending),
        "pending_refunds_xtr": pending_total,
        "confirmed_refunds": len(confirmed),
        "paid_orders": paid_orders,
        "free_orders": free_orders,
        "admin_runs": admin_runs,
        "operations": operations[:20],
        "source": "ledger",
        "note": ("По данным финансового журнала приложения. Баланс Telegram "
                 "может отличаться и здесь не показывается. Бесплатные "
                 "покупки за 0 Stars и административные запуски не входят в "
                 "выручку."),
    }


def _auction_payload(catalog: Any) -> dict[str, Any]:
    from services import shop_auction
    return shop_auction.auction_settings(catalog).as_payload()


def _replacements_payload(service: Any, *, limit: int = 50) -> list[dict]:
    """Recent replacement/auction audit rows (admin read-only)."""
    store = getattr(getattr(service, "orders", None), "store", None)
    reader = getattr(store, "list_replacements", None)
    if not callable(reader):
        return []
    try:
        rows = tuple(reader(limit=limit))
    except Exception:      # noqa: BLE001 — honest empty, not a fake history
        logger.warning("[shop-web] replacement history unavailable",
                       exc_info=True)
        return []
    payloads: list[dict] = []
    for replacement in rows:
        payload = replacement.as_payload()
        payload["created_at"] = _ts_iso(replacement.created_at)
        payload["updated_at"] = _ts_iso(replacement.updated_at)
        payload["admin_seizure"] = replacement.kind == "admin"
        payloads.append(payload)
    return payloads


def _order_auction_audit(order_id: str,
                         replacements: list[dict]) -> dict[str, Any] | None:
    for replacement in replacements:
        if order_id in (replacement.get("new_order_id"),
                        replacement.get("replaced_order_id")):
            return {
                "replacement_id": replacement.get("replacement_id"),
                "role": ("new" if order_id == replacement.get("new_order_id")
                         else "replaced"),
                "state": replacement.get("state"),
                "kind": replacement.get("kind"),
                "admin_seizure": bool(replacement.get("admin_seizure")),
                "refund_required": bool(replacement.get("refund_required")),
                "refund_queued": bool(replacement.get("refund_queued")),
                "counterparty_order_id": (
                    replacement.get("replaced_order_id")
                    if order_id == replacement.get("new_order_id")
                    else replacement.get("new_order_id")),
            }
    return None


async def _admin_overview(request: Request, user,
                          chat_id: int | None,
                          auth: dict[str, Any] | None = None
                          ) -> dict[str, Any]:
    service = get_shop_service()
    catalog = await _catalog_for(service, chat_id)
    checkout = _checkout_state(service)
    auth = auth or await _shop_access(request, user, chat_id)
    is_global_admin = bool(auth["global"])
    vote_ready = await _service_vote_ready(service, chat_id)
    # One canonical ACL pass for every shop key in this scope; each row only
    # renders the boolean, it never invents its own authorization rule.
    overview_keys: list[str] = []
    for spec in catalog.products:
        overview_keys.extend(_product_write_keys(spec))
    overview_keys.extend(_shop_voting_keys())
    overview_keys.extend(_shop_auction_keys())
    for action_key in (*MODERATION_DURATION_ACTIONS,
                       *MODERATION_ONESHOT_ACTIONS):
        overview_keys.extend(_action_write_keys(action_key))
    denied = set(await _shop_key_denials(auth, overview_keys))
    scope_updated = getattr(catalog.scope, "updated_at", None)
    products = []
    for spec in catalog.products:
        effective = _catalog_product_effective(catalog, spec)
        payload = _product_payload(effective, chat_id, vote_ready=vote_ready,
                                   updated_at=scope_updated)
        payload.update(_raw_price_view(
            request, spec, chat_id=chat_id, catalog=catalog,
            effective=effective))
        if spec.key in (ProductKey.PERSONALITY, ProductKey.AVATAR):
            payload['conflict'] = await _catalog_conflict(
                service, user, spec.key, chat_id, tiers=payload['tiers'])
        payload["can_edit"] = not any(
            key in denied for key in _product_write_keys(spec))
        if spec.key is ProductKey.IMAGE_GENERATION:
            payload["image_billing"] = _image_billing_view(catalog)
        if spec.key is ProductKey.MODERATION:
            payload["actions"] = []
            for action_key in (*MODERATION_DURATION_ACTIONS,
                               *MODERATION_ONESHOT_ACTIONS):
                action_eff = catalog.effective(
                    ProductKey.MODERATION, action_key=action_key)
                action_row = _action_payload(action_eff, action_key, chat_id,
                                             vote_ready=vote_ready,
                                             updated_at=scope_updated)
                action_row["can_edit"] = not any(
                    key in denied
                    for key in _action_write_keys(action_key))
                payload["actions"].append(action_row)
            product_eff = catalog.effective(ProductKey.MODERATION)
            reference = getattr(catalog, "moderation_reference", None)
            grid_eff = (reference() if callable(reference) else None) \
                or product_eff
            admin_grid_tiers = (
                _tier_payloads(grid_eff)
                if grid_eff is not None
                and bool(getattr(grid_eff, "has_tiers", False)) else [])
            payload["moderation"] = {
                "shared_tiers": admin_grid_tiers,
                "has_shared_tier_grid": bool(admin_grid_tiers),
                "long_actions": [
                    row for row in payload["actions"]
                    if row.get("kind") == "duration"],
                "one_shot_actions": [
                    row for row in payload["actions"]
                    if row.get("kind") == "one_shot"],
                "indefinite_blocked": bool(product_eff.indefinite_blocked),
                "indefinite_conflict": catalog.setting(
                    moderation_indefinite_conflict_key(), None),
            }
            # The admin-moderation permission is a chat-local governance
            # switch. It is never read from the global commercial scope and is
            # editable only by the project owner or an explicitly authorized
            # operator (the existing ACL matrix decides).
            admin_denied = await _shop_key_denials(
                auth, [MODERATION_ADMIN_ALLOWED_KEY])
            raw_admin_flag = (
                getattr(catalog.scope, "overrides", {}) or {}).get(
                    MODERATION_ADMIN_ALLOWED_KEY)
            payload["moderation"]["allow_admin_moderation"] = bool(
                raw_admin_flag is True
                or (isinstance(raw_admin_flag, str)
                    and raw_admin_flag.strip().lower()
                    in ("1", "true", "yes", "on")))
            payload["moderation"]["admin_moderation_scope_supported"] = bool(
                chat_id is not None)
            payload["moderation"]["can_edit_admin_moderation"] = bool(
                chat_id is not None and not admin_denied)
            # Global + per-chat governance switch (owner 2026-12-16): ON by
            # default; chat override wins over the global setting.
            priority_denied = await _shop_key_denials(
                auth, [MODERATION_AUTHORITY_PRIORITY_KEY])
            overrides = getattr(catalog.scope, "overrides", {}) or {}
            raw_priority = catalog.setting(
                MODERATION_AUTHORITY_PRIORITY_KEY, True)
            if isinstance(raw_priority, str):
                priority_value = (
                    raw_priority.strip().lower()
                    in ("1", "true", "yes", "on")
                    if raw_priority.strip() else True)
            elif raw_priority is None:
                priority_value = True
            elif isinstance(raw_priority, (bool, int, float)):
                priority_value = bool(raw_priority)
            else:
                priority_value = True
            local_priority = overrides.get(
                MODERATION_AUTHORITY_PRIORITY_KEY, "__absent__")
            payload["moderation"]["authority_priority"] = bool(priority_value)
            payload["moderation"]["can_edit_authority_priority"] = bool(
                not priority_denied)
            payload["moderation"]["authority_priority_inherited"] = bool(
                chat_id is not None and local_priority in (
                    "__absent__", None))
        executor = _executor_available(service, spec.key.value)
        products.append(_enrich_product(
            payload, executor_available=executor))
    actions, actions_note = await _admin_actions(
        chat_id, include_global=is_global_admin)
    if is_global_admin:
        replacements = _replacements_payload(service)
    else:
        # A chat-scoped admin sees only their chat's orders/settings; the
        # global ledger and replacement audit stay global-admin data.
        replacements = []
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
                commerce_chat = (
                    order.origin_chat_id
                    if getattr(order, "origin_chat_id", None) is not None
                    else order.chat_id)
                if chat_id is not None:
                    if not is_global_admin:
                        # A chat-scoped admin sees only commerce orders of the
                        # authorized chat. GLOBAL products store chat_id=None
                        # and the purchase chat in origin_chat_id.
                        if commerce_chat != chat_id:
                            continue
                    elif order.chat_id not in (None, chat_id):
                        continue
                # Never mark a GLOBAL product's order as an admin-visible
                # amount for a local admin; only the global admin (or the
                # buyer/payer) may see it.
                viewer_is_admin = bool(
                    is_global_admin
                    or (commerce_chat == chat_id and order.chat_id is not None))
                try:
                    payload = await _order_payload(
                        service, order, viewer_id=int(user.id),
                        viewer_is_admin=viewer_is_admin)
                except _LedgerUnavailable:
                    orders_note = ("Не удалось проверить статус возвратов — "
                                   "часть заказов скрыта.")
                    break
                payload["auction"] = _order_auction_audit(
                    order.order_id, replacements)
                active_orders.append(payload)
            orders_note = orders_note or (
                "Показаны активные и исполняемые заказы. Полный журнал — "
                "во вкладке «Заказы».")
    if is_global_admin:
        finance = await _finance_payload(service)
    else:
        finance = {
            "available": False,
            "gross_xtr": None, "refunds_xtr": None, "net_xtr": None,
            "pending_refunds": None, "pending_refunds_xtr": None,
            "confirmed_refunds": None,
            "paid_orders": None, "free_orders": None, "admin_runs": None,
            "operations": [],
            "note": ("Финансовый журнал доступен только глобальному "
                     "администратору."),
        }
    # One logical KPI per durable action: a grant belonging to a directive is
    # the same work, not a second action.
    directive_order_ids = {
        a.get("order_id") for a in actions
        if a.get("kind") == "directive" and a.get("order_id")}
    logical_actions = [
        a for a in actions
        if not (a.get("kind") == "grant"
                and a.get("order_id") in directive_order_ids)]
    kpi = {
        "revenue_xtr": finance.get("gross_xtr"),
        "purchases": finance.get("paid_orders"),
        "free_orders": finance.get("free_orders"),
        "admin_runs": finance.get("admin_runs"),
        "active_actions": sum(
            a.get("state") not in ("inactive", "unknown") for a in logical_actions),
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
        "payment_mode": _payment_mode_payload(
            catalog.global_payment_mode(),
            can_edit=bool(is_global_admin)),
        "payment_secret_configured": bool(
            getattr(service, "payload_secret", None) is not None),
        "context_provider_configured": bool(
            getattr(service, "context_provider", None) is not None),
        "scope_mode": "chat" if chat_id is not None else "global",
        "scope_label": _scope_label(chat_id),
        "native_panel": _native_panel_payload(catalog),
        "voting": _voting_payload(
            catalog, chat_id=chat_id, can_access_chat=True,
            can_edit_param=not any(
                key in denied for key in _shop_voting_keys())),
        "auction": {
            **_auction_payload(catalog),
            "can_access_chat": True,
            "can_edit_param": not any(
                key in denied for key in _shop_auction_keys()),
        },
        "image": _image_billing_state(service, catalog),
        "inheritance": {
            "catalog_scope": "chat" if chat_id is not None else "global",
            "local_override": bool(catalog.scope.overrides),
            "source_label": ("Настройки чата" if chat_id is not None
                             else "Весь бот"),
            "catalog_note": ("Коммерческие значения разрешаются по выбранной "
                             "области: чат → глобальные defaults."),
            "chat_note": ("«Весь бот» не перезаписывает локальные значения; "
                          "inherit означает отсутствие собственного режима."),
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
        "catalog_version": _catalog_version(catalog),
        "updated_at": scope_updated,
        "scope": {
            "kind": "chat" if chat_id is not None else "global",
            "chat_id": chat_id,
            "label": _scope_label(chat_id),
            "can_edit": not bool(denied),
            "can_access_chat": True,
            "updated_at": scope_updated,
            "source": ("chat_params" if chat_id is not None
                       else "bot_settings"),
        },
        "checkout": checkout,
        "products": products,
        "orders": active_orders,
        "replacements": replacements,
        "replacements_available": bool(is_global_admin),
        "orders_available": store is not None,
        "orders_note": orders_note,
        "actions": logical_actions,
        "actions_available": not actions_note,
        "actions_note": actions_note,
        "finance": finance,
        "kpi": kpi,
        "emergency": emergency,
        "settings": settings,
        "payment_mode": _payment_mode_payload(
            catalog.global_payment_mode(),
            can_edit=bool(is_global_admin)),
        "note": ("Обычная покупка оплачивается Stars как у любого "
                 "пользователя. Административный запуск выполняется для "
                 "владельца бесплатно и не попадает в выручку; он использует "
                 "тот же контур исполнения."),
    }


@shop_router.get("/balance")
async def shop_balance(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Generation balance: real purchased credits + real free daily quota.

    A chat is required because credits and the free quota are per (chat,user);
    without one the endpoint says so instead of inventing a total.
    """
    chat_id = _chat_id_or_none(x_chat_id)
    service = get_shop_service()
    if service is None:
        return {"ok": False, "chat_id": chat_id, "credits": None,
                "credits_available": False,
                "free": {"available": False, "status": "unknown",
                         "note": "Магазин временно недоступен."},
                "packages": None,
                "note": "Баланс генераций временно недоступен."}
    if chat_id is None:
        return {"ok": True, "chat_id": None, "credits": None,
                "credits_available": False,
                "free": {"available": False, "status": "chat_required",
                         "note": "Выберите чат: баланс генераций привязан "
                                 "к чату."},
                "packages": None,
                "note": "Выберите чат, чтобы увидеть баланс генераций."}
    summary_fn = getattr(service, "image_credits_summary", None)
    summary: dict[str, Any] | None = None
    if callable(summary_fn):
        try:
            summary = await summary_fn(user_id=int(user.id), chat_id=chat_id)
        except Exception as exc:      # noqa: BLE001 — honest unknown
            logger.warning("[shop-web] balance read failed | %s",
                           exc.__class__.__name__)
            summary = None
    if not summary or not summary.get("available"):
        return {"ok": True, "chat_id": chat_id, "credits": None,
                "credits_available": False,
                "free": {"available": False, "status": "unknown",
                         "note": "Бесплатные генерации временно не удалось "
                                 "проверить."},
                "packages": None,
                "note": "Баланс генераций временно недоступен: учёт кредитов "
                        "не ответил."}
    paid = int(summary.get("paid_available") or 0)
    free_remaining = summary.get("free_remaining")
    if free_remaining is None:
        free_status = "unlimited"
    elif int(free_remaining) > 0:
        free_status = "available"
    else:
        free_status = "quota_exhausted"
    return {
        "ok": True,
        "chat_id": chat_id,
        "credits": paid,
        "credits_available": True,
        "free": {
            "available": True,
            "status": free_status,
            "limit": summary.get("free_limit"),
            "used": summary.get("free_used"),
            "remaining": free_remaining,
            "note": "",
        },
        "packages": {
            "size": summary.get("pack_size"),
            "price_xtr": summary.get("price_xtr"),
            "price_state": summary.get("price_state"),
            "price_label": summary.get("price_label"),
            "sales_enabled": bool(summary.get("sales_enabled")),
            "can_purchase": bool(summary.get("can_purchase")),
        },
        "note": "Купленные генерации не сгорают. Бесплатная квота "
                "обновляется каждый день.",
    }


@shop_router.get("/admin/overview")
async def shop_admin_overview(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Admin surface data: catalog readiness, active orders/actions, ledger.

    §4.4: global admin for the global scope; a chat admin/moderator with a
    ``chat_admins`` grant and per-key edit rights for their chat.
    """
    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    return await _admin_overview(request, user, chat_id, auth=auth)


def _parse_iso(value: Any) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return (parsed.replace(tzinfo=timezone.utc)
            if parsed.tzinfo is None else parsed)


def _period_cutoff(period: str | None) -> datetime | None:
    if not period or period in ("all", "any"):
        return None
    now = datetime.now(timezone.utc)
    if period in ("today", "1d"):
        return now - timedelta(days=1)
    if period in ("7d", "week"):
        return now - timedelta(days=7)
    if period in ("30d", "month"):
        return now - timedelta(days=30)
    return None


def _admin_order_matches(
        payload: dict[str, Any], *, status: str | None, product: str | None,
        q: str | None, scope: str | None, cutoff: datetime | None) -> bool:
    if product and payload.get("product_key") != product:
        return False
    if status and payload.get("display_status") != status \
            and payload.get("status") != status:
        return False
    if scope:
        chat_id = payload.get("chat_id")
        if scope == "global" and chat_id is not None:
            return False
        if scope == "chat" and chat_id is None:
            return False
        if scope not in ("global", "chat"):
            try:
                if int(scope) != int(chat_id):
                    return False
            except (TypeError, ValueError):
                return False
    if cutoff is not None:
        created = _parse_iso(payload.get("created_at"))
        if created is None or created < cutoff:
            return False
    if q:
        needle = str(q).strip().lower()
        haystack = " ".join(str(payload.get(field) or "") for field in (
            "product_title", "product_key", "order_id", "display_status",
            "status_label", "buyer_user_id")).lower()
        if needle not in haystack:
            return False
    return True


async def _admin_order_payloads(service: Any, orders: list[Order], *,
                                viewer_id: int,
                                replacements: list[dict] | None = None
                                ) -> list[dict[str, Any]]:
    payloads: list[dict[str, Any]] = []
    replacements = list(replacements or ())
    for order in orders:
        payload = await _order_payload(
            service, order, viewer_id=viewer_id, viewer_is_admin=True)
        # The replacement audit is the durable link between a displaced and a
        # new order. Surface it on the journal row so the admin sees the same
        # fact as the order detail instead of recomputing it in the browser.
        payload["auction"] = _order_auction_audit(
            order.order_id, replacements)
        payload["buyer_user_id"] = int(order.buyer_user_id)
        payload["scope_key"] = _scope_key(order.chat_id)
        payload["scope_label"] = _scope_label(order.chat_id)
        payload["has_payment"] = order.payment is not None
        payload["is_admin_run"] = (
            order.financial_state is FinancialState.ADMIN_BYPASS)
        payload["is_zero_price"] = (
            order.financial_state is FinancialState.ZERO_PRICE)
        payloads.append(payload)
    # The order journal is global-admin only. Resolve each buyer from the
    # same canonical identity store used by the vote journal instead of
    # letting the UI show "вы" or nothing for every other buyer.
    labels = await _identity_labels(
        item.get("buyer_user_id") for item in payloads)
    for item in payloads:
        uid = item.get("buyer_user_id")
        item["buyer_label"] = (
            labels.get(int(uid), "") if uid is not None else "")
    return payloads


@shop_router.get("/admin/orders")
async def shop_admin_orders(
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
    status: str | None = None,
    product: str | None = None,
    q: str | None = None,
    scope: str | None = None,
    period: str | None = None,
    limit: int = 200,
) -> Any:
    """Full durable order journal with practical filters (admin only)."""
    service = get_shop_service()
    if service is None:
        return JSONResponse(
            status_code=503,
            content={"ok": False, "orders": [], "error": "shop_unavailable",
                     "detail": "Магазин временно недоступен."})
    store = getattr(getattr(service, "orders", None), "store", None)
    lister = getattr(store, "list_all", None)
    if not callable(lister):
        return JSONResponse(
            status_code=503,
            content={"ok": False, "orders": [], "error": "orders_unavailable",
                     "detail": "Хранилище заказов не поддерживает полный "
                               "журнал."})
    try:
        orders = list(lister(limit=max(1, min(int(limit or 200), 1000))))
    except Exception as exc:      # noqa: BLE001 — honest unavailable
        logger.warning("[shop-web] admin orders read failed | %s",
                       exc.__class__.__name__)
        return JSONResponse(
            status_code=503,
            content={"ok": False, "orders": [], "error": "orders_unavailable",
                     "detail": "Не удалось прочитать журнал заказов."})
    try:
        payloads = await _admin_order_payloads(
            service, orders, viewer_id=int(user.id),
            replacements=_replacements_payload(service))
    except _LedgerUnavailable:
        return JSONResponse(
            status_code=503,
            content={"ok": False, "orders": [], "error": "orders_unavailable",
                     "detail": "Не удалось проверить статус возвратов и "
                               "оплаты."})
    cutoff = _period_cutoff(period)
    filtered = [
        item for item in payloads
        if _admin_order_matches(item, status=status, product=product, q=q,
                                scope=scope, cutoff=cutoff)]
    counts: dict[str, int] = {}
    for item in payloads:
        key = str(item.get("display_status") or "")
        counts[key] = counts.get(key, 0) + 1
    return {
        "ok": True,
        "orders": filtered,
        "count": len(filtered),
        "total": len(payloads),
        "status_counts": counts,
        "filters": {"status": status, "product": product, "q": q,
                    "scope": scope, "period": period, "limit": limit},
        "note": ("Журнал приложения. Суммы и действия видны только "
                 "администратору."),
    }


@shop_router.get("/admin/orders/{order_id}")
async def shop_admin_order_detail(
    order_id: str,
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
) -> Any:
    """One order with execution history, ledger and allowed admin actions."""
    service = get_shop_service()
    if service is None:
        raise HTTPException(status_code=503, detail="Магазин недоступен.")
    try:
        order = service.orders.store.get(order_id)
    except Exception:      # noqa: BLE001
        order = None
    if order is None:
        raise HTTPException(status_code=404, detail="Заказ не найден.")
    try:
        entries = _ledger_entries(service, order.order_id)
    except _LedgerUnavailable:
        raise HTTPException(status_code=503,
                            detail="Статус возвратов временно недоступен.")
    payload = await _order_payload(
        service, order, viewer_id=int(user.id), viewer_is_admin=True)
    payload["auction"] = _order_auction_audit(
        order.order_id, _replacements_payload(service))
    payload["buyer_user_id"] = int(order.buyer_user_id)
    payload["buyer_label"] = (
        await _identity_labels([order.buyer_user_id])
    ).get(int(order.buyer_user_id), "")
    payload["scope_key"] = _scope_key(order.chat_id)
    payload["scope_label"] = _scope_label(order.chat_id)
    payload["has_payment"] = order.payment is not None
    payload["is_admin_run"] = (
        order.financial_state is FinancialState.ADMIN_BYPASS)
    payload["is_zero_price"] = (
        order.financial_state is FinancialState.ZERO_PRICE)
    payload["ledger"] = [
        {
            "kind": _entry_kind(entry),
            "amount_xtr": int(getattr(entry, "amount_xtr", 0) or 0),
            "requires_refund": bool(getattr(entry, "requires_refund", False)),
            "refund_state": getattr(entry, "refund_state", None),
            "created_at": _iso(getattr(entry, "created_at", None)),
        }
        for entry in entries
    ]
    payload["history"] = [
        {
            "at": _iso(getattr(event, "at", None)),
            "from_status": getattr(
                getattr(event, "from_status", None), "value", None),
            "to_status": getattr(
                getattr(event, "to_status", None), "value", None),
            "reason": getattr(event, "reason", None),
        }
        for event in getattr(order, "history", ()) or ()
    ]
    quote = order.quote
    payload["quote"] = None if quote is None else {
        "revision": quote.revision,
        "scope": getattr(quote.scope, "value", quote.scope),
        "duration_seconds": quote.duration_seconds,
        "list_price_xtr": quote.list_price_xtr,
        "actual_price_xtr": quote.actual_price_xtr,
        "authorization_source": getattr(
            quote.authorization_source, "value", quote.authorization_source),
        "tier_label": quote.tier_label,
        "frozen_at": _iso(quote.frozen_at),
        "terms": dict(quote.terms or {}),
    }
    can_refund = False
    checker = getattr(service, "can_refund", None)
    if callable(checker):
        try:
            can_refund = bool(await checker(order))
        except Exception:      # noqa: BLE001 — unknown, not a fake action
            can_refund = False
    payload["can_refund"] = can_refund
    payload["refundable_amount_xtr"] = (
        int(order.payment.amount_xtr)
        if can_refund and order.payment is not None else None)
    return {"ok": True, "order": payload}


@shop_router.post("/admin/orders/{order_id}/refund")
async def shop_admin_refund_order(
    order_id: str,
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
    body: RefundRequest | None = None,
) -> dict[str, Any]:
    """Queue a full Stars refund via the existing durable outbox."""
    service = get_shop_service()
    if service is None:
        raise HTTPException(status_code=503, detail="Магазин недоступен.")
    requester = getattr(service, "request_refund", None)
    if not callable(requester):
        raise HTTPException(status_code=503,
                            detail="Механизм возвратов недоступен.")
    reason = (body.reason if body is not None and body.reason
              else "admin_refund")
    try:
        order = await requester(
            order_id, actor_user_id=int(user.id), reason=reason)
    except OrderNotFound:
        raise HTTPException(status_code=404, detail="Заказ не найден.")
    except RefundNotAllowed as exc:
        reason_code = getattr(exc, "reason", "")
        if reason_code == "confirmed_refund_exists":
            raise HTTPException(status_code=409,
                                detail="Возврат уже подтверждён.")
        if reason_code == "no_payment_fact":
            raise HTTPException(
                status_code=400,
                detail="У заказа нет оплаты Stars: возвращать нечего.")
        if reason_code == "no_charge":
            raise HTTPException(status_code=400,
                                detail="Сумма к возврату отсутствует.")
        raise HTTPException(status_code=409,
                            detail="Возврат недоступен для этого заказа.")
    except Exception as exc:      # noqa: BLE001 — no secret in response
        logger.warning("[shop-web] admin refund failed | order=%s | %s",
                       order_id, exc.__class__.__name__)
        raise HTTPException(status_code=503,
                            detail="Не удалось поставить возврат в очередь.")
    refund = order.refund
    return {
        "ok": True,
        "order_id": order_id,
        "refund": {
            "state": (refund.status if refund is not None else "pending"),
            "amount_xtr": (refund.amount_xtr if refund is not None else None),
            "id": (refund.refund_id if refund is not None else None),
        },
        "message": ("Возврат Stars поставлен в очередь. Существующий серверный "
                    "механизм выполнит его; повторный возврат не создаётся."),
    }


@shop_router.post("/admin/settings/voting")
async def shop_admin_update_voting(
    body: VotingUpdateRequest,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Save legacy voting policy to the same scoped keys the vote engine reads.

    ``poll_seconds`` is only a fallback for rows without a frozen policy; new
    votes take their timer from the per-chat ``shop.votes.timers`` table.
    """
    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    items: list[tuple[str, Any, str]] = []
    if "poll_seconds" in body.model_fields_set and body.poll_seconds is not None:
        items.append(("shop.votes.poll_seconds", int(body.poll_seconds),
                      CATEGORY_LIMITS))
    if ("session_ttl_seconds" in body.model_fields_set
            and body.session_ttl_seconds is not None):
        items.append(("shop.votes.session_ttl_seconds",
                      int(body.session_ttl_seconds), CATEGORY_LIMITS))
    if not items:
        raise HTTPException(status_code=422, detail="Нет изменений.")
    await _require_shop_edit(
        request, user, chat_id, [key for key, _value, _cat in items],
        auth=auth)
    await _write_scope_items(request, user, chat_id, items)
    resolver = getattr(get_shop_service(), "resolver", None)
    voting = (_voting_payload(
        await resolver.catalog(chat_id), chat_id=chat_id,
        can_access_chat=True, can_edit_param=True)
        if resolver is not None else _voting_payload(
            chat_id=chat_id, can_access_chat=True, can_edit_param=True))
    return {"ok": True, "voting": voting,
            "note": "Параметры голосований сохранены."}


# ── menu behaviour: nearest-term wait + idle window TTL (owner 2026-12-08) ───
_MENU_BEHAVIOR_KEYS = (
    "shop.panel.tier_wait_seconds",
    "shop.panel.idle_ttl_seconds",
)
_MENU_BEHAVIOR_DEFAULTS = {
    "shop.panel.tier_wait_seconds": 30,
    "shop.panel.idle_ttl_seconds": 120,
}


class MenuBehaviorUpdateRequest(BaseModel):
    mode: str | None = None
    tier_wait_seconds: int | None = Field(default=None, ge=1)
    idle_ttl_seconds: int | None = Field(default=None, ge=1)
    expected_updated_at: str | None = None


def _menu_behavior_payload(cache, chat_root: Any, chat_id: int | None,
                           *, can_edit: bool, inherited: bool) -> dict[str, Any]:
    global_values = {}
    try:
        global_values = dict(cache.get_all() or {}) if cache else {}
    except Exception:      # noqa: BLE001 — cache unavailable = defaults
        global_values = {}
    getter = getattr(cache, "get", None) if cache is not None else None
    if callable(getter):
        for key in _MENU_BEHAVIOR_KEYS:
            if key not in global_values:
                try:
                    value = getter(key, None)
                except Exception:      # noqa: BLE001
                    value = None
                if value is not None:
                    global_values[key] = value
    overrides: dict[str, Any] = {}
    if isinstance(chat_root, Mapping):
        overrides = dict(chat_root.get("overrides") or {})

    def _pick(key: str) -> int:
        raw = overrides.get(key) if chat_id is not None else None
        if raw in (None, ""):
            raw = global_values.get(key)
        try:
            return max(1, int(float(raw)))
        except (TypeError, ValueError):
            return int(_MENU_BEHAVIOR_DEFAULTS[key])

    return {
        "ok": True,
        "available": True,
        "scope": "chat" if chat_id is not None else "global",
        "chat_id": chat_id,
        "can_edit": bool(can_edit),
        "inherited": bool(inherited),
        "tier_wait_seconds": _pick("shop.panel.tier_wait_seconds"),
        "idle_ttl_seconds": _pick("shop.panel.idle_ttl_seconds"),
        "defaults": dict(_MENU_BEHAVIOR_DEFAULTS),
    }


async def _menu_behavior_state(request: Request, chat_id: int | None,
                               auth: dict[str, Any]) -> dict[str, Any]:
    cache = getattr(request.app.state, "cache", None)
    chat_root: Any = {}
    if chat_id is not None:
        from services import chat_params

        try:
            chat_root = await chat_params.get_all_chat_params(int(chat_id))
        except Exception as exc:      # noqa: BLE001
            raise HTTPException(
                status_code=503,
                detail="Не удалось прочитать настройки чата.") from exc
    denied = await _shop_key_denials(auth, _MENU_BEHAVIOR_KEYS)
    overrides = (chat_root.get("overrides")
                 if isinstance(chat_root, Mapping) else {}) or {}
    return _menu_behavior_payload(
        cache, chat_root, chat_id, can_edit=not denied,
        inherited=bool(chat_id is not None
                       and not any(key in overrides
                                   for key in _MENU_BEHAVIOR_KEYS)))


@shop_router.get("/admin/menu-behavior")
async def shop_admin_menu_behavior(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Read the two editable menu-lifecycle values for the selected scope."""
    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    return await _menu_behavior_state(request, chat_id, auth)


@shop_router.post("/admin/menu-behavior")
async def shop_admin_update_menu_behavior(
    body: MenuBehaviorUpdateRequest,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Save the nearest-term wait / idle window TTL in the selected scope."""
    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    mode = str(body.mode or "").strip().lower()
    removed: frozenset[str] = frozenset()
    items: list[tuple[str, Any, str]] = []
    if mode == "inherit":
        if chat_id is None:
            raise HTTPException(
                status_code=422,
                detail="Общие настройки нельзя вернуть к наследованию.")
        removed = frozenset(_MENU_BEHAVIOR_KEYS)
    else:
        if "tier_wait_seconds" in body.model_fields_set \
                and body.tier_wait_seconds is not None:
            items.append(("shop.panel.tier_wait_seconds",
                          int(body.tier_wait_seconds), CATEGORY_LIMITS))
        if "idle_ttl_seconds" in body.model_fields_set \
                and body.idle_ttl_seconds is not None:
            items.append(("shop.panel.idle_ttl_seconds",
                          int(body.idle_ttl_seconds), CATEGORY_LIMITS))
    if not items and not removed:
        raise HTTPException(status_code=422, detail="Нет изменений.")
    await _require_shop_edit(
        request, user, chat_id, [*_MENU_BEHAVIOR_KEYS], auth=auth)
    await _write_scope_items(
        request, user, chat_id, items, removed=removed,
        expected_updated_at=body.expected_updated_at)
    # Apply the saved value to the next window without waiting for a restart.
    resolver = getattr(get_shop_service(), "resolver", None)
    if resolver is not None:
        try:
            await resolver.invalidate(chat_id)
        except Exception:      # noqa: BLE001 — cache will self-refresh
            logger.info("[shop-web] menu behaviour invalidate skipped")
    return await _menu_behavior_state(request, chat_id, auth)


# ── voting timers + active votes + decision history (owner 2026-12-08) ──────
_VOTE_TIMERS_KEY = "shop.votes.timers"

_TIMER_ERROR_TEXT = {
    "timer ranges must be a non-empty list":
        "Нужен хотя бы один диапазон продолжительности.",
    "each range must be [max_effect_seconds, vote_seconds]":
        "Каждая строка должна содержать границу срока и таймер голосования.",
    "vote timer must be a positive int":
        "Таймер голосования должен быть положительным целым числом.",
    "only one open-ended tail is allowed":
        "Диапазон «свыше» может быть только один.",
    "open-ended tail must be last":
        "Диапазон «свыше» должен быть последним в таблице.",
    "range bounds must be strictly increasing":
        "Границы сроков должны строго возрастать.",
    "a final open-ended range is required":
        "Нужен завершающий диапазон «свыше» для всех больших сроков.",
    "indefinite timer must be a positive int":
        "Таймер для бессрочного эффекта должен быть положительным.",
    "indefinite timer must be >= every finite timer":
        "Таймер бессрочного эффекта не может быть меньше остальных "
        "таймеров этого действия.",
}


def _timer_error_text(exc: Exception) -> str:
    text = str(exc or "").strip()
    if text in _TIMER_ERROR_TEXT:
        return _TIMER_ERROR_TEXT[text]
    if text.startswith("invalid one_off timer"):
        return "Таймер разового действия должен быть положительным."
    if text.startswith("unknown one-off timer action"):
        return "Неизвестное разовое действие."
    if text.startswith("unknown long timer action"):
        return "Неизвестное длительное действие."
    if text.startswith("no voting timer configured"):
        return "Для этого действия не настроен таймер голосования."
    if text.startswith("timer config"):
        return "Настройки таймеров имеют неверный формат."
    return "Проверьте таймеры: сервер отклонил настройку."


class VoteTimerSaveRequest(BaseModel):
    #: Whole-table save (atomic) or, when ``timers`` is omitted, one action.
    action: str | None = Field(default=None, max_length=64)
    mode: str = Field(default="set", pattern="^(set|inherit)$")
    timers: dict[str, Any] | None = None
    ranges: list[list[Any]] | None = None
    indefinite: int | None = None
    vote_seconds: int | None = None
    expected_updated_at: str | None = None


class VoteTimerPreviewRequest(BaseModel):
    action: str = Field(min_length=1, max_length=64)
    effect_seconds: int | None = None
    indefinite: bool = False
    #: Optional unsaved table entry for one action (server-validated).
    ranges: list[list[Any]] | None = None
    indefinite_seconds: int | None = None
    vote_seconds: int | None = None


async def _vote_timer_raw(request: Request, chat_id: int | None
                          ) -> tuple[Any, Any, str | None]:
    """Raw global and chat timer values plus the chat optimistic token."""
    cache = getattr(request.app.state, "cache", None)
    global_raw = None
    if cache is not None:
        try:
            global_raw = (cache.get_all() or {}).get(_VOTE_TIMERS_KEY)
        except Exception:      # noqa: BLE001 — cache unavailable, honest error
            raise HTTPException(status_code=503,
                                detail="Настройки таймеров недоступны.")
    chat_raw = None
    updated_at = None
    if chat_id is not None:
        from services import chat_params
        try:
            root = await chat_params.get_all_chat_params(int(chat_id))
        except Exception as exc:      # noqa: BLE001
            raise HTTPException(
                status_code=503,
                detail="Не удалось прочитать настройки чата.") from exc
        chat_raw = (root.get("overrides") or {}).get(_VOTE_TIMERS_KEY)
        try:
            catalog = await _catalog_for(get_shop_service(), chat_id)
            stamp = getattr(getattr(catalog, "scope", None), "updated_at", None)
            if isinstance(stamp, datetime):
                stamp = _iso(stamp)
            updated_at = stamp
        except HTTPException:
            # A missing shop service does not hide the raw timer table; the
            # optimistic token is simply unavailable in that environment.
            updated_at = None
    return global_raw, chat_raw, updated_at


def _vote_timers_payload(*, global_raw: Any, chat_raw: Any,
                         chat_id: int | None, can_edit: bool,
                         updated_at: Any = None) -> dict[str, Any]:
    from services import shop_votes
    try:
        view = shop_votes.preview_timers_view(global_raw, chat_raw)
        global_view = shop_votes.timer_settings_view(global_raw, None)
    except shop_votes.TimerConfigError as exc:
        return {
            "ok": False,
            "available": False,
            "scope": "chat" if chat_id is not None else "global",
            "chat_id": chat_id,
            "can_edit": can_edit,
            "note": ("Сохранённые таймеры повреждены: "
                     + _timer_error_text(exc)),
        }
    actions = view.get("actions") or []
    for entry in actions:
        entry["label"] = _VOTE_ACTION_LABELS.get(
            str(entry.get("action") or ""), str(entry.get("action") or ""))
    global_actions = {str(item.get("action")): item
                      for item in (global_view.get("actions") or [])}
    return {
        "ok": True,
        "available": True,
        "schema": view.get("schema"),
        "scope": "chat" if chat_id is not None else "global",
        "chat_id": chat_id,
        "can_edit": bool(can_edit),
        "inherited": bool(chat_id is not None and chat_raw is None),
        "updated_at": updated_at,
        "actions": actions,
        "global_actions": global_actions,
        "effective": view.get("effective") or {},
        "preview": view.get("preview") or [],
        "raw": {"global": global_raw, "chat": chat_raw},
        "note": ("Таймеры разрешаются тем же серверным механизмом, что и "
                 "реальное оформление. Показаны действующие значения."),
    }


@shop_router.get("/admin/vote-timers")
async def shop_admin_vote_timers(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Canonical timers read contract for the selected scope."""
    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    denied = await _shop_key_denials(auth, [_VOTE_TIMERS_KEY])
    global_raw, chat_raw, updated_at = await _vote_timer_raw(request, chat_id)
    payload = _vote_timers_payload(
        global_raw=global_raw, chat_raw=chat_raw, chat_id=chat_id,
        can_edit=not denied, updated_at=updated_at)
    payload["chat_title"] = ""
    if chat_id is not None:
        titles = await _chat_titles([chat_id])
        payload["chat_title"] = titles.get(int(chat_id), "")
    return payload


@shop_router.post("/admin/vote-timers")
async def shop_admin_save_vote_timer(
    body: VoteTimerSaveRequest,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Save timers into exactly the header-selected scope.

    Two shapes share this one write path: a whole canonical table
    (``timers``, atomic) and a single action (``action`` + entry).  ``inherit``
    without ``action`` removes the chat's whole table; ``inherit`` with an
    action removes just that entry.  All payloads go through
    ``validate_timers_config`` before the existing scoped writer.
    """
    from services import shop_votes
    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    if body.mode == "inherit" and chat_id is None:
        raise HTTPException(
            status_code=422,
            detail={"code": "timer_invalid",
                    "message": "У глобальной области нет родителя: "
                               "наследование доступно только для чата."})
    canonical = ""
    if body.action:
        canonical = shop_votes.timer_action_of(body.action)
        if not shop_votes.timer_action_kind(canonical):
            raise HTTPException(
                status_code=422,
                detail={"code": "timer_invalid", "action": body.action,
                        "message": "Неизвестное действие таймера."})
    if body.mode == "set" and body.timers is None and not canonical:
        raise HTTPException(
            status_code=422,
            detail={"code": "timer_invalid",
                    "message": "Не переданы таймеры."})
    global_raw, chat_raw, _updated = await _vote_timer_raw(request, chat_id)
    scope_raw = chat_raw if chat_id is not None else global_raw
    try:
        if body.mode == "inherit" and body.timers is None and not canonical:
            merged: dict[str, Any] = {}
        elif body.timers is not None:
            merged = shop_votes.validate_timers_config(body.timers)
        else:
            kind = shop_votes.timer_action_kind(canonical)
            merged = dict(shop_votes.validate_timers_config(scope_raw))
            one_off = dict(merged.get("one_off") or {})
            if body.mode == "inherit":
                merged.pop(canonical, None)
                one_off.pop(canonical, None)
            elif kind == "long":
                if body.ranges is None or body.indefinite is None:
                    raise shop_votes.TimerConfigError(
                        "each range must be [max_effect_seconds, vote_seconds]")
                merged[canonical] = shop_votes.validate_timers_config({
                    canonical: {"ranges": body.ranges,
                                "indefinite": body.indefinite},
                })[canonical]
            else:
                if body.vote_seconds is None:
                    raise shop_votes.TimerConfigError(
                        "vote timer must be a positive int")
                one_off[canonical] = shop_votes.validate_timers_config({
                    "one_off": {canonical: int(body.vote_seconds)},
                })["one_off"][canonical]
            if one_off:
                merged["one_off"] = one_off
            else:
                merged.pop("one_off", None)
            merged = shop_votes.validate_timers_config(merged)
    except shop_votes.TimerConfigError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "timer_invalid", "action": canonical,
                    "message": _timer_error_text(exc)}) from exc
    await _require_shop_edit(request, user, chat_id, [_VOTE_TIMERS_KEY],
                             auth=auth)
    try:
        if merged:
            await _write_scope_items(
                request, user, chat_id,
                [(_VOTE_TIMERS_KEY, merged, CATEGORY_LIMITS)],
                expected_updated_at=body.expected_updated_at)
        else:
            await _write_scope_items(
                request, user, chat_id, [],
                removed=frozenset({_VOTE_TIMERS_KEY}),
                expected_updated_at=body.expected_updated_at)
    except HTTPException:
        raise
    except Exception as exc:      # noqa: BLE001 — honest save failure
        raise HTTPException(
            status_code=503,
            detail="Не удалось сохранить таймеры.") from exc
    global_raw, chat_raw, updated_at = await _vote_timer_raw(request, chat_id)
    payload = _vote_timers_payload(
        global_raw=global_raw, chat_raw=chat_raw, chat_id=chat_id,
        can_edit=True, updated_at=updated_at)
    payload["saved_action"] = canonical
    payload["note"] = "Таймеры сохранены."
    return payload


@shop_router.post("/admin/vote-timers/preview")
async def shop_admin_preview_vote_timer(
    body: VoteTimerPreviewRequest,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Preview through the exact resolver used by real checkout."""
    from services import shop_votes
    chat_id = _chat_id_or_none(x_chat_id)
    await _shop_access(request, user, chat_id)
    canonical = shop_votes.timer_action_of(body.action)
    kind = shop_votes.timer_action_kind(canonical)
    if not kind:
        raise HTTPException(
            status_code=422,
            detail={"code": "timer_invalid", "action": body.action,
                    "message": "Неизвестное действие таймера."})
    global_raw, chat_raw, _updated = await _vote_timer_raw(request, chat_id)
    scope_raw = chat_raw if chat_id is not None else global_raw
    used_draft = (body.ranges is not None
                  or body.vote_seconds is not None
                  or body.indefinite_seconds is not None)
    try:
        timers = dict(shop_votes.validate_timers_config(scope_raw))
        if used_draft:
            one_off = dict(timers.get("one_off") or {})
            if kind == "long":
                if body.ranges is not None:
                    timers[canonical] = shop_votes.validate_timers_config({
                        canonical: {
                            "ranges": body.ranges,
                            "indefinite": body.indefinite_seconds,
                        },
                    })[canonical]
            elif body.vote_seconds is not None:
                one_off[canonical] = shop_votes.validate_timers_config({
                    "one_off": {canonical: int(body.vote_seconds)},
                })["one_off"][canonical]
                timers["one_off"] = one_off
        detail = shop_votes.resolve_vote_timer_detail(
            shop_votes.VotePolicy(timers=timers), canonical,
            effect_seconds=body.effect_seconds,
            indefinite=bool(body.indefinite))
    except shop_votes.TimerConfigError as exc:
        raise HTTPException(
            status_code=422,
            detail={"code": "timer_invalid", "action": canonical,
                    "message": _timer_error_text(exc)}) from exc
    bound = detail.get("max_effect_seconds")
    return {
        "ok": True,
        "action": canonical,
        "kind": detail.get("kind"),
        "label": _VOTE_ACTION_LABELS.get(canonical, canonical),
        "vote_seconds": int(detail["vote_seconds"]),
        "vote_label": _human_term(detail["vote_seconds"]),
        "effect_seconds": body.effect_seconds,
        "effect_label": _human_term(body.effect_seconds,
                                    bool(body.indefinite)),
        "indefinite": bool(body.indefinite),
        "matched_range": {
            "index": detail.get("range_index"),
            "max_effect_seconds": bound,
            "max_effect_label": _human_term(bound),
            "indefinite": bool(detail.get("indefinite_rule")),
        },
        "source": ("chat" if chat_raw is not None else "global"),
        "inherited": bool(chat_id is not None and chat_raw is None),
        "used_draft": used_draft,
    }


@shop_router.get("/admin/votes")
async def shop_admin_votes(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Actual active polls for the selected admin scope."""
    chat_id = _chat_id_or_none(x_chat_id)
    await _shop_access(request, user, chat_id)
    try:
        from handlers.shop_votes import get_shop_lifecycle
        lifecycle = get_shop_lifecycle()
        store = getattr(lifecycle, "store", None) if lifecycle is not None else None
    except Exception:      # noqa: BLE001
        store = None
    if store is None:
        return {"ok": False, "available": False, "scope": (
            "chat" if chat_id is not None else "global"),
            "chat_id": chat_id, "items": [],
            "note": "Активные голосования недоступны: модуль не подключён."}
    try:
        rows = store.open_all(chat_id=chat_id)
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-web] active votes read failed | %s",
                       exc.__class__.__name__)
        return {"ok": False, "available": False, "items": [],
                "note": "Не удалось прочитать активные голосования."}
    service = get_shop_service()
    names = await _identity_labels([vote.buyer_user_id for vote in rows])
    titles = await _chat_titles([vote.chat_id for vote in rows])
    items = []
    for vote in rows:
        yes, no = _vote_ballot_counts(store, vote.vote_id)
        items.append(_vote_admin_view(
            vote, service=service, names=names, chat_titles=titles,
            votes_for=yes, votes_against=no))
    return {
        "ok": True,
        "available": True,
        "scope": "chat" if chat_id is not None else "global",
        "chat_id": chat_id,
        "items": items,
        "note": ("Счётчики отражают поданные голоса; итог определяется "
                 "сервером после завершения таймера."),
    }


@shop_router.get("/admin/votes/history")
async def shop_admin_votes_history(
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
    chat_id: int | None = Query(default=None),
    member: int | None = Query(default=None),
    action: str | None = Query(default=None),
    state: str | None = Query(default=None),
    period: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=25, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
) -> dict[str, Any]:
    """Paginated decision history with existing-server filters."""
    scope_chat = _chat_id_or_none(x_chat_id)
    await _shop_access(request, user, scope_chat)
    if scope_chat is None and chat_id is not None:
        await _shop_access(request, user, int(chat_id))
        scope_chat = int(chat_id)
    try:
        from handlers.shop_votes import get_shop_lifecycle
        lifecycle = get_shop_lifecycle()
        store = getattr(lifecycle, "store", None) if lifecycle is not None else None
    except Exception:      # noqa: BLE001
        store = None
    if store is None:
        return {"ok": False, "available": False, "items": [], "total": 0,
                "limit": limit, "offset": offset, "has_more": False,
                "note": "История решений недоступна: модуль не подключён."}
    since = None
    days = {"7d": 7, "30d": 30, "90d": 90}.get(str(period or ""))
    if days:
        since = int(time.time()) - days * 86400
    try:
        rows, total = store.admin_history_page(
            chat_id=scope_chat, user_id=member, action=action, state=state,
            since=since, query=str(q or ""), limit=limit, offset=offset)
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-web] vote history read failed | %s",
                       exc.__class__.__name__)
        return {"ok": False, "available": False, "items": [], "total": 0,
                "limit": limit, "offset": offset, "has_more": False,
                "note": "Не удалось прочитать историю решений."}
    service = get_shop_service()
    names = await _identity_labels([vote.buyer_user_id for vote in rows])
    titles = await _chat_titles([vote.chat_id for vote in rows])
    items = [_vote_admin_view(vote, service=service, names=names,
                              chat_titles=titles) for vote in rows]
    return {
        "ok": True,
        "available": True,
        "scope": "chat" if scope_chat is not None else "global",
        "chat_id": scope_chat,
        "items": items,
        "total": int(total),
        "limit": int(limit),
        "offset": int(offset),
        "has_more": int(offset) + len(items) < int(total),
        "note": "",
    }


class GlobalPaymentModeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: str = Field(pattern="^(services|free)$")


@shop_router.post("/admin/settings/payment-mode")
async def shop_admin_update_payment_mode(
    body: GlobalPaymentModeRequest,
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
) -> dict[str, Any]:
    """Save the owner-level global shop payment mode (bot-wide)."""
    auth = await _shop_access(request, user, None)
    await _require_shop_edit(
        request, user, None, [GLOBAL_PAYMENT_MODE_KEY], auth=auth)
    await _write_scope_items(
        request, user, None,
        [(GLOBAL_PAYMENT_MODE_KEY, body.mode, CATEGORY_LIMITS)])
    payload = _payment_mode_payload(body.mode, can_edit=True)
    payload["note"] = (
        "Весь магазин переведён в бесплатный режим: включённые услуги "
        "бесплатны, сохранённые тарифы не изменены."
        if body.mode == GLOBAL_PAYMENT_MODE_FREE
        else "Действуют настройки оплаты отдельных услуг.")
    return {"ok": True, **payload}


class AuctionUpdateRequest(BaseModel):
    enabled: bool | None = None
    factor_millis: int | None = Field(default=None, ge=1001, le=1000_000)
    products: list[str] | None = None
    moderation_actions: list[str] | None = None


@shop_router.post("/admin/settings/auction")
async def shop_admin_update_auction(
    body: AuctionUpdateRequest,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Save the declared auction keys (one server-side price formula).

    No client-side price is accepted or stored: the coefficient and the
    product applicability are the only owner inputs.  No cap is introduced.
    """
    from services import shop_auction
    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    items: list[tuple[str, Any, str]] = []
    if "enabled" in body.model_fields_set and body.enabled is not None:
        items.append((shop_auction.AUCTION_ENABLED_KEY, bool(body.enabled),
                      CATEGORY_LIMITS))
    if ("factor_millis" in body.model_fields_set
            and body.factor_millis is not None):
        if int(body.factor_millis) < shop_auction.MIN_FACTOR_MILLIS:
            raise HTTPException(status_code=422,
                                detail="Коэффициент должен быть больше 1.0.")
        items.append((shop_auction.AUCTION_FACTOR_KEY,
                      int(body.factor_millis), CATEGORY_LIMITS))
    if "products" in body.model_fields_set:
        raw = body.products or []
        unknown = [value for value in raw
                   if value not in shop_auction.KNOWN_AUCTION_PRODUCTS]
        if unknown:
            raise HTTPException(status_code=422,
                                detail="Неизвестный товар аукциона.")
        products = [value for value in raw if value] or list(
            shop_auction.DEFAULT_AUCTION_PRODUCTS)
        items.append((shop_auction.AUCTION_PRODUCTS_KEY, products,
                      CATEGORY_LIMITS))
    if "moderation_actions" in body.model_fields_set:
        items.append((shop_auction.AUCTION_MODERATION_ACTIONS_KEY,
                      list(body.moderation_actions or []), CATEGORY_LIMITS))
    if not items:
        raise HTTPException(status_code=422, detail="Нет изменений.")
    await _require_shop_edit(
        request, user, chat_id, [key for key, _value, _cat in items],
        auth=auth)
    await _write_scope_items(request, user, chat_id, items)
    service = get_shop_service()
    catalog = await _catalog_for(service, chat_id)
    return {"ok": True, "auction": shop_auction.auction_settings(
        catalog).as_payload(), "note": "Настройки аукциона сохранены."}


@shop_router.post("/admin/directives/{directive_id}/cancel")
async def shop_admin_cancel_directive(
    directive_id: str,
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
) -> dict[str, Any]:
    """Cancel one long-running directive (task/temporary personality).

    The durable row is not the whole effect: a temporary personality keeps
    applying its purchased Core through the ``shop.personality`` overlay until
    that overlay is removed.  A bare directive transition would therefore
    report a cancellation while the paid Core stays live (F1).  The owning
    effect cancels that session (clearing the overlay first); only a generic
    task/restoration directive is stopped by the directive engine alone.
    """
    try:
        db = grants.get_control_db()
    except grants.ControlDatabaseUnavailable:
        raise HTTPException(status_code=503,
                            detail="Хранилище поручений не подключено.")
    from services import managed_directives
    try:
        directive = await managed_directives.get_directive(db, directive_id)
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-web] directive read failed | %s",
                       exc.__class__.__name__)
        raise HTTPException(status_code=503,
                            detail="Не удалось отменить поручение.")
    if directive is None:
        raise HTTPException(status_code=404,
                            detail="Поручение не найдено или уже завершено.")
    targets = (directive.targets
               if isinstance(getattr(directive, "targets", {}), Mapping)
               else {})
    if str(targets.get("kind") or "") == "shop_personality":
        return await _cancel_personality_directive(
            db, directive, user_id=int(user.id))
    try:
        result = await managed_directives.cancel_directive(
            db, directive.directive_id, actor_user_id=int(user.id),
            actor_source="admin", reason="admin_cancel")
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-web] directive cancel failed | %s",
                       exc.__class__.__name__)
        raise HTTPException(status_code=503,
                            detail="Не удалось отменить поручение.")
    if not result.ok:
        code = str(getattr(result, "reason_code", "") or "")
        status = 404 if code == managed_directives.REASON_DIRECTIVE_NOT_FOUND \
            else 409
        raise HTTPException(status_code=status,
                            detail="Поручение не найдено или уже завершено.")
    if str(targets.get("kind") or "") == "moderation_admin_restore":
        # The restoration's dedicated grant is an internal authority, not a
        # user-facing action.  Cancelling the duty must also retire it.
        from services import shop_moderation_intent as moderation
        await moderation.revoke_admin_restore_grant(
            db, targets, reason="admin_cancel", actor_user_id=int(user.id))
    return {"ok": True, "directive_id": directive_id, "state": "cancelled"}


async def _cancel_personality_directive(
    db: Any, directive: Any, *, user_id: int,
) -> dict[str, Any]:
    """Cancel a temporary-personality session through its owning effect.

    Require both confirmed overlay removal and a terminal durable row.
    """
    from services import managed_directives
    from services import shop_personality_effect

    effect = shop_personality_effect.default_effect()
    if effect is None:
        logger.warning("[shop-web] personality effect not wired — cancel "
                       "refused | directive=%s", directive.directive_id)
        raise HTTPException(
            status_code=503,
            detail="Сейчас не удалось вернуть обычную личность. "
                   "Повторите отмену позже.")
    try:
        outcome = await effect.cancel_directive(
            directive.directive_id, actor_user_id=int(user_id),
            actor_source="admin", reason="admin_cancel")
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-web] personality cancel failed | %s",
                       exc.__class__.__name__)
        raise HTTPException(
            status_code=503,
            detail="Не удалось вернуть обычную личность. Попробуйте ещё раз.")
    unconfirmed = "Не удалось подтвердить отмену. Повторите попытку."
    if not outcome.ok:
        if outcome.reason == shop_personality_effect.CANCEL_CLEAR_FAILED:
            raise HTTPException(
                status_code=409,
                detail="Не удалось вернуть обычную личность. Временная "
                       "личность продолжает действовать. Повторите попытку.")
        if outcome.reason == shop_personality_effect.CANCEL_TRANSITION_FAILED:
            observed = await effect.overlay_state(
                directive.chat_id, directive.order_id, directive.directive_id)
            if observed in ("base", "other"):
                message = ("Обычная личность восстановлена" if observed == "base"
                           else "В чате действует другая временная личность")
                raise HTTPException(
                    status_code=409, detail=f"{message}, но отмену не удалось "
                                            "подтвердить. Повторите попытку.")
        raise HTTPException(status_code=503, detail=unconfirmed)
    try:
        after = await managed_directives.get_directive(
            db, directive.directive_id)
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-web] directive re-read failed | %s",
                       exc.__class__.__name__)
        after = None
    if after is None or after.state not in managed_directives.TERMINAL_STATES:
        raise HTTPException(status_code=503, detail=unconfirmed)
    return {"ok": True, "directive_id": directive.directive_id,
            "state": after.state, "personality_cleared": True}


@shop_router.post("/admin/votes/{vote_id}/cancel")
async def shop_admin_cancel_vote(
    vote_id: str,
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
) -> dict[str, Any]:
    """Cancel one open vote without leaving the durable poll dangling."""
    try:
        from handlers.shop_votes import get_shop_lifecycle
        lifecycle = get_shop_lifecycle()
    except Exception:      # noqa: BLE001
        lifecycle = None
    if lifecycle is None:
        raise HTTPException(
            status_code=503,
            detail="Модуль голосований не подключён в этом процессе.")
    try:
        result = await lifecycle.cancel(
            vote_id, actor_user_id=int(user.id), admin=True,
            reason="admin_cancel")
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-web] vote cancel failed | %s",
                       exc.__class__.__name__)
        raise HTTPException(status_code=503,
                            detail="Не удалось отменить голосование.")
    if not result.ok:
        reason = str(getattr(result, "reason", "") or "")
        status = 404 if reason == "not_found" else 409
        raise HTTPException(status_code=status,
                            detail="Голосование не найдено или уже завершено.")
    return {"ok": True, "vote_id": vote_id, "state": "cancelled",
            "refunded": bool(getattr(result, "refunded", False))}

def _tier_duration_label(seconds: int) -> str:
    """Compact honest range label for a localized field error."""
    value = int(seconds)
    if value and value % 86400 == 0:
        return f"{value // 86400} дн"
    if value and value % 3600 == 0:
        return f"{value // 3600} ч"
    if value and value % 60 == 0:
        return f"{value // 60} мин"
    return f"{value} с"


def _tier_error(message: str, *, field: str, tier_id: str = "",
                tier_name: str = "") -> HTTPException:
    """Field-localized 422 for the editor (never a generic "check settings")."""
    return HTTPException(
        status_code=422,
        detail={
            "code": "tier_invalid",
            "field": field,
            "tier_id": str(tier_id or ""),
            "tier_name": str(tier_name or ""),
            "message": message,
        })


def _tier_row_issue(spec: Any, row: Any, *, action_key: str | None
                    ) -> tuple[str, str, str] | None:
    """Return ``(tier_id, field, message)`` for the first invalid row field.

    This mirrors the canonical parser's authoritative checks only to name the
    exact tariff/field in the UI; ``canonicalize_tiers`` still owns the stored
    shape and runs after it.
    """
    if not isinstance(row, dict):
        return ("", "tiers", "Тариф должен быть строкой таблицы.")
    tier_id = str(row.get("id") or row.get("tier_id") or "").strip()
    raw_name = row.get("name")
    if raw_name is None:
        raw_name = row.get("label")
    name = str(raw_name or "").strip()
    if len(name) > 64:
        return (tier_id, "name", "Название тарифа длиннее 64 символов.")

    # Price: an explicitly present empty/NULL/0 value is free; a missing key
    # in a partial request is not silently converted to 0. Invalid values use
    # the one canonical Stars price contract.
    if "price_xtr" not in row:
        return (tier_id, "price", "Укажите цену тарифа (0 или пусто — бесплатно).")
    try:
        parsed_price = parse_price_xtr(row.get("price_xtr"))
    except PriceInputError as exc:
        return (tier_id, "price", str(exc))
    price = 0 if parsed_price is None else int(parsed_price)

    # Duration: explicit boolean indefinite is valid only for a capability
    # that can persist an unbounded term. Truthy strings such as "false"/"0"
    # are invalid, never an accidental unbounded term.
    supports_indefinite = action_supports_indefinite(spec, action_key)
    raw_indefinite = row.get("indefinite")
    explicit_finite = "indefinite" in row and raw_indefinite is False
    if raw_indefinite is None or raw_indefinite is False:
        indefinite = False
    elif raw_indefinite is True:
        indefinite = True
    elif isinstance(raw_indefinite, int) \
            and not isinstance(raw_indefinite, bool) \
            and raw_indefinite in (0, 1):
        indefinite = bool(raw_indefinite)
    else:
        return (tier_id, "duration", "Бессрочность указана неверно.")
    if explicit_finite and (
            raw_duration_is_empty := (
                "duration_seconds" not in row
                or row.get("duration_seconds") is None
                or (isinstance(row.get("duration_seconds"), str)
                    and not row.get("duration_seconds").strip()))):
        return (tier_id, "duration", "Укажите срок больше нуля.")
    raw_duration = row.get("duration_seconds")
    explicit_empty_duration = (
        "duration_seconds" in row
        and (raw_duration is None
             or (isinstance(raw_duration, str)
                 and not raw_duration.strip())))
    if indefinite:
        if not supports_indefinite:
            return (tier_id, "duration",
                    "Этот товар/действие не поддерживает бессрочный срок.")
        return None
    if explicit_empty_duration:
        if not supports_indefinite:
            return (tier_id, "duration",
                    "Для этого товара срок обязателен.")
        return None
    if raw_duration is None or (
            isinstance(raw_duration, str) and not raw_duration.strip()):
        return (tier_id, "duration",
                "Укажите срок или оставьте поле пустым для бессрочности.")
    if isinstance(raw_duration, bool):
        return (tier_id, "duration", "Срок тарифа — положительное число.")
    if isinstance(raw_duration, int):
        duration = raw_duration
    elif isinstance(raw_duration, float) and raw_duration.is_integer():
        # JSON serializes very large JS numbers with an exponent, so a real
        # integer can arrive as an integral float. It is still a number; the
        # technical representability check below decides.
        duration = int(raw_duration)
    elif isinstance(raw_duration, str) and raw_duration.strip().lstrip(
            "+").isdigit():
        duration = int(raw_duration.strip())
    else:
        return (tier_id, "duration", "Срок тарифа — положительное число.")
    if duration <= 0:
        return (tier_id, "duration", "Срок тарифа должен быть больше нуля.")
    minimum = int(getattr(spec, "min_duration_seconds", 0) or 0)
    maximum = (getattr(spec, "max_term_seconds", None)
               if getattr(spec, "max_term_seconds", None) is not None
               else getattr(spec, "max_duration_seconds", None))
    if minimum and duration < minimum:
        return (tier_id, "duration",
                f"Минимальный срок для этого товара — "
                f"{_tier_duration_label(minimum)}.")
    if maximum is not None and duration > int(maximum):
        return (tier_id, "duration",
                f"Максимальный срок для этого товара — "
                f"{_tier_duration_label(int(maximum))}.")
    if not duration_is_representable(duration):
        return (tier_id, "duration",
                "Такой срок нельзя сохранить и отобразить.")
    return None


def _validate_tiers(spec: Any, tiers: list[dict[str, Any]], *,
                    action_key: str | None = None) -> list[dict[str, Any]]:
    """Validate/reorder tiers through the one canonical parser.

    Preserves the client-provided stable ``tier_id`` (rename/reorder/price
    edits keep it), accepts an explicitly empty price as free, an indefinite
    tier (duration null) only where the capability can execute it, and
    repeated durations (uniqueness is the tier id). Returns canonical dicts
    ready to be stored, never a client price.
    """
    if not isinstance(tiers, list) or not tiers:
        raise _tier_error("Добавьте хотя бы один тариф.", field="tiers")
    for row in tiers:
        issue = _tier_row_issue(spec, row, action_key=action_key)
        if issue is not None:
            tier_id, field, message = issue
            name = ""
            if isinstance(row, dict):
                name = str(row.get("name") or row.get("label") or "").strip()
            raise _tier_error(message, field=field, tier_id=tier_id,
                              tier_name=name)
    product_key = getattr(getattr(spec, "key", None), "value", str(
        getattr(spec, "key", "")))
    state, canonical = canonicalize_tiers(
        tiers, product_key=product_key, action_key=action_key)
    if state is not PriceState.CONFIGURED or not canonical:
        raise _tier_error(
            "Не удалось прочитать тарифы: проверьте названия, сроки, цены "
            "и идентификаторы.", field="tiers")
    # Final safety pass on the canonical values (the row pre-check already
    # produced user-facing errors; this keeps the stored shape honest).
    minimum = int(getattr(spec, "min_duration_seconds", 0) or 0)
    maximum = (getattr(spec, "max_term_seconds", None)
               if getattr(spec, "max_term_seconds", None) is not None
               else getattr(spec, "max_duration_seconds", None))
    for tier in canonical:
        if tier.indefinite:
            if not action_supports_indefinite(spec, action_key):
                raise _tier_error(
                    "Этот товар/действие не поддерживает бессрочный срок.",
                    field="duration", tier_id=tier.tier_id,
                    tier_name=tier.display_name)
            continue
        duration = tier.duration_seconds
        if duration is None or duration <= 0 or duration < minimum \
                or (maximum is not None and duration > maximum):
            raise _tier_error(
                "Срок тарифа не соответствует допустимому диапазону товара.",
                field="duration", tier_id=tier.tier_id,
                tier_name=tier.display_name)
        if not duration_is_representable(duration):
            raise _tier_error(
                "Такой срок нельзя сохранить и отобразить.",
                field="duration", tier_id=tier.tier_id,
                tier_name=tier.display_name)
        if len(tier.display_name) > 64:
            raise _tier_error("Название тарифа длиннее 64 символов.",
                              field="name", tier_id=tier.tier_id,
                              tier_name=tier.display_name)
    return [tier.as_payload() for tier in canonical]


@shop_router.post("/admin/catalog/{product_key}")
async def shop_admin_catalog_update(
    product_key: str,
    body: CatalogUpdateRequest,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Save one explicit pricing unit in the exact server-checked scope.

    Client never computes a price. The write is one chat_params/bot_settings
    unit; leftover `NULL`/empty tiers never select a mode.
    """
    service = get_shop_service()
    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    catalog = await _catalog_for(service, chat_id)
    try:
        spec = catalog.get_spec(product_key)
    except (ShopCatalogError, ValueError):
        raise HTTPException(status_code=404, detail="Товар не найден.")
    try:
        items, removed = _pricing_write_plan(
            spec, body, chat_id=chat_id, catalog=catalog)
    except HTTPException as exc:
        if (body.personality_vote and spec.key is ProductKey.PERSONALITY
                and exc.status_code == 422
                and exc.detail == "Нет изменений."):
            items, removed = [], []
        else:
            raise
    if body.personality_vote and spec.key is ProductKey.PERSONALITY:
        try:
            companion_body = CatalogUpdateRequest.model_validate(
                body.personality_vote)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=exc.errors()) from exc
        vote_spec = catalog.get_spec(ProductKey.PERSONALITY_VOTE)
        v_items, v_removed = _pricing_write_plan(
            vote_spec, companion_body, chat_id=chat_id, catalog=catalog)
        items.extend(v_items)
        removed.extend(v_removed)
    await _require_shop_edit(
        request, user, chat_id,
        [key for key, _value, _cat in items] + list(removed), auth=auth)
    if (body.expected_config_revision
            and body.expected_config_revision
            != catalog.effective(spec.key).revision):
        raise HTTPException(status_code=409,
                            detail={"code": "config_revision_conflict"})
    await _write_scope_items(request, user, chat_id, items,
                             removed=frozenset(removed),
                             expected_updated_at=body.expected_updated_at)
    scoped = await _catalog_for(service, chat_id)
    priority_changed = bool(
        "authority_priority" in body.model_fields_set
        and body.authority_priority is not None
        or body.authority_priority_reset)
    if spec.key is ProductKey.MODERATION and priority_changed:
        raw_effective = scoped.setting(
            MODERATION_AUTHORITY_PRIORITY_KEY, True)
        if isinstance(raw_effective, str):
            priority_effective = (
                raw_effective.strip().lower() in ("1", "true", "yes", "on")
                if raw_effective.strip() else True)
        elif raw_effective is None:
            priority_effective = True
        else:
            priority_effective = bool(raw_effective)
        await _reconcile_moderation_priority(
            chat_id, enabled=priority_effective)
    effective = scoped.effective(spec.key)
    payload = _product_payload(
        effective, chat_id,
        updated_at=getattr(scoped.scope, "updated_at", None))
    payload.update(_raw_price_view(
        request, spec, chat_id=chat_id, catalog=scoped,
        effective=effective))
    if spec.key is ProductKey.IMAGE_GENERATION:
        payload["image_billing"] = _image_billing_view(scoped)
    payload = _enrich_product(
        payload, executor_available=_executor_available(
            service, spec.key.value))
    return {"ok": True,
            "scope": {"kind": "chat" if chat_id is not None else "global",
                      "chat_id": chat_id},
            "product": payload, "note": "Настройки сохранены."}


def _inherit_row_state(tiers: Any) -> tuple[bool, bool]:
    """Classify an incoming tier list that carries effective-view ``inherit``.

    Returns ``(all_inherit, mixed)``. The accepted r9 editor echoes the
    effective list; an unchanged inherited list arrives as rows with
    ``inherit=true`` and ``price_xtr=null``. Per-row inheritance is not a
    writable state (a local list replaces the whole list), so an all-inherit
    list means "keep inheriting" and a mixed list is ambiguous. Any other
    shape is a normal concrete save.
    """
    if not isinstance(tiers, list) or not tiers:
        return False, False
    flags: list[bool] = []
    for row in tiers:
        if not isinstance(row, Mapping):
            return False, False
        flags.append(bool(row.get("inherit")))
    if not any(flags):
        return False, False
    return all(flags), not all(flags)


FIXED_ONLY_ACTIONS: tuple[str, ...] = tuple(
    action for action, policy in MODERATION_ACTION_POLICIES.items()
    if policy == "fixed_only"
)


def _payment_mode_write_items(
        spec: Any, raw: Any, *, chat_id: int | None
) -> tuple[list[tuple[str, Any, str]], list[str]]:
    """Validate one payment-mode-layer write without touching saved prices."""
    key = product_payment_mode_key(spec.key)
    token = str(raw if raw is not None else "").strip().lower()
    if token not in (PAYMENT_MODE_INHERIT, PAYMENT_MODE_FREE,
                     PAYMENT_MODE_PAID):
        raise HTTPException(
            status_code=422,
            detail={"code": "payment_mode_invalid", "field": "payment_mode",
                    "message": "Выберите режим оплаты: "
                               "«По установленным тарифам» или "
                               "«Полностью бесплатно»."})
    if chat_id is None:
        if token == PAYMENT_MODE_INHERIT:
            raise HTTPException(
                status_code=422,
                detail={"code": "payment_mode_invalid",
                        "field": "payment_mode",
                        "message": "У общих настроек нет родительской "
                                   "области: выберите платный или "
                                   "бесплатный режим."})
        return [(key, token, CATEGORY_LIMITS)], []
    if token == PAYMENT_MODE_INHERIT:
        # Store the explicit inherit marker: older chat pricing keys
        # (pricing_mode=free / legacy 0 price) stay preserved but no longer
        # override the global service payment mode after an explicit inherit.
        return [(key, token, CATEGORY_LIMITS)], []
    return [(key, token, CATEGORY_LIMITS)], []


def _action_price_keys(action_key: str) -> tuple[str, str, str]:
    return (
        f"shop.moderation.actions.{action_key}.pricing_mode",
        f"shop.moderation.actions.{action_key}.price_xtr",
        f"shop.moderation.actions.{action_key}.tiers",
    )


def _action_price_write_items(action_key: str,
                              entry: Any) -> tuple[list[tuple[str, Any, str]],
                                                   list[str]]:
    """Validate one per-action commercial setting for a fixed-only action."""
    keys = _action_price_keys(action_key)
    if not isinstance(entry, Mapping):
        raise HTTPException(
            status_code=422,
            detail={"code": "action_price_invalid", "field": "action_price",
                    "action": action_key,
                    "message": "Настройка действия должна быть объектом."})
    mode = str(entry.get("mode") or "").strip().lower()
    if mode == "inherit":
        # A stored ``inherit`` mode is the one representation that works for
        # both chat overrides and global settings (which have no parent row to
        # delete). It falls through to the compatible product-level value.
        return ([(keys[0], "inherit", CATEGORY_LIMITS),
                 (keys[1], None, CATEGORY_LIMITS),
                 (keys[2], None, CATEGORY_LIMITS)], [])
    if mode == "free":
        return ([(keys[0], "free", CATEGORY_LIMITS),
                 (keys[1], 0, CATEGORY_LIMITS),
                 (keys[2], None, CATEGORY_LIMITS)], [])
    if mode == "fixed":
        try:
            parsed_action_price = parse_price_xtr(entry.get("price_xtr"))
        except PriceInputError as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "action_price_invalid",
                        "field": "action_price", "action": action_key,
                        "parameter": keys[1],
                        "message": str(exc)}) from exc
        price = 0 if parsed_action_price is None else int(parsed_action_price)
        if price == 0:
            return ([(keys[0], "free", CATEGORY_LIMITS),
                     (keys[1], 0, CATEGORY_LIMITS),
                     (keys[2], None, CATEGORY_LIMITS)], [])
        return ([(keys[0], "fixed", CATEGORY_LIMITS),
                 (keys[1], int(price), CATEGORY_LIMITS),
                 (keys[2], None, CATEGORY_LIMITS)], [])
    raise HTTPException(
        status_code=422,
        detail={"code": "action_price_invalid", "field": "action_price",
                "action": action_key,
                "message": "Выберите режим действия: inherit, free или fixed."})


def _validate_effective_action_prices(catalog: Any, items: list, removed: list,
                                      actions: tuple[str, ...]) -> None:
    """Reject a save whose effective config leaves an action unexecutable.

    Runs the real resolver over the pending write unit, so inherited and
    chat/global interactions are validated exactly as production will read
    them. Names each affected action/parameter instead of a generic refusal.
    """
    if catalog is None or not actions:
        return
    preview = catalog.preview_with(items, frozenset(removed))
    missing: list[str] = []
    for action in actions:
        effective = preview.effective(
            ProductKey.MODERATION, action_key=action)
        if not effective.enabled:
            continue
        if (effective.price_state is not PriceState.CONFIGURED
                or effective.price_xtr is None):
            missing.append(action)
    if not missing:
        return
    details = [
        {
            "key": action,
            "title": MODERATION_ACTION_TITLES.get(action, action),
            "parameter": _action_price_keys(action)[1],
        }
        for action in missing
    ]
    titles = ", ".join(item["title"] for item in details)
    raise HTTPException(
        status_code=422,
        detail={
            "code": "action_price_invalid",
            "field": "action_price",
            "actions": details,
            "message": (
                "Не настроена цена разовых действий: " + titles
                + ". Задайте фиксированную цену, бесплатное исполнение "
                "или наследование совместимой настройки."),
        })


def _moderation_action_write_items(
        action_key: str, entry: Any
) -> tuple[list[tuple[str, Any, str]], list[str]]:
    """Validate one long/one-shot action row in the final contract."""
    if action_key not in (*MODERATION_DURATION_ACTIONS,
                          *MODERATION_ONESHOT_ACTIONS):
        raise HTTPException(
            status_code=422,
            detail={"code": "action_price_invalid", "action": action_key,
                    "message": "Неизвестное действие."})
    if not isinstance(entry, Mapping):
        raise HTTPException(
            status_code=422,
            detail={"code": "action_price_invalid", "action": action_key,
                    "message": "Настройка действия должна быть объектом."})
    items: list[tuple[str, Any, str]] = []
    removed: list[str] = []
    if action_key in MODERATION_ONESHOT_ACTIONS:
        if str(entry.get("mode") or "").strip().lower() == "inherit":
            return [], [
                f"shop.moderation.actions.{action_key}.pricing_mode",
                moderation_price_key(action_key),
                f"shop.moderation.actions.{action_key}.tiers",
                moderation_enabled_key(action_key),
            ]
        if "price_xtr" not in entry and "enabled" not in entry:
            raise HTTPException(
                status_code=422,
                detail={"code": "action_price_invalid",
                        "action": action_key,
                        "message": "Укажите цену или доступность действия."})
        if "price_xtr" not in entry:
            # Availability-only change: do not turn a missing one-shot price
            # into an explicit free 0.
            if "enabled" in entry:
                items.append((moderation_enabled_key(action_key),
                              bool(entry.get("enabled")), CATEGORY_LIMITS))
            return items, removed
        try:
            parsed_one = parse_price_xtr(entry.get("price_xtr"))
        except PriceInputError as exc:
            raise HTTPException(
                status_code=422,
                detail={"code": "action_price_invalid",
                        "action": action_key,
                        "parameter": moderation_price_key(action_key),
                        "message": str(exc)}) from exc
        price = 0 if parsed_one is None else int(parsed_one)
        items.append((moderation_price_key(action_key), int(price),
                      CATEGORY_LIMITS))
        if "enabled" in entry:
            items.append((moderation_enabled_key(action_key),
                          bool(entry.get("enabled")), CATEGORY_LIMITS))
        # One-shot actions keep their saved legacy compatibility fields; they
        # are ignored by the one-shot resolver and must not be deleted on an
        # unrelated/unfree toggle.
        return items, removed

    raw_mode = str(entry.get("mode") or entry.get("pricing_mode") or "")
    raw_mode = raw_mode.strip().lower()
    if raw_mode == "inherit":
        # A chat can return the action to the global rule by removing its own
        # mode/params; global scope has no parent and rejects this below.
        removed.extend([
            moderation_mode_key(action_key),
            moderation_free_upto_key(action_key),
            moderation_price_key(action_key),
            f"shop.moderation.actions.{action_key}.tiers",
            moderation_enabled_key(action_key),
        ])
        return items, removed
    if raw_mode not in ("tiers", "free_upto", "free", "disabled"):
        raise HTTPException(
            status_code=422,
            detail={"code": "action_mode_invalid", "action": action_key,
                    "message": "Выберите режим: По тарифам, Бесплатно до…, "
                               "Бесплатно или Отключено."})
    items.append((moderation_mode_key(action_key), raw_mode,
                  CATEGORY_LIMITS))
    if raw_mode == "free_upto":
        # The free-upto threshold is a price condition of the shared grid and
        # is valid for every real duration action (mute, ban, media
        # restriction, standing delete-new).  It is not a muted/ban-only mode.
        seconds = entry.get("free_upto_seconds")
        if isinstance(seconds, bool) or not isinstance(seconds, int) \
                or seconds <= 0:
            raise HTTPException(
                status_code=422,
                detail={"code": "free_upto_invalid", "action": action_key,
                        "parameter": moderation_free_upto_key(action_key),
                        "message": "Укажите бесплатный срок больше нуля."})
        items.append((moderation_free_upto_key(action_key), int(seconds),
                      CATEGORY_LIMITS))
    else:
        removed.append(moderation_free_upto_key(action_key))
    # Changing a long action's mode must not delete its saved fixed price or
    # per-action settings: they keep serving the paid configuration when the
    # service returns from free mode or another mode is selected later.
    return items, removed


def _moderation_write_plan(
        spec: Any, body: CatalogUpdateRequest, *, chat_id, catalog: Any,
) -> tuple[list[tuple[str, Any, str]], list[str]]:
    """One atomic save of the shared grid + action rules (no second source)."""
    items: list[tuple[str, Any, str]] = []
    removed: list[str] = []
    if body.authority_priority_reset:
        # Process the governance reset before any price-reset branch: a
        # combined action must never delete moderation prices as a side
        # effect of returning only the priority override to the global value.
        if chat_id is None:
            raise HTTPException(
                status_code=422,
                detail="Общая настройка приоритета не может наследовать "
                       "саму себя.")
        if ("authority_priority" in body.model_fields_set
                and body.authority_priority is not None):
            raise HTTPException(
                status_code=422,
                detail="Выберите одно действие: задать значение или вернуть "
                       "общую настройку.")
        conflicting = {
            "mode", "reset", "enabled", "price_xtr", "tiers", "pricing",
            "pricing_mode", "free_upto_seconds", "action_pricing",
            "allow_admin_moderation",
        }
        if any(name in body.model_fields_set
               and getattr(body, name, None) is not None
               for name in conflicting):
            raise HTTPException(
                status_code=422,
                detail="Возврат общей настройки приоритета выполняется "
                       "отдельным действием без изменения цен.")
        return [], [MODERATION_AUTHORITY_PRIORITY_KEY]
    if body.mode == "inherit" or (body.reset and chat_id is not None):
        # Chat scope only: delete this chat's whole moderation price unit so
        # the actions and shared grid resolve from global defaults again.
        if chat_id is None:
            raise HTTPException(
                status_code=422,
                detail="Общие настройки нельзя вернуть к наследованию: "
                       "у них нет родительской области.")
        removed.extend(_moderation_price_reset_keys(spec))
        if "enabled" in body.model_fields_set and body.enabled is not None:
            items.append((spec.enabled_setting_key, bool(body.enabled),
                          CATEGORY_LIMITS))
        return items, removed
    if "enabled" in body.model_fields_set and body.enabled is not None:
        items.append((spec.enabled_setting_key, bool(body.enabled),
                      CATEGORY_LIMITS))
    if body.payment_mode is not None:
        p_items, p_removed = _payment_mode_write_items(
            spec, body.payment_mode, chat_id=chat_id)
        items.extend(p_items)
        removed.extend(p_removed)
    elif body.reset and chat_id is None:
        # Global reset is a free toggle: preserve saved tariffs/action rules.
        p_items, p_removed = _payment_mode_write_items(
            spec, PAYMENT_MODE_FREE, chat_id=None)
        items.extend(p_items)
        removed.extend(p_removed)
    pricing_body = body.pricing if isinstance(body.pricing, dict) else {}
    raw_mode = body.pricing_mode or pricing_body.get("mode")
    raw_mode_text = (str(raw_mode).strip().lower()
                     if raw_mode is not None else None)
    legacy_free_toggle = False
    if raw_mode_text == "free" and body.payment_mode is None \
            and not body.reset:
        # Legacy free toggle from an old client: move it to the free layer
        # without deleting tariffs or action settings.
        p_items, p_removed = _payment_mode_write_items(
            spec, PAYMENT_MODE_FREE, chat_id=chat_id)
        items.extend(p_items)
        removed.extend(p_removed)
        raw_mode_text = None
        pricing_body = {}
        legacy_free_toggle = True
    tiers = (body.tiers if "tiers" in body.model_fields_set
             else pricing_body.get("tiers"))
    grid_written = False
    grid_removed = False
    pricing_touched = bool(
        "tiers" in body.model_fields_set or "tiers" in pricing_body
        or (raw_mode_text is not None))
    if "tiers" in body.model_fields_set or "tiers" in pricing_body:
        if tiers is None:
            removed.append(spec.tiers_setting_key)
        elif isinstance(tiers, list) and not tiers:
            # Absence of the grid is valid in free mode and in paid mode when
            # no enabled duration action actually uses the tariff grid. The
            # effective action rule is validated below after action pricing
            # from the same atomic save is applied.
            removed.append(spec.tiers_setting_key)
            grid_removed = True
        else:
            validated = _validate_tiers(spec, tiers or [])
            if not validated:
                raise HTTPException(
                    status_code=422,
                    detail="Сетка тарифов не может быть пустой.")
            items.append((spec.tiers_setting_key, validated, CATEGORY_LIMITS))
            grid_written = True
    actions = body.action_pricing or {}
    touched_actions: list[str] = []
    for raw_key, entry in actions.items():
        canonical = MODERATION_CAPABILITY_ACTION.get(
            str(raw_key), str(raw_key))
        mode_text = str((entry or {}).get("mode")
                        or (entry or {}).get("pricing_mode") or "").lower() \
            if isinstance(entry, Mapping) else ""
        if chat_id is None and mode_text == "inherit":
            raise HTTPException(
                status_code=422,
                detail={"code": "action_mode_invalid",
                        "action": canonical,
                        "message": "Глобальное правило не может наследовать "
                                   "само себя."})
        extra_items, extra_removed = _moderation_action_write_items(
            canonical, entry)
        items.extend(extra_items)
        removed.extend(extra_removed)
        touched_actions.append(canonical)
    # Legacy product sources are removed on the first canonical pricing save
    # (not on a payment-mode-only toggle that must preserve saved values).
    pricing_shape_written = bool(
        grid_written or pricing_touched
        or "tiers" in body.model_fields_set or "tiers" in pricing_body
        or raw_mode_text is not None
        or (body.pricing_mode is not None and not legacy_free_toggle))
    if pricing_shape_written:
        removed.extend([
            f"shop.products.{spec.key.value}.pricing_mode",
            spec.price_setting_key,
        ])
        payment_key = product_payment_mode_key(spec.key)
        has_pm_item = any(key == payment_key for key, _v, _c in items)
        explicit_pm = False
        if catalog is not None:
            try:
                if chat_id is not None:
                    explicit_pm, _ = catalog._local(payment_key)
                else:
                    _missing = object()
                    explicit_pm = (
                        catalog._global(payment_key, _missing) is not _missing)
            except Exception:
                explicit_pm = False
        if not has_pm_item and not explicit_pm:
            # Canonical pricing saves remove the legacy product pricing_mode
            # marker. Persist the independent payment-mode layer so removing
            # that marker cannot silently reclassify a paid configuration
            # (e.g. all actions free and empty grid) as a default-free service.
            token = (PAYMENT_MODE_FREE if raw_mode_text == "free"
                     else PAYMENT_MODE_PAID)
            items.append((payment_key, token, CATEGORY_LIMITS))
    if getattr(body, "resolve_indefinite_conflict", False):
        removed.append(moderation_indefinite_conflict_key())
    if (grid_written or grid_removed or touched_actions) and catalog is not None:
        preview = catalog.preview_with(items, frozenset(removed))
        preview_actions = [
            preview.effective(ProductKey.MODERATION, action_key=action)
            for action in MODERATION_DURATION_ACTIONS]
        needs_terms = any(
            eff.pricing_mode.value in ("tiers", "free_upto")
            for eff in preview_actions)
        if needs_terms and not any(eff.tiers for eff in preview_actions):
            missing_actions = []
            for action, eff in zip(MODERATION_DURATION_ACTIONS,
                                   preview_actions):
                if (eff.enabled
                        and eff.pricing_mode.value in ("tiers", "free_upto")
                        and not eff.tiers):
                    missing_actions.append(action)
            if not missing_actions:
                missing_actions = [
                    action for action, eff in zip(
                        MODERATION_DURATION_ACTIONS, preview_actions)
                    if eff.pricing_mode.value in ("tiers", "free_upto")]
            raise HTTPException(
                status_code=422,
                detail={
                    "code": "action_price_invalid",
                    "field": "action_price",
                    "actions": [
                        {"key": action,
                         "title": MODERATION_ACTION_TITLES.get(action, action),
                         "parameter": moderation_mode_key(action)}
                        for action in missing_actions],
                    "message": "Нет тарифа для этого действия."})
        for action in touched_actions:
            if action not in MODERATION_ONESHOT_ACTIONS:
                continue
            eff = preview.effective(ProductKey.MODERATION, action_key=action)
            if (eff.price_state is not PriceState.CONFIGURED
                    or eff.price_xtr is None):
                raise HTTPException(
                    status_code=422,
                    detail={"code": "action_price_invalid",
                            "field": "action_price", "action": action,
                            "message": "Цена разового действия не настроена."})
    if ("allow_admin_moderation" in body.model_fields_set
            and body.allow_admin_moderation is not None):
        if chat_id is None:
            raise HTTPException(
                status_code=422,
                detail="Разрешение модерации администраторов задаётся "
                       "отдельно для каждого чата.")
        items.append((MODERATION_ADMIN_ALLOWED_KEY,
                      bool(body.allow_admin_moderation), CATEGORY_LIMITS))
    if ("authority_priority" in body.model_fields_set
            and body.authority_priority is not None):
        items.append((MODERATION_AUTHORITY_PRIORITY_KEY,
                      bool(body.authority_priority), CATEGORY_LIMITS))
    if not items and not removed:
        raise HTTPException(status_code=422, detail="Нет изменений.")
    return items, removed


def _pricing_write_plan(spec: Any, body: CatalogUpdateRequest, *,
                        chat_id, catalog: Any = None):
    """Собрать ровно один pricing-unit для записи в выбранную область."""
    if spec.key is ProductKey.MODERATION:
        return _moderation_write_plan(
            spec, body, chat_id=chat_id, catalog=catalog)
    items: list[tuple[str, Any, str]] = []
    removed: list[str] = []
    task_scope_touched = (
        body.task_scope is not None or bool(body.task_scope_reset))
    if task_scope_touched and spec.key is not ProductKey.TASK:
        raise HTTPException(
            status_code=422,
            detail={"code": "task_scope_invalid",
                    "message": "Область поручений задаётся только для услуги "
                               "«Дать поручение»."})
    if spec.key is ProductKey.TASK and task_scope_touched:
        from services import task_scope
        key = task_scope.SETTING_KEY
        if body.task_scope_reset:
            if chat_id is None:
                items.append((key, {}, CATEGORY_LIMITS))
            else:
                removed.append(key)
        else:
            try:
                normalized = task_scope.normalize_policy(
                    body.task_scope, strict=True)
            except task_scope.ScopeConfigError as exc:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "task_scope_invalid",
                            "message": str(exc) or "Некорректная область "
                                                   "поручений."}) from exc
            if chat_id is not None and task_scope.policy_is_empty(normalized):
                removed.append(key)
            else:
                items.append((key, normalized, CATEGORY_LIMITS))
    is_image = spec.key is ProductKey.IMAGE_GENERATION
    mode_key = f"shop.products.{spec.key.value}.pricing_mode"
    payment_key = product_payment_mode_key(spec.key)
    price_keys = [spec.price_setting_key]
    if is_image:
        price_keys.insert(0, "billing.image_pack_price_xtr")
    pricing_body = body.pricing if isinstance(body.pricing, dict) else {}
    raw_mode = body.pricing_mode or pricing_body.get("mode")
    raw_mode_text = (str(raw_mode).strip().lower()
                     if raw_mode is not None else None)
    price = (body.price_xtr if "price_xtr" in body.model_fields_set
             else pricing_body.get("price_xtr"))
    tiers = (body.tiers if "tiers" in body.model_fields_set
             else pricing_body.get("tiers"))
    inherit_all, inherit_mixed = _inherit_row_state(tiers)
    if inherit_mixed:
        raise HTTPException(
            status_code=422,
            detail="Нельзя смешивать унаследованные и локальные тарифы: "
                   "локальный список заменяет наследование целиком.")
    if inherit_all and chat_id is None:
        raise HTTPException(
            status_code=422,
            detail="Глобальные тарифы не могут наследоваться: задайте "
                   "конкретные срок и цену или выберите режим free.")
    inherit_request = bool(inherit_all and chat_id is not None)
    explicit_price_fields = (
        "price_xtr" in body.model_fields_set
        or "tiers" in body.model_fields_set
        or "price_xtr" in pricing_body or "tiers" in pricing_body)
    pricing_touched = bool(
        body.reset or explicit_price_fields
        or (raw_mode is not None and raw_mode_text != "free"))

    def add_enabled() -> None:
        if "enabled" in body.model_fields_set and body.enabled is not None:
            items.append((spec.enabled_setting_key, bool(body.enabled),
                          CATEGORY_LIMITS))

    # New payment-mode layer write (independent from saved tariffs).
    if body.payment_mode is not None:
        p_items, p_removed = _payment_mode_write_items(
            spec, body.payment_mode, chat_id=chat_id)
        items.extend(p_items)
        removed.extend(p_removed)
    elif raw_mode_text == "free" and not explicit_price_fields \
            and not body.reset:
        # Old client free toggle -> free layer, never delete saved config.
        p_items, p_removed = _payment_mode_write_items(
            spec, PAYMENT_MODE_FREE, chat_id=chat_id)
        items.extend(p_items)
        removed.extend(p_removed)

    if body.mode == "inherit" or (body.reset and chat_id is not None) \
            or inherit_request:
        if chat_id is None:
            if body.mode == "inherit":
                raise HTTPException(
                    status_code=422,
                    detail="Глобальный режим inherit недопустим: выберите free.")
            if body.payment_mode is None:
                p_items, p_removed = _payment_mode_write_items(
                    spec, PAYMENT_MODE_FREE, chat_id=None)
                items.extend(p_items)
                removed.extend(p_removed)
        else:
            removed.extend([mode_key, spec.tiers_setting_key, *price_keys,
                            payment_key])
        add_enabled()
    elif body.reset and chat_id is None:
        # Global reset is an explicit free toggle; saved tariffs/prices stay.
        if body.payment_mode is None:
            p_items, p_removed = _payment_mode_write_items(
                spec, PAYMENT_MODE_FREE, chat_id=None)
            items.extend(p_items)
            removed.extend(p_removed)
        add_enabled()
    elif pricing_touched:
        if body.reset:
            mode = "free"
        elif raw_mode is not None:
            mode = str(raw_mode)
        elif isinstance(tiers, list):
            mode = "tiers"
        elif price is not None:
            mode = "fixed"
        else:
            raise HTTPException(status_code=422,
                                detail="Выберите режим: free, fixed или tiers.")
        if mode not in ("free", "fixed", "tiers"):
            raise HTTPException(status_code=422,
                                detail="Неизвестный режим цены.")
        if mode == "free":
            # Free is a layer, preserving all saved price/tariff values.
            if body.payment_mode is None:
                p_items, p_removed = _payment_mode_write_items(
                    spec, PAYMENT_MODE_FREE, chat_id=chat_id)
                items.extend(p_items)
                removed.extend(p_removed)
        elif mode == "fixed":
            try:
                parsed_price = parse_price_xtr(price)
            except PriceInputError as exc:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "price_invalid", "field": "price",
                            "message": str(exc)}) from exc
            price = 0 if parsed_price is None else int(parsed_price)
            if int(price) == 0:
                # Existing 0 price semantics: free.  Use the free layer so
                # saved tariffs are not deleted; no zeroed/removed tariffs.
                if body.payment_mode is None:
                    p_items, p_removed = _payment_mode_write_items(
                        spec, PAYMENT_MODE_FREE, chat_id=chat_id)
                    items.extend(p_items)
                    removed.extend(p_removed)
            items.append((mode_key, "fixed", CATEGORY_LIMITS))
            for key in price_keys:
                items.append((key, int(price), CATEGORY_LIMITS))
            # Do not remove saved tiers on a free (0) single-price save.  An
            # explicit tiers field in the request is still honored (legacy
            # client clearing the grid); absent field preserves saved tariffs.
            if int(price) != 0:
                items.append((spec.tiers_setting_key, None, CATEGORY_LIMITS))
            elif ("tiers" in body.model_fields_set
                  or "tiers" in pricing_body) and tiers is None:
                items.append((spec.tiers_setting_key, None, CATEGORY_LIMITS))
        else:
            if not spec.tiers_supported:
                raise HTTPException(status_code=422,
                                    detail="Этот товар не поддерживает тарифы.")
            if isinstance(tiers, list) and not tiers:
                preview = (catalog.preview_with(items, frozenset(removed))
                           if catalog is not None else None)
                free_now = bool(
                    preview is not None
                    and preview._payment_state(spec).effective_mode
                    == PAYMENT_MODE_FREE)
                if not free_now:
                    raise HTTPException(
                        status_code=422,
                        detail="Пустой список тарифов не является режимом; "
                               "выберите free/fixed или добавьте тариф.")
                removed.append(spec.tiers_setting_key)
            else:
                validated = _validate_tiers(spec, tiers or [])
                if not validated:
                    raise HTTPException(
                        status_code=422,
                        detail="Пустой список тарифов не является режимом; "
                               "выберите free/fixed или добавьте тариф.")
                items.append((mode_key, "tiers", CATEGORY_LIMITS))
                items.append((spec.tiers_setting_key, validated,
                              CATEGORY_LIMITS))
                for key in price_keys:
                    if (spec.key is ProductKey.MODERATION
                            and key == spec.price_setting_key):
                        continue
                    items.append((key, None, CATEGORY_LIMITS))
        add_enabled()
    else:
        add_enabled()

    validated_actions: list[str] = []
    if spec.key is ProductKey.MODERATION and body.action_pricing:
        requested: dict[str, Any] = {}
        for raw_key, entry in body.action_pricing.items():
            canonical = MODERATION_CAPABILITY_ACTION.get(
                str(raw_key), str(raw_key))
            if canonical not in FIXED_ONLY_ACTIONS:
                raise HTTPException(
                    status_code=422,
                    detail={"code": "action_price_invalid",
                            "field": "action_price",
                            "action": str(raw_key),
                            "message": "Это действие не является разовым "
                                       "или неизвестно."})
            requested[canonical] = entry
        for action in FIXED_ONLY_ACTIONS:
            if action not in requested:
                continue
            extra_items, extra_removed = _action_price_write_items(
                action, requested[action])
            items.extend(extra_items)
            removed.extend(extra_removed)
            validated_actions.append(action)
    if spec.key is ProductKey.MODERATION:
        product_pricing_written = bool(
            body.reset or raw_mode is not None
            or "price_xtr" in body.model_fields_set
            or "tiers" in body.model_fields_set
            or body.pricing is not None)
        actions_to_validate = (
            FIXED_ONLY_ACTIONS if product_pricing_written
            else tuple(validated_actions))
        _validate_effective_action_prices(
            catalog, items, removed, actions_to_validate)

    if is_image:
        if ("pack_size" in body.model_fields_set
                and body.pack_size is not None):
            items.append(("billing.image_paid_pack_size",
                          int(body.pack_size), CATEGORY_LIMITS))
        if ("free_daily" in body.model_fields_set
                and body.free_daily is not None):
            items.append(("limits.image_free_per_user_per_chat_daily",
                          int(body.free_daily), CATEGORY_LIMITS))
        if ("stars_enabled" in body.model_fields_set
                and body.stars_enabled is not None):
            items.append(("billing.image_stars_enabled",
                          bool(body.stars_enabled), CATEGORY_LIMITS))
        if ("resume_pending" in body.model_fields_set
                and body.resume_pending is not None):
            if chat_id is not None:
                raise HTTPException(
                    status_code=422,
                    detail="Технический resume-флаг остаётся глобальным.")
            items.append(("billing.image_resume_pending_request",
                          bool(body.resume_pending), CATEGORY_LIMITS))
    if not items and not removed:
        raise HTTPException(status_code=422, detail="Нет изменений.")
    return items, removed


@shop_router.post("/admin/moderation/{action_key}")
async def shop_admin_moderation_update(
    action_key: str,
    body: CatalogUpdateRequest,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Save one action row using the single final commercial contract."""
    canonical = MODERATION_CAPABILITY_ACTION.get(
        str(action_key), str(action_key))
    if canonical not in (*MODERATION_DURATION_ACTIONS,
                         *MODERATION_ONESHOT_ACTIONS):
        raise HTTPException(status_code=404, detail="Действие не найдено.")
    service = get_shop_service()
    chat_id = _chat_id_or_none(x_chat_id)
    auth = await _shop_access(request, user, chat_id)
    pricing_body = body.pricing if isinstance(body.pricing, dict) else {}
    entry = dict(pricing_body)
    if "mode" in entry:
        entry["mode"] = entry.get("mode")
    if body.pricing_mode is not None and "mode" not in entry:
        entry["mode"] = body.pricing_mode
    if "price_xtr" in body.model_fields_set:
        entry["price_xtr"] = body.price_xtr
    elif "price_xtr" in pricing_body:
        entry["price_xtr"] = pricing_body.get("price_xtr")
    if "free_upto_seconds" in body.model_fields_set:
        entry["free_upto_seconds"] = body.free_upto_seconds
    if "enabled" in body.model_fields_set:
        entry["enabled"] = body.enabled
    if chat_id is None and str(entry.get("mode") or "").lower() == "inherit":
        raise HTTPException(
            status_code=422,
            detail={"code": "action_mode_invalid", "action": canonical,
                    "message": "Глобальное правило не может наследовать "
                               "само себя."})
    items, removed = _moderation_action_write_items(canonical, entry)
    if getattr(body, "resolve_indefinite_conflict", False):
        removed.append(moderation_indefinite_conflict_key())
    if not items and not removed:
        raise HTTPException(status_code=422, detail="Нет изменений.")
    scoped = await _catalog_for(service, chat_id)
    if canonical in MODERATION_DURATION_ACTIONS:
        preview = scoped.preview_with(items, frozenset(removed))
        preview_action = preview.effective(
            ProductKey.MODERATION, action_key=canonical)
        if (preview_action.pricing_mode.value
                in ("tiers", "free_upto")
                and not preview_action.tiers):
            raise HTTPException(
                status_code=422,
                detail={"code": "tier_invalid", "field": "tiers",
                        "message": "Сначала добавьте общую сетку тарифов."})
    else:
        preview = scoped.preview_with(items, frozenset(removed))
        preview_action = preview.effective(
            ProductKey.MODERATION, action_key=canonical)
        if (preview_action.price_state is not PriceState.CONFIGURED
                or preview_action.price_xtr is None):
            raise HTTPException(
                status_code=422,
                detail={"code": "action_price_invalid",
                        "field": "action_price", "action": canonical,
                        "message": "Цена разового действия не настроена."})
    await _require_shop_edit(
        request, user, chat_id,
        [key for key, _value, _cat in items] + list(removed), auth=auth)
    if (body.expected_config_revision
            and body.expected_config_revision
            != scoped.effective(ProductKey.MODERATION,
                                action_key=canonical).revision):
        raise HTTPException(status_code=409,
                            detail={"code": "config_revision_conflict"})
    await _write_scope_items(request, user, chat_id, items,
                             removed=frozenset(removed),
                             expected_updated_at=body.expected_updated_at)
    scoped = await _catalog_for(service, chat_id)
    effective = scoped.effective(ProductKey.MODERATION,
                                 action_key=canonical)
    return {
        "ok": True,
        "scope": {"kind": "chat" if chat_id is not None else "global",
                  "chat_id": chat_id},
        "action": _action_payload(
            effective, canonical, chat_id,
            updated_at=getattr(scoped.scope, "updated_at", None)),
        "note": "Настройки действия сохранены.",
    }


class ModerationPreviewRequest(BaseModel):
    action_key: str = Field(min_length=1, max_length=64)
    mode: str | None = Field(
        default=None,
        pattern="^(inherit|free|fixed|tiers|free_upto|disabled)$")
    free_upto_seconds: int | None = Field(default=None, ge=1)
    price_xtr: int | None = Field(default=None, ge=0)
    enabled: bool | None = None
    tiers: list[dict[str, Any]] | None = None


@shop_router.post("/admin/moderation/effective-preview")
async def shop_admin_moderation_effective_preview(
    body: ModerationPreviewRequest,
    request: Request,
    user: Annotated[Any, Depends(get_tma_user)],
    x_chat_id: Annotated[str | None, Header()] = None,
) -> dict[str, Any]:
    """Server-computed effective prices for the selected action.

    The UI sends its pending values; the response comes from the same scoped
    catalog/resolver as checkout. No JS commercial engine exists.
    """
    canonical = MODERATION_CAPABILITY_ACTION.get(
        str(body.action_key), str(body.action_key))
    if canonical not in (*MODERATION_DURATION_ACTIONS,
                         *MODERATION_ONESHOT_ACTIONS):
        raise HTTPException(status_code=404, detail="Действие не найдено.")
    service = get_shop_service()
    chat_id = _chat_id_or_none(x_chat_id)
    await _shop_access(request, user, chat_id)
    scoped = await _catalog_for(service, chat_id)
    entry: dict[str, Any] = {}
    if body.mode is not None:
        entry["mode"] = body.mode
    if body.free_upto_seconds is not None:
        entry["free_upto_seconds"] = body.free_upto_seconds
    if body.price_xtr is not None:
        entry["price_xtr"] = body.price_xtr
    if body.enabled is not None:
        entry["enabled"] = body.enabled
    items, removed = _moderation_action_write_items(canonical, entry)
    if body.tiers is not None:
        validated = _validate_tiers(PRODUCT_SPECS[ProductKey.MODERATION],
                                    body.tiers)
        if validated:
            items.append((
                PRODUCT_SPECS[ProductKey.MODERATION].tiers_setting_key,
                validated, CATEGORY_LIMITS))
    preview = scoped.preview_with(items, frozenset(removed))
    effective = preview.effective(ProductKey.MODERATION,
                                  action_key=canonical)
    return {
        "ok": True,
        "scope": {"kind": "chat" if chat_id is not None else "global",
                  "chat_id": chat_id},
        "action": _action_payload(
            effective, canonical, chat_id,
            updated_at=getattr(preview.scope, "updated_at", None)),
        "shared_tiers": _tier_payloads(effective),
        "note": "Расчёт выполнен сервером по действующим правилам.",
    }



async def shop_admin_cancel_action(
    action_id: str,
    request: Request,
    user: Annotated[Any, Depends(requires_global_admin())],
    kind: str | None = None,
) -> dict[str, Any]:
    """Cancel one active grant or managed action by its logical id."""
    try:
        db = grants.get_control_db()
    except grants.ControlDatabaseUnavailable:
        raise HTTPException(
            status_code=503,
            detail="Хранилище активных действий не подключено.")
    if kind in (None, "", "grant"):
        if await grants.revoke_grant(
                db, action_id, reason="admin_cancel",
                actor_user_id=user.id):
            return {"ok": True, "action_id": action_id, "kind": "grant",
                    "state": "cancelled"}
        if kind == "grant":
            raise HTTPException(
                status_code=404,
                detail="Действие не найдено или уже отменено.")
    if kind in (None, "", "managed_action"):
        if await grants.cancel_managed_action(
                db, action_id, reason="admin_cancel",
                actor_user_id=user.id):
            return {"ok": True, "action_id": action_id,
                    "kind": "managed_action", "state": "cancelled"}
        if kind == "managed_action":
            raise HTTPException(
                status_code=404,
                detail="Действие не найдено или уже завершено.")
    raise HTTPException(
        status_code=404,
        detail="Действие не найдено. Для поручений и голосований "
                "используйте соответствующие кнопки.")


@shop_router.post("/admin/avatar/upload")
async def shop_admin_avatar_upload(
    request: Request,
    body: AvatarUploadRequest,
    user: Annotated[Any, Depends(requires_global_admin())],
) -> dict[str, Any]:
    """Store an admin-provided avatar image and return a media reference.

    JSON + base64 keeps the project's existing dependency set (no
    ``python-multipart``). The bytes go through the real ``AvatarAssetStore``
    used by the avatar executor, so the admin test checkout can carry a genuine
    ``asset_id``. Only static JPEG/PNG is accepted; no re-encode.
    """
    import base64
    import binascii
    chat_id = body.chat_id if body.chat_id is not None else None
    try:
        content = base64.b64decode(body.data_base64, validate=False)
    except (binascii.Error, ValueError):
        raise HTTPException(status_code=422, detail="Некорректные данные файла.")
    try:
        from services import shop_avatar
        mime = shop_avatar.validate_avatar_image(
            content, mime=body.mime or "")
    except Exception as exc:      # noqa: BLE001 — validation is the contract
        reason = getattr(exc, "reason", "") or "invalid_image"
        labels = {
            "image_missing": "Файл пустой.",
            "image_too_large": "Изображение слишком большое.",
            "image_format_unsupported": "Нужен JPEG или PNG.",
            "image_store_failed": "Не удалось сохранить изображение.",
        }
        raise HTTPException(
            status_code=422, detail=labels.get(reason, "Недопустимое изображение.")
        ) from exc
    key = f"admin-{int(user.id)}-{uuid.uuid4().hex}"
    db = None
    try:
        from services import image_generation
        db = image_generation.get_entitlement_db()
    except Exception:      # noqa: BLE001 — file is the durable fact
        db = None
    try:
        asset = await shop_avatar.AvatarAssetStore().save(
            db, chat_id=chat_id, content=content, mime=mime,
            kind="source", key=key)
    except Exception as exc:      # noqa: BLE001
        logger.warning("[shop-web] avatar upload failed | %s",
                       exc.__class__.__name__)
        raise HTTPException(
            status_code=503,
            detail="Не удалось сохранить аватар.") from exc
    return {
        "ok": True,
        "asset_id": asset.asset_id,
        "mime": asset.mime,
        "byte_size": asset.byte_size,
        "filename": body.filename,
        "target": {
            "asset_id": asset.asset_id,
            "description": body.filename or "avatar",
            "mime_type": asset.mime,
        },
        "note": ("Изображение сохранено. Его можно использовать при "
                 "запуске смены аватара."),
    }


__all__ = ["shop_router"]
