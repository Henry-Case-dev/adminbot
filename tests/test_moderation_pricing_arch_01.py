"""MODERATION-PRICING-ARCH-01 deterministic acceptance (owner §25/§26).

Expected prices are written independently here, not copied from the resolver.
"""
from __future__ import annotations

import pytest

from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    PriceState,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_config import ShopScope
from services.shop_config_migrations import (
    plan_moderation_pricing_migration,
)


HOUR = 3600
DAY = 86400
WEEK = 7 * DAY


def _grid():
    return [
        {"tier_id": "t1", "name": "Перевести дух",
         "duration_seconds": HOUR, "price_xtr": 100},
        {"tier_id": "t2", "name": "Потрогать траву",
         "duration_seconds": 6 * HOUR, "price_xtr": 250},
        {"tier_id": "t3", "name": "Небольшой расчилл",
         "duration_seconds": DAY, "price_xtr": 500},
        {"tier_id": "t4", "name": "Детокс",
         "duration_seconds": WEEK, "price_xtr": 1000},
        {"tier_id": "t5", "name": "Ликвидировать",
         "indefinite": True, "price_xtr": 5000},
    ]


def _settings(extra=None):
    values = {
        "shop.products.moderation.tiers": _grid(),
        "shop.moderation.actions.mute.pricing_mode": "tiers",
        "shop.moderation.actions.temp_ban.pricing_mode": "free_upto",
        "shop.moderation.actions.temp_ban.free_upto_seconds": DAY,
        "shop.moderation.actions.media_restrict.pricing_mode": "free",
        "shop.moderation.actions.delete_new_messages.pricing_mode": "disabled",
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.unban.price_xtr": 100,
    }
    values.update(extra or {})
    return values


def _catalog(*, chat_id=-1001, overrides=None, values=None):
    return ShopCatalog(
        scope=ShopScope(
            chat_id=chat_id,
            root={"overrides": dict(overrides or {})},
            available=True,
            source="chat" if chat_id is not None else "global",
            migration_state="applied",
            require_migration_for_legacy=True,
        ),
        settings=MappingSettings(values or _settings()),
    )


def _context(*, chat_id=-1001, action, viewer=None, active=0,
             indefinite_active=False):
    return OfferContext(
        chat_id=chat_id,
        viewer=viewer or ViewerContext(user_id=7),
        target={"action_key": action, "target_user_id": 42},
        moderation_remaining_seconds=active,
        moderation_restriction_indefinite=indefinite_active,
    )


def _offer(catalog, action, *, seconds=None, indefinite=False, active=0,
           viewer=None, chat_id=-1001):
    return catalog.evaluate(
        ProductKey.MODERATION,
        _context(chat_id=chat_id, action=action, viewer=viewer,
                 active=active),
        duration_seconds=(None if indefinite else seconds),
        indefinite=indefinite,
    )


def test_acceptance_price_matrix_matches_owner_scenario():
    catalog = _catalog()

    # mute = tiers: 1h 100, 1d 500, indefinite 5000.
    assert _offer(catalog, "mute", seconds=HOUR).price_xtr == 100
    assert _offer(catalog, "mute", seconds=DAY).price_xtr == 500
    assert _offer(catalog, "mute", indefinite=True).price_xtr == 5000

    # ban = free up to 1 day (inclusive), 7d 1000, indefinite 5000.
    for seconds in (HOUR, 6 * HOUR, DAY):
        offer = _offer(catalog, "temp_ban", seconds=seconds)
        assert offer.price_kind == "free"
        assert offer.price_xtr == 0
        assert offer.free_reason == "free_upto"
    assert _offer(catalog, "temp_ban", seconds=WEEK).price_xtr == 1000
    assert _offer(catalog, "temp_ban", indefinite=True).price_xtr == 5000

    # media restriction = all available terms free.
    assert _offer(catalog, "media_restrict", seconds=HOUR).price_xtr == 0
    assert _offer(catalog, "media_restrict", seconds=WEEK).price_xtr == 0
    assert _offer(catalog, "media_restrict", indefinite=True).price_xtr == 0

    # delete-new-messages = disabled: no new purchase.
    disabled = _offer(catalog, "delete_new_messages", seconds=DAY)
    assert disabled.can_purchase is False
    assert disabled.price_kind == "unavailable"

    # one-shot: kick free, unban 100, both without a term.
    kick = _offer(catalog, "kick")
    assert kick.can_purchase is True
    assert kick.price_xtr == 0
    assert kick.duration_seconds == 0
    assert kick.effective.action_kind == "one_shot"
    unban = _offer(catalog, "unban")
    assert unban.price_xtr == 100
    assert unban.duration_seconds == 0


def test_free_upto_boundary_is_inclusive_and_independent_of_grid():
    values = _settings({
        "shop.moderation.actions.temp_ban.free_upto_seconds": 12 * HOUR,
    })
    catalog = _catalog(values=values)
    # No tariff on 12h is invented; it is only a price condition.
    assert _offer(catalog, "temp_ban", seconds=HOUR).price_xtr == 0
    assert _offer(catalog, "temp_ban", seconds=6 * HOUR).price_xtr == 0
    assert _offer(catalog, "temp_ban", seconds=DAY).price_xtr == 500
    assert _offer(catalog, "temp_ban", indefinite=True).price_xtr == 5000


def test_accumulation_prices_only_the_additional_term():
    catalog = _catalog()
    # 0 + 6h <= 24h -> free.
    assert _offer(catalog, "temp_ban", seconds=6 * HOUR, active=0).price_xtr == 0
    # 6h + 6h <= 24h -> free.
    assert _offer(catalog, "temp_ban", seconds=6 * HOUR,
                  active=6 * HOUR).price_xtr == 0
    # 20h + 6h = 26h > 24h -> the 6h grid tariff (250), never a 26h price.
    beyond = _offer(catalog, "temp_ban", seconds=6 * HOUR, active=20 * HOUR)
    assert beyond.price_xtr == 250
    assert beyond.projected_restriction_seconds == 26 * HOUR
    # Exactly 24h + a further 6h is already beyond the free limit.
    assert _offer(catalog, "temp_ban", seconds=6 * HOUR,
                  active=DAY).price_xtr == 250
    # An unknown live state never becomes free.
    unknown = _offer(catalog, "temp_ban", seconds=6 * HOUR, active=None)
    assert unknown.price_xtr == 250
    # Indefinite is never free-upto.
    assert _offer(catalog, "temp_ban", indefinite=True,
                  active=0).price_xtr == 5000


def test_missing_one_shot_price_is_not_free_and_explicit_zero_is():
    missing = _catalog()
    assert missing.effective(
        ProductKey.MODERATION, action_key="delete_message").pricing_issue \
        == "action_price_missing"
    assert _offer(missing, "delete_message").can_purchase is False

    explicit = _catalog(values=_settings({
        "shop.moderation.actions.delete_message.price_xtr": 0,
    }))
    assert _offer(explicit, "delete_message").price_xtr == 0
    assert _offer(explicit, "delete_message").price_kind == "free"


def test_inheritance_and_two_chat_independence():
    global_values = _settings({
        "shop.moderation.actions.temp_ban.free_upto_seconds": 0,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
    })
    global_values.pop("shop.moderation.actions.temp_ban.free_upto_seconds")
    global_catalog = _catalog(chat_id=None, values=global_values)
    chat_a = _catalog(chat_id=-1001, values=global_values)
    chat_b = _catalog(chat_id=-1002, values=global_values, overrides={
        "shop.moderation.actions.temp_ban.pricing_mode": "free_upto",
        "shop.moderation.actions.temp_ban.free_upto_seconds": DAY,
    })

    # Global/chat A inherit: ban 1d is paid at the grid tariff.
    assert _offer(global_catalog, "temp_ban", seconds=DAY,
                  chat_id=None).price_xtr == 500
    assert _offer(chat_a, "temp_ban", seconds=DAY).price_xtr == 500
    # Chat B overrides only its own rule; chat A is unchanged.
    assert _offer(chat_b, "temp_ban", seconds=DAY, chat_id=-1002).price_xtr == 0
    assert _offer(chat_a, "temp_ban", seconds=DAY).price_xtr == 500


def test_owner_privilege_waives_payment_but_keeps_effective_price():
    catalog = _catalog()
    owner = ViewerContext(user_id=7, is_global_admin=True,
                          global_admin_acl=True)
    offer = _offer(catalog, "mute", seconds=DAY, viewer=owner)
    assert offer.price_xtr == 0
    assert offer.effective_price_xtr == 500
    assert offer.price_kind == "paid"


def test_permanent_ban_uses_ban_rule_and_shared_indefinite_tariff():
    catalog = _catalog()
    permanent = _offer(catalog, "permanent_ban", indefinite=True)
    assert permanent.price_xtr == 5000
    assert permanent.effective.action_key == "temp_ban"
    # A separate permanent-ban key is not a price source.
    other = _catalog(values=_settings({
        "shop.moderation.actions.permanent_ban.price_xtr": 1234,
    }))
    assert _offer(other, "permanent_ban", indefinite=True).price_xtr == 5000


def test_migration_preserves_and_flags_incompatible_permanent_ban():
    global_values = _settings({
        "shop.products.moderation.pricing_mode": "tiers",
        "shop.moderation.actions.kick.pricing_mode": "fixed",
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.delete_message.price_xtr": 25,
        "shop.moderation.actions.temp_ban.pricing_mode": "tiers",
        "shop.moderation.actions.permanent_ban.pricing_mode": "fixed",
        "shop.moderation.actions.permanent_ban.price_xtr": 3000,
    })
    global_values.pop("shop.moderation.actions.temp_ban.pricing_mode")
    plan = plan_moderation_pricing_migration(
        global_values=global_values,
        chat_roots={},
        v1_report={"products": {"moderation": {
            "fixed_actions_migrated": ["kick", "delete_message"]}}},
    )
    # Free long actions stay free, grid actions stay tiers.
    assert plan.global_updates[
        "shop.moderation.actions.media_restrict.pricing_mode"] == "free"
    assert plan.global_updates[
        "shop.moderation.actions.mute.pricing_mode"] == "tiers"
    # The v1 grid-derived zero kick is not trusted as an intentional free one-shot.
    assert "shop.moderation.actions.kick.price_xtr" in plan.global_removals
    assert any(item["action"] == "kick"
               for item in plan.report["requires_configuration"])
    # A genuinely explicit positive one-shot price is preserved.
    assert plan.global_updates[
        "shop.moderation.actions.delete_message.price_xtr"] == 25
    # The old separate permanent-ban price differs from the shared indefinite
    # tariff: keep it only in the migration record and block indefinite sales.
    conflicts = plan.report["permanent_ban_price_conflict"]
    assert len(conflicts) == 1
    assert conflicts[0]["legacy_price_xtr"] == 3000
    assert conflicts[0]["shared_indefinite_price_xtr"] == 5000
    assert plan.global_updates[
        "shop.moderation.indefinite_price_conflict"]["actions"] == ["temp_ban"]
    # The legacy price never becomes a grid tariff or a competing source.
    assert "shop.moderation.actions.permanent_ban.price_xtr" \
        in plan.global_removals
    assert plan.global_updates.get(
        "shop.moderation.actions.temp_ban.pricing_mode") == "tiers"


def test_quote_freezes_effective_price_and_owner_payable_separately():
    catalog = _catalog()
    free_quote = catalog.build_quote(
        ProductKey.MODERATION,
        _context(action="temp_ban"),
        buyer_user_id=7, duration_seconds=DAY)
    assert free_quote.list_price_xtr == 0
    assert free_quote.actual_price_xtr == 0
    assert free_quote.authorization_source.value == "zero_price"

    paid_quote = catalog.build_quote(
        ProductKey.MODERATION,
        _context(action="temp_ban"),
        buyer_user_id=7, duration_seconds=WEEK)
    assert paid_quote.list_price_xtr == 1000
    assert paid_quote.actual_price_xtr == 1000
    assert paid_quote.authorization_source.value == "stars"

    owner = ViewerContext(user_id=7, is_global_admin=True,
                          global_admin_acl=True)
    owner_quote = catalog.build_quote(
        ProductKey.MODERATION,
        _context(action="mute", viewer=owner),
        buyer_user_id=7, duration_seconds=DAY)
    assert owner_quote.list_price_xtr == 500
    assert owner_quote.actual_price_xtr == 0
    assert owner_quote.authorization_source.value == "admin_bypass"


def test_preview_fingerprint_includes_free_authorization_basis():
    from services.shop_moderation_intake import preview_fingerprint

    catalog = _catalog()
    plan = {"action_key": "mute", "target_user_id": 42, "chat_id": -1001}
    user_offer = _offer(catalog, "mute", seconds=DAY)
    owner = ViewerContext(user_id=7, is_global_admin=True,
                          global_admin_acl=True)
    owner_offer = _offer(catalog, "mute", seconds=DAY, viewer=owner)
    user_fp = preview_fingerprint(
        product=ProductKey.MODERATION, proposal_text="mute",
        params=plan, duration_seconds=DAY, offer=user_offer)
    owner_fp = preview_fingerprint(
        product=ProductKey.MODERATION, proposal_text="mute",
        params=plan, duration_seconds=DAY, offer=owner_offer)
    assert user_fp != owner_fp
    # Effective price is truthful on both sides; only the payable/basis differs.
    assert user_offer.effective_price_xtr == 500
    assert owner_offer.effective_price_xtr == 500
    assert owner_offer.price_xtr == 0


def test_migration_plan_is_deterministic_and_idempotent():
    values = _settings({"shop.products.moderation.pricing_mode": "tiers"})
    first = plan_moderation_pricing_migration(
        global_values=values, chat_roots={}, v1_report={"products": {}})
    second = plan_moderation_pricing_migration(
        global_values=values, chat_roots={}, v1_report={"products": {}})
    assert first.global_updates == second.global_updates
    assert first.global_removals == second.global_removals
    assert first.report == second.report


def test_product_moderation_off_cannot_be_bypassed_by_action_setting():
    catalog = _catalog(values=_settings({
        "shop.products.moderation.enabled": False,
        "shop.moderation.actions.kick.enabled": True,
        "shop.moderation.actions.kick.price_xtr": 0,
        "shop.moderation.actions.mute.pricing_mode": "free",
    }))
    assert _offer(catalog, "kick").can_purchase is False
    assert _offer(catalog, "mute", seconds=HOUR).can_purchase is False


def test_indefinite_conflict_blocks_only_indefinite_ban_sales():
    conflict = {
        "actions": ["temp_ban"],
        "details": [],
    }
    catalog = _catalog(values=_settings({
        "shop.moderation.indefinite_price_conflict": conflict,
    }))
    indefinite = _offer(catalog, "temp_ban", indefinite=True)
    assert indefinite.can_purchase is False
    assert indefinite.reasons
    # Finite ban sales remain available at the normal rule.
    finite = _offer(catalog, "temp_ban", seconds=WEEK)
    assert finite.can_purchase is True
    assert finite.price_xtr == 1000
