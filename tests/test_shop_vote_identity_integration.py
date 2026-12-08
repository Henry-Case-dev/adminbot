"""Combined integration seam (final 2.58.325 tree).

identity writers / CAS storage errors -> canonical rows
  -> ParticipationProfileService -> real ShopModerationIntake vote plan.

This module is integration-only: it reuses the real ``DatabaseService``
(canonical ``tg_chat_membership`` with the additive ``generation`` column),
the real ``participant_directory`` write paths (``observe_chat_member``,
``persist_membership``, addressed ``_membership_for``), the real
``ParticipationProfileService`` and the real vote planner/validators from
``ShopModerationIntake``.  Only Telegram (Bot API / MTProto) and the planner
model output are simulated at their genuine boundaries; no producer is cloned
and no "correct" profile is substituted.

TEST-LIFECYCLE: INTEGRATION owner=MODERATION-INTERACTION-CORE-01
(identity generation CAS x vote composition seam).
"""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import aiosqlite
import pytest

from services import participant_directory as pd
from services import shop_vote_policy as policy
from tests.support import vote_simulation as sim
from tests.test_shop_vote_availability_corrective import (
    BOT_ID,
    BUYER,
    CHAT,
    NOW,
    OWNER,
    TARGET,
    _FakeBot,
    _plan,
    _service,
)

OTHER_CHAT = -1009999999999
HUMANS = 99


def _user_obj(uid, *, is_bot=False):
    return SimpleNamespace(id=int(uid), is_bot=bool(is_bot),
                           username=f"u{uid}", first_name=f"U{uid}",
                           last_name="")


def _member(uid, *, status="member", is_member=True, is_bot=False, **rights):
    member = SimpleNamespace(user=_user_obj(uid, is_bot=is_bot),
                             status=SimpleNamespace(value=status),
                             is_member=is_member)
    for name, value in rights.items():
        setattr(member, name, value)
    return member


async def _identity_person(db, uid, *, source="mtproto_full_sync",
                           status="member", is_member=True, is_bot=False,
                           rights="", chat_id=CHAT):
    """Write one person through the real canonical identity/membership writers."""
    await db.upsert_tg_identity(
        int(uid), username=f"u{uid}", first_name=f"U{uid}", last_name="",
        is_bot=bool(is_bot), source=source, confidence=0.95, now=NOW)
    return await pd.persist_membership(
        db, int(chat_id), _user_obj(uid, is_bot=is_bot),
        status=status, is_member=is_member,
        rights=rights or None,
        clear_rights=(not rights and status not in ("creator", "administrator")),
        authority=100, source=source, confidence=0.95, now=NOW)


async def _full_sync_state(db, humans, *, completeness="full", chat_id=CHAT):
    await db.upsert_tg_chat_sync_state(
        chat_id, telegram_count=humans + 1, known_count=humans,
        completeness=completeness,
        last_sync_at=NOW if completeness == "full" else 0, now=NOW)


class _MtFact:
    """MTProto boundary: returns one verified addressed membership fact."""

    def __init__(self, fact):
        self.fact = dict(fact)
        self.calls = 0

    async def membership_fact(self, chat_id, user_id):
        self.calls += 1
        return dict(self.fact)


class _Event:
    def __init__(self, chat_id, member):
        self.chat = SimpleNamespace(id=int(chat_id))
        self.new_chat_member = member


@pytest.mark.asyncio
async def test_identity_writes_feed_profile_and_real_plan(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=100,
        members={TARGET: "member", BUYER: "member"}, owner_id=OWNER)
    try:
        fixed = [OWNER, BUYER, TARGET]
        ids = fixed + [100001 + i for i in range(HUMANS - len(fixed))]
        for uid in ids:
            assert await _identity_person(stack.db, uid) is True
        await _full_sync_state(stack.db, HUMANS)

        profile = await _service(stack.db).profile(
            _FakeBot(member_count=100), chat_id=CHAT,
            initiator_user_id=BUYER, target_user_id=TARGET)
        assert profile.confirmed_people == HUMANS
        assert profile.eligible_voters == HUMANS
        assert profile.roster_quality == "complete"
        assert "tg_chat_membership" in profile.sources

        # Real planner over the same canonical rows (Telegram + model boundary).
        plan, document, reason = await _plan(stack, user_id=BUYER)
        assert reason == "" and plan is not None
        assert document["decision_mode"] == policy.DECISION_POLL
        assert document["quorum"] == 0            # owner contract: no quorum
        # The new vote does not freeze the population; the same canonical
        # identity rows are still used for target verification.
        assert "electorate" not in document

        # Owner initiator does not bypass the vote.
        _, doc_owner, reason_owner = await _plan(stack, user_id=OWNER)
        assert reason_owner == ""
        assert doc_owner["decision_mode"] == policy.DECISION_POLL

        # A canonically-left user with rich history is not a current voter:
        # the profile confirms current facts, never history.
        history_uid = 300001
        assert await _identity_person(
            stack.db, history_uid, status="left", is_member=False,
            source="bot_api") is True
        await stack.db.db.execute(
            "INSERT INTO users_meta (chat_id, user_id) VALUES (?, ?)",
            (CHAT, history_uid))
        await stack.db.db.execute(
            "INSERT INTO smart_messages (user_id, chat_id, timestamp, media_type) "
            "VALUES (?, ?, ?, 'text')", (history_uid, CHAT, NOW - 30))
        await stack.db.db.commit()
        profile2 = await _service(stack.db).profile(
            _FakeBot(member_count=100), chat_id=CHAT,
            initiator_user_id=BUYER, target_user_id=TARGET)
        assert profile2.confirmed_people == HUMANS
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_events_join_left_rejoin_rights_bot_and_other_chat(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=6,
        members={TARGET: "member", BUYER: "member"}, owner_id=OWNER)
    try:
        joiner = 400001
        director = pd.ParticipantDirectory(stack.db)

        # Real Bot API chat_member event: join.
        await director.observe_chat_member(_Event(CHAT, _member(joiner)))
        row = await stack.db.get_tg_membership(CHAT, joiner)
        assert row["status"] == "member" and row["is_member"] == 1
        assert row["generation"] == 1

        # The own bot has a canonical bot row (never a confirmed human); a
        # distinct bot is counted in ``known_bots`` (own bot is accounted
        # separately by the profile contract).
        assert await _identity_person(stack.db, BOT_ID, is_bot=True) is True
        assert await _identity_person(stack.db, 200001, is_bot=True) is True
        own = await stack.db.get_tg_membership(CHAT, BOT_ID)
        assert own["status"] == "member" and own["is_member"] == 1
        before = await _service(stack.db).profile(
            _FakeBot(member_count=6), chat_id=CHAT)
        assert before.known_bots >= 1

        # Left event removes the current positive and bumps generation.
        await director.observe_chat_member(_Event(CHAT, _member(
            joiner, status="left", is_member=False)))
        row = await stack.db.get_tg_membership(CHAT, joiner)
        assert row["status"] == "left"
        assert row["generation"] == 2

        # Rejoin is a fresh current positive.
        await director.observe_chat_member(_Event(CHAT, _member(joiner)))
        row = await stack.db.get_tg_membership(CHAT, joiner)
        assert row["status"] == "member"
        assert row["generation"] == 3

        # Admin rights are persisted with provenance; a demotion event clears
        # them and bumps generation (rights are not re-attested stale).
        await director.observe_chat_member(_Event(CHAT, _member(
            joiner, status="administrator", can_restrict_members=True)))
        row = await stack.db.get_tg_membership(CHAT, joiner)
        assert row["status"] == "administrator"
        assert "can_restrict_members" in row["rights_json"]
        gen_admin = row["generation"]
        await director.observe_chat_member(_Event(CHAT, _member(joiner)))
        row = await stack.db.get_tg_membership(CHAT, joiner)
        assert row["status"] == "member"
        assert row["rights_json"] == ""
        assert row["generation"] == gen_admin + 1

        # Other-chat membership never leaks into this chat's electorate.
        assert await _identity_person(
            stack.db, 500001, chat_id=OTHER_CHAT) is True
        assert await stack.db.get_tg_membership(CHAT, 500001) is None
        assert await stack.db.get_tg_membership(OTHER_CHAT, 500001) is not None
        after = await _service(stack.db).profile(
            _FakeBot(member_count=6), chat_id=CHAT)
        assert after.confirmed_people == before.confirmed_people
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_addressed_cas_storage_error_is_typed_then_recovers(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=6,
        members={TARGET: "member", BUYER: "member"}, owner_id=OWNER)
    other = await aiosqlite.connect(stack.path)
    try:
        uid = 600001
        fact = {
            "status": "member", "is_member": True, "rights": "",
            "rights_known": True, "verified": True,
            "user": _user_obj(uid),
        }
        directory = pd.ParticipantDirectory(
            stack.db, bot=None, mtproto=_MtFact(fact))

        # A real independent writer reservation: storage failure must be typed
        # (persisted=False) and must not fabricate a canonical confirmed row.
        await other.execute("BEGIN IMMEDIATE")
        returned = await asyncio.wait_for(
            directory._membership_for(CHAT, uid), 15)
        assert returned["status"] == "member" and returned["verified"] is True
        assert returned.get("persisted") is False
        assert stack.db.db.in_transaction is False
        assert await stack.db.get_tg_membership(CHAT, uid) is None
        await other.rollback()

        # Recovery: the same addressed fact now persists through CAS.
        recovered = await asyncio.wait_for(
            directory._membership_for(CHAT, uid), 15)
        assert recovered["status"] == "member" and recovered["verified"]
        row = await stack.db.get_tg_membership(CHAT, uid)
        assert row["status"] == "member" and row["generation"] == 1
        profile = await _service(stack.db).profile(
            _FakeBot(member_count=6), chat_id=CHAT)
        assert profile.confirmed_people >= 1

        # CAS loss is a typed ``False`` (not a storage error) and leaves the
        # row untouched; the correct generation wins.
        user = _user_obj(uid)
        assert await pd.persist_membership(
            stack.db, CHAT, user, status="administrator", is_member=True,
            rights='{"can_restrict_members": true}',
            source="bot_api_event", expected_generation=0) is False
        row = await stack.db.get_tg_membership(CHAT, uid)
        assert row["status"] == "member" and row["generation"] == 1
        assert await pd.persist_membership(
            stack.db, CHAT, user, status="administrator", is_member=True,
            rights='{"can_restrict_members": true}',
            source="bot_api_event", expected_generation=1) is True
        row = await stack.db.get_tg_membership(CHAT, uid)
        assert row["status"] == "administrator" and row["generation"] == 2
    finally:
        try:
            if other.in_transaction:
                await other.rollback()
        finally:
            await other.close()
            await stack.close()
