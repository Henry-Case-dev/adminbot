"""SHOP-CHAT-CONFIG-CORE-01 §7 — одноразовая миграция коммерческой конфигурации.

Главные инварианты:

* тарифы основного чата — **данные**, а не константы кода: значения читаются
  из фактических ``bot_settings`` и переносятся в ``chat_params.overrides``
  целевого чата;
* глобальный moderation становится явно бесплатным ``free``/0/null, чтобы
  «Тестовая» и все остальные чаты не получили платную цену;
* non-free global вне moderation не размножается без явного attribution;
* fingerprint не совпал → ``blocked_source_mismatch``, marker не ставится,
  ничего не перезаписывается;
* запись идёт одной PG-транзакцией с history/NOTIFY и повтором канонических
  гарантий ``set_chat_params``.

Значения не зашиты в код: migration manifest содержит только известный
``target_chat_id`` и ожидаемый fingerprint. Attribution для остальных товаров
передаётся данными (``SHOP_PRICING_MIGRATION_ATTRIBUTIONS`` JSON).
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Mapping

from services.shop_config import (
    GLOBAL_CONFIG_LOCK_KEY,
    MIGRATION_MARKER_KEY,
    MIGRATION_SOURCE_KEY,
    MIGRATION_VERSION,
)
from services.shop_catalog import (
    MODERATION_ACTION_POLICIES,
    ProductKey,
    PRODUCT_SPECS,
    ShopCatalog,
    MappingSettings,
    PriceState,
    canonicalize_tiers,
)
from services.shop_config import ShopScope

logger = logging.getLogger(__name__)

#: Явный, подтверждённый основной чат. Это данные, не вычисление из
#: TEST_CHAT_ID и не импорт chat_lore.
TARGET_CHAT_ID = -1002661910336

#: Категория bot_settings для новых глобальных ключей.
SETTINGS_CATEGORY = "limits"

#: Fingerprint снимается read-only с production непосредственно перед
#: миграцией. Без него миграция fail-closed.
FINGERPRINT_ENV = "SHOP_PRICING_MIGRATION_FINGERPRINT"
ATTRIBUTIONS_ENV = "SHOP_PRICING_MIGRATION_ATTRIBUTIONS"

_FIXED_ONLY_ACTIONS = tuple(
    action for action, policy in MODERATION_ACTION_POLICIES.items()
    if policy == "fixed_only")
#: Только доказанно существовавшие отдельные fixed-only услуги получают
#: snapshot прежней фактической цены (§2.4.1). Новые действия — явное
#: решение владельца, не миграционная догадка.
_MIGRATE_FIXED_ONLY_ACTIONS: tuple[str, ...] = ("kick", "delete_message")

#: Ключи, которые входят в source snapshot/fingerprint и валидируются
#: preflight-сканом локальных overrides.
_PRICE_KEYS: tuple[str, ...] = tuple(
    key for spec in PRODUCT_SPECS.values()
    for key in (spec.price_setting_key, spec.tiers_setting_key,
                f"shop.products.{spec.key.value}.pricing_mode",
                spec.enabled_setting_key)
) + (
    "billing.image_paid_pack_size",
    "billing.image_pack_price_xtr",
    "billing.image_stars_enabled",
    "limits.image_free_per_user_per_chat_daily",
    "shop.auction.enabled",
    "shop.auction.factor_millis",
    "shop.auction.products",
    "shop.auction.moderation_actions",
    # Per-chat voting policy/user notifications are part of the commercial
    # scope even though they are not prices: the migration snapshot must be
    # complete so a rollback/source mismatch can be audited.
    "shop.votes.poll_seconds",
    "shop.votes.quorum",
    "shop.votes.session_ttl_seconds",
    "shop.votes.adaptive_quorum",
    "shop.votes.microgroup_owner_confirmation",
    "shop.votes.notify.enabled",
    "shop.votes.notify.allow_mass_mentions",
    "shop.votes.notify.allow_pin",
    "shop.votes.notify.require_minimum",
    "shop.votes.notify.reminder_allowed",
    "shop.votes.notify.reminder_lead_seconds",
    "shop.votes.notify.reminder_min_poll_seconds",
    "shop.votes.notify.recent_window_seconds",
    "shop.votes.notify.quiet_hours",
    "shop.votes.notify.max_attempts",
    "shop.votes.notify.claim_stale_seconds",
    "shop.votes.notify.finalize_grace_seconds",
    "shop.votes.notify.send_interval_seconds",
)

_SHOP_LOCAL_PREFIXES = (
    "shop.products.", "shop.moderation.actions.", "shop.auction.",
    "shop.votes.", "billing.image_",
    "limits.image_free_per_user_per_chat_daily",
)


def _json_canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":"), default=str)


def compute_source_fingerprint(global_values: Mapping[str, Any]) -> str:
    """Стабильный отпечаток фактических commercial rows."""
    payload = {key: global_values.get(key) for key in _PRICE_KEYS}
    return hashlib.sha256(_json_canonical(payload).encode("utf-8")).hexdigest()


def _load_attributions() -> dict[str, dict[str, Any]]:
    raw = os.environ.get(ATTRIBUTIONS_ENV, "")
    if not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        logger.warning("[shop-migration] invalid attributions JSON — ignored")
        return {}
    if isinstance(parsed, list):
        return {str(item.get("product")): dict(item) for item in parsed
                if isinstance(item, Mapping) and item.get("product")}
    if isinstance(parsed, Mapping):
        return {str(key): dict(value) for key, value in parsed.items()
                if isinstance(value, Mapping)}
    return {}


def _setting_value(global_values: Mapping[str, Any], key: str,
                   default: Any = None) -> Any:
    return global_values.get(key, default)


def _legacy_catalog(global_values: Mapping[str, Any]) -> ShopCatalog:
    scope = ShopScope(chat_id=None, root={}, updated_at=None, available=True,
                      source="global", migration_state=None)
    return ShopCatalog(
        scope=scope,
        settings=MappingSettings(dict(global_values)),
        allow_unscoped=True,
    )


def _action_legacy_price(catalog: ShopCatalog, action_key: str) -> int | None:
    """Цена, которую старый product-level каталог реально выставлял действию."""
    spec = PRODUCT_SPECS[ProductKey.MODERATION]
    effective = catalog.effective(ProductKey.MODERATION)
    if effective.price_state is not PriceState.CONFIGURED:
        return None
    if effective.has_tiers:
        tier = effective.tier_for(spec.default_duration_seconds)
        if tier is None or tier.price_xtr is None:
            return None
        return int(tier.price_xtr)
    if effective.price_xtr is None:
        return None
    return int(effective.price_xtr)


def _blocked_report(state: str, *, fingerprint: str | None,
                    blocked_products: list[dict[str, Any]] | None = None,
                    local_overrides: list[dict[str, Any]] | None = None,
                    test_local: list[dict[str, Any]] | None = None,
                    source_snapshot: Mapping[str, Any] | None = None,
                    reason: str = "") -> dict[str, Any]:
    return {
        "state": state,
        "reason": reason,
        "fingerprint": fingerprint,
        "source_snapshot_key": MIGRATION_SOURCE_KEY,
        "local_overrides_found": list(local_overrides or []),
        "test_chat_local_shop_keys": list(test_local or []),
        "blocked_products": list(blocked_products or []),
        "products": {},
        "source_snapshot": dict(source_snapshot or {}),
        "chat_patch": {},
        "global_updates": {},
        "marker": None,
    }


@dataclass
class MigrationPlan:
    report: dict[str, Any]
    chat_patch: Mapping[str, Any] = field(default_factory=dict)
    global_updates: Mapping[str, Any] = field(default_factory=dict)
    marker: Mapping[str, Any] | None = None
    set_marker: bool = False

    @property
    def state(self) -> str:
        return str(self.report.get("state") or "")

    @property
    def can_apply(self) -> bool:
        return self.set_marker and bool(
            self.chat_patch or self.global_updates or self.marker)


def plan_shop_pricing_migration(
    *,
    global_values: Mapping[str, Any],
    chat_roots: Mapping[int, Mapping[str, Any]],
    expected_fingerprint: str | None,
    attributions: Mapping[str, Mapping[str, Any]] | None = None,
    target_chat_id: int = TARGET_CHAT_ID,
    test_chat_id: int | None = None,
) -> MigrationPlan:
    """Чистый план миграции (без SQL); пригоден для тестов/отчёта."""
    fingerprint = compute_source_fingerprint(global_values)
    source_snapshot = {key: global_values.get(key) for key in _PRICE_KEYS}
    attributions = dict(attributions or {})
    overrides_by_chat = {
        int(chat_id): dict(
            (root.get("overrides")
             if isinstance(root, Mapping)
             and isinstance(root.get("overrides"), Mapping) else root) or {})
        for chat_id, root in (chat_roots or {}).items()
    }

    # --- preflight: никакие чужие локальные shop-ключи не перезаписываем ---
    local_found: list[dict[str, Any]] = []
    test_local: list[dict[str, Any]] = []
    for chat_id, overrides in overrides_by_chat.items():
        shop_keys = sorted(key for key in overrides
                           if str(key).startswith(_SHOP_LOCAL_PREFIXES))
        if not shop_keys:
            continue
        entry = {"chat_id": int(chat_id), "keys": shop_keys}
        if test_chat_id is not None and int(chat_id) == int(test_chat_id):
            test_local.append(entry)
        elif int(chat_id) != int(target_chat_id):
            local_found.append(entry)

    if expected_fingerprint is not None and str(expected_fingerprint).strip():
        if str(expected_fingerprint).strip() != fingerprint:
            return MigrationPlan(report=_blocked_report(
                "blocked_source_mismatch", fingerprint=fingerprint,
                local_overrides=local_found, test_local=test_local,
                source_snapshot=source_snapshot,
                reason="fingerprint_mismatch"))
    else:
        # Fingerprint обязателен: без него нельзя доказать, что источник —
        # production, а не dev/test.
        return MigrationPlan(report=_blocked_report(
            "blocked_source_mismatch", fingerprint=fingerprint,
            local_overrides=local_found, test_local=test_local,
            source_snapshot=source_snapshot,
            reason="fingerprint_required"))

    if test_local:
        return MigrationPlan(report=_blocked_report(
            "blocked_test_chat_local_shop", fingerprint=fingerprint,
            local_overrides=local_found, test_local=test_local,
            source_snapshot=source_snapshot,
            reason="test_chat_has_local_shop_keys"))
    if local_found:
        return MigrationPlan(report=_blocked_report(
            "blocked_unexpected_local_override", fingerprint=fingerprint,
            local_overrides=local_found, test_local=test_local,
            source_snapshot=source_snapshot,
            reason="unexpected_local_shop_keys"))

    catalog = _legacy_catalog(global_values)

    # Invalid source data can never be translated into a target price/mode:
    # "fixed 0" is not free and must not be written. Block the whole plan so
    # no product is partially freed/applied from an unprovable source.
    invalid_products: list[dict[str, Any]] = []
    for invalid_spec in PRODUCT_SPECS.values():
        invalid_effective = catalog.effective(invalid_spec.key)
        if invalid_effective.price_state is PriceState.INVALID:
            invalid_products.append({
                "product": invalid_spec.key.value,
                "reason": "invalid_source",
                "issue": invalid_effective.pricing_issue,
                "next_action": "owner_configuration",
            })
    if invalid_products:
        return MigrationPlan(report=_blocked_report(
            "blocked_invalid_source", fingerprint=fingerprint,
            blocked_products=invalid_products,
            local_overrides=local_found, test_local=test_local,
            source_snapshot=source_snapshot,
            reason="invalid_source_configuration"))
    target_overrides: dict[str, Any] = dict(
        overrides_by_chat.get(int(target_chat_id), {}))
    global_updates: dict[str, Any] = {}
    products_report: dict[str, Any] = {}
    blocked_products: list[dict[str, Any]] = []

    # --- moderation: перенос фактических значений в основной чат ----------
    moderation = catalog.effective(ProductKey.MODERATION)
    mod_mode = "free"
    mod_price: int | None = 0
    mod_tiers: list[dict[str, Any]] = []
    if moderation.price_state is PriceState.INVALID:
        # Битый источник: не угадываем цену; target остаётся inherit, а
        # глобальный режим фиксирует invalid через fixed без цены.
        mod_mode = "fixed"
        mod_price = None
    elif moderation.has_tiers:
        mod_mode = "tiers"
        mod_price = None
        mod_tiers = [tier.as_payload() for tier in moderation.tiers]
    elif moderation.price_xtr is None:
        mod_mode, mod_price = "free", 0
    elif int(moderation.price_xtr) > 0:
        mod_mode, mod_price = "fixed", int(moderation.price_xtr)
    else:
        mod_mode, mod_price = "free", 0

    target_overrides["shop.products.moderation.pricing_mode"] = mod_mode
    if mod_tiers:
        target_overrides["shop.products.moderation.tiers"] = mod_tiers
        # Сохранённая неактивная цена допустима и переносится как value.
        legacy_price, _ = _read_price_like(
            _setting_value(global_values,
                           PRODUCT_SPECS[ProductKey.MODERATION].price_setting_key))
        if legacy_price is not None:
            target_overrides["shop.products.moderation.price_xtr"] = legacy_price
    else:
        target_overrides.setdefault("shop.products.moderation.price_xtr",
                                    int(mod_price or 0))
        target_overrides["shop.products.moderation.tiers"] = None
    enabled_raw = _setting_value(
        global_values, PRODUCT_SPECS[ProductKey.MODERATION].enabled_setting_key,
        _MISSING_SENTINEL)
    if enabled_raw is not _MISSING_SENTINEL:
        target_overrides["shop.products.moderation.enabled"] = _as_bool(
            enabled_raw, True)

    fixed_actions_migrated: list[str] = []
    requires_configuration: list[str] = []
    for action_key in _MIGRATE_FIXED_ONLY_ACTIONS:
        legacy_price = _action_legacy_price(catalog, action_key)
        if legacy_price is None:
            requires_configuration.append(action_key)
            continue
        target_overrides[
            f"shop.moderation.actions.{action_key}.pricing_mode"
        ] = ("fixed" if int(legacy_price) > 0 else "free")
        target_overrides[
            f"shop.moderation.actions.{action_key}.price_xtr"
        ] = int(legacy_price)
        fixed_actions_migrated.append(action_key)
    # Новые fixed-only действия при product-level tiers не продаются, пока
    # владелец явно не настроит free/fixed.
    if mod_mode == "tiers":
        for action_key in _FIXED_ONLY_ACTIONS:
            if action_key not in _MIGRATE_FIXED_ONLY_ACTIONS \
                    and action_key not in requires_configuration:
                requires_configuration.append(action_key)

    global_updates["shop.products.moderation.pricing_mode"] = "free"
    global_updates[PRODUCT_SPECS[ProductKey.MODERATION].price_setting_key] = 0
    global_updates[PRODUCT_SPECS[ProductKey.MODERATION].tiers_setting_key] = None
    products_report["moderation"] = {
        "source": "global",
        "target_chat_id": int(target_chat_id),
        "mode": mod_mode,
        "fixed_actions_migrated": fixed_actions_migrated,
        "requires_configuration": requires_configuration,
    }

    # --- остальные товары: guard против unattributed paid global ----------
    for spec in PRODUCT_SPECS.values():
        if spec.key is ProductKey.MODERATION:
            continue
        effective = catalog.effective(spec.key)
        is_paid = _effective_is_paid(effective)
        attribution = attributions.get(spec.key.value)
        if is_paid and not attribution:
            blocked_products.append({
                "product": spec.key.value,
                "reason": "unattributed_paid_global",
                "value": effective.price_xtr,
                "tiers": bool(effective.tiers),
                "next_action": "owner_attribution",
            })
            products_report[spec.key.value] = {
                "state": "blocked_unattributed_paid",
                "target_chat_id": None,
                "price_xtr": effective.price_xtr,
                "tiers": bool(effective.tiers),
            }
            continue

        if attribution:
            _copy_product_to_chat(target_overrides, spec, global_values)
            _free_global_product(global_updates, spec)
            products_report[spec.key.value] = {
                "state": "attributed",
                "target_chat_id": int(
                    attribution.get("target_chat_id") or target_chat_id),
            }
            continue

        # free product: материализуем явный режим, значения не размножаем.
        if effective.price_state is PriceState.INVALID:
            global_updates[
                f"shop.products.{spec.key.value}.pricing_mode"
            ] = ("tiers" if effective.has_tiers else "fixed")
        elif effective.has_tiers:
            global_updates[f"shop.products.{spec.key.value}.pricing_mode"] = "tiers"
        elif effective.price_xtr is not None and int(effective.price_xtr) > 0:
            global_updates[f"shop.products.{spec.key.value}.pricing_mode"] = "fixed"
        else:
            global_updates[f"shop.products.{spec.key.value}.pricing_mode"] = "free"
        products_report[spec.key.value] = {
            "state": "free" if not is_paid else "attributed",
            "target_chat_id": None,
            "price_xtr": effective.price_xtr,
        }

    # Image billing: non-free без attribution блокируется отдельно.
    image_paid = _image_is_paid(global_values)
    if image_paid and not (attributions.get("image_generation")):
        if not any(item["product"] == "image_generation"
                   for item in blocked_products):
            blocked_products.append({
                "product": "image_generation",
                "reason": "unattributed_paid_global",
                "value": _setting_value(
                    global_values, "billing.image_pack_price_xtr"),
                "next_action": "owner_attribution",
            })
    elif attributions.get("image_generation"):
        _copy_image_to_chat(target_overrides, global_values)
        for key in ("billing.image_pack_price_xtr",
                    "shop.products.image_generation.price_xtr"):
            global_updates[key] = 0
        global_updates["shop.products.image_generation.tiers"] = None
        global_updates["shop.products.image_generation.pricing_mode"] = "free"

    state = ("blocked_unattributed_paid" if blocked_products
             else "applied")
    report = {
        "state": state,
        "reason": ("unattributed_paid_global" if blocked_products else ""),
        "fingerprint": fingerprint,
        "source_snapshot_key": MIGRATION_SOURCE_KEY,
        "local_overrides_found": local_found,
        "test_chat_local_shop_keys": test_local,
        "blocked_products": blocked_products,
        "products": products_report,
        "source_snapshot": dict(source_snapshot),
        "chat_patch": {key: target_overrides.get(key)
                       for key in sorted(target_overrides)},
        "global_updates": dict(global_updates),
        "marker": {"state": state, "version": MIGRATION_VERSION,
                   "blocked_products": [item["product"]
                                        for item in blocked_products]},
    }
    marker = {
        "state": state,
        "version": MIGRATION_VERSION,
        "fingerprint": fingerprint,
        "blocked_products": [item["product"] for item in blocked_products],
    }
    return MigrationPlan(
        report=report,
        chat_patch={int(target_chat_id): dict(target_overrides)},
        global_updates=dict(global_updates),
        marker=marker,
        set_marker=True,
    )


class _MissingSentinel:
    pass


_MISSING_SENTINEL = _MissingSentinel()


def _read_price_like(raw: Any) -> tuple[int | None, bool]:
    if raw is None or raw == "" or isinstance(raw, _MissingSentinel):
        return None, False
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None, False
    return (value if value >= 0 else None), value >= 0


def _as_bool(raw: Any, default: bool) -> bool:
    if isinstance(raw, bool):
        return raw
    if isinstance(raw, int) and raw in (0, 1):
        return bool(raw)
    if isinstance(raw, str):
        token = raw.strip().lower()
        if token in ("1", "true", "on", "yes", "вкл", "да"):
            return True
        if token in ("0", "false", "off", "no", "выкл", "нет"):
            return False
    return default


def _effective_is_paid(effective: Any) -> bool:
    if effective.price_state is not PriceState.CONFIGURED:
        return False
    if effective.has_tiers:
        return any(tier.price_xtr is not None and int(tier.price_xtr) > 0
                   for tier in effective.tiers)
    return bool(effective.price_xtr and int(effective.price_xtr) > 0)


def _image_is_paid(global_values: Mapping[str, Any]) -> bool:
    price, ok = _read_price_like(
        _setting_value(global_values, "billing.image_pack_price_xtr"))
    legacy, legacy_ok = _read_price_like(
        _setting_value(global_values,
                       "shop.products.image_generation.price_xtr"))
    if price is not None and price > 0:
        return True
    if not ok and legacy_ok and legacy is not None and legacy > 0:
        return True
    return False


def _copy_product_to_chat(target: dict[str, Any], spec: Any,
                          global_values: Mapping[str, Any]) -> None:
    mode = None
    price_raw = _setting_value(global_values, spec.price_setting_key)
    tiers_raw = _setting_value(global_values, spec.tiers_setting_key)
    price, price_ok = _read_price_like(price_raw)
    if tiers_raw not in (None, ""):
        mode = "tiers"
        state, canonical = canonicalize_tiers(
            tiers_raw, product_key=spec.key.value)
        if state is PriceState.CONFIGURED and canonical:
            # Additive legacy migration: deterministic tier ids + explicit
            # order + name from label, price/duration preserved exactly.
            target[spec.tiers_setting_key] = [t.as_payload() for t in canonical]
        else:
            target[spec.tiers_setting_key] = tiers_raw
    elif price_ok and price is not None and price > 0:
        mode = "fixed"
    else:
        mode = "free"
    target[f"shop.products.{spec.key.value}.pricing_mode"] = mode
    if price_ok:
        target[spec.price_setting_key] = price
    elif mode == "free":
        target[spec.price_setting_key] = 0
    enabled = _setting_value(global_values, spec.enabled_setting_key,
                             _MISSING_SENTINEL)
    if enabled is not _MISSING_SENTINEL:
        target[spec.enabled_setting_key] = _as_bool(enabled, True)


def _free_global_product(updates: dict[str, Any], spec: Any) -> None:
    updates[f"shop.products.{spec.key.value}.pricing_mode"] = "free"
    updates[spec.price_setting_key] = 0
    updates[spec.tiers_setting_key] = None


def _copy_image_to_chat(target: dict[str, Any],
                        global_values: Mapping[str, Any]) -> None:
    for key in ("billing.image_paid_pack_size",
                "billing.image_pack_price_xtr",
                "billing.image_stars_enabled",
                "limits.image_free_per_user_per_chat_daily"):
        if key in global_values:
            target[key] = global_values[key]
    target["shop.products.image_generation.pricing_mode"] = "fixed"
    price = _setting_value(global_values, "billing.image_pack_price_xtr")
    if price is not None:
        target["shop.products.image_generation.price_xtr"] = price


# ---------------------------------------------------------------------------
# SQL apply (одна PG-транзакция)
# ---------------------------------------------------------------------------

_SELECT_SETTINGS_SQL = (
    "SELECT key, value FROM bot_settings WHERE key = ANY($1::text[])")
_SELECT_PROFILES_SQL = (
    "SELECT chat_id, chat_params FROM chat_profiles")
_SELECT_PROFILE_FOR_UPDATE_SQL = (
    "SELECT chat_id, chat_params FROM chat_profiles WHERE chat_id = $1 "
    "FOR UPDATE")
_INSERT_PROFILE_SQL = (
    "INSERT INTO chat_profiles (chat_id, chat_params, gates_opt_in) "
    "VALUES ($1, $2::jsonb, false) "
    "ON CONFLICT (chat_id) DO NOTHING")
_UPDATE_PROFILE_SQL = (
    "UPDATE chat_profiles SET chat_params = $2::jsonb, updated_at = now() "
    "WHERE chat_id = $1")
_INSERT_HISTORY_SQL = (
    "INSERT INTO chat_lore_history (chat_id, field, changed_by, old_value, "
    "new_value) VALUES ($1, 'chat_params', $2, $3, $4)")
_NOTIFY_SQL = "SELECT pg_notify('chat_params_updated', $1)"
_UPSERT_SETTING_SQL = (
    "INSERT INTO bot_settings (key, value, category) VALUES ($1, $2::jsonb, $3)"
    " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value,"
    " category = EXCLUDED.category, updated_at = now()")
_UPSERT_MARKER_SQL = (
    "INSERT INTO bot_settings (key, value, category) VALUES ($1, $2::jsonb, $3)"
    " ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value,"
    " category = EXCLUDED.category, updated_at = now()")


def _root_with_layout(raw: Any) -> dict[str, Any]:
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except (TypeError, ValueError):
            raw = {}
    if not isinstance(raw, Mapping):
        raw = {}
    return {
        "v": 1,
        "overrides": dict(raw.get("overrides") or {}),
        "gates": dict(raw.get("gates") or {}),
        "keys": dict(raw.get("keys") or {}),
        "perm_overrides": dict(raw.get("perm_overrides") or {}),
        "meta": dict(raw.get("meta") or {}),
    }


def _decode_setting(value: Any) -> Any:
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return value
    return value


async def run_shop_pricing_migration(
    cache: Any, *, expected_fingerprint: str | None = None,
    attributions: Mapping[str, Mapping[str, Any]] | None = None,
    target_chat_id: int = TARGET_CHAT_ID,
    test_chat_id: int | None = None,
) -> dict[str, Any]:
    """Идемпотентная миграция. Возвращает migration report."""
    if cache is None or not getattr(cache, "pg_available", False):
        return {"state": "skipped_pg_unavailable",
                "reason": "postgres_unavailable"}
    pool = getattr(getattr(cache, "pg", None), "pool", None)
    if pool is None:
        return {"state": "skipped_pg_unavailable",
                "reason": "postgres_pool_missing"}
    if expected_fingerprint is None:
        expected_fingerprint = os.environ.get(FINGERPRINT_ENV, "")
    if attributions is None:
        attributions = _load_attributions()
    if test_chat_id is None:
        try:
            from config.test_environment import TEST_CHAT_ID
            test_chat_id = int(TEST_CHAT_ID)
        except Exception:      # noqa: BLE001 — registry unavailable
            test_chat_id = None

    plan = None
    apply_plan = None
    async with pool.acquire() as conn:
        async with conn.transaction():
            # Serialize with the global shop write path and any other worker
            # starting the same migration. The marker read and the apply must
            # not interleave with an admin save.
            await conn.execute(
                "SELECT pg_advisory_xact_lock($1)", GLOBAL_CONFIG_LOCK_KEY)
            # idempotency: applied or already blocked is a no-op.
            row = await conn.fetchrow(
                "SELECT value FROM bot_settings WHERE key = $1",
                MIGRATION_MARKER_KEY)
            if row is not None:
                current = _decode_setting(row.get("value"))
                state = (current.get("state")
                         if isinstance(current, Mapping) else current)
                if state in ("applied", "blocked_unexpected_local_override",
                             "blocked_test_chat_local_shop"):
                    return {"state": state, "reason": "already_migrated",
                            "marker": current}
                if state == "blocked_unattributed_paid" and not attributions:
                    return {"state": state, "reason": "already_migrated",
                            "marker": current}

            settings_rows = await conn.fetch(
                _SELECT_SETTINGS_SQL, list(_PRICE_KEYS))
            global_values = {
                str(item["key"]): _decode_setting(item["value"])
                for item in settings_rows
            }
            profile_rows = await conn.fetch(_SELECT_PROFILES_SQL)
            chat_roots: dict[int, dict[str, Any]] = {}
            for item in profile_rows:
                root = _root_with_layout(item.get("chat_params"))
                chat_roots[int(item["chat_id"])] = root

            plan = plan_shop_pricing_migration(
                global_values=global_values,
                chat_roots=chat_roots,
                expected_fingerprint=expected_fingerprint,
                attributions=attributions,
                target_chat_id=int(target_chat_id),
                test_chat_id=test_chat_id,
            )
            report = dict(plan.report)
            if plan.state == "blocked_source_mismatch":
                # marker не ставится; ничего не перезаписано.
                logger.warning("[shop-migration] blocked_source_mismatch | "
                               "expected=%s | actual=%s",
                               expected_fingerprint, report.get("fingerprint"))
                return report

            if plan.state.startswith("blocked_"):
                marker = {"state": plan.state, "version": MIGRATION_VERSION,
                          "fingerprint": report.get("fingerprint"),
                          "blocked_products": [
                              item["product"] for item in
                              report.get("blocked_products", [])]}
                if plan.state in ("blocked_unexpected_local_override",
                                  "blocked_test_chat_local_shop"):
                    marker["blocked_products"] = [
                        spec.key.value for spec in PRODUCT_SPECS.values()]
                await _write_marker(conn, marker)
                report["marker_written"] = True
                return report

            # target profile: lock/insert v-1 shell, then merge canonical layout.
            target_row = await conn.fetchrow(
                _SELECT_PROFILE_FOR_UPDATE_SQL, int(target_chat_id))
            if target_row is None:
                await conn.execute(_INSERT_PROFILE_SQL, int(target_chat_id),
                                   json.dumps(_root_with_layout({})))
                target_row = await conn.fetchrow(
                    _SELECT_PROFILE_FOR_UPDATE_SQL, int(target_chat_id))
            if target_row is None:
                report["state"] = "blocked_target_missing"
                report["reason"] = "target_profile_unavailable"
                await _write_marker(conn, {
                    "state": "blocked_target_missing",
                    "version": MIGRATION_VERSION,
                    "blocked_products": [
                        spec.key.value for spec in PRODUCT_SPECS.values()],
                })
                return report
            old_root = _root_with_layout(target_row.get("chat_params"))
            new_root = _root_with_layout(old_root)
            patch = plan.chat_patch.get(int(target_chat_id), {})
            new_root["overrides"] = {**new_root.get("overrides", {}), **patch}
            new_root["meta"] = {**new_root.get("meta", {}),
                                "updated_by": "system:shop_pricing_migration"}
            old_json = json.dumps(old_root, ensure_ascii=False, sort_keys=True)
            new_json = json.dumps(new_root, ensure_ascii=False, sort_keys=True)
            if old_json != new_json:
                await conn.execute(_UPDATE_PROFILE_SQL, int(target_chat_id),
                                   json.dumps(new_root))
                # ``chat_lore_history.changed_by`` is BIGINT. The repo's
                # established system-actor convention is NULL (bot/AI), not a
                # string label; a str here raises asyncpg DataError and rolls
                # the whole migration back.
                await conn.execute(_INSERT_HISTORY_SQL, int(target_chat_id),
                                   None, old_json, new_json)
                await conn.execute(_NOTIFY_SQL, str(int(target_chat_id)))

            for key, value in plan.global_updates.items():
                await conn.execute(_UPSERT_SETTING_SQL, key,
                                   json.dumps(value), SETTINGS_CATEGORY)
            source_snapshot = json.dumps(
                report.get("source_snapshot") or {}, ensure_ascii=False,
                sort_keys=True, default=str)
            await conn.execute(_UPSERT_SETTING_SQL, MIGRATION_SOURCE_KEY,
                               source_snapshot, SETTINGS_CATEGORY)
            await _write_marker(conn, dict(plan.marker or {}))
            report["marker_written"] = True
            report["applied_at"] = "now"

    # После commit: глобальный кэш и chat_params.
    try:
        await cache.reload()
    except Exception:      # noqa: BLE001
        logger.warning("[shop-migration] ConfigCache reload failed",
                       exc_info=True)
    try:
        from services import chat_params
        params_cache = chat_params.get_chat_params_cache()
        if params_cache is not None:
            await params_cache.invalidate_chat(int(target_chat_id))
    except Exception:      # noqa: BLE001
        logger.info("[shop-migration] chat_params invalidate skipped")
    try:
        from services.shop_config import get_shop_config_resolver
        resolver = get_shop_config_resolver()
        if resolver is not None:
            await resolver.invalidate(int(target_chat_id))
            await resolver.invalidate(None)
    except Exception:      # noqa: BLE001
        logger.info("[shop-migration] resolver invalidate skipped")
    logger.info("[shop-migration] %s | products=%d | blocked=%d",
                plan.state if plan is not None else "unknown",
                len((plan.report.get("products") if plan else {}) or {}),
                len((plan.report.get("blocked_products") if plan else []) or []))
    return plan.report if plan is not None else {"state": "unknown"}


async def _write_marker(conn: Any, marker: Mapping[str, Any]) -> None:
    payload = json.dumps(dict(marker), ensure_ascii=False, sort_keys=True)
    await conn.execute(_UPSERT_MARKER_SQL, MIGRATION_MARKER_KEY,
                       payload, SETTINGS_CATEGORY)


__all__ = [
    "ATTRIBUTIONS_ENV",
    "FINGERPRINT_ENV",
    "MigrationPlan",
    "TARGET_CHAT_ID",
    "compute_source_fingerprint",
    "plan_shop_pricing_migration",
    "run_shop_pricing_migration",
]
