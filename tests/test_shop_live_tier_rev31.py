"""SHOP-INTERFACE-LIFECYCLE-01 rev31 — live 2.58.336 regressions.

The deployed acceptance found that an offered intake alternative was rejected
(product-level offer validation lost the target), that the 30-second warning
started before delivery and waited for the coarse shop loop, and that ordinary
owner checkout still printed owner-privilege copy.
"""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from services.shop_panel_store import PANEL_TIER_WAIT_STAGE
from tests.test_moderation_interaction_live_01 import _payload
from tests.test_shop_interface_lifecycle_rev8 import (
    _durable,
    _plan,
    _stack,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeAccess,
    FakeCallback,
    FakeMessage,
    make_intake,
    settings_values,
)


def _four_tier_values():
    values = settings_values()
    values["shop.products.moderation.pricing_mode"] = "tiers"
    values["shop.products.moderation.tiers"] = [
        {"tier_id": "h1", "duration_seconds": 3600, "price_xtr": 0,
         "name": "1 час"},
        {"tier_id": "h6", "duration_seconds": 6 * 3600, "price_xtr": 0,
         "name": "6 часов"},
        {"tier_id": "d1", "duration_seconds": 24 * 3600, "price_xtr": 0,
         "name": "1 день"},
        {"tier_id": "d7", "duration_seconds": 7 * 24 * 3600, "price_xtr": 0,
         "name": "7 дней"},
    ]
    return values


def _target_message(text="замуть Лёху на 2 часа", *, bot, message_id=900):
    message = FakeMessage(text, bot=bot, message_id=message_id)
    message.reply_to_message = SimpleNamespace(
        message_id=77, text="сообщение",
        from_user=SimpleNamespace(
            id=5005, username="u5005", first_name="Лёха",
            last_name="", is_bot=False))
    return message


def _button(message, text_part):
    markup = getattr(message, "reply_markup", None)
    if markup is None:
        return None
    for row in markup.inline_keyboard:
        for button in row:
            if text_part in button.text and button.callback_data:
                return button.callback_data
    return None


def _sent_button(bot, text_part):
    for sent in reversed(bot.sent):
        data = _button(SimpleNamespace(reply_markup=sent.get("reply_markup")),
                       text_part)
        if data:
            return data
    return None


@pytest.mark.asyncio
async def test_offered_intake_alternative_resolves_on_click(tmp_path):
    stack = _stack(_four_tier_values())
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    intake = make_intake(stack, payload=_payload("mute", 7200))
    try:
        message = _target_message(bot=stack.bot, message_id=930)
        await panel_handler.execute_service_request(
            _plan("moderation", description="замуть Лёху на 2 часа",
                  duration_seconds=7200), message)
        session = store.get(CHAT, BUYER)
        assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE
        offered = _sent_button(stack.bot, "6 часов")
        assert offered and offered.endswith(":h6"), offered
        callback = FakeCallback(offered, bot=stack.bot)
        await panel_handler.shop_panel_callback(callback)
        assert not callback.answers or not callback.answers[-1]["show_alert"], \
            callback.answers
        current = store.get(CHAT, BUYER)
        assert current is not None and current.stage == "intake_preview"
        text = stack.bot.edited[-1]["text"]
        assert "Срок действия: 6 ч" in text
        assert "Стоимость: Бесплатно" in text
    finally:
        store.close()
        if getattr(stack, "intake_store", None) is not None:
            stack.intake_store.close()


@pytest.mark.asyncio
async def test_warning_deadline_starts_after_delivery_and_survives_restart(
        tmp_path, monkeypatch):
    # The timer itself is a production wake-up; this test drives the existing
    # sweep deterministically and asserts the durable deadline.
    monkeypatch.setattr(panel_handler, "_schedule_tier_wait_wake",
                        lambda deadline: None, raising=False)
    stack = _stack(_four_tier_values())
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    intake = make_intake(stack, payload=_payload("mute", 7200))
    original_send = stack.bot.send_message

    async def delayed_send(**kwargs):
        clock[0] += timedelta(seconds=7)
        return await original_send(**kwargs)

    stack.bot.send_message = delayed_send
    try:
        message = _target_message(bot=stack.bot, message_id=931)
        await panel_handler.execute_service_request(
            _plan("moderation", description="замуть Лёху на 2 часа",
                  duration_seconds=7200), message)
        session = store.get(CHAT, BUYER)
        assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE
        delivered_at = NOW + timedelta(seconds=7)
        assert int(session.tier_wait["deadline_epoch"]) == \
            int((delivered_at + timedelta(seconds=30)).timestamp())

        clock[0] = delivered_at + timedelta(seconds=29)
        early = await panel_handler.sweep_shop_windows(now=clock[0])
        assert early["tiers"] == 0
        assert store.get(CHAT, BUYER).stage == PANEL_TIER_WAIT_STAGE

        # Restart preserves the durable deadline and the sweep still owns it.
        token = session.token
        store.close()
        restarted = _durable(stack, tmp_path, clock)
        try:
            resumed = restarted.get(CHAT, BUYER)
            assert resumed is not None and resumed.token == token
            assert int(resumed.tier_wait["deadline_epoch"]) == int(
                (delivered_at + timedelta(seconds=30)).timestamp())
            clock[0] = delivered_at + timedelta(seconds=31)
            late = await panel_handler.sweep_shop_windows(now=clock[0])
            assert late["tiers"] == 1
            current = restarted.by_token_any(token)
            assert current is not None and current.stage in (
                "intake_preview", "done")
            assert stack.store.list_by_user(BUYER)
        finally:
            restarted.close()
    finally:
        if getattr(stack, "intake_store", None) is not None:
            stack.intake_store.close()


@pytest.mark.asyncio
async def test_owner_ordinary_surfaces_have_no_privilege_or_technical_copy(
        tmp_path):
    stack = _stack(settings_values(), access=FakeAccess(admin=True))
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    try:
        home = FakeMessage("/shop", bot=stack.bot, message_id=940)
        await panel_handler.open_shop_panel(home)
        home_text = home.answers[-1][0]
        assert "обновляются автоматически" not in home_text

        message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                              message_id=941)
        await panel_handler.execute_service_request(
            _plan(description="злым", duration_seconds=3600), message)
        card_text = stack.bot.sent[-1]["text"]
        assert "Стоимость: Бесплатно" in card_text
        assert "привилегия владельца" not in card_text
        assert "Публичная цена" not in card_text
    finally:
        store.close()
