"""COMMERCIAL-PATH-LAW13-01 — moderation confirmation regressions.

Owner incident 2026-12-12 ~17:56 (main chat): the natural request «бот,
забань @ghostsofm3 навсегда» produced a preview card, but every confirm
answered «Условия предложения изменились…» and the vote never started.

The production reconstruction (evidence/commercial-confirm-*/incident.md)
showed the exact mechanism: the preview hashed the explicit indefinite offer
(``offer_duration=0``, indefinite tier, 5000 effective), while
``_confirm_claimed`` re-priced the same stored intent **without** the
``indefinite`` flag, falling back to the default finite 1-hour tier
(``offer_duration=3600``, effective 100, projected 3600).  The fingerprints
could therefore never match, and ``refresh_preview`` rebuilt the identical
indefinite card, producing an endless "refresh" loop.

These tests use the real intake/service/vote stores on a throwaway SQLite DB
and a simulated Telegram Bot API.  A model is not configured for the isolated
run; the semantic form is frozen as the same typed intent the production LLM
produces.  Pricing is the real scoped catalog path.
"""
from __future__ import annotations

import json
import types

import pytest

from services import shop_panel as panel
from services.shop_catalog import (
    MappingSettings,
    OfferContext,
    ProductKey,
    ShopCatalog,
    ViewerContext,
)
from services.shop_moderation_intake import (
    STATUS_NOT_OWNER,
    STATUS_PREVIEW,
    STATUS_PURCHASED,
    STATUS_UNAVAILABLE,
    ShopModerationIntake,
    preview_fingerprint,
)
from tests.test_shop_moderation_intake import (
    CHAT,
    BUYER,
    OTHER,
    TARGET,
    _close,
    _reply,
    _stack,
)

DAY = 86400
BAN_JSON = json.dumps({
    "capability": "ban", "indefinite": True, "target_ref": "reply",
    "needs_clarification": False,
})
KICK_JSON = json.dumps({
    "capability": "kick", "target_ref": "reply",
    "needs_clarification": False,
})
MUTE_JSON = json.dumps({
    "capability": "mute", "duration_seconds": 3600,
    "target_ref": "reply", "needs_clarification": False,
})

BAN_TIERS = [
    {"duration_seconds": 3600, "price_xtr": 100, "label": "1 час"},
    {"duration_seconds": DAY, "price_xtr": 500, "label": "1 день"},
    {"duration_seconds": 0, "indefinite": True, "price_xtr": 5000,
     "label": "бессрочно"},
]


def _ban_stack(tmp_path, **kwargs):
    return _stack(tmp_path, llm_payload=BAN_JSON, tiers=BAN_TIERS,
                  moderation_mode="tiers", **kwargs)


def _indefinite_offer(catalog, *, user_id=BUYER, admin=False,
                      active_seconds=0):
    ctx = OfferContext(
        chat_id=CHAT,
        viewer=ViewerContext(
            user_id=user_id, is_global_admin=admin, global_admin_acl=admin),
        target={"capability": "ban", "target_user_id": TARGET,
                "target_username": "u5005", "indefinite": True},
        vote_available=True,
        moderation_remaining_seconds=active_seconds,
        moderation_restriction_indefinite=False,
        moderation_restriction_revision=0,
    )
    return catalog.evaluate(ProductKey.MODERATION, ctx, indefinite=True)


@pytest.mark.asyncio
async def test_owner_indefinite_ban_confirm_uses_the_same_offer(tmp_path):
    """The production regression: indefinite confirm must not re-price finite."""
    stack = _ban_stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="бот, забань @u5005 навсегда", reply=_reply())
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.text.startswith("Забанить @u5005 бессрочно?")
        assert "5000 ⭐. При отклонении голосования — возврат." in preview.text
        assert "Действие:" not in preview.text
        assert "Срок действия:" not in preview.text
        assert [b["label"] for b in preview.preview["buttons"]] == [
            "Оплатить 5000 ⭐", "Изменить", "Отмена"]
        stored = stack.intake._store.session(preview.session_id)
        assert stored.intent["indefinite"] is True
        assert "duration_seconds" not in stored.intent
        fp = preview.preview["fingerprint"]

        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=fp)
        # The old code answered STATUS_UNAVAILABLE/"Условия изменились" here.
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        order = stack.orders.store.get(confirmed.order_id)
        assert order is not None
        assert order.quote.duration_seconds == 0
        assert order.quote.terms["params"]["indefinite"] is True
        assert len(stack.bot.invoices) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_confirm_via_panel_card_uses_refreshed_offer(tmp_path):
    """The real panel confirm path starts the vote/order, not a refresh loop."""
    stack = _ban_stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="бот, забань @u5005 навсегда", reply=_reply())
        # This is exactly what intake_view puts into the inline button.
        token = "a" * 16
        view = panel.intake_view(
            types.SimpleNamespace(token=token, tariff_deadline_epoch=None),
            preview)
        labels = [button.text for row in view.rows for button in row]
        assert labels == ["Оплатить 5000 ⭐", "Изменить", "Отмена"]
        assert view.rows[0][0].data.endswith(
            preview.preview["fingerprint"])

        # The card body shows the canonical action, not technical field lines.
        assert "бессрочно" in view.text
        assert "оплата не списывалась" not in view.text
    finally:
        _close(stack)


def test_time_passage_does_not_change_the_material_fingerprint():
    """Ticking remaining seconds are not a commercial condition."""
    values = {"shop.products.moderation.pricing_mode": "free_upto",
              "shop.moderation.actions.temp_ban.free_upto_seconds": DAY,
              "shop.products.moderation.tiers": [
                  {"duration_seconds": 3600, "price_xtr": 100,
                   "label": "1 час"}]}
    catalog = ShopCatalog(
        settings=MappingSettings(values=values),
        allow_unscoped=True)
    params = {"capability": "ban", "target_user_id": TARGET,
              "duration_seconds": 3600}
    ctx = OfferContext(
        chat_id=CHAT, target=params, vote_available=True,
        moderation_remaining_seconds=3600,
        moderation_restriction_indefinite=False,
        moderation_restriction_revision=7)
    first = catalog.evaluate(ProductKey.MODERATION, ctx,
                             duration_seconds=3600)
    # Same price basis, only the live remainder decayed.
    ctx2 = types.SimpleNamespace(**{
        **ctx.__dict__, "moderation_remaining_seconds": 1800})
    second = catalog.evaluate(ProductKey.MODERATION, ctx2,
                              duration_seconds=3600)
    assert first.effective_price_xtr == second.effective_price_xtr == 0
    fp1 = preview_fingerprint(
        product=ProductKey.MODERATION, proposal_text="бан на час",
        params=params, duration_seconds=3600, offer=first)
    fp2 = preview_fingerprint(
        product=ProductKey.MODERATION, proposal_text="бан на час",
        params=params, duration_seconds=3600, offer=second)
    assert fp1 == fp2

    # Crossing the free_upto boundary is a real price change.
    ctx3 = types.SimpleNamespace(**{
        **ctx.__dict__, "moderation_remaining_seconds": DAY + 60})
    third = catalog.evaluate(ProductKey.MODERATION, ctx3,
                              duration_seconds=3600)
    assert third.effective_price_xtr == 100
    fp3 = preview_fingerprint(
        product=ProductKey.MODERATION, proposal_text="бан на час",
        params=params, duration_seconds=3600, offer=third)
    assert fp3 != fp1


def test_fingerprint_canonicalizes_indefinite_and_perm_ban_alias():
    values = {"shop.products.moderation.pricing_mode": "tiers",
              "shop.products.moderation.tiers": BAN_TIERS}
    catalog = ShopCatalog(
        settings=MappingSettings(values=values), allow_unscoped=True)
    offer = _indefinite_offer(catalog)
    base = {"capability": "ban", "target_user_id": TARGET,
            "target_username": "u5005", "indefinite": True,
            "proposal_ref": "sess", "chat_id": CHAT}
    variants = [
        dict(base),
        dict(base, duration_seconds=None),
        dict(base, duration_seconds=0),
        {**base, "capability": "temp_ban"},
        {**base, "capability": "permanent_ban"},
        {**base, "action_key": "permanent_ban"},
    ]
    prints = {
        preview_fingerprint(
            product=ProductKey.MODERATION, proposal_text="бан навсегда",
            params=variant, duration_seconds=None, offer=offer,
            indefinite=True)
        for variant in variants
    }
    assert len(prints) == 1


def test_real_price_change_changes_fingerprint_and_terms():
    base = {"shop.products.moderation.tiers": [
        {"duration_seconds": 3600, "price_xtr": 100, "label": "1 час"},
        {"duration_seconds": DAY, "price_xtr": 500, "label": "1 день"}]}
    params = {"capability": "mute", "target_user_id": TARGET,
              "duration_seconds": 3600}
    catalog = ShopCatalog(
        settings=MappingSettings(values={**base,
                                         "shop.products.moderation.pricing_mode": "tiers"}),
        allow_unscoped=True)
    ctx = OfferContext(chat_id=CHAT, target=params, vote_available=True)
    offer_100 = catalog.evaluate(ProductKey.MODERATION, ctx,
                                 duration_seconds=3600)
    catalog_150 = ShopCatalog(
        settings=MappingSettings(values={
            "shop.products.moderation.pricing_mode": "tiers",
            "shop.products.moderation.tiers": [
                {"duration_seconds": 3600, "price_xtr": 150,
                 "label": "1 час"},
                {"duration_seconds": DAY, "price_xtr": 500,
                 "label": "1 день"}]}),
        allow_unscoped=True)
    offer_150 = catalog_150.evaluate(ProductKey.MODERATION, ctx,
                                     duration_seconds=3600)
    fp_100 = preview_fingerprint(
        product=ProductKey.MODERATION, proposal_text="мут",
        params=params, duration_seconds=3600, offer=offer_100)
    fp_150 = preview_fingerprint(
        product=ProductKey.MODERATION, proposal_text="мут",
        params=params, duration_seconds=3600, offer=offer_150)
    assert fp_100 != fp_150


@pytest.mark.asyncio
async def test_foreign_confirm_is_distinct_from_changed_conditions(tmp_path):
    stack = _ban_stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="бот, забань @u5005 навсегда", reply=_reply())
        foreign = await stack.intake.confirm(
            user_id=OTHER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert foreign.status == STATUS_NOT_OWNER
        assert "другой участник" in foreign.text
        assert "Условия предложения изменились" not in foreign.text
        assert stack.orders.store.list_by_user(OTHER) == []
        assert stack.bot.invoices == []
        # The initiator's card is still valid and can be confirmed.
        own = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert own.status == STATUS_PURCHASED, (own.reason, own.text)
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_old_button_after_real_price_change_refreshes_then_confirms(
        tmp_path):
    stack = _stack(tmp_path, llm_payload=KICK_JSON, price=100)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="кикни его", reply=_reply())
        assert preview.status == STATUS_PREVIEW
        old_fp = preview.preview["fingerprint"]
        assert preview.preview["price_xtr"] == 100

        # A real configuration change after the card was shown.
        stack.catalog._settings.values["shop.products.moderation.price_xtr"] = 150
        stale = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=old_fp)
        assert stale.status == STATUS_UNAVAILABLE
        assert stale.reason in ("price_changed", "preview_changed",
                                "offer_changed")
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        refreshed = await stack.intake.refresh_preview(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id)
        assert refreshed.status == STATUS_PREVIEW
        assert refreshed.preview["price_xtr"] == 150
        assert refreshed.preview["fingerprint"] != old_fp
        assert "150 ⭐" in refreshed.text

        # The stale button is still refused, without a charge.
        again_stale = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=old_fp)
        assert again_stale.status == STATUS_UNAVAILABLE
        assert stack.orders.store.list_by_user(BUYER) == []

        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=refreshed.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        order = stack.orders.store.get(confirmed.order_id)
        assert order.quote.actual_price_xtr == 150
        assert len(stack.bot.invoices) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_confirm_after_time_passage_within_ttl(tmp_path):
    stack = _ban_stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="бот, забань @u5005 навсегда", reply=_reply())
        fp = preview.preview["fingerprint"]
        # Simulate the user reading the card for two minutes.
        stored = stack.intake._store.session(preview.session_id)
        stack.intake._now = lambda: int(stored.created_at) + 120
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=fp)
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_free_by_chat_config_confirms_without_invoice(tmp_path):
    stack = _stack(tmp_path, llm_payload=MUTE_JSON, tiers=BAN_TIERS,
                   moderation_mode="free")
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="заткни его на час", reply=_reply())
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["free"] is True
        assert preview.preview["price_xtr"] == 0
        assert "Бесплатно. Решает голосование." in preview.text
        assert "оплата не списывалась" not in preview.text
        assert [b["label"] for b in preview.preview["buttons"]][0] == \
            "Запустить голосование"
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (confirmed.reason, confirmed.text)
        assert confirmed.free_authorized is True
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_free_by_admin_privilege_confirms_without_invoice(tmp_path):
    stack = _stack(tmp_path, llm_payload=BAN_JSON, tiers=BAN_TIERS,
                   moderation_mode="tiers")
    try:
        class AdminAccess:
            async def snapshot(self, user_id, chat_id):
                from services.shop_context import AccessSnapshot
                from services.shop_catalog import ViewerContext
                return AccessSnapshot(
                    True, ViewerContext(user_id=user_id,
                                        is_global_admin=True,
                                        global_admin_acl=True))

        stack.service.context_provider._access = AdminAccess()

        async def _is_admin(user_id, chat_id=None):
            return True

        stack.grants.is_global_admin = _is_admin
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="бот, забань @u5005 навсегда", reply=_reply())
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        assert preview.preview["free"] is True
        assert preview.preview["authorization"] == ["admin_bypass"]
        assert preview.preview["effective_price_xtr"] == 5000
        assert preview.preview["price_xtr"] == 0
        assert [b["label"] for b in preview.preview["buttons"]][0] == \
            "Запустить голосование"
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert confirmed.free_authorized is True
        assert stack.bot.invoices == []
    finally:
        _close(stack)
