"""Owner-selected vote notification contract (2026-12-08).

Two explicit modes only:

* ``pin_only`` — the native poll is pinned with ``disable_notification=False``;
  no additional message is published;
* ``pin_and_mentions`` — additionally one logical Telegram *rich message* is
  published, replying to the poll.  Its title is
  ``Оповещение участников`` and the complete list of currently trusted human
  members is inside a native ``<details>`` block that is closed by default.

The mode is frozen into ``shop_votes.intent_json``/``notification_json`` at
poll creation, so changing the setting only affects the next vote.  Legacy
adaptive notification rows are never interpreted or replayed.

This module deliberately does not own a scheduler, a second Telegram client,
a participant registry or a vote lifecycle.  It reuses:

* ``ShopVoteStore``'s existing notification outbox (claim/retry/fail/cancel);
* the existing participant directory tables (``tg_identity`` +
  ``tg_chat_membership``) and MTProto/Bot API freshness;
* the lifecycle worker tick (the only scheduler);
* the existing aiogram ``Bot`` / ``sendRichMessage`` transport.

A mention is a real ``tg://user?id=...`` inline mention, never plain text and
never a fake ``https://t.me/...`` URL.  Telegram limits are the documented rich
message limits (32768 UTF-8 characters, 500 blocks); a larger roster is split
into several rich messages as one logical notification, without repeating a
recipient.  No first-N cap exists.
"""
from __future__ import annotations

import asyncio
import html
import json
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any, Awaitable, Callable, Iterable, Mapping, Sequence

from services import shop_votes

logger = logging.getLogger(__name__)

RICH_CONTRACT = "rich_v1"
RICH_TITLE = "Оповещение участников"
STEP_NOTIFY = "notify"
DELIVERY_RICH = "mention_batch"

#: Documented rich-message limits (Telegram Bot API, 2026-12-08).
MAX_RICH_CHARS = 32_768
MAX_RICH_BLOCKS = 500

#: One claim lease; a crashed send is resolved as unknown, never blindly
#: repeated (mass mentions are at-most-once by design).
CLAIM_STALE_SECONDS = 180
#: Transport-call dispatch ownership lease.  A crashed dispatcher is recoverable
#: only after this; the finalizer uses the shorter bounded wait below.
DISPATCH_LEASE_SECONDS = 120
#: Finalizer waits this long for a known in-flight send outcome before it
#: abandons the dispatch and completes as unknown (never unbounded).
DISPATCH_SETTLE_SECONDS = 5
#: A completed canonical full sync is the evidence of "all current humans".
#: The directory's own full-refresh cadence is 6 h; a ``full`` token older than
#: twice that cadence is no longer current evidence and is reported as a
#: partial/uncertain roster.  This is an honesty flag in diagnostics, never a
#: vote gate and never an artificial recipient cap.
ROSTER_STALE_SECONDS = 2 * 6 * 3600
#: Bounded retry only for definitively non-accepted transient errors; an
#: ambiguous outcome is never retried.
MAX_TRANSIENT_ATTEMPTS = 5
#: A transient registry read failure releases the plan claim for a bounded
#: retry instead of sealing an empty plan permanently.
ROSTER_RETRY_SECONDS = 60
#: Per-chat spacing between technical chunks of the same logical notification.
CHUNK_INTERVAL_SECONDS = 3

NOTIFY_MODE_KEY = shop_votes.NOTIFICATION_MODE_KEY
PIN_ONLY = shop_votes.NOTIFICATION_MODE_PIN_ONLY
PIN_AND_MENTIONS = shop_votes.NOTIFICATION_MODE_PIN_AND_MENTIONS


@dataclass(frozen=True)
class MentionRecipient:
    """One trusted current human rendered inside the collapsed list."""

    user_id: int
    username: str
    display_name: str

    @property
    def label(self) -> str:
        if self.username:
            return f"@{self.username}"
        return self.display_name or "Участник"


@dataclass(frozen=True)
class RosterSnapshot:
    recipients: tuple[MentionRecipient, ...]
    stats: Mapping[str, Any]
    partial: bool
    #: True when the canonical registry read itself failed; a genuine empty
    #: roster is ``read_failed=False`` and remains a complete zero plan.
    read_failed: bool = False


def _clean(value: Any) -> str:
    return " ".join(str(value or "").split())


def _int_or_none(value: Any) -> int | None:
    """Read-only integer projection; booleans and junk are not timestamps."""
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _is_bot(row: Mapping[str, Any]) -> bool:
    return bool(row.get("is_bot"))


def _is_current_member(row: Mapping[str, Any]) -> bool:
    """Conservative current-membership check on the canonical registry row."""
    status = str(row.get("membership_status") or "").strip().lower()
    if status in ("creator", "administrator", "member"):
        return True
    if status == "restricted":
        return bool(row.get("membership_is_member"))
    return bool(row.get("membership_is_member"))


async def resolve_mention_recipients(db: Any, chat_id: int, *,
                                     now: int | None = None) -> RosterSnapshot:
    """All currently trusted human members, deduplicated by ``user_id``.

    The canonical registry is authoritative: a member is included only when the
    membership row is current (``is_member`` or an active status).  Bots and
    confirmed departures are excluded.  A partially synced roster is reported
    honestly but never blocks the poll or the notification.

    Freshness is part of that honesty: a ``full`` sync token is only current
    evidence while the last completed sync is within the directory's refresh
    cadence.  A stale or unknown sync is reported as partial/uncertain rather
    than silently accepted as the complete roster.
    """
    moment = int(now) if now is not None else int(time.time())
    rows: list[dict] = []
    known_members = 0
    sync_state: dict | None = None
    read_failed = False
    if db is not None:
        try:
            rows = list(await db.list_tg_identity_members(int(chat_id)))
        except Exception:      # noqa: BLE001 — no roster is a partial roster
            logger.warning("[vote-notify] identity roster read failed | "
                           "chat=%s", chat_id, exc_info=True)
            rows = []
            read_failed = True
        try:
            known_members = int(await db.count_tg_memberships(
                int(chat_id), member_only=True))
        except Exception:      # noqa: BLE001
            known_members = len(rows)
        try:
            sync_state = await db.get_tg_chat_sync_state(int(chat_id))
        except Exception:      # noqa: BLE001
            sync_state = None

    by_id: dict[int, MentionRecipient] = {}
    excluded_bots = 0
    excluded_left = 0
    missing_identity = 0
    for row in rows:
        if _is_bot(row):
            excluded_bots += 1
            continue
        if not _is_current_member(row):
            excluded_left += 1
            continue
        try:
            user_id = int(row.get("user_id"))
        except (TypeError, ValueError):
            missing_identity += 1
            continue
        if user_id <= 0:
            missing_identity += 1
            continue
        username = _clean(row.get("username")).lstrip("@")
        display = _clean(
            f"{row.get('first_name') or ''} {row.get('last_name') or ''}")
        if not username and not display:
            missing_identity += 1
            continue
        # A later duplicate never replaces the first trustworthy identity, and
        # the primary key is user_id, so no one can be mentioned twice.
        by_id.setdefault(user_id, MentionRecipient(
            user_id=user_id, username=username, display_name=display))

    recipients = tuple(sorted(by_id.values(), key=lambda r: r.user_id))
    completeness = str((sync_state or {}).get("completeness") or "unknown")
    telegram_count = (sync_state or {}).get("telegram_count")
    last_sync_at = _int_or_none((sync_state or {}).get("last_sync_at"))
    roster_stale = bool(
        completeness == "full"
        and (not last_sync_at or last_sync_at <= 0
             or moment - last_sync_at > ROSTER_STALE_SECONDS))
    identity_missing = max(0, int(known_members) - len(rows))
    partial_reasons: list[str] = []
    if completeness != "full":
        partial_reasons.append(f"roster_{completeness or 'unknown'}")
    elif roster_stale:
        partial_reasons.append("roster_stale")
    try:
        if telegram_count is not None and int(known_members) < int(telegram_count):
            partial_reasons.append("known_less_than_telegram")
    except (TypeError, ValueError):
        pass
    if identity_missing > 0:
        partial_reasons.append("members_without_identity")
    stats = {
        "current_members": int(known_members),
        "identity_rows": len(rows),
        "included": len(recipients),
        "excluded_bots": excluded_bots,
        "excluded_nonmembers": excluded_left,
        "members_without_identity": identity_missing,
        "telegram_count": (int(telegram_count)
                           if telegram_count is not None else None),
        "completeness": completeness,
        "last_sync_at": last_sync_at,
        "roster_stale": roster_stale,
        "partial_reasons": partial_reasons,
    }
    return RosterSnapshot(recipients=recipients, stats=stats,
                          partial=bool(partial_reasons),
                          read_failed=read_failed)


def _mention_html(recipient: MentionRecipient) -> str:
    label = html.escape(recipient.label, quote=False)
    return f'<a href="tg://user?id={int(recipient.user_id)}">{label}</a>'


def _chunk_html(mentions: Sequence[str], *, title: str = RICH_TITLE) -> str:
    body = "<br>".join(mentions)
    return (f"<details><summary>{html.escape(title, quote=False)}</summary>"
            f"<p>{body}</p></details>")


def build_rich_chunks(
    recipients: Iterable[MentionRecipient], *,
    title: str = RICH_TITLE,
    max_chars: int = MAX_RICH_CHARS,
    max_blocks: int = MAX_RICH_BLOCKS,
) -> list[dict[str, Any]]:
    """Split recipients into the smallest number of valid rich messages.

    Every chunk is one ``<details>`` block plus one paragraph (2 blocks), so the
    500-block limit is respected by construction.  The only split reason is the
    documented 32768-character text limit.  No recipient appears twice and none
    is dropped.
    """
    if max_blocks < 2:
        raise ValueError("a rich details message needs at least 2 blocks")
    items = list(recipients)
    if not items:
        return []
    rendered = [_mention_html(item) for item in items]
    chunks: list[dict[str, Any]] = []
    current: list[str] = []
    current_ids: list[int] = []
    for recipient, mention in zip(items, rendered):
        candidate = _chunk_html(current + [mention], title=title)
        if current and len(candidate) > int(max_chars):
            chunks.append({"html": _chunk_html(current, title=title),
                           "recipient_ids": list(current_ids)})
            current = [mention]
            current_ids = [int(recipient.user_id)]
            continue
        # A single mention longer than the documented limit is a malformed
        # identity, not a reason to invent a lower product cap.
        current.append(mention)
        current_ids.append(int(recipient.user_id))
    if current:
        chunks.append({"html": _chunk_html(current, title=title),
                       "recipient_ids": list(current_ids)})
    return chunks


def _normalize_mode(raw: Any) -> str:
    return shop_votes.normalize_notification_mode(raw)


async def resolve_notification_mode(
    chat_id: int | None, *,
    chat_params_loader: Callable[[int], Awaitable[Mapping[str, Any] | None]]
    | None = None,
    global_getter: Callable[[str, Any], Any] | None = None,
) -> tuple[str, str]:
    """Read the explicit scoped setting; missing/invalid → ``pin_only``.

    Global value lives in the existing hot settings cache; the chat override is
    the same ``chat_params.overrides`` namespace the timer table uses.  An
    absent chat override inherits the global value; absence of both is the safe
    factory default.  No legacy adaptive strategy is consulted.
    """
    overrides: Mapping[str, Any] = {}
    if chat_id is not None:
        try:
            if chat_params_loader is not None:
                root = await chat_params_loader(int(chat_id))
            else:
                from services import chat_params as _chat_params
                root = await _chat_params.get_all_chat_params(int(chat_id))
            if isinstance(root, Mapping):
                raw = root.get("overrides")
                if isinstance(raw, Mapping):
                    overrides = raw
        except Exception:      # noqa: BLE001 — unreadable = inherit/default
            overrides = {}
    chat_value = overrides.get(NOTIFY_MODE_KEY)
    if global_getter is not None:
        global_value = global_getter(NOTIFY_MODE_KEY, None)
    else:
        from services import hot_config as hot
        global_value = hot.get(NOTIFY_MODE_KEY, None)
    return shop_votes.notification_mode_from_values(global_value, chat_value)


def _error_kind(exc: BaseException) -> tuple[str, int | None]:
    """Classify a Telegram failure: flood / reject / transient / unknown."""
    retry_after = getattr(exc, "retry_after", None)
    if retry_after is None:
        response = getattr(exc, "response", None)
        retry_after = getattr(getattr(response, "parameters", None),
                              "retry_after", None)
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
        if 500 <= code < 600:
            return "transient", None
        if 400 <= code < 500:
            return "reject", None
    name = type(exc).__name__
    if name in ("TelegramBadRequest", "TelegramForbiddenError",
                "TelegramNotFound", "TelegramUnauthorizedError",
                "TelegramConflictError", "TelegramEntityTooLarge"):
        return "reject", None
    return "unknown", None


def _json_loads(raw: Any, default: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    try:
        value = json.loads(str(raw or ""))
    except (TypeError, ValueError):
        return default
    return value if isinstance(value, type(default)) else default


def _rows_form_complete_plan(rows: Sequence[Mapping[str, Any]]) -> bool:
    """True only for a full contiguous 0..chunk_count-1 plan snapshot.

    A process may crash after the atomic batch commit but before the plan claim
    is sealed; that is a complete plan and must be finished from the rows.  A
    partial or conflicting batch is never marked complete.
    """
    if not rows:
        return False
    counts: set[int] = set()
    indices: set[int] = set()
    for row in rows:
        try:
            counts.add(int(row.get("chunk_count") or 0))
            indices.add(int(row.get("chunk_index")))
        except (TypeError, ValueError):
            return False
    if len(counts) != 1:
        return False
    expected = counts.pop()
    if expected <= 0:
        return False
    return indices == set(range(expected))


def _rich_summary_from_rows(rows: Sequence[Mapping[str, Any]], *,
                            planned_at: int) -> dict[str, Any]:
    """Rebuild the ``rich`` diagnostic block from durable outbox rows.

    Used when a planner crashed after inserting chunks but before writing the
    summary: the already-inserted rows are the plan of record, so recovery must
    not re-read a possibly different roster and merge a divergent list.
    """
    ids: list[int] = []
    seen: set[int] = set()
    roster: dict[str, Any] = {}
    partial = False
    chunk_count = 0
    for row in rows:
        payload = _json_loads(row.get("coverage_json"), {})
        if not isinstance(payload, Mapping):
            payload = {}
        for raw in payload.get("recipient_ids") or []:
            uid = _int_or_none(raw)
            if uid is None or uid <= 0 or uid in seen:
                continue
            seen.add(uid)
            ids.append(uid)
        try:
            chunk_count = max(
                chunk_count, int(payload.get("chunk_count") or 0),
                int(row.get("chunk_count") or 0))
        except (TypeError, ValueError):
            continue
        if isinstance(payload.get("roster"), Mapping):
            roster = dict(payload["roster"])
        partial = partial or bool(payload.get("roster_partial"))
    ids.sort()
    return {
        "planned": len(rows),
        "recipients": len(ids),
        "recipient_ids": ids,
        "chunk_count": chunk_count or len(rows),
        "roster_partial": partial,
        "roster": roster,
        "planned_at": int(planned_at),
    }


class ShopVoteNotificationCoordinator:
    """Plan and deliver the single mention-mode rich message.

    Uses the lifecycle worker as its only scheduler and the existing durable
    outbox as its ledger.  No second transport, retry framework, registry or
    queue is introduced.
    """

    def __init__(self, *, store: Any, bot: Any, db: Any = None,
                 now_fn: Callable[[], int] | None = None,
                 chat_params_loader: Callable[
                     [int], Awaitable[Mapping[str, Any] | None]] | None = None,
                 global_getter: Callable[[str, Any], Any] | None = None,
                 dispatch_settle_seconds: int = DISPATCH_SETTLE_SECONDS
                 ) -> None:
        self._store = store
        self._bot = bot
        self._db = db
        self._now = now_fn or (lambda: int(time.time()))
        self._chat_params_loader = chat_params_loader
        self._global_getter = global_getter
        self._dispatch_settle_seconds = max(1, int(dispatch_settle_seconds))

    @property
    def store(self) -> Any:
        return self._store

    async def resolve_mode(self, chat_id: int | None) -> tuple[str, str]:
        return await resolve_notification_mode(
            chat_id, chat_params_loader=self._chat_params_loader,
            global_getter=self._global_getter)

    # ── planning ───────────────────────────────────────────────────────
    async def on_published(self, vote: Any, *, message: Any = None,
                           mode: str | None = None,
                           mode_source: str = "") -> dict[str, Any]:
        """Plan the rich notification once, after the mandatory loud pin."""
        if not isinstance(mode, str) or not mode:
            mode = _normalize_mode(
                (getattr(vote, "notification", {}) or {}).get("mode")
                if isinstance(getattr(vote, "notification", None),
                              Mapping) else None)
        if str(mode) != PIN_AND_MENTIONS:
            return {"planned": 0, "mode": str(mode), "reason": "pin_only"}
        thread_id = getattr(message, "message_thread_id", None)
        if thread_id is not None:
            try:
                thread_id = int(thread_id)
            except (TypeError, ValueError):
                thread_id = None
        await asyncio.to_thread(
            self._store.merge_notification_json, str(vote.vote_id),
            {"mode": PIN_AND_MENTIONS, "mode_source": str(mode_source or ""),
             "thread_id": thread_id})
        return await self._plan_vote(vote, thread_id=thread_id)

    async def _plan_vote(self, vote: Any, *, thread_id: int | None = None
                         ) -> dict[str, Any]:
        """Plan the one rich notification under an exclusive durable claim.

        Concurrent publishers and the recovery tick can call this for the same
        vote; the first claimer resolves the roster and inserts the chunks, and
        every other caller is a no-op.  A crashed plan is completed from the
        already-inserted outbox rows (never re-read into a different roster),
        and a transient registry read failure releases the claim for a bounded
        retry instead of permanently sealing an empty plan.
        """
        vote_id = str(vote.vote_id)
        moment = int(self._now())
        token = uuid.uuid4().hex
        try:
            claim = await asyncio.to_thread(
                self._store.claim_notification_plan, vote_id, token=token,
                now=moment, lease_seconds=CLAIM_STALE_SECONDS,
                mode=PIN_AND_MENTIONS)
        except Exception:      # noqa: BLE001 — planning is best-effort
            logger.warning("[vote-notify] plan claim failed | vote=%s",
                           vote_id, exc_info=True)
            return {"planned": 0, "reason": "claim_failed"}
        if claim is None:
            return {"planned": 0, "reason": "already_planned"}
        try:
            existing = await asyncio.to_thread(
                self._store.notification_rows, vote_id, STEP_NOTIFY)
            if existing:
                if not _rows_form_complete_plan(existing):
                    # A partial/conflicting batch must never be sent or marked
                    # complete.  Cancel it, discard only these unsent rich rows,
                    # and let a later claim plan from a fresh complete snapshot.
                    await asyncio.to_thread(
                        self._store.cancel_notification_rows, vote_id,
                        step=STEP_NOTIFY, reason="plan_incomplete",
                        include_sending=True)
                    await asyncio.to_thread(
                        self._store.discard_unsent_notification_rows, vote_id,
                        step=STEP_NOTIFY)
                    await asyncio.to_thread(
                        self._store.release_notification_plan, vote_id,
                        token=token, now=moment, reason="plan_incomplete",
                        retry_after=ROSTER_RETRY_SECONDS)
                    await asyncio.to_thread(
                        self._store.record_event, vote_id,
                        "rich_notification_plan_incomplete", actor="system",
                        detail=f"rows={len(existing)}")
                    return {"planned": 0, "reason": "incomplete_plan_reset"}
                summary = _rich_summary_from_rows(existing, planned_at=moment)
                finished = await asyncio.to_thread(
                    self._store.finish_notification_plan, vote_id, token=token,
                    now=moment,
                    patch={"rich": summary, "rich_planned_at": moment,
                           "thread_id": thread_id})
                if not finished:
                    return {"planned": 0, "reason": "claim_lost"}
                await asyncio.to_thread(
                    self._store.record_event, vote_id,
                    "rich_notification_plan_recovered", actor="system",
                    detail=(f"chunks={summary['chunk_count']} "
                            f"recipients={summary['recipients']}"))
                return {"planned": 0, "reason": "recovered",
                        "recipients": int(summary["recipients"]),
                        "roster_partial": bool(summary["roster_partial"])}
            snapshot = await resolve_mention_recipients(
                self._db, int(vote.chat_id), now=moment)
            chunks = build_rich_chunks(snapshot.recipients)
            if not chunks:
                if snapshot.read_failed:
                    # No authoritative read: do not seal a zero plan.  Release
                    # the claim with a bounded retry so a transient registry
                    # failure cannot silently lose every recipient.
                    await asyncio.to_thread(
                        self._store.release_notification_plan, vote_id,
                        token=token, now=moment,
                        reason="roster_unavailable",
                        retry_after=ROSTER_RETRY_SECONDS)
                    await asyncio.to_thread(
                        self._store.record_event, vote_id,
                        "rich_notification_roster_unavailable", actor="system",
                        detail=str(snapshot.stats.get("partial_reasons") or ""))
                    return {"planned": 0,
                            "reason": "roster_unavailable",
                            "roster_partial": True}
                summary = {
                    "planned": 0, "recipients": 0, "recipient_ids": [],
                    "chunk_count": 0,
                    "roster_partial": bool(snapshot.partial),
                    "roster": dict(snapshot.stats),
                    "reason": "no_trustworthy_recipients",
                    "planned_at": moment,
                }
                try:
                    await asyncio.to_thread(
                        self._store.commit_notification_plan, vote_id,
                        token=token, now=moment, rows=[],
                        patch={"rich": summary, "rich_planned_at": moment})
                except shop_votes.NotificationPlanFenced:
                    return {"planned": 0, "reason": "claim_lost"}
                await asyncio.to_thread(
                    self._store.record_event, vote_id,
                    "rich_notification_no_recipients", actor="system",
                    detail="no_trustworthy_recipients")
                return {"planned": 0, "reason": "no_trustworthy_recipients",
                        "recipients": 0,
                        "roster_partial": bool(snapshot.partial)}
            rows = []
            for index, chunk in enumerate(chunks):
                rows.append({
                    "vote_id": vote_id,
                    "step": STEP_NOTIFY,
                    "chunk_index": index,
                    "chunk_count": len(chunks),
                    "chat_id": int(vote.chat_id),
                    "delivery_kind": DELIVERY_RICH,
                    "coverage": {
                        "contract": RICH_CONTRACT,
                        "html": chunk["html"],
                        "title": RICH_TITLE,
                        "chunk_index": index,
                        "chunk_count": len(chunks),
                        "recipient_ids": list(chunk["recipient_ids"]),
                        "recipients": len(chunk["recipient_ids"]),
                        "roster": dict(snapshot.stats),
                        "roster_partial": bool(snapshot.partial),
                        "thread_id": thread_id,
                        "reply_to": int(vote.message_id or 0) or None,
                    },
                })
            summary = {
                "planned": len(chunks),
                "recipients": len(snapshot.recipients),
                "recipient_ids": [item.user_id
                                  for item in snapshot.recipients],
                "chunk_count": len(chunks),
                "roster_partial": bool(snapshot.partial),
                "roster": dict(snapshot.stats),
                "planned_at": moment,
            }
            try:
                inserted = await asyncio.to_thread(
                    self._store.commit_notification_plan, vote_id,
                    token=token, now=moment, rows=rows,
                    patch={"rich": summary, "rich_planned_at": moment,
                           "thread_id": thread_id})
            except shop_votes.NotificationPlanFenced:
                # The lease was overtaken before this transaction: nothing from
                # this planner was inserted or sealed.
                return {"planned": 0, "reason": "claim_lost"}
            await asyncio.to_thread(
                self._store.record_event, vote_id, "rich_notification_planned",
                actor="system",
                detail=(f"recipients={len(snapshot.recipients)} "
                        f"chunks={len(chunks)} inserted={inserted} "
                        f"partial={bool(snapshot.partial)}"))
            return {"planned": inserted,
                    "recipients": len(snapshot.recipients),
                    "chunks": len(chunks),
                    "roster_partial": bool(snapshot.partial)}
        except Exception:      # noqa: BLE001 — poll/pin already durable
            logger.warning("[vote-notify] plan failed | vote=%s",
                           vote_id, exc_info=True)
            try:
                await asyncio.to_thread(
                    self._store.release_notification_plan, vote_id,
                    token=token, now=moment, reason="plan_error",
                    retry_after=ROSTER_RETRY_SECONDS)
            except Exception:      # noqa: BLE001 — lease expiry is the fallback
                pass
            return {"planned": 0, "reason": "plan_failed"}

    # ── delivery ───────────────────────────────────────────────────────
    async def tick(self, *, limit: int = 10) -> dict[str, Any]:
        moment = int(self._now())
        cancelled = await asyncio.to_thread(
            self._store.cancel_terminal_notifications)
        legacy = await asyncio.to_thread(
            self._store.cancel_legacy_notifications)
        stale = await asyncio.to_thread(
            self._store.recover_stale_notifications,
            moment - CLAIM_STALE_SECONDS)
        for row in stale:
            await asyncio.to_thread(
                self._store.record_event, str(row.get("vote_id")),
                "rich_notification_unknown", actor="system",
                detail="claim lease expired; automatic resend disabled")
        recovered = await self._recover_plans(limit=limit)
        sent = 0
        failed = 0
        retried = 0
        cancelled_rows = 0
        sent_chats: set[int] = set()
        while sent + failed + retried + cancelled_rows < max(1, int(limit)):
            row = await asyncio.to_thread(
                self._store.claim_notification, moment,
                exclude_chat_ids=sent_chats, delivery_kind=DELIVERY_RICH,
                coverage_marker=RICH_CONTRACT)
            if row is None:
                break
            payload = _json_loads(row.get("coverage_json"), {})
            if str(payload.get("contract") or "") != RICH_CONTRACT:
                await asyncio.to_thread(
                    self._store.cancel_notification_row,
                    str(row["vote_id"]), str(row["step"]),
                    int(row["chunk_index"]), reason="legacy_notification")
                cancelled_rows += 1
                continue
            outcome = await self._deliver(row, payload, moment)
            if outcome == "sent":
                sent += 1
                sent_chats.add(int(row["chat_id"]))
            elif outcome == "retry":
                retried += 1
            elif outcome == "cancelled":
                cancelled_rows += 1
            else:
                failed += 1
        return {"cancelled": cancelled + cancelled_rows,
                "legacy_cancelled": legacy,
                "stale": len(stale),
                "recovered": recovered, "sent": sent, "failed": failed,
                "retried": retried}

    async def _recover_plans(self, *, limit: int) -> int:
        """Plan a frozen mention-mode vote whose plan was lost to a crash."""
        try:
            votes = await asyncio.to_thread(
                self._store.open_votes_with_notifications)
        except Exception:      # noqa: BLE001 — delivery is best-effort
            return 0
        planned = 0
        for vote in votes:
            if planned >= max(1, int(limit)):
                break
            notification = (getattr(vote, "notification", {}) or {})
            if not isinstance(notification, Mapping):
                continue
            if _normalize_mode(
                    notification.get("mode")) != PIN_AND_MENTIONS:
                continue
            rich = notification.get("rich")
            if isinstance(rich, Mapping) and str(
                    rich.get("reason") or "") == "no_trustworthy_recipients":
                # A zero-recipient attempt is complete; do not re-read the
                # roster on every tick.
                continue
            try:
                rows = await asyncio.to_thread(
                    self._store.notification_rows, str(vote.vote_id),
                    STEP_NOTIFY)
            except Exception:      # noqa: BLE001
                continue
            claim = notification.get("plan_claim")
            plan_done = (isinstance(claim, Mapping)
                         and str(claim.get("state") or "") == "done")
            if rows and plan_done:
                # A complete plan with its durable rows is finished; do not
                # touch it again.
                continue
            thread_id = notification.get("thread_id")
            try:
                thread_id = int(thread_id) if thread_id is not None else None
            except (TypeError, ValueError):
                thread_id = None
            # No rows, or rows inserted by a planner that crashed before
            # marking the claim done: _plan_vote either plans once (no rows)
            # or completes the claim from the durable rows (never a second
            # roster snapshot).
            result = await self._plan_vote(vote, thread_id=thread_id)
            planned += int(result.get("planned") or 0)
        return planned

    async def _deliver(self, row: Mapping[str, Any], payload: Mapping[str, Any],
                       moment: int) -> str:
        vote_id = str(row["vote_id"])
        step = str(row["step"])
        chunk_index = int(row["chunk_index"])
        vote = await asyncio.to_thread(self._store.get, vote_id)
        if vote is None:
            await asyncio.to_thread(
                self._store.cancel_notification_row, vote_id, step,
                chunk_index, reason="vote_missing")
            return "cancelled"
        # Fencing: the rich notification is only valid while the poll is still
        # open.  Finalization may have begun after this chunk was claimed (the
        # finalizer's own cancel can miss an in-flight claim); a stale mention
        # must never be dispatched once the vote is finalizing/terminal or the
        # declared poll window has closed.
        if str(getattr(vote, "state", "")) != shop_votes.VOTE_OPEN:
            await asyncio.to_thread(
                self._store.cancel_notification_row, vote_id, step,
                chunk_index, reason="vote_not_open")
            return "cancelled"
        try:
            closes_at = int(getattr(vote, "closes_at", 0) or 0)
        except (TypeError, ValueError):
            closes_at = 0
        if closes_at > 0 and int(moment) >= closes_at:
            await asyncio.to_thread(
                self._store.cancel_notification_row, vote_id, step,
                chunk_index, reason="vote_closed")
            return "cancelled"
        notification = (getattr(vote, "notification", {}) or {})
        mode = (_normalize_mode(notification.get("mode"))
                if isinstance(notification, Mapping) else PIN_ONLY)
        if mode != PIN_AND_MENTIONS or not getattr(vote, "message_id", None):
            await asyncio.to_thread(
                self._store.cancel_notification_row, vote_id, step,
                chunk_index, reason="mode_not_applicable")
            return "cancelled"
        plan_claim = (notification.get("plan_claim")
                      if isinstance(notification, Mapping) else None)
        if (not isinstance(plan_claim, Mapping)
                or str(plan_claim.get("state") or "") != "done"):
            await asyncio.to_thread(
                self._store.cancel_notification_row, vote_id, step,
                chunk_index, reason="plan_not_complete")
            return "cancelled"
        html_text = str(payload.get("html") or "")
        if not html_text:
            await asyncio.to_thread(
                self._store.fail_notification, vote_id, step, chunk_index,
                error="empty_payload")
            return "failed"
        dispatch_token = uuid.uuid4().hex
        began = await asyncio.to_thread(
            self._store.begin_notification_dispatch, vote_id,
            token=dispatch_token, now=moment,
            lease_seconds=DISPATCH_LEASE_SECONDS)
        if began != shop_votes.DISPATCH_OK:
            if began == shop_votes.DISPATCH_BUSY:
                # Another dispatch for the same still-open vote holds a fresh
                # lease (e.g. a crash/restart mid-send).  This is not a reason
                # to drop the remaining chunks: release the claimed row back to
                # pending and retry after the dispatch lease.  The crashed row
                # is resolved by the existing stale-outbox path.
                state = await asyncio.to_thread(
                    self._store.notification_dispatch_state, vote_id)
                started_at = int(state.get("started_at") or 0)
                lease = int(state.get("lease_seconds")
                            or DISPATCH_LEASE_SECONDS)
                not_before = max(int(moment), started_at + lease)
                deferred = await asyncio.to_thread(
                    self._store.retry_notification, vote_id, step,
                    chunk_index, next_attempt_at=not_before,
                    error="dispatch_busy")
                if deferred:
                    await asyncio.to_thread(
                        self._store.record_event, vote_id,
                        "rich_notification_dispatch_busy", actor="system",
                        detail=f"chunk={chunk_index} retry_at={not_before}")
                    return "retry"
                return "cancelled"
            reason = (shop_votes.DISPATCH_NOT_OPEN
                      if began == shop_votes.DISPATCH_NOT_OPEN
                      else "plan_not_complete")
            await asyncio.to_thread(
                self._store.cancel_notification_row, vote_id, step,
                chunk_index, reason=reason)
            return "cancelled"
        try:
            from aiogram.types import (InputRichMessage, ReplyParameters)
            rich = InputRichMessage(html=html_text)
            kwargs: dict[str, Any] = {
                "chat_id": int(row["chat_id"]),
                "rich_message": rich,
                "disable_notification": False,
                "reply_parameters": ReplyParameters(
                    message_id=int(vote.message_id),
                    allow_sending_without_reply=True),
            }
            thread_id = payload.get("thread_id")
            if thread_id is None and isinstance(notification, Mapping):
                thread_id = notification.get("thread_id")
            if thread_id is not None:
                kwargs["message_thread_id"] = int(thread_id)
            message = await self._bot.send_rich_message(**kwargs)
        except Exception as exc:      # noqa: BLE001 — honest outcome only
            kind, retry_after = _error_kind(exc)
            attempt = int(row.get("attempt") or 0)
            if kind == "flood":
                resolution = await asyncio.to_thread(
                    self._store.resolve_notification_dispatch, vote_id,
                    token=dispatch_token, step=step, chunk_index=chunk_index,
                    outcome="retry", now=int(self._now()),
                    error=f"flood:{retry_after}",
                    retry_at=int(self._now()) + int(retry_after or 1))
                if resolution == "retry":
                    await asyncio.to_thread(
                        self._store.record_event, vote_id,
                        "rich_notification_flood", actor="system",
                        detail=f"retry_after={retry_after}")
                    return "retry"
                await asyncio.to_thread(
                    self._store.record_event, vote_id,
                    "rich_notification_late_unknown", actor="system",
                    detail=f"chunk={chunk_index} flood after terminal")
                return "cancelled"
            if kind == "transient" and attempt < MAX_TRANSIENT_ATTEMPTS:
                delay = min(300, 2 ** max(0, attempt - 1) * 5)
                resolution = await asyncio.to_thread(
                    self._store.resolve_notification_dispatch, vote_id,
                    token=dispatch_token, step=step, chunk_index=chunk_index,
                    outcome="retry", now=int(self._now()),
                    error=f"transient:{type(exc).__name__}",
                    retry_at=int(self._now()) + delay)
                return "retry" if resolution == "retry" else "cancelled"
            reason = "delivery_unknown" if kind == "unknown" else (
                f"{kind}:{type(exc).__name__}")
            resolution = await asyncio.to_thread(
                self._store.resolve_notification_dispatch, vote_id,
                token=dispatch_token, step=step, chunk_index=chunk_index,
                outcome=("unknown" if kind == "unknown" else "failed"),
                now=int(self._now()), error=reason)
            await asyncio.to_thread(
                self._store.record_event, vote_id,
                "rich_notification_failed" if resolution != "late_unknown"
                else "rich_notification_late_unknown",
                actor="system", detail=f"chunk={chunk_index} {reason}")
            logger.warning("[vote-notify] rich send failed | vote=%s | %s",
                           vote_id, reason)
            return "failed" if resolution != "late_unknown" else "cancelled"
        message_id = int(getattr(message, "message_id", 0) or 0)
        if message_id <= 0:
            resolution = await asyncio.to_thread(
                self._store.resolve_notification_dispatch, vote_id,
                token=dispatch_token, step=step, chunk_index=chunk_index,
                outcome="unknown", now=int(self._now()),
                error="no_message_id")
            return "cancelled" if resolution == "late_unknown" else "failed"
        resolution = await asyncio.to_thread(
            self._store.resolve_notification_dispatch, vote_id,
            token=dispatch_token, step=step, chunk_index=chunk_index,
            outcome="sent", now=int(self._now()), message_id=message_id)
        if resolution != "sent":
            # The finalizer abandoned the dispatch after its bounded wait: the
            # late message must never be reported as a valid delivery.
            await asyncio.to_thread(
                self._store.record_event, vote_id,
                "rich_notification_late_unknown", actor="system",
                detail=f"chunk={chunk_index} message={message_id} "
                       "late_after_terminal")
            return "cancelled"
        await asyncio.to_thread(
            self._store.record_event, vote_id, "rich_notification_sent",
            actor="system",
            detail=f"chunk={chunk_index} message={message_id}")
        await self._record_ledger(vote, html_text, message_id, chunk_index)
        if int(payload.get("chunk_count") or 1) > 1:
            await asyncio.to_thread(
                self._store.pace_notifications, int(row["chat_id"]),
                not_before=moment + CHUNK_INTERVAL_SECONDS)
        return "sent"

    async def _record_ledger(self, vote: Any, text: str, message_id: int,
                             chunk_index: int) -> None:
        """Provenance: the bot's own notification is never ordinary speech."""
        if self._db is None:
            return
        try:
            from services import bot_output_ledger as ledger
            await ledger.record_delivered_output(
                self._db, chat_id=int(vote.chat_id),
                tg_message_id=int(message_id), text=text,
                output_kind="rich_message",
                parent_message_ref=(f"tg:{int(vote.message_id)}"
                                    if vote.message_id else None),
                correlation_id=f"shop-vote-rich:{vote.vote_id}:{chunk_index}",
                source_feature="shop_vote_notification")
        except Exception:      # noqa: BLE001 — delivery already durable
            logger.warning("[vote-notify] ledger write failed | vote=%s",
                           getattr(vote, "vote_id", "?"), exc_info=True)

    async def settle_before_terminal(self, vote_id: str, *,
                                     reason: str = "vote_finalizing"
                                     ) -> dict[str, Any]:
        """Bounded wait for an in-flight transport call before terminal.

        The finalizer transitions the vote first (so no new dispatch can begin),
        then waits here for a known ``sent``/``failed``/``unknown`` resolution.
        A normal send finishes quickly; if the transport is still blocked after
        the bounded window, the dispatch is abandoned as unknown, pending chunks
        are cancelled and the late result can only be recorded as
        ``late_unknown`` (never ``rich_sent``).  No DB write lock is held while
        waiting or during the network call.
        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + float(self._dispatch_settle_seconds)
        while True:
            try:
                state = await asyncio.to_thread(
                    self._store.notification_dispatch_state, str(vote_id))
            except Exception:      # noqa: BLE001 — unreadable is not "done"
                state = {"state": "in_flight"}
            if not state or str(state.get("state") or "") != "in_flight":
                return state
            if loop.time() >= deadline:
                break
            await asyncio.sleep(0.05)
        abandoned = await asyncio.to_thread(
            self._store.abandon_notification_dispatch, str(vote_id),
            now=int(self._now()), reason="finalize_timeout")
        if abandoned:
            await asyncio.to_thread(
                self._store.cancel_notification_rows, str(vote_id),
                reason=reason, include_sending=False)
            await asyncio.to_thread(
                self._store.merge_notification_json, str(vote_id),
                {"rich_dispatch_abandoned": True, "rich_unknown": True})
            await asyncio.to_thread(
                self._store.record_event, str(vote_id),
                "rich_notification_dispatch_abandoned", actor="system",
                detail=f"reason={reason} wait={self._dispatch_settle_seconds}s")
        return {"state": "abandoned" if abandoned else "not_in_flight"}

    async def cancel(self, vote_id: str, *,
                     reason: str = "vote_terminal") -> int:
        cancelled = await asyncio.to_thread(
            self._store.cancel_notification_rows, str(vote_id),
            reason=reason, include_sending=True)
        if cancelled:
            await asyncio.to_thread(
                self._store.merge_notification_json, str(vote_id),
                {"rich_cancelled": True, "rich_cancel_reason": str(reason)})
        return int(cancelled)

    def coverage_for(self, vote_id: str) -> dict[str, Any]:
        """Diagnostics only; never a vote gate or a push metric."""
        vote = self._store.get(str(vote_id))
        if vote is None:
            return {}
        notification = (vote.notification
                        if isinstance(vote.notification, Mapping) else {})
        rich = notification.get("rich") if isinstance(
            notification.get("rich"), Mapping) else {}
        summary = self._store.notification_summary(str(vote_id), STEP_NOTIFY)
        rows = self._store.notification_rows(str(vote_id), STEP_NOTIFY)
        last_error = ""
        for row in rows:
            error = str(row.get("last_error") or "")
            if error:
                last_error = error
        return {
            "mode": _normalize_mode(notification.get("mode")),
            "mode_source": str(notification.get("mode_source") or ""),
            "pin_confirmed": bool(getattr(vote, "pinned_message_id", None)),
            "rich_planned": int(rich.get("planned") or 0),
            "rich_sent": bool(notification.get("rich_sent"))
            or int(summary.get("sent") or 0) > 0,
            "recipients": int(rich.get("recipients") or 0),
            "recipient_ids": list(rich.get("recipient_ids") or [])
            if isinstance(rich.get("recipient_ids"), (list, tuple)) else [],
            "roster_partial": bool(rich.get("roster_partial")),
            "roster": dict(rich.get("roster") or {})
            if isinstance(rich.get("roster"), Mapping) else {},
            "summary": summary,
            "last_error": last_error,
            "partial": bool(rich.get("roster_partial")),
        }


__all__ = [
    "DELIVERY_RICH", "MAX_RICH_BLOCKS", "MAX_RICH_CHARS", "MentionRecipient",
    "NOTIFY_MODE_KEY", "PIN_AND_MENTIONS", "PIN_ONLY", "RICH_CONTRACT",
    "RICH_TITLE", "RosterSnapshot", "STEP_NOTIFY",
    "ShopVoteNotificationCoordinator", "build_rich_chunks",
    "resolve_mention_recipients", "resolve_notification_mode",
]
