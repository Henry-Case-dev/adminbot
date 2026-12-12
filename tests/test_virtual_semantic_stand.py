"""Virtual semantic stand: deterministic mechanics of the real product path.

The virtual populated chat (``virtual_telegram_sim``) runs the real intake,
pricing, checkout, vote lifecycle, moderation effect and SQLite order/ledger
code.  In this isolated test the *model transport* is frozen to typed
intent payloads (the same transport boundary the existing commercial-path
tests use); the phrase's meaning is therefore not tested here.  The live
semantic run with the real configured LLM is
``scripts/run_virtual_semantic_stand.py`` and is recorded in
``evidence/virtual-semantic-<sha>/``.

Why this test exists: it proves that everything *around* the model (target
resolution through the real identity directory, product pricing, free/paid
authorization, native poll, ballots, moderation effect and order delivery)
works on the populated virtual stand, and that reverse media actions require a
real shop origin.  It runs without any LLM keys.
"""
from __future__ import annotations

import json

import pytest

from services import shop_votes as votes
from services.shop_moderation_intake import (
    STATUS_CLARIFICATION,
    STATUS_PREVIEW,
    STATUS_PURCHASED,
)
from tests.support.virtual_semantic_scenario import (
    SemanticCase,
    build_intake,
    run_semantic_case,
    seed_identity_directory,
)
from tests.support.virtual_telegram_log import load_run, start_run
from tests.support.virtual_telegram_sim import (
    DEFAULT_BUYER,
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    VirtualParticipant,
    build_stack,
)
from handlers.shop_votes import setup_shop_votes

POLL_SECONDS = 600
TARGET_MUTE = 11
TARGET_MEDIA = 12
TARGET_FOREIGN = 13
BOT_ID = 30000


class FrozenIntentLLM:
    """Model transport boundary only: returns a pre-frozen typed decision."""

    def __init__(self, payloads):
        self.payloads = list(payloads)
        self.calls = []

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        self.calls.append(messages)
        if not self.payloads:
            raise AssertionError("frozen LLM has no payload left")
        return self.payloads.pop(0)


def _people():
    return [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(DEFAULT_BUYER, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(TARGET_MUTE, "member", first_name="U11",
                           username="u11"),
        VirtualParticipant(TARGET_MEDIA, "member", first_name="U12",
                           username="u12"),
        VirtualParticipant(TARGET_FOREIGN, "member", first_name="U13",
                           username="u13"),
        VirtualParticipant(BOT_ID, "bot", first_name="Бот",
                           username="adminbot"),
    ]


def _payload(capability, *, duration=None, mention, **extra):
    body = {"capability": capability, "target_mention": mention,
            "needs_clarification": False}
    if duration is not None:
        body["duration_seconds"] = int(duration)
    body.update(extra)
    return json.dumps(body, ensure_ascii=False)


def _set_policy(monkeypatch):
    policy = votes.VotePolicy(poll_seconds=POLL_SECONDS, quorum=0)
    monkeypatch.setattr(votes, "vote_policy", lambda *a, **k: policy)
    import services.shop_vote_lifecycle as lifecycle_module
    monkeypatch.setattr(lifecycle_module, "vote_policy",
                        lambda *a, **k: policy)


@pytest.mark.asyncio
async def test_virtual_semantic_stand_real_path_with_frozen_transport(
        tmp_path, monkeypatch):
    _set_policy(monkeypatch)
    people = _people()
    run = start_run(
        scenario="virtual-semantic-deterministic", seed=11,
        config={"chat_size": len(people), "mode": "deterministic",
                "poll_seconds": POLL_SECONDS,
                "participants": [p.__dict__ for p in people]},
        expected=("real semantic intake/pricing/vote/effect path with a "
                  "frozen model transport payload"),
        root=tmp_path / "evidence")
    stack = None
    verdict = "FAIL"
    try:
        stack = await build_stack(
            tmp_path, price=0, member_count=len(people),
            participants=people, seed=11, strict=True)
        run.attach_session(stack.session)
        stack.run_log = run
        await seed_identity_directory(stack, people)

        payloads = [
            _payload("mute", duration=3600, mention="U11"),
            _payload("media_restrict", duration=604800, mention="U12"),
            _payload("media_allow", mention="U12"),
        ]
        llm = FrozenIntentLLM(payloads)
        intake = build_intake(stack, llm)
        setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)

        cases = [
            SemanticCase(
                case_id="mute", text="замуть U11 на час", actor=DEFAULT_BUYER,
                capability="mute", duration_seconds=3600,
                target_user_id=TARGET_MUTE, final_status="restricted",
                permissions={"can_send_messages": False},
                yes_voters=(DEFAULT_BUYER, 12, 13)),
            SemanticCase(
                case_id="media_restrict",
                text="запрети U12 отправлять медиа на неделю",
                actor=DEFAULT_BUYER, capability="media_restrict",
                duration_seconds=604800, target_user_id=TARGET_MEDIA,
                final_status="restricted",
                permissions={"can_send_messages": True,
                             "can_send_photos": False,
                             "can_send_videos": False},
                yes_voters=(DEFAULT_BUYER, 11, 13)),
            SemanticCase(
                case_id="media_allow", text="сними запрет медиа с U12",
                actor=DEFAULT_BUYER, capability="media_allow",
                target_user_id=TARGET_MEDIA, final_status="member",
                permissions={"can_send_messages": True,
                             "can_send_photos": True},
                yes_voters=(DEFAULT_BUYER, 11, 13)),
        ]
        results = []
        for case in cases:
            result = await run_semantic_case(stack, intake, run, case)
            results.append(result)

        assert all(item.ok for item in results), [
            (item.case_id, item.record.get("fail"),
             {k: v for k, v in item.record.items()
              if k in ("describe", "preview", "vote_result", "target_state")})
            for item in results if not item.ok]
        assert len(llm.calls) == len(cases)
        # Each case really created its own durable order and vote.
        assert len(stack.orders.store.list_by_user(DEFAULT_BUYER)) == 3
        assert stack.session.restricted, "no native RestrictChatMember call"

        verdict = ("PASS" if all(check["ok"] for check in run.checks)
                   else "FAIL")
    except Exception as exc:      # noqa: BLE001 - durable FAIL evidence
        run.error(f"{exc.__class__.__name__}: {exc}")
        raise
    finally:
        run.finish(verdict, virtual_state=(
            stack.session.export_state() if stack else None))
        if stack is not None:
            await stack.close()

    loaded = load_run(run.run_id, root=tmp_path / "evidence")
    assert loaded.summary["verdict"] == "PASS"
    types = {event["type"] for event in loaded.replay()}
    assert {"user_message", "intake_preview", "intake_confirm",
            "vote_published", "ballot", "restriction_applied",
            "vote_finalized", "semantic_case_result"} <= types


@pytest.mark.asyncio
async def test_unknown_target_is_clarification_without_order(
        tmp_path, monkeypatch):
    """A model-named identity absent from the chat never becomes a guessed id."""
    _set_policy(monkeypatch)
    people = _people()
    stack = await build_stack(
        tmp_path, price=0, member_count=len(people),
        participants=people, seed=12, strict=True)
    try:
        await seed_identity_directory(stack, people)
        llm = FrozenIntentLLM([
            _payload("mute", duration=3600, mention="U99")])
        intake = build_intake(stack, llm)
        setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)
        outcome = await intake.describe(
            user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            product_key="moderation", text="замуть U99 на час")
        assert outcome.status == STATUS_CLARIFICATION, (outcome.status,
                                                        outcome.reason)
        assert outcome.order_id == ""
        assert stack.orders.store.list_by_user(DEFAULT_BUYER) == []
        assert stack.session.invoices == []
        assert stack.session.polls == {}
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_media_allow_without_shop_origin_is_refused(tmp_path,
                                                          monkeypatch):
    """A foreign/manual media restriction must not be lifted by a purchase."""
    _set_policy(monkeypatch)
    people = _people()
    stack = await build_stack(
        tmp_path, price=0, member_count=len(people),
        participants=people, seed=13, strict=True)
    try:
        await seed_identity_directory(stack, people)
        # Telegram-side media restriction with no shop journal/origin.  Text
        # stays allowed (a media-only restriction, not a mute).
        stack.session.set_member_status(
            TARGET_FOREIGN, "restricted",
            permissions={"can_send_messages": True,
                         "can_send_photos": False,
                         "can_send_videos": False})
        llm = FrozenIntentLLM([
            _payload("media_allow", mention="U13")])
        intake = build_intake(stack, llm)
        setup_shop_votes(intake=intake, lifecycle=stack.lifecycle)
        outcome = await intake.describe(
            user_id=DEFAULT_BUYER, chat_id=DEFAULT_CHAT,
            product_key="moderation", text="сними запрет медиа с U13")
        # The product refuses to lift a restriction it did not create.
        assert outcome.status == "unavailable"
        assert outcome.reason == "protected_restriction"
        assert outcome.order_id == ""
        assert stack.orders.store.list_by_user(DEFAULT_BUYER) == []
        assert stack.session.invoices == []
        assert stack.session.polls == {}
    finally:
        await stack.close()
