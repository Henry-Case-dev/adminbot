"""SHOP-UX-COPY-CORRECTION-01 — owner reference copy, navigation and states.

The owner directive provides exact reference texts for the Telegram shop and
requires every nested screen to use real current-chat prices, canonical ★,
actual owner free status, hidden disabled services, one short unavailability
reason and no technical/template filler.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services import shop_panel as panel
from services.shop_catalog import (
    OfferContext,
    ProductKey,
    ViewerContext,
)
from services.shop_execution import ShopEffectRegistry
from services.shop_service import ShopProductOffer
from tests.support.shop_catalog_factory import test_catalog as make_catalog
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    FakeAccess,
    FakeCallback,
    FakeMessage,
    NOW,
    add_effect,
    flat_labels,
    make_stack,
    settings_values,
    setup,
)


def _stack(*, values=None, admin=False, effects=None):
    if effects is None:
        effects = ShopEffectRegistry()
        for product in ProductKey:
            add_effect(effects, product)
    stack = make_stack(
        effects=effects,
        values=values if values is not None else settings_values(),
        access=FakeAccess(admin=admin),
    )
    return setup(stack)


def _labels_by_row(view: panel.PanelView) -> list[list[str]]:
    return [[button.text for button in row] for row in view.rows]


@pytest.mark.asyncio
async def test_home_owner_reference_copy_buttons_and_disabled_hiding():
    stack = _stack()
    try:
        views = await stack.service.list_offers(user_id=BUYER, chat_id=CHAT)
        view = panel.home_view(
            views, bot_name="Базовичок", chat_id=CHAT, now=NOW)
        assert view.text.startswith(
            "🛒 <b>Магазин Базовичка</b>\n"
            "🧠 Личность — изменить мой характер.\n"
            "📋 Поручения — поручить мне что-нибудь.\n"
            "⚖️ Модерация — муты, баны и другие ограничения.\n"
            "👤 Аватар — изменить мою аватарку.\n"
            "🎨 Генерации — купить генерации изображений.\n\n"
            "Выбери услугу, с оформлением я помогу.")
        assert _labels_by_row(view) == [
            ["🧠 Личность", "📋 Поручения"],
            ["⚖️ Модерация", "👤 Аватар"],
            ["🎨 Генерации"],
            ["Мои покупки", "История услуг"],
            ["Мои активные услуги", "Закрыть"],
        ]
    finally:
        stack.store.close()

    values = settings_values()
    values["shop.products.task.enabled"] = False
    values["shop.products.avatar.enabled"] = False
    disabled = _stack(values=values)
    try:
        views = await disabled.service.list_offers(user_id=BUYER, chat_id=CHAT)
        view = panel.home_view(
            views, bot_name="Базовичок", chat_id=CHAT, now=NOW)
        assert "Поручения" not in view.text
        all_labels = [b.text for row in view.rows for b in row]
        assert "📋 Поручения" not in all_labels
        assert "👤 Аватар" not in all_labels
        assert "Аватар" not in view.text
        # Enabled services compact without holes.
        assert _labels_by_row(view)[:2] == [
            ["🧠 Личность", "⚖️ Модерация"],
            ["🎨 Генерации"],
        ]
    finally:
        disabled.store.close()


@pytest.mark.asyncio
async def test_personality_reference_copy_buttons_and_factual_cheaper_line():
    cheap = panel.personality_choice_view(
        immediate=True, vote=True, vote_cheaper=True)
    assert ("Можно изменить личность сразу или дешевле, через голосование "
            "в чате.") in cheap.text
    assert _labels_by_row(cheap) == [
        ["Изменить личность"],
        ["Предложить через голосование"],
        ["← Назад", "Закрыть"],
    ]

    normal = panel.personality_choice_view(
        immediate=True, vote=True, vote_cheaper=False)
    assert ("Можно изменить личность сразу или через голосование в чате."
            in normal.text)
    assert "дешевле" not in normal.text

    only_immediate = panel.personality_choice_view(
        immediate=True, vote=False)
    assert "Можно изменить личность сразу." in only_immediate.text
    assert _labels_by_row(only_immediate)[0] == ["Изменить личность"]
    assert all("голосование" not in b.text.lower()
               for row in only_immediate.rows for b in row)
    only_vote = panel.personality_choice_view(immediate=False, vote=True)
    assert "Можно изменить личность через голосование в чате." in only_vote.text
    assert _labels_by_row(only_vote)[0] == ["Предложить через голосование"]
    assert all(b.text != "Изменить личность"
               for row in only_vote.rows for b in row)

    # Real prices decide whether "дешевле" is true; default vote is 150 and
    # immediate starts at 10 -> no cheaper claim.
    stack = _stack()
    try:
        views = await stack.service.list_offers(user_id=BUYER, chat_id=CHAT)
        assert panel.personality_vote_cheaper(views) is False
    finally:
        stack.store.close()

    values = settings_values()
    values["shop.products.personality_vote.price_xtr"] = 5
    cheap_stack = _stack(values=values)
    try:
        views = await cheap_stack.service.list_offers(user_id=BUYER, chat_id=CHAT)
        assert panel.personality_vote_cheaper(views) is True
    finally:
        cheap_stack.store.close()


@pytest.mark.asyncio
async def test_product_screens_use_reference_copy_and_no_template_filler():
    stack = _stack()
    try:
        views = await stack.service.list_offers(user_id=BUYER, chat_id=CHAT)
        by_key = {view.product.key: view for view in views}
        rendered = {
            key: panel.product_view(view, now=NOW, chat_id=CHAT)
            for key, view in by_key.items()
        }

        task = rendered[ProductKey.TASK]
        assert "📋 <b>Поручения</b>" in task.text
        assert "Поручи мне что-нибудь." in task.text
        assert "- Напомни завтра о встрече." in task.text
        assert "- Каждое утро присылай новости." in task.text
        assert "- Когда Вася напишет, отправь ему эту картинку." in task.text
        assert "<b>Тарифы:</b>" in task.text
        assert any(b.text == "Дать поручение"
                   for row in task.rows for b in row)

        moderation = rendered[ProductKey.MODERATION]
        assert "⚖️ <b>Модерация</b>" in moderation.text
        assert "Предложи замутить, кикнуть или забанить участника" in \
            moderation.text
        assert ("Решение принимается голосованием. Если голосов за больше, "
                "чем против, я выполню действие.") in moderation.text
        assert any(b.text == "Предложить модерацию"
                   for row in moderation.rows for b in row)

        avatar = rendered[ProductKey.AVATAR]
        assert "👤 <b>Аватар</b>" in avatar.text
        assert "Измени мою аватарку на выбранное время." in avatar.text
        assert ("Отправь картинку или ответь на изображение, которое хочешь "
                "поставить.") in avatar.text
        assert any(b.text == "Изменить аватар"
                   for row in avatar.rows for b in row)

        generation = rendered[ProductKey.IMAGE_GENERATION]
        assert "🎨 <b>Генерации</b>" in generation.text
        assert ("Купи генерации, чтобы просить меня создавать и редактировать "
                "изображения.") in generation.text
        assert "Купленные генерации не сгорают." in generation.text
        assert "<b>Твой баланс:</b>" in generation.text
        assert any(b.text == "Купить генерации"
                   for row in generation.rows for b in row)

        combined = "\n".join(view.text for view in rendered.values())
        for forbidden in (
                "Это лишь примеры", "Предложи действие в отношении",
                "Как оформить", "Результат и статус появятся после ответа",
                "Запустить поручение", "Для вас бесплатно",
                "asset_id", "grant", "executor"):
            assert forbidden not in combined, forbidden
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_moderation_vote_unavailable_shows_one_short_reason():
    catalog = make_catalog({
        "shop.products.moderation.enabled": True,
        "shop.products.moderation.pricing_mode": "fixed",
        "shop.products.moderation.price_xtr": 100,
    }, chat_id=CHAT, migration_state="applied")
    offer = catalog.evaluate(
        ProductKey.MODERATION,
        OfferContext(
            chat_id=CHAT, viewer=ViewerContext(user_id=BUYER),
            target={"action_key": "ban", "target_user_id": 5005},
            executor_available=True, vote_available=False),
        duration_seconds=3600)
    # Even if the live action projection lists actions, impossible voting
    # blocks the entire product: no unavailable tariffs/CTA, one reason.
    view = ShopProductOffer(
        offer.product, offer.effective, (offer,),
        moderation={"actions": [{
            "key": "ban", "title": "Бан", "available": True,
            "condition_label": "100 ★", "tiers": []}]})
    rendered = panel.product_view(view, now=NOW, chat_id=CHAT)
    reason = "Модерация доступна только там, где я могу провести голосование."
    assert rendered.text.count(reason) == 1
    assert "Тарифы:" not in rendered.text
    assert not any(b.text == "Предложить модерацию"
                   for row in rendered.rows for b in row)
    assert [b.text for row in rendered.rows for b in row][:2] == [
        "← Назад", "Закрыть"]
