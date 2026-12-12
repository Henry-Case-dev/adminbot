"""C3 reverse moderation through the real ShopModerationIntake public entry.

Deterministic local contract: the existing fake LLM supplies the typed
``unmute`` intent (no semantic claim), two settled held contributions (75/50)
are a controlled prerequisite, the intake public ``describe`` preview and
``confirm`` consent use the service's reverse helper, and the quote freezes
both contributions at 250 (base 30, factor 2000). A contribution revision
change after preview forces a refresh and creates no order until the buyer
confirms the updated card.
"""
from __future__ import annotations

import json

import pytest

from services import shop_claims as claims
from services.shop_catalog import ProductKey
import tests.test_shop_moderation_intake as ti

UNMUTE_JSON = json.dumps({
    "capability": "unmute",
    "duration_seconds": 600,
    "target_ref": "reply",
    "target_mention": "Лёху",
    "needs_clarification": False,
})
REVERSE_BUYER = 7009
CONTRIBUTIONS = (
    ("contrib-order-75", ti.BUYER, 75),
    ("contrib-order-50", ti.OTHER, 50),
)


def _reverse_catalog(stack):
    values = stack.catalog._settings.values
    values["shop.products.moderation.price_xtr"] = 75
    values["shop.moderation.actions.unmute.enabled"] = True
    values["shop.moderation.actions.unmute.price_xtr"] = 30
    values["shop.auction.factor_millis"] = 2000


def _seed_contributions(stack):
    conn = stack.shop_store._conn
    conn.executescript(claims.SHOP_SERVICE_CLAIMS_DDL)
    for ddl in claims.SHOP_CLAIMS_INDEX_DDL:
        conn.execute(ddl)
    conn.commit()
    moment = int(ti.NOW.timestamp())
    resource = claims.moderation_key(ti.CHAT, ti.TARGET)
    for order_id, user_id, bid in CONTRIBUTIONS:
        stack.shop_store.insert_claim(claims.Claim(
            resource_key=resource, holder_order_id=order_id,
            holder_user_id=int(user_id),
            mode=claims.ClaimMode.SHARED,
            state=claims.ClaimState.HELD,
            protected=True, holder_ref="controlled-prerequisite",
            value={"kind": "moderation_contribution",
                   "capability": "mute", "vote_id": f"vote:{order_id}"},
            bid_xtr=int(bid), bid_source="stars", revision=1,
            active_until=moment + 3600,
            created_at=moment, updated_at=moment))


def _bump_second_contribution(stack):
    stack.shop_store._conn.execute(
        "UPDATE shop_service_claims SET revision=revision+1 "
        "WHERE holder_order_id=?",
        ("contrib-order-50",))
    stack.shop_store._conn.commit()


@pytest.mark.asyncio
async def test_intake_reverse_preview_consent_250_and_stale_refresh(
        tmp_path, monkeypatch):
    from services import moderation_interaction as interaction
    from services import shop_moderation_intent as mi

    # Controlled native-state prerequisite: the lightweight fake bot does not
    # expose a native restricted member; the real shop contribution rows are
    # seeded below. The intake/offer/catalog/service/quote remain real.
    state = interaction.ModerationState(
        member=True, muted=True,
        mute_until=int(ti.NOW.timestamp()) + 600, mute_indefinite=False,
        banned=False, ban_until=None, ban_indefinite=False,
        deleted_message_ids=(),
        send_permissions={"can_send_messages": False},
        restricted=True,
        restriction_until=int(ti.NOW.timestamp()) + 600,
        restriction_indefinite=False)

    async def _read_state(*_args, **_kwargs):
        return state

    async def _shop_origin(*_args, **_kwargs):
        return True

    monkeypatch.setattr(mi, "read_moderation_state", _read_state)
    monkeypatch.setattr(mi, "reverse_has_shop_origin", _shop_origin)
    stack = ti._stack(
        tmp_path, price=75, llm_payload=UNMUTE_JSON,
        bot=ti.FakeBot(statuses={ti.TARGET: "restricted"}))
    try:
        _reverse_catalog(stack)
        _seed_contributions(stack)
        preview = await stack.intake.describe(
            user_id=REVERSE_BUYER, chat_id=ti.CHAT,
            product_key="moderation", text="Снять мут с Лёхи",
            reply=ti._reply(), duration_seconds=600)
        assert preview.status == ti.STATUS_PREVIEW, preview
        assert int(preview.preview["price_xtr"]) == 250
        assert int(preview.preview["base_price_xtr"]) == 30
        fingerprint = str(preview.preview.get("fingerprint") or "")
        assert fingerprint

        # A contribution revision changes after the shown card. The old
        # consent must not create an order or charge; the intake returns a
        # refresh outcome.
        _bump_second_contribution(stack)
        stale = await stack.intake.confirm(
            user_id=REVERSE_BUYER, chat_id=ti.CHAT,
            session_id=preview.session_id, expected_fingerprint=fingerprint)
        assert stale.status in (ti.STATUS_UNAVAILABLE, ti.STATUS_PREVIEW), \
            stale
        assert stale.reason in ("preview_changed", "price_changed"), stale
        assert stack.orders.store.list_by_user(REVERSE_BUYER) == []
        assert stack.bot.invoices == []

        # A fresh preview/consent freezes the new revision and creates the
        # order at the same 250.
        refreshed = await stack.intake.refresh_preview(
            user_id=REVERSE_BUYER, chat_id=ti.CHAT,
            session_id=preview.session_id)
        assert refreshed.status == ti.STATUS_PREVIEW, refreshed
        assert int(refreshed.preview["price_xtr"]) == 250
        new_fingerprint = str(refreshed.preview.get("fingerprint") or "")
        assert new_fingerprint and new_fingerprint != fingerprint
        confirmed = await stack.intake.confirm(
            user_id=REVERSE_BUYER, chat_id=ti.CHAT,
            session_id=preview.session_id,
            expected_fingerprint=new_fingerprint)
        assert confirmed.status == ti.STATUS_PURCHASED, confirmed
        order = stack.orders.store.get(confirmed.order_id)
        assert order is not None and order.quote is not None
        assert int(order.quote.actual_price_xtr) == 250
        replace = order.quote.terms["replace"]
        assert replace["kind"] == "moderation_reverse"
        assert int(replace["base_price_xtr"]) == 30
        assert int(replace["factor_millis"]) == 2000
        assert int(replace["quoted_price_xtr"]) == 250
        revisions = {row["holder_order_id"]: int(row["revision"])
                     for row in replace["moderation_contributions"]}
        assert revisions == {"contrib-order-75": 1, "contrib-order-50": 2}
        assert len(stack.bot.invoices) == 1
    finally:
        ti._close(stack)
