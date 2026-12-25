"""EPIC-LIVING-PERSONALITY v0.6 §3 — единый серверный каталог магазина.

Срез «storage interface»: здесь только чистые данные и проверки, без DDL,
без Telegram API, без handlers, без изменения промптов/админских настроек.
Интеграция (durable store, обработчики, UI) подключает этот модуль снаружи.

Контракт:
  * один каталог на пять товаров (§3.1): personality, task, moderation,
    personality_vote, avatar;
  * типизированные метаданные: область chat/global, разрешённые директивы,
    реальные границы срока (только платформенные; у товаров без такого
    предела нет выдуманного максимума, а платная сетка задаётся владельцем);
  * effective-настройки и цены читаются из config/hot settings. Цена ``0`` и
    отсутствие цены — самостоятельное валидное значение («Бесплатно»),
    невалидный тариф — ``INVALID_PRICE``, а не неявное изменение стоимости;
    доступность товара управляется отдельной настройкой ``enabled``;
  * состояние «недоступно/неисполнимо» вычисляется ДО любой оплаты;
  * глобальный администратор с действующим продуктовым ACL получает
    бесплатный запуск (``ADMIN_BYPASS``), но не обходит доступность,
    голосование, права и технические предпосылки. Чатовый админ — не bypass.

Ключи горячих настроек (интеграция добавляет их в param_catalog отдельно):
``shop.products.<product>.enabled`` и
``shop.products.<product>.price_xtr``.

Пока ключей нет, цена честно считается отсутствующей; это не превращается
в бесплатный товар. Заводские значения владелец задаёт штатным каталогом
настроек при интеграции.
"""
from __future__ import annotations

import hashlib
import json
import logging
import math
import secrets
import time
from dataclasses import dataclass, field, replace as _dc_replace
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Mapping, Protocol, Sequence

from services import hot_config as hot
from services import shop_claims
from services.shop_config import (
    ConfigSource,
    MIGRATION_APPLIED_STATES,
    MIGRATION_MARKER_KEY,
    MODERATION_ADMIN_ALLOWED_SETTING_KEY,
    MODERATION_AUTHORITY_PRIORITY_SETTING_KEY,
    PricingMode,
    ShopConfigError,
    ShopScope,
    parse_migration_marker,
)

logger = logging.getLogger(__name__)

MODERATION_ACTION_MODE_KEYS: tuple[str, ...] = (
    "shop.moderation.actions.{action}.pricing_mode",
    "shop.moderation.actions.{action}.price_xtr",
    "shop.moderation.actions.{action}.tiers",
    "shop.moderation.actions.{action}.enabled",
)

#: Global shop payment mode — the single owner-level switch.  ``services``
#: keeps each service's configured prices/tariffs; ``free`` makes every
#: enabled service free without touching the saved price configuration.
GLOBAL_PAYMENT_MODE_KEY = "shop.payment_mode"
GLOBAL_PAYMENT_MODE_SERVICES = "services"
GLOBAL_PAYMENT_MODE_FREE = "free"

#: Per-service payment mode layer.  It is kept separate from the saved paid
#: configuration (``pricing_mode``/``price_xtr``/``tiers`` and moderation
#: action rules), so switching free/paid never deletes or rewrites tariffs.
PAYMENT_MODE_INHERIT = "inherit"
PAYMENT_MODE_FREE = "free"
PAYMENT_MODE_PAID = "paid"

XTR_CURRENCY = "XTR"

def product_payment_mode_key(product_key: "ProductKey | str") -> str:
    value = (product_key.value if isinstance(product_key, ProductKey)
             else str(product_key))
    return f"shop.products.{value}.payment_mode"

# Канонический перечень hot-ключей магазина (контракт §3/§16). Дублируется
# в param_catalog для UI/миграции; здесь — единственный runtime-читатель
# через hot.get, поэтому статический аудит видит фактические ключи.
SHOP_SETTING_KEYS: tuple[str, ...] = (
    "shop.products.personality.pricing_mode",
    "shop.products.personality.price_xtr",
    "shop.products.personality.tiers",
    "shop.products.personality.enabled",
    "shop.products.task.pricing_mode",
    "shop.products.task.price_xtr",
    "shop.products.task.tiers",
    "shop.products.task.enabled",
    "shop.products.moderation.pricing_mode",
    "shop.products.moderation.price_xtr",
    "shop.products.moderation.tiers",
    "shop.products.moderation.enabled",
    "shop.products.personality_vote.pricing_mode",
    "shop.products.personality_vote.price_xtr",
    "shop.products.personality_vote.tiers",
    "shop.products.personality_vote.enabled",
    "shop.products.avatar.pricing_mode",
    "shop.products.avatar.price_xtr",
    "shop.products.avatar.tiers",
    "shop.products.avatar.enabled",
    "shop.products.image_generation.pricing_mode",
    "shop.products.image_generation.price_xtr",
    "shop.products.image_generation.tiers",
    "shop.products.image_generation.enabled",
    "shop.payment_mode",
    "shop.products.personality.payment_mode",
    "shop.products.task.payment_mode",
    "shop.products.moderation.payment_mode",
    "shop.products.personality_vote.payment_mode",
    "shop.products.avatar.payment_mode",
    "shop.products.image_generation.payment_mode",
    # SHOP-AUCTION-01: declared, owner-editable auction keys (default ON).
    "shop.auction.enabled",
    "shop.auction.factor_millis",
    "shop.auction.products",
    "shop.auction.moderation_actions",
    # SHOP-INTERFACE-LIFECYCLE-01 rev8: editable UI lifecycle values.
    "shop.panel.tier_wait_seconds",
    "shop.panel.idle_ttl_seconds",
)

_MISSING = object()

#: Paid-configuration issues that mean "no price/tariff configured" rather
#: than "stored value is corrupt".  In explicit free mode absence is valid;
#: corrupt values (negative price, bad JSON/ids, invalid mode) stay INVALID.
_FREE_ALLOWED_ABSENT_ISSUES = frozenset({
    "fixed_price_missing",
    "tiers_empty",
    "action_price_missing",
})

#: Pricing sources that prove the value was explicitly configured for this
#: chat/action. Only these may override a blocked migration state; a global or
#: default/free fallback is not evidence of a safe chat-local decision.
_LOCAL_PRICING_SOURCES = frozenset({
    ConfigSource.CHAT_ACTION,
    ConfigSource.CHAT_PRODUCT,
})

#: Preflight blocks that must stay fail-closed even if the offending chat has
#: an otherwise valid local price. Only ``blocked_unattributed_paid`` is a
#: product-level attribution gap where a chat-local value is safe evidence;
#: test-chat/unexpected-local states are owner-resolution states and must not
#: be sold from any local override.
_HARD_MIGRATION_BLOCKED_STATES = frozenset({
    "blocked_test_chat_local_shop",
    "blocked_unexpected_local_override",
})

#: Telegram ``restrictChatMember`` treats ``until_date`` less than 30 seconds
#: from the send moment as a *permanent* restriction. The catalog minimum is
#: 60 s, leaving a 30 s margin for integer truncation and delivery before the
#: platform threshold is crossed. The upper end is the documented 366-day
#: window; anything longer is also treated as permanent by Telegram.
MODERATION_MIN_DURATION_SECONDS = 60
MODERATION_MAX_DURATION_SECONDS = 366 * 86400

#: Real representability bound, not a product quota: ``expires_at`` is stored
#: as a signed 64-bit SQLite INTEGER and status rendering uses ``datetime``,
#: which cannot represent instants after year 9999. Rejecting a term that
#: cannot be stored or rendered prevents a charged order from crashing in
#: ``action_grants`` after payment.
MAX_REPRESENTABLE_EPOCH_SECONDS = int(
    datetime(9999, 12, 31, 23, 59, 59, tzinfo=timezone.utc).timestamp())

#: Logical ceiling for a renewable multi-sub-interval product (moderation):
#: the applied Telegram restriction stays within the 366-day platform window,
#: while the priced logical term may be longer and is renewed sub-interval by
#: sub-interval. Bounded only by real representability, never a product quota.
MODERATION_MAX_LOGICAL_TERM_SECONDS = MAX_REPRESENTABLE_EPOCH_SECONDS


def duration_is_representable(duration_seconds: Any, *,
                              now: float | None = None) -> bool:
    """True when ``now + duration`` fits storage and datetime rendering.

    The year-9999 epoch is far below ``2**63 - 1``, so this one check covers
    both the SQLite INTEGER and the Python ``datetime`` limits. It is a
    technical guard, not an invented product maximum.
    """
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, int):
        return False
    if duration_seconds < 0:
        return False
    current = int(now if now is not None else time.time())
    return current + duration_seconds <= MAX_REPRESENTABLE_EPOCH_SECONDS


class ShopCatalogError(Exception):
    """Базовая ошибка каталога."""


class _SettingsReadError(ShopConfigError):
    """The hot settings backend could not be read (not the same as absent)."""


class UnscopedShopCatalogError(ShopCatalogError):
    """`ShopCatalog` создан без явного `ShopScope`.

    Production-код обязан получать каталог только из ``ShopConfigResolver``.
    """


class UnknownProduct(ShopCatalogError):
    def __init__(self, product_key: str):
        super().__init__(f"unknown product: {product_key}")
        self.product_key = product_key


class InvalidDuration(ShopCatalogError):
    def __init__(self, product_key: str, duration_seconds: Any, minimum: int,
                 maximum: int | None):
        bound = (f"{minimum}..{maximum}" if maximum is not None
                 else f">= {minimum}")
        super().__init__(
            f"duration {duration_seconds!r} outside {bound} "
            f"for {product_key}")
        self.product_key = product_key
        self.duration_seconds = duration_seconds
        self.minimum = minimum
        self.maximum = maximum


class DirectiveNotAllowed(ShopCatalogError):
    def __init__(self, product_key: str, directive: str):
        super().__init__(f"directive {directive!r} is not allowed for {product_key}")
        self.product_key = product_key
        self.directive = directive


class ScopeMismatch(ShopCatalogError):
    def __init__(self, product_key: str, expected: str, actual: str):
        super().__init__(f"scope mismatch for {product_key}: {expected} != {actual}")
        self.product_key = product_key
        self.expected = expected
        self.actual = actual


class OfferUnavailable(ShopCatalogError):
    """Товар нельзя продавать/исполнять; причины перечислены явно."""

    def __init__(self, product_key: str, reasons: Sequence["UnavailableReason"]):
        self.product_key = product_key
        self.reasons = tuple(reasons)
        super().__init__(
            f"offer {product_key} unavailable: "
            + ", ".join(r.value for r in self.reasons))


class OfferChanged(ShopCatalogError):
    """The live holder/bid/price differs from the offer the user confirmed.

    SHOP-AUCTION-01: a stale bid must be shown again for a new confirmation,
    never silently charged (owner §16/§19).
    """

    def __init__(self, product_key: str, reason: str = "bid_changed"):
        self.product_key = product_key
        self.reason = str(reason)
        super().__init__(f"offer {product_key} changed: {self.reason}")


class ProductKey(str, Enum):
    PERSONALITY = "personality"
    TASK = "task"
    MODERATION = "moderation"
    PERSONALITY_VOTE = "personality_vote"
    AVATAR = "avatar"
    # IMAGE-STARS-CREDITS-20261107: отдельный цифровой товар «генерация
    # изображения». Собственный fulfillment (one paid provider call + one
    # delivered artifact), а не второй платёжный/исполнительный контур.
    IMAGE_GENERATION = "image_generation"


#: LP-REQUEST-KIND-01 (05.12.2026, contract B.1/F9): товары, которые можно
#: начать из обычного диалога категорией `managed_service`. Это единственный
#: источник истины для `service_id` L1-плана; классификатор напоминаний
#: (legacy `shop_natural_purchase`) больше не владеет этим набором.
NATURAL_PRODUCTS = frozenset({
    ProductKey.PERSONALITY,
    ProductKey.TASK,
    ProductKey.MODERATION,
    ProductKey.IMAGE_GENERATION,
    ProductKey.PERSONALITY_VOTE,
    ProductKey.AVATAR,
})
#: Значения для сверки со строкой из плана (без Enum-объектов).
NATURAL_PRODUCT_VALUES = frozenset(item.value for item in NATURAL_PRODUCTS)


class ProductScope(str, Enum):
    CHAT = "chat"
    GLOBAL = "global"


class SlotKind(str, Enum):
    NONE = "none"
    CHAT = "chat"
    GLOBAL = "global"


class Directive(str, Enum):
    """Исполнимые типы директив (см. §6, контракт Action Runtime)."""

    CORE_OVERRIDE = "core_override"
    BEHAVIOR = "behavior"
    TASK_ACTION = "task_action"
    MODERATION_ACTION = "moderation_action"
    VOTE_PUBLISH = "vote_publish"
    AVATAR_REPLACE = "avatar_replace"
    IMAGE_GENERATE = "image_generate"


class PriceState(str, Enum):
    CONFIGURED = "configured"
    MISSING = "missing"
    INVALID = "invalid"


@dataclass(frozen=True)
class PriceTier:
    """Один тарифный вариант: срок -> цена в XTR (0 — бесплатно).

    Канонический контракт владельца (2026-12-05) аддитивно расширяет прежнюю
    тройку ``duration_seconds/price_xtr/label``:

    * ``tier_id`` — стабильный серверный идентификатор, переживает
      переименование, изменение порядка и цены (редактор присылает его назад);
    * ``name`` — пользовательское название (``label`` остаётся совместимым
      алиасом);
    * ``order`` — явный порядок в редакторе/витрине;
    * ``indefinite`` — бессрочный вариант (``duration_seconds`` = None, без
      превращения в дальнюю дату);
    * ``inherit`` — значение унаследовано от нижней области (только для
      effective-view; локальная запись его не смешивает с ценой);
    * ``available``/``enabled`` — отдельные оси доступности тарифа.

    Тарифы читаются из ``shop.products.<key>.tiers`` / action-уровня и не
    являются квотой исполнения: это часть продуктовой цены.
    """

    duration_seconds: int | None
    price_xtr: int | None
    label: str = ""
    tier_id: str = ""
    name: str = ""
    description: str = ""
    order: int = 0
    indefinite: bool = False
    inherit: bool = False
    available: bool = True
    enabled: bool = True

    @property
    def display_name(self) -> str:
        return self.name or self.label

    @property
    def is_free(self) -> bool:
        return self.price_xtr == 0

    @property
    def is_purchasable(self) -> bool:
        # ``inherit`` — только индикатор источника в effective-view; он не
        # делает реально показанный тариф непокупаемым.
        return bool(self.enabled and self.available)

    def as_payload(self) -> dict[str, Any]:
        """Сериализация для API/редактора/панели (одна форма везде).

        ``tier_id`` — каноническое имя; ``id`` — документированный алиас того
        же стабильного идентификатора, который читает принятый r9 web-клиент
        (``web/app.js`` b79d2da7: ``raw.id``). Оба поля всегда имеют одно и то
        же значение, поэтому round-trip сохранения не перегенерирует id.
        """
        return {
            "tier_id": self.tier_id,
            "id": self.tier_id,
            "name": self.display_name,
            "label": self.label,
            "description": self.description,
            "order": int(self.order),
            "duration_seconds": (None if self.indefinite
                                 else self.duration_seconds),
            "indefinite": bool(self.indefinite),
            "price_xtr": (None if self.price_xtr is None
                          else int(self.price_xtr)),
            "free": bool(self.is_free),
            "inherit": bool(self.inherit),
            "available": bool(self.available),
            "enabled": bool(self.enabled),
        }


class AuthorizationSource(str, Enum):
    STARS = "stars"
    ZERO_PRICE = "zero_price"
    ADMIN_BYPASS = "admin_bypass"


class UnavailableReason(str, Enum):
    MODULE_DISABLED = "module_disabled"
    PRODUCT_DISABLED = "product_disabled"
    PRICE_MISSING = "price_missing"
    INVALID_PRICE = "invalid_price"
    #: A one-shot (duration-less) moderation action has no compatible fixed/
    #: free price. This is a named configuration parameter, not an invalid
    #: duration tariff, and never invents a free price.
    ACTION_PRICE_MISSING = "action_price_missing"
    INVALID_SCOPE = "invalid_scope"
    INVALID_DURATION = "invalid_duration"
    INVALID_TIER = "invalid_tier"
    TIER_DISABLED = "tier_disabled"
    #: The tariff is indefinite, but the product's executor has no real
    #: unbounded term (see ``ProductSpec.supports_indefinite``). Stored and
    #: displayed configuration stays valid; the offer is not purchasable and
    #: the panel shows this precise reason instead of a buy button.
    INDEFINITE_UNSUPPORTED = "indefinite_unsupported"
    DIRECTIVE_NOT_ALLOWED = "directive_not_allowed"
    NOT_PERMITTED = "not_permitted"
    SLOT_OCCUPIED = "slot_occupied"
    TARGET_UNAVAILABLE = "target_unavailable"
    EXECUTOR_UNAVAILABLE = "executor_unavailable"
    VOTE_UNAVAILABLE = "vote_unavailable"
    CONFIG_INCOMPLETE = "config_incomplete"
    CONFIG_PENDING_MIGRATION = "config_pending_migration"


#: Коммерческая совместимость модерационных действий. Это статический
#: каталог действий (не разбор фраз): UI/LLM передают типизированный action id.
#: `duration_policy`: tiers | fixed_only | none.
#:
#: MODERATION-PRICING-ARCH-01 (owner 2026-12-10 §§2-9): every action with a
#: real duration uses the ONE shared duration grid.  ``permanent_ban`` is not a
#: separate product: it is the indefinite variant of ``temp_ban`` and resolves
#: through the same ban rule.  Its internal key stays for order/grant/log
#: compatibility only.
MODERATION_DURATION_ACTIONS: tuple[str, ...] = (
    "mute",
    "temp_ban",
    "delete_new_messages",
    "media_restrict",
)
MODERATION_ONESHOT_ACTIONS: tuple[str, ...] = (
    "unmute",
    "unban",
    "kick",
    "delete_message",
    "media_allow",
)
#: Internal compatibility aliases: an old order/target may still name the
#: indefinite variant by its own key, but its commercial rule is the ban rule.
MODERATION_PRICING_ACTION_ALIASES: dict[str, str] = {
    "permanent_ban": "temp_ban",
    "ban_permanent": "temp_ban",
}

MODERATION_ACTION_POLICIES: dict[str, str] = {
    **{action: "tiers" for action in MODERATION_DURATION_ACTIONS},
    **{action: "fixed_only" for action in MODERATION_ONESHOT_ACTIONS},
    "permanent_ban": "alias",
}


class ModerationPricingMode(str, Enum):
    """Exactly four long-action modes (owner §6)."""

    TIERS = "tiers"
    FREE_UPTO = "free_upto"
    FREE = "free"
    DISABLED = "disabled"


#: Legacy duration rules are read only to migrate an existing scope.  Once a
#: canonical action mode exists, the old ``pricing_mode``/action ``tiers`` keys
#: are not a second live price source.
MODERATION_LEGACY_MODE_MAP: dict[str, ModerationPricingMode] = {
    "tiers": ModerationPricingMode.TIERS,
    "free": ModerationPricingMode.FREE,
    "free_upto": ModerationPricingMode.FREE_UPTO,
    "disabled": ModerationPricingMode.DISABLED,
    "off": ModerationPricingMode.DISABLED,
    "inherit": ModerationPricingMode.TIERS,
}


def moderation_pricing_action(action_key: str | None) -> str | None:
    """Canonical *pricing* action: the indefinite ban uses the ban rule."""
    if not action_key:
        return None
    key = str(action_key).strip().lower()
    return MODERATION_PRICING_ACTION_ALIASES.get(key, key)


def moderation_action_kind(action_key: str | None) -> str | None:
    action = moderation_pricing_action(action_key)
    if action in MODERATION_DURATION_ACTIONS:
        return "duration"
    if action in MODERATION_ONESHOT_ACTIONS:
        return "one_shot"
    return None


def moderation_mode_key(action_key: str) -> str:
    return f"shop.moderation.actions.{action_key}.pricing_mode"


def moderation_free_upto_key(action_key: str) -> str:
    return f"shop.moderation.actions.{action_key}.free_upto_seconds"


def moderation_price_key(action_key: str) -> str:
    return f"shop.moderation.actions.{action_key}.price_xtr"


def moderation_enabled_key(action_key: str) -> str:
    return f"shop.moderation.actions.{action_key}.enabled"


def moderation_indefinite_conflict_key() -> str:
    """Migration-only safety record; never a price source.

    A legacy separate permanent-ban price that cannot be represented by the
    shared indefinite tariff must not silently change the paid price.  New
    indefinite-ban sales stay closed until the owner resolves it in the admin
    editor (saving the ban settings clears this record).
    """
    return "shop.moderation.indefinite_price_conflict"


def moderation_pricing_resource_key(chat_id: int, target_user_id: int,
                                    action_key: str | None = None) -> str:
    """Durable per-target accumulation reservation key.

    ``action_key`` scopes the reservation to one action.  Mute, ban, media
    restriction and standing delete-new are *separate* active restrictions on
    the same participant: one action's reserved future term must never be
    read as another action's live remaining term (owner 2026-12-10 §12/§13).
    Without an explicit action the historical target-only key is preserved so
    older durable rows/tests remain readable; production callers always pass
    the concrete action.
    """
    base = (f"moderation.pricing:chat:{int(chat_id)}:"
            f"target:{int(target_user_id)}")
    if not action_key:
        return base
    canonical = moderation_pricing_action(action_key) or str(action_key)
    return f"{base}:action:{canonical}"


#: Admin-editor/HTTP alias for the chat-local admin-moderation permission.
MODERATION_ADMIN_ALLOWED_KEY = MODERATION_ADMIN_ALLOWED_SETTING_KEY
MODERATION_AUTHORITY_PRIORITY_KEY = MODERATION_AUTHORITY_PRIORITY_SETTING_KEY

#: Human labels for the formal action ids above. Commercial/admin UI metadata
#: only; pricing and availability are always resolved from the catalog.
MODERATION_ACTION_TITLES: dict[str, str] = {
    "mute": "Мут",
    "temp_ban": "Бан",
    "delete_new_messages": "Удаление новых сообщений",
    "media_restrict": "Запрет медиа",
    "permanent_ban": "Бессрочный бан",
    "unmute": "Снятие мута",
    "unban": "Разбан",
    "kick": "Кик",
    "delete_message": "Удаление одного сообщения",
    "media_allow": "Снятие запрета медиа",
}

#: Legacy capability ids map to the canonical commercial action row.
MODERATION_CAPABILITY_ACTION: dict[str, str] = {
    "mute": "mute",
    "ban": "temp_ban",
    "kick": "kick",
    "delete_message": "delete_message",
    "delete_new_messages": "delete_new_messages",
    "unmute": "unmute",
    "unban": "unban",
    "ban_permanent": "permanent_ban",
    "media_restrict": "media_restrict",
    "media_allow": "media_allow",
}


def moderation_action_key(target: Mapping[str, Any] | None) -> str | None:
    if not isinstance(target, Mapping):
        return None
    raw = target.get("action_key") or target.get("capability") or target.get(
        "action")
    action = str(raw or "").strip().lower()
    if not action:
        return None
    return MODERATION_CAPABILITY_ACTION.get(action, action)


def _action_duration_policy(action_key: str) -> str:
    action = moderation_pricing_action(action_key)
    return MODERATION_ACTION_POLICIES.get(str(action), "tiers")


@dataclass(frozen=True)
class ProductSpec:
    key: ProductKey
    title: str
    summary: str
    scope: ProductScope
    slot: SlotKind
    allowed_directives: tuple[Directive, ...]
    min_duration_seconds: int
    #: ``None`` = no product-invented ceiling. A real, documented platform
    #: limit stays explicit (moderation = Telegram's 366-day restriction
    #: window); a priced term grid is enforced by ``EffectiveProduct.tiers``.
    max_duration_seconds: int | None
    default_duration_seconds: int
    #: Logical ceiling for a renewable multi-sub-interval product. ``None``
    #: means the logical term is bounded by ``max_duration_seconds``.
    max_term_seconds: int | None = None
    requires_vote: bool = False
    global_action: bool = False
    #: Товары без duration-механики (`task`, `image_generation`) не принимают
    #: тарифы: это не скрытый фикс, а запрет несогласованной формы цены.
    tiers_supported: bool = True
    #: Whether this product's real executor can persist a truly unbounded term.
    #: Moderation can omit ``until_date`` (permanent mute/ban) and therefore
    #: supports an indefinite *duration-tier* action; fixed-only actions never
    #: render the tier editor. A bought personality stays a finite temporary
    #: session (owner exception), so its capability is explicitly false.
    supports_indefinite: bool = False
    #: Human explanation of what the service does and what happens next.
    #: This is product metadata (one source for Telegram/Web/Mini App copy),
    #: never commercial conditions: prices, terms and payment modes still come
    #: from the live scoped catalog/policy.
    explainer: str = ""
    #: Short usage hint ("what to do").
    how_to: str = ""
    #: A few broad examples; they illustrate the range, not a closed command
    #: list.
    examples: tuple[str, ...] = ()
    #: Whether this product's purchase needs a user-authored generation
    #: prompt. The image product is a prepaid *package*: the prompt belongs
    #: to a later generation request, not to buying credits, so it defaults
    #: to False. Metadata is explicit so Web/Mini App and the server agree
    #: instead of hardcoding a product key.
    requires_prompt: bool = False
    # ── SELF-CAPABILITY-TRUTH-NATURAL-01: product capability contract ──
    input_forms: tuple[str, ...] = ()
    execution_kinds: tuple[str, ...] = ()
    composable: bool | None = None
    confirmation: str = ""
    result_semantics: str = ""
    cancel_supported: bool | None = None
    modify_supported: bool | None = None
    restore_supported: bool | None = None

    @property
    def price_setting_key(self) -> str:
        return f"shop.products.{self.key.value}.price_xtr"

    @property
    def enabled_setting_key(self) -> str:
        return f"shop.products.{self.key.value}.enabled"

    @property
    def tiers_setting_key(self) -> str:
        return f"shop.products.{self.key.value}.tiers"

    @property
    def payment_mode_setting_key(self) -> str:
        return product_payment_mode_key(self.key)


# Границы срока — не продуктовая квота. Верхний предел остаётся только там,
# где он реально существует: документированное окно Telegram ``until_date``
# (30 с … 366 суток) для модерации. У остальных товаров собственного потолка
# нет: исполнитель хранит срок как unix-время и штатно завершает эффект по
# ``expires_at``, поэтому 45 дней или 400 дней не урезаются. Платная сетка
# сроков задаётся владельцем через ``shop.products.<key>.tiers`` и по-прежнему
# требует точного тарифа; примеры ниже — только документация.
PRODUCT_SPECS: dict[ProductKey, ProductSpec] = {
    ProductKey.PERSONALITY: ProductSpec(
        key=ProductKey.PERSONALITY,
        title="Переписать личность",
        summary="Временная замена Core и разрешённые директивы в одном чате.",
        explainer=("Можешь временно изменить мой характер, манеру общения "
                   "и поведение. Опиши, каким я должен стать."),
        how_to=("Напиши обычным сообщением, каким я должен стать: характер, "
                "манера речи и что важно в поведении."),
        examples=("строгий экскурсовод", "весёлый напарник для шуток",
                  "спокойный наставник"),
        scope=ProductScope.CHAT,
        slot=SlotKind.CHAT,
        allowed_directives=(Directive.CORE_OVERRIDE, Directive.BEHAVIOR),
        # No product-invented 1-hour floor: a temporary personality is finite,
        # but any positive term (including minutes) is executable. The owner's
        # previous "one hour" minimum was an artificial product limit.
        min_duration_seconds=0,
        max_duration_seconds=None,
        default_duration_seconds=86400,
        # A temporary personality always has a finite term. An indefinite
        # tariff is not sold, quoted or executed for this product.
        supports_indefinite=False,
        input_forms=("natural_message", "text_description"),
        execution_kinds=("one_shot", "temporary"),
        composable=False,
        confirmation="preview_and_confirm",
        result_semantics=("Временная личность действует в выбранном чате до "
                          "окончания срока, затем возвращается обычная."),
        cancel_supported=True, modify_supported=True,
        restore_supported=True,
    ),
    ProductKey.TASK: ProductSpec(
        key=ProductKey.TASK,
        title="Дать поручение",
        summary="Одноразовое, составное, отложенное или периодическое действие.",
        explainer=("Можешь попросить меня выполнить разовое действие, "
                   "работать по расписанию или реагировать на события в чате."),
        how_to=("Опиши задачу обычными словами: что сделать, когда и до "
                "какого момента."),
        examples=("напомнить о встрече", "присылать подборку по утрам",
                  "ответить участнику на условие",
                  "выполнить цепочку действий с фотографией"),
        scope=ProductScope.CHAT,
        slot=SlotKind.NONE,
        allowed_directives=(Directive.TASK_ACTION,),
        min_duration_seconds=0,
        max_duration_seconds=None,
        default_duration_seconds=0,
        tiers_supported=False,
        # The task executor persists an explicit indefinite plan as a durable
        # NULL-expiry directive (no sentinel). A no-tier task keeps its single
        # canonical price setting; indefiniteness is a plan term, not a tariff.
        supports_indefinite=True,
        input_forms=("natural_message", "text_description"),
        execution_kinds=("one_shot", "deferred", "periodic", "conditional",
                         "composite", "indefinite"),
        composable=True,
        confirmation="preview_and_confirm",
        result_semantics=("Поручение сохраняется и исполняется сразу, позже, "
                          "по расписанию или по условию; его можно "
                          "отменить."),
        cancel_supported=True, modify_supported=True,
        restore_supported=False,
    ),
    ProductKey.MODERATION: ProductSpec(
        key=ProductKey.MODERATION,
        title="Модерация",
        summary="Предложение административного действия с нативным голосованием.",
        explainer=("Напиши обычным сообщением, что сделать с участником, "
                   "например: «бот, кикни @username»; я проверю участника, "
                   "уточню недостающее и предложу запустить голосование."),
        how_to=("Напиши обычным сообщением, например: «бот, кикни "
                "@username»."),
        examples=("кикни @username", "замуть @username на час",
                  "запретить @username медиа",
                  "удалить одно сообщение ответом на него",
                  "снять ограничение с @username"),
        scope=ProductScope.CHAT,
        slot=SlotKind.NONE,
        allowed_directives=(Directive.MODERATION_ACTION,),
        # Telegram превращает until_date < 30 с или > 366 суток в бессрочное
        # ограничение, поэтому этот диапазон — реальное платформенное окно,
        # а не выбранный разработчиком максимум. Минимум 60 с даёт 30-секундный
        # запас до порога платформы на момент отправки вызова.
        min_duration_seconds=MODERATION_MIN_DURATION_SECONDS,
        max_duration_seconds=MODERATION_MAX_DURATION_SECONDS,
        # A priced finite term may outlive one 366-day Telegram sub-interval;
        # it is applied/renewed as multiple real restrictions.
        max_term_seconds=MODERATION_MAX_LOGICAL_TERM_SECONDS,
        default_duration_seconds=3600,
        requires_vote=True,
        # A duration-tier mute/ban can be indefinite by omitting until_date.
        # The action editor still hides indefinite for fixed-only/rule actions
        # (see ``action_supports_indefinite``), so no fake expiry is invented.
        supports_indefinite=True,
        input_forms=("natural_message", "participant", "reply", "link",
                     "media_filter"),
        execution_kinds=("one_shot", "temporary", "indefinite", "periodic",
                         "conditional"),
        composable=False,
        confirmation="preview_vote_confirm",
        result_semantics=("Перед действием создаётся предложение и нативное "
                          "голосование; эффект применяется только после "
                          "одобрения и оплаты, а обратимость зависит от "
                          "действия."),
        cancel_supported=True, modify_supported=True,
        restore_supported=True,
    ),
    ProductKey.PERSONALITY_VOTE: ProductSpec(
        key=ProductKey.PERSONALITY_VOTE,
        title="Личность через голосование",
        summary="Публикация предложения новой личности и коллективный выбор.",
        explainer=("Предложи новую личность: участники чата проголосуют, "
                   "принимать ли её. В отличие от изменения личности сразу, "
                   "новая личность начнёт действовать только после голосования."),
        how_to="Опиши предлагаемую личность обычным сообщением.",
        examples=("новый стиль общения", "другая манера шутить",
                  "характер для всего чата"),
        scope=ProductScope.CHAT,
        slot=SlotKind.CHAT,
        allowed_directives=(Directive.VOTE_PUBLISH,),
        # Finite vote term; no artificial one-hour floor.
        min_duration_seconds=0,
        max_duration_seconds=None,
        default_duration_seconds=86400,
        requires_vote=True,
        input_forms=("natural_message", "text_description"),
        execution_kinds=("one_shot", "deferred", "temporary"),
        composable=False,
        confirmation="preview_vote_confirm",
        result_semantics=("Предложение выносится на голосование; выбранная "
                          "личность применяется только после одобрения "
                          "голосованием и на конечный срок."),
        cancel_supported=True, modify_supported=True,
        restore_supported=True,
    ),
    ProductKey.AVATAR: ProductSpec(
        key=ProductKey.AVATAR,
        title="Сменить аватар",
        summary="Временное изменение глобального профиля бота во всех чатах.",
        explainer=("Можешь на время сменить мне фотографию профиля. Она будет "
                   "действовать во всех чатах, а после окончания срока вернётся "
                   "прежний аватар."),
        how_to=("Выбери срок и пришли изображение или ответь на сообщение "
                "с картинкой."),
        examples=("фото на несколько часов", "своя картинка на день",
                  "вернуть прежний аватар по окончании срока"),
        scope=ProductScope.GLOBAL,
        slot=SlotKind.GLOBAL,
        allowed_directives=(Directive.AVATAR_REPLACE,),
        # Finite temporary global profile change; no artificial one-hour floor.
        min_duration_seconds=0,
        max_duration_seconds=None,
        default_duration_seconds=86400,
        global_action=True,
        input_forms=("natural_message", "media", "reply", "link"),
        execution_kinds=("one_shot", "temporary"),
        composable=False,
        confirmation="preview_and_confirm",
        result_semantics=("Аватар меняется во всех чатах на выбранный срок; "
                          "после окончания срока возвращается прежний."),
        cancel_supported=False, modify_supported=True,
        restore_supported=True,
    ),
    ProductKey.IMAGE_GENERATION: ProductSpec(
        key=ProductKey.IMAGE_GENERATION,
        title="Сгенерировать изображение",
        summary="Одна генерация изображения по запросу и доставка результата.",
        explainer=("Здесь можно пополнять баланс генераций изображений: "
                   "купленные генерации не сгорают, а бесплатные доступны "
                   "по действующему дневному лимиту этого чата."),
        how_to=("Сгенерировать картинку можно обычным сообщением, например: "
                "«бот, нарисуй кота»; здесь выбирают пакет генераций (промпт "
                "для покупки не нужен), а баланс и бесплатный лимит показаны "
                "по фактическим данным сервера."),
        examples=("пополнить баланс", "посмотреть остаток",
                  "проверить бесплатные генерации"),
        scope=ProductScope.CHAT,
        slot=SlotKind.NONE,
        allowed_directives=(Directive.IMAGE_GENERATE,),
        min_duration_seconds=0,
        max_duration_seconds=0,
        default_duration_seconds=0,
        tiers_supported=False,
        # Package purchase: no prompt is needed to add generations to the
        # balance. A prompt may still arrive as an optional resume payload
        # for a blocked generation request, but it is not a purchase field.
        requires_prompt=False,
        input_forms=("natural_message", "text_prompt"),
        execution_kinds=("one_shot",),
        composable=True,
        confirmation="preview_and_confirm",
        result_semantics=("Покупка добавляет пакет генераций на баланс чата; "
                          "сами генерации списываются по фактическому "
                          "запросу."),
        cancel_supported=False, modify_supported=True,
        restore_supported=False,
    ),
}

#: Duration-actions whose executor can persist an unbounded term. A standing
#: ``delete_new_messages`` rule stores ``expires_at=0`` as its explicit
#: no-expiry sentinel; the worker/event path honour it as indefinite.
MODERATION_INDEFINITE_ACTIONS = frozenset({
    "mute", "temp_ban", "media_restrict", "delete_new_messages",
})


def action_supports_indefinite(spec: ProductSpec | None,
                               action_key: str | None = None) -> bool:
    """Whether this concrete editor may offer an indefinite tier."""
    if spec is None or not bool(getattr(spec, "supports_indefinite", False)):
        return False
    if action_key is None:
        return True
    canonical = MODERATION_CAPABILITY_ACTION.get(
        str(action_key), str(action_key))
    return canonical in MODERATION_INDEFINITE_ACTIONS


# §16: примеры тарифной лестницы (документация/тесты), НЕ применяются
# автоматически. SHOP-PRICE-FREE-SEMANTICS-01 (owner 2026-12-04): NULL/unset
# price = free; неявное начисление запрещено. Владелец сохраняет явные tiers
# или price_xtr, и только они создают платный товар.
DEFAULT_TIER_EXAMPLES: dict[ProductKey, tuple[PriceTier, ...]] = {
    ProductKey.PERSONALITY: (
        PriceTier(3600, 10, "1 час"),
        PriceTier(6 * 3600, 25, "6 часов"),
        PriceTier(24 * 3600, 50, "24 часа"),
        PriceTier(7 * 86400, 150, "7 дней"),
    ),
    ProductKey.AVATAR: (
        PriceTier(3600, 5, "1 час"),
        PriceTier(24 * 3600, 15, "24 часа"),
    ),
}


#: Products whose grant auth class is ``moderation``: the grants contract
#: demands non-empty typed ``scope["params"]``. They are not sellable without
#: an explicit typed target; the UI slice supplies it before invoice creation.
TARGET_SCOPED_PRODUCTS = frozenset({
    ProductKey.MODERATION,
    ProductKey.PERSONALITY_VOTE,
})
#: Products that cannot be sold without a target. Sensitive grant kinds need
#: typed params; the image product is a *package* purchase and needs no prompt
#: (the prompt belongs to the later generation request, not to the pack).
TARGET_REQUIRED_PRODUCTS = frozenset(TARGET_SCOPED_PRODUCTS)

#: Товары, чей пользовательский ввод сохраняется как универсальный
#: ``quote.terms["payload"]`` (описание/MediaRef/file_id), а не как grant
#: params. Продуктовые исполнители остаются в своих lanes.
PAYLOAD_PASSTHROUGH_PRODUCTS = frozenset({
    ProductKey.PERSONALITY,
    ProductKey.TASK,
    ProductKey.AVATAR,
})

#: Minimal meaningful prompt length for the image product. This is an input
#: validation floor (empty/whitespace/one-symbol gibberish), NOT a quota and
#: NOT a truncation: the prompt text is never shortened here; real provider
#: limits stay in the existing image_generation path.
MIN_IMAGE_PROMPT_CHARS = 3


class SettingsSource(Protocol):
    def get(self, key: str, default: Any = None) -> Any: ...


class HotSettingsSource:
    """Штатное чтение: config/hot settings с фолбеком на переданный default."""

    def get(self, key: str, default: Any = None) -> Any:
        return hot.get(key, default)


@dataclass(frozen=True)
class MappingSettings:
    """Простое отображение для тестов и интеграционных адаптеров."""

    values: Mapping[str, Any] = field(default_factory=dict)

    def get(self, key: str, default: Any = None) -> Any:
        return self.values.get(key, default)


@dataclass(frozen=True)
class _OverlaySettings:
    """Read-through view of pending settings writes (no storage side effect).

    The admin save path validates the *resulting* effective configuration
    before writing it. This overlay makes that preview use the exact same
    resolver as production, without duplicating price/mode precedence.
    """

    base: SettingsSource
    values: Mapping[str, Any] = field(default_factory=dict)
    removed: frozenset[str] = frozenset()

    def get(self, key: str, default: Any = None) -> Any:
        if key in self.removed:
            return default
        if key in self.values:
            return self.values[key]
        return self.base.get(key, default)


@dataclass(frozen=True)
class ViewerContext:
    """Серверная личность зрителя, не клиентский checkbox."""

    user_id: int
    is_global_admin: bool = False
    global_admin_acl: bool = False
    is_chat_admin: bool = False
    #: Explicit administrative intervention label (e.g. web ``kind="admin"``
    #: or ``/shop_admin``). It is not a separate price gate: the verified
    #: ``ADMIN_BYPASS`` from ``has_global_bypass`` already waives payment for
    #: both normal and explicit admin runs.
    admin_run: bool = False

    @property
    def has_global_bypass(self) -> bool:
        # Telegram-титул сам по себе не даёт bypass: нужно действующее ACL.
        return bool(self.is_global_admin and self.global_admin_acl)


@dataclass(frozen=True)
class OfferContext:
    chat_id: int | None
    viewer: ViewerContext | None = None
    module_enabled: bool = True
    user_allowed: bool = True
    slot_available: bool = True
    slot_free_at: datetime | None = None
    target_available: bool = True
    executor_available: bool = True
    vote_available: bool | None = True
    # Typed target for products whose grant kind is sensitive (moderation/
    # vote). Without it those products are explicitly unavailable before
    # payment: an empty scope must never authorize an arbitrary target.
    target: Mapping[str, Any] | None = None
    # SHOP-CONFLICT-MODEL-01: live claim view for this product's effect
    # resource. None keeps the pre-v59 legacy slot behaviour.
    conflict: "shop_claims.ConflictView | None" = None
    #: Frozen adaptive-vote fixation record (conditions verified before the
    #: order exists). Written into ``quote.terms["vote_policy_snapshot"]`` so
    #: the lifecycle can never re-plan after the buyer confirmed the card.
    vote_policy: Mapping[str, Any] | None = None
    #: The exact preview card revision/action the buyer confirmed.  Persisted
    #: only as non-material order metadata so a later resume can verify the
    #: checkout it belongs to still matches the confirmed card.
    checkout_confirmation: Mapping[str, Any] | None = None
    #: Actual remaining continuous restriction for the moderation target
    #: (owner §12). ``0`` = no active restriction; ``None`` = live state could
    #: not be established, so a free-upto term is never assumed free.
    moderation_remaining_seconds: int | None = 0
    moderation_restriction_indefinite: bool = False
    #: Native/reserved restriction end used for a final CAS check. 0 = none.
    moderation_restriction_revision: int | None = 0


@dataclass(frozen=True)
class EffectiveProduct:
    spec: ProductSpec
    enabled: bool
    price_xtr: int | None
    price_state: PriceState
    duration_seconds: int
    revision: str
    tiers: tuple[PriceTier, ...] = ()
    #: IMAGE-STARS-CREDITS-20261107: размер накопительного пакета генераций.
    #: Для остальных товаров None.
    pack_size: int | None = None
    pricing_mode: PricingMode = PricingMode.FREE
    pricing_source: ConfigSource = ConfigSource.DEFAULT_FREE
    enabled_source: ConfigSource = ConfigSource.GLOBAL_PRODUCT
    pricing_issue: str | None = None
    action_key: str | None = None
    #: Moderation long-action rule parameters.  ``free_upto_seconds`` is a
    #: price condition (inclusive boundary), not a maximum term and not a
    #: synthetic grid row.  It is resolved from the same level as the mode.
    free_upto_seconds: int | None = None
    #: ``duration`` / ``one_shot`` for a moderation action; None for a product
    #: row.  One-shot actions never select a duration or use the grid.
    action_kind: str | None = None
    #: Migration-only indefinite-sale block (see
    #: ``moderation_indefinite_conflict_key``).  It never changes a stored
    #: price and is cleared by an explicit admin save.
    indefinite_blocked: bool = False
    #: Payment-mode layer (owner 2026-12-16).  ``payment_mode`` is the
    #: effective service mode (free/paid); ``payment_override`` is the raw
    #: editor selection (inherit/free/paid).  ``saved_pricing_mode`` and
    #: ``saved_price_xtr`` preserve the paid configuration while free mode is
    #: active, so the admin editor can restore it without data loss.
    payment_mode: str = "paid"
    payment_source: str = ""
    payment_override: str = ""
    payment_issue: str | None = None
    global_payment_mode: str = GLOBAL_PAYMENT_MODE_SERVICES
    saved_pricing_mode: str | None = None
    saved_price_xtr: int | None = None
    saved_pricing_source: str | None = None
    saved_price_state: PriceState | None = None
    saved_pricing_issue: str | None = None
    saved_free_upto_seconds: int | None = None

    @property
    def has_tiers(self) -> bool:
        return bool(self.tiers)

    @property
    def purchasable_tiers(self) -> tuple[PriceTier, ...]:
        return tuple(t for t in self.tiers if self.tier_supported(t))

    def tier_supported(self, tier: PriceTier) -> bool:
        """Purchasable *and* representable by this product's executor.

        An indefinite tariff is only offered for a product whose real
        execution path can persist an unbounded term (``ProductSpec.
        supports_indefinite``). Otherwise it stays configured/displayable but
        must never be sold or converted into a fabricated far-future date.
        """
        if not tier.is_purchasable:
            return False
        if tier.indefinite:
            if self.indefinite_blocked:
                return False
            if not action_supports_indefinite(self.spec, self.action_key):
                return False
        return True

    def tier_effective_price(
            self, tier: PriceTier, *,
            active_restriction_seconds: int | None = 0,
            active_indefinite: bool = False) -> int | None:
        """The ONE per-tier price after the action's free rule.

        ``active_restriction_seconds`` is the target's currently remaining
        continuous restriction (0 for a fresh target).  With ``free_upto`` the
        *resulting* restriction is evaluated: a short free extension cannot
        push the total beyond the free limit.  ``None`` means the live state
        is unknown; free is then never assumed (the tariff price applies).
        No per-term interpolation and no synthetic price is created.
        """
        if tier.price_xtr is None:
            return None
        base = int(tier.price_xtr)
        mode = self.pricing_mode
        if mode is PricingMode.FREE:
            return 0
        if mode is not PricingMode.FREE_UPTO:
            return base
        if tier.indefinite or active_indefinite:
            # An indefinite term never fits a finite free-upto boundary.
            return base
        limit = self.free_upto_seconds
        duration = tier.duration_seconds
        if limit is None or duration is None:
            return base
        if active_restriction_seconds is None:
            # Cannot prove the resulting continuous restriction: do not give
            # a free term on a guess.
            return base
        resulting = max(0, int(active_restriction_seconds)) + int(duration)
        return 0 if resulting <= int(limit) else base

    def tier_is_free(self, tier: PriceTier, *,
                     active_restriction_seconds: int | None = 0,
                     active_indefinite: bool = False) -> bool:
        return self.tier_effective_price(
            tier, active_restriction_seconds=active_restriction_seconds,
            active_indefinite=active_indefinite) == 0

    def free_reason(self, *, indefinite: bool = False) -> str:
        """Why the payable (pre-privilege) amount is zero, or empty."""
        if self.pricing_mode is PricingMode.FREE:
            return "action_free"
        if self.pricing_mode is PricingMode.FREE_UPTO and not indefinite:
            return "free_upto"
        return ""

    def tier_for(self, duration_seconds: int) -> PriceTier | None:
        for tier in self.tiers:
            if (tier.is_purchasable and not tier.indefinite
                    and tier.duration_seconds == duration_seconds):
                return tier
        return None

    def tier_by_id(self, tier_id: str | None) -> PriceTier | None:
        if not tier_id:
            return None
        for tier in self.tiers:
            if tier.tier_id == tier_id:
                return tier
        return None

    @property
    def default_tier(self) -> PriceTier | None:
        purchasable = self.purchasable_tiers
        if not purchasable:
            return None
        for tier in purchasable:
            if (not tier.indefinite
                    and tier.duration_seconds == self.spec.default_duration_seconds):
                return tier
        return purchasable[0]

    @property
    def default_tier_duration(self) -> int | None:
        tier = self.default_tier
        if tier is None or tier.indefinite:
            return None
        return tier.duration_seconds

    @property
    def indefinite_tier(self) -> PriceTier | None:
        """The explicit indefinite tier, only when the product supports it."""
        if not self.spec.supports_indefinite:
            return None
        for tier in self.tiers:
            if tier.indefinite:
                return tier
        return None

    @property
    def finite_tiers(self) -> tuple[PriceTier, ...]:
        return tuple(tier for tier in self.tiers if not tier.indefinite)


def nearest_finite_tier(effective: EffectiveProduct,
                        requested_seconds: int | None) -> PriceTier | None:
    """Nearest real finite purchasable tier for an unmatched requested term.

    Owner 2026-12-08: absolute duration difference wins; on an equal distance
    the shorter term wins.  Indefinite, unsupported and non-purchasable tiers
    are never substituted, and no synthetic duration/price is invented.
    """
    try:
        requested = int(requested_seconds or 0)
    except (TypeError, ValueError):
        return None
    if requested <= 0:
        return None
    candidates = [
        tier for tier in effective.finite_tiers
        if not tier.indefinite and effective.tier_supported(tier)
        and int(tier.duration_seconds or 0) > 0
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda tier: (
        abs(int(tier.duration_seconds) - requested),
        int(tier.duration_seconds),
    ))


def replace_effective_issue(effective: EffectiveProduct,
                            issue: str) -> EffectiveProduct:
    """Adдитивная замена issue без изменения формы EffectiveProduct."""
    return _dc_replace(effective, price_state=PriceState.INVALID,
                       price_xtr=None, tiers=(),
                       pricing_issue=issue,
                       revision=_revision(
                           spec=effective.spec, enabled=False, price=None,
                           price_state=PriceState.INVALID,
                           pricing_mode=effective.pricing_mode,
                           pricing_source=effective.pricing_source,
                           action_key=effective.action_key))


@dataclass(frozen=True)
class PriceSnapshot:
    product_key: ProductKey
    currency: str
    price_xtr: int | None
    state: PriceState
    revision: str


@dataclass(frozen=True)
class QuoteFreshness:
    product_key: ProductKey
    price_matches: bool
    revision_matches: bool
    enabled: bool
    reasons: tuple[UnavailableReason, ...]
    authorization_matches: bool = True
    restriction_matches: bool = True

    @property
    def is_current(self) -> bool:
        return (self.price_matches and self.revision_matches and self.enabled
                and self.authorization_matches and self.restriction_matches
                and not self.reasons)


@dataclass(frozen=True)
class Quote:
    """Замороженная ревизия предложения: цена/срок/область/условия/снимок."""

    quote_id: str
    revision: int
    product_key: ProductKey
    scope: ProductScope
    chat_id: int | None
    origin_chat_id: int | None
    duration_seconds: int
    directives: tuple[Directive, ...]
    list_price_xtr: int
    actual_price_xtr: int
    currency: str
    authorization_source: AuthorizationSource
    pricing_revision: str
    nonce: str
    terms: Mapping[str, Any]
    frozen_at: datetime
    tier_label: str | None = None
    #: Explicitly frozen indefinite term (``duration_seconds`` is then 0).
    indefinite: bool = False

    def __post_init__(self) -> None:
        # The durable source of truth is ``terms["indefinite"]``: the store
        # serializes terms, not this convenience field. Reconstruct it here so
        # a reloaded quote keeps the exact frozen open-ended term (no sentinel).
        if not self.indefinite and isinstance(self.terms, Mapping):
            if bool(self.terms.get("indefinite")):
                object.__setattr__(self, "indefinite", True)

    @property
    def is_free(self) -> bool:
        return self.actual_price_xtr == 0

    @property
    def requires_stars(self) -> bool:
        return (self.actual_price_xtr > 0
                and self.authorization_source is AuthorizationSource.STARS)

    @property
    def commerce_chat_id(self) -> int | None:
        """Чат, в котором продана услуга: origin_chat_id, иначе chat_id."""
        return (self.origin_chat_id if self.origin_chat_id is not None
                else self.chat_id)


@dataclass(frozen=True)
class Offer:
    product: ProductSpec
    effective: EffectiveProduct
    price_xtr: int | None
    price_state: PriceState
    price_kind: str  # free | paid | unavailable
    duration_seconds: int
    directives: tuple[Directive, ...]
    scope: ProductScope
    chat_id: int | None
    origin_chat_id: int | None
    can_purchase: bool
    can_execute: bool
    reasons: tuple[UnavailableReason, ...]
    authorization_options: tuple[AuthorizationSource, ...]
    slot_free_at: datetime | None
    tier: PriceTier | None = None
    indefinite: bool = False
    # SHOP-CONFLICT-MODEL-01: structured current holder/bid view for the
    # panel. ``can_purchase`` stays authoritative; the view only explains.
    conflict: "shop_claims.ConflictView | None" = None
    #: The single server commercial chain (owner §10): base grid/fixed ->
    #: effective after the action's free rule -> payable after the verified
    #: buyer privilege. ``price_xtr`` remains the payable amount used by the
    #: existing quote/invoice contracts.
    base_price_xtr: int | None = None
    effective_price_xtr: int | None = None
    free_reason: str = ""
    #: Resulting continuous restriction for the free-upto boundary and the
    #: evidence shown before confirmation.
    active_restriction_seconds: int | None = 0
    projected_restriction_seconds: int | None = None
    restriction_revision: int | None = 0

    @property
    def is_free(self) -> bool:
        return self.price_kind == "free"


def _canonical_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"))


def _tier_revision_item(tier: "PriceTier") -> Any:
    """Материальная часть тарифа для per-product revision.

    ``tier_id``/``order``/``inherit`` не входят: их изменение не меняет
    приобретаемые условия. Смена цены/срока/названия/доступности — входит.
    """
    item: list[Any] = [tier.duration_seconds, tier.price_xtr, tier.label]
    extras: dict[str, Any] = {}
    if tier.indefinite:
        extras["indefinite"] = True
    if not tier.enabled:
        extras["enabled"] = False
    if not tier.available:
        extras["available"] = False
    if tier.name and tier.name != tier.label:
        extras["name"] = tier.name
    if extras:
        item.append(extras)
    return item


def _revision(*, spec: ProductSpec, enabled: bool, price: int | None,
              price_state: PriceState,
              tiers: Sequence[PriceTier] = (),
              pack_size: int | None = None,
              pricing_mode: PricingMode | None = None,
              pricing_source: ConfigSource | None = None,
              action_key: str | None = None,
              free_upto_seconds: int | None = None,
              action_kind: str | None = None,
              indefinite_blocked: bool = False,
              payment_mode: str | None = None,
              payment_source: str | None = None,
              payment_override: str | None = None,
              global_payment_mode: str | None = None) -> str:
    payload = {
        "product": spec.key.value,
        "scope": spec.scope.value,
        "slot": spec.slot.value,
        "directives": [d.value for d in spec.allowed_directives],
        "min": spec.min_duration_seconds,
        "max": spec.max_duration_seconds,
        "default": spec.default_duration_seconds,
        "enabled": enabled,
        "price": price,
        "price_state": price_state.value,
        "currency": XTR_CURRENCY,
    }
    if pricing_mode is not None:
        payload["pricing_mode"] = pricing_mode.value
    if pricing_source is not None:
        payload["pricing_source"] = pricing_source.value
    if action_key:
        payload["action_key"] = action_key
    if action_kind:
        payload["action_kind"] = action_kind
    if free_upto_seconds is not None:
        payload["free_upto_seconds"] = int(free_upto_seconds)
    if indefinite_blocked:
        payload["indefinite_blocked"] = True
    # Ключ tiers добавляется только для тарифных товаров: одиночная цена
    # сохраняет прежнюю ревизию и открытые quote не становятся stale из-за
    # самого апгрейда кода.
    if tiers:
        payload["tiers"] = [_tier_revision_item(t) for t in tiers]
    if payment_mode is not None:
        payload["payment_mode"] = str(payment_mode)
    if payment_source is not None:
        payload["payment_source"] = str(payment_source)
    if payment_override is not None:
        payload["payment_override"] = str(payment_override)
    if global_payment_mode is not None:
        payload["global_payment_mode"] = str(global_payment_mode)
    if pack_size is not None:
        payload["pack_size"] = int(pack_size)
    return hashlib.sha256(_canonical_json(payload).encode("utf-8")).hexdigest()[:16]


def _read_bool(raw: Any, default: bool) -> bool:
    if raw is _MISSING or raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int) and raw in (0, 1):
        return bool(raw)
    if isinstance(raw, str):
        value = raw.strip().lower()
        if value in {"1", "true", "on", "yes", "вкл", "да"}:
            return True
        if value in {"0", "false", "off", "no", "выкл", "нет"}:
            return False
    # Невалидное значение не должно молча включать товар: безопаснее
    # показать его отключённым, чем продать неверно сконфигурированный продукт.
    return False


PRICE_XTR_MAX = 10_000_000
PRICE_ERROR_NEGATIVE = "Цена не может быть отрицательной."
PRICE_ERROR_INTEGER = "Укажите целое число Stars."
PRICE_ERROR_MAX = "Цена не может быть больше 10 000 000 Stars."


class PriceInputError(ValueError):
    """User-facing validation error for one Stars price field."""


def parse_price_xtr(raw: Any, *, max_value: int | None = PRICE_XTR_MAX) -> int | None:
    """One canonical parser for every owner-editable Stars price field.

    Empty/NULL/whitespace means free (0); the caller decides whether an absent
    key is acceptable.  Negative, fractional, scientific-notation,
    non-numeric, boolean, NaN/Infinity and out-of-range values are rejected
    with one short concrete message shared by the API and editor contract.
    """
    if raw is None:
        return None
    if isinstance(raw, bool):
        raise PriceInputError(PRICE_ERROR_INTEGER)
    if isinstance(raw, int):
        value = int(raw)
    elif isinstance(raw, float):
        if not math.isfinite(raw) or not float(raw).is_integer():
            raise PriceInputError(PRICE_ERROR_INTEGER)
        value = int(raw)
    elif isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        if text[0] == "-":
            rest = text[1:]
            if rest.isdigit():
                raise PriceInputError(PRICE_ERROR_NEGATIVE)
            raise PriceInputError(PRICE_ERROR_INTEGER)
        digits = text[1:] if text[0] == "+" else text
        if not digits.isdigit():
            raise PriceInputError(PRICE_ERROR_INTEGER)
        value = int(digits)
    else:
        raise PriceInputError(PRICE_ERROR_INTEGER)
    if value < 0:
        raise PriceInputError(PRICE_ERROR_NEGATIVE)
    if max_value is not None and value > int(max_value):
        raise PriceInputError(PRICE_ERROR_MAX)
    return value


def _read_price(raw: Any) -> tuple[PriceState, int | None]:
    if raw is _MISSING or raw is None:
        return PriceState.MISSING, None
    if isinstance(raw, bool):
        return PriceState.INVALID, None
    if isinstance(raw, int):
        return (PriceState.CONFIGURED, raw) if raw >= 0 else (PriceState.INVALID, None)
    if isinstance(raw, str):
        value = raw.strip()
        if value == "":
            return PriceState.MISSING, None
        if value.lstrip("+").isdigit():
            parsed = int(value)
            return PriceState.CONFIGURED, parsed
    return PriceState.INVALID, None


def _coerce_int(raw: Any) -> int | None:
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, str):
        text = raw.strip()
        if text.lstrip("+-").isdigit():
            return int(text)
    return None


def _coerce_tier_flag(raw: Any, default: bool) -> bool | None:
    """Строгая ось enabled/available: ``None`` = невалидное значение."""
    if raw is _MISSING or raw is None:
        return default
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int) and raw in (0, 1):
        return bool(raw)
    if isinstance(raw, str):
        value = raw.strip().lower()
        if value in {"1", "true", "on", "yes", "вкл", "да"}:
            return True
        if value in {"0", "false", "off", "no", "выкл", "нет"}:
            return False
    return None


def _stable_tier_id(product_key: str, action_key: str | None,
                    duration_seconds: int | None, occurrence: int) -> str:
    """Детерминированный id для legacy-строки без ``tier_id``.

    Зависит только от продукта/действия, срока и номера повтора одинакового
    срока: повторный прогон чтения/миграции даёт тот же id, переименование,
    смена цены и порядка его не меняют.
    """
    duration = "indefinite" if duration_seconds is None else int(duration_seconds)
    seed = f"{product_key}:{action_key or '-'}:{duration}:{int(occurrence)}"
    return "t" + hashlib.sha1(seed.encode("utf-8")).hexdigest()[:12]


def _neutral_tier_name(order: int) -> str:
    return f"Тариф {int(order) + 1}"


def _tier_rows(raw: Any) -> list[Any] | None:
    if isinstance(raw, str):
        value = raw.strip()
        if not value:
            return None
        try:
            raw = json.loads(value)
        except (TypeError, ValueError):
            return None
    if isinstance(raw, Mapping):
        rows: list[Any] = []
        for duration, value in raw.items():
            if isinstance(value, Mapping):
                row = dict(value)
                row.setdefault("duration_seconds", duration)
                rows.append(row)
            else:
                rows.append({"duration_seconds": duration,
                             "price_xtr": value})
        return rows
    if isinstance(raw, (list, tuple)):
        return list(raw)
    return None


def canonicalize_tiers(raw: Any, *, product_key: str = "",
                       action_key: str | None = None
                       ) -> tuple[PriceState, tuple[PriceTier, ...]]:
    """Единственный парсер тарифов (storage -> canonical ``PriceTier``).

    Формат — список объектов; принимается историческое отображение
    ``{duration: price}``. Повторяющийся срок допустим (уникальность — по
    ``tier_id``), отсутствующий id выводится детерминированно.
    """
    if raw is _MISSING or raw is None:
        return PriceState.MISSING, ()
    rows = _tier_rows(raw)
    if rows is None:
        return PriceState.INVALID, ()
    if not rows:
        return PriceState.INVALID, ()
    parsed: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    occurrence_by_duration: dict[Any, int] = {}
    any_explicit_order = False
    indefinite_supported = False
    try:
        key_obj = (product_key if isinstance(product_key, ProductKey)
                   else ProductKey(str(product_key)))
        indefinite_supported = action_supports_indefinite(
            PRODUCT_SPECS.get(key_obj), action_key)
    except (TypeError, ValueError):
        indefinite_supported = False
    for index, row in enumerate(rows):
        if not isinstance(row, Mapping):
            return PriceState.INVALID, ()
        # Only an explicit boolean (or the strict 0/1 integer legacy form)
        # decides indefinite. Truthy strings such as "false"/"0" are invalid,
        # never an accidental unbounded term.
        raw_indef = row.get("indefinite", _MISSING)
        explicit_finite = raw_indef is False
        if raw_indef is _MISSING or raw_indef is None or raw_indef is False:
            indefinite = False
        elif raw_indef is True:
            indefinite = True
        elif isinstance(raw_indef, int) and not isinstance(raw_indef, bool) \
                and raw_indef in (0, 1):
            indefinite = bool(raw_indef)
        else:
            return PriceState.INVALID, ()
        raw_duration = row.get("duration_seconds", _MISSING)
        explicit_empty_duration = (
            "duration_seconds" in row
            and (raw_duration is None
                 or (isinstance(raw_duration, str)
                     and not raw_duration.strip())))
        duration: int | None
        if indefinite:
            duration = None
        elif explicit_empty_duration:
            # §7: an explicitly empty duration is indefinite when the
            # capability can persist it and no explicit finite choice was
            # made. A missing key or explicit indefinite:false is NOT
            # indefinite.
            if not indefinite_supported or explicit_finite:
                return PriceState.INVALID, ()
            indefinite = True
            duration = None
        else:
            duration = _coerce_int(raw_duration)
            if duration is None or duration <= 0:
                return PriceState.INVALID, ()
        # ``inherit`` в effective-view — индикатор источника, а не значение
        # для записи: локальная строка всегда конкретна. Ключ игнорируется,
        # чтобы подготовленный WEB-редактор мог сохранить показанный список.
        #
        # Owner semantics 2026-12-06 (§6): an explicitly present empty price on
        # a tier means free. A *missing* key in a partial request is not free;
        # an invalid value is not free. The editor always sends the key.
        if "price_xtr" not in row:
            return PriceState.INVALID, ()
        raw_price_value = row.get("price_xtr")
        if raw_price_value is None or (
                isinstance(raw_price_value, str)
                and not raw_price_value.strip()):
            state, price = PriceState.CONFIGURED, 0
        else:
            state, price = _read_price(raw_price_value)
        if state is not PriceState.CONFIGURED or price is None:
            return PriceState.INVALID, ()
        raw_name = row.get("name")
        raw_label = row.get("label")
        if raw_name is not None and not isinstance(raw_name, str):
            return PriceState.INVALID, ()
        if raw_label is not None and not isinstance(raw_label, str):
            return PriceState.INVALID, ()
        description = row.get("description")
        if description is not None and not isinstance(description, str):
            return PriceState.INVALID, ()
        enabled = _coerce_tier_flag(row.get("enabled"), True)
        available = _coerce_tier_flag(row.get("available"), True)
        if enabled is None or available is None:
            return PriceState.INVALID, ()
        order_raw = row.get("order")
        explicit_order = _coerce_int(order_raw)
        if explicit_order is not None:
            any_explicit_order = True
        duration_key = "indefinite" if duration is None else duration
        occurrence = occurrence_by_duration.get(duration_key, 0)
        occurrence_by_duration[duration_key] = occurrence + 1
        tier_id_raw = row.get("tier_id")
        alias_id_raw = row.get("id")
        for candidate in (tier_id_raw, alias_id_raw):
            if candidate is not None and not isinstance(candidate, str):
                return PriceState.INVALID, ()
        tier_id = (tier_id_raw or "").strip()
        alias_id = (alias_id_raw or "").strip()
        if tier_id and alias_id and tier_id != alias_id:
            # Two contradictory stable ids for one row cannot be resolved
            # without guessing; fail closed instead of renaming a tariff.
            return PriceState.INVALID, ()
        if not tier_id:
            tier_id = alias_id
        if not tier_id:
            tier_id = _stable_tier_id(product_key, action_key, duration,
                                      occurrence)
        if tier_id in seen_ids:
            return PriceState.INVALID, ()
        seen_ids.add(tier_id)
        name = ((raw_name or "").strip() or (raw_label or "").strip())
        label = ((raw_label or "").strip() or name)
        parsed.append({
            "tier_id": tier_id,
            "duration_seconds": duration,
            "price_xtr": int(price),
            "name": name,
            "label": label,
            "description": (description or "").strip(),
            "order_explicit": explicit_order,
            "sort_index": index,
            "indefinite": indefinite,
            "available": bool(available),
            "enabled": bool(enabled),
        })
    # Явный ``order`` задаёт порядок; иначе сохраняем прежнюю сортировку по
    # сроку (indefinite в конце), чтобы апгрейд кода не менял витрину.
    def _sort_key(item: dict[str, Any]) -> tuple[int, int, int, int]:
        if any_explicit_order:
            order = (item["order_explicit"] if item["order_explicit"]
                     is not None else item["sort_index"])
            return (0, int(order), item["sort_index"], 0)
        duration = item["duration_seconds"]
        return (0, 0 if duration is not None else 1,
                int(duration) if duration is not None else 0,
                item["sort_index"])
    parsed.sort(key=_sort_key)
    tiers: list[PriceTier] = []
    for position, item in enumerate(parsed):
        name = item["name"] or _neutral_tier_name(position)
        label = item["label"] or name
        tiers.append(PriceTier(
            duration_seconds=item["duration_seconds"],
            price_xtr=item["price_xtr"],
            label=label,
            tier_id=item["tier_id"],
            name=name,
            description=item["description"],
            order=(item["order_explicit"] if item["order_explicit"]
                   is not None else position),
            indefinite=item["indefinite"],
            available=item["available"],
            enabled=item["enabled"],
        ))
    return PriceState.CONFIGURED, tuple(tiers)


def _read_tiers(raw: Any, *, product_key: str = "",
                action_key: str | None = None
                ) -> tuple[PriceState, tuple[PriceTier, ...]]:
    """Читает ``shop.products.<key>.tiers`` (совместимый адаптер)."""
    return canonicalize_tiers(raw, product_key=product_key,
                              action_key=action_key)


def normalize_target_params(target: Any, *, chat_id: int | None) -> dict | None:
    """Возвращает типизированные params цели или None, если цель не задана.

    Контракт grants для sensitive-kind требует непустой ``scope["params"]``.
    Принимаются только JSON-примитивы (int/str/bool/None) с строковыми
    ключами; ``chat_id``, если указан, обязан совпадать с контекстом, чтобы
    нельзя было продать действие для чужого чата. Семантику конкретного
    действия (``action``/``message_id``/``user_id``) задаёт UI-срез; здесь
    фиксируется только безопасная типизированная форма.
    """
    if not isinstance(target, Mapping) or not target:
        return None
    params: dict[str, Any] = {}
    for raw_key, value in target.items():
        key = str(raw_key or "").strip()
        if not key or len(key) > 64:
            return None
        if isinstance(value, bool) or value is None:
            params[key] = value
            continue
        if isinstance(value, int):
            params[key] = int(value)
            continue
        if isinstance(value, str):
            text = value.strip()
            if not text or len(text) > 256:
                return None
            params[key] = text
            continue
        return None
    if not params:
        return None
    claimed_chat = params.get("chat_id")
    if claimed_chat is not None:
        if not isinstance(claimed_chat, int) or isinstance(claimed_chat, bool):
            return None
        if chat_id is None or int(claimed_chat) != int(chat_id):
            return None
    return params


def normalize_image_target(target: Any, *, chat_id: int | None) -> dict | None:
    """Типизированная цель товара «генерация изображения».

    В отличие от moderation/vote здесь нет семантики санкции; нужен только
    серверно-подтверждённый текст запроса и необязательный reply-target.
    Длина prompt НЕ обрезается искусственной квотой: реальные ограничения
    провайдера применяет существующий ``image_generation`` (trim/retry).
    ``chat_id``, если указан, обязан совпадать с контекстом — нельзя
    сгенерировать картинку в чужой чат.
    """
    if not isinstance(target, Mapping) or not target:
        return None
    prompt = target.get("prompt")
    if not isinstance(prompt, str):
        return None
    prompt = prompt.strip()
    if len(prompt) < MIN_IMAGE_PROMPT_CHARS:
        return None
    result: dict[str, Any] = {"prompt": prompt}
    reply = target.get("reply_to_message_id")
    if isinstance(reply, int) and not isinstance(reply, bool) and reply > 0:
        result["reply_to_message_id"] = int(reply)
    origin = target.get("origin_request_id")
    if isinstance(origin, str):
        token = origin.strip()
        if token and len(token) <= 256:
            result["origin_request_id"] = token
    claimed_chat = target.get("chat_id")
    if claimed_chat is not None:
        if not isinstance(claimed_chat, int) or isinstance(claimed_chat, bool):
            return None
        if chat_id is None or int(claimed_chat) != int(chat_id):
            return None
    return result


def normalize_product_payload(target: Any, *, chat_id: int | None) -> dict | None:
    """Типизированный payload для товаров без grant-санкции.

    Панель/исполнительные lanes передают пользовательский ввод (описание
    поручения/личности, типизированный план, MediaRef/file_id для аватара).
    Контракт сохраняет его в immutable ``quote.terms["payload"]`` без обрезки
    текста искусственной квотой (план валидирует уже существующий движок
    директив, а не второй планировщик). Принимаются только строковые
    примитивы, безопасные JSON-структуры плана и целые id; ``chat_id``, если
    указан, обязан совпадать с контекстом.
    """
    from collections.abc import Mapping as MappingABC

    if not isinstance(target, Mapping) or not target:
        return None
    result: dict[str, Any] = {}
    # Свободный текст: первый непустой алиас фиксируется как ``text``.
    # Avatar carries only a server-side media reference; personality/task
    # require text and are checked explicitly by the caller.
    for key in ("text", "source_text", "core_text", "description", "prompt"):
        value = target.get(key)
        if isinstance(value, str) and value.strip():
            result["text"] = value
            break
    for key in ("file_id", "asset_id", "mime_type"):
        value = target.get(key)
        if value is None:
            continue
        if not isinstance(value, str):
            return None
        text = value.strip()
        if not text:
            return None
        result[key] = text
    media_ref = target.get("media_ref")
    if media_ref is not None:
        # Avatar panel sends a MediaRef mapping (or a dataclass with
        # ``as_dict``); plain strings are still accepted for compatibility.
        if isinstance(media_ref, str):
            if not media_ref.strip():
                return None
            result["media_ref"] = media_ref.strip()
        elif isinstance(media_ref, MappingABC) and media_ref:
            result["media_ref"] = dict(media_ref)
        elif callable(getattr(media_ref, "as_dict", None)):
            result["media_ref"] = dict(media_ref.as_dict())
        else:
            return None
    # Avatar source provenance (kept verbatim so the executor's restart/
    # restore audit sees the real origin and message, not a default).
    origin = target.get("origin")
    if origin is not None:
        if not isinstance(origin, str) or not origin.strip():
            return None
        result["origin"] = origin.strip()
    message_id = target.get("message_id")
    if message_id is not None:
        if isinstance(message_id, bool) or not isinstance(message_id, int) \
                or message_id <= 0:
            return None
        result["message_id"] = int(message_id)
    thread_id = target.get("thread_id")
    if thread_id is not None:
        if isinstance(thread_id, bool) or not isinstance(thread_id, int) \
                or thread_id <= 0:
            return None
        result["thread_id"] = int(thread_id)
    # Public durable media refs attached to a task checkout must survive quote
    # normalization (otherwise media_refs vanish after the first quote). Only
    # public fields are copied; raw Telegram file ids are never persisted.
    media_refs = target.get("media_refs")
    if media_refs is not None:
        if not isinstance(media_refs, (list, tuple)):
            return None
        clean_refs: list[dict[str, Any]] = []
        for item in media_refs:
            if not isinstance(item, MappingABC):
                return None
            pub: dict[str, Any] = {}
            for key in ("asset_id", "kind", "mime", "filename", "source",
                        "sha256"):
                value = item.get(key)
                if value is None:
                    continue
                if not isinstance(value, str) or not value.strip():
                    return None
                pub[key] = value.strip()
            if not pub.get("asset_id"):
                return None
            for key in ("message_id", "bytes"):
                value = item.get(key)
                if value is None:
                    continue
                if isinstance(value, bool) or not isinstance(value, int):
                    return None
                pub[key] = int(value)
            stored = item.get("stored")
            if stored is not None:
                if not isinstance(stored, bool):
                    return None
                pub["stored"] = stored
            clean_refs.append(pub)
        if clean_refs:
            result["media_refs"] = clean_refs
    # A typed execution plan is accepted as produced by the existing
    # LLM/action runtime; the durable directive engine validates its shape.
    for key in ("plan", "steps", "trigger", "limits", "targets",
                "starts_at", "expires_at", "preview", "addressed_user_id",
                "rules"):
        if key in target:
            result[key] = target[key]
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


def _validate_duration(spec: ProductSpec, duration_seconds: Any) -> int:
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, int):
        raise InvalidDuration(spec.key.value, duration_seconds,
                              spec.min_duration_seconds, spec.max_duration_seconds)
    # A product with a meaningful default term cannot have a zero-length term.
    # Products whose duration is inapplicable (task/image, default 0) keep 0.
    if duration_seconds == 0 and spec.default_duration_seconds > 0:
        raise InvalidDuration(spec.key.value, duration_seconds,
                              spec.min_duration_seconds, spec.max_duration_seconds)
    if duration_seconds < spec.min_duration_seconds:
        raise InvalidDuration(spec.key.value, duration_seconds,
                              spec.min_duration_seconds, spec.max_duration_seconds)
    # ``max_duration_seconds`` stays the per-sub-interval platform cap; a
    # renewable product bounds the whole logical term by ``max_term_seconds``
    # instead. Both are real bounds, never silent clamps.
    logical_ceiling = (spec.max_term_seconds
                       if spec.max_term_seconds is not None
                       else spec.max_duration_seconds)
    if logical_ceiling is not None and duration_seconds > logical_ceiling:
        raise InvalidDuration(spec.key.value, duration_seconds,
                              spec.min_duration_seconds, logical_ceiling)
    if not duration_is_representable(duration_seconds):
        # A 10**19-second term would pass ``build_quote`` and only explode in
        # SQLite ``action_grants`` after payment. Reject it before any charge.
        raise InvalidDuration(spec.key.value, duration_seconds,
                              spec.min_duration_seconds, spec.max_duration_seconds)
    return duration_seconds


def _parse_mode(raw: Any) -> tuple[PricingMode | None, bool]:
    if isinstance(raw, PricingMode):
        return raw, False
    if raw is None or raw is _MISSING:
        return None, False
    text = str(raw).strip().lower()
    if not text:
        return None, False
    try:
        return PricingMode(text), False
    except ValueError:
        return None, True


def owner_bypass_authorized(offer: Offer | None) -> bool:
    """One server-side owner-free contract for every commercial surface.

    ``ADMIN_BYPASS`` is only ever put on an offer after the trusted identity
    canon resolved a global owner/authorized role and the public price is a
    valid configured one (or an explicit administrative run is executing).
    It waives *payment* only; execution and prerequisite checks still apply.
    """
    if offer is None:
        return False
    options = getattr(offer, "authorization_options", ()) or ()
    return AuthorizationSource.ADMIN_BYPASS in tuple(options)


@dataclass(frozen=True)
class _PaymentState:
    shop_mode: str
    layer_mode: str | None
    layer_source: ConfigSource | None
    issue: str | None = None
    override: str = PAYMENT_MODE_INHERIT
    effective_mode: str = PAYMENT_MODE_PAID


class ShopCatalog:
    """Единственный источник effective-настроек, цен и доступности.

    Scope обязателен: production получает каталог только из
    ``ShopConfigResolver``. ``allow_unscoped`` — тестовый адаптер, не env.
    """

    def __init__(self, *, scope: ShopScope | None = None,
                 settings: SettingsSource | None = None,
                 specs: Mapping[ProductKey, ProductSpec] | None = None,
                 allow_unscoped: bool = False):
        if scope is None:
            if not allow_unscoped and not isinstance(settings, MappingSettings):
                raise UnscopedShopCatalogError(
                    "ShopCatalog requires an explicit ShopScope; use "
                    "ShopConfigResolver")
            scope = ShopScope(chat_id=None, root={}, updated_at=None,
                              available=True, source="global",
                              migration_state=None)
            enforce_commerce_scope = False
        else:
            if not isinstance(scope, ShopScope):
                raise UnscopedShopCatalogError("scope must be a ShopScope")
            enforce_commerce_scope = True
        self._scope = scope
        self._enforce_commerce_scope = enforce_commerce_scope
        self._settings: SettingsSource = settings or HotSettingsSource()
        self._specs = dict(specs or PRODUCT_SPECS)

    @property
    def scope(self) -> ShopScope:
        return self._scope

    def preview_with(self, items: Sequence[tuple[str, Any, str]],
                     removed: frozenset[str] = frozenset()) -> "ShopCatalog":
        """Catalog with pending commercial writes applied, without storing them.

        ``items`` is the same ``(key, value, category)`` unit the admin write
        path persists. Chat scope overlays the local overrides; global scope
        overlays the settings source. Used to reject a save whose *effective*
        configuration silently disables an action.
        """
        values = {key: value for key, value, _cat in items}
        scope = self._scope
        settings: SettingsSource = self._settings
        if scope.chat_id is None:
            settings = _OverlaySettings(
                self._settings, values, frozenset(removed))
        else:
            overrides = dict(scope.overrides)
            overrides.update(values)
            for key in removed:
                overrides.pop(key, None)
            scope = _dc_replace(scope, root={"overrides": overrides})
        # Always an explicit, already-scoped clone of this catalog (never the
        # unscoped production path); ``__class__`` keeps subclasses working.
        return self.__class__(scope=scope, settings=settings,
                              specs=self._specs)

    # --- scope-aware raw reads -----------------------------------------
    def _overrides(self) -> Mapping[str, Any]:
        return self._scope.overrides

    def _local(self, key: str) -> tuple[bool, Any]:
        overrides = self._overrides()
        if key in overrides:
            return True, overrides.get(key)
        return False, None

    def _global(self, key: str, default: Any = None) -> Any:
        try:
            return self._settings.get(key, default)
        except Exception as exc:      # noqa: BLE001 — distinguish read failure
            raise _SettingsReadError(
                f"shop settings read failed: {key}") from exc

    def _raw(self, key: str, default: Any = None) -> Any:
        present, value = self._local(key)
        return value if present else self._global(key, default)

    def _level_get(self, source: ConfigSource, key: str,
                   default: Any = None) -> Any:
        if source in (ConfigSource.CHAT_ACTION, ConfigSource.CHAT_PRODUCT):
            present, value = self._local(key)
            return value if present else _MISSING
        return self._global(key, default)

    def _migration_applied(self) -> bool:
        if self._scope.migration_state is not None:
            return self._scope.migration_applied
        raw = self._global(MIGRATION_MARKER_KEY, None)
        parsed = parse_migration_marker(raw)
        return bool(parsed and str(parsed.get("state") or "")
                    in MIGRATION_APPLIED_STATES)

    # --- payment-mode layer (owner 2026-12-16) -------------------------
    @staticmethod
    def _parse_payment_token(raw: Any) -> str | None:
        if raw is None or raw is _MISSING:
            return None
        if not isinstance(raw, str):
            return None
        value = raw.strip().lower()
        return value or None

    def _global_effective_legacy_mode(self, spec: ProductSpec) -> str:
        """Effective global saved pricing regime without a payment-mode layer.

        After the applied migration an absent ``pricing_mode`` is the explicit
        default-free regime; stale legacy price/tiers keys are not a runtime
        paid source.  Before migration the historical keys still determine
        paid vs free for the editor/legacy precedence.
        """
        mode_key = f"shop.products.{spec.key.value}.pricing_mode"
        raw_mode = self._global(mode_key, _MISSING)
        token = self._parse_payment_token(raw_mode)
        if (raw_mode not in (_MISSING, None, "")
                and not (isinstance(raw_mode, str)
                         and not raw_mode.strip())
                and token is None):
            # Present non-string/unparseable mode is corrupt, never absent.
            return PAYMENT_MODE_PAID
        if token == "free":
            # A product-level free marker does not override a more specific
            # canonical action rule that actually carries a positive tariff.
            if (spec.key is ProductKey.MODERATION
                    and self._global_action_rule_overrides_product_free(spec)):
                return PAYMENT_MODE_PAID
            return PAYMENT_MODE_FREE
        if token == "fixed":
            # Explicit fixed 0/NULL means free, matching the project 0 rule.
            raw = self._global(spec.price_setting_key, _MISSING)
            state, value = _read_price(raw)
            if state is PriceState.CONFIGURED and int(value or 0) == 0:
                return PAYMENT_MODE_FREE
            return PAYMENT_MODE_PAID
        if token in ("tiers", "free_upto", "disabled"):
            return PAYMENT_MODE_PAID
        if token is not None:
            # Invalid legacy mode is a configuration error, never free.
            return PAYMENT_MODE_PAID
        if self._migration_applied():
            # _product_mode resolves DEFAULT_FREE; legacy keys are ignored,
            # but an explicit inherited positive tariff still applies.
            return (PAYMENT_MODE_PAID
                    if self._global_has_positive_applicable_price(spec)
                    else PAYMENT_MODE_FREE)
        tier_state, tiers = _read_tiers(
            self._global(spec.tiers_setting_key, _MISSING),
            product_key=spec.key.value)
        if tier_state is PriceState.INVALID:
            return PAYMENT_MODE_PAID
        if tier_state is PriceState.CONFIGURED and tiers:
            return PAYMENT_MODE_PAID
        price_keys = [spec.price_setting_key]
        if spec.key is ProductKey.IMAGE_GENERATION:
            price_keys.insert(0, "billing.image_pack_price_xtr")
        for key in price_keys:
            raw = self._global(key, _MISSING)
            if raw in (_MISSING, None, ""):
                continue
            state, value = _read_price(raw)
            if state is PriceState.INVALID:
                return PAYMENT_MODE_PAID
            if state is PriceState.CONFIGURED:
                return (PAYMENT_MODE_FREE if int(value or 0) == 0
                        else PAYMENT_MODE_PAID)
        # Pre-migration absent legacy keys resolved to the legacy free default.
        return PAYMENT_MODE_FREE

    @staticmethod
    def _product_price_keys(spec: ProductSpec) -> tuple[str, ...]:
        keys = [spec.price_setting_key]
        if spec.key is ProductKey.IMAGE_GENERATION:
            keys.insert(0, "billing.image_pack_price_xtr")
        return tuple(keys)

    def _global_action_rule_overrides_product_free(
            self, spec: ProductSpec) -> bool:
        """Whether a canonical global action rule carries a positive price.

        Used only for the inherited payment-mode regime when a legacy global
        product ``pricing_mode=free`` marker coexists with action-level rules.
        Action-level rules are resolved before the product fallback; their
        inherited paid regime must match a chat's explicit ``inherit``.
        """
        if spec.key is not ProductKey.MODERATION:
            return False
        for action in MODERATION_ONESHOT_ACTIONS:
            token = self._parse_payment_token(
                self._global(moderation_mode_key(action), _MISSING))
            if token in ("free", "disabled", "inherit"):
                continue
            if token not in (None, "fixed", "tiers", "free_upto"):
                continue
            state, price = _read_price(
                self._global(moderation_price_key(action), _MISSING))
            if state is PriceState.CONFIGURED and int(price or 0) > 0:
                return True
        grid_state, tiers = _read_tiers(
            self._global(spec.tiers_setting_key, _MISSING),
            product_key=spec.key.value)
        grid_positive = bool(
            grid_state is PriceState.CONFIGURED and any(
                t.price_xtr is not None and int(t.price_xtr or 0) > 0
                for t in tiers))
        if not grid_positive:
            return False
        for action in MODERATION_DURATION_ACTIONS:
            token = self._parse_payment_token(
                self._global(moderation_mode_key(action), _MISSING))
            if token in ("tiers", "free_upto"):
                return True
        return False

    def _global_has_positive_applicable_price(self, spec: ProductSpec) -> bool:
        """Whether global scope has a genuinely positive *applicable* tariff.

        Used to distinguish an inherited paid tariff from the default-free
        legacy regime after the migration.  A non-moderation product without
        an explicit pricing_mode is default-free: its stale legacy price/tiers
        are not a runtime source.  A one-shot moderation action never uses the
        duration grid; only a canonical action price applies.  Corrupt values
        stay INVALID in the resolver and are never treated as positive here.
        """
        if spec.key is not ProductKey.MODERATION:
            # After the applied migration an absent product pricing_mode is
            # the documented default-free regime; stale legacy keys are not a
            # runtime paid source (see _global_effective_legacy_mode).
            return False
        for action in MODERATION_ONESHOT_ACTIONS:
            mode_raw = self._global(moderation_mode_key(action), _MISSING)
            token = self._parse_payment_token(mode_raw)
            if token in ("free", "disabled", "inherit"):
                continue
            if token not in (None, "fixed", "tiers", "free_upto"):
                continue
            state, price = _read_price(
                self._global(moderation_price_key(action), _MISSING))
            if state is PriceState.CONFIGURED and int(price or 0) > 0:
                return True
        grid_state, tiers = _read_tiers(
            self._global(spec.tiers_setting_key, _MISSING),
            product_key=spec.key.value)
        grid_positive = bool(
            grid_state is PriceState.CONFIGURED and any(
                t.price_xtr is not None and int(t.price_xtr or 0) > 0
                for t in tiers))
        if not grid_positive:
            return False
        for action in MODERATION_DURATION_ACTIONS:
            mode_raw = self._global(moderation_mode_key(action), _MISSING)
            token = self._parse_payment_token(mode_raw)
            if token in ("free", "disabled", "inherit", "fixed"):
                continue
            if token in (None, "", "tiers", "free_upto"):
                return True
        return False

    def _global_legacy_payment_override(self, spec: ProductSpec) -> str:
        """Legacy editor/payment regime read from global pricing keys."""
        return self._global_effective_legacy_mode(spec)

    def _local_payment_mode_explicit(self, spec: ProductSpec) -> bool:
        """True when the chat has a newer explicit payment_mode decision."""
        key = spec.payment_mode_setting_key
        present, raw = self._local(key)
        if not present or raw in (None, ""):
            return False
        token = self._parse_payment_token(raw)
        return token in (PAYMENT_MODE_INHERIT, PAYMENT_MODE_FREE,
                         PAYMENT_MODE_PAID)

    @staticmethod
    def _raw_is_explicit_zero(raw: Any) -> bool:
        if raw is None or raw is _MISSING:
            return raw is None
        if isinstance(raw, str) and not raw.strip():
            return True
        state, value = _read_price(raw)
        return state is PriceState.CONFIGURED and int(value or 0) == 0

    def _local_product_legacy_free(self, spec: ProductSpec) -> bool:
        """Explicit legacy local free marker/zero of the product unit.

        A newer explicit chat payment_mode (free/paid/inherit) supersedes the
        historical marker. A duration grid is never treated as a one-shot
        price; an explicit product free mode still makes the product free.
        """
        if self._local_payment_mode_explicit(spec):
            return False
        mode_key = f"shop.products.{spec.key.value}.pricing_mode"
        mode_present, mode_raw = self._local(mode_key)
        token = (self._parse_payment_token(mode_raw)
                 if mode_present else None)
        if token == "free":
            return True
        if token == "inherit":
            return False
        if token in ("tiers", "free_upto", "disabled"):
            return False
        if token not in (None, "fixed"):
            return False
        price_present = False
        price_raw: Any = _MISSING
        for key in self._product_price_keys(spec):
            present, raw = self._local(key)
            if present:
                price_present = True
                price_raw = raw
                break
        if mode_present and token == "fixed":
            if not price_present:
                return False
            return self._raw_is_explicit_zero(price_raw)
        if mode_present and token is None and mode_raw not in (None, ""):
            return False
        # No explicit mode: only an explicit saved local zero/NULL price
        # without an active shared duration grid is a legacy free marker.
        if not price_present or not self._raw_is_explicit_zero(price_raw):
            return False
        grid_state, _tiers = self._shared_grid(spec)
        return grid_state is not PriceState.CONFIGURED

    def _global_product_legacy_free(self, spec: ProductSpec) -> bool:
        """Explicit legacy global product free marker/zero."""
        pm_raw = self._global(spec.payment_mode_setting_key, _MISSING)
        pm_token = self._parse_payment_token(pm_raw)
        if pm_token in (PAYMENT_MODE_PAID, PAYMENT_MODE_INHERIT):
            return False
        mode_key = f"shop.products.{spec.key.value}.pricing_mode"
        mode_raw = self._global(mode_key, _MISSING)
        token = self._parse_payment_token(mode_raw)
        if token == "free":
            return True
        if token == "inherit":
            return False
        if token in ("tiers", "free_upto", "disabled"):
            return False
        if token not in (None, "fixed"):
            return False
        price_present = False
        price_raw: Any = _MISSING
        for key in self._product_price_keys(spec):
            present, raw = self._present(ConfigSource.GLOBAL_PRODUCT, key)
            if present:
                price_present = True
                price_raw = raw
                break
        if mode_raw not in (_MISSING, None, "") and token == "fixed":
            if not price_present:
                return False
            return self._raw_is_explicit_zero(price_raw)
        if mode_raw not in (_MISSING, None, "") and token is None:
            return False
        if not price_present or not self._raw_is_explicit_zero(price_raw):
            return False
        grid_state, _tiers = _read_tiers(
            self._global(spec.tiers_setting_key, _MISSING),
            product_key=spec.key.value)
        return grid_state is not PriceState.CONFIGURED

    def _legacy_payment_override(self, spec: ProductSpec) -> str:
        """Editor mode for a scope that only has the historical pricing keys.

        ``pricing_mode=free`` (old UI) or an explicit legacy 0 price means the
        service is free; a concrete paid shape means paid.  A chat without any
        local pricing keys inherits the global service mode.  After the applied
        migration legacy price/tiers keys without an explicit local mode are
        not a runtime pricing source.
        """
        if self._scope.chat_id is not None:
            local_mode_key = f"shop.products.{spec.key.value}.pricing_mode"
            local_present, local_raw = self._local(local_mode_key)
            token = (self._parse_payment_token(local_raw)
                     if local_present else None)
            if token == "free":
                return PAYMENT_MODE_FREE
            if token == "fixed":
                price_present, price_raw = self._local(
                    spec.price_setting_key)
                if price_present:
                    p_state, p_val = _read_price(price_raw)
                    if p_state is PriceState.CONFIGURED \
                            and int(p_val or 0) == 0:
                        return PAYMENT_MODE_FREE
                return PAYMENT_MODE_PAID
            if token in ("tiers", "free_upto", "disabled"):
                return PAYMENT_MODE_PAID
            if token == PAYMENT_MODE_INHERIT:
                return PAYMENT_MODE_INHERIT
            if (local_present and local_raw not in (None, "")
                    and not (isinstance(local_raw, str)
                             and not local_raw.strip())):
                # Invalid stored local mode (bad token or non-string) is a
                # configuration error, never the inherited free default.
                return PAYMENT_MODE_PAID
            if self._migration_applied():
                # No explicit chat pricing mode: migrated/default or global.
                return PAYMENT_MODE_INHERIT
            tier_present, tier_raw = self._local(spec.tiers_setting_key)
            if tier_present and tier_raw not in (None, "", []):
                tier_state, tiers = _read_tiers(
                    tier_raw, product_key=spec.key.value)
                if tier_state is PriceState.INVALID or (
                        tier_state is PriceState.CONFIGURED and tiers):
                    return PAYMENT_MODE_PAID
            price_present, price_raw = self._local(spec.price_setting_key)
            if price_present and price_raw not in (None, ""):
                p_state, p_val = _read_price(price_raw)
                if p_state is PriceState.CONFIGURED:
                    return (PAYMENT_MODE_FREE if int(p_val or 0) == 0
                            else PAYMENT_MODE_PAID)
                if p_state is PriceState.INVALID:
                    return PAYMENT_MODE_PAID
            extra_keys: list[str] = []
            if spec.key is ProductKey.IMAGE_GENERATION:
                extra_keys.append("billing.image_pack_price_xtr")
            if spec.key is ProductKey.MODERATION:
                for action in MODERATION_ACTION_POLICIES:
                    extra_keys.extend([
                        moderation_mode_key(action),
                        moderation_price_key(action),
                        moderation_free_upto_key(action),
                    ])
            if any(key in self._overrides() for key in extra_keys):
                return PAYMENT_MODE_PAID
            if token is None and any(key in self._overrides() for key in (
                    local_mode_key, spec.price_setting_key,
                    spec.tiers_setting_key)):
                return PAYMENT_MODE_PAID
            return PAYMENT_MODE_INHERIT
        return self._global_legacy_payment_override(spec)

    def _payment_state(self, spec: ProductSpec) -> _PaymentState:
        """Resolve the new payment-mode layer without touching saved tariffs.

        Precedence:
          1. global ``shop.payment_mode=free`` (whole shop free);
          2. explicit chat service mode (free/paid/inherit);
          3. explicit global service ``payment_mode`` (free/paid);
          4. saved legacy/default pricing, handled by the normal resolver
             when no new mode layer applies.

        An explicit chat ``inherit`` follows the global service mode (or the
        actual global legacy/default regime) and ignores a conflicting legacy
        local mode marker; saved tariffs stay untouched and are reused when the
        effective mode is paid.  A scope with no new layer is not forced into
        a paid recovery: the resolver's default-free/legacy shape remains
        authoritative.
        """
        raw_shop = self._global(GLOBAL_PAYMENT_MODE_KEY, _MISSING)
        shop_mode = GLOBAL_PAYMENT_MODE_SERVICES
        if raw_shop not in (_MISSING, None, ""):
            token = self._parse_payment_token(raw_shop)
            if token not in (GLOBAL_PAYMENT_MODE_SERVICES,
                             GLOBAL_PAYMENT_MODE_FREE):
                return _PaymentState(
                    shop_mode=GLOBAL_PAYMENT_MODE_SERVICES,
                    layer_mode=None, layer_source=None,
                    issue="invalid_payment_mode",
                    override="", effective_mode=PAYMENT_MODE_PAID)
            shop_mode = token

        pay_key = spec.payment_mode_setting_key
        local_present, local_raw = self._local(pay_key)
        local_val: str | None = None
        if local_present and local_raw not in (None, ""):
            token = self._parse_payment_token(local_raw)
            if token not in (PAYMENT_MODE_INHERIT, PAYMENT_MODE_FREE,
                             PAYMENT_MODE_PAID):
                return _PaymentState(
                    shop_mode=shop_mode, layer_mode=None,
                    layer_source=None, issue="invalid_payment_mode",
                    override=PAYMENT_MODE_INHERIT,
                    effective_mode=PAYMENT_MODE_PAID)
            local_val = token

        global_raw = self._global(pay_key, _MISSING)
        global_val: str | None = None
        if global_raw not in (_MISSING, None, ""):
            token = self._parse_payment_token(global_raw)
            if token not in (PAYMENT_MODE_FREE, PAYMENT_MODE_PAID):
                return _PaymentState(
                    shop_mode=shop_mode, layer_mode=None,
                    layer_source=None, issue="invalid_payment_mode",
                    override=PAYMENT_MODE_INHERIT,
                    effective_mode=PAYMENT_MODE_PAID)
            global_val = token

        if self._scope.chat_id is not None:
            if local_val is not None:
                override = local_val
            elif global_val is not None or shop_mode == GLOBAL_PAYMENT_MODE_FREE:
                override = PAYMENT_MODE_INHERIT
            else:
                override = self._legacy_payment_override(spec)
        else:
            if global_val is not None:
                override = global_val
            else:
                # Global shop free is a master override, not the service's
                # own saved payment selection. Keep exposing the service
                # layer so editing its saved price never silently freezes a
                # service-level free marker into the config.
                override = self._global_effective_legacy_mode(spec)

        if shop_mode == GLOBAL_PAYMENT_MODE_FREE:
            return _PaymentState(
                shop_mode=shop_mode, layer_mode=PAYMENT_MODE_FREE,
                layer_source=ConfigSource.GLOBAL_SHOP_FREE,
                override=override, effective_mode=PAYMENT_MODE_FREE)

        layer_mode: str | None = None
        layer_source: ConfigSource | None = None
        if self._scope.chat_id is not None:
            if local_val in (PAYMENT_MODE_FREE, PAYMENT_MODE_PAID):
                layer_mode = local_val
                layer_source = ConfigSource.CHAT_PAYMENT_MODE
            elif local_val == PAYMENT_MODE_INHERIT:
                if global_val in (PAYMENT_MODE_FREE, PAYMENT_MODE_PAID):
                    layer_mode = global_val
                    layer_source = ConfigSource.GLOBAL_PAYMENT_MODE
                else:
                    layer_mode = self._global_effective_legacy_mode(spec)
                    layer_source = ConfigSource.GLOBAL_PRODUCT
            elif global_val in (PAYMENT_MODE_FREE, PAYMENT_MODE_PAID):
                layer_mode = global_val
                layer_source = ConfigSource.GLOBAL_PAYMENT_MODE
        else:
            if global_val in (PAYMENT_MODE_FREE, PAYMENT_MODE_PAID):
                layer_mode = global_val
                layer_source = ConfigSource.GLOBAL_PAYMENT_MODE

        if layer_mode == PAYMENT_MODE_FREE:
            return _PaymentState(
                shop_mode=shop_mode, layer_mode=PAYMENT_MODE_FREE,
                layer_source=layer_source, override=override,
                effective_mode=PAYMENT_MODE_FREE)
        if layer_mode == PAYMENT_MODE_PAID:
            return _PaymentState(
                shop_mode=shop_mode, layer_mode=PAYMENT_MODE_PAID,
                layer_source=layer_source, override=override,
                effective_mode=PAYMENT_MODE_PAID)
        return _PaymentState(
            shop_mode=shop_mode, layer_mode=None, layer_source=None,
            override=override, effective_mode=PAYMENT_MODE_PAID)

    # --- метаданные -----------------------------------------------------
    @property
    def products(self) -> tuple[ProductSpec, ...]:
        return tuple(self._specs.values())

    def get_spec(self, product_key: ProductKey | str) -> ProductSpec:
        key = product_key if isinstance(product_key, ProductKey) else ProductKey(product_key)
        try:
            return self._specs[key]
        except KeyError as exc:
            raise UnknownProduct(key.value) from exc

    def validate_duration(self, product_key: ProductKey | str,
                          duration_seconds: Any) -> int:
        """The single validated duration entry point for callers/UI.

        Raises :class:`InvalidDuration` for a bad type, product bound or an
        unrepresentable (post-year-9999 / SQLite-overflow) term.
        """
        return _validate_duration(self.get_spec(product_key), duration_seconds)

    def setting(self, key: str, default: Any = None) -> Any:
        """Read one raw declared setting (chat override → global)."""
        try:
            return self._raw(str(key), default)
        except Exception:      # noqa: BLE001 — unreadable setting = default
            return default

    @staticmethod
    def _catalog_version_product(effective: "EffectiveProduct") -> dict[str, Any]:
        return {
            "key": effective.spec.key.value,
            "action_key": effective.action_key,
            "enabled": bool(effective.enabled),
            "price_state": effective.price_state.value,
            "price_xtr": (None if effective.price_xtr is None
                          else int(effective.price_xtr)),
            "pricing_mode": effective.pricing_mode.value,
            "pricing_source": effective.pricing_source.value,
            "pricing_issue": effective.pricing_issue,
            "free_upto_seconds": effective.free_upto_seconds,
            "action_kind": effective.action_kind,
            "indefinite_blocked": bool(effective.indefinite_blocked),
            "payment_mode": effective.payment_mode,
            "payment_source": effective.payment_source,
            "payment_override": effective.payment_override,
            "global_payment_mode": effective.global_payment_mode,
            "saved_pricing_mode": effective.saved_pricing_mode,
            "saved_price_xtr": effective.saved_price_xtr,
            "pack_size": (None if effective.pack_size is None
                          else int(effective.pack_size)),
            # Полная каноническая форма тарифа: id/order/indefinite/enabled
            # входят, поэтому reorder/disable/rename действительно меняют
            # версию каталога, хотя per-product revision может не меняться.
            "tiers": [tier.as_payload() for tier in effective.tiers],
        }

    def catalog_version(self) -> str:
        """Одна версия scoped-каталога (CAS-токен для checkout).

        Хэш всей effective-формы области: глобальные defaults + chat override,
        все товары, тарифы (id/порядок/бессрочность/доступность) и
        action-уровень модерации. Меняется при любом изменении коммерческих
        условий, не при простом апгрейде кода с теми же данными.
        """
        payload: dict[str, Any] = {
            "chat_id": self._scope.chat_id,
            "updated_at": self._scope.updated_at,
            "migration": self._scope.migration_state,
            "available": bool(self._scope.available),
            "products": [],
        }
        for spec in self._specs.values():
            payload["products"].append(self._catalog_version_product(
                self.effective(spec.key)))
            if spec.key is ProductKey.MODERATION:
                for action_key in MODERATION_ACTION_POLICIES:
                    payload["products"].append(self._catalog_version_product(
                        self.effective(spec.key, action_key=action_key)))
        raw = _canonical_json(payload)
        return "cv" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def tier_price(self, product_key: ProductKey | str,
                   duration_seconds: int | None,
                   *, action_key: str | None = None) -> int | None:
        """Tariff price of the requested term, or None when unconfigured."""
        effective = self.effective(product_key, action_key=action_key)
        if effective.price_state is not PriceState.CONFIGURED:
            return None
        if effective.pricing_mode is PricingMode.FREE:
            return 0
        if effective.has_tiers:
            if duration_seconds is None:
                default = effective.default_tier
                return (int(default.price_xtr)
                        if default is not None and default.price_xtr is not None
                        else None)
            tier = effective.tier_for(int(duration_seconds or 0))
            return (int(tier.price_xtr)
                    if tier is not None and tier.price_xtr is not None else None)
        return (int(effective.price_xtr)
                if effective.price_xtr is not None else None)

    # --- mode-aware разбор ---------------------------------------------
    def _product_mode(self, spec: ProductSpec
                      ) -> tuple[PricingMode, ConfigSource, str | None]:
        mode_key = f"shop.products.{spec.key.value}.pricing_mode"
        local_present, local_raw = self._local(mode_key)
        local_blank = (local_raw is None
                       or (isinstance(local_raw, str)
                           and not local_raw.strip()))
        if local_present and not local_blank:
            mode, invalid = _parse_mode(local_raw)
            if invalid:
                return PricingMode.INHERIT, ConfigSource.CHAT_PRODUCT, "invalid_mode"
            if mode is not PricingMode.INHERIT:
                return mode, ConfigSource.CHAT_PRODUCT, None
        global_raw = self._global(mode_key, None)
        global_blank = (global_raw is None
                        or (isinstance(global_raw, str)
                            and not global_raw.strip()))
        if not global_blank:
            mode, invalid = _parse_mode(global_raw)
            if invalid or mode is PricingMode.INHERIT:
                return (PricingMode.INHERIT, ConfigSource.GLOBAL_PRODUCT,
                        "invalid_global_mode")
            return mode, ConfigSource.GLOBAL_PRODUCT, None
        if not self._migration_applied():
            return PricingMode.FIXED, ConfigSource.LEGACY, None
        return PricingMode.FREE, ConfigSource.DEFAULT_FREE, None

    def global_payment_mode(self) -> str:
        """Owner-level shop payment mode ("services" or "free")."""
        for spec in self._specs.values():
            try:
                return self._payment_state(spec).shop_mode
            except _SettingsReadError:
                logger.warning("[shop-catalog] settings read failed | "
                               "global payment mode", exc_info=True)
                return GLOBAL_PAYMENT_MODE_SERVICES
        return GLOBAL_PAYMENT_MODE_SERVICES

    @staticmethod
    def _tiers_absent_raw(raw: Any) -> bool:
        """True when a stored tariff value is truly absent/empty (not corrupt)."""
        if raw is _MISSING or raw is None:
            return True
        if isinstance(raw, str):
            text = raw.strip()
            if not text:
                return True
            try:
                raw = json.loads(text)
            except (TypeError, ValueError):
                return False
        if isinstance(raw, Mapping):
            return len(raw) == 0
        if isinstance(raw, (list, tuple)):
            return len(raw) == 0
        return False

    def _saved_tiers_absent(self, spec: ProductSpec) -> bool:
        """True when the saved tariff key is missing/NULL/empty (not corrupt)."""
        local_present, local_raw = self._local(spec.tiers_setting_key)
        raw = local_raw if local_present else self._global(
            spec.tiers_setting_key, _MISSING)
        return self._tiers_absent_raw(raw)

    def _stored_product_pricing_issue(
            self, spec: ProductSpec) -> tuple[str, ConfigSource] | None:
        """Present-but-invalid stored product pricing fields fail closed.

        A truly absent field (or a valid explicit 0/NULL/empty value) keeps
        its documented free/absent/inherited semantics.  A stored value that
        is present yet unparseable is damaged commercial configuration and
        must surface as an error before any default-free/missing-price
        normalization; valid stale legacy keys stay ignored as before.
        """
        mode_key = f"shop.products.{spec.key.value}.pricing_mode"
        for source in (ConfigSource.CHAT_PRODUCT, ConfigSource.GLOBAL_PRODUCT):
            present, raw = self._present(source, mode_key)
            if not present or raw is _MISSING or raw is None:
                continue
            if isinstance(raw, str) and not raw.strip():
                continue
            mode, invalid = _parse_mode(raw)
            if invalid:
                return (
                    "invalid_mode" if source is ConfigSource.CHAT_PRODUCT
                    else "invalid_global_mode",
                    source,
                )
            if mode is None:
                continue
            if (source is ConfigSource.GLOBAL_PRODUCT
                    and mode is PricingMode.INHERIT):
                return "invalid_global_mode", source
        for source in (ConfigSource.CHAT_PRODUCT, ConfigSource.GLOBAL_PRODUCT):
            for key in self._product_price_keys(spec):
                present, raw = self._present(source, key)
                if not present:
                    continue
                state, _value = _read_price(raw)
                if state is PriceState.INVALID:
                    return "invalid_price", source
        for source in (ConfigSource.CHAT_PRODUCT, ConfigSource.GLOBAL_PRODUCT):
            present, raw = self._present(source, spec.tiers_setting_key)
            if not present:
                continue
            state, _tiers = _read_tiers(
                raw, product_key=spec.key.value)
            if (state is PriceState.INVALID
                    and not self._tiers_absent_raw(raw)):
                return "invalid_tiers", source
        return None

    def _stored_action_pricing_issue(
            self, canonical: str, kind: str
    ) -> tuple[str, ConfigSource] | None:
        """Present-but-invalid stored moderation action fields fail closed.

        Matches the product-level contract: a truly absent/blank value keeps
        its absent/free/inherited semantics, while a present yet unparseable
        stored commercial value is a configuration error before any
        default-free normalization (including an explicit free/disabled/
        inherit mode with a corrupt saved price or tariff list).
        """
        mode_key = moderation_mode_key(canonical)
        price_key = moderation_price_key(canonical)
        tiers_key = f"shop.moderation.actions.{canonical}.tiers"
        for source in (ConfigSource.CHAT_ACTION, ConfigSource.GLOBAL_ACTION):
            present, raw = self._present(source, mode_key)
            if not present or raw is None or raw is _MISSING:
                continue
            if isinstance(raw, str) and not raw.strip():
                continue
            if isinstance(raw, (PricingMode, ModerationPricingMode)):
                continue
            if kind == "one_shot":
                if not isinstance(raw, str):
                    return "invalid_mode", source
                token = self._parse_payment_token(raw)
                if token not in ("free", "disabled", "inherit", "fixed",
                                 "tiers", "free_upto"):
                    return "invalid_mode", source
            else:
                candidate, invalid = self._mode_from_value(raw)
                if invalid:
                    return "invalid_mode", source
                if candidate is None and str(raw).strip().lower() != "inherit":
                    return "invalid_mode", source
        for source in (ConfigSource.CHAT_ACTION, ConfigSource.GLOBAL_ACTION):
            present, raw = self._present(source, price_key)
            if present:
                state, _value = _read_price(raw)
                if state is PriceState.INVALID:
                    return "invalid_price", source
        for source in (ConfigSource.CHAT_ACTION, ConfigSource.GLOBAL_ACTION):
            present, raw = self._present(source, tiers_key)
            if not present:
                continue
            state, _tiers = _read_tiers(
                raw, product_key="moderation", action_key=canonical)
            if (state is PriceState.INVALID
                    and not self._tiers_absent_raw(raw)):
                return "invalid_tiers", source
        return None

    def _present(self, source: ConfigSource, key: str) -> tuple[bool, Any]:
        """Whether a key exists at this level (even with NULL/empty value).

        The distinction between an absent local override and an explicitly
        saved empty/NULL price is part of the owner contract (§11): absent
        falls through, present-empty is an intentional free one-shot price.
        """
        if source in (ConfigSource.CHAT_ACTION, ConfigSource.CHAT_PRODUCT):
            present, value = self._local(key)
            return present, value
        value = self._global(key, _MISSING)
        return value is not _MISSING, value

    @staticmethod
    def _mode_from_value(raw: Any) -> tuple[ModerationPricingMode | None, bool]:
        if isinstance(raw, ModerationPricingMode):
            return raw, False
        if isinstance(raw, PricingMode):
            if raw.value in ("inherit",):
                return None, False
            try:
                return ModerationPricingMode(raw.value), False
            except ValueError:
                return None, True
        if raw is None or raw is _MISSING:
            return None, False
        text = str(raw).strip().lower()
        if not text:
            return None, False
        if text == "fixed":
            # A legacy product-level "fixed" mode: the value is handled by the
            # caller (explicit 0 -> free; otherwise incompatible for a term).
            return ModerationPricingMode.TIERS, False
        mode = MODERATION_LEGACY_MODE_MAP.get(text)
        if mode is None:
            return None, True
        return mode, False

    def _indefinite_conflict(self, action: str) -> bool:
        raw = self._raw(moderation_indefinite_conflict_key(), _MISSING)
        if raw is _MISSING or raw is None:
            return False
        blocked: tuple[str, ...] = ()
        if isinstance(raw, Mapping):
            value = raw.get("actions") or raw.get("blocked_actions") or ()
            blocked = tuple(str(item) for item in value) if isinstance(
                value, (list, tuple, set)) else ()
            if not blocked and raw.get("action"):
                blocked = (str(raw.get("action")),)
        elif isinstance(raw, (list, tuple, set)):
            blocked = tuple(str(item) for item in raw)
        elif isinstance(raw, str):
            blocked = (raw.strip(),)
        canonical = moderation_pricing_action(action) or str(action)
        return any(moderation_pricing_action(item) == canonical
                   for item in blocked if str(item).strip())

    def _resolve_moderation_pricing(
            self, spec: ProductSpec, action_key: str
            ) -> tuple[int | None, tuple[PriceTier, ...], PriceState,
                       str | None, PricingMode, ConfigSource,
                       int | None, str | None, bool]:
        """One resolution for a moderation action (owner 2026-12-10 §10).

        Returns ``(price, tiers, state, issue, mode, source, free_upto,
        action_kind, indefinite_blocked)``.  A long action always reads the
        one shared product-level grid; a one-shot action never does.
        """
        canonical = moderation_pricing_action(action_key) or str(action_key)
        kind = moderation_action_kind(canonical)
        if kind is None:
            return (None, (), PriceState.INVALID, "unknown_action",
                    PricingMode.FIXED, ConfigSource.GLOBAL_ACTION, None,
                    None, False)
        blocked = self._indefinite_conflict(canonical) if kind == "duration" \
            else False
        stored_problem = self._stored_product_pricing_issue(spec)
        if stored_problem is not None:
            issue, source = stored_problem
            return (None, (), PriceState.INVALID, issue, PricingMode.FIXED,
                    source, None, kind, blocked)
        action_problem = self._stored_action_pricing_issue(canonical, kind)
        if action_problem is not None:
            issue, source = action_problem
            return (None, (), PriceState.INVALID, issue, PricingMode.FIXED,
                    source, None, kind, blocked)

        if kind == "one_shot":
            action_mode_key = moderation_mode_key(canonical)
            action_price_key = moderation_price_key(canonical)

            def _action_mode_token(level: ConfigSource) -> tuple[bool, str | None, Any]:
                if level is ConfigSource.CHAT_ACTION:
                    present, raw = self._local(action_mode_key)
                else:
                    raw = self._global(action_mode_key, _MISSING)
                    present = raw is not _MISSING
                if not present or raw is None or raw is _MISSING:
                    return False, None, raw
                if isinstance(raw, str) and not raw.strip():
                    return False, None, raw
                if isinstance(raw, (PricingMode, ModerationPricingMode)):
                    return True, raw.value, raw
                if not isinstance(raw, str):
                    # Present non-string mode is invalid, not absent/fixed.
                    return True, "__invalid__", raw
                return True, self._parse_payment_token(raw), raw

            def _parse_action_level(level: ConfigSource) -> tuple[int | None, tuple[PriceTier, ...], PriceState, str | None, PricingMode, ConfigSource]:
                mode_present, mode_token, mode_raw = _action_mode_token(level)
                if mode_present and mode_token == "free":
                    return 0, (), PriceState.CONFIGURED, None, PricingMode.FREE, level
                if mode_present and mode_token == "disabled":
                    return (None, (), PriceState.CONFIGURED, "disabled",
                            PricingMode.DISABLED, level)
                if mode_present and mode_token == "inherit":
                    # Explicit inherit falls to the inherited level; a stored
                    # NULL price placeholder is not an explicit free value.
                    return None, (), PriceState.MISSING, None, PricingMode.FIXED, level
                if mode_present and mode_token not in (
                        None, "fixed", "tiers", "free_upto"):
                    return (None, (), PriceState.INVALID, "invalid_mode",
                            PricingMode.FIXED, level)
                if level is ConfigSource.CHAT_ACTION:
                    present, raw = self._local(action_price_key)
                else:
                    raw = self._global(action_price_key, _MISSING)
                    present = raw is not _MISSING
                if not present:
                    return None, (), PriceState.MISSING, None, PricingMode.FIXED, level
                if raw is None or (isinstance(raw, str) and not raw.strip()):
                    return 0, (), PriceState.CONFIGURED, None, PricingMode.FREE, level
                parsed_state, parsed = _read_price(raw)
                if parsed_state is PriceState.INVALID:
                    return (None, (), PriceState.INVALID, "invalid_price",
                            PricingMode.FIXED, level)
                value = int(parsed or 0)
                return (value, (), PriceState.CONFIGURED, None,
                        (PricingMode.FREE if value == 0 else PricingMode.FIXED),
                        level)

            # 1. Chat action-level decision (most specific).
            price, tiers, state, issue, mode, source = _parse_action_level(
                ConfigSource.CHAT_ACTION)
            if state is PriceState.INVALID or mode is PricingMode.DISABLED:
                return (price, tiers, state, issue, mode, source, None, kind, False)
            if state is PriceState.CONFIGURED:
                return (price, tiers, state, issue, mode, source, None, kind, False)

            # 2. Explicit local product free marker/zero. A one-shot action
            # never inherits the duration grid or another action's price.
            # A globally disabled action stays disabled: availability is not
            # overridden by a legacy product-level free marker.
            global_mode_present, global_mode_token, _global_mode_raw = (
                _action_mode_token(ConfigSource.GLOBAL_ACTION))
            if global_mode_present and global_mode_token == "disabled":
                return (None, (), PriceState.CONFIGURED, "disabled",
                        PricingMode.DISABLED, ConfigSource.GLOBAL_ACTION,
                        None, kind, False)
            if self._local_product_legacy_free(spec):
                return (0, (), PriceState.CONFIGURED, None, PricingMode.FREE,
                        ConfigSource.CHAT_PRODUCT, None, kind, False)

            # 3. Compatible explicit fixed product value of the same chat,
            # only without an active shared duration grid.
            grid_state, _grid = self._shared_grid(spec)
            product_mode, _product_source, _product_issue = \
                self._product_mode(spec)
            if grid_state is not PriceState.CONFIGURED \
                    and product_mode is PricingMode.FIXED \
                    and not self._local_payment_mode_explicit(spec):
                for key in self._product_price_keys(spec):
                    present, raw = self._local(key)
                    if not present:
                        continue
                    if raw is None or (isinstance(raw, str)
                                       and not raw.strip()):
                        return (0, (), PriceState.CONFIGURED, None,
                                PricingMode.FREE, ConfigSource.CHAT_PRODUCT,
                                None, kind, False)
                    parsed_state, parsed = _read_price(raw)
                    if parsed_state is PriceState.INVALID:
                        return (None, (), PriceState.INVALID, "invalid_price",
                                PricingMode.FIXED, ConfigSource.CHAT_PRODUCT,
                                None, kind, False)
                    value = int(parsed or 0)
                    return (value, (), PriceState.CONFIGURED, None,
                            (PricingMode.FREE if value == 0
                             else PricingMode.FIXED),
                            ConfigSource.CHAT_PRODUCT, None, kind, False)

            # 4. Global action-level decision.
            price, tiers, state, issue, mode, source = _parse_action_level(
                ConfigSource.GLOBAL_ACTION)
            if state is PriceState.INVALID or mode is PricingMode.DISABLED:
                return (price, tiers, state, issue, mode, source, None, kind, False)
            if state is PriceState.CONFIGURED:
                return (price, tiers, state, issue, mode, source, None, kind, False)

            # 5. Global explicit product free marker/zero.
            if self._global_product_legacy_free(spec):
                return (0, (), PriceState.CONFIGURED, None, PricingMode.FREE,
                        ConfigSource.GLOBAL_PRODUCT, None, kind, False)

            # 6. Compatible global product fixed value without a grid.
            grid_state, _grid = _read_tiers(
                self._global(spec.tiers_setting_key, _MISSING),
                product_key=spec.key.value)
            if grid_state is not PriceState.CONFIGURED \
                    and product_mode is PricingMode.FIXED:
                for key in self._product_price_keys(spec):
                    present, raw = self._present(
                        ConfigSource.GLOBAL_PRODUCT, key)
                    if not present:
                        continue
                    if raw is None or (isinstance(raw, str)
                                       and not raw.strip()):
                        return (0, (), PriceState.CONFIGURED, None,
                                PricingMode.FREE, ConfigSource.GLOBAL_PRODUCT,
                                None, kind, False)
                    parsed_state, parsed = _read_price(raw)
                    if parsed_state is PriceState.INVALID:
                        return (None, (), PriceState.INVALID, "invalid_price",
                                PricingMode.FIXED, ConfigSource.GLOBAL_PRODUCT,
                                None, kind, False)
                    value = int(parsed or 0)
                    return (value, (), PriceState.CONFIGURED, None,
                            (PricingMode.FREE if value == 0
                             else PricingMode.FIXED),
                            ConfigSource.GLOBAL_PRODUCT, None, kind, False)

            # 7. Known enabled action without an applicable price after normal
            # inheritance is free (0) for an ordinary user. Config read
            # failures, incomplete mandatory migration and corrupt values are
            # never turned into free authorization.
            if not self._migration_applied():
                return (None, (), PriceState.INVALID,
                        "action_price_missing", PricingMode.FIXED,
                        source, None, kind, False)
            return (0, (), PriceState.CONFIGURED, None, PricingMode.FREE,
                    ConfigSource.DEFAULT_FREE, None, kind, False)

        # --- long action: exactly four modes, one shared grid --------------
        # Explicit local product free has priority over an inherited global
        # action rule/price (old explicit free retains force). A same-chat
        # action-level mode stays more specific.
        local_action_present, local_action_raw = self._local(
            moderation_mode_key(canonical))
        local_action_empty = (not local_action_present
                              or local_action_raw in (None, ""))
        if local_action_empty and self._local_product_legacy_free(spec):
            # A globally disabled action stays disabled; local legacy free
            # price overrides inherited price/tariff rules, not availability.
            raw_global_action_mode = self._global(
                moderation_mode_key(canonical), _MISSING)
            if self._parse_payment_token(raw_global_action_mode) \
                    != "disabled":
                return (0, (), PriceState.CONFIGURED, None, PricingMode.FREE,
                        ConfigSource.CHAT_PRODUCT, None, kind, blocked)
        mode: ModerationPricingMode | None = None
        source = ConfigSource.GLOBAL_ACTION
        issue: str | None = None
        free_upto: int | None = None
        levels = (
            (moderation_mode_key(canonical), ConfigSource.CHAT_ACTION),
            (moderation_mode_key(canonical), ConfigSource.GLOBAL_ACTION),
            (f"shop.products.{spec.key.value}.pricing_mode",
             ConfigSource.CHAT_PRODUCT),
            (f"shop.products.{spec.key.value}.pricing_mode",
             ConfigSource.GLOBAL_PRODUCT),
        )
        for key, level in levels:
            present, raw = self._present(level, key)
            if not present or raw is None or raw == "":
                continue
            candidate, invalid = self._mode_from_value(raw)
            if invalid:
                return (None, (), PriceState.INVALID, "invalid_mode",
                        PricingMode.INHERIT, level, None, kind, blocked)
            if candidate is None:       # explicit inherit -> next level
                continue
            if str(raw).strip().lower() == "fixed":
                # A legacy product fixed price cannot price a duration grid.
                # An explicit 0 is free; a positive value is incompatible.
                price_key = (f"shop.products.{spec.key.value}.price_xtr"
                             if level in (ConfigSource.CHAT_PRODUCT,
                                          ConfigSource.GLOBAL_PRODUCT)
                             else moderation_price_key(canonical))
                present, price_raw = self._present(level, price_key)
                if present and price_raw not in (None, "") \
                        and not (isinstance(price_raw, str)
                                 and not price_raw.strip()):
                    price_state, price_value = _read_price(price_raw)
                    if (price_state is not PriceState.CONFIGURED
                            or int(price_value or 0) > 0):
                        return (None, (), PriceState.INVALID,
                                "incompatible_inherited_mode",
                                PricingMode.INHERIT, level, None, kind, blocked)
                candidate = ModerationPricingMode.FREE
            mode, source = candidate, level
            break
        if mode is None:
            # Pre-canonical compatibility for test/legacy scopes: the old
            # product-level price/grid was the action's rule. A production
            # scoped catalog (require_migration_for_legacy) only reaches this
            # branch before the migration and then stays fail-closed once the
            # marker is applied; after migration every long action has a mode.
            legacy_compat = (
                not self._scope.require_migration_for_legacy
                or not self._migration_applied())
            if legacy_compat:
                legacy_price, legacy_tiers, legacy_state, legacy_issue = \
                    self._legacy_price(spec, canonical)
                if legacy_issue:
                    return (None, (), PriceState.INVALID, legacy_issue,
                            PricingMode.INHERIT, ConfigSource.LEGACY, None,
                            kind, blocked)
                if legacy_state is PriceState.CONFIGURED:
                    if legacy_tiers:
                        return (None, legacy_tiers, PriceState.CONFIGURED,
                                None, PricingMode.TIERS, ConfigSource.LEGACY,
                                None, kind, blocked)
                    value = legacy_price
                    return (value, (), PriceState.CONFIGURED, None,
                            PricingMode.FREE if int(value or 0) == 0
                            else PricingMode.TIERS,
                            ConfigSource.LEGACY, None, kind, blocked)
            # No explicit rule: the shared grid is the safe default.  A
            # missing grid is unavailable, never an invented free action.
            mode, source = ModerationPricingMode.TIERS, ConfigSource.DEFAULT_FREE
        mode_value = PricingMode(mode.value)

        if mode is ModerationPricingMode.FREE_UPTO:
            # A free-upto threshold is a price condition of the one shared
            # grid, not a property of a particular action: every real
            # duration action (mute, ban, media restriction, standing
            # delete-new) uses the same four modes.  The *live* remaining
            # term is resolved per action by the moderation state port, so
            # this branch only validates the configured threshold.
            present, raw = self._present(source, moderation_free_upto_key(
                canonical))
            value = _coerce_int(raw) if present else None
            if value is None or int(value) <= 0:
                return (None, (), PriceState.INVALID, "free_upto_missing",
                        PricingMode.FREE_UPTO, source, None, kind, blocked)
            free_upto = int(value)
        elif mode is ModerationPricingMode.DISABLED:
            # Configured and visible in admin, but no new purchase.  The grid
            # stays available for the admin editor and the effective preview.
            tiers_state, tiers = self._shared_grid(spec)
            if tiers_state is PriceState.INVALID:
                return (None, (), PriceState.INVALID, "invalid_tiers",
                        PricingMode.DISABLED, source, None, kind, blocked)
            return (None, tiers, PriceState.CONFIGURED, "disabled",
                    PricingMode.DISABLED, source, None, kind, blocked)

        tiers_state, tiers = self._shared_grid(spec)
        if tiers_state is PriceState.INVALID:
            if not (mode is ModerationPricingMode.FREE
                    and self._saved_tiers_absent(spec)):
                return (None, (), PriceState.INVALID, "invalid_tiers",
                        mode_value, source, free_upto, kind, blocked)
            tiers_state, tiers = PriceState.MISSING, ()
        if mode is ModerationPricingMode.FREE:
            # A free action/rule never requires a tariff grid: any supported
            # term (finite or indefinite) is free.  Saved tariffs are kept for
            # the admin/persistence layer but are not a condition of free.
            saved_tiers = tiers if tiers_state is PriceState.CONFIGURED else ()
            return (0, saved_tiers, PriceState.CONFIGURED, None,
                    PricingMode.FREE, source, None, kind, blocked)
        if tiers_state is PriceState.MISSING:
            # A paid/tier rule without a configured tariff grid creates no
            # amount and no block for a known enabled action: the effective
            # price is free (0). A corrupt/empty grid stays INVALID above.
            if not self._migration_applied():
                return (None, (), PriceState.INVALID, "tiers_empty",
                        mode_value, source, free_upto, kind, blocked)
            return (0, (), PriceState.CONFIGURED, None, PricingMode.FREE,
                    ConfigSource.DEFAULT_FREE, None, kind, blocked)
        if not tiers:
            return (None, (), PriceState.INVALID, "tiers_empty",
                    mode_value, source, free_upto, kind, blocked)
        if mode is ModerationPricingMode.FREE_UPTO:
            return (None, tiers, PriceState.CONFIGURED, None,
                    PricingMode.FREE_UPTO, source, free_upto, kind, blocked)
        return (None, tiers, PriceState.CONFIGURED, None, PricingMode.TIERS,
                source, None, kind, blocked)

    def _shared_grid(self, spec: ProductSpec
                     ) -> tuple[PriceState, tuple[PriceTier, ...]]:
        """The one effective duration grid: local override, else global."""
        local_present, local_raw = self._local(spec.tiers_setting_key)
        raw = local_raw if local_present else self._global(
            spec.tiers_setting_key, _MISSING)
        return _read_tiers(raw, product_key=spec.key.value)

    def _action_mode(self, spec: ProductSpec, action_key: str | None
                     ) -> tuple[PricingMode, ConfigSource, str | None]:
        if spec.key is not ProductKey.MODERATION or not action_key:
            return self._product_mode(spec)
        _price, _tiers, _state, issue, mode, source, _free_upto, _kind, _block = (
            self._resolve_moderation_pricing(spec, action_key))
        return mode, source, issue

    def _legacy_price(self, spec: ProductSpec, action_key: str | None
                      ) -> tuple[int | None, tuple[PriceTier, ...], PriceState,
                                 str | None]:
        tier_state, tiers = _read_tiers(
            self._global(spec.tiers_setting_key, _MISSING),
            product_key=spec.key.value, action_key=action_key)
        fixed_only = bool(
            action_key and _action_duration_policy(action_key) != "tiers")
        if tier_state is PriceState.CONFIGURED:
            if fixed_only:
                # COMMERCIAL-PATH-PARITY-01 (owner 2026-12-10 §5/§6): a
                # duration grid is never the price of a one-shot action. The
                # pre-marker catalog priced a fixed action by the product's
                # default user-mute tier; a zero-priced mute grid therefore
                # made a paid kick "free" (the 2026-12-09 incident config).
                # This snapshot has no own one-shot price, so the action stays
                # explicitly unconfigured and the admin must set its fixed
                # price (or explicit free) instead of inheriting a temporary
                # tariff.
                return None, (), PriceState.INVALID, "action_price_missing"
            return None, tiers, PriceState.CONFIGURED, None
        if tier_state is PriceState.INVALID:
            return None, (), PriceState.INVALID, "invalid_tiers"
        state, price = _read_price(self._global(spec.price_setting_key, _MISSING))
        if state is PriceState.INVALID:
            return None, (), PriceState.INVALID, "invalid_price"
        if state is PriceState.MISSING:
            if fixed_only:
                # An absent one-shot price is missing configuration, not a
                # free action. The agreed NULL/free regime is the explicit
                # DEFAULT_FREE mode, never a lost value on a paid route.
                return None, (), PriceState.INVALID, "action_price_missing"
            return 0, (), PriceState.CONFIGURED, None
        return int(price or 0), (), PriceState.CONFIGURED, None

    def _inherited_fixed_for_action(
            self, spec: ProductSpec,
            source: ConfigSource) -> tuple[PriceState, int | None]:
        """Compatible fixed price for a fixed-only moderation action.

        A product-level duration grid cannot price an action that only supports
        a one-shot fixed term. Resolve the fixed value from the closest
        *compatible* level instead: an explicit value of the same chat scope,
        else the compatible global product value.

        COMMERCIAL-PATH-PARITY-01 (owner 2026-12-10 §5/§6): only a positive
        fixed value is compatible. A zero here is either an inactive base value
        of a duration grid or the global free default; neither is a configured
        one-shot price, so it must not silently turn a paid kick free. Free is
        expressed explicitly: an action-level ``free``/``fixed 0`` setting or a
        product whose own mode is ``free``/``fixed 0`` (handled before this
        fallback). When no compatible value exists the action stays explicitly
        unconfigured (INVALID), never an invented price.
        """
        if source in (ConfigSource.CHAT_PRODUCT, ConfigSource.CHAT_ACTION):
            _present, raw = self._local(spec.price_setting_key)
            state, price = _read_price(raw)
            if state is PriceState.INVALID:
                return PriceState.INVALID, None
            if state is PriceState.CONFIGURED and int(price or 0) > 0:
                return PriceState.CONFIGURED, int(price)
        state, price = _read_price(
            self._global(spec.price_setting_key, _MISSING))
        if state is PriceState.INVALID:
            return PriceState.INVALID, None
        if state is PriceState.CONFIGURED and int(price or 0) > 0:
            return PriceState.CONFIGURED, int(price)
        # No compatible fixed price exists. Do not invent one from the
        # duration grid or from a zero/free base: a fixed-only action must not
        # be silently priced by an unrelated tariff or made free by a value of
        # a different pricing mode. The admin save path requires an explicit
        # action price instead of storing a silently broken configuration.
        return PriceState.MISSING, None

    def _resolve_pricing(self, spec: ProductSpec, *,
                         action_key: str | None = None
                         ) -> tuple[int | None, tuple[PriceTier, ...],
                                    PriceState, str | None, PricingMode,
                                    ConfigSource, int | None, str | None,
                                    bool]:
        if spec.key is ProductKey.MODERATION and action_key:
            return self._resolve_moderation_pricing(spec, action_key)
        stored_problem = self._stored_product_pricing_issue(spec)
        if stored_problem is not None:
            issue, source = stored_problem
            return (None, (), PriceState.INVALID, issue, PricingMode.FIXED,
                    source, None, None, False)
        mode, source, issue = self._action_mode(spec, action_key)
        if issue:
            return None, (), PriceState.INVALID, issue, mode, source, None, None, False
        if source is ConfigSource.LEGACY:
            price, tiers, state, legacy_issue = self._legacy_price(
                spec, action_key)
            return (price, tiers, state, legacy_issue, PricingMode.FIXED,
                    source, None, None, False)
        if mode is PricingMode.INHERIT:
            return (None, (), PriceState.INVALID, "invalid_mode", mode,
                    source, None, None, False)
        if mode in (PricingMode.FREE_UPTO, PricingMode.DISABLED):
            # Only an action row may use these moderation rules.
            return (None, (), PriceState.INVALID, "invalid_mode", mode,
                    source, None, None, False)
        if mode is PricingMode.FREE:
            return 0, (), PriceState.CONFIGURED, None, mode, source, None, None, False
        if mode is PricingMode.FIXED:
            price_key = spec.price_setting_key
            present, raw_price = self._present(source, price_key)
            if not present:
                return (None, (), PriceState.INVALID, "fixed_price_missing",
                        mode, source, None, None, False)
            if raw_price is None or (isinstance(raw_price, str)
                                     and not raw_price.strip()):
                # An explicitly saved empty/NULL price is the canonical free
                # value (0), not missing configuration.
                return 0, (), PriceState.CONFIGURED, None, PricingMode.FREE, source, None, None, False
            price_state, price = _read_price(raw_price)
            if price_state is PriceState.MISSING:
                return (None, (), PriceState.INVALID, "fixed_price_missing",
                        mode, source, None, None, False)
            if price_state is PriceState.INVALID:
                return (None, (), PriceState.INVALID, "invalid_price", mode,
                        source, None, None, False)
            value = int(price or 0)
            if value < 0:
                # A negative configured price is corrupt, not "free".
                return (None, (), PriceState.INVALID, "invalid_price", mode,
                        source, None, None, False)
            if value == 0:
                # An explicit saved 0 is a free product, matching the
                # established 0/NULL commercial rule. Only a truly absent
                # price in a paid mode stays unavailable.
                return 0, (), PriceState.CONFIGURED, None, PricingMode.FREE, source, None, None, False
            return value, (), PriceState.CONFIGURED, None, mode, source, None, None, False
        if mode is PricingMode.TIERS:
            if not spec.tiers_supported:
                return (None, (), PriceState.INVALID, "tiers_not_supported",
                        mode, source, None, None, False)
            tiers_key = spec.tiers_setting_key
            tier_state, tiers = _read_tiers(
                self._level_get(source, tiers_key, _MISSING),
                product_key=spec.key.value, action_key=action_key)
            if tier_state is PriceState.MISSING:
                return (None, (), PriceState.INVALID, "tiers_empty", mode,
                        source, None, None, False)
            if tier_state is PriceState.INVALID:
                return (None, (), PriceState.INVALID, "invalid_tiers", mode,
                        source, None, None, False)
            return None, tiers, PriceState.CONFIGURED, None, mode, source, None, None, False
        # LEGACY: read the historical keys exactly once, before migration.
        price, tiers, state, issue = self._legacy_price(spec, action_key)
        return (price, tiers, state, issue, PricingMode.FIXED,
                ConfigSource.LEGACY, None, None, False)

    def _resolve_enabled(self, spec: ProductSpec, action_key: str | None
                         ) -> tuple[bool, ConfigSource]:
        if (action_key and spec.key is ProductKey.MODERATION
                and moderation_action_kind(action_key) == "duration"):
            # A legacy action-level enabled=false is a real disabled setting;
            # the four-mode rule and product availability are both respected.
            for key, source in (
                (f"shop.moderation.actions.{action_key}.enabled",
                 ConfigSource.CHAT_ACTION),
                (f"shop.moderation.actions.{action_key}.enabled",
                 ConfigSource.GLOBAL_ACTION),
            ):
                if source is ConfigSource.CHAT_ACTION:
                    present, raw = self._local(key)
                else:
                    raw = self._global(key, _MISSING)
                    present = raw is not _MISSING and raw is not None
                if present and raw not in (None, ""):
                    if not _read_bool(raw, True):
                        return False, source
                    break
            local_present, local_raw = self._local(spec.enabled_setting_key)
            if local_present and local_raw not in (None, ""):
                return _read_bool(local_raw, True), ConfigSource.CHAT_PRODUCT
            global_raw = self._global(spec.enabled_setting_key, _MISSING)
            if global_raw not in (_MISSING, None, ""):
                return _read_bool(global_raw, True), ConfigSource.GLOBAL_PRODUCT
            return True, ConfigSource.GLOBAL_PRODUCT
        if action_key and spec.key is ProductKey.MODERATION:
            action_enabled: bool | None = None
            action_source = ConfigSource.GLOBAL_ACTION
            for key, source in (
                (f"shop.moderation.actions.{action_key}.enabled",
                 ConfigSource.CHAT_ACTION),
                (f"shop.moderation.actions.{action_key}.enabled",
                 ConfigSource.GLOBAL_ACTION),
            ):
                if source is ConfigSource.CHAT_ACTION:
                    present, raw = self._local(key)
                else:
                    raw = self._global(key, _MISSING)
                    present = raw is not _MISSING and raw is not None
                if present and raw not in (None, ""):
                    action_enabled = _read_bool(raw, True)
                    action_source = source
                    break
            product_enabled, product_source = self._resolve_product_enabled(spec)
            if action_enabled is False:
                return False, action_source
            if product_enabled is False:
                return False, product_source
            if action_enabled is True:
                return True, action_source
            return product_enabled, product_source
        return self._resolve_product_enabled(spec)

    def _resolve_product_enabled(self, spec: ProductSpec
                                 ) -> tuple[bool, ConfigSource]:
        local_present, local_raw = self._local(spec.enabled_setting_key)
        if local_present and local_raw not in (None, ""):
            return _read_bool(local_raw, True), ConfigSource.CHAT_PRODUCT
        global_raw = self._global(spec.enabled_setting_key, _MISSING)
        if global_raw not in (_MISSING, None, ""):
            return _read_bool(global_raw, True), ConfigSource.GLOBAL_PRODUCT
        return True, ConfigSource.GLOBAL_PRODUCT

    def _finish_effective(
            self, spec: ProductSpec, *, enabled: bool, enabled_source: ConfigSource,
            price: int | None, tiers: tuple[PriceTier, ...],
            state: PriceState, issue: str | None, mode: PricingMode,
            source: ConfigSource, free_upto: int | None = None,
            action_key: str | None = None, action_kind: str | None = None,
            indefinite_blocked: bool = False, pack_size: int | None = None
    ) -> EffectiveProduct:
        """Apply the payment-mode layer over the saved paid configuration."""
        ps = self._payment_state(spec)
        saved_mode = mode.value if isinstance(mode, PricingMode) else None
        saved_price = (int(price)
                       if state is PriceState.CONFIGURED and price is not None
                       and not tiers else None)
        saved_source = source.value if source is not None else None
        saved_state = state
        saved_issue = issue
        saved_free_upto = free_upto
        payment_mode = ps.effective_mode
        payment_override = ps.override
        payment_source = (ps.layer_source.value if ps.layer_source is not None
                          else (source.value if source is not None else ""))
        payment_issue = None
        if ps.issue:
            payment_issue = ps.issue
            price, tiers, state, issue = None, (), PriceState.INVALID, ps.issue
            mode = PricingMode.FIXED
            payment_mode = PAYMENT_MODE_PAID
        elif ps.layer_mode == PAYMENT_MODE_FREE:
            payment_mode = PAYMENT_MODE_FREE
            if mode is PricingMode.DISABLED:
                # An explicitly disabled action stays disabled even when the
                # service is free; its saved grid/price is untouched.
                pass
            elif state is PriceState.INVALID \
                    and issue not in _FREE_ALLOWED_ABSENT_ISSUES \
                    and not (issue == "invalid_tiers"
                             and self._saved_tiers_absent(spec)):
                # Corrupt stored data is never silently converted to free.
                payment_source = ps.layer_source.value if ps.layer_source \
                    else payment_source
            else:
                if state is PriceState.INVALID:
                    # Missing tariff/price is valid in free mode.
                    tiers = tiers if tiers else ()
                raw_legacy_mode = self._parse_payment_token(self._raw(
                    f"shop.products.{spec.key.value}.pricing_mode", _MISSING))
                legacy_payment_marker = (
                    raw_legacy_mode == "free"
                    or source in (ConfigSource.DEFAULT_FREE,
                                  ConfigSource.LEGACY))
                if (mode is PricingMode.FREE
                        and state is PriceState.CONFIGURED
                        and source not in (ConfigSource.CHAT_ACTION,
                                           ConfigSource.GLOBAL_ACTION)
                        and legacy_payment_marker):
                    # While free is active the editor still shows the paid
                    # configuration that returns when free ends.  Ignore
                    # dormant legacy local free/zero markers exactly like the
                    # paid branch and recover the actual saved paid shape.
                    recovered = self._saved_paid_shape(
                        spec, action_key=action_key, action_kind=action_kind)
                    if recovered is not None:
                        (saved_mode, saved_price, saved_source,
                         saved_state, saved_issue,
                         saved_free_upto) = self._saved_paid_fields(recovered)
                        # Keep the saved paid tier grid visible/editable in
                        # the free layer without making it the effective
                        # paid price: mode/price below stay FREE/0 and each
                        # tier's effective price is 0 through pricing_mode.
                        tiers = recovered[1]
                price = 0
                state = PriceState.CONFIGURED
                issue = None
                mode = PricingMode.FREE
                source = ps.layer_source or source
                payment_source = (ps.layer_source.value if ps.layer_source
                                  else payment_source)
                free_upto = None
        elif ps.layer_mode == PAYMENT_MODE_PAID:
            payment_mode = PAYMENT_MODE_PAID
            raw_legacy_mode = self._parse_payment_token(self._raw(
                f"shop.products.{spec.key.value}.pricing_mode", _MISSING))
            legacy_payment_marker = (
                raw_legacy_mode == "free"
                or source in (ConfigSource.DEFAULT_FREE, ConfigSource.LEGACY))
            if (mode is PricingMode.FREE
                    and state is PriceState.CONFIGURED
                    and source not in (ConfigSource.CHAT_ACTION,
                                       ConfigSource.GLOBAL_ACTION)
                    and legacy_payment_marker):
                # Explicit paid/inherited-paid layer over an old payment
                # marker (including legacy pricing_mode=free or default free
                # without a paid shape): restore the saved paid shape instead
                # of staying free.  An established zero tariff
                # (pricing_mode=fixed/tiers with price 0) stays free because
                # 0 means free; an action-level free rule stays free too.
                saved = self._saved_paid_shape(
                    spec, action_key=action_key, action_kind=action_kind)
                if saved is not None:
                    price, tiers, state, issue, mode, source = saved
                    # The recovered paid shape is the active saved pricing
                    # configuration; do not keep reporting ignored dormant
                    # legacy free/zero keys as saved_pricing_*.
                    (saved_mode, saved_price, saved_source,
                     saved_state, saved_issue,
                     saved_free_upto) = self._saved_paid_fields(saved)
                    payment_source = (ps.layer_source.value
                                      if ps.layer_source is not None
                                      else source.value)
        else:
            # No new payment-mode layer: preserve the resolver's normal
            # default-free/legacy/fixed/tier result and describe its actual
            # payment regime without forcing a paid recovery.
            payment_mode = (PAYMENT_MODE_FREE
                            if mode is PricingMode.FREE
                            else PAYMENT_MODE_PAID)
        # A known enabled service/action without an applicable price after a
        # successful config read is free (0) for an ordinary user. Corrupt
        # values, disabled/unknown actions, migration blocks and unreadable
        # configuration never reach this default (state stays INVALID).
        absent_price = (
            state is PriceState.MISSING
            or (state is PriceState.INVALID
                and issue in _FREE_ALLOWED_ABSENT_ISSUES)
        )
        migration_blocks_free = not self._migration_applied()
        if (absent_price and enabled
                and not migration_blocks_free
                and mode is not PricingMode.DISABLED
                and payment_issue is None):
            price, tiers, state, issue = 0, (), PriceState.CONFIGURED, None
            mode = PricingMode.FREE
            source = ConfigSource.DEFAULT_FREE
            free_upto = None
            if ps.layer_mode is None and not ps.issue:
                # No explicit payment-mode decision exists: report the actual
                # effective regime (free) instead of a stale paid label.
                payment_mode = PAYMENT_MODE_FREE
                payment_source = source.value
        if mode is PricingMode.DISABLED:
            enabled = False
        revision = _revision(
            spec=spec, enabled=enabled, price=price, price_state=state,
            tiers=tiers, pack_size=pack_size, pricing_mode=mode,
            pricing_source=source, action_key=action_key,
            free_upto_seconds=free_upto, action_kind=action_kind,
            indefinite_blocked=indefinite_blocked,
            payment_mode=payment_mode, payment_source=payment_source,
            payment_override=payment_override,
            global_payment_mode=ps.shop_mode)
        return EffectiveProduct(
            spec=spec, enabled=enabled, price_xtr=price, price_state=state,
            duration_seconds=spec.default_duration_seconds,
            revision=revision, tiers=tuple(tiers), pack_size=pack_size,
            pricing_mode=mode, pricing_source=source,
            enabled_source=enabled_source, pricing_issue=issue,
            action_key=action_key, free_upto_seconds=free_upto,
            action_kind=action_kind, indefinite_blocked=indefinite_blocked,
            payment_mode=payment_mode, payment_source=payment_source,
            payment_override=payment_override, payment_issue=payment_issue,
            global_payment_mode=ps.shop_mode,
            saved_pricing_mode=saved_mode, saved_price_xtr=saved_price,
            saved_pricing_source=saved_source,
            saved_price_state=saved_state,
            saved_pricing_issue=saved_issue,
            saved_free_upto_seconds=saved_free_upto,
        )

    @staticmethod
    def _saved_paid_fields(shape: tuple[int | None, tuple[PriceTier, ...],
                                      PriceState, str | None, PricingMode,
                                      ConfigSource]
                           ) -> tuple[str | None, int | None, str | None,
                                      PriceState, str | None, int | None]:
        """Editor-facing saved paid fields for a recovered paid shape."""
        price, tiers, state, issue, mode, source = shape
        return (
            mode.value,
            (int(price) if state is PriceState.CONFIGURED
             and price is not None and not tiers else None),
            source.value if source is not None else None,
            state,
            issue,
            None,
        )

    def _saved_paid_shape(
            self, spec: ProductSpec, *, action_key: str | None = None,
            action_kind: str | None = None
    ) -> tuple[int | None, tuple[PriceTier, ...],
               PriceState, str | None, PricingMode,
               ConfigSource] | None:
        """Recover the saved paid shape when a paid layer overrides old free.

        The legacy free marker (``pricing_mode=free`` / explicit legacy zero)
        is not a paid shape.  Tiers and a positive fixed price are checked in
        local scope first, then global scope; absent/corrupt values are never
        silently converted to free.  A one-shot moderation action never takes
        the duration grid as its saved price.
        """
        levels: list[tuple[str, ConfigSource]] = []
        if self._scope.chat_id is not None:
            levels.append(("local", ConfigSource.CHAT_PRODUCT))
        levels.append(("global", ConfigSource.GLOBAL_PRODUCT))

        def _read(key: str, kind: str) -> Any:
            if kind == "local":
                present, raw = self._local(key)
                return raw if present else _MISSING
            return self._global(key, _MISSING)

        one_shot = (spec.key is ProductKey.MODERATION
                    and action_kind == "one_shot")
        if not one_shot:
            for kind, source in levels:
                raw = _read(spec.tiers_setting_key, kind)
                if raw is _MISSING:
                    continue
                tier_state, tiers = _read_tiers(
                    raw, product_key=spec.key.value)
                if tier_state is PriceState.INVALID:
                    return (None, (), PriceState.INVALID, "invalid_tiers",
                            PricingMode.TIERS, source)
                if tier_state is PriceState.CONFIGURED and tiers:
                    return (None, tiers, PriceState.CONFIGURED, None,
                            PricingMode.TIERS, source)

        price_keys = [spec.price_setting_key]
        if spec.key is ProductKey.IMAGE_GENERATION:
            price_keys.insert(0, "billing.image_pack_price_xtr")
        if one_shot:
            # A canonical action price is the saved paid shape of a one-shot
            # action.  This restores a saved action tariff when a newer paid
            # layer overrides an older product-level free marker.
            for kind, source in reversed(levels):
                action_mode_key = moderation_mode_key(
                    moderation_pricing_action(action_key or "") or "")
                if kind == "local":
                    mode_present, mode_raw = self._local(action_mode_key)
                    price_present, raw = self._local(
                        moderation_price_key(
                            moderation_pricing_action(action_key or "") or ""))
                else:
                    mode_raw = self._global(action_mode_key, _MISSING)
                    mode_present = mode_raw is not _MISSING
                    raw = self._global(
                        moderation_price_key(
                            moderation_pricing_action(action_key or "") or ""),
                        _MISSING)
                    price_present = raw is not _MISSING
                token = (self._parse_payment_token(mode_raw)
                         if mode_present and mode_raw not in (None, "")
                         else None)
                if token in ("free", "disabled", "inherit"):
                    continue
                if token not in (None, "fixed", "tiers", "free_upto"):
                    return (None, (), PriceState.INVALID, "invalid_mode",
                            PricingMode.FIXED, source)
                if not price_present:
                    continue
                if raw is None or (isinstance(raw, str) and not raw.strip()):
                    return None
                state, value = _read_price(raw)
                if state is PriceState.INVALID:
                    return (None, (), PriceState.INVALID, "invalid_price",
                            PricingMode.FIXED, source)
                if state is PriceState.CONFIGURED:
                    value = int(value or 0)
                    if value > 0:
                        return (value, (), PriceState.CONFIGURED, None,
                                PricingMode.FIXED, source)
                    return None
            # A compatible product-level fixed price is only a paid shape
            # when no duration grid is the active product tariff.
            grid_state, _grid = self._shared_grid(spec)
            if grid_state is PriceState.CONFIGURED:
                return None
        saw_invalid = False
        invalid_source = ConfigSource.GLOBAL_PRODUCT
        for kind, source in levels:
            for key in price_keys:
                raw = _read(key, kind)
                if raw is _MISSING or raw is None or raw == "":
                    continue
                p_state, p_val = _read_price(raw)
                if p_state is PriceState.INVALID:
                    saw_invalid = True
                    invalid_source = source
                    continue
                if p_state is PriceState.CONFIGURED:
                    value = int(p_val or 0)
                    if value > 0:
                        return (value, (), PriceState.CONFIGURED, None,
                                PricingMode.FIXED, source)
                    # zero is the legacy free sentinel, not a paid shape.
        if saw_invalid:
            return (None, (), PriceState.INVALID, "invalid_price",
                    PricingMode.FIXED, invalid_source)
        if one_shot:
            # No compatible saved paid one-shot price: leave the resolved
            # free default (0) in place.
            return None
        return (None, (), PriceState.INVALID, "fixed_price_missing",
                PricingMode.FIXED, ConfigSource.GLOBAL_PRODUCT)

    def _image_effective(self, spec: ProductSpec) -> EffectiveProduct:
        from services import image_credits

        enabled, enabled_source = self._resolve_enabled(spec, None)
        stars_raw = self._raw(image_credits.STARS_ENABLED_KEY, _MISSING)
        if stars_raw not in (_MISSING, None, ""):
            enabled = bool(enabled and _read_bool(stars_raw, True))
        raw_pack = self._raw(image_credits.PACK_SIZE_KEY, _MISSING)
        if raw_pack in (_MISSING, None, ""):
            pack_size = image_credits.DEFAULT_PACK_SIZE
        else:
            parsed_pack = None
            if isinstance(raw_pack, int) and not isinstance(raw_pack, bool):
                parsed_pack = raw_pack if raw_pack > 0 else None
            elif isinstance(raw_pack, str) and raw_pack.strip().isdigit():
                parsed_pack = int(raw_pack.strip()) or None
            pack_size = parsed_pack or image_credits.DEFAULT_PACK_SIZE

        stored_problem = self._stored_product_pricing_issue(spec)
        if stored_problem is not None:
            issue, source = stored_problem
            mode = PricingMode.FIXED
        else:
            mode, source, issue = self._action_mode(spec, None)
        if issue:
            state, price, tiers = PriceState.INVALID, None, ()
        elif mode is PricingMode.FREE:
            state, price, tiers = PriceState.CONFIGURED, 0, ()
        elif mode is PricingMode.TIERS:
            state, price, tiers = PriceState.INVALID, None, ()
            issue = "tiers_not_supported"
        elif mode is PricingMode.FIXED and source is not ConfigSource.LEGACY:
            billing_present, billing_raw = self._present(
                source, image_credits.PACK_PRICE_KEY)
            legacy_present, legacy_raw = self._present(
                source, spec.price_setting_key)

            def _price_from_present(present: bool, raw: Any):
                if not present:
                    return PriceState.MISSING, None
                if raw is None or (isinstance(raw, str)
                                   and not raw.strip()):
                    return PriceState.CONFIGURED, 0
                return _read_price(raw)

            billing_state, billing_price = _price_from_present(
                billing_present, billing_raw)
            legacy_state, legacy_price = _price_from_present(
                legacy_present, legacy_raw)
            if billing_state is PriceState.MISSING:
                if legacy_state is PriceState.CONFIGURED:
                    state, price = PriceState.CONFIGURED, int(legacy_price or 0)
                elif legacy_state is PriceState.INVALID:
                    state, price = PriceState.INVALID, None
                    issue = "invalid_price"
                else:
                    state, price = PriceState.INVALID, None
                    issue = "fixed_price_missing"
            elif billing_state is PriceState.INVALID:
                state, price = PriceState.INVALID, None
                issue = "invalid_price"
            else:
                state, price = PriceState.CONFIGURED, int(billing_price or 0)
            tiers = ()
        else:  # LEGACY / DEFAULT_FREE
            legacy_state, legacy_price = _read_price(
                self._global(spec.price_setting_key, _MISSING))
            billing_state, billing_price = _read_price(
                self._global(image_credits.PACK_PRICE_KEY, _MISSING))
            if billing_state is PriceState.MISSING:
                if legacy_state is PriceState.CONFIGURED:
                    state, price = PriceState.CONFIGURED, int(legacy_price or 0)
                elif legacy_state is PriceState.INVALID:
                    state, price = PriceState.INVALID, None
                else:
                    state, price = PriceState.CONFIGURED, 0
            elif billing_state is PriceState.INVALID:
                state, price = PriceState.INVALID, None
            else:
                state, price = PriceState.CONFIGURED, int(billing_price or 0)
            tiers = ()
        return self._finish_effective(
            spec, enabled=enabled, enabled_source=enabled_source,
            price=price, tiers=tuple(tiers), state=state, issue=issue,
            mode=mode, source=source, pack_size=pack_size)

    def _unavailable_effective(self, spec: ProductSpec,
                               action_key: str | None,
                               issue: str) -> EffectiveProduct:
        """Fail-closed effective value used by blocked/unreadable scopes."""
        return EffectiveProduct(
            spec=spec, enabled=False, price_xtr=None,
            price_state=PriceState.INVALID,
            duration_seconds=spec.default_duration_seconds,
            revision=_revision(
                spec=spec, enabled=False, price=None,
                price_state=PriceState.INVALID,
                pricing_mode=PricingMode.FIXED,
                pricing_source=ConfigSource.GLOBAL_PRODUCT,
                action_key=action_key),
            pricing_mode=PricingMode.FIXED,
            pricing_source=ConfigSource.GLOBAL_PRODUCT,
            pricing_issue=issue,
            action_key=action_key)

    # --- effective-настройки/цены --------------------------------------
    def effective(self, product_key: ProductKey | str, *,
                  action_key: str | None = None) -> EffectiveProduct:
        spec = self.get_spec(product_key)
        canonical_action = None
        if spec.key is ProductKey.MODERATION and action_key:
            canonical_action = moderation_action_key({"action_key": action_key})
        try:
            result = self._effective_impl(spec, canonical_action)
            return self._guard_incomplete_migration(
                spec, canonical_action, result)
        except _SettingsReadError:
            logger.warning("[shop-catalog] settings read failed | product=%s | "
                           "action=%s", spec.key.value, canonical_action,
                           exc_info=True)
            return self._unavailable_effective(
                spec, canonical_action, "config_unavailable")

    def _guard_incomplete_migration(
            self, spec: ProductSpec, action_key: str | None,
            effective: EffectiveProduct) -> EffectiveProduct:
        """A mandatory migration not completed cannot authorize free use."""
        if not self._scope.require_migration_for_legacy:
            return effective
        if self._migration_applied():
            return effective
        if (effective.enabled
                and effective.price_state is PriceState.CONFIGURED
                and effective.pricing_mode is PricingMode.FREE):
            return self._unavailable_effective(
                spec, action_key, "config_pending_migration")
        return effective

    def _effective_impl(self, spec: ProductSpec,
                        canonical_action: str | None) -> EffectiveProduct:
        if (spec.key is ProductKey.MODERATION and canonical_action is None
                and self._moderation_canonical_rules_present()):
            return self.moderation_reference()
        scope_unavailable = (self._scope.chat_id is not None
                             and not self._scope.available)
        blocked_state = self._scope.migration_state
        product_blocked = spec.key.value in (self._scope.migration_blocked
                                             or ())
        hard_blocked = blocked_state in _HARD_MIGRATION_BLOCKED_STATES
        local_override_allowed = (
            blocked_state == "blocked_unattributed_paid" and product_blocked)
        if spec.key is ProductKey.IMAGE_GENERATION:
            effective = self._image_effective(spec)
            if scope_unavailable:
                return replace_effective_issue(
                    effective, "scope_unavailable")
            if ((product_blocked or hard_blocked)
                    and not (local_override_allowed
                             and effective.pricing_source
                             in _LOCAL_PRICING_SOURCES)):
                return replace_effective_issue(
                    effective, "config_pending_migration")
            return effective
        if scope_unavailable:
            return self._unavailable_effective(
                spec, canonical_action, "scope_unavailable")
        enabled, enabled_source = self._resolve_enabled(spec, canonical_action)
        (price, tiers, state, issue, mode, source, free_upto,
         action_kind, indefinite_blocked) = self._resolve_pricing(
            spec, action_key=canonical_action)
        if ((product_blocked or hard_blocked)
                and not (local_override_allowed
                         and source in _LOCAL_PRICING_SOURCES)):
            return self._unavailable_effective(
                spec, canonical_action, "config_pending_migration")
        if (self._scope.require_migration_for_legacy
                and source is ConfigSource.LEGACY
                and state is PriceState.CONFIGURED
                and (tiers and any(t.price_xtr is not None
                                   and int(t.price_xtr) > 0 for t in tiers)
                     or (not tiers and price is not None
                         and int(price) > 0))):
            return self._unavailable_effective(
                spec, canonical_action, "config_pending_migration")
        if (source in (ConfigSource.GLOBAL_PRODUCT,
                       ConfigSource.GLOBAL_ACTION)
                and self._scope.chat_id is not None):
            tiers = tuple(_dc_replace(tier, inherit=True) for tier in tiers)
        resolved_action = (moderation_pricing_action(canonical_action)
                           if canonical_action else None)
        return self._finish_effective(
            spec, enabled=enabled, enabled_source=enabled_source,
            price=price, tiers=tuple(tiers), state=state, issue=issue,
            mode=mode, source=source, free_upto=free_upto,
            action_key=resolved_action, action_kind=action_kind,
            indefinite_blocked=indefinite_blocked)

    def _moderation_canonical_rules_present(self) -> bool:
        """Whether this scope already uses the canonical action rules.

        Only then is the product-without-action view the shared reference grid.
        Pre-canonical/legacy scopes keep their historical product-level
        resolution (migration compatibility), so existing saved data is not
        reinterpreted until the canonical action modes exist.
        """
        for action in MODERATION_DURATION_ACTIONS:
            for key, level in (
                    (moderation_mode_key(action), ConfigSource.CHAT_ACTION),
                    (moderation_mode_key(action), ConfigSource.GLOBAL_ACTION)):
                present, raw = self._present(level, key)
                if present and raw not in (None, ""):
                    return True
        return False

    def moderation_reference(self) -> EffectiveProduct:
        """Reference view of the ONE shared moderation grid (no action chosen)."""
        spec = self.get_spec(ProductKey.MODERATION)
        try:
            result = self._moderation_reference_impl(spec)
            return self._guard_incomplete_migration(spec, None, result)
        except _SettingsReadError:
            logger.warning("[shop-catalog] settings read failed | "
                           "product=moderation | reference", exc_info=True)
            return self._unavailable_effective(
                spec, None, "config_unavailable")

    def _moderation_reference_impl(self, spec: ProductSpec) -> EffectiveProduct:
        scope_unavailable = (self._scope.chat_id is not None
                             and not self._scope.available)
        if scope_unavailable:
            return self._unavailable_effective(
                spec, None, "scope_unavailable")
        blocked_state = self._scope.migration_state
        product_blocked = spec.key.value in (self._scope.migration_blocked
                                             or ())
        hard_blocked = blocked_state in _HARD_MIGRATION_BLOCKED_STATES
        if product_blocked or hard_blocked:
            return self._unavailable_effective(
                spec, None, "config_pending_migration")
        stored_problem = self._stored_product_pricing_issue(spec)
        if stored_problem is not None:
            issue, _source = stored_problem
            return self._unavailable_effective(spec, None, issue)
        enabled, enabled_source = self._resolve_enabled(spec, None)
        local_present, _local_raw = self._local(spec.tiers_setting_key)
        source = (ConfigSource.CHAT_PRODUCT if local_present
                  else ConfigSource.GLOBAL_PRODUCT)
        grid_state, tiers = self._shared_grid(spec)
        free_layer = (self._payment_state(spec).layer_mode
                      == PAYMENT_MODE_FREE)
        if grid_state is PriceState.INVALID:
            if free_layer and self._saved_tiers_absent(spec):
                grid_state, tiers = PriceState.MISSING, ()
            else:
                return self._unavailable_effective(
                    spec, None, "invalid_tiers")
        state = (PriceState.CONFIGURED if grid_state is PriceState.CONFIGURED
                 else PriceState.MISSING)
        issue = None if state is PriceState.CONFIGURED else "tiers_empty"
        if state is not PriceState.CONFIGURED and not free_layer:
            # A missing shared grid is not an error when no enabled duration
            # action actually uses it (all are free/disabled/one-shot only).
            needs_grid = False
            for action in MODERATION_DURATION_ACTIONS:
                try:
                    action_eff = self.effective(
                        ProductKey.MODERATION, action_key=action)
                except Exception:      # noqa: BLE001 — fail closed
                    needs_grid = True
                    break
                if (action_eff.enabled
                        and action_eff.pricing_mode.value
                        in ("tiers", "free_upto")
                        and not action_eff.tiers):
                    needs_grid = True
                    break
            if not needs_grid:
                state = PriceState.CONFIGURED
                issue = None
                return self._finish_effective(
                    spec, enabled=enabled, enabled_source=enabled_source,
                    price=0, tiers=(), state=state, issue=issue,
                    mode=PricingMode.FREE, source=source, action_key=None,
                    action_kind=None, indefinite_blocked=False)
        return self._finish_effective(
            spec, enabled=enabled, enabled_source=enabled_source,
            price=None, tiers=tuple(tiers), state=state, issue=issue,
            mode=PricingMode.TIERS, source=source, action_key=None,
            action_kind=None, indefinite_blocked=False)

    def price_for_duration(self, product_key: ProductKey | str,
                           duration_seconds: int,
                           *, action_key: str | None = None) -> int | None:
        """Текущая цена выбранного тарифа (None — тариф/цена отсутствует)."""
        effective = self.effective(product_key, action_key=action_key)
        if effective.price_state is not PriceState.CONFIGURED:
            return None
        if effective.pricing_mode is PricingMode.FREE:
            return 0
        if effective.has_tiers:
            tier = effective.tier_for(duration_seconds)
            return (None if tier is None or tier.price_xtr is None
                    else int(tier.price_xtr))
        return effective.price_xtr

    def price_snapshot(self, product_key: ProductKey | str, *,
                       action_key: str | None = None) -> PriceSnapshot:
        effective = self.effective(product_key, action_key=action_key)
        return PriceSnapshot(
            product_key=effective.spec.key,
            currency=XTR_CURRENCY,
            price_xtr=effective.price_xtr,
            state=effective.price_state,
            revision=effective.revision,
        )

    # --- доступность/исполнимость --------------------------------------
    def evaluate(self, product_key: ProductKey | str, context: OfferContext, *,
                 duration_seconds: int | None = None,
                 tier_id: str | None = None,
                 directives: Sequence[Directive | str] = (),
                 indefinite: bool = False) -> Offer:
        spec = self.get_spec(product_key)
        action_key = moderation_action_key(context.target)
        effective = self.effective(spec.key, action_key=action_key)
        reasons: list[UnavailableReason] = []
        if (spec.key is ProductKey.MODERATION and action_key
                and action_key not in MODERATION_ACTION_POLICIES):
            # Unknown action ids never become purchasable/executable, not even
            # through the owner-free privilege; the executor has no such
            # capability.
            reasons.append(UnavailableReason.TARGET_UNAVAILABLE)

        if effective.pricing_issue in ("config_unavailable",
                                       "scope_unavailable"):
            reasons.append(UnavailableReason.CONFIG_INCOMPLETE)
        elif effective.pricing_issue == "config_pending_migration":
            reasons.append(UnavailableReason.CONFIG_PENDING_MIGRATION)
        if not self._scope.available:
            # Paid decisions must fail closed when chat_params cannot be read.
            # Keep this separate from INVALID_PRICE so an admin bypass cannot
            # clear it as a "price" reason.
            reasons.append(UnavailableReason.CONFIG_INCOMPLETE)
        if not context.module_enabled:
            reasons.append(UnavailableReason.MODULE_DISABLED)
        if not effective.enabled:
            reasons.append(UnavailableReason.PRODUCT_DISABLED)
        if not context.user_allowed:
            reasons.append(UnavailableReason.NOT_PERMITTED)
        if spec.scope is ProductScope.CHAT and context.chat_id is None:
            reasons.append(UnavailableReason.INVALID_SCOPE)
        if effective.price_state is PriceState.MISSING:
            reasons.append(UnavailableReason.PRICE_MISSING)
        elif effective.price_state is PriceState.INVALID:
            if effective.pricing_issue in (
                    "config_unavailable", "scope_unavailable"):
                reasons.append(UnavailableReason.CONFIG_INCOMPLETE)
            elif effective.pricing_issue == "config_pending_migration":
                reasons.append(UnavailableReason.CONFIG_PENDING_MIGRATION)
            elif effective.pricing_issue == "action_price_missing":
                reasons.append(UnavailableReason.ACTION_PRICE_MISSING)
            else:
                reasons.append(UnavailableReason.INVALID_PRICE)

        # --- canonical term/price selection (owner §10) --------------------
        # chain: base (grid/fixed) -> effective (action free rule) -> payable
        # (verified buyer privilege).  A one-shot action never uses a term.
        tier: PriceTier | None = None
        explicit_indefinite = bool(indefinite)
        indefinite = explicit_indefinite
        duration: int | None = duration_seconds
        base_price: int | None = None
        effective_price: int | None = None
        free_reason = ""
        active_remaining = context.moderation_remaining_seconds
        projected: int | None = None
        action_kind = effective.action_kind
        if spec.key is ProductKey.MODERATION and action_kind == "one_shot":
            duration = 0
            indefinite = False
            base_price = effective.price_xtr
            effective_price = base_price
            if base_price == 0:
                free_reason = "zero_price"
        elif effective.pricing_mode is PricingMode.FREE:
            # Free service/action: any supported supported term (finite or
            # indefinite where the real executor can persist it) is free
            # without requiring a tariff row.  Saved tariffs are not applied.
            if explicit_indefinite:
                duration = 0
                indefinite = True
                if duration_seconds not in (None, 0):
                    reasons.append(UnavailableReason.INVALID_DURATION)
                elif not action_supports_indefinite(
                        effective.spec, effective.action_key):
                    reasons.append(UnavailableReason.INVALID_DURATION)
                else:
                    base_price = 0
                    effective_price = 0
                    free_reason = "action_free"
            else:
                candidate = (effective.tier_by_id(tier_id) if tier_id
                             else None)
                tier_choice = candidate
                if tier_choice is not None and tier_choice.indefinite:
                    if not action_supports_indefinite(
                            effective.spec, effective.action_key):
                        reasons.append(UnavailableReason.INVALID_DURATION)
                    elif duration_seconds not in (None, 0):
                        reasons.append(UnavailableReason.INVALID_DURATION)
                    else:
                        tier = tier_choice
                        indefinite = True
                        duration = 0
                        base_price = 0
                        effective_price = 0
                        free_reason = "action_free"
                else:
                    if tier_id and candidate is None \
                            and duration_seconds is None:
                        reasons.append(UnavailableReason.INVALID_TIER)
                    if tier_choice is not None \
                            and not tier_choice.indefinite:
                        raw_duration = tier_choice.duration_seconds
                    else:
                        raw_duration = (duration_seconds
                                        if duration_seconds is not None
                                        else spec.default_duration_seconds)
                    if raw_duration is None:
                        raw_duration = spec.default_duration_seconds
                    try:
                        duration = _validate_duration(spec, raw_duration)
                    except InvalidDuration:
                        reasons.append(UnavailableReason.INVALID_DURATION)
                        duration = spec.default_duration_seconds
                    if tier_choice is not None and not tier_choice.indefinite:
                        tier = tier_choice
                    base_price = 0
                    effective_price = 0
                    free_reason = "action_free"
                    if duration_seconds is not None                             and duration_seconds not in (None, 0):
                        # explicit duration was validated above
                        pass
        elif explicit_indefinite:
            # An explicit indefinite term is never a finite duration.
            duration = 0
            if duration_seconds not in (None, 0):
                reasons.append(UnavailableReason.INVALID_DURATION)
            elif not action_supports_indefinite(effective.spec,
                                                effective.action_key):
                reasons.append(UnavailableReason.INVALID_DURATION)
            elif not spec.tiers_supported and not effective.has_tiers:
                # A no-tier product with a real unbounded executor (task) keeps
                # its single canonical fixed price basis. There is no tariff
                # to invent, no premium and no forced free: the same
                # ``price_xtr`` setting is used, and 0/NULL keeps its existing
                # free/missing semantics.
                if effective.indefinite_blocked:
                    reasons.append(UnavailableReason.INDEFINITE_UNSUPPORTED)
                else:
                    base_price = effective.price_xtr
                    effective_price = base_price
                    if effective.pricing_mode is PricingMode.FREE:
                        effective_price = 0
                        free_reason = "action_free"
                    elif base_price == 0:
                        free_reason = "zero_price"
            else:
                candidate = (effective.tier_by_id(tier_id) if tier_id
                             else effective.indefinite_tier)
                if candidate is None or not candidate.indefinite:
                    reasons.append(UnavailableReason.INVALID_TIER)
                elif not candidate.is_purchasable:
                    reasons.append(UnavailableReason.TIER_DISABLED)
                elif candidate.indefinite and effective.indefinite_blocked:
                    reasons.append(UnavailableReason.INDEFINITE_UNSUPPORTED)
                else:
                    tier = candidate
                    base_price = candidate.price_xtr
                    effective_price = effective.tier_effective_price(
                        candidate,
                        active_restriction_seconds=active_remaining,
                        active_indefinite=bool(
                            context.moderation_restriction_indefinite))
                    if effective_price == 0:
                        free_reason = effective.free_reason(indefinite=True)
        elif effective.has_tiers:
            if tier_id:
                candidate = effective.tier_by_id(tier_id)
                if candidate is None:
                    reasons.append(UnavailableReason.INVALID_TIER)
            elif duration_seconds is not None:
                candidate = effective.tier_for(duration_seconds)
                if candidate is None:
                    disabled = next(
                        (item for item in effective.tiers
                         if not item.indefinite
                         and item.duration_seconds == duration_seconds),
                        None)
                    reasons.append(
                        UnavailableReason.TIER_DISABLED
                        if disabled is not None
                        else UnavailableReason.INVALID_TIER)
            else:
                candidate = effective.default_tier
                if candidate is None:
                    reasons.append(
                        UnavailableReason.TIER_DISABLED
                        if effective.tiers
                        else UnavailableReason.INVALID_TIER)
            if candidate is not None:
                tier = candidate
                indefinite = bool(candidate.indefinite)
                duration = candidate.duration_seconds
                if not candidate.is_purchasable:
                    reasons.append(UnavailableReason.TIER_DISABLED)
                elif (candidate.indefinite
                      and effective.indefinite_blocked):
                    reasons.append(UnavailableReason.INDEFINITE_UNSUPPORTED)
                elif (candidate.indefinite
                      and not action_supports_indefinite(
                          effective.spec, effective.action_key)):
                    # Never fabricate a far-future/permanent term just to make
                    # an unrepresentable tariff sellable.
                    reasons.append(UnavailableReason.INDEFINITE_UNSUPPORTED)
                else:
                    base_price = candidate.price_xtr
                    effective_price = effective.tier_effective_price(
                        candidate,
                        active_restriction_seconds=active_remaining,
                        active_indefinite=bool(
                            context.moderation_restriction_indefinite))
                    if effective_price == 0:
                        free_reason = effective.free_reason(
                            indefinite=bool(indefinite))
                    if not indefinite and active_remaining is not None:
                        projected = (max(0, int(active_remaining))
                                     + int(duration or 0))
                if indefinite:
                    duration = 0
            if not indefinite:
                try:
                    if duration is None:
                        raise InvalidDuration(
                            spec.key.value, duration,
                            spec.min_duration_seconds,
                            spec.max_duration_seconds)
                    duration = _validate_duration(spec, duration)
                except InvalidDuration:
                    reasons.append(UnavailableReason.INVALID_DURATION)
                    fallback = effective.default_tier_duration
                    duration = (fallback if fallback is not None
                                else spec.default_duration_seconds)
            else:
                duration = 0
        else:
            duration = (spec.default_duration_seconds
                        if duration_seconds is None else duration_seconds)
            try:
                duration = _validate_duration(spec, duration)
            except InvalidDuration:
                reasons.append(UnavailableReason.INVALID_DURATION)
                duration = spec.default_duration_seconds
            base_price = effective.price_xtr
            effective_price = base_price
            if effective.pricing_mode is PricingMode.FREE:
                effective_price = 0
                free_reason = "action_free"
            elif base_price == 0:
                free_reason = "zero_price"

        normalized: list[Directive] = []
        for directive in directives:
            try:
                parsed = directive if isinstance(directive, Directive) else Directive(directive)
            except ValueError:
                reasons.append(UnavailableReason.DIRECTIVE_NOT_ALLOWED)
                continue
            if parsed not in spec.allowed_directives:
                reasons.append(UnavailableReason.DIRECTIVE_NOT_ALLOWED)
                continue
            normalized.append(parsed)

        # SHOP-CONFLICT-MODEL-01: the typed claim view decides replacement
        # eligibility. A live protected/pending claim always blocks; a live
        # exclusive claim blocks unless the caller explicitly allows a valid
        # replacement (auction lane). No blanket occupancy by product name.
        conflict = context.conflict
        replace_allowed = False
        conflict_blocked = False
        if conflict is not None:
            if conflict.state is shop_claims.ConflictState.BLOCKED:
                conflict_blocked = True
            elif conflict.state is shop_claims.ConflictState.EXCLUSIVE:
                if conflict.biddable and not conflict.protected:
                    replace_allowed = True
                else:
                    conflict_blocked = True
        slot_blocked = (spec.slot in (SlotKind.CHAT, SlotKind.GLOBAL)
                        and not context.slot_available)
        if replace_allowed:
            # A replacement is sold at the server-computed auction price.  The
            # old tariff is only a floor: the claim view already applied
            # ``max(tariff, ceil(bid × factor))`` (self/admin cases included).
            # Only the explicit new free payment-mode layer waives that
            # auction price; an action whose own fixed price is 0 (ordinary
            # PricingMode.FREE with GLOBAL_ACTION/CHAT_ACTION source) keeps
            # the existing contract: active paid bids still dominate the base
            # (test_reverse_explicit_free_base_price_stays_valid).
            free_payment_layer = (
                effective.pricing_mode is PricingMode.FREE
                and effective.pricing_source in (
                    ConfigSource.GLOBAL_SHOP_FREE,
                    ConfigSource.GLOBAL_PAYMENT_MODE,
                    ConfigSource.CHAT_PAYMENT_MODE))
            if free_payment_layer:
                if effective_price is None:
                    reasons.append(UnavailableReason.INVALID_PRICE)
                    replace_allowed = False
                else:
                    effective_price = 0
                    free_reason = (effective.free_reason(
                        indefinite=bool(explicit_indefinite))
                        or "action_free")
            else:
                required = conflict.required_xtr if conflict is not None else None
                if required is None or effective_price is None:
                    reasons.append(UnavailableReason.INVALID_PRICE)
                    replace_allowed = False
                else:
                    effective_price = int(required)
                    free_reason = "zero_price" if effective_price == 0 else ""
        if slot_blocked and not replace_allowed:
            reasons.append(UnavailableReason.SLOT_OCCUPIED)
        if conflict_blocked:
            # Reuse the existing typed reason so every current UI keeps
            # refusing instead of silently selling; the structured conflict
            # view carries ``protected_claim``/``vote_in_progress`` detail.
            reasons.append(UnavailableReason.SLOT_OCCUPIED)
        if spec.requires_vote and not context.vote_available:
            reasons.append(UnavailableReason.VOTE_UNAVAILABLE)
        if spec.key is ProductKey.MODERATION and not context.target_available:
            reasons.append(UnavailableReason.TARGET_UNAVAILABLE)
        if spec.key in TARGET_SCOPED_PRODUCTS and normalize_target_params(
                context.target, chat_id=context.chat_id) is None:
            # Moderation/vote grant kind is sensitive: an empty scope would
            # authorize an arbitrary target. Sell only when the typed target
            # is present; otherwise explicitly unavailable.
            reasons.append(UnavailableReason.TARGET_UNAVAILABLE)
        if spec.key in PAYLOAD_PASSTHROUGH_PRODUCTS and context.target:
            payload = normalize_product_payload(
                context.target, chat_id=context.chat_id)
            # personality/task are text-driven; avatar is media-reference
            # driven and legitimately has no text.
            if payload is None or (
                    spec.key in (ProductKey.PERSONALITY, ProductKey.TASK)
                    and not str(payload.get("text") or "").strip()):
                reasons.append(UnavailableReason.TARGET_UNAVAILABLE)
        if not context.executor_available:
            reasons.append(UnavailableReason.EXECUTOR_UNAVAILABLE)

        # Owner privilege waives payment only for a genuinely configured
        # public price. A required price that is missing/invalid is a real
        # configuration error for the owner and an ordinary member alike;
        # only an explicit administrative run keeps its separate waiver.
        # Disabled product, scope, target, vote, slot and executor checks
        # still apply in every case.
        bypass = bool(context.viewer and context.viewer.has_global_bypass)
        admin_run = bool(context.viewer
                         and getattr(context.viewer, "admin_run", False))
        price_configured = (effective.price_state is PriceState.CONFIGURED
                            and effective_price is not None)
        allowed_bypass = bool(bypass and (price_configured or admin_run))
        if allowed_bypass:
            price_reasons = {UnavailableReason.PRICE_MISSING,
                             UnavailableReason.INVALID_PRICE,
                             UnavailableReason.ACTION_PRICE_MISSING}
            if set(reasons) <= price_reasons:
                reasons = []
            if effective_price is None:
                effective_price = 0
        # The privilege waives payment only; it never rewrites the public
        # effective price or the action's free basis.
        payable_price = (0 if allowed_bypass else effective_price)

        if reasons or effective_price is None:
            price_kind = "unavailable"
        elif effective_price == 0:
            price_kind = "free"
        else:
            price_kind = "paid"

        options: list[AuthorizationSource] = []
        if not reasons and payable_price is not None:
            if allowed_bypass:
                options.append(AuthorizationSource.ADMIN_BYPASS)
            elif payable_price == 0:
                options.append(AuthorizationSource.ZERO_PRICE)
            else:
                options.append(AuthorizationSource.STARS)

        scope_chat_id = context.chat_id if spec.scope is ProductScope.CHAT else None
        return Offer(
            product=spec,
            effective=effective,
            price_xtr=payable_price,
            price_state=effective.price_state,
            price_kind=price_kind,
            duration_seconds=duration,
            directives=tuple(normalized),
            scope=spec.scope,
            chat_id=scope_chat_id,
            origin_chat_id=context.chat_id,
            can_purchase=not reasons,
            can_execute=not reasons,
            reasons=tuple(dict.fromkeys(reasons)),
            authorization_options=tuple(options),
            slot_free_at=context.slot_free_at,
            tier=tier,
            indefinite=indefinite,
            conflict=conflict,
            base_price_xtr=base_price,
            effective_price_xtr=effective_price,
            free_reason=free_reason,
            active_restriction_seconds=active_remaining,
            projected_restriction_seconds=projected,
            restriction_revision=context.moderation_restriction_revision,
        )

    def assert_commerce_scope(self, quote: Quote) -> None:
        if not self._enforce_commerce_scope:
            return
        if quote.commerce_chat_id != self._scope.chat_id:
            raise ScopeMismatch(quote.product_key.value,
                                str(self._scope.chat_id),
                                str(quote.commerce_chat_id))

    def quote_freshness(self, quote: Quote,
                        context: OfferContext | None = None) -> QuoteFreshness:
        """Whether the frozen commercial conditions still match the server.

        With ``context`` the exact live offer is resolved again through the
        same ``evaluate`` path, so the action free rule, the current continuous
        restriction, the shared grid price and the free/authorization basis are
        all part of freshness (owner §10/§12). The contextless form is a
        compatibility view for callers that only stored config.
        """
        self.assert_commerce_scope(quote)
        terms = quote.terms if isinstance(quote.terms, Mapping) else {}
        params = terms.get("params")
        action_key = moderation_action_key(
            params if isinstance(params, Mapping) else None)
        effective = self.effective(quote.product_key, action_key=action_key)
        reasons: list[UnavailableReason] = []
        if effective.pricing_issue in ("config_unavailable",
                                       "scope_unavailable"):
            reasons.append(UnavailableReason.CONFIG_INCOMPLETE)
        elif effective.pricing_issue == "config_pending_migration":
            reasons.append(UnavailableReason.CONFIG_PENDING_MIGRATION)
        if not effective.enabled:
            reasons.append(UnavailableReason.PRODUCT_DISABLED)
        if effective.price_state is PriceState.MISSING:
            reasons.append(UnavailableReason.PRICE_MISSING)
        elif effective.price_state is PriceState.INVALID:
            if effective.pricing_issue in (
                    "config_unavailable", "scope_unavailable"):
                reasons.append(UnavailableReason.CONFIG_INCOMPLETE)
            elif effective.pricing_issue == "config_pending_migration":
                reasons.append(UnavailableReason.CONFIG_PENDING_MIGRATION)
            else:
                reasons.append(
                    UnavailableReason.ACTION_PRICE_MISSING
                    if effective.pricing_issue == "action_price_missing"
                    else UnavailableReason.INVALID_PRICE)
        auction_quote = isinstance(terms.get("replace"), Mapping)
        authorization_matches = True
        if context is not None:
            bypass = bool(context.viewer
                          and context.viewer.has_global_bypass)
            admin_run = bool(context.viewer
                             and getattr(context.viewer, "admin_run", False))
            price_configured = (
                effective.price_state is PriceState.CONFIGURED)
            price_reasons = {UnavailableReason.PRICE_MISSING,
                             UnavailableReason.INVALID_PRICE,
                             UnavailableReason.ACTION_PRICE_MISSING}
            if (bypass and (price_configured or admin_run)
                    and set(reasons) <= price_reasons):
                # The verified privilege waives a configured public price (or
                # the explicit admin run); execution checks remain below.
                reasons = []
            frozen_tier = terms.get("tier")
            frozen_tier_id = (
                frozen_tier.get("tier_id")
                if isinstance(frozen_tier, Mapping) else None)
            if not frozen_tier_id and isinstance(terms.get("tier_id"), str):
                frozen_tier_id = terms.get("tier_id")
            current = self.evaluate(
                quote.product_key, context,
                duration_seconds=(0 if quote.indefinite
                                  else quote.duration_seconds),
                tier_id=frozen_tier_id,
                directives=quote.directives,
                indefinite=bool(quote.indefinite))
            if not current.can_execute:
                reasons.extend(current.reasons)
            if auction_quote:
                price_matches = current.price_xtr == quote.actual_price_xtr
            else:
                price_matches = (
                    current.effective_price_xtr == quote.list_price_xtr)
            revision_matches = (current.effective.revision
                                == quote.pricing_revision)
            options = tuple(current.authorization_options or ())
            if AuthorizationSource.ADMIN_BYPASS in options:
                current_auth = AuthorizationSource.ADMIN_BYPASS
            elif current.price_xtr == 0:
                current_auth = AuthorizationSource.ZERO_PRICE
            else:
                current_auth = AuthorizationSource.STARS
            authorization_matches = (
                current_auth is quote.authorization_source
                and (quote.authorization_source is not
                     AuthorizationSource.STARS
                     or current.price_xtr == quote.actual_price_xtr))
            frozen_pricing = terms.get("pricing")
            frozen_revision = (
                frozen_pricing.get("restriction_revision")
                if isinstance(frozen_pricing, Mapping) else None)
            restriction_matches = (
                frozen_revision is None
                or (current.restriction_revision is not None
                    and int(current.restriction_revision)
                    == int(frozen_revision)))
            return QuoteFreshness(
                product_key=quote.product_key,
                price_matches=price_matches,
                revision_matches=revision_matches,
                enabled=current.effective.enabled,
                reasons=tuple(dict.fromkeys(reasons)),
                authorization_matches=authorization_matches,
                restriction_matches=restriction_matches)
        if auction_quote:
            # SHOP-AUCTION-01: an auction quote is priced by the frozen replace
            # agreement (holder/revision/bid/required), not by the tariff.  The
            # agreement itself is re-asserted against live claims in
            # ``assert_quote_scope`` and in the payment transaction.
            price_matches = True
        elif effective.has_tiers:
            frozen_tier = terms.get("tier")
            frozen_tier_id = (
                frozen_tier.get("tier_id")
                if isinstance(frozen_tier, Mapping) else None)
            if not frozen_tier_id and isinstance(terms.get("tier_id"), str):
                frozen_tier_id = terms.get("tier_id")
            tier = effective.tier_by_id(frozen_tier_id) if frozen_tier_id else None
            if tier is None and not frozen_tier_id and quote.duration_seconds:
                tier = effective.tier_for(quote.duration_seconds)
            if tier is None:
                reasons.append(UnavailableReason.INVALID_TIER)
                price_matches = False
            elif not tier.is_purchasable:
                reasons.append(UnavailableReason.TIER_DISABLED)
                price_matches = False
            else:
                frozen_pricing = terms.get("pricing")
                active = (frozen_pricing.get("active_restriction_seconds")
                          if isinstance(frozen_pricing, Mapping) else 0)
                try:
                    active_value = (int(active)
                                    if active is not None else None)
                except (TypeError, ValueError):
                    active_value = None
                current_price = effective.tier_effective_price(
                    tier, active_restriction_seconds=active_value,
                    active_indefinite=bool(quote.indefinite))
                price_matches = (
                    current_price is not None
                    and int(current_price) == int(quote.list_price_xtr))
        else:
            current_price = effective.price_xtr
            if effective.pricing_mode is PricingMode.FREE:
                current_price = 0
            price_matches = (effective.price_state is PriceState.CONFIGURED
                             and current_price == quote.list_price_xtr)
        revision_matches = effective.revision == quote.pricing_revision
        return QuoteFreshness(
            product_key=quote.product_key,
            price_matches=price_matches,
            revision_matches=revision_matches,
            enabled=effective.enabled,
            reasons=tuple(dict.fromkeys(reasons)),
            authorization_matches=authorization_matches)

    # --- заморозка предложения -----------------------------------------
    def build_quote(self, product_key: ProductKey | str, context: OfferContext, *,
                    buyer_user_id: int, duration_seconds: int | None = None,
                    tier_id: str | None = None,
                    directives: Sequence[Directive | str] = (),
                    revision: int = 1,
                    quote_id: str | None = None,
                    now: datetime | None = None,
                    indefinite: bool = False) -> Quote:
        if isinstance(buyer_user_id, bool) or not isinstance(buyer_user_id, int):
            raise ShopCatalogError("buyer_user_id must be an integer")
        offer = self.evaluate(product_key, context,
                              duration_seconds=duration_seconds,
                              tier_id=tier_id,
                              directives=directives,
                              indefinite=bool(indefinite))
        viewer = context.viewer
        bypass = bool(viewer and viewer.has_global_bypass)
        admin_run = bool(viewer and getattr(viewer, "admin_run", False))
        price_configured = (offer.price_state is PriceState.CONFIGURED
                            and offer.effective_price_xtr is not None)
        privileged = bool(bypass and (price_configured or admin_run))
        # The owner-free privilege waives payment only for a valid configured
        # public price; an explicit admin run keeps its separate waiver.
        # Missing/invalid required pricing blocks owner and member alike.
        # Execution, voting, target, slot and executor checks are already in
        # ``can_execute``.
        if (not offer.can_execute
                or (not price_configured and not privileged)
                or offer.price_xtr is None):
            raise OfferUnavailable(offer.product.key.value, offer.reasons)
        # ``list_price_xtr`` is the public effective price after the action's
        # free rule (owner §10). The payable amount can be lower only by a
        # verified buyer privilege; the invoice/financial contract uses the
        # actual amount.
        list_price = offer.effective_price_xtr
        if list_price is None:
            list_price = offer.price_xtr
        price = int(offer.price_xtr)
        if privileged:
            authorization = AuthorizationSource.ADMIN_BYPASS
        elif price == 0:
            authorization = AuthorizationSource.ZERO_PRICE
        else:
            authorization = AuthorizationSource.STARS

        actual_price = 0 if authorization in (
            AuthorizationSource.ZERO_PRICE, AuthorizationSource.ADMIN_BYPASS,
        ) else price
        frozen_at = now or datetime.now(timezone.utc)
        commerce_chat_id = (offer.origin_chat_id
                            if offer.origin_chat_id is not None
                            else offer.chat_id)
        terms = {
            "currency": XTR_CURRENCY,
            "scope": offer.scope.value,
            "commerce_chat_id": commerce_chat_id,
            "scope_label": ("Во всех чатах"
                            if offer.scope is ProductScope.GLOBAL
                            else "В выбранном чате"),
            "refund_policy": "voluntary_cancel_after_start_no_refund",
            "vote_policy": ("vote_loss_or_no_quorum_no_refund_after_publication"
                            if offer.product.key in (ProductKey.PERSONALITY_VOTE,
                                                     ProductKey.MODERATION)
                            else "not_applicable"),
            "zero_price_means": "free",
            "tier_label": (offer.tier.display_name if offer.tier else None),
            "tier_id": (offer.tier.tier_id if offer.tier else None),
            "tier_duration_seconds": (
                None if offer.tier is None
                else (None if offer.tier.indefinite
                      else offer.tier.duration_seconds)),
            "indefinite": bool(offer.indefinite),
            "pricing": {
                "mode": offer.effective.pricing_mode.value,
                "source": offer.effective.pricing_source.value,
                "config_revision": offer.effective.revision,
                "price_xtr": offer.price_xtr,
                "enabled": bool(offer.effective.enabled),
                "tier": (offer.tier.as_payload() if offer.tier else None),
                "base_price_xtr": offer.base_price_xtr,
                "effective_price_xtr": offer.effective_price_xtr,
                "payable_price_xtr": offer.price_xtr,
                "free_reason": offer.free_reason,
                "free_upto_seconds": offer.effective.free_upto_seconds,
                "active_restriction_seconds": offer.active_restriction_seconds,
                "restriction_revision": offer.restriction_revision,
                "projected_restriction_seconds": (
                    offer.projected_restriction_seconds),
                "action_kind": offer.effective.action_kind,
            },
        }
        if offer.indefinite:
            # Explicit indefinite term: no logical end, no sub-interval chain
            # and no far-future date. Consumers must render "бессрочно".
            terms["indefinite"] = True
            terms["duration_seconds"] = 0
        elif offer.effective.action_kind == "one_shot":
            # A one-shot action has no service term; the executor performs one
            # mutation. Do not invent a duration or a logical term.
            terms["duration_seconds"] = 0
        elif offer.product.max_term_seconds is not None:
            # Immutable logical term for a multi-sub-interval product
            # (moderation). The applied Telegram call is still <= the
            # per-sub-interval cap in ``max_duration_seconds``.
            terms["logical_term_seconds"] = int(offer.duration_seconds)
            terms["sub_interval_max_seconds"] = int(
                offer.product.max_duration_seconds
                or offer.duration_seconds)
        if context.vote_policy:
            # Additive snapshot; ``terms["vote_policy"]`` remains the refund
            # policy string and is not overwritten.
            terms["vote_policy_snapshot"] = dict(context.vote_policy)
        if context.checkout_confirmation:
            from collections.abc import Mapping as MappingABC
            confirmation = context.checkout_confirmation
            if isinstance(confirmation, MappingABC):
                raw_revision = confirmation.get("revision")
                try:
                    confirm_revision = (
                        int(raw_revision) if raw_revision is not None
                        else None)
                except (TypeError, ValueError):
                    confirm_revision = None
                confirm_action = str(
                    confirmation.get("action") or "").strip().lower()
                if confirm_revision is not None or confirm_action:
                    terms["checkout_confirmation"] = {
                        "revision": confirm_revision,
                        "action": confirm_action,
                    }
        if offer.product.key in TARGET_SCOPED_PRODUCTS:
            params = normalize_target_params(context.target,
                                             chat_id=context.chat_id)
            if params is None:      # evaluate() already rejected this
                raise OfferUnavailable(offer.product.key.value,
                                       (UnavailableReason.TARGET_UNAVAILABLE,))
            terms["params"] = params
        if offer.product.key in PAYLOAD_PASSTHROUGH_PRODUCTS:
            payload = normalize_product_payload(
                context.target, chat_id=context.chat_id)
            if context.target and (
                    payload is None
                    or (offer.product.key in (ProductKey.PERSONALITY,
                                              ProductKey.TASK)
                        and not str(payload.get("text") or "").strip())):
                raise OfferUnavailable(offer.product.key.value,
                                       (UnavailableReason.TARGET_UNAVAILABLE,))
            if payload is not None:
                terms["payload"] = payload
                if offer.product.key in (ProductKey.PERSONALITY,
                                         ProductKey.TASK):
                    # The approved personality/task executors read the frozen
                    # ``terms["target"]``; the shared commercial payload is the
                    # same object, so both contracts see one immutable truth.
                    terms["target"] = payload
        if offer.product.key is ProductKey.IMAGE_GENERATION:
            # IMAGE-STARS-CREDITS-20261107: покупается ПАКЕТ генераций.
            # Immutable snapshot размера пакета и цены; prompt к пакету не
            # требуется и не хранится как команда. Если вызвавший передал
            # origin_request_id/reply, они сохраняются только как контекст
            # будущего запроса (не исполняются самим заказом).
            terms["unit"] = "generation"
            terms["pack_size"] = int(offer.effective.pack_size
                                     or 1)
            terms["pricing_key"] = "billing.image_pack_price_xtr"
            params = normalize_image_target(context.target,
                                            chat_id=context.chat_id)
            if params is not None:
                # Связь с исходным заблокированным запросом: после начисления
                # пакета эффект продолжит ИМЕННО его, пользователь не
                # перенабирает описание. Покупка из витрины (без prompt) эту
                # связь не создаёт.
                if params.get("prompt"):
                    terms["resume_prompt"] = params["prompt"]
                if "reply_to_message_id" in params:
                    terms["reply_to_message_id"] = params["reply_to_message_id"]
                if "origin_request_id" in params:
                    terms["origin_request_id"] = params["origin_request_id"]
        # SHOP-CONFLICT-MODEL-01: freeze the typed claims this purchase would
        # hold plus (when the caller allows replacement) the exact live holder
        # agreement. Invoice/pre-checkout/success re-assert this against live
        # state; the plan is never recompiled after money moved.
        try:
            claims = shop_claims.static_claims(
                offer.product.key.value,
                chat_id=(offer.chat_id or context.chat_id),
                target=context.target,
                now=int(frozen_at.timestamp()))
        except shop_claims.ShopClaimError as exc:
            logger.warning("[shop] claim mapping rejected | product=%s | "
                           "reason=%s", offer.product.key.value,
                           exc.__class__.__name__)
            raise OfferUnavailable(
                offer.product.key.value,
                (UnavailableReason.TARGET_UNAVAILABLE,)) from exc
        if claims:
            terms["claims"] = [claim.as_terms() for claim in claims]
            if offer.product.key is ProductKey.TASK:
                plan = None
                if isinstance(context.target, Mapping):
                    plan = context.target.get("plan")
                    if not isinstance(plan, Mapping) and "steps" in context.target:
                        plan = context.target
                if isinstance(plan, Mapping):
                    terms["plan"] = dict(plan)
        conflict = context.conflict
        if conflict is not None:
            if conflict.state is shop_claims.ConflictState.BLOCKED:
                raise OfferUnavailable(
                    offer.product.key.value,
                    (UnavailableReason.SLOT_OCCUPIED,))
            if conflict.state is shop_claims.ConflictState.EXCLUSIVE:
                if not conflict.biddable:
                    raise OfferUnavailable(
                        offer.product.key.value,
                        (UnavailableReason.SLOT_OCCUPIED,))
                # The accepted replacement agreement is the accepted bid: a
                # later change of holder/revision/bid/price makes this quote
                # stale.  A reverse-moderation agreement (owner §5) is the
                # claims owner's full frozen agreement (all affected
                # contribution ids/revisions + policy/factor/tariff); keep it
                # intact instead of reducing it to one holder.
                agreement = getattr(conflict, "agreement", None)
                if isinstance(agreement, Mapping):
                    replace_terms = dict(agreement)
                else:
                    replace_terms = shop_claims.replacement_terms(conflict)
                replace_terms["required_xtr"] = conflict.required_xtr
                replace_terms["factor_millis"] = int(conflict.factor_millis)
                replace_terms["tier_price_xtr"] = conflict.tier_price_xtr
                terms["replace"] = replace_terms
        return Quote(
            quote_id=quote_id or secrets.token_hex(12),
            revision=int(revision),
            product_key=offer.product.key,
            scope=offer.scope,
            chat_id=offer.chat_id,
            origin_chat_id=offer.origin_chat_id,
            duration_seconds=offer.duration_seconds,
            directives=offer.directives,
            list_price_xtr=int(list_price),
            actual_price_xtr=actual_price,
            currency=XTR_CURRENCY,
            authorization_source=authorization,
            pricing_revision=offer.effective.revision,
            nonce=secrets.token_urlsafe(12),
            terms=terms,
            frozen_at=frozen_at,
            tier_label=offer.tier.display_name if offer.tier else None,
            indefinite=bool(offer.indefinite),
        )

    def assert_quote_scope(self, quote: Quote, context: OfferContext) -> None:
        self.assert_commerce_scope(quote)
        # The commerce chat is the origin chat for every product, including a
        # GLOBAL product sold from a group. Confirm/invoice must use the same
        # chat the quote was frozen in; only the scope (chat vs global) is
        # product-defined.
        if context.chat_id != quote.commerce_chat_id:
            raise ScopeMismatch(quote.product_key.value,
                                str(quote.commerce_chat_id),
                                str(context.chat_id))
        if quote.scope is ProductScope.CHAT:
            if context.chat_id is None or context.chat_id != quote.chat_id:
                raise ScopeMismatch(quote.product_key.value, str(quote.chat_id),
                                    str(context.chat_id))
        elif quote.scope is not ProductScope.GLOBAL:
            raise ScopeMismatch(quote.product_key.value, "chat|global",
                                quote.scope.value)
        # SHOP-CONFLICT-MODEL-01: the frozen replace/claim agreement is part
        # of the quote scope. A stale bid is a typed refusal here (invoice,
        # pre-checkout and success all call this through the same path).
        terms = quote.terms if isinstance(quote.terms, Mapping) else {}
        conflict = context.conflict
        shop_claims.assert_context_claims(
            terms, conflict, order_id=str(quote.quote_id or ""))
