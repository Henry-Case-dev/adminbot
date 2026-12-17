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


@pytest.mark.asyncio
async def test_owner_free_avatar_preview_and_vote_terms_use_simple_free():
    """Reviewer findings 1-2: actual owner free is one simple «Бесплатно»."""
    from services import shop_moderation_intent as moderation
    from services.shop_avatar import price_label
    from services.shop_avatar_effect import AvatarPreview
    from services.shop_catalog import AuthorizationSource
    from services.shop_vote_lifecycle import ShopVoteLifecycle
    from services.shop_votes import KIND_PERSONALITY

    quote = SimpleNamespace(
        list_price_xtr=15, actual_price_xtr=0,
        authorization_source=AuthorizationSource.ADMIN_BYPASS)
    assert price_label(quote, admin_mode=True) == "Бесплатно"
    preview = AvatarPreview(
        order=SimpleNamespace(order_id="avatar-order"),
        session=SimpleNamespace(),
        source_content=b"png",
        source_mime="image/png",
        source_origin="sent",
        duration_seconds=3600,
        price_text=price_label(quote, admin_mode=True),
        confirm_label="Запустить",
    )
    caption = preview.caption()
    assert "Стоимость: Бесплатно." in caption
    assert "15 ★" not in caption
    assert "Для вас бесплатно" not in caption

    muted = moderation.IntentDraft(
        capability=moderation.CAP_MUTE, target_user_id=7,
        target_username="target", duration_seconds=600)
    fake_free_price = moderation.build_terms_text(
        muted, quorum=0, poll_seconds=600,
        price_text="15 ★ · Для вас бесплатно",
        cleanup_guaranteed=True, free=True)
    assert fake_free_price == (
        "Бесплатно. Одобрено, если «За» больше «Против».")
    assert "15 ★" not in fake_free_price
    assert "Для вас бесплатно" not in fake_free_price

    owner_order = SimpleNamespace(
        quote=quote, payment=None, order_id="owner-order")
    assert ShopVoteLifecycle._price_text(owner_order) == "Бесплатно"

    # Actual personality_vote publication uses the same simple free price
    # and drops the technical immutable-revision template.
    from tests.test_shop_panel import FakeBot
    bot = FakeBot()
    lifecycle = ShopVoteLifecycle(
        store=None, orders=None, bot=bot, grants=None)
    policy = SimpleNamespace(quorum=0, poll_seconds=600)
    order = SimpleNamespace(
        quote=SimpleNamespace(
            list_price_xtr=15, actual_price_xtr=0,
            authorization_source=AuthorizationSource.ADMIN_BYPASS),
        payment=None, order_id="vote-order")
    message_id = await lifecycle._send_control(
        "vote-1", kind=KIND_PERSONALITY,
        intent={"duration_seconds": 3600},
        proposal_text="Отвечать исключительно стихами",
        chat_id=CHAT, policy=policy, order=order,
        target_facts=None, decision=None, free=True)
    assert message_id is not None
    text = bot.sent[-1]["text"]
    assert "Предложение новой личности для этого чата." in text
    assert "Бесплатно." in text
    assert "15 ★" not in text
    assert "Для вас бесплатно" not in text
    assert "неизменяемый" not in text
    assert "победившая ревизия" not in text
    assert "Голосование открытое" in text
    assert "больше" in text.lower()


@pytest.mark.asyncio
async def test_purchases_replacement_wins_over_terminal_effect_branch():
    """Reviewer finding 3: a formally replaced delivered service stays replaced
    even when the active effect list does not contain its old order id."""
    stack = _stack(admin=True)
    try:
        async def _deliver(text: str):
            result = await stack.service.start_purchase(
                ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
                duration_seconds=3600,
                target={"chat_id": CHAT, "text": text}, now=NOW)
            order = result.order
            running = stack.orders.start_execution(
                order.order_id, expected_version=order.version,
                idempotency_key=f"exec:{order.order_id}", now=NOW)
            return stack.orders.mark_delivered(
                running.order_id, expected_version=running.version,
                idempotency_key=f"deliver:{order.order_id}",
                execution_ref=f"directive:{order.order_id}", now=NOW)

        current = await _deliver("Новый капитан")
        old = await _deliver("Старый сторож")
        text = panel.purchases_text(
            [old], live_order_ids={current.order_id},
            replaced_at={old.order_id: NOW}, now=NOW)
        old_line = next(line for line in text.splitlines()
                        if "Старый сторож" in line)
        assert "Заменена новой услугой" in old_line
        assert "Выполнено" not in old_line
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_personality_screen_hides_unavailable_vote_and_task_question_copy():
    """Reviewer findings 4-5: short task clarification and actual venue
    availability on the personality section."""
    from handlers import shop_panel as panel_handler
    from services.shop_task_plan import CONTENT_QUESTION
    from tests.test_shop_panel import FakeVote

    assert CONTENT_QUESTION == "Опиши, что именно нужно сделать."

    effects = ShopEffectRegistry()
    add_effect(effects)
    add_effect(effects, ProductKey.PERSONALITY_VOTE)
    stack = setup(make_stack(
        effects=effects, values=settings_values(),
        vote=FakeVote(False)))
    try:
        message = FakeMessage("/shop", bot=stack.bot, message_id=500)
        await panel_handler.open_shop_panel(message)
        await panel_handler.shop_panel_callback(
            FakeCallback("sp:per", bot=stack.bot, message=message))
        labels = flat_labels(message)
        assert "Изменить личность" in labels
        assert "Предложить через голосование" not in labels
        edited = message.edited[-1][0]
        assert "Можно изменить личность сразу." in edited
        assert "голосование" not in edited.lower()
        assert "sp:start:personality_vote:0" not in flat_labels(message)
    finally:
        stack.store.close()


def test_indefinite_active_service_shows_its_term():
    from services.shop_catalog import ProductScope
    entry = panel.ServiceEntry(
        product_key=ProductKey.TASK, user_id=BUYER,
        initiator="Покупатель", detail="Присылай сводку по пятницам",
        scope=ProductScope.CHAT, active_until=None, chat_id=CHAT,
        chat_label="Тестовая", indefinite=True)
    line = panel._active_line(entry, now=NOW, chat_id=CHAT)
    assert "Присылай сводку по пятницам" in line
    assert "бессрочно" in line
