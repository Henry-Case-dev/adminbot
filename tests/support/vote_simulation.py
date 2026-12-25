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

import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Any, Mapping

from aiogram import Bot, Dispatcher
from aiogram.client.session.base import BaseSession
from aiogram.types import (
    Chat,
    ChatPermissions,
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

from handlers import moderation_join
from handlers.direct_chat import direct_chat_router
from handlers.shop_panel import shop_panel_router
from handlers.shop_votes import setup_shop_votes, shop_votes_router
from services import action_grants
from services import moderation_interaction as _interaction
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
        # Product registration order for the natural-language entry point:
        # Direct Chat (L1) runs before the shop moderation transport router.
        # The latter only consumes shop callbacks/polls or an explicit answer
        # to its own prompt; ordinary text propagates as UNHANDLED.
        _DISPATCHER.include_router(direct_chat_router)
        # Native shop panel owns the checkout card callbacks (`sp:`), including
        # the real preview cancellation. It only consumes its own callbacks
        # or an explicit answer to an open panel question.
        _DISPATCHER.include_router(shop_panel_router)
        _DISPATCHER.include_router(shop_votes_router)
    return _DISPATCHER



_SEND_PERMISSION_FIELDS = (
    "can_send_messages", "can_send_audios", "can_send_documents",
    "can_send_photos", "can_send_videos", "can_send_video_notes",
    "can_send_voice_notes", "can_send_polls", "can_send_other_messages",
    "can_add_web_page_previews",
)


class FakeTelegramSession(BaseSession):
    """Local Telegram replacement behind the real ``aiogram.Bot`` API.

    It models only Telegram's side: membership, poll server totals and the
    effect calls. It contains no application decisions.
    """

    def __init__(self, *, chat_id: int, owner_id: int | None,
                 member_count: int, members: Mapping[int, str] | None = None,
                 chat_type: str = "supergroup",
                 bot_can_restrict: bool = True,
                 bot_can_delete: bool = True) -> None:
        super().__init__()
        self.chat_id = int(chat_id)
        self.owner_id = owner_id
        self.member_count = int(member_count)
        self.members = {int(k): str(v) for k, v in (members or {}).items()}
        # Native per-member restriction state, so the next GetChatMember
        # observes exactly what Telegram would report after an accepted call.
        self.member_permissions: dict[int, dict[str, bool]] = {}
        self.member_until: dict[int, int] = {}
        self.chat_type = chat_type
        self.bot_can_restrict = bool(bot_can_restrict)
        self.bot_can_delete = bool(bot_can_delete)
        self.polls: dict[str, dict[str, Any]] = {}
        self.poll_by_message: dict[int, str] = {}
        self.messages: list[dict[str, Any]] = []
        self.ephemeral_messages: list[dict[str, Any]] = []
        self.deleted_ephemeral: list[dict[str, Any]] = []
        self.next_ephemeral_id = 50000
        self.next_event_seq = 0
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
        self.precheckout_answers: list[dict[str, Any]] = []
        self.edited_messages: list[dict[str, Any]] = []
        self.edited_markups: list[dict[str, Any]] = []
        self.invoices: list[dict[str, Any]] = []
        self.photos: list[dict[str, Any]] = []
        self.fail_membership_for: set[int] = set()
        self.restricted_nonmembers: set[int] = set()
        self.bot_admins: set[int] = set()
        self.stop_poll_raises = False
        self.send_poll_raises = False
        # External Telegram failures/results used by the commercial-path
        # scenarios. They model the Bot API boundary, not product decisions.
        self.ban_raises = False
        self.refund_raises = False
        self.refunds: list[dict[str, Any]] = []
        self.next_message_id = 1000
        self.next_poll = 0
        #: Unknown Bot API methods are recorded and raised, never acknowledged
        #: with an invented success (a fake ``True`` would hide a real call).
        self.unsupported: list[str] = []

    # -- external truth helpers (used by the scenario, not by product code) --
    def apply_answer(self, poll_id: str, user_id: int,
                     option_ids: tuple[int, ...]) -> None:
        poll = self.polls[poll_id]
        if not option_ids:
            poll["ballots"].pop(int(user_id), None)
        else:
            poll["ballots"][int(user_id)] = tuple(int(o) for o in option_ids)

    def poll_total(self, poll_id: str) -> int:
        return len(self.polls[poll_id]["ballots"])

    # -- membership lifecycle (Telegram external truth only) ----------------
    def exit_chat(self, user_id: int) -> None:
        """Voluntary exit: Telegram drops the native restriction state."""
        uid = int(user_id)
        self.members[uid] = "left"
        self.member_permissions.pop(uid, None)
        self.member_until.pop(uid, None)

    def join_chat(self, user_id: int) -> None:
        """Return/join: Telegram resets a former member to ordinary member."""
        uid = int(user_id)
        self.members[uid] = "member"
        self.member_permissions.pop(uid, None)
        self.member_until.pop(uid, None)

    async def chat_member_event(self, user_id: int, *, joined: bool,
                                at: int | None = None, username: str = "",
                                first_name: str = "") -> ChatMemberUpdated:
        """Build a real ChatMemberUpdated for an exit/return transition."""
        from aiogram.types import ChatMemberUpdated
        uid = int(user_id)
        user = User(
            id=uid, is_bot=False,
            first_name=str(first_name or f"U{uid}"),
            username=str(username or f"u{uid}"))
        current = str(self.members.get(uid) or "left")
        if joined:
            old = self._member(uid, status=current)
            self.join_chat(uid)
            new = self._member(uid, status=self.members.get(uid, "member"))
        else:
            old = self._member(uid, status=current)
            self.exit_chat(uid)
            new = self._member(uid, status="left")
        moment = datetime.fromtimestamp(
            int(at if at is not None else time.time()), timezone.utc)
        return ChatMemberUpdated(
            chat=Chat(id=int(self.chat_id), type=self.chat_type,
                      title="Тестовая"),
            from_user=user, date=moment,
            old_chat_member=old, new_chat_member=new)

    def make_poll(self, poll_id: str, *, closed: bool) -> Poll:
        poll = self.polls[poll_id]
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
        if name == "SendChatAction":
            return True
        if name == "GetMe":
            return User(id=int(bot.id), is_bot=True, first_name="Adminbot",
                        username="adminbot", active_usernames=[])
        if name == "SendPoll":
            if self.send_poll_raises:
                raise RuntimeError("simulated send_poll failure")
            self.next_poll += 1
            poll_id = f"poll-{self.next_poll}"
            message_id = self._next_id()
            options = [getattr(o, "text", str(o)) for o in method.options]
            thread_id = getattr(method, "message_thread_id", None)
            self.poll_requests.append({
                "chat_id": int(method.chat_id),
                "message_id": message_id,
                "question": str(method.question),
                "disable_notification": bool(getattr(
                    method, "disable_notification", False)),
                "open_period": getattr(method, "open_period", None),
                "message_thread_id": thread_id,
            })
            self.polls[poll_id] = {
                "chat_id": int(method.chat_id),
                "message_id": message_id,
                "question": str(method.question),
                "options": options,
                "ballots": {},
                "message_thread_id": thread_id,
            }
            self.poll_by_message[message_id] = poll_id
            poll = self.make_poll(poll_id, closed=False)
            return Message(
                message_id=message_id, date=self._now_dt(),
                chat=Chat(id=int(method.chat_id), type=self.chat_type),
                poll=poll,
                message_thread_id=thread_id)
        if name == "StopPoll":
            if self.stop_poll_raises:
                raise RuntimeError("message to stop_poll not found")
            poll_id = self.poll_by_message.get(int(method.message_id))
            if poll_id is None:
                raise RuntimeError("poll not found")
            return self.make_poll(poll_id, closed=True)
        if name == "SendPhoto":
            message_id = self._next_id()
            caption = str(getattr(method, "caption", "") or "")
            photo = getattr(method, "photo", None)
            raw = getattr(photo, "data", None)
            if raw is None and isinstance(photo, (tuple, list)) and len(photo) > 1:
                raw = photo[1]
            marker = (b"TEST/SIMULATED" in raw) if isinstance(raw, (bytes, bytearray)) else False
            self.photos.append({
                "chat_id": int(method.chat_id),
                "message_id": message_id,
                "caption": caption,
                "photo_bytes": len(raw) if isinstance(raw, (bytes, bytearray)) else None,
                "simulated_marker": marker,
                "reply_to_message_id": getattr(method, "reply_to_message_id", None),
            })
            return Message(message_id=message_id, date=self._now_dt(),
                           chat=Chat(id=int(method.chat_id),
                                     type=self.chat_type), caption=caption)
        if name == "SendMessage":
            from services.telegram_send import current_delivery_meta
            text = str(getattr(method, "text", "") or "")
            eph = getattr(method, "ephemeral_message_parameters", None)
            meta = current_delivery_meta()
            if eph is not None:
                self.next_ephemeral_id += 1
                eid = int(self.next_ephemeral_id)
                receiver = int(getattr(eph, "receiver_user_id", 0) or 0)
                self.next_event_seq += 1
                entry = {
                    "chat_id": int(method.chat_id),
                    "receiver_user_id": receiver,
                    "ephemeral_message_id": eid,
                    "callback_query_id": getattr(eph, "callback_query_id", None),
                    "text": text,
                    "reply_markup": getattr(method, "reply_markup", None),
                    "message_thread_id": getattr(
                        method, "message_thread_id", None),
                    "seq": self.next_event_seq,
                }
                if meta:
                    entry["delivery"] = meta
                self.ephemeral_messages.append(entry)
                # Real Telegram ephemeral Message responses identify the
                # intended receiver and thread; the production delivery guard
                # verifies these fields before accepting personal delivery.
                return Message(
                    message_id=0, ephemeral_message_id=eid,
                    receiver_user=User(
                        id=receiver, is_bot=False,
                        first_name=f"U{receiver}" if receiver else "U"),
                    message_thread_id=getattr(
                        method, "message_thread_id", None),
                    date=self._now_dt(),
                    chat=Chat(id=int(method.chat_id),
                              type=self.chat_type), text=text)
            message_id = self._next_id()
            self.next_event_seq += 1
            thread_id = getattr(method, "message_thread_id", None)
            entry = {"chat_id": int(method.chat_id),
                     "message_id": message_id, "text": text,
                     "reply_markup": getattr(
                         method, "reply_markup", None),
                     "reply_to_message_id": getattr(
                         method, "reply_to_message_id", None),
                     "message_thread_id": thread_id,
                     "seq": self.next_event_seq}
            if meta:
                entry["delivery"] = meta
            self.messages.append(entry)
            return Message(
                message_id=message_id, date=self._now_dt(),
                chat=Chat(id=int(method.chat_id), type=self.chat_type),
                text=text, message_thread_id=thread_id)
        if name == "EditEphemeralMessageText":
            return self._edit_ephemeral_text(method)
        if name == "EditEphemeralMessageReplyMarkup":
            return self._edit_ephemeral_markup(method)
        if name == "DeleteEphemeralMessage":
            return self._delete_ephemeral(method)
        if name == "SendRichMessage":
            from services.telegram_send import current_delivery_meta
            message_id = self._next_id()
            rich = getattr(method, "rich_message", None)
            html_text = str(getattr(rich, "html", "") or "")
            rich_entry = {
                "chat_id": int(method.chat_id),
                "message_id": message_id,
                "html": html_text,
                "disable_notification": bool(getattr(
                    method, "disable_notification", False)),
                "reply_parameters": getattr(method, "reply_parameters", None),
                "message_thread_id": getattr(method, "message_thread_id", None),
            }
            meta = current_delivery_meta()
            if meta:
                rich_entry["delivery"] = meta
            self.rich_messages.append(rich_entry)
            return Message(message_id=message_id, date=self._now_dt(),
                           chat=Chat(id=int(method.chat_id),
                                     type=self.chat_type))
        if name == "DeleteMessage":
            self.deleted.append((int(method.chat_id), int(method.message_id)))
            return True
        if name == "PinChatMessage":
            self.pinned.append((int(method.chat_id), int(method.message_id)))
            self.pin_requests.append({
                "chat_id": int(method.chat_id),
                "message_id": int(method.message_id),
                "disable_notification": bool(getattr(
                    method, "disable_notification", False)),
            })
            return True
        if name == "UnpinChatMessage":
            self.unpins.append({
                "chat_id": int(method.chat_id),
                "message_id": getattr(method, "message_id", None),
            })
            return True
        if name == "GetChat":
            return Chat(
                id=int(method.chat_id), type=self.chat_type,
                title="Тестовая",
                permissions=ChatPermissions(
                    **{field: True for field in _SEND_PERMISSION_FIELDS}))
        if name == "GetChatMemberCount":
            return int(self.member_count)
        if name == "GetChatAdministrators":
            members = []
            if self.owner_id is not None:
                members.append(self._member(self.owner_id, status="creator"))
            if getattr(method, "return_bots", False):
                for bot_id in sorted(self.bot_admins):
                    members.append(self._member(
                        bot_id, status="administrator", is_bot=True))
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
            if self.owner_id is not None and user_id == int(self.owner_id):
                return self._member(user_id, status="creator")
            return self._member(user_id,
                                status=self.members.get(user_id, "left"))
        if name == "RestrictChatMember":
            user_id = int(method.user_id)
            until = int(getattr(method, "until_date", 0) or 0)
            permissions = getattr(method, "permissions", None)
            raw = {}
            if permissions is not None:
                for field in _SEND_PERMISSION_FIELDS:
                    value = getattr(permissions, field, None)
                    if value is not None:
                        raw[field] = bool(value)
            if not raw:
                raw = {field: True for field in _SEND_PERMISSION_FIELDS}
            prior = self.members.get(user_id)
            self.restricted.append({
                "chat_id": int(method.chat_id), "user_id": user_id,
                "until_date": until,
                "permissions": permissions,
            })
            if prior not in ("member", "restricted", "administrator",
                             "creator"):
                # Telegram accepts the request for an absent participant but
                # keeps no durable per-member restriction; the deferred guard
                # must apply it after the return.
                return True
            self.member_permissions[user_id] = raw
            self.member_until[user_id] = until
            self.members[user_id] = (
                "member" if all(raw.get(field, True)
                                for field in _SEND_PERMISSION_FIELDS)
                else "restricted")
            return True
        if name == "BanChatMember":
            if self.ban_raises:
                raise RuntimeError("simulated Telegram ban failure")
            user_id = int(method.user_id)
            prior = self.members.get(user_id)
            self.banned.append({"chat_id": int(method.chat_id),
                                "user_id": user_id})
            if prior not in ("member", "restricted", "administrator",
                             "creator"):
                # The production fact: an HTTP 200 for an absent target does
                # not prove a persisted ban.  Keep the actual membership so
                # the guard re-applies on return.
                return True
            self.member_until[user_id] = int(
                getattr(method, "until_date", 0) or 0)
            self.member_permissions[user_id] = {
                field: False for field in _SEND_PERMISSION_FIELDS}
            self.members[user_id] = "kicked"
            return True
        if name == "UnbanChatMember":
            user_id = int(method.user_id)
            self.unbanned.append({"chat_id": int(method.chat_id),
                                  "user_id": user_id})
            self.member_until[user_id] = 0
            self.member_permissions.pop(user_id, None)
            self.members[user_id] = (
                "left" if bool(getattr(method, "only_if_banned", False))
                else "member")
            return True
        if name == "RefundStarPayment":
            if self.refund_raises:
                raise RuntimeError("simulated Telegram refund failure")
            self.refunds.append({
                "user_id": int(method.user_id),
                "charge_id": str(method.telegram_payment_charge_id),
            })
            return True
        if name == "AnswerCallbackQuery":
            self.callback_answers.append({"text": str(
                getattr(method, "text", "") or "")})
            return True
        if name == "EditMessageText":
            from services.telegram_send import current_delivery_meta
            edit_entry = {
                "chat_id": getattr(method, "chat_id", None),
                "message_id": getattr(method, "message_id", None),
                "text": str(getattr(method, "text", "") or ""),
                "reply_markup": getattr(method, "reply_markup", None),
            }
            meta = current_delivery_meta()
            if meta:
                edit_entry["delivery"] = meta
            self.edited_messages.append(edit_entry)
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
            self.precheckout_answers.append({
                "pre_checkout_query_id": str(method.pre_checkout_query_id),
                "ok": bool(method.ok),
                "error_message": getattr(method, "error_message", None),
            })
            return True
        # Do not invent a silent success for an unknown Bot API method: a path
        # that needs it must model the real response here explicitly.
        self.unsupported.append(name)
        raise AssertionError(
            f"FakeTelegramSession does not implement Telegram method {name!r}")

    def _invoice_amount(self, method) -> int:
        prices = getattr(method, "prices", None) or ()
        return int(sum(int(getattr(p, "amount", 0) or 0) for p in prices))

    def _member(self, user_id: int, *, status: str, is_bot: bool = False):
        is_member = status in ("member", "restricted", "creator",
                               "administrator")
        if user_id in self.restricted_nonmembers:
            is_member = False
        user = User(id=int(user_id), is_bot=bool(is_bot),
                    first_name=f"U{int(user_id)}",
                    username=f"u{int(user_id)}")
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
            stored = dict(self.member_permissions.get(int(user_id)) or {})
            values = {field: bool(stored.get(field, True))
                      for field in _SEND_PERMISSION_FIELDS}
            return ChatMemberRestricted(
                user=user,
                is_member=is_member,
                can_change_info=False,
                can_invite_users=False,
                can_pin_messages=False,
                can_manage_topics=False,
                can_react_to_messages=False,
                can_edit_tag=False,
                until_date=int(self.member_until.get(int(user_id), 0) or 0),
                **values,
            )
        if status in ("kicked", "banned"):
            return ChatMemberBanned(
                user=user,
                until_date=int(self.member_until.get(int(user_id), 0) or 0))
        if status == "left":
            return ChatMemberLeft(user=user)
        return ChatMemberMember(user=user)

    def _find_ephemeral(self, method):
        chat_id = int(getattr(method, "chat_id", 0) or 0)
        receiver = int(getattr(method, "receiver_user_id", 0) or 0)
        eid = int(getattr(method, "ephemeral_message_id", 0) or 0)
        return next((item for item in self.ephemeral_messages
                     if int(item.get("chat_id") or 0) == chat_id
                     and int(item.get("receiver_user_id") or 0) == receiver
                     and int(item.get("ephemeral_message_id") or 0) == eid),
                    None)

    def _edit_ephemeral_text(self, method):
        item = self._find_ephemeral(method)
        if item is None:
            raise RuntimeError("ephemeral message not found")
        item["text"] = str(getattr(method, "text", "") or "")
        if hasattr(method, "reply_markup"):
            item["reply_markup"] = getattr(method, "reply_markup", None)
        self.next_event_seq += 1
        self.edited_messages.append({
            "chat_id": int(getattr(method, "chat_id", 0) or 0),
            "receiver_user_id": int(getattr(method, "receiver_user_id", 0) or 0),
            "ephemeral_message_id": int(
                getattr(method, "ephemeral_message_id", 0) or 0),
            "message_id": 0,
            "text": item["text"],
            "reply_markup": item.get("reply_markup"),
            "seq": self.next_event_seq,
        })
        return True

    def _edit_ephemeral_markup(self, method):
        item = self._find_ephemeral(method)
        if item is None:
            raise RuntimeError("ephemeral message not found")
        item["reply_markup"] = getattr(method, "reply_markup", None)
        self.edited_markups.append({
            "chat_id": int(getattr(method, "chat_id", 0) or 0),
            "receiver_user_id": int(getattr(method, "receiver_user_id", 0) or 0),
            "ephemeral_message_id": int(
                getattr(method, "ephemeral_message_id", 0) or 0),
            "reply_markup": getattr(method, "reply_markup", None),
        })
        return True

    def _delete_ephemeral(self, method):
        item = self._find_ephemeral(method)
        if item is None:
            raise RuntimeError("ephemeral message not found")
        self.ephemeral_messages.remove(item)
        self.deleted_ephemeral.append(dict(item))
        return True

    def _next_id(self) -> int:
        self.next_message_id += 1
        return self.next_message_id

    def _now_dt(self) -> datetime:
        return datetime.now(timezone.utc)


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
    outcome_notifier: Any = None

    # -- scenario primitives ------------------------------------------------
    async def feed(self, **kwargs) -> None:
        self.update_id += 1
        await self.dispatcher.feed_update(
            self.bot, Update(update_id=self.update_id, **kwargs))

    async def membership_transition(self, user_id: int, *, joined: bool,
                                    username: str = "",
                                    first_name: str = ""):
        """Simulate an exit/return through the real membership join handler."""
        event = await self.session.chat_member_event(
            int(user_id), joined=joined, at=int(self.clock["now"]),
            username=username, first_name=first_name)
        moderation_join.setup_moderation_join(self.db, self.bot)
        await moderation_join.on_chat_member(event)
        return event

    async def cast(self, vote_id: str, user_id: int,
                   option: int | None) -> None:
        vote = self.vote_store.get(vote_id)
        assert vote is not None and vote.poll_id, "vote has no poll"
        options = () if option is None else (int(option),)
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
        self.clock["now"] += int(seconds)

    async def run_shop_worker(self):
        return await self.worker.tick()

    async def run_vote_worker(self):
        return await self.vote_worker.tick()

    async def finalize(self, vote_id: str) -> bool:
        return await self.lifecycle.finalize_vote(vote_id)

    async def close(self) -> None:
        setup_shop_votes(intake=None, lifecycle=None)
        _restore_grant_clock()
        self._close_avatar_store()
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

    def _close_avatar_store(self) -> None:
        store = getattr(self, "avatar_store", None)
        if store is not None:
            try:
                store.close()
            except Exception:      # noqa: BLE001 — teardown must not fail
                pass
            self.avatar_store = None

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
                      catalog: ShopCatalog | None = None,
                      access_port=None,
                      now: datetime | None = None,
                      outcome_notifier=None,
                      existing: VoteSimStack | None = None) -> VoteSimStack:
    """Build the real service graph on a throwaway SQLite database."""
    if existing is not None:
        # Process restart: the SQLite file, external Telegram state and the
        # durable persona seam survive; all in-memory services are new.
        path = existing.path
        session = existing.session
        persona = existing.persona
        clock = dict(existing.clock)
        now = existing.now
    else:
        path = str(tmp_path / "vote-simulation.db")
        await _create_grants_schema(path)
        session = FakeTelegramSession(
            chat_id=DEFAULT_CHAT, owner_id=owner_id,
            member_count=member_count, members=members,
            chat_type=chat_type, bot_can_restrict=bot_can_restrict,
            bot_can_delete=bot_can_delete)
        persona = persona or TestPersonaPort()
        now = now or datetime.now(timezone.utc).replace(microsecond=0)
        clock = {"now": int(now.timestamp())}

    db = DatabaseService(path)
    await db.initialize()
    await action_grants.init_schema(db)
    _install_grant_clock(clock)
    shop_store = SQLiteShopStore(path)
    catalog = catalog or ShopCatalog(settings=MappingSettings({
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
    shop_grants = ActionGrantsPort(db)
    worker = ShopOrderExecuteWorker(
        store=shop_store, orders=orders, grants=shop_grants,
        effects=effects, db=db, pending_guard=lifecycle.has_pending_vote,
        poll_seconds=0.05, batch=5, timeout_seconds=5, stale_seconds=1,
        recovery_interval_seconds=3600, executing_sweep_seconds=3600,
        now_fn=lambda: now, outcome_notifier=outcome_notifier)
    # Effects are registered after the worker so the actual poll-publication
    # stage can reuse the worker's existing optional notifier contour.
    effects.register(ProductKey.MODERATION, build_moderation_handler(
        bot=bot, store=vote_store, lifecycle=lifecycle, llm=None,
        on_published=worker.notify_outcome))
    effects.register(ProductKey.PERSONALITY_VOTE,
                     build_personality_vote_handler(
                         bot=bot, store=vote_store, lifecycle=lifecycle,
                         on_published=worker.notify_outcome))
    provider = ShopContextProvider(
        catalog=catalog, access_port=access_port or _Access(),
        slot_port=_Slot(), vote_port=_VoteAvailability(), effects=effects,
        now_fn=lambda: now)
    service = ShopPaymentService(
        order_service=orders, catalog=catalog, ledger=shop_store, bot=bot,
        execution_queue=TaskJobExecutionQueue(db, shop_grants),
        grant_port=shop_grants, secret=SECRET, now_fn=lambda: now,
        context_provider=provider, resolver=policy_resolver)
    vote_worker = ShopVoteLifecycleWorker(lifecycle, interval_seconds=0.2,
                                          batch=10,
                                          now_fn=lambda: clock["now"])
    dispatcher = _dispatcher()
    setup_shop_votes(intake=None, lifecycle=lifecycle)
    moderation_join.setup_moderation_join(db=db, bot=bot)
    stack = VoteSimStack(
        path=path, db=db, shop_store=shop_store, catalog=catalog,
        orders=orders, vote_store=vote_store, session=session, bot=bot,
        persona=persona, effects=effects, shop_grants=shop_grants,
        lifecycle=lifecycle, vote_worker=vote_worker, service=service,
        worker=worker, dispatcher=dispatcher, clock=clock, now=now,
        outcome_notifier=outcome_notifier)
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
    return result.order


async def publish_via_worker(stack: VoteSimStack):
    """Run the real shop executor and return the freshly published vote."""
    results = await stack.run_shop_worker()
    assert results, "shop executor produced no result"
    assert all(r.status == "completed" for r in results), results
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
    stack._close_avatar_store()
    await stack.db.close()
    return await build_stack(None, existing=stack,
                             outcome_notifier=stack.outcome_notifier)
