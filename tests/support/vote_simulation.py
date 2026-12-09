"""Isolated simulation harness for the native voting acceptance lane.

The harness simulates *inputs and the outside world* only:

* Telegram transport is a real ``aiogram.Bot`` whose session is a local fake;
  the production handlers receive real ``Update``/``PollAnswer``/``Poll``
  objects through the real ``Dispatcher`` router;
* the shop checkout/payment, ``shop_order_execute`` worker, native vote
  lifecycle, ``action_grants``, ``ShopVoteStore`` and order/ledger stores are
  the real product code operating on a throwaway SQLite file;
* the LLM is not involved: frozen typed moderation intents and a proposal
  string are supplied by the scenario (the same shape the buyer UI freezes).

No production module is modified or monkeypatched by this harness except
per-scenario policy values, a durable persona store seam (the production
``BotPersonaPort`` would write the shared application DB) and a controllable
clock for ``services.action_grants``: every store/lifecycle/worker/grant in the
simulation reads the same simulated epoch, so wall-clock waits are never real.
"""
from __future__ import annotations

import random
import sqlite3
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Mapping, Sequence

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.types import (
    Chat,
    ChatMemberAdministrator,
    ChatMemberBanned,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberOwner,
    ChatMemberRestricted,
    Message,
    Poll,
    PollAnswer,
    PollOption,
    Update,
    User,
)

from handlers.shop_votes import setup_shop_votes, shop_votes_router
from services import action_grants
from services import shop_votes as votes
from services.database import DatabaseService
from services.shop_catalog import (
    MappingSettings,
    ProductKey,
    ShopCatalog,
)
from services.shop_context import (
    AccessSnapshot,
    ShopContextProvider,
    SlotState,
    ViewerContext,
)
from services.shop_execution import ShopEffectRegistry, ShopOrderExecuteWorker
from services.shop_grants import ActionGrantsPort
from services.shop_orders import OrderService
from services.shop_service import ShopPaymentService
from services.shop_store import SQLiteShopStore
from services.shop_vote_effects import (
    build_moderation_handler,
    build_personality_vote_handler,
)
from services.shop_vote_lifecycle import (
    ActionGrantsVotePort,
    PersonaConflict,
    ShopVoteLifecycle,
    ShopVoteLifecycleWorker,
)
from services.shop_votes import ShopVoteStore
from services.shop_runtime import TaskJobExecutionQueue
from tests.support.grant_clock import (
    install_grant_clock as _install_grant_clock,
    restore_grant_clock as _restore_grant_clock,
)

BOT_ID = 42
BOT_TOKEN = f"{BOT_ID}:VOTE-SIMULATION-TOKEN"
SECRET = b"vote-simulation-payload-secret-0123456789"

DEFAULT_CHAT = -1005778012842
DEFAULT_BUYER = 7001
DEFAULT_OWNER = 9001
DEFAULT_TARGET = 5005

#: Formal role vocabulary for configured virtual participants.  The values are
#: scenario roles; the mapping below turns them into Telegram member statuses.
PARTICIPANT_ROLES = ("owner", "administrator", "member", "bot", "restricted",
                     "banned", "left")
_ROLE_TO_STATUS = {
    "owner": "creator",
    "administrator": "administrator",
    "member": "member",
    "bot": "administrator",
    "restricted": "restricted",
    "banned": "kicked",
    "left": "left",
}
_MEMBER_STATUSES = ("member", "administrator", "creator", "restricted")
_RESTRICTED_SEND_FIELDS = (
    "can_send_messages", "can_send_audios", "can_send_documents",
    "can_send_photos", "can_send_videos", "can_send_video_notes",
    "can_send_voice_notes", "can_send_polls", "can_send_other_messages",
    "can_add_web_page_previews", "can_react_to_messages",
)


class UnsupportedTelegramMethod(RuntimeError):
    """Strict mode: the scenario reached Telegram work that is not modelled."""


@dataclass
class VirtualParticipant:
    """One configured synthetic chat participant.

    ``role`` is the scenario vocabulary; ``username=None`` means the account
    genuinely has no username (the scenario must not synthesise one).  Names
    may repeat: Telegram identities are user ids, not display names.
    ``nickname`` is an optional test-only display alias, never sent as a
    Telegram field.  No LLM session is created per participant.
    """

    user_id: int
    role: str = "member"
    first_name: str = ""
    last_name: str = ""
    username: str | None = None
    nickname: str = ""
    is_bot: bool = False
    until_date: int = 0
    permissions: dict[str, bool] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.user_id = int(self.user_id)
        if self.role not in PARTICIPANT_ROLES:
            raise ValueError(f"unknown participant role: {self.role!r}")
        if self.role == "bot":
            self.is_bot = True

    @property
    def status(self) -> str:
        return _ROLE_TO_STATUS[self.role]

    @property
    def display_name(self) -> str:
        return (self.nickname or self.first_name
                or f"U{self.user_id}")


@dataclass
class VirtualMemberState:
    """Mutable Telegram-side member state (independent of product state)."""

    user_id: int
    status: str = "left"
    is_member: bool = False
    until_date: int = 0
    permissions: dict[str, bool] = field(default_factory=dict)
    first_name: str = ""
    last_name: str = ""
    username: str | None = None
    is_bot: bool = False
    prior_status: str = "member"


def compose_participants(
    count: int, *, seed: int = 0, start_user_id: int = 20000,
    owner_id: int | None = DEFAULT_OWNER, bot_id: int | None = None,
    include_inactive: bool = False,
) -> list[VirtualParticipant]:
    """Deterministically compose ``count`` non-bot participants.

    Composition is seeded: repeated calls with the same ``seed`` and ``count``
    produce the same ids, roles, names and usernames.  Names may collide and
    some accounts have no username, so scenarios can exercise same-name and
    missing-username paths without hand-writing dozens of rows.
    """
    if count < 0:
        raise ValueError("participant count must be non-negative")
    rng = random.Random(int(seed))
    first_names = ("Алексей", "Мария", "Иван", "Ольга", "Пётр", "Анна",
                   "Сергей", "Дарья")
    participants: list[VirtualParticipant] = []
    for index in range(int(count)):
        user_id = int(start_user_id) + index
        if owner_id is not None and index == 0:
            role = "owner"
        elif index == 1:
            role = "administrator"
        elif include_inactive and index % 11 == 7:
            role = rng.choice(("restricted", "banned", "left"))
        else:
            role = "member"
        username: str | None
        if index % 5 == 4:
            username = None
        elif index % 9 == 8:
            username = "shared_name"
        else:
            username = f"user{user_id}"
        participants.append(VirtualParticipant(
            user_id=user_id,
            role=role,
            first_name=rng.choice(first_names),
            last_name=("Тестов" if index % 4 == 0 else ""),
            username=username,
            nickname=(f"nick{user_id}" if index % 13 == 12 else ""),
            is_bot=bool(bot_id is not None and user_id == int(bot_id)),
        ))
    return participants


_DISPATCHER: Dispatcher | None = None


def _dispatcher() -> Dispatcher:
    """One real dispatcher per test process.

    The production router object is a module singleton and aiogram forbids
    attaching the same Router to two dispatchers. Handler targets are rebound
    through ``setup_shop_votes`` for each simulated process.
    """
    global _DISPATCHER
    if _DISPATCHER is None:
        _DISPATCHER = Dispatcher()
        _DISPATCHER.include_router(shop_votes_router)
    return _DISPATCHER



class FakeTelegramSession(BaseSession):
    """Local Telegram replacement behind the real ``aiogram.Bot`` API.

    It models only Telegram's side: membership, poll server totals and the
    effect calls. It contains no application decisions.
    """

    def __init__(self, *, chat_id: int, owner_id: int | None,
                 member_count: int, members: Mapping[int, str] | None = None,
                 chat_type: str = "supergroup",
                 bot_can_restrict: bool = True,
                 bot_can_delete: bool = True,
                 participants: Sequence[VirtualParticipant] = (),
                 seed: int = 0,
                 clock: dict[str, int] | None = None,
                 strict: bool = False) -> None:
        super().__init__()
        self.chat_id = int(chat_id)
        self.owner_id = owner_id
        self.member_count = int(member_count)
        self.members = {int(k): str(v) for k, v in (members or {}).items()}
        self.chat_type = chat_type
        self.bot_can_restrict = bool(bot_can_restrict)
        self.bot_can_delete = bool(bot_can_delete)
        # One virtual clock shared by the session, the stack and the
        # scheduler-facing seams; ``advance_to`` processes due events.
        self.clock = (clock if clock is not None
                      else {"now": int(datetime.now(timezone.utc).timestamp())})
        self.random = random.Random(int(seed))
        self.people: dict[int, VirtualParticipant] = {}
        for participant in participants:
            self.people[int(participant.user_id)] = participant
        # Mutable Telegram-side overlay; it never rewrites the scenario's
        # static ``members`` mapping, so direct scenario edits keep working
        # until an actual Telegram effect overrides them.
        self.member_states: dict[int, VirtualMemberState] = {}
        self.polls: dict[str, dict[str, Any]] = {}
        self.poll_by_message: dict[int, str] = {}
        self.messages: list[dict[str, Any]] = []
        self.poll_requests: list[dict[str, Any]] = []
        self.pin_requests: list[dict[str, Any]] = []
        self.deleted: list[tuple[int, int]] = []
        self.pinned: list[tuple[int, int]] = []
        self.unpins: list[dict[str, Any]] = []
        self.rich_messages: list[dict[str, Any]] = []
        self.restricted: list[dict[str, Any]] = []
        self.banned: list[dict[str, Any]] = []
        self.unbanned: list[dict[str, Any]] = []
        self.callback_answers: list[dict[str, Any]] = []
        self.edited_markups: list[dict[str, Any]] = []
        self.invoices: list[dict[str, Any]] = []
        self.fail_membership_for: set[int] = set()
        self.restricted_nonmembers: set[int] = set()
        self.bot_admins: set[int] = {
            int(p.user_id) for p in participants if p.role == "bot"}
        self.stop_poll_raises = False
        self.strict = bool(strict)
        self.event_sink = None
        self.next_message_id = 1000
        self.next_poll = 0

    # -- external truth helpers (used by the scenario, not by product code) --
    def _emit(self, kind: str, **data: Any) -> None:
        sink = self.event_sink
        if sink is not None:
            sink(kind, {"at": int(self.clock["now"]), **data})

    def export_state(self) -> dict[str, Any]:
        """Final/current virtual Telegram state (never bot output)."""
        user_ids = set(self.people) | set(self.members) \
            | set(self.member_states)
        if self.owner_id is not None:
            user_ids.add(int(self.owner_id))
        users: list[dict[str, Any]] = []
        for user_id in sorted(user_ids):
            state = self._state_for(user_id)
            participant = self._person(user_id)
            users.append({
                "user_id": int(user_id),
                "role": participant.role,
                "first_name": state.first_name,
                "last_name": state.last_name,
                "username": state.username,
                "nickname": participant.nickname,
                "is_bot": bool(state.is_bot),
                "status": state.status,
                "is_member": bool(state.is_member),
                "until_date": int(state.until_date),
                "permissions": dict(state.permissions),
            })
        return {
            "chat_id": int(self.chat_id),
            "chat_type": self.chat_type,
            "owner_id": self.owner_id,
            "member_count": int(self.member_count),
            "virtual_time": int(self.clock["now"]),
            "users": users,
            "messages": [dict(item) for item in self.messages],
            "rich_messages": [dict(item) for item in self.rich_messages],
            "polls": [self.poll_snapshot(poll_id)
                      for poll_id in self.polls],
            "pinned": [[int(cid), int(mid)] for cid, mid in self.pinned],
            "logs": {
                "restricted": list(self.restricted),
                "banned": list(self.banned),
                "unbanned": list(self.unbanned),
                "deleted": [list(item) for item in self.deleted],
                "unpins": list(self.unpins),
            },
        }

    def apply_answer(self, poll_id: str, user_id: int,
                     option_ids: tuple[int, ...]) -> bool:
        poll = self.polls[poll_id]
        if poll.get("is_closed"):
            # Telegram does not accept ballots after the poll closes.
            return False
        if not option_ids:
            poll["ballots"].pop(int(user_id), None)
        else:
            poll["ballots"][int(user_id)] = tuple(int(o) for o in option_ids)
        self._emit("ballot", poll_id=poll_id, user_id=int(user_id),
                   options=[int(o) for o in option_ids],
                   retracted=not bool(option_ids))
        return True

    def poll_total(self, poll_id: str) -> int:
        return len(self.polls[poll_id]["ballots"])

    def poll_snapshot(self, poll_id: str) -> dict[str, Any]:
        """Read-only view of the virtual poll state (scenario ground truth)."""
        poll = self.polls[poll_id]
        return {
            "poll_id": poll_id,
            "chat_id": poll["chat_id"],
            "message_id": poll["message_id"],
            "question": poll["question"],
            "is_closed": bool(poll.get("is_closed")),
            "closes_at": int(poll.get("closes_at") or 0),
            "closed_at": int(poll.get("closed_at") or 0),
            "deleted": bool(poll.get("deleted")),
            "ballots": dict(poll["ballots"]),
            "total_voter_count": self.poll_total(poll_id),
        }

    def is_pinned(self, chat_id: int, message_id: int) -> bool:
        return (int(chat_id), int(message_id)) in self.pinned

    def pinned_in(self, chat_id: int) -> set[int]:
        return {mid for cid, mid in self.pinned if cid == int(chat_id)}

    def member_state(self, user_id: int) -> VirtualMemberState:
        """Current virtual Telegram member state (never product output)."""
        return replace(self._state_for(int(user_id)))

    def set_member_status(self, user_id: int, role_or_status: str,
                          *, until_date: int = 0) -> VirtualMemberState:
        """Scenario-side membership change (join/leave/return/manual state)."""
        status = _ROLE_TO_STATUS.get(str(role_or_status), str(role_or_status))
        if status not in ("member", "administrator", "creator", "restricted",
                          "kicked", "left"):
            raise ValueError(f"unknown member status: {role_or_status!r}")
        participant = self._person(int(user_id))
        state = VirtualMemberState(
            user_id=int(user_id), status=status,
            is_member=status in _MEMBER_STATUSES, until_date=int(until_date),
            first_name=participant.first_name or f"U{int(user_id)}",
            last_name=participant.last_name,
            username=participant.username,
            is_bot=participant.is_bot,
            prior_status=("member" if status in ("kicked", "left")
                          else status))
        self.member_states[int(user_id)] = state
        return replace(state)

    def set_username(self, user_id: int, username: str | None) -> None:
        """Change the account username; identity stays the user id."""
        participant = self._person(int(user_id))
        self.people[int(user_id)] = replace(participant, username=username)
        state = self.member_states.get(int(user_id))
        if state is not None:
            state.username = username

    def advance_to(self, epoch: int) -> None:
        """Move the virtual clock and process due Telegram-side events.

        Polls created with ``open_period`` close at their own deadline and
        finite restrictions expire at ``until_date``.  The host clock is not
        touched.
        """
        moment = int(epoch)
        if moment > int(self.clock["now"]):
            self.clock["now"] = moment
        for poll in self.polls.values():
            closes_at = int(poll.get("closes_at") or 0)
            if (closes_at > 0 and not poll.get("is_closed")
                    and moment >= closes_at):
                poll["is_closed"] = True
                poll["closed_at"] = closes_at
                self._emit("poll_closed_by_timer",
                           poll_id=poll.get("poll_id", ""),
                           message_id=poll.get("message_id"),
                           closed_at=closes_at,
                           total=len(poll.get("ballots") or {}))
        for state in self.member_states.values():
            if (state.status == "restricted" and state.until_date > 0
                    and moment >= state.until_date):
                expired_at = int(state.until_date)
                state.status = "member"
                state.is_member = True
                state.until_date = 0
                state.permissions = {}
                self._emit("restriction_expired", user_id=state.user_id,
                           status="member", until_date=expired_at)

    def make_poll(self, poll_id: str, *, closed: bool | None = None) -> Poll:
        poll = self.polls[poll_id]
        if closed is None:
            closed = bool(poll.get("is_closed"))
        counts = {0: 0, 1: 0}
        for option in poll["ballots"].values():
            if option and option[0] in counts:
                counts[option[0]] += 1
        return Poll(
            id=poll_id,
            question=poll["question"],
            options=[PollOption(text="За", voter_count=counts[0],
                                persistent_id="0"),
                     PollOption(text="Против", voter_count=counts[1],
                                persistent_id="1")],
            total_voter_count=self.poll_total(poll_id),
            is_closed=bool(closed),
            is_anonymous=False,
            type="regular",
            allows_multiple_answers=False,
            allows_revoting=True,
            members_only=False,
        )

    # -- BaseSession --------------------------------------------------------
    async def close(self) -> None:
        return None

    async def stream_content(self, *args, **kwargs):  # pragma: no cover
        if False:
            yield b""

    async def make_request(self, bot, method, timeout=None):
        name = type(method).__name__
        if name == "GetMe":
            return User(id=int(bot.id), is_bot=True, first_name="Adminbot",
                        username="adminbot")
        if name == "SendPoll":
            self.next_poll += 1
            poll_id = f"poll-{self.next_poll}"
            message_id = self._next_id()
            options = [getattr(o, "text", str(o)) for o in method.options]
            open_period = getattr(method, "open_period", None)
            closes_at = (int(self.clock["now"]) + int(open_period)
                         if open_period else 0)
            self.poll_requests.append({
                "chat_id": int(method.chat_id),
                "message_id": message_id,
                "question": str(method.question),
                "disable_notification": bool(getattr(
                    method, "disable_notification", False)),
                "open_period": open_period,
            })
            self.polls[poll_id] = {
                "poll_id": poll_id,
                "chat_id": int(method.chat_id),
                "message_id": message_id,
                "question": str(method.question),
                "options": options,
                "ballots": {},
                "open_period": int(open_period) if open_period else 0,
                "closes_at": closes_at,
                "is_closed": False,
                "closed_at": 0,
                "deleted": False,
            }
            self.poll_by_message[message_id] = poll_id
            poll = self.make_poll(poll_id, closed=False)
            self._emit("poll_created", poll_id=poll_id,
                       message_id=message_id, chat_id=int(method.chat_id),
                       question=str(method.question), options=options,
                       open_period=(int(open_period) if open_period else 0),
                       closes_at=closes_at)
            return Message(message_id=message_id, date=self._now_dt(),
                           chat=Chat(id=int(method.chat_id),
                                     type=self.chat_type),
                           poll=poll)
        if name == "StopPoll":
            if self.stop_poll_raises:
                raise RuntimeError("message to stop_poll not found")
            poll_id = self.poll_by_message.get(int(method.message_id))
            if poll_id is None or self.polls[poll_id].get("deleted"):
                raise RuntimeError("poll not found")
            self.polls[poll_id]["is_closed"] = True
            self.polls[poll_id]["closed_at"] = int(self.clock["now"])
            self._emit("poll_stopped", poll_id=poll_id,
                       message_id=int(method.message_id),
                       closed_at=int(self.clock["now"]),
                       total=self.poll_total(poll_id))
            return self.make_poll(poll_id, closed=True)
        if name == "SendMessage":
            message_id = self._next_id()
            text = str(getattr(method, "text", "") or "")
            reply_to = getattr(method, "reply_to_message_id", None)
            self.messages.append({"chat_id": int(method.chat_id),
                                  "message_id": message_id, "text": text,
                                  "reply_to_message_id": (
                                      int(reply_to) if reply_to else None),
                                  "reply_markup": getattr(
                                      method, "reply_markup", None)})
            self._emit("message_sent", chat_id=int(method.chat_id),
                       message_id=message_id, text=text,
                       reply_to_message_id=(int(reply_to) if reply_to else None))
            return Message(message_id=message_id, date=self._now_dt(),
                           chat=Chat(id=int(method.chat_id),
                                     type=self.chat_type), text=text)
        if name == "SendRichMessage":
            message_id = self._next_id()
            rich = getattr(method, "rich_message", None)
            html_text = str(getattr(rich, "html", "") or "")
            self.rich_messages.append({
                "chat_id": int(method.chat_id),
                "message_id": message_id,
                "html": html_text,
                "disable_notification": bool(getattr(
                    method, "disable_notification", False)),
                "reply_parameters": getattr(method, "reply_parameters", None),
                "message_thread_id": getattr(method, "message_thread_id", None),
            })
            return Message(message_id=message_id, date=self._now_dt(),
                           chat=Chat(id=int(method.chat_id),
                                     type=self.chat_type))
        if name == "DeleteMessage":
            chat_id = int(method.chat_id)
            message_id = int(method.message_id)
            self.deleted.append((chat_id, message_id))
            self._remove_message(chat_id, message_id)
            self._emit("message_deleted", chat_id=chat_id,
                       message_id=message_id)
            return True
        if name == "PinChatMessage":
            chat_id = int(method.chat_id)
            message_id = int(method.message_id)
            if (chat_id, message_id) not in self.pinned:
                self.pinned.append((chat_id, message_id))
            self.pin_requests.append({
                "chat_id": chat_id,
                "message_id": message_id,
                "disable_notification": bool(getattr(
                    method, "disable_notification", False)),
            })
            self._emit("message_pinned", chat_id=chat_id,
                       message_id=message_id)
            return True
        if name == "UnpinChatMessage":
            chat_id = int(method.chat_id)
            message_id = getattr(method, "message_id", None)
            self.unpins.append({
                "chat_id": chat_id,
                "message_id": message_id,
            })
            if message_id is None:
                self.pinned[:] = [(cid, mid) for cid, mid in self.pinned
                                  if cid != chat_id]
            else:
                self.pinned[:] = [
                    (cid, mid) for cid, mid in self.pinned
                    if not (cid == chat_id and mid == int(message_id))]
            self._emit("message_unpinned", chat_id=chat_id,
                       message_id=message_id)
            return True
        if name == "GetChat":
            return Chat(id=int(method.chat_id), type=self.chat_type,
                        title="Тестовая")
        if name == "GetChatMemberCount":
            return int(self.member_count)
        if name == "GetChatAdministrators":
            members = []
            seen: set[int] = set()
            if self.owner_id is not None:
                members.append(self._member(int(self.owner_id)))
                seen.add(int(self.owner_id))
            for participant in self.people.values():
                if participant.user_id in seen:
                    continue
                if participant.is_bot and not getattr(
                        method, "return_bots", False):
                    continue
                state = self._state_for(participant.user_id)
                if state.status in ("creator", "administrator"):
                    members.append(self._member(participant.user_id))
                    seen.add(participant.user_id)
            if getattr(method, "return_bots", False):
                for bot_id in sorted(self.bot_admins):
                    if bot_id not in seen:
                        members.append(self._member(bot_id, is_bot=True))
                        seen.add(bot_id)
            return members
        if name == "GetChatMember":
            user_id = int(method.user_id)
            if user_id in self.fail_membership_for:
                raise RuntimeError("telegram membership unavailable")
            if user_id == int(bot.id):
                # Real aiogram type: no invented can_send_polls field.
                return ChatMemberAdministrator(
                    user=User(id=user_id, is_bot=True,
                              first_name="Adminbot"),
                    can_be_edited=False,
                    is_anonymous=False,
                    can_manage_chat=True,
                    can_delete_messages=self.bot_can_delete,
                    can_manage_video_chats=True,
                    can_restrict_members=self.bot_can_restrict,
                    can_promote_members=False,
                    can_change_info=False,
                    can_invite_users=True,
                    can_post_stories=False,
                    can_edit_stories=False,
                    can_delete_stories=False,
                    can_send_welcome_messages=False,
                    can_pin_messages=True,
                )
            return self._member(user_id)
        if name == "RestrictChatMember":
            user_id = int(method.user_id)
            until_date = int(getattr(method, "until_date", 0) or 0)
            permissions = self._permission_map(getattr(
                method, "permissions", None))
            self.restricted.append({
                "chat_id": int(method.chat_id), "user_id": user_id,
                "until_date": until_date,
                "permissions": getattr(method, "permissions", None),
                "virtual_permissions": dict(permissions),
            })
            state = self._mutable_state(user_id)
            was_member = state.is_member or state.status in _MEMBER_STATUSES
            state.until_date = until_date
            state.permissions = permissions
            state.is_member = bool(was_member)
            muted = permissions.get("can_send_messages") is False
            state.status = "restricted" if (muted or until_date > 0) else "member"
            if user_id in self.restricted_nonmembers:
                state.is_member = False
            self._emit("restriction_applied", user_id=user_id,
                       status=state.status, until_date=until_date,
                       muted=bool(muted), permissions=dict(permissions),
                       is_member=bool(state.is_member))
            return True
        if name == "BanChatMember":
            user_id = int(method.user_id)
            until_date = int(getattr(method, "until_date", 0) or 0)
            self.banned.append({"chat_id": int(method.chat_id),
                                "user_id": user_id,
                                "until_date": until_date})
            state = self._mutable_state(user_id)
            if state.status in _MEMBER_STATUSES:
                state.prior_status = state.status
            state.status = "kicked"
            state.is_member = False
            state.until_date = until_date
            state.permissions = {}
            self._emit("ban_applied", user_id=user_id, status="kicked",
                       until_date=until_date)
            return True
        if name == "UnbanChatMember":
            user_id = int(method.user_id)
            self.unbanned.append({"chat_id": int(method.chat_id),
                                  "user_id": user_id})
            state = self._mutable_state(user_id)
            restore = (state.prior_status
                       if state.prior_status in _MEMBER_STATUSES else "member")
            state.status = restore
            state.is_member = True
            state.until_date = 0
            state.permissions = {}
            state.prior_status = "member"
            self._emit("unban_applied", user_id=user_id, status=restore,
                       until_date=0)
            return True
        if name == "AnswerCallbackQuery":
            self.callback_answers.append({"text": str(
                getattr(method, "text", "") or "")})
            return True
        if name == "EditMessageReplyMarkup":
            self.edited_markups.append(
                {"chat_id": getattr(method, "chat_id", None),
                 "message_id": getattr(method, "message_id", None)})
            return True
        if name == "SendInvoice":
            self.invoices.append({"chat_id": int(method.chat_id),
                                  "payload": str(method.payload),
                                  "amount": self._invoice_amount(method)})
            return Message(message_id=self._next_id(), date=self._now_dt(),
                           chat=Chat(id=int(method.chat_id),
                                     type=self.chat_type))
        if name == "CreateInvoiceLink":
            return "https://t.me/invoice/vote-sim"
        if name == "AnswerPreCheckoutQuery":
            return True
        if self.strict:
            raise UnsupportedTelegramMethod(
                f"FakeTelegramSession is strict and does not model {name}")
        # Outside strict mode an unknown best-effort call is acknowledged.
        return True

    def _invoice_amount(self, method) -> int:
        prices = getattr(method, "prices", None) or ()
        return int(sum(int(getattr(p, "amount", 0) or 0) for p in prices))

    # -- virtual member state ----------------------------------------------
    def _person(self, user_id: int) -> VirtualParticipant:
        participant = self.people.get(int(user_id))
        if participant is not None:
            return participant
        return VirtualParticipant(
            user_id=int(user_id), role="member",
            first_name=f"U{int(user_id)}", username=f"u{int(user_id)}")

    def _state_for(self, user_id: int) -> VirtualMemberState:
        user_id = int(user_id)
        override = self.member_states.get(user_id)
        if override is not None:
            return override
        participant = self._person(user_id)
        if self.owner_id is not None and user_id == int(self.owner_id):
            role_status = "creator"
            is_member = True
            prior = "creator"
        elif user_id in self.people:
            role_status = participant.status
            is_member = role_status in _MEMBER_STATUSES
            prior = "member"
        else:
            role_status = self.members.get(user_id, "left")
            is_member = role_status in _MEMBER_STATUSES
            prior = "member"
        if role_status == "restricted" and user_id in self.restricted_nonmembers:
            is_member = False
        permissions = dict(participant.permissions)
        return VirtualMemberState(
            user_id=user_id, status=role_status, is_member=is_member,
            until_date=int(participant.until_date or 0),
            permissions=permissions,
            first_name=participant.first_name or f"U{user_id}",
            last_name=participant.last_name, username=participant.username,
            is_bot=participant.is_bot, prior_status=prior)

    def _mutable_state(self, user_id: int) -> VirtualMemberState:
        user_id = int(user_id)
        state = self.member_states.get(user_id)
        if state is None:
            state = replace(self._state_for(user_id))
            self.member_states[user_id] = state
        return state

    @staticmethod
    def _permission_map(permissions: Any) -> dict[str, bool]:
        if permissions is None:
            return {}
        result: dict[str, bool] = {}
        for name in _RESTRICTED_SEND_FIELDS:
            value = getattr(permissions, name, None)
            if value is not None:
                result[name] = bool(value)
        return result

    def _member(self, user_id: int, *, is_bot: bool | None = None):
        state = self._state_for(int(user_id))
        is_bot = state.is_bot if is_bot is None else bool(is_bot)
        user = User(id=int(user_id), is_bot=bool(is_bot),
                    first_name=state.first_name or f"U{int(user_id)}",
                    username=state.username)
        status = state.status
        if status in ("creator", "owner"):
            return ChatMemberOwner(user=user, is_anonymous=False)
        if status == "administrator":
            return ChatMemberAdministrator(
                user=user,
                can_be_edited=False,
                is_anonymous=False,
                can_manage_chat=True,
                can_delete_messages=self.bot_can_delete,
                can_manage_video_chats=True,
                can_restrict_members=self.bot_can_restrict,
                can_promote_members=False,
                can_change_info=False,
                can_invite_users=True,
                can_post_stories=False,
                can_edit_stories=False,
                can_delete_stories=False,
                can_send_welcome_messages=False,
                can_pin_messages=True,
            )
        if status == "restricted":
            flags = {name: bool(state.permissions.get(name, True))
                     for name in _RESTRICTED_SEND_FIELDS}
            is_member = bool(state.is_member) and int(user_id) \
                not in self.restricted_nonmembers
            return ChatMemberRestricted(
                user=user,
                is_member=is_member,
                can_send_messages=flags["can_send_messages"],
                can_send_audios=flags["can_send_audios"],
                can_send_documents=flags["can_send_documents"],
                can_send_photos=flags["can_send_photos"],
                can_send_videos=flags["can_send_videos"],
                can_send_video_notes=flags["can_send_video_notes"],
                can_send_voice_notes=flags["can_send_voice_notes"],
                can_send_polls=flags["can_send_polls"],
                can_send_other_messages=flags["can_send_other_messages"],
                can_add_web_page_previews=flags["can_add_web_page_previews"],
                can_react_to_messages=flags["can_react_to_messages"],
                can_edit_tag=False,
                can_change_info=False,
                can_invite_users=False,
                can_pin_messages=False,
                can_manage_topics=False,
                until_date=int(state.until_date),
            )
        if status in ("kicked", "banned"):
            return ChatMemberBanned(user=user,
                                    until_date=int(state.until_date))
        if status == "left":
            return ChatMemberLeft(user=user)
        return ChatMemberMember(user=user)

    def _remove_message(self, chat_id: int, message_id: int) -> None:
        self.messages[:] = [
            m for m in self.messages
            if not (m.get("chat_id") == chat_id
                    and m.get("message_id") == message_id)]
        self.rich_messages[:] = [
            m for m in self.rich_messages
            if not (m.get("chat_id") == chat_id
                    and m.get("message_id") == message_id)]
        self.pinned[:] = [
            (cid, mid) for cid, mid in self.pinned
            if not (cid == chat_id and mid == message_id)]
        poll_id = self.poll_by_message.pop(message_id, None)
        if poll_id is not None:
            poll = self.polls.get(poll_id)
            if poll is not None:
                poll["deleted"] = True
                poll["is_closed"] = True
                poll["closed_at"] = int(self.clock["now"])

    def _next_id(self) -> int:
        self.next_message_id += 1
        return self.next_message_id

    def _now_dt(self) -> datetime:
        return datetime.fromtimestamp(int(self.clock["now"]),
                                      tz=timezone.utc)


class TestPersonaPort:
    """Durable-enough persona store seam (production uses bot_persona DB)."""

    def __init__(self, overrides: str = "исходная личность") -> None:
        self.overrides = overrides
        self.updated = "2026-12-04T00:00:00Z"
        self.fail_writes = False
        self.forced_conflict = False
        self.writes: list[tuple[int, str, str | None]] = []

    async def read(self, chat_id: int) -> tuple[str, str | None]:
        return self.overrides, self.updated

    async def write(self, chat_id: int, overrides: str,
                    expected_updated_at: str | None) -> str | None:
        if self.forced_conflict:
            raise PersonaConflict()
        if self.fail_writes:
            raise RuntimeError("persona write failed")
        if (expected_updated_at is not None
                and expected_updated_at != self.updated):
            raise PersonaConflict()
        self.writes.append((int(chat_id), overrides, expected_updated_at))
        self.overrides = overrides
        self.updated = f"2026-12-04T00:00:{len(self.writes):02d}Z"
        return self.updated


class _Access:
    def __init__(self, allowed: bool = True) -> None:
        self.allowed = allowed

    async def snapshot(self, user_id: int, chat_id: int | None):
        return AccessSnapshot(self.allowed, ViewerContext(user_id=user_id))


class _Slot:
    async def slot_state(self, **_kwargs):
        return SlotState(True)


class _VoteAvailability:
    async def available(self, chat_id: int | None) -> bool:
        return True


@dataclass
class VoteSimStack:
    path: str
    db: DatabaseService
    shop_store: SQLiteShopStore
    catalog: ShopCatalog
    orders: OrderService
    vote_store: ShopVoteStore
    session: FakeTelegramSession
    bot: Bot
    persona: TestPersonaPort
    effects: ShopEffectRegistry
    shop_grants: ActionGrantsPort
    lifecycle: ShopVoteLifecycle
    vote_worker: ShopVoteLifecycleWorker
    service: ShopPaymentService
    worker: ShopOrderExecuteWorker
    dispatcher: Dispatcher
    clock: dict[str, int]
    now: datetime
    update_id: int = 0
    purchases: list[Any] = field(default_factory=list)
    run_log: Any = None

    # -- scenario primitives ------------------------------------------------
    async def feed(self, **kwargs) -> None:
        self.update_id += 1
        await self.dispatcher.feed_update(
            self.bot, Update(update_id=self.update_id, **kwargs))

    async def cast(self, vote_id: str, user_id: int,
                   option: int | None, *, stale: bool = False) -> None:
        """Deliver a ballot. ``stale`` injects a post-close transport artifact.

        A stale update is deliberately delivered even though the virtual poll
        is already closed; the virtual Telegram total is not changed, so the
        lifecycle must reject it on its own merits.
        """
        vote = self.vote_store.get(vote_id)
        assert vote is not None and vote.poll_id, "vote has no poll"
        options = () if option is None else (int(option),)
        if not stale:
            self.session.apply_answer(vote.poll_id, user_id, options)
        await self.feed(poll_answer=PollAnswer(
            poll_id=vote.poll_id,
            option_ids=list(options),
            option_persistent_ids=[str(o) for o in options],
            user=User(id=int(user_id), is_bot=False,
                      first_name=f"U{int(user_id)}")))

    async def feed_closed_poll(self, vote_id: str) -> None:
        vote = self.vote_store.get(vote_id)
        assert vote is not None and vote.poll_id
        await self.feed(poll=self.session.make_poll(vote.poll_id, closed=True))

    async def click(self, data: str, user_id: int) -> None:
        message = Message(
            message_id=999001, date=self._now_dt(),
            chat=Chat(id=int(self.session.chat_id), type="supergroup"),
            text="vote control")
        from aiogram.types import CallbackQuery
        await self.feed(callback_query=CallbackQuery(
            id=f"cb-{self.update_id + 1}", from_user=User(
                id=int(user_id), is_bot=False, first_name="U"),
            chat_instance="sim", data=str(data), message=message))

    def advance(self, seconds: int) -> None:
        """Advance the single virtual clock and process due Telegram events."""
        self.session.advance_to(int(self.clock["now"]) + int(seconds))
        self.now = datetime.fromtimestamp(int(self.clock["now"]),
                                          tz=timezone.utc)

    async def run_shop_worker(self):
        return await self.worker.tick()

    async def run_vote_worker(self):
        return await self.vote_worker.tick()

    async def finalize(self, vote_id: str) -> bool:
        return await self.lifecycle.finalize_vote(vote_id)

    async def close(self) -> None:
        setup_shop_votes(intake=None, lifecycle=None)
        _restore_grant_clock()
        try:
            self.vote_store.close()
        except Exception:
            pass
        try:
            self.shop_store.close()
        except Exception:
            pass
        await self.db.close()
        await self.bot.session.close()

    def _now_dt(self) -> datetime:
        return self.now


async def _create_grants_schema(path: str) -> None:
    conn = sqlite3.connect(path)
    try:
        for ddl in action_grants.ACTION_GRANTS_DDL_SQLITE:
            conn.execute(ddl)
        for ddl in action_grants.ACTION_GRANTS_INDEX_DDL:
            conn.execute(ddl)
        conn.commit()
    finally:
        conn.close()


async def build_stack(tmp_path, *, price: int = 0, member_count: int = 6,
                      members: Mapping[int, str] | None = None,
                      owner_id: int | None = DEFAULT_OWNER,
                      chat_type: str = "supergroup",
                      bot_can_restrict: bool = True,
                      bot_can_delete: bool = True,
                      persona: TestPersonaPort | None = None,
                      policy_resolver=None,
                      now: datetime | None = None,
                      participants: Sequence[VirtualParticipant] = (),
                      seed: int = 0,
                      strict: bool = False,
                      existing: VoteSimStack | None = None) -> VoteSimStack:
    """Build the real service graph on a throwaway SQLite database."""
    if existing is not None:
        # Process restart: the SQLite file, the virtual Telegram environment
        # (including its clock) and the durable persona seam survive; all
        # in-memory services are new.
        path = existing.path
        session = existing.session
        persona = existing.persona
        clock = existing.clock
        now = existing.now
    else:
        path = str(tmp_path / "vote-simulation.db")
        await _create_grants_schema(path)
        now = now or datetime.now(timezone.utc).replace(microsecond=0)
        clock = {"now": int(now.timestamp())}
        session = FakeTelegramSession(
            chat_id=DEFAULT_CHAT, owner_id=owner_id,
            member_count=member_count, members=members,
            chat_type=chat_type, bot_can_restrict=bot_can_restrict,
            bot_can_delete=bot_can_delete, participants=participants,
            seed=seed, clock=clock, strict=strict)
        persona = persona or TestPersonaPort()

    def _virtual_now() -> datetime:
        return datetime.fromtimestamp(int(clock["now"]), tz=timezone.utc)

    db = DatabaseService(path)
    await db.initialize()
    await action_grants.init_schema(db)
    _install_grant_clock(clock)
    shop_store = SQLiteShopStore(path)
    catalog = ShopCatalog(settings=MappingSettings({
        "shop.products.moderation.price_xtr": int(price),
        "shop.products.personality_vote.price_xtr": int(price),
    }))
    orders = OrderService(shop_store, catalog,
                          reservation_ttl=timedelta(minutes=15))
    vote_store = ShopVoteStore(path, now_fn=lambda: clock["now"])
    bot = Bot(BOT_TOKEN, session=session)
    lifecycle = ShopVoteLifecycle(
        store=vote_store, orders=orders, bot=bot,
        grants=ActionGrantsVotePort(db), db=db, persona=persona,
        policy_resolver=policy_resolver,
        now_fn=lambda: clock["now"])
    effects = ShopEffectRegistry()
    effects.register(ProductKey.MODERATION, build_moderation_handler(
        bot=bot, store=vote_store, lifecycle=lifecycle, llm=None))
    effects.register(ProductKey.PERSONALITY_VOTE,
                     build_personality_vote_handler(
                         bot=bot, store=vote_store, lifecycle=lifecycle))
    shop_grants = ActionGrantsPort(db)
    provider = ShopContextProvider(
        catalog=catalog, access_port=_Access(), slot_port=_Slot(),
        vote_port=_VoteAvailability(), effects=effects,
        now_fn=_virtual_now)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=shop_store, bot=bot,
        execution_queue=TaskJobExecutionQueue(db, shop_grants),
        grant_port=shop_grants, secret=SECRET, now_fn=_virtual_now,
        context_provider=provider, resolver=policy_resolver)
    worker = ShopOrderExecuteWorker(
        store=shop_store, orders=orders, grants=shop_grants,
        effects=effects, db=db, pending_guard=lifecycle.has_pending_vote,
        poll_seconds=0.05, batch=5, timeout_seconds=5, stale_seconds=1,
        recovery_interval_seconds=3600, executing_sweep_seconds=3600,
        now_fn=_virtual_now)
    vote_worker = ShopVoteLifecycleWorker(lifecycle, interval_seconds=0.2,
                                          batch=10,
                                          now_fn=lambda: clock["now"])
    dispatcher = _dispatcher()
    setup_shop_votes(intake=None, lifecycle=lifecycle)
    stack = VoteSimStack(
        path=path, db=db, shop_store=shop_store, catalog=catalog,
        orders=orders, vote_store=vote_store, session=session, bot=bot,
        persona=persona, effects=effects, shop_grants=shop_grants,
        lifecycle=lifecycle, vote_worker=vote_worker, service=service,
        worker=worker, dispatcher=dispatcher, clock=clock,
        now=_virtual_now())
    return stack


def moderation_target(*, target_user_id: int = DEFAULT_TARGET,
                      duration_seconds: int = 600,
                      chat_id: int = DEFAULT_CHAT,
                      capability: str = "mute") -> dict[str, Any]:
    return {
        "capability": capability,
        "target_user_id": int(target_user_id),
        "target_username": f"u{int(target_user_id)}",
        "target_label": f"У{int(target_user_id)}",
        "duration_seconds": int(duration_seconds),
        "chat_id": int(chat_id),
        "proposal": f"{capability} {target_user_id}",
    }


def personality_target(*, text: str, chat_id: int = DEFAULT_CHAT
                       ) -> dict[str, Any]:
    return {"proposal": text, "chat_id": int(chat_id)}


async def purchase(stack: VoteSimStack, product: ProductKey, *,
                   buyer: int = DEFAULT_BUYER,
                   price: int,
                   duration_seconds: int | None = None,
                   target: Mapping[str, Any] | None = None,
                   vote_policy: Mapping[str, Any] | None = None):
    """Real checkout: invoice for paid, direct authorization for free."""
    result = await stack.service.start_purchase(
        product, user_id=int(buyer), chat_id=DEFAULT_CHAT,
        duration_seconds=duration_seconds, target=target,
        vote_policy=vote_policy, now=stack.now)
    if price > 0:
        invoice = result.invoice
        assert invoice is not None and invoice.payload
        paid = await stack.service.handle_successful_payment(
            payer_user_id=int(buyer), chat_id=DEFAULT_CHAT, currency="XTR",
            total_amount=int(invoice.amount_xtr),
            invoice_payload=invoice.payload,
            charge_id=f"charge:{result.order.order_id}",
            paid_at=stack.now, now=stack.now)
        assert paid.enqueued is True, paid.reason
    stack.purchases.append(result.order)
    if stack.run_log is not None:
        stack.run_log.event(
            "shop_order_created", source="product_db",
            order_id=str(result.order.order_id),
            product=getattr(product, "value", str(product)),
            buyer=int(buyer), price=int(price),
            duration_seconds=duration_seconds,
            status=str(getattr(result.order.status, "value",
                               result.order.status)))
    return result.order


async def publish_via_worker(stack: VoteSimStack):
    """Run the real shop executor and return the freshly published vote."""
    results = await stack.run_shop_worker()
    assert results, "shop executor produced no result"
    assert all(r.status == "completed" for r in results), results
    if stack.run_log is not None:
        for result in results:
            stack.run_log.event(
                "shop_execution", source="product_db",
                order_id=str(getattr(result, "order_id", "")),
                status=str(getattr(result, "status", "")),
                ref=str(getattr(result, "ref", "")))
    return results


def latest_vote(stack: VoteSimStack, order_id: str):
    votes_for_order = stack.vote_store.list_for_order(order_id)
    assert votes_for_order, "no vote row for order"
    return votes_for_order[-1]


def outbox_refunds(stack: VoteSimStack):
    return [entry for entry in stack.shop_store.outbox_entries()
            if getattr(entry, "requires_refund", False)]


async def grant_id_for_order(stack: VoteSimStack, order_id: str) -> str:
    conn = getattr(stack.db, "db", stack.db)
    cursor = await conn.execute(
        "SELECT grant_id FROM action_grants WHERE order_id=? "
        "ORDER BY issued_at DESC, revision DESC LIMIT 1", (str(order_id),))
    row = await cursor.fetchone()
    assert row is not None, "no durable grant for order"
    return str(row["grant_id"] if hasattr(row, "keys") else row[0])


async def restart(stack: VoteSimStack) -> VoteSimStack:
    """Simulate a process restart: close in-memory services, keep durable data.

    Telegram's external poll/membership state and the durable persona seam are
    preserved; the SQLite file is reopened by new store/lifecycle objects.
    """
    try:
        stack.vote_store.close()
    except Exception:
        pass
    try:
        stack.shop_store.close()
    except Exception:
        pass
    await stack.db.close()
    restarted = await build_stack(None, existing=stack)
    restarted.run_log = stack.run_log
    if restarted.run_log is not None:
        restarted.run_log.event(
            "process_restart", source="scenario",
            at=int(restarted.clock["now"]),
            virtual_time=int(restarted.clock["now"]))
    return restarted
