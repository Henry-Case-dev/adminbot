"""P0 MODERATION §3 — vote availability on real chat composition.

The adaptive moderation vote must be based on the actual chat composition
(canonical identity/membership registry + authoritative Telegram counts), not
on the limited "recently active" sample.  These tests exercise the profile and
the semantic planner through the real service graph; the planner model is a
controllable input, the validators/roster/store are real code.
"""
from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from services import shop_vote_conditions as conditions
from services import shop_vote_policy as policy
from services import shop_moderation_intent as moderation
from services import shop_votes as votes
from services.database import DatabaseService
from services.shop_catalog import ProductKey
from services.shop_moderation_intake import (
    STATUS_CLARIFICATION,
    STATUS_PREVIEW,
    STATUS_UNAVAILABLE,
    ShopModerationIntake,
)
from services.shop_participation import ParticipationProfileService
from tests.support import vote_simulation as sim

CHAT = sim.DEFAULT_CHAT
BOT_ID = sim.BOT_ID
BUYER = sim.DEFAULT_BUYER
OWNER = sim.DEFAULT_OWNER
TARGET = sim.DEFAULT_TARGET
NOW = 1_800_000_000

FULL = "full"
PARTIAL = "partial"


# ── fake Bot API / registry seeding ────────────────────────────────────────
class _User:
    def __init__(self, user_id: int, *, is_bot: bool = False,
                 username: str = "") -> None:
        self.id = int(user_id)
        self.is_bot = bool(is_bot)
        self.username = username or f"u{int(user_id)}"
        self.first_name = f"U{int(user_id)}"
        self.last_name = ""


class _Member:
    def __init__(self, user: _User, *, status: str = "member",
                 is_member: bool = True) -> None:
        self.user = user
        self.status = status
        self.is_member = bool(is_member)


class _FakeBot:
    id = BOT_ID

    def __init__(self, *, member_count: int = 100, fail_count: bool = False,
                 members=None) -> None:
        self.member_count = int(member_count)
        self.fail_count = bool(fail_count)
        self.members = dict(members or {})

    async def get_chat_member_count(self, chat_id):
        if self.fail_count:
            raise RuntimeError("member count unavailable")
        return self.member_count

    async def get_chat_administrators(self, chat_id, return_bots=False):
        return [_Member(_User(OWNER), status="creator")]

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == BOT_ID:
            return _Member(_User(BOT_ID, is_bot=True),
                           status="administrator")
        status = self.members.get(uid, "member")
        return _Member(_User(uid), status=status,
                       is_member=status != "left")


async def _make_db(tmp_path) -> DatabaseService:
    db = DatabaseService(str(tmp_path / "profile.db"))
    await db.initialize()
    return db


_FIXED_LIVE_HUMANS = (OWNER, BUYER, TARGET)


async def _seed_registry(db: DatabaseService, *, humans: int,
                         completeness: str = FULL,
                         telegram_count: int | None = None,
                         chat_id: int = CHAT) -> None:
    """Canonical `tg_chat_membership` full/partial sync of *humans* people.

    The known live actors (owner/initiator/target) are part of the seeded full
    population: a real full roster must contain the identities that are also
    observed live, otherwise the fixture itself is an identity-set
    contradiction (the dedicated counterexample deliberately excludes the
    owner).
    """
    count = max(0, int(humans))
    fixed = list(_FIXED_LIVE_HUMANS[:count])
    synthetic = [100_001 + index for index in range(count - len(fixed))]
    for user_id in fixed + synthetic:
        await db.upsert_tg_identity(
            user_id, username=f"u{user_id}", first_name=f"U{user_id}",
            last_name="", is_bot=False, source="mtproto_full_sync",
            confidence=0.95, now=NOW)
        await db.upsert_tg_membership(
            chat_id, user_id, status="member", is_member=True,
            source=("mtproto_full_sync" if completeness == FULL
                    else "mtproto_partial_sync"),
            confidence=0.95, now=NOW)
    await db.upsert_tg_chat_sync_state(
        chat_id,
        telegram_count=(telegram_count if telegram_count is not None
                        else count + 1),
        known_count=count, completeness=completeness,
        last_sync_at=NOW if completeness == FULL else 0, now=NOW)


def _service(db, *, ttl=0):
    return ParticipationProfileService(
        db=db, now_fn=lambda: NOW, ttl_seconds=ttl, timezone_name="UTC")


# ── class-valid planner (models the bounded server contract) ───────────────
_IMPACT = {
    policy.CLASS_LIGHT: "low",
    policy.CLASS_MODERATE: "moderate",
    policy.CLASS_SERIOUS: "high",
    policy.CLASS_SEVERE: "high",
}
_REVERSIBILITY = {
    policy.CLASS_LIGHT: "high",
    policy.CLASS_MODERATE: "high",
    policy.CLASS_SERIOUS: "medium",
    policy.CLASS_SEVERE: "low",
}


def _server_plan(plan_input: dict) -> dict:
    action = plan_input["action"]
    class_key = action["server_consequence"]["class"]
    bounds = plan_input["policy_bounds"][class_key]
    roster = plan_input.get("roster") or {}
    eligible = roster.get("eligible_voters")
    quorum = int(bounds["floor"])
    share = int(bounds.get("share_ppm") or 0)
    if eligible is not None and share > 0:
        quorum = max(quorum, (int(eligible) * share + 999_999) // 1_000_000)
    validity = (int(bounds["poll_default"])
                if bounds.get("validity_required") else 0)
    return {
        "schema": "vote_plan/v1",
        "urgency": "normal",
        "impact": _IMPACT[class_key],
        "reversibility": _REVERSIBILITY[class_key],
        "poll_duration_seconds": int(bounds["poll_default"]),
        "quorum": quorum,
        "approval_threshold": {
            "numerator": int(bounds["approval_numerator"]),
            "denominator": int(bounds["approval_denominator"]),
            "comparison": str(bounds["approval_comparison"]),
        },
        "minimum_open_seconds": int(bounds["min_open"]),
        "early_completion": False,
        "notification_strategy": str(bounds["notification_minimum"]),
        "pin_important": False,
        "reminder_strategy": "none",
        "proposal_validity_seconds": validity,
        "rationale": "Условия по фактическому составу беседы.",
    }


class _CombinedLLM:
    """Intent parse + class-valid plan; the plan reads the real server input."""

    def __init__(self, intent: dict | None = None) -> None:
        self.intent = intent or {
            "capability": "mute", "duration_seconds": 86400,
            "target_ref": "reply", "target_mention": "Лёху",
            "needs_clarification": False,
        }
        self.plan_calls = 0
        self.intent_calls = 0

    async def generate_background(self, messages, **_kwargs):
        self.intent_calls += 1
        return json.dumps(self.intent, ensure_ascii=False)

    async def generate_with_metadata(self, messages, **_kwargs):
        self.plan_calls += 1
        user = str(messages[-1]["content"])
        start = user.index("<vote_plan_input>") + len("<vote_plan_input>")
        end = user.index("</vote_plan_input>")
        payload = json.loads(user[start:end].strip())
        return SimpleNamespace(text=json.dumps(_server_plan(payload),
                                               ensure_ascii=False))


def _intent(capability: str = "kick", *, duration=None) -> moderation.IntentDraft:
    return moderation.IntentDraft(
        capability=capability, target_user_id=TARGET,
        target_label=f"U{TARGET}", target_username=f"u{TARGET}",
        target_message_id=None, duration_seconds=duration, cadence=1,
        reason="", proposal_text=f"Действие {capability} для U{TARGET}")


async def _plan(stack, *, user_id=BUYER, capability="kick", duration=None):
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=_CombinedLLM(), db=stack.db,
        now_fn=lambda: stack.clock["now"])
    decision = await moderation.inspect_chat_decision(
        stack.bot, chat_id=CHAT, initiator_user_id=user_id)
    return await intake._plan_vote(
        chat_id=CHAT, user_id=user_id, intent=_intent(capability,
                                                      duration=duration),
        duration_seconds=duration, decision=decision)


# ── profile composition ────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_profile_uses_full_registry_instead_of_recent_sample(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=99)
        profile = await _service(db).profile(
            _FakeBot(member_count=100), chat_id=CHAT,
            initiator_user_id=BUYER, target_user_id=TARGET)
    finally:
        await db.close()
    assert profile.eligible_voters == 99
    assert profile.confirmed_people == 99
    assert profile.voter_upper_bound == 99
    assert profile.unaccounted_people == 0
    assert profile.roster_quality == "complete"
    assert "tg_chat_membership" in profile.sources


@pytest.mark.asyncio
async def test_profile_falls_back_to_mtproto_count_when_bot_api_fails(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=99, telegram_count=100)
        profile = await _service(db).profile(
            _FakeBot(member_count=100, fail_count=True), chat_id=CHAT,
            initiator_user_id=BUYER, target_user_id=TARGET)
    finally:
        await db.close()
    assert profile.participant_count == 100
    assert profile.eligible_voters == 99
    assert profile.confirmed_people == 99
    assert profile.voter_upper_bound == 99
    assert profile.roster_quality == "complete"
    assert "member_count_unavailable" not in profile.unknown_reasons


@pytest.mark.asyncio
async def test_partial_registry_is_not_claimed_complete(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=10, completeness=PARTIAL,
                             telegram_count=100)
        profile = await _service(db).profile(
            _FakeBot(member_count=100), chat_id=CHAT,
            initiator_user_id=BUYER, target_user_id=TARGET)
    finally:
        await db.close()
    assert profile.eligible_voters == 99
    assert profile.confirmed_people >= 10
    assert profile.roster_quality == "partial"
    assert profile.unaccounted_people > 0


@pytest.mark.asyncio
async def test_recent_activity_is_not_the_electorate(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=500, telegram_count=501)
        for user_id in range(100_001, 100_006):        # only 5 active
            await db.db.execute(
                "INSERT INTO smart_messages (user_id, chat_id, timestamp, "
                "media_type) VALUES (?, ?, ?, 'text')",
                (user_id, CHAT, NOW - 60))
        await db.db.commit()
        profile = await _service(db).profile(
            _FakeBot(member_count=501), chat_id=CHAT,
            initiator_user_id=BUYER, target_user_id=TARGET)
    finally:
        await db.close()
    assert profile.eligible_voters == 500
    assert profile.confirmed_people == 500
    assert profile.active_30d == 5
    assert profile.roster_quality == "complete"


# ── semantic planner through the real intake seam ──────────────────────────
@pytest.mark.asyncio
async def test_plan_vote_serious_uses_full_composition(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=100,
        members={TARGET: "member", BUYER: "member"},
        owner_id=OWNER)
    try:
        await _seed_registry(stack.db, humans=99, telegram_count=100)
        plan, document, reason = await _plan(stack, user_id=BUYER)
    finally:
        await stack.close()
    assert reason == ""
    assert plan is not None and document is not None
    assert document["decision_mode"] == policy.DECISION_POLL
    # Owner contract: no quorum; deterministic simple majority.  A new vote
    # document has no electorate/class/adaptive fields at all.
    assert document["quorum"] == 0
    assert document["required_quorum"] == 0
    assert document["approval"]["comparison"] == "strictly_greater"
    assert "electorate" not in document
    assert "consequence" not in document
    assert "notification" not in document


@pytest.mark.asyncio
async def test_owner_initiator_in_large_chat_still_gets_a_poll(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=100,
        members={TARGET: "member", BUYER: "member"},
        owner_id=OWNER)
    try:
        await _seed_registry(stack.db, humans=99, telegram_count=100)
        plan, document, reason = await _plan(stack, user_id=OWNER)
    finally:
        await stack.close()
    assert reason == ""
    assert document["decision_mode"] == policy.DECISION_POLL
    assert plan is not None


@pytest.mark.asyncio
async def test_large_chat_has_no_quorum_and_uses_majority(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=5001,
        members={TARGET: "member", BUYER: "member"}, owner_id=OWNER)
    try:
        await _seed_registry(stack.db, humans=5000, telegram_count=5001)
        plan, document, reason = await _plan(stack, user_id=BUYER)
    finally:
        await stack.close()
    assert reason == ""
    # Owner contract: size never creates a quorum or a scaling requirement.
    assert document["quorum"] == 0
    assert document["required_quorum"] == 0
    assert document["approval"]["comparison"] == "strictly_greater"
    assert "electorate" not in document
    assert plan is not None


@pytest.mark.asyncio
async def test_incomplete_roster_still_allows_a_poll(tmp_path):
    # Owner contract: an incomplete roster / unknown expected turnout must not
    # block publishing a vote.  There is no reachability gate and no quorum.
    stack = await sim.build_stack(
        tmp_path, member_count=4,
        members={TARGET: "member", BUYER: "member"}, owner_id=OWNER)
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=_CombinedLLM(), db=stack.db,
        now_fn=lambda: stack.clock["now"])
    try:
        outcome = await intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Кикнуть U5005", reply=moderation.ReplyTarget(
                user_id=TARGET, username=f"u{TARGET}", name=f"U{TARGET}",
                message_id=77))
    finally:
        await stack.close()
    assert outcome.status != STATUS_UNAVAILABLE
    assert outcome.session_id
    assert "Условия голосования сейчас недоступны" not in outcome.text


@pytest.mark.asyncio
async def test_profile_read_failure_does_not_block_a_new_vote_preview(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=100,
        members={TARGET: "member", BUYER: "member"}, owner_id=OWNER)
    try:
        await _seed_registry(stack.db, humans=99, telegram_count=100)
        intake = ShopModerationIntake(
            store=stack.vote_store, service=stack.service,
            llm=_CombinedLLM(), db=stack.db,
            now_fn=lambda: stack.clock["now"])
        calls = {"n": 0}

        async def unavailable(bot, **kwargs):
            calls["n"] += 1
            raise RuntimeError("mtproto temporarily unavailable")

        intake._profile_service.profile = unavailable
        reply = moderation.ReplyTarget(
            user_id=TARGET, username=f"u{TARGET}", name=f"U{TARGET}",
            message_id=77)
        first = await intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Ограничить U5005 на день", reply=reply)
        # New votes do not depend on the participation profile at all.
        assert first.status == STATUS_PREVIEW, (
            first.status, first.reason, first.text)
        assert first.session_id
        assert calls["n"] == 0
        assert first.preview["action"]
        # The same durable session continues without a re-description.
        second = await intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Повтори", reply=reply, session_id=first.session_id)
        assert second.status == STATUS_PREVIEW, (
            second.status, second.reason, second.text)
        assert second.session_id == first.session_id
    finally:
        await stack.close()
