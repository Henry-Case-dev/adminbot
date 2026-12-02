"""Release 2.58.298 assembly seams (five approved shop candidates).

Only contracts that exist *because* the candidates were combined:

* SHOP-NATURAL-PURCHASE-01 (semantic checkout) keeps working on the durable
  draft store introduced by SHOP-INTERFACE-LIFECYCLE-01: the draft, its
  description and its "awaiting_duration" stage survive a process restart, and
  the confirm stays idempotent (one order, then an honest "already ordered").
* The new "awaiting_duration" stage ages out exactly like every other
  non-terminal checkout stage on both stores (durable SQLite and in-memory).
"""
from __future__ import annotations

from datetime import timedelta

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_panel_store import (
    PANEL_SESSION_TTL,
    SQLitePanelDraftStore,
)
from tests.test_shop_natural_purchase import (
    RoutedLLM,
    _effects,
    detection_json,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeCallback,
    FakeMessage,
    make_stack,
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


@pytest.mark.asyncio
async def test_natural_duration_draft_survives_restart_then_confirms_once(
        tmp_path):
    stack = make_stack(effects=_effects(), values=settings_values())
    llm = RoutedLLM(detection_json("personality", description="злым",
                                   duration=None))
    path = tmp_path / "drafts.db"
    first = SQLitePanelDraftStore(str(path), now_fn=lambda: NOW)
    panel_handler.setup_shop_panel(stack.service, store=first, llm=llm)
    try:
        message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=801)
        assert await panel_handler.try_natural_purchase(
            stack.bot, message, message.text) is True
        session = first.peek(CHAT, BUYER)
        assert session is not None and session.stage == "awaiting_duration"
        # The recognised description is in the durable row, not only in memory.
        assert first.by_token(session.token, CHAT, BUYER).description == "злым"
        assert stack.store.list_by_user(BUYER) == []
        token = session.token
    finally:
        first.close()

    # Simulated process restart: a new store instance on the same file.
    second = SQLitePanelDraftStore(str(path), now_fn=lambda: NOW)
    panel_handler.setup_shop_panel(stack.service, store=second, llm=llm)
    try:
        resumed = second.peek(CHAT, BUYER)
        assert resumed is not None and resumed.token == token
        assert resumed.stage == "awaiting_duration"
        assert resumed.description == "злым"

        choose = FakeCallback(f"sp:nd:{token}:3600", bot=stack.bot)
        await panel_handler.shop_panel_callback(choose)
        preview = second.by_token(token, CHAT, BUYER)
        assert preview is not None and preview.stage == "preview"
        assert preview.duration_seconds == 3600
        assert "Характер: злым" in stack.bot.edited[-1]["text"]
        assert stack.store.list_by_user(BUYER) == []

        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{token}", bot=stack.bot))
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].product_key is ProductKey.PERSONALITY

        again = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(again)
        assert len(stack.store.list_by_user(BUYER)) == 1
        assert "уже оформлен" in again.answers[-1]["text"].lower()
    finally:
        second.close()


@pytest.mark.asyncio
async def test_superseded_awaiting_duration_resume_reoffers_terms_then_confirms(
        tmp_path):
    """«Продолжить» on a superseded term question must not default the term."""
    stack = make_stack(effects=_effects(), values=settings_values())
    llm = RoutedLLM(detection_json("personality", description="злым",
                                   duration=None))
    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                  now_fn=lambda: NOW)
    panel_handler.setup_shop_panel(stack.service, store=store, llm=llm)
    try:
        message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=811)
        assert await panel_handler.try_natural_purchase(
            stack.bot, message, message.text) is True
        old = store.peek(CHAT, BUYER)
        assert old is not None and old.stage == "awaiting_duration"
        token = old.token
        # Another product supersedes the visible term question.
        start = FakeCallback("sp:start:task:0", bot=stack.bot)
        await panel_handler.shop_panel_callback(start)
        superseded = store.by_token(token, CHAT, BUYER)
        assert superseded is not None and superseded.superseded

        resume = FakeCallback(f"sp:r:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(resume)
        resumed = store.by_token(token, CHAT, BUYER)
        assert resumed is not None and resumed.stage == "awaiting_duration"
        resumed_view = stack.bot.edited[-1]
        assert "Выбери срок" in resumed_view["text"]
        data = [button.callback_data
                for row in resumed_view["reply_markup"].inline_keyboard
                for button in row if button.callback_data]
        assert f"sp:nd:{token}:3600" in data
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        # Confirm without a real term must not invoice any default tariff.
        premature = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(premature)
        assert stack.bot.invoices == []
        assert "выберите срок" in premature.answers[-1]["text"].lower()

        choose = FakeCallback(f"sp:nd:{token}:3600", bot=stack.bot)
        await panel_handler.shop_panel_callback(choose)
        preview = store.by_token(token, CHAT, BUYER)
        assert preview is not None and preview.stage == "preview"
        assert preview.duration_seconds == 3600
        assert "Срок: 1 час" in stack.bot.edited[-1]["text"]
        assert stack.bot.invoices == []

        confirm = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert len(stack.bot.invoices) == 1
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].quote.duration_seconds == 3600
    finally:
        store.close()


@pytest.mark.asyncio
async def test_expired_awaiting_duration_refresh_asks_terms_not_silent_default(
        tmp_path):
    """«Обновить» after expiry must ask the real term, never use a default."""
    stack = make_stack(effects=_effects(), values=settings_values())
    llm = RoutedLLM(detection_json("personality", description="злым",
                                   duration=None))
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store, llm=llm)
    try:
        message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=812)
        assert await panel_handler.try_natural_purchase(
            stack.bot, message, message.text) is True
        session = store.peek(CHAT, BUYER)
        assert session is not None and session.stage == "awaiting_duration"
        token = session.token
        clock[0] = NOW + PANEL_SESSION_TTL + timedelta(seconds=30)
        expired = store.by_token(token, CHAT, BUYER)
        assert expired is not None and expired.stage == "expired"
        # The term was never chosen, so it must not be inferred later.
        assert expired.duration_seconds is None

        refresh = FakeCallback(f"sp:rf:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(refresh)
        resumed = store.by_token(token, CHAT, BUYER)
        assert resumed is not None and resumed.stage == "awaiting_duration"
        assert "Выбери срок" in stack.bot.edited[-1]["text"]
        assert stack.bot.invoices == []

        premature = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(premature)
        assert stack.bot.invoices == []
        assert "выберите срок" in premature.answers[-1]["text"].lower()

        choose = FakeCallback(f"sp:nd:{token}:21600", bot=stack.bot)
        await panel_handler.shop_panel_callback(choose)
        preview = store.by_token(token, CHAT, BUYER)
        assert preview is not None and preview.stage == "preview"
        assert preview.duration_seconds == 21600
        assert "Срок: 6 часов" in stack.bot.edited[-1]["text"]
        assert stack.bot.invoices == []

        confirm = FakeCallback(f"sp:c:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert len(stack.bot.invoices) == 1
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].quote.duration_seconds == 21600
    finally:
        store.close()


@pytest.mark.asyncio
async def test_intake_submitting_draft_releases_its_stale_claim(tmp_path):
    """A crash after intake confirm must not leave the draft submitting."""
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    stack = make_stack(effects=_effects(), values=settings_values())
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        session = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.MODERATION,
            duration_seconds=86400, stage="preview")
        assert store.claim_confirm(session.token)
        assert store.by_token(session.token, CHAT, BUYER).stage == "submitting"

        fresh = FakeCallback(f"sp:ic:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(fresh)
        assert "Уже оформляю" in fresh.answers[-1]["text"]
        assert store.by_token(session.token, CHAT, BUYER).stage == "submitting"

        clock[0] = NOW + timedelta(seconds=121)
        stale = FakeCallback(f"sp:ic:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(stale)
        # The stale claim was released; the missing intake lane is reported
        # honestly instead of an eternal "already ordering".
        assert "Уже оформляю" not in stale.answers[-1]["text"]
        assert store.by_token(session.token, CHAT, BUYER).stage == "preview"
    finally:
        store.close()


def test_awaiting_duration_ages_out_on_both_stores(tmp_path):
    clock = [NOW]
    durable = SQLitePanelDraftStore(str(tmp_path / "age.db"),
                                    now_fn=lambda: clock[0])
    try:
        created = durable.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=None, stage="awaiting_duration")
        assert durable.by_token(created.token, CHAT, BUYER).stage \
            == "awaiting_duration"
        clock[0] = NOW + PANEL_SESSION_TTL + timedelta(seconds=30)
        assert durable.by_token(created.token, CHAT, BUYER).stage == "expired"
    finally:
        durable.close()

    clock = [NOW]
    memory = panel.SessionStore(now_fn=lambda: clock[0])
    created = memory.create(
        chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
        duration_seconds=None, stage="awaiting_duration")
    assert memory.get(CHAT, BUYER).stage == "awaiting_duration"
    clock[0] = NOW + PANEL_SESSION_TTL + timedelta(seconds=30)
    assert memory.get(CHAT, BUYER).stage == "expired"
    assert memory.by_token(created.token, CHAT, BUYER).stage == "expired"
