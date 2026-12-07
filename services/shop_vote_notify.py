"""Notification coordinator for adaptive shop votes.

The coordinator is part of the single vote lifecycle (``ShopVoteLifecycle`` /
``ShopVoteLifecycleWorker``), not a separate campaign:

* the structured vote policy (``policy.notification``) chooses the strategy;
  this module never infers meaning from text;
* recipients are only verified current chat members / administrators and the
  vote addressee; a username is used when Telegram confirms it, otherwise a
  ``text_mention`` entity with the verified ``user_id``;
* messages are neutral, go to the vote chat only, and never to private chats;
* delivery is crash-safe: ``shop_vote_notifications`` is a per-chunk outbox in
  the same ``ShopVoteStore`` (same SQLite file, no second store);
* mass mentions are at-most-once: an ambiguous outcome is terminally failed and
  reported, never automatically repeated; a plain message gets bounded retry;
* coverage is explicit: a partial roster or a failed chunk is recorded as a gap
  instead of being presented as a full delivery.

Strategy mapping from the approved contract (r5, section 2.6):

===========  ===================  ==========  ==================================
class        minimum              character   quiet hours
===========  ===================  ==========  ==================================
light        ``none``             soft        no mentions/pin, poll silent
moderate     ``recently_active``  preference  no mentions/pin, poll silent
serious      ``known_members``    hard        notification is delivered
severe       ``broad_chat``       hard        notification is delivered
===========  ===================  ==========  ==================================
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Awaitable, Callable, Mapping, Sequence

from services import hot_config as hot
from services import shop_votes as votes
from services.shop_votes import (
    DECISION_POLL,
    ShopVoteStore,
    VoteRecord,
    decision_mode_of,
)

logger = logging.getLogger(__name__)

SEVERITY_LIGHT = "light"
SEVERITY_MODERATE = "moderate"
SEVERITY_SERIOUS = "serious"
SEVERITY_SEVERE = "severe"
SEVERITIES = (SEVERITY_LIGHT, SEVERITY_MODERATE, SEVERITY_SERIOUS,
              SEVERITY_SEVERE)

STRATEGY_NONE = "none"
STRATEGY_RECENTLY_ACTIVE = "recently_active"
STRATEGY_KNOWN_MEMBERS = "known_members"
STRATEGY_BROAD_CHAT = "broad_chat"
STRATEGIES = (STRATEGY_NONE, STRATEGY_RECENTLY_ACTIVE,
              STRATEGY_KNOWN_MEMBERS, STRATEGY_BROAD_CHAT)

_STRATEGY_RANK = {name: idx for idx, name in enumerate(STRATEGIES)}
_CLASS_MINIMUM = {
    SEVERITY_LIGHT: STRATEGY_NONE,
    SEVERITY_MODERATE: STRATEGY_RECENTLY_ACTIVE,
    SEVERITY_SERIOUS: STRATEGY_KNOWN_MEMBERS,
    SEVERITY_SEVERE: STRATEGY_BROAD_CHAT,
}
_HARD_CLASSES = {SEVERITY_SERIOUS, SEVERITY_SEVERE}

STEP_NOTIFY = "notify"
STEP_REMINDER = "reminder"
DELIVERY_PLAIN = "plain"
DELIVERY_MENTION_BATCH = "mention_batch"
REMINDER_NONE = "none"
REMINDER_ONCE = "once_before_close"
REMINDER_STRATEGIES = (REMINDER_NONE, REMINDER_ONCE)

#: Telegram Bot API physical message limit is 4096 characters.  The safe
#: packing budget keeps room for the neutral preamble and entity overhead.
MESSAGE_CHAR_LIMIT = 4096
MESSAGE_SAFE_BUDGET = 3800

#: Telegram username syntax (formal protocol token, not a semantic hint).
_USERNAME_OK = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_")

NOTIFY_TEXT = (
    "Голосование открыто. Вопрос, условия и срок — в сообщении с опросом. "
    "Участие добровольное.")
REMINDER_TEXT = (
    "Напоминание: голосование скоро завершится. Вопрос и условия — "
    "в сообщении с опросом.")

_SETTING_DEFAULTS = {
    "shop.votes.notify.enabled": True,
    "shop.votes.notify.allow_mass_mentions": True,
    "shop.votes.notify.allow_pin": True,
    "shop.votes.notify.require_minimum": True,
    "shop.votes.notify.reminder_allowed": True,
    "shop.votes.notify.reminder_lead_seconds": 900,
    "shop.votes.notify.reminder_min_poll_seconds": 600,
    "shop.votes.notify.recent_window_seconds": 3600,
    "shop.votes.notify.quiet_hours": "",
    "shop.votes.notify.max_attempts": 3,
    "shop.votes.notify.claim_stale_seconds": 120,
    "shop.votes.notify.finalize_grace_seconds": 120,
    "shop.votes.notify.send_interval_seconds": 3,
}
#: Публичный alias для scoped resolver; словарь остаётся единственным
#: источником дефолтов уведомлений.
NOTIFY_SETTING_DEFAULTS = _SETTING_DEFAULTS


# ── structured policy ──────────────────────────────────────────────────
def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return bool(value)
    if isinstance(value, str):
        token = value.strip().lower()
        if token in ("1", "true", "on", "yes", "enabled"):
            return True
        if token in ("0", "false", "off", "no", "disabled"):
            return False
    return default


def _as_int(value: Any, default: int, *, minimum: int = 0) -> int:
    if isinstance(value, bool):
        return default
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return number if number >= minimum else default


def _as_text(value: Any, default: str = "") -> str:
    text = str(value or "").strip()
    return text or default


def _severity_of(mapping: Mapping[str, Any] | None) -> str:
    """Formal severity field of a structured notification policy."""
    if not isinstance(mapping, Mapping) or not mapping:
        return ""
    return _as_text(mapping.get("severity") or mapping.get("class")).lower()


@dataclass(frozen=True)
class NotificationPolicy:
    """Structured notification policy frozen for one vote."""

    severity: str
    minimum: str
    allow_mass_mentions: bool = True
    allow_pin: bool = True
    require_minimum: bool = True
    enabled: bool = True
    reminder_allowed: bool = True
    reminder_lead_seconds: int = 900
    reminder_min_poll_seconds: int = 600
    recent_window_seconds: int = 3600
    quiet_hours: str = ""
    max_attempts: int = 3
    claim_stale_seconds: int = 120
    finalize_grace_seconds: int = 120
    send_interval_seconds: int = 3
    eligible_voters: int | None = None
    opens_at: int = 0
    addressee_user_id: int | None = None
    addressee_username: str = ""
    pin_important: bool = False
    reminder_strategy: str = REMINDER_NONE
    valid: bool = True
    invalid_reason: str = ""

    @property
    def hard_minimum(self) -> bool:
        return self.severity in _HARD_CLASSES

    @property
    def block_on_undelivered(self) -> bool:
        # An invalid policy cannot prove that the hard minimum was waived:
        # e.g. ``require_minimum: "no"`` is coerced to False but stays
        # invalid.  Only a valid explicit ``false`` may open the gate.
        return bool(self.hard_minimum
                    and (self.require_minimum or not self.valid))

    @classmethod
    def from_vote(cls, vote: VoteRecord, *,
                  settings: Callable[[str, Any], Any] | None = None
                  ) -> "NotificationPolicy | None":
        mapping = vote.notification
        if not isinstance(mapping, Mapping) or not mapping:
            return None
        return cls.from_mapping(mapping, vote=vote, settings=settings)

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, Any], *,
                     vote: VoteRecord | None = None,
                     settings: Callable[[str, Any], Any] | None = None
                     ) -> "NotificationPolicy | None":
        read = settings or _default_setting
        severity = _severity_of(mapping)
        if severity not in SEVERITIES:
            return None
        invalid: list[str] = []
        class_minimum = _CLASS_MINIMUM[severity]
        requested_raw = mapping.get("strategy")
        if requested_raw is None:
            requested_raw = mapping.get("notification_strategy")
        if requested_raw is None:
            requested_raw = mapping.get("minimum")
        if requested_raw is None:
            requested = class_minimum
        else:
            requested = _as_text(requested_raw).lower()
            if requested == "broad":
                requested = STRATEGY_BROAD_CHAT
            if requested == "plain":
                # Delivery kind used by the outbox for a message without
                # mentions; the policy vocabulary is the contract's `none`.
                requested = STRATEGY_NONE
            if requested not in STRATEGIES:
                invalid.append("notification_strategy")
                requested = class_minimum
        # The class minimum is a floor: a policy cannot lower it.
        if _STRATEGY_RANK[requested] < _STRATEGY_RANK[class_minimum]:
            requested = class_minimum
        defaults = _SETTING_DEFAULTS
        keyword = {
            "enabled": _SETTING_DEFAULTS["shop.votes.notify.enabled"],
            "allow_mass_mentions":
                _SETTING_DEFAULTS["shop.votes.notify.allow_mass_mentions"],
            "allow_pin": _SETTING_DEFAULTS["shop.votes.notify.allow_pin"],
            "require_minimum":
                _SETTING_DEFAULTS["shop.votes.notify.require_minimum"],
            "reminder_allowed":
                _SETTING_DEFAULTS["shop.votes.notify.reminder_allowed"],
            "reminder_lead_seconds":
                _SETTING_DEFAULTS[
                    "shop.votes.notify.reminder_lead_seconds"],
            "reminder_min_poll_seconds":
                _SETTING_DEFAULTS[
                    "shop.votes.notify.reminder_min_poll_seconds"],
            "recent_window_seconds":
                _SETTING_DEFAULTS[
                    "shop.votes.notify.recent_window_seconds"],
            "quiet_hours": _SETTING_DEFAULTS[
                "shop.votes.notify.quiet_hours"],
            "max_attempts": _SETTING_DEFAULTS[
                "shop.votes.notify.max_attempts"],
            "claim_stale_seconds": _SETTING_DEFAULTS[
                "shop.votes.notify.claim_stale_seconds"],
            "finalize_grace_seconds": _SETTING_DEFAULTS[
                "shop.votes.notify.finalize_grace_seconds"],
            "send_interval_seconds": _SETTING_DEFAULTS[
                "shop.votes.notify.send_interval_seconds"],
        }
        # Explicit structured policy wins over the global setting.
        for key in keyword:
            if key in mapping:
                keyword[key] = mapping[key]
            else:
                keyword[key] = read(f"shop.votes.notify.{key}",
                                    defaults[f"shop.votes.notify.{key}"])
        for key in ("enabled", "allow_mass_mentions", "allow_pin",
                    "require_minimum", "reminder_allowed"):
            if key in mapping and not isinstance(mapping[key], bool):
                invalid.append(key)
        pin_important = False
        if "pin_important" in mapping:
            raw_pin = mapping["pin_important"]
            if isinstance(raw_pin, bool):
                pin_important = raw_pin
            else:
                invalid.append("pin_important")
        reminder_strategy = REMINDER_NONE
        if "reminder_strategy" in mapping:
            raw_reminder = _as_text(mapping["reminder_strategy"]).lower()
            if raw_reminder in REMINDER_STRATEGIES:
                reminder_strategy = raw_reminder
            else:
                invalid.append("reminder_strategy")
        quiet_text = _as_text(keyword["quiet_hours"])
        if quiet_text and _parse_quiet_hours(quiet_text) is None:
            invalid.append("quiet_hours")
        eligible = mapping.get("eligible_voters")
        if eligible is None and vote is not None:
            eligible = vote.intent.get("eligible_voters")
        addressee = mapping.get("addressee_user_id")
        addressee_username = _as_text(mapping.get("addressee_username"))
        if vote is not None:
            intent = vote.intent or {}
            if addressee is None:
                addressee = intent.get("target_user_id")
            if not addressee_username:
                addressee_username = _as_text(
                    intent.get("target_username"))
        try:
            addressee_id = int(addressee) if addressee else None
        except (TypeError, ValueError):
            addressee_id = None
        if addressee_id is not None and addressee_id <= 0:
            addressee_id = None
        eligible_voters = None
        try:
            if eligible is not None:
                eligible_voters = max(0, int(eligible))
        except (TypeError, ValueError):
            eligible_voters = None
        opens_at = 0
        try:
            opens_at = int(mapping.get("opens_at") or 0)
        except (TypeError, ValueError):
            opens_at = 0
        if opens_at <= 0 and vote is not None:
            opens_at = int(vote.created_at or 0)
        invalid_reason = ",".join(dict.fromkeys(invalid))
        return cls(
            severity=severity,
            minimum=requested,
            allow_mass_mentions=_as_bool(
                keyword["allow_mass_mentions"],
                defaults["shop.votes.notify.allow_mass_mentions"]),
            allow_pin=_as_bool(
                keyword["allow_pin"],
                defaults["shop.votes.notify.allow_pin"]),
            require_minimum=_as_bool(
                keyword["require_minimum"],
                defaults["shop.votes.notify.require_minimum"]),
            enabled=bool(not invalid) and _as_bool(
                keyword["enabled"], defaults["shop.votes.notify.enabled"]),
            reminder_allowed=_as_bool(
                keyword["reminder_allowed"],
                defaults["shop.votes.notify.reminder_allowed"]),
            reminder_lead_seconds=_as_int(
                keyword["reminder_lead_seconds"],
                defaults["shop.votes.notify.reminder_lead_seconds"],
                minimum=1),
            reminder_min_poll_seconds=_as_int(
                keyword["reminder_min_poll_seconds"],
                defaults["shop.votes.notify.reminder_min_poll_seconds"],
                minimum=0),
            recent_window_seconds=_as_int(
                keyword["recent_window_seconds"],
                defaults["shop.votes.notify.recent_window_seconds"],
                minimum=1),
            quiet_hours=quiet_text,
            max_attempts=_as_int(
                keyword["max_attempts"],
                defaults["shop.votes.notify.max_attempts"], minimum=1),
            claim_stale_seconds=_as_int(
                keyword["claim_stale_seconds"],
                defaults["shop.votes.notify.claim_stale_seconds"],
                minimum=1),
            finalize_grace_seconds=_as_int(
                keyword["finalize_grace_seconds"],
                defaults["shop.votes.notify.finalize_grace_seconds"],
                minimum=0),
            send_interval_seconds=_as_int(
                keyword["send_interval_seconds"],
                defaults["shop.votes.notify.send_interval_seconds"],
                minimum=0),
            eligible_voters=eligible_voters,
            opens_at=opens_at,
            addressee_user_id=addressee_id,
            addressee_username=addressee_username,
            pin_important=pin_important,
            reminder_strategy=reminder_strategy,
            valid=not invalid,
            invalid_reason=invalid_reason,
        )


def _default_setting(key: str, default: Any) -> Any:
    return hot.get(key, default)


# ── recipients, chunks and entities ────────────────────────────────────
@dataclass(frozen=True)
class Recipient:
    user_id: int
    username: str = ""
    first_name: str = ""
    is_bot: bool = False
    source: str = ""

    @property
    def mention_text(self) -> str:
        username = self.username
        if username and _valid_username(username):
            return "@" + username
        name = " ".join(str(self.first_name or "").split())
        return name or "участник"


def _valid_username(value: str) -> bool:
    text = str(value or "")
    return (4 <= len(text) <= 32
            and all(ch in _USERNAME_OK for ch in text))


def _utf16_len(value: str) -> int:
    return len(str(value).encode("utf-16-le")) // 2


@dataclass(frozen=True)
class _Chunk:
    text: str
    entities: tuple[dict[str, Any], ...]
    recipients: tuple[int, ...]
    delivery_kind: str


def _build_chunks(text: str, recipients: Sequence[Recipient], *,
                  delivery_kind: str) -> list[_Chunk]:
    if not recipients:
        return [_Chunk(text=text, entities=(), recipients=(),
                       delivery_kind=DELIVERY_PLAIN)]
    tokens = [(item, item.mention_text) for item in recipients]
    chunks: list[_Chunk] = []
    current: list[tuple[Recipient, str, int]] = []
    current_len = _utf16_len(text) + 2

    def flush() -> None:
        nonlocal current, current_len
        if not current:
            return
        body = " ".join(token for _, token, _ in current)
        full_text = f"{text}\n\n{body}"
        entities = []
        offset = _utf16_len(text) + 2
        for item, token, _ in current:
            length = _utf16_len(token)
            if item.username and _valid_username(item.username):
                entities.append({"type": "mention", "offset": offset,
                                 "length": length})
            else:
                entities.append({"type": "text_mention", "offset": offset,
                                 "length": length,
                                 "user_id": int(item.user_id),
                                 "first_name": item.first_name or "участник"})
            offset += length + 1
        chunks.append(_Chunk(
            text=full_text, entities=tuple(entities),
            recipients=tuple(int(item.user_id) for item, _, _ in current),
            delivery_kind=delivery_kind))
        current = []
        current_len = _utf16_len(text) + 2

    for item, token in tokens:
        token_len = _utf16_len(token)
        extra = token_len + (1 if current else 0)
        if current and current_len + extra > MESSAGE_SAFE_BUDGET:
            flush()
            extra = token_len
        current.append((item, token, token_len))
        current_len += extra
    flush()
    return chunks


def _entities_from_payload(payload: Mapping[str, Any]) -> list[Any] | None:
    raw = payload.get("entities") or []
    if not raw:
        return None
    try:
        from aiogram.types import MessageEntity, User
    except Exception:      # pragma: no cover - aiogram import failure
        return None
    entities = []
    for item in raw:
        try:
            kind = str(item.get("type") or "")
            offset = int(item.get("offset") or 0)
            length = int(item.get("length") or 0)
            if kind == "text_mention":
                entities.append(MessageEntity(
                    type="text_mention", offset=offset, length=length,
                    user=User(id=int(item["user_id"]), is_bot=False,
                              first_name=str(item.get("first_name")
                                             or "участник"))))
            else:
                entities.append(MessageEntity(
                    type="mention", offset=offset, length=length))
        except Exception:      # noqa: BLE001 - one bad entity must not block
            continue
    return entities or None


# ── outbox delivery ────────────────────────────────────────────────────
def _classify_error(exc: Exception) -> tuple[str, int | None]:
    retry_after = getattr(exc, "retry_after", None)
    if retry_after is None:
        response = getattr(exc, "response", None)
        parameters = getattr(response, "parameters", None)
        retry_after = getattr(parameters, "retry_after", None)
    if retry_after is not None:
        try:
            return "flood", max(1, int(float(retry_after)))
        except (TypeError, ValueError):
            return "flood", 1
    status = getattr(exc, "status_code", None)
    if status is None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
    if status is not None:
        try:
            code = int(status)
        except (TypeError, ValueError):
            code = 0
        if 400 <= code < 500:
            return "reject", None
    name = type(exc).__name__
    if name in ("TelegramBadRequest", "TelegramForbiddenError",
                "TelegramNotFound", "TelegramUnauthorizedError",
                "TelegramConflictError", "TelegramEntityTooLarge"):
        return "reject", None
    return "unknown", None


class ShopVoteNotifier:
    """Plan and deliver notification steps for the vote lifecycle."""

    def __init__(self, *, store: ShopVoteStore, bot, db=None,
                 now_fn: Callable[[], int] | None = None,
                 settings: Callable[[str, Any], Any] | Mapping[str, Any]
                 | None = None,
                 timezone_resolver: Callable[[int], str] | None = None,
                 scope_loader: Callable[[int], Awaitable[Any]] | None = None
                 ) -> None:
        self._store = store
        self._bot = bot
        self._db = db
        self._now = now_fn or (lambda: int(time.time()))
        self._settings = settings
        self._timezone_resolver = timezone_resolver
        # Loads the chat-scoped catalog before the sync policy builder reads
        # notification settings. Without this a restarted worker could build
        # the policy from global defaults even though the chat has overrides.
        self._scope_loader = scope_loader

    async def _warm_scope(self, chat_id: int | None) -> None:
        if self._scope_loader is None or chat_id is None:
            return
        try:
            await self._scope_loader(int(chat_id))
        except Exception:      # noqa: BLE001 — no scope load, global fallback
            logger.warning(
                "[shop-vote-notify] scoped settings load failed | chat=%s",
                chat_id, exc_info=True)

    # -- public lifecycle hooks ------------------------------------------
    async def on_published(self, vote: VoteRecord, *, now: int | None = None
                           ) -> dict[str, Any]:
        moment = int(now if now is not None else self._now())
        await self._warm_scope(vote.chat_id)
        policy = self._policy(vote)
        if policy is None:
            return {"planned": 0, "reason": "no_notification_policy"}
        if decision_mode_of(vote.intent) != DECISION_POLL:
            return {"planned": 0, "reason": "no_poll"}
        inserted = await self._plan_step(vote, STEP_NOTIFY, policy, moment)
        return {"planned": inserted, "severity": policy.severity,
                "minimum": policy.minimum}

    async def ensure_reminder(self, vote: VoteRecord, *,
                              now: int | None = None) -> int:
        moment = int(now if now is not None else self._now())
        await self._warm_scope(vote.chat_id)
        policy = self._policy(vote)
        if policy is None or not policy.enabled:
            return 0
        if (policy.reminder_strategy != REMINDER_ONCE
                or not policy.reminder_allowed):
            return 0
        if decision_mode_of(vote.intent) != DECISION_POLL:
            return 0
        if int(vote.closes_at or 0) <= moment:
            return 0
        marker = (vote.notification or {}).get("reminder")
        if isinstance(marker, Mapping) and marker.get("skipped"):
            return 0
        if vote.reminded_at is not None:
            return 0
        if await asyncio.to_thread(
                self._store.notification_rows, vote.vote_id, STEP_REMINDER):
            return 0
        opens_at = int(policy.opens_at or vote.created_at or 0)
        closes_at = int(vote.closes_at)
        if closes_at - opens_at < policy.reminder_min_poll_seconds:
            return 0
        due = closes_at - policy.reminder_lead_seconds
        if due <= opens_at:
            # The poll is shorter than the lead: the initial notification
            # already plays the reminder role; do not duplicate it.
            return 0
        if moment < due:
            return 0
        inserted = await self._plan_step(vote, STEP_REMINDER, policy, moment)
        if inserted == 0:
            await asyncio.to_thread(
                self._store.merge_notification_json, vote.vote_id,
                {"reminder": {"skipped": True, "reason": "not_planned"}})
        return inserted

    async def tick(self, *, limit: int = 10, now: int | None = None
                   ) -> dict[str, Any]:
        moment = int(now if now is not None else self._now())
        # The lifecycle worker shares the event loop with user turns. Every
        # store call is a blocking SQLite operation (BEGIN IMMEDIATE waits for
        # its busy timeout under contention), so run the synchronous store work
        # in a worker thread: an external writer must never freeze message
        # handling, and this tick must not hold the loop while waiting.
        cancelled = await asyncio.to_thread(
            self._store.cancel_terminal_notifications)
        stale_default = _as_int(
            _default_setting("shop.votes.notify.claim_stale_seconds",
                             _SETTING_DEFAULTS[
                                 "shop.votes.notify.claim_stale_seconds"]),
            _SETTING_DEFAULTS["shop.votes.notify.claim_stale_seconds"],
            minimum=1)
        stale = await asyncio.to_thread(
            self._store.recover_stale_notifications, moment - stale_default)
        for row in stale:
            await self._attention(
                str(row["vote_id"]), f"{row['step']}_delivery_unknown",
                "mass mention may have been sent; not repeated")
        planned_reminders = 0
        planned_notify = 0
        open_votes = await asyncio.to_thread(
            self._store.open_votes_with_notifications)
        for vote in open_votes:
            await self._warm_scope(vote.chat_id)
            policy = self._policy(vote)
            if policy is None:
                continue
            if not await asyncio.to_thread(
                    self._store.notification_rows, vote.vote_id, STEP_NOTIFY):
                coverage = (vote.notification or {}).get("coverage") or {}
                if not coverage.get("strategy_used"):
                    try:
                        planned_notify += await self._plan_step(
                            vote, STEP_NOTIFY, policy, moment)
                    except Exception:      # noqa: BLE001
                        logger.warning(
                            "[shop-vote-notify] notify planning failed | "
                            "vote=%s", vote.vote_id, exc_info=True)
            try:
                planned_reminders += await self.ensure_reminder(
                    vote, now=moment)
            except Exception:      # noqa: BLE001 - one vote cannot stop tick
                logger.warning("[shop-vote-notify] reminder planning failed | "
                               "vote=%s", vote.vote_id, exc_info=True)
        sent: list[str] = []
        failed: list[str] = []
        retried: list[str] = []
        processed_chats: set[int] = set()
        for _ in range(max(1, int(limit))):
            row = await asyncio.to_thread(
                self._store.claim_notification, moment,
                exclude_chat_ids=processed_chats)
            if row is None:
                break
            processed_chats.add(int(row["chat_id"]))
            outcome = await self._deliver(row, moment)
            vote = await asyncio.to_thread(self._store.get,
                                           str(row["vote_id"]))
            policy = self._policy(vote) if vote is not None else None
            interval = max(1, int(policy.send_interval_seconds
                                  if policy is not None else _SETTING_DEFAULTS[
                                      "shop.votes.notify.send_interval_seconds"]))
            await asyncio.to_thread(
                self._store.pace_notifications,
                int(row["chat_id"]), not_before=moment + interval)
            key = f"{row['vote_id']}:{row['step']}:{row['chunk_index']}"
            if outcome == "sent":
                sent.append(key)
            elif outcome == "failed":
                failed.append(key)
            elif outcome in ("retry", "flood"):
                retried.append(key)
        for vote_id in {item.split(":", 1)[0]
                        for item in sent + failed + retried}:
            await self._refresh_markers(vote_id)
        open_votes = await asyncio.to_thread(
            self._store.open_votes_with_notifications)
        for vote in open_votes:
            await self._refresh_markers(vote.vote_id)
        return {"cancelled": cancelled, "stale_failed": len(stale),
                "notify_planned": planned_notify,
                "reminders_planned": planned_reminders,
                "sent": sent, "failed": failed, "retried": retried}

    def _deadline_gate(self, vote: VoteRecord, grace_seconds: int, *,
                       now: int | None = None) -> str:
        moment = int(now if now is not None else self._now())
        deadline = int(vote.closes_at or 0) + int(grace_seconds)
        return "undelivered" if moment >= deadline else "wait"

    def finalize_gate(self, vote: VoteRecord, *,
                      now: int | None = None) -> str:
        """Return ``ok`` / ``wait`` / ``undelivered`` for the approval gate.

        A non-empty structured policy without a recognised severity cannot be
        proven to be a light/moderate one, so the poll gate fails closed after
        the grace window.  The integrator must pass the policy's severity
        (derived deterministically from capability + effect); this module never
        infers a class from text.
        """
        if decision_mode_of(vote.intent) != DECISION_POLL:
            return "ok"
        notification = vote.notification
        policy = self._policy(vote)
        if policy is None:
            if isinstance(notification, Mapping) and notification \
                    and _severity_of(notification) not in SEVERITIES:
                logger.warning(
                    "[shop-vote-notify] notification policy has no recognised "
                    "severity; failing approval closed | vote=%s",
                    vote.vote_id)
                grace = _as_int(
                    notification.get("finalize_grace_seconds"),
                    self._setting(
                        "shop.votes.notify.finalize_grace_seconds",
                        _SETTING_DEFAULTS[
                            "shop.votes.notify.finalize_grace_seconds"]),
                    minimum=0)
                return self._deadline_gate(vote, grace, now=now)
            return "ok"
        if not policy.block_on_undelivered:
            return "ok"
        rows = self._store.notification_rows(vote.vote_id, STEP_NOTIFY)
        delivered_mention = any(
            str(row["state"]) == "sent"
            and str(row["delivery_kind"]) == DELIVERY_MENTION_BATCH
            for row in rows)
        if delivered_mention:
            # Partial delivery of a real mention batch is enough: the result
            # is reported with an explicit coverage gap, never as full
            # delivery. A plain row does not satisfy a hard minimum.
            return "ok"
        # Only a plain row at most: the hard minimum was not delivered.
        return self._deadline_gate(
            vote, policy.finalize_grace_seconds, now=now)

    def coverage_for(self, vote_id: str) -> dict[str, Any]:
        vote = self._store.get(vote_id)
        if vote is None:
            return {}
        meta = dict(vote.notification or {})
        coverage = dict(meta.get("coverage") or {})
        notify = self._store.notification_summary(vote_id, STEP_NOTIFY)
        reminder = self._store.notification_summary(vote_id, STEP_REMINDER)
        sent = notify["sent"] + reminder["sent"]
        failed = notify["failed"] + reminder["failed"]
        pending = notify["pending"] + reminder["pending"]
        sending = notify["sending"] + reminder["sending"]
        cancelled = notify["cancelled"] + reminder["cancelled"]
        gap = bool(coverage.get("gap"))
        partial = bool(gap or failed or (
            sent > 0 and (pending or sending or cancelled)))
        return {
            **coverage,
            "gap": gap,
            "partial": partial,
            "sent": sent,
            "failed": failed,
            "pending": pending,
            "sending": sending,
            "cancelled": cancelled,
            "notify": notify,
            "reminder": reminder,
        }

    async def cancel(self, vote_id: str, *,
                     reason: str = "vote_terminal") -> int:
        return await asyncio.to_thread(
            self._store.cancel_notifications, vote_id, reason=reason)

    # -- policy / roster ------------------------------------------------
    def _setting(self, key: str, default: Any,
                 chat_id: int | None = None) -> Any:
        settings = self._settings
        if callable(settings):
            if chat_id is not None:
                try:
                    return settings(int(chat_id), key, default)
                except TypeError:
                    pass
            else:
                # ``ShopConfigResolver.setting_for`` is 3-arg.  Passing the
                # key as its first argument would make it parse the key as a
                # chat id (``ValueError``) on the no-chat finalize gate.
                try:
                    return settings(None, key, default)
                except TypeError:
                    pass
            return settings(key, default)
        if isinstance(settings, Mapping):
            return settings.get(key, default)
        return _default_setting(key, default)

    def _policy(self, vote: VoteRecord) -> NotificationPolicy | None:
        return NotificationPolicy.from_vote(
            vote, settings=lambda key, default: self._setting(
                key, default, int(vote.chat_id)))

    def _timezone(self, chat_id: int) -> str:
        if self._timezone_resolver is not None:
            try:
                return str(self._timezone_resolver(int(chat_id)) or "UTC")
            except Exception:      # noqa: BLE001
                return "UTC"
        try:
            from services.chat_clock import resolve_chat_timezone_sync
            zone, _source, _version = resolve_chat_timezone_sync(int(chat_id))
            return str(zone or "UTC")
        except Exception:      # noqa: BLE001 - honest UTC fallback
            return "UTC"

    def _quiet_at(self, chat_id: int, policy: NotificationPolicy,
                  moment: int) -> bool:
        window = _parse_quiet_hours(policy.quiet_hours)
        if window is None:
            return False
        zone = self._timezone(int(chat_id))
        try:
            from zoneinfo import ZoneInfo
            local = datetime.fromtimestamp(int(moment), tz=ZoneInfo(zone))
        except Exception:      # noqa: BLE001
            local = datetime.fromtimestamp(int(moment), tz=timezone.utc)
        minute = local.hour * 60 + local.minute
        start, end = window
        if start == end:
            return False
        if start < end:
            return start <= minute < end
        return minute >= start or minute < end

    def _in_quiet_hours(self, vote: VoteRecord, policy: NotificationPolicy,
                        moment: int) -> bool:
        return self._quiet_at(int(vote.chat_id), policy, moment)

    def poll_disable_notification(self, notification: Mapping[str, Any]
                                  | None, *, chat_id: int,
                                  now: int | None = None) -> bool:
        """Contract §2.6: quiet hours silence the poll only for light/moderate."""
        if not isinstance(notification, Mapping) or not notification:
            return False
        policy = NotificationPolicy.from_mapping(
            notification,
            settings=lambda key, default: self._setting(
                key, default, int(chat_id)))
        if policy is None:
            return False
        if policy.severity == SEVERITY_LIGHT:
            # §2.6: a light poll is published silently by contract, even when
            # the surrounding notification policy is disabled or invalid.
            return True
        if not policy.enabled:
            return False
        if policy.severity != SEVERITY_MODERATE:
            return False
        moment = int(now if now is not None else self._now())
        return self._quiet_at(int(chat_id), policy, moment)

    async def _meta_rows(self, vote: VoteRecord) -> list[dict]:
        if self._db is None:
            return []
        getter = getattr(self._db, "get_users_meta", None)
        if not callable(getter):
            return []
        try:
            rows = await getter(int(vote.chat_id))
        except Exception:      # noqa: BLE001 - roster stays partial, never invented
            logger.warning("[shop-vote-notify] users_meta unavailable | "
                           "chat=%s", vote.chat_id, exc_info=True)
            return []
        return [dict(row) for row in (rows or []) if isinstance(row, Mapping)]

    async def _administrators(self, vote: VoteRecord) -> dict[int, Any]:
        getter = getattr(self._bot, "get_chat_administrators", None)
        if not callable(getter):
            return {}
        try:
            try:
                rows = await getter(int(vote.chat_id), return_bots=True)
            except TypeError:
                rows = await getter(int(vote.chat_id))
        except Exception:      # noqa: BLE001 - admins are an optional source
            logger.warning("[shop-vote-notify] administrators unavailable | "
                           "chat=%s", vote.chat_id, exc_info=True)
            return {}
        result: dict[int, Any] = {}
        for item in rows or ():
            user = getattr(item, "user", None)
            if user is not None:
                result[int(user.id)] = user
        return result

    async def _resolve_recipients(
            self, vote: VoteRecord, policy: NotificationPolicy,
            strategy: str, moment: int) -> tuple[list[Recipient], dict]:
        stats = {"candidates": 0, "verified": 0, "excluded_nonmembers": 0,
                 "excluded_bots": 0, "unverified": 0, "no_identity": 0}
        if strategy == STRATEGY_NONE:
            return [], stats
        meta = await self._meta_rows(vote)
        admins = await self._administrators(vote)
        window_start = int(moment) - int(policy.recent_window_seconds)
        meta_by_id: dict[int, dict] = {}
        for row in meta:
            try:
                user_id = int(row.get("user_id"))
            except (TypeError, ValueError):
                continue
            meta_by_id[user_id] = row
        if strategy == STRATEGY_RECENTLY_ACTIVE:
            candidate_ids = {
                user_id for user_id, row in meta_by_id.items()
                if _as_int(row.get("last_seen"), 0, minimum=0) >= window_start}
        else:
            candidate_ids = set(meta_by_id)
            if strategy == STRATEGY_KNOWN_MEMBERS:
                candidate_ids.update(admins)
                if (policy.hard_minimum
                        and policy.addressee_user_id is not None):
                    candidate_ids.add(int(policy.addressee_user_id))
            elif strategy == STRATEGY_BROAD_CHAT:
                candidate_ids.update(admins)
                if policy.addressee_user_id is not None:
                    candidate_ids.add(int(policy.addressee_user_id))
        stats["candidates"] = len(candidate_ids)
        bot_id = getattr(self._bot, "id", None)
        recipients: list[Recipient] = []
        for user_id in sorted(candidate_ids):
            if bot_id is not None and int(user_id) == int(bot_id):
                stats["excluded_bots"] += 1
                continue
            try:
                member = await self._bot.get_chat_member(
                    chat_id=int(vote.chat_id), user_id=int(user_id))
            except Exception:      # noqa: BLE001 - no invented identity
                stats["unverified"] += 1
                continue
            status = str(getattr(getattr(member, "status", ""), "value",
                                 getattr(member, "status", "")) or "")
            allowed = status in ("creator", "administrator", "member") or (
                status == "restricted"
                and bool(getattr(member, "is_member", False)))
            if not allowed:
                stats["excluded_nonmembers"] += 1
                continue
            user = getattr(member, "user", None)
            if user is None:
                stats["no_identity"] += 1
                continue
            if bool(getattr(user, "is_bot", False)):
                stats["excluded_bots"] += 1
                continue
            username = str(getattr(user, "username", "") or "")
            first_name = " ".join(str(
                getattr(user, "first_name", "") or "").split())
            if not username and not first_name:
                stats["no_identity"] += 1
                continue
            recipients.append(Recipient(
                user_id=int(user_id), username=username,
                first_name=first_name, is_bot=False,
                source=("addressee"
                        if int(user_id) == policy.addressee_user_id
                        else ("administrator" if int(user_id) in admins
                              else "known_member"))))
            stats["verified"] += 1
        return recipients, stats

    # -- planning --------------------------------------------------------
    async def _plan_step(self, vote: VoteRecord, step: str,
                         policy: NotificationPolicy, moment: int) -> int:
        if await asyncio.to_thread(
                self._store.notification_rows, vote.vote_id, step):
            return 0
        composed = await self._compose(vote, step, policy, moment)
        if composed.get("skip"):
            reason = str(composed.get("reason") or "skipped")
            if step == STEP_REMINDER:
                await asyncio.to_thread(
                    self._store.merge_notification_json, vote.vote_id,
                    {"reminder": {"skipped": True, "reason": reason}})
            else:
                coverage = dict(composed.get("coverage") or {})
                coverage.setdefault("gap", True)
                coverage.setdefault("gap_reason", reason)
                coverage.setdefault("strategy_used", STRATEGY_NONE)
                coverage.setdefault("severity", policy.severity)
                coverage.setdefault("strategy_requested", policy.minimum)
                await asyncio.to_thread(
                    self._store.merge_notification_json, vote.vote_id,
                    {"coverage": coverage})
            await asyncio.to_thread(
                self._store.record_event, vote.vote_id,
                f"{step}_skipped", actor="system", detail=reason)
            return 0
        rows = []
        chunks = composed["chunks"]
        for index, chunk in enumerate(chunks):
            coverage = dict(composed["coverage"])
            coverage.update({
                "chunk_index": index,
                "chunk_count": len(chunks),
                "recipients": list(chunk.recipients),
                "delivery_kind": chunk.delivery_kind,
                "text": chunk.text,
                "entities": list(chunk.entities),
            })
            rows.append({
                "vote_id": vote.vote_id,
                "step": step,
                "chunk_index": index,
                "chunk_count": len(chunks),
                "chat_id": int(vote.chat_id),
                "delivery_kind": chunk.delivery_kind,
                "coverage": coverage,
            })
        inserted = await asyncio.to_thread(
            self._store.plan_notifications, rows)
        await asyncio.to_thread(self._store.merge_notification_json, vote.vote_id, {
            "coverage": composed["coverage"],
            f"{step}_planned_at": int(moment),
            "severity": policy.severity,
            "minimum": policy.minimum,
        })
        await asyncio.to_thread(
            self._store.record_event, vote.vote_id,
            f"{step}_planned", actor="system",
            detail=f"strategy={composed['coverage'].get('strategy_used')} "
                   f"chunks={len(chunks)} inserted={inserted}")
        return inserted

    async def _compose(self, vote: VoteRecord, step: str,
                       policy: NotificationPolicy, moment: int
                       ) -> dict[str, Any]:
        if not policy.enabled:
            reason = ("invalid_policy:" + policy.invalid_reason
                      if policy.invalid_reason else "notifications_disabled")
            return {"skip": True, "reason": reason,
                    "coverage": _skip_coverage(policy, reason)}
        strategy = policy.minimum
        quiet = self._in_quiet_hours(vote, policy, moment)
        gap_reason = ""
        quiet_suppressed = bool(
            quiet and policy.severity in (SEVERITY_LIGHT, SEVERITY_MODERATE)
            and strategy != STRATEGY_NONE)
        if quiet_suppressed:
            strategy = STRATEGY_NONE
            gap_reason = "quiet_hours"
        if (strategy == STRATEGY_BROAD_CHAT
                and not policy.allow_mass_mentions):
            strategy = STRATEGY_KNOWN_MEMBERS
            gap_reason = "mass_mentions_disallowed"
        recipients, stats = await self._resolve_recipients(
            vote, policy, strategy, moment)
        effective = strategy
        if not recipients and strategy != STRATEGY_NONE:
            if strategy == STRATEGY_RECENTLY_ACTIVE:
                fallback = STRATEGY_KNOWN_MEMBERS
            elif strategy == STRATEGY_BROAD_CHAT:
                fallback = STRATEGY_KNOWN_MEMBERS
            else:
                fallback = STRATEGY_NONE
            gap_reason = gap_reason or f"{strategy}_empty"
            recipients, more = await self._resolve_recipients(
                vote, policy, fallback, moment)
            for key, value in more.items():
                stats[key] = int(stats.get(key, 0)) + int(value)
            effective = fallback if recipients else STRATEGY_NONE
        if not recipients:
            effective = STRATEGY_NONE
        if not recipients and policy.block_on_undelivered:
            # Hard minimum is unreachable: do not manufacture a plain
            # "delivered" row. The finalize gate must fail closed.
            return {"skip": True, "reason": "notification_unavailable",
                    "coverage": _skip_coverage(
                        policy, "notification_unavailable", stats=stats,
                        quiet=quiet)}
        delivery_kind = (DELIVERY_MENTION_BATCH if recipients
                         else DELIVERY_PLAIN)
        base = NOTIFY_TEXT if step == STEP_NOTIFY else REMINDER_TEXT
        chunks = _build_chunks(base, recipients,
                               delivery_kind=delivery_kind)
        expected = stats.get("candidates", 0)
        eligible = policy.eligible_voters
        gap = bool(gap_reason)
        if effective != STRATEGY_NONE:
            if expected and len(recipients) < expected:
                gap = True
                gap_reason = gap_reason or "roster_partial"
            if eligible is not None and len(recipients) < int(eligible):
                gap = True
                gap_reason = gap_reason or "roster_partial"
        elif strategy != STRATEGY_NONE:
            gap = True
            gap_reason = gap_reason or "no_verified_recipients"
        severe_without_mass = (policy.severity == SEVERITY_SEVERE
                               and not policy.allow_mass_mentions)
        if severe_without_mass and policy.addressee_user_id is not None:
            gap = True
            gap_reason = gap_reason or "mass_mentions_disallowed"
        pin = bool(
            policy.allow_pin
            and policy.pin_important
            and policy.severity in _HARD_CLASSES
            and recipients)
        disable_notification = bool(
            quiet and policy.severity in (SEVERITY_LIGHT, SEVERITY_MODERATE))
        coverage = {
            "severity": policy.severity,
            "strategy_requested": policy.minimum,
            "strategy_used": effective,
            "delivery_kind": delivery_kind,
            "recipients": len(recipients),
            "recipient_ids": [item.user_id for item in recipients],
            "eligible_voters": eligible,
            "roster": stats,
            "gap": gap,
            "gap_reason": gap_reason,
            "quiet_hours": quiet,
            "disable_notification": disable_notification,
            "pin": pin,
            "pin_important": policy.pin_important,
            "reminder_strategy": policy.reminder_strategy,
            "step": step,
            "planned_at": int(moment),
        }
        return {"skip": False, "chunks": chunks, "coverage": coverage}

    # -- delivery --------------------------------------------------------
    async def _deliver(self, row: Mapping[str, Any], moment: int) -> str:
        vote_id = str(row["vote_id"])
        step = str(row["step"])
        chunk_index = int(row["chunk_index"])
        vote = await asyncio.to_thread(self._store.get, vote_id)
        if vote is None or vote.terminal:
            await asyncio.to_thread(
                self._store.cancel_notification_row,
                vote_id, step, chunk_index, reason="vote_terminal")
            return "cancelled"
        await self._warm_scope(vote.chat_id)
        policy = self._policy(vote)
        max_attempts = policy.max_attempts if policy else _SETTING_DEFAULTS[
            "shop.votes.notify.max_attempts"]
        if int(row["attempt"]) > int(max_attempts):
            await asyncio.to_thread(
                self._store.fail_notification, vote_id, step, chunk_index,
                error="max_attempts")
            await self._attention(vote_id, f"{step}_max_attempts",
                                  "bounded retry exhausted")
            return "failed"
        payload = _json_loads(row.get("coverage_json"), {})
        text = str(payload.get("text") or (
            NOTIFY_TEXT if step == STEP_NOTIFY else REMINDER_TEXT))
        entities = _entities_from_payload(payload)
        disable = bool(payload.get("disable_notification", False))
        try:
            message = await self._bot.send_message(
                chat_id=int(row["chat_id"]), text=text,
                entities=entities, disable_notification=disable,
                disable_web_page_preview=True)
        except Exception as exc:      # noqa: BLE001 - honest outcome
            kind, retry_after = _classify_error(exc)
            if kind == "flood":
                await asyncio.to_thread(
                    self._store.retry_notification, vote_id, step, chunk_index,
                    next_attempt_at=moment + int(retry_after or 1),
                    error=f"flood:{retry_after}")
                await asyncio.to_thread(
                    self._store.record_event, vote_id, f"{step}_flood",
                    actor="system", detail=f"retry_after={retry_after}")
                return "flood"
            if kind == "reject":
                await asyncio.to_thread(
                    self._store.fail_notification, vote_id, step, chunk_index,
                    error=type(exc).__name__)
                await self._attention(vote_id, f"{step}_rejected",
                                      type(exc).__name__)
                return "failed"
            if str(row["delivery_kind"]) == DELIVERY_MENTION_BATCH:
                # At-most-once: an unknown send outcome is never repeated.
                await asyncio.to_thread(
                    self._store.fail_notification, vote_id, step, chunk_index,
                    error="delivery_unknown")
                await self._attention(vote_id, f"{step}_delivery_unknown",
                                      "mass mention may have been sent; "
                                      "automatic retry disabled")
                return "failed"
            if int(row["attempt"]) >= int(max_attempts):
                await asyncio.to_thread(
                    self._store.fail_notification, vote_id, step, chunk_index,
                    error="delivery_unknown")
                await self._attention(vote_id, f"{step}_delivery_unknown",
                                      "bounded retry exhausted")
                return "failed"
            await asyncio.to_thread(
                self._store.retry_notification, vote_id, step, chunk_index,
                next_attempt_at=moment + max(1, int(
                    policy.send_interval_seconds if policy else 3)),
                error="delivery_unknown")
            return "retry"
        message_id = int(getattr(message, "message_id", 0) or 0)
        if message_id <= 0:
            await asyncio.to_thread(
                self._store.fail_notification, vote_id, step, chunk_index,
                error="no_message_id")
            await self._attention(vote_id, f"{step}_no_message_id",
                                  "Telegram response without message id")
            return "failed"
        await asyncio.to_thread(
            self._store.mark_notification_sent,
            vote_id, step, chunk_index, message_id=message_id, now=moment)
        await asyncio.to_thread(
            self._store.record_event, vote_id, f"{step}_sent", actor="system",
            detail=f"chunk={chunk_index} message={message_id}")
        if bool(payload.get("pin")) and chunk_index == 0:
            await self._pin(vote, message_id, moment)
        return "sent"

    async def _pin(self, vote: VoteRecord, message_id: int,
                   moment: int) -> None:
        pinner = getattr(self._bot, "pin_chat_message", None)
        if not callable(pinner):
            return
        try:
            await pinner(chat_id=int(vote.chat_id),
                         message_id=int(message_id),
                         disable_notification=True)
        except Exception as exc:      # noqa: BLE001 - no pin rights is not fatal
            await asyncio.to_thread(
                self._store.record_event, vote.vote_id,
                "notification_pin_failed", actor="system",
                detail=type(exc).__name__)
            return
        await asyncio.to_thread(
            self._store.set_notification_marker, vote.vote_id,
            pinned_message_id=int(message_id))
        await asyncio.to_thread(
            self._store.record_event, vote.vote_id,
            "notification_pinned", actor="system",
            detail=f"message={int(message_id)}")

    async def _refresh_markers(self, vote_id: str) -> None:
        notify = await asyncio.to_thread(
            self._store.notification_summary, vote_id, STEP_NOTIFY)
        if (notify["sent"] > 0 and notify["pending"] == 0
                and notify["sending"] == 0):
            await asyncio.to_thread(
                self._store.set_notification_marker,
                vote_id, notified_at=self._now())
        reminder = await asyncio.to_thread(
            self._store.notification_summary, vote_id, STEP_REMINDER)
        if (reminder["sent"] > 0 and reminder["pending"] == 0
                and reminder["sending"] == 0):
            await asyncio.to_thread(
                self._store.set_notification_marker,
                vote_id, reminded_at=self._now())

    async def _attention(self, vote_id: str, action: str, detail: str) -> None:
        await asyncio.to_thread(
            self._store.record_event, vote_id, action, actor="system",
            detail=detail)


def _json_loads(raw: Any, default: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    try:
        value = json.loads(str(raw or ""))
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


def _skip_coverage(policy: "NotificationPolicy", reason: str, *,
                   stats: Mapping[str, Any] | None = None,
                   quiet: bool = False) -> dict[str, Any]:
    return {
        "severity": policy.severity,
        "strategy_requested": policy.minimum,
        "strategy_used": STRATEGY_NONE,
        "delivery_kind": DELIVERY_PLAIN,
        "recipients": 0,
        "recipient_ids": [],
        "eligible_voters": policy.eligible_voters,
        "roster": dict(stats or {}),
        "gap": True,
        "gap_reason": reason,
        "quiet_hours": bool(quiet),
        "disable_notification": False,
        "pin": False,
        "pin_important": policy.pin_important,
        "reminder_strategy": policy.reminder_strategy,
    }


def _parse_quiet_hours(value: str) -> tuple[int, int] | None:
    text = str(value or "").strip()
    if not text or "-" not in text:
        return None
    left, _, right = text.partition("-")
    try:
        start_h, start_m = (int(part) for part in left.strip().split(":", 1))
        end_h, end_m = (int(part) for part in right.strip().split(":", 1))
    except (TypeError, ValueError):
        return None
    if not (0 <= start_h <= 23 and 0 <= end_h <= 23
            and 0 <= start_m <= 59 and 0 <= end_m <= 59):
        return None
    return start_h * 60 + start_m, end_h * 60 + end_m


__all__ = [
    "DELIVERY_MENTION_BATCH", "DELIVERY_PLAIN", "MESSAGE_CHAR_LIMIT",
    "MESSAGE_SAFE_BUDGET", "NOTIFY_TEXT", "NotificationPolicy",
    "REMINDER_NONE", "REMINDER_ONCE", "REMINDER_STRATEGIES",
    "REMINDER_TEXT", "Recipient", "SEVERITIES", "SEVERITY_LIGHT",
    "SEVERITY_MODERATE", "SEVERITY_SERIOUS", "SEVERITY_SEVERE",
    "STRATEGIES", "STRATEGY_BROAD_CHAT", "STRATEGY_KNOWN_MEMBERS",
    "STRATEGY_NONE", "STRATEGY_RECENTLY_ACTIVE", "ShopVoteNotifier",
    "STEP_NOTIFY", "STEP_REMINDER",
]
