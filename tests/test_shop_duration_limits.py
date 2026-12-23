"""Shop duration limits — real bases only.

Owner directive §11 (2026-12-04): a shop term may be bounded only by a real
platform window, an owner-configured price grid, or a user-stated term. The
old product maxima (personality 30 d, task 90 d, vote 7 d, avatar 30 d) were
developer constants with no execution basis, so they must no longer reject a
term the effect can actually run. Moderation keeps Telegram's documented
``until_date`` window (30 s … 366 days) because the platform itself turns a
shorter/longer value into a permanent restriction.

These tests drive the real catalog/intake entry points and the real term
helpers; no simplified copy of the product logic is used.
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from handlers.shop_panel import _resolve_natural_duration
from services import shop_moderation_intent as moderation
from services import shop_panel as panel
from services import shop_vote_effects as vote_effects
from services.shop_catalog import (
    InvalidDuration,
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
    UnavailableReason,
)
from services.shop_task_plan import _plan_expiry
from services.shop_votes import VOTE_GRANT_MARGIN_SECONDS, vote_grant_term_seconds
from web.api.shop import _validate_tiers

CHAT_ID = -1005778012842
NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
DAY = 86400


def _values() -> dict[str, object]:
    return {
        f"shop.products.{key.value}.price_xtr": price
        for key, price in (
            (ProductKey.PERSONALITY, 100),
            (ProductKey.TASK, 50),
            (ProductKey.MODERATION, 75),
            (ProductKey.PERSONALITY_VOTE, 150),
            (ProductKey.AVATAR, 80),
        )
    }


def _catalog(values: dict[str, object] | None = None) -> ShopCatalog:
    return ShopCatalog(settings=MappingSettings(values or _values()))


def _ctx(**overrides) -> OfferContext:
    data = {"chat_id": CHAT_ID}
    data.update(overrides)
    return OfferContext(**data)


def _moderation_target() -> dict:
    return {"action": "mute", "user_id": 555}


def _offer(catalog: ShopCatalog, key: ProductKey, duration: int,
           *, target: dict | None = None):
    return catalog.evaluate(key, _ctx(target=target or {}),
                            duration_seconds=duration)


# ── former maxima are accepted where execution supports them ──────────────

@pytest.mark.parametrize("product_key,duration", [
    (ProductKey.PERSONALITY, 45 * DAY),
    (ProductKey.PERSONALITY, 400 * DAY),
    (ProductKey.TASK, 91 * DAY),
    (ProductKey.TASK, 400 * DAY),
    (ProductKey.AVATAR, 45 * DAY),
    (ProductKey.AVATAR, 400 * DAY),
])
def test_former_invented_maxima_are_accepted(product_key, duration):
    catalog = _catalog()
    offer = _offer(catalog, product_key, duration)
    assert UnavailableReason.INVALID_DURATION not in offer.reasons
    assert offer.duration_seconds == duration
    assert offer.can_purchase


def test_community_vote_accepts_term_longer_than_old_week_cap():
    catalog = _catalog()
    offer = _offer(catalog, ProductKey.PERSONALITY_VOTE, 45 * DAY,
                   target={"action": "vote_publish"})
    assert UnavailableReason.INVALID_DURATION not in offer.reasons
    assert offer.duration_seconds == 45 * DAY
    assert offer.can_purchase


def test_offer_without_tiers_does_not_clamp_user_term():
    """The panel's example list (1/7/30 d) is documentation, not a limit."""
    catalog = _catalog()
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert effective.tiers == ()
    service = SimpleNamespace(catalog=catalog)
    assert _resolve_natural_duration(
        service, ProductKey.PERSONALITY, 45 * DAY) == 45 * DAY
    assert _resolve_natural_duration(
        service, ProductKey.PERSONALITY, 400 * DAY) == 400 * DAY


# ── genuine platform limit still rejected with an honest reason ───────────

def test_moderation_keeps_telegram_platform_window():
    catalog = _catalog()
    accepted = _offer(catalog, ProductKey.MODERATION, 300 * DAY,
                      target=_moderation_target())
    assert UnavailableReason.INVALID_DURATION not in accepted.reasons
    assert accepted.duration_seconds == 300 * DAY

    boundary = _offer(catalog, ProductKey.MODERATION, 366 * DAY,
                      target=_moderation_target())
    assert UnavailableReason.INVALID_DURATION not in boundary.reasons

    # A 400-day finite term is a real chain of bounded Telegram sub-intervals.
    chained = _offer(catalog, ProductKey.MODERATION, 400 * DAY,
                     target=_moderation_target())
    assert UnavailableReason.INVALID_DURATION not in chained.reasons
    spec = catalog.get_spec(ProductKey.MODERATION)
    too_long = _offer(catalog, ProductKey.MODERATION,
                      int(spec.max_term_seconds) + 1,
                      target=_moderation_target())
    assert UnavailableReason.INVALID_DURATION in too_long.reasons

    # 30 s is inside Telegram's permanent-restriction band once the call is
    # sent; 60 s leaves a real 30 s margin. The minimum is 60 s, not 30 s.
    boundary_min = _offer(catalog, ProductKey.MODERATION, 60,
                          target=_moderation_target())
    assert UnavailableReason.INVALID_DURATION not in boundary_min.reasons

    for unsafe in (29, 30, 59):
        too_short = _offer(catalog, ProductKey.MODERATION, unsafe,
                           target=_moderation_target())
        assert UnavailableReason.INVALID_DURATION in too_short.reasons, unsafe


def test_moderation_intake_reports_platform_boundary_honestly():
    reply = moderation.ReplyTarget(user_id=555, name="target")
    spec_max = _catalog().get_spec(
        ProductKey.MODERATION).max_duration_seconds
    assert spec_max == 366 * DAY

    intent, reason, _ = moderation.build_intent(
        moderation.ParsedIntent(capability=moderation.CAP_MUTE,
                                duration_seconds=300 * DAY),
        reply=reply, buyer_user_id=777, fallback_seconds=None,
        max_seconds=int(spec_max or 0), proposal_text="мут на 300 дней")
    assert reason == "" and intent.duration_seconds == 300 * DAY

    intent, reason, _ = moderation.build_intent(
        moderation.ParsedIntent(capability=moderation.CAP_MUTE,
                                duration_seconds=400 * DAY),
        reply=reply, buyer_user_id=777, fallback_seconds=None,
        max_seconds=int(spec_max or 0), proposal_text="мут на 400 дней")
    assert intent is None and reason == "duration_too_long"


# ── owner-configured price grid is preserved ──────────────────────────────

def test_owner_tier_grid_still_requires_an_exact_tier():
    values = _values()
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 7 * DAY, "price_xtr": 150, "label": "7 дней"}]
    catalog = _catalog(values)

    sold = _offer(catalog, ProductKey.PERSONALITY, 7 * DAY)
    assert sold.can_purchase and sold.price_xtr == 150

    not_in_grid = _offer(catalog, ProductKey.PERSONALITY, 45 * DAY)
    assert UnavailableReason.INVALID_TIER in not_in_grid.reasons
    assert not_in_grid.price_xtr is None


def test_owner_can_now_save_a_tier_past_the_old_personality_cap():
    spec = _catalog().get_spec(ProductKey.PERSONALITY)
    saved = _validate_tiers(
        spec, [{"duration_seconds": 45 * DAY, "price_xtr": 120,
                "label": "45 дней"}])
    assert saved[0]["duration_seconds"] == 45 * DAY


def test_owner_tier_must_be_storable_and_renderable():
    spec = _catalog().get_spec(ProductKey.PERSONALITY)
    with pytest.raises(Exception) as exc:
        _validate_tiers(
            spec, [{"duration_seconds": 10 ** 19, "price_xtr": 10,
                    "label": "абсурд"}])
    assert getattr(exc.value, "status_code", None) == 422


def test_owner_tier_above_logical_max_term_is_rejected():
    spec = _catalog().get_spec(ProductKey.MODERATION)
    # Exact finite terms beyond Telegram's per-call 366-day window are valid
    # when auto-renewal can execute the logical term (owner §2.5).
    saved = _validate_tiers(
        spec, [{"duration_seconds": 400 * DAY, "price_xtr": 90,
                "label": "400 дней"}])
    assert saved[0]["duration_seconds"] == 400 * DAY
    # Only the logical term ceiling still rejects an unrepresentable tier.
    with pytest.raises(Exception) as exc:
        _validate_tiers(
            spec, [{"duration_seconds": spec.max_term_seconds + 1,
                    "price_xtr": 90, "label": "слишком долго"}])
    assert getattr(exc.value, "status_code", None) == 422


# ── duplicate panel caps and representability ─────────────────────────────

def test_panel_callback_accepts_owner_tier_above_old_90_day_cap():
    choose = panel.parse_callback(f"sp:nd:deadbeef:{91 * DAY}")
    assert choose is not None and choose.kind == "duration"
    assert choose.duration_seconds == 91 * DAY

    start = panel.parse_callback(f"sp:start:personality:{91 * DAY}")
    assert start is not None and start.kind == "start"
    assert start.duration_seconds == 91 * DAY

    # Shape checks stay; only the invented 90-day cap is gone.
    assert panel.parse_callback("sp:nd:deadbeef:0") is None
    assert panel.parse_callback("sp:start:personality:-1") is None


def test_unrepresentable_duration_rejected_before_quote():
    catalog = _catalog()
    for absurd in (10 ** 19, 10 ** 20, 2 ** 63):
        with pytest.raises(InvalidDuration):
            catalog.validate_duration(ProductKey.PERSONALITY, absurd)
    # A genuinely long but representable term still passes the technical guard.
    assert catalog.validate_duration(ProductKey.PERSONALITY, 400 * DAY) == (
        400 * DAY)
    assert catalog.validate_duration(ProductKey.TASK, 400 * DAY) == 400 * DAY


@pytest.mark.asyncio
async def test_legacy_moderation_fallback_uses_platform_max(monkeypatch):
    """Capability-less legacy orders must not keep the old 7-day fallback."""
    async def fake_parse(llm, text, **kwargs):
        return moderation.ParsedIntent(capability=moderation.CAP_MUTE)

    monkeypatch.setattr(moderation, "parse_intent", fake_parse)
    quote = SimpleNamespace(
        duration_seconds=100 * DAY,
        terms={"params": {"proposal": "мут", "target_user_id": 555}})
    order = SimpleNamespace(buyer_user_id=777, quote=quote)

    intent = await vote_effects._intent_for_order(
        order, store=None, llm=None, bot=None)
    assert intent.duration_seconds == 100 * DAY


# ── downstream execution accepts the longer term ──────────────────────────

def test_task_plan_expiry_uses_the_full_purchased_term():
    quote = SimpleNamespace(duration_seconds=91 * DAY)
    order = SimpleNamespace(quote=quote)
    assert _plan_expiry(order, None, int(NOW.timestamp())) == (
        int(NOW.timestamp()) + 91 * DAY)


def test_vote_grant_lifetime_covers_a_long_paid_term():
    assert vote_grant_term_seconds(45 * DAY, poll_seconds=600) == (
        45 * DAY + 600 + VOTE_GRANT_MARGIN_SECONDS)
