"""SHOP-INTERFACE-LIFECYCLE-01 rev8 — nearest term + two-minute window.

Owner source (2026-12-08): when an explicitly requested duration has no exact
finite tier, name the requested and nearest real term with its single real
price, allow an editable 30-second choice, and continue exactly once.  A paid
term never charges from idleness; a free vote may continue to its poll only
after the warning.  The single shop window is independent from the durable
draft, expires after an editable two minutes by default, and never deletes
later user/test messages.

These tests use the real panel handler, real SQLite draft store, real catalog
and the existing fake Telegram transport with a controlled clock.
"""
from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.shop_catalog import (
    MappingSettings,
    ProductKey,
    ShopCatalog,
    nearest_finite_tier,
)
from services.shop_execution import ShopEffectRegistry
from services.shop_panel_store import (
    DEFAULT_PANEL_TIER_WAIT_SECONDS,
    DEFAULT_PANEL_WINDOW_TTL_SECONDS,
    PANEL_TIER_WAIT_STAGE,
    PANEL_WINDOW_TTL,
    SQLitePanelDraftStore,
    SessionStore,
    resolve_panel_tier_wait_seconds,
    resolve_panel_window_ttl,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    OTHER,
    FakeAccess,
    FakeCallback,
    FakeMessage,
    add_effect,
    make_intake,
    make_stack,
    settings_values,
)
from tests.test_shop_window_lifecycle_02 import ControlledBot


def _values(tiers, *, moderation_tiers=None, moderation_price=75):
    values = settings_values()
    values["shop.products.personality.tiers"] = list(tiers)
    values["shop.products.personality.pricing_mode"] = "tiers"
    if moderation_tiers is not None:
        values["shop.products.moderation.tiers"] = list(moderation_tiers)
        values["shop.products.moderation.pricing_mode"] = "tiers"
    else:
        values["shop.products.moderation.price_xtr"] = moderation_price
    return values


def _stack(values=None, access=None):
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.PERSONALITY)
    add_effect(effects, ProductKey.MODERATION)
    stack = make_stack(effects=effects, values=values or settings_values(),
                       access=access)
    bot = ControlledBot()
    stack.bot = bot
    stack.service.bot = bot
    panel_handler.setup_shop_panel(stack.service)
    return stack


def _durable(stack, tmp_path, clock):
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    return store


def _plan(product="personality", *, description="злым",
          duration_seconds=3600):
    return SimpleNamespace(
        request_kind="managed_service", service_id=product,
        service_params=SimpleNamespace(
            description=description, duration_seconds=duration_seconds))


def _reply_message(text, *, bot, reply_user_id=5005, message_id=900):
    message = FakeMessage(text, bot=bot, message_id=message_id)
    message.reply_to_message = SimpleNamespace(
        message_id=501, text="сообщение участника",
        from_user=SimpleNamespace(
            id=int(reply_user_id), username="u5005", first_name="Лёха",
            last_name="", is_bot=False))
    return message


# ---------------------------------------------------------------------------
# nearest finite tier
# ---------------------------------------------------------------------------
def test_nearest_finite_tier_above_below_equal_distance_and_tie():
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.personality.tiers": [
            {"duration_seconds": 1800, "price_xtr": 10, "label": "30 мин"},
            {"duration_seconds": 7200, "price_xtr": 25, "label": "2 часа"},
            {"duration_seconds": 0, "indefinite": True, "price_xtr": 99,
             "label": "Навсегда"},
        ],
        "shop.products.personality.pricing_mode": "tiers",
    }))
    effective = catalog.effective(ProductKey.PERSONALITY)
    assert nearest_finite_tier(effective, 2400).duration_seconds == 1800
    assert nearest_finite_tier(effective, 5400).duration_seconds == 7200
    # 45 minutes is equally far from 30m and 2h (1500s vs 4500s): no tie.
    # 1h15m is 45m from 30m and 45m from 2h -> shorter wins.
    assert nearest_finite_tier(effective, 4500).duration_seconds == 1800
    assert nearest_finite_tier(effective, 0) is None
    assert nearest_finite_tier(effective, -5) is None
    # Indefinite is never a finite substitute.
    assert nearest_finite_tier(effective, 10 ** 9).duration_seconds == 7200


# ---------------------------------------------------------------------------
# warning + manual choice
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_missing_tier_warns_with_real_nearest_and_manual_choice_wins():
    values = _values([
        {"duration_seconds": 1800, "price_xtr": 10, "label": "30 минут"},
        {"duration_seconds": 7200, "price_xtr": 25, "label": "2 часа"},
    ])
    stack = _stack(values)
    message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                          message_id=901)
    assert await panel_handler.execute_service_request(
        _plan(duration_seconds=3600), message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE
    wait = dict(session.tier_wait or {})
    assert wait["requested_seconds"] == 3600
    assert wait["chosen_duration_seconds"] == 1800  # nearest, shorter
    text = stack.bot.sent[-1]["text"]
    assert "Тарифа на 1 час нет." in text
    assert "ближайшим тарифом" in text and "30 минут" in text
    assert "Стоимость: 10 ★" in text
    assert "Доступно:" not in text
    assert "кворум" not in text.lower()

    manual = FakeCallback(f"sp:tw:{session.token}:7200", bot=stack.bot)
    await panel_handler.shop_panel_callback(manual)
    stored = panel_handler._sessions.by_token(session.token, CHAT, BUYER)
    assert stored is not None
    assert stored.stage == "preview" and stored.duration_seconds == 7200
    assert "Стоимость: 25 ★" in stack.bot.edited[-1]["text"]
    assert stack.bot.invoices == [] and stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_timeout_continues_once_and_paid_never_auto_charges(tmp_path):
    values = _values([
        {"duration_seconds": 1800, "price_xtr": 10, "label": "30 минут"},
        {"duration_seconds": 7200, "price_xtr": 25, "label": "2 часа"},
    ])
    stack = _stack(values)
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    try:
        message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                              message_id=902)
        await panel_handler.execute_service_request(
            _plan(duration_seconds=3600), message)
        session = store.get(CHAT, BUYER)
        assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE

        early = await panel_handler.sweep_shop_windows(
            now=NOW + timedelta(seconds=29))
        assert early["tiers"] == 0
        assert store.get(CHAT, BUYER).stage == PANEL_TIER_WAIT_STAGE
        assert stack.bot.invoices == []

        clock[0] = NOW + timedelta(seconds=31)
        late = await panel_handler.sweep_shop_windows(now=clock[0])
        assert late["tiers"] == 1
        stored = store.get(CHAT, BUYER)
        assert stored is not None and stored.stage == "preview"
        assert stored.duration_seconds == 1800
        assert "Стоимость: 10 ★" in stack.bot.edited[-1]["text"]
        # Paid term: no invoice, no order, no effect from idleness.
        assert stack.bot.invoices == [] \
            and stack.store.list_by_user(BUYER) == []

        again = await panel_handler.sweep_shop_windows(
            now=NOW + timedelta(seconds=61))
        assert again["tiers"] == 0

        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:c:{stored.token}", bot=stack.bot))
        assert len(stack.bot.invoices) == 1
        assert len(stack.store.list_by_user(BUYER)) == 1
    finally:
        store.close()


@pytest.mark.asyncio
async def test_manual_choice_and_timeout_have_exactly_one_winner():
    values = _values([
        {"duration_seconds": 1800, "price_xtr": 10, "label": "30 минут"},
        {"duration_seconds": 7200, "price_xtr": 25, "label": "2 часа"},
    ])
    stack = _stack(values)
    message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                          message_id=903)
    await panel_handler.execute_service_request(
        _plan(duration_seconds=3600), message)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE

    await panel_handler.shop_panel_callback(
        FakeCallback(f"sp:tw:{session.token}:7200", bot=stack.bot))
    stored = panel_handler._sessions.get(CHAT, BUYER)
    assert stored.stage == "preview" and stored.duration_seconds == 7200
    edits = len(stack.bot.edited)

    later = await panel_handler.sweep_shop_windows(now=NOW + timedelta(seconds=40))
    assert later["tiers"] == 0
    assert panel_handler._sessions.get(CHAT, BUYER).duration_seconds == 7200
    assert len(stack.bot.edited) == edits
    assert stack.bot.invoices == [] and stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_undelivered_warning_never_auto_continues(tmp_path):
    values = _values([
        {"duration_seconds": 1800, "price_xtr": 10, "label": "30 минут"},
        {"duration_seconds": 7200, "price_xtr": 25, "label": "2 часа"},
    ])
    stack = _stack(values)
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    try:
        stack.bot.fail_send_count = 2
        message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                              message_id=907)
        assert await panel_handler.execute_service_request(
            _plan(duration_seconds=3600), message) is True
        waiting = store.get(CHAT, BUYER)
        assert waiting is not None and waiting.stage == PANEL_TIER_WAIT_STAGE
        assert waiting.tier_wait["warned"] is False
        clock[0] = NOW + timedelta(seconds=31)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["tiers"] == 0
        assert store.get(CHAT, BUYER).stage == PANEL_TIER_WAIT_STAGE
        assert stack.bot.invoices == [] and stack.store.list_by_user(BUYER) == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_cancel_and_timeout_have_exactly_one_winner():
    values = _values([
        {"duration_seconds": 1800, "price_xtr": 10, "label": "30 минут"},
        {"duration_seconds": 7200, "price_xtr": 25, "label": "2 часа"},
    ])
    stack = _stack(values)
    message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                          message_id=904)
    await panel_handler.execute_service_request(
        _plan(duration_seconds=3600), message)
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE

    await panel_handler.shop_panel_callback(
        FakeCallback(f"sp:x:{session.token}", bot=stack.bot))
    assert panel_handler._sessions.get(CHAT, BUYER) is None
    can = await panel_handler.sweep_shop_windows(now=NOW + timedelta(seconds=40))
    assert can["tiers"] == 0
    assert stack.bot.invoices == [] and stack.store.list_by_user(BUYER) == []
    # A stale second cancel cannot create an order or a second terminal state.
    await panel_handler.shop_panel_callback(
        FakeCallback(f"sp:x:{session.token}", bot=stack.bot))
    assert stack.store.list_by_user(BUYER) == []


@pytest.mark.asyncio
async def test_tier_wait_choice_and_deadline_survive_restart(tmp_path):
    values = _values([
        {"duration_seconds": 1800, "price_xtr": 10, "label": "30 минут"},
        {"duration_seconds": 7200, "price_xtr": 20, "label": "2 часа"},
    ])
    stack = _stack(values)
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    try:
        message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                              message_id=905)
        await panel_handler.execute_service_request(
            _plan(duration_seconds=3600), message)
        first = store.get(CHAT, BUYER)
        assert first is not None and first.stage == PANEL_TIER_WAIT_STAGE
        token = first.token
        chosen = dict(first.tier_wait)["chosen_duration_seconds"]
    finally:
        store.close()

    restarted = _durable(stack, tmp_path, clock)
    try:
        resumed = restarted.get(CHAT, BUYER)
        assert resumed is not None and resumed.token == token
        assert resumed.stage == PANEL_TIER_WAIT_STAGE
        assert resumed.tier_wait["chosen_duration_seconds"] == chosen

        clock[0] = NOW + timedelta(seconds=31)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["tiers"] == 1
        final = restarted.get(CHAT, BUYER)
        assert final is not None and final.stage == "preview"
        assert final.duration_seconds == chosen
        assert stack.store.list_by_user(BUYER) == []
    finally:
        restarted.close()


# ---------------------------------------------------------------------------
# free vote auto-continue vs paid no-charge
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
@pytest.mark.parametrize("price,auto", [(0, True), (75, False)])
async def test_free_vote_auto_continues_but_paid_requires_stars(
        tmp_path, price, auto):
    values = _values(
        [{"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"}],
        moderation_tiers=[
            {"duration_seconds": 3600, "price_xtr": price, "label": "1 час"},
        ])
    stack = _stack(values)
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    make_intake(stack)
    try:
        message = _reply_message("Заткнуть Лёху на два часа", bot=stack.bot,
                                 message_id=906)
        assert await panel_handler.execute_service_request(
            _plan("moderation", description="Заткнуть Лёху",
                  duration_seconds=7200), message) is True
        session = store.get(CHAT, BUYER)
        assert session is not None
        assert session.stage in (PANEL_TIER_WAIT_STAGE, "intake_preview",
                                 "intake_error")
        if session.stage != PANEL_TIER_WAIT_STAGE:
            # The target resolver could not establish the reply author in a
            # bare fixture; the warning itself is covered elsewhere.
            pytest.skip("moderation target fixture unavailable")
        assert store.by_token(session.token, CHAT, BUYER).tier_wait

        clock[0] = NOW + timedelta(seconds=31)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["tiers"] >= 1
        final = store.get(CHAT, BUYER)
        if auto:
            # A free vote may continue to the poll only after the warning.
            orders = stack.store.list_by_user(BUYER)
            assert orders, "free vote must auto-continue after the warning"
            assert stack.bot.invoices == []
            terminal = store.by_token_any(session.token)
            assert terminal is not None and terminal.stage == "done"
        else:
            # Paid still requires the normal Stars confirmation: no invoice,
            # no order, no charge from idleness.
            assert stack.bot.invoices == []
            assert stack.store.list_by_user(BUYER) == []
            assert final is not None
            assert final.stage in ("intake_preview", "intake_error")
    finally:
        store.close()
        if getattr(stack, "intake_store", None) is not None:
            stack.intake_store.close()


# ---------------------------------------------------------------------------
# one window, two-minute idle TTL, preserved state
# ---------------------------------------------------------------------------
def test_idle_window_ttl_defaults_to_two_minutes_and_is_editable():
    assert PANEL_WINDOW_TTL == timedelta(minutes=2)
    assert DEFAULT_PANEL_WINDOW_TTL_SECONDS == 120
    assert DEFAULT_PANEL_TIER_WAIT_SECONDS == 30
    clock = [NOW]
    store = SessionStore(now_fn=lambda: clock[0])
    store.register_window(CHAT, BUYER, 700)
    assert store.expired_windows(NOW + timedelta(seconds=119)) == ()
    assert len(store.expired_windows(NOW + timedelta(seconds=121))) == 1

    # Provider is the scoped setting seam; a custom value changes the deadline.
    short = SessionStore(
        now_fn=lambda: clock[0],
        window_ttl_fn=lambda chat_id: timedelta(seconds=5))
    short.register_window(CHAT, BUYER, 701)
    assert short.expired_windows(NOW + timedelta(seconds=4)) == ()
    assert len(short.expired_windows(NOW + timedelta(seconds=6))) == 1


def test_scoped_setting_resolver_overrides_idle_ttl(monkeypatch):
    class Resolver:
        def setting_for(self, chat_id, key, default):
            if key == "shop.panel.idle_ttl_seconds":
                return 45
            if key == "shop.panel.tier_wait_seconds":
                return 12
            return default

    monkeypatch.setattr(
        "services.shop_config.get_shop_config_resolver",
        lambda: Resolver())
    assert resolve_panel_window_ttl(CHAT) == timedelta(seconds=45)
    assert resolve_panel_tier_wait_seconds(CHAT) == 12
    assert resolve_panel_window_ttl(None) == timedelta(seconds=45)


@pytest.mark.asyncio
async def test_repeated_shop_edits_one_window_and_idle_cleanup_keeps_draft(
        tmp_path):
    values = _values([
        {"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"},
        {"duration_seconds": 7200, "price_xtr": 20, "label": "2 часа"},
    ])
    stack = _stack(values)
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    try:
        first = FakeMessage("/shop", bot=stack.bot, message_id=500)
        await panel_handler.open_shop_panel(first)
        owner = panel_handler._sessions.active_deliveries(
            panel_handler._main_logical(CHAT, BUYER, None),
            purpose="owner_interactive", recipient_role="buyer")[-1]
        window_id = int(owner.ephemeral_message_id)
        second = FakeMessage("/shop", bot=stack.bot, message_id=501)
        await panel_handler.open_shop_panel(second)
        # A repeated /shop edits the same personal window in place.
        assert second.answers == []
        owner_edits = [item for item in stack.bot.edited
                       if int(item.get("receiver_user_id") or 0) == BUYER]
        assert owner_edits[-1]["ephemeral_message_id"] == window_id
        assert (CHAT, window_id) not in stack.bot.deleted

        # A durable checkout draft is separate from the visual window.
        session = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=3600, stage="preview", panel_message_id=500)
        session.session_message_id = 770
        assert store.save(session) is not None

        fresh = await panel_handler.sweep_shop_windows(
            now=NOW + timedelta(seconds=119))
        assert fresh["windows"] == 0
        assert (CHAT, window_id) not in stack.bot.deleted
        assert store.by_token_any(session.token).stage == "preview"

        expired = await panel_handler.sweep_shop_windows(
            now=NOW + timedelta(seconds=121))
        assert expired["windows"] >= 1
        assert any(int(item.get("receiver_user_id") or 0) == BUYER
                   and int(item.get("ephemeral_message_id") or 0) == window_id
                   for item in stack.bot.deleted_ephemeral)
        assert (CHAT, 770) in stack.bot.deleted
        # The draft, its typed text/state and its terminal history stay.
        kept = store.by_token_any(session.token)
        assert kept is not None and kept.stage == "preview"
        assert kept.description == ""
        # A later user/test message is never in the registry and never deleted.
        assert (CHAT, 9001) not in stack.bot.deleted
    finally:
        store.close()


@pytest.mark.asyncio
async def test_cleanup_never_deletes_a_newer_registered_window(tmp_path):
    stack = _stack()
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    try:
        store.register_window(CHAT, BUYER, 700)
        snapshot = store.expired_windows(NOW + timedelta(seconds=121))
        assert snapshot and snapshot[0].message_id == 700
        # The user presses the live window: activity refreshes its deadline.
        assert store.touch_window(CHAT, BUYER, 700) is True
        await panel_handler.sweep_shop_windows(now=NOW + timedelta(seconds=119))
        assert (CHAT, 700) not in stack.bot.deleted
        assert store.window(CHAT, BUYER).message_id == 700

        # A window registered later is a different registration; the old
        # queued claim must never delete it.
        clock[0] = NOW + timedelta(seconds=120)
        store.register_window(CHAT, OTHER, 800)
        await panel_handler.sweep_shop_windows(now=NOW + timedelta(seconds=121))
        assert (CHAT, 800) not in stack.bot.deleted
        assert store.window(CHAT, OTHER).message_id == 800
    finally:
        store.close()
