"""Audit-390 corrective: public vote opening carries initiator + source topic.

Natural group entry (plain text with an @username, no reply and no /shop)
goes through the real Dispatcher, Direct Chat L1, intake, checkout, worker,
vote lifecycle and effect executor.  Only Telegram transport and the frozen
semantic LLM payload are simulated.

The audit requires the existing public opening block to name the concrete
initiator, the source forum topic to reach poll/terms/result, the observer
view (no personal window) to show initiator/target/action/votes/factual
result including rejection and execution failure, personal controls/payment
to stay with the initiator, and replay/retry to avoid duplicate openings,
results or effects.
"""
from __future__ import annotations

import json

import pytest

from services import shop_moderation_intent as mi
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_orders import FinancialState, OrderStatus
from tests.support import virtual_semantic as vs
from tests.support import vote_simulation as sim
from tests.support.virtual_telegram_sim import (
    DEFAULT_CHAT,
    VirtualParticipant,
    latest_vote,
)

INITIATOR = 500
TARGET = 101
OBSERVER = 777
VOTER_A = 702
VOTER_B = 703
OWNER = 9001
TOPIC = 7


class _ScriptedModel:
    """Frozen external LLM payload for the natural moderation request."""

    def __init__(self) -> None:
        self.calls: list[str] = []

    async def generate(self, messages, temperature=None, chat_id=None,
                       module=None, step=None, correlation_id=None, **kwargs):
        self.calls.append(str(step or ""))
        if step != "l1_planner":
            return ""
        return json.dumps({
            "action": "reply", "reaction": None, "response_act": "answer",
            "extent": "auto", "tone": "inherit",
            "emotional_mirroring": "none", "structure": "chat",
            "delivery_hint": "plain", "tool_policy": "none",
            "capabilities_needed": [], "needs_clarification": False,
            "clarification_target": None, "confidence": 0.9,
            "request_kind": "managed_service", "service_id": "moderation",
            "service_params": {"description": "", "duration_seconds": 600},
        })

    async def generate_background(self, messages, *, purpose, deadline=None,
                                  max_attempts=None, **kwargs):
        return json.dumps({
            "capability": "kick", "target_username": "u101",
            "needs_clarification": False,
        }, ensure_ascii=False)


def _participants() -> list[VirtualParticipant]:
    return [
        VirtualParticipant(user_id=INITIATOR, role="member",
                           first_name="Иван", username="ivan500"),
        VirtualParticipant(user_id=TARGET, role="member",
                           first_name="Test1", username="u101"),
        VirtualParticipant(user_id=OBSERVER, role="member",
                           first_name="Наблюдатель", username="observer"),
        VirtualParticipant(user_id=VOTER_A, role="member",
                           first_name="Голосующий", username="u702"),
        VirtualParticipant(user_id=VOTER_B, role="member",
                           first_name="Голосующий2", username="u703"),
        VirtualParticipant(user_id=OWNER, role="owner",
                           first_name="Владелец", username="owner"),
    ]


async def _semantic_stack(tmp_path, *, price: int = 0) -> vs.SemanticStack:
    return await vs.build_semantic_stack(
        tmp_path, participants=_participants(),
        llm=_ScriptedModel(), price=int(price), outcome_notifier=None)


def _ephemeral_for(stack: vs.SemanticStack, user_id: int) -> list[dict]:
    return [item for item in stack.stack.session.ephemeral_messages
            if int(item.get("receiver_user_id") or 0) == int(user_id)]


def _public_messages(stack: vs.SemanticStack) -> list[dict]:
    return [item for item in stack.stack.session.messages
            if int(item.get("chat_id") or 0) == int(DEFAULT_CHAT)]


def _confirm_data(card: dict) -> str:
    for row in card["reply_markup"].inline_keyboard:
        for button in row:
            if str(button.callback_data or "").startswith("sp:ic:"):
                return str(button.callback_data)
    raise AssertionError("confirmation button not found")


async def _open_natural_kick(
        stack: vs.SemanticStack, *, phrase: str = "Бот, кикни @u101"
) -> tuple[object, object]:
    """Plain natural group message with @username -> preview -> confirm."""
    await stack.send_text(INITIATOR, phrase, thread_id=TOPIC)

    cards = _ephemeral_for(stack, INITIATOR)
    assert len(cards) == 1
    card = cards[0]
    assert int(card["chat_id"]) == int(DEFAULT_CHAT)
    assert int(card.get("message_thread_id") or 0) == TOPIC
    assert "Кикнуть @u101?" in card["text"]
    # Ordinary observer has no personal window; admin copies carry no buttons.
    assert _ephemeral_for(stack, OBSERVER) == []
    for item in stack.stack.session.ephemeral_messages:
        if int(item.get("receiver_user_id") or 0) != INITIATOR:
            assert item.get("reply_markup") is None
    assert _public_messages(stack) == []
    assert stack.stack.session.invoices == []

    confirm = _confirm_data(card)
    # A foreign participant cannot confirm/charge the initiator's card.
    await stack.click(OBSERVER, confirm, message_id=0)
    assert stack.stack.orders.store.list_by_user(INITIATOR) == []
    assert stack.stack.session.invoices == []

    await stack.click(INITIATOR, confirm, message_id=0)
    # Replaying the confirmation callback must not create a second order.
    await stack.click(INITIATOR, confirm, message_id=0)
    orders = stack.stack.orders.store.list_by_user(INITIATOR)
    assert len(orders) == 1
    order = orders[0]
    params = (order.quote.terms.get("params")
              if order.quote is not None else {}) or {}
    assert int(params.get("thread_id") or 0) == TOPIC
    assert stack.stack.session.invoices == []

    await stack.stack.run_shop_worker()
    vote = latest_vote(stack.stack, order.order_id)
    assert vote.state == votes.VOTE_OPEN
    assert int(vote.intent.get("thread_id") or 0) == TOPIC
    assert int(vote.intent.get("initiator_user_id") or 0) == INITIATOR

    requests = stack.stack.session.poll_requests
    assert len(requests) == 1
    assert int(requests[0].get("message_thread_id") or 0) == TOPIC
    assert int(stack.stack.session.polls[vote.poll_id].get(
        "message_thread_id") or 0) == TOPIC
    assert "Кикнуть Test1?" in requests[0]["question"]

    opening = _public_messages(stack)
    assert len(opening) == 1
    assert int(opening[0].get("message_thread_id") or 0) == TOPIC
    assert f"Инициатор: Иван (#{INITIATOR})" in opening[0]["text"]
    # No second public notification was added for initiator/topic.
    assert sum("Инициатор:" in str(item["text"]) for item in opening) == 1

    # Replaying the shop worker keeps exactly one opening/poll.
    await stack.stack.run_shop_worker()
    assert len(stack.stack.session.poll_requests) == 1
    assert len(_public_messages(stack)) == 1
    return order, vote


async def _finalize_vote(stack: vs.SemanticStack, vote_id: str):
    stack.stack.advance(3601)
    await stack.stack.run_vote_worker()
    return stack.stack.vote_store.get(vote_id)


def _result_messages(stack: vs.SemanticStack) -> list[dict]:
    return [item for item in _public_messages(stack)
            if int(item.get("message_thread_id") or 0) == TOPIC
            and ("Голосование прошло" in str(item.get("text") or "")
                 or "Голосование не прошло" in str(item.get("text") or ""))]


@pytest.mark.asyncio
async def test_natural_group_kick_opens_with_initiator_and_topic_approved(
        tmp_path):
    stack = await _semantic_stack(tmp_path)
    try:
        assert stack.stack.outcome_notifier is None
        order, vote = await _open_natural_kick(stack)

        await stack.stack.cast(vote.vote_id, VOTER_A, votes.OPTION_YES)
        await stack.stack.cast(vote.vote_id, VOTER_B, votes.OPTION_YES)
        final = await _finalize_vote(stack, vote.vote_id)

        # Durable vote result/effect state is the source of truth.
        assert final.state == votes.VOTE_EXECUTED
        assert final.result["approved"] is True
        assert final.result["yes"] == 2 and final.result["no"] == 0
        assert final.result["effect_state"] == "applied"
        assert final.result["effect_capability"] == "kick"
        assert [int(item["user_id"])
                for item in stack.stack.session.banned] == [TARGET]
        fresh_order = stack.stack.orders.store.get(order.order_id)
        assert fresh_order.status is OrderStatus.DELIVERED
        assert fresh_order.financial_state is FinancialState.ZERO_PRICE
        assert stack.stack.session.invoices == []

        results = _result_messages(stack)
        assert len(results) == 1
        text = str(results[0]["text"])
        for expected in ("Голосование прошло: 2 за, 0 против",
                         f"Иван (#{INITIATOR})", f"Test1 (#{TARGET})",
                         "Кик", "Действие выполнено"):
            assert expected in text
        # Observer view: public group/topic only, no personal window or
        # payment/menu leak; the result is the only remaining public post.
        public = _public_messages(stack)
        assert len(public) == 1
        assert all(int(item.get("message_thread_id") or 0) == TOPIC
                   for item in public)
        assert all(int(item["chat_id"]) == int(DEFAULT_CHAT)
                   for item in public)
        for item in public:
            lowered = str(item["text"])
            for leak in ("Оплатить", "★", "sp:", "Начать голосование"):
                assert leak not in lowered
        assert _ephemeral_for(stack, OBSERVER) == []
        assert all(int(item.get("message_thread_id") or 0) == TOPIC
                   for item in _ephemeral_for(stack, INITIATOR))

        # Replay worker/executor after terminal state: no duplicate result,
        # opening, kick or unban.
        await stack.stack.run_vote_worker()
        await stack.stack.run_shop_worker()
        assert len(_result_messages(stack)) == 1
        assert len(stack.stack.session.poll_requests) == 1
        assert len([item for item in stack.stack.session.banned
                    if int(item["user_id"]) == TARGET]) == 1
        assert len([item for item in stack.stack.session.unbanned
                    if int(item["user_id"]) == TARGET]) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_natural_group_kick_rejection_is_public_and_factual(tmp_path):
    stack = await _semantic_stack(tmp_path)
    try:
        order, vote = await _open_natural_kick(stack)
        for voter in (VOTER_A, VOTER_B):
            await stack.stack.cast(vote.vote_id, voter, votes.OPTION_NO)
        final = await _finalize_vote(stack, vote.vote_id)

        assert final.state == votes.VOTE_REJECTED
        assert final.result["approved"] is False
        assert final.result["yes"] == 0 and final.result["no"] == 2
        assert stack.stack.lifecycle._effect_state(final) == "not_applied"
        assert stack.stack.session.banned == []
        assert stack.stack.orders.store.get(order.order_id).status \
            is OrderStatus.CANCELLED

        results = _result_messages(stack)
        assert len(results) == 1
        text = str(results[0]["text"])
        for expected in ("Голосование не прошло: 0 за, 2 против",
                         "Действие не выполнено",
                         f"Иван (#{INITIATOR})", f"Test1 (#{TARGET})",
                         "Кик"):
            assert expected in text
        assert stack.stack.session.invoices == []
        assert len(_public_messages(stack)) == 1
        await stack.stack.run_vote_worker()
        assert len(_result_messages(stack)) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_natural_group_kick_execution_failure_is_public_and_factual(
        tmp_path):
    stack = await _semantic_stack(tmp_path)
    try:
        order, vote = await _open_natural_kick(stack)
        # The bot loses the right after publication; the approved vote cannot
        # be applied and the group must see the factual failure.
        stack.stack.session.bot_can_restrict = False
        await stack.stack.cast(vote.vote_id, VOTER_A, votes.OPTION_YES)
        await stack.stack.cast(vote.vote_id, VOTER_B, votes.OPTION_YES)
        final = await _finalize_vote(stack, vote.vote_id)

        assert final.state == votes.VOTE_FAILED
        assert final.result.get("approved") is True
        assert "bot_cannot_restrict" in str(final.failure_reason or "")
        assert stack.stack.lifecycle._effect_state(final) == "not_applied"
        assert stack.stack.session.banned == []
        assert stack.stack.session.unbanned == []
        assert stack.stack.orders.store.get(order.order_id).status \
            is OrderStatus.CANCELLED

        results = _result_messages(stack)
        assert len(results) == 1
        text = str(results[0]["text"])
        for expected in ("Голосование прошло: 2 за, 0 против",
                         "Действие не применено",
                         f"Иван (#{INITIATOR})", f"Test1 (#{TARGET})",
                         "Кик"):
            assert expected in text
        await stack.stack.run_vote_worker()
        assert len(_result_messages(stack)) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_natural_paid_preview_keeps_payment_with_initiator(tmp_path):
    stack = await _semantic_stack(tmp_path, price=1)
    try:
        await stack.send_text(INITIATOR, "Бот, кикни @u101", thread_id=TOPIC)
        cards = _ephemeral_for(stack, INITIATOR)
        assert len(cards) == 1
        card = cards[0]
        assert int(card.get("message_thread_id") or 0) == TOPIC
        labels = [button.text for row in card["reply_markup"].inline_keyboard
                  for button in row]
        assert "Оплатить 1 ★" in labels
        assert _ephemeral_for(stack, OBSERVER) == []
        assert _public_messages(stack) == []
        assert stack.stack.session.invoices == []

        await stack.click(INITIATOR, _confirm_data(card), message_id=0)
        orders = stack.stack.orders.store.list_by_user(INITIATOR)
        assert len(orders) == 1
        order = orders[0]
        assert order.status is OrderStatus.AWAITING_PAYMENT
        params = (order.quote.terms.get("params")
                  if order.quote is not None else {}) or {}
        assert int(params.get("thread_id") or 0) == TOPIC
        # The payment surface is the initiator's private chat (technical DM),
        # never the public group or another participant.
        invoices = stack.stack.session.invoices
        assert len(invoices) == 1
        assert int(invoices[0]["chat_id"]) == INITIATOR
        assert _public_messages(stack) == []
        assert _ephemeral_for(stack, OBSERVER) == []
        assert any("Ожидаю оплату в личном чате с ботом" in str(item["text"])
                   and int(item.get("message_thread_id") or 0) == TOPIC
                   for item in _ephemeral_for(stack, INITIATOR))
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_public_result_reply_lost_keeps_source_topic(
        tmp_path, monkeypatch):
    stack = await _semantic_stack(tmp_path)
    try:
        _, vote = await _open_natural_kick(stack)
        original_send = stack.stack.bot.send_message
        calls: list[dict] = []
        failed = False

        async def flaky_send(**kwargs):
            nonlocal failed
            calls.append(dict(kwargs))
            if kwargs.get("reply_to_message_id") and not failed:
                failed = True
                raise RuntimeError("simulated removed reply target")
            return await original_send(**kwargs)

        monkeypatch.setattr(stack.stack.bot, "send_message", flaky_send)
        await stack.stack.cast(vote.vote_id, VOTER_A, votes.OPTION_YES)
        await stack.stack.cast(vote.vote_id, VOTER_B, votes.OPTION_YES)
        final = await _finalize_vote(stack, vote.vote_id)

        assert failed is True
        assert final.state == votes.VOTE_EXECUTED
        assert final.result["effect_state"] == "applied"
        assert len(calls) >= 2
        assert calls[0].get("reply_to_message_id") == int(vote.message_id)
        assert int(calls[0].get("message_thread_id") or 0) == TOPIC
        assert "reply_to_message_id" not in calls[1]
        assert int(calls[1].get("message_thread_id") or 0) == TOPIC
        results = _result_messages(stack)
        assert len(results) == 1
        assert int(results[0].get("message_thread_id") or 0) == TOPIC
        events = [str(item.get("action") or "")
                  for item in stack.stack.vote_store.events(vote.vote_id)]
        assert "public_result_reply_lost" in events
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_personality_vote_keeps_topic_and_owner_confirmation_contract(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, price=0, member_count=6, owner_id=OWNER,
        members={INITIATOR: "member", TARGET: "member",
                 VOTER_A: "member", VOTER_B: "member"})
    try:
        order = await sim.purchase(
            stack, ProductKey.PERSONALITY_VOTE, buyer=INITIATOR,
            price=0, duration_seconds=3600,
            target={"proposal": "Новая личность",
                    "chat_id": DEFAULT_CHAT, "thread_id": 11})
        await stack.run_shop_worker()
        vote = latest_vote(stack, order.order_id)
        assert vote.state == votes.VOTE_OPEN
        assert int(vote.intent.get("thread_id") or 0) == 11
        requests = stack.session.poll_requests
        assert len(requests) == 1
        assert int(requests[0].get("message_thread_id") or 0) == 11
        opening = stack.session.messages
        assert len(opening) == 1
        assert int(opening[0].get("message_thread_id") or 0) == 11
        assert f"Инициатор: участник #{INITIATOR}" in opening[0]["text"]

        await stack.cast(vote.vote_id, VOTER_A, votes.OPTION_YES)
        await stack.cast(vote.vote_id, VOTER_B, votes.OPTION_YES)
        stack.advance(3601)
        await stack.run_vote_worker()
        final = stack.vote_store.get(vote.vote_id)
        assert final.state == votes.VOTE_EXECUTED
        results = [item for item in stack.session.messages
                   if "Новая личность применена" in str(item.get("text") or "")]
        assert len(results) == 1
        assert int(results[0].get("message_thread_id") or 0) == 11
        assert f"участник #{INITIATOR}" in results[0]["text"]
    finally:
        await stack.close()

    # Existing owner-confirmation contract stays valid when initiator is
    # omitted; when provided, the name is added to the same existing block.
    draft = mi.IntentDraft(capability=mi.CAP_MUTE, target_user_id=TARGET,
                           target_label="Test1", duration_seconds=600)
    without = mi.build_owner_confirmation_text(
        draft, price_text="Бесплатно", free=True, initiator_is_owner=False)
    with_initiator = mi.build_owner_confirmation_text(
        draft, price_text="Бесплатно", free=True,
        initiator_is_owner=False, initiator=f"Иван (#{INITIATOR})")
    assert "Инициатор" not in without
    assert f"Инициатор: Иван (#{INITIATOR})" in with_initiator
    assert "Предложение действия" in without
    assert "Предложение действия" in with_initiator
