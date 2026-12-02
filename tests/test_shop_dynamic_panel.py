"""SHOP-DYNAMIC-PANEL-01 (Wave 3) — live state instead of a static catalog.

Real handler + real SQLite stores (shop store, vote store, claim tables):
the main panel shows the actual active services / running vote / executing
order / recent completions, product cards show the live state (free, active,
overridable with the server price, protected), natural expiry and buyer stop
return the card to free, and no technical id ever reaches user-visible text.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_claims as claims
from services import shop_panel as panel
from services import shop_personality_effect as personality_effect_module
from services import shop_task_effect as task_effect_module
from services.shop_catalog import MappingSettings, ProductKey, ShopCatalog
from services.shop_context import ClaimContextPort
from services.shop_execution import ShopEffectRegistry
from services.shop_store import SQLiteShopStore
from services.shop_votes import (
    KIND_MODERATION,
    VOTE_OPEN,
    ShopVoteStore,
    VoteRecord,
)
from tests.test_shop_claims_conflict import ensure_claim_schema, held_claim
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    OTHER,
    FakeBot,
    FakeCallback,
    FakeEffect,
    FakeMessage,
    _free_personality_values,
    add_effect,
    flat_data,
    make_stack,
    settings_values,
)


class Clock:
    def __init__(self, value: datetime = NOW):
        self.value = value


class NamedBot(FakeBot):
    """Human names, so a leaked numeric id can never hide in a fake name."""

    NAMES = {BUYER: "LightNight", OTHER: "Vasek"}

    async def get_chat_member(self, chat_id, user_id):
        member = await super().get_chat_member(chat_id, user_id)
        member.user.first_name = self.NAMES.get(int(user_id), "Участник")
        member.user.last_name = ""
        return member


@pytest.fixture(autouse=True)
def _isolate_panel():
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    panel_handler._panel_service = None
    panel_handler.reset_shop_panel_state()
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def setup(stack):
    panel_handler.setup_shop_panel(stack.service)
    panel_handler.reset_shop_panel_state()
    stack.bot = NamedBot()
    return stack


async def _deliver_personality(stack, user_id: int, *, days: int = 30):
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=user_id, chat_id=CHAT,
        duration_seconds=days * 86400, target={"chat_id": CHAT, "text": "Пират"})
    order = stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key=f"exec:{result.order.order_id}", now=NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key=f"deliver:{order.order_id}",
        execution_ref=f"directive:{order.order_id}", now=NOW)


async def _executing_task(stack, user_id: int):
    result = await stack.service.start_purchase(
        ProductKey.TASK, user_id=user_id, chat_id=CHAT,
        target={"chat_id": CHAT, "action": "Отправь готово"})
    return stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key=f"task-exec:{result.order.order_id}", now=NOW)


async def _cancelled_task(stack, user_id: int, *, key: str):
    result = await stack.service.start_purchase(
        ProductKey.TASK, user_id=user_id, chat_id=CHAT,
        target={"chat_id": CHAT, "action": "Отправь готово"})
    return stack.orders.cancel(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key=f"cancel:{key}", reason="test_cancel", now=NOW)


def _vote_store() -> ShopVoteStore:
    store = ShopVoteStore(":memory:")
    record = VoteRecord(
        vote_id="vote-live-1", kind=KIND_MODERATION,
        order_id="moderation-order", grant_id="grant-1", chat_id=CHAT,
        scope_key=f"chat:{CHAT}", buyer_user_id=OTHER, revision=1,
        state=VOTE_OPEN,
        intent={"effective_quorum": 2, "eligible_voters": 5,
                "decision_mode": "poll"},
        question="Применить предложенное действие?",
        closes_at=int(NOW.timestamp()) + 600,
        created_at=int(NOW.timestamp()), updated_at=int(NOW.timestamp()))
    assert store.create(record)
    shop_votes_handler.setup_shop_votes(
        intake=None, lifecycle=SimpleNamespace(store=store))
    return store


@pytest.mark.asyncio
async def test_main_panel_shows_active_vote_executing_and_recent(
        monkeypatch):
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    add_effect(effects, ProductKey.TASK)
    values = _free_personality_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=effects, values=values,
                             now_fn=lambda: clock.value))
    personality_effect_module.set_default_effect(FakeEffect(live=True))
    vote_store = _vote_store()
    try:
        active = await _deliver_personality(stack, OTHER)
        executing = await _executing_task(stack, BUYER)
        recent = await _cancelled_task(stack, OTHER, key="recent")
        message = FakeMessage("/shop", bot=stack.bot)
        await panel_handler.open_shop_panel(message)
        text = message.answers[-1][0]
        assert "⚡ <b>Сейчас активно</b>" in text
        assert "🧠 <b>Личность</b>" in text and "Vasek" in text
        assert "⏳ <b>В процессе</b>" in text
        assert "⚖️ <b>Модерация</b> — идёт голосование" in text
        assert "кворум 2 из 5" in text
        assert "📋 <b>Поручение</b> — Выполняю поручение" in text
        assert "<b>Недавно завершено</b>" in text
        assert "Отменено" in text
        for order in (active, executing, recent):
            assert order.order_id not in text
            assert order.status is not None
        for raw_id in ("7001", "7002", "vote-live-1", "moderation-order"):
            assert raw_id not in text
        assert "personality" not in text
        assert "sp:" not in text
        assert "sp:hist" in flat_data(message)
    finally:
        vote_store.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_empty_state_is_one_compact_line():
    stack = setup(make_stack(effects=ShopEffectRegistry()))
    try:
        message = FakeMessage("/shop", bot=stack.bot)
        await panel_handler.open_shop_panel(message)
        text = message.answers[-1][0]
        assert text.count("Сейчас нет активных услуг.") == 1
        assert "Сейчас активно" not in text
        assert "В процессе" not in text
        assert "Недавно завершено" not in text
    finally:
        stack.store.close()


def _claim_stack(tmp_path, *, clock: Clock, values: dict | None = None):
    path = str(tmp_path / "claims.db")
    ensure_claim_schema(path)
    store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings(
        values if values is not None else settings_values()))
    port = ClaimContextPort(store, allow_replacement=True, catalog=catalog,
                            now_fn=lambda: clock.value)
    return store, catalog, port


@pytest.mark.asyncio
async def test_product_card_shows_overridable_price_and_protected_state(
        tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    store, catalog, port = _claim_stack(tmp_path, clock=clock)
    registry = ShopEffectRegistry()
    add_effect(registry)
    stack = setup(make_stack(catalog=catalog, claim_port=port,
                             effects=registry, now_fn=lambda: clock.value))
    key = claims.personality_key(CHAT)
    try:
        store.insert_claim(held_claim(
            resource=key, order_id="old-order", user_id=OTHER, bid_xtr=100,
            active_until=int(NOW.timestamp()) + 3600))
        card = FakeCallback("sp:p:personality", bot=stack.bot)
        await panel_handler.shop_panel_callback(card)
        text = card.message.edited[-1][0]
        assert "Сейчас действует: другой участник" in text
        assert "Стоимость перебития: 200 ⭐" in text
        assert str(OTHER) not in text and "old-order" not in text

        store.release_claim(key, "old-order", expected_revision=1,
                            reason="test", now=int(NOW.timestamp()))
        store.insert_claim(held_claim(
            resource=key, order_id="vote-order", user_id=OTHER, bid_xtr=100,
            protected=True, state=claims.ClaimState.PENDING,
            active_until=int(NOW.timestamp()) + 3600))
        protected = FakeCallback("sp:p:personality", bot=stack.bot)
        await panel_handler.shop_panel_callback(protected)
        text = protected.message.edited[-1][0]
        assert "защищена" in text and "идёт голосование" in text
        assert "Стоимость перебития" not in text
        assert str(OTHER) not in text
    finally:
        stack.store.close()
        store.close()


@pytest.mark.asyncio
async def test_card_returns_to_free_after_natural_expiry(tmp_path,
                                                        monkeypatch):
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    store, catalog, port = _claim_stack(tmp_path, clock=clock)
    registry = ShopEffectRegistry()
    add_effect(registry)
    stack = setup(make_stack(catalog=catalog, claim_port=port,
                             effects=registry, now_fn=lambda: clock.value))
    key = claims.personality_key(CHAT)
    try:
        store.insert_claim(held_claim(
            resource=key, order_id="old-order", user_id=OTHER, bid_xtr=100,
            active_until=int(NOW.timestamp()) + 3600))
        before = FakeCallback("sp:p:personality", bot=stack.bot)
        await panel_handler.shop_panel_callback(before)
        assert "Стоимость перебития: 200 ⭐" in before.message.edited[-1][0]
        assert "Сейчас действует" in before.message.edited[-1][0]

        clock.value = NOW + timedelta(hours=2)
        after = FakeCallback("sp:p:personality", bot=stack.bot)
        await panel_handler.shop_panel_callback(after)
        text = after.message.edited[-1][0]
        assert "Сейчас действует" not in text
        assert "Стоимость перебития" not in text
        assert "• 1 час — 10 ⭐" in text
    finally:
        stack.store.close()
        store.close()


@pytest.mark.asyncio
async def test_buyer_stop_releases_claim_and_card_returns_to_free(
        tmp_path, monkeypatch):
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    store, catalog, port = _claim_stack(
        tmp_path, clock=clock, values=_free_personality_values())
    registry = ShopEffectRegistry()
    add_effect(registry)
    stack = setup(make_stack(store=store, catalog=catalog, claim_port=port,
                             effects=registry, now_fn=lambda: clock.value))
    personality_effect_module.set_default_effect(FakeEffect(live=True))
    key = claims.personality_key(CHAT)
    try:
        order = await _deliver_personality(stack, BUYER)
        assert store.live_claims([key], now=int(NOW.timestamp()))
        before = FakeCallback("sp:p:personality", bot=stack.bot)
        await panel_handler.shop_panel_callback(before)
        assert "Сейчас действует: ты" in before.message.edited[-1][0]

        stop = FakeCallback(f"sp:oc:{order.order_id}", bot=stack.bot)
        await panel_handler.shop_panel_callback(stop)
        assert stop.answers[-1]["text"] == "Действие остановлено."
        assert store.live_claims([key], now=int(clock.value.timestamp())) == ()

        after = FakeCallback("sp:p:personality", bot=stack.bot)
        await panel_handler.shop_panel_callback(after)
        text = after.message.edited[-1][0]
        assert "Сейчас действует" not in text
        assert "Стоимость перебития" not in text
        assert "Тарифы" in text
        assert order.order_id not in text
    finally:
        stack.store.close()
        store.close()


@pytest.mark.asyncio
async def test_history_shows_completed_expired_service(monkeypatch):
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    registry = ShopEffectRegistry()
    add_effect(registry, ProductKey.PERSONALITY)
    values = settings_values()
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 0, "label": "1 час"}]
    stack = setup(make_stack(effects=registry, values=values,
                             now_fn=lambda: clock.value))
    personality_effect_module.set_default_effect(FakeEffect(live=False))
    try:
        order = await _deliver_personality_short(stack)
        clock.value = NOW + timedelta(hours=2)
        history = FakeCallback("sp:hist", bot=stack.bot)
        await panel_handler.shop_panel_callback(history)
        text = history.message.edited[-1][0]
        assert "📜 <b>История</b>" in text
        assert "Выполнено" in text
        assert order.order_id not in text
    finally:
        stack.store.close()


async def _deliver_personality_short(stack):
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=3600, target={"chat_id": CHAT, "text": "Пират"})
    order = stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key=f"short-exec:{result.order.order_id}", now=NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key=f"short-deliver:{order.order_id}",
        execution_ref=f"directive:{order.order_id}", now=NOW)


@pytest.mark.asyncio
async def test_history_is_paged_and_never_renders_technical_ids():
    registry = ShopEffectRegistry()
    add_effect(registry, ProductKey.TASK)
    values = settings_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=registry, values=values))
    try:
        orders = []
        for index in range(9):
            orders.append(await _cancelled_task(
                stack, OTHER, key=f"hist-{index}"))
        first = FakeCallback("sp:hist", bot=stack.bot)
        await panel_handler.shop_panel_callback(first)
        text = first.message.edited[-1][0]
        assert "📜 <b>История</b>" in text
        assert "Отменено" in text and "Vasek" in text
        data = flat_data(first.message)
        assert "sp:hist:1" in data
        assert str(OTHER) not in text
        for order in orders:
            assert order.order_id not in text

        second = FakeCallback("sp:hist:1", bot=stack.bot)
        await panel_handler.shop_panel_callback(second)
        text = second.message.edited[-1][0]
        assert "История" in text
        assert "sp:hist:0" in flat_data(second.message)
        assert "← Предыдущая" in [
            button.text for row in second.message.edited[-1][1][
                "reply_markup"].inline_keyboard for button in row]
    finally:
        stack.store.close()
