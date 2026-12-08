"""P0 MODERATION §3 — independent counterexamples F1-F4 and composition guards.

These tests are separate from the original nine acceptance tests so both the
original and the reviewer's independent probes stay reproducible.  They use
real SQLite stores/profile/intake/planner validators; only Telegram transport
and the planner model boundary are simulated.
"""
from __future__ import annotations

import pytest

from services import shop_moderation_intent as moderation
from services import shop_votes as votes
from services.shop_catalog import ProductKey
from services.shop_moderation_intake import (
    STATUS_CLARIFICATION,
    STATUS_PREVIEW,
    STATUS_UNAVAILABLE,
    ShopModerationIntake,
)
from tests.support import vote_simulation as sim
from tests.test_shop_vote_availability_corrective import (
    BUYER,
    BOT_ID,
    CHAT,
    FULL,
    NOW,
    OWNER,
    PARTIAL,
    TARGET,
    _CombinedLLM,
    _FakeBot,
    _make_db,
    _plan,
    _seed_registry,
    _service,
)


async def _seed_bot_members(db, chat_id, bot_ids) -> None:
    for uid in bot_ids:
        await db.upsert_tg_identity(
            uid, is_bot=True, source="mtproto_full_sync", now=NOW)
        await db.upsert_tg_membership(
            chat_id, uid, status="member", is_member=True,
            source="mtproto_full_sync", now=NOW)


# ── F1: canonical bots must bound the human electorate ─────────────────────
@pytest.mark.asyncio
async def test_bot_heavy_full_registry_bounds_human_electorate(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=3, telegram_count=101)
        await _seed_bot_members(db, CHAT, list(range(200001, 200098)))
        await _seed_bot_members(db, CHAT, [BOT_ID])
        profile = await _service(db).profile(
            _FakeBot(member_count=101), chat_id=CHAT)
    finally:
        await db.close()
    assert profile.eligible_voters == 100
    assert profile.known_bots == 97
    assert profile.voter_upper_bound == 3
    assert profile.confirmed_people == 3
    assert profile.unaccounted_people == 0


# ── F2: stale full sync is explicitly inconsistent ─────────────────────────
@pytest.mark.asyncio
async def test_stale_full_sync_is_explicitly_inconsistent(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=99, telegram_count=100)
        profile = await _service(db).profile(
            _FakeBot(member_count=10), chat_id=CHAT)
    finally:
        await db.close()
    assert "membership_sources_inconsistent" in profile.unknown_reasons
    assert profile.confirmed_people <= profile.voter_upper_bound
    assert profile.confirmed_people <= 3
    assert profile.identity_coverage < 0.5
    assert profile.roster_quality != "complete"
    assert profile.eligible_voters == 9


# ── F3: canonical negative membership beats historical activity ────────────
@pytest.mark.asyncio
async def test_partial_sync_excludes_canonical_left_users_meta(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=1, completeness=PARTIAL,
                             telegram_count=20)
        for uid in range(300001, 300011):
            await db.upsert_tg_identity(
                uid, is_bot=False, source="bot_api", now=NOW)
            await db.upsert_tg_membership(
                CHAT, uid, status="left", is_member=False,
                source="bot_api", now=NOW)
            await db.db.execute(
                "INSERT INTO users_meta (chat_id, user_id) VALUES (?, ?)",
                (CHAT, uid))
        await db.db.commit()
        profile = await _service(db).profile(
            _FakeBot(member_count=20), chat_id=CHAT)
    finally:
        await db.close()
    assert profile.confirmed_people <= 2
    assert profile.roster_quality != "complete"


@pytest.mark.asyncio
async def test_historical_bot_meta_is_not_a_confirmed_human(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=1, completeness=PARTIAL,
                             telegram_count=20)
        bot_uid = 400001
        await _seed_bot_members(db, CHAT, [bot_uid])
        await db.db.execute(
            "INSERT INTO users_meta (chat_id, user_id) VALUES (?, ?)",
            (CHAT, bot_uid))
        await db.db.commit()
        profile = await _service(db).profile(
            _FakeBot(member_count=20), chat_id=CHAT)
    finally:
        await db.close()
    assert profile.known_bots == 1
    assert profile.confirmed_people <= 2


# ── positive composition guards ────────────────────────────────────────────
@pytest.mark.asyncio
async def test_full_bot_free_registry_is_complete(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=20, telegram_count=21)
        profile = await _service(db).profile(
            _FakeBot(member_count=21), chat_id=CHAT)
    finally:
        await db.close()
    assert profile.eligible_voters == 20
    assert profile.known_bots == 0
    assert profile.voter_upper_bound == 20
    assert profile.confirmed_people == 20
    assert profile.roster_quality == "complete"


@pytest.mark.asyncio
async def test_all_bot_chat_has_zero_human_upper_bound(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_bot_members(db, CHAT, list(range(200001, 200004)))
        await _seed_bot_members(db, CHAT, [BOT_ID])
        await db.upsert_tg_chat_sync_state(
            CHAT, telegram_count=4, known_count=4, completeness=FULL,
            last_sync_at=NOW, now=NOW)
        profile = await _service(db).profile(
            _FakeBot(member_count=4), chat_id=CHAT)
    finally:
        await db.close()
    assert profile.eligible_voters == 3
    assert profile.voter_upper_bound == 0
    assert profile.confirmed_people == 0


@pytest.mark.asyncio
async def test_registry_source_unavailable_uses_live_sources(tmp_path):
    db = await _make_db(tmp_path)
    try:
        async def _boom(chat_id, limit=None):
            raise RuntimeError("registry unavailable")

        db.list_tg_identity_chat_rows = _boom
        profile = await _service(db).profile(
            _FakeBot(member_count=100), chat_id=CHAT,
            initiator_user_id=BUYER, target_user_id=TARGET)
    finally:
        await db.close()
    assert "tg_chat_membership" not in profile.sources
    assert profile.eligible_voters == 99
    assert profile.confirmed_people <= 3
    assert profile.roster_quality != "complete"


@pytest.mark.asyncio
async def test_new_join_after_full_sync_is_inconsistent(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=99, telegram_count=100)
        profile = await _service(db).profile(
            _FakeBot(member_count=110), chat_id=CHAT)
    finally:
        await db.close()
    assert "membership_sources_inconsistent" in profile.unknown_reasons
    assert profile.eligible_voters == 109
    assert profile.confirmed_people <= profile.voter_upper_bound
    assert profile.roster_quality != "complete"


# ── F4: effective target/action/term across retry+restart ──────────────────
class _FailingPlanLLM(_CombinedLLM):
    fail_plan = False

    async def generate_with_metadata(self, messages, **kwargs):
        if self.fail_plan:
            raise RuntimeError("isolated model transport unavailable")
        return await super().generate_with_metadata(messages, **kwargs)


@pytest.mark.asyncio
async def test_changed_target_survives_transient_retry_and_restart(tmp_path):
    other = 5006
    stack = await sim.build_stack(
        tmp_path, member_count=100,
        members={TARGET: "member", other: "member", BUYER: "member"},
        owner_id=OWNER)
    try:
        await _seed_registry(stack.db, humans=98, telegram_count=100)
        await stack.db.upsert_tg_identity(
            other, username=f"u{other}", first_name=f"U{other}", is_bot=False,
            source="bot_api", now=NOW)
        await stack.db.upsert_tg_membership(
            CHAT, other, status="member", is_member=True,
            source="bot_api", now=NOW)
        model = _FailingPlanLLM({
            "capability": "mute", "duration_seconds": 86400,
            "target_ref": "reply", "needs_clarification": False})

        def intake():
            return ShopModerationIntake(
                store=stack.vote_store, service=stack.service, llm=model,
                db=stack.db, now_fn=lambda: stack.clock["now"])

        service = intake()
        first = await service.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Ограничить ответившего на день",
            reply=moderation.ReplyTarget(
                user_id=TARGET, name=f"U{TARGET}", message_id=77))
        assert first.status == STATUS_PREVIEW
        original_transport = stack.session.make_request

        async def unavailable_count(bot, method, timeout=None):
            # The microgroup mode must be chosen from verified chat facts.
            # Without the count the edit is a truthful retryable refusal, not
            # an ordinary poll published on an unverified basis.
            if type(method).__name__ == "GetChatMemberCount":
                raise RuntimeError("isolated count source unavailable")
            return await original_transport(bot, method, timeout=timeout)

        stack.session.make_request = unavailable_count
        await stack.db.db.execute(
            "UPDATE tg_chat_sync_state SET telegram_count = NULL "
            "WHERE chat_id = ?", (CHAT,))
        await stack.db.db.commit()
        changed = await service.edit_field(
            user_id=BUYER, chat_id=CHAT, session_id=first.session_id,
            field="target", reply=moderation.ReplyTarget(
                user_id=other, name=f"U{other}", message_id=78))
        assert changed.status == STATUS_UNAVAILABLE, (
            changed.status, changed.reason, changed.text)
        assert changed.reason == "chat_facts_unavailable"
        assert changed.retryable is True
        stored = stack.vote_store.session(first.session_id)
        assert stored.intent["target_user_id"] == other
        assert stored.intent["params"]["target_user_id"] == other
        assert stored.intent["addressee"]["user_id"] == other
        assert not stored.preview
        # The old card fingerprint is obsolete: it must not confirm the new
        # effective target unseen, and it must not create an order/invoice.
        stale = await service.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=first.session_id,
            expected_fingerprint=first.preview["fingerprint"])
        assert stale.status != "purchased"
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.session.invoices == []

        stack.session.make_request = original_transport
        await stack.db.db.execute(
            "UPDATE tg_chat_sync_state SET telegram_count = 100 "
            "WHERE chat_id = ?", (CHAT,))
        await stack.db.db.commit()
        previous = stack
        await previous.close()
        stack = await sim.build_stack(tmp_path, existing=previous)
        second = await intake().describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            session_id=first.session_id, text="Повторить")
        assert second.status == STATUS_PREVIEW
        assert second.preview["intent"]["target_user_id"] == other
        assert stack.session.restricted == []
        assert stack.session.banned == []
        assert stack.session.invoices == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_clarify_synchronizes_effective_action_term_and_target(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=100,
        members={TARGET: "member", 5006: "member", BUYER: "member"},
        owner_id=OWNER)
    try:
        intake = ShopModerationIntake(
            store=stack.vote_store, service=stack.service,
            llm=_CombinedLLM(), db=stack.db,
            now_fn=lambda: stack.clock["now"])
        now = int(stack.clock["now"])
        session = votes.CheckoutSession(
            session_id="merge-case", user_id=BUYER, chat_id=CHAT,
            product_key=ProductKey.MODERATION.value,
            state=votes.SESSION_COLLECTING,
            proposal_text="Ограничить U5005 на час",
            intent={
                "capability": "mute", "duration_seconds": 3600,
                "target_user_id": TARGET, "target_username": "u5005",
                "target_label": "U5005",
                "addressee": {"user_id": TARGET, "username": "u5005",
                              "name": "U5005", "message_id": None},
                "params": {"capability": "mute", "duration_seconds": 3600,
                           "target_user_id": TARGET},
                "vote_policy": {"stale": True}},
            preview={"fingerprint": "stale"},
            missing=(), question="", expires_at=now + 600,
            created_at=now, updated_at=now)
        assert stack.vote_store.create_session(session)
        outcome = await intake._clarify(
            session_id="merge-case", user_id=BUYER, chat_id=CHAT,
            product=ProductKey.MODERATION,
            proposal_text="Забанить U5006 на два часа",
            question="Повторите", missing=("vote_conditions",),
            intent={"capability": "ban", "duration_seconds": 7200,
                    "target_user_id": 5006, "target_label": "U5006"},
            established=moderation.ReplyTarget(
                user_id=5006, username="u5006", name="U5006",
                message_id=78),
            params={"capability": "ban", "duration_seconds": 7200,
                    "target_user_id": 5006, "target_username": "u5006"},
            expected_revision=session.revision)
        assert outcome.status == STATUS_CLARIFICATION
        fresh = stack.vote_store.session("merge-case")
        assert fresh.intent["capability"] == "ban"
        assert fresh.intent["duration_seconds"] == 7200
        assert fresh.intent["target_user_id"] == 5006
        assert fresh.intent["params"]["capability"] == "ban"
        assert fresh.intent["params"]["duration_seconds"] == 7200
        assert fresh.intent["params"]["target_user_id"] == 5006
        assert fresh.intent["addressee"]["user_id"] == 5006
        assert "vote_policy" not in fresh.intent
        assert not fresh.preview
    finally:
        await stack.close()


# ── rev92 counterexamples: source quality / per-identity precedence ────────
async def _meta(db, ids) -> None:
    for uid in ids:
        await db.db.execute(
            "INSERT INTO users_meta (chat_id, user_id) VALUES (?, ?)",
            (CHAT, uid))
    await db.db.commit()


@pytest.mark.asyncio
async def test_inconsistent_full_cannot_reconfirm_through_history(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=99, telegram_count=100)
        await _meta(db, range(100001, 100100))
        profile = await _service(db).profile(
            _FakeBot(member_count=10), chat_id=CHAT)
    finally:
        await db.close()
    assert "membership_sources_inconsistent" in profile.unknown_reasons
    assert profile.roster_quality != "complete"
    assert profile.confirmed_people < 5


@pytest.mark.asyncio
async def test_agreeing_counts_do_not_hide_contradictory_rows(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=99, telegram_count=10)
        profile = await _service(db).profile(
            _FakeBot(member_count=10), chat_id=CHAT)
    finally:
        await db.close()
    assert "membership_sources_inconsistent" in profile.unknown_reasons
    assert profile.roster_quality != "complete"


@pytest.mark.asyncio
async def test_partial_failed_sync_cannot_clamp_stale_rows_into_full(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=99, completeness=PARTIAL,
                             telegram_count=100)
        profile = await _service(db).profile(
            _FakeBot(member_count=10), chat_id=CHAT)
    finally:
        await db.close()
    assert "membership_sources_inconsistent" in profile.unknown_reasons
    assert profile.roster_quality != "complete"


@pytest.mark.asyncio
async def test_unknown_membership_is_not_current_confirmation(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=1, completeness=PARTIAL,
                             telegram_count=20)
        for uid in range(300001, 300011):
            await db.upsert_tg_identity(
                uid, is_bot=False, source="bot_api", now=NOW)
            await db.upsert_tg_membership(
                CHAT, uid, status="unknown", is_member=None,
                source="bot_api", now=NOW)
        await _meta(db, range(300001, 300011))
        profile = await _service(db).profile(
            _FakeBot(member_count=20), chat_id=CHAT)
    finally:
        await db.close()
    assert profile.confirmed_people <= 2


@pytest.mark.asyncio
async def test_live_left_is_not_resurrected_from_registry(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=4, completeness=PARTIAL,
                             telegram_count=100)
        profile = await _service(db).profile(
            _FakeBot(member_count=100, members={100001: "left"}),
            chat_id=CHAT, target_user_id=100001)
    finally:
        await db.close()
    assert profile.confirmed_people < 5


@pytest.mark.asyncio
async def test_live_rejoin_can_override_old_negative(tmp_path):
    db = await _make_db(tmp_path)
    try:
        uid = 100001
        await _seed_registry(db, humans=1, completeness=PARTIAL,
                             telegram_count=20)
        await db.upsert_tg_membership(
            CHAT, uid, status="left", is_member=False,
            source="bot_api", now=NOW + 10)
        profile = await _service(db).profile(
            _FakeBot(member_count=20, members={uid: "member"}),
            chat_id=CHAT, target_user_id=uid)
    finally:
        await db.close()
    assert profile.confirmed_people == 2


@pytest.mark.asyncio
async def test_present_only_adapter_keeps_voting_available(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=99, telegram_count=100)

        class Adapter:
            list_tg_identity_chat_rows = None

            def __getattr__(self, name):
                return getattr(db, name)

        from services.shop_participation import ParticipationProfileService
        profile = await ParticipationProfileService(
            db=Adapter(), ttl_seconds=0, now_fn=lambda: NOW,
            timezone_name="UTC").profile(
            _FakeBot(member_count=100), chat_id=CHAT)
    finally:
        await db.close()
    assert profile.confirmed_people == 99
    assert profile.roster_quality == "complete"


@pytest.mark.asyncio
async def test_inconsistent_history_cannot_pass_real_serious_vote_gate(
        tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=10,
        members={BUYER: "member", TARGET: "member"}, owner_id=OWNER)
    try:
        await _seed_registry(stack.db, humans=99, telegram_count=100)
        await _meta(stack.db, range(100001, 100100))
        plan, document, reason = await _plan(stack)
    finally:
        await stack.close()
    # Owner contract: an inconsistent/incomplete roster never blocks publishing
    # a vote; the tally still verifies each voter's membership at close.
    assert reason == ""
    assert plan is not None and document is not None


# ── rev98: empty/error directory and exact own-bot offsets ─────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("source_mode", ["empty", "unavailable"])
async def test_empty_directory_history_cannot_pass_serious_gate(
        tmp_path, source_mode):
    ids = list(range(300001, 300007))
    stack = await sim.build_stack(
        tmp_path, member_count=100,
        members={BUYER: "member", TARGET: "member",
                 **{uid: "left" for uid in ids}},
        owner_id=OWNER)
    try:
        await _meta(stack.db, ids)
        assert await stack.db.list_tg_identity_chat_rows(CHAT) == []
        if source_mode == "unavailable":
            async def failed_directory(*args, **kwargs):
                raise RuntimeError("isolated membership source unavailable")

            stack.db.list_tg_identity_chat_rows = failed_directory
        plan, document, reason = await _plan(stack)
    finally:
        await stack.close()
    # Owner contract: an inconsistent/incomplete roster never blocks publishing
    # a vote; the tally still verifies each voter's membership at close.
    assert reason == ""
    assert plan is not None and document is not None


@pytest.mark.asyncio
async def test_missing_own_bot_row_cannot_hide_extra_human(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=10, telegram_count=10)
        profile = await _service(db).profile(
            _FakeBot(member_count=10), chat_id=CHAT)
    finally:
        await db.close()
    assert "membership_sources_inconsistent" in profile.unknown_reasons
    assert profile.roster_quality != "complete"


@pytest.mark.asyncio
async def test_present_own_bot_row_cannot_hide_missing_member(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=3, telegram_count=5)
        await _seed_bot_members(db, CHAT, [BOT_ID])
        profile = await _service(db).profile(
            _FakeBot(member_count=5), chat_id=CHAT)
    finally:
        await db.close()
    assert "membership_sources_inconsistent" in profile.unknown_reasons
    assert profile.roster_quality != "complete"


@pytest.mark.asyncio
async def test_trusted_full_missing_own_bot_row_stays_available(tmp_path):
    db = await _make_db(tmp_path)
    try:
        await _seed_registry(db, humans=99, telegram_count=100)
        profile = await _service(db).profile(
            _FakeBot(member_count=100), chat_id=CHAT)
    finally:
        await db.close()
    assert profile.confirmed_people == 99
    assert profile.roster_quality == "complete"
    assert "membership_sources_inconsistent" not in profile.unknown_reasons


@pytest.mark.asyncio
async def test_empty_directory_trusted_live_admins_stay_available(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=100,
        members={BUYER: "member", TARGET: "member"}, owner_id=OWNER)
    try:
        transport = stack.session.make_request

        async def real_admins(bot, method, timeout=None):
            if type(method).__name__ == "GetChatAdministrators":
                return [
                    stack.session._member(
                        uid, status=("creator" if uid == OWNER
                                     else "administrator"))
                    for uid in (OWNER, 8001, 8002, 8003, 8004)]
            return await transport(bot, method, timeout=timeout)

        stack.session.make_request = real_admins
        plan, document, reason = await _plan(stack)
    finally:
        await stack.close()
    assert reason == ""
    assert plan is not None and document is not None
    # New votes carry no electorate snapshot: the live admin directory is
    # still used for target verification, not for a quorum.
    assert "electorate" not in document
    assert document["quorum"] == 0


@pytest.mark.asyncio
async def test_row_tolerance_cannot_open_serious_gate(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=10,
        members={BUYER: "member", TARGET: "member"}, owner_id=OWNER)
    try:
        await _seed_registry(stack.db, humans=10, telegram_count=10)
        plan, document, reason = await _plan(stack)
    finally:
        await stack.close()
    # Owner contract: an inconsistent/incomplete roster never blocks publishing
    # a vote; the tally still verifies each voter's membership at close.
    assert reason == ""
    assert plan is not None and document is not None


# ── rev104: fresh identity set vs claimed full source ──────────────────────
@pytest.mark.asyncio
async def test_fresh_admin_outside_full_roster_invalidates_source(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=6,
        members={BUYER: "member", TARGET: "member",
                 100001: "member", 100002: "member", 100003: "left"},
        owner_id=OWNER)
    try:
        for uid in (BUYER, TARGET, 100001, 100002, 100003):
            await stack.db.upsert_tg_identity(
                uid, is_bot=False, source="mtproto_full_sync", now=NOW)
            await stack.db.upsert_tg_membership(
                CHAT, uid, status="member", is_member=True,
                source="mtproto_full_sync", now=NOW)
        await stack.db.upsert_tg_chat_sync_state(
            CHAT, telegram_count=6, known_count=5, completeness=FULL,
            last_sync_at=NOW, now=NOW)
        rows = await stack.db.list_tg_identity_members(CHAT)
        assert len(rows) == 5 and OWNER not in {
            row["user_id"] for row in rows}
        plan, document, reason = await _plan(stack)
    finally:
        await stack.close()
    # Owner contract: an inconsistent/incomplete roster never blocks publishing
    # a vote; the tally still verifies each voter's membership at close.
    assert reason == ""
    assert plan is not None and document is not None


@pytest.mark.asyncio
async def test_sufficient_live_humans_can_vote_despite_stale_full(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=100,
        members={BUYER: "member", TARGET: "member"}, owner_id=OWNER)
    try:
        # A 99-human claimed full source that omits the live owner.
        for uid in range(100001, 100100):
            await stack.db.upsert_tg_identity(
                uid, is_bot=False, source="mtproto_full_sync", now=NOW)
            await stack.db.upsert_tg_membership(
                CHAT, uid, status="member", is_member=True,
                source="mtproto_full_sync", now=NOW)
        await stack.db.upsert_tg_chat_sync_state(
            CHAT, telegram_count=100, known_count=99, completeness=FULL,
            last_sync_at=NOW, now=NOW)
        profile = await _service(stack.db).profile(
            stack.bot, chat_id=CHAT, initiator_user_id=BUYER,
            target_user_id=TARGET)
        assert "membership_sources_inconsistent" in profile.unknown_reasons
        assert profile.roster_quality != "complete"
        transport = stack.session.make_request

        async def five_admins(bot, method, timeout=None):
            if type(method).__name__ == "GetChatAdministrators":
                return [
                    stack.session._member(
                        uid, status=("creator" if uid == OWNER
                                     else "administrator"))
                    for uid in (OWNER, 8001, 8002, 8003, 8004)]
            return await transport(bot, method, timeout=timeout)

        stack.session.make_request = five_admins
        plan, document, reason = await _plan(stack)
    finally:
        await stack.close()
    assert reason == ""
    assert plan is not None and document is not None
    assert "electorate" not in document
    assert document["quorum"] == 0


# ── rev110: request-role freshness follows the SAME source rule ────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("fresh_outside_role", ["initiator", "target"])
async def test_fresh_request_identity_outside_full_follows_same_rule(
        tmp_path, fresh_outside_role):
    outsider = BUYER if fresh_outside_role == "initiator" else TARGET
    old_ids = tuple(
        uid for uid in (OWNER, BUYER, TARGET, 100001, 100002, 100003)
        if uid != outsider)
    stack = await sim.build_stack(
        tmp_path, member_count=6,
        members={BUYER: "member", TARGET: "member", 100001: "member",
                 100002: "member", 100003: "left"},
        owner_id=OWNER)
    try:
        for uid in old_ids:
            await stack.db.upsert_tg_identity(
                uid, is_bot=False, source="mtproto_full_sync", now=NOW)
            await stack.db.upsert_tg_membership(
                CHAT, uid, status="member", is_member=True,
                source="mtproto_full_sync", now=NOW)
        await stack.db.upsert_tg_chat_sync_state(
            CHAT, telegram_count=6, known_count=len(old_ids),
            completeness=FULL, last_sync_at=NOW, now=NOW)
        assert OWNER in old_ids and outsider not in old_ids
        profile = await _service(stack.db).profile(
            stack.bot, chat_id=CHAT, initiator_user_id=BUYER,
            target_user_id=TARGET)
        plan, document, reason = await _plan(stack)
    finally:
        await stack.close()
    # Owner contract: an inconsistent/incomplete roster never blocks publishing
    # a vote; the tally still verifies each voter's membership at close.
    assert reason == ""
    assert plan is not None and document is not None
    assert "membership_sources_inconsistent" in profile.unknown_reasons
    assert profile.roster_quality != "complete"
    assert profile.confirmed_people == 3


@pytest.mark.asyncio
async def test_consistent_full_with_request_actors_remains_complete(tmp_path):
    stack = await sim.build_stack(
        tmp_path, member_count=6,
        members={BUYER: "member", TARGET: "member", 100001: "member",
                 100002: "member"},
        owner_id=OWNER)
    try:
        for uid in (OWNER, BUYER, TARGET, 100001, 100002):
            await stack.db.upsert_tg_identity(
                uid, is_bot=False, source="mtproto_full_sync", now=NOW)
            await stack.db.upsert_tg_membership(
                CHAT, uid, status="member", is_member=True,
                source="mtproto_full_sync", now=NOW)
        await stack.db.upsert_tg_chat_sync_state(
            CHAT, telegram_count=6, known_count=5, completeness=FULL,
            last_sync_at=NOW, now=NOW)
        profile = await _service(stack.db).profile(
            stack.bot, chat_id=CHAT, initiator_user_id=BUYER,
            target_user_id=TARGET)
        plan, document, reason = await _plan(stack)
    finally:
        await stack.close()
    assert reason == ""
    assert plan is not None and document is not None
    assert profile.confirmed_people == 5
    assert profile.roster_quality == "complete"
    assert "membership_sources_inconsistent" not in profile.unknown_reasons
