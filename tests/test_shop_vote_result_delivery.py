"""LP-VOTING-ENGINE-01 rev9 — public result, refund states, pin gate.

Focused lifecycle tests against the real SQLite vote/order stores and a fake
Telegram transport.  The public result is composed by the *existing* Writer
port (``generate_initiative_reply``); when the writer refuses, the factual
fallback must still state the real effect and money state.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from services import shop_moderation_intent as mi
from services import shop_vote_conditions as conditions
from services import shop_vote_policy as vote_policy
from services import shop_votes as votes
from services.shop_orders import FinancialState, RefundRecord
from services.shop_vote_lifecycle import ShopVoteLifecycle
from tests.test_shop_vote_lifecycle import (
    BUYER,
    CHAT,
    CLOCK,
    TARGET,
    _cast,
    _close,
    _publish,
    _stack,
)


def _v60_document(*, duration: int = 86400) -> dict:
    plan = vote_policy.VotePlan(
        urgency="normal", impact="moderate", reversibility="high",
        poll_duration_seconds=600, quorum=0,
        approval_threshold=vote_policy.ApprovalThreshold(
            1, 2, vote_policy.COMPARISON_STRICTLY_GREATER),
        minimum_open_seconds=0, early_completion=False,
        notification_strategy="native", pin_important=True,
        reminder_strategy="none", proposal_validity_seconds=0,
        rationale="")
    return conditions.build_policy_document(
        plan=plan, class_key=vote_policy.CLASS_MODERATE,
        intent={"capability": "mute", "duration_seconds": int(duration),
                "cadence": 1, "target_user_id": TARGET,
                "target_username": "u5005", "target_label": "",
                "target_scope": "member"},
        profile={"eligible_voters": 3, "participant_count": 4,
                 "confirmed_people": 3, "known_bots": 1,
                 "voter_upper_bound": 3, "data_quality": "confirmed",
                 "eligible_source": "registry"},
        initiator_user_id=BUYER, revision=1, decision_mode="poll")


def _request_intent(*, request_text: str, duration: int) -> mi.IntentDraft:
    return mi.IntentDraft(
        capability=mi.CAP_MUTE, target_user_id=TARGET,
        target_username="u5005", duration_seconds=int(duration),
        cadence=1, proposal_text=request_text, revision="sha256:test")


async def _publish_v60(stack, *, duration: int = 86400,
                       intent=None, **kwargs):
    return await _publish(
        stack, policy_document=_v60_document(duration=duration),
        intent=intent, **kwargs)


class FakeWriter:
    """The real Writer contract used by ``generate_initiative_reply``."""

    def __init__(self, text: str = "Итог голосования готов.", *, fail: bool = False):
        self.text = text
        self.fail = fail
        self.calls: list[dict] = []

    async def generate_initiative_reply(self, chat_id, intent_row, *,
                                        l1_plan=None, correlation_id=None):
        self.calls.append({"chat_id": chat_id, "intent": dict(intent_row),
                           "correlation_id": correlation_id})
        if self.fail:
            raise RuntimeError("writer unavailable")
        return self.text


class FakeLedgerDb:
    def __init__(self, row=None):
        self.row = row
        self.recorded: list[dict] = []

    async def get_bot_output_by_correlation(self, chat_id, correlation_id):
        return self.row

    async def record_bot_output(self, **kwargs):
        self.recorded.append(kwargs)
        return len(self.recorded)


def test_fact_package_reports_extension_periodicity_and_filter(tmp_path):
    stack = _stack(tmp_path)
    try:
        text = stack.lifecycle._facts_text({
            "goal": "убрать спам", "action": "Удалять новые сообщения?",
            "outcome": "approved", "tallied": True, "yes": 5, "no": 1,
            "indefinite": False, "duration": 86400, "extended": True,
            "final_term": 172800, "existing_remaining": 86400,
            "periodicity": "каждые 1 ч", "media_filter": "фото",
            "effect_state": "applied", "refund_state": "not_applicable",
        })
        assert "Продление: уже действовало 1 дн., итоговый срок 2 дн." in text
        assert "Периодичность: каждые 1 ч" in text
        assert "Фильтр: фото" in text
        assert "эффект применён" in text
        assert "возврат не требуется" in text
    finally:
        _close(stack)


def _result_messages(stack):
    return [m for m in stack.bot.messages
            if m.get("reply_to_message_id") == 101]


def _finalize_with(stack, voters):
    _cast(stack, "poll1", voters)
    CLOCK["now"] += 601
    return stack.lifecycle.finalize_due()


def _set_pending(row, store):
    payload = dict(row.result or {})
    payload["public_result"] = {"state": "pending", "attempts": 0}
    assert store.transition(
        row.vote_id, expected=(row.state,), state=row.state, result=payload)


# ── public result delivery ─────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_result_replies_to_poll_and_carries_server_facts(tmp_path):
    writer = FakeWriter("Принято: 3 за, 0 против, действие применено.")
    stack = _stack(tmp_path, writer=writer)
    try:
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES),
                                     (13, votes.OPTION_YES)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        messages = _result_messages(stack)
        assert len(messages) == 1
        assert messages[0]["text"] == writer.text
        assert writer.calls, "the existing Writer must be used"
        fact_block = writer.calls[0]["intent"]["goal"]
        assert "Цель предложения" in fact_block
        assert "Действие:" in fact_block
        assert "Срок: 1 дн" in fact_block
        assert "за 3" in fact_block and "против 0" in fact_block
        assert "эффект применён" in fact_block
        assert "возврат не требуется" in fact_block
        # The result is a reply, never an extra pin.
        assert 101 in [message_id for _, message_id in stack.bot.pinned]
        assert 501 not in [message_id for _, message_id in stack.bot.pinned]
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_success_result_separates_roles_and_stores_the_actual_effect(
        tmp_path):
    """One result carries target/action/term/end/vote facts and real roles."""
    writer = FakeWriter("Готово.")
    stack = _stack(tmp_path, writer=writer)
    try:
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES),
                                     (13, votes.OPTION_YES)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert len(_result_messages(stack)) == 1

        facts = await stack.lifecycle._result_facts(row)
        assert facts["target_user_id"] == TARGET
        assert facts["buyer_user_id"] == BUYER
        assert facts["initiator_user_id"] == BUYER
        assert sorted(facts["voters_yes"]) == [11, 12, 13]
        assert facts["voters_no"] == []
        assert facts["effect_state"] == "applied"
        assert facts["effect_until"] == CLOCK["now"] + 86400

        block = writer.calls[0]["intent"]["goal"]
        assert f"Цель действия: u5005 (#{TARGET})" in block
        assert f"Инициатор предложения: участник #{BUYER}" in block
        assert f"Покупатель услуги: участник #{BUYER}" in block
        assert "Срок: 1 дн." in block
        assert "Окончание:" in block and "UTC" in block
        assert "Голоса: за 3, против 0" in block
        assert "эффект применён" in block
        assert "Исполнитель: бот" in block
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_success_fallback_names_target_action_term_end_and_votes(
        tmp_path):
    """Even without the Writer the single result states every key fact."""
    stack = _stack(tmp_path)
    try:
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES),
                                     (13, votes.OPTION_YES)])
        assert stack.store.get(result.vote_id).state == votes.VOTE_EXECUTED
        messages = _result_messages(stack)
        assert len(messages) == 1
        text = str(messages[0]["text"])
        assert f"u5005 (#{TARGET})" in text
        assert "Мут." in text
        assert "1 дн." in text
        assert "Окончание:" in text and "UTC" in text
        assert "3 за, 0 против" in text
        assert "Действие выполнено." in text
    finally:
        _close(stack)


@pytest.mark.asyncio
@pytest.mark.parametrize("request_text", [
    "замутить u5005 на 2 часа",
    "замутить u5005 на 3 часа",
])
async def test_result_writer_uses_confirmed_term_not_original_request(
        tmp_path, request_text):
    """request 2h/3h + confirmed 1h => the result fact block says 1h only."""
    writer = FakeWriter("Итог.")
    stack = _stack(tmp_path, writer=writer)
    try:
        intent = _request_intent(request_text=request_text, duration=3600)
        _, result = await _publish_v60(
            stack, duration=3600, intent=intent)
        _cast(stack, "poll1", [])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        facts = await stack.lifecycle._result_facts(row)
        assert facts["duration"] == 3600
        assert facts["final_term"] == 3600
        assert facts["original_request"] == request_text
        assert "1 ч" in facts["goal"]
        block = writer.calls[0]["intent"]["goal"]
        assert "1 ч" in block
        assert request_text not in block
        assert "2 часа" not in block and "3 часа" not in block
        fallback = stack.lifecycle._render_factual_fallback(facts)
        assert "1 ч" in fallback
        assert "2 часа" not in fallback and "3 часа" not in fallback
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_applied_manual_six_hours_uses_execution_facts_not_request(
        tmp_path):
    """manual 6h applied + original request 2h => result fact says 6h."""
    writer = FakeWriter("Итог.")
    stack = _stack(tmp_path, writer=writer)
    try:
        intent = _request_intent(
            request_text="замутить u5005 на 2 часа", duration=21600)
        _, result = await _publish_v60(
            stack, duration=21600, intent=intent)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES),
                                     (13, votes.OPTION_YES)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        facts = await stack.lifecycle._result_facts(row)
        assert facts["duration"] == 21600
        assert facts["final_term"] == 21600
        assert facts["effect_until"] == CLOCK["now"] + 21600
        assert facts["original_request"] == "замутить u5005 на 2 часа"
        block = writer.calls[0]["intent"]["goal"]
        assert "6 ч" in block
        assert "2 часа" not in block and "на 2 ч" not in block
        fallback = stack.lifecycle._render_factual_fallback(facts)
        assert "6 ч" in fallback
        assert "2 часа" not in fallback and "на 2 ч" not in fallback
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_telegram_rejection_is_reported_as_not_applied_with_refund(
        tmp_path):
    """A passed vote is not an applied effect when Telegram refuses it."""
    stack = _stack(tmp_path)
    try:
        from aiogram.exceptions import TelegramBadRequest

        async def _reject_restrict(**_kwargs):
            raise TelegramBadRequest(
                None, "not enough rights to restrict members")

        stack.bot.restrict_chat_member = _reject_restrict
        order, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES),
                                     (13, votes.OPTION_YES)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "bot_cannot_restrict"
        assert (f"grant:{order.order_id}", "bot_cannot_restrict") in \
            stack.grants.revoked
        assert stack.bot.restricted == []
        messages = _result_messages(stack)
        assert len(messages) == 1
        text = str(messages[0]["text"])
        assert "Голосование прошло: 3 за, 0 против" in text
        assert f"u5005 (#{TARGET})" in text
        assert "Мут." in text
        assert "1 дн." in text
        assert "Действие не применено." in text
        assert "Действие применено." not in text
        assert "Оплата возвращается." in text
        assert stack.shop_store.outbox_entries()[0].requires_refund is True
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_rejection_fallback_names_target_action_and_term(tmp_path):
    """A lost vote must still state who/what/term, not just a bare result."""
    stack = _stack(tmp_path)
    try:
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_NO),
                                     (13, votes.OPTION_NO)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        text = str(_result_messages(stack)[0]["text"])
        assert "Голосование не прошло: 1 за, 2 против" in text
        assert f"u5005 (#{TARGET})" in text
        assert "Мут." in text
        assert "1 дн." in text
        assert "Действие не выполнено." in text
        assert "Оплата возвращается." in text
    finally:
        _close(stack)


def test_reverse_and_indefinite_terms_have_honest_end_semantics(tmp_path):
    stack = _stack(tmp_path)
    try:
        indefinite = stack.lifecycle._facts_text({
            "kind": "moderation", "outcome": "approved", "tallied": True,
            "yes": 2, "no": 0, "action_label": "Бессрочный бан",
            "capability": "ban", "indefinite": True, "term_kind": "indefinite",
            "effect_state": "applied", "refund_state": "not_applicable",
        })
        assert "Бессрочный бан" in indefinite
        assert "Срок: бессрочно" in indefinite
        assert "срок окончания не установлен" in indefinite

        unmute = stack.lifecycle._facts_text({
            "kind": "moderation", "outcome": "approved", "tallied": True,
            "yes": 2, "no": 0, "action_label": "Снятие мута",
            "capability": "unmute", "term_kind": "none",
            "effect_state": "applied", "refund_state": "not_applicable",
        })
        assert "Снятие мута" in unmute
        assert "Срок: не применяется" in unmute

        unban = stack.lifecycle._facts_text({
            "kind": "moderation", "outcome": "approved", "tallied": True,
            "yes": 2, "no": 0, "action_label": "Разбан",
            "capability": "unban", "term_kind": "none",
            "effect_state": "applied", "refund_state": "not_applicable",
        })
        assert "Разбан" in unban
        assert "Срок: не применяется" in unban

        finite_ban = stack.lifecycle._facts_text({
            "kind": "moderation", "outcome": "approved", "tallied": True,
            "yes": 2, "no": 0, "action_label": "Временный бан",
            "capability": "ban", "term_kind": "finite", "duration": 3600,
            "effect_until": CLOCK["now"] + 3600, "now": CLOCK["now"],
            "effect_state": "applied", "refund_state": "not_applicable",
        })
        assert "Временный бан" in finite_ban
        assert "Срок: 1 ч" in finite_ban
        assert "Окончание:" in finite_ban and "UTC" in finite_ban
    finally:
        _close(stack)


def test_periodic_execution_is_scheduled_not_reported_as_applied(tmp_path):
    """A created periodic obligation is not an already-applied restriction."""
    stack = _stack(tmp_path)
    try:
        vote = votes.VoteRecord(
            vote_id="periodic-1", kind=votes.KIND_MODERATION,
            order_id="o1", grant_id="g1", chat_id=CHAT, scope_key=f"chat:{CHAT}",
            buyer_user_id=BUYER, revision=1, state=votes.VOTE_EXECUTED,
            intent={"capability": "mute", "duration_seconds": 7200,
                    "schedule": {"kind": "interval", "every": 3600}},
            result={"approved": True, "yes": 3, "no": 0,
                    "effect_state": "scheduled", "effect_periodic": True,
                    "effect_term_seconds": 7200},
            execution_ref="directive:md1")
        assert stack.lifecycle._effect_state(vote) == "scheduled"
        text = stack.lifecycle._facts_text({
            "kind": "moderation", "vote_state": votes.VOTE_EXECUTED,
            "outcome": "approved", "tallied": True, "yes": 3, "no": 0,
            "action_label": "Мут", "capability": "mute",
            "effect_state": stack.lifecycle._effect_state(vote),
            "periodicity": "каждые 1 ч", "term_kind": "finite",
            "duration": 7200, "refund_state": "not_applicable",
        })
        assert "Статус: принято; действие запланировано по расписанию" in text
        assert "эффект запланирован по расписанию" in text
        assert "эффект применён" not in text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_result_renders_writer_markup_as_telegram_html(tmp_path):
    """Key facts can be visually highlighted with Telegram formatting."""
    writer = FakeWriter("**Мут** LightWorker на 1 ч.")
    stack = _stack(tmp_path, writer=writer)
    try:
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES),
                                     (13, votes.OPTION_YES)])
        assert stack.store.get(result.vote_id).state == votes.VOTE_EXECUTED
        message = _result_messages(stack)[0]
        assert message["parse_mode"] == "HTML"
        assert "<b>Мут</b>" in message["text"]
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_result_is_not_duplicated_on_replay_or_restart(tmp_path):
    writer = FakeWriter()
    stack = _stack(tmp_path, writer=writer)
    try:
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES),
                                     (13, votes.OPTION_YES)])
        assert len(_result_messages(stack)) == 1
        row = stack.store.get(result.vote_id)
        # Explicit repeat in the same process.
        await stack.lifecycle._announce(row, "duplicate must not send")
        assert len(_result_messages(stack)) == 1
        # Restart: a new lifecycle over the same durable store.
        restarted = ShopVoteLifecycle(
            store=stack.store, orders=stack.orders, bot=stack.bot,
            grants=stack.grants, writer=writer, now_fn=lambda: CLOCK["now"])
        assert await restarted.publish_pending_results() == []
        assert len(_result_messages(stack)) == 1
        assert stack.store.get(result.vote_id).result["public_result"][
            "state"] == "sent"
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_writer_refusal_uses_truthful_factual_fallback(tmp_path):
    writer = FakeWriter(fail=True)
    stack = _stack(tmp_path, writer=writer)
    try:
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_NO),
                                     (13, votes.OPTION_NO)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        messages = _result_messages(stack)
        assert len(messages) == 1
        text = str(messages[0]["text"])
        assert "Голосование не прошло: 1 за, 2 против" in text
        assert "Действие не выполнено" in text
        # The real money state is pending, never "returned" prematurely.
        assert "Оплата возвращается" in text
        assert "возвращена" not in text
        assert stack.shop_store.outbox_entries()[0].requires_refund is True
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_crash_before_send_is_recovered_without_a_second_effect(tmp_path):
    writer = FakeWriter()
    stack = _stack(tmp_path, writer=writer)
    try:
        _, result = await _publish_v60(stack)
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES)])
        stack.bot.fail_send = True
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        # The effect is real even though its message could not be sent.
        assert row.state == votes.VOTE_EXECUTED
        assert stack.bot.restricted
        assert _result_messages(stack) == []
        assert row.result["public_result"]["state"] == "pending"
        # Restart after the retry backoff publishes exactly one result.
        stack.bot.fail_send = False
        CLOCK["now"] += 61
        restarted = ShopVoteLifecycle(
            store=stack.store, orders=stack.orders, bot=stack.bot,
            grants=stack.grants, writer=writer, now_fn=lambda: CLOCK["now"])
        assert await restarted.publish_pending_results() == [result.vote_id]
        assert len(_result_messages(stack)) == 1
        assert await restarted.publish_pending_results() == []
        assert len(_result_messages(stack)) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_existing_output_ledger_prevents_second_result_send(tmp_path):
    writer = FakeWriter()
    stack = _stack(tmp_path, writer=writer)
    try:
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES)])
        assert len(_result_messages(stack)) == 1
        row = stack.store.get(result.vote_id)
        _set_pending(row, stack.store)
        ledger = FakeLedgerDb(row={"output_id": 77})
        stack.lifecycle._db = ledger
        assert await stack.lifecycle.publish_pending_results() == [result.vote_id]
        assert len(_result_messages(stack)) == 1
        assert stack.store.get(result.vote_id).result["public_result"][
            "state"] == "sent"
        assert ledger.recorded == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_v60_cleanup_keeps_the_poll_and_the_result_link(tmp_path):
    stack = _stack(tmp_path)
    try:
        vote = votes.VoteRecord(
            vote_id="v1", kind=votes.KIND_MODERATION, order_id="o1",
            grant_id="g1", chat_id=CHAT, scope_key=f"chat:{CHAT}",
            buyer_user_id=BUYER, revision=1, state=votes.VOTE_EXECUTED,
            message_id=101, control_message_id=501,
            policy_schema_version=60)
        await stack.lifecycle._cleanup_poll(vote)
        # The poll (and therefore the reply link) is never deleted for v60.
        assert (CHAT, 101) not in stack.bot.deleted
        assert (CHAT, 501) in stack.bot.deleted
    finally:
        _close(stack)


# ── refund states ──────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_tie_refunds_paid_moderation_and_reports_a_tie(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_NO)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.result["reason"] == "tie"
        text = str(_result_messages(stack)[0]["text"])
        assert "ничьей" in text
        assert "Оплата возвращается" in text
        assert stack.bot.restricted == []
        assert stack.shop_store.outbox_entries()[0].requires_refund is True
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.financial_state is FinancialState.REFUND_PENDING
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_no_votes_refunds_paid_moderation_truthfully(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish_v60(stack)
        _cast(stack, "poll1", [])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.result["reason"] == "no_votes"
        text = str(_result_messages(stack)[0]["text"])
        assert "никто не участвовал" in text
        assert "Оплата возвращается" in text
        assert stack.shop_store.outbox_entries()[0].requires_refund is True
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_free_rejection_has_no_fake_charge_or_refund(tmp_path):
    stack = _stack(tmp_path, price=0)
    try:
        order, result = await _publish_v60(stack, paid=False)
        await _finalize_with(stack, [(11, votes.OPTION_NO)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_REJECTED
        text = str(_result_messages(stack)[0]["text"])
        # A free vote has no payment to mention anywhere in its result.
        lowered = text.lower()
        for word in ("оплат", "звёзд", "списан", "возврат", "счёт"):
            assert word not in lowered, (word, text)
        assert stack.shop_store.outbox_entries() == []
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.ZERO_PRICE
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_confirmed_refund_is_reported_only_after_confirmation(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_NO),
                                     (13, votes.OPTION_NO)])
        fresh = stack.shop_store.get(order.order_id)
        assert stack.lifecycle._refund_state(fresh) == "pending"
        assert "Оплата возвращается" in stack.lifecycle._refund_phrase(fresh)
        moment = datetime.now(timezone.utc)
        stack.orders.mark_refunded(
            fresh.order_id,
            RefundRecord(
                refund_id="refund:1", amount_xtr=fresh.payment.amount_xtr,
                reason_code="moderation_vote_not_passed", status="confirmed",
                created_at=moment, confirmed_at=moment),
            expected_version=fresh.version,
            idempotency_key="refund:1", now=moment)
        confirmed = stack.shop_store.get(order.order_id)
        assert stack.lifecycle._refund_state(confirmed) == "confirmed"
        assert "Оплата возвращена" in stack.lifecycle._refund_phrase(confirmed)
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_failed_refund_is_reported_as_manual_review(tmp_path):
    stack = _stack(tmp_path)
    try:
        order, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_NO),
                                     (13, votes.OPTION_NO)])
        fresh = stack.shop_store.get(order.order_id)
        stack.lifecycle._record_attention(fresh, "refund_network_error")
        attention = stack.shop_store.get(order.order_id)
        assert stack.lifecycle._refund_state(attention) == "failed"
        phrase = stack.lifecycle._refund_phrase(attention)
        assert "ручной проверки" in phrase
        # The already-sent result never claimed a confirmed return.
        text = str(_result_messages(stack)[0]["text"])
        assert "возвращена" not in text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_repeated_finalize_does_not_queue_a_second_refund(tmp_path):
    stack = _stack(tmp_path)
    try:
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_NO),
                                     (13, votes.OPTION_NO)])
        first = stack.shop_store.outbox_entries()
        assert len(first) == 1
        assert await stack.lifecycle.finalize_vote(result.vote_id) is False
        await stack.lifecycle.recover_stale()
        assert len(stack.shop_store.outbox_entries()) == 1
    finally:
        _close(stack)


# ── pin execution gate ─────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_pin_failure_blocks_effect_and_refunds(tmp_path):
    stack = _stack(tmp_path)
    try:
        stack.bot.fail_pin = True
        _, result = await _publish_v60(stack)
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_FAILED
        assert row.failure_reason == "pin_unconfirmed"
        assert stack.bot.restricted == []
        # The gate runs before the grant is consumed or any effect starts.
        assert stack.grants.consumed == []
        assert stack.shop_store.outbox_entries()[0].requires_refund is True
        text = str(_result_messages(stack)[0]["text"])
        assert "закрепить" in text
        assert "Оплата возвращается" in text
        assert len(stack.bot.polls) == 1
        # No second poll and no mass notification were produced.
        assert len(stack.bot.polls) == 1
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_pin_recovery_reuses_the_same_poll_and_executes(tmp_path):
    stack = _stack(tmp_path)
    try:
        # Publication pin failed, the poll is still the durable proposal.
        stack.bot.fail_pin = True
        _, result = await _publish_v60(stack)
        assert stack.store.get(result.vote_id).pinned_message_id is None
        stack.bot.fail_pin = False
        await _finalize_with(stack, [(11, votes.OPTION_YES),
                                     (12, votes.OPTION_YES)])
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        assert stack.bot.restricted[0]["user_id"] == TARGET
        assert len(stack.bot.polls) == 1
        assert (CHAT, 101) in stack.bot.pinned
    finally:
        _close(stack)
