"""Combined P0 integration 2.58.386: group delivery + unified free pricing.

Focused cross-area probes on the integrated branch.  The only simulated parts
are Telegram/Stars transport and the frozen semantic LLM payload; handlers,
catalog, intake, orders, vote lifecycle, worker and delivery code are real.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone

import pytest
from aiogram import Dispatcher
from aiogram.types import Chat, Message, Update, User

from handlers import shop as shop_handler
from handlers import shop_panel as panel_handler
from handlers import shop_votes as shop_votes_handler
from services import shop_panel as panel
from services import shop_vote_lifecycle as lifecycle_module
from services import shop_votes as votes
from services.shop_catalog import MappingSettings, ProductKey, ShopCatalog
from services.shop_execution import ShopEffectRegistry
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_votes import ShopVoteStore
from tests.test_p0_free_pricing_2026_12_24 import (
    CHAT,
    KICK_INTENT,
    MEMBER,
    TARGET,
    _FreshRestrictionPort,
    _FrozenIntentLLM,
    _RoleAccess,
    _catalog,
)
from tests.test_p0_group_delivery_2026_12_24 import (
    TOPIC,
    _ephemeral_rows,
    _private_rows,
    _public_rows,
)
from tests.test_shop_panel import (
    BUYER, FakeCallback, FakeLLM, FakeMessage, add_effect, make_stack,
)
from tests.test_shop_private_windows_2026_12_23 import RecordingAdminBot
from tests.support.vote_simulation import build_stack, latest_vote


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    shop_handler.setup_shop(None)
    policy = votes.VotePolicy(poll_seconds=600, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda *a, **k: policy)
    monkeypatch.setattr(lifecycle_module, "vote_policy",
                        lambda *a, **k: policy)
    yield
    panel_handler._panel_service = None
    panel_handler._sessions = panel.SessionStore()
    panel_handler.reset_shop_panel_state()
    shop_votes_handler.setup_shop_votes(intake=None, lifecycle=None)
    shop_handler.setup_shop(None)


@pytest.mark.asyncio
async def test_integration_group_free_kick_full_journey(tmp_path):
    """Incoming group update -> free price -> ephemeral menu -> public vote/result."""
    members = {TARGET: "member", MEMBER: "member", 7002: "member",
               7003: "member", 7004: "member"}
    stack = await build_stack(
        tmp_path, price=0, member_count=6, members=members,
        catalog=_catalog({}), access_port=_RoleAccess({MEMBER: {}}))
    try:
        stack.service.context_provider._moderation_state_port = \
            _FreshRestrictionPort()
        intake = ShopModerationIntake(
            store=stack.vote_store, service=stack.service,
            llm=_FrozenIntentLLM(KICK_INTENT), db=stack.db,
            now_fn=lambda: stack.clock["now"])
        panel_handler.setup_shop_panel(stack.service)
        shop_handler.setup_shop(stack.service)
        shop_votes_handler.setup_shop_votes(
            intake=intake, lifecycle=stack.lifecycle)
        shop_handler.shop_router._parent_router = None
        dispatcher = Dispatcher()
        dispatcher.include_router(shop_handler.shop_router)

        now = datetime.fromtimestamp(stack.clock["now"], tz=timezone.utc)
        target_msg = Message(
            message_id=77, date=now,
            chat=Chat(id=CHAT, type="supergroup", title="Тестовая"),
            from_user=User(id=TARGET, is_bot=False, first_name="U5005",
                           username="u5005"),
            text="target")
        incoming = Message(
            message_id=601, date=now,
            chat=Chat(id=CHAT, type="supergroup", title="Тестовая",
                      is_forum=True),
            from_user=User(id=MEMBER, is_bot=False, first_name="U7001"),
            message_thread_id=TOPIC, is_topic_message=True,
            text="/shop buy moderation кикни его",
            reply_to_message=target_msg)
        await dispatcher.feed_update(
            stack.bot, Update(update_id=601, message=incoming))

        ephemeral = [item for item in stack.session.ephemeral_messages
                     if int(item.get("receiver_user_id") or 0) == MEMBER]
        assert len(ephemeral) == 1
        card = ephemeral[0]
        assert int(card["chat_id"]) == CHAT
        assert int(card.get("message_thread_id") or 0) == TOPIC
        assert "Кикнуть @u5005?" in card["text"]
        assert "Бесплатно" in card["text"]
        labels = [button.text for row in card["reply_markup"].inline_keyboard
                  for button in row]
        assert labels == ["Начать голосование", "Изменить", "Отмена"]
        # No public fallback, no DM, no invoice before confirmation.
        assert stack.session.messages == []
        assert stack.session.invoices == []
        assert stack.orders.store.list_by_user(MEMBER) == []

        confirm_data = next(
            button.callback_data
            for row in card["reply_markup"].inline_keyboard
            for button in row
            if str(button.callback_data or "").startswith("shopmod:ok:"))
        cb_message = FakeMessage("", bot=stack.bot, user_id=MEMBER,
                                 chat_id=CHAT, message_id=0)
        cb_message.chat.is_forum = True
        cb_message.message_thread_id = TOPIC
        cb_message.is_topic_message = True
        callback = FakeCallback(
            confirm_data, bot=stack.bot, user_id=MEMBER, chat_id=CHAT,
            message=cb_message, register=False)
        await shop_votes_handler.shopmod_callback(callback)

        # A repeated confirmation callback must not create a second order,
        # invoice or vote for the same free request.
        replay = FakeCallback(
            confirm_data, bot=stack.bot, user_id=MEMBER, chat_id=CHAT,
            message=cb_message, register=False)
        await shop_votes_handler.shopmod_callback(replay)

        orders = stack.orders.store.list_by_user(MEMBER)
        assert len(orders) == 1
        order = orders[0]
        assert order.quote is not None
        assert order.quote.actual_price_xtr == 0
        assert order.quote.authorization_source.value == "zero_price"
        assert order.payment is None
        assert order.reservation_until is None
        assert order.financial_state.value == "zero_price"
        assert stack.session.invoices == []
        assert stack.shop_store.balance_xtr() == 0
        assert stack.shop_store.entries_for_order(order.order_id) == []
        assert all(int(item["chat_id"]) < 0
                   for item in stack.session.messages)

        await stack.run_shop_worker()
        vote = latest_vote(stack, order.order_id)
        assert vote.state == votes.VOTE_OPEN
        assert len(stack.session.polls) == 1
        public_poll = stack.session.polls[vote.poll_id]
        assert int(public_poll["chat_id"]) == CHAT
        assert "U5005" in public_poll["question"]

        await stack.cast(vote.vote_id, MEMBER, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 7002, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 7003, votes.OPTION_NO)
        stack.advance(3601)
        await stack.run_vote_worker()
        result = stack.vote_store.get(vote.vote_id)
        assert result.state == votes.VOTE_EXECUTED
        assert result.result["approved"] is True
        assert result.result["effect_capability"] == "kick"
        assert result.result["effect_state"] == "applied"
        assert [int(item["user_id"]) for item in stack.session.banned] == [
            TARGET]
        assert [int(item["user_id"]) for item in stack.session.unbanned] == [
            TARGET]
        assert stack.orders.store.get(order.order_id).status.value == "delivered"

        # Replaying the worker/update after the terminal vote must not apply
        # the kick sanction again; absence is without a lingering ban.
        await stack.run_vote_worker()
        assert [int(item["user_id"]) for item in stack.session.banned] == [
            TARGET]
        assert [int(item["user_id"]) for item in stack.session.unbanned] == [
            TARGET]
        assert sum("Голосование прошло" in str(item["text"])
                   for item in stack.session.messages) == 1
        await stack.membership_transition(TARGET, joined=True)
        rejoined = await stack.bot.get_chat_member(
            chat_id=CHAT, user_id=TARGET)
        status = getattr(rejoined, "status", "")
        assert str(getattr(status, "value", status) or "") == "member"

        # Public consequences stay public in the group; no payment/menu leak.
        public = [item for item in stack.session.messages]
        assert len(public) >= 2
        assert all(int(item["chat_id"]) == CHAT for item in public)
        result_text = next(str(item["text"]) for item in public
                           if "Голосование прошло" in str(item["text"]))
        assert "2 за, 1 против" in result_text
        assert "Действие выполнено" in result_text
        assert "Инициатор:" in result_text and "#7001" in result_text
        assert "Цель:" in result_text and "U5005" in result_text
        assert "Действие:" in result_text and "Кик" in result_text
        for item in public:
            text = str(item["text"])
            for leak in ("Оплатить", "★", "sp:c:", "Начать голосование"):
                assert leak not in text
        # Personal menus remain group/topic ephemeral, never positive-chat DM.
        assert all(int(item["chat_id"]) == CHAT
                   and int(item.get("message_thread_id") or 0) == TOPIC
                   for item in stack.session.ephemeral_messages)
    finally:
        await stack.close()


def _fallback_stack(bot):
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.enabled": True,
        "shop.moderation.actions.kick.enabled": True,
        "shop.moderation.actions.kick.price_xtr": 0,
    }))
    effects = ShopEffectRegistry()
    add_effect(effects, ProductKey.MODERATION)
    stack = make_stack(catalog=catalog, effects=effects)
    stack.bot = bot
    stack.service.bot = bot
    panel_handler.setup_shop_panel(stack.service)
    store = ShopVoteStore(":memory:")
    intake = ShopModerationIntake(
        store=store, service=stack.service,
        llm=FakeLLM(json.dumps({
            "capability": "kick", "target_ref": "reply",
            "needs_clarification": False})),
        now_fn=lambda: int(panel_handler._store_now().timestamp()))
    shop_votes_handler.setup_shop_votes(intake=intake, lifecycle=None)
    return stack, store


def _incoming_moderation_message(bot):
    target = FakeMessage("target", bot=bot, user_id=TARGET, chat_id=CHAT,
                         message_id=77)
    target.from_user.username = "u5005"
    target.from_user.first_name = "U5005"
    message = FakeMessage("/shop buy moderation кикни его", bot=bot,
                          user_id=BUYER, chat_id=CHAT, message_id=601,
                          reply_to_message=target)
    message.chat.is_forum = True
    message.message_thread_id = TOPIC
    message.is_topic_message = True
    return message


@pytest.mark.asyncio
async def test_integration_fallback_only_on_technical_impossibility():
    # Group ephemeral transport is technically unavailable: personal menu may
    # fall back to DM; public group remains empty.  The bot keeps executor
    # rights so pricing/availability are genuinely reached.
    bot = RecordingAdminBot(bot_admin=True, fail_private=False)
    bot.supports_ephemeral = False
    stack, store = _fallback_stack(bot)
    try:
        handled = await shop_votes_handler.handle_shop_command(
            _incoming_moderation_message(bot), ["модерация", "кикни его"])
        assert handled is True
        private = _private_rows(bot)
        assert len(private) == 1 and int(private[0]["chat_id"]) == BUYER
        assert "Бесплатно" in private[0]["text"]
        assert _ephemeral_rows(bot) == []
        assert _public_rows(bot) == []
    finally:
        store.close()
        panel_handler.reset_shop_panel_state()
        panel_handler._sessions = panel.SessionStore()

    # Group ephemeral and DM both technically fail: exactly one neutral public
    # reply in the source group/topic; no price, target, personal menu or
    # payment data leaks publicly.
    bot2 = RecordingAdminBot(bot_admin=True, fail_private=True)
    bot2.supports_ephemeral = False
    stack2, store2 = _fallback_stack(bot2)
    try:
        handled = await shop_votes_handler.handle_shop_command(
            _incoming_moderation_message(bot2), ["модерация", "кикни его"])
        assert handled is True
        assert _private_rows(bot2) == []
        assert _ephemeral_rows(bot2) == []
        public = _public_rows(bot2)
        assert len(public) == 1
        hint = public[0]
        assert int(hint["chat_id"]) == CHAT
        assert int(hint.get("message_thread_id") or 0) == TOPIC
        assert int(hint.get("reply_to_message_id") or 0) == 601
        assert "Не получилось открыть меню здесь" in hint["text"]
        for leak in ("Бесплатно", "Кик", "U5005", "u5005", "★",
                     "Оплатить", "заказ", "sp:c:"):
            assert leak not in hint["text"]
        buttons = [button for row in hint["reply_markup"].inline_keyboard
                   for button in row]
        assert [button.text for button in buttons] == ["Открыть меню"]
        # Without ephemeral capability the retry is a safe common deep link
        # with no personal session token; no personal callback is exposed.
        assert buttons[0].callback_data is None
        assert buttons[0].url and buttons[0].url.endswith("?start=shop")
        assert "start=shop_" not in buttons[0].url
    finally:
        store2.close()
