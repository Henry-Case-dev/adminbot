"""Shared addressee resolution: every real source, no source mandatory.

The model chooses whom the user means; these tests prove the server resolves
that choice only through real chat data and refuses to guess.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from services import addressee_resolution as addr
from services import shop_moderation_intent as mi

CHAT = -1005778012842
BUYER = 7001
ALICE = 5005
BOB = 5006


class FakeDb:
    def __init__(self, *, participants=None, messages=None):
        self.participants = participants or []
        self.messages = messages or {}

    async def get_active_participants(self, chat_id, since_ts, cap):
        return list(self.participants)

    async def list_tg_identity_chat_rows(self, chat_id, limit=None):
        rows = [{
            "user_id": item["user_id"],
            "first_name": item.get("author_name", ""),
            "last_name": "",
            "username": item.get("username", ""),
            "membership_status": "member",
            "is_bot": False,
        } for item in self.participants]
        return rows[:int(limit)] if limit is not None else rows

    async def get_tg_chat_sync_state(self, chat_id):
        count = len(self.participants)
        return {"completeness": "full", "known_count": count,
                "telegram_count": count, "last_sync_at": 1, "reason": "",
                "retry_after_at": 0}

    async def find_tg_chat_identities_by_name(self, chat_id, name):
        norm = " ".join(str(name or "").split()).casefold()
        return [{
            "user_id": item["user_id"],
            "first_name": item.get("author_name", ""),
            "last_name": "", "username": item.get("username", ""),
            "membership_status": "member", "is_bot": False,
        } for item in self.participants
            if str(item.get("author_name") or "").casefold() == norm]

    async def find_tg_identities_by_username(self, username):
        norm = str(username or "").lstrip("@").casefold()
        return [{
            "user_id": item["user_id"],
            "first_name": item.get("author_name", ""),
            "last_name": "", "username": item.get("username", ""),
            "membership_status": "member", "is_bot": False,
        } for item in self.participants
            if str(item.get("username") or "").casefold() == norm]

    async def get_tg_membership(self, chat_id, user_id):
        for item in self.participants:
            if int(item["user_id"]) == int(user_id):
                return {"chat_id": int(chat_id), "user_id": int(user_id),
                        "status": "member", "is_member": 1,
                        "source": "test", "generation": 0, "updated_at": 0}
        return None

    async def get_smart_message_by_tg_id(self, chat_id, message_id):
        return self.messages.get((int(chat_id), int(message_id)))


class FakeBot:
    id = 42

    def __init__(self, *, members=None, username=""):
        self.members = members or {}
        self.username = username

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=chat_id, type="supergroup",
                               username=self.username)

    async def get_chat_member(self, chat_id, user_id):
        return self.members.get(int(user_id))


def _person(user_id, name, username=""):
    return SimpleNamespace(id=user_id, first_name=name, last_name="",
                           username=username, is_bot=False)


def _reply(user_id=ALICE, username="u5005", name="Лёха", message_id=77):
    return mi.ReplyTarget(user_id=user_id, username=username, name=name,
                          message_id=message_id)


def _db():
    return FakeDb(participants=[
        {"user_id": ALICE, "author_name": "Лёха", "cnt": 9},
        {"user_id": BOB, "author_name": "Борис", "cnt": 3},
    ])


@pytest.mark.asyncio
async def test_reply_is_one_source_not_a_requirement():
    roster = await addr.build_roster(chat_id=CHAT, reply=_reply())
    candidate = roster.get("reply")
    assert candidate is not None
    assert candidate.user_id == ALICE
    assert candidate.message_id == 77

    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_ref="reply"),
        reply=_reply(), buyer_user_id=BUYER, roster=roster)
    assert reason == "" and target.user_id == ALICE


@pytest.mark.asyncio
async def test_display_name_without_reply_resolves():
    roster = await addr.build_roster(chat_id=CHAT, db=_db(), reply=None,
                              full_identity=True)
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_mention="Борис"),
        reply=None, buyer_user_id=BUYER, roster=roster)
    assert reason == "" and target.user_id == BOB


@pytest.mark.asyncio
async def test_chat_alias_resolves():
    roster = await addr.build_roster(
        chat_id=CHAT, db=_db(), reply=None,
        aliases={str(BOB): "Боря"}, full_identity=True)
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_mention="Боря"),
        reply=None, buyer_user_id=BUYER, roster=roster)
    assert reason == "" and target.user_id == BOB


@pytest.mark.asyncio
async def test_no_aliases_configured_does_not_block():
    roster = await addr.build_roster(
        chat_id=CHAT, db=_db(), reply=None, aliases={}, full_identity=True)
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_mention="Лёха"),
        reply=None, buyer_user_id=BUYER, roster=roster)
    assert reason == "" and target.user_id == ALICE


@pytest.mark.asyncio
async def test_explicit_username_is_not_guessed_from_a_bounded_roster():
    # MODERATION-MTPROTO-IDENTITY-01 §6: the roster is no longer searched for
    # *some* live member carrying the requested username.  Without a canonical
    # directory / contacts.resolveUsername source the explicit name stays
    # unresolved instead of depending on 24h/150 recent activity.
    roster = await addr.build_roster(chat_id=CHAT, db=_db(), reply=None,
                              full_identity=True)
    bot = FakeBot(members={BOB: _person(BOB, "Борис", "boris")})
    candidate, ambiguous = await addr.resolve_username(
        "boris", roster=roster,
        lookup_member=lambda uid: bot.get_chat_member(CHAT, uid))
    assert not ambiguous
    assert candidate is None


@pytest.mark.asyncio
async def test_ambiguous_name_asks_instead_of_picking():
    db = FakeDb(participants=[
        {"user_id": ALICE, "author_name": "Саша", "cnt": 5},
        {"user_id": BOB, "author_name": "Саша", "cnt": 4},
    ])
    roster = await addr.build_roster(chat_id=CHAT, db=db, reply=None)
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_mention="Саша"),
        reply=None, buyer_user_id=BUYER, roster=roster)
    assert target.user_id is None
    assert reason == "target_ambiguous"


@pytest.mark.asyncio
async def test_explicit_name_wins_over_reply():
    roster = await addr.build_roster(
        chat_id=CHAT, db=_db(), reply=_reply(user_id=ALICE, name="Лёха"))
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_ref="reply",
                        target_mention="Борис"),
        reply=_reply(user_id=ALICE, name="Лёха"), buyer_user_id=BUYER,
        roster=roster)
    # New canonical rule: a human reply and a different explicit name are
    # conflicting direct evidence -> ask instead of silently choosing one.
    assert reason == "target_ambiguous"
    assert target.user_id is None


@pytest.mark.asyncio
async def test_model_ref_is_not_identity_and_unmatched_mention_asks():
    # A model-chosen roster ref never selects a person; an unanchored name
    # that matches nobody in the roster is unresolved and never substituted
    # by the model ref or the reply author.
    roster = await addr.build_roster(
        chat_id=CHAT,
        db=FakeDb(participants=[{"user_id": BOB, "author_name": "Кэрол",
                                 "cnt": 2}]),
        reply=None, aliases={}, full_identity=True)
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_ref="p1",
                        target_mention="Алиса"),
        reply=None, buyer_user_id=BUYER, roster=roster)
    assert target.user_id is None
    assert reason == "target_unresolved_reply"

    reply_roster = await addr.build_roster(
        chat_id=CHAT, reply=_reply(user_id=BOB, username="bob", name="Боб"))
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_ref="reply",
                        target_mention="Алиса"),
        reply=_reply(user_id=BOB, username="bob", name="Боб"),
        buyer_user_id=BUYER, roster=reply_roster)
    assert target.user_id is None
    assert reason == "target_unresolved_reply"


@pytest.mark.asyncio
async def test_mention_without_model_ref_does_not_use_unselected_reply():
    roster = await addr.build_roster(
        chat_id=CHAT, reply=_reply(user_id=BOB, username="bob", name="Боб"))
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_mention="Алиса"),
        reply=_reply(user_id=BOB, username="bob", name="Боб"),
        buyer_user_id=BUYER, roster=roster)
    assert target.user_id is None
    assert reason == "target_unresolved_reply"


@pytest.mark.asyncio
async def test_matching_mention_accepts_ref_and_reply():
    roster = await addr.build_roster(
        chat_id=CHAT,
        db=FakeDb(participants=[{"user_id": BOB, "author_name": "Алиса",
                                 "cnt": 2}]),
        reply=None, aliases={}, full_identity=True)
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_ref="p1",
                        target_mention="Алиса"),
        reply=None, buyer_user_id=BUYER, roster=roster)
    assert reason == "" and target.user_id == BOB

    reply = _reply(user_id=BOB, username="alice", name="Алиса")
    reply_roster = await addr.build_roster(chat_id=CHAT, reply=reply)
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_ref="reply",
                        target_mention="Алиса"),
        reply=reply, buyer_user_id=BUYER, roster=reply_roster)
    assert reason == "" and target.user_id == BOB


@pytest.mark.asyncio
async def test_unresolved_explicit_mention_without_reply_asks_reply():
    roster = await addr.build_roster(chat_id=CHAT, reply=None, aliases={})
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_mention="Алиса"),
        reply=None, buyer_user_id=BUYER, roster=roster)
    assert target.user_id is None
    assert reason == "target_unresolved_reply"


@pytest.mark.asyncio
async def test_model_invented_ref_is_never_accepted():
    roster = await addr.build_roster(chat_id=CHAT, db=_db(), reply=None,
                              full_identity=True)
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_ref="p999"),
        reply=None, buyer_user_id=BUYER, roster=roster)
    assert target.user_id is None
    assert reason == "target_unresolved"


@pytest.mark.asyncio
@pytest.mark.parametrize("ref", ["p7", "p99", "zzz", "leha", "u5005"])
async def test_short_unknown_ref_never_falls_back_to_reply(ref):
    roster = await addr.build_roster(chat_id=CHAT, db=_db(), reply=_reply())
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_ref=ref),
        reply=_reply(), buyer_user_id=BUYER, roster=roster)
    assert target.user_id is None, (ref, target)
    assert reason == "target_unresolved", (ref, reason)


@pytest.mark.asyncio
@pytest.mark.parametrize("ref", ["p7", "p99", "zzz", "leha", "u5005"])
async def test_unknown_ref_never_uses_established_target(ref):
    roster = await addr.build_roster(chat_id=CHAT, db=_db(), reply=None,
                              full_identity=True)
    established = mi.ReplyTarget(user_id=BOB, name="Борис")
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_ref=ref),
        reply=None, buyer_user_id=BUYER, roster=roster,
        established=established)
    assert target.user_id is None, (ref, target)
    assert reason == "target_unresolved", (ref, reason)


@pytest.mark.asyncio
async def test_misplaced_display_name_in_username_stays_unresolved():
    roster = await addr.build_roster(chat_id=CHAT, db=_db(), reply=_reply())
    # A display name is not a Telegram username; the parser must preserve it
    # as an explicit (unresolved) signal, not drop it and use the reply author.
    parsed = mi.parse_llm_intent(json.dumps({
        "capability": "mute", "target_username": "Лёха",
        "needs_clarification": False}))
    assert parsed.target_username == "Лёха"
    target, reason = mi.resolve_target(
        parsed, reply=_reply(), buyer_user_id=BUYER, roster=roster)
    assert target.user_id is None
    assert reason == "target_unresolved_reply"


@pytest.mark.asyncio
async def test_unknown_explicit_name_never_falls_back_to_reply():
    roster = await addr.build_roster(chat_id=CHAT, db=_db(), reply=_reply())
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_mention="Никого"),
        reply=_reply(), buyer_user_id=BUYER, roster=roster)
    assert target.user_id is None
    assert reason == "target_unresolved_reply"


@pytest.mark.asyncio
async def test_message_link_resolves_only_inside_the_chat():
    db = FakeDb(messages={(CHAT, 321): {"user_id": BOB,
                                       "author_name": "Борис",
                                       "tg_message_id": 321}})
    roster = await addr.build_roster(
        chat_id=CHAT, db=db, reply=None,
        text="удали https://t.me/c/5778012842/321")
    assert roster.get("m321") is not None
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_DELETE_MESSAGE, target_ref="m321"),
        reply=None, buyer_user_id=BUYER, roster=roster)
    assert reason == "" and target.message_id == 321

    # A link for a different peer is ignored, so its message id cannot target
    # a message of this chat.
    foreign = await addr.build_roster(
        chat_id=CHAT, db=db, reply=None,
        text="удали https://t.me/c/9999999999/321")
    assert foreign.get("m321") is None

    # Forum links carry a topic id; the final number is the message id.
    topic = await addr.build_roster(
        chat_id=CHAT, db=db, reply=None,
        text="удали https://t.me/c/5778012842/55/321")
    assert topic.get("m321") is not None
    assert topic.get("m55") is None


@pytest.mark.asyncio
async def test_established_target_is_reused_without_reasking():
    roster = await addr.build_roster(chat_id=CHAT, db=_db(), reply=None,
                              full_identity=True)
    established = mi.ReplyTarget(user_id=BOB, name="Борис", ref="p2")
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE),
        reply=None, buyer_user_id=BUYER, roster=roster,
        established=established)
    assert reason == "" and target.user_id == BOB


@pytest.mark.asyncio
async def test_new_message_can_change_established_target():
    roster = await addr.build_roster(chat_id=CHAT, db=_db(), reply=None,
                              full_identity=True)
    established = mi.ReplyTarget(user_id=BOB, name="Борис", ref="p2")
    target, reason = mi.resolve_target(
        mi.ParsedIntent(capability=mi.CAP_MUTE, target_mention="Лёха"),
        reply=None, buyer_user_id=BUYER, roster=roster,
        established=established)
    assert reason == "" and target.user_id == ALICE
