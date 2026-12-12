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
import hashlib
from datetime import timedelta

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_checkout_claim as checkout_claim
from services import shop_panel as panel
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_orders import OrderStatus
from services.shop_panel_store import SQLitePanelDraftStore
from services.shop_votes import ShopVoteStore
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
    FakeLLM,
    FakeMessage,
    make_intake,
    make_stack,
)

CANCELLED_TEXT = "Оформление отменено"


def _stable_order_id(key: str) -> str:
    return hashlib.sha256(
        f"shop-checkout-order:{key}".encode("utf-8")).hexdigest()[:32]


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    checkout_claim.reset()
    yield
    while _INTAKE_STORES:
        _INTAKE_STORES.pop().close()
    checkout_claim.reset()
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


def _clock_intake(stack, clock, payload):
    """Real intake whose durable timestamps share the controlled clock."""
    store = ShopVoteStore(":memory:", now_fn=lambda: int(clock[0].timestamp()))
    _INTAKE_STORES.append(store)
    intake = ShopModerationIntake(
        store=store, service=stack.service, llm=FakeLLM(payload),
        now_fn=lambda: int(clock[0].timestamp()))
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    stack.intake_store = store
    stack.intake = intake
    return intake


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


def _intake_fingerprint(stack, session) -> str:
    """The material fingerprint actually rendered on the intake card."""
    stored = stack.intake_store.session(session.intake_session_id)
    return str((stored.preview or {}).get("fingerprint") or "")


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
        confirm_cb = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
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

        confirm_cb = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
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

# ── MOD-CANCEL-RACE-01 / stale-claim recovery ───────────────────────────


@pytest.mark.asyncio
async def test_live_intake_worker_is_not_stolen_by_age(tmp_path):
    """Age alone must not release a claim whose executor is alive."""
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        _clock_intake(stack, clock, [_payload("mute", 120),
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
        confirm = asyncio.create_task(panel_handler.shop_panel_callback(
            FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)))
        await asyncio.wait_for(entered.wait(), timeout=3)
        clock[0] = NOW + timedelta(seconds=121)

        repeat = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
        await panel_handler.shop_panel_callback(repeat)
        assert "Уже оформляю" in str(repeat.answers[-1]["text"] or "")
        row = store.by_token_any(token)
        assert row is not None and row.stage == "submitting"
        assert stack.intake_store.session(intake_session).state \
            == votes.SESSION_PURCHASING

        cancel = FakeCallback(f"sp:ix:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(cancel)
        assert "обрабатывается" in str(cancel.answers[-1]["text"] or "").lower()
        assert not _cancelled_edits(stack.bot)
        row = store.by_token_any(token)
        assert row is not None and row.stage == "submitting"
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
async def test_live_direct_worker_is_not_stolen_by_age(tmp_path):
    """The same liveness rule protects a direct checkout claim."""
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
        confirm = asyncio.create_task(panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)))
        await asyncio.wait_for(entered.wait(), timeout=3)
        clock[0] = NOW + timedelta(seconds=121)

        repeat = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(repeat)
        assert "Уже оформляю" in str(repeat.answers[-1]["text"] or "")
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "submitting"

        cancel = FakeCallback(f"sp:x:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(cancel)
        assert "обрабатывается" in str(cancel.answers[-1]["text"] or "").lower()
        assert not _cancelled_edits(stack.bot)
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "submitting"

        release.set()
        await asyncio.wait_for(confirm, timeout=5)
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "done"
        assert not _cancelled_edits(stack.bot)
    finally:
        store.close()


@pytest.mark.asyncio
async def test_stale_intake_executor_cannot_create_after_cancel(tmp_path):
    """A fenced stale executor must not create an order after cancel wins.

    The first confirm is gated; a repeat confirm is treated as a different
    process (registry reset + advanced clock), releases the stale claims and
    is refused by the service.  Cancel then wins.  When the original resumes
    its generation is no longer current, so no order/invoice appears.
    """
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        _clock_intake(stack, clock, [_payload("mute", 120),
                                     _payload("mute", 3600)])
        session = await _open_intake_preview(stack)
        token = session.token
        intake_session = session.intake_session_id

        first_entered = asyncio.Event()
        release_first = asyncio.Event()
        original = stack.service.start_purchase
        calls = 0

        async def gated_start(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                first_entered.set()
                await release_first.wait()
                return await original(*args, **kwargs)
            raise RuntimeError("second checkout refused")

        stack.service.start_purchase = gated_start
        original_task = asyncio.create_task(
            panel_handler.shop_panel_callback(
                FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)))
        await asyncio.wait_for(first_entered.wait(), timeout=3)

        # Simulate a restart / different process: no in-process executor and
        # an old claim.  The repeat confirm releases the stale generation.
        checkout_claim.reset()
        clock[0] = NOW + timedelta(seconds=121)
        repeat = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
        await panel_handler.shop_panel_callback(repeat)
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        cancel = FakeCallback(f"sp:ix:{token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(cancel)
        row = store.by_token_any(token)
        assert row is not None and row.stage == "cancelled"
        assert stack.intake_store.session(intake_session).state \
            == votes.SESSION_CANCELLED

        release_first.set()
        await asyncio.wait_for(original_task, timeout=5)

        row = store.by_token_any(token)
        assert row is not None and row.stage == "cancelled"
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        assert stack.intake_store.session(intake_session).state \
            == votes.SESSION_CANCELLED
    finally:
        store.close()


@pytest.mark.asyncio
async def test_stale_direct_executor_cannot_create_after_cancel(tmp_path):
    """The same fence protects a direct checkout after cancel wins."""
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

        first_entered = asyncio.Event()
        release_first = asyncio.Event()
        original = stack.service.start_purchase
        calls = 0

        async def gated_start(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                first_entered.set()
                await release_first.wait()
                return await original(*args, **kwargs)
            raise RuntimeError("second checkout refused")

        stack.service.start_purchase = gated_start
        original_task = asyncio.create_task(
            panel_handler.shop_panel_callback(
                FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)))
        await asyncio.wait_for(first_entered.wait(), timeout=3)

        checkout_claim.reset()
        clock[0] = NOW + timedelta(seconds=121)
        repeat = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(repeat)

        cancel = FakeCallback(f"sp:x:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(cancel)
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "cancelled"

        release_first.set()
        await asyncio.wait_for(original_task, timeout=5)
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "cancelled"
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_orphan_intake_claim_recovers_after_restart(tmp_path):
    """A real orphan (no live executor) still recovers and buys once."""
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        _clock_intake(stack, clock, [_payload("mute", 120),
                                     _payload("mute", 3600)])
        session = await _open_intake_preview(stack)
        token = session.token
        intake_session = session.intake_session_id
        assert store.claim_confirm(token)
        intake_row = stack.intake_store.session(intake_session)
        assert await stack.intake_store.run_async(
            "update_session", intake_session,
            state=votes.SESSION_PURCHASING,
            revision=int(intake_row.revision) + 1,
            expected_state=votes.SESSION_PREVIEW,
            expected_revision=int(intake_row.revision))
        assert store.by_token_any(token).stage == "submitting"
        clock[0] = NOW + timedelta(seconds=121)

        confirm = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)

        row = store.by_token_any(token)
        assert row is not None and row.stage == "done"
        assert stack.intake_store.session(intake_session).state \
            == votes.SESSION_PURCHASED
        assert len(stack.store.list_by_user(BUYER)) == 1
        assert len(stack.bot.invoices) == 1
    finally:
        store.close()


# ── interrupted after order insert, before the durable link ─────────────


@pytest.mark.asyncio
async def test_interrupted_intake_reuses_quoted_order_on_repeat(tmp_path):
    """Crash after order insert (QUOTED) must recover the same order."""
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        _clock_intake(stack, clock, [_payload("mute", 120),
                                     _payload("mute", 3600)])
        session = await _open_intake_preview(stack)
        token = session.token
        intake_session = session.intake_session_id
        expected_id = _stable_order_id(f"intake:{intake_session}")

        original_begin = stack.service.orders.begin_checkout
        calls = 0

        def interrupted_begin(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise asyncio.CancelledError()
            return original_begin(*args, **kwargs)

        stack.service.orders.begin_checkout = interrupted_begin
        first = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
        with pytest.raises(asyncio.CancelledError):
            await panel_handler.shop_panel_callback(first)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.QUOTED
        assert stack.bot.invoices == []
        # The interrupted handler left the confirm claim unlinked, exactly the
        # crash state the repeat confirm must recover.
        assert store.by_token_any(token).stage == "submitting"
        assert stack.intake_store.session(intake_session).state \
            == votes.SESSION_PURCHASING
        clock[0] = NOW + timedelta(seconds=121)

        second = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
        await panel_handler.shop_panel_callback(second)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].order_id == expected_id
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert len(stack.bot.invoices) == 1
        row = store.by_token_any(token)
        assert row is not None and row.stage == "done"
        assert row.order_id == expected_id
    finally:
        store.close()


@pytest.mark.asyncio
async def test_interrupted_direct_reuses_quoted_order_on_repeat(tmp_path):
    """The same recovery contract protects a direct checkout."""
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
        expected_id = _stable_order_id(f"panel:{draft.token}")

        original_begin = stack.service.orders.begin_checkout
        calls = 0

        def interrupted_begin(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise asyncio.CancelledError()
            return original_begin(*args, **kwargs)

        stack.service.orders.begin_checkout = interrupted_begin
        first = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        with pytest.raises(asyncio.CancelledError):
            await panel_handler.shop_panel_callback(first)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.QUOTED
        assert stack.bot.invoices == []
        assert store.by_token_any(draft.token).stage == "submitting"
        clock[0] = NOW + timedelta(seconds=121)

        second = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(second)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].order_id == expected_id
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert len(stack.bot.invoices) == 1
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "done"
        assert row.order_id == expected_id
    finally:
        store.close()


@pytest.mark.asyncio
async def test_interrupted_intake_after_invoice_returns_same_order(tmp_path):
    """An already-invoiced interrupted order must be returned, not re-invoiced."""
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        _clock_intake(stack, clock, [_payload("mute", 120),
                                     _payload("mute", 3600)])
        session = await _open_intake_preview(stack)
        token = session.token
        intake_session = session.intake_session_id
        expected_id = _stable_order_id(f"intake:{intake_session}")

        original = stack.service.start_purchase
        calls = 0

        async def interrupted(*args, **kwargs):
            nonlocal calls
            calls += 1
            result = await original(*args, **kwargs)
            if calls == 1:
                raise asyncio.CancelledError()
            return result

        stack.service.start_purchase = interrupted
        first = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
        with pytest.raises(asyncio.CancelledError):
            await panel_handler.shop_panel_callback(first)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert len(stack.bot.invoices) == 1
        assert store.by_token_any(token).stage == "submitting"
        clock[0] = NOW + timedelta(seconds=121)

        second = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
        await panel_handler.shop_panel_callback(second)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].order_id == expected_id
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert len(stack.bot.invoices) == 1
        row = store.by_token_any(token)
        assert row is not None and row.stage == "done"
        assert row.order_id == expected_id
    finally:
        store.close()


@pytest.mark.asyncio
async def test_interrupted_direct_after_invoice_returns_same_order(tmp_path):
    """The same no-second-invoice recovery protects a direct checkout."""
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
        expected_id = _stable_order_id(f"panel:{draft.token}")

        original = stack.service.start_purchase
        calls = 0

        async def interrupted(*args, **kwargs):
            nonlocal calls
            calls += 1
            result = await original(*args, **kwargs)
            if calls == 1:
                raise asyncio.CancelledError()
            return result

        stack.service.start_purchase = interrupted
        first = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        with pytest.raises(asyncio.CancelledError):
            await panel_handler.shop_panel_callback(first)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert len(stack.bot.invoices) == 1
        assert store.by_token_any(draft.token).stage == "submitting"
        clock[0] = NOW + timedelta(seconds=121)

        second = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(second)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].order_id == expected_id
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert len(stack.bot.invoices) == 1
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "done"
        assert row.order_id == expected_id
    finally:
        store.close()

# ── direct stale material / AWAITING without invoice ───────────────────


@pytest.mark.asyncio
async def test_direct_edit_while_submitting_is_refused(tmp_path):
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
        assert store.claim_confirm(draft.token)

        edit = FakeCallback(f"sp:e:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(edit)

        assert "Уже оформляю" in str(edit.answers[-1]["text"] or "")
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "submitting"
        assert row.description == "стань злым"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_changed_description_after_quote_interrupt_does_not_reuse(
        tmp_path):
    """An edited description must not silently reuse the frozen QUOTED quote."""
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

        original_begin = stack.service.orders.begin_checkout
        calls = 0

        def interrupted_begin(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise asyncio.CancelledError()
            return original_begin(*args, **kwargs)

        stack.service.orders.begin_checkout = interrupted_begin
        first = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        with pytest.raises(asyncio.CancelledError):
            await panel_handler.shop_panel_callback(first)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.QUOTED
        assert store.by_token_any(draft.token).stage == "submitting"

        clock[0] = NOW + timedelta(seconds=121)
        assert store.release_stale_claim(draft.token)
        session = store.by_token_any(draft.token)
        assert session is not None and session.stage == "preview"
        session.description = "стань добрым"
        assert store.save(session) is not None

        second = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(second)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.CANCELLED
        assert stack.bot.invoices == []
        assert "изменились" in str(second.answers[-1]["text"] or "").lower()
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage == "preview"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_direct_awaiting_without_invoice_is_explicitly_non_payable(
        tmp_path):
    """AWAITING without the invoice-accepted marker must not look payable."""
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

        original_invoice = stack.service.create_invoice
        calls = 0

        async def interrupted_invoice(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise asyncio.CancelledError()
            return await original_invoice(*args, **kwargs)

        stack.service.create_invoice = interrupted_invoice
        first = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        with pytest.raises(asyncio.CancelledError):
            await panel_handler.shop_panel_callback(first)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert stack.bot.invoices == []
        assert store.by_token_any(draft.token).stage == "submitting"
        clock[0] = NOW + timedelta(seconds=121)

        second = FakeCallback(f"sp:c:{draft.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(second)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert stack.bot.invoices == []
        assert "Не удалось подтвердить отправку счёта" in str(
            second.answers[-1]["text"] or "")
        row = store.by_token_any(draft.token)
        assert row is not None and row.stage != "done"
    finally:
        store.close()


@pytest.mark.asyncio
async def test_intake_awaiting_without_invoice_is_explicitly_non_payable(
        tmp_path):
    clock = [NOW]
    stack = _stack()
    store = _durable(stack, tmp_path / "panel.db", clock)
    try:
        _clock_intake(stack, clock, [_payload("mute", 120),
                                     _payload("mute", 3600)])
        session = await _open_intake_preview(stack)
        token = session.token
        intake_session = session.intake_session_id

        original_invoice = stack.service.create_invoice
        calls = 0

        async def interrupted_invoice(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 1:
                raise asyncio.CancelledError()
            return await original_invoice(*args, **kwargs)

        stack.service.create_invoice = interrupted_invoice
        first = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
        with pytest.raises(asyncio.CancelledError):
            await panel_handler.shop_panel_callback(first)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert stack.bot.invoices == []
        assert store.by_token_any(token).stage == "submitting"
        clock[0] = NOW + timedelta(seconds=121)

        second = FakeCallback(f"sp:ic:{token}:{_intake_fingerprint(stack, session)}",
                bot=stack.bot)
        await panel_handler.shop_panel_callback(second)

        orders = stack.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].status is OrderStatus.AWAITING_PAYMENT
        assert stack.bot.invoices == []
        assert "Не удалось подтвердить отправку счёта" in str(
            second.answers[-1]["text"] or "")
        row = store.by_token_any(token)
        assert row is not None and row.stage == "cancelled"
        assert stack.intake_store.session(intake_session).state \
            == votes.SESSION_CANCELLED
    finally:
        store.close()
