"""Reusable Telegram/vote doubles for shop intake tests.

These helpers simulate only the external Telegram surface and the payment
queue; the product services under test stay real. They are kept separate from
the single-rule lifecycle tests so unrelated suites can share them without
importing an obsolete adaptive-vote test module.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from types import SimpleNamespace

from services.shop_context import (
    AccessSnapshot,
    SlotState,
    ViewerContext as CtxViewer,
)

NOW = datetime(2026, 12, 4, 12, 0, tzinfo=timezone.utc)
CLOCK = {"now": 1_800_000_000}
CHAT = -1005778012842
BOT_ID = 42
OWNER = 9001
BUYER = 7001
OTHER = 7002
TARGET = 5005


def _now() -> int:
    return CLOCK["now"]


class AdaptiveBot:
    id = BOT_ID

    def __init__(self, *, member_count=2, owner_id=OWNER, members=None,
                 chat_type="supergroup", can_restrict=True,
                 can_delete=True):
        self.member_count = member_count
        self.owner_id = owner_id
        self.chat_type = chat_type
        self.can_restrict = can_restrict
        self.can_delete = can_delete
        self.members = dict(members or {})
        self.polls = []
        self.messages = []
        self.deleted = []
        self.pinned = []
        self.stopped = []
        self.native_total = 0
        self.fail_stop = False
        self.restricted = []
        self.banned = []
        self.unbanned = []

    async def send_poll(self, **kwargs):
        poll_id = f"poll{len(self.polls) + 1}"
        self.polls.append({"poll_id": poll_id, **kwargs})
        return SimpleNamespace(
            message_id=100 + len(self.polls),
            poll=SimpleNamespace(id=poll_id))

    async def send_message(self, **kwargs):
        self.messages.append(kwargs)
        return SimpleNamespace(message_id=500 + len(self.messages))

    async def stop_poll(self, chat_id, message_id):
        if self.fail_stop:
            raise RuntimeError("message to stop_poll not found")
        self.stopped.append((chat_id, message_id))
        return SimpleNamespace(is_closed=True,
                               total_voter_count=self.native_total)

    async def delete_message(self, chat_id, message_id):
        self.deleted.append((chat_id, message_id))

    async def pin_chat_message(self, chat_id, message_id,
                               disable_notification=False):
        self.pinned.append((chat_id, message_id))

    async def get_chat(self, chat_id):
        return SimpleNamespace(id=chat_id, type=self.chat_type)

    async def get_chat_member_count(self, chat_id):
        return int(self.member_count)

    async def get_chat_administrators(self, chat_id, return_bots=False):
        if self.owner_id is None:
            return []
        return [SimpleNamespace(
            status="creator",
            user=SimpleNamespace(id=int(self.owner_id), username="owner",
                                 first_name="Own", last_name=""))]

    async def get_chat_member(self, chat_id, user_id):
        uid = int(user_id)
        if uid == BOT_ID:
            return SimpleNamespace(
                status="administrator",
                can_restrict_members=self.can_restrict,
                can_delete_messages=self.can_delete,
                can_pin_messages=True)
        if uid == OWNER and self.owner_id == OWNER:
            return SimpleNamespace(
                status="creator", is_member=True,
                user=SimpleNamespace(id=uid, username="owner",
                                     first_name="Own", last_name=""))
        status, is_bot = self.members.get(uid, ("member", False))
        return SimpleNamespace(
            status=status, is_member=status in ("member", "restricted",
                                                "creator"),
            user=SimpleNamespace(id=uid, username=f"u{uid}",
                                 first_name=f"У{uid}", last_name="",
                                 is_bot=is_bot))

    async def restrict_chat_member(self, **kwargs):
        self.restricted.append(kwargs)

    async def ban_chat_member(self, **kwargs):
        self.banned.append(kwargs)

    async def unban_chat_member(self, **kwargs):
        self.unbanned.append(kwargs)


class IntakeBot(AdaptiveBot):
    async def send_invoice(self, **kwargs):
        return SimpleNamespace(message_id=1)


class FakeAccess:
    async def snapshot(self, user_id, chat_id):
        return AccessSnapshot(True, CtxViewer(user_id=user_id))


class FakeSlot:
    async def slot_state(self, **_kwargs):
        return SlotState(True)


class FakeVote:
    async def available(self, chat_id):
        return True


class FakeQueue:
    async def enqueue(self, order, grant_id):
        return f"job:{order.order_id}"


class FakeLLM:
    def __init__(self, payload):
        self.payload = payload

    async def generate_background(self, messages, *, purpose, deadline,
                                  max_attempts):
        return self.payload


MUTE_5M = json.dumps({
    "capability": "mute", "duration_seconds": 300,
    "target_mention": "u5005", "needs_clarification": False})


__all__ = [
    "AdaptiveBot", "BUYER", "CHAT", "CLOCK", "FakeAccess", "FakeLLM",
    "FakeQueue", "FakeSlot", "FakeVote", "IntakeBot", "MUTE_5M", "NOW",
    "OTHER", "OWNER", "TARGET", "_now",
]
