"""Shared presentation projection of the canonical shop commercial contract.

Owner directive 2026-12-14 (§2 and the price/tariff consistency amendment):
every surface distinguishes the configured/effective public price from the
buyer's personal privilege and the final payable amount.  This module does not
calculate prices: it only projects the already resolved ``Offer`` /
``EffectiveProduct`` / frozen ``Quote`` facts into one consistent display
contract used by the Telegram panel, the Web/Mini App API and history.

Keeping the projection here prevents each UI from inventing its own
"owner = Бесплатно" shortcut, which hid the real tariff on paid services.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from services.shop_catalog import (
    AuthorizationSource,
    EffectiveProduct,
    MODERATION_ACTION_TITLES,
    MODERATION_DURATION_ACTIONS,
    MODERATION_ONESHOT_ACTIONS,
    Offer,
    PriceState,
    PriceTier,
    ProductKey,
    PricingMode,
    moderation_action_kind,
    moderation_pricing_action,
)

FOR_YOU_FREE = "Для вас бесплатно"


def _plural(value: int, one: str, few: str, many: str) -> str:
    n = abs(int(value or 0))
    mod100 = n % 100
    mod10 = n % 10
    if 11 <= mod100 <= 14:
        return f"{n} {many}"
    if mod10 == 1:
        return f"{n} {one}"
    if 2 <= mod10 <= 4:
        return f"{n} {few}"
    return f"{n} {many}"


def duration_text_short(seconds: int | None) -> str:
    """Compact human duration shared by storefront conditions and previews."""
    try:
        value = int(seconds or 0)
    except (TypeError, ValueError):
        value = 0
    if value <= 0:
        return "0 минут"
    if value % 86400 == 0:
        return _plural(value // 86400, "день", "дня", "дней")
    if value % 3600 == 0:
        return _plural(value // 3600, "час", "часа", "часов")
    return _plural(max(1, value // 60), "минута", "минуты", "минут")


def duration_until_text(seconds: int | None) -> str:
    """Russian genitive form for «Бесплатно до …» (до 1 дня / до 3 дней)."""
    try:
        value = int(seconds or 0)
    except (TypeError, ValueError):
        value = 0
    if value <= 0:
        return "0 минут"
    def _gen(n: int, one_gen: str, many_gen: str) -> str:
        n = abs(int(n))
        mod100 = n % 100
        mod10 = n % 10
        if 11 <= mod100 <= 14:
            return f"{n} {many_gen}"
        if mod10 == 1:
            return f"{n} {one_gen}"
        return f"{n} {many_gen}"
    if value % 86400 == 0:
        return _gen(value // 86400, "дня", "дней")
    if value % 3600 == 0:
        return _gen(value // 3600, "часа", "часов")
    return _gen(max(1, value // 60), "минуты", "минут")


@dataclass(frozen=True)
class PriceDisplay:
    """One buyer-facing price projection derived from a canonical Offer.

    ``public_label`` is the real configured/effective price (never rewritten by
    a personal privilege).  ``privilege_label`` is the compact personal note
    when the privilege actually waives a non-free price.  ``payable_label`` is
    the final amount this buyer pays (zero/Бесплатно for privilege).
    """

    state: str                    # free | paid | privilege_free | unavailable
    public_price_xtr: int | None
    base_price_xtr: int | None
    effective_price_xtr: int | None
    payable_price_xtr: int | None
    public_label: str
    payable_label: str
    privilege_label: str
    free_for_all: bool
    free_reason: str
    owner_privilege: bool


def offer_owner_bypass(offer: Offer | None) -> bool:
    """Whether the server granted the verified personal payment waiver."""
    if offer is None:
        return False
    options = getattr(offer, "authorization_options", ()) or ()
    return AuthorizationSource.ADMIN_BYPASS in tuple(options)


def offer_price_display(offer: Offer | None) -> PriceDisplay:
    """Project the canonical Offer price chain for display.

    The public price comes from ``effective_price_xtr`` (after the action's
    free rule / auction floor) and the configured state.  ``price_xtr`` is the
    payable amount after the verified buyer privilege.  A genuinely free
    service (effective 0) never carries the privilege label.
    """
    if offer is None:
        return PriceDisplay(
            state="unavailable", public_price_xtr=None, base_price_xtr=None,
            effective_price_xtr=None, payable_price_xtr=None,
            public_label="Недоступно", payable_label="Недоступно",
            privilege_label="", free_for_all=False, free_reason="",
            owner_privilege=False)

    bypass = offer_owner_bypass(offer)
    price_state = getattr(offer, "price_state", None)
    effective = getattr(offer, "effective_price_xtr", None)
    base = getattr(offer, "base_price_xtr", None)
    payable_raw = getattr(offer, "price_xtr", None)
    try:
        payable = None if payable_raw is None else int(payable_raw)
    except (TypeError, ValueError):
        payable = None

    configured = price_state is None or price_state is PriceState.CONFIGURED
    # Backward-compatible projection for minimal Offer-like objects built by
    # older callers/tests that only carry price_xtr.
    if effective is None and configured:
        if base is not None:
            effective = base
        elif not bypass and payable is not None:
            effective = payable
    try:
        effective_value = None if effective is None else int(effective)
    except (TypeError, ValueError):
        effective_value = None

    if not configured or effective_value is None or effective_value < 0:
        public_value: int | None = None
        public_label = "Недоступно"
        free_for_all = False
    elif effective_value == 0:
        public_value = 0
        public_label = "Бесплатно"
        free_for_all = True
    else:
        public_value = effective_value
        public_label = f"{effective_value} ★"
        free_for_all = False

    # The personal privilege note describes a real waiver of a valid paid
    # public price. Missing/invalid configuration and genuinely free prices
    # never carry it.
    privilege = bool(bypass and public_value is not None and public_value > 0)
    privilege_label = FOR_YOU_FREE if privilege else ""

    if privilege:
        state = "privilege_free"
        payable_value: int | None = 0
        payable_label = "0 ★"
    elif free_for_all:
        state = "free"
        payable_value = 0
        payable_label = "Бесплатно"
    elif public_value is not None:
        state = "paid"
        # Payable equals the public effective price for an ordinary buyer.
        payable_value = payable if payable is not None else public_value
        payable_label = (f"{public_value} ★"
                         if payable_value == public_value else
                         ("Бесплатно" if payable_value == 0
                          else f"{payable_value} ★"))
    else:
        state = "unavailable"
        payable_value = None
        payable_label = "Недоступно"

    return PriceDisplay(
        state=state,
        public_price_xtr=public_value,
        base_price_xtr=(None if base is None else int(base)),
        effective_price_xtr=effective_value,
        payable_price_xtr=payable_value,
        public_label=public_label,
        payable_label=payable_label,
        privilege_label=privilege_label,
        free_for_all=free_for_all,
        free_reason=str(getattr(offer, "free_reason", "") or ""),
        owner_privilege=privilege,
    )


def product_privilege_label(effective: EffectiveProduct | None, *,
                            owner_privilege: bool) -> str:
    """Compact personal-free note for a product-level payload.

    Shown only when the viewer has the verified privilege and the product has
    a valid configured public price with at least one positive tariff or
    fixed amount. Missing/invalid configuration is an explicit error for
    everyone and genuinely free products carry no privilege label.
    """
    if not owner_privilege or effective is None:
        return ""
    if effective.price_state is not PriceState.CONFIGURED:
        return ""
    if effective.has_tiers:
        prices: list[int] = []
        for tier in effective.tiers:
            if not effective.tier_supported(tier):
                continue
            value = effective.tier_effective_price(
                tier, active_restriction_seconds=0,
                active_indefinite=False)
            if value is not None:
                prices.append(int(value))
        if prices and any(value > 0 for value in prices):
            return FOR_YOU_FREE
        return ""
    if effective.price_xtr is not None and int(effective.price_xtr) > 0:
        return FOR_YOU_FREE
    return ""


def tier_privilege_label(effective: EffectiveProduct, tier: PriceTier, *,
                         owner_privilege: bool) -> str:
    if not owner_privilege:
        return ""
    if effective.price_state is not PriceState.CONFIGURED:
        return ""
    if not effective.tier_supported(tier):
        return ""
    value = effective.tier_effective_price(
        tier, active_restriction_seconds=0, active_indefinite=False)
    if value is None:
        return ""
    return FOR_YOU_FREE if int(value) > 0 else ""


@dataclass(frozen=True)
class OrderPriceDisplay:
    """Purchase-time snapshot projection for history/active orders/refunds."""

    state: str
    public_price_xtr: int | None
    payable_price_xtr: int | None
    public_label: str
    payable_label: str
    privilege_label: str
    display_label: str
    authorization: str


def order_price_display(order: Any) -> OrderPriceDisplay:
    """Display the frozen purchase-time commercial snapshot of an order."""
    payment = getattr(order, "payment", None)
    quote = getattr(order, "quote", None)
    if payment is not None:
        amount = int(getattr(payment, "amount_xtr", 0) or 0)
        label = "Бесплатно" if amount == 0 else f"{amount} ★"
        return OrderPriceDisplay(
            state="free" if amount == 0 else "paid",
            public_price_xtr=amount, payable_price_xtr=amount,
            public_label=label, payable_label=label,
            privilege_label="", display_label=label, authorization="stars")
    if quote is None:
        return OrderPriceDisplay(
            state="unknown", public_price_xtr=None, payable_price_xtr=None,
            public_label="—", payable_label="—", privilege_label="",
            display_label="—", authorization="")
    try:
        public = int(getattr(quote, "list_price_xtr", 0) or 0)
    except (TypeError, ValueError):
        public = 0
    try:
        payable = int(getattr(quote, "actual_price_xtr", 0) or 0)
    except (TypeError, ValueError):
        payable = 0
    auth = getattr(getattr(quote, "authorization_source", None), "value",
                   getattr(quote, "authorization_source", ""))
    auth = str(auth or "")
    if auth == AuthorizationSource.ADMIN_BYPASS.value:
        if public > 0:
            public_label = f"{public} ★"
            return OrderPriceDisplay(
                state="privilege_free", public_price_xtr=public,
                payable_price_xtr=0, public_label=public_label,
                payable_label="0 ★", privilege_label=FOR_YOU_FREE,
                display_label=f"{public_label} · {FOR_YOU_FREE}",
                authorization=auth)
        return OrderPriceDisplay(
            state="free", public_price_xtr=0, payable_price_xtr=0,
            public_label="Бесплатно", payable_label="Бесплатно",
            privilege_label="", display_label="Бесплатно",
            authorization=auth)
    if payable == 0:
        return OrderPriceDisplay(
            state="free", public_price_xtr=public, payable_price_xtr=0,
            public_label="Бесплатно", payable_label="Бесплатно",
            privilege_label="", display_label="Бесплатно",
            authorization=auth)
    label = f"{payable} ★"
    return OrderPriceDisplay(
        state="paid", public_price_xtr=public, payable_price_xtr=payable,
        public_label=label, payable_label=label, privilege_label="",
        display_label=label, authorization=auth)


def _moderation_tier_rows(effective: EffectiveProduct) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for tier in effective.tiers:
        if not effective.tier_supported(tier):
            continue
        public_base = (None if tier.price_xtr is None
                       else int(tier.price_xtr))
        value = effective.tier_effective_price(
            tier, active_restriction_seconds=0, active_indefinite=False)
        if value is None:
            continue
        value = int(value)
        payload = tier.as_payload()
        payload["base_price_xtr"] = public_base
        payload["effective_price_xtr"] = value
        payload["effective_free"] = value == 0
        payload["price_label"] = "Бесплатно" if value == 0 else f"{value} ★"
        payload["storefront_price_label"] = payload["price_label"]
        payload["free_reason"] = (
            effective.free_reason(indefinite=bool(tier.indefinite))
            if value == 0 else "")
        rows.append(payload)
    return rows


def moderation_action_condition_label(
        effective: EffectiveProduct, action_key: str,
        tiers: Sequence[Mapping[str, Any]] | None = None) -> str:
    """Truthful compact commercial condition for one moderation action."""
    kind = effective.action_kind or moderation_action_kind(action_key)
    if kind == "one_shot":
        price = effective.price_xtr
        if price is None:
            return "Недоступно"
        value = int(price)
        return "Бесплатно" if value == 0 else f"{value} ★"
    mode = effective.pricing_mode
    if mode is PricingMode.FREE:
        return "Бесплатно"
    if mode is PricingMode.FREE_UPTO:
        return (f"Бесплатно до {duration_until_text(effective.free_upto_seconds)}"
                ", далее по тарифам")
    if mode is PricingMode.DISABLED:
        return "Отключено"
    if tiers is not None:
        values = [int(row.get("effective_price_xtr", -1))
                  for row in tiers if row.get("effective_price_xtr") is not None]
        if values and all(value == 0 for value in values):
            return "Бесплатно"
    if effective.price_xtr is not None and not effective.tiers:
        value = int(effective.price_xtr)
        return "Бесплатно" if value == 0 else f"{value} ★"
    return "По тарифам"


def moderation_action_display_row(
        effective: EffectiveProduct, action_key: str, *,
        owner_privilege: bool = False) -> dict[str, Any] | None:
    """One available moderation action row, or None when unpurchasable.

    Disabled actions, missing/invalid prices and duration actions without any
    supported tariff are excluded from the user storefront (the admin editor
    reads the full effective/raw configuration separately).
    """
    canonical = moderation_pricing_action(action_key) or str(action_key)
    kind = effective.action_kind or moderation_action_kind(canonical)
    if kind not in ("duration", "one_shot"):
        return None
    if not effective.enabled:
        return None
    if effective.price_state is not PriceState.CONFIGURED:
        return None
    title = MODERATION_ACTION_TITLES.get(canonical, canonical)
    mode = effective.pricing_mode.value

    if kind == "one_shot":
        price = effective.price_xtr
        if price is None or int(price) < 0:
            return None
        value = int(price)
        label = "Бесплатно" if value == 0 else f"{value} ★"
        return {
            "key": canonical,
            "title": title,
            "kind": "one_shot",
            "mode": mode,
            "pricing_mode": mode,
            "free_upto_seconds": None,
            "condition_label": label,
            "price_label": label,
            "price_xtr": value,
            "effective_price_xtr": value,
            "base_price_xtr": value,
            "payable_price_xtr": 0 if owner_privilege else value,
            "privilege_label": FOR_YOU_FREE if owner_privilege and value > 0 else "",
            "tiers": [],
            "available": True,
            "pricing_source": effective.pricing_source.value,
        }

    # Duration action.
    if effective.pricing_mode is PricingMode.DISABLED:
        return None
    if effective.pricing_mode is PricingMode.FREE:
        # A fully free action is available for every supported term without
        # requiring any saved purchasable tariff (saved tariffs are not
        # applied and disabled saved tariffs must not hide the free action).
        return {
            "key": canonical,
            "title": title,
            "kind": "duration",
            "mode": mode,
            "pricing_mode": mode,
            "free_upto_seconds": None,
            "condition_label": "Бесплатно",
            "price_label": "Бесплатно",
            "price_xtr": (0 if effective.price_xtr is None
                          else int(effective.price_xtr)),
            "effective_price_xtr": 0,
            "base_price_xtr": None,
            "payable_price_xtr": 0,
            "privilege_label": "",
            "tiers": [],
            "available": True,
            "pricing_source": effective.pricing_source.value,
        }
    tiers = _moderation_tier_rows(effective)
    if not tiers:
        if effective.has_tiers:
            # A configured shared grid with every duration tier disabled /
            # unavailable is not a purchasable free action: canonical
            # evaluate() rejects it with TIER_DISABLED.  Never advertise an
            # action that cannot be bought merely because pricing_mode is free.
            return None
        # Legacy fixed duration price (pre-canonical scope): keep it visible
        # only when the canonical resolver actually configured a price.
        if effective.price_xtr is None or int(effective.price_xtr) < 0:
            return None
        value = int(effective.price_xtr)
        condition = "Бесплатно" if value == 0 else f"{value} ★"
        return {
            "key": canonical,
            "title": title,
            "kind": "duration",
            "mode": mode,
            "pricing_mode": mode,
            "free_upto_seconds": effective.free_upto_seconds,
            "condition_label": condition,
            "price_label": condition,
            "price_xtr": value,
            "effective_price_xtr": value,
            "base_price_xtr": value,
            "payable_price_xtr": 0 if owner_privilege else value,
            "privilege_label": FOR_YOU_FREE if owner_privilege and value > 0 else "",
            "tiers": [],
            "available": True,
            "pricing_source": effective.pricing_source.value,
        }
    condition = moderation_action_condition_label(
        effective, canonical, tiers)
    paid = any(int(row["effective_price_xtr"]) > 0 for row in tiers)
    return {
        "key": canonical,
        "title": title,
        "kind": "duration",
        "mode": mode,
        "pricing_mode": mode,
        "free_upto_seconds": effective.free_upto_seconds,
        "condition_label": condition,
        "price_label": condition,
        "price_xtr": (None if effective.price_xtr is None
                      else int(effective.price_xtr)),
        "effective_price_xtr": None,
        "base_price_xtr": None,
        "payable_price_xtr": None,
        "privilege_label": FOR_YOU_FREE if owner_privilege and paid else "",
        "tiers": tiers,
        "available": True,
        "pricing_source": effective.pricing_source.value,
    }


def moderation_action_views(catalog: Any, *,
                            owner_privilege: bool = False) -> list[dict[str, Any]]:
    """All currently purchasable moderation actions from the live catalog."""
    rows: list[dict[str, Any]] = []
    for action_key in (*MODERATION_DURATION_ACTIONS,
                       *MODERATION_ONESHOT_ACTIONS):
        try:
            effective = catalog.effective(
                ProductKey.MODERATION, action_key=action_key)
        except Exception:      # noqa: BLE001 — unreadable = not advertised
            continue
        row = moderation_action_display_row(
            effective, action_key, owner_privilege=owner_privilege)
        if row is not None:
            rows.append(row)
    return rows


__all__ = [
    "FOR_YOU_FREE",
    "OrderPriceDisplay",
    "PriceDisplay",
    "duration_text_short",
    "duration_until_text",
    "moderation_action_condition_label",
    "moderation_action_display_row",
    "moderation_action_views",
    "offer_owner_bypass",
    "offer_price_display",
    "order_price_display",
    "product_privilege_label",
    "tier_privilege_label",
]
