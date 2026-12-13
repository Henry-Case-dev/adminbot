"""VIRTUAL-SEMANTIC-01 / P3 — a model ref must not beat the user's target.

Independent P3 review ``evidence/virtual-semantic-p3-review/REVIEW.md`` (F1):
the required phrase «Бот, снова разреши @u6003 отправлять медиа» passed on one
real-L1 shape but failed on another.  In ``journey14`` the real L1 planner
returned ``target_username=null``, ``target_ref="#6003"``,
``target_label="Сергей"``, and the specialized intake parse returned the
invented ``target_ref="p20"`` with ``target_mention="Сергея"``.  ``p20`` was a
real roster handle of a *former* participant, so the checkout reported
«Этот участник сейчас не в чате» (``target_not_member``) although 6003 was a
current member: no preview, no order, no invoice.

Two owning mechanisms are covered here with the exact recorded payloads:

* ``_materialize_target`` now reads the @username the user actually typed (an
  exact identity key, not a phrase) and resolves it through the same canonical
  directory, so a model-chosen roster ref cannot name a different person;
* ``_has_explicit_target`` only treats a ref as evidence when it is a real
  roster handle, so an invented ref no longer suppresses the first semantic
  read (L1) of the same message.

The negative case proves a truly unknown typed username still asks and never
creates an order/invoice.  Whole-media absorption, the primary P3 plan and the
P2 control have their own suites (``test_moderation_media_allow_filter_01.py``,
``test_moderation_media_condition_01.py``) and are re-run together with this
file; this file does not duplicate them.
"""
from __future__ import annotations

import json

import pytest

from services import addressee_resolution as addressees
from services import shop_moderation_intent as mi
from tests.test_moderation_natural_target_resolution import LightWorkerDb
from tests.test_shop_moderation_intake import (
    BUYER,
    CHAT,
    FakeBot,
    FakeLLM,
    _close,
    _stack,
)

P3_TEXT = "Бот, снова разреши @u6003 отправлять медиа"
TARGET = 6003
LEFT_USER = 999001

#: The exact specialized-intake payload recorded for journey14
#: (``evidence/virtual-semantic-p3-fixed/attempts/journey14/llm_raw.json``,
#: ``purpose=shop_moderation_intent``).
JOURNEY14_INTAKE_PAYLOAD = json.dumps({
    "capability": "media_allow", "duration_seconds": None,
    "indefinite": False, "cadence": None, "match_media": None,
    "effect_duration_seconds": None, "schedule": None,
    "target_ref": "p20", "target_username": None,
    "target_mention": "Сергея", "reason": None,
    "needs_clarification": False, "question": None,
})

#: The exact L1 ``service_params`` recorded for journey14.
JOURNEY14_L1_PARAMS = {
    "action": "unmute", "duration_seconds": None,
    "target_username": None, "target_label": "Сергей",
    "target_ref": "#6003", "relation": "new", "indefinite": False,
    "match_media": "media",
}


def _rows(*, exact_name=False):
    """20 identities so a model-invented ``p20`` collides with a real handle.

    ``p7`` is member 6003; ``p20`` is a known *former* participant.  This is
    the collision the live run hit: the invented ref was resolvable but named
    the wrong (absent) person.
    """
    target_name = "Сергей" if exact_name else "Сергей Орлов"
    rows = [{"user_id": 800000 + i, "first_name": f"F{i}", "last_name": "X",
             "username": f"f{i}", "membership_status": "member"}
            for i in range(1, 7)]
    rows.append({"user_id": TARGET, "first_name": "Сергей",
                 "last_name": ("" if exact_name else "Орлов"),
                 "username": "u6003", "membership_status": "member"})
    rows += [{"user_id": 800000 + i, "first_name": f"F{i}", "last_name": "X",
              "username": f"f{i}", "membership_status": "member"}
             for i in range(8, 20)]
    rows.append({"user_id": LEFT_USER, "first_name": "Ушедший",
                 "last_name": "", "username": "left_person",
                 "membership_status": "left"})
    assert target_name  # documents the fixture contract
    return rows


def _bot():
    return FakeBot(statuses={TARGET: "restricted", LEFT_USER: "left"})


def _lookup(bot):
    async def lookup(uid):
        return await bot.get_chat_member(CHAT, int(uid))
    return lookup


@pytest.mark.asyncio
async def test_journey14_payload_resolves_the_typed_username_not_the_ref():
    """Exact journey14 L1/intake payloads: the target is the member 6003.

    ``p20`` is a real roster handle here, so the ref cannot simply be rejected
    as "not a handle": the user's own ``@u6003`` is the formal identity key
    that must win.
    """
    db = LightWorkerDb(_rows())
    bot = _bot()
    roster = await addressees.build_roster(
        chat_id=CHAT, db=db, bot=bot, now_ts=1_800_000_000)
    assert roster.get("p20") is not None
    assert roster.get("p20").user_id == LEFT_USER

    parsed = await mi.parse_intent(
        FakeLLM(JOURNEY14_INTAKE_PAYLOAD), P3_TEXT, roster=roster,
        lookup_member=_lookup(bot), chat_id=CHAT, db=db, bot=bot)

    assert parsed.target_user_id == TARGET, parsed
    assert parsed.target_resolution == "resolved", parsed

    target, reason = mi.resolve_target(
        parsed, reply=None, buyer_user_id=BUYER, roster=roster, bot=bot)
    assert reason == "", reason
    assert target.user_id == TARGET

    intent, reason, missing = mi.build_intent(
        parsed, reply=None, buyer_user_id=BUYER, fallback_seconds=None,
        max_seconds=0, proposal_text=P3_TEXT, roster=roster, bot=bot)
    assert intent is not None, (reason, missing)
    assert intent.capability == mi.CAP_MEDIA_ALLOW
    assert intent.target_user_id == TARGET


@pytest.mark.asyncio
async def test_journey14_intake_never_reports_not_member_for_a_member(tmp_path):
    """The same payloads through the real intake/checkout, not just the parser.

    The lightweight harness has no stored shop media restriction, so the order
    correctly stops at the reverse precondition (``not_restricted``).  What
    matters here is that it *reached* that check with target 6003 instead of
    answering «Этот участник сейчас не в чате».
    """
    db = LightWorkerDb(_rows())
    bot = _bot()
    stack = _stack(tmp_path, db=db, bot=bot,
                   llm_payload=JOURNEY14_INTAKE_PAYLOAD)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=P3_TEXT, reply=None, established=JOURNEY14_L1_PARAMS)
        assert outcome.reason == "not_restricted", outcome
        assert "не в чате" not in (outcome.text or "")
        assert "не в чате" not in (outcome.question or "")
        assert "target_not_member" not in (outcome.missing or ())
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_invented_unresolvable_ref_falls_back_to_the_l1_named_target(
        tmp_path):
    """A ref that is not a roster handle does not suppress the L1 target.

    ``p99`` matches nothing.  The L1 label «Сергей» resolves through the
    canonical directory (exact display name); the fallback must use it rather
    than dead-end on the invented handle.
    """
    db = LightWorkerDb(_rows(exact_name=True))
    bot = _bot()
    payload = json.dumps({
        "capability": "media_allow", "duration_seconds": None,
        "indefinite": False, "cadence": None, "match_media": None,
        "effect_duration_seconds": None, "schedule": None,
        "target_ref": "p99", "target_username": None,
        "target_mention": "Сергея", "reason": None,
        "needs_clarification": False, "question": None,
    })
    stack = _stack(tmp_path, db=db, bot=bot, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="Бот, снова разреши Сергею отправлять медиа", reply=None,
            established=JOURNEY14_L1_PARAMS)
        assert outcome.reason == "not_restricted", outcome
        assert "не в чате" not in (outcome.text or "")
        assert "target_not_member" not in (outcome.missing or ())
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)


@pytest.mark.asyncio
async def test_repeated_typed_username_is_not_requeried_after_outage(tmp_path):
    """A typed @username already typed as unavailable is not looked up twice.

    The new message-text cross-check must keep the existing contract: a
    clarification that repeats the same name does not re-query an unavailable
    source, and the honest reason survives.
    """
    from services import participant_directory as pdir
    from services.mtproto_identity import MtprotoUnavailable

    payloads = [
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_username": "leha", "needs_clarification": False}),
        json.dumps({"capability": "mute", "duration_seconds": 3600,
                    "target_mention": "Леха", "needs_clarification": False}),
    ]
    calls = {"n": 0}

    def dynamic(_messages):
        index = min(calls["n"], len(payloads) - 1)
        calls["n"] += 1
        return payloads[index]

    stack = _stack(tmp_path, llm_payload=dynamic)
    telegram_calls = {"n": 0}

    class _FakeMt:
        available = False

        async def resolve_username(self, username):
            telegram_calls["n"] += 1
            raise MtprotoUnavailable("network_unavailable")

    pdir.set_runtime(pdir.ParticipantDirectory(
        None, bot=stack.bot, mtproto=_FakeMt()))
    try:
        first = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="замьютить @leha на час", reply=None)
        assert first.status == "clarification", first
        second = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text="ну да, @leha", reply=None, session_id=first.session_id)
        assert second.status == "clarification", second
        asked = second.question or second.text or ""
        assert "не удалось проверить" in asked
        assert "Не нашёл" not in asked
        assert telegram_calls["n"] == 1
    finally:
        pdir.set_runtime(None)
        _close(stack)


@pytest.mark.asyncio
async def test_message_only_action_keeps_the_reply_reference():
    """A mentioned @username does not replace the replied message.

    ``delete_message`` is addressed by the message, not by a person; the new
    typed-username cross-check must not turn it into a user identity and lose
    the only concrete reference.
    """
    db = LightWorkerDb(_rows())
    bot = _bot()
    roster = await addressees.build_roster(
        chat_id=CHAT, db=db, bot=bot, now_ts=1_800_000_000)
    payload = json.dumps({
        "capability": "delete_message", "target_ref": "reply",
        "target_username": None, "target_mention": None,
        "needs_clarification": False})
    text = "удали это сообщение, писал @u6003"
    parsed = await mi.parse_intent(
        FakeLLM(payload), text, roster=roster, lookup_member=_lookup(bot),
        chat_id=CHAT, db=db, bot=bot)

    intent, reason, missing = mi.build_intent(
        parsed, reply=mi.ReplyTarget(message_id=321, user_id=TARGET),
        buyer_user_id=BUYER, fallback_seconds=None, max_seconds=0,
        proposal_text=text, roster=roster, bot=bot)
    assert intent is not None, (reason, missing)
    assert intent.target_message_id == 321
    assert intent.target_user_id is None


@pytest.mark.asyncio
async def test_unknown_typed_username_still_asks_and_creates_nothing(
        tmp_path):
    """Negative: a truly unknown @username asks; no order/invoice is created.

    The invented ``p20`` (a known former member) must not be silently used as
    a substitute for the account the user typed.
    """
    db = LightWorkerDb(_rows())
    bot = _bot()
    unknown = "u404404"
    payload = json.dumps({
        "capability": "media_allow", "duration_seconds": None,
        "indefinite": False, "cadence": None, "match_media": None,
        "effect_duration_seconds": None, "schedule": None,
        "target_ref": "p20", "target_username": None,
        "target_mention": "Ноунейма", "reason": None,
        "needs_clarification": False, "question": None,
    })
    stack = _stack(tmp_path, db=db, bot=bot, llm_payload=payload)
    try:
        outcome = await stack.intake.describe(
            user_id=BUYER, chat_id=CHAT, product_key="moderation",
            text=f"Бот, снова разреши @{unknown} отправлять медиа",
            reply=None, established=JOURNEY14_L1_PARAMS)
        assert outcome.status == "clarification", outcome
        asked = outcome.question or outcome.text or ""
        assert asked, outcome
        # The unknown typed account is asked about (or reported as not
        # verifiable); the invented ref's absent participant is never named
        # and never becomes the target.
        assert unknown in asked or "проверить" in asked, outcome
        assert "Ушедший" not in asked and "left_person" not in asked
        assert "не в чате" not in asked
        assert outcome.preview in ({}, None)
        assert stack.orders.store.list_by_user(BUYER) == []
        assert stack.bot.invoices == []
    finally:
        _close(stack)
