"""Canonical Telegram identity + chat-membership directory.

MODERATION-MTPROTO-IDENTITY-01 (2026-12-07).

The directory is the one place that keeps *who a Telegram user is* (global
identity) and *whether that user belongs to a particular chat* (membership).
It is deliberately separate from the pre-existing stores, without becoming a
second alias registry:

* ``users_meta`` continues to own activity/relationship statistics;
* configured aliases continue to live in ``summary_aliases``/chat params;
* this module adds identity facts (current username/display name) and
  membership facts, updated by Bot API events, message authors, targeted
  MTProto calls and background reconciliation.

Resolution never treats a historical username as proof, never iterates a
limited "recently active" list as the source of truth, and never fabricates a
``user_id`` from model text.  ``services.addressee_resolution`` consumes this
module; the MTProto transport lives in ``services.mtproto_identity``.
"""
from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from services.database import row_get

logger = logging.getLogger(__name__)

# Formal Telegram protocol token (not a semantic hint).
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{4,32}$")

# Membership statuses (Bot API / MTProto vocabulary).
STATUS_CREATOR = "creator"
STATUS_ADMINISTRATOR = "administrator"
STATUS_MEMBER = "member"
STATUS_RESTRICTED = "restricted"
STATUS_LEFT = "left"
STATUS_KICKED = "kicked"
STATUS_UNKNOWN = "unknown"

_MEMBER_STATUSES = frozenset({
    STATUS_CREATOR, STATUS_ADMINISTRATOR, STATUS_MEMBER, STATUS_RESTRICTED,
})
_ACTIVE_SQL_STATUSES = ("member", "restricted", "administrator", "creator")

SOURCE_BOT_EVENT = "bot_api_event"
SOURCE_BOT_MY_EVENT = "bot_api_my_chat_member"
SOURCE_MESSAGE_AUTHOR = "message_author"
SOURCE_MT_CALL = "mtproto_addressed"
SOURCE_MT_SYNC = "mtproto_full_sync"
SOURCE_MT_PARTIAL = "mtproto_partial_sync"
SOURCE_BOT_GET_MEMBER = "bot_api_get_chat_member"

# A verified addressed getParticipant/UserNotParticipant answer is the current
# per-user membership record, i.e. a live fact, not a partial roster sample.
# DatabaseService exposes the explicit ``authority`` override on
# upsert_tg_membership; use its live tier so a fresh addressed fact can
# reconcile a stale administrator, while message/partial observations stay
# below the demotion threshold.
ADDRESSED_FACT_AUTHORITY = 100

COMPLETENESS_FULL = "full"
COMPLETENESS_PARTIAL = "partial"
COMPLETENESS_FORBIDDEN = "forbidden"
COMPLETENESS_UNKNOWN = "unknown"
COMPLETENESS_ERROR = "error"

# Resolution statuses (explicit, so callers can distinguish causes).
RESOLVED = "resolved"
UNKNOWN_USER = "unknown_user"
NOT_MEMBER = "not_member"
AMBIGUOUS = "ambiguous"
SOURCE_UNAVAILABLE = "source_unavailable"
USERNAME_CHANGED = "username_changed"
NAME_CHANGED = "name_changed"
NOT_A_USER = "not_a_user"
NO_RIGHTS = "no_rights"
INVALID_USERNAME = "invalid_username"


@dataclass(frozen=True)
class IdentityMatch:
    """A real Telegram user confirmed to belong to the requested chat."""

    user_id: int
    username: str = ""
    name: str = ""
    is_bot: bool = False
    source: str = ""
    membership_status: str = ""
    confidence: float = 0.0


@dataclass(frozen=True)
class ResolutionResult:
    """Outcome of an explicit-identity lookup.

    ``status`` is one of the module ``RESOLVED``/``UNKNOWN_USER``/... codes;
    only ``RESOLVED`` carries a target.  ``actual_username`` lets a caller
    mention the current name after a username change without re-asking for
    the old one.
    """

    status: str
    match: IdentityMatch | None = None
    actual_username: str = ""
    reason: str = ""
    #: All real matching identities when ``status == AMBIGUOUS``.
    matches: tuple[IdentityMatch, ...] = ()

    @property
    def ok(self) -> bool:
        return self.match is not None and self.status == RESOLVED


# ── normalization helpers ───────────────────────────────────────────────────
def normalize_username(value: Any) -> str:
    return str(value or "").strip().lstrip("@").casefold()


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _display_name(first: Any, last: Any) -> str:
    return _clean(" ".join(filter(None, [str(first or ""), str(last or "")])))


def _status_value(member: Any) -> str:
    status = getattr(member, "status", "")
    value = getattr(status, "value", status)
    if isinstance(value, str):
        return value
    return str(value or "")


def _is_member_value(member: Any, status: str) -> bool | None:
    explicit = getattr(member, "is_member", None)
    if explicit is not None:
        return bool(explicit)
    if status in _MEMBER_STATUSES:
        return True
    if status in (STATUS_LEFT, STATUS_KICKED):
        return False
    return None


def _banned_identity_allowed(status: str, allow_banned: bool) -> bool:
    """A live-verified ban is a membership state, not an unknown identity.

    A reverse action (unban) needs the canonical name/username/id of a known
    participant whose current status is exactly ``kicked``/``banned``.  Only
    that state is admitted; a participant who left and an identity that was
    never known in this chat keep the honest ``not_member`` answer.
    """
    return bool(allow_banned and status in (STATUS_KICKED, "banned"))


_RIGHTS_ATTRS = (
    "can_be_edited", "can_manage_chat", "can_delete_messages",
    "can_manage_video_chats", "can_restrict_members", "can_promote_members",
    "can_change_info", "can_invite_users", "can_post_stories",
    "can_edit_stories", "can_delete_stories", "can_post_messages",
    "can_edit_messages", "can_pin_messages", "can_manage_topics",
    "can_send_messages", "can_send_audios", "can_send_documents",
    "can_send_photos", "can_send_videos", "can_send_video_notes",
    "can_send_voice_notes", "can_send_polls", "can_send_other_messages",
    "can_add_web_page_previews", "can_manage_direct_messages",
)


def rights_json(member: Any) -> str:
    """Compact available-rights snapshot from a Bot API ChatMember.

    Only booleans that Telegram actually returned are stored; no inference.
    """
    data: dict[str, bool] = {}
    permissions = getattr(member, "permissions", None)
    for name in _RIGHTS_ATTRS:
        value = getattr(member, name, None)
        if value is None and permissions is not None:
            value = getattr(permissions, name, None)
        if isinstance(value, bool):
            data[name] = value
    return json.dumps(data, sort_keys=True) if data else ""


def _bot_flag(value: Any) -> bool | None:
    """Read a real Telegram "is this a bot" flag, or ``None``.

    aiogram's ``TelegramObject`` (including ``User``) exposes a ``bot``
    attribute that is the *bound Bot instance* (a ``BotContextController``),
    not the Telegram bot flag.  While the Dispatcher processes an update every
    such object is bound to the running bot, so a truthy ``user.bot`` says
    nothing about the account.  Only a real boolean/SQLite 0-1 value is a
    Telegram fact; a controller/context object is not.
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, int):      # SQLite/JSON 0/1
        return bool(value)
    return None


def user_facts(user: Any) -> dict:
    """Normalize aiogram/Telethon-ish user object to identity facts."""
    if user is None:
        return {}
    if isinstance(user, Mapping):
        uid = user.get("id") or user.get("user_id")
        if "is_bot" in user:
            is_bot = _bot_flag(user.get("is_bot")) or False
        else:
            is_bot = _bot_flag(user.get("bot")) or False
        return {
            "user_id": int(uid) if uid else 0,
            "username": _clean(user.get("username")),
            "first_name": _clean(user.get("first_name")),
            "last_name": _clean(user.get("last_name")),
            "is_bot": is_bot,
            "access_hash": int(user.get("access_hash") or 0),
        }
    uid = getattr(user, "id", None)
    # aiogram ``User`` exposes an explicit ``is_bot`` bool.  Telethon's raw
    # ``User`` has no ``is_bot`` and exposes the boolean ``bot`` flag instead.
    # Never fall back to ``user.bot`` on an aiogram object: there it is the
    # bound Bot controller (see ``_bot_flag``), not a Telegram fact.
    if hasattr(user, "is_bot"):
        is_bot = _bot_flag(getattr(user, "is_bot")) or False
    else:
        is_bot = _bot_flag(getattr(user, "bot", None)) or False
    return {
        "user_id": int(uid) if uid else 0,
        "username": _clean(getattr(user, "username", "")),
        "first_name": _clean(getattr(user, "first_name", "")),
        "last_name": _clean(getattr(user, "last_name", "")),
        "is_bot": is_bot,
        "access_hash": int(getattr(user, "access_hash", 0) or 0),
    }


def _row_get(row: Any, key: str) -> Any:
    try:
        return row_get(row, key)
    except Exception:      # noqa: BLE001 — plain-dict rows are supported too
        try:
            return row[key]
        except Exception:  # noqa: BLE001
            return None


def _membership_version(row: Mapping[str, Any] | None):
    """Scoped version of one canonical membership row (observation guard)."""
    if row is None:
        return None
    return (
        int(_row_get(row, "generation") or 0),
        int(_row_get(row, "updated_at") or 0),
        str(_row_get(row, "status") or ""),
        _row_get(row, "is_member"),
        str(_row_get(row, "rights_json") or ""),
        str(_row_get(row, "source") or ""),
        int(_row_get(row, "authority") or 0),
    )


def _membership_fact_from_row(row: Mapping[str, Any],
                              user: Any = None) -> dict:
    status = str(_row_get(row, "status") or STATUS_UNKNOWN)
    is_member = _row_get(row, "is_member")
    return {
        "status": status,
        "is_member": None if is_member is None else bool(is_member),
        "rights": str(_row_get(row, "rights_json") or ""),
        "source": str(_row_get(row, "source") or ""),
        "verified": status in (STATUS_CREATOR, STATUS_ADMINISTRATOR,
                               STATUS_MEMBER, STATUS_RESTRICTED,
                               STATUS_LEFT, STATUS_KICKED),
        "user": user,
    }


# ── persistence façade (works with/without MTProto) ────────────────────────
async def persist_identity(db, user: Any, *,
                           source: str = "",
                           confidence: float = 0.0,
                           now: int | None = None) -> dict:
    facts = user_facts(user)
    uid = int(facts.get("user_id") or 0)
    if db is None or uid <= 0:
        return facts
    try:
        await db.upsert_tg_identity(
            uid, username=facts.get("username", ""),
            first_name=facts.get("first_name", ""),
            last_name=facts.get("last_name", ""),
            is_bot=facts.get("is_bot"),
            access_hash=facts.get("access_hash") or None,
            source=source, confidence=confidence, now=now)
    except Exception:      # noqa: BLE001 — identity write must not break chat
        logger.warning("[identity] upsert failed | user_id=%s | source=%s",
                       uid, source, exc_info=True)
    return facts


class MembershipPersistenceError(RuntimeError):
    """A CAS membership write failed at the storage layer (not a CAS loss)."""


async def persist_membership(db, chat_id: int, user: Any, *,
                             status: str | None = None,
                             is_member: bool | None = None,
                             rights: str | None = None,
                             clear_rights: bool = False,
                             authority: int = 0,
                             source: str = "",
                             confidence: float = 0.0,
                             now: int | None = None,
                             expected_generation: int | None = None,
                             expected_absent: bool = False) -> bool:
    """Persist one membership fact; returns the CAS application result.

    ``expected_generation`` / ``expected_absent`` are forwarded to the
    canonical storage boundary so the check and mutation are atomic there.
    """
    facts = user_facts(user)
    uid = int(facts.get("user_id") or 0)
    if db is None or uid <= 0 or int(chat_id or 0) == 0:
        return False
    try:
        return bool(await db.upsert_tg_membership(
            int(chat_id), uid, status=status, is_member=is_member,
            rights_json=rights, clear_rights=clear_rights,
            authority=authority, source=source, confidence=confidence, now=now,
            expected_generation=expected_generation,
            expected_absent=expected_absent))
    except Exception as exc:      # noqa: BLE001
        logger.warning("[membership] upsert failed | chat=%s user=%s",
                       chat_id, uid, exc_info=True)
        if expected_generation is not None or expected_absent:
            # A CAS caller must distinguish a storage failure from a
            # successful zero-row conditional update; False is only a loss.
            raise MembershipPersistenceError("membership_write_failed") from exc
        return False


class ParticipantDirectory:
    """Process-wide registry façade + resolution.

    ``mtproto`` is a duck-typed port (``services.mtproto_identity``).  It may
    be ``None``/unavailable: observation and Bot API resolution keep working,
    which is what makes ordinary conversation independent of MTProto.
    """

    def __init__(self, db=None, *, bot=None, mtproto=None):
        self.db = db
        self.bot = bot
        self.mtproto = mtproto

    def bind(self, *, db=None, bot=None, mtproto=None) -> None:
        if db is not None:
            self.db = db
        if bot is not None:
            self.bot = bot
        if mtproto is not None:
            self.mtproto = mtproto

    # ── observation (no network) ───────────────────────────────────────────
    async def observe_user(self, user: Any, *, chat_id: int | None = None,
                           status: str | None = None,
                           is_member: bool | None = None,
                           rights: str | None = None,
                           clear_rights: bool = False,
                           authority: int = 0,
                           source: str = SOURCE_BOT_EVENT,
                           confidence: float = 0.6) -> None:
        await persist_identity(self.db, user, source=source,
                               confidence=confidence)
        if chat_id is not None and (
                status is not None or is_member is not None or rights
                or clear_rights):
            await persist_membership(
                self.db, int(chat_id), user, status=status, is_member=is_member,
                rights=rights, clear_rights=clear_rights, authority=authority,
                source=source, confidence=confidence)

    async def observe_message(self, message: Any) -> None:
        """Record the real author of an ordinary message (Bot API update).

        Also records the author of a replied-to message: that user was a real
        author in this chat even if they have not written anything recently.
        """
        if message is None or self.db is None:
            return
        reply = getattr(message, "reply_to_message", None)
        reply_user = getattr(reply, "from_user", None) if reply is not None else None
        if reply_user is not None and getattr(reply_user, "id", None) \
                and getattr(reply, "sender_chat", None) is None:
            # A reply may point at a former member or a forwarded/old author:
            # it is identity evidence only, never current membership.
            await self.observe_user(
                reply_user, source=SOURCE_MESSAGE_AUTHOR, confidence=0.5)
        # Channel/anonymous posts are not a user identity.
        if getattr(message, "sender_chat", None) is not None:
            return
        user = getattr(message, "from_user", None)
        if user is None or not getattr(user, "id", None):
            return
        # Message authorship updates identity only.  Membership/status/rights
        # come from chat_member/get_chat_member/MTProto sync, which cannot be
        # downgraded by an ordinary message.
        await self.observe_user(
            user, source=SOURCE_MESSAGE_AUTHOR, confidence=0.6)

    async def observe_chat_member(self, event: Any, *, is_my: bool = False
                                  ) -> None:
        """Record a Bot API ``chat_member``/``my_chat_member`` update."""
        if event is None or self.db is None:
            return
        chat = getattr(event, "chat", None)
        chat_id = int(getattr(chat, "id", 0) or 0)
        new_member = getattr(event, "new_chat_member", None)
        user = getattr(new_member, "user", None)
        if user is None or chat_id == 0:
            return
        status = _status_value(new_member)
        is_member = _is_member_value(new_member, status)
        # aiogram's ChatMemberUpdated has no ``event_type``; the handler knows
        # which update type it is.  Keep the attribute fallback for callers
        # that pass a wrapper with the label.
        is_my = bool(is_my) or (
            str(getattr(event, "event_type", "") or "") == "my_chat_member")
        membership_chat = chat_id if chat_id < 0 else None
        rights = rights_json(new_member)
        await self.observe_user(
            user, chat_id=membership_chat, status=status, is_member=is_member,
            rights=rights, clear_rights=(not rights and status not in (
                STATUS_CREATOR, STATUS_ADMINISTRATOR)),
            source=(SOURCE_BOT_MY_EVENT if is_my else SOURCE_BOT_EVENT),
            confidence=0.95)
        # Bot gained access/permissions in a chat → schedule an initial sync.
        if is_my and is_member and chat_id < 0 and self.mtproto is not None:
            requester = getattr(self.mtproto, "request_sync", None)
            if callable(requester):
                try:
                    await requester(chat_id, reason="bot_joined")
                except Exception:      # noqa: BLE001
                    logger.warning("[identity] sync request failed | chat=%s",
                                   chat_id, exc_info=True)

    # ── resolution ─────────────────────────────────────────────────────────
    async def _membership_record(self, chat_id: int,
                                 user_id: int) -> dict | None:
        if self.db is None:
            return None
        try:
            return await self.db.get_tg_membership(int(chat_id), int(user_id))
        except Exception:      # noqa: BLE001
            return None

    async def _has_active_obligation(self, chat_id: int,
                                     user_id: int) -> bool:
        """Whether a live shop moderation obligation still owns this user."""
        try:
            from services import moderation_deferred
            return await moderation_deferred.active_obligation_exists(
                self.db, chat_id=int(chat_id), user_id=int(user_id))
        except Exception:      # noqa: BLE001 — no proof = not allowed
            return False

    async def _membership_for(self, chat_id: int, user_id: int) -> dict | None:
        """Live Bot API check first; MTProto fallback; DB last (marked)."""
        getter = getattr(self.bot, "get_chat_member", None) if self.bot else None
        no_rights = False
        if callable(getter):
            try:
                member = await getter(chat_id=int(chat_id),
                                      user_id=int(user_id))
                if member is not None:
                    # A Bot API call that returns nothing is not an absence
                    # proof: fall through to MTProto/registry.
                    status = _status_value(member)
                    is_member = _is_member_value(member, status)
                    rights = rights_json(member)
                    await persist_identity(
                        self.db, getattr(member, "user", None),
                        source=SOURCE_BOT_GET_MEMBER, confidence=0.95)
                    await persist_membership(
                        self.db, int(chat_id), getattr(member, "user", None),
                        status=status, is_member=is_member,
                        rights=rights, clear_rights=(
                            not rights and status not in (
                                STATUS_CREATOR, STATUS_ADMINISTRATOR)),
                        source=SOURCE_BOT_GET_MEMBER, confidence=0.95)
                    return {"status": status, "is_member": is_member,
                            "source": SOURCE_BOT_GET_MEMBER, "verified": True,
                            "user": getattr(member, "user", None)}
            except Exception as exc:      # noqa: BLE001
                if _is_not_member_error(exc):
                    await persist_membership(
                        self.db, int(chat_id), {"id": int(user_id)},
                        status=STATUS_LEFT, is_member=False, clear_rights=True,
                        source=SOURCE_BOT_GET_MEMBER, confidence=0.9)
                    return {"status": STATUS_LEFT, "is_member": False,
                            "source": SOURCE_BOT_GET_MEMBER, "verified": True}
                if _is_permission_error(exc):
                    no_rights = True
                logger.info("[identity] get_chat_member unavailable | chat=%s",
                            chat_id, exc_info=True)
        if self.mtproto is not None:
            checker = getattr(self.mtproto, "membership_fact", None)
            if callable(checker):
                # Capture a DB-backed version before the addressed call.  The
                # guard is intentionally in the store, not an in-process lock:
                # a newer authoritative event (possibly from another process)
                # must not be overwritten by an older in-flight snapshot.
                baseline = await self._membership_record(
                    int(chat_id), int(user_id))
                try:
                    fact = await checker(int(chat_id), int(user_id))
                except Exception:      # noqa: BLE001
                    fact = None
                if fact:
                    # A verified addressed fact is authoritative for this one
                    # user. Persist it through the same canonical membership
                    # owner as the Bot API branch so registry readers cannot
                    # keep contradicting a fresh trusted answer. Unknown or
                    # unavailable answers never reach this branch, so they
                    # cannot be mistaken for absence.
                    status = str(fact.get("status") or STATUS_UNKNOWN)
                    if fact.get("verified") and status in (
                            STATUS_CREATOR, STATUS_ADMINISTRATOR,
                            STATUS_MEMBER, STATUS_RESTRICTED,
                            STATUS_LEFT, STATUS_KICKED):
                        rights = str(fact.get("rights") or "")
                        # Empty rights on an admin/creator constructor can mean
                        # "Telegram supplied no rights vector" (e.g.
                        # ChatParticipantAdmin), not "no permissions".  Do not
                        # re-attest an old snapshot under fresh provenance.
                        rights_known = bool(fact.get("rights_known", True))
                        clear_rights = bool(not rights or not rights_known)
                        if self.db is not None:
                            await persist_identity(
                                self.db, fact.get("user"),
                                source=SOURCE_MT_CALL, confidence=0.99)
                            expected_generation = None
                            if baseline is not None:
                                expected_generation = int(
                                    _row_get(baseline, "generation") or 0)
                            try:
                                applied = await persist_membership(
                                    self.db, int(chat_id),
                                    fact.get("user") or {"id": int(user_id)},
                                    status=status,
                                    is_member=fact.get("is_member"),
                                    rights=rights or None,
                                    clear_rights=clear_rights,
                                    authority=ADDRESSED_FACT_AUTHORITY,
                                    source=SOURCE_MT_CALL, confidence=0.99,
                                    expected_generation=expected_generation,
                                    expected_absent=(baseline is None))
                            except MembershipPersistenceError:
                                # Storage failure is not a CAS loss. Do not
                                # certify the unchanged cached row; the
                                # addressed producer fact itself is a fresh
                                # live observation, but persistence is
                                # explicitly unconfirmed.
                                fact["persisted"] = False
                                return fact
                            if not applied:
                                # The atomic CAS refused a stale snapshot
                                # (newer observation or concurrent insert).
                                # Do not return stale live data: report the
                                # fresh canonical row instead.
                                current = await self._membership_record(
                                    int(chat_id), int(user_id))
                                if current is not None:
                                    return _membership_fact_from_row(
                                        current, fact.get("user"))
                                fact["verified"] = False
                                return fact
                    return fact
        row = None
        if self.db is not None:
            try:
                row = await self.db.get_tg_membership(int(chat_id),
                                                      int(user_id))
            except Exception:      # noqa: BLE001
                row = None
        if row is not None:
            status = str(row.get("status") or STATUS_UNKNOWN)
            is_member = row.get("is_member")
            result = {"status": status,
                      "is_member": None if is_member is None else bool(is_member),
                      "source": str(row.get("source") or ""),
                      "verified": False}
            if no_rights:
                result["error"] = NO_RIGHTS
            return result
        if no_rights:
            return {"status": STATUS_UNKNOWN, "is_member": None,
                    "source": "", "verified": False, "error": NO_RIGHTS}
        return None

    async def resolve_username(self, username: str, chat_id: int, *,
                               allow_banned: bool = False,
                               allow_absent: bool = False
                               ) -> ResolutionResult:
        token = _clean(username).lstrip("@")
        if not token or not USERNAME_RE.match(token):
            return ResolutionResult(INVALID_USERNAME)
        norm = normalize_username(token)
        identity_user = None
        source = ""
        username_verified = False
        # 1) Current canonical username (not history) from the local registry.
        if self.db is not None:
            try:
                rows = await self.db.find_tg_identities_by_username(norm)
            except Exception:      # noqa: BLE001
                rows = []
            if len(rows) > 1:
                return ResolutionResult(AMBIGUOUS)
            if rows:
                identity_user = rows[0]
                source = "registry"
        # 2) Authoritative current mapping from Telegram (bots may call it).
        resolved = None
        source_failed = False
        if self.mtproto is not None:
            resolver = getattr(self.mtproto, "resolve_username", None)
            if callable(resolver):
                try:
                    resolved = await resolver(token)
                except Exception:      # noqa: BLE001 — handled as unavailable
                    logger.info("[identity] resolveUsername unavailable")
                    source_failed = True
                    resolved = None
            else:
                source_failed = True
        if resolved is not None and resolved.get("kind") == "none":
            # Telegram authoritatively says the username is currently free;
            # a historical owner is still only a search hint below.
            resolved = None
        elif resolved is not None:
            if resolved.get("kind") != "user":
                return ResolutionResult(NOT_A_USER,
                                        actual_username=str(
                                            resolved.get("username") or ""))
            current_norm = normalize_username(resolved.get("username"))
            if current_norm and current_norm != norm:
                # The token belongs to somebody else now; never treat the old
                # username as the requested identity.
                return ResolutionResult(USERNAME_CHANGED,
                                        actual_username=str(
                                            resolved.get("username") or ""))
            identity_user = dict(resolved)
            source = "contacts.resolveUsername"
            username_verified = True
            await persist_identity(
                self.db, identity_user, source=SOURCE_MT_CALL,
                confidence=0.99)
        probe_failed = False
        no_rights_seen = False
        if identity_user is None and self.db is not None:
            # Historical username is a search hint only: use it to find the
            # candidate uid, then verify the *current* username through a live
            # Bot API/MTProto membership fact. The old name alone never wins.
            try:
                history = await self.db.find_tg_identities_by_username_history(
                    norm)
            except Exception:      # noqa: BLE001
                history = []
            for row in history:
                uid = int(row.get("user_id") or 0)
                if uid <= 0:
                    continue
                # The stored current username is a local hint, not live proof.
                local_current = _clean(_row_get(row, "username"))
                if local_current and normalize_username(local_current) != norm:
                    return ResolutionResult(USERNAME_CHANGED,
                                            actual_username=local_current)
                membership = await self._membership_for(int(chat_id), uid)
                if membership is not None and \
                        membership.get("error") == NO_RIGHTS:
                    no_rights_seen = True
                    probe_failed = True
                    continue
                if membership is None or not membership.get("verified"):
                    probe_failed = True
                    continue
                user = membership.get("user")
                if user is None:
                    # No live entity means the *current* username cannot be
                    # checked; a historical/local hint alone is not proof.
                    probe_failed = True
                    continue
                current = _clean(getattr(user, "username", "")) or local_current
                if current and normalize_username(current) == norm:
                    identity_user = dict(row)
                    identity_user.update({
                        "user_id": uid, "username": current,
                        "first_name": getattr(user, "first_name", "") or "",
                        "last_name": getattr(user, "last_name", "") or "",
                        "is_bot": bool(getattr(user, "is_bot", False)),
                    })
                    source = "history+live"
                    username_verified = True
                    break
                if current and normalize_username(current) != norm:
                    return ResolutionResult(USERNAME_CHANGED,
                                            actual_username=current)
        if identity_user is None:
            if no_rights_seen:
                return ResolutionResult(NO_RIGHTS)
            if source_failed or probe_failed:
                return ResolutionResult(SOURCE_UNAVAILABLE)
            if self.mtproto is None:
                return ResolutionResult(SOURCE_UNAVAILABLE)
            return ResolutionResult(UNKNOWN_USER)
        uid = int(_row_get(identity_user, "user_id")
                  or _row_get(identity_user, "id") or 0)
        if uid <= 0:
            return ResolutionResult(UNKNOWN_USER)
        membership = await self._membership_for(int(chat_id), uid)
        if membership is None:
            return ResolutionResult(SOURCE_UNAVAILABLE)
        if membership.get("error") == NO_RIGHTS:
            return ResolutionResult(NO_RIGHTS)
        status = str(membership.get("status") or STATUS_UNKNOWN)
        is_member = membership.get("is_member")
        if not membership.get("verified"):
            # A stale local row (even one that says "left") is not proof of
            # current membership and must not be reported as absence.
            return ResolutionResult(SOURCE_UNAVAILABLE)
        if is_member is False or status in (STATUS_LEFT, STATUS_KICKED):
            if not _banned_identity_allowed(status, allow_banned):
                if not (allow_absent and status == STATUS_LEFT
                        and await self._has_active_obligation(
                            int(chat_id), int(uid))):
                    return ResolutionResult(NOT_MEMBER)
        if bool(_row_get(identity_user, "is_bot")):
            return ResolutionResult(NOT_A_USER)
        live_user = membership.get("user")
        if not username_verified:
            if live_user is None:
                # Membership is known, but without a live entity the stored
                # username remains an unverified hint.
                return ResolutionResult(SOURCE_UNAVAILABLE)
            live_username = _clean(getattr(live_user, "username", ""))
            if normalize_username(live_username) != norm:
                # The registry/historical token is stale; the live entity has
                # a different (possibly empty) current username.
                return ResolutionResult(USERNAME_CHANGED,
                                        actual_username=live_username)
        username_current = _clean(
            _row_get(identity_user, "username") or token).lstrip("@")
        name = _display_name(_row_get(identity_user, "first_name"),
                             _row_get(identity_user, "last_name"))
        return ResolutionResult(
            RESOLVED,
            match=IdentityMatch(
                user_id=uid, username=username_current, name=name,
                is_bot=False, source=source, membership_status=status,
                confidence=float(membership.get("confidence") or
                                 (0.99 if membership.get("verified") else 0.7))),
            actual_username=username_current)

    async def _alias_user_ids(self, chat_id: int, name: str) -> list[int]:
        """User ids whose confirmed chat alias matches ``name`` (existing map).

        Reuses the per-chat ``AliasResolver`` (global + chat override); it is
        not a second registry and it never invents an identity.  A name shared
        by several user ids stays ambiguous and is not resolved here.
        """
        try:
            from services.summary_aliases import build_alias_resolver
            resolver = await build_alias_resolver(int(chat_id))
            aliases = dict(resolver.aliases or {})
        except Exception:      # noqa: BLE001 — no alias layer is not an error
            logger.info("[identity] alias layer unavailable | chat=%s",
                        chat_id, exc_info=True)
            return []
        target = " ".join(str(name or "").split()).casefold()
        if not target:
            return []
        found: list[int] = []
        for uid_raw, alias in aliases.items():
            try:
                uid = int(uid_raw)
            except (TypeError, ValueError):
                continue
            if " ".join(str(alias or "").split()).casefold() == target:
                found.append(uid)
        return sorted(set(found))

    async def resolve_display_name(self, value: str, chat_id: int, *,
                                   allow_banned: bool = False,
                                   allow_absent: bool = False
                                   ) -> ResolutionResult:
        name = _clean(value)
        if not name:
            return ResolutionResult(UNKNOWN_USER)
        rows: list = []
        if self.db is not None:
            finder = getattr(self.db, "find_tg_chat_identities_by_name", None)
            if not callable(finder):
                finder = getattr(self.db, "find_tg_chat_members_by_name", None)
            if callable(finder):
                try:
                    rows = await finder(int(chat_id), name)
                except Exception:      # noqa: BLE001
                    logger.info("[identity] display-name lookup unavailable | "
                                "chat=%s", chat_id, exc_info=True)
                    return ResolutionResult(SOURCE_UNAVAILABLE)
        if len(rows) > 1:
            # The same surface name belongs to several identities: do not merge
            # them by text; ask which participant is meant.
            matches = tuple(
                IdentityMatch(
                    user_id=int(row.get("user_id") or 0),
                    username=_clean(row.get("username")).lstrip("@"),
                    name=_display_name(row.get("first_name"),
                                       row.get("last_name")),
                    is_bot=bool(row.get("is_bot")),
                    membership_status=str(
                        row.get("membership_status") or ""),
                    confidence=float(row.get("confidence") or 0.7))
                for row in rows if int(row.get("user_id") or 0) > 0)
            return ResolutionResult(AMBIGUOUS, matches=matches)
        row = rows[0] if rows else None
        uid = int((row or {}).get("user_id") or 0) or None
        if uid is None:
            # A confirmed historical alias/old name tied to exactly one real
            # user_id is a valid identity key; verify the current identity and
            # membership by that id instead of requiring the current display
            # name to still match.  Ambiguous/unconfirmed aliases are refused
            # above.
            alias_ids = await self._alias_user_ids(int(chat_id), name)
            if len(alias_ids) > 1:
                return ResolutionResult(AMBIGUOUS)
            if len(alias_ids) == 1:
                uid = alias_ids[0]
        if uid is None or uid <= 0:
            return ResolutionResult(UNKNOWN_USER)
        membership = await self._membership_for(int(chat_id), uid)
        if membership is None:
            return ResolutionResult(SOURCE_UNAVAILABLE)
        if membership.get("error") == NO_RIGHTS:
            return ResolutionResult(NO_RIGHTS)
        is_member = membership.get("is_member")
        status = str(membership.get("status") or STATUS_UNKNOWN)
        if not membership.get("verified"):
            return ResolutionResult(SOURCE_UNAVAILABLE)
        if is_member is False or status in (STATUS_LEFT, STATUS_KICKED):
            if not _banned_identity_allowed(status, allow_banned):
                if not (allow_absent and status == STATUS_LEFT
                        and await self._has_active_obligation(
                            int(chat_id), int(uid))):
                    return ResolutionResult(NOT_MEMBER)
        live_user = membership.get("user")
        if live_user is None:
            return ResolutionResult(SOURCE_UNAVAILABLE)
        live_name = _display_name(
            getattr(live_user, "first_name", ""),
            getattr(live_user, "last_name", ""))
        live_username = _clean(getattr(live_user, "username", ""))
        # The authoritative id is resolved; a changed current display name is
        # a historical alias, not a reason to reject the confirmed identity.
        stored_row = row or {}
        return ResolutionResult(
            RESOLVED,
            match=IdentityMatch(
                user_id=uid,
                username=(live_username or
                          _clean(stored_row.get("username")).lstrip("@")),
                name=(live_name or
                      _display_name(stored_row.get("first_name"),
                                    stored_row.get("last_name")) or name),
                is_bot=bool(stored_row.get("is_bot")
                            or getattr(live_user, "is_bot", False)),
                source=("registry" if row is not None else "alias"),
                membership_status=status,
                confidence=float(stored_row.get("confidence") or 0.7)))

    # ── diagnostics / manual resync ────────────────────────────────────────
    async def resolve_user_id(self, value: str, chat_id: int, *,
                              allow_banned: bool = False,
                              allow_absent: bool = False
                              ) -> ResolutionResult:
        """Resolve an explicit formal Telegram user id.

        The id must come from the actual user input or authoritative Telegram
        data, never from a model-invented number, and it is accepted only when
        the server can prove the user exists and belongs to the chat.  A bare
        number is not interpreted as an id by this method unless the caller
        already knows (from the clarification state) that the user supplied a
        Telegram id; the value is still verified here.
        """
        token = str(value or "").strip().lstrip("@")
        if not token.isdigit():
            return ResolutionResult(UNKNOWN_USER)
        uid = int(token)
        if uid <= 0:
            return ResolutionResult(UNKNOWN_USER)
        membership = await self._membership_for(int(chat_id), uid)
        if membership is None:
            return ResolutionResult(SOURCE_UNAVAILABLE)
        if membership.get("error") == NO_RIGHTS:
            return ResolutionResult(NO_RIGHTS)
        status = str(membership.get("status") or STATUS_UNKNOWN)
        is_member = membership.get("is_member")
        if not membership.get("verified"):
            # Without a live/verified membership fact the id cannot be proven
            # applicable to this chat; do not report absence.
            return ResolutionResult(SOURCE_UNAVAILABLE)
        if is_member is False or status in (STATUS_LEFT, STATUS_KICKED):
            if not _banned_identity_allowed(status, allow_banned):
                if not (allow_absent and status == STATUS_LEFT
                        and await self._has_active_obligation(
                            int(chat_id), int(uid))):
                    return ResolutionResult(NOT_MEMBER)
        live_user = membership.get("user")
        if live_user is None:
            return ResolutionResult(SOURCE_UNAVAILABLE)
        if bool(getattr(live_user, "is_bot", False)):
            return ResolutionResult(NOT_A_USER)
        identity = None
        if self.db is not None:
            getter = getattr(self.db, "get_tg_identity", None)
            if callable(getter):
                try:
                    identity = await getter(uid)
                except Exception:      # noqa: BLE001
                    identity = None
        stored = identity or {}
        return ResolutionResult(
            RESOLVED,
            match=IdentityMatch(
                user_id=uid,
                username=_clean(
                    stored.get("username")
                    or getattr(live_user, "username", "")).lstrip("@"),
                name=_display_name(
                    stored.get("first_name")
                    or getattr(live_user, "first_name", ""),
                    stored.get("last_name")
                    or getattr(live_user, "last_name", "")),
                is_bot=False, source="telegram_id",
                membership_status=status, confidence=0.99))

    async def chat_snapshot(self, chat_id: int) -> dict:
        state = None
        known_count = 0
        try:
            state = await self.db.get_tg_chat_sync_state(int(chat_id))
        except Exception:      # noqa: BLE001
            state = None
        try:
            known_count = await self.db.count_tg_memberships(int(chat_id))
        except Exception:      # noqa: BLE001
            known_count = 0
        mt_state = _safe_state(self.mtproto)
        telegram_count = None
        if state is not None:
            telegram_count = state.get("telegram_count")
        return {
            "chat_id": int(chat_id),
            "mtproto": mt_state,
            "known_participants": int(known_count),
            "telegram_participants": (int(telegram_count)
                                      if telegram_count is not None else None),
            "last_sync_at": int((state or {}).get("last_sync_at") or 0),
            "last_attempt_at": int((state or {}).get("last_attempt_at") or 0),
            "completeness": str((state or {}).get("completeness")
                                or COMPLETENESS_UNKNOWN),
            "reason": str((state or {}).get("reason") or ""),
            "retry_after_at": int((state or {}).get("retry_after_at") or 0),
            "peer_known": bool((state or {}).get("peer_json")),
            "can_resync": bool(self.mtproto is not None
                               and getattr(self.mtproto, "available", False)),
        }

    async def resync(self, chat_id: int) -> dict:
        snapshot = await self.chat_snapshot(int(chat_id))
        if self.mtproto is None or not getattr(self.mtproto, "available", False):
            snapshot["requested"] = False
            snapshot["request_reason"] = "mtproto_unavailable"
            return snapshot
        scheduler = getattr(self.mtproto, "schedule_sync", None)
        if callable(scheduler):
            started = bool(scheduler(int(chat_id), reason="manual"))
            snapshot["requested"] = started
            snapshot["request_reason"] = "" if started else "already_running"
            return snapshot
        syncer = getattr(self.mtproto, "sync_chat", None)
        if not callable(syncer):
            snapshot["requested"] = False
            snapshot["request_reason"] = "sync_unsupported"
            return snapshot
        try:
            await syncer(int(chat_id), reason="manual")
            snapshot = await self.chat_snapshot(int(chat_id))
            if snapshot.get("reason") == "flood_wait":
                snapshot["requested"] = False
                snapshot["request_reason"] = "flood_wait"
            else:
                snapshot["requested"] = True
            return snapshot
        except Exception:      # noqa: BLE001 — honest reason, no fake success
            logger.warning("[identity] manual sync failed | chat=%s",
                           chat_id, exc_info=True)
            snapshot = await self.chat_snapshot(int(chat_id))
            snapshot["requested"] = False
            snapshot["request_reason"] = "sync_failed"
            return snapshot


def _is_not_member_error(exc: Exception) -> bool:
    """Only a Telegram *Bad Request* proves absence; network errors do not."""
    name = exc.__class__.__name__
    if name not in ("TelegramBadRequest", "BadRequest", "TelegramNotFound"):
        return False
    text = str(exc).casefold()
    return any(token in text for token in (
        "user not found", "participant_id_invalid", "user_not_participant",
        "member not found", "not a member"))


def _is_permission_error(exc: Exception) -> bool:
    """Bot lacks the right to inspect membership (not an absence proof)."""
    if exc.__class__.__name__ in ("TelegramForbiddenError", "Forbidden"):
        return True
    text = str(exc).casefold()
    return any(token in text for token in (
        "not enough rights", "chat_admin_required", "administrator rights",
        "have no rights"))


def _safe_state(mtproto) -> dict:
    if mtproto is None:
        return {"state": "disabled"}
    try:
        state = mtproto.state()
        if isinstance(state, Mapping):
            return dict(state)
    except Exception:      # noqa: BLE001
        pass
    return {"state": "unknown"}


# ── process singleton used by handlers/web/resolver ────────────────────────
_runtime: ParticipantDirectory | None = None


def set_runtime(service: ParticipantDirectory | None) -> None:
    global _runtime
    _runtime = service


def get_runtime() -> ParticipantDirectory | None:
    return _runtime


def get_directory() -> ParticipantDirectory | None:
    """Alias kept explicit for consumers that read diagnostics."""
    return _runtime


async def observe_message(message: Any) -> None:
    runtime = _runtime
    if runtime is not None:
        await runtime.observe_message(message)


async def observe_chat_member(event: Any, *, is_my: bool = False) -> None:
    runtime = _runtime
    if runtime is not None:
        await runtime.observe_chat_member(event, is_my=is_my)


async def resolve_explicit(value: str, kind: str, *, chat_id: int,
                           db=None, bot=None, mtproto=None,
                           allow_banned: bool = False,
                           allow_absent: bool = False,
                           strict_username: bool = False) -> ResolutionResult:
    """Resolve a model-named username/display name against real server data.

    ``kind`` is a formal selector: ``"username"`` or ``"name"``.  A directory
    runtime (if bound to the same db) is preferred so live Bot API checks and
    MTProto calls use one configured client; otherwise a temporary façade is
    built from the supplied dependencies.

    ``allow_banned`` is a caller opt-in for a reverse action (unban): a known
    chat identity whose *live* status is a ban is still returned, with that
    status in ``match.membership_status``.  The default keeps reporting such an
    identity as ``not_member``.  It never revives an unknown user or a person
    who left.
    """
    runtime = _runtime
    # Fill missing dependencies from the process runtime, but never override
    # an explicitly supplied db/bot/mtproto.  This is the same canonical
    # directory, not a second registry.
    resolved_db = db if db is not None else getattr(runtime, "db", None)
    resolved_bot = bot if bot is not None else getattr(runtime, "bot", None)
    resolved_mtproto = (mtproto if mtproto is not None
                        else getattr(runtime, "mtproto", None))
    runtime = ParticipantDirectory(
        resolved_db, bot=resolved_bot, mtproto=resolved_mtproto)
    if not str(value or "").strip():
        return ResolutionResult(UNKNOWN_USER)
    kind_norm = str(kind or "").strip().casefold()
    if kind_norm == "username":
        result = await runtime.resolve_username(
            value, int(chat_id), allow_banned=allow_banned, allow_absent=allow_absent)
        if result.status in (RESOLVED, AMBIGUOUS, NO_RIGHTS):
            # Identity resolved, or the answer is formally ambiguous / the
            # bot has no right to inspect membership: complete answers.
            return result
        if strict_username:
            # An explicit @username is a formal account token: an unresolved
            # handle is never substituted by a display-name/alias match.
            return result
        # The named token may be a display name, nickname, old name or chat
        # alias rather than a Telegram username: names and usernames can refer
        # to one person.  A global account that owns the token is not evidence
        # about *this chat*; the chat-scoped full identity directory is.  The
        # display-name/alias lookup resolves against all known chat identities
        # (never the compact prompt sample) and confirms the candidate's
        # current membership through the same live getChatMember seam.
        named = await runtime.resolve_display_name(
            value, int(chat_id), allow_banned=allow_banned,
            allow_absent=allow_absent)
        if named.status in (RESOLVED, AMBIGUOUS):
            return named
        if named.status in (SOURCE_UNAVAILABLE, NO_RIGHTS):
            # The chat-scoped identity check could not be completed (unread
            # catalog, membership could not be proven, or Forbidden).  A
            # formal username hit outside this chat must not be turned into
            # "this participant is not in chat" while the chat directory
            # cannot be read: report the typed unavailable state instead.
            return named
        if named.status == NOT_MEMBER:
            # The token matches a known chat identity and that identity's
            # absence is live-verified.
            return named
        # named.status == UNKNOWN_USER: the full chat-scoped lookup completed
        # and found no identity by that name/alias.  The formal username
        # answer (including a verified non-member) then stands.
        return result
    if kind_norm in ("user_id", "id"):
        return await runtime.resolve_user_id(
            value, int(chat_id), allow_banned=allow_banned,
            allow_absent=allow_absent)
    return await runtime.resolve_display_name(
        value, int(chat_id), allow_banned=allow_banned,
            allow_absent=allow_absent)


__all__ = [
    "IdentityMatch", "ParticipantDirectory", "ResolutionResult",
    "STATUS_ADMINISTRATOR", "STATUS_CREATOR", "STATUS_KICKED", "STATUS_LEFT",
    "STATUS_MEMBER", "STATUS_RESTRICTED", "STATUS_UNKNOWN",
    "NAME_CHANGED", "NO_RIGHTS", "USERNAME_RE", "COMPLETENESS_FULL",
    "COMPLETENESS_PARTIAL",
    "COMPLETENESS_FORBIDDEN", "COMPLETENESS_UNKNOWN", "COMPLETENESS_ERROR",
    "SOURCE_BOT_EVENT", "SOURCE_BOT_MY_EVENT", "SOURCE_MESSAGE_AUTHOR",
    "SOURCE_MT_CALL", "SOURCE_MT_SYNC", "SOURCE_MT_PARTIAL",
    "get_directory", "get_runtime", "normalize_username", "observe_chat_member",
    "observe_message", "persist_identity", "persist_membership",
    "resolve_explicit", "rights_json", "set_runtime", "user_facts",
]
