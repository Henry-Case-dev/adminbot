"""LP-VOTING-ENGINE-01 rev113 - quorum-feeless new votes own no electorate.

New votes are planned and finalized from the typed action, the server timer
and the valid ballots actually cast.  ``ParticipationProfileService``, a
partial/unknown roster and ``count_eligible_voters`` are not part of the new
path; frozen legacy documents keep their historical quorum/threshold.
"""
from __future__ import annotations

import json
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from handlers import shop_votes as handlers_shop_votes
from services import shop_moderation_intent as moderation
from services import shop_panel as shop_panel
from services import shop_vote_conditions as conditions
from services import shop_vote_policy as policy
from services import shop_votes as votes
from services.shop_catalog import MappingSettings, ProductKey
from services.shop_config import (
    MIGRATION_MARKER_KEY,
    MIGRATION_VERSION,
    ShopConfigResolver,
)
from services.shop_moderation_intake import ShopModerationIntake
from services.shop_orders import OrderStatus
from tests.support import vote_simulation as sim

CHAT = sim.DEFAULT_CHAT
BUYER = sim.DEFAULT_BUYER
OWNER = sim.DEFAULT_OWNER
TARGET = sim.DEFAULT_TARGET
BOT_ID = sim.BOT_ID


def _intent(capability: str = "mute", *, duration: int | None = 600):
    return moderation.IntentDraft(
        capability=capability, target_user_id=TARGET,
        target_label=f"U{TARGET}", target_username=f"u{TARGET}",
        target_message_id=None, duration_seconds=duration, cadence=1,
        reason="", proposal_text=f"Действие {capability} для U{TARGET}")


def _intake(stack, *, profile=None):
    intake = ShopModerationIntake(
        store=stack.vote_store, service=stack.service, llm=None,
        db=stack.db, now_fn=lambda: stack.clock["now"])
    if profile is not None:
        intake._profile_service = profile
    return intake


def _members(*extra: int) -> dict:
    members = {TARGET: "member", BUYER: "member"}
    for user_id in extra:
        members[int(user_id)] = "member"
    return members


def _patch_global_policy(monkeypatch, enabled: bool) -> None:
    import services.shop_vote_lifecycle as lifecycle_module

    policy = votes.VotePolicy(poll_seconds=600, quorum=0)
    monkeypatch.setattr(lifecycle_module, "vote_policy", lambda: policy)


def _scoped_resolver(*, global_enabled: bool, chat_enabled: bool,
                     price: int = 0,
                     reader_fails: bool = False,
                     fail_state: dict | None = None) -> ShopConfigResolver:
    """Real scoped resolver: global setting + per-chat override."""
    values = {
        "shop.votes.microgroup_owner_confirmation": bool(global_enabled),
        "shop.products.moderation.price_xtr": int(price),
        "shop.products.personality_vote.price_xtr": int(price),
        "shop.products.moderation.enabled": True,
        "shop.products.personality_vote.enabled": True,
        MIGRATION_MARKER_KEY: {
            "state": "applied", "version": MIGRATION_VERSION,
        },
    }
    if price > 0:
        values["shop.products.moderation.pricing_mode"] = "tiers"
        values["shop.moderation.actions.mute.pricing_mode"] = "tiers"
        values["shop.products.moderation.tiers"] = [{
            "duration_seconds": 600, "price_xtr": int(price),
            "label": "10 минут",
        }]
        values["shop.moderation.actions.mute.tiers"] = [{
            "duration_seconds": 600, "price_xtr": int(price),
            "label": "10 минут",
        }]
    settings = MappingSettings(values)

    async def reader(chat_id):
        if reader_fails or (fail_state and fail_state.get("fail")):
            raise RuntimeError("chat_params unavailable")
        return ({
            "shop.votes.microgroup_owner_confirmation": bool(chat_enabled),
        }, None, True)

    return ShopConfigResolver(settings=settings, chat_params_reader=reader)


class _IntentLLM:
    """Only the semantic parse boundary is simulated; planning is real."""

    def __init__(self) -> None:
        self.payload = {
            "capability": "mute", "duration_seconds": 600,
            "target_ref": "reply", "needs_clarification": False,
        }

    async def generate_background(self, messages, **kwargs):
        return json.dumps(self.payload, ensure_ascii=False)

    async def generate_with_metadata(self, messages, **kwargs):
        return SimpleNamespace(
            text=json.dumps(self.payload, ensure_ascii=False))


def _intake_with_llm(stack):
    return ShopModerationIntake(
        store=stack.vote_store, service=stack.service,
        llm=_IntentLLM(), db=stack.db,
        now_fn=lambda: stack.clock["now"])


async def _describe_moderation(intake, *, user_id: int = BUYER):
    return await intake.describe(
        user_id=int(user_id), chat_id=CHAT, product_key="moderation",
        text="Ограничить U5005 на 10 минут",
        reply=moderation.ReplyTarget(
            user_id=TARGET, username=f"u{TARGET}", name=f"U{TARGET}",
            message_id=77))


async def _confirm_and_publish(stack, intake, preview):
    confirmed = await intake.confirm(
        user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
        expected_fingerprint=preview.preview["fingerprint"])
    assert confirmed.status == "purchased", (
        confirmed.status, confirmed.reason, confirmed.text)
    await sim.publish_via_worker(stack)
    return confirmed, sim.latest_vote(stack, confirmed.order_id)


async def _stack(tmp_path, *, members=None, member_count: int = 8,
                 price: int = 0, policy_resolver=None):
    return await sim.build_stack(
        tmp_path, price=price, member_count=member_count,
        members=members or _members(11, 12, 13, 14), owner_id=OWNER,
        policy_resolver=policy_resolver)


async def _plan(stack, *, intake=None, capability="mute", duration=600,
                user_id=BUYER):
    intake = intake or _intake(stack)
    decision = await moderation.inspect_chat_decision(
        stack.bot, chat_id=CHAT, initiator_user_id=int(user_id))
    return await intake._plan_vote(
        chat_id=CHAT, user_id=int(user_id),
        intent=_intent(capability, duration=duration),
        duration_seconds=duration, decision=decision)


async def _publish(stack, document, *, duration=600):
    order = await sim.purchase(
        stack, ProductKey.MODERATION, price=0, duration_seconds=duration,
        target=sim.moderation_target(duration_seconds=duration),
        vote_policy=document)
    await sim.publish_via_worker(stack)
    return order, sim.latest_vote(stack, order.order_id)


def _ballot(vote_id: str, user_id: int, option: int, *, updated_at: int):
    return votes.Ballot(
        vote_id=str(vote_id), user_id=int(user_id),
        option_ids=(int(option),), update_order=1,
        updated_at=int(updated_at))


class _ExplodingProfile:
    def __init__(self):
        self.calls = 0

    async def profile(self, *args, **kwargs):
        self.calls += 1
        raise RuntimeError("roster source unavailable")


# ── planning ───────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_new_vote_plans_and_publishes_without_profile_service(tmp_path):
    stack = await _stack(tmp_path)
    try:
        intake = _intake(stack)
        intake._profile_service = None
        plan, document, reason = await _plan(stack, intake=intake)
        assert reason == ""
        assert plan is not None and document is not None
        assert conditions.verify_policy(document)
        assert document["decision_mode"] == policy.DECISION_POLL
        assert document["quorum"] == 0
        assert document["required_quorum"] == 0
        assert document["approval"]["comparison"] == "strictly_greater"

        _order, vote = await _publish(stack, document)
        assert vote.state == votes.VOTE_OPEN
        assert vote.poll_id
        assert vote.policy_schema_version == 60
        assert (CHAT, vote.message_id) in stack.session.pinned
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_profile_read_failure_does_not_block_a_new_vote(tmp_path):
    stack = await _stack(tmp_path)
    try:
        profile = _ExplodingProfile()
        intake = _intake(stack, profile=profile)
        plan, document, reason = await _plan(stack, intake=intake)
        assert reason == ""
        assert plan is not None and document is not None
        assert profile.calls == 0
        assert "electorate" not in document
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_partial_roster_does_not_change_new_vote_plan(tmp_path):
    stack = await _stack(tmp_path, member_count=5001)
    try:
        intake = _intake(stack)
        # A partial/unknown roster object is irrelevant to the new plan.
        partial = type("Partial", (), {
            "eligible_voters": None, "participant_count": None,
            "confirmed_people": 1, "roster_quality": "partial",
            "unknown_reasons": ("membership_sources_inconsistent",),
            "eligible_source": "unknown"})()
        intake._profile_service = partial
        plan, document, reason = await _plan(stack, intake=intake)
        assert reason == ""
        assert document["quorum"] == 0
        assert "electorate" not in document
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_new_document_has_no_adaptive_fields(tmp_path):
    stack = await _stack(tmp_path)
    try:
        _plan_obj, document, reason = await _plan(stack)
        assert reason == ""
        for banned in ("consequence", "electorate", "notification",
                       "participation_snapshot"):
            assert banned not in document
        encoded = json.dumps(document, sort_keys=True)
        for banned in ("notification_strategy", "recently_active",
                       "known_members", "broad_chat", "class_key"):
            assert banned not in encoded
    finally:
        await stack.close()


# ── tally ──────────────────────────────────────────────────────────────────
async def _new_vote_row(stack):
    _plan_obj, document, reason = await _plan(stack)
    assert reason == ""
    _order, vote = await _publish(stack, document)
    return vote


@pytest.mark.asyncio
@pytest.mark.parametrize("yes,no,approved,reason_code", [
    (1, 0, True, ""),
    (0, 1, False, "vote_not_passed"),
    (1, 1, False, "tie"),
    (0, 0, False, "no_votes"),
    (2, 1, True, ""),
    (1, 2, False, "vote_not_passed"),
])
async def test_new_tally_uses_only_valid_ballots_and_never_recounts(
        tmp_path, monkeypatch, yes, no, approved, reason_code):
    stack = await _stack(tmp_path, members=_members(11, 12, 13, 14, 15))
    try:
        vote = await _new_vote_row(stack)
        calls = {"n": 0}

        async def forbidden(*args, **kwargs):
            calls["n"] += 1
            raise AssertionError("count_eligible_voters must not run")

        monkeypatch.setattr(
            "services.shop_moderation_intent.count_eligible_voters", forbidden)
        ballots = []
        for index in range(yes):
            ballots.append(_ballot(vote.vote_id, 11 + index,
                                   votes.OPTION_YES,
                                   updated_at=int(stack.clock["now"])))
        for index in range(no):
            ballots.append(_ballot(vote.vote_id, 15 - index,
                                   votes.OPTION_NO,
                                   updated_at=int(stack.clock["now"])))
        tally, tally_reason = await stack.lifecycle._tally(vote, ballots)
        assert calls["n"] == 0
        assert tally["yes"] == yes and tally["no"] == no
        assert tally["approved"] is approved
        assert tally_reason == reason_code
        for key in ("eligible_voters", "configured_quorum", "quorum",
                    "quorum_source"):
            assert key not in tally
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_new_tally_excludes_bots_and_nonmembers(tmp_path):
    stack = await _stack(tmp_path, members=_members(11, 12, 13))
    try:
        vote = await _new_vote_row(stack)
        now = int(stack.clock["now"])
        ballots = [
            _ballot(vote.vote_id, 11, votes.OPTION_YES, updated_at=now),
            _ballot(vote.vote_id, BOT_ID, votes.OPTION_YES, updated_at=now),
            _ballot(vote.vote_id, 99, votes.OPTION_YES, updated_at=now),
        ]
        tally, reason = await stack.lifecycle._tally(vote, ballots)
        assert reason == ""
        assert tally["yes"] == 1 and tally["no"] == 0
        assert tally["eligible"] == 1
        assert tally["approved"] is True
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_new_tally_membership_failure_is_typed(tmp_path):
    stack = await _stack(tmp_path, members=_members(11, 12))
    try:
        vote = await _new_vote_row(stack)
        stack.session.fail_membership_for.add(11)
        tally, reason = await stack.lifecycle._tally(
            vote, [_ballot(vote.vote_id, 11, votes.OPTION_YES,
                           updated_at=int(stack.clock["now"]))])
        assert tally == {}
        assert reason == "membership_unverified"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_new_vote_still_excludes_a_late_ballot(tmp_path):
    stack = await _stack(tmp_path, members=_members(11, 12))
    try:
        vote = await _new_vote_row(stack)
        # Inside the declared period (exactly at closes_at is still inside).
        stack.advance(int(vote.closes_at) - int(vote.opens_at))
        await stack.cast(vote.vote_id, 11, votes.OPTION_YES)
        stack.advance(1)
        await stack.cast(vote.vote_id, 12, votes.OPTION_YES)
        stack.session.stop_poll_raises = True
        await stack.lifecycle.finalize_due()
        fresh = stack.vote_store.get(vote.vote_id)
        assert fresh.state == votes.VOTE_EXECUTED
        assert fresh.result["yes"] == 1 and fresh.result["no"] == 0
        assert fresh.result["late_excluded"] == 1
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_new_plan_still_rejects_a_nonmember_target(tmp_path):
    stack = await _stack(tmp_path, members={
        TARGET: "left", BUYER: "member", 11: "member"})
    try:
        plan, document, reason = await _plan(stack)
        assert plan is None and document is None
        assert reason in ("target_not_member", "membership_unverified")
    finally:
        await stack.close()


# ── frozen legacy compatibility ────────────────────────────────────────────
def _legacy_document(*, quorum: int = 3) -> dict:
    plan = policy.class_defaults(
        policy.CLASS_MODERATE, eligible_voters=5, urgency="normal")
    assert plan is not None
    plan = replace(
        plan, poll_duration_seconds=30, minimum_open_seconds=5,
        proposal_validity_seconds=300, quorum=int(quorum))
    return conditions.build_policy_document(
        plan=plan, class_key=policy.CLASS_MODERATE,
        intent={
            "capability": "mute", "duration_seconds": 600,
            "target_user_id": TARGET, "target_username": f"u{TARGET}",
            "target_label": f"U{TARGET}", "target_message_id": None,
            "target_scope": "member",
        },
        profile={"eligible_voters": 5, "confirmed_people": 5,
                 "participant_count": 6, "roster_quality": "complete"},
        initiator_user_id=BUYER, revision=1,
        decision_mode=policy.DECISION_POLL)


def _restore_legacy_vote(vote_id: str, document: dict, *,
                         closes_at: int = 1_000) -> votes.VoteRecord:
    """A durable row that already existed before this deployment.

    New publications are always single-rule polls; frozen legacy conditions can
    only be exercised by an already-existing row.
    """
    moment = 100
    return votes.VoteRecord(
        vote_id=vote_id, kind=votes.KIND_MODERATION,
        order_id=f"order:{vote_id}", grant_id=f"grant:{vote_id}",
        chat_id=CHAT, scope_key=f"chat:{CHAT}", buyer_user_id=BUYER,
        revision=1, state=votes.VOTE_OPEN,
        intent={"capability": "mute", "duration_seconds": 600,
                "target_user_id": TARGET, "decision_mode": "poll"},
        question="legacy", description="", proposal_text="legacy",
        closes_at=int(closes_at), created_at=moment, updated_at=moment,
        policy=dict(document), policy_hash=str(document.get("policy_id") or ""),
        policy_schema_version=60, opens_at=moment)


@pytest.mark.asyncio
async def test_frozen_legacy_quorum_document_still_tallies_identically(
        tmp_path):
    stack = await _stack(tmp_path, members=_members(11, 12, 13))
    try:
        document = _legacy_document(quorum=3)
        vote = _restore_legacy_vote("legacy-frozen", document)
        assert stack.vote_store.create(vote)
        now = int(stack.clock["now"])
        # One valid yes is below the frozen quorum: legacy result is not
        # approved even though a new vote would approve it.
        tally, reason = await stack.lifecycle._tally(
            vote, [_ballot(vote.vote_id, 11, votes.OPTION_YES,
                           updated_at=now)])
        assert reason == "quorum_short"
        assert tally["approved"] is False
        assert tally["quorum"] == 3
        assert tally["configured_quorum"] == 3
        # Meeting the frozen quorum and threshold keeps the old approval.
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


# ── single rule: chat size never selects another route ─────────────────────
@pytest.mark.asyncio
async def test_new_microgroup_document_publishes_poll_not_owner_route(
        tmp_path):
    stack = await _stack(tmp_path, member_count=3, members=_members())
    try:
        document = conditions.build_deterministic_document(
            capability="mute", duration_seconds=600, cadence=1,
            target_scope="member", target_user_id=TARGET,
            target_username="u", target_label="U",
            initiator_user_id=BUYER, revision=1,
            decision_mode=policy.DECISION_MICROGROUP,
            poll_duration_seconds=600)
        _order, vote = await _publish(stack, document)
        # A legacy microgroup quote crossing deployment creates a NEW poll.
        assert stack.session.polls
        assert vote.state == votes.VOTE_OPEN
        assert vote.intent["decision_mode"] == votes.DECISION_POLL
        assert vote.intent["single_rule"] is True
        controls = [m for m in stack.session.messages
                    if m.get("reply_markup") is not None]
        assert controls
        assert not any(
            "ownerok" in str(getattr(button, "callback_data", ""))
            or "ownerno" in str(getattr(button, "callback_data", ""))
            for control in controls
            for row in control["reply_markup"].inline_keyboard
            for button in row)
        result = await stack.lifecycle.owner_decision(
            vote.vote_id, actor_user_id=OWNER, chat_id=CHAT, approve=True)
        assert result.ok is False and result.reason == "not_applicable"
        assert stack.session.restricted == []
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_stored_legacy_owner_preview_confirms_as_a_poll(tmp_path):
    stack = await _stack(tmp_path, member_count=4, members=_members(11, 12))
    try:
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview"
        # Simulate a card created by the previous deployment: the durable
        # session still advertises owner confirmation.
        stored = stack.vote_store.session(preview.session_id)
        assert stored is not None
        patched = dict(stored.preview or {})
        patched["decision_mode"] = votes.DECISION_OWNER_CONFIRMATION
        patched["initiator_is_owner"] = False
        patched["buttons"] = [
            {"id": "confirm", "label": "Подтвердить действие"},
            {"id": "edit", "label": "Изменить"},
            {"id": "cancel", "label": "Отмена"},
        ]
        assert stack.vote_store.update_session(
            preview.session_id, preview=patched,
            expected_revision=stored.revision)

        confirmed = await intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == "purchased", (
            confirmed.status, confirmed.reason, confirmed.text)
        message = (confirmed.text or "").lower()
        assert "голосование" in message
        assert "ожидаю подтверждения" not in message
        assert "владельц" not in message
        assert "выполняю действие" not in message

        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, confirmed.order_id)
        assert vote.intent["decision_mode"] == votes.DECISION_POLL
        assert vote.intent["single_rule"] is True
        assert stack.session.polls
        assert not any(
            "ownerok" in str(getattr(button, "callback_data", ""))
            for message_row in stack.session.messages
            for row in (getattr(message_row.get("reply_markup"),
                                "inline_keyboard", None) or [])
            for button in row)

        # The legacy handler label path is normalized too.
        markup = handlers_shop_votes._preview_keyboard(
            "session", fingerprint="fp")
        labels = [button.text for row in markup.inline_keyboard
                  for button in row]
        assert "Подтвердить действие" not in labels
        assert "Изменить" not in labels
        assert "Изменить действие" in labels
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_ordinary_member_in_three_member_chat_gets_a_poll(tmp_path):
    stack = await _stack(tmp_path, member_count=3, members=_members())
    try:
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview", (preview.status, preview.reason)
        assert preview.preview["decision_mode"] == votes.DECISION_POLL
        assert preview.preview["initiator_is_owner"] is False

        _confirmed, vote = await _confirm_and_publish(stack, intake, preview)
        assert vote.state == votes.VOTE_OPEN
        assert vote.intent["decision_mode"] == votes.DECISION_POLL
        assert stack.session.polls
        assert not any("shopmod:ownerok:" in str(message.get("reply_markup"))
                       for message in stack.session.messages)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_unknown_participant_count_does_not_block_preview(tmp_path):
    stack = await _stack(tmp_path, member_count=3, members=_members())
    try:
        original = stack.session.make_request

        async def unavailable_count(bot, method, timeout=None):
            if type(method).__name__ == "GetChatMemberCount":
                raise RuntimeError("member count unavailable")
            return await original(bot, method, timeout=timeout)

        stack.session.make_request = unavailable_count
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview", (preview.status, preview.reason)
        assert preview.preview["decision_mode"] == votes.DECISION_POLL
        _confirmed, vote = await _confirm_and_publish(stack, intake, preview)
        assert vote.state == votes.VOTE_OPEN
        assert stack.session.polls
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_admin_read_failure_does_not_block_poll(tmp_path):
    stack = await _stack(tmp_path, member_count=3, members=_members())
    try:
        original = stack.session.make_request

        async def unavailable_admins(bot, method, timeout=None):
            if type(method).__name__ == "GetChatAdministrators":
                raise RuntimeError("administrators unavailable")
            return await original(bot, method, timeout=timeout)

        stack.session.make_request = unavailable_admins
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview", (preview.status, preview.reason)
        assert preview.preview["decision_mode"] == votes.DECISION_POLL
        _confirmed, vote = await _confirm_and_publish(stack, intake, preview)
        assert vote.intent["decision_mode"] == votes.DECISION_POLL
        assert stack.session.polls
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_new_preview_and_control_have_no_quorum_text(tmp_path):
    stack = await _stack(tmp_path, member_count=8, members=_members(11, 12))
    try:
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview", (preview.status, preview.reason)
        assert "кворум" not in preview.text.lower()
        assert "больше" in preview.text.lower()
        assert "равенстве" in preview.text.lower()
        _confirmed, _vote = await _confirm_and_publish(stack, intake, preview)
        controls = [str(m.get("text") or "") for m in stack.session.messages
                    if "Голосование открытое" in str(m.get("text") or "")]
        assert controls
        for text in controls:
            assert "кворум" not in text.lower()
            assert "больше" in text.lower()
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_legacy_document_new_publication_uses_single_rule_control(
        tmp_path):
    stack = await _stack(tmp_path, member_count=8, members=_members(11, 12))
    try:
        document = _legacy_document(quorum=3)
        _order, vote = await _publish(stack, document)
        controls = [str(m.get("text") or "") for m in stack.session.messages
                    if "Голосование открытое" in str(m.get("text") or "")]
        assert controls
        # A legacy quote crossing deployment creates a NEW single-rule poll:
        # its control text must not advertise the old quorum.
        assert not any("Кворум" in text for text in controls)
        assert any("больше" in text.lower() for text in controls)
        assert vote.intent["single_rule"] is True
        assert vote.intent["decision_mode"] == votes.DECISION_POLL
    finally:
        await stack.close()


def test_admin_panel_hides_zero_quorum_but_keeps_legacy_text():
    now = datetime.now(timezone.utc)
    new_entry = SimpleNamespace(
        intent={"effective_quorum": 0, "configured_quorum": 0,
                "eligible_voters": 5})
    assert shop_panel._vote_quorum(new_entry) == (None, None)
    new_line = shop_panel._process_line(
        shop_panel.ProcessEntry(ProductKey.MODERATION, "идёт голосование"),
        now=now)
    assert "кворум" not in new_line.lower()

    legacy_entry = SimpleNamespace(
        intent={"effective_quorum": 2, "eligible_voters": 5})
    assert shop_panel._vote_quorum(legacy_entry) == (2, 5)
    legacy_line = shop_panel._process_line(
        shop_panel.ProcessEntry(
            ProductKey.MODERATION, "идёт голосование",
            quorum=2, eligible_voters=5),
        now=now)
    assert "кворум" in legacy_line.lower()


@pytest.mark.asyncio
async def test_new_vote_drops_legacy_quorum_payload_only_for_new_rows(
        tmp_path):
    stack = await _stack(tmp_path, member_count=8,
                         members=_members(11, 12, 13))
    try:
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        for key in ("participant_count", "eligible_voters",
                    "configured_quorum", "quorum", "quorum_source"):
            assert key not in preview.preview
        _confirmed, vote = await _confirm_and_publish(stack, intake, preview)
        for key in ("eligible_voters", "configured_quorum",
                    "effective_quorum", "quorum_source"):
            assert key not in vote.intent

        legacy_doc = _legacy_document(quorum=3)
        _order, legacy_vote = await _publish(stack, legacy_doc)
        # A legacy quote that creates a new row is still the single rule: it
        # stores no quorum payload, like every other new vote.
        assert legacy_vote.intent["single_rule"] is True
        assert legacy_vote.intent["decision_mode"] == votes.DECISION_POLL
        for key in ("eligible_voters", "configured_quorum",
                    "effective_quorum", "quorum_source"):
            assert key not in legacy_vote.intent

        # An already-existing frozen row keeps its stored conditions.
        restored = _restore_legacy_vote("legacy-stored", legacy_doc)
        assert stack.vote_store.create(restored)
        now = int(stack.clock["now"])
        tally, _reason = await stack.lifecycle._tally(
            restored, [
                _ballot(restored.vote_id, 11, votes.OPTION_YES,
                        updated_at=now),
                _ballot(restored.vote_id, 12, votes.OPTION_YES,
                        updated_at=now),
                _ballot(restored.vote_id, 13, votes.OPTION_YES,
                        updated_at=now),
            ])
        assert tally["quorum"] == 3
        assert tally["configured_quorum"] == 3
        assert tally["approved"] is True
    finally:
        await stack.close()


# ── single rule: unknown/shrinking participant count is not a gate ─────────
@pytest.mark.asyncio
async def test_confirm_proceeds_when_participant_count_unavailable(tmp_path):
    stack = await _stack(tmp_path, member_count=4, members=_members(11))
    try:
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview"
        assert preview.preview["decision_mode"] == votes.DECISION_POLL

        original = stack.session.make_request

        async def unavailable_count(bot, method, timeout=None):
            if type(method).__name__ == "GetChatMemberCount":
                raise RuntimeError("count unavailable")
            return await original(bot, method, timeout=timeout)

        stack.session.make_request = unavailable_count
        confirmed = await intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == "purchased", (
            confirmed.status, confirmed.reason, confirmed.text)
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, confirmed.order_id)
        assert vote.state == votes.VOTE_OPEN
        assert stack.session.polls
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_confirm_publishes_poll_when_chat_size_changes(tmp_path):
    stack = await _stack(tmp_path, member_count=4, members=_members(11))
    try:
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview"
        assert preview.preview["decision_mode"] == votes.DECISION_POLL

        # A 4→3 change would have crossed the removed microgroup threshold.
        stack.session.member_count = 3
        confirmed = await intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == "purchased", (
            confirmed.status, confirmed.reason, confirmed.text)
        await sim.publish_via_worker(stack)
        vote = sim.latest_vote(stack, confirmed.order_id)
        assert vote.state == votes.VOTE_OPEN
        assert vote.intent["decision_mode"] == votes.DECISION_POLL
        assert stack.session.polls
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_publish_proceeds_when_participant_count_unavailable(tmp_path):
    stack = await _stack(tmp_path, member_count=4, members=_members(11),
                         price=75)
    try:
        _plan_obj, document, reason = await _plan(stack)
        assert reason == ""
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=75, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600),
            vote_policy=document)
        original = stack.session.make_request

        async def unavailable_count(bot, method, timeout=None):
            if type(method).__name__ == "GetChatMemberCount":
                raise RuntimeError("count unavailable")
            return await original(bot, method, timeout=timeout)

        stack.session.make_request = unavailable_count
        results = await stack.run_shop_worker()
        assert results
        assert stack.session.polls
        assert not sim.outbox_refunds(stack)
        assert stack.shop_store.get(order.order_id).status \
            in (OrderStatus.EXECUTING, OrderStatus.DELIVERED)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_new_personality_control_has_no_quorum_text(tmp_path):
    stack = await _stack(tmp_path, member_count=6, members=_members(11))
    try:
        document = conditions.build_deterministic_document(
            capability="personality_change", duration_seconds=3600,
            cadence=1, target_scope="chat", target_user_id=None,
            initiator_user_id=BUYER, revision=1,
            decision_mode=policy.DECISION_POLL,
            poll_duration_seconds=600)
        order = await sim.purchase(
            stack, ProductKey.PERSONALITY_VOTE, price=0,
            duration_seconds=3600,
            target=sim.personality_target(text="Новая спокойная личность"),
            vote_policy=document)
        await sim.publish_via_worker(stack)
        sim.latest_vote(stack, order.order_id)
        controls = [str(m.get("text") or "") for m in stack.session.messages
                    if "Предложение новой личности" in str(m.get("text") or "")]
        assert controls
        for text in controls:
            assert "кворум" not in text.lower()
            assert "больше" in text.lower()
    finally:
        await stack.close()


# ── rev131: the single rule is independent of chat size ───────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("member_count", [3, 4, 8])
async def test_same_poll_rule_for_three_four_and_eight_member_chats(
        tmp_path, monkeypatch, member_count):
    _patch_global_policy(monkeypatch, False)
    resolver = _scoped_resolver(global_enabled=False, chat_enabled=True)
    stack = await _stack(tmp_path, member_count=member_count,
                         members=_members(11), policy_resolver=resolver)
    try:
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview", (preview.status, preview.reason)
        assert preview.preview["decision_mode"] == votes.DECISION_POLL
        _confirmed, vote = await _confirm_and_publish(stack, intake, preview)
        assert vote.state == votes.VOTE_OPEN
        assert vote.intent["decision_mode"] == votes.DECISION_POLL
        assert stack.session.polls
        assert not any("shopmod:ownerok:" in str(message.get("reply_markup"))
                       for message in stack.session.messages)
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_nonowner_in_three_member_chat_gets_poll(tmp_path, monkeypatch):
    _patch_global_policy(monkeypatch, True)
    resolver = _scoped_resolver(global_enabled=True, chat_enabled=True)
    stack = await _stack(tmp_path, member_count=3, members=_members(),
                         policy_resolver=resolver)
    try:
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview"
        assert preview.preview["decision_mode"] == votes.DECISION_POLL
        assert preview.preview["initiator_is_owner"] is False
        _confirmed, vote = await _confirm_and_publish(stack, intake, preview)
        assert vote.intent["decision_mode"] == votes.DECISION_POLL
        assert stack.session.polls
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_count_failure_at_publish_keeps_valid_paid_poll(
        tmp_path, monkeypatch):
    _patch_global_policy(monkeypatch, True)
    resolver = _scoped_resolver(
        global_enabled=True, chat_enabled=False, price=75)
    stack = await _stack(tmp_path, member_count=3, members=_members(),
                         price=75, policy_resolver=resolver)
    try:
        _plan_obj, document, reason = await _plan(stack)
        assert reason == ""
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=75, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600),
            vote_policy=document)
        original = stack.session.make_request

        async def unavailable_count(bot, method, timeout=None):
            if type(method).__name__ == "GetChatMemberCount":
                raise RuntimeError("count unavailable")
            return await original(bot, method, timeout=timeout)

        stack.session.make_request = unavailable_count
        await sim.publish_via_worker(stack)
        assert stack.session.polls
        assert not sim.outbox_refunds(stack)
        assert stack.shop_store.get(order.order_id).status \
            in (OrderStatus.EXECUTING, OrderStatus.DELIVERED)
    finally:
        await stack.close()


# ── rev137: unavailable chat scope is not global fallback ─────────────────
@pytest.mark.asyncio
@pytest.mark.parametrize("global_enabled", [True, False])
async def test_unavailable_scope_refuses_plan_before_preview(
        tmp_path, global_enabled):
    resolver = _scoped_resolver(
        global_enabled=global_enabled, chat_enabled=not global_enabled,
        reader_fails=True)
    stack = await _stack(tmp_path, member_count=3, members=_members(),
                         policy_resolver=resolver)
    try:
        intake = _intake_with_llm(stack)
        decision = await moderation.inspect_chat_decision(
            stack.bot, chat_id=CHAT, initiator_user_id=BUYER)
        plan, document, reason = await intake._plan_vote(
            chat_id=CHAT, user_id=BUYER, intent=_intent(),
            duration_seconds=600, decision=decision)
        assert plan is None and document is None
        assert reason == "chat_facts_unavailable"
        preview = await _describe_moderation(intake)
        assert preview.status == "unavailable"
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.session.invoices == []
        assert not stack.session.polls
    finally:
        await stack.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("global_enabled", [True, False])
async def test_unavailable_scope_refuses_confirm_before_order(
        tmp_path, global_enabled):
    failing = {"fail": False}
    resolver = _scoped_resolver(
        global_enabled=global_enabled, chat_enabled=not global_enabled,
        fail_state=failing)
    stack = await _stack(tmp_path, member_count=3, members=_members(),
                         policy_resolver=resolver)
    try:
        intake = _intake_with_llm(stack)
        preview = await _describe_moderation(intake)
        assert preview.status == "preview"
        assert preview.preview["decision_mode"] == votes.DECISION_POLL
        failing["fail"] = True
        confirmed = await intake.confirm(
            user_id=BUYER, chat_id=CHAT, session_id=preview.session_id,
            expected_fingerprint=preview.preview["fingerprint"])
        assert confirmed.status == "unavailable"
        assert confirmed.reason == "chat_facts_unavailable"
        assert confirmed.retryable is True
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.session.invoices == []
        assert not stack.session.polls
    finally:
        await stack.close()


@pytest.mark.asyncio
@pytest.mark.parametrize("global_enabled", [True, False])
async def test_unavailable_scope_still_publishes_frozen_deterministic_poll(
        tmp_path, global_enabled):
    failing = {"fail": False}
    resolver = _scoped_resolver(
        global_enabled=global_enabled, chat_enabled=not global_enabled,
        price=75, fail_state=failing)
    stack = await _stack(tmp_path, member_count=4, members=_members(11),
                         price=75, policy_resolver=resolver)
    try:
        _plan_obj, document, reason = await _plan(stack)
        assert reason == ""
        order = await sim.purchase(
            stack, ProductKey.MODERATION, price=75, duration_seconds=600,
            target=sim.moderation_target(duration_seconds=600),
            vote_policy=document)
        failing["fail"] = True
        results = await stack.run_shop_worker()
        assert results
        # The timer and single rule are frozen in the document; a later
        # chat-scope read failure cannot block the already-paid poll.
        assert stack.session.polls
        assert not sim.outbox_refunds(stack)
        assert stack.shop_store.get(order.order_id).status \
            in (OrderStatus.EXECUTING, OrderStatus.DELIVERED)
    finally:
        await stack.close()
