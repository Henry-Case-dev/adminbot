"""MODERATION-DURATION-HANDOFF-01 R3 — tier-wait timeout consent provenance.

The timer continuation used to take the freshly recomputed preview's hash and
immediately confirm a FREE vote.  A warning displayed as PAID could become free
when the tariff changed during the editable window; the user never saw the new
free terms, yet the timeout auto-confirmed them.

The timeout may continue only when the fresh preview is materially the same
warning the user actually saw (owner 2026-12-08 free auto-continuation).  A
changed tariff/price/term/target/action, a missing price, or a legacy warning
without recorded provenance requires the refreshed card and an explicit click.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services.direct_l1 import (
    L1Plan,
    REQUEST_KIND_ADMIN_ACTION,
    REQUEST_KIND_SOURCE_LLM,
    ServiceParams,
)
from services.shop_moderation_intake import IntakeOutcome
from services.shop_panel_store import SQLitePanelDraftStore
from tests.test_shop_moderation_intake import BUYER, CHAT, _close, _stack
from tests.test_shop_panel import FakeCallback, FakeMessage

NOW = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
PAID_TIERS = [
    {"duration_seconds": 3600, "price_xtr": 50, "label": "1 час"},
    {"duration_seconds": 6 * 3600, "price_xtr": 90, "label": "6 часов"},
]
FREE_TIERS = [
    {"duration_seconds": 3600, "price_xtr": 0, "label": "1 час"},
    {"duration_seconds": 6 * 3600, "price_xtr": 90, "label": "6 часов"},
]
MUTE_JSON = json.dumps({
    "capability": "mute", "duration_seconds": 7200,
    "target_ref": "reply", "needs_clarification": False})


def _plan(seconds=7200) -> L1Plan:
    return L1Plan(
        action="reply",
        request_kind=REQUEST_KIND_ADMIN_ACTION,
        request_kind_source=REQUEST_KIND_SOURCE_LLM,
        service_id="",
        service_params=ServiceParams(
            description="заткнуть его на два часа",
            duration_seconds=seconds, action="mute",
            target_username="u5005", target_label="Лёха",
            target_ref="reply", indefinite=False, relation="new"))


def _target_message() -> FakeMessage:
    target = FakeMessage("сообщение цели", user_id=5005, message_id=77)
    target.from_user = SimpleNamespace(
        id=5005, username="u5005", first_name="Лёха", last_name="",
        is_bot=False)
    return target


@pytest.fixture(autouse=True)
def _isolate():
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)


def _setup(tmp_path, *, tiers):
    clock = [NOW]
    stack = _stack(tmp_path, llm_payload=MUTE_JSON, tiers=tiers,
                   moderation_mode="tiers")
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    shop_votes_handler.setup_shop_votes(intake=stack.intake, lifecycle=None)
    stack.bot.sent = []
    stack.bot.edited = []

    async def _send_message(**kwargs):
        stack.bot.sent.append(dict(kwargs))
        return SimpleNamespace(message_id=1000 + len(stack.bot.sent))

    async def _edit_message_text(**kwargs):
        stack.bot.edited.append(dict(kwargs))
        return True

    stack.bot.send_message = _send_message
    stack.bot.edit_message_text = _edit_message_text
    return stack, store, clock


def _warning_session():
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None
    assert session.stage == panel_handler.PANEL_TIER_WAIT_STAGE, session.stage
    return session


@pytest.mark.asyncio
async def test_paid_warning_becoming_free_at_timeout_requires_consent(tmp_path):
    stack, store, clock = _setup(tmp_path, tiers=PAID_TIERS)
    try:
        message = FakeMessage("заткнуть его на два часа", bot=stack.bot,
                              message_id=910, reply_to_message=_target_message())
        assert await panel_handler.execute_service_request(
            _plan(7200), message) is True
        session = _warning_session()
        wait = dict(session.tier_wait or {})
        assert int(wait["chosen_duration_seconds"]) == 3600
        warning_text = stack.bot.sent[-1]["text"]
        assert "50 ⭐" in warning_text
        assert "Без подтверждения оплата не спишется" in warning_text
        intake_id = session.intake_session_id
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        # During the editable window the nearest tariff becomes free.
        stack.catalog._settings.values["shop.products.moderation.tiers"] = [
            *FREE_TIERS]
        clock[0] = NOW + timedelta(seconds=60)
        await panel_handler.sweep_shop_windows(now=clock[0])

        # No auto-confirm: the displayed warning was paid, the fresh terms are
        # different.  The refreshed card is shown and nothing is ordered.
        # (On the pre-fix candidate the timeout auto-confirms and this fails.)
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        # Provenance recorded from what the warning actually displayed.
        assert wait["warned"] is True
        assert wait["free"] is False
        assert int(wait["price_xtr"]) == 50
        assert int(wait["target_user_id"]) == 5005
        stored = stack.intake._store.session(intake_id)
        assert stored is not None and stored.state == "preview"
        preview = stored.preview or {}
        assert int(preview["duration_seconds"]) == 3600
        assert int(preview["price_xtr"]) == 0
        session = panel_handler._sessions.get(CHAT, BUYER)
        assert session.stage == "intake_preview"

        # The refreshed card's explicit click is the consent.
        fresh_fp = str(preview["fingerprint"])
        confirm = FakeCallback(f"sp:ic:{session.token}:{fresh_fp}",
                               bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        orders = stack.orders.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].quote.terms["params"]["duration_seconds"] == 3600
        assert stack.bot.invoices == []
    finally:
        store.close()
        _close(stack)


@pytest.mark.asyncio
async def test_unchanged_free_warning_still_auto_continues(tmp_path):
    """Owner 2026-12-08 free vote after the warning remains allowed."""
    stack, store, clock = _setup(tmp_path, tiers=FREE_TIERS)
    try:
        message = FakeMessage("заткнуть его на два часа", bot=stack.bot,
                              message_id=911, reply_to_message=_target_message())
        assert await panel_handler.execute_service_request(
            _plan(7200), message) is True
        session = _warning_session()
        token = session.token
        warning_text = stack.bot.sent[-1]["text"]
        assert "Если не выбрать другой срок, голосование начнётся" in warning_text

        clock[0] = NOW + timedelta(seconds=60)
        await panel_handler.sweep_shop_windows(now=clock[0])

        orders = stack.orders.store.list_by_user(BUYER)
        assert len(orders) == 1
        assert orders[0].quote.terms["params"]["duration_seconds"] == 3600
        assert stack.bot.invoices == []
        final = panel_handler._sessions.by_token_any(token)
        assert final is None or final.stage == "done"
    finally:
        store.close()
        _close(stack)


@pytest.mark.asyncio
async def test_free_warning_becoming_paid_never_auto_charges(tmp_path):
    stack, store, clock = _setup(tmp_path, tiers=FREE_TIERS)
    try:
        message = FakeMessage("заткнуть его на два часа", bot=stack.bot,
                              message_id=912, reply_to_message=_target_message())
        assert await panel_handler.execute_service_request(
            _plan(7200), message) is True
        _warning_session()
        stack.catalog._settings.values["shop.products.moderation.tiers"] = [
            *PAID_TIERS]
        clock[0] = NOW + timedelta(seconds=60)
        await panel_handler.sweep_shop_windows(now=clock[0])

        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
        session = panel_handler._sessions.get(CHAT, BUYER)
        assert session.stage == "intake_preview"
        stored = stack.intake._store.session(session.intake_session_id)
        assert int((stored.preview or {})["price_xtr"]) == 50
    finally:
        store.close()
        _close(stack)


@pytest.mark.asyncio
async def test_missing_or_unknown_price_is_not_free():
    """A missing/unknown price is never an auto-continue authority."""
    assert panel_handler._preview_free_state({"price_xtr": None})[0] is False
    assert panel_handler._preview_free_state({"price_xtr": "bad"})[0] is False
    assert panel_handler._preview_free_state({"price_xtr": 75})[0] is False
    assert panel_handler._preview_free_state(
        {"price_xtr": 0, "free": False})[0] is False
    assert panel_handler._preview_free_state(
        {"price_xtr": 0, "free": True})[0] is True
    assert panel_handler._preview_free_state(
        {"price_xtr": None, "owner_privilege": True})[0] is True
    assert await panel_handler._tier_wait_is_free_vote(
        IntakeOutcome("preview", preview={"price_xtr": None})) is False
    assert await panel_handler._tier_wait_is_free_vote(
        IntakeOutcome("preview", preview={"price_xtr": 0})) is True
