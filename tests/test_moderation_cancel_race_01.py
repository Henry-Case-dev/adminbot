"""MOD-CANCEL-RACE-01 — cancel must lose to an owned purchase claim.

Live finding (2.58.333): the moderation checkout shows «Отмена» while the
confirm handler is already creating the order/invoice.  The old handler
ignored ``intake.cancel()`` and ``SQLitePanelDraftStore.cancel()`` wrote
``stage='cancelled'`` unconditionally, so the user saw a false terminal card
while the purchase completed.

The canonical boundary is the intake purchase CAS (preview -> purchasing).
If it has already been won by confirm, cancel must report the in-progress
state and leave the card/window intact.  If cancel wins it first, confirm
must not purchase.  The panel draft's own claim is the same boundary for
non-intake products.

These tests use the real panel callback, the real durable draft store, the
real moderation intake and the real payment service; only the model and the
Telegram transport are simulated.
"""
from __future__ import annotations

import asyncio

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_panel_store import SQLitePanelDraftStore
from tests.test_moderation_interaction_live_01 import (
    _effects,
    _payload,
    _plan,
    _target_message,
    _values,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    _INTAKE_STORES,
    FakeCallback,
    FakeMessage,
    make_intake,
    make_stack,
)

CANCELLED_TEXT = "Оформление отменено"


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _stack():
    stack = make_stack(effects=_effects(), values=_values(),
                       usernames={5005: "light34"})
    stack.service.bot = stack.bot
    return stack


def _durable(stack, path, clock) -> SQLitePanelDraftStore:
    store = SQLitePanelDraftStore(str(path), now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    return store


async def _open_intake_preview(stack) -> object:
    """Open a real moderation preview through the real handler + intake."""
    reply = _target_message()
    first = FakeMessage("мут LightNight34 на 2 минуты", bot=stack.bot,
                        message_id=825, reply_to_message=reply)
    assert await panel_handler.execute_service_request(
        _plan("mute", first.text, 120), first) is True
    answer = FakeMessage("на час", bot=stack.bot, message_id=831)
    assert await panel_handler.execute_service_request(
        _plan("mute", "на час", 3600, relation="continue"), answer) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "intake_preview"
    return session


def _cancelled_edits(bot) -> list[dict]:
    return [item for item in bot.edited
            if CANCELLED_TEXT in str(item.get("text") or "")]


@pytest.mark.asyncio
async def test_cancel_after_purchase_claim_keeps_card_and_reports_busy(
        tmp_path):
    """Confirm already owns SESSION_PURCHASING: cancel must not win."""
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        make_intake(stack, payload=[_payload("mute", 120),
                                    _payload("mute", 3600)])
        session = await _open_intake_preview(stack)
        token = session.token
        intake_session = session.intake_session_id

        entered = asyncio.Event()
        release = asyncio.Event()
        original = stack.service.start_purchase

        async def gated_start(*args, **kwargs):
            entered.set()
            await release.wait()
            return await original(*args, **kwargs)

        stack.service.start_purchase = gated_start
        confirm_cb = FakeCallback(f"sp:ic:{token}", bot=stack.bot)
        confirm = asyncio.create_task(
            panel_handler.shop_panel_callback(confirm_cb))
        await asyncio.wait_for(entered.wait(), timeout=3)

        # Both boundaries are now claimed by confirm.
        row = store.by_token_any(token)
        assert row is not None and row.stage == "submitting"
        assert stack.intake_store.session(intake_session).state \
            == votes.SESSION_PURCHASING
        assert stack.store.list_by_user(BUYER) == []

        cancel_cb = FakeCallback(f"sp:ix:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(cancel_cb)

        # The false Cancelled card must not exist, and the live window must
        # not be detached while the purchase is still in progress.
        assert not _cancelled_edits(stack.bot)
        assert (CHAT, session.session_message_id) not in stack.bot.deleted
        row = store.by_token_any(token)
        assert row is not None and row.stage == "submitting"
        assert row.session_message_id == session.session_message_id
        answered = str(cancel_cb.answers[-1]["text"] or "").lower()
        assert "обрабатывается" in answered
        assert cancel_cb.answers[-1]["show_alert"] is True
        assert stack.store.list_by_user(BUYER) == []

        release.set()
        await asyncio.wait_for(confirm, timeout=5)

        row = store.by_token_any(token)
        assert row is not None and row.stage == "done"
        assert len(stack.store.list_by_user(BUYER)) == 1
        assert len(stack.bot.invoices) == 1
        assert not _cancelled_edits(stack.bot)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_cancel_first_then_confirm_cannot_purchase(tmp_path):
    """Cancel wins the purchase CAS: a later confirm is a safe no-op."""
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        make_intake(stack, payload=[_payload("mute", 120),
                                    _payload("mute", 3600)])
        session = await _open_intake_preview(stack)
        token = session.token
        intake_session = session.intake_session_id

        cancel_cb = FakeCallback(f"sp:ix:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(cancel_cb)

        row = store.by_token_any(token)
        assert row is not None and row.stage == "cancelled"
        assert stack.intake_store.session(intake_session).state \
            == votes.SESSION_CANCELLED
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        confirm_cb = FakeCallback(f"sp:ic:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm_cb)

        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        row = store.by_token_any(token)
        assert row is not None and row.stage == "cancelled"
        assert stack.intake_store.session(intake_session).state \
            == votes.SESSION_CANCELLED
    finally:
        store.close()


@pytest.mark.asyncio
async def test_durable_store_cancel_is_a_claim_aware_cas(tmp_path):
    """Submitting/stale revisions cannot be overwritten by a late cancel."""
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    try:
        # Confirm claimed first: cancel loses and keeps the claim.
        draft = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview", panel_message_id=500,
            panel_message_from_bot=True)
        stale = store.by_token_any(draft.token)
        assert stale is not None
        assert store.claim_confirm(draft.token) is True
        assert store.cancel(draft.token) is None
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "submitting"
        store.mark_done(draft.token, "order-claimed")
        stale.stage = "cancelled"
        assert store.save(stale) is None
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "done"

        # Cancel claimed first: confirm and a stale save cannot overwrite it.
        other = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview", panel_message_id=501,
            panel_message_from_bot=True)
        snapshot = store.by_token_any(other.token)
        assert snapshot is not None
        cancelled = store.cancel(other.token)
        assert cancelled is not None and cancelled.stage == "cancelled"
        assert store.claim_confirm(other.token) is False
        snapshot.stage = "preview"
        snapshot.revision = int(snapshot.revision or 0)
        assert store.save(snapshot) is None
        row = store.by_token_any(other.token)
        assert row is not None and row.stage == "cancelled"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_non_intake_cancel_during_submit_keeps_the_card(tmp_path):
    """The same claim boundary protects a direct (non-intake) product."""
    clock = [NOW]
    stack = make_stack(effects=_effects())
    stack.service.bot = stack.bot
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        draft = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview", panel_message_id=500,
            panel_message_from_bot=True)
        draft.description = "стань злым"
        draft.session_message_id = 501
        assert store.save(draft) is not None

        entered = asyncio.Event()
        release = asyncio.Event()
        original = stack.service.start_purchase

        async def gated_start(*args, **kwargs):
            entered.set()
            await release.wait()
            return await original(*args, **kwargs)

        stack.service.start_purchase = gated_start
        confirm_cb = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        confirm = asyncio.create_task(
            panel_handler.shop_panel_callback(confirm_cb))
        await asyncio.wait_for(entered.wait(), timeout=3)

        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "submitting"
        cancel_cb = FakeCallback(f"sp:x:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(cancel_cb)

        assert not _cancelled_edits(stack.bot)
        assert (CHAT, 501) not in stack.bot.deleted
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "submitting"
        assert "обрабатывается" in str(
            cancel_cb.answers[-1]["text"] or "").lower()

        release.set()
        await asyncio.wait_for(confirm, timeout=5)
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "done"
        assert not _cancelled_edits(stack.bot)
    finally:
        store.close()
