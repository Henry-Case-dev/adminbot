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
from services import shop_auction as auction
from services import shop_claims as claims
from services import shop_panel as panel
from services.shop_orders import (
    ACTIVE_SESSION_CANCELLED_REASON,
    FinancialState,
    OrderStatus,
    RefundRecord,
)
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
from services.stars_payments import encode_invoice_payload
from tests.test_shop_claims_conflict import ensure_claim_schema, held_claim
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    OTHER,
    SECRET,
    FakeBot,
    FakeCallback,
    FakeEffect,
    FakeMessage,
    _free_personality_values,
    _paid_personality_values,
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
        user = getattr(member, "user", None)
        if user is not None:
            user.first_name = self.NAMES.get(int(user_id), "Участник")
            user.last_name = ""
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
        assert "⚡ <b>Активные услуги чата</b>" in text
        assert "🧠 <b>Личность</b>" in text and "Vasek" in text
        assert "⚖️ <b>Модерация</b>" in text and "идёт голосование" in text
        assert "10 мин" in text
        assert "кворум" not in text.lower()
        assert "📋 <b>Поручение</b>" in text and "Выполняю поручение" in text
        assert "<b>Недавно завершено</b>" not in text
        assert "Отменено" not in text
        for order in (active, executing, recent):
            assert order.order_id not in text
            assert order.status is not None
        for raw_id in ("7001", "7002", "vote-live-1", "moderation-order"):
            assert raw_id not in text
        assert "personality" not in text
        assert "sp:" not in text
        assert "sp:hist" in flat_data(message)
        history = FakeCallback("sp:hist", bot=stack.bot)
        await panel_handler.shop_panel_callback(history)
        assert "Отменено" in history.message.edited[-1][0]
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
        assert "Выбери услугу, с оформлением я помогу." in text
        assert "Сейчас нет активных услуг." not in text
        assert "Активные услуги чата" not in text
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
        assert "Стоимость перебития: 200 ★" in text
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
        assert "Стоимость перебития: 200 ★" in before.message.edited[-1][0]
        assert "Сейчас действует" in before.message.edited[-1][0]

        clock.value = NOW + timedelta(hours=2)
        after = FakeCallback("sp:p:personality", bot=stack.bot)
        await panel_handler.shop_panel_callback(after)
        text = after.message.edited[-1][0]
        assert "Сейчас действует" not in text
        assert "Стоимость перебития" not in text
        assert "• Личность на 1 час — 10 ★" in text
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
        assert "Сейчас действует" in before.message.edited[-1][0]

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
async def test_canonical_close_releases_claim_exactly_once(
        tmp_path, monkeypatch):
    """v59: canonical close releases the live claim once, idempotently.

    A repeat close (retry/duplicate tap) must not release a second time and
    must not touch the payment fact: the order stays delivered with no refund.
    """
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
        live = store.claims_for_order(order.order_id)
        assert len(live) == 1
        assert live[0].state in (claims.ClaimState.HELD,
                                 claims.ClaimState.PENDING)
        revision = int(live[0].revision)

        closed = stack.orders.cancel_active_session(
            order.order_id, expected_version=order.version,
            idempotency_key="close:once",
            reason=ACTIVE_SESSION_CANCELLED_REASON, now=NOW)
        released = store.claims_for_order(order.order_id)
        assert len(released) == 1
        assert released[0].state is claims.ClaimState.RELEASED
        assert int(released[0].revision) == revision + 1
        assert released[0].release_reason == ACTIVE_SESSION_CANCELLED_REASON
        assert closed.status is OrderStatus.DELIVERED
        assert closed.refund is None
        assert closed.financial_state not in (
            FinancialState.REFUND_PENDING, FinancialState.REFUNDED)

        again = stack.orders.cancel_active_session(
            order.order_id, expected_version=closed.version,
            idempotency_key="close:repeat",
            reason=ACTIVE_SESSION_CANCELLED_REASON, now=NOW)
        rows = store.claims_for_order(order.order_id)
        assert len(rows) == 1
        assert rows[0].state is claims.ClaimState.RELEASED
        assert int(rows[0].revision) == revision + 1  # no second release
        assert again.refund is None
        assert again.status is OrderStatus.DELIVERED
        assert store.live_claims([key], now=int(clock.value.timestamp())) == ()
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
        assert "📜 <b>История услуг</b>" in text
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


def _replacement_record(*, old_order_id: str, new_order_id: str,
                        state: str = auction.STATE_APPLIED,
                        created_at: int | None = None) -> auction.Replacement:
    moment = int(NOW.timestamp()) if created_at is None else int(created_at)
    return auction.Replacement(
        replacement_id=auction.replacement_id_for(
            new_order_id, claims.personality_key(CHAT)),
        resource_key=claims.personality_key(CHAT),
        kind=auction.KIND_REPLACE, new_order_id=new_order_id,
        new_user_id=BUYER, new_bid_xtr=200,
        replaced_order_id=old_order_id, replaced_user_id=OTHER,
        replaced_bid_xtr=100, replaced_revision=1,
        state=state, snapshot={"holder_order_id": old_order_id},
        created_at=moment, updated_at=moment)


def _insert_replacement_chain(store, *, old_order_id: str,
                              new_order_id: str) -> None:
    """Real claim rows: old released, new holder live, replacement recorded."""
    key = claims.personality_key(CHAT)
    for claim in store.claims_for_order(old_order_id):
        if claim.state in (claims.ClaimState.HELD, claims.ClaimState.PENDING):
            store.release_claim(
                key, old_order_id, expected_revision=claim.revision,
                reason="outbid", now=int(NOW.timestamp()))
    store.insert_claim(held_claim(
        resource=key, order_id=new_order_id, user_id=BUYER, bid_xtr=200,
        active_until=int(NOW.timestamp()) + 30 * 86400))
    store.insert_replacement(_replacement_record(
        old_order_id=old_order_id, new_order_id=new_order_id))


@pytest.mark.asyncio
async def test_replaced_service_in_history_immediately_and_after_term(
        tmp_path, monkeypatch):
    """R1-F1: a replaced service is history at once, never later «Выполнено»."""
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    store, catalog, port = _claim_stack(
        tmp_path, clock=clock, values=_free_personality_values())
    registry = ShopEffectRegistry()
    add_effect(registry)
    stack = setup(make_stack(store=store, catalog=catalog, claim_port=port,
                             effects=registry, now_fn=lambda: clock.value))
    personality_effect_module.set_default_effect(FakeEffect(live=False))
    try:
        old = await _deliver_personality(stack, OTHER)
        _insert_replacement_chain(store, old_order_id=old.order_id,
                                  new_order_id="new-holder-order")

        home = FakeMessage("/shop", bot=stack.bot)
        await panel_handler.open_shop_panel(home)
        home_text = home.answers[-1][0]
        assert "Активные услуги чата" not in home_text
        assert "Заменена новой услугой" not in home_text
        assert "Выполнено" not in home_text

        history = FakeCallback("sp:hist", bot=stack.bot)
        await panel_handler.shop_panel_callback(history)
        text = history.message.edited[-1][0]
        assert "Заменена новой услугой" in text
        assert "Выполнено" not in text
        assert "Завершённых услуг пока нет." not in text
        assert old.order_id not in text

        # The quote term passes: the displaced order must stay «Заменена»,
        # never turn into «Выполнено» from the elapsed duration alone.
        clock.value = NOW + timedelta(days=31)
        later = FakeCallback("sp:hist", bot=stack.bot)
        await panel_handler.shop_panel_callback(later)
        later_text = later.message.edited[-1][0]
        assert "Заменена новой услугой" in later_text
        assert "Выполнено" not in later_text
    finally:
        stack.store.close()
        store.close()


@pytest.mark.asyncio
async def test_delivered_effect_without_live_effect_is_terminal_before_term(
        monkeypatch):
    """R1-F1 same root: no live effect means terminal now, not «Действует до»."""
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    registry = ShopEffectRegistry()
    add_effect(registry, ProductKey.PERSONALITY)
    values = _free_personality_values(days=30)
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 0, "label": "1 час"}]
    stack = setup(make_stack(effects=registry, values=values,
                             now_fn=lambda: clock.value))
    personality_effect_module.set_default_effect(FakeEffect(live=False))
    try:
        order = await _deliver_personality_short(stack)
        # The one-hour quote term is still running at NOW.
        home = FakeMessage("/shop", bot=stack.bot)
        await panel_handler.open_shop_panel(home)
        home_text = home.answers[-1][0]
        assert "Активные услуги чата" not in home_text
        assert "Действует до" not in home_text

        history = FakeCallback("sp:hist", bot=stack.bot)
        await panel_handler.shop_panel_callback(history)
        text = history.message.edited[-1][0]
        assert "Выполнено" in text
        assert "Завершённых услуг пока нет." not in text
        assert order.order_id not in text
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_history_keeps_stopped_effect_cancelled_not_completed(
        monkeypatch):
    """A buyer-stopped delivered effect stays «Отменено»; no false «Выполнено»."""
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    registry = ShopEffectRegistry()
    add_effect(registry, ProductKey.PERSONALITY)
    values = _free_personality_values()
    values["shop.products.personality.tiers"] = [
        {"duration_seconds": 3600, "price_xtr": 0, "label": "1 час"}]
    stack = setup(make_stack(effects=registry, values=values,
                             now_fn=lambda: clock.value))
    try:
        order = await _deliver_personality_short(stack)
        stopped = stack.orders.cancel_active_session(
            order.order_id, expected_version=order.version,
            idempotency_key="stop-history", now=NOW)
        assert panel.is_cancelled_session(stopped)

        history = FakeCallback("sp:hist", bot=stack.bot)
        await panel_handler.shop_panel_callback(history)
        text = history.message.edited[-1][0]
        assert "Отменено" in text
        assert "Выполнено" not in text
    finally:
        stack.store.close()


async def _paid_delivered_personality(stack):
    """Real paid personality order, executed and delivered."""
    result = await stack.service.start_purchase(
        ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
        duration_seconds=30 * 86400,
        target={"chat_id": CHAT, "text": "Пират"})
    order = result.order
    quote = order.quote
    assert quote is not None and int(quote.actual_price_xtr) > 0
    payload = encode_invoice_payload(
        order_id=order.order_id, nonce=quote.nonce,
        amount_xtr=quote.actual_price_xtr, secret=SECRET)
    await stack.service.handle_successful_payment(
        payer_user_id=BUYER, chat_id=CHAT, currency="XTR",
        total_amount=quote.actual_price_xtr, invoice_payload=payload,
        charge_id=f"charge-refund-{order.order_id}", paid_at=NOW, now=NOW)
    current = stack.store.get(order.order_id)
    executing = stack.orders.start_execution(
        current.order_id, expected_version=current.version,
        idempotency_key=f"refund-exec:{current.order_id}", now=NOW)
    return stack.orders.mark_delivered(
        executing.order_id, expected_version=executing.version,
        idempotency_key=f"refund-deliver:{executing.order_id}",
        execution_ref=f"directive:{executing.order_id}", now=NOW)


@pytest.mark.asyncio
async def test_refund_pending_delivered_effect_keeps_refund_label(
        monkeypatch):
    """R2-F1: a delivered effect awaiting a refund is never «Выполнено»."""
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    registry = ShopEffectRegistry()
    add_effect(registry, ProductKey.PERSONALITY)
    stack = setup(make_stack(effects=registry,
                             values=_paid_personality_values(),
                             now_fn=lambda: clock.value))
    personality_effect_module.set_default_effect(FakeEffect(live=False))
    try:
        delivered = await _paid_delivered_personality(stack)
        pending = RefundRecord(
            refund_id="refund-dp-1", amount_xtr=10,
            reason_code="service_not_delivered", status="pending",
            created_at=NOW)
        waiting = stack.orders.record_refund_pending(
            delivered.order_id, pending,
            expected_version=delivered.version,
            idempotency_key="refund-pending-dp", now=NOW)
        assert waiting.status is OrderStatus.DELIVERED
        assert waiting.financial_state is FinancialState.REFUND_PENDING
        assert panel.status_text(waiting) == "Возвращаю звёзды"

        home = FakeMessage("/shop", bot=stack.bot)
        await panel_handler.open_shop_panel(home)
        home_text = home.answers[-1][0]
        assert "Возвращаю звёзды" not in home_text
        assert "Выполнено" not in home_text

        history = FakeCallback("sp:hist", bot=stack.bot)
        await panel_handler.shop_panel_callback(history)
        text = history.message.edited[-1][0]
        assert "Возвращаю звёзды" in text
        assert "Выполнено" not in text

        confirmed = RefundRecord(
            refund_id="refund-dp-1", amount_xtr=10,
            reason_code="service_not_delivered", status="confirmed",
            created_at=NOW, confirmed_at=NOW + timedelta(minutes=2))
        refunded = stack.orders.mark_refunded(
            waiting.order_id, confirmed, expected_version=waiting.version,
            idempotency_key="refund-confirmed-dp", now=NOW)
        assert refunded.status is OrderStatus.REFUNDED

        refund_history = FakeCallback("sp:hist", bot=stack.bot)
        await panel_handler.shop_panel_callback(refund_history)
        refund_text = refund_history.message.edited[-1][0]
        assert "Звёзды возвращены" in refund_text
        assert "Выполнено" not in refund_text
    finally:
        stack.store.close()


@pytest.mark.asyncio
async def test_list_by_chat_status_filter_applies_to_both_branches():
    """R1-N3: statuses must filter the origin branch too, not just one side."""
    registry = ShopEffectRegistry()
    add_effect(registry)
    add_effect(registry, ProductKey.AVATAR)
    stack = setup(make_stack(effects=registry))
    try:
        chat_order = (await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            duration_seconds=3600,
            target={"chat_id": CHAT, "text": "Пират"})).order
        global_order = (await stack.service.start_purchase(
            ProductKey.AVATAR, user_id=BUYER, chat_id=CHAT,
            duration_seconds=3600,
            target={"file_id": "photo-1", "origin": "sent"})).order
        awaiting = stack.store.list_by_chat(
            CHAT, statuses=[OrderStatus.AWAITING_PAYMENT])
        assert {order.order_id for order in awaiting} == {
            chat_order.order_id, global_order.order_id}
        # A chat-scoped non-matching order previously leaked through the
        # unparenthesised OR branch; the status filter must apply to both.
        assert stack.store.list_by_chat(
            CHAT, statuses=[OrderStatus.DELIVERED]) == []
    finally:
        stack.store.close()


async def _deliver_task(stack, user_id: int, *, duration_seconds: int = 3600):
    result = await stack.service.start_purchase(
        ProductKey.TASK, user_id=user_id, chat_id=CHAT,
        duration_seconds=duration_seconds,
        target={"chat_id": CHAT, "action": "Отправь готово"})
    order = stack.orders.start_execution(
        result.order.order_id, expected_version=result.order.version,
        idempotency_key=f"task-live-exec:{result.order.order_id}", now=NOW)
    return stack.orders.mark_delivered(
        order.order_id, expected_version=order.version,
        idempotency_key=f"task-live-deliver:{order.order_id}",
        execution_ref=f"directive:{order.order_id}", now=NOW)


@pytest.mark.asyncio
async def test_product_card_state_is_not_limited_by_main_panel_sample(
        monkeypatch):
    """R1-N1: a card reads its own authoritative state, not the 8-item sample."""
    clock = Clock()
    monkeypatch.setattr(panel_handler, "_now", lambda: clock.value)
    registry = ShopEffectRegistry()
    add_effect(registry, ProductKey.PERSONALITY)
    add_effect(registry, ProductKey.TASK)
    values = _free_personality_values()
    values["shop.products.task.price_xtr"] = 0
    stack = setup(make_stack(effects=registry, values=values,
                             now_fn=lambda: clock.value))
    personality_effect_module.set_default_effect(FakeEffect(live=True))
    task_effect_module.set_default_effect(FakeEffect(live=True))
    try:
        for _ in range(8):
            await _deliver_task(stack, BUYER)
        await _deliver_personality(stack, OTHER)

        home = FakeMessage("/shop", bot=stack.bot)
        await panel_handler.open_shop_panel(home)
        home_text = home.answers[-1][0]
        # Nine active services, main panel shows eight by design.
        assert "⚡ <b>Активные услуги чата</b>" in home_text
        assert "…и ещё 1" in home_text
        assert "🧠 <b>Личность</b>" not in home_text

        card = FakeCallback("sp:p:personality", bot=stack.bot)
        await panel_handler.shop_panel_callback(card)
        card_text = card.message.edited[-1][0]
        assert "Сейчас: активно" in card_text
    finally:
        stack.store.close()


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
        assert "📜 <b>История услуг</b>" in text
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
