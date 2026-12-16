"""LP-VOTING-LIFECYCLE-01 — adaptive v60 vote lifecycle.

Contract-first tests: real ``ShopVoteStore``/``ShopVoteLifecycle``/
``vote_simulation`` graph, controllable time, exact integer tally, frozen
conditions and the §14 outcomes that this slice owns.  No user text is parsed
here; policy documents are built from the deterministic planner/validator.
"""
from __future__ import annotations

import asyncio
import json
import sqlite3
import time
from dataclasses import replace
from types import SimpleNamespace

import pytest

from services import action_grants
from services import shop_moderation_intent as moderation
from services import shop_vote_conditions as conditions
from services import shop_vote_lifecycle as lifecycle_mod
from services import shop_vote_policy as policy
from services import shop_votes as votes
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_orders import FinancialState, OrderStatus
from services.shop_catalog import (
    ProductKey,
    moderation_pricing_resource_key,
)
from tests.support import vote_simulation as sim


def profile(*, eligible: int = 5, participant: int = 6,
            confirmed: int = 4, bots: int = 0,
            active_votes: list | None = None) -> dict:
    return {
        "eligible_voters": eligible,
        "eligible_source": "chat_member_count",
        "confirmed_people": confirmed,
        "known_bots": bots,
        "unaccounted_people": max(0, eligible - confirmed - bots),
        "voter_upper_bound": max(0, eligible - bots),
        "identity_coverage": (confirmed / eligible if eligible else 0.0),
        "roster_quality": "partial",
        "participant_count": participant,
        "restricted_members": 0,
        "active_1h": 3, "active_24h": 4, "active_7d": 5, "active_30d": 5,
        "regular_participants": 3,
        "hourly_activity": [0] * 24,
        "weekday_activity": [0] * 7,
        "votes_observed": 1,
        "typical_turnout": 0.5,
        "typical_first_vote_seconds": 30.0,
        "last_vote_at": 1,
        "active_votes": list(active_votes or ()),
        "data_quality": "partial",
        "confidence": 0.6,
        "unknown_reasons": [],
        "sources": ["chat_member_count", "users_meta"],
        "computed_at": 1,
        "window_days": 30,
    }


def make_plan(*, class_key: str = policy.CLASS_MODERATE,
              eligible: int = 5, poll: int = 30, min_open: int = 5,
              validity: int = 300, quorum: int | None = None,
              urgency: str = "normal") -> policy.VotePlan:
    plan = policy.class_defaults(
        class_key, eligible_voters=eligible, urgency=urgency)
    assert plan is not None
    return replace(
        plan, poll_duration_seconds=int(poll),
        minimum_open_seconds=int(min_open),
        proposal_validity_seconds=int(validity),
        quorum=(int(quorum) if quorum is not None else plan.quorum))


def make_document(*, class_key: str = policy.CLASS_MODERATE,
                  capability: str = "mute", duration: int = 600,
                  target: int | None = sim.DEFAULT_TARGET,
                  eligible: int = 5, poll: int = 30, min_open: int = 5,
                  validity: int = 300, quorum: int | None = None,
                  decision_mode: str = policy.DECISION_POLL,
                  scope: str = "member", profile_data: dict | None = None,
                  initiator: int = sim.DEFAULT_BUYER) -> dict:
    plan = make_plan(class_key=class_key, eligible=eligible, poll=poll,
                     min_open=min_open, validity=validity, quorum=quorum)
    intent = {
        "capability": capability,
        "duration_seconds": duration,
        "target_user_id": target,
        "target_username": (f"u{target}" if target is not None else ""),
        "target_label": (f"U{target}" if target is not None else "чат"),
        "target_message_id": None,
        "target_scope": scope,
    }
    return conditions.build_policy_document(
        plan=plan, class_key=class_key, intent=intent,
        profile=profile_data or profile(eligible=eligible),
        initiator_user_id=initiator, revision=1,
        decision_mode=decision_mode)


async def _grant(stack, order_id: str):
    grant_id = await sim.grant_id_for_order(stack, order_id)
    grant = await action_grants.get_grant(stack.db, grant_id)
    assert grant is not None, grant_id
    return grant


def _member(user_id: int, *, status: str = "member") -> dict:
    return {int(user_id): status}


def _ballot(vote_id: str, user_id: int, option: int, *, updated_at: int):
    return votes.Ballot(
        vote_id=str(vote_id), user_id=int(user_id),
        option_ids=(int(option),), update_order=1,
        updated_at=int(updated_at))


# ── pure contract ──────────────────────────────────────────────────────────
def test_policy_hash_binds_conditions_not_linkage():
    document = make_document()
    assert conditions.verify_policy(document)
    assert document["policy_id"].startswith("sha256:")
    tampered = dict(document)
    tampered["quorum"] = int(tampered["quorum"]) + 1
    assert not conditions.verify_policy(tampered)
    linked = dict(document)
    linked["proposal_id"] = "vote-1"
    linked["order_ref"] = {"order_id": "o1"}
    assert conditions.verify_policy(linked)


def test_formal_policy_class_to_notify_severity_boundary():
    expected = {
        policy.CLASS_LIGHT: "light",
        policy.CLASS_MODERATE: "moderate",
        policy.CLASS_SERIOUS: "serious",
        policy.CLASS_SEVERE: "severe",
    }
    for class_key, severity in expected.items():
        document = make_document(class_key=class_key)
        assert document["notification"]["severity"] == severity
        assert document["notification"]["class"] == severity
    # The POLICY enum name is normalised at the boundary; NOTIFY never sees
    # the longer key and the exact class remains in the frozen record.
    severe = make_document(class_key=policy.CLASS_SEVERE)
    assert severe["consequence"]["class"] == "severe_irreversible"
    assert severe["notification"]["severity"] == "severe"


def test_approval_threshold_is_exact_integer_no_rounding():
    half = {"numerator": 1, "denominator": 2,
            "comparison": "strictly_greater"}
    assert conditions.approval_holds(half, 1, 0)
    assert not conditions.approval_holds(half, 1, 1)   # 50% is not > 50%
    assert not conditions.approval_holds(half, 0, 0)
    two_thirds = {"numerator": 2, "denominator": 3,
                  "comparison": "strictly_greater"}
    assert not conditions.approval_holds(two_thirds, 66, 34)   # 198 <= 200
    assert conditions.approval_holds(two_thirds, 67, 33)       # 201 > 200
    at_least = {"numerator": 2, "denominator": 3,
                "comparison": "at_least"}
    assert conditions.approval_holds(at_least, 67, 33)


def test_plan_input_distinguishes_missing_data_from_missing_activity():
    plan_input, reason = conditions.build_plan_input(
        chat_id=sim.DEFAULT_CHAT, capability="mute", duration_seconds=600,
        cadence=1, target_scope="member",
        target_user_id=sim.DEFAULT_TARGET, target_present=True,
        initiator_user_id=sim.DEFAULT_BUYER, initiator_is_owner=False,
        profile=profile(eligible=5, confirmed=0), bot_rights={
            "can_restrict_members": True}, now=100)
    assert reason == ""
    assert plan_input["roster"]["confirmed_people"] == 0
    assert plan_input["roster"]["voter_upper_bound"] == 5
    assert plan_input["participation"]["active_1h"] == 3
    assert plan_input["action"]["server_consequence"]["class"] == "moderate"


@pytest.mark.asyncio
async def test_intake_uses_planner_and_freezes_a_verifiable_document(tmp_path):
    stack = await _stack(tmp_path, member_count=6)
    try:
        llm = _PlannerLLM()
        intake = ShopModerationIntake(
            store=stack.vote_store, service=stack.service, llm=llm,
            db=stack.db, now_fn=lambda: stack.clock["now"])
        decision = await moderation.inspect_chat_decision(
            stack.bot, chat_id=sim.DEFAULT_CHAT,
            initiator_user_id=sim.DEFAULT_BUYER)
        intent = moderation.IntentDraft(
            capability="mute", target_user_id=sim.DEFAULT_TARGET,
            target_label="U5005", target_username="u5005",
            target_message_id=None, duration_seconds=600, cadence=1,
            reason="", proposal_text="Ограничить U5005 на 10 минут")
        plan, document, reason = await intake._plan_vote(
            chat_id=sim.DEFAULT_CHAT, user_id=sim.DEFAULT_BUYER,
            intent=intent, duration_seconds=600, decision=decision)
        assert reason == ""
        assert plan is not None and document is not None
        # Owner contract: NEW vote conditions are server-deterministic; the
        # LLM vote-policy planner is not called at all.
        assert llm.calls == 0
        assert document["schema"] == conditions.SCHEMA_POLICY
        assert conditions.verify_policy(document)
        # New deterministic contract: no class, electorate, notification or
        # adaptive fields; only the fixed majority and the server timer.
        assert "consequence" not in document
        assert "electorate" not in document
        assert "notification" not in document
        assert document["quorum"] == 0
        # server timer for a 600 s mute effect = owner mute range (10 min)
        assert document["poll"]["duration_seconds"] == 600
        assert document["decision_mode"] == policy.DECISION_POLL
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_existing_restriction_is_a_server_capability_fact():
    class _Bot:
        async def get_chat_member(self, *, chat_id, user_id):
            return SimpleNamespace(
                status="restricted", is_member=True,
                until_date=1700,
                permissions=SimpleNamespace(can_send_messages=False))

    equal = await moderation.existing_restriction_state(
        _Bot(), chat_id=1, user_id=2, capability="mute",
        duration_seconds=600, now=1000)
    weaker = await moderation.existing_restriction_state(
        _Bot(), chat_id=1, user_id=2, capability="mute",
        duration_seconds=2000, now=1000)
    assert equal == "equal_or_stronger"
    assert weaker == "weaker"


def test_decision_mode_is_always_poll_regardless_of_size_and_electorate():
    plan_input, reason = conditions.build_plan_input(
        chat_id=sim.DEFAULT_CHAT, capability="personality_change",
        duration_seconds=None, cadence=1, target_scope="chat",
        target_user_id=None, target_present=True,
        initiator_user_id=sim.DEFAULT_OWNER, initiator_is_owner=True,
        profile=profile(eligible=3, participant=4, confirmed=3),
        bot_rights={"can_send_polls": True}, now=100)
    assert reason == ""
    # Unreachable quorum / tiny chat / owner initiator no longer select a
    # direct-owner or unpublishable route: the single rule is a poll.
    assert policy.resolve_decision_mode(
        plan_input, required=7, voter_upper_bound=3,
        participant_count=4) == policy.DECISION_POLL
    plan_input["action"]["initiator_is_owner"] = False
    plan_input["initiator"]["initiator_is_owner"] = False
    assert policy.resolve_decision_mode(
        plan_input, required=7, voter_upper_bound=3,
        participant_count=4) == policy.DECISION_POLL


def test_active_vote_conflict_uses_the_same_opaque_target_key():
    plan_input, reason = conditions.build_plan_input(
        chat_id=sim.DEFAULT_CHAT, capability="mute", duration_seconds=600,
        cadence=1, target_scope="member",
        target_user_id=sim.DEFAULT_TARGET, target_present=True,
        initiator_user_id=sim.DEFAULT_BUYER, initiator_is_owner=False,
        profile=profile(), bot_rights={"can_restrict_members": True}, now=100)
    assert reason == ""
    target_key = plan_input["action"]["target_key"]
    plan_input["active_votes"] = [
        {"vote_id": "other", "target_key": target_key,
         "target_scope": "member", "opens_at": 1, "closes_at": 2,
         "state": "open"}]
    plan = make_plan()
    validation = policy.VotePolicyValidator().validate(plan, plan_input)
    assert not validation.ok
    assert any(issue.code == policy.REASON_CONFLICTING_VOTE
               for issue in validation.issues)


def test_already_restricted_target_is_rejected_by_validator():
    plan_input, reason = conditions.build_plan_input(
        chat_id=sim.DEFAULT_CHAT, capability="mute", duration_seconds=600,
        cadence=1, target_scope="member",
        target_user_id=sim.DEFAULT_TARGET, target_present=True,
        initiator_user_id=sim.DEFAULT_BUYER, initiator_is_owner=False,
        profile=profile(), bot_rights={"can_restrict_members": True}, now=100,
        already_restricted=True)
    assert reason == ""
    plan = make_plan()
    validation = policy.VotePolicyValidator().validate(plan, plan_input)
    assert not validation.ok
    assert any(issue.code == policy.REASON_ALREADY_RESTRICTED
               for issue in validation.issues)


# ── real store / lifecycle ─────────────────────────────────────────────────
async def _stack(tmp_path, *, price: int = 0, member_count: int = 6,
                 members: dict | None = None,
                 owner: int | None = sim.DEFAULT_OWNER,
                 persona=None):
    return await sim.build_stack(
        tmp_path, price=price, member_count=member_count,
        members=members or {sim.DEFAULT_TARGET: "member",
                            sim.DEFAULT_BUYER: "member"},
        owner_id=owner, persona=persona)


class _SlowPersona(sim.TestPersonaPort):
    """Persona write takes virtual time; term must start after the write."""

    def __init__(self, clock: dict[str, int]):
        super().__init__()
        self._clock = clock

    async def write(self, chat_id, overrides, expected_updated_at):
        self._clock["now"] += 100
        return await super().write(chat_id, overrides, expected_updated_at)


class _PlannerLLM:
    """Controllable structured planner output (independent of user text)."""

    def __init__(self, payload: dict | None = None):
        self.payload = payload
        self.calls = 0

    async def generate_with_metadata(self, messages, **kwargs):
        self.calls += 1
        data = self.payload or {
                "schema": "vote_plan/v1",
                "urgency": "normal",
                "impact": "moderate",
                "reversibility": "high",
                "poll_duration_seconds": 300,
                "quorum": 3,
                "approval_threshold": {
                    "numerator": 1, "denominator": 2,
                    "comparison": "strictly_greater"},
                "minimum_open_seconds": 60,
                "early_completion": False,
                "notification_strategy": "recently_active",
                "pin_important": False,
                "reminder_strategy": "none",
                "proposal_validity_seconds": 300,
                "rationale": "Короткое обратимое действие.",
            }
        return SimpleNamespace(text=json.dumps(data, ensure_ascii=False))


async def _publish_v60(stack, document, *, product=ProductKey.MODERATION,
                       duration: int = 600, price: int = 0):
    order = await sim.purchase(
        stack, product, price=price, duration_seconds=duration,
        target=(sim.moderation_target(duration_seconds=duration)
                if product is ProductKey.MODERATION else
                sim.personality_target(text="Новая личность")),
        vote_policy=document)
    await sim.publish_via_worker(stack)
    return order, sim.latest_vote(stack, order.order_id)


def _restore_legacy_vote(stack, document, *, order, grant_id,
                        decision_mode=None, closes_at=None,
                        buyer=sim.DEFAULT_BUYER,
                        owner_id=sim.DEFAULT_OWNER):
    """Insert an already-existing durable row (created before deployment).

    A NEW publication is always a single-rule poll. The frozen legacy owner-
    confirmation path can only be exercised on a row that already existed.
    """
    effect = (document.get("effect")
              if isinstance(document.get("effect"), dict) else {})
    target = (document.get("target")
              if isinstance(document.get("target"), dict) else {})
    draft = moderation.IntentDraft(
        capability=str(effect.get("capability") or "mute"),
        target_user_id=target.get("user_id"),
        target_label=str(target.get("label") or ""),
        target_username=str(target.get("username") or ""),
        target_message_id=target.get("message_id"),
        duration_seconds=effect.get("duration_seconds"),
        indefinite=bool(effect.get("indefinite")),
        cadence=int(effect.get("cadence") or 1),
        match_media=str(effect.get("match_media") or ""),
        schedule=effect.get("schedule"),
        effect_duration_seconds=effect.get("effect_duration_seconds"),
        reason="", proposal_text="legacy")
    intent = draft.as_intent()
    intent.update({
        "decision_mode": (decision_mode
                          or str(document.get("decision_mode") or "poll")),
        "policy_id": str(document.get("policy_id") or ""),
        "approval": dict(document.get("approval") or {}),
        "minimum_open_seconds": int(
            (document.get("poll") or {}).get("minimum_open_seconds") or 0),
        "early_completion": False,
        "proposal_validity_seconds": int(
            document.get("validity_seconds") or 0),
        "initiator_user_id": int(buyer),
        "initiator_is_owner": bool(owner_id is not None
                                   and int(buyer) == int(owner_id)),
        "owner_user_id": owner_id,
        "indefinite": bool(effect.get("indefinite")),
        "cadence": effect.get("cadence"),
        "match_media": effect.get("match_media"),
        "schedule": effect.get("schedule"),
        "effect_duration_seconds": effect.get("effect_duration_seconds"),
    })
    if target.get("message_id") is not None:
        intent["message_id"] = target["message_id"]
    moment = int(stack.clock["now"])
    vote_id = f"legacy-{order.order_id[-6:]}"
    row = votes.VoteRecord(
        vote_id=vote_id, kind=votes.KIND_MODERATION, order_id=order.order_id,
        grant_id=str(grant_id), chat_id=sim.DEFAULT_CHAT,
        scope_key=f"chat:{sim.DEFAULT_CHAT}", buyer_user_id=int(buyer),
        revision=int(order.quote.revision), state=votes.VOTE_OPEN,
        intent=intent, question="legacy vote", description="",
        proposal_text="legacy", poll_id="", message_id=None,
        control_message_id=None,
        closes_at=(int(closes_at) if closes_at is not None
                   else moment + 600),
        created_at=moment, updated_at=moment, result={},
        policy=dict(document),
        policy_hash=str(document.get("policy_id") or ""),
        policy_schema_version=60, opens_at=moment, valid_until=None)
    assert stack.vote_store.create(row)
    return row


@pytest.mark.asyncio
async def test_v60_publication_freezes_conditions_and_refuses_early_close(
        tmp_path):
    stack = await _stack(tmp_path, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(poll=30, min_open=5, validity=300)
        order, vote = await _publish_v60(stack, document)
        assert vote.state == votes.VOTE_OPEN
        assert vote.policy_schema_version == 60
        assert vote.policy_hash == document["policy_id"]
        assert vote.closes_at - vote.opens_at == 30
        assert vote.valid_until == vote.opens_at + 300
        assert order.quote.terms["vote_policy_snapshot"]["policy_id"] == \
            document["policy_id"]
        # The retired adaptive notification fields are not part of the active
        # contract; the native pin is the only notification.  The legacy
        # columns remain for old databases but keep their defaults for a new
        # row (nothing in the runtime writes or reads them).
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT notification_json, notified_at, reminded_at FROM "
            "shop_votes WHERE vote_id=?", (vote.vote_id,))
        assert tuple(await cursor.fetchone()) == ("{}", None, None)
        for uid in (11, 12, 13):
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        # Early close is refused even with quorum and majority.
        assert await stack.finalize(vote.vote_id) is False
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_OPEN
        stack.advance(31)
        assert await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.intent.get("single_rule") is True
        assert "quorum" not in fresh.result
        assert len(stack.session.restricted) == 1
        assert stack.session.restricted[0]["user_id"] == sim.DEFAULT_TARGET
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_publish_creates_no_notification_outbox(tmp_path):
    # Owner contract (2026-12-09): the native pin is the only notification and
    # the retired mass-mention outbox is gone from the schema entirely.
    stack = await _stack(tmp_path, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(poll=30, min_open=5, validity=300)
        order, vote = await _publish_v60(stack, document)
        conn = getattr(stack.db, "db", stack.db)
        cursor = await conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' "
            "AND name='shop_vote_notifications'")
        assert await cursor.fetchone() is None
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_quorum_short_and_tie_are_rejected_without_execution(
        tmp_path):
    stack = await _stack(tmp_path, member_count=4, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        # Light: floor 2; 1 yes + 1 no reaches quorum but is a tie.
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=60, eligible=3, poll=10,
                                 min_open=2, validity=30)
        order, vote = await _publish_v60(stack, document, duration=60)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_NO)
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_REJECTED
        assert fresh.result["reason"] == "tie"
        assert fresh.result["yes"] == 1 and fresh.result["no"] == 1
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_change_retract_and_duplicate_are_counted_once(tmp_path):
    stack = await _stack(tmp_path, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=60, eligible=4, poll=10,
                                 min_open=2, validity=30, quorum=3)
        order, vote = await _publish_v60(stack, document, duration=60)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        # change one, retract another, replay the third (duplicate)
        await stack.cast(vote.vote_id, 11, votes.OPTION_NO)
        await stack.cast(vote.vote_id, 12, None)
        await stack.cast(vote.vote_id, 13, votes.OPTION_YES)
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.result["yes"] == 1
        assert fresh.result["no"] == 1
        assert fresh.result["valid"] == 2
        assert fresh.state == votes.VOTE_REJECTED
        assert fresh.result["reason"] == "tie"
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_expired_validity_fails_before_any_effect(tmp_path):
    stack = await _stack(tmp_path, price=75, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=60, eligible=4, poll=10,
                                 min_open=2, validity=10, quorum=2)
        order, vote = await _publish_v60(
            stack, document, duration=60, price=75)
        reservation_key = moderation_pricing_resource_key(
            sim.DEFAULT_CHAT, sim.DEFAULT_TARGET)
        stack.shop_store.reserve_moderation_restriction(
            reservation_key, int(stack.clock["now"]) + 3600,
            order_id=order.order_id, now=int(stack.clock["now"]))
        assert stack.shop_store.moderation_reserved_until(
            reservation_key, now=int(stack.clock["now"])) is not None
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.advance(11)       # validity elapsed before finalization
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "proposal_expired"
        assert stack.shop_store.moderation_reserved_until(
            reservation_key, now=int(stack.clock["now"])) is None
        assert stack.session.restricted == []
        outbox = stack.shop_store.outbox_entries()
        assert outbox and outbox[0].requires_refund is True
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_concurrent_finalizers_execute_once(tmp_path):
    stack = await _stack(tmp_path, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=60, eligible=4, poll=10,
                                 min_open=2, validity=60, quorum=2)
        order, vote = await _publish_v60(stack, document, duration=60)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.advance(11)
        results = await asyncio.gather(
            stack.lifecycle.finalize_vote(vote.vote_id),
            stack.lifecycle.finalize_vote(vote.vote_id),
            return_exceptions=True)
        assert results.count(True) <= 1
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_restart_does_not_execute_twice(tmp_path):
    stack = await _stack(tmp_path, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=60, eligible=4, poll=10,
                                 min_open=2, validity=60, quorum=2)
        order, vote = await _publish_v60(stack, document, duration=60)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.advance(11)
        stack = await sim.restart(stack)
        await stack.lifecycle.finalize_due()
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_EXECUTED
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def _legacy_owner_row(stack, *, price: int = 0, closes_at=None,
                            buyer: int = sim.DEFAULT_BUYER):
    document = make_document(
        class_key=policy.CLASS_LIGHT, duration=60, eligible=2,
        poll=10, min_open=2, validity=30,
        decision_mode=policy.DECISION_MICROGROUP)
    order = await sim.purchase(
        stack, ProductKey.MODERATION, price=price, duration_seconds=60,
        target=sim.moderation_target(duration_seconds=60))
    grant_id = await sim.grant_id_for_order(stack, order.order_id)
    vote = _restore_legacy_vote(
        stack, document, order=order, grant_id=grant_id,
        decision_mode=votes.DECISION_OWNER_CONFIRMATION,
        closes_at=closes_at, buyer=buyer)
    return order, vote


@pytest.mark.asyncio
async def test_v60_owner_confirmation_preserves_creator_only_approval(
        tmp_path):
    stack = await _stack(tmp_path, member_count=3, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member"},
        owner=sim.DEFAULT_OWNER)
    try:
        order, vote = await _legacy_owner_row(stack)
        assert vote.state == votes.VOTE_OPEN
        assert vote.intent["decision_mode"] == votes.DECISION_OWNER_CONFIRMATION
        # Non-owner cannot self-approve.
        denied = await stack.lifecycle.owner_decision(
            vote.vote_id, actor_user_id=sim.DEFAULT_BUYER,
            chat_id=sim.DEFAULT_CHAT, approve=True)
        assert denied.ok is False and denied.reason == "not_owner"
        approved = await stack.lifecycle.owner_decision(
            vote.vote_id, actor_user_id=sim.DEFAULT_OWNER,
            chat_id=sim.DEFAULT_CHAT, approve=True)
        assert approved.ok is True and approved.executed is True
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_owner_rejection_revokes_grant_with_owner_reason(tmp_path):
    stack = await _stack(tmp_path, member_count=3, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member"},
        owner=sim.DEFAULT_OWNER)
    try:
        order, vote = await _legacy_owner_row(stack)
        rejected = await stack.lifecycle.owner_decision(
            vote.vote_id, actor_user_id=sim.DEFAULT_OWNER,
            chat_id=sim.DEFAULT_CHAT, approve=False)
        assert rejected.ok is True
        assert rejected.executed is False
        grant = await _grant(stack, order.order_id)
        assert grant.state == action_grants.STATE_REVOKED
        assert grant.reason == "owner_rejected"
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_owner_timeout_is_not_rendered_as_rejection(tmp_path):
    stack = await _stack(tmp_path, member_count=3, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member"},
        owner=sim.DEFAULT_OWNER)
    try:
        moment = int(stack.clock["now"])
        _order, vote = await _legacy_owner_row(stack, closes_at=moment - 1)
        expired = await stack.lifecycle.owner_decision(
            vote.vote_id, actor_user_id=sim.DEFAULT_OWNER,
            chat_id=sim.DEFAULT_CHAT, approve=True)
        assert expired.ok is False and expired.reason == "expired"
        row = stack.vote_store.get(vote.vote_id)
        assert row.state == votes.VOTE_REJECTED
        assert row.failure_reason == "owner_confirmation_missing"
        texts = [str(m.get("text") or "") for m in stack.session.messages]
        assert any("не подтвердил" in text for text in texts), texts
        assert not any("отклонил" in text.lower() for text in texts), texts
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_owner_active_rejection_names_the_rejecting_owner(
        tmp_path):
    stack = await _stack(tmp_path, member_count=3, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member"},
        owner=sim.DEFAULT_OWNER)
    try:
        _order, vote = await _legacy_owner_row(stack)
        rejected = await stack.lifecycle.owner_decision(
            vote.vote_id, actor_user_id=sim.DEFAULT_OWNER,
            chat_id=sim.DEFAULT_CHAT, approve=False)
        assert rejected.ok is True
        row = stack.vote_store.get(vote.vote_id)
        assert row.result["rejected_by"] == sim.DEFAULT_OWNER
        texts = [str(m.get("text") or "") for m in stack.session.messages]
        rejected_texts = [text for text in texts if "отклонил" in text.lower()]
        assert rejected_texts, texts
        assert any(str(sim.DEFAULT_OWNER) in text
                   or "U9001" in text for text in rejected_texts), rejected_texts
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_owner_rejection_refunds_paid_order(tmp_path):
    stack = await _stack(tmp_path, price=75, member_count=3, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member"},
        owner=sim.DEFAULT_OWNER)
    try:
        order, vote = await _legacy_owner_row(stack, price=75)
        rejected = await stack.lifecycle.owner_decision(
            vote.vote_id, actor_user_id=sim.DEFAULT_OWNER,
            chat_id=sim.DEFAULT_CHAT, approve=False)
        assert rejected.ok is True
        outbox = [entry for entry in stack.shop_store.outbox_entries()
                  if getattr(entry, "requires_refund", False)]
        assert len(outbox) == 1
        assert stack.shop_store.get(order.order_id).financial_state \
            is FinancialState.REFUND_PENDING
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_purchase_is_explicitly_marked_fallback(tmp_path):
    stack = await _stack(tmp_path, member_count=5)
    try:
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600))
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        assert vote.policy_schema_version == 0
        assert vote.policy_hash == ""
        assert vote.intent.get("legacy_fixed_policy") is True
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_purchase_ignores_mutable_quorum_for_new_rows(
        tmp_path, monkeypatch):
    monkeypatch.setattr(
        lifecycle_mod, "vote_policy",
        lambda: votes.VotePolicy(poll_seconds=600, quorum=3))
    stack = await _stack(tmp_path, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600))
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, order.order_id)
        assert vote.intent.get("legacy_fixed_policy") is True
        assert vote.intent.get("single_rule") is True
        # Configured quorum=3 must not reject a new no-fixation 1:0 vote.
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(601)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert "quorum" not in fresh.result
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_purchase_still_completes_on_its_stored_conditions(
        tmp_path):
    stack = await _stack(tmp_path, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(
            class_key=policy.CLASS_LIGHT, duration=60, eligible=3,
            poll=30, min_open=5, validity=300, quorum=3)
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=60,
            target=sim.moderation_target(duration_seconds=60))
        grant_id = await sim.grant_id_for_order(stack, order.order_id)
        vote = _restore_legacy_vote(stack, document, order=order,
                                   grant_id=grant_id)
        now = int(stack.clock["now"])
        tally, reason = await stack.lifecycle._tally(
            vote, [_ballot(vote.vote_id, 11, votes.OPTION_YES,
                           updated_at=now)])
        assert reason == "quorum_short"
        assert tally["approved"] is False
        assert tally["quorum"] == 3
        tally2, reason2 = await stack.lifecycle._tally(
            vote, [
                _ballot(vote.vote_id, 11, votes.OPTION_YES, updated_at=now),
                _ballot(vote.vote_id, 12, votes.OPTION_YES, updated_at=now),
                _ballot(vote.vote_id, 13, votes.OPTION_YES, updated_at=now),
            ])
        assert reason2 == ""
        assert tally2["approved"] is True
        assert tally2["quorum"] == 3
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_frozen_two_thirds_threshold_rejects_60_percent(tmp_path):
    stack = await _stack(tmp_path, member_count=8, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member", 14: "member",
        15: "member"})
    try:
        document = make_document(
            class_key=policy.CLASS_SERIOUS, duration=86400, eligible=7,
            poll=30, min_open=5, validity=300, quorum=5,
            profile_data=profile(eligible=7, participant=8, confirmed=6))
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=86400,
            target=sim.moderation_target(duration_seconds=86400))
        grant_id = await sim.grant_id_for_order(stack, order.order_id)
        vote = _restore_legacy_vote(stack, document, order=order,
                                   grant_id=grant_id)
        now = int(stack.clock["now"])
        tally, reason = await stack.lifecycle._tally(
            vote, [
                _ballot(vote.vote_id, 11, votes.OPTION_YES, updated_at=now),
                _ballot(vote.vote_id, 12, votes.OPTION_YES, updated_at=now),
                _ballot(vote.vote_id, 13, votes.OPTION_YES, updated_at=now),
                _ballot(vote.vote_id, 14, votes.OPTION_NO, updated_at=now),
                _ballot(vote.vote_id, 15, votes.OPTION_NO, updated_at=now),
            ])
        assert reason == "vote_not_passed"
        assert tally["valid"] == 5
        assert tally["yes"] == 3 and tally["no"] == 2
        assert tally["approved"] is False
        # Four of five crosses the frozen two-thirds threshold.
        tally2, reason2 = await stack.lifecycle._tally(
            vote, [
                _ballot(vote.vote_id, 11, votes.OPTION_YES, updated_at=now),
                _ballot(vote.vote_id, 12, votes.OPTION_YES, updated_at=now),
                _ballot(vote.vote_id, 13, votes.OPTION_YES, updated_at=now),
                _ballot(vote.vote_id, 14, votes.OPTION_YES, updated_at=now),
                _ballot(vote.vote_id, 15, votes.OPTION_NO, updated_at=now),
            ])
        assert reason2 == ""
        assert tally2["approved"] is True
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_self_close_without_total_approves_period_ballots(
        tmp_path):
    """Poll 909: total=None at the declared deadline must still tally.

    One stored FOR ballot and a quorum-free policy approve the action; the
    native aggregate is not required and no grace wait is allowed.
    """
    stack = await _stack(tmp_path, price=75, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=0)
        order, vote = await _publish_v60(
            stack, document, duration=600, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.session.stop_poll_raises = True
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED, (
            fresh.failure_reason, dict(fresh.result or {}))
        assert fresh.result["yes"] == 1 and fresh.result["no"] == 0
        assert fresh.result["approved"] is True
        assert fresh.result["native_total"] is None
        assert fresh.result["tally_source"] == "durable_period_ballots"
        assert fresh.result["period_recorded"] == 1
        assert [r["user_id"] for r in stack.session.restricted] \
            == [sim.DEFAULT_TARGET]
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        approved_grant = await _grant(stack, order.order_id)
        assert approved_grant.state != action_grants.STATE_REVOKED
        # Idempotent: another tick/recovery does not execute or announce twice.
        await stack.lifecycle.finalize_due()
        await stack.lifecycle.recover_stale()
        assert len(stack.session.restricted) == 1
        assert len([m for m in stack.session.messages
                    if "Голосование прошло" in str(m.get("text", ""))]) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_self_close_rejects_without_effect_and_refunds(tmp_path):
    stack = await _stack(tmp_path, price=75, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=0)
        order, vote = await _publish_v60(
            stack, document, duration=600, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_NO)
        stack.session.stop_poll_raises = True
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_REJECTED
        assert fresh.result["yes"] == 0 and fresh.result["no"] == 1
        assert fresh.result["period_recorded"] == 1
        assert stack.session.restricted == []
        fresh_order = stack.shop_store.get(order.order_id)
        assert fresh_order.financial_state is FinancialState.REFUND_PENDING
        outbox = stack.shop_store.outbox_entries()
        assert outbox
        rejected_grant = await _grant(stack, order.order_id)
        assert rejected_grant.state == action_grants.STATE_REVOKED
        assert rejected_grant.reason == "vote_not_passed"
        rejected_generation = rejected_grant.generation
        assert any("Голосование не прошло" in str(m.get("text", ""))
                   for m in stack.session.messages)
        # Idempotent: no second refund/result/revoke on later recovery ticks.
        await stack.lifecycle.finalize_due()
        await stack.lifecycle.recover_stale()
        assert len(stack.shop_store.outbox_entries()) == len(outbox)
        still_rejected = await _grant(stack, order.order_id)
        assert still_rejected.state == action_grants.STATE_REVOKED
        assert still_rejected.generation == rejected_generation
        assert len([m for m in stack.session.messages
                    if "Голосование не прошло" in str(m.get("text", ""))]) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_self_close_tie_is_rejected(tmp_path):
    stack = await _stack(tmp_path, price=0, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=0)
        order, vote = await _publish_v60(
            stack, document, duration=600, price=0)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_NO)
        stack.session.stop_poll_raises = True
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_REJECTED
        assert fresh.result["yes"] == 1 and fresh.result["no"] == 1
        assert fresh.result["reason"] == "tie"
        assert stack.session.restricted == []
        tie_grant = await _grant(stack, order.order_id)
        assert tie_grant.state == action_grants.STATE_REVOKED
        assert tie_grant.reason == "tie"
        assert any("завершилось ничьей: 1 за, 1 против."
                   in str(m.get("text", ""))
                   for m in stack.session.messages)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_self_close_no_votes_is_rejected(tmp_path):
    stack = await _stack(tmp_path, price=0, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=0)
        order, vote = await _publish_v60(
            stack, document, duration=600, price=0)
        stack.session.stop_poll_raises = True
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_REJECTED
        assert fresh.result["yes"] == 0 and fresh.result["no"] == 0
        assert fresh.result["reason"] == "no_votes"
        assert stack.session.restricted == []
        no_votes_grant = await _grant(stack, order.order_id)
        assert no_votes_grant.state == action_grants.STATE_REVOKED
        assert no_votes_grant.reason == "no_votes"
        assert any("никто не участвовал" in str(m.get("text", ""))
                   for m in stack.session.messages)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_self_close_excludes_late_answer(tmp_path):
    stack = await _stack(tmp_path, price=0, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=0)
        order, vote = await _publish_v60(
            stack, document, duration=600, price=0)
        # Exactly at the declared deadline is still inside the voting period.
        stack.advance(10)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(1)
        # Still OPEN until finalization; this answer is inside the transport
        # window but outside the declared voting period.
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.session.stop_poll_raises = True
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["yes"] == 1 and fresh.result["no"] == 0
        assert fresh.result["period_recorded"] == 1
        assert fresh.result["late_excluded"] == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_self_close_known_total_ignores_late_ballot(tmp_path):
    """A late ballot is excluded but must not fail a closed native total."""
    stack = await _stack(tmp_path, price=75, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=0)
        order, vote = await _publish_v60(
            stack, document, duration=600, price=75)
        stack.advance(10)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(1)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        # Telegram's closed snapshot knows one voter; the late second answer
        # is already outside the voting period.
        assert stack.lifecycle.record_poll_closed(
            vote.poll_id, native_total=1)
        stack.session.stop_poll_raises = True
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED, (
            fresh.failure_reason, dict(fresh.result or {}))
        assert fresh.result["yes"] == 1 and fresh.result["no"] == 0
        assert fresh.result["native_total"] == 1
        assert fresh.result["period_recorded"] == 1
        assert fresh.result["late_excluded"] == 1
        assert stack.shop_store.outbox_entries() == []
        assert [r["user_id"] for r in stack.session.restricted] \
            == [sim.DEFAULT_TARGET]
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_vote_text_has_no_mentions_or_mass_tags(tmp_path):
    stack = await _stack(tmp_path, price=0, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=0)
        order, vote = await _publish_v60(
            stack, document, duration=600, price=0)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.session.stop_poll_raises = True
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        texts = [str(p.get("question", ""))
                 for p in stack.session.polls.values()]
        texts.extend(str(m.get("text", "")) for m in stack.session.messages)
        assert texts
        assert all("@" not in text for text in texts), texts
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_restart_during_finalize_tallies_once(tmp_path):
    stack = await _stack(tmp_path, price=75, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=0)
        order, vote = await _publish_v60(
            stack, document, duration=600, price=75)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.session.stop_poll_raises = True
        stack.advance(11)
        # Crash after open→finalizing, before the tally/effect.
        assert stack.vote_store.transition(
            vote.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_FINALIZING)
        stack.advance(lifecycle_mod.FINALIZING_STALE_SECONDS + 1)
        stack = await sim.restart(stack)
        stack.session.stop_poll_raises = True
        await stack.lifecycle.recover_stale()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["yes"] == 1 and fresh.result["no"] == 0
        assert len(stack.session.restricted) == 1
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        await stack.lifecycle.recover_stale()
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_buyer_cancel_and_lost_rights_never_execute(tmp_path):
    stack = await _stack(tmp_path, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=60, quorum=2)
        order, vote = await _publish_v60(stack, document)
        cancelled = await stack.lifecycle.cancel(
            vote.vote_id, actor_user_id=sim.DEFAULT_BUYER)
        assert cancelled.ok is True
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_CANCELLED
        cancelled_grant = await _grant(stack, order.order_id)
        assert cancelled_grant.state == action_grants.STATE_REVOKED
        assert cancelled_grant.reason == "vote_cancelled"
    finally:
        await stack.close()

    (tmp_path / "rights").mkdir()
    stack = await _stack(tmp_path / "rights", member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=60, quorum=2)
        order, vote = await _publish_v60(stack, document)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.session.bot_can_restrict = False
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason.startswith("target:bot_cannot_restrict")
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_buyer_cannot_cancel_poll_after_closes_at(tmp_path):
    stack = await _stack(tmp_path, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=60, quorum=2)
        order, vote = await _publish_v60(stack, document)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_NO)
        stack.advance(11)       # poll has closed; worker has not finalized yet
        denied = await stack.lifecycle.cancel(
            vote.vote_id, actor_user_id=sim.DEFAULT_BUYER)
        assert denied.ok is False
        assert denied.reason == "not_cancellable"
        assert stack.vote_store.get(vote.vote_id).state == votes.VOTE_OPEN
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_REJECTED
        assert fresh.result["reason"] == "tie"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_quorum_mismatch_fails_closed_never_false_approve(
        tmp_path):
    """Reviewer counterexample: quorum/majority move in opposite directions.

    Frozen legacy quorum=11, known durable 6 FOR / 4 AGAINST, lost native
    1 FOR / 1 AGAINST (native total 12, options [7,5]).  Corner bounds
    (6,5) and (7,4) both satisfy quorum+strict majority, but if the lost
    ballots are ineligible the real total is 10 < quorum -> reject.  Such
    legacy quorum mismatches must fail closed, never approve.
    """
    members = {sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member"}
    members.update({uid: "member" for uid in range(11, 21)})
    stack = await _stack(tmp_path, member_count=25, members=members)
    try:
        document = make_document(
            class_key=policy.CLASS_LIGHT, duration=600, eligible=11,
            poll=30, min_open=2, validity=300, quorum=11,
            profile_data=profile(eligible=11, participant=12, confirmed=11))
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=0, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600))
        grant_id = await sim.grant_id_for_order(stack, order.order_id)
        effect = document.get("effect") or {}
        target = document.get("target") or {}
        draft = moderation.IntentDraft(
            capability=str(effect.get("capability") or "mute"),
            target_user_id=target.get("user_id"),
            target_label=str(target.get("label") or ""),
            target_username=str(target.get("username") or ""),
            target_message_id=target.get("message_id"),
            duration_seconds=effect.get("duration_seconds"),
            indefinite=bool(effect.get("indefinite")),
            cadence=int(effect.get("cadence") or 1),
            reason="", proposal_text="legacy")
        intent = draft.as_intent()
        intent.update({
            "decision_mode": "poll",
            "policy_id": str(document.get("policy_id") or ""),
            "approval": dict(document.get("approval") or {}),
            "minimum_open_seconds": 2,
            "early_completion": False,
            "proposal_validity_seconds": 300,
            "initiator_user_id": sim.DEFAULT_BUYER,
            "initiator_is_owner": False,
        })
        poll_id = "legacy-poll-1"
        message_id = 777
        moment = int(stack.clock["now"])
        vote = votes.VoteRecord(
            vote_id="legacy-quorum-1", kind=votes.KIND_MODERATION,
            order_id=order.order_id, grant_id=str(grant_id),
            chat_id=sim.DEFAULT_CHAT, scope_key=f"chat:{sim.DEFAULT_CHAT}",
            buyer_user_id=sim.DEFAULT_BUYER,
            revision=int(order.quote.revision), state=votes.VOTE_OPEN,
            intent=intent, question="legacy vote", description="",
            proposal_text="legacy", poll_id=poll_id, message_id=message_id,
            closes_at=moment + 30, created_at=moment, updated_at=moment,
            result={}, policy=dict(document),
            policy_hash=str(document.get("policy_id") or ""),
            policy_schema_version=60, opens_at=moment, valid_until=None)
        assert stack.vote_store.create(vote)
        stack.session.polls[poll_id] = {
            "chat_id": sim.DEFAULT_CHAT, "message_id": message_id,
            "question": "legacy", "options": ["За", "Против"],
            "ballots": {},
        }
        stack.session.poll_by_message[message_id] = poll_id
        vote = stack.vote_store.get(vote.vote_id)
        assert vote.poll_id == poll_id and vote.message_id == message_id
        assert not bool(vote.intent.get("single_rule"))
        for uid in list(range(11, 17)):          # 6 FOR
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        for uid in list(range(17, 21)):          # 4 AGAINST
            await stack.cast(vote.vote_id, uid, votes.OPTION_NO)
        # Lost native ballots: 1 FOR + 1 AGAINST -> native [7,5], total 12.
        stack.session.polls[poll_id]["ballots"][901] = (votes.OPTION_YES,)
        stack.session.polls[poll_id]["ballots"][902] = (votes.OPTION_NO,)
        assert stack.lifecycle.record_poll_closed(
            poll_id, native_total=12, native_options=[7, 5]) is True
        stack.session.stop_poll_raises = True
        stack.advance(31)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "incomplete_ballots"
        assert fresh.result["reconciliation"] == (
            "legacy_quorum_mismatch_fail_closed")
        assert "approved" not in fresh.result
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_native_total_mismatch_is_failed_with_attention(tmp_path):
    stack = await _stack(tmp_path, price=75, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=60, quorum=2)
        order, vote = await _publish_v60(
            stack, document, price=75)
        reservation_key = moderation_pricing_resource_key(
            sim.DEFAULT_CHAT, sim.DEFAULT_TARGET)
        stack.shop_store.reserve_moderation_restriction(
            reservation_key, int(stack.clock["now"]) + 3600,
            order_id=order.order_id, now=int(stack.clock["now"]))
        assert stack.shop_store.moderation_reserved_until(
            reservation_key, now=int(stack.clock["now"])) is not None
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_NO)
        # Telegram knows one more FOR ballot than the durable event stream
        # (lost poll_answer).  Recorded 1:1 is a tie; the lost ballot could
        # make it 2:1 approved (if eligible) or stay 1:1 (if not), so the
        # exact outcome is not reliably confirmable and must fail honestly.
        stack.session.polls[vote.poll_id]["ballots"][99] = (0,)
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "incomplete_ballots"
        assert fresh.result["reason"] == "incomplete_ballots"
        assert fresh.result["native_total"] == 3
        assert fresh.result["native_options"] == [2, 1]
        assert fresh.result["recorded"] == 2
        assert stack.session.restricted == []
        assert stack.shop_store.moderation_reserved_until(
            reservation_key, now=int(stack.clock["now"])) is None
        entries = stack.shop_store.entries_for_order(order.order_id)
        attention = [entry for entry in entries
                     if getattr(entry.kind, "value", entry.kind)
                     == "refund_attention"]
        assert attention, entries
        assert stack.shop_store.outbox_entries() == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_personality_term_starts_after_persona_write(tmp_path):
    persona = _SlowPersona({})
    stack = await _stack(tmp_path, member_count=7, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member", 14: "member",
        15: "member"}, persona=persona)
    persona._clock = stack.clock
    try:
        document = make_document(
            class_key=policy.CLASS_SERIOUS, capability="personality_change",
            duration=86400, target=None, scope="chat", eligible=6,
            poll=10, min_open=2, validity=60, quorum=5)
        order, vote = await _publish_v60(
            stack, document, product=ProductKey.PERSONALITY_VOTE,
            duration=86400)
        for uid in (11, 12, 13, 14, 15):
            await stack.cast(vote.vote_id, uid, votes.OPTION_YES)
        stack.advance(11)
        before = int(stack.clock["now"])
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.role_until == before + 100 + 86400
        assert stack.persona.writes
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_target_left_before_execution_defers_without_refund(
        tmp_path):
    stack = await _stack(tmp_path, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=60, quorum=2)
        order, vote = await _publish_v60(stack, document)
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.session.members[sim.DEFAULT_TARGET] = "left"
        stack.advance(11)
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["effect_state"] == "deferred"
        assert fresh.result.get("deferred_directive_id")
        assert stack.session.members[sim.DEFAULT_TARGET] == "left"
        assert stack.shop_store.get(order.order_id).status \
            is OrderStatus.DELIVERED
        assert stack.shop_store.outbox_entries() == []
    finally:
        await stack.close()


# ── durability / immutability ─────────────────────────────────────────────
def test_v60_rows_cannot_be_tampered_or_replaced(tmp_path):
    path = str(tmp_path / "immutable.db")
    document = make_document()
    store = votes.ShopVoteStore(path)
    try:
        now = int(time.time())
        record = votes.VoteRecord(
            vote_id="v60", kind=votes.KIND_MODERATION, order_id="o1",
            grant_id="g1", chat_id=sim.DEFAULT_CHAT,
            scope_key=f"chat:{sim.DEFAULT_CHAT}",
            buyer_user_id=sim.DEFAULT_BUYER, revision=1,
            state=votes.VOTE_PUBLISHING, intent={"capability": "mute"},
            question="q", created_at=now, updated_at=now,
            policy=document, policy_hash=document["policy_id"],
            policy_schema_version=60, opens_at=now)
        assert store.create(record) is True
        with pytest.raises(sqlite3.IntegrityError):
            store._conn.execute(
                "UPDATE shop_votes SET policy_json='{}' WHERE vote_id='v60'")
        with pytest.raises(sqlite3.IntegrityError):
            store._conn.execute("DELETE FROM shop_votes WHERE vote_id='v60'")
        with pytest.raises(sqlite3.IntegrityError):
            store._conn.execute(
                "INSERT OR REPLACE INTO shop_votes (vote_id, kind, order_id, "
                "grant_id, chat_id, scope_key, buyer_user_id, revision, state, "
                "created_at, updated_at) VALUES "
                "('v61','moderation','o1','g2',-1,'chat:-1',1,1,'open',1,1)")
        assert store.get("v60") is not None
        assert store.get("v61") is None
    finally:
        store.close()


def test_v55_database_is_additively_upgraded_to_v60(tmp_path):
    path = str(tmp_path / "v55.db")
    conn = sqlite3.connect(path)
    try:
        # Build the v55 shape explicitly, then let ensure_schema add v60.
        conn.execute(
            "CREATE TABLE shop_votes (vote_id TEXT PRIMARY KEY, kind TEXT "
            "NOT NULL, order_id TEXT NOT NULL, grant_id TEXT NOT NULL, "
            "chat_id INTEGER NOT NULL, scope_key TEXT NOT NULL, "
            "buyer_user_id INTEGER NOT NULL, revision INTEGER NOT NULL, "
            "state TEXT NOT NULL, intent_json TEXT NOT NULL DEFAULT '{}', "
            "question TEXT NOT NULL DEFAULT '', description TEXT NOT NULL "
            "DEFAULT '', proposal_text TEXT NOT NULL DEFAULT '', poll_id TEXT, "
            "message_id INTEGER, control_message_id INTEGER, closes_at INTEGER "
            "NOT NULL DEFAULT 0, created_at INTEGER NOT NULL, updated_at "
            "INTEGER NOT NULL, result_json TEXT NOT NULL DEFAULT '{}', "
            "execution_ref TEXT NOT NULL DEFAULT '', failure_reason TEXT NOT "
            "NULL DEFAULT '', baseline_json TEXT NOT NULL DEFAULT '{}', "
            "role_until INTEGER)")
        conn.execute(
            "CREATE TABLE shop_vote_ballots (vote_id TEXT NOT NULL, user_id "
            "INTEGER NOT NULL, option_ids TEXT NOT NULL DEFAULT '[]', "
            "update_order INTEGER NOT NULL DEFAULT 0, updated_at INTEGER NOT "
            "NULL, PRIMARY KEY (vote_id, user_id))")
        conn.commit()
    finally:
        conn.close()
    store = votes.ShopVoteStore(path)
    try:
        columns = {row[1] for row in store._conn.execute(
            "PRAGMA table_info(shop_votes)")}
        assert {"policy_json", "policy_hash", "policy_schema_version",
                "opens_at", "valid_until"} <= columns
        ballot_columns = {row[1] for row in store._conn.execute(
            "PRAGMA table_info(shop_vote_ballots)")}
        assert "first_cast_at" in ballot_columns
        triggers = {row[0] for row in store._conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'")}
        assert "shop_votes_policy_immutable" in triggers
    finally:
        store.close()


# -- VOTING-ABUSE-INTEGRITY-01: effect-dependent execution freshness --------
@pytest.mark.asyncio
async def test_v60_approved_restart_within_validity_executes(tmp_path):
    """A restart inside the frozen proposal validity re-executes the obligation.

    The execution-freshness bound is the per-vote ``valid_until`` the model
    chose, not a developer constant; at +100 s the approval is still current.
    """
    stack = await _stack(tmp_path, price=75, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=60, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=2)
        order, vote = await _publish_v60(
            stack, document, duration=60, price=75)
        reservation_key = moderation_pricing_resource_key(
            sim.DEFAULT_CHAT, sim.DEFAULT_TARGET)
        stack.shop_store.reserve_moderation_restriction(
            reservation_key, int(stack.clock["now"]) + 3600,
            order_id=order.order_id, now=int(stack.clock["now"]))
        assert stack.shop_store.moderation_reserved_until(
            reservation_key, now=int(stack.clock["now"])) is not None
        assert vote.valid_until == vote.opens_at + 300
        assert stack.vote_store.transition(
            vote.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_APPROVED,
            result={"yes": 2, "no": 0, "approved": True})
        stack.advance(100)      # stale for retry, well inside validity
        stack = await sim.restart(stack)
        await stack.lifecycle.recover_stale()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED, fresh.failure_reason
        assert len(stack.session.restricted) == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_publish_failure_releases_moderation_reservation(tmp_path):
    """A failed poll publication is a refused purchase: no phantom term stays."""
    stack = await _stack(tmp_path, price=75, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=600, eligible=4, poll=10,
                                 min_open=2, validity=60, quorum=2)
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=75, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600),
            vote_policy=document)
        reservation_key = moderation_pricing_resource_key(
            sim.DEFAULT_CHAT, sim.DEFAULT_TARGET)
        stack.shop_store.reserve_moderation_restriction(
            reservation_key, int(stack.clock["now"]) + 3600,
            order_id=order.order_id, now=int(stack.clock["now"]))
        assert stack.shop_store.moderation_reserved_until(
            reservation_key, now=int(stack.clock["now"])) is not None
        stack.session.send_poll_raises = True
        results = await stack.run_shop_worker()
        assert results
        assert stack.shop_store.moderation_reserved_until(
            reservation_key, now=int(stack.clock["now"])) is None
        fresh = stack.shop_store.get(order.order_id)
        assert fresh.status in (OrderStatus.FAILED, OrderStatus.CANCELLED)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_v60_approved_restart_after_validity_refunds_honestly(tmp_path):
    """Past the frozen validity the approval is no longer current: honest refund.

    No hidden 900 s window and no silent expiry: the model-chosen validity is
    the effect-dependent bound, and its crossing refunds with
    ``proposal_expired`` without applying the action.
    """
    stack = await _stack(tmp_path, price=75, member_count=5, members={
        sim.DEFAULT_TARGET: "member", sim.DEFAULT_BUYER: "member",
        11: "member", 12: "member", 13: "member"})
    try:
        document = make_document(class_key=policy.CLASS_LIGHT,
                                 duration=60, eligible=4, poll=10,
                                 min_open=2, validity=300, quorum=2)
        order, vote = await _publish_v60(
            stack, document, duration=60, price=75)
        reservation_key = moderation_pricing_resource_key(
            sim.DEFAULT_CHAT, sim.DEFAULT_TARGET)
        stack.shop_store.reserve_moderation_restriction(
            reservation_key, int(stack.clock["now"]) + 3600,
            order_id=order.order_id, now=int(stack.clock["now"]))
        assert stack.shop_store.moderation_reserved_until(
            reservation_key, now=int(stack.clock["now"])) is not None
        assert vote.valid_until == vote.opens_at + 300
        assert stack.vote_store.transition(
            vote.vote_id, expected=(votes.VOTE_OPEN,),
            state=votes.VOTE_APPROVED,
            result={"yes": 2, "no": 0, "approved": True})
        stack.advance(301)      # frozen validity elapsed
        stack = await sim.restart(stack)
        await stack.lifecycle.recover_stale()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_FAILED
        assert fresh.failure_reason == "proposal_expired"
        assert stack.shop_store.moderation_reserved_until(
            reservation_key, now=int(stack.clock["now"])) is None
        assert stack.session.restricted == []
        outbox = stack.shop_store.outbox_entries()
        assert outbox and any(entry.requires_refund for entry in outbox)
    finally:
        await stack.close()

def test_accumulated_impact_raises_the_consequence_class():
    """§14: a short purchase that extends a heavy restriction is not light.

    The class and collective-consent floor must follow the actual total
    remaining effect (existing remaining + purchased), not only the newest
    invoice slice, otherwise a series of short buys bypasses §8/§14.
    """
    accumulated = conditions.build_plan_input(
        chat_id=sim.DEFAULT_CHAT, capability="mute", duration_seconds=3600,
        cadence=1, target_scope="member",
        target_user_id=sim.DEFAULT_TARGET, target_present=True,
        initiator_user_id=sim.DEFAULT_OWNER, initiator_is_owner=False,
        profile=profile(eligible=20, participant=21, confirmed=20),
        bot_rights={"can_restrict_members": True}, now=1_700_000_000,
        projected_total_seconds=15 * 3600,
        existing_remaining_seconds=3 * 3600, contribution_count=2)[0]
    consequence, issues = policy.consequence_for_input(accumulated)
    assert not issues
    assert consequence is not None and consequence.key == policy.CLASS_SERIOUS
    policy_bounds = policy.resolve_class_bounds(accumulated)
    required = policy.required_quorum(policy_bounds[policy.CLASS_SERIOUS], 20)
    assert required >= policy_bounds[policy.CLASS_SERIOUS].floor
    # A plain one-hour mute with no accumulated state stays moderate.
    plain = conditions.build_plan_input(
        chat_id=sim.DEFAULT_CHAT, capability="mute", duration_seconds=3600,
        cadence=1, target_scope="member",
        target_user_id=sim.DEFAULT_TARGET, target_present=True,
        initiator_user_id=sim.DEFAULT_OWNER, initiator_is_owner=False,
        profile=profile(eligible=20, participant=21, confirmed=20),
        bot_rights={"can_restrict_members": True}, now=1_700_000_000)[0]
    plain_consequence, _ = policy.consequence_for_input(plain)
    assert plain_consequence is not None
    assert plain_consequence.key == policy.CLASS_MODERATE
