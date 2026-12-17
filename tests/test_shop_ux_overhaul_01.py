"""SHOP-UX-FINAL-OVERHAUL-01 — compact menu, disabled products, two ways.

Deterministic contract tests for the owner's 2026-12-09 final shop UX
directive (the parts implemented on this branch).  They assert the rendered
keyboard/text and the refusal paths, not internal counters.
"""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services import shop_moderation_intent as moderation
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_panel_store import SQLitePanelDraftStore
from tests.test_shop_panel import (
    CHAT,
    NOW,
    FakeCallback,
    FakeMessage,
    add_effect,
    flat_data,
    flat_labels,
    make_intake,
    make_stack,
    pending_answer,
    settings_values,
)


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()


def _stack(*, values=None, effects=None):
    if effects is None:
        effects = ShopEffectRegistry()
        add_effect(effects)
        add_effect(effects, ProductKey.PERSONALITY_VOTE)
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
    assert "услуга сейчас отключена" in text.lower()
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
    assert "Изменить личность" in labels
    assert "Предложить через голосование" in labels
    data = flat_data(choice.message)
    assert "sp:start:personality:0" in data
    assert "sp:start:personality_vote:0" in data


@pytest.mark.asyncio
async def test_personality_one_enabled_way_shows_single_valid_way():
    values = settings_values()
    values["shop.products.personality.enabled"] = False
    stack = _stack(values=values)
    message = _open(stack)
    await panel_handler.open_shop_panel(message)
    assert "🧠 Личность" in flat_labels(message)
    await panel_handler.shop_panel_callback(
        FakeCallback("sp:per", bot=stack.bot, message=message))
    edited = message.edited[-1][0]
    assert "Можно изменить личность через голосование в чате." in edited
    assert "Изменить личность" not in flat_labels(message)
    assert "Предложить через голосование" in flat_labels(message)
    assert "sp:start:personality_vote:0" in flat_data(message)
    assert "sp:start:personality:0" not in flat_data(message)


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
        intent, quorum=0, poll_seconds=600, price_text="75 ★",
        cleanup_guaranteed=True, free=False)
    assert "Оплачено: 75 ★" in paid
    assert "При отклонении — возврат" in paid
    for text in (free, paid):
        lowered = text.lower()
        assert "кворум" not in lowered
        assert "открытое" not in lowered
        assert "можно изменить" not in lowered
        assert "один голос" not in lowered


# ---------------------------------------------------------------------------
# personality content-first sequence (sections 5–12)
# ---------------------------------------------------------------------------
def _callback_data(markup):
    if markup is None:
        return []
    return [button.callback_data
            for row in markup.inline_keyboard for button in row
            if button.callback_data]


def _edited_markup(stack):
    return stack.bot.edited[-1].get("reply_markup")


async def _start_content_flow(stack, duration=0):
    start = FakeCallback(f"sp:start:personality:{duration}", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    session = panel_handler._sessions.get(CHAT, 7001)
    assert session is not None
    return session


async def _describe(stack, text="доброжелательный библиотекарь"):
    await panel_handler.shop_panel_pending_input(
        pending_answer(text, bot=stack.bot))
    return panel_handler._sessions.get(CHAT, 7001)


@pytest.mark.asyncio
async def test_personality_description_is_navigation_only():
    stack = _stack()
    session = await _start_content_flow(stack)
    assert session.stage == "awaiting_description"
    assert session.duration_seconds == 0
    prompt = stack.bot.sent[-1]["text"]
    assert "каким я должен стать" in prompt
    data = _callback_data(stack.bot.sent[-1].get("reply_markup"))
    assert not any(item.startswith(("sp:c:", "sp:e:", "sp:nd:"))
                   for item in data)
    assert any(item.startswith("sp:x:") for item in data)
    assert not stack.bot.invoices and stack.store.list_by_user(7001) == []


@pytest.mark.asyncio
async def test_content_confirmation_blocks_commerce_until_yes():
    stack = _stack()
    session = await _start_content_flow(stack)
    session = await _describe(stack, "доброжелательный библиотекарь")
    assert session.stage == "awaiting_content_confirm"
    text = stack.bot.edited[-1]["text"]
    assert text.startswith("Меняем мою личность на:")
    assert "доброжелательный библиотекарь" in text
    assert "Все верно?" in text
    data = _callback_data(_edited_markup(stack))
    assert any(item.startswith("sp:cc:") for item in data)
    assert any(item.startswith("sp:ce:") for item in data)
    assert any(item.startswith("sp:cx:") for item in data)
    assert not any(item.startswith(("sp:c:", "sp:nd:")) for item in data)

    # An old/manual confirm button before «Да» creates nothing.
    stale = FakeCallback(f"sp:c:{session.token}", bot=stack.bot,
                         message=FakeMessage(
                             message_id=session.session_message_id,
                             bot=stack.bot))
    await panel_handler.shop_panel_callback(stale)
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(7001) == []
    assert panel_handler._sessions.get(
        CHAT, 7001).stage == "awaiting_content_confirm"


@pytest.mark.asyncio
async def test_content_yes_shows_real_tariffs_then_final_card():
    stack = _stack()
    session = await _start_content_flow(stack)
    await _describe(stack, "доброжелательный библиотекарь")
    yes = FakeCallback(f"sp:cc:{session.token}", bot=stack.bot,
                       message=FakeMessage(
                           message_id=session.session_message_id,
                           bot=stack.bot))
    await panel_handler.shop_panel_callback(yes)
    session = panel_handler._sessions.get(CHAT, 7001)
    assert session.stage == "awaiting_duration"
    assert session.content_confirmed is True
    text = stack.bot.edited[-1]["text"]
    assert "Выбери срок" in text
    assert "Выбери тариф до" in text
    data = _callback_data(_edited_markup(stack))
    assert any(item.startswith("sp:nd:") for item in data)

    choose = FakeCallback(f"sp:nd:{session.token}:3600", bot=stack.bot,
                          message=FakeMessage(
                              message_id=session.session_message_id,
                              bot=stack.bot))
    await panel_handler.shop_panel_callback(choose)
    session = panel_handler._sessions.get(CHAT, 7001)
    assert session.stage == "preview"
    final = stack.bot.edited[-1]["text"]
    assert "Личность: доброжелательный библиотекарь" in final
    assert "Срок личности: 1 час" in final
    assert "10 ★" in final
    data = _callback_data(_edited_markup(stack))
    assert not any(item.startswith("sp:nd:") for item in data)
    assert any(item.startswith("sp:c:") for item in data)


@pytest.mark.asyncio
async def test_content_edit_invalidates_confirmation_and_tariff():
    stack = _stack()
    session = await _start_content_flow(stack)
    await _describe(stack, "доброжелательный библиотекарь")
    edit = FakeCallback(f"sp:ce:{session.token}", bot=stack.bot,
                        message=FakeMessage(
                            message_id=session.session_message_id,
                            bot=stack.bot))
    await panel_handler.shop_panel_callback(edit)
    session = panel_handler._sessions.get(CHAT, 7001)
    assert session.stage == "awaiting_description"
    assert session.content_confirmed is False
    assert session.duration_seconds == 0


@pytest.mark.asyncio
async def test_free_personality_runs_full_sequence_without_invoice():
    values = settings_values()
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 0, "label": "1 час"}]
    stack = _stack(values=values)
    session = await _start_content_flow(stack)
    await _describe(stack, "доброжелательный библиотекарь")
    yes = FakeCallback(f"sp:cc:{session.token}", bot=stack.bot,
                       message=FakeMessage(
                           message_id=session.session_message_id,
                           bot=stack.bot))
    await panel_handler.shop_panel_callback(yes)
    session = panel_handler._sessions.get(CHAT, 7001)
    choose = FakeCallback(f"sp:nd:{session.token}:3600", bot=stack.bot,
                          message=FakeMessage(
                              message_id=session.session_message_id,
                              bot=stack.bot))
    await panel_handler.shop_panel_callback(choose)
    session = panel_handler._sessions.get(CHAT, 7001)
    final = stack.bot.edited[-1]["text"]
    assert "Стоимость: Бесплатно" in final
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot,
                           message=FakeMessage(
                               message_id=session.session_message_id,
                               bot=stack.bot))
    await panel_handler.shop_panel_callback(confirm)
    assert stack.bot.invoices == []
    assert stack.store.list_by_user(7001)


@pytest.mark.asyncio
async def test_tariff_deadline_cancels_incomplete_selection(
        tmp_path, monkeypatch):
    clock = [NOW]
    stack = _stack()
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    panel_handler.reset_shop_panel_state()
    monkeypatch.setattr(panel_handler, "_store_now", lambda: clock[0])
    session = await _start_content_flow(stack)
    await _describe(stack, "доброжелательный библиотекарь")
    yes = FakeCallback(f"sp:cc:{session.token}", bot=stack.bot,
                       message=FakeMessage(
                           message_id=session.session_message_id,
                           bot=stack.bot))
    await panel_handler.shop_panel_callback(yes)
    session = store.by_token_any(session.token)
    assert session.stage == "awaiting_duration"
    clock[0] = NOW + timedelta(seconds=31)
    result = await panel_handler.sweep_shop_windows(now=clock[0])
    assert result["expired"] >= 1
    session = store.by_token_any(session.token)
    assert session.stage == "awaiting_content_confirm"
    assert session.session_message_id is None
    assert session.content_confirmed is False
    # An old confirm/tariff button cannot activate the expired selection.
    stale = FakeCallback(f"sp:c:{session.token}", bot=stack.bot,
                         message=FakeMessage(message_id=99001,
                                             bot=stack.bot))
    await panel_handler.shop_panel_callback(stale)
    assert stack.store.list_by_user(7001) == []
    assert stack.bot.invoices == []
    store.close()


@pytest.mark.asyncio
async def test_paid_immediate_personality_charges_without_vote():
    stack = _stack()
    session = await _start_content_flow(stack)
    await _describe(stack, "доброжелательный библиотекарь")
    yes = FakeCallback(f"sp:cc:{session.token}", bot=stack.bot,
                       message=FakeMessage(
                           message_id=session.session_message_id,
                           bot=stack.bot))
    await panel_handler.shop_panel_callback(yes)
    session = panel_handler._sessions.get(CHAT, 7001)
    choose = FakeCallback(f"sp:nd:{session.token}:3600", bot=stack.bot,
                          message=FakeMessage(
                              message_id=session.session_message_id,
                              bot=stack.bot))
    await panel_handler.shop_panel_callback(choose)
    session = panel_handler._sessions.get(CHAT, 7001)
    confirm = FakeCallback(f"sp:c:{session.token}", bot=stack.bot,
                           message=FakeMessage(
                               message_id=session.session_message_id,
                               bot=stack.bot))
    await panel_handler.shop_panel_callback(confirm)
    assert len(stack.bot.invoices) == 1
    orders = stack.store.list_by_user(7001)
    assert orders and orders[0].product_key is ProductKey.PERSONALITY
    assert getattr(orders[0].quote, "duration_seconds", None) == 3600


@pytest.mark.asyncio
async def test_parallel_content_flows_are_independent():
    from tests.test_shop_panel import OTHER, pending_answer
    stack = _stack()
    buyer_start = FakeCallback("sp:start:personality:0", bot=stack.bot)
    other_start = FakeCallback("sp:start:personality:0", user_id=OTHER,
                               bot=stack.bot)
    await panel_handler.shop_panel_callback(buyer_start)
    await panel_handler.shop_panel_callback(other_start)
    buyer = panel_handler._sessions.get(CHAT, 7001)
    other = panel_handler._sessions.get(CHAT, OTHER)
    assert buyer is not None and other is not None
    assert buyer.token != other.token
    await panel_handler.shop_panel_pending_input(
        pending_answer("доброжелательный библиотекарь", bot=stack.bot))
    await panel_handler.shop_panel_pending_input(
        pending_answer("язвительный", bot=stack.bot, user_id=OTHER))
    buyer = panel_handler._sessions.get(CHAT, 7001)
    other = panel_handler._sessions.get(CHAT, OTHER)
    assert buyer.description == "доброжелательный библиотекарь"
    assert other.description == "язвительный"
    assert buyer.content_confirmed is False
    assert other.content_confirmed is False


@pytest.mark.asyncio
async def test_admin_effective_values_reach_the_shop():
    values = settings_values()
    values["shop.products.personality.enabled"] = False
    values["shop.products.personality_vote.enabled"] = True
    values["shop.products.personality_vote.price_xtr"] = 99
    stack = _stack(values=values)
    views = await stack.service.list_offers(user_id=7001, chat_id=CHAT)
    by_key = {view.product.key: view for view in views}
    assert by_key[ProductKey.PERSONALITY].effective.enabled is False
    vote = by_key[ProductKey.PERSONALITY_VOTE]
    assert vote.effective.enabled is True
    assert vote.offers and vote.offers[0].price_xtr == 99
    # The user menu reflects the same effective state.
    message = FakeMessage("/shop", bot=stack.bot, message_id=500)
    await panel_handler.open_shop_panel(message)
    labels = flat_labels(message)
    assert "🧠 Личность" in labels
    assert "🗳 Личность через голосование" not in labels
    await panel_handler.shop_panel_callback(
        FakeCallback("sp:per", bot=stack.bot, message=message))
    assert "Предложить через голосование" in flat_labels(message)


@pytest.mark.asyncio
async def test_vote_way_starts_content_first():
    effects = ShopEffectRegistry()
    add_effect(effects)
    add_effect(effects, ProductKey.PERSONALITY_VOTE)
    stack = _stack(effects=effects)
    start = FakeCallback("sp:start:personality_vote:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    session = panel_handler._sessions.get(CHAT, 7001)
    assert session is not None and session.stage == "awaiting_description"
    session = await _describe(stack, "язвительный")
    assert session.stage == "awaiting_content_confirm"
    text = stack.bot.edited[-1]["text"]
    assert text.startswith("Предлагаем новую личность:")
    # The intake/vote confirm cannot run before «Да».
    stale = FakeCallback(f"sp:ic:{session.token}", bot=stack.bot,
                         message=FakeMessage(
                             message_id=99002, bot=stack.bot))
    await panel_handler.shop_panel_callback(stale)
    assert stack.store.list_by_user(7001) == []
    assert stack.bot.invoices == []
    assert panel_handler._sessions.get(
        CHAT, 7001).stage == "awaiting_content_confirm"


@pytest.mark.asyncio
async def test_vote_tariff_deadline_cancels_incomplete_vote(
        tmp_path, monkeypatch):
    clock = [NOW]
    effects = ShopEffectRegistry()
    add_effect(effects)
    add_effect(effects, ProductKey.PERSONALITY_VOTE)
    stack = _stack(effects=effects)
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    panel_handler.reset_shop_panel_state()
    make_intake(stack)
    monkeypatch.setattr(panel_handler, "_store_now", lambda: clock[0])
    start = FakeCallback("sp:start:personality_vote:0", bot=stack.bot)
    await panel_handler.shop_panel_callback(start)
    await _describe(stack, "язвительный")
    session = panel_handler._sessions.get(CHAT, 7001)
    yes = FakeCallback(f"sp:cc:{session.token}", bot=stack.bot,
                       message=FakeMessage(
                           message_id=session.session_message_id,
                           bot=stack.bot))
    await panel_handler.shop_panel_callback(yes)
    session = store.by_token_any(session.token)
    assert session.stage == "awaiting_duration"
    assert session.tariff_deadline_epoch
    assert "Выбери тариф до" in stack.bot.edited[-1]["text"]
    choose = FakeCallback(f"sp:nd:{session.token}:86400", bot=stack.bot,
                          message=FakeMessage(
                              message_id=session.session_message_id,
                              bot=stack.bot))
    await panel_handler.shop_panel_callback(choose)
    session = store.by_token_any(session.token)
    assert session.stage == "intake_preview"
    assert session.tariff_deadline_epoch
    preview = stack.bot.edited[-1]["text"]
    assert "Выбери тариф до" in preview
    clock[0] = NOW + timedelta(seconds=31)
    result = await panel_handler.sweep_shop_windows(now=clock[0])
    assert result["expired"] >= 1
    session = store.by_token_any(session.token)
    assert session.stage == "cancelled"
    assert session.session_message_id is None
    confirm = FakeCallback(f"sp:ic:{session.token}", bot=stack.bot,
                           message=FakeMessage(message_id=99003,
                                               bot=stack.bot))
    await panel_handler.shop_panel_callback(confirm)
    assert stack.store.list_by_user(7001) == []
    assert stack.bot.invoices == []
    store.close()


@pytest.mark.asyncio
async def test_content_confirmation_survives_restart(tmp_path):
    stack = _stack()
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: NOW)
    panel_handler.setup_shop_panel(stack.service, store=store)
    panel_handler.reset_shop_panel_state()
    session = await _start_content_flow(stack)
    await _describe(stack, "доброжелательный библиотекарь")
    yes = FakeCallback(f"sp:cc:{session.token}", bot=stack.bot,
                       message=FakeMessage(
                           message_id=session.session_message_id,
                           bot=stack.bot))
    await panel_handler.shop_panel_callback(yes)
    token = session.token
    store.close()

    store2 = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                   now_fn=lambda: NOW)
    panel_handler.setup_shop_panel(stack.service, store=store2)
    resumed = store2.by_token_any(token)
    assert resumed is not None
    assert resumed.content_required is True
    assert resumed.content_confirmed is True
    assert resumed.stage in ("awaiting_duration", "preview")
    store2.close()
