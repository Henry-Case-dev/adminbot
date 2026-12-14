"""Virtual Telegram environment layered on the current simulation harness.

``tests/support/vote_simulation.py`` is authoritative for the product stack on
2.58.344: it owns the real Dispatcher/service graph and the commercial seams
used by the shop acceptance suite.  This module adds the *virtual Telegram*
state, clock and run log used by the virtual-stand suites without rewriting or
replacing that harness.

Only Telegram's side is modelled here: configured participants, membership
state, messages, polls, pins and the controlled clock.  Product code,
handlers, stores, lifecycle, payments and effects stay real, exactly as in
``vote_simulation``.
"""
from __future__ import annotations

import random
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from aiogram.types import (
    Chat,
    ChatMemberAdministrator,
    ChatMemberBanned,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberOwner,
    ChatMemberRestricted,
    ChatPermissions,
    Message,
    Poll,
    PollAnswer,
    PollOption,
    PreCheckoutQuery,
    StarAmount,
    StarTransaction,
    StarTransactions,
    SuccessfulPayment,
    TransactionPartnerOther,
    TransactionPartnerUser,
    User,
)

from tests.support import vote_simulation as _base
from tests.support.grant_clock import install_grant_clock as _install_grant_clock

BOT_ID = _base.BOT_ID
BOT_TOKEN = _base.BOT_TOKEN
SECRET = _base.SECRET
DEFAULT_CHAT = _base.DEFAULT_CHAT
DEFAULT_BUYER = _base.DEFAULT_BUYER
DEFAULT_OWNER = _base.DEFAULT_OWNER
DEFAULT_TARGET = _base.DEFAULT_TARGET
TestPersonaPort = _base.TestPersonaPort
VoteSimStack = _base.VoteSimStack
latest_vote = _base.latest_vote
moderation_target = _base.moderation_target
outbox_refunds = _base.outbox_refunds
personality_target = _base.personality_target

#: Formal role vocabulary for configured virtual participants.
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
    genuinely has no username.  Names may repeat: Telegram identities are user
    ids, not display names.  ``nickname`` is an optional test-only display
    alias, never sent as a Telegram field.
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
        return self.nickname or self.first_name or f"U{self.user_id}"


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
    """Deterministically compose ``count`` non-bot participants."""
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
        if index % 5 == 4:
            username: str | None = None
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


class VirtualTelegramSession(_base.FakeTelegramSession):
    """The current session plus mutable virtual chat state and a virtual clock."""

    def __init__(self, *, chat_id: int, owner_id: int | None,
                 member_count: int, members: Mapping[int, str] | None = None,
                 chat_type: str = "supergroup",
                 bot_can_restrict: bool = True,
                 bot_can_delete: bool = True,
                 participants: Sequence[VirtualParticipant] = (),
                 seed: int = 0,
                 clock: dict[str, int] | None = None,
                 strict: bool = True,
                 initial_star_balances: Mapping[int, int] | None = None,
                 bot_star_balance: int = 0) -> None:
        super().__init__(
            chat_id=chat_id, owner_id=owner_id, member_count=member_count,
            members=members, chat_type=chat_type,
            bot_can_restrict=bot_can_restrict,
            bot_can_delete=bot_can_delete)
        self.clock = (clock if clock is not None
                      else {"now": int(datetime.now(timezone.utc).timestamp())})
        self.random = random.Random(int(seed))
        self.people: dict[int, VirtualParticipant] = {
            int(participant.user_id): participant
            for participant in participants}
        self.member_states: dict[int, VirtualMemberState] = {}
        # The strict flag is kept for scenario readability; unknown Bot API
        # methods always raise now.  There is no lenient mode that could hand
        # a real product path an invented success.
        self.strict = bool(strict)
        self.event_sink = None
        self.bot_admins.update(
            int(participant.user_id) for participant in participants
            if participant.role == "bot")
        # -- independent virtual Stars economy (Telegram side only) ---------
        self.star_balances: dict[int, int] = {
            int(user_id): int(balance)
            for user_id, balance in (initial_star_balances or {}).items()}
        self.bot_star_balance = int(bot_star_balance)
        self.star_invoices: dict[str, dict[str, Any]] = {}
        self.precheckout_invoices: dict[str, str] = {}
        self.star_payments: dict[str, dict[str, Any]] = {}
        self.star_refunds: dict[str, dict[str, Any]] = {}
        self.star_history: list[dict[str, Any]] = []
        self.payment_updates: dict[str, Message] = {}
        self.refund_lost_response = False
        self._star_tx_seq = 0
        self._precheckout_seq = 0
        #: Bot API ``sendChatAction`` calls (the real ``typing_active`` seam).
        self.chat_actions: list[dict[str, Any]] = []

    # -- external truth helpers -------------------------------------------
    def _emit(self, kind: str, **data: Any) -> None:
        sink = self.event_sink
        if sink is not None:
            sink(kind, {"at": int(self.clock["now"]), **data})

    # -- independent virtual Stars economy --------------------------------
    def star_balance(self, user_id: int) -> int:
        """Buyer's virtual Stars balance; never the product ledger."""
        return int(self.star_balances.get(int(user_id), 0))

    def set_star_balance(self, user_id: int, balance: int) -> None:
        self.star_balances[int(user_id)] = int(balance)

    def _next_star_transaction_id(self) -> str:
        self._star_tx_seq += 1
        return f"tgstar-{self._star_tx_seq:06d}"

    def user(self, user_id: int) -> User:
        """Real aiogram User for a configured virtual participant."""
        participant = self._person(int(user_id))
        return User(id=int(user_id), is_bot=bool(participant.is_bot),
                    first_name=(participant.first_name
                                or f"U{int(user_id)}"),
                    last_name=participant.last_name or None,
                    username=participant.username)

    def _bot_user(self) -> User:
        return User(id=int(BOT_ID), is_bot=True, first_name="Adminbot",
                    username="adminbot")

    def star_transactions(
            self, offset: int | None = None,
            limit: int | None = None) -> StarTransactions:
        """External transaction history for ``getStarTransactions``.

        The list is the virtual economy's own journal (charges/refunds created
        by the simulated Bot API), not a copy of Adminbot's financial ledger.
        Newest first, like Telegram.
        """
        ordered = sorted(self.star_history,
                         key=lambda item: int(item["seq"]), reverse=True)
        start = max(0, int(offset or 0))
        size = max(1, min(int(limit or 100), 100))
        page = ordered[start:start + size]
        return StarTransactions(
            transactions=[self._star_transaction(item) for item in page])

    def _star_transaction(self, item: Mapping[str, Any]) -> StarTransaction:
        moment = datetime.fromtimestamp(int(item["at"]), tz=timezone.utc)
        if int(item["amount"]) < 0:
            # Refund: the receiver is the real payer; source is intentionally
            # "other" so reconciliation attributes the row to that buyer.
            return StarTransaction(
                id=str(item["id"]), amount=int(item["amount"]), date=moment,
                source=TransactionPartnerOther(),
                receiver=TransactionPartnerUser(
                    transaction_type="refund", user=self.user(item["user_id"])))
        return StarTransaction(
            id=str(item["id"]), amount=int(item["amount"]), date=moment,
            source=TransactionPartnerUser(
                transaction_type="invoice_payment",
                user=self.user(item["user_id"]),
                invoice_payload=item.get("invoice_payload")),
            receiver=TransactionPartnerUser(
                transaction_type="invoice_payment", user=self._bot_user()))

    def _star_event(self, kind: str, **data: Any) -> None:
        self._emit(kind, **data)

    def record_star_payment(self, *, user_id: int, amount_xtr: int,
                            invoice_payload: str) -> str:
        """Perform the virtual debit and return an independent charge id."""
        amount = int(amount_xtr)
        if amount <= 0:
            raise ValueError("a virtual Stars payment must be positive")
        user_id = int(user_id)
        if self.star_balance(user_id) < amount:
            raise ValueError("insufficient virtual Stars balance")
        self.star_balances[user_id] = self.star_balance(user_id) - amount
        self.bot_star_balance += amount
        charge_id = self._next_star_transaction_id()
        self.star_payments[charge_id] = {
            "charge_id": charge_id,
            "user_id": user_id,
            "amount_xtr": amount,
            "invoice_payload": str(invoice_payload),
            "refunded": False,
            "refund_id": None,
            "at": int(self.clock["now"]),
        }
        self.star_history.append({
            "seq": len(self.star_history) + 1,
            "id": charge_id,
            "amount": amount,
            "user_id": user_id,
            "invoice_payload": str(invoice_payload),
            "kind": "payment",
            "at": int(self.clock["now"]),
        })
        invoice = self.star_invoices.get(str(invoice_payload))
        if invoice is not None:
            invoice["status"] = "paid"
            invoice["charge_id"] = charge_id
        self._star_event(
            "star_payment",
            user_id=user_id, amount_xtr=amount, transaction_id=charge_id,
            invoice_payload=str(invoice_payload),
            buyer_balance=self.star_balance(user_id),
            bot_balance=int(self.bot_star_balance))
        return charge_id

    def refuse_star_payment(self, reason: str, *, user_id: int,
                            amount_xtr: int, invoice_payload: str) -> None:
        self._star_event(
            "star_payment_failed",
            reason=str(reason), user_id=int(user_id),
            amount_xtr=int(amount_xtr),
            invoice_payload=str(invoice_payload),
            buyer_balance=self.star_balance(user_id),
            bot_balance=int(self.bot_star_balance))

    def make_successful_payment_message(self, *, user_id: int,
                                        amount_xtr: int, invoice_payload: str,
                                        charge_id: str) -> Message:
        payment = SuccessfulPayment(
            currency="XTR", total_amount=int(amount_xtr),
            invoice_payload=str(invoice_payload),
            telegram_payment_charge_id=str(charge_id),
            provider_payment_charge_id=f"provider-{charge_id}")
        return Message(
            message_id=self._next_id(), date=self._now_dt(),
            chat=Chat(id=int(self.chat_id), type=self.chat_type),
            from_user=self.user(user_id), successful_payment=payment)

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
            "polls": [self.poll_snapshot(poll_id) for poll_id in self.polls],
            "pinned": [[int(cid), int(mid)] for cid, mid in self.pinned],
            "logs": {
                "restricted": list(self.restricted),
                "banned": list(self.banned),
                "unbanned": list(self.unbanned),
                "deleted": [list(item) for item in self.deleted],
                "unpins": list(self.unpins),
            },
            "stars": {
                "virtual": True,
                "balances": {str(uid): int(balance) for uid, balance
                             in sorted(self.star_balances.items())},
                "bot_balance": int(self.bot_star_balance),
                "invoices": [dict(item) for item
                             in self.star_invoices.values()],
                "payments": [dict(item) for item
                             in self.star_payments.values()],
                "refunds": [dict(item) for item
                            in self.star_refunds.values()],
                "history": [dict(item) for item in self.star_history],
            },
        }

    def apply_answer(self, poll_id: str, user_id: int,
                     option_ids: tuple[int, ...]) -> bool:
        poll = self.polls[poll_id]
        if poll.get("is_closed"):
            return False
        if not option_ids:
            poll["ballots"].pop(int(user_id), None)
        else:
            poll["ballots"][int(user_id)] = tuple(int(o) for o in option_ids)
        self._emit("ballot", poll_id=poll_id, user_id=int(user_id),
                   options=[int(o) for o in option_ids],
                   retracted=not bool(option_ids))
        return True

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
        return replace(self._state_for(int(user_id)))

    def set_member_status(self, user_id: int, role_or_status: str,
                          *, until_date: int = 0,
                          permissions: Mapping[str, bool] | None = None
                          ) -> VirtualMemberState:
        """Scenario-side membership change (join/leave/return/manual state)."""
        status = _ROLE_TO_STATUS.get(str(role_or_status), str(role_or_status))
        if status not in ("member", "administrator", "creator", "restricted",
                          "kicked", "left"):
            raise ValueError(f"unknown member status: {role_or_status!r}")
        participant = self._person(int(user_id))
        state = VirtualMemberState(
            user_id=int(user_id), status=status,
            is_member=status in _MEMBER_STATUSES,
            until_date=int(until_date),
            permissions=dict(permissions or {}),
            first_name=participant.first_name or f"U{int(user_id)}",
            last_name=participant.last_name,
            username=participant.username,
            is_bot=participant.is_bot,
            prior_status=("member" if status in ("kicked", "left")
                          else status))
        self.member_states[int(user_id)] = state
        return replace(state)

    def set_username(self, user_id: int, username: str | None) -> None:
        participant = self._person(int(user_id))
        self.people[int(user_id)] = replace(participant, username=username)
        state = self.member_states.get(int(user_id))
        if state is not None:
            state.username = username

    def advance_to(self, epoch: int) -> None:
        """Move the virtual clock and process due Telegram-side events."""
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

    # -- Telegram methods with virtual state ------------------------------
    async def make_request(self, bot, method, timeout=None):
        name = type(method).__name__
        handler = getattr(self, f"_virtual_{name}", None)
        if handler is not None:
            return await handler(bot, method)
        unsupported_before = len(self.unsupported)
        try:
            return await super().make_request(bot, method, timeout)
        except AssertionError:
            # Only the base class's explicit "unknown method" branch may be
            # translated.  A different AssertionError is a real bug and keeps
            # its traceback.  Unknown operations never receive a fake success
            # (owner input 2026-12-09 §2/§4; Law 12 §5.2).
            if len(self.unsupported) > unsupported_before:
                raise UnsupportedTelegramMethod(
                    f"FakeTelegramSession does not model {name}") from None
            raise

    # -- virtual Stars Bot API --------------------------------------------
    def _register_invoice(self, method, *, kind: str) -> dict[str, Any]:
        prices = getattr(method, "prices", None) or ()
        amount = int(sum(int(getattr(price, "amount", 0) or 0)
                         for price in prices))
        payload = str(method.payload)
        invoice = {
            "invoice_id": f"inv-{len(self.star_invoices) + 1}",
            "payload": payload,
            "amount_xtr": amount,
            "currency": str(getattr(method, "currency", "") or ""),
            "title": str(getattr(method, "title", "") or ""),
            "description": str(getattr(method, "description", "") or ""),
            "kind": str(kind),
            "status": "pending",
            "created_at": int(self.clock["now"]),
        }
        self.star_invoices[payload] = invoice
        return invoice

    async def _virtual_SendInvoice(self, bot, method):
        message = await super().make_request(bot, method)
        invoice = self._register_invoice(method, kind="message")
        self._emit("invoice_sent", invoice_id=invoice["invoice_id"],
                   message_id=message.message_id,
                   amount_xtr=invoice["amount_xtr"],
                   currency=invoice["currency"],
                   invoice_payload=invoice["payload"],
                   title=invoice["title"])
        return message

    async def _virtual_CreateInvoiceLink(self, bot, method):
        link = await super().make_request(bot, method)
        invoice = self._register_invoice(method, kind="link")
        self._emit("invoice_link_created", invoice_id=invoice["invoice_id"],
                   amount_xtr=invoice["amount_xtr"],
                   currency=invoice["currency"],
                   invoice_payload=invoice["payload"],
                   title=invoice["title"])
        return link

    async def _virtual_AnswerPreCheckoutQuery(self, bot, method):
        query_id = str(method.pre_checkout_query_id)
        payload = self.precheckout_invoices.get(query_id)
        answer = {
            "pre_checkout_query_id": query_id,
            "ok": bool(method.ok),
            "error_message": getattr(method, "error_message", None),
            "invoice_payload": payload,
        }
        self.precheckout_answers.append(answer)
        self._emit("precheckout_answered", query_id=query_id,
                   ok=bool(method.ok), invoice_payload=payload,
                   error_message=answer["error_message"])
        return True

    async def _virtual_RefundStarPayment(self, bot, method):
        charge_id = str(method.telegram_payment_charge_id)
        user_id = int(method.user_id)
        if self.refund_raises:
            raise RuntimeError("simulated Telegram refund failure")
        payment = self.star_payments.get(charge_id)
        if payment is None:
            raise RuntimeError(f"unknown Telegram payment charge {charge_id!r}")
        if int(payment["user_id"]) != user_id:
            raise RuntimeError("refund payer does not match the payment")
        if payment.get("refunded"):
            raise RuntimeError("Telegram payment is already refunded")
        amount = int(payment["amount_xtr"])
        refund_id = self._next_star_transaction_id()
        self.star_balances[user_id] = self.star_balance(user_id) + amount
        self.bot_star_balance -= amount
        payment["refunded"] = True
        payment["refund_id"] = refund_id
        self.star_refunds[charge_id] = {
            "transaction_id": refund_id,
            "charge_id": charge_id,
            "refund_of": charge_id,
            "amount_xtr": amount,
            "user_id": user_id,
            "at": int(self.clock["now"]),
        }
        self.star_history.append({
            "seq": len(self.star_history) + 1,
            "id": refund_id,
            "amount": -amount,
            "user_id": user_id,
            "invoice_payload": payment.get("invoice_payload"),
            "kind": "refund",
            "refund_of": charge_id,
            "at": int(self.clock["now"]),
        })
        # Keep the historical base list shape (commercial tests read it) and
        # add the external linkage fields for the virtual economy.
        self.refunds.append({
            "user_id": user_id,
            "charge_id": charge_id,
            "transaction_id": refund_id,
            "amount_xtr": amount,
        })
        self._emit("star_refund",
                   user_id=user_id, amount_xtr=amount, charge_id=charge_id,
                   transaction_id=refund_id,
                   buyer_balance=self.star_balance(user_id),
                   bot_balance=int(self.bot_star_balance))
        if self.refund_lost_response:
            # The refund really happened, but the bot never sees the answer.
            raise RuntimeError("simulated lost refund response")
        return True

    async def _virtual_GetStarTransactions(self, bot, method):
        return self.star_transactions(offset=getattr(method, "offset", None),
                                      limit=getattr(method, "limit", None))

    async def _virtual_GetMyStarBalance(self, bot, method):
        return StarAmount(amount=int(self.bot_star_balance))

    async def _virtual_SendPoll(self, bot, method):
        message = await super().make_request(bot, method)
        poll_id = self.poll_by_message[message.message_id]
        poll = self.polls[poll_id]
        open_period = getattr(method, "open_period", None)
        closes_at = (int(self.clock["now"]) + int(open_period)
                     if open_period else 0)
        poll.update({
            "poll_id": poll_id,
            "open_period": int(open_period) if open_period else 0,
            "closes_at": closes_at,
            "is_closed": False,
            "closed_at": 0,
            "deleted": False,
        })
        self._emit("poll_created", poll_id=poll_id,
                   message_id=message.message_id,
                   chat_id=int(method.chat_id),
                   question=str(method.question),
                   options=list(poll["options"]),
                   open_period=(int(open_period) if open_period else 0),
                   closes_at=closes_at)
        return message

    async def _virtual_StopPoll(self, bot, method):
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

    async def _virtual_SendChatAction(self, bot, method):
        """Model the real Bot API call behind ``typing_active``.

        The indicator is transport-only: it changes no product state, but a
        real Dispatcher reply path legitimately emits it.  Recording the call
        keeps strict mode honest instead of letting it fail or faking an
        unrelated success.
        """
        entry = {
            "chat_id": int(method.chat_id),
            "action": str(getattr(method, "action", "") or ""),
            "at": int(self.clock["now"]),
        }
        self.chat_actions.append(entry)
        self._emit("chat_action", **entry)
        return True

    async def _virtual_SendMessage(self, bot, method):
        message = await super().make_request(bot, method)
        reply_to = getattr(method, "reply_to_message_id", None)
        stored = next((item for item in reversed(self.messages)
                       if item.get("message_id") == message.message_id), None)
        if stored is not None:
            stored["reply_to_message_id"] = (int(reply_to) if reply_to
                                             else None)
        self._emit("message_sent", chat_id=int(method.chat_id),
                   message_id=message.message_id,
                   text=str(getattr(method, "text", "") or ""),
                   reply_to_message_id=(int(reply_to) if reply_to else None))
        return message

    async def _virtual_DeleteMessage(self, bot, method):
        chat_id = int(method.chat_id)
        message_id = int(method.message_id)
        self.deleted.append((chat_id, message_id))
        self._remove_message(chat_id, message_id)
        self._emit("message_deleted", chat_id=chat_id,
                   message_id=message_id)
        return True

    async def _virtual_PinChatMessage(self, bot, method):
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
        self._emit("message_pinned", chat_id=chat_id, message_id=message_id)
        return True

    async def _virtual_UnpinChatMessage(self, bot, method):
        chat_id = int(method.chat_id)
        message_id = getattr(method, "message_id", None)
        self.unpins.append({"chat_id": chat_id, "message_id": message_id})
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

    async def _virtual_GetChat(self, bot, method):
        """Chat with the default send permissions Telegram really returns.

        A normal supergroup has default ``ChatPermissions``; the production
        moderation classifier reads them as the baseline for an ordinary
        member (``ChatMemberMember`` carries no per-member send flags).
        Returning a bare ``Chat`` would make the product honestly refuse with
        ``permissions_unverified`` — a modelling gap, not a product decision.
        """
        return Chat(
            id=int(method.chat_id), type=self.chat_type, title="Тестовая",
            permissions=ChatPermissions(
                can_send_messages=True,
                can_send_audios=True,
                can_send_documents=True,
                can_send_photos=True,
                can_send_videos=True,
                can_send_video_notes=True,
                can_send_voice_notes=True,
                can_send_polls=True,
                can_send_other_messages=True,
                can_add_web_page_previews=True,
                can_react_to_messages=True,
                can_change_info=False,
                can_invite_users=True,
                can_pin_messages=False,
                can_manage_topics=False,
            ),
        )

    async def _virtual_GetChatAdministrators(self, bot, method):
        members = []
        seen: set[int] = set()
        if self.owner_id is not None:
            members.append(self._member(int(self.owner_id)))
            seen.add(int(self.owner_id))
        for participant in self.people.values():
            if participant.user_id in seen:
                continue
            if participant.is_bot and not getattr(method, "return_bots", False):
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

    async def _virtual_GetChatMember(self, bot, method):
        user_id = int(method.user_id)
        if user_id in self.fail_membership_for:
            raise RuntimeError("telegram membership unavailable")
        if user_id == int(bot.id):
            return ChatMemberAdministrator(
                user=User(id=user_id, is_bot=True, first_name="Adminbot"),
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

    async def _virtual_RestrictChatMember(self, bot, method):
        user_id = int(method.user_id)
        until_date = int(getattr(method, "until_date", 0) or 0)
        permissions = self._permission_map(getattr(method, "permissions", None))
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

    async def _virtual_BanChatMember(self, bot, method):
        if self.ban_raises:
            raise RuntimeError("simulated Telegram ban failure")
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

    async def _virtual_UnbanChatMember(self, bot, method):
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

    # -- virtual member state ---------------------------------------------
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

    def _member(self, user_id: int, *, status: str | None = None,
                is_bot: bool | None = None):
        state = self._state_for(int(user_id))
        if status is not None:
            state = replace(state, status="creator" if status == "owner"
                            else status,
                            is_member=status in _MEMBER_STATUSES)
        is_bot = state.is_bot if is_bot is None else bool(is_bot)
        user = User(id=int(user_id), is_bot=bool(is_bot),
                    first_name=state.first_name or f"U{int(user_id)}",
                    username=state.username)
        current = state.status
        if current in ("creator", "owner"):
            return ChatMemberOwner(user=user, is_anonymous=False)
        if current == "administrator":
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
        if current == "restricted":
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
        if current in ("kicked", "banned"):
            return ChatMemberBanned(user=user,
                                    until_date=int(state.until_date))
        if current == "left":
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

    def _now_dt(self) -> datetime:
        return datetime.fromtimestamp(int(self.clock["now"]),
                                      tz=timezone.utc)


#: The restored suites refer to the same session name as the base harness.
FakeTelegramSession = VirtualTelegramSession


# -- stack adapter -----------------------------------------------------------
def _virtual_now(clock: Mapping[str, int]):
    return lambda: datetime.fromtimestamp(int(clock["now"]),
                                          tz=timezone.utc)


def _bind_virtual_clock(stack: VoteSimStack, clock: dict[str, int]) -> None:
    """Point every timing seam at the one virtual clock.

    The base harness creates its services with a fixed ``now`` and a copied
    clock on restart.  The virtual stand needs all lifecycle/store/worker
    reads to follow ``advance()``; this rebinding happens in test support only.
    """
    _install_grant_clock(clock)
    virtual_now = _virtual_now(clock)
    stack.clock = clock
    stack.now = virtual_now()
    for target, attribute in (
            (stack.vote_store, "_now"),
            (stack.lifecycle, "_now"),
            (stack.vote_worker, "_now"),
            (stack.orders, "_now_fn"),
            (stack.worker, "_now_fn"),
            (stack.service, "_now_fn")):
        setattr(target, attribute,
                (lambda: int(clock["now"])) if attribute == "_now"
                else virtual_now)
    provider = getattr(stack.service, "context_provider", None)
    if provider is not None:
        provider._now_fn = virtual_now

    def advance(seconds: int) -> None:
        stack.session.advance_to(int(clock["now"]) + int(seconds))
        stack.now = virtual_now()

    async def cast(vote_id: str, user_id: int, option: int | None,
                   *, stale: bool = False) -> None:
        vote = stack.vote_store.get(vote_id)
        assert vote is not None and vote.poll_id, "vote has no poll"
        options = () if option is None else (int(option),)
        if not stale:
            stack.session.apply_answer(vote.poll_id, int(user_id), options)
        await stack.feed(poll_answer=PollAnswer(
            poll_id=vote.poll_id,
            option_ids=list(options),
            option_persistent_ids=[str(o) for o in options],
            user=User(id=int(user_id), is_bot=False,
                      first_name=f"U{int(user_id)}")))

    stack.advance = advance          # type: ignore[method-assign]
    stack.cast = cast                # type: ignore[method-assign]


_SHOP_ROUTER_ATTACHED = False


def _ensure_shop_router(dispatcher) -> None:
    """Attach the real shop router once per process.

    ``shop_votes_router`` stays the first router; the payment handlers added by
    this router are the ones an actual pre-checkout/successful_payment Update
    reaches.  The router object is a module singleton, so it can only be
    attached to one dispatcher in a process.
    """
    global _SHOP_ROUTER_ATTACHED
    if _SHOP_ROUTER_ATTACHED:
        return
    from handlers.shop import shop_router
    try:
        dispatcher.include_router(shop_router)
    except RuntimeError:
        # Already attached (e.g. another harness imported this module first).
        pass
    _SHOP_ROUTER_ATTACHED = True


def _wire_shop_surface(stack: VoteSimStack) -> None:
    """Real shop handlers + router for the Update-driven payment cycle."""
    from handlers import shop as shop_handler
    shop_handler.setup_shop(stack.service)
    _ensure_shop_router(stack.dispatcher)
    original_close = stack.close

    async def close() -> None:
        shop_handler.setup_shop(None)
        await original_close()

    stack.close = close          # type: ignore[method-assign]


async def build_stack(
        tmp_path, *, price: int = 0, member_count: int = 6,
        members: Mapping[int, str] | None = None,
        owner_id: int | None = DEFAULT_OWNER,
        chat_type: str = "supergroup", bot_can_restrict: bool = True,
        bot_can_delete: bool = True, persona: Any | None = None,
        policy_resolver: Any = None, catalog: Any | None = None,
        access_port: Any = None, now: datetime | None = None,
        outcome_notifier: Any = None,
        participants: Sequence[VirtualParticipant] = (),
        seed: int = 0, strict: bool = True,
        initial_star_balances: Mapping[int, int] | None = None,
        bot_star_balance: int = 0,
        existing: VoteSimStack | None = None) -> VoteSimStack:
    """Build the real product graph with the virtual Telegram session."""
    if existing is not None:
        clock = existing.clock
        # r5 handoff fix: the virtual stand's restart branch used to drop the
        # caller's customized catalog, so _base.build_stack fell back to its
        # default commercial catalog.  Forward the same catalog (or the
        # existing stack's catalog) so prices/tiers/terms survive object
        # reconstruction.
        stack = await _base.build_stack(
            None, existing=existing,
            catalog=(catalog if catalog is not None else existing.catalog),
            outcome_notifier=(outcome_notifier
                              if outcome_notifier is not None
                              else existing.outcome_notifier))
    else:
        stack = await _base.build_stack(
            tmp_path, price=price, member_count=member_count,
            members=members, owner_id=owner_id, chat_type=chat_type,
            bot_can_restrict=bot_can_restrict,
            bot_can_delete=bot_can_delete, persona=persona,
            policy_resolver=policy_resolver, catalog=catalog,
            access_port=access_port, now=now,
            outcome_notifier=outcome_notifier)
        clock = stack.clock
        session = VirtualTelegramSession(
            chat_id=stack.session.chat_id, owner_id=stack.session.owner_id,
            member_count=stack.session.member_count,
            members=stack.session.members,
            chat_type=stack.session.chat_type,
            bot_can_restrict=stack.session.bot_can_restrict,
            bot_can_delete=stack.session.bot_can_delete,
            participants=participants, seed=seed, clock=clock,
            strict=strict,
            initial_star_balances=initial_star_balances,
            bot_star_balance=bot_star_balance)
        stack.session = session
        stack.bot.session = session
    _bind_virtual_clock(stack, clock)
    _wire_shop_surface(stack)
    return stack


async def purchase(stack: VoteSimStack, product, *, buyer: int = DEFAULT_BUYER,
                   price: int, duration_seconds: int | None = None,
                   target: Mapping[str, Any] | None = None,
                   vote_policy: Mapping[str, Any] | None = None):
    """Real checkout, plus the product-side fact in the run log."""
    order = await _base.purchase(
        stack, product, buyer=buyer, price=price,
        duration_seconds=duration_seconds, target=target,
        vote_policy=vote_policy)
    run_log = getattr(stack, "run_log", None)
    if run_log is not None:
        run_log.event(
            "shop_order_created", source="product_db",
            order_id=str(order.order_id),
            product=getattr(product, "value", str(product)),
            buyer=int(buyer), price=int(price),
            duration_seconds=duration_seconds,
            status=str(getattr(order.status, "value", order.status)))
    return order


def _invoice_payload(invoice: Any) -> str:
    if isinstance(invoice, Mapping):
        payload = invoice.get("payload") or invoice.get("invoice_payload")
    else:
        payload = getattr(invoice, "payload", None)
    if not payload:
        raise ValueError("invoice has no payload")
    return str(payload)


def _invoice_amount(stack: VoteSimStack, invoice: Any) -> int:
    if isinstance(invoice, Mapping):
        amount = invoice.get("amount_xtr", invoice.get("amount"))
    else:
        amount = getattr(invoice, "amount_xtr", None)
    if amount is None:
        registered = stack.session.star_invoices.get(_invoice_payload(invoice))
        if registered is None:
            raise ValueError("invoice amount is unknown")
        amount = registered["amount_xtr"]
    return int(amount)


async def pay_virtual_invoice(
        stack: VoteSimStack, invoice: Any, *,
        buyer: int = DEFAULT_BUYER, cancel: bool = False) -> dict[str, Any]:
    """Drive one real pre-checkout + successful_payment Telegram cycle.

    1. a real ``PreCheckoutQuery`` Update reaches the real Dispatcher/shop
       pre-checkout handler and the real service answers through
       ``AnswerPreCheckoutQuery``;
    2. the virtual buyer is debited only when that answer is positive and the
       balance covers the invoice;
    3. a normal ``Message.successful_payment`` Update (independent charge id)
       reaches the real ``shop_successful_payment`` handler.

    A positive pre-checkout alone never debits or authorizes execution.
    """
    session = stack.session
    payload = _invoice_payload(invoice)
    amount = _invoice_amount(stack, invoice)
    session._precheckout_seq += 1
    query_id = f"pcq-{session._precheckout_seq}"
    session.precheckout_invoices[query_id] = payload
    query = PreCheckoutQuery(
        id=query_id, from_user=session.user(buyer), currency="XTR",
        total_amount=amount, invoice_payload=payload)
    await stack.feed(pre_checkout_query=query)
    answers = [answer for answer in session.precheckout_answers
               if answer.get("pre_checkout_query_id") == query_id]
    if not answers:
        raise AssertionError("the product did not answer the pre-checkout")
    answer = answers[-1]
    result: dict[str, Any] = {
        "invoice_payload": payload,
        "amount_xtr": amount,
        "pre_checkout_ok": bool(answer["ok"]),
        "paid": False,
    }
    if not answer["ok"]:
        result["reason"] = "pre_checkout_rejected"
        session.refuse_star_payment(
            "pre_checkout_rejected", user_id=buyer, amount_xtr=amount,
            invoice_payload=payload)
        return result
    if cancel:
        result["reason"] = "canceled_before_payment"
        session.refuse_star_payment(
            "canceled_before_payment", user_id=buyer, amount_xtr=amount,
            invoice_payload=payload)
        return result
    if session.star_balance(buyer) < amount:
        result["reason"] = "insufficient_balance"
        session.refuse_star_payment(
            "insufficient_balance", user_id=buyer, amount_xtr=amount,
            invoice_payload=payload)
        return result
    charge_id = session.record_star_payment(
        user_id=buyer, amount_xtr=amount, invoice_payload=payload)
    message = session.make_successful_payment_message(
        user_id=buyer, amount_xtr=amount, invoice_payload=payload,
        charge_id=charge_id)
    session.payment_updates[charge_id] = message
    await stack.feed(message=message)
    result.update({
        "paid": True,
        "charge_id": charge_id,
        "transaction_id": charge_id,
        "buyer_balance": session.star_balance(buyer),
        "bot_balance": int(session.bot_star_balance),
    })
    return result


async def redeliver_successful_payment(stack: VoteSimStack,
                                      charge_id: str) -> None:
    """Deliver the exact same payment event again (no external debit)."""
    message = stack.session.payment_updates[str(charge_id)]
    await stack.feed(message=message)


async def purchase_and_pay(
        stack: VoteSimStack, product, *, buyer: int = DEFAULT_BUYER,
        price: int, duration_seconds: int | None = None,
        target: Mapping[str, Any] | None = None,
        vote_policy: Mapping[str, Any] | None = None):
    """Real checkout plus the full virtual Telegram payment cycle.

    Returns ``(order, payment)``; ``payment["paid"]`` is ``True`` only after the
    product itself accepted a real ``successful_payment`` Update.
    """
    result = await stack.service.start_purchase(
        product, user_id=int(buyer), chat_id=DEFAULT_CHAT,
        duration_seconds=duration_seconds, target=target,
        vote_policy=vote_policy, now=stack.now)
    order = result.order
    run_log = getattr(stack, "run_log", None)
    if run_log is not None:
        run_log.event(
            "shop_order_created", source="product_db",
            order_id=str(order.order_id),
            product=getattr(product, "value", str(product)),
            buyer=int(buyer), price=int(price),
            duration_seconds=duration_seconds,
            status=str(getattr(order.status, "value", order.status)))
    payment: dict[str, Any] = {"paid": False, "reason": "free_or_no_invoice"}
    if price > 0:
        if result.invoice is None:
            raise AssertionError("paid checkout produced no invoice")
        payment = await pay_virtual_invoice(
            stack, result.invoice, buyer=int(buyer))
        if not payment["paid"]:
            raise AssertionError(
                f"virtual payment did not complete: {payment.get('reason')}")
    stack.purchases.append(order)
    return order, payment


async def publish_via_worker(stack: VoteSimStack):
    """Run the real shop executor and record its result."""
    results = await _base.publish_via_worker(stack)
    run_log = getattr(stack, "run_log", None)
    if run_log is not None:
        for result in results:
            run_log.event(
                "shop_execution", source="product_db",
                order_id=str(getattr(result, "order_id", "")),
                status=str(getattr(result, "status", "")),
                ref=str(getattr(result, "ref", "")))
    return results


async def restart(stack: VoteSimStack) -> VoteSimStack:
    """Restart the product process; virtual Telegram state and clock persist."""
    try:
        stack.vote_store.close()
    except Exception:      # noqa: BLE001 - teardown must not fail
        pass
    try:
        stack.shop_store.close()
    except Exception:      # noqa: BLE001
        pass
    stack._close_avatar_store()
    await stack.db.close()
    restarted = await build_stack(None, existing=stack)
    restarted.run_log = getattr(stack, "run_log", None)
    if restarted.run_log is not None:
        restarted.run_log.event(
            "process_restart", source="scenario",
            at=int(restarted.clock["now"]),
            virtual_time=int(restarted.clock["now"]))
    return restarted


__all__ = [
    "BOT_ID", "BOT_TOKEN", "SECRET", "DEFAULT_CHAT", "DEFAULT_BUYER",
    "DEFAULT_OWNER", "DEFAULT_TARGET", "PARTICIPANT_ROLES",
    "FakeTelegramSession", "TestPersonaPort", "UnsupportedTelegramMethod",
    "VirtualMemberState", "VirtualParticipant", "VirtualTelegramSession",
    "VoteSimStack", "build_stack", "compose_participants", "latest_vote",
    "moderation_target", "outbox_refunds", "pay_virtual_invoice",
    "personality_target", "publish_via_worker", "purchase",
    "purchase_and_pay", "redeliver_successful_payment", "restart",
]
