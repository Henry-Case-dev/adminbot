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
    _effects,
    make_service_plan,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeCallback,
    FakeMessage,
    make_intake,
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
    path = tmp_path / "drafts.db"
    first = SQLitePanelDraftStore(str(path), now_fn=lambda: NOW)
    panel_handler.setup_shop_panel(stack.service, store=first)
    try:
        message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=801)
        plan = make_service_plan("personality", description="злым",
                                 duration_seconds=None)
        assert await panel_handler.execute_service_request(plan, message) is True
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
    panel_handler.setup_shop_panel(stack.service, store=second)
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
    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                  now_fn=lambda: NOW)
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=811)
        plan = make_service_plan("personality", description="злым",
                                 duration_seconds=None)
        assert await panel_handler.execute_service_request(plan, message) is True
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
        # The resumed term question floats below the newer checkout surface.
        resumed_view = stack.bot.sent[-1]
        assert "Выбери срок" in resumed_view["text"]
        data = [button.callback_data
                for row in resumed_view["reply_markup"].inline_keyboard
                for button in row if button.callback_data]
        assert any(item.startswith(f"sp:nd:{token}:3600") for item in data)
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
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        message = FakeMessage("бот, стань злым", bot=stack.bot, message_id=812)
        plan = make_service_plan("personality", description="злым",
                                 duration_seconds=None)
        assert await panel_handler.execute_service_request(plan, message) is True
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
        chooser = stack.bot.edited[-1]
        assert "Выбери срок" in chooser["text"]
        chooser_data = [button.callback_data
                        for row in chooser["reply_markup"].inline_keyboard
                        for button in row if button.callback_data]
        # The full catalog tier set is offered, not just the first tier.
        assert any(item.startswith(f"sp:nd:{token}:3600")
                   for item in chooser_data)
        assert any(item.startswith(f"sp:nd:{token}:21600")
                   for item in chooser_data)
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
async def test_expired_intake_draft_with_tiers_resumes_intake_preview(tmp_path):
    """An expired intake draft must not be routed to the panel term chooser.

    The intake lane owns the moderation term; the panel draft has ``None`` and
    the catalog has configured tiers, which previously made the new
    ``_duration_choice_needed`` branch render an unavailable empty chooser.
    """
    values = settings_values()
    values["shop.products.moderation.tiers"] = [
        {"duration_seconds": 86400, "price_xtr": 75, "label": "1 день"},
    ]
    stack = make_stack(effects=_effects(), values=values)
    make_intake(stack)
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        target = FakeMessage("сообщение Лёхи", user_id=5005, message_id=301)
        target.from_user.first_name = "Лёха"
        target.from_user.username = "u5005"
        message = FakeMessage("бот, заткни Лёху на день", bot=stack.bot,
                              message_id=813, reply_to_message=target)
        plan = make_service_plan("moderation", description="заткнуть Лёху",
                                 duration_seconds=None)
        assert await panel_handler.execute_service_request(plan, message) is True
        session = store.peek(CHAT, BUYER)
        assert session is not None and session.stage == "intake_preview"
        assert session.intake_session_id
        # The panel draft never chose a panel term; the intake owns it.
        assert session.duration_seconds is None
        token = session.token
        assert stack.bot.invoices == []

        clock[0] = NOW + PANEL_SESSION_TTL + timedelta(seconds=30)
        expired = store.by_token(token, CHAT, BUYER)
        assert expired is not None and expired.stage == "expired"
        assert expired.duration_seconds is None

        refresh = FakeCallback(f"sp:rf:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(refresh)
        restored = store.by_token(token, CHAT, BUYER)
        assert restored is not None and restored.stage == "intake_preview"
        view = stack.bot.edited[-1]
        assert "Услуга временно недоступна" not in view["text"]
        assert "Выбери срок" not in view["text"]
        data = [button.callback_data
                for row in view["reply_markup"].inline_keyboard
                for button in row if button.callback_data]
        assert not any(str(item).startswith("sp:nd:") for item in data)
        assert "Замутить @u5005 на 1 день?" in view["text"]
        assert stack.bot.invoices == []
        assert stack.store.list_by_user(BUYER) == []

        # Recovery keeps the genuine intake confirmation; only that valid
        # intake flow may invoice, and it does so exactly once.
        fingerprint = str((stack.intake_store.session(
            session.intake_session_id).preview or {}).get("fingerprint") or "")
        confirm = FakeCallback(f"sp:ic:{token}:{fingerprint}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert len(stack.bot.invoices) == 1
        assert stack.bot.invoices[0]["prices"][0].amount == 75
        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].product_key is ProductKey.MODERATION
    finally:
        store.close()
        stack.intake_store.close()


@pytest.mark.asyncio
async def test_expired_intake_draft_without_live_session_asks_to_redescribe(
        tmp_path):
    """No live intake session: recovery asks for the action again, not a term."""
    values = settings_values()
    values["shop.products.moderation.tiers"] = [
        {"duration_seconds": 86400, "price_xtr": 75, "label": "1 день"},
    ]
    stack = make_stack(effects=_effects(), values=values)
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "drafts.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        session = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.MODERATION,
            duration_seconds=None, stage="preview")
        session.description = "заткнуть Лёху"
        session.intake_session_id = "expired-intake-session"
        store.save(session)
        clock[0] = NOW + PANEL_SESSION_TTL + timedelta(seconds=30)
        expired = store.by_token(session.token, CHAT, BUYER)
        assert expired is not None and expired.stage == "expired"

        # The intake lane is unavailable, so its session_view cannot restore.
        shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
        refresh = FakeCallback(f"sp:rf:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(refresh)
        restored = store.by_token(session.token, CHAT, BUYER)
        assert restored is not None and restored.stage == "awaiting_description"
        view = stack.bot.sent[-1]
        assert "Услуга временно недоступна" not in view["text"]
        assert "Выбери срок" not in view["text"]
        assert "одним сообщением" in refresh.answers[-1]["text"]
        assert stack.bot.invoices == []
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
