"""SHOP-OUTCOME-REACTION-DEDUPE-01 — one reaction per user-facing stage.

Defect (2.58.339): a moderation order with an immediate vote produced two
near-identical comments: the checkout ``purchased`` line and the preliminary
``started`` line at the EXECUTING transition.  The real user-facing launch
stage is the successful native poll publication, and that stage owns exactly
one in-character line.

Facts: the purchased term is not the voting timer.  A one-shot exclusion has no
effect duration; the poll timer is a separate server fact.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from services import shop_outcome_reaction as reaction
from services import shop_votes as votes
from services.shop_catalog import (
    AuthorizationSource,
    ProductKey,
    ProductScope,
)
from services.shop_orders import (
    FinancialState,
    Order,
    OrderStatus,
    PaymentRecord,
    Quote,
)
from tests.support.vote_simulation import (
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    build_stack,
    latest_vote,
    moderation_target,
    publish_via_worker,
    purchase,
    restart,
)

NOW = datetime(2026, 12, 9, 20, 20, tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Facts contract
# ---------------------------------------------------------------------------
def _quote(product: ProductKey, *, price: int = 0, duration: int = 0,
           tier_label: str | None = None, terms=None) -> Quote:
    return Quote(
        quote_id="q1", revision=1, product_key=product,
        scope=ProductScope.CHAT, chat_id=100, origin_chat_id=100,
        duration_seconds=duration, directives=(), list_price_xtr=price,
        actual_price_xtr=price, currency="XTR",
        authorization_source=(AuthorizationSource.STARS if price
                              else AuthorizationSource.ZERO_PRICE),
        pricing_revision="r1", nonce="n1", terms=dict(terms or {}),
        frozen_at=NOW, tier_label=tier_label)


def _moderation_order(*, capability: str, action_duration: int | None,
                      vote_seconds: int, status=OrderStatus.EXECUTING,
                      price: int = 0,
                      payment: PaymentRecord | None = None,
                      indefinite: bool = False,
                      target_label: str = "Участник") -> Order:
    from services import shop_vote_conditions as conditions

    params: dict = {
        "capability": capability,
        "target_user_id": 5005,
        "target_label": target_label,
        "target_username": "target",
    }
    if indefinite:
        params["indefinite"] = True
    elif action_duration is not None:
        params["duration_seconds"] = int(action_duration)
    snapshot = conditions.build_deterministic_document(
        capability=capability,
        duration_seconds=action_duration,
        target_scope="member",
        target_user_id=5005,
        target_username="target",
        target_label=target_label,
        initiator_user_id=7001,
        revision=1,
        decision_mode=votes.DECISION_POLL,
        poll_duration_seconds=int(vote_seconds),
        indefinite=indefinite,
    )
    terms = {
        "params": params,
        "vote_policy_snapshot": snapshot,
    }
    return Order(
        order_id="ord-mod", product_key=ProductKey.MODERATION,
        buyer_user_id=7001, chat_id=100, origin_chat_id=100, status=status,
        quote=_quote(ProductKey.MODERATION, price=price,
                     duration=int(action_duration or 0),
                     tier_label="1 час" if action_duration == 3600 else None,
                     terms=terms),
        draft_revision=1, created_at=NOW, updated_at=NOW, version=2,
        financial_state=FinancialState.NONE, payment=payment)


def _paid(amount: int = 50) -> PaymentRecord:
    return PaymentRecord(
        charge_id="ch1", amount_xtr=amount, currency="XTR", payer_user_id=7001,
        payload_nonce="n1", paid_at=NOW)


def _personality_vote_order(*, duration: int = 86400,
                            tier_label: str = "24 часа",
                            vote_seconds: int = 600,
                            status=OrderStatus.EXECUTING,
                            price: int = 0) -> Order:
    from services import shop_vote_conditions as conditions

    snapshot = conditions.build_deterministic_document(
        capability="personality_change",
        duration_seconds=int(duration),
        target_scope="chat",
        target_user_id=None,
        initiator_user_id=7001,
        revision=1,
        decision_mode=votes.DECISION_POLL,
        poll_duration_seconds=int(vote_seconds),
    )
    return Order(
        order_id="ord-pv", product_key=ProductKey.PERSONALITY_VOTE,
        buyer_user_id=7001, chat_id=100, origin_chat_id=100, status=status,
        quote=_quote(ProductKey.PERSONALITY_VOTE, price=price,
                     duration=duration, tier_label=tier_label,
                     terms={"vote_policy_snapshot": snapshot}),
        draft_revision=1, created_at=NOW, updated_at=NOW, version=2,
        financial_state=FinancialState.NONE)


def test_one_time_exclusion_does_not_use_vote_time_as_effect_duration():
    order = _moderation_order(capability="kick", action_duration=None,
                              vote_seconds=3600)
    facts = reaction.facts_for_order(order, reaction.OUTCOME_STARTED)

    assert facts.action_label == "Кик"
    assert facts.one_time is True
    assert facts.action_duration_label == ""
    assert facts.duration_label == ""
    assert facts.vote_time_label == "1 ч"
    assert facts.target_label == "Участник"
    assert facts.initiator_label == "покупатель"

    payload = facts.as_payload()
    assert payload["action"] == {"name": "Кик", "one_time": True}
    assert payload["vote_time_label"] == "1 ч"
    assert "duration_label" not in payload
    assert payload["target_label"] == "Участник"
    # The specific action must not collapse into the generic product title.
    assert payload["product"]["title"] == "Управление чатом"
    assert payload["action"]["name"] != payload["product"]["title"]


def test_temporary_mute_keeps_action_duration_and_vote_time_separate():
    order = _moderation_order(capability="mute", action_duration=3600,
                              vote_seconds=600)
    facts = reaction.facts_for_order(order, reaction.OUTCOME_STARTED)

    assert facts.action_label == "Мут"
    assert facts.one_time is False
    assert facts.action_duration_label == "1 час"
    assert facts.vote_time_label == "10 мин"
    assert facts.duration_label == "1 час"
    payload = facts.as_payload()
    assert payload["action"]["duration_label"] == "1 час"
    assert payload["vote_time_label"] == "10 мин"


def test_indefinite_ban_is_not_labelled_temporary():
    order = _moderation_order(capability="ban", action_duration=None,
                              vote_seconds=21600, indefinite=True)
    facts = reaction.facts_for_order(order, reaction.OUTCOME_STARTED)
    assert facts.action_label == "Бан"
    assert facts.action_duration_label == "бессрочно"
    assert facts.one_time is False
    assert facts.vote_time_label == "6 ч"


def test_target_label_with_digits_is_not_a_numeric_claim():
    order = _moderation_order(capability="kick", action_duration=None,
                              vote_seconds=600, target_label="У5005")
    facts = reaction.facts_for_order(order, reaction.OUTCOME_STARTED)
    assert reaction.validate_reply(
        "Голосование за кик У5005 запущено.", facts) == ""
    # A standalone invented amount is still rejected.
    assert reaction.validate_reply("Списали 999 ★.", facts) == \
        "untrusted_amount"


@pytest.mark.parametrize("reply", [
    "Голосование за кик @user_5005 запущено.",
    "Голосование за кик @user-5005 запущено.",
    "Голосование за кик user_5005 запущено.",
])
def test_trusted_username_token_forms_are_not_numeric_claims(reply):
    order = _moderation_order(capability="kick", action_duration=None,
                              vote_seconds=600, target_label="user_5005")
    facts = reaction.facts_for_order(order, reaction.OUTCOME_STARTED)
    assert reaction.validate_reply(reply, facts) == ""


@pytest.mark.parametrize("reply", [
    "Списали999★.",
    "Списали 999★.",
    "Списали 999 ★.",
])
def test_fake_amount_glued_to_a_word_is_still_rejected(reply):
    order = _moderation_order(capability="kick", action_duration=None,
                              vote_seconds=600, status=OrderStatus.PAID,
                              price=50, payment=_paid(50))
    facts = reaction.facts_for_order(order, reaction.OUTCOME_STARTED)
    assert reaction.validate_reply(reply, facts) == "untrusted_amount"


@pytest.mark.parametrize("kind,status", [
    (reaction.OUTCOME_STARTED, OrderStatus.EXECUTING),
    (reaction.OUTCOME_COMPLETED, OrderStatus.DELIVERED),
])
def test_personality_vote_keeps_its_own_duration_separate_from_vote_time(
        kind, status):
    order = _personality_vote_order(status=status)
    facts = reaction.facts_for_order(order, kind)

    assert facts.action_label == "Переписать личность"
    assert facts.action_duration_label == "24 часа"
    assert facts.duration_label == "24 часа"
    assert facts.vote_time_label == "10 мин"
    assert facts.one_time is False
    payload = facts.as_payload()
    assert payload["action"] == {
        "name": "Переписать личность",
        "duration_label": "24 часа",
    }
    assert payload["vote_time_label"] == "10 мин"


def test_vote_time_numbers_are_trusted_but_not_a_money_claim():
    order = _moderation_order(capability="kick", action_duration=None,
                              vote_seconds=3600)
    facts = reaction.facts_for_order(order, reaction.OUTCOME_STARTED)
    assert reaction.validate_reply("Голосование идёт 1 ч.", facts) == ""
    # No amount was confirmed for this order, so a money claim is rejected.
    assert reaction.validate_reply("Списали 999 ★.", facts) == \
        "untrusted_amount"


# ---------------------------------------------------------------------------
# Purchase-stage suppression
# ---------------------------------------------------------------------------
class FakeLLM:
    def __init__(self, reply: str):
        self.reply = reply
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(dict(messages=messages))
        return self.reply


class FakeComposer:
    async def __call__(self, **kwargs):
        return "COMPOSED PERSONALITY SYSTEM", None


class FakeBot:
    def __init__(self):
        self.sent = []

    async def send_message(self, **kwargs):
        self.sent.append(dict(kwargs))
        return object()


def _json_reply(text: str) -> str:
    return json.dumps({"reply": text}, ensure_ascii=False)


@pytest.mark.asyncio
async def test_vote_purchase_generates_no_separate_reaction():
    order = _moderation_order(capability="kick", action_duration=None,
                              vote_seconds=3600, status=OrderStatus.PAID,
                              price=50, payment=_paid(50))
    llm = FakeLLM(_json_reply("О, бесплатно и на час."))
    bot = FakeBot()

    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())

    assert result.sent is False
    assert result.reason == "vote_stage"
    assert llm.calls == []
    assert bot.sent == []


@pytest.mark.asyncio
async def test_non_vote_purchase_still_generates_one_reaction():
    order = Order(
        order_id="ord-task", product_key=ProductKey.TASK, buyer_user_id=7001,
        chat_id=100, origin_chat_id=100, status=OrderStatus.PAID,
        quote=_quote(ProductKey.TASK, price=50, duration=3600),
        draft_revision=1, created_at=NOW, updated_at=NOW, version=2,
        financial_state=FinancialState.NONE, payment=_paid(50))
    llm = FakeLLM(_json_reply("Принял."))
    bot = FakeBot()

    result = await reaction.react_to_outcome(
        bot, order, reaction.OUTCOME_PURCHASED, llm=llm,
        composer=FakeComposer())

    assert result.sent is True
    assert len(llm.calls) == 1
    assert len(bot.sent) == 1


# ---------------------------------------------------------------------------
# Whole-stage simulation: one generation on actual poll publication
# ---------------------------------------------------------------------------
class ReactionProbe:
    """Async notifier that runs the real reaction contour with a fake model."""

    def __init__(self, reply: str = "Запустил голосование."):
        self.reply = reply
        self.llm_calls = []
        self.sent = []
        self.notifications = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.llm_calls.append(json.loads(messages[1]["content"]))
        return _json_reply(self.reply)

    async def __call__(self, **kwargs):
        return "SYSTEM", None

    async def _bot_send(self, **kwargs):
        self.sent.append(dict(kwargs))
        return object()

    async def notify(self, order, kind: str) -> None:
        self.notifications.append((order.order_id, kind))
        bot = type("ProbeBot", (), {"send_message": self._bot_send})()
        await reaction.react_to_outcome(
            bot, order, kind, llm=self, composer=self)


async def _publish(stack):
    await publish_via_worker(stack)
    await stack.worker.flush_outcome_notifications()


@pytest.mark.asyncio
async def test_free_moderation_launch_emits_one_reaction_on_publication(
        tmp_path, monkeypatch):
    monkeypatch.setattr(votes, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    probe = ReactionProbe()
    stack = await build_stack(tmp_path, price=0, member_count=6,
                              members={5005: "member"}, owner_id=DEFAULT_OWNER,
                              outcome_notifier=probe.notify)
    try:
        order = await purchase(
            stack, ProductKey.MODERATION, price=0,
            target=moderation_target(capability="kick"))
        await _publish(stack)

        assert probe.notifications == [(order.order_id, "started")]
        assert len(probe.llm_calls) == 1
        assert len(probe.sent) == 1
        facts = probe.llm_calls[0]
        assert facts["kind"] == "started"
        assert facts["action"] == {"name": "Кик", "one_time": True}
        assert facts["vote_time_label"] == "10 мин"
        assert "duration_label" not in facts
        assert latest_vote(stack, order.order_id).state == votes.VOTE_OPEN
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_paid_moderation_launch_emits_one_reaction(
        tmp_path, monkeypatch):
    monkeypatch.setattr(votes, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    probe = ReactionProbe()
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members={5005: "member"}, owner_id=DEFAULT_OWNER,
                              outcome_notifier=probe.notify)
    try:
        order = await purchase(
            stack, ProductKey.MODERATION, price=75,
            target=moderation_target(capability="mute",
                                     duration_seconds=3600))
        await _publish(stack)
        assert probe.notifications == [(order.order_id, "started")]
        assert len(probe.llm_calls) == 1
        facts = probe.llm_calls[0]
        assert facts["action"]["name"] == "Мут"
        assert facts["action"]["duration_label"] == "1 ч"
        assert facts["vote_time_label"] == "10 мин"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_failed_poll_publication_does_not_announce_launch(tmp_path):
    probe = ReactionProbe()
    stack = await build_stack(tmp_path, price=0, member_count=6,
                              members={5005: "member"}, owner_id=DEFAULT_OWNER,
                              outcome_notifier=probe.notify)
    try:
        stack.session.send_poll_raises = True
        order = await purchase(
            stack, ProductKey.MODERATION, price=0,
            target=moderation_target(capability="kick"))
        results = await stack.run_shop_worker()
        await stack.worker.flush_outcome_notifications()

        assert results and results[0].status == "failed"
        assert probe.notifications == []
        assert probe.llm_calls == []
        assert probe.sent == []
        assert stack.session.poll_requests == []
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status in (OrderStatus.FAILED, OrderStatus.CANCELLED,
                                OrderStatus.REFUNDED)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_rejected_vote_keeps_exactly_one_launch_reaction(
        tmp_path, monkeypatch):
    monkeypatch.setattr(votes, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    probe = ReactionProbe()
    stack = await build_stack(tmp_path, price=75, member_count=6,
                              members={5005: "member"}, owner_id=DEFAULT_OWNER,
                              outcome_notifier=probe.notify)
    try:
        order = await purchase(
            stack, ProductKey.MODERATION, price=75,
            target=moderation_target(capability="kick"))
        await _publish(stack)
        vote = latest_vote(stack, order.order_id)
        await stack.cast(vote.vote_id, 7001, votes.OPTION_NO)
        stack.advance(601)
        await stack.run_vote_worker()
        await stack.worker.flush_outcome_notifications()

        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_REJECTED
        assert probe.notifications == [(order.order_id, "started")]
        assert len(probe.llm_calls) == 1
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_repeated_delivery_and_restart_do_not_regenerate_launch(
        tmp_path, monkeypatch):
    monkeypatch.setattr(votes, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    probe = ReactionProbe()
    stack = await build_stack(tmp_path, price=0, member_count=6,
                              members={5005: "member"}, owner_id=DEFAULT_OWNER,
                              outcome_notifier=probe.notify)
    try:
        order = await purchase(
            stack, ProductKey.MODERATION, price=0,
            target=moderation_target(capability="kick"))
        await _publish(stack)
        # Repeated ticks / a late duplicate event do not re-run the effect.
        await stack.run_shop_worker()
        await stack.worker.flush_outcome_notifications()
        assert probe.notifications == [(order.order_id, "started")]
        assert len(probe.llm_calls) == 1

        stack = await restart(stack)
        await stack.run_shop_worker()
        await stack.lifecycle.recover_stale()
        await stack.worker.flush_outcome_notifications()
        assert probe.notifications == [(order.order_id, "started")]
        assert len(probe.llm_calls) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_parallel_orders_each_emit_their_own_launch_reaction(
        tmp_path, monkeypatch):
    monkeypatch.setattr(votes, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy",
                        lambda: votes.VotePolicy(poll_seconds=600, quorum=0))
    probe = ReactionProbe()
    stack = await build_stack(tmp_path, price=0, member_count=8,
                              members={5005: "member", 5006: "member"},
                              owner_id=DEFAULT_OWNER,
                              outcome_notifier=probe.notify)
    try:
        first = await purchase(
            stack, ProductKey.MODERATION, price=0, buyer=7001,
            target=moderation_target(capability="kick", target_user_id=5005))
        second = await purchase(
            stack, ProductKey.MODERATION, price=0, buyer=7002,
            target=moderation_target(capability="mute", target_user_id=5006,
                                     duration_seconds=600))
        await _publish(stack)
        order_ids = sorted(order_id for order_id, _kind in probe.notifications)
        assert order_ids == sorted([first.order_id, second.order_id])
        assert all(kind == "started" for _oid, kind in probe.notifications)
        assert len(probe.llm_calls) == 2
    finally:
        await stack.close()
