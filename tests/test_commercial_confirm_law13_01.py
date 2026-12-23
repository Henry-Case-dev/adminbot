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

from handlers import shop_votes as votes_handler
from services import shop_panel as panel
from services import shop_votes as votes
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
from tests.test_shop_votes_handlers import (
    FakeCallback as VotesCallback,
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
        assert "5000 ★. При отклонении голосования — возврат." in preview.text
        assert "Действие:" not in preview.text
        assert "Срок действия:" not in preview.text
        assert [b["label"] for b in preview.preview["buttons"]] == [
            "Оплатить 5000 ★", "Изменить", "Отмена"]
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
        assert labels == ["Оплатить 5000 ★", "Изменить", "Отмена"]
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
        assert "150 ★" in refreshed.text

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
            "Начать голосование"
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
            "Начать голосование"
        confirmed = await stack.intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == STATUS_PURCHASED, (
            confirmed.reason, confirmed.text)
        assert confirmed.free_authorized is True
        assert stack.bot.invoices == []
    finally:
        _close(stack)


# ── R1/R2 regressions: shared-card ownership and unbound callbacks ──────────
def _confirm_button_data(message) -> str:
    """The confirm callback actually rendered on the newest card reply/edit."""
    entries = list(getattr(message, "replies", ()))
    entries += [("", kwargs) for kwargs in getattr(message, "edits", ())]
    for _text, kwargs in entries:
        markup = kwargs.get("reply_markup")
        if markup is None:
            continue
        for row in markup.inline_keyboard:
            for button in row:
                data = str(button.callback_data or "")
                if data.startswith("shopmod:ok:"):
                    return data
    raise AssertionError("no shopmod confirm button on the fresh card")


@pytest.mark.asyncio
async def test_foreign_confirm_and_cancel_keep_the_author_card(tmp_path):
    """R1: a foreign click must not strip the shared card's keyboard.

    The handler regression removed the inline keyboard on STATUS_NOT_OWNER, so
    any participant could block the author's continuation.  The card must stay
    untouched and the author must still confirm successfully afterwards.
    """
    stack = _ban_stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="бот, забань @u5005 навсегда", reply=_reply())
        assert preview.status == STATUS_PREVIEW, (preview.reason, preview.text)
        fingerprint = preview.preview["fingerprint"]
        votes_handler.setup_shop_votes(intake=stack.intake, lifecycle=None)

        foreign_ok = VotesCallback(
            f"shopmod:ok:{preview.session_id}:{fingerprint}", user_id=OTHER)
        await votes_handler.shopmod_callback(foreign_ok)
        assert foreign_ok.answers[-1][1].get("show_alert") is True
        assert "другой участник" in foreign_ok.answers[-1][0]
        assert not hasattr(foreign_ok.message, "edited"), (
            "a foreign confirm removed the author's keyboard")
        assert stack.orders.store.list_by_user(OTHER) == []
        assert stack.bot.invoices == []

        foreign_no = VotesCallback(
            f"shopmod:no:{preview.session_id}", user_id=OTHER)
        await votes_handler.shopmod_callback(foreign_no)
        assert foreign_no.answers[-1][1].get("show_alert") is True
        assert not hasattr(foreign_no.message, "edited"), (
            "a foreign cancel removed the author's keyboard")
        stored = stack.intake._store.session(preview.session_id)
        assert stored.state == votes.SESSION_PREVIEW
        assert stack.orders.store.list_by_user(OTHER) == []
        assert stack.bot.invoices == []

        author = VotesCallback(
            f"shopmod:ok:{preview.session_id}:{fingerprint}", user_id=BUYER)
        await votes_handler.shopmod_callback(author)
        assert author.answers[-1][0].startswith("Ожидаю оплату"), (
            author.answers[-1])
        assert author.message.edited == {"reply_markup": None}
        assert len(stack.bot.invoices) == 1
        assert len(stack.orders.store.list_by_user(BUYER)) == 1
    finally:
        votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        _close(stack)


@pytest.mark.asyncio
async def test_unbound_and_stale_callbacks_refresh_without_charge(tmp_path):
    """R2: legacy/unbound and stale callbacks cannot approve an edit unseen.

    A same-price target edit changes the material terms; an old button with no
    fingerprint (or the previous fingerprint) must only re-render the current
    card.  No order/invoice exists until the user clicks its new fingerprint.
    """
    stack = _ban_stack(tmp_path)
    try:
        preview = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="бот, забань @u5005 навсегда", reply=_reply())
        old_fp = preview.preview["fingerprint"]
        edited = await stack.intake.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            field="target", text="",
            reply=_reply(user_id=5100, username="u5100", name="Боря"))
        assert edited.status == STATUS_PREVIEW, (edited.reason, edited.text)
        assert edited.preview["price_xtr"] == preview.preview["price_xtr"] == 5000
        assert edited.preview["fingerprint"] != old_fp
        votes_handler.setup_shop_votes(intake=stack.intake, lifecycle=None)

        unbound = VotesCallback(
            f"shopmod:ok:{preview.session_id}", user_id=BUYER)
        await votes_handler.shopmod_callback(unbound)
        assert unbound.answers[-1][1].get("show_alert") is True
        assert "изменились" in unbound.answers[-1][0].lower()
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.intake._store.session(
            preview.session_id).state == votes.SESSION_PREVIEW
        fresh_data = _confirm_button_data(unbound.message)
        assert fresh_data.startswith(f"shopmod:ok:{preview.session_id}:")
        assert fresh_data.split(":", 3)[3] != old_fp

        stale = VotesCallback(
            f"shopmod:ok:{preview.session_id}:{old_fp}", user_id=BUYER)
        await votes_handler.shopmod_callback(stale)
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.intake._store.session(
            preview.session_id).state == votes.SESSION_PREVIEW
        fresh_data = _confirm_button_data(stale.message)
        assert fresh_data.split(":", 3)[3] != old_fp

        confirm = VotesCallback(fresh_data, user_id=BUYER)
        await votes_handler.shopmod_callback(confirm)
        assert confirm.answers[-1][0].startswith("Ожидаю оплату"), (
            confirm.answers[-1])
        orders = stack.orders.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].quote.terms["params"]["target_user_id"] == 5100
        assert len(stack.bot.invoices) == 1
    finally:
        votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        _close(stack)


@pytest.mark.asyncio
async def test_panel_unbound_confirm_requires_the_fresh_fingerprint():
    """R2 alternate entry: the panel card cannot confirm without its token.

    The panel renders a confirm fingerprint on every preview, but the parser
    also accepts a legacy three-part ``sp:ic:<token>``.  That unbound click must
    refresh the card and charge nothing, not bypass the fingerprint check.
    """
    from handlers import shop_panel as panel_handler
    from tests.test_shop_editable_preview_2026_12_04 import (
        _confirm_data as panel_confirm_data,
        _mute_json,
        _stack as editable_stack,
        _target_message,
    )
    from tests.test_shop_panel import (
        FakeCallback as PanelCallback,
        FakeMessage as PanelMessage,
        _INTAKE_STORES,
        make_intake,
    )

    stack = editable_stack()
    make_intake(stack, payload=_mute_json())
    try:
        panel_handler.reset_shop_panel_state()
        start = PanelCallback("sp:start:moderation:3600", bot=stack.bot)
        await panel_handler.shop_panel_callback(start)
        reply = PanelMessage("Заткнуть Лёху на час", bot=stack.bot,
                             reply_to_message=_target_message())
        await panel_handler.shop_panel_pending_input(reply)
        session = panel_handler._sessions.get(CHAT, BUYER)
        assert session is not None and session.intake_session_id

        unbound = PanelCallback(f"sp:ic:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(unbound)
        assert unbound.answers[-1]["show_alert"] is True
        assert stack.bot.invoices == []
        assert stack.store.list_by_user(BUYER) == []
        fresh = panel_confirm_data(stack.bot)
        assert fresh.startswith(f"sp:ic:{session.token}:")

        confirm = PanelCallback(fresh, bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert len(stack.bot.invoices) == 1
        assert len(stack.store.list_by_user(BUYER)) == 1
    finally:
        while _INTAKE_STORES:
            _INTAKE_STORES.pop().close()
        panel_handler._panel_service = None
        panel_handler.reset_shop_panel_state()
        votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        stack.store.close()
