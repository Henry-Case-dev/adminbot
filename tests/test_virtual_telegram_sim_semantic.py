"""Semantic-mode wiring and virtual-Telegram truth for the built-in simulator.

These are local contract tests.  They prove that a natural participant message
enters the *real* Dispatcher/handler/DirectChatService/L1/Writer path and that
the virtual Telegram environment has real mutable state.  They deliberately use
a scripted model double, so they are NOT semantic-model acceptance; the control
acceptance (`tools/virtual_sim_semantic_acceptance.py`) runs the configured
real LLM(s) and is the evidence for natural-language understanding.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from aiogram.types import ChatPermissions

from tests.support.vote_simulation import (
    DEFAULT_CHAT,
    DEFAULT_OWNER,
    UnsupportedTelegramMethod,
    VirtualParticipant,
    VirtualMembershipAccess,
    build_semantic_stack,
    build_stack,
)
from tests.support.virtual_telegram_log import start_run

L1_JSON = json.dumps({
    "action": "reply", "reaction": None,
    "response_act": "answer", "extent": "auto", "tone": "inherit",
    "emotional_mirroring": "none", "structure": "chat",
    "delivery_hint": "plain", "tool_policy": "none",
    "capabilities_needed": [], "needs_clarification": False,
    "clarification_target": None, "confidence": 0.9,
    "request_kind": "ordinary",
}, ensure_ascii=False)


class ScriptedChatLLM:
    """Test double for the transport only; it answers a scripted L1/Writer."""

    def __init__(self) -> None:
        self.l1_calls = 0
        self.writer_calls = 0
        self.other_calls = 0

    async def _post(self, *args, **kwargs):      # never used by this double
        raise AssertionError("_post is not expected with the scripted double")

    async def generate_with_metadata(self, messages, temperature=None,
                                     chat_id=None, **kwargs):
        step = str(kwargs.get("step") or "")
        if step == "l1_planner":
            self.l1_calls += 1
            text = L1_JSON
        else:
            self.writer_calls += 1
            text = "Всё нормально, работаю."
        return SimpleNamespace(text=text, usage={}, response_kind="text",
                               finish_reason="stop", reasoning_chars=0)

    async def generate(self, messages, temperature=None, chat_id=None,
                       **kwargs):
        self.other_calls += 1
        return "Всё нормально, работаю."

    async def embed(self, texts):
        return [[0.0] * 8 for _ in texts]

    async def close(self) -> None:
        return None


def _people():
    return [
        VirtualParticipant(DEFAULT_OWNER, "owner", first_name="Владелец",
                           username="owner"),
        VirtualParticipant(7001, "member", first_name="Покупатель",
                           username="buyer"),
        VirtualParticipant(5005, "member", first_name="Лёха",
                           username="leha"),
        VirtualParticipant(20001, "member", first_name="Мария",
                           username="maria"),
        VirtualParticipant(20002, "member", first_name="Иван",
                           username="ivan"),
        VirtualParticipant(20003, "member", first_name="Ольга",
                           username="olga"),
        VirtualParticipant(20004, "member", first_name="Пётр",
                           username="petr"),
    ]


@pytest.mark.asyncio
async def test_semantic_natural_message_reaches_real_handler_and_l1(tmp_path):
    llm = ScriptedChatLLM()
    stack = await build_semantic_stack(
        tmp_path, participants=_people(), buyer=7001, owner_id=DEFAULT_OWNER,
        member_count=len(_people()) + 1, price=0, seed=7, llm=llm,
        strict=True)
    try:
        await stack.feed_user(7001, "Бот, как у тебя дела?",
                              first_name="Покупатель", username="buyer")
        assert llm.l1_calls >= 1, "the real L1 planner path was not reached"
        assert llm.writer_calls >= 1, "the real Writer path was not reached"
        texts = [str(item.get("text") or "")
                 for item in stack.session.messages]
        assert any("Всё нормально" in text for text in texts), texts
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_strict_virtual_telegram_refuses_unmodelled_method(tmp_path):
    stack = await build_stack(tmp_path, price=0, strict=True)
    try:
        with pytest.raises(UnsupportedTelegramMethod):
            await stack.bot.send_dice(chat_id=DEFAULT_CHAT, emoji="🎲")
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_restrict_ban_unban_change_virtual_member_state(tmp_path):
    target = 5005
    people = [VirtualParticipant(target, "member", first_name="Лёха",
                                 username="leha")]
    stack = await build_stack(tmp_path, price=0, participants=people)
    try:
        now = int(stack.clock["now"])
        await stack.bot.restrict_chat_member(
            chat_id=DEFAULT_CHAT, user_id=target,
            permissions=ChatPermissions(can_send_messages=False),
            until_date=now + 600)
        member = await stack.bot.get_chat_member(
            chat_id=DEFAULT_CHAT, user_id=target)
        assert str(getattr(member.status, "value", member.status)) \
            == "restricted"
        raw_until = getattr(member, "until_date", 0)
        until = (int(raw_until.timestamp())
                 if hasattr(raw_until, "timestamp") else int(raw_until or 0))
        assert until == now + 600

        await stack.bot.ban_chat_member(
            chat_id=DEFAULT_CHAT, user_id=target)
        member = await stack.bot.get_chat_member(
            chat_id=DEFAULT_CHAT, user_id=target)
        assert str(getattr(member.status, "value", member.status)) == "kicked"

        await stack.bot.unban_chat_member(
            chat_id=DEFAULT_CHAT, user_id=target)
        member = await stack.bot.get_chat_member(
            chat_id=DEFAULT_CHAT, user_id=target)
        # Unban lifts the ban, not the separate mute that was still active.
        assert str(getattr(member.status, "value", member.status)) \
            == "restricted"

        # A plain member banned and unbanned returns to member.
        plain = 5006
        await stack.bot.ban_chat_member(
            chat_id=DEFAULT_CHAT, user_id=plain)
        member = await stack.bot.get_chat_member(
            chat_id=DEFAULT_CHAT, user_id=plain)
        assert str(getattr(member.status, "value", member.status)) == "kicked"
        await stack.bot.unban_chat_member(
            chat_id=DEFAULT_CHAT, user_id=plain)
        member = await stack.bot.get_chat_member(
            chat_id=DEFAULT_CHAT, user_id=plain)
        assert str(getattr(member.status, "value", member.status)) \
            == "member"
    finally:
        await stack.close()


@pytest.mark.asyncio
async def test_virtual_membership_access_is_not_universal_true(tmp_path):
    people = _people() + [
        VirtualParticipant(6006, "left", first_name="Бывший",
                           username="former"),
    ]
    stack = await build_stack(tmp_path, price=0, participants=people,
                              owner_id=DEFAULT_OWNER)
    try:
        access = VirtualMembershipAccess(stack.bot, owner_id=DEFAULT_OWNER)
        assert (await access.snapshot(7001, DEFAULT_CHAT)).allowed is True
        assert (await access.snapshot(DEFAULT_OWNER, DEFAULT_CHAT)).allowed \
            is True
        denied = await access.snapshot(6006, DEFAULT_CHAT)
        assert denied.allowed is False
        assert denied.reason == "membership_not_member"
    finally:
        await stack.close()


def test_run_mode_is_explicit_and_validated(tmp_path):
    run = start_run(scenario="mode", seed=1, mode="semantic", root=tmp_path)
    try:
        stored = json.loads((run.directory / "run.json").read_text("utf-8"))
        assert stored["mode"] == "semantic"
    finally:
        run.finish("PASS")
    with pytest.raises(ValueError):
        start_run(scenario="mode", mode="bogus", root=tmp_path)
