"""LP-COMBINED-T01-FIX-01 — active services show the vote's real deadline.

Private «Мои активные услуги» (`sp:active` and its in-place refresh) used the
bought role quote TTL for an order in voting state.  The canonical deadline
is the durable ``shop_votes.closes_at`` (same as ``/shop`` home and Web).
"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services import shop_personality_effect as personality_effect_module
from services import shop_task_effect as task_effect_module
from services.shop_catalog import ProductKey
from services.shop_execution import ShopEffectRegistry
from services.shop_orders import OrderStatus
from services.shop_panel_store import SessionStore
from services.shop_votes import (
    KIND_MODERATION,
    VOTE_CANCELLED,
    VOTE_OPEN,
    VOTE_REJECTED,
    ShopVoteStore,
    VoteRecord,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    FakeCallback,
    FakeEffect,
    FakeMessage,
    add_effect,
    make_stack,
    settings_values,
)

VOTE_NOW = datetime(2026, 12, 15, 9, 0, tzinfo=timezone.utc)
DAY = 86400
HOUR = 3600


@pytest.fixture(autouse=True)
def _isolate_vote_active_deadline():
    panel_handler._panel_service = None
    panel_handler._sessions = SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)


def _values() -> dict:
    values = settings_values()
    values["shop.products.moderation.price_xtr"] = 0
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 7 * DAY, "price_xtr": 0, "label": "7 дней"}]
    return values


def _stack():
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.MODERATION)
    add_effect(effects, ProductKey.PERSONALITY)
    stack = make_stack(effects=effects, values=_values(),
                       now_fn=lambda: VOTE_NOW)
    panel_handler.setup_shop_panel(stack.service)
    panel_handler.reset_shop_panel_state()
    return stack


def _vote_record(order, *, state: str = VOTE_OPEN,
                 closes_at: int | None = None,
                 intent: dict | None = None) -> VoteRecord:
    created = int(VOTE_NOW.timestamp())
    params = {
        "capability": "media_restrict",
        "match_media": "photo,video",
        "duration_seconds": 7 * DAY,
        "target_user_id": 5005,
        "target_username": "u5005",
        "target_label": "Лёха",
        "proposal_text": "запретить фото и видео",
    }
    return VoteRecord(
        vote_id="vote-media-restrict-1", kind=KIND_MODERATION,
        order_id=order.order_id, grant_id=f"grant:{order.order_id}",
        chat_id=CHAT, scope_key=f"chat:{CHAT}", buyer_user_id=BUYER,
        revision=1, state=state,
        intent=intent if intent is not None else params,
        question="Применить предложенное действие?",
        proposal_text="запретить фото и видео",
        closes_at=(created + HOUR if closes_at is None else int(closes_at)),
        created_at=created, updated_at=created, opens_at=created)


async def _vote_order(stack):
    target = {
        "chat_id": CHAT, "capability": "media_restrict",
        "target_user_id": 5005, "target_username": "u5005",
        "target_label": "Лёха", "duration_seconds": 7 * DAY,
        "match_media": "photo,video",
        "proposal_text": "запретить фото и видео",
    }
    result = await stack.service.start_purchase(
        ProductKey.MODERATION, user_id=BUYER, chat_id=CHAT,
        duration_seconds=7 * DAY, target=target, now=VOTE_NOW)
    order = stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key=f"vote-exec:{result.order.order_id}", now=VOTE_NOW)
    assert order.status is OrderStatus.EXECUTING
    return order


async def _delivered_personality(stack):
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=7 * DAY,
        target={"chat_id": CHAT, "text": "Пират"}, now=VOTE_NOW)
    order = stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key=f"deliver-exec:{result.order.order_id}",
        now=VOTE_NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key=f"deliver:{order.order_id}",
        execution_ref=f"directive:{order.order_id}", now=VOTE_NOW)


def _wire_votes(record: VoteRecord) -> ShopVoteStore:
    store = ShopVoteStore(":memory:",
                          now_fn=lambda: int(VOTE_NOW.timestamp()))
    assert store.create(record)
    shop_votes_handler.setup_shop_votes(
        intake=None, lifecycle=SimpleNamespace(store=store))
    return store


def _yalek_timezone(monkeypatch):
    monkeypatch.setattr(panel_handler, "_now", lambda: VOTE_NOW)
    monkeypatch.setattr(
        "services.chat_clock.resolve_chat_timezone_sync",
        lambda chat_id: (("Asia/Yekaterinburg", "chat", "")
                         if int(chat_id) == CHAT
                         else ("UTC", "utc_fallback", "")))


def _buttons(message):
    markup = message.get("reply_markup")
    if markup is None:
        return []
    return [button for row in markup.inline_keyboard for button in row]


@pytest.mark.asyncio
async def test_active_services_and_home_show_vote_closes_at_not_order_quote_ttl(
        monkeypatch):
    _yalek_timezone(monkeypatch)
    stack = _stack()
    vote_store = None
    try:
        order = await _vote_order(stack)
        record = _vote_record(order)
        vote_store = _wire_votes(record)
        assert record.closes_at == int(VOTE_NOW.timestamp()) + HOUR

        # /shop home is the reference surface for the real vote deadline.
        message = FakeMessage("/shop", bot=stack.bot, chat_id=CHAT,
                              user_id=BUYER)
        await panel_handler.open_shop_panel(message)
        home_text = panel.plain_text(message.answers[-1][0])
        assert "15.12 15:00" in home_text
        assert "осталось 1 ч" in home_text
        assert "22.12 14:00" not in home_text

        # sp:active uses the same canonical closes_at/countdown.
        active = FakeCallback("sp:active", user_id=BUYER, chat_id=CHAT,
                              bot=stack.bot)
        await panel_handler.shop_panel_callback(active)
        private = stack.bot.sent[-1]
        assert int(private["chat_id"]) == BUYER
        active_text = panel.plain_text(private["text"])
        assert "Мои активные услуги" in active_text
        assert "Модерация" in active_text
        assert "запрет медиа — Лёха" in active_text
        assert "Идёт голосование" in active_text
        assert "до 15.12 15:00" in active_text
        assert "осталось 1 ч" in active_text
        assert "чат: Тестовая" in active_text
        # The 7-day order quote TTL must not masquerade as the poll deadline.
        assert "22.12 14:00" not in active_text
        assert "осталось 7 дн" not in active_text
        buttons = _buttons(private)
        data = [button.callback_data for button in buttons
                if button.callback_data]
        labels = [button.text for button in buttons]
        assert f"sp:oc:{order.order_id}" in data
        assert any("Отменить: Модерация" in label and "чат: Тестовая" in label
                   for label in labels)
    finally:
        if vote_store is not None:
            vote_store.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_active_refresh_keeps_vote_deadline_when_directive_stops(
        monkeypatch):
    _yalek_timezone(monkeypatch)
    stack = _stack()
    vote_store = None
    try:
        vote_order = await _vote_order(stack)
        record = _vote_record(vote_order)
        vote_store = _wire_votes(record)
        directive = await _delivered_personality(stack)
        fake = FakeEffect(live=True)
        personality_effect_module.set_default_effect(fake)

        active = FakeCallback("sp:active", user_id=BUYER, chat_id=CHAT,
                              bot=stack.bot)
        await panel_handler.shop_panel_callback(active)
        private = stack.bot.sent[-1]
        initial = panel.plain_text(private["text"])
        assert "Пират" in initial and "Модерация" in initial
        vote_line = next(line for line in initial.splitlines()
                         if "Модерация" in line)
        assert "до 15.12 15:00" in vote_line
        assert "осталось 1 ч" in vote_line

        # Stop the directive from a group callback: the private surface is
        # edited in place and the remaining vote row keeps closes_at.
        sent_before = len(stack.bot.sent)
        stop = FakeCallback(f"sp:oc:{directive.order_id}", user_id=BUYER,
                            chat_id=CHAT, bot=stack.bot)
        await panel_handler.shop_panel_callback(stop)
        assert stop.answers[-1]["text"] == "Действие остановлено."
        assert len(stack.bot.sent) == sent_before
        edited = next(entry for entry in reversed(stack.bot.edited)
                      if int(entry.get("chat_id", 0)) == BUYER)
        refreshed = panel.plain_text(edited["text"])
        assert "Пират" not in refreshed
        assert "Модерация" in refreshed
        assert "Идёт голосование" in refreshed
        assert "до 15.12 15:00" in refreshed
        assert "осталось 1 ч" in refreshed
        assert "22.12 14:00" not in refreshed
    finally:
        if vote_store is not None:
            vote_store.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_active_view_keeps_delivered_directive_row_on_its_role_term():
    stack = _stack()
    vote_store = None
    try:
        vote_order = await _vote_order(stack)
        record = _vote_record(vote_order)
        vote_store = _wire_votes(record)
        directive = await _delivered_personality(stack)
        personality_effect_module.set_default_effect(FakeEffect(live=True))
        view = panel.active_view(
            [vote_order, directive], now=VOTE_NOW,
            stoppable_order_ids={directive.order_id},
            chat_id=CHAT, chat_labels={CHAT: "Тестовая"},
            votes={vote_order.order_id: record})
        text = panel.plain_text(view.text)
        vote_line = next(line for line in text.splitlines()
                         if "Модерация" in line)
        directive_line = next(line for line in text.splitlines()
                              if "Пират" in line)
        assert "до 15.12 15:00" in vote_line
        assert "осталось 1 ч" in vote_line
        assert "22.12 14:00" not in vote_line
        assert "действует до 22.12 14:00" in directive_line
        assert "осталось 7 дн" in directive_line
        labels = [button.text for row in view.rows for button in row]
        assert any(label.startswith("Остановить: Личность — Пират")
                   for label in labels)
        assert any(label.startswith("Отменить: Модерация")
                   for label in labels)
    finally:
        if vote_store is not None:
            vote_store.close()
        stack.store.close()


@pytest.mark.asyncio
async def test_missing_unknown_and_closed_vote_rows_are_honest():
    stack = _stack()
    try:
        order = await _vote_order(stack)
        common = dict(now=VOTE_NOW, chat_id=CHAT,
                      chat_labels={CHAT: "Тестовая"})

        # Missing vote row: keep order-level truthful status, never the quote
        # TTL as a poll deadline and never a false completed state.
        missing = panel.plain_text(
            panel.active_view([order], **common).text)
        assert "Идёт голосование" in missing
        assert "22.12 14:00" not in missing
        assert "осталось" not in missing
        assert "Выполнено" not in missing

        # A row without a valid closes_at cannot invent a deadline.
        no_deadline = _vote_record(order, closes_at=0)
        assert panel.vote_deadline(no_deadline) is None
        unknown_deadline = panel.plain_text(panel.active_view(
            [order], votes=[no_deadline], **common).text)
        assert "Идёт голосование" in unknown_deadline
        assert "22.12 14:00" not in unknown_deadline
        assert "осталось" not in unknown_deadline

        # An unknown vote state falls back to order status without TTL.
        unknown = SimpleNamespace(order_id=order.order_id, revision=1,
                                  state="mystery", closes_at=1)
        assert panel.vote_status_text(unknown) == ""
        assert panel.vote_deadline(unknown) is None
        unknown_text = panel.plain_text(panel.active_view(
            [order], votes=[unknown], **common).text)
        assert "Идёт голосование" in unknown_text
        assert "22.12 14:00" not in unknown_text

        # Closed vote: honest terminal status, no expired closes_at countdown
        # and no quote TTL fallback.
        rejected = _vote_record(order, state=VOTE_REJECTED)
        assert panel.vote_deadline(rejected) is None
        rejected_text = panel.plain_text(panel.active_view(
            [order], votes=[rejected], **common).text)
        assert "Голосование отклонено" in rejected_text
        assert "15.12 15:00" not in rejected_text
        assert "22.12 14:00" not in rejected_text
        assert "осталось" not in rejected_text
        cancelled = _vote_record(order, state=VOTE_CANCELLED)
        cancelled_text = panel.plain_text(panel.active_view(
            [order], votes=[cancelled], **common).text)
        assert "Отменено" in cancelled_text
        assert "15.12 15:00" not in cancelled_text
        assert "22.12 14:00" not in cancelled_text

        # Owner-confirmation open vote keeps its canonical status but the
        # same durable closes_at deadline.
        owner = _vote_record(
            order, intent={"capability": "media_restrict",
                           "decision_mode": "owner_confirmation"})
        owner_text = panel.plain_text(panel.active_view(
            [order], votes=[owner], **common).text)
        assert "Ожидает подтверждения владельца" in owner_text
        assert "до 15.12 15:00" in owner_text
        assert "осталось 1 ч" in owner_text
    finally:
        stack.store.close()
