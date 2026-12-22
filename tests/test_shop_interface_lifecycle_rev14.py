"""SHOP-INTERFACE-LIFECYCLE-01 rev14 — independent-review regressions.

Seven reproduced defects on candidate 63244f0c:

1. duplicate exact durations keep the real chooser;
2. an active tier wait is never deleted by the idle-TTL sweep;
3. cancel also terminalizes the durable intake and cannot resurrect;
4. per-scope admin draft, origin save, epoch/dirty guards (JS harness);
5. owner sees the actual free price in the warning;
6. a re-delivered warning becomes live with a fresh deadline;
7. forum topic is part of the single-window key.

Also covers the concurrent SQLite single-winner CAS.
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from services import shop_panel as panel
from services.shop_catalog import ProductKey
from services.shop_panel_store import (
    PANEL_TIER_WAIT_STAGE,
    SQLitePanelDraftStore,
    SessionStore,
)
from tests.test_shop_interface_lifecycle_rev8 import (
    _durable,
    _plan,
    _stack,
    _values,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    FakeCallback,
    FakeMessage,
    make_intake,
    settings_values,
)


def _reply_message(text, *, bot, reply_user_id=5005, message_id=900):
    message = FakeMessage(text, bot=bot, message_id=message_id)
    message.reply_to_message = SimpleNamespace(
        message_id=501, text="сообщение участника",
        from_user=SimpleNamespace(
            id=int(reply_user_id), username="u5005", first_name="Лёха",
            last_name="", is_bot=False))
    return message


# ---------------------------------------------------------------------------
# 1. duplicate exact duration
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_duplicate_exact_duration_keeps_real_chooser():
    values = settings_values()
    values["shop.products.personality.pricing_mode"] = "tiers"
    values["shop.products.personality.tiers"] = [
        {"tier_id": "hour-a", "name": "Час A", "duration_seconds": 3600,
         "price_xtr": 10, "order": 0},
        {"tier_id": "hour-b", "name": "Час B", "duration_seconds": 3600,
         "price_xtr": 20, "order": 1},
    ]
    stack = _stack(values)
    message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                          message_id=911)
    assert await panel_handler.execute_service_request(
        _plan(duration_seconds=3600), message) is True
    session = panel_handler._sessions.get(CHAT, BUYER)
    assert session is not None and session.stage == "awaiting_duration"
    sent = stack.bot.sent[-1]
    assert "Выбери срок" in sent["text"]
    assert "Тарифа на" not in sent["text"]
    data = [button.callback_data
            for row in sent["reply_markup"].inline_keyboard
            for button in row if button.callback_data]
    assert any(item.startswith(f"sp:nd:{session.token}:3600") for item in data)
    assert {panel.parse_callback(item).tier_id for item in data
            if item.startswith(f"sp:nd:{session.token}:3600")} == {
        "hour-a", "hour-b"}
    assert stack.store.list_by_user(BUYER) == []
    assert stack.bot.invoices == []

    choose_b = next(item for item in data if item.endswith("hour-b"))
    await panel_handler.shop_panel_callback(
        FakeCallback(choose_b, bot=stack.bot))
    stored = panel_handler._sessions.get(CHAT, BUYER)
    assert stored.stage == "preview" and stored.tier_id == "hour-b"
    assert "Стоимость: 20 ★" in stack.bot.edited[-1]["text"]


# ---------------------------------------------------------------------------
# 2. TTL does not delete an active tariff wait
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_idle_sweep_preserves_warning_until_wait_ends(
        tmp_path, monkeypatch):
    values = _values([
        {"duration_seconds": 1800, "price_xtr": 10, "label": "30 минут"},
        {"duration_seconds": 7200, "price_xtr": 25, "label": "2 часа"},
    ])
    stack = _stack(values)
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)

    def _setting(chat_id, key, default):
        if key == "shop.panel.tier_wait_seconds":
            return 300
        if key == "shop.votes.session_ttl_seconds":
            return 600
        return 60

    monkeypatch.setattr("services.shop_panel_store._panel_setting_int",
                        _setting)
    try:
        message = FakeMessage("бот, стань злым на час", bot=stack.bot,
                              message_id=912)
        await panel_handler.execute_service_request(
            _plan(duration_seconds=3600), message)
        session = store.get(CHAT, BUYER)
        assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE
        owner = panel_handler._owner_delivery_for(
            panel_handler._session_logical(session))
        assert owner is not None and owner.ephemeral_message_id
        message_id = int(owner.ephemeral_message_id)

        def _deleted():
            return any(
                int(item.get("receiver_user_id") or 0) == BUYER
                and int(item.get("ephemeral_message_id") or 0) == message_id
                for item in stack.bot.deleted_ephemeral)

        clock[0] = NOW + timedelta(seconds=61)
        first = await panel_handler.sweep_shop_windows(now=clock[0])
        assert not _deleted()
        assert store.get(CHAT, BUYER).stage == PANEL_TIER_WAIT_STAGE

        clock[0] = NOW + timedelta(seconds=301)
        second = await panel_handler.sweep_shop_windows(now=clock[0])
        assert second["tiers"] == 1
        assert not _deleted()
        assert store.get(CHAT, BUYER).stage == "preview"

        # After the wait is over, ordinary idle cleanup resumes.
        clock[0] = NOW + timedelta(seconds=301 + 61)
        await panel_handler.sweep_shop_windows(now=clock[0])
        assert _deleted()
    finally:
        store.close()


# ---------------------------------------------------------------------------
# 3. cancel terminalizes the durable intake
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_cancel_from_wait_terminalizes_intake_and_never_resurrects(
        tmp_path):
    values = _values(
        [{"duration_seconds": 3600, "price_xtr": 10, "label": "1 час"}],
        moderation_tiers=[
            {"duration_seconds": 3600, "price_xtr": 75, "label": "1 час"},
        ])
    stack = _stack(values)
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    make_intake(stack)
    try:
        message = _reply_message("Заткнуть Лёху на два часа", bot=stack.bot,
                                 message_id=913)
        await panel_handler.execute_service_request(
            _plan("moderation", description="Заткнуть Лёху",
                  duration_seconds=7200), message)
        session = store.get(CHAT, BUYER)
        assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE
        intake_id = session.intake_session_id
        assert intake_id
        assert stack.intake.latest_open_session(
            user_id=BUYER, chat_id=CHAT,
            product_key=ProductKey.MODERATION.value) is not None

        await panel_handler.shop_panel_callback(
            FakeCallback(f"sp:x:{session.token}", bot=stack.bot))
        assert store.get(CHAT, BUYER) is None
        assert stack.intake.latest_open_session(
            user_id=BUYER, chat_id=CHAT,
            product_key=ProductKey.MODERATION.value) is None
        assert stack.store.list_by_user(BUYER) == []

        # A later relation-continue turn cannot reattach the cancelled intake.
        later = FakeMessage("на час", bot=stack.bot, message_id=914)
        later_plan = SimpleNamespace(
            request_kind="managed_service", service_id="moderation",
            service_params=SimpleNamespace(
                description="на час", duration_seconds=3600,
                relation="continue"))
        await panel_handler.execute_service_request(later_plan, later)
        assert stack.store.list_by_user(BUYER) == []
        current = store.get(CHAT, BUYER)
        assert current is None or current.intake_session_id != intake_id
    finally:
        store.close()
        if getattr(stack, "intake_store", None) is not None:
            stack.intake_store.close()


# ---------------------------------------------------------------------------
# 5. owner sees the actual price
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_owner_warning_shows_actual_free_price(tmp_path):
    from tests.test_shop_panel import FakeAccess

    values = _values(
        [{"duration_seconds": 1800, "price_xtr": 10, "label": "30 минут"},
         {"duration_seconds": 7200, "price_xtr": 25, "label": "2 часа"}],
        moderation_tiers=[
            {"duration_seconds": 3600, "price_xtr": 75, "label": "1 час"},
        ])
    stack = _stack(values, access=FakeAccess(admin=True))
    clock = [NOW]
    store = _durable(stack, tmp_path, clock)
    make_intake(stack)
    try:
        message = _reply_message("Заткнуть Лёху на два часа", bot=stack.bot,
                                 message_id=915)
        await panel_handler.execute_service_request(
            _plan("moderation", description="Заткнуть Лёху",
                  duration_seconds=7200), message)
        session = store.get(CHAT, BUYER)
        assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE
        text = stack.bot.sent[-1]["text"]
        assert "Стоимость: Бесплатно" in text
        assert "75 ★" not in text
        assert "Для вас бесплатно" not in text
        assert "голосование начнётся автоматически" in text
    finally:
        store.close()
        if getattr(stack, "intake_store", None) is not None:
            stack.intake_store.close()


# ---------------------------------------------------------------------------
# 6. recovered warning becomes live
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_recovered_warning_refreshes_deadline_and_times_out_once(
        tmp_path):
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
                              message_id=916)
        await panel_handler.execute_service_request(
            _plan(duration_seconds=3600), message)
        session = store.get(CHAT, BUYER)
        assert session is not None and session.stage == PANEL_TIER_WAIT_STAGE
        assert session.tier_wait["warned"] is False

        # /shop exposes the resumable warning; the re-delivery succeeds.
        home = FakeMessage("/shop", bot=stack.bot, message_id=917)
        await panel_handler.open_shop_panel(home)
        callback = FakeCallback(f"sp:r:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(callback)
        recovered = store.get(CHAT, BUYER)
        assert recovered is not None
        assert recovered.stage == PANEL_TIER_WAIT_STAGE
        assert recovered.tier_wait["warned"] is True
        assert int(recovered.tier_wait["deadline_epoch"]) \
            == int(NOW.timestamp()) + 30

        clock[0] = NOW + timedelta(seconds=31)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["tiers"] == 1
        assert store.get(CHAT, BUYER).stage == "preview"
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        store.close()


# ---------------------------------------------------------------------------
# 7. forum topic is part of the window key
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_forum_topics_keep_independent_live_windows(tmp_path):
    store = SessionStore(now_fn=lambda: NOW)
    store.register_window(CHAT, BUYER, 701, thread_id=11)
    store.register_window(CHAT, BUYER, 702, thread_id=22)
    assert store.window(CHAT, BUYER, thread_id=11).message_id == 701
    assert store.window(CHAT, BUYER, thread_id=22).message_id == 702
    assert store.window(CHAT, BUYER) is None  # General untouched
    displaced = store.register_window(CHAT, BUYER, 703, thread_id=11)
    assert displaced is not None and displaced.message_id == 701
    assert store.window(CHAT, BUYER, thread_id=11).message_id == 703
    assert store.window(CHAT, BUYER, thread_id=22).message_id == 702
    expires = store.expired_windows(NOW + timedelta(seconds=121))
    assert {item.message_id for item in expires} == {703, 702}

    stack = _stack()
    clock = [NOW]
    durable = _durable(stack, tmp_path, clock)
    try:
        first = FakeMessage("/shop", bot=stack.bot, message_id=501)
        first.message_thread_id = 11
        first.is_topic_message = True
        first.chat.is_forum = True
        second = FakeMessage("/shop", bot=stack.bot, message_id=502)
        second.message_thread_id = 22
        second.is_topic_message = True
        second.chat.is_forum = True
        await panel_handler.open_shop_panel(first)
        await panel_handler.open_shop_panel(second)

        def _owner(thread_id):
            rows = panel_handler._sessions.active_deliveries(
                panel_handler._main_logical(CHAT, BUYER, thread_id),
                purpose="owner_interactive", recipient_role="buyer")
            return rows[-1] if rows else None

        own11, own22 = _owner(11), _owner(22)
        assert own11 is not None and own22 is not None
        assert own11.ephemeral_message_id != own22.ephemeral_message_id
        # Re-opening topic 11 edits only that topic's personal window.
        third = FakeMessage("/shop", bot=stack.bot, message_id=503)
        third.message_thread_id = 11
        third.is_topic_message = True
        third.chat.is_forum = True
        await panel_handler.open_shop_panel(third)
        assert _owner(11).ephemeral_message_id == own11.ephemeral_message_id
        assert _owner(22).ephemeral_message_id == own22.ephemeral_message_id
    finally:
        durable.close()


# ---------------------------------------------------------------------------
# concurrent SQLite single-winner CAS (cheap extra)
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_concurrent_sqlite_tier_winner_is_exactly_one(tmp_path):
    path = tmp_path / "cas.db"
    first = SQLitePanelDraftStore(str(path), now_fn=lambda: NOW)
    second = SQLitePanelDraftStore(str(path), now_fn=lambda: NOW)
    try:
        session = first.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.PERSONALITY,
            duration_seconds=1800, stage=PANEL_TIER_WAIT_STAGE)
        session.tier_wait = {
            "requested_seconds": 3600,
            "chosen_tier_id": "",
            "chosen_duration_seconds": 1800,
            "deadline_epoch": 0,
            "resolved": "",
            "warned": True,
        }
        assert first.save(session) is not None
        token = session.token
        barrier = threading.Barrier(2)

        def pick(store):
            barrier.wait()
            return store.resolve_tier_wait(
                token, NOW, tier_id="", duration_seconds=3600)

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(pick, (first, second)))
        winners = [item for item in results if item is not None]
        assert len(winners) == 1
        row = first.by_token_any(token)
        assert row.stage == "tier_resolving"
        assert row.duration_seconds == 3600
    finally:
        first.close()
        second.close()
