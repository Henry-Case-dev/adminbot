"""SHOP-CHECKOUT-UX-LIFECYCLE-01 — stale checkout, expiry, late results, UX.

Owner directive 2026-12-15 §§4–6.  These tests exercise the real panel
handlers/store, durable intake, Direct routing and shop surfaces.  Only the
model/Telegram boundaries are simulated; the lifecycle under test is product
code.  Real-model populated-group acceptance is separate evidence.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services import shop_moderation_intake as smi
from services import shop_personality_effect as personality_effect_module
from services import shop_task_effect as task_effect_module
from services import shop_votes as votes
from services.direct_l1 import normalize_l1_plan
from services.shop_catalog import (
    MappingSettings,
    PRODUCT_SPECS,
    ProductKey,
    ShopCatalog,
)
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_orders import OrderStatus
from services.shop_panel_store import (
    PANEL_SESSION_TTL,
    SQLitePanelDraftStore,
    SessionStore,
    resolve_panel_session_ttl,
)
from services.shop_votes import (
    DEFAULT_SESSION_TTL_SECONDS,
    CheckoutSession,
    ShopVoteStore,
)
from tests.test_shop_panel import (
    BUYER,
    CHAT,
    NOW,
    OTHER,
    FakeCallback,
    FakeEffect,
    FakeLLM,
    FakeMessage,
    MUTE_JSON,
    add_effect,
    flat_data,
    flat_labels,
    make_stack,
    pending_answer,
    settings_values,
)
from tests.test_shop_natural_personality_group_2026_12_15 import (
    CHAT as GROUP_CHAT,
    BUYER as GROUP_BUYER,
    _MarkerCache,
    _callback as _group_callback,
    _message as _group_message,
    _open_shop_personality,
    _personality_continue,
    _stack as _group_stack,
    _wire_direct,
)


@pytest.fixture(autouse=True)
def _isolate_shop_lifecycle():
    from handlers import direct_chat as direct_module
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    direct_module.setup_direct_chat(None, None, None)
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)
    yield
    panel_handler.shop_panel_router._parent_router = None
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    direct_module.setup_direct_chat(None, None, None)
    personality_effect_module.set_default_effect(None)
    task_effect_module.set_default_effect(None)


def _clocked_store(clock, tmp_path=None, *, durable=False):
    if durable:
        path = str(tmp_path / "panel.db")
        return SQLitePanelDraftStore(path, now_fn=lambda: clock[0])
    return SessionStore(now_fn=lambda: clock[0])


def _clocked_stack(tmp_path=None, *, durable=False, values=None,
                   effects=None):
    clock = [NOW]
    effects = effects if effects is not None else _effects()
    stack = make_stack(effects=effects, values=values or settings_values())
    store = _clocked_store(clock, tmp_path, durable=durable)
    panel_handler.setup_shop_panel(stack.service, store=store)
    return stack, store, clock


def _effects():
    from services.shop_execution import ShopEffectRegistry
    effects = ShopEffectRegistry()
    add_effect(effects)
    add_effect(effects, ProductKey.TASK)
    add_effect(effects, ProductKey.MODERATION)
    return effects


def _snapshot(chat_id=CHAT, user_id=BUYER, thread_id=None):
    value = panel_handler.pending_input_context(
        chat_id, user_id, thread_id=thread_id, snapshot=True)
    assert isinstance(value, tuple) and len(value) == 3
    binding, _context, _product = value
    panel_handler._finish_checkout_processing(binding[0])
    return binding


def _direct_plan(*, description="", duration_seconds=0,
                 relation="continue", service_action="start",
                 product="personality", binding=None):
    return SimpleNamespace(
        request_kind="managed_service", service_id=product,
        service_action=service_action,
        pending_checkout_binding=binding,
        service_params=SimpleNamespace(
            description=description,
            duration_seconds=duration_seconds,
            relation=relation))


async def _start_personality(stack, *, user_id=BUYER):
    callback = FakeCallback(f"sp:start:personality:0", user_id=user_id,
                            bot=stack.bot)
    await panel_handler.shop_panel_callback(callback)
    session = panel_handler._sessions.get(CHAT, user_id)
    assert session is not None and session.stage == "awaiting_description"
    return session


# ---------------------------------------------------------------------------
# 4.1 expiry / one timer / meaningful activity only
# ---------------------------------------------------------------------------
def test_checkout_wait_default_is_three_minutes_and_uses_existing_setting(
        monkeypatch):
    assert DEFAULT_SESSION_TTL_SECONDS == 180
    assert PANEL_SESSION_TTL == timedelta(seconds=180)

    seen = {}

    def setting(chat_id, key, default):
        seen[(chat_id, key)] = default
        if key == "shop.votes.session_ttl_seconds":
            return 240
        return default

    monkeypatch.setattr("services.shop_panel_store._panel_setting_int",
                        setting)
    assert resolve_panel_session_ttl(CHAT) == timedelta(seconds=240)
    assert seen[(CHAT, "shop.votes.session_ttl_seconds")] == 180

    monkeypatch.setattr(
        "services.shop_panel_store._panel_setting_int",
        lambda chat_id, key, default: 30)
    assert resolve_panel_session_ttl(CHAT) == timedelta(seconds=180)


@pytest.mark.asyncio
async def test_ordinary_bot_save_does_not_extend_wait_but_buyer_activity_does(
        tmp_path):
    stack, store, clock = _clocked_stack(tmp_path, durable=True)
    try:
        session = await _start_personality(stack)
        token = session.token
        started = clock[0]
        first = store.by_token_any(token)
        assert first is not None
        assert first.expires_at == started + timedelta(seconds=180)

        # Bot-side render/metadata save is not buyer activity.
        clock[0] = started + timedelta(seconds=100)
        bot_copy = store.by_token(token, CHAT, BUYER)
        assert bot_copy is not None and bot_copy.stage == "awaiting_description"
        bot_copy.description = "черновик интерфейса"
        assert store.save(bot_copy) is not None
        saved = store.by_token_any(token)
        assert saved.expires_at == started + timedelta(seconds=180)
        assert saved.updated_at == clock[0]

        # Meaningful buyer activity renews the wait from that moment.
        renewed = store.touch_activity(token)
        assert renewed == started + timedelta(seconds=100 + 180)
        assert store.by_token_any(token).expires_at == renewed

        clock[0] = started + timedelta(seconds=200)
        assert store.by_token(token, CHAT, BUYER).stage == "awaiting_description"

        clock[0] = started + timedelta(seconds=281)
        expired = store.by_token(token, CHAT, BUYER)
        assert expired.stage == "expired"
        assert store.touch_activity(token) is None
        assert store.save(expired) is None
    finally:
        store.close()


@pytest.mark.asyncio
async def test_plain_chat_and_other_participant_do_not_extend_checkout(
        tmp_path):
    stack, store, clock = _clocked_stack(tmp_path, durable=True)
    try:
        session = await _start_personality(stack)
        token = session.token
        deadline = store.by_token_any(token).expires_at
        clock[0] = NOW + timedelta(seconds=120)

        # Non-reply ordinary text is not consumed and is not buyer activity in
        # this checkout.
        plain = FakeMessage("как сам вообще?", bot=stack.bot, message_id=811)
        assert await panel_handler._shop_panel_pending_input(plain) is False
        foreign = FakeMessage("просто болтаю", user_id=OTHER, bot=stack.bot,
                              message_id=812)
        assert await panel_handler._shop_panel_pending_input(foreign) is False
        unchanged = store.by_token_any(token)
        assert unchanged.expires_at == deadline
        assert unchanged.description == ""
        assert unchanged.stage == "awaiting_description"

        # An explicit answer to the open question is meaningful activity.
        answer = pending_answer("Спокойный экскурсовод", bot=stack.bot,
                                message_id=813)
        assert await panel_handler._shop_panel_pending_input(answer) is True
        renewed = store.by_token_any(token)
        assert renewed.expires_at == clock[0] + timedelta(seconds=180)
        assert renewed.stage == "awaiting_content_confirm"
        assert renewed.clarify_guard in (None, {})
    finally:
        store.close()


@pytest.mark.asyncio
async def test_all_product_checkouts_expire_terminal_through_existing_sweep(
        tmp_path):
    stack, store, clock = _clocked_stack(tmp_path, durable=True)
    try:
        sessions = {}
        for index, product in enumerate(ProductKey):
            user_id = BUYER + index
            stage = ("awaiting_image" if product is ProductKey.AVATAR
                     else "preview" if product is ProductKey.IMAGE_GENERATION
                     else "awaiting_description")
            session = store.create(
                chat_id=CHAT, user_id=user_id, product_key=product,
                duration_seconds=3600, stage=stage,
                panel_message_id=1000 + index, panel_message_from_bot=True)
            session.session_message_id = 2000 + index
            assert store.save(session) is not None
            sessions[product] = (user_id, session.token, 2000 + index)

        clock[0] = NOW + timedelta(seconds=181)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["timed_out"] == len(ProductKey)
        edited_ids = {int(item["message_id"]) for item in stack.bot.edited}
        for product, (user_id, token, message_id) in sessions.items():
            stored = store.by_token(token, CHAT, user_id)
            assert stored is not None and stored.stage == "expired", product
            assert stored.session_message_id is None, product
            assert message_id in edited_ids, product
        expired_edits = [item for item in stack.bot.edited
                         if int(item["message_id"]) in edited_ids]
        assert all(item.get("reply_markup") is None for item in expired_edits)
        assert all("Оформление отменено" in item["text"]
                   for item in expired_edits)
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_expiry_sweep_cancels_linked_intake_without_order(tmp_path):
    stack, store, clock = _clocked_stack(tmp_path, durable=True)
    intake_store = ShopVoteStore(":memory:",
                                 now_fn=lambda: int(clock[0].timestamp()))
    intake = ShopModerationIntake(
        store=intake_store, service=stack.service,
        llm=FakeLLM([MUTE_JSON]), now_fn=lambda: int(clock[0].timestamp()))
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    try:
        now_ts = int(NOW.timestamp())
        assert intake_store.create_session(CheckoutSession(
            session_id="intake-expiring", user_id=BUYER, chat_id=CHAT,
            product_key="moderation", state=votes.SESSION_COLLECTING,
            question="Замутить кого?", expires_at=now_ts + 180,
            created_at=now_ts, updated_at=now_ts))
        session = store.create(
            chat_id=CHAT, user_id=BUYER, product_key=ProductKey.MODERATION,
            duration_seconds=3600, stage="awaiting_description",
            panel_message_id=301, panel_message_from_bot=True)
        session.session_message_id = 302
        session.intake_session_id = "intake-expiring"
        assert store.save(session) is not None

        clock[0] = NOW + timedelta(seconds=181)
        await panel_handler.sweep_shop_windows(now=clock[0])
        assert store.by_token_any(session.token).stage == "expired"
        assert intake_store.session("intake-expiring").state \
            == votes.SESSION_CANCELLED
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        intake_store.close()
        store.close()


@pytest.mark.asyncio
async def test_expired_stale_callbacks_never_revive_and_new_start_is_fresh(
        tmp_path):
    stack, store, clock = _clocked_stack(tmp_path, durable=True)
    try:
        session = await _start_personality(stack)
        old_token = session.token
        clock[0] = NOW + timedelta(seconds=181)
        await panel_handler.sweep_shop_windows(now=clock[0])
        assert store.by_token_any(old_token).stage == "expired"

        for data in (f"sp:c:{old_token}", f"sp:e:{old_token}",
                     f"sp:x:{old_token}", f"sp:r:{old_token}",
                     f"sp:rf:{old_token}", f"sp:cc:{old_token}",
                     f"sp:nd:{old_token}:3600",
                     f"sp:ic:{old_token}:stale"):
            callback = FakeCallback(data, bot=stack.bot)
            await panel_handler.shop_panel_callback(callback)
            assert store.by_token_any(old_token).stage == "expired", data
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        fresh_callback = FakeCallback("sp:start:personality:0", bot=stack.bot)
        await panel_handler.shop_panel_callback(fresh_callback)
        fresh = panel_handler._sessions.get(CHAT, BUYER)
        assert fresh is not None and fresh.token != old_token
        assert fresh.stage == "awaiting_description"
        assert fresh.expires_at == clock[0] + timedelta(seconds=180)
        old = store.by_token_any(old_token)
        assert old.stage == "expired"
        assert stack.bot.invoices == []
    finally:
        store.close()


@pytest.mark.asyncio
async def test_restart_waiting_continues_and_expired_after_restart_does_not(
        tmp_path):
    stack, store, clock = _clocked_stack(tmp_path, durable=True)
    path = str(tmp_path / "panel.db")
    try:
        waiting = await _start_personality(stack)
        waiting_token = waiting.token
        store.close()
        store = SQLitePanelDraftStore(path, now_fn=lambda: clock[0])
        panel_handler.setup_shop_panel(stack.service, store=store)

        binding = _snapshot()
        assert binding[0] == waiting_token
        answer = pending_answer("После перезапуска — строгий наставник",
                                bot=stack.bot, message_id=821)
        assert await panel_handler._shop_panel_pending_input(answer) is True
        continued = store.by_token_any(waiting_token)
        assert continued.stage == "awaiting_content_confirm"
        assert "После перезапуска" in continued.description

        expired = await _start_personality(stack, user_id=OTHER)
        expired_token = expired.token
        clock[0] = NOW + timedelta(seconds=181)
        store.close()
        store = SQLitePanelDraftStore(path, now_fn=lambda: clock[0])
        panel_handler.setup_shop_panel(stack.service, store=store)

        assert panel_handler.pending_input_context(
            CHAT, OTHER, snapshot=True) == ""
        late = FakeMessage("Поздний ответ", user_id=OTHER, bot=stack.bot,
                           message_id=822)
        assert await panel_handler._shop_panel_pending_input(late) is False
        await panel_handler.sweep_shop_windows(now=clock[0])
        assert store.by_token_any(expired_token).stage == "expired"
        assert store.by_token_any(expired_token).session_message_id is None
        home = FakeMessage("/shop", user_id=OTHER, bot=stack.bot,
                           message_id=823)
        await panel_handler.open_shop_panel(home)
        assert f"sp:r:{expired_token}" not in flat_data(home)
        confirm = FakeCallback(f"sp:c:{expired_token}", user_id=OTHER,
                               bot=stack.bot)
        await panel_handler.shop_panel_callback(confirm)
        assert stack.bot.invoices == []
        assert stack.store.list_by_user(OTHER) == []
    finally:
        store.close()


# ---------------------------------------------------------------------------
# 4.2 late results and cancel-during-model-call
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_late_result_after_cancel_or_new_checkout_is_ignored_silently(
        tmp_path):
    stack, store, clock = _clocked_stack(tmp_path, durable=True)
    try:
        session = await _start_personality(stack)
        old_binding = _snapshot()
        cancel = FakeCallback(f"sp:x:{session.token}", bot=stack.bot)
        await panel_handler.shop_panel_callback(cancel)

        late_message = FakeMessage("Поздний результат", bot=stack.bot,
                                   message_id=831)
        stale = _direct_plan(description="Поздний результат",
                             binding=old_binding)
        assert await panel_handler.execute_service_request(
            stale, late_message) is True
        assert late_message.answers == []
        assert panel_handler._sessions.get(CHAT, BUYER) is None
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []

        fresh = await _start_personality(stack)
        fresh_token = fresh.token
        assert fresh_token != session.token
        stale_new = _direct_plan(description="Чужой поздний результат",
                                 binding=old_binding)
        late2 = FakeMessage("Чужой поздний результат", bot=stack.bot,
                            message_id=832)
        assert await panel_handler.execute_service_request(
            stale_new, late2) is True
        assert late2.answers == []
        current = store.by_token_any(fresh_token)
        assert current is not None and current.stage == "awaiting_description"
        assert current.description == ""
        assert stack.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        store.close()


class _BlockingL1:
    def __init__(self, plan):
        self.plan = plan
        self.started = asyncio.Event()
        self.release = asyncio.Event()
        self.l1_calls = 0
        self.steps = []
        self.l1_messages = []

    async def generate(self, messages, *, step=None, **kwargs):
        self.steps.append(str(step))
        if step == "l1_planner":
            self.l1_calls += 1
            self.l1_messages.append(messages)
            self.started.set()
            await self.release.wait()
            return json.dumps(self.plan, ensure_ascii=False)
        return "Обычный ответ Writer."


@pytest.mark.asyncio
async def test_inflight_model_call_is_protected_from_timeout_and_expires_after(
        tmp_path):
    stack = await _group_stack(tmp_path)
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    llm = _BlockingL1(_personality_continue("Спокойный экскурсовод"))
    _wire_direct(stack, llm, cache=_MarkerCache())
    try:
        session, panel_id = await _open_shop_personality(stack)
        token = session.token
        feed_task = asyncio.create_task(stack.feed(message=_group_message(
            "Спокойный экскурсовод", GROUP_BUYER, 900)))
        await llm.started.wait()
        assert store.by_token_any(token).stage == "awaiting_description"

        # The buyer wait expires while the real model call is still running;
        # the active-call lease keeps the checkout from being cancelled.
        clock[0] = NOW + timedelta(seconds=200)
        sweep = await panel_handler.sweep_shop_windows(now=clock[0])
        assert sweep["timed_out"] == 0
        assert store.by_token_any(token).stage == "awaiting_description"

        llm.release.set()
        await asyncio.wait_for(feed_task, timeout=10)
        fresh = store.by_token_any(token)
        assert fresh is not None
        assert fresh.stage == "awaiting_content_confirm"
        assert fresh.description == "Спокойный экскурсовод"
        assert fresh.expires_at == clock[0] + timedelta(seconds=180)
        assert stack.orders.store.list_by_user(GROUP_BUYER) == []
        assert not stack.session.invoices
        assert "l2_writer" not in llm.steps

        # Once the call finished and the buyer has no activity, normal expiry
        # resumes through the existing sweep.
        clock[0] += timedelta(seconds=181)
        await panel_handler.sweep_shop_windows(now=clock[0])
        assert store.by_token_any(token).stage == "expired"
    finally:
        store.close()
        await stack.close()


@pytest.mark.asyncio
async def test_cancel_during_model_call_ignores_late_result(tmp_path):
    stack = await _group_stack(tmp_path)
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    llm = _BlockingL1(_personality_continue("Поздняя личность"))
    _wire_direct(stack, llm, cache=_MarkerCache())
    try:
        session, panel_id = await _open_shop_personality(stack)
        token = session.token
        prompt_id = session.session_message_id
        assert prompt_id is not None
        feed_task = asyncio.create_task(stack.feed(message=_group_message(
            "Поздняя личность", GROUP_BUYER, 901)))
        await llm.started.wait()
        await stack.feed(callback_query=_group_callback(
            f"sp:x:{token}", GROUP_BUYER, prompt_id,
            bot_id=stack.bot.id))
        cancelled = store.by_token_any(token)
        assert cancelled is not None and cancelled.stage == "cancelled"

        llm.release.set()
        await asyncio.wait_for(feed_task, timeout=10)
        assert store.by_token_any(token).stage == "cancelled"
        assert panel_handler._sessions.get(GROUP_CHAT, GROUP_BUYER) is None
        assert stack.orders.store.list_by_user(GROUP_BUYER) == []
        assert not stack.session.invoices
        assert "l2_writer" not in llm.steps
    finally:
        store.close()
        await stack.close()


# ---------------------------------------------------------------------------
# 4.3 independent participants / topics
# ---------------------------------------------------------------------------
@pytest.mark.asyncio
async def test_parallel_participants_and_forum_topics_stay_independent(
        tmp_path):
    stack = await _group_stack(
        tmp_path, values={
            **settings_values(),
            "shop.products.personality.pricing_mode": "tiers",
            "shop.products.personality.tiers": [{
                "tier_id": "hour", "name": "Час",
                "duration_seconds": 3600, "price_xtr": 10, "order": 0}],
        })
    clock = [NOW]
    store = SQLitePanelDraftStore(str(tmp_path / "panel.db"),
                                  now_fn=lambda: clock[0])
    panel_handler.setup_shop_panel(stack.service, store=store)
    try:
        # Buyer A opens in topic 11.
        # Use the real dispatcher for each topic-aware start.
        await stack.feed(message=_group_message(
            "/shop@adminbot", GROUP_BUYER, 1001, thread_id=11, forum=True))
        main_a = int(stack.session.messages[-1]["message_id"])
        await stack.feed(callback_query=_group_callback(
            "sp:start:personality:0", GROUP_BUYER, main_a,
            thread_id=11, forum=True, bot_id=stack.bot.id))
        draft_a = store.get(GROUP_CHAT, GROUP_BUYER)
        assert draft_a is not None and draft_a.thread_id == 11

        clock[0] += timedelta(seconds=100)
        # Buyer B opens an own checkout in topic 22.
        await stack.feed(message=_group_message(
            "/shop@adminbot", 7002, 1002, thread_id=22, forum=True))
        main_b = int(stack.session.messages[-1]["message_id"])
        await stack.feed(callback_query=_group_callback(
            "sp:start:personality:0", 7002, main_b,
            thread_id=22, forum=True, bot_id=stack.bot.id))
        draft_b = store.get(GROUP_CHAT, 7002)
        assert draft_b is not None and draft_b.thread_id == 22
        assert draft_b.token != draft_a.token

        # Cross-topic pending context is empty for each owner; foreign
        # participant plain text touches neither draft.
        assert panel_handler.pending_input_context(
            GROUP_CHAT, GROUP_BUYER, thread_id=22) == ""
        assert panel_handler.pending_input_context(
            GROUP_CHAT, 7002, thread_id=11) == ""
        foreign = _group_message("просто болтаю", 7002, 1003,
                                 thread_id=11, forum=True)
        await stack.feed(message=foreign)
        assert store.by_token_any(draft_a.token).token == draft_a.token
        assert store.by_token_any(draft_b.token).token == draft_b.token
        assert store.by_token_any(draft_a.token).description == ""
        assert store.by_token_any(draft_b.token).description == ""

        # At +190 buyer A's checkout is due; buyer B (started at +100) is not.
        clock[0] = NOW + timedelta(seconds=190)
        result = await panel_handler.sweep_shop_windows(now=clock[0])
        assert result["timed_out"] == 1
        expired_a = store.by_token_any(draft_a.token)
        active_b = store.by_token_any(draft_b.token)
        assert expired_a.stage == "expired"
        assert active_b.stage == "awaiting_description"
        assert active_b.expires_at == NOW + timedelta(seconds=280)
        assert stack.orders.store.list_by_user(GROUP_BUYER) == []
        assert stack.orders.store.list_by_user(7002) == []
        assert not stack.session.invoices
    finally:
        store.close()
        await stack.close()


# ---------------------------------------------------------------------------
# 4.4 semantically unusable answers / clarify guard
# ---------------------------------------------------------------------------
def test_direct_l1_parser_accepts_model_unusable_action():
    plan = normalize_l1_plan({
        "action": "reply", "confidence": 0.9,
        "request_kind": "managed_service", "service_id": "personality",
        "service_action": "unusable",
        "service_params": {"relation": "continue",
                           "description": "ахаха"},
    })
    assert plan is not None
    assert plan.service_action == "unusable"
    assert plan.service_params.relation == "continue"


@pytest.mark.asyncio
async def test_unusable_answers_reask_then_close_and_progress_resets_guard(
        tmp_path):
    stack, store, clock = _clocked_stack(tmp_path, durable=True)
    try:
        session = await _start_personality(stack)
        token = session.token

        for attempt, message_id in ((1, 841), (2, 842)):
            binding = _snapshot()
            message = FakeMessage("ахаха", bot=stack.bot,
                                  message_id=message_id)
            plan = _direct_plan(description="", relation="continue",
                                service_action="unusable", binding=binding)
            assert await panel_handler.execute_service_request(
                plan, message) is True
            fresh = store.by_token_any(token)
            assert fresh is not None and fresh.stage == "awaiting_description"
            assert fresh.clarify_guard["count"] == attempt
            assert message.answers
            assert "Не получилось использовать этот ответ." in \
                message.answers[-1][0] if attempt == 1 else \
                "Пока не получается разобрать ответ." in \
                message.answers[-1][0]
            assert stack.store.list_by_user(BUYER) == []
            assert stack.bot.invoices == []

        # Useful new information is progress: it resets the guard and continues.
        binding = _snapshot()
        useful = FakeMessage("Будь строгим экскурсоводом", bot=stack.bot,
                             message_id=843)
        plan = _direct_plan(description="Будь строгим экскурсоводом",
                            relation="continue", service_action="start",
                            binding=binding)
        assert await panel_handler.execute_service_request(
            plan, useful) is True
        progressed = store.by_token_any(token)
        assert progressed.stage == "awaiting_content_confirm"
        assert progressed.description == "Будь строгим экскурсоводом"
        assert not progressed.clarify_guard

        # A separate checkout closes gracefully after three consecutive
        # unusable/no-usable-answer decisions to the same question.  The
        # model may signal either service_action="unusable" or
        # needs_clarification for an answer it cannot use.
        other_session = store.create(
            chat_id=CHAT, user_id=OTHER, product_key=ProductKey.PERSONALITY,
            duration_seconds=0, stage="awaiting_description",
            panel_message_id=111, panel_message_from_bot=True)
        other_session.content_required = True
        other_session.session_message_id = 112
        assert store.save(other_session) is not None
        other_token = other_session.token
        clarify_binding = _snapshot(user_id=OTHER)
        clarify_message = FakeMessage("непонятный набор", user_id=OTHER,
                                      bot=stack.bot, message_id=850)
        clarify_plan = _direct_plan(
            description="непонятный набор", relation="continue",
            binding=clarify_binding)
        clarify_plan.needs_clarification = True
        assert await panel_handler.execute_service_request(
            clarify_plan, clarify_message) is True
        clarified = store.by_token_any(other_token)
        assert clarified.stage == "awaiting_description"
        assert clarified.description == ""
        assert clarified.clarify_guard["count"] == 1
        assert clarify_message.answers
        for attempt in range(2):
            binding = _snapshot(user_id=OTHER)
            message = FakeMessage("не знаю", user_id=OTHER, bot=stack.bot,
                                  message_id=851 + attempt)
            plan = _direct_plan(description="", relation="continue",
                                service_action="unusable", binding=binding)
            assert await panel_handler.execute_service_request(
                plan, message) is True
        closed = store.by_token_any(other_token)
        assert closed.stage == "cancelled"
        assert stack.store.list_by_user(OTHER) == []
        assert stack.bot.invoices == []
        assert "Оформление отменено" in message.answers[-1][0]
    finally:
        store.close()


@pytest.mark.asyncio
async def test_intake_expired_session_cannot_describe_or_restore(tmp_path):
    stack, store, clock = _clocked_stack(tmp_path, durable=True)
    intake_store = ShopVoteStore(":memory:",
                                 now_fn=lambda: int(clock[0].timestamp()))
    intake = ShopModerationIntake(
        store=intake_store, service=stack.service,
        llm=FakeLLM([MUTE_JSON, MUTE_JSON]),
        now_fn=lambda: int(clock[0].timestamp()))
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    try:
        now_ts = int(NOW.timestamp())
        session = CheckoutSession(
            session_id="expired-collecting", user_id=BUYER, chat_id=CHAT,
            product_key="moderation", state=votes.SESSION_COLLECTING,
            proposal_text="", intent={}, missing=("target",),
            question="Кого замутить?", prompt_message_id=777,
            expires_at=now_ts - 10, created_at=now_ts - 20,
            updated_at=now_ts - 20)
        assert intake_store.create_session(session)
        snapshot = intake.session_snapshot(
            user_id=BUYER, chat_id=CHAT,
            session_id="expired-collecting")
        assert intake.latest_open_session(
            user_id=BUYER, chat_id=CHAT, product_key="moderation") is None
        assert intake_store.session_by_prompt(CHAT, 777, now=now_ts) is None

        outcome = await intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Замуть Лёху", session_id="expired-collecting")
        assert outcome.status == smi.STATUS_EXPIRED
        stored = intake_store.session("expired-collecting")
        assert stored.state == votes.SESSION_EXPIRED
        assert stored.revision == session.revision + 1
        assert intake_store.session_by_prompt(CHAT, 777, now=now_ts) is None

        edit_session = CheckoutSession(
            session_id="expired-edit", user_id=BUYER, chat_id=CHAT,
            product_key="moderation", state=votes.SESSION_COLLECTING,
            proposal_text="", intent={}, missing=("target",),
            question="Кого замутить?", prompt_message_id=778,
            expires_at=now_ts - 10, created_at=now_ts - 20,
            updated_at=now_ts - 20)
        assert intake_store.create_session(edit_session)
        edit = await intake.edit_field(
            user_id=BUYER, chat_id=CHAT,
            session_id="expired-edit", field="target",
            text="Лёха")
        assert edit.status == smi.STATUS_EXPIRED
        assert intake_store.session("expired-edit").state \
            == votes.SESSION_EXPIRED
        assert await intake.restore_session_snapshot(
            snapshot, written_revision=session.revision) is False
    finally:
        intake_store.close()
        store.close()


# ---------------------------------------------------------------------------
# 5/6 UX metadata and active services
# ---------------------------------------------------------------------------
def test_product_metadata_has_human_explanations_without_commercial_hardcode():
    for product, spec in PRODUCT_SPECS.items():
        assert spec.explainer.strip(), product
        assert spec.how_to.strip(), product
        assert spec.examples, product
        assert "★" not in spec.explainer and "Stars" not in spec.explainer
        assert "★" not in spec.how_to and "Stars" not in spec.how_to


@pytest.mark.asyncio
async def test_telegram_product_view_and_home_explain_service_from_catalog(
        tmp_path):
    stack, store, clock = _clocked_stack(tmp_path)
    try:
        views = await stack.service.list_offers(
            user_id=BUYER, chat_id=CHAT)
        personality = next(
            v for v in views if v.product.key is ProductKey.PERSONALITY)
        rendered = panel.product_view(personality, now=NOW, chat_id=CHAT)
        text = panel.plain_text(rendered.text)
        assert "Измени мой характер и манеру общения на выбранное время." in text
        assert "можно описать своими словами" not in text
        assert "Как оформить:" not in text
        assert "Личность на 1 час" in text
        home = panel.plain_text(panel.home_view(
            views, now=NOW, chat_id=CHAT).text)
        assert "Выбери услугу, с оформлением я помогу." in home
        assert "🧠 Личность — изменить мой характер." in home
        assert "Перед запуском" not in home
        assert "стоимость" not in home.lower()
    finally:
        if hasattr(store, "close"):
            store.close()


@pytest.mark.asyncio
async def test_active_view_has_one_canonical_end_and_distinct_obligation_buttons(
        tmp_path):
    values = settings_values()
    values["shop.products.personality.tiers"] = [{
        "duration_seconds": 7 * 86400, "price_xtr": 0, "label": "7 дней"}]
    stack, store, clock = _clocked_stack(tmp_path, values=values)
    try:
        async def _deliver(chat_id, text):
            result = await stack.service.start_purchase(
                ProductKey.PERSONALITY, user_id=BUYER, chat_id=chat_id,
                duration_seconds=7 * 86400,
                target={"chat_id": chat_id, "text": text})
            order = result.order
            order = stack.orders.start_execution(
                order.order_id, expected_version=order.version,
                idempotency_key=f"exec:{order.order_id}", now=NOW)
            return stack.orders.mark_delivered(
                order.order_id, expected_version=order.version,
                idempotency_key=f"deliver:{order.order_id}",
                execution_ref=f"directive:{order.order_id}", now=NOW)

        order1 = await _deliver(CHAT, "Пират")
        order2 = await _deliver(CHAT - 1, "Космонавт")
        view = panel.active_view(
            [order1, order2], now=NOW,
            stoppable_order_ids={order1.order_id, order2.order_id},
            chat_id=CHAT, limit=8)
        text = panel.plain_text(view.text)
        assert text.count("Пират") >= 1
        assert text.count("Космонавт") >= 1
        # One absolute deadline + one remaining countdown per obligation.
        assert text.count("действует до") == 2
        assert text.count("осталось") == 2
        assert " — до " not in text
        labels = [button.text for row in view.rows for button in row]
        assert len(labels) == 2
        assert len(set(labels)) == 2
        assert all("Пират" in item or "Космонавт" in item for item in labels)
    finally:
        if hasattr(store, "close"):
            store.close()


def test_order_detail_is_category_aware_for_task_moderation_and_vote():
    from types import SimpleNamespace
    task = SimpleNamespace(
        product_key=ProductKey.TASK,
        quote=SimpleNamespace(terms={
            "target": {"text": "Отвечать Лехе на латинском"}}))
    assert panel.order_detail(task) == "Отвечать Лехе на латинском"
    moderation = SimpleNamespace(
        product_key=ProductKey.MODERATION,
        quote=SimpleNamespace(terms={
            "params": {"action": "mute", "target_label": "Славик"}}))
    detail = panel.order_detail(moderation)
    assert detail == "мут — Славик"
    assert " для " not in detail
    vote = SimpleNamespace(
        product_key=ProductKey.PERSONALITY_VOTE,
        quote=SimpleNamespace(terms={
            "params": {"proposal": "Мудрый библиотекарь"}}))
    assert panel.order_detail(vote) == "Мудрый библиотекарь"


@pytest.mark.asyncio
async def test_web_shop_payloads_expose_ux_metadata_and_active_detail(
        tmp_path):
    from web.api.shop import _order_payload, _product_payload
    from tests.test_shop_panel import FakeEffect

    catalog = ShopCatalog(settings=MappingSettings(settings_values()))
    product = _product_payload(
        catalog.effective(ProductKey.PERSONALITY), CHAT)
    spec = PRODUCT_SPECS[ProductKey.PERSONALITY]
    assert product["explainer"] == spec.explainer
    assert product["how_to"] == spec.how_to
    assert product["examples"] == list(spec.examples)

    values = settings_values()
    values["shop.products.personality.tiers"] = [{
        "duration_seconds": 30 * 86400, "price_xtr": 0, "label": "30 дней"}]
    stack, store, clock = _clocked_stack(tmp_path, values=values)
    try:
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            duration_seconds=30 * 86400,
            target={"chat_id": CHAT, "text": "Пират"})
        order = stack.orders.start_execution(
            result.order.order_id, expected_version=result.order.version,
            idempotency_key="web-exec", now=NOW)
        order = stack.orders.mark_delivered(
            order.order_id, expected_version=order.version,
            idempotency_key="web-deliver",
            execution_ref=f"directive:{order.order_id}", now=NOW)
        personality_effect_module.set_default_effect(FakeEffect(live=True))
        payload = await _order_payload(stack.service, order, viewer_id=BUYER)
        assert payload["detail"] == "Пират"
        assert payload["active"] is True
        assert payload["active_state"] == "active"
        assert payload["active_until"]
        assert payload["indefinite"] is False

        personality_effect_module.set_default_effect(FakeEffect(live=False))
        stopped = await _order_payload(stack.service, order, viewer_id=BUYER)
        assert stopped["active"] is False
        assert stopped["active_state"] == "inactive"
    finally:
        if hasattr(store, "close"):
            store.close()


@pytest.mark.asyncio
async def test_active_and_main_show_chat_scope_for_duplicate_personalities(
        tmp_path):
    from tests.test_shop_panel import FakeEffect

    values = settings_values()
    values["shop.products.personality.tiers"] = [{
        "duration_seconds": 7 * 86400, "price_xtr": 0, "label": "7 дней"}]
    stack, store, clock = _clocked_stack(tmp_path, values=values)
    second_chat = CHAT - 1
    try:
        async def _deliver(chat_id, text="Пират"):
            result = await stack.service.start_purchase(
                ProductKey.PERSONALITY, user_id=BUYER, chat_id=chat_id,
                duration_seconds=7 * 86400,
                target={"chat_id": chat_id, "text": text})
            order = stack.orders.start_execution(
                result.order.order_id, expected_version=result.order.version,
                idempotency_key=f"exec:{result.order.order_id}", now=NOW)
            return stack.orders.mark_delivered(
                order.order_id, expected_version=order.version,
                idempotency_key=f"deliver:{order.order_id}",
                execution_ref=f"directive:{order.order_id}", now=NOW)

        order1 = await _deliver(CHAT)
        order2 = await _deliver(second_chat)
        titles = {
            CHAT: "Очень длинное название чата — Альфа",
            second_chat: "Очень длинное название чата — Бета",
        }

        async def _get_chat(chat_id):
            return SimpleNamespace(
                id=int(chat_id), type="supergroup",
                title=titles.get(int(chat_id), "Тестовая"))

        stack.bot.get_chat = _get_chat
        personality_effect_module.set_default_effect(FakeEffect(live=True))

        callback = FakeCallback("sp:active", user_id=BUYER, chat_id=BUYER,
                                bot=stack.bot)
        await panel_handler.shop_panel_callback(callback)
        private = stack.bot.sent[-1]
        text = private["text"]
        assert text.count("Пират") == 2
        assert "Альфа" in text and "Бета" in text
        buttons = [button for row in private["reply_markup"].inline_keyboard
                   for button in row]
        labels = [button.text for button in buttons]
        assert len(labels) == 2 and len(set(labels)) == 2
        assert all(len(label) <= 64 for label in labels), labels
        assert any("Альфа" in label for label in labels)
        assert any("Бета" in label for label in labels)
        data = {button.callback_data for button in buttons
                if button.callback_data}
        assert {f"sp:oc:{order1.order_id}",
                f"sp:oc:{order2.order_id}"} <= data

        # The shared main menu shows only the active obligations of this chat
        # in a compact block (no other chat or redundant chat title).
        message = FakeMessage("/shop", bot=stack.bot, chat_id=CHAT)
        await panel_handler.shop_panel_command(message)
        home_text = message.answers[-1][0]
        assert "⚡ <b>Активные услуги чата</b>" in home_text
        assert home_text.count("Пират") == 1
        assert "Бета" not in home_text
        assert "чат: " not in home_text
    finally:
        if hasattr(store, "close"):
            store.close()


@pytest.mark.asyncio
async def test_active_surface_excludes_replaced_obligation_but_purchases_keeps_label(
        tmp_path):
    values = settings_values()
    values["shop.products.personality.tiers"] = [{
        "duration_seconds": 7 * 86400, "price_xtr": 0, "label": "7 дней"}]
    stack, store, clock = _clocked_stack(tmp_path, values=values)
    try:
        async def _deliver(text):
            result = await stack.service.start_purchase(
                ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
                duration_seconds=7 * 86400,
                target={"chat_id": CHAT, "text": text}, now=NOW)
            order = stack.orders.start_execution(
                result.order.order_id, expected_version=result.order.version,
                idempotency_key=f"exec:{result.order.order_id}", now=NOW)
            return stack.orders.mark_delivered(
                order.order_id, expected_version=order.version,
                idempotency_key=f"deliver:{order.order_id}",
                execution_ref=f"directive:{order.order_id}", now=NOW)

        current = await _deliver("Новый капитан")
        old = await _deliver("Старый сторож")
        original_reader = getattr(
            stack.store, "replacements_for_replaced", None)
        stack.store.replacements_for_replaced = lambda order_id: (
            (SimpleNamespace(state="applied",
                             created_at=int(NOW.timestamp())),)
            if str(order_id) == str(old.order_id)
            else (original_reader(order_id)
                  if callable(original_reader) else ()))
        personality_effect_module.set_default_effect(FakeEffect(live=True))

        active_cb = FakeCallback(
            "sp:active", user_id=BUYER, chat_id=BUYER, bot=stack.bot)
        await panel_handler.shop_panel_callback(active_cb)
        active_text = stack.bot.sent[-1]["text"]
        assert current.order_id in active_text or "Новый капитан" in active_text
        assert "Старый сторож" not in active_text

        mine_cb = FakeCallback(
            "sp:mine", user_id=BUYER, chat_id=CHAT, bot=stack.bot)
        await panel_handler.shop_panel_callback(mine_cb)
        mine_text = stack.bot.sent[-1]["text"]
        assert "Старый сторож" in mine_text
        assert "Заменена новой услугой" in mine_text
    finally:
        if hasattr(store, "close"):
            store.close()


@pytest.mark.asyncio
async def test_purchases_and_status_card_share_chat_timezone_and_detail(
        tmp_path, monkeypatch):
    from tests.test_shop_panel import FakeEffect

    values = settings_values()
    values["shop.products.personality.tiers"] = [{
        "duration_seconds": 30 * 86400, "price_xtr": 0, "label": "30 дней"}]
    stack, store, clock = _clocked_stack(tmp_path, values=values)
    try:
        result = await stack.service.start_purchase(
            ProductKey.PERSONALITY, user_id=BUYER, chat_id=CHAT,
            duration_seconds=30 * 86400,
            target={"chat_id": CHAT, "text": "Пират"})
        order = stack.orders.start_execution(
            result.order.order_id, expected_version=result.order.version,
            idempotency_key="tz-exec", now=NOW)
        order = stack.orders.mark_delivered(
            order.order_id, expected_version=order.version,
            idempotency_key="tz-deliver",
            execution_ref=f"directive:{order.order_id}", now=NOW)
        personality_effect_module.set_default_effect(FakeEffect(live=True))
        monkeypatch.setattr(
            "services.chat_clock.resolve_chat_timezone_sync",
            lambda chat_id: (("Asia/Yekaterinburg", "chat", "")
                             if int(chat_id) == CHAT
                             else ("UTC", "utc_fallback", "")))
        labels = {CHAT: "Тестовая"}

        active = panel.active_view(
            [order], now=NOW, stoppable_order_ids={order.order_id},
            chat_id=CHAT, chat_labels=labels)
        purchases = panel.purchases_text(
            [order], chat_id=CHAT, chat_labels=labels, now=NOW)
        card = panel.order_card_view(order, chat_id=CHAT, now=NOW)
        # 2027-01-01 12:00 UTC -> 17:00 in Asia/Yekaterinburg (+05:00).
        for text in (active.text, purchases, card.text):
            assert "01.01 17:00" in text, text
            assert "01.01 12:00" not in text, text
        # All surfaces render from the same canonical moment: once that
        # moment passes the quote end, purchases and the card both show the
        # honest completed state instead of an expired "active" label.
        later = NOW + timedelta(days=60)
        assert "Выполнено" in panel.purchases_text(
            [order], chat_id=CHAT, chat_labels=labels, now=later)
        assert "Выполнено" in panel.order_card_view(
            order, chat_id=CHAT, now=later).text

        callback_mine = FakeCallback("sp:mine", chat_id=CHAT, bot=stack.bot)
        await panel_handler.shop_panel_callback(callback_mine)
        mine = stack.bot.sent[-1]["text"]
        assert "Пират" in mine
        assert "чат: Тестовая" in mine
        assert "01.01 17:00" in mine

        callback_status = FakeCallback(
            f"sp:st:{order.order_id}", user_id=BUYER, chat_id=CHAT,
            bot=stack.bot)
        await panel_handler.shop_panel_callback(callback_status)
        status_alert = callback_status.answers[-1]["text"]
        assert "01.01 17:00" in status_alert
        assert "01.01 12:00" not in status_alert
    finally:
        if hasattr(store, "close"):
            store.close()


def test_vote_active_obligation_uses_real_closes_at_not_role_ttl():
    created = int(NOW.timestamp())
    closes = created + 600
    record = SimpleNamespace(
        vote_id="vote-1", order_id="order-1", kind="personality_vote",
        state="open", chat_id=CHAT, buyer_user_id=BUYER,
        proposal_text="Пират", intent={}, closes_at=closes,
        created_at=created)
    state = panel.live_state([], votes=[record], now=NOW)
    assert len(state.in_process) == 1
    assert int(state.in_process[0].until.timestamp()) == closes
    home = panel.plain_text(panel.home_view(
        [], live=state, now=NOW, chat_id=CHAT).text)
    assert "10 мин" in home
