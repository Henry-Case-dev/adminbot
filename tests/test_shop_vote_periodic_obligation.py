"""LP-VOTING-ENGINE-01 — periodic/filter/accumulation end-to-end.

Covers the real lifecycle/directive seams, not only the pure resolver:
one vote authorizes every occurrence of a periodic obligation, the timer and
directive term are the full purchased/accumulated term, and long standing
delete rules keep their media filter and total term.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services import managed_directives as md
from services import moderation_interaction as interaction
from services import shop_moderation_intent as mi
from services import shop_vote_conditions as conditions
from services import shop_vote_policy as vp
from services import shop_votes as votes
from tests.test_shop_moderation_intake import (
    BUYER,
    CHAT,
    _close,
    _reply,
    _stack as _intake_stack,
)
from tests.test_shop_vote_lifecycle import (
    CLOCK,
    TARGET,
    _cast,
    _close as _close_votes,
    _intent,
    _publish,
    _stack,
)

URL_TAIL = 7200


class _Profile:
    async def profile(self, bot, *, chat_id, initiator_user_id,
                      target_user_id=None):
        return SimpleNamespace(
            eligible_voters=3, participant_count=4, confirmed_people=3,
            known_bots=1, voter_upper_bound=3, eligible_source="registry",
            data_quality="confirmed", confidence="high", unknown_reasons=(),
            active_votes=(), computed_at=0, window_days=30)


def _document(*, capability: str, duration: int, match_media: str = "",
              kind: str = "moderate") -> dict:
    plan = vp.VotePlan(
        urgency="normal", impact=kind, reversibility="high",
        poll_duration_seconds=600, quorum=0,
        approval_threshold=vp.ApprovalThreshold(
            1, 2, vp.COMPARISON_STRICTLY_GREATER),
        minimum_open_seconds=0, early_completion=False,
        notification_strategy="native", pin_important=True,
        reminder_strategy="none", proposal_validity_seconds=0, rationale="")
    return conditions.build_policy_document(
        plan=plan, class_key=vp.CLASS_MODERATE,
        intent={"capability": capability, "duration_seconds": duration,
                "cadence": 1, "match_media": match_media,
                "target_user_id": TARGET, "target_username": "u5005",
                "target_label": "", "target_scope": "member"},
        profile={"eligible_voters": 3, "participant_count": 4,
                 "confirmed_people": 3, "known_bots": 1,
                 "voter_upper_bound": 3, "data_quality": "confirmed",
                 "eligible_source": "registry"},
        initiator_user_id=BUYER, revision=1, decision_mode="poll")


@pytest.mark.asyncio
async def test_periodic_intake_timer_uses_the_total_obligation_term(tmp_path):
    payload = json.dumps({
        "capability": "mute", "duration_seconds": URL_TAIL,
        "schedule": {"kind": "interval", "every": 3600},
        "effect_duration_seconds": 600, "needs_clarification": False,
    })
    stack = _intake_stack(tmp_path, llm_payload=payload)
    try:
        stack.intake._profile_service = _Profile()
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="мутить каждый час на 10 минут в течение 2 часов",
            reply=_reply())
        assert outcome.status == "preview", outcome.reason
        expected = votes.resolve_vote_timer(
            votes.vote_policy(), "mute", effect_seconds=URL_TAIL)
        # 2h term, not the 10-minute single occurrence.
        assert expected == 1200
        assert outcome.preview["poll_seconds"] == expected
        assert "Срок действия: 2 ч." in outcome.text
        assert "одно ограничение — 10 мин" in outcome.text
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_periodic_directive_covers_the_accumulated_final_term(
        tmp_path, monkeypatch):
    captured: dict = {}

    async def fake_create(db, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            ok=True, reason_code="",
            directive=SimpleNamespace(directive_id="dir-1"))

    monkeypatch.setattr(md, "create_directive", fake_create)
    stack = _stack(tmp_path)
    try:
        stack.lifecycle._db = object()
        vote = SimpleNamespace(
            vote_id="v1", buyer_user_id=BUYER, chat_id=CHAT, order_id="o1")
        authority = SimpleNamespace(
            target={"target_user_id": TARGET}, grant_id="g1",
            grant_generation=1, obligation_id="ob1",
            capability="shop_moderation_action", basis="shop")
        intent = SimpleNamespace(
            capability="mute", target_user_id=TARGET,
            effect_duration_seconds=600, duration_seconds=URL_TAIL)
        trigger = {"kind": "interval", "every": 3600}
        now = int(CLOCK["now"])
        logical_end = now + URL_TAIL + 3600   # existing 1h + purchased 2h
        directive_id = await stack.lifecycle._schedule_periodic_moderation(
            vote=vote, authority=authority, intent=intent,
            trigger=trigger, now=now, resource_key="res",
            logical_end=logical_end)
        assert directive_id == "dir-1"
        assert captured["expires_at"] == logical_end
        assert captured["starts_at"] == now
        assert captured["trigger"] == trigger
        assert captured["targets"]["effect_duration_seconds"] == 600
        assert captured["targets"]["schedule"] == trigger
        assert captured["limits"] == {"stop_on_failure": False}
        assert captured["idempotency_key"] == "moderation-periodic:v1"
    finally:
        _close_votes(stack)


def test_accumulation_uses_the_final_term_and_cannot_bypass_the_timer():
    now = 1_900_000_000
    state = interaction.ModerationState(
        member=True, muted=True, mute_until=now + 3600)
    decision = interaction.classify(
        state=state,
        request=interaction.ModerationRequest(
            action="mute", duration_seconds=21600),
        chat_id=CHAT, user_id=TARGET, now=now)
    assert decision.ok
    assert decision.effective_until == now + 21600 + 3600
    # 7h final term falls into the 3h voting bucket; buying the same 6h as a
    # fresh action would only select 20 min.  Fragmentation cannot shorten it.
    assert votes.resolve_vote_timer(
        votes.vote_policy(), "mute",
        effect_seconds=decision.effective_until - now) == 1800
    assert votes.resolve_vote_timer(
        votes.vote_policy(), "mute", effect_seconds=21600) == 1200

    # A stronger action (ban over mute) overrides by its own final term.
    override = interaction.classify(
        state=state,
        request=interaction.ModerationRequest(
            action="ban", duration_seconds=3600),
        chat_id=CHAT, user_id=TARGET, now=now)
    assert override.ok
    assert override.outcome == interaction.OUTCOME_OVERRIDDEN
    assert override.effective_until == now + 3600


def test_new_indefinite_action_stays_indefinite():
    now = 1_900_000_000
    state = interaction.ModerationState(
        member=True, muted=True, mute_until=now + 3600)
    decision = interaction.classify(
        state=state,
        request=interaction.ModerationRequest(
            action="mute", duration_seconds=None, indefinite=True),
        chat_id=CHAT, user_id=TARGET, now=now)
    assert decision.ok
    assert decision.indefinite is True
    assert decision.effective_until is None
    assert votes.resolve_vote_timer(
        votes.vote_policy(), "mute", effect_seconds=None,
        indefinite=True) == votes.DEFAULT_TIMER_RANGES["mute"]["indefinite"]


@pytest.mark.asyncio
async def test_long_auto_delete_rule_uses_total_term_and_media_filter(
        tmp_path):
    stack = _stack(tmp_path)
    try:
        intent = mi.IntentDraft(
            capability=mi.CAP_DELETE_NEW, target_user_id=TARGET,
            target_username="u5005", duration_seconds=URL_TAIL, cadence=1,
            match_media="photo", proposal_text="удалять фото 2 часа",
            revision="sha256:test")
        _, result = await _publish(
            stack, intent=intent,
            policy_document=_document(
                capability="delete_new_messages", duration=URL_TAIL,
                match_media="photo"))
        _cast(stack, "poll1", [(11, votes.OPTION_YES),
                               (12, votes.OPTION_YES)])
        CLOCK["now"] += 601
        await stack.lifecycle.finalize_due()
        row = stack.store.get(result.vote_id)
        assert row.state == votes.VOTE_EXECUTED
        rules = stack.store.active_rules_for_chat(CHAT)
        assert len(rules) == 1
        rule = rules[0]
        assert rule.match_media == "photo"
        assert rule.expires_at == int(CLOCK["now"]) + URL_TAIL
        assert rule.cadence == 1
    finally:
        _close_votes(stack)
