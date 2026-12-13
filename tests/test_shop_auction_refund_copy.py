"""Replacement disclosure at both Telegram panel rendering boundaries."""
from dataclasses import replace

import pytest

from services import shop_claims as claims, shop_panel as panel
from services.shop_catalog import OfferContext, ProductKey
from tests.test_shop_auction import BUYER, CHAT, HOUR, NOW, OTHER, _catalog


def _views(key, conflict):
    catalog = _catalog()
    offer = catalog.evaluate(key, OfferContext(chat_id=CHAT, conflict=conflict),
                             duration_seconds=HOUR)
    session = panel.PanelSession(
        token="a" * 12, chat_id=CHAT, user_id=BUYER, product_key=key,
        duration_seconds=HOUR, stage="preview",
        description="Снять мут с Лёхи" if key is ProductKey.MODERATION else "Робот")
    card = panel.product_view(panel.ShopProductOffer(
        catalog.get_spec(key), catalog.effective(key), (offer,)), now=NOW)
    return card, panel.preview_view(session, offer, viewer_user_id=BUYER)


def _exclusive(bid, required):
    return claims.ConflictView(
        state=claims.ConflictState.EXCLUSIVE, biddable=True,
        holder_user_id=OTHER, holder_label="Лена & Ко", holder_order_id="old",
        current_bid_xtr=bid, required_xtr=required, revision=1)


@pytest.mark.parametrize("bid,required", [(0, 100), (100, 200), (None, 100)])
def test_exclusive_refund_depends_on_previous_payment(bid, required):
    for view in _views(ProductKey.PERSONALITY, _exclusive(bid, required)):
        assert "Лена &amp; Ко" in view.text
        assert f"Стоимость перебития: {required} ⭐" in view.text
        assert "прекратится, когда запустится новая" in view.text
        assert "вернутся Stars" not in view.text
        if bid == 0:
            assert "возврата нет" in view.text
            assert "возврат Stars" not in view.text
        else:
            assert "Если оплата прежней услуги подтверждена" in view.text
            assert view.text.count("полный возврат Stars") == 1


def _reverse(bids):
    now = int(NOW.timestamp())
    live = [claims.Claim(
        resource_key=claims.moderation_key(CHAT, 9001),
        holder_order_id=f"order-{i}", holder_user_id=OTHER + i,
        mode=claims.ClaimMode.SHARED, state=claims.ClaimState.HELD,
        value={"kind": "moderation_contribution", "capability": "mute"},
        bid_xtr=bid, bid_source="stars" if bid else "admin",
        active_until=now + HOUR) for i, bid in enumerate(bids)]
    terms = claims.moderation_reverse_terms(
        live, chat_id=CHAT, target_user_id=9001, capability="unmute",
        requester_user_id=BUYER, base_price_xtr=75, factor_millis=2000, now=now)
    return claims.reverse_conflict_view((), live, reverse_terms=terms, now=now)


@pytest.mark.parametrize("bids,price", [((0, 0), 75), ((75, 0), 150),
                                        ((75, 50), 250), (None, 75)])
def test_reverse_discloses_only_eligible_contributions(bids, price):
    conflict = _reverse(bids or (0,))
    if bids is None:
        conflict = replace(conflict, agreement={"kind": "moderation_reverse"})
    for view in _views(ProductKey.MODERATION, conflict):
        assert f"Стоимость снятия: {price} ⭐" in view.text
        assert "одобрение на голосовании" in view.text
        assert "оплаченные вклады" not in view.text
        assert "вернутся Stars" not in view.text
        assert "запуска новой услуги" not in view.text
        assert ("Вкладов в ограничение: 2" in view.text) == bool(bids)
        if bids == (0, 0):
            assert "возврата нет" in view.text
            assert "возврат Stars" not in view.text
        else:
            assert "только за вклады с подтверждённой оплатой" in view.text
            assert view.text.count("полный возврат Stars") == 1
