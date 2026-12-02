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
