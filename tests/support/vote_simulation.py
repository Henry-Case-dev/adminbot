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

import logging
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
    LabeledPrice,
    Message,
    Poll,
    PollAnswer,
    PollOption,
    PreCheckoutQuery,
    StarAmount,
    StarTransaction,
    StarTransactions,
    SuccessfulPayment,
    TransactionPartnerUser,
    Update,
    User,
)
from aiogram.enums import TransactionPartnerType

from config.settings import settings
from handlers.shop_votes import setup_shop_votes, shop_votes_router
from handlers.shop import setup_shop, shop_router
from services import action_grants
from services import shop_votes as votes
from services import managed_directives
from services.database import DatabaseService
from services.shop_catalog import (
    MappingSettings,
    ProductKey,
    ShopCatalog,
)
from services.shop_context import (
    AccessSnapshot,
    ClaimContextPort,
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
from services.shop_personality_effect import PersonalityEffect
from services.shop_task_effect import TASK_EFFECT_TIMEOUT_SECONDS, TaskEffect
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

#: Independent external Stars wallet seeded for the default buyer unless a
#: scenario supplies explicit balances.  Enough for the deterministic suite's
#: paid purchases; a scenario that needs more (or an empty wallet) passes
#: ``star_balances`` explicitly.
DEFAULT_STAR_BALANCE = 1000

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


class VirtualStarsError(RuntimeError):
    """The virtual Stars economy refused an operation (typed, not auto-True)."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = str(reason)


@dataclass
class VirtualInvoice:
    """One invoice created by the virtual Telegram invoice API."""

    invoice_id: str
    chat_id: int
    message_id: int
    title: str
    description: str
    payload: str
    currency: str
    total_amount: int
    prices: list[dict[str, Any]]
    created_at: int
    provider_token: str = ""
    start_parameter: str = ""
    is_link: bool = False
    paid: bool = False
    charge_id: str | None = None
    refunded: bool = False


@dataclass
class VirtualStarTransaction:
    """One external Stars operation (simulator truth, not the Adminbot journal)."""

    id: str
    amount: int
    date: int
    source_user_id: int | None = None
    receiver_user_id: int | None = None
    invoice_payload: str | None = None
    transaction_type: str = "invoice_payment"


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
        _DISPATCHER.include_router(shop_router)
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
                 star_balances: Mapping[int, int] | None = None,
                 bot_star_balance: int = 0,
                 bot_id: int = BOT_ID,
                 refund_mode: str = "ok",
                 strict: bool = False) -> None:
        super().__init__()
        self.chat_id = int(chat_id)
        self.owner_id = owner_id
        self.member_count = int(member_count)
        self.members = {int(k): str(v) for k, v in (members or {}).items()}
        self.chat_type = chat_type
        self.bot_can_restrict = bool(bot_can_restrict)
        self.bot_can_delete = bool(bot_can_delete)
        self.bot_id = int(bot_id)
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
        self.edited_texts: list[dict[str, Any]] = []
        self.typing: list[dict[str, Any]] = []
        self.reactions: list[dict[str, Any]] = []
        self.invoices: list[dict[str, Any]] = []
        self.star_balances: dict[int, int] = {
            int(k): int(v) for k, v in (star_balances or {}).items()}
        self.star_balances.setdefault(self.bot_id, int(bot_star_balance))
        self.virtual_invoices: dict[str, VirtualInvoice] = {}
        self.star_history: list[VirtualStarTransaction] = []
        self.charge_seq = 0
        self.precheckout_queries: dict[str, dict[str, Any]] = {}
        self.precheckout_answers: dict[str, dict[str, Any]] = {}
        self.refunded_charges: set[str] = set()
        self.refund_mode = str(refund_mode or "ok")
        self.star_events: list[dict[str, Any]] = []
        self.fail_membership_for: set[int] = set()
        self.restricted_nonmembers: set[int] = set()
        self.bot_admins: set[int] = {
            int(p.user_id) for p in participants if p.role == "bot"}
        self.stop_poll_raises = False
        self.send_poll_raises = False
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
            "edited_texts": [dict(item) for item in self.edited_texts],
            "typing": [dict(item) for item in self.typing],
            "reactions": [dict(item) for item in self.reactions],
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
            "stars": {
                "balances": {str(k): int(v)
                             for k, v in sorted(self.star_balances.items())},
                "bot_balance": int(self.star_balances.get(self.bot_id, 0)),
                "invoices": [self.invoice_snapshot(item)
                             for item in self.virtual_invoices.values()],
                "history": [self.star_transaction_snapshot(item)
                            for item in self.star_history],
                "precheckout_queries": [
                    {"query_id": k, **{kk: vv for kk, vv in v.items()
                                       if kk != "query"}}
                    for k, v in self.precheckout_queries.items()],
                "precheckout_answers": dict(self.precheckout_answers),
                "refunded_charges": sorted(self.refunded_charges),
                "events": list(self.star_events),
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
            if self.send_poll_raises:
                raise RuntimeError("simulated send_poll failure")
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
        if name == "SendChatAction":
            # Real transport signal (typing/upload).  No chat state changes.
            self.typing.append({
                "chat_id": int(getattr(method, "chat_id", 0) or 0),
                "action": str(getattr(method, "action", "") or ""),
                "message_thread_id": getattr(
                    method, "message_thread_id", None),
            })
            self._emit("chat_action",
                       chat_id=int(getattr(method, "chat_id", 0) or 0),
                       action=str(getattr(method, "action", "") or ""))
            return True
        if name == "SetMessageReaction":
            chat_id = int(getattr(method, "chat_id", 0) or 0)
            message_id = int(getattr(method, "message_id", 0) or 0)
            reaction = getattr(method, "reaction", None) or ()
            emojis = []
            for item in reaction:
                value = getattr(item, "emoji", None) or getattr(
                    item, "custom_emoji_id", None)
                if value:
                    emojis.append(str(value))
            self.reactions.append({
                "chat_id": chat_id, "message_id": message_id,
                "emojis": emojis,
            })
            for item in self.messages:
                if (item.get("chat_id") == chat_id
                        and item.get("message_id") == message_id):
                    item["reactions"] = list(emojis)
                    break
            self._emit("message_reaction", chat_id=chat_id,
                       message_id=message_id, emojis=emojis)
            return True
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
        if name == "EditMessageText":
            chat_id = int(getattr(method, "chat_id", 0) or 0)
            message_id = int(getattr(method, "message_id", 0) or 0)
            text = str(getattr(method, "text", "") or "")
            reply_markup = getattr(method, "reply_markup", None)
            self.edited_texts.append({
                "chat_id": chat_id, "message_id": message_id, "text": text,
                "reply_markup": reply_markup,
            })
            for item in self.messages:
                if (item.get("chat_id") == chat_id
                        and item.get("message_id") == message_id):
                    item["text"] = text
                    if reply_markup is not None:
                        item["reply_markup"] = reply_markup
                    break
            self._emit("message_edited", chat_id=chat_id,
                       message_id=message_id, text=text)
            return Message(message_id=message_id, date=self._now_dt(),
                           chat=Chat(id=chat_id, type=self.chat_type),
                           text=text)
        if name == "SendInvoice":
            prices = list(getattr(method, "prices", None) or ())
            total = self._invoice_amount(method)
            message_id = self._next_id()
            self.create_virtual_invoice(
                chat_id=int(method.chat_id), message_id=message_id,
                title=str(getattr(method, "title", "") or ""),
                description=str(getattr(method, "description", "") or ""),
                payload=str(getattr(method, "payload", "") or ""),
                currency=str(getattr(method, "currency", "") or ""),
                total_amount=total, prices=prices,
                provider_token=str(getattr(method, "provider_token", "") or ""),
                start_parameter=str(getattr(method, "start_parameter", "") or ""))
            return Message(message_id=message_id, date=self._now_dt(),
                           chat=Chat(id=int(method.chat_id),
                                     type=self.chat_type),
                           invoice=None)
        if name == "CreateInvoiceLink":
            prices = list(getattr(method, "prices", None) or ())
            total = self._invoice_amount(method)
            start = str(getattr(method, "start_parameter", "") or "")
            invoice = self.create_virtual_invoice(
                chat_id=int(self.chat_id), message_id=0,
                title=str(getattr(method, "title", "") or ""),
                description=str(getattr(method, "description", "") or ""),
                payload=str(getattr(method, "payload", "") or ""),
                currency=str(getattr(method, "currency", "") or ""),
                total_amount=total, prices=prices,
                provider_token=str(getattr(method, "provider_token", "") or ""),
                start_parameter=start, is_link=True)
            return f"https://t.me/sim_bot?start={start or invoice.invoice_id}"
        if name == "AnswerPreCheckoutQuery":
            query_id = str(getattr(method, "pre_checkout_query_id", "") or "")
            self.precheckout_answers[query_id] = {
                "at": int(self.clock["now"]),
                "ok": bool(getattr(method, "ok", False)),
                "error_message": str(getattr(method, "error_message", "")
                                     or "")[:200],
            }
            self._record_star_event(
                "precheckout_answered", query_id=query_id,
                ok=bool(getattr(method, "ok", False)),
                elapsed=(int(self.clock["now"])
                         - int(self.precheckout_queries.get(
                             query_id, {}).get("at",
                                               self.clock["now"]))))
            self._emit("precheckout_answered", query_id=query_id,
                       ok=bool(getattr(method, "ok", False)))
            return True
        if name == "RefundStarPayment":
            charge = str(getattr(method, "telegram_payment_charge_id", "")
                         or "")
            payer = getattr(method, "user_id", None)
            self.refund_virtual_payment(
                charge, expected_payer=(int(payer) if payer is not None
                                        else None))
            return True
        if name == "GetStarTransactions":
            return self.star_transactions_page(
                offset=int(getattr(method, "offset", 0) or 0),
                limit=int(getattr(method, "limit", 100) or 100))
        if name == "GetMyStarBalance":
            return self.bot_star_balance()
        if any(token in name for token in
               ("Star", "Invoice", "Payment", "PreCheckout")):
            raise UnsupportedTelegramMethod(
                f"FakeTelegramSession does not model payment method {name}")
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

    # -- virtual Stars economy helpers (scenario truth, never product output) --
    def invoice_snapshot(self, invoice: VirtualInvoice) -> dict[str, Any]:
        return {
            "invoice_id": invoice.invoice_id,
            "chat_id": int(invoice.chat_id),
            "message_id": int(invoice.message_id),
            "title": invoice.title,
            "description": invoice.description,
            "payload": invoice.payload,
            "currency": invoice.currency,
            "total_amount": int(invoice.total_amount),
            "prices": list(invoice.prices),
            "created_at": int(invoice.created_at),
            "is_link": bool(invoice.is_link),
            "paid": bool(invoice.paid),
            "charge_id": invoice.charge_id,
            "refunded": bool(invoice.refunded),
        }

    def star_transaction_snapshot(self, tx: VirtualStarTransaction
                                  ) -> dict[str, Any]:
        return {
            "id": tx.id,
            "amount": int(tx.amount),
            "date": int(tx.date),
            "source_user_id": tx.source_user_id,
            "receiver_user_id": tx.receiver_user_id,
            "invoice_payload": tx.invoice_payload,
            "transaction_type": tx.transaction_type,
        }

    def _star_balance(self, user_id: int) -> int:
        return int(self.star_balances.get(int(user_id), 0))

    def _set_star_balance(self, user_id: int, value: int) -> None:
        self.star_balances[int(user_id)] = int(value)

    def _next_charge_id(self) -> str:
        self.charge_seq += 1
        return f"tg-charge-{self.charge_seq:08d}"

    def create_virtual_invoice(self, *, chat_id: int, message_id: int,
                               title: str, description: str, payload: str,
                               currency: str, total_amount: int,
                               prices: Sequence[Any] = (),
                               provider_token: str = "",
                               start_parameter: str = "",
                               is_link: bool = False) -> VirtualInvoice:
        """Store an actual external invoice. Creation never moves Stars."""
        if str(currency or "") != "XTR":
            raise VirtualStarsError("currency_invalid")
        if isinstance(total_amount, bool) or not isinstance(total_amount, int) \
                or total_amount <= 0:
            raise VirtualStarsError("amount_invalid")
        if not str(payload or ""):
            raise VirtualStarsError("payload_missing")
        price_rows = []
        for item in prices or ():
            label = str(getattr(item, "label", "") or "")
            amount = getattr(item, "amount", None)
            if isinstance(amount, bool) or not isinstance(amount, int):
                raise VirtualStarsError("price_invalid")
            price_rows.append({"label": label, "amount": int(amount)})
        if sum(row["amount"] for row in price_rows) != int(total_amount):
            raise VirtualStarsError("prices_do_not_sum")
        invoice = VirtualInvoice(
            invoice_id=f"vinv-{len(self.virtual_invoices) + 1:06d}",
            chat_id=int(chat_id), message_id=int(message_id),
            title=str(title or ""), description=str(description or ""),
            payload=str(payload), currency="XTR",
            total_amount=int(total_amount), prices=price_rows,
            created_at=int(self.clock["now"]),
            provider_token=str(provider_token or ""),
            start_parameter=str(start_parameter or ""),
            is_link=bool(is_link))
        self.virtual_invoices[invoice.invoice_id] = invoice
        self.invoices.append(self.invoice_snapshot(invoice))
        self._record_star_event("invoice_created",
                                invoice_id=invoice.invoice_id,
                                payload=invoice.payload,
                                amount=invoice.total_amount,
                                currency=invoice.currency)
        self._emit("invoice_created", invoice_id=invoice.invoice_id,
                   chat_id=invoice.chat_id, payload=invoice.payload,
                   amount=invoice.total_amount, currency=invoice.currency,
                   title=invoice.title, description=invoice.description)
        return invoice

    def invoice_by_payload(self, payload: str) -> VirtualInvoice | None:
        for invoice in self.virtual_invoices.values():
            if invoice.payload == str(payload):
                return invoice
        return None

    def register_precheckout_query(self, query: PreCheckoutQuery) -> None:
        """Record when the payer opened the payment confirmation window."""
        self.precheckout_queries[str(query.id)] = {
            "at": int(self.clock["now"]),
            "query": query,
            "payer_user_id": int(query.from_user.id),
            "payload": str(query.invoice_payload),
            "amount": int(query.total_amount),
            "currency": str(query.currency),
        }
        self._record_star_event("precheckout_opened",
                                query_id=str(query.id),
                                payer=int(query.from_user.id),
                                payload=str(query.invoice_payload),
                                amount=int(query.total_amount))
        self._emit("precheckout_opened", query_id=str(query.id),
                   payer=int(query.from_user.id),
                   payload=str(query.invoice_payload),
                   amount=int(query.total_amount))

    def precheckout_decision(self, query_id: str, *,
                             limit_seconds: int = 10) -> dict[str, Any]:
        """Actual answer + simulator-time 10s contract for one query."""
        opened = self.precheckout_queries.get(str(query_id))
        answer = self.precheckout_answers.get(str(query_id))
        if opened is None:
            return {"found": False, "answered": False, "timely": False,
                    "ok": False, "answer": None}
        answered = answer is not None
        timely = bool(answered
                      and int(answer["at"]) - int(opened["at"])
                      <= int(limit_seconds))
        return {"found": True, "answered": answered, "timely": timely,
                "ok": bool(answered and timely and answer.get("ok")),
                "answer": dict(answer) if answer else None,
                "elapsed": (int(answer["at"]) - int(opened["at"])
                            if answer else None)}

    def make_precheckout_query(self, invoice: VirtualInvoice, payer: int,
                               *, query_id: str | None = None
                               ) -> PreCheckoutQuery:
        person = self._person(int(payer))
        return PreCheckoutQuery(
            id=str(query_id or f"pcq-{len(self.precheckout_queries) + 1}"),
            from_user=User(id=int(payer), is_bot=False,
                           first_name=person.first_name or f"U{int(payer)}",
                           username=person.username),
            currency=invoice.currency, total_amount=invoice.total_amount,
            invoice_payload=invoice.payload)

    def execute_virtual_payment(self, payload: str, payer_user_id: int,
                                *, payer_charge_id: str | None = None,
                                provider_charge_id: str | None = None,
                                allow_already_paid: bool = False
                                ) -> SuccessfulPayment:
        """External Stars debit/credit after a positive precheckout."""
        invoice = self.invoice_by_payload(payload)
        if invoice is None:
            raise VirtualStarsError("invoice_not_found")
        if invoice.paid and not allow_already_paid:
            raise VirtualStarsError("invoice_already_paid")
        if invoice.currency != "XTR":
            raise VirtualStarsError("currency_invalid")
        if self._star_balance(int(payer_user_id)) < invoice.total_amount:
            raise VirtualStarsError("insufficient_balance")
        charge_id = str(payer_charge_id or self._next_charge_id())
        if any(tx.id == charge_id and tx.amount > 0
               for tx in self.star_history):
            raise VirtualStarsError("duplicate_charge_id")
        amount = int(invoice.total_amount)
        self._set_star_balance(
            int(payer_user_id),
            self._star_balance(int(payer_user_id)) - amount)
        self._set_star_balance(
            self.bot_id, self._star_balance(self.bot_id) + amount)
        invoice.paid = True
        invoice.charge_id = charge_id
        tx = VirtualStarTransaction(
            id=charge_id, amount=amount, date=int(self.clock["now"]),
            source_user_id=int(payer_user_id),
            receiver_user_id=self.bot_id, invoice_payload=invoice.payload,
            transaction_type="invoice_payment")
        self.star_history.append(tx)
        self._record_star_event("payment_succeeded", charge_id=charge_id,
                                payer=int(payer_user_id), amount=amount,
                                payload=invoice.payload,
                                payer_balance=self._star_balance(
                                    int(payer_user_id)),
                                bot_balance=self._star_balance(self.bot_id))
        self._emit("payment_succeeded", charge_id=charge_id,
                   payer=int(payer_user_id), amount=amount,
                   payload=invoice.payload,
                   payer_balance=self._star_balance(int(payer_user_id)),
                   bot_balance=self._star_balance(self.bot_id))
        return SuccessfulPayment(
            currency="XTR", total_amount=amount,
            invoice_payload=invoice.payload,
            telegram_payment_charge_id=charge_id,
            provider_payment_charge_id=str(
                provider_charge_id or f"provider-{charge_id}"),
            is_recurring=False, is_first_recurring=False)

    def record_unmatched_charge(self, *, charge_id: str, payer: int,
                                amount: int, invoice_payload: str
                                ) -> SuccessfulPayment:
        """A confirmed external charge that does not match any valid invoice."""
        charge = str(charge_id or "")
        if not charge:
            raise VirtualStarsError("charge_id_missing")
        if self._star_balance(int(payer)) < int(amount):
            raise VirtualStarsError("insufficient_balance")
        self._set_star_balance(
            int(payer), self._star_balance(int(payer)) - int(amount))
        self._set_star_balance(
            self.bot_id, self._star_balance(self.bot_id) + int(amount))
        self.star_history.append(VirtualStarTransaction(
            id=charge, amount=int(amount), date=int(self.clock["now"]),
            source_user_id=int(payer), receiver_user_id=self.bot_id,
            invoice_payload=str(invoice_payload),
            transaction_type="invoice_payment"))
        self._record_star_event("unmatched_charge_succeeded",
                                charge_id=charge, payer=int(payer),
                                amount=int(amount))
        self._emit("payment_succeeded", charge_id=charge,
                   payer=int(payer), amount=int(amount),
                   payload=str(invoice_payload),
                   payer_balance=self._star_balance(int(payer)),
                   bot_balance=self._star_balance(self.bot_id))
        return SuccessfulPayment(
            currency="XTR", total_amount=int(amount),
            invoice_payload=str(invoice_payload),
            telegram_payment_charge_id=charge,
            provider_payment_charge_id=f"provider-{charge}",
            is_recurring=False, is_first_recurring=False)

    def make_successful_payment_message(self, payment: SuccessfulPayment,
                                        payer: int, *,
                                        message_id: int | None = None
                                        ) -> Message:
        person = self._person(int(payer))
        return Message(
            message_id=int(message_id or self._next_id()),
            date=self._now_dt(),
            chat=Chat(id=int(self.chat_id), type=self.chat_type),
            from_user=User(id=int(payer), is_bot=False,
                           first_name=person.first_name or f"U{int(payer)}",
                           username=person.username),
            successful_payment=payment)

    def _refund_target(self, charge_id: str) -> tuple[int | None, int | None]:
        for tx in self.star_history:
            if tx.id == str(charge_id) and tx.amount > 0 \
                    and tx.transaction_type == "invoice_payment":
                return tx.source_user_id, int(tx.amount)
        return None, None

    def refund_virtual_payment(self, charge_id: str, *,
                               expected_payer: int | None = None) -> bool:
        """Actual full-transaction refund; never partial or a second credit."""
        charge = str(charge_id or "")
        payer, amount = self._refund_target(charge)
        if payer is None or amount is None:
            self._refund_error("charge_not_found", charge)
        if expected_payer is not None and int(expected_payer) != int(payer):
            self._refund_error("payer_mismatch", charge)
        if charge in self.refunded_charges:
            if self.refund_mode in ("repeat", "ok"):
                return True
            self._refund_error("already_refunded", charge)
        mode = self.refund_mode
        if mode in ("refuse", "refusal"):
            self._refund_error("refund_refused", charge)
        if mode in ("unavailable", "network_before"):
            self._refund_error("refund_unavailable", charge)
        if self._star_balance(self.bot_id) < amount:
            self._refund_error("bot_balance_insufficient", charge)
        self._set_star_balance(
            self.bot_id, self._star_balance(self.bot_id) - amount)
        self._set_star_balance(
            int(payer), self._star_balance(int(payer)) + amount)
        self.refunded_charges.add(charge)
        invoice = next((item for item in self.virtual_invoices.values()
                        if item.charge_id == charge), None)
        if invoice is not None:
            invoice.refunded = True
        tx = VirtualStarTransaction(
            id=charge, amount=-amount, date=int(self.clock["now"]),
            source_user_id=self.bot_id, receiver_user_id=int(payer),
            invoice_payload=(invoice.payload if invoice is not None else None),
            transaction_type="refund")
        self.star_history.append(tx)
        self._record_star_event("refund_succeeded", charge_id=charge,
                                payer=int(payer), amount=amount,
                                payer_balance=self._star_balance(int(payer)),
                                bot_balance=self._star_balance(self.bot_id))
        self._emit("refund_succeeded", charge_id=charge,
                   payer=int(payer), amount=amount,
                   payer_balance=self._star_balance(int(payer)),
                   bot_balance=self._star_balance(self.bot_id))
        if mode == "lost_response":
            self._record_star_event("refund_response_lost", charge_id=charge,
                                    payer=int(payer), amount=amount)
            self._emit("refund_response_lost", charge_id=charge,
                       payer=int(payer), amount=amount,
                       payer_balance=self._star_balance(int(payer)),
                       bot_balance=self._star_balance(self.bot_id))
            raise VirtualStarsError("refund_response_lost")
        return True

    def _refund_error(self, reason: str, charge_id: str) -> None:
        """Record a typed external refusal; never a fake success."""
        self._record_star_event("refund_failed", charge_id=str(charge_id),
                                reason=str(reason))
        self._emit("refund_failed", charge_id=str(charge_id),
                   reason=str(reason))
        raise VirtualStarsError(str(reason))

    def record_star_balance(self, payer_user_id: int, *,
                            label: str = "") -> dict[str, Any]:
        """Snapshot the independent external balances (viewer/telemetry)."""
        payload = {
            "label": str(label or ""),
            "payer": int(payer_user_id),
            "payer_balance": self._star_balance(int(payer_user_id)),
            "bot_balance": self._star_balance(self.bot_id),
        }
        self._record_star_event("stars_balance", **payload)
        self._emit("stars_balance", **payload)
        return payload

    def record_reconcile(self, report: Any, *, label: str = "") -> dict[str, Any]:
        """Record an actual external-vs-local reconciliation result."""
        payload = {
            "label": str(label or ""),
            "checked": int(getattr(report, "checked", 0) or 0),
            "matched_credits": int(getattr(report, "matched_credits", 0) or 0),
            "matched_refunds": int(getattr(report, "matched_refunds", 0) or 0),
            "unrecorded_credits": list(
                getattr(report, "unrecorded_credits", ()) or ()),
            "unmatched_refunds": list(
                getattr(report, "unmatched_refunds", ()) or ()),
            "missing_refunds": list(
                getattr(report, "missing_refunds", ()) or ()),
            "truncated": bool(getattr(report, "truncated", False)),
        }
        self._record_star_event("reconcile", **payload)
        self._emit("reconcile", **payload)
        return payload

    def star_transactions_page(self, *, offset: int = 0,
                               limit: int = 100) -> StarTransactions:
        newest = list(reversed(self.star_history))
        page = newest[int(offset):int(offset) + int(limit)]
        transactions = []
        for tx in page:
            user_id = (tx.source_user_id if tx.amount > 0
                       else tx.receiver_user_id)
            if tx.transaction_type == "refund":
                user_id = tx.receiver_user_id
            partner = None
            if user_id is not None:
                person = self._person(int(user_id))
                partner = TransactionPartnerUser(
                    type=TransactionPartnerType.USER,
                    transaction_type=(
                        "invoice_payment" if tx.amount > 0 else "refund"),
                    user=User(id=int(user_id), is_bot=bool(person.is_bot),
                              first_name=person.first_name
                              or f"U{int(user_id)}",
                              username=person.username),
                    invoice_payload=tx.invoice_payload)
            transactions.append(StarTransaction(
                id=str(tx.id), amount=int(tx.amount),
                date=datetime.fromtimestamp(int(tx.date), tz=timezone.utc),
                source=(partner if tx.amount > 0 else None),
                receiver=(partner if tx.amount < 0 else None)))
        return StarTransactions(transactions=transactions)

    def bot_star_balance(self) -> StarAmount:
        return StarAmount(amount=self._star_balance(self.bot_id))

    def _record_star_event(self, kind: str, **data: Any) -> None:
        self.star_events.append({"kind": kind,
                                 "at": int(self.clock["now"]), **data})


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


class SimPersonalityStore:
    """In-memory personality overlay store for the isolated simulator.

    Implements the same tiny protocol ``PersonalityEffect`` uses
    (``get``/``apply``/``clear`` and the per-user variants).  It is a virtual
    external/config store, not a product replacement: the real effect, the real
    directive, and the real expiry/read rules are all product code.
    """

    def __init__(self) -> None:
        self.chat_docs: dict[int, dict[str, Any]] = {}
        self.user_docs: dict[tuple[int, int], dict[str, Any]] = {}

    async def get(self, chat_id: int) -> Mapping | None:
        return self.chat_docs.get(int(chat_id))

    async def apply(self, chat_id: int, document: Mapping) -> bool:
        self.chat_docs[int(chat_id)] = dict(document)
        return True

    async def clear(self, chat_id: int, *, order_id: str = "",
                    directive_id: str = "") -> bool:
        current = self.chat_docs.get(int(chat_id))
        if current is None:
            return True
        if (order_id and str(current.get("order_id") or "") != str(order_id)) \
                or (directive_id and str(current.get("directive_id") or "")
                    != str(directive_id)):
            return True
        self.chat_docs.pop(int(chat_id), None)
        return True

    async def get_for_user(self, chat_id: int, user_id: int) -> Mapping | None:
        return self.user_docs.get((int(chat_id), int(user_id)))

    async def apply_for_user(self, chat_id: int, user_id: int,
                             document: Mapping) -> bool:
        self.user_docs[(int(chat_id), int(user_id))] = dict(document)
        return True

    async def clear_for_user(self, chat_id: int, user_id: int, *,
                             order_id: str = "", directive_id: str = "") -> bool:
        current = self.user_docs.get((int(chat_id), int(user_id)))
        if current is None:
            return True
        if (order_id and str(current.get("order_id") or "") != str(order_id)) \
                or (directive_id and str(current.get("directive_id") or "")
                    != str(directive_id)):
            return True
        self.user_docs.pop((int(chat_id), int(user_id)), None)
        return True


class VirtualMembershipAccess:
    """Environment access model: real virtual membership, no universal True.

    Production resolves the actor's ACL from ``ConfigCache``/PostgreSQL and
    additionally verifies real group membership.  The isolated simulator has no
    production PG, so the role/ACL layer is not available here; the *external*
    membership fact it also checks is modelled from the virtual Telegram state
    via the same ``bot.get_chat_member`` call.  Only the virtual owner (the
    scenario's owner identity) gets the global-admin bypass.  Every other
    actor must be a current member, so a non-member cannot buy.
    """

    _MEMBER_STATES = frozenset({"creator", "administrator", "member"})

    def __init__(self, bot, *, owner_id: int | None = None) -> None:
        self._bot = bot
        self._owner_id = owner_id

    async def snapshot(self, user_id: int, chat_id: int | None):
        is_owner = (self._owner_id is not None
                    and int(user_id) == int(self._owner_id))
        viewer = ViewerContext(
            user_id=int(user_id), is_global_admin=is_owner,
            global_admin_acl=is_owner)
        if chat_id is None or int(chat_id) >= 0 or is_owner:
            return AccessSnapshot(True, viewer)
        try:
            member = await self._bot.get_chat_member(
                chat_id=int(chat_id), user_id=int(user_id))
        except Exception:      # noqa: BLE001 — API failure is never a yes
            return AccessSnapshot(False, viewer, "membership_unavailable")
        raw = getattr(member, "status", "")
        status = str(getattr(raw, "value", raw) or "")
        if status in self._MEMBER_STATES:
            return AccessSnapshot(True, viewer)
        if status == "restricted" and bool(getattr(member, "is_member", False)):
            return AccessSnapshot(True, viewer)
        return AccessSnapshot(False, viewer, "membership_not_member")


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
    outcome_notifier: Any = None
    personality_store: Any = None
    directive_runner: Any = None
    price: int = 0
    task_compiler: Any = None
    #: Counts of payment updates actually delivered through ``feed_update``.
    #: Independent proof that the payment reached the product handler by the
    #: real Dispatcher route rather than a direct service call.
    precheckout_updates: int = 0
    successful_payment_updates: int = 0

    # -- scenario primitives ------------------------------------------------
    async def feed(self, **kwargs) -> None:
        self.update_id += 1
        update = Update(update_id=self.update_id, **kwargs)
        if getattr(update, "pre_checkout_query", None) is not None:
            self.precheckout_updates += 1
        message = getattr(update, "message", None)
        if (message is not None
                and getattr(message, "successful_payment", None) is not None):
            self.successful_payment_updates += 1
        await self.dispatcher.feed_update(self.bot, update)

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

    async def run_directive_scheduler(self, *, limit: int = 20):
        """Run the real durable directive scheduler at the virtual clock.

        This is the same ``DirectiveRunner`` the product scheduler uses; the
        isolated run supplies the virtual ``now`` instead of the host clock so
        long/periodic purchased tasks execute without waiting real time.
        """
        assert self.directive_runner is not None, "directive runner not wired"
        return await self.directive_runner.run_due(
            now=int(self.clock["now"]), limit=int(limit))

    async def settle_tasks(self):
        """Settle purchased task orders from their durable directive state."""
        return await self.worker.settle_task_orders()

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
                      settings_values: Mapping[str, Any] | None = None,
                      moderation_llm=None,
                      access_port=None,
                      slot_port=None,
                      vote_port=None,
                      claim_port=None,
                      claims: bool = False,
                      star_balances: Mapping[int, int] | None = None,
                      bot_star_balance: int = 0,
                      refund_mode: str = "ok",
                      outcome_notifier=None,
                      personality_store=None,
                      task_compiler=None,
                      existing: VoteSimStack | None = None) -> VoteSimStack:
    """Build the real service graph on a throwaway SQLite database.

    Defaults reproduce the fast deterministic lane (typed scenario inputs,
    simplified just-enough environment ports).  Semantic callers inject the
    real membership-derived ports and a real LLM for the moderation effect;
    nothing in the deterministic lane changes when those kwargs are omitted.
    """
    if existing is not None:
        # Process restart: the SQLite file, the virtual Telegram environment
        # (including its clock) and the durable persona seam survive; all
        # in-memory services are new.
        path = existing.path
        session = existing.session
        persona = existing.persona
        clock = existing.clock
        now = existing.now
        personality_store = existing.personality_store
        task_compiler = existing.task_compiler
        price = int(existing.price or price)
    else:
        path = str(tmp_path / "vote-simulation.db")
        await _create_grants_schema(path)
        now = now or datetime.now(timezone.utc).replace(microsecond=0)
        clock = {"now": int(now.timestamp())}
        if star_balances is None and int(price) > 0:
            # The standalone ``purchase`` helper runs the real external charge,
            # so the default buyer needs an actual wallet.  Explicit balances
            # (including an empty mapping) are always honoured.
            star_balances = {DEFAULT_BUYER: DEFAULT_STAR_BALANCE}
        session = FakeTelegramSession(
            chat_id=DEFAULT_CHAT, owner_id=owner_id,
            member_count=member_count, members=members,
            chat_type=chat_type, bot_can_restrict=bot_can_restrict,
            bot_can_delete=bot_can_delete, participants=participants,
            seed=seed, clock=clock, star_balances=star_balances,
            bot_star_balance=int(bot_star_balance), refund_mode=refund_mode,
            strict=strict)
        persona = persona or TestPersonaPort()

    def _virtual_now() -> datetime:
        return datetime.fromtimestamp(int(clock["now"]), tz=timezone.utc)

    db = DatabaseService(path)
    await db.initialize()
    await action_grants.init_schema(db)
    _install_grant_clock(clock)
    shop_store = SQLiteShopStore(path)
    catalog_values: dict[str, Any] = {
        "shop.products.moderation.price_xtr": int(price),
        "shop.products.personality_vote.price_xtr": int(price),
        "shop.products.task.price_xtr": int(price),
        "shop.products.personality.price_xtr": int(price),
    }
    if settings_values:
        catalog_values.update(dict(settings_values))
    catalog = ShopCatalog(settings=MappingSettings(catalog_values))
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
    shop_grants = ActionGrantsPort(db)
    worker = ShopOrderExecuteWorker(
        store=shop_store, orders=orders, grants=shop_grants,
        effects=effects, db=db, pending_guard=lifecycle.has_pending_vote,
        poll_seconds=0.05, batch=5, timeout_seconds=5, stale_seconds=1,
        recovery_interval_seconds=3600, executing_sweep_seconds=3600,
        now_fn=_virtual_now, outcome_notifier=outcome_notifier)
    # Effects are registered after the worker so the actual poll-publication
    # stage can reuse the worker's existing optional notifier contour.
    effects.register(ProductKey.MODERATION, build_moderation_handler(
        bot=bot, store=vote_store, lifecycle=lifecycle, llm=moderation_llm,
        on_published=worker.notify_outcome))
    effects.register(ProductKey.PERSONALITY_VOTE,
                     build_personality_vote_handler(
                         bot=bot, store=vote_store, lifecycle=lifecycle,
                         on_published=worker.notify_outcome))
    personality_store = personality_store or SimPersonalityStore()
    personality_effect = PersonalityEffect(
        db=db, overrides=personality_store, now_fn=_virtual_now,
        order_reader=shop_store.get)
    effects.register(ProductKey.PERSONALITY, personality_effect.handler,
                     cancel=personality_effect.cancel)
    task_effect = TaskEffect(
        db=db, compiler=task_compiler, now_fn=_virtual_now,
        order_reader=shop_store.get)
    effects.register(ProductKey.TASK, task_effect.handler,
                     timeout_seconds=TASK_EFFECT_TIMEOUT_SECONDS,
                     cancel=task_effect.cancel)
    provider = ShopContextProvider(
        catalog=catalog,
        access_port=access_port if access_port is not None else _Access(),
        slot_port=slot_port if slot_port is not None else _Slot(),
        vote_port=(vote_port if vote_port is not None
                   else _VoteAvailability()),
        claim_port=(claim_port if claim_port is not None else (
            ClaimContextPort(shop_store, legacy=_Slot(), catalog=catalog,
                             now_fn=_virtual_now) if claims else None)),
        effects=effects, now_fn=_virtual_now)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=shop_store, bot=bot,
        execution_queue=TaskJobExecutionQueue(db, shop_grants),
        grant_port=shop_grants, secret=SECRET, now_fn=_virtual_now,
        context_provider=provider, resolver=policy_resolver)
    vote_worker = ShopVoteLifecycleWorker(lifecycle, interval_seconds=0.2,
                                          batch=10,
                                          now_fn=lambda: clock["now"])
    dispatcher = _dispatcher()
    setup_shop(service)
    setup_shop_votes(intake=None, lifecycle=lifecycle)

    async def _directive_sender(chat_id: int, text: str,
                                reply_to: int | None = None):
        sent = await bot.send_message(
            chat_id=int(chat_id), text=str(text),
            reply_to_message_id=(int(reply_to) if reply_to else None))
        return int(getattr(sent, "message_id", 0) or 0)

    directive_executor = managed_directives.build_tool_executor(
        None, bot, sender=_directive_sender, db=db, now_fn=_virtual_now)
    directive_runner = managed_directives.DirectiveRunner(
        db, executor=directive_executor, worker_id="sim-directive",
        settlement=worker.settle_directive)
    stack = VoteSimStack(
        path=path, db=db, shop_store=shop_store, catalog=catalog,
        orders=orders, vote_store=vote_store, session=session, bot=bot,
        persona=persona, effects=effects, shop_grants=shop_grants,
        lifecycle=lifecycle, vote_worker=vote_worker, service=service,
        worker=worker, dispatcher=dispatcher, clock=clock,
        now=_virtual_now(), outcome_notifier=outcome_notifier,
        personality_store=personality_store,
        directive_runner=directive_runner, price=int(price),
        task_compiler=task_compiler)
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
    """Full checkout through the real Dispatcher.

    Paid orders take the whole user path: create a real invoice, answer the
    real ``PreCheckoutQuery`` handler, perform the independent external Stars
    charge and deliver a real ``successful_payment`` message through
    ``feed_update`` to the product handler registered by ``setup_shop``.
    ``ShopPaymentService.handle_successful_payment`` is deliberately *not*
    called directly here: that shortcut bypasses the Dispatcher/handler
    boundary this stand exists to exercise.  Free orders keep the product's
    own direct authorization path (no money moves).
    """
    result = await stack.service.start_purchase(
        product, user_id=int(buyer), chat_id=DEFAULT_CHAT,
        duration_seconds=duration_seconds, target=target,
        vote_policy=vote_policy, now=stack.now)
    if int(price) > 0:
        invoice = result.invoice
        assert invoice is not None and invoice.payload, result
        decision = await virtual_precheckout(stack, invoice, int(buyer))
        assert decision["ok"] is True, decision
        payment = await admit_virtual_payment(stack, invoice, int(buyer))
        entry = stack.shop_store.charge_entry(
            payment.telegram_payment_charge_id)
        assert entry is not None, (
            "the real successful_payment handler did not record the charge")
        assert int(entry.amount_xtr) == int(invoice.amount_xtr), entry
        paid_order = stack.shop_store.get(result.order.order_id)
        assert paid_order is not None and paid_order.payment is not None, (
            "the real successful_payment handler did not mark the order paid")
        assert str(paid_order.payment.charge_id) == str(
            payment.telegram_payment_charge_id), paid_order.payment
        assert paid_order.execution_ref, (
            "the real successful_payment handler did not enqueue the paid "
            "order")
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


async def open_virtual_invoice(stack: VoteSimStack, product: ProductKey, *,
                               buyer: int = DEFAULT_BUYER,
                               price: int,
                               duration_seconds: int | None = None,
                               target: Mapping[str, Any] | None = None,
                               vote_policy: Mapping[str, Any] | None = None):
    """Real checkout that creates an external invoice (no direct success)."""
    result = await stack.service.start_purchase(
        product, user_id=int(buyer), chat_id=DEFAULT_CHAT,
        duration_seconds=duration_seconds, target=target,
        vote_policy=vote_policy, now=stack.now)
    if int(price) > 0:
        assert result.invoice is not None, result
        assert result.invoice.payload, result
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
    return result


async def virtual_precheckout(stack: VoteSimStack, invoice_result, payer: int,
                              *, amount: int | None = None,
                              payload: str | None = None,
                              query_id: str | None = None,
                              timely: bool = True,
                              answer: bool = True):
    """Deliver a real PreCheckoutQuery Update through the Dispatcher.

    ``timely=False`` moves the simulator clock past the 10-second window
    before the handler can answer; the external economy then refuses to charge
    even if Adminbot returned a positive answer.
    """
    payload_text = str(payload if payload is not None
                       else invoice_result.payload)
    invoice = stack.session.invoice_by_payload(payload_text)
    if invoice is None:
        raise VirtualStarsError("invoice_not_found")
    query = stack.session.make_precheckout_query(
        invoice, int(payer), query_id=query_id)
    if amount is not None or payload is not None:
        query = PreCheckoutQuery(
            id=query.id, from_user=query.from_user,
            currency=query.currency,
            total_amount=(int(amount) if amount is not None
                          else query.total_amount),
            invoice_payload=(str(payload) if payload is not None
                             else query.invoice_payload))
    stack.session.register_precheckout_query(query)
    if not timely:
        stack.advance(11)
    if stack.run_log is not None:
        stack.run_log.event(
            "precheckout_query", source="virtual_telegram",
            query_id=str(query.id), payer=int(payer),
            amount=int(query.total_amount),
            payload=str(query.invoice_payload),
            timely=bool(timely))
    if answer:
        await stack.feed(pre_checkout_query=query)
    decision = stack.session.precheckout_decision(query.id)
    if stack.run_log is not None:
        stack.run_log.event(
            "precheckout_answer", source="virtual_telegram",
            query_id=str(query.id), ok=bool(decision.get("ok")),
            timely=bool(decision.get("timely")),
            answered=bool(decision.get("answered")),
            answer=(decision.get("answer") or {}).get("ok"))
    return decision


async def admit_virtual_payment(stack: VoteSimStack, invoice_result,
                                payer: int, *, charge_id: str | None = None,
                                deliver: bool = True,
                                allow_duplicate_charge: bool = False):
    """Perform the external charge and deliver a real successful_payment."""
    payment = stack.session.execute_virtual_payment(
        str(invoice_result.payload), int(payer), payer_charge_id=charge_id,
        allow_already_paid=bool(allow_duplicate_charge))
    if deliver:
        await stack.feed(
            message=stack.session.make_successful_payment_message(
                payment, int(payer)))
    return payment


def virtual_star_balance(stack: VoteSimStack, user_id: int) -> int:
    return stack.session._star_balance(int(user_id))


async def virtual_refund(stack: VoteSimStack, charge_id: str, *,
                         payer: int | None = None) -> bool:
    """Run the existing product refund port against the virtual economy."""
    from services.shop_store import TelegramRefundAPI
    _, amount = stack.session._refund_target(str(charge_id))
    if amount is None:
        return False
    api = TelegramRefundAPI(stack.bot, stack.shop_store)
    try:
        return bool(await api.refund(str(charge_id), int(amount)))
    except Exception:      # noqa: BLE001 - typed external refusal
        return False


async def run_star_reconcile(stack: VoteSimStack, *, label: str = "",
                             limit: int = 100, max_pages: int = 10):
    """Run the product reconciliation against the virtual history and log it."""
    from services.shop_store import reconcile_star_transactions
    report = await reconcile_star_transactions(
        stack.shop_store, stack.bot, secret=SECRET, limit=int(limit),
        max_pages=int(max_pages))
    stack.session.record_reconcile(report, label=label)
    return report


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
    restarted = await build_stack(None, existing=stack,
                                  outcome_notifier=stack.outcome_notifier)
    restarted.run_log = stack.run_log
    if restarted.run_log is not None:
        restarted.run_log.event(
            "process_restart", source="scenario",
            at=int(restarted.clock["now"]),
            virtual_time=int(restarted.clock["now"]))
    return restarted


# ═══════════════════════════════════════════════════════════════════════════
# SEMANTIC MODE
#
# The deterministic stack above drives the real shop/vote/effect services with
# scenario-supplied typed inputs and no LLM.  The semantic mode below reuses
# exactly the same virtual Telegram session, clock, throwaway SQLite and
# run-log, and adds the *real* semantic pipeline on top:
#
#   natural participant Update → real Dispatcher → real handlers
#     → DirectChatService (context assembly / social+long-term memory /
#       canonical identity / Action Router) → real L1 Planner (configured
#       real text LLM) → real ToolRouter → real shop/moderation intake (real
#       LLM target resolution) → real vote lifecycle/effect → real Writer
#       (real text LLM) → outbound send through the virtual Telegram session.
#
# Nothing here injects a pre-formed L1 plan, target, identity, task params,
# tool call or response text: participants' messages are scripted natural
# text and every decision is made by the real pipeline.  This is the same
# harness extended, not a second simulator.
# ═══════════════════════════════════════════════════════════════════════════


def _model_host(base_url: Any) -> str:
    """Endpoint host only (no path/query/credentials) for telemetry."""
    from urllib.parse import urlsplit
    try:
        return str(urlsplit(str(base_url or "")).hostname or "")
    except Exception:      # noqa: BLE001 - telemetry must never raise
        return ""


def _extract_completion(data: Any) -> tuple[str, dict, str, list[str]]:
    """(text, usage, finish_reason, tool_names) from a chat-completions body."""
    if not isinstance(data, Mapping):
        return "", {}, "", []
    usage = data.get("usage")
    usage = dict(usage) if isinstance(usage, Mapping) else {}
    choices = data.get("choices") or ()
    if not choices or not isinstance(choices[0], Mapping):
        return "", usage, "", []
    choice = choices[0]
    message = choice.get("message")
    message = message if isinstance(message, Mapping) else {}
    content = message.get("content")
    if isinstance(content, list):
        content = "".join(
            str(part.get("text") or "") for part in content
            if isinstance(part, Mapping))
    names = []
    for call in message.get("tool_calls") or ():
        if isinstance(call, Mapping):
            function = call.get("function")
            if isinstance(function, Mapping) and function.get("name"):
                names.append(str(function["name"]))
    return (str(content or ""), usage,
            str(choice.get("finish_reason") or ""), names)


class SemanticTelemetry:
    """Real-pipeline telemetry for a semantic run.

    Every event is produced by observing the *actual* call sites — the LLM
    transport (``LLMClient._post``), ``ToolRouter.dispatch``,
    ``DirectChatService._plan_direct_l1``, the real ``ShopModerationIntake``
    and the real vote lifecycle.  Nothing is hand-filled and no prompt/secret
    is copied into the log.  The wrapper calls the original implementation
    unchanged; it only records what happened.
    """

    def __init__(self, run=None) -> None:
        self.run = run
        self._restore: list[tuple[Any, str, Any]] = []
        self._busy = False

    def event(self, kind: str, **data) -> None:
        if self.run is None or self._busy:
            return
        self._busy = True
        try:
            self.run.event(kind, source="semantic", **data)
        except Exception:      # noqa: BLE001 - telemetry never breaks a turn
            pass
        finally:
            self._busy = False

    # -- instrumentation ---------------------------------------------------
    def wrap_llm(self, llm) -> None:
        import time as _time

        orig_post = llm._post

        async def wrapped_post(path, payload, **kwargs):
            is_chat = str(path).rstrip("/").endswith("chat/completions")
            started = _time.monotonic()
            model = str((payload or {}).get("model") or "")
            endpoint = _model_host(kwargs.get("base_url"))
            step = str(kwargs.get("step") or "")
            try:
                response = await orig_post(path, payload, **kwargs)
            except Exception as exc:
                if is_chat:
                    self.event(
                        "llm_call", step=step or "chat", model=model,
                        endpoint=endpoint, ok=False,
                        error=type(exc).__name__,
                        elapsed_ms=int((_time.monotonic() - started) * 1000))
                raise
            if is_chat:
                text = ""
                usage: dict = {}
                finish = ""
                tools: list[str] = []
                try:
                    text, usage, finish, tools = _extract_completion(
                        response.json())
                except Exception:      # noqa: BLE001
                    pass
                self.event(
                    "llm_call", step=step or "chat", model=model,
                    endpoint=endpoint, ok=True,
                    status=int(getattr(response, "status_code", 0) or 0),
                    elapsed_ms=int((_time.monotonic() - started) * 1000),
                    input_tokens=usage.get("prompt_tokens"),
                    output_tokens=usage.get("completion_tokens"),
                    finish_reason=finish, tool_calls=tools,
                    output_head=text[:300], output_chars=len(text))
            return response

        llm._post = wrapped_post
        self._restore.append((llm, "_post", orig_post))

    def wrap_router(self, router) -> None:
        import time as _time

        orig = router.dispatch

        async def wrapped(name, arguments, ctx):
            started = _time.monotonic()
            try:
                result = await orig(name, arguments, ctx)
            except Exception as exc:
                self.event(
                    "tool_call", tool=str(name), ok=False,
                    error=type(exc).__name__,
                    elapsed_ms=int((_time.monotonic() - started) * 1000),
                    args=_safe_telemetry_args(arguments))
                raise
            text = str(result)
            self.event(
                "tool_call", tool=str(name), ok=True,
                elapsed_ms=int((_time.monotonic() - started) * 1000),
                args=_safe_telemetry_args(arguments),
                result_head=text[:300], result_chars=len(text))
            return result

        router.dispatch = wrapped
        self._restore.append((router, "dispatch", orig))

    def wrap_l1(self, service) -> None:
        orig = service._plan_direct_l1

        async def wrapped(*args, **kwargs):
            plan, meta = await orig(*args, **kwargs)
            try:
                meta = meta or {}
                self.event(
                    "l1_plan",
                    action=str(getattr(plan, "action", "") or ""),
                    request_kind=str(getattr(plan, "request_kind", "") or ""),
                    request_kind_source=str(
                        getattr(plan, "request_kind_source", "") or ""),
                    source=str(getattr(plan, "source", "") or ""),
                    confidence=str(
                        getattr(plan, "confidence_bucket", "") or ""),
                    model=str(meta.get("l1_route_model")
                              or meta.get("l1_model") or ""),
                    provider=str(meta.get("l1_provider") or ""),
                    endpoint=str(meta.get("l1_endpoint") or ""),
                    key_slot=str(meta.get("l1_key_slot") or ""),
                    failure_mode=str(meta.get("fallback") or ""),
                    latency_ms=meta.get("latency_ms"))
            except Exception:      # noqa: BLE001
                pass
            return plan, meta

        service._plan_direct_l1 = wrapped
        self._restore.append((service, "_plan_direct_l1", orig))

    def wrap_intake(self, intake) -> None:
        orig_describe = intake.describe
        orig_confirm = intake.confirm

        async def wrapped_describe(*args, **kwargs):
            outcome = await orig_describe(*args, **kwargs)
            try:
                preview = getattr(outcome, "preview", None) or {}
                self.event(
                    "intake_describe",
                    status=str(getattr(outcome, "status", "") or ""),
                    session_id=str(getattr(outcome, "session_id", "") or ""),
                    product=str(kwargs.get("product_key") or ""),
                    missing=[str(item) for item in
                             (getattr(outcome, "missing", ()) or ())],
                    target_label=str(preview.get("target_label") or ""),
                    capability=str(preview.get("capability") or ""),
                    duration_seconds=preview.get("duration_seconds"),
                    reason=str(getattr(outcome, "reason", "") or ""))
            except Exception:      # noqa: BLE001
                pass
            return outcome

        async def wrapped_confirm(*args, **kwargs):
            outcome = await orig_confirm(*args, **kwargs)
            try:
                self.event(
                    "intake_confirm",
                    status=str(getattr(outcome, "status", "") or ""),
                    session_id=str(getattr(outcome, "session_id", "") or ""),
                    order_id=str(getattr(outcome, "order_id", "") or ""),
                    reason=str(getattr(outcome, "reason", "") or ""))
            except Exception:      # noqa: BLE001
                pass
            return outcome

        intake.describe = wrapped_describe
        intake.confirm = wrapped_confirm
        self._restore.append((intake, "describe", orig_describe))
        self._restore.append((intake, "confirm", orig_confirm))

    def wrap_current_state(self, module) -> None:
        orig = module.context_block

        async def wrapped(*args, **kwargs):
            block = await orig(*args, **kwargs)
            try:
                self.event("current_state_block",
                           text=str(block or "")[:1500])
            except Exception:      # noqa: BLE001
                pass
            return block

        module.context_block = wrapped
        self._restore.append((module, "context_block", orig))

    def wrap_intake_parser(self, module) -> None:
        orig = module.parse_intent

        async def wrapped(llm, text, **kwargs):
            parsed = await orig(llm, text, **kwargs)
            try:
                self.event(
                    "intake_parse",
                    text_head=str(text or "")[:120],
                    target_ref=str(getattr(parsed, "target_ref", "") or ""),
                    target_mention=str(
                        getattr(parsed, "target_mention", "") or ""),
                    target_username=str(
                        getattr(parsed, "target_username", "") or ""),
                    target_user_id=getattr(parsed, "target_user_id", None),
                    target_resolution=str(
                        getattr(parsed, "target_resolution", "") or ""),
                    capability=str(getattr(parsed, "capability", "") or ""),
                    duration_seconds=getattr(
                        parsed, "duration_seconds", None),
                    needs_clarification=bool(getattr(
                        parsed, "needs_clarification", False)),
                    question=str(getattr(parsed, "question", "") or "")[:200])
            except Exception:      # noqa: BLE001
                pass
            return parsed

        module.parse_intent = wrapped
        self._restore.append((module, "parse_intent", orig))

    def wrap_lifecycle(self, lifecycle) -> None:
        orig_ballot = lifecycle.record_ballot
        orig_closed = lifecycle.record_poll_closed
        orig_finalize = lifecycle.finalize_vote

        def wrapped_ballot(*args, **kwargs):
            result = orig_ballot(*args, **kwargs)
            try:
                poll_id = kwargs.get("poll_id") or (args[0] if args else "")
                user_id = kwargs.get("user_id") or (args[1] if len(args) > 1
                                                    else "")
                options = kwargs.get("option_ids")
                if options is None and len(args) > 2:
                    options = args[2]
                self.event("vote_ballot", poll_id=str(poll_id or ""),
                           user_id=int(user_id or 0),
                           options=[int(item) for item in (options or ())])
            except Exception:      # noqa: BLE001
                pass
            return result

        def wrapped_closed(*args, **kwargs):
            result = orig_closed(*args, **kwargs)
            try:
                self.event("vote_poll_closed",
                           poll_id=str(
                               kwargs.get("poll_id")
                               or (args[0] if args else "") or ""),
                           native_total=kwargs.get(
                               "native_total",
                               args[1] if len(args) > 1 else None))
            except Exception:      # noqa: BLE001
                pass
            return result

        async def wrapped_finalize(*args, **kwargs):
            result = await orig_finalize(*args, **kwargs)
            try:
                vote_id = kwargs.get("vote_id") or (args[0] if args else "")
                row = None
                try:
                    row = lifecycle._store.get(str(vote_id))
                except Exception:      # noqa: BLE001
                    row = None
                self.event(
                    "vote_finalized", vote_id=str(vote_id or ""),
                    decided=bool(result),
                    state=str(getattr(row, "state", "") or ""),
                    result=dict(getattr(row, "result", {}) or {}) if row else {},
                    failure_reason=str(
                        getattr(row, "failure_reason", "") or "") if row else "")
            except Exception:      # noqa: BLE001
                pass
            return result

        lifecycle.record_ballot = wrapped_ballot
        lifecycle.record_poll_closed = wrapped_closed
        lifecycle.finalize_vote = wrapped_finalize
        self._restore.append((lifecycle, "record_ballot", orig_ballot))
        self._restore.append((lifecycle, "record_poll_closed", orig_closed))
        self._restore.append((lifecycle, "finalize_vote", orig_finalize))

    def detach(self) -> None:
        for obj, attr, original in reversed(self._restore):
            try:
                setattr(obj, attr, original)
            except Exception:      # noqa: BLE001
                pass
        self._restore.clear()


def _safe_telemetry_args(arguments) -> dict:
    """Bounded, secret-free view of tool arguments (no keys/tokens)."""
    if not isinstance(arguments, Mapping):
        return {}
    out: dict = {}
    for key, value in list(arguments.items())[:12]:
        token = str(key).lower()
        if any(secret in token for secret in
               ("key", "token", "secret", "password", "cookie", "session")):
            continue
        out[str(key)] = str(value)[:120]
    return out


def _default_llm_client():
    """Configured real text LLM (hot-first, settings fallback)."""
    from services import hot_config as hot
    from services.llm_client import LLMClient
    return LLMClient(
        hot.get("models.llm_base_url", settings.LLM_BASE_URL),
        hot.get("keys.llm_api_key", settings.LLM_API_KEY),
        hot.get("models.llm_model_name", settings.LLM_MODEL_NAME),
        hot.get("models.embedding_model_name", settings.EMBEDDING_MODEL_NAME),
        embed_base_url=hot.get("models.embedding_base_url",
                               settings.EMBEDDING_BASE_URL),
        embed_api_key=hot.get("keys.embedding_api_key",
                              settings.EMBEDDING_API_KEY))


async def seed_identity_registry(sim: "VoteSimStack", *,
                                 participants: Sequence[VirtualParticipant],
                                 buyer: int | None) -> None:
    """Seed the canonical identity/membership registry with virtual people.

    The semantic moderation intake resolves a named target against
    ``addressee_resolution.build_roster``, whose canonical source is the
    ``tg_identity`` / ``tg_chat_membership`` registry.  The virtual chat is the
    ground truth, so its configured people are written into that registry
    (test setup only; production fills it from real Telegram events).  Names
    are not hardcoded into the intake: resolution still runs the real server
    code against these facts.
    """
    db = sim.db
    chat_id = int(sim.session.chat_id)
    now = int(sim.clock["now"])
    people: list[VirtualParticipant] = list(participants)
    seen = {int(p.user_id) for p in people}
    if buyer is not None and int(buyer) not in seen:
        people.append(VirtualParticipant(
            int(buyer), "member", first_name=f"U{int(buyer)}",
            username=f"u{int(buyer)}"))
    for person in people:
        try:
            await db.upsert_tg_identity(
                int(person.user_id),
                username=("" if person.username is None else person.username),
                first_name=(person.first_name or f"U{int(person.user_id)}"),
                last_name=person.last_name or "",
                is_bot=bool(person.is_bot), source="scenario", now=now)
            await db.upsert_tg_membership(
                chat_id, int(person.user_id), status=person.status,
                is_member=(person.status in _MEMBER_STATUSES),
                source="scenario", authority=100, now=now)
        except Exception:      # noqa: BLE001 - registry seeding is best effort
            pass


async def seed_chat_history(sim: "VoteSimStack", entries: Sequence[Mapping]
                            ) -> list[int]:
    """Write scripted natural chat history into the real chat store.

    The semantic pipeline reads the same ``smart_messages`` / FTS memory the
    production bot reads; these are the "lived-in chat" facts, not a prompt.
    Returns the DB row ids.
    """
    row_ids: list[int] = []
    chat_id = int(sim.session.chat_id)
    for entry in entries:
        ts = int(sim.clock["now"]) + int(entry.get("offset_seconds", 0) or 0)
        message_id = (int(entry.get("message_id") or 0)
                      or int(sim.session._next_id()))
        try:
            row_id = await sim.db.save_smart_message(
                int(entry["user_id"]), chat_id,
                str(entry.get("text") or ""), None, ts, "text",
                str(entry.get("author_name") or ""),
                message_id=message_id)
            row_ids.append(int(row_id))
        except Exception:      # noqa: BLE001 - history seeding is best effort
            continue
        if sim.run_log is not None:
            try:
                sim.run_log.event(
                    "user_message", source="virtual_participant", at=ts,
                    user_id=int(entry["user_id"]),
                    name=str(entry.get("author_name") or ""),
                    text=str(entry.get("text") or ""),
                    message_id=message_id, seeded=True)
            except Exception:      # noqa: BLE001
                pass
    return row_ids


@dataclass
class SemanticStack:
    """Real semantic pipeline wired on top of the virtual Telegram stack."""

    sim: VoteSimStack
    llm: Any
    memory: Any
    aliases: Any
    tool_router: Any
    direct_service: Any
    intake: Any
    dispatcher: Dispatcher
    bot_username: str
    telemetry: SemanticTelemetry
    update_id: int = 0
    strict: bool = True
    _fed_messages: dict = field(default_factory=dict)
    _background: list = field(default_factory=list)
    _restore_fire_and_forget: Any = None
    _closed: bool = False

    # -- convenience accessors --------------------------------------------
    @property
    def bot(self):
        return self.sim.bot

    @property
    def session(self):
        return self.sim.session

    @property
    def clock(self) -> dict:
        return self.sim.clock

    @property
    def run_log(self):
        return self.sim.run_log

    def _now_dt(self) -> datetime:
        return datetime.fromtimestamp(int(self.clock["now"]), tz=timezone.utc)

    # -- natural participant input ----------------------------------------
    async def feed_user(self, user_id: int, text: str, *,
                        first_name: str | None = None,
                        username: str | None = None,
                        reply_to_message_id: int | None = None) -> Message:
        """Feed one natural participant message through the real Dispatcher."""
        participant = self.session.people.get(int(user_id))
        name = (first_name or (participant.first_name if participant else "")
                or f"U{int(user_id)}")
        uname = (username if username is not None
                 else (participant.username if participant else None))
        user = User(id=int(user_id), is_bot=False, first_name=name,
                    username=uname)
        chat = Chat(id=int(self.session.chat_id),
                    type=self.session.chat_type, title="Тестовая")
        reply_to = None
        if reply_to_message_id is not None:
            reply_to = self._fed_messages.get(int(reply_to_message_id))
            if reply_to is None:
                for item in reversed(self.session.messages):
                    if int(item.get("message_id")) == int(reply_to_message_id):
                        reply_to = self._as_message(item)
                        break
        message = Message(
            message_id=self.session._next_id(), date=self._now_dt(),
            chat=chat, from_user=user, text=str(text),
            reply_to_message=reply_to)
        self._fed_messages[message.message_id] = message
        self._emit_user_message(user_id, name, text)
        self.update_id += 1
        await self.dispatcher.feed_update(
            self.bot, Update(update_id=self.update_id, message=message))
        return message

    def _emit_user_message(self, user_id: int, name: str, text: str) -> None:
        if self.run_log is not None:
            try:
                self.run_log.event(
                    "user_message", source="virtual_participant",
                    user_id=int(user_id), name=name, text=str(text))
            except Exception:      # noqa: BLE001
                pass

    async def click(self, user_id: int, callback_data: str, *,
                    message_id: int | None = None,
                    first_name: str = "U") -> None:
        """Feed one inline-button callback (real callback handler)."""
        from aiogram.types import CallbackQuery
        target = self._outbound_message(message_id)
        self.update_id += 1
        callback = CallbackQuery(
            id=f"cb-{self.update_id}",
            from_user=User(id=int(user_id), is_bot=False,
                           first_name=first_name),
            chat_instance="sim", data=str(callback_data), message=target)
        await self.dispatcher.feed_update(
            self.bot, Update(update_id=self.update_id, callback_query=callback))

    def _outbound_message(self, message_id: int | None = None) -> Message | None:
        items = list(self.session.messages)
        if not items:
            return None
        if message_id is not None:
            for item in reversed(items):
                if int(item.get("message_id")) == int(message_id):
                    return self._as_message(item)
        return self._as_message(items[-1])

    def _as_message(self, item: Mapping) -> Message:
        return Message(
            message_id=int(item.get("message_id")),
            date=self._now_dt(),
            chat=Chat(id=int(item.get("chat_id")), type=self.session.chat_type,
                      title="Тестовая"),
            text=str(item.get("text") or ""),
            reply_markup=item.get("reply_markup"))

    def find_callback(self, *needles: str) -> tuple[int | None, str | None]:
        """Find an inline button whose callback data contains any needle."""
        for item in reversed(self.session.messages):
            markup = item.get("reply_markup")
            rows = getattr(markup, "inline_keyboard", None) or ()
            for row in rows:
                for button in row:
                    data = (getattr(button, "callback_data", None)
                            or getattr(button, "data", None))
                    if data and any(n in str(data) for n in needles):
                        return int(item.get("message_id")), str(data)
        # A preview card is often an edit of the checkout message.
        for item in reversed(self.session.edited_texts):
            markup = item.get("reply_markup")
            rows = getattr(markup, "inline_keyboard", None) or ()
            for row in rows:
                for button in row:
                    data = (getattr(button, "callback_data", None)
                            or getattr(button, "data", None))
                    if data and any(n in str(data) for n in needles):
                        return int(item.get("message_id")), str(data)
        return None, None

    def recent_texts(self, since: int = 0) -> list[str]:
        return [str(item.get("text") or "")
                for item in self.session.messages[since:]]

    # -- workers / time ---------------------------------------------------
    async def run_workers(self):
        shop = await self.sim.run_shop_worker()
        vote = await self.sim.run_vote_worker()
        return {"shop": shop, "vote": vote}

    def advance(self, seconds: int) -> None:
        self.sim.advance(seconds)

    async def wait_background(self, timeout: float = 90.0) -> int:
        """Wait for post-send memorize/queue tasks created by the real service.

        The bot's user-facing turn has already completed; this only lets the
        genuine background work (graph fact extraction) finish so telemetry is
        complete.  A timeout is a test-runner boundary, not a product limit.
        """
        import asyncio as _asyncio
        pending = [task for task in self._background if not task.done()]
        if not pending:
            return 0
        done, still = await _asyncio.wait(pending, timeout=float(timeout))
        for task in done:
            try:
                task.result()
            except Exception:      # noqa: BLE001
                pass
        return len(still)

    async def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        try:
            self.telemetry.detach()
        except Exception:      # noqa: BLE001
            pass
        try:
            from services import direct_chat_service as _dcs
            if self._restore_fire_and_forget is not None:
                _dcs.fire_and_forget = self._restore_fire_and_forget
        except Exception:      # noqa: BLE001
            pass
        try:
            await self.llm.close()
        except Exception:      # noqa: BLE001
            pass
        # Detach the semantic-only routers; ``shop_votes_router`` belongs to
        # the shared deterministic dispatcher and stays there.
        try:
            from handlers import direct_chat as _dc
            from handlers import shop_panel as _sp
            dispatcher = self.sim.dispatcher
            for router in (_dc.direct_chat_router, _sp.shop_panel_router):
                try:
                    if router in dispatcher.sub_routers:
                        dispatcher.sub_routers.remove(router)
                except Exception:      # noqa: BLE001
                    pass
                router._parent_router = None
            # The vote-result notification reuses the Direct Writer singleton.
            # Leaving the closed semantic service there would leak its model
            # into later deterministic runs.
            _dc.setup_direct_chat(None, None, None)
            _sp.setup_shop_panel(None)
        except Exception:      # noqa: BLE001
            pass
        await self.sim.close()


async def build_semantic_stack(
        tmp_path, *, participants: Sequence[VirtualParticipant] = (),
        buyer: int = DEFAULT_BUYER, owner_id: int | None = DEFAULT_OWNER,
        member_count: int | None = None, price: int = 0, seed: int = 0,
        now: datetime | None = None, llm=None,
        bot_username: str = "adminbot",
        settings_values: Mapping[str, Any] | None = None,
        aliases_json=None,
        star_balances: Mapping[int, int] | None = None,
        bot_star_balance: int = 0,
        strict: bool = True) -> SemanticStack:
    """Build the real semantic pipeline on the virtual Telegram stack.

    Reuses ``build_stack`` for the virtual session, clock, throwaway SQLite,
    real shop/vote/effect services and the run-log seam, then adds the real
    LLM client, ``MemoryManager``, ``AliasResolver``, ``ToolRouter``,
    ``ShopModerationIntake`` (real LLM target resolution), the real
    ``DirectChatService`` and the real routers on the same Dispatcher.

    ``strict=True`` (default) makes an unmodelled Telegram method raise
    ``UnsupportedTelegramMethod`` instead of silently succeeding: the
    semantic run may only claim effects the virtual environment actually
    models.
    """
    from services import chat_params
    from services import hot_config as hot
    from services.direct_chat_service import (
        DirectChatService,
        DirectChatThrottle,
    )
    from services.search_aggregator import SearchAggregator
    from services.shop_context import (
        BotVotePort,
        ShopContextProvider,
        StoreSlotPort,
    )
    from services.shop_moderation_intake import ShopModerationIntake
    from services.summary_aliases import AliasResolver
    from services.summary_memory import MemoryManager
    from services.tool_router import ToolDeps, ToolRouter
    from handlers import direct_chat as direct_handler
    from handlers import shop_panel as panel_handler
    from handlers import shop_service_cancel as cancel_handler
    from handlers import shop_votes as votes_handler

    # Isolated, deterministic config: no production hot cache / PG.
    hot.set_config_cache(None)
    chat_params.set_chat_params_cache(None)

    if llm is None:
        llm = _default_llm_client()

    people = list(participants)
    total = (member_count if member_count is not None
             else max(len(people) + 1, 4))
    sim = await build_stack(
        tmp_path, price=price, member_count=total, owner_id=owner_id,
        participants=people, seed=seed, now=now, strict=strict,
        settings_values=settings_values, moderation_llm=llm,
        star_balances=star_balances, bot_star_balance=bot_star_balance)

    await seed_identity_registry(sim, participants=people, buyer=buyer)

    # Real membership/slot/poll environment ports.  The production ACL role
    # cache requires PostgreSQL; membership itself is derived from the same
    # virtual Telegram GetChatMember the bot uses.
    sim.service.context_provider = ShopContextProvider(
        catalog=sim.catalog,
        access_port=VirtualMembershipAccess(sim.bot, owner_id=owner_id),
        slot_port=StoreSlotPort(sim.shop_store),
        vote_port=BotVotePort(sim.bot),
        effects=sim.effects,
        now_fn=lambda: datetime.fromtimestamp(
            int(sim.clock["now"]), tz=timezone.utc))

    aliases = AliasResolver(
        aliases_json if aliases_json is not None
        else hot.get("limits.summary_aliases", settings.SUMMARY_ALIASES))
    memory = MemoryManager(sim.db, llm, aliases=aliases)
    # The external embedding providers are unreachable from this environment.
    # The real MemoryManager FTS fallback is the memory path; do not run the
    # network probe (it would add minutes of dead-provider retries).
    memory._vec_available = False
    memory._vec_off_reason = "extension"

    router = ToolRouter(ToolDeps(
        search=SearchAggregator(), memory=memory, aliases=aliases,
        db=sim.db, llm=llm))

    # The paid TASK product compiles its typed plan with the same real planner
    # the production panel uses.  This is the *actual* model path: the natural
    # request text is the only input; no plan is injected.
    from services.shop_task_plan import build_llm_compiler

    async def _task_tools(chat_id):
        from services import tool_schemas as _tool_schemas
        return await _tool_schemas.active_tools_for_chat(
            int(chat_id), image_generation_enabled=False)

    async def _task_roster(chat_id):
        from services.addressee_resolution import build_roster
        return await build_roster(chat_id=int(chat_id), db=sim.db, bot=sim.bot)

    sim.service.set_task_planner(build_llm_compiler(
        llm, tools_provider=_task_tools, roster_provider=_task_roster))

    intake = ShopModerationIntake(
        store=sim.vote_store, service=sim.service, llm=llm,
        now_fn=lambda: sim.clock["now"], db=sim.db, aliases=aliases)
    votes_handler.setup_shop_votes(intake=intake, lifecycle=sim.lifecycle)
    panel_handler.setup_shop_panel(sim.service)

    service = DirectChatService(
        memory, sim.db, llm, aliases,
        throttle=DirectChatThrottle(
            hot.get("limits.chat_burst_limit", settings.CHAT_BURST_LIMIT),
            hot.get("limits.chat_cooldown_seconds",
                    settings.CHAT_COOLDOWN_SECONDS)),
        bot_id=BOT_ID, bot_username=bot_username,
        tool_router=router,
        pending_session=panel_handler.try_pending_session,
        service_request=cancel_handler.execute_service_request)
    direct_handler.setup_direct_chat(service, BOT_ID, bot_username)

    # Reuse the deterministic dispatcher (it already owns shop_votes_router)
    # and append the real incoming/panel routers.  Detach first so a previous
    # semantic stack in the same process cannot leave a stale parent/duplicate.
    dispatcher = sim.dispatcher
    for incoming_router in (direct_handler.direct_chat_router,
                            panel_handler.shop_panel_router):
        try:
            if incoming_router in dispatcher.sub_routers:
                dispatcher.sub_routers.remove(incoming_router)
        except Exception:      # noqa: BLE001
            pass
        incoming_router._parent_router = None
    dispatcher.include_router(direct_handler.direct_chat_router)
    dispatcher.include_router(panel_handler.shop_panel_router)

    telemetry = SemanticTelemetry(sim.run_log)
    inner_clients = [getattr(llm, attr, None)
                     for attr in ("_conversation", "_intake")]
    inner_clients = [client for client in inner_clients
                     if client is not None and hasattr(client, "_post")]
    if inner_clients:
        for client in inner_clients:
            telemetry.wrap_llm(client)
    else:
        telemetry.wrap_llm(llm)
    telemetry.wrap_router(router)
    telemetry.wrap_l1(service)
    telemetry.wrap_intake(intake)
    try:
        from services import shop_moderation_intent as _moderation_intent
        telemetry.wrap_intake_parser(_moderation_intent)
    except Exception:      # noqa: BLE001 - parser telemetry is optional
        pass
    try:
        from services import current_state as _current_state
        telemetry.wrap_current_state(_current_state)
    except Exception:      # noqa: BLE001
        pass
    telemetry.wrap_lifecycle(sim.lifecycle)

    stack = SemanticStack(
        sim=sim, llm=llm, memory=memory, aliases=aliases,
        tool_router=router, direct_service=service, intake=intake,
        dispatcher=dispatcher, bot_username=bot_username,
        telemetry=telemetry, strict=bool(strict))

    # Track genuine fire-and-forget post-send work so a run can wait for the
    # telemetry to settle without changing when/whether the service schedules
    # it.  The product call itself is unchanged.
    try:
        from services import direct_chat_service as _dcs
        original = _dcs.fire_and_forget
        stack._restore_fire_and_forget = original

        def _tracked(coro, tag):
            async def _guarded():
                try:
                    await coro
                except Exception:      # noqa: BLE001
                    pass
            import asyncio as _asyncio
            task = _asyncio.get_running_loop().create_task(_guarded())
            stack._background.append(task)

        _dcs.fire_and_forget = _tracked
    except Exception:      # noqa: BLE001 - tracking is observability only
        stack._restore_fire_and_forget = None

    return stack
