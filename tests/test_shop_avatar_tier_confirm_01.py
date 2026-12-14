"""SHOP-AVATAR-TIER-CONFIRM-01 — first-click confirm for tier-priced drafts.

The preview callback must carry the fingerprint of the *resolved* tier/terms
that are actually rendered and persisted, so the first real confirm click on
an unchanged card proceeds to invoice/order instead of a false stale warning.
Only an actual material change (price, tier, terms) rejects an old callback.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_orders import FinancialState, OrderStatus
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    FakeAccess,
    FakeCallback,
    FakeMessage,
    add_effect,
    make_stack,
    pending_answer,
    setup,
    settings_values,
)


def _avatar_stack(*, admin: bool = False, tiers=None):
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.AVATAR)
    values = settings_values()
    values["shop.products.avatar.pricing_mode"] = "tiers"
    values["shop.products.avatar.tiers"] = tiers or [
        {"duration_seconds": 3600, "price_xtr": 5, "label": "1 час"},
        {"duration_seconds": 86400, "price_xtr": 15, "label": "24 часа"},
    ]
    stack = setup(make_stack(effects=effects, values=values,
                             access=FakeAccess(admin=admin)))
    return stack, values


def _message_record(message) -> dict:
    if isinstance(message, dict):
        entry = message
    else:
        entries = getattr(message, "edited", None) or message.answers
        entry = entries[-1]
        if isinstance(entry, tuple):
            _, entry = entry
    return entry


def _buttons(message) -> list:
    record = _message_record(message)
    markup = record.get("reply_markup")
    if markup is None:
        return []
    return [button for row in markup.inline_keyboard for button in row]


def _confirm_callback(message) -> str:
    for button in _buttons(message):
        data = str(button.callback_data or "")
        if data.startswith("sp:c:"):
            return data
    raise AssertionError("confirm callback not found on rendered preview")


async def _open_avatar_preview(stack, *, duration: int = 86400) -> str:
    start = FakeCallback(f"sp:start:avatar:{duration}", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    assert stack.bot.sent, "avatar start produced no prompt"
    photo = FakeMessage(
        None, bot=stack.bot,
        photo=[SimpleNamespace(file_id="avatar-file-tier-1",
                               file_unique_id="uniq-avatar-tier-1",
                               width=64, height=64)])
    await panel_handler.shop_panel_pending_input(photo)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "preview"
    return _confirm_callback(stack.bot.edited[-1])


@pytest.mark.asyncio
async def test_tiered_avatar_member_first_real_confirm_proceeds_to_invoice():
    stack, _values = _avatar_stack()
    data = await _open_avatar_preview(stack, duration=86400)
    # Real confirm callback format: sp:c:<token>:<price>:<fingerprint>.
    parts = data.split(":")
    assert len(parts) == 5 and parts[1] == "c"
    assert parts[3] == "15"
    assert len(parts[4]) >= 8
    session = panel_handler._sessions.get(CHAT, BUYER)
    # The resolved tier is persisted on the draft before the card is saved.
    assert session.tier_id
    assert session.duration_seconds == 86400

    button = next(b for b in _buttons(stack.bot.edited[-1])
                  if str(b.callback_data or "").startswith("sp:c:"))
    clicked = FakeCallback(button.callback_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(clicked)

    alerts = [item for item in clicked.answers if item.get("show_alert")]
    assert alerts == [], alerts
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 15
    orders = stack.store.list_by_user(BUYER)
    assert len(orders) == 1
    assert orders[0].status is OrderStatus.AWAITING_PAYMENT
    assert orders[0].quote.actual_price_xtr == 15
    assert orders[0].quote.terms["tier_id"] == session.tier_id


@pytest.mark.asyncio
async def test_tiered_avatar_owner_first_real_confirm_is_free_bypass():
    stack, _values = _avatar_stack(admin=True)
    data = await _open_avatar_preview(stack, duration=86400)
    parts = data.split(":")
    assert len(parts) == 5 and parts[3] == "0"

    button = next(b for b in _buttons(stack.bot.edited[-1])
                  if str(b.callback_data or "").startswith("sp:c:"))
    clicked = FakeCallback(button.callback_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(clicked)

    alerts = [item for item in clicked.answers if item.get("show_alert")]
    assert alerts == [], alerts
    assert stack.bot.invoices == []
    orders = stack.store.list_by_user(BUYER)
    assert len(orders) == 1
    assert orders[0].status is OrderStatus.AUTHORIZED_UNPAID
    assert orders[0].financial_state is FinancialState.ADMIN_BYPASS
    assert orders[0].quote.actual_price_xtr == 0
    assert stack.queue.orders


@pytest.mark.asyncio
async def test_tiered_avatar_owner_half_click_does_not_show_stale_warning():
    # Explicitly proves first click answer is not the false stale alert.
    stack, _values = _avatar_stack(admin=True)
    data = await _open_avatar_preview(stack, duration=3600)
    clicked = FakeCallback(data, bot=stack.bot)
    await panel_handler.shop_panel_callback(clicked)
    texts = [str(item.get("text") or "") for item in clicked.answers]
    assert not any("Условия изменились" in text for text in texts)
    assert len(stack.store.list_by_user(BUYER)) == 1


@pytest.mark.asyncio
async def test_tiered_avatar_price_change_rejects_old_fingerprint():
    stack, values = _avatar_stack()
    old_data = await _open_avatar_preview(stack, duration=86400)
    values["shop.products.avatar.tiers"][1]["price_xtr"] = 16

    old = FakeCallback(old_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(old)
    assert old.answers[-1]["show_alert"] is True
    assert "изменились" in old.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []
    # The refreshed card carries the new material fingerprint and stale button
    # is different; confirming the fresh card still works.
    new_data = _confirm_callback(stack.bot.edited[-1])
    assert new_data != old_data
    assert new_data.split(":")[3] == "16"
    fresh = FakeCallback(new_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(fresh)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 16


@pytest.mark.asyncio
async def test_tiered_avatar_changed_tier_rejects_old_confirm():
    stack, values = _avatar_stack(tiers=[
        {"tier_id": "avatar-hour", "duration_seconds": 3600,
         "price_xtr": 5, "label": "1 час"},
        {"tier_id": "avatar-day", "duration_seconds": 86400,
         "price_xtr": 15, "label": "24 часа"},
    ])
    old_data = await _open_avatar_preview(stack, duration=86400)
    assert "sp:c:" in old_data
    # The saved tier id still resolves, but its term changed materially.
    values["shop.products.avatar.tiers"][1]["duration_seconds"] = 7200
    old = FakeCallback(old_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(old)
    assert old.answers[-1]["show_alert"] is True
    assert "изменились" in old.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_tiered_avatar_removed_tier_rejects_without_order_or_invoice():
    stack, values = _avatar_stack(tiers=[
        {"tier_id": "avatar-hour", "duration_seconds": 3600,
         "price_xtr": 5, "label": "1 час"},
        {"tier_id": "avatar-day", "duration_seconds": 86400,
         "price_xtr": 15, "label": "24 часа"},
    ])
    old_data = await _open_avatar_preview(stack, duration=86400)
    values["shop.products.avatar.tiers"][1]["tier_id"] = "avatar-day-v2"
    old = FakeCallback(old_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(old)
    assert old.answers[-1]["show_alert"] is True
    assert "тариф больше недоступен" in old.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_tiered_avatar_selected_other_tier_rejects_old_fingerprint():
    stack, _values = _avatar_stack()
    old_data = await _open_avatar_preview(stack, duration=86400)
    session = panel_handler._sessions.get(CHAT, BUYER)
    # Simulate the user changing tariff selection before the old card click.
    session.duration_seconds = 3600
    session.tier_id = None
    assert await panel_handler._sessions.run_async("save", session) is not None
    old = FakeCallback(old_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(old)
    assert old.answers[-1]["show_alert"] is True
    assert "изменились" in old.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_tiered_personality_first_confirm_and_changed_terms_stale():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    values = settings_values()
    stack = setup(make_stack(effects=effects, values=values))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь дерзким", bot=stack.bot))
    old_data = _confirm_callback(stack.bot.edited[-1])
    assert len(old_data.split(":")) == 5
    # Material terms change: edit the description on the same draft.
    edit = FakeCallback(f"sp:e:{old_data.split(':')[2]}", bot=stack.bot)
    await panel_handler.shop_panel_callback(edit)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь спокойным", bot=stack.bot))
    new_data = _confirm_callback(stack.bot.edited[-1])
    assert new_data != old_data

    stale = FakeCallback(old_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(stale)
    assert stale.answers[-1]["show_alert"] is True
    assert "изменились" in stale.answers[-1]["text"]
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(BUYER) == []

    fresh = FakeCallback(new_data, bot=stack.bot)
    await panel_handler.shop_panel_callback(fresh)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 10


@pytest.mark.asyncio
async def test_tiered_personality_first_real_confirm_invoices_price():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    stack = setup(make_stack(effects=effects, values=settings_values()))
    start = FakeCallback("sp:start:personality:3600", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await panel_handler.shop_panel_pending_input(
        pending_answer("Будь дерзким", bot=stack.bot))
    data = _confirm_callback(stack.bot.edited[-1])
    assert data.split(":")[3] == "10"
    clicked = FakeCallback(data, bot=stack.bot)
    await panel_handler.shop_panel_callback(clicked)
    assert not any(item.get("show_alert") for item in clicked.answers)
    assert len(stack.bot.invoices) == 1
    assert stack.bot.invoices[0]["prices"][0].amount == 10


def test_confirmation_fingerprint_tracks_resolved_offer_tier():
    stack, _values = _avatar_stack()
    # Directly verify the material fingerprint component uses the offer tier,
    # not a pre-resolution session field.
    session = panel.PanelSession(
        token="a" * 8, chat_id=CHAT, user_id=BUYER,
        product_key=ProductKey.AVATAR, duration_seconds=86400,
        stage="preview", tier_id=None)
    offer_one = SimpleNamespace(
        duration_seconds=86400, price_xtr=15, indefinite=False,
        scope=panel.ProductScope.CHAT, effective=None, conflict=None,
        tier=SimpleNamespace(tier_id="tier-a"))
    offer_two = SimpleNamespace(
        duration_seconds=86400, price_xtr=15, indefinite=False,
        scope=panel.ProductScope.CHAT, effective=None, conflict=None,
        tier=SimpleNamespace(tier_id="tier-b"))
    assert panel.confirmation_fingerprint(session, offer_one) != \
        panel.confirmation_fingerprint(session, offer_two)
