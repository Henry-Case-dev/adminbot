"""SHOP-UX-FINAL-OVERHAUL-01 — compact menu, disabled products, two ways.

Deterministic contract tests for the owner's 2026-12-09 final shop UX
directive (the parts implemented on this branch).  They assert the rendered
keyboard/text and the refusal paths, not internal counters.
"""
from __future__ import annotations

import pytest

from handlers import shop_panel as panel_handler
from services import shop_moderation_intent as moderation
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from tests.test_shop_panel import (
    CHAT,
    FakeCallback,
    FakeMessage,
    add_effect,
    flat_data,
    flat_labels,
    make_stack,
    settings_values,
)


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    yield
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()


def _stack(*, values=None, effects=None):
    if effects is None:
        effects = ShopEffectRegistry()
        add_effect(effects)
    stack = make_stack(effects=effects,
                       values=values if values is not None else settings_values())
    panel_handler.setup_shop_panel(stack.service)
    panel_handler.reset_shop_panel_state()
    return stack


def _open(stack, message_id=500):
    message = FakeMessage("/shop", bot=stack.bot, message_id=message_id)
    return message


@pytest.mark.asyncio
async def test_home_sections_compact_without_obsolete_controls():
    stack = _stack()
    message = _open(stack)
    await panel_handler.open_shop_panel(message)
    labels = flat_labels(message)
    # One «Личность» section, no «Решение конфы», no «Обновить», no «История чата».
    assert labels[0] == "🧠 Личность"
    assert "📋 Поручения" in labels
    assert "⚖️ Модерация" in labels
    assert "👤 Аватар" in labels
    assert "🎨 Генерации" in labels
    assert "Решение конфы" not in labels
    assert "Обновить" not in labels
    assert "История услуг" in labels
    assert "Мои покупки" in labels
    assert "Мои активные услуги" in labels
    assert "Закрыть" in labels
    # Main sections are packed two per row.
    rows = message.answers[-1][1]["reply_markup"].inline_keyboard
    assert [len(row) for row in rows[:3]] == [2, 2, 1]
    assert "sp:per" in flat_data(message)


@pytest.mark.asyncio
async def test_disabled_product_disappears_and_stale_button_cannot_buy():
    values = settings_values()
    values["shop.products.task.enabled"] = False
    stack = _stack(values=values)
    message = _open(stack)
    await panel_handler.open_shop_panel(message)
    assert "📋 Поручения" not in flat_labels(message)

    # A stale keyboard still carries the old start button: it must not create
    # a draft/order and must answer with a human unavailability reason.
    stale = FakeCallback("sp:start:task:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(stale)
    assert stale.answers and stale.answers[-1]["show_alert"] is True
    assert panel_handler._sessions.get(CHAT, 7001) is None

    card = FakeCallback("sp:p:task", bot=stack.bot)
    await panel_handler.shop_panel_callback(card)
    text = card.message.edited[-1][0]
    assert "временно недоступна" in text.lower()
    assert not any(data.startswith("sp:start:task") for data in flat_data(card.message))


@pytest.mark.asyncio
async def test_reenabled_product_returns_to_menu():
    values = settings_values()
    values["shop.products.task.enabled"] = False
    stack = _stack(values=values)
    disabled = _open(stack)
    await panel_handler.open_shop_panel(disabled)
    assert "📋 Поручения" not in flat_labels(disabled)

    panel_handler.reset_shop_panel_state()
    values2 = settings_values()
    stack2 = _stack(values=values2)
    enabled = _open(stack2, message_id=501)
    await panel_handler.open_shop_panel(enabled)
    assert "📋 Поручения" in flat_labels(enabled)


@pytest.mark.asyncio
async def test_personality_is_one_section_with_two_ways():
    stack = _stack()
    message = _open(stack)
    await panel_handler.open_shop_panel(message)
    choice = FakeCallback("sp:per", bot=stack.bot, message=message)
    await panel_handler.shop_panel_callback(choice)
    labels = flat_labels(choice.message)
    assert "Изменить сразу" in labels
    assert "Через голосование" in labels
    data = flat_data(choice.message)
    assert "sp:p:personality" in data
    assert "sp:p:personality_vote" in data


@pytest.mark.asyncio
async def test_personality_one_enabled_way_skips_choice_screen():
    values = settings_values()
    values["shop.products.personality.enabled"] = False
    stack = _stack(values=values)
    message = _open(stack)
    await panel_handler.open_shop_panel(message)
    assert "🧠 Личность" not in flat_labels(message)
    assert "🗳 Личность через голосование" in flat_labels(message)
    assert "sp:p:personality_vote" in flat_data(message)
    # A stale «both ways» callback resolves directly to the single way.
    stale = FakeCallback("sp:per", bot=stack.bot)
    await panel_handler.shop_panel_callback(stale)
    assert "Через голосование" in stale.message.edited[-1][0] or \
        "Личность через голосование" in stale.message.edited[-1][0]


@pytest.mark.asyncio
async def test_both_personality_ways_disabled_hides_section():
    values = settings_values()
    values["shop.products.personality.enabled"] = False
    values["shop.products.personality_vote.enabled"] = False
    stack = _stack(values=values)
    message = _open(stack)
    await panel_handler.open_shop_panel(message)
    assert "Личность" not in flat_labels(message)
    stale = FakeCallback("sp:per", bot=stack.bot)
    await panel_handler.shop_panel_callback(stale)
    assert stale.answers[-1]["show_alert"] is True


def test_moderation_question_uses_short_names():
    def question(capability, **kwargs):
        intent = moderation.IntentDraft(
            capability=capability, target_user_id=7,
            target_username="target", **kwargs)
        return moderation.build_question(intent)

    kick = question(moderation.CAP_KICK)
    assert kick.startswith("Кикнуть ")
    mute = question(moderation.CAP_MUTE, duration_seconds=3600)
    assert mute.startswith("Замутить ")
    ban = question(moderation.CAP_BAN, duration_seconds=3600)
    assert ban.startswith("Забанить ")
    assert question(moderation.CAP_UNMUTE).startswith("Размутить ")
    assert question(moderation.CAP_UNBAN).startswith("Разбанить ")
    for text in (kick, mute, ban):
        assert "с возможностью вернуться" not in text
        assert "это не бан" not in text.lower()


def test_compact_terms_text_has_single_rule_only():
    intent = moderation.IntentDraft(
        capability=moderation.CAP_MUTE, target_user_id=7,
        target_username="target", duration_seconds=600)
    free = moderation.build_terms_text(
        intent, quorum=0, poll_seconds=600, price_text="Бесплатно",
        cleanup_guaranteed=True, free=True)
    assert free == "Бесплатно. Одобрено, если «За» больше «Против»."
    paid = moderation.build_terms_text(
        intent, quorum=0, poll_seconds=600, price_text="75 ⭐",
        cleanup_guaranteed=True, free=False)
    assert "Оплачено: 75 ⭐" in paid
    assert "При отклонении — возврат" in paid
    for text in (free, paid):
        lowered = text.lower()
        assert "кворум" not in lowered
        assert "открытое" not in lowered
        assert "можно изменить" not in lowered
        assert "один голос" not in lowered
