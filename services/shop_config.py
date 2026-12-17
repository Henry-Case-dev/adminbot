"""SHOP-CHAT-CONFIG-CORE-01 — единственная точка разрешения магазина по чату.

Контракт (`plans/features/shop-chat-config/architecture-2026-12-05.md` §2/§4):

* глобальные коммерческие значения читаются из существующего ``bot_settings``
  (``ConfigCache``/``hot_config``);
* локальные значения — из ``chat_profiles.chat_params.overrides`` через
  ``ChatParamsCache``;
* ``ShopScope`` фиксирует область один раз; ``ShopCatalog`` не принимает
  произвольный ``chat_id`` в каждом методе;
* режимы ``inherit/free/fixed/tiers`` явные: ``NULL``/пустой массив не
  определяют режим, «битая конфигурация» — ``INVALID``, а не бесплатно.

Модуль не создаёт второй каталог, второй платёжный контур и не пишет в
production-состояние. Запись выполняет существующий ``set_chat_params`` /
``ConfigCache``.
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Awaitable, Callable, Mapping

from services import hot_config as hot

logger = logging.getLogger(__name__)


class PricingMode(str, Enum):
    INHERIT = "inherit"
    FREE = "free"
    FIXED = "fixed"
    TIERS = "tiers"
    #: Moderation long-action rules (owner 2026-12-10 §6).  They are valid only
    #: on an action row; a product-level mode using them is invalid.
    FREE_UPTO = "free_upto"
    DISABLED = "disabled"


class ConfigSource(str, Enum):
    CHAT_ACTION = "chat_action"
    GLOBAL_ACTION = "global_action"
    CHAT_PRODUCT = "chat_product"
    GLOBAL_PRODUCT = "global_product"
    LEGACY = "legacy"
    DEFAULT_FREE = "default_free"
    #: Payment-mode layer over the saved paid configuration.
    GLOBAL_SHOP_FREE = "global_shop_free"
    GLOBAL_PAYMENT_MODE = "global_payment_mode"
    CHAT_PAYMENT_MODE = "chat_payment_mode"


MIGRATION_MARKER_KEY = "shop.pricing.migration_2026_12_05"
MIGRATION_SOURCE_KEY = "shop.pricing.migration_2026_12_05.source"
MIGRATION_VERSION = 1

#: Per-chat permission to moderate administrators (owner 2026-12-10 §19).
#: It is a chat_local value only: there is no global fallback, and an
#: unavailable configuration is treated as OFF (the existing admin
#: protection).  The key is written through the canonical chat_params path.
MODERATION_ADMIN_ALLOWED_SETTING_KEY = "shop.moderation.allow_admin_moderation"
MODERATION_AUTHORITY_PRIORITY_SETTING_KEY = "shop.moderation.authority_priority"


def _setting_bool(value: Any) -> bool:
    """Strict boolean for a stored toggle (never ``bool("false")``)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return int(value) != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False

#: PostgreSQL advisory-lock key for global shop config writes and the one-time
#: pricing migration. It serializes the migration marker/apply and the global
#: ``bot_settings`` commercial write path across workers, so a startup
#: migration cannot interleave with an admin save. Stable integer literal —
#: not a quota.
GLOBAL_CONFIG_LOCK_KEY = 0x53484F505F434647  # "SHOP_CFG"

#: Marker states that mean runtime legacy keys are no longer a price source.
#: Each of these writes a complete target/global decision (or an explicit
#: blocked-product list), so blocked products are served fail-closed instead of
#: silently falling back to old global prices.
#:
#: ``blocked_invalid_source`` is intentionally NOT in this set: the migration
#: stopped before deciding any product. The runtime keeps the legacy
#: read-adapter, which preserves the invalid source as INVALID (never free) and
#: avoids turning unrelated products into DEFAULT_FREE.
MIGRATION_APPLIED_STATES = frozenset({
    "applied",
    "blocked_unattributed_paid",
    "blocked_unexpected_local_override",
    "blocked_test_chat_local_shop",
    "blocked_target_missing",
    "blocked_source_mismatch",
})


class ShopConfigError(RuntimeError):
    """Ошибка разрешения конфигурации магазина."""


class ShopScopeUnavailable(ShopConfigError):
    """chat_params недоступны; fail-closed для платных решений."""


def parse_migration_marker(raw: Any) -> dict[str, Any] | None:
    """Нормализует marker (str/JSON/object) в словарь состояния."""
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        return dict(raw)
    if isinstance(raw, str):
        text = raw.strip()
        if not text:
            return None
        try:
            parsed = json.loads(text)
        except (TypeError, ValueError):
            return {"state": text}
        if isinstance(parsed, Mapping):
            return dict(parsed)
        return {"state": str(parsed)}
    return {"state": str(raw)}


def migration_applied(settings: Any) -> bool:
    try:
        raw = settings.get(MIGRATION_MARKER_KEY, None)
    except Exception:      # noqa: BLE001 — unreadable marker = not applied
        return False
    parsed = parse_migration_marker(raw)
    return bool(parsed and str(parsed.get("state") or "") in
                MIGRATION_APPLIED_STATES)


@dataclass(frozen=True)
class ShopScope:
    """Одна зафиксированная область конфигурации магазина.

    ``chat_id=None`` — явный глобальный scope («Весь бот»), не отсутствие
    scope. ``root`` — ``chat_params`` чата (или его ``overrides``); для
    глобального scope — ``{}``.
    """

    chat_id: int | None
    root: Mapping[str, Any] = field(default_factory=dict)
    updated_at: str | None = None
    available: bool = True
    source: str = "global"
    migration_state: str | None = None
    migration_blocked: tuple[str, ...] = ()
    #: Production resolver требует marker для legacy paid moderation. Прямые
    #: тестовые каталоги (scope без resolver) сохраняют legacy-контракт.
    require_migration_for_legacy: bool = False

    @property
    def is_global(self) -> bool:
        return self.chat_id is None

    @property
    def overrides(self) -> Mapping[str, Any]:
        root = self.root if isinstance(self.root, Mapping) else {}
        overrides = root.get("overrides")
        if isinstance(overrides, Mapping):
            return overrides
        return root

    @property
    def migration_applied(self) -> bool:
        return bool(self.migration_state
                    and self.migration_state in MIGRATION_APPLIED_STATES)


def global_scope(*, migration_state: str | None = None) -> ShopScope:
    return ShopScope(chat_id=None, root={}, updated_at=None,
                     available=True, source="global",
                     migration_state=migration_state)


@dataclass(frozen=True)
class ImageCreditSettings:
    pack_size: int
    pack_price_state: tuple[str, int | None]
    stars_enabled: bool
    free_daily: int


ChatParamsReader = Callable[[int], Awaitable[tuple[Mapping[str, Any],
                                                   str | None,
                                                   bool]]]


def _default_chat_params_reader() -> ChatParamsReader:
    async def read(chat_id: int):
        from services import chat_params

        cache = chat_params.get_chat_params_cache()
        if cache is None:
            return {}, None, False
        # ``get_chat_params_full`` used to look available even when the cache
        # could not reach PG (fail-open {}). The checked variant preserves the
        # distinction so the catalog can fail paid decisions closed.
        root, updated_at, available = await cache.get_chat_params_full_checked(
            int(chat_id))
        return root, updated_at, bool(available)

    return read


class ShopConfigResolver:
    """Production-фабрика scoped ``ShopCatalog``.

    Единственный production-конструктор каталога. Прямой ``ShopCatalog(...)``
    вне этого модуля запрещён AST/lint-тестом; в тестах используется явный
    ``ShopScope``/`tests/support/shop_catalog_factory.py``.
    """

    def __init__(
        self,
        *,
        settings: Any | None = None,
        specs: Mapping[Any, Any] | None = None,
        chat_params_reader: ChatParamsReader | None = None,
    ) -> None:
        if settings is None:
            from services.shop_catalog import HotSettingsSource
            settings = HotSettingsSource()
        self._settings = settings
        self._specs = specs
        self._reader = chat_params_reader or _default_chat_params_reader()
        self._roots: dict[int | None, ShopScope] = {}

    @property
    def settings(self) -> Any:
        return self._settings

    @property
    def specs(self) -> Mapping[Any, Any] | None:
        return self._specs

    def _marker_state(self) -> str | None:
        try:
            parsed = parse_migration_marker(
                self._settings.get(MIGRATION_MARKER_KEY, None))
        except Exception:      # noqa: BLE001
            return None
        if not parsed:
            return None
        return str(parsed.get("state") or "") or None

    def _marker_blocked(self) -> tuple[str, ...]:
        try:
            parsed = parse_migration_marker(
                self._settings.get(MIGRATION_MARKER_KEY, None))
        except Exception:      # noqa: BLE001
            return ()
        if not parsed:
            return ()
        blocked = parsed.get("blocked_products")
        if not isinstance(blocked, (list, tuple)):
            return ()
        return tuple(str(item) for item in blocked if str(item))

    def scope_global(self) -> ShopScope:
        scope = global_scope(migration_state=self._marker_state())
        scope = ShopScope(
            chat_id=None, root={}, updated_at=None, available=True,
            source="global", migration_state=scope.migration_state,
            migration_blocked=self._marker_blocked(),
            require_migration_for_legacy=True)
        self._roots[None] = scope
        return scope

    async def scope(self, chat_id: int | None) -> ShopScope:
        """Загрузить chat_params один раз; ``None`` → глобальный scope."""
        if chat_id is None:
            return self.scope_global()
        try:
            root, updated_at, available = await self._reader(int(chat_id))
        except Exception:      # noqa: BLE001 — недоступность = fail-closed
            logger.warning("[shop-config] chat_params reader failed | chat=%s",
                           chat_id, exc_info=True)
            root, updated_at, available = {}, None, False
        scope = ShopScope(
            chat_id=int(chat_id),
            root=dict(root or {}),
            updated_at=updated_at,
            available=bool(available),
            source="chat",
            migration_state=self._marker_state(),
            migration_blocked=self._marker_blocked(),
            require_migration_for_legacy=True,
        )
        self._roots[int(chat_id)] = scope
        return scope

    def cached_scope(self, chat_id: int | None) -> ShopScope | None:
        if chat_id is None:
            return self._roots.get(None)
        return self._roots.get(int(chat_id))

    def catalog_for(self, scope: ShopScope):
        from services.shop_catalog import ShopCatalog

        return ShopCatalog(scope=scope, settings=self._settings,
                           specs=self._specs)

    async def catalog(self, chat_id: int | None):
        return self.catalog_for(await self.scope(chat_id))

    async def invalidate(self, chat_id: int | None) -> None:
        """Сбросить кэш chat_params после записи/по NOTIFY."""
        if chat_id is None:
            self._roots.pop(None, None)
            return
        self._roots.pop(int(chat_id), None)
        try:
            from services import chat_params

            cache = chat_params.get_chat_params_cache()
            if cache is not None:
                await cache.invalidate_chat(int(chat_id))
        except Exception:      # noqa: BLE001 — explicit invalidate is best effort
            logger.info("[shop-config] invalidate skipped | chat=%s", chat_id)

    # --- typed settings facades ---------------------------------------
    async def auction_settings(self, chat_id: int | None):
        from services import shop_auction

        return shop_auction.auction_settings(await self.catalog(chat_id))

    async def vote_policy(self, chat_id: int | None):
        from services import shop_votes

        return shop_votes.vote_policy(source=await self.catalog(chat_id))

    async def image_settings(self, chat_id: int | None) -> ImageCreditSettings:
        from services.shop_catalog import PriceState, ProductKey

        catalog = await self.catalog(chat_id)
        effective = catalog.effective(ProductKey.IMAGE_GENERATION)
        if effective.price_state is PriceState.CONFIGURED:
            state, price = "configured", effective.price_xtr
        elif effective.price_state is PriceState.INVALID:
            state, price = "invalid", None
        else:
            state, price = "missing", None
        free_daily = catalog.setting(
            "limits.image_free_per_user_per_chat_daily", 1)
        try:
            free_daily_int = int(free_daily)
        except (TypeError, ValueError):
            free_daily_int = 1
        return ImageCreditSettings(
            pack_size=int(effective.pack_size or 1),
            pack_price_state=(state, price),
            stars_enabled=bool(effective.enabled),
            free_daily=max(0, free_daily_int),
        )

    # --- synchronous cached setting (notification worker) --------------
    def setting_for(self, chat_id: int | None, key: str,
                    default: Any = None) -> Any:
        """Синхронное чтение для фоновых потребителей.

        Использует уже загруженный scope, иначе глобальное значение. Это тот
        же scope, который загрузил серверный путь; отдельного кэша цен нет.
        """
        scope = self.cached_scope(chat_id)
        overrides = scope.overrides if scope is not None else {}
        if not overrides and chat_id is not None:
            # A background consumer (vote notifier) can run after a restart
            # before any request loaded this chat into ``_roots``. Use the
            # existing ChatParamsCache snapshot (no second cache, no sync PG
            # read) instead of silently falling back to the global value.
            try:
                from services import chat_params

                cache = chat_params.get_chat_params_cache()
                root = (cache.peek_chat_params(int(chat_id))
                        if cache is not None else None)
                if root:
                    overrides = (root.get("overrides")
                                 if isinstance(root, Mapping) else root) or {}
            except Exception:      # noqa: BLE001 — peek is best effort
                overrides = {}
        if key in overrides:
            return overrides.get(key)
        try:
            return self._settings.get(key, default)
        except Exception:      # noqa: BLE001
            return default


_resolver: ShopConfigResolver | None = None


def set_shop_config_resolver(resolver: ShopConfigResolver | None) -> None:
    global _resolver
    _resolver = resolver


def get_shop_config_resolver() -> ShopConfigResolver | None:
    return _resolver


async def admin_authority_priority(chat_id: int) -> bool:
    """Effective «Приоритет над администраторами» flag (default ON).

    Supports the canonical global setting (hot config / bot_settings) and a
    per-chat override in chat_params.overrides. Missing/unreadable config keeps
    the owner default ON; an explicit chat override wins over the global value.
    """
    resolver = _resolver
    if resolver is None:
        return True
    scope = None
    try:
        scope = resolver.cached_scope(int(chat_id))
        if scope is None or not bool(getattr(scope, "available", False)):
            scope = await resolver.scope(int(chat_id))
    except Exception:      # noqa: BLE001 — default ON; never invent OFF
        logger.warning("[shop-config] authority priority scope unavailable | "
                       "chat=%s", chat_id, exc_info=True)
        scope = None
    if scope is not None and bool(getattr(scope, "available", False)):
        overrides = getattr(scope, "overrides", {}) or {}
        if (MODERATION_AUTHORITY_PRIORITY_SETTING_KEY in overrides
                and overrides.get(MODERATION_AUTHORITY_PRIORITY_SETTING_KEY)
                is not None):
            return _setting_bool(
                overrides.get(MODERATION_AUTHORITY_PRIORITY_SETTING_KEY))
    try:
        raw = resolver.settings.get(
            MODERATION_AUTHORITY_PRIORITY_SETTING_KEY, True)
    except Exception:      # noqa: BLE001 — default ON
        return True
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return True
    return _setting_bool(raw)


async def admin_moderation_allowed(chat_id: int) -> bool:
    """Effective per-chat «Разрешить модерацию администраторов» flag.

    The value is a chat-local override only (owner §19: per chat, default
    OFF).  A missing/unavailable configuration is OFF — the existing admin
    protection — never a global fallback.  Reading uses the same ChatParams
    scope/resolver as checkout and the admin editor, so a saved toggle is
    visible to the next server check without a second config source.
    """
    resolver = _resolver
    if resolver is None:
        return False
    try:
        scope = resolver.cached_scope(int(chat_id))
        if scope is None or not bool(getattr(scope, "available", False)):
            scope = await resolver.scope(int(chat_id))
    except Exception:      # noqa: BLE001 — no readable config = protected
        logger.warning("[shop-config] admin moderation flag unavailable | "
                       "chat=%s", chat_id, exc_info=True)
        return False
    if scope is None or not bool(getattr(scope, "available", False)):
        return False
    overrides = getattr(scope, "overrides", {}) or {}
    return _setting_bool(overrides.get(MODERATION_ADMIN_ALLOWED_SETTING_KEY))


__all__ = [
    "ConfigSource",
    "ImageCreditSettings",
    "MIGRATION_APPLIED_STATES",
    "MIGRATION_MARKER_KEY",
    "MIGRATION_SOURCE_KEY",
    "MIGRATION_VERSION",
    "MODERATION_ADMIN_ALLOWED_SETTING_KEY",
    "MODERATION_AUTHORITY_PRIORITY_SETTING_KEY",
    "PricingMode",
    "ShopConfigError",
    "ShopConfigResolver",
    "ShopScope",
    "ShopScopeUnavailable",
    "admin_authority_priority",
    "admin_moderation_allowed",
    "get_shop_config_resolver",
    "global_scope",
    "migration_applied",
    "parse_migration_marker",
    "set_shop_config_resolver",
]
