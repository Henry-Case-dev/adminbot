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
from pathlib import Path
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone
from typing import Any, Mapping, Sequence

from aiogram.types import (
    Chat,
    File,
    ChatMemberAdministrator,
    ChatMemberBanned,
    ChatMemberLeft,
    ChatMemberMember,
    ChatMemberOwner,
    ChatMemberRestricted,
    ChatPermissions,
    Poll,
    PollAnswer,
    PollOption,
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


def _markup_rows(markup: Any) -> list[list[dict[str, str]]]:
    """Serializable inline keyboard exactly as sent to Telegram.

    Only the visible label, callback data and URL are kept.  A replay can draw
    the same button grid; it never invokes a callback.
    """
    rows = getattr(markup, "inline_keyboard", None) if markup is not None \
        else None
    if not rows:
        return []
    out: list[list[dict[str, str]]] = []
    for row in rows:
        cells: list[dict[str, str]] = []
        for button in row:
            cell = {"text": str(getattr(button, "text", "") or "")}
            data = getattr(button, "callback_data", None)
            url = getattr(button, "url", None)
            if data is not None:
                cell["data"] = str(data)
            if url is not None:
                cell["url"] = str(url)
            cells.append(cell)
        out.append(cells)
    return out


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
                 strict: bool = False) -> None:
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
        self.strict = bool(strict)
        self.event_sink = None
        self.bot_admins.update(
            int(participant.user_id) for participant in participants
            if participant.role == "bot")
        # Simulated Telegram media storage (Bot API boundary only).
        self.media_sent: list[dict[str, Any]] = []
        self.files: dict[str, dict[str, Any]] = {}
        self.file_contents: dict[str, bytes] = {}
        self.send_media_raises: dict[str, bool] = {}

    # -- external truth helpers -------------------------------------------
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
            "ephemeral_messages": [
                dict(item) for item in self.ephemeral_messages],
            "rich_messages": [dict(item) for item in self.rich_messages],
            "polls": [self.poll_snapshot(poll_id) for poll_id in self.polls],
            "pinned": [[int(cid), int(mid)] for cid, mid in self.pinned],
            "media_sent": [dict(item) for item in self.media_sent],
            "files": [
                {"file_id": file_id,
                 "file_path": str(meta.get("file_path") or ""),
                 "size": int(meta.get("size") or 0),
                 "mime": str(meta.get("mime") or "")}
                for file_id, meta in sorted(self.files.items())
            ],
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
        uid = int(user_id)
        status = _ROLE_TO_STATUS.get(str(role_or_status), str(role_or_status))
        if status not in ("member", "administrator", "creator", "restricted",
                          "kicked", "left"):
            raise ValueError(f"unknown member status: {role_or_status!r}")
        if self._is_owner(uid):
            status = "creator"
        participant = self._person(uid)
        is_member = status in _MEMBER_STATUSES
        if status == "restricted" and uid in self.restricted_nonmembers:
            is_member = False
        state = VirtualMemberState(
            user_id=uid, status=status,
            is_member=is_member,
            until_date=(int(until_date)
                        if status in ("restricted", "kicked") else 0),
            permissions=dict(permissions or {}),
            first_name=participant.first_name or f"U{uid}",
            last_name=participant.last_name,
            username=participant.username,
            is_bot=participant.is_bot,
            prior_status=("left" if status in ("kicked", "left")
                          else status))
        self.member_states[uid] = state
        self.members[uid] = status
        return replace(self._state_for(uid))

    def exit_chat(self, user_id: int) -> None:
        """Voluntary leave: absent, with no lingering restriction or ban."""
        uid = int(user_id)
        state = self._state_for(uid)
        if self._is_owner(uid) or state.status in ("creator", "owner"):
            return
        if state.status in ("kicked", "banned"):
            # Already absent; a voluntary exit does not lift the ban.
            return
        mutable = self._mutable_state(uid)
        mutable.status = "left"
        mutable.is_member = False
        mutable.until_date = 0
        mutable.permissions = {}
        mutable.prior_status = "left"
        self.members[uid] = "left"

    def join_chat(self, user_id: int) -> None:
        """Join/rejoin via invite link or a new_chat_members update.

        A banned/kicked user cannot return until the ban is lifted.  An
        already present participant keeps their role/restriction; an absent
        ordinary user becomes an ordinary member.
        """
        uid = int(user_id)
        state = self._state_for(uid)
        if state.status in ("kicked", "banned"):
            return
        if state.status in _MEMBER_STATUSES or state.status == "owner":
            return
        mutable = self._mutable_state(uid)
        mutable.status = "member"
        mutable.is_member = True
        mutable.until_date = 0
        mutable.permissions = {}
        mutable.prior_status = "member"
        self.members[uid] = "member"

    async def chat_member_event(self, user_id: int, *, joined: bool,
                                at: int | None = None, username: str = "",
                                first_name: str = "") -> Any:
        """Build a real ChatMemberUpdated for an exit/return transition."""
        from aiogram.types import ChatMemberUpdated
        uid = int(user_id)
        state = self._state_for(uid)
        first = str(first_name or state.first_name or f"U{uid}")
        same_name = str(username or state.username or f"u{uid}")
        user = User(
            id=uid, is_bot=bool(state.is_bot),
            first_name=first,
            username=same_name)
        old = self._member(uid)
        if joined:
            self.join_chat(uid)
        else:
            self.exit_chat(uid)
        new = self._member(uid)
        moment = datetime.fromtimestamp(
            int(at if at is not None else self.clock["now"]), timezone.utc)
        return ChatMemberUpdated(
            chat=Chat(id=int(self.chat_id), type=self.chat_type,
                      title="Тестовая"),
            from_user=user, date=moment,
            old_chat_member=old, new_chat_member=new)

    def set_username(self, user_id: int, username: str | None) -> None:
        participant = self._person(int(user_id))
        self.people[int(user_id)] = replace(participant, username=username)
        state = self.member_states.get(int(user_id))
        if state is not None:
            state.username = username

    # -- simulated Bot API media (external Telegram boundary) -------------
    def register_file(self, file_id: str, data: bytes, *,
                      file_path: str,
                      mime: str = "application/octet-stream") -> None:
        """Expose synthetic bytes as a Telegram file for getFile/download."""
        if not file_id or not file_path:
            raise ValueError("file_id and file_path are required")
        blob = bytes(data)
        self.files[str(file_id)] = {
            "file_id": str(file_id),
            "file_path": str(file_path),
            "size": len(blob),
            "mime": str(mime or ""),
        }
        self.file_contents[str(file_path)] = blob

    @staticmethod
    def _input_file_bytes(source: Any) -> tuple[bytes, str]:
        """Read FSInputFile/BufferedInputFile without contacting Telegram."""
        raw_path = getattr(source, "path", None)
        if raw_path is not None:
            try:
                return Path(raw_path).read_bytes(), str(
                    getattr(source, "filename", "")
                    or Path(raw_path).name)
            except OSError:
                return b"", str(getattr(source, "filename", "")
                                or Path(raw_path).name)
        raw_data = getattr(source, "data", None)
        if raw_data is not None:
            return bytes(raw_data), str(
                getattr(source, "filename", "") or "file")
        if isinstance(source, (bytes, bytearray)):
            return bytes(source), "file"
        return b"", str(source or "file")

    async def stream_content(
            self, url: str = "", headers: dict[str, Any] | None = None,
            timeout: int = 30, chunk_size: int = 65536,
            raise_for_status: bool = True):  # pragma: no cover - async gen
        """Simulated Bot API file download over aiogram's cloud seam.

        Matches a registered ``file_path`` inside the synthetic file URL and
        yields the stored bytes in chunks.  Unknown files fail loudly rather
        than returning invented content.
        """
        matched = None
        for path, data in self.file_contents.items():
            if path and path in str(url or ""):
                matched = data
                break
        if matched is None:
            raise RuntimeError("Telegram file not found in simulator")
        for start in range(0, len(matched), max(1, int(chunk_size or 1))):
            yield matched[start:start + max(1, int(chunk_size or 1))]

    def _record_sent_media(self, method: Any, kind: str) -> dict[str, Any]:
        field = getattr(method, kind, None)
        if isinstance(field, (list, tuple)):
            field = field[-1] if field else None
        data, filename = self._input_file_bytes(field)
        import hashlib as _hashlib
        return {
            "kind": kind,
            "chat_id": int(getattr(method, "chat_id", self.chat_id)),
            "message_id": int(
                (getattr(method, "_vsim_message_id", 0) or 0)),
            "filename": filename,
            "caption": str(getattr(method, "caption", "") or ""),
            "reply_to_message_id": getattr(method, "reply_to_message_id", None),
            "size": len(data),
            "sha256": _hashlib.sha256(data).hexdigest(),
            "data": data,
        }

    def _virtual_SendMedia(self, bot, method):
        name = type(method).__name__
        kind = name[len("Send"):].lower()
        if kind == "videonote":
            kind = "video_note"
        if self.send_media_raises.get(name) or self.send_media_raises.get(
                kind):
            raise RuntimeError(f"simulated {name} failure")
        message_id = self._next_id()
        method._vsim_message_id = message_id  # type: ignore[attr-defined]
        entry = self._record_sent_media(method, kind)
        entry["method"] = name
        self.media_sent.append(entry)
        text = entry.get("caption") or f"[{kind}]"
        stored = {
            "chat_id": int(getattr(method, "chat_id", self.chat_id)),
            "message_id": message_id,
            "text": str(text),
            "media_kind": kind,
            "reply_markup": None,
        }
        self.messages.append(stored)
        self._emit("media_sent", message_id=message_id,
                   chat_id=stored["chat_id"], media_kind=kind,
                   filename=entry["filename"], size=entry["size"],
                   mime=entry.get("mime") or "")
        return self._message_model(
            message_id=message_id, chat_id=stored["chat_id"],
            text=str(text))

    async def _virtual_SendPhoto(self, bot, method):
        return self._virtual_SendMedia(bot, method)

    async def _virtual_SendVideo(self, bot, method):
        return self._virtual_SendMedia(bot, method)

    async def _virtual_SendDocument(self, bot, method):
        return self._virtual_SendMedia(bot, method)

    async def _virtual_SendAudio(self, bot, method):
        return self._virtual_SendMedia(bot, method)

    async def _virtual_SendVoice(self, bot, method):
        return self._virtual_SendMedia(bot, method)

    async def _virtual_SendAnimation(self, bot, method):
        return self._virtual_SendMedia(bot, method)

    async def _virtual_SendSticker(self, bot, method):
        return self._virtual_SendMedia(bot, method)

    async def _virtual_SendVideoNote(self, bot, method):
        return self._virtual_SendMedia(bot, method)

    async def _virtual_GetFile(self, bot, method):
        file_id = str(getattr(method, "file_id", "") or "")
        meta = self.files.get(file_id)
        if meta is None:
            raise RuntimeError("Bad Request: invalid file_id or unavailable")
        return File(
            file_id=file_id,
            file_unique_id=str(meta.get("file_unique_id") or file_id),
            file_size=int(meta.get("size") or 0),
            file_path=str(meta.get("file_path") or ""))

    def _message_model(self, *, message_id: int, chat_id: int,
                       text: str = "") -> Any:
        from aiogram.types import Message, Chat, User
        return Message(
            message_id=int(message_id), date=self._now_dt(),
            chat=Chat(id=int(chat_id), type=self.chat_type,
                      title="Виртуальная тестовая"),
            from_user=User(id=self._bot_user_id, is_bot=True,
                           first_name="Adminbot", username="adminbot"),
            text=text)

    @property
    def _bot_user_id(self) -> int:
        return int(BOT_ID)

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
        known_ids = (set(self.member_states) | set(self.people)
                     | set(self.members))
        for user_id in sorted(known_ids):
            current = self._state_for(user_id)
            if (current.status == "restricted" and current.until_date > 0
                    and moment >= current.until_date):
                expired_at = int(current.until_date)
                was_member = bool(current.is_member)
                state = self._mutable_state(user_id)
                state.status = "member" if was_member else "left"
                state.is_member = was_member
                state.until_date = 0
                state.permissions = {}
                self.members[user_id] = state.status
                self._emit("restriction_expired", user_id=user_id,
                           status=state.status, until_date=expired_at)
            elif (current.status in ("kicked", "banned")
                    and current.until_date > 0
                    and moment >= current.until_date):
                # A temporary ban expires into ordinary absence: the user is
                # unbanned and may rejoin, but is not returned automatically.
                expired_at = int(current.until_date)
                state = self._mutable_state(user_id)
                state.status = "left"
                state.is_member = False
                state.until_date = 0
                state.permissions = {}
                state.prior_status = "left"
                self.members[user_id] = "left"
                self._emit("unban_applied", user_id=user_id,
                           status="left", until_date=expired_at,
                           expired=True)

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
        try:
            return await super().make_request(bot, method, timeout)
        except AssertionError:
            if self.strict:
                raise UnsupportedTelegramMethod(
                    f"FakeTelegramSession is strict and does not model {name}")
            return True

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

    async def _virtual_SendMessage(self, bot, method):
        message = await super().make_request(bot, method)
        reply_to = getattr(method, "reply_to_message_id", None)
        eph = getattr(method, "ephemeral_message_parameters", None)
        if eph is not None:
            self._emit("ephemeral_message_sent",
                       chat_id=int(method.chat_id),
                       receiver_user_id=int(
                           getattr(eph, "receiver_user_id", 0) or 0),
                       ephemeral_message_id=int(
                           getattr(message, "ephemeral_message_id", 0) or 0),
                       text=str(getattr(method, "text", "") or ""),
                       reply_markup=_markup_rows(
                           getattr(method, "reply_markup", None)))
            return message
        stored = next((item for item in reversed(self.messages)
                       if item.get("message_id") == message.message_id), None)
        if stored is not None:
            stored["reply_to_message_id"] = (int(reply_to) if reply_to
                                             else None)
        self._emit("message_sent", chat_id=int(method.chat_id),
                   message_id=message.message_id,
                   text=str(getattr(method, "text", "") or ""),
                   reply_to_message_id=(int(reply_to) if reply_to else None),
                   reply_markup=_markup_rows(
                       getattr(method, "reply_markup", None)))
        return message

    async def _virtual_EditEphemeralMessageText(self, bot, method):
        result = super()._edit_ephemeral_text(method)
        self._emit("ephemeral_message_edited",
                   chat_id=int(getattr(method, "chat_id", 0) or 0),
                   receiver_user_id=int(
                       getattr(method, "receiver_user_id", 0) or 0),
                   ephemeral_message_id=int(
                       getattr(method, "ephemeral_message_id", 0) or 0),
                   text=str(getattr(method, "text", "") or ""),
                   reply_markup=_markup_rows(
                       getattr(method, "reply_markup", None)))
        return result

    async def _virtual_EditEphemeralMessageReplyMarkup(self, bot, method):
        return super()._edit_ephemeral_markup(method)

    async def _virtual_DeleteEphemeralMessage(self, bot, method):
        try:
            return super()._delete_ephemeral(method)
        except RuntimeError:
            # Already gone is an honest external state for late cleanup.
            return True

    async def _virtual_EditMessageText(self, bot, method):
        """Record an in-place panel edit with the keyboard it actually shows.

        The base fake only keeps ``edited_messages`` in memory, which made the
        shop menu/submenu navigation invisible to the read-only viewer.  This
        emits the same real text/markup the handler sent, so a replay shows the
        rendered Telegram card and its buttons without executing anything.
        """
        result = await super().make_request(bot, method)
        chat_id = getattr(method, "chat_id", None)
        message_id = getattr(method, "message_id", None)
        text = str(getattr(method, "text", "") or "")
        markup = _markup_rows(getattr(method, "reply_markup", None))
        if message_id is not None:
            for item in reversed(self.messages):
                if int(item.get("message_id") or 0) == int(message_id):
                    item["text"] = text
                    item["reply_markup"] = getattr(
                        method, "reply_markup", None)
                    break
        self._emit("message_edited",
                   chat_id=int(chat_id) if chat_id is not None else None,
                   message_id=int(message_id) if message_id is not None
                   else None,
                   text=text, reply_markup=markup)
        return result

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

    def _is_owner(self, user_id: int) -> bool:
        return self.owner_id is not None \
            and int(user_id) == int(self.owner_id)

    async def _virtual_PromoteChatMember(self, bot, method):
        """Explicit admin grant/demotion; never touches the chat owner."""
        user_id = int(method.user_id)
        state = self._state_for(user_id)
        if self._is_owner(user_id) or state.status in ("creator", "owner"):
            return True
        rights = [getattr(method, name, None) for name in (
            "can_manage_chat", "can_delete_messages", "can_manage_video_chats",
            "can_restrict_members", "can_promote_members", "can_change_info",
            "can_invite_users", "can_post_stories", "can_edit_stories",
            "can_delete_stories", "can_send_welcome_messages",
            "can_pin_messages", "can_manage_topics")]
        flags = [bool(value) for value in rights if isinstance(value, bool)]
        all_false = bool(flags) and not any(flags)
        mutable = self._mutable_state(user_id)
        if all_false:
            if mutable.status == "administrator":
                mutable.status = "member"
                mutable.is_member = True
                self.members[user_id] = "member"
        elif mutable.status in ("member", "restricted", "administrator"):
            mutable.status = "administrator"
            mutable.is_member = True
            self.members[user_id] = "administrator"
        return True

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
        state = self._state_for(user_id)
        if self._is_owner(user_id) or state.status in ("creator", "owner"):
            # The chat owner is never demoted or restricted.
            return True
        if state.status == "administrator":
            # Restrictions apply to ordinary members; admin moderation
            # explicitly demotes through promote_chat_member first.
            return True
        if state.status not in ("member", "restricted"):
            # Absent (left/kicked) participants are not resurrected into a
            # restricted membership by RestrictChatMember.
            return True
        muted = permissions.get("can_send_messages") is False
        denied = any(value is False for value in permissions.values())
        mutable = self._mutable_state(user_id)
        mutable.until_date = until_date
        mutable.permissions = permissions
        mutable.is_member = True
        if user_id in self.restricted_nonmembers:
            mutable.is_member = False
        mutable.status = ("restricted"
                          if (denied or until_date > 0) else "member")
        mutable.prior_status = mutable.status
        self.members[user_id] = mutable.status
        self._emit("restriction_applied", user_id=user_id,
                   status=mutable.status, until_date=until_date,
                   muted=bool(muted), permissions=dict(permissions),
                   is_member=bool(mutable.is_member))
        return True

    async def _virtual_BanChatMember(self, bot, method):
        if self.ban_raises:
            raise RuntimeError("simulated Telegram ban failure")
        user_id = int(method.user_id)
        until_date = int(getattr(method, "until_date", 0) or 0)
        self.banned.append({"chat_id": int(method.chat_id),
                            "user_id": user_id,
                            "until_date": until_date})
        state = self._state_for(user_id)
        if self._is_owner(user_id) or state.status in ("creator", "owner"):
            # The chat owner cannot be banned.
            return True
        if state.status == "administrator":
            # An administrator is banned only after the explicit demotion
            # step; a bare ban must not silently discard the admin role.
            return True
        mutable = self._mutable_state(user_id)
        if mutable.status != "kicked":
            mutable.prior_status = mutable.status
        mutable.status = "kicked"
        mutable.is_member = False
        mutable.until_date = until_date
        mutable.permissions = {}
        self.members[user_id] = "kicked"
        self._emit("ban_applied", user_id=user_id, status="kicked",
                   until_date=until_date)
        return True

    async def _virtual_UnbanChatMember(self, bot, method):
        user_id = int(method.user_id)
        self.unbanned.append({"chat_id": int(method.chat_id),
                              "user_id": user_id})
        state = self._state_for(user_id)
        was_banned = state.status in ("kicked", "banned")
        if was_banned:
            # Unban removes the ban so the user may join again, but Telegram
            # never returns them to the chat automatically: they become an
            # absent ``left`` participant, not a member.
            mutable = self._mutable_state(user_id)
            mutable.status = "left"
            mutable.is_member = False
            mutable.until_date = 0
            mutable.permissions = {}
            mutable.prior_status = "left"
            self.members[user_id] = "left"
            result_status = "left"
            result_until = 0
        else:
            # A non-banned member/restricted/left participant keeps their
            # actual membership; unban never resurrects or alters it.
            result_status = state.status
            result_until = int(state.until_date)
        self._emit("unban_applied", user_id=user_id,
                   status=result_status, until_date=result_until)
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
        participant = self._person(user_id)
        override = self.member_states.get(user_id)
        if self._is_owner(user_id):
            # The configured owner is always the creator, never overwritten
            # by a membership mutation.
            return VirtualMemberState(
                user_id=user_id, status="creator", is_member=True,
                until_date=0, permissions={},
                first_name=participant.first_name or f"U{user_id}",
                last_name=participant.last_name,
                username=participant.username,
                is_bot=participant.is_bot, prior_status="creator")
        if override is not None:
            role_status = override.status
            is_member = (bool(override.is_member)
                         and role_status in _MEMBER_STATUSES)
            if role_status in ("kicked", "banned", "left"):
                is_member = False
            if (role_status == "restricted"
                    and user_id in self.restricted_nonmembers):
                is_member = False
            if is_member != bool(override.is_member):
                return replace(override, is_member=is_member)
            return override
        if user_id in self.people:
            role_status = participant.status
            is_member = role_status in _MEMBER_STATUSES
            prior = "creator" if role_status == "creator" else "member"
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
        seed: int = 0, strict: bool = False,
        existing: VoteSimStack | None = None) -> VoteSimStack:
    """Build the real product graph with the virtual Telegram session."""
    if existing is not None:
        clock = existing.clock
        stack = await _base.build_stack(
            None, existing=existing,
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
            strict=strict)
        stack.session = session
        stack.bot.session = session
    _bind_virtual_clock(stack, clock)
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
    "moderation_target", "outbox_refunds", "personality_target",
    "publish_via_worker", "purchase", "restart",
]
