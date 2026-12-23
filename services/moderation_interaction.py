"""MODERATION-INTERACTION-CORE-01 — interaction semantics for moderation.

This module is deliberately *pure*: it owns no database handle, scheduler,
queue, worker, barrel of user phrases or second directive registry.  It turns a
structured moderation request plus the server-observed moderation state into a
typed decision, and it plans a long logical term as an ordered chain of finite
Telegram-sized sub-intervals.  The model interprets natural language; this
module only enforces the formal state machine around the structured decision.

Long logical terms
------------------
Telegram interprets an ``until_date`` above 366 days (or below 30 seconds) as a
*permanent* restriction.  A purchased logical term may legitimately be longer
than that, so it is represented as an ordered chain of sub-intervals, each
within the documented platform window, renewed through the existing durable
directive/task runner.  The term is never silently converted to permanent and a
single call is never allowed to exceed the platform window.

Canonical formulas
------------------
* accumulation: ``new_until = max(actual_current_until, execution_time)
  + purchased_duration`` on a compatible finite restriction;
* cancellation: a reverse action on an active restriction cancels the pending
  contribution and reverts the applied effect;
* override: a stronger action (ban over mute) supersedes the weaker effect so a
  stale background task cannot resurrect it;
* invalid repeat: an action that cannot change the state is never a paid effect.

Effect journal reconciliation
-----------------------------
The module also classifies the durable ``obligation_effects`` row plus the
``action_grant_usages`` consumption fact so a restart after a crash never
re-executes an effect that may already have reached Telegram.  It does not write
anything; the executor owns the transaction.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping

from services import obligation_model as obligations
from services import shop_catalog

#: Telegram's documented per-call ``until_date`` ceiling (one sub-interval).
SUB_INTERVAL_SECONDS = int(shop_catalog.MODERATION_MAX_DURATION_SECONDS)
#: Telegram's absolute platform floor for a native ``until_date``. It is
#: deliberately separate from the catalog sellable minimum (60 s): an already
#: frozen legacy 30-second intent is still representable for replay, while a
#: new purchase is bounded by ``shop_catalog.MODERATION_MIN_DURATION_SECONDS``.
MIN_DURATION_SECONDS = 30
#: Minimum length of a planned native sub-interval that will actually be sent
#: now. The executor's pre-send guard uses the same catalog bound, so the plan
#: must not leave a 30-59 s tail that would fail closed at renewal.
SEND_MIN_DURATION_SECONDS = int(shop_catalog.MODERATION_MIN_DURATION_SECONDS)
#: Representability ceiling of the product logical term (not a commercial cap).
MAX_LOGICAL_TERM_SECONDS = int(
    shop_catalog.MODERATION_MAX_LOGICAL_TERM_SECONDS)

# ── actions (formal capability ids, never user text) ──────────────────────
ACTION_MUTE = "mute"
ACTION_KICK = "kick"
ACTION_BAN = "ban"
ACTION_DELETE_MESSAGE = "delete_message"
ACTION_DELETE_NEW = "delete_new_messages"
ACTION_MEDIA_RESTRICT = "media_restrict"
ACTION_MEDIA_ALLOW = "media_allow"
ACTION_UNMUTE = "unmute"
ACTION_UNBAN = "unban"
ACTION_WARN = "warn"

#: Per-user send permissions that make a ``media_restrict`` a media-only
#: restriction while ordinary text messages stay allowed.  This is the single
#: formal contract shared by the executor, the live state port and the
#: restoration logic: it is a capability permission set, not a phrase list.
MEDIA_SEND_PERMISSION_FIELDS: tuple[str, ...] = (
    "can_send_audios",
    "can_send_documents",
    "can_send_photos",
    "can_send_videos",
    "can_send_video_notes",
    "can_send_voice_notes",
    "can_send_other_messages",
)

#: Actions whose native Telegram ``until_date`` is a real finite term and that
#: therefore participate in the ordered sub-interval plan/renewal chain.
FINITE_ACTIONS = frozenset({ACTION_MUTE, ACTION_BAN, ACTION_MEDIA_RESTRICT})
#: Capabilities that can be bought as an explicit indefinite term.  This is a
#: capability fact, not a product list: a later product declares its own
#: indefinite-capable actions through this primitive.  A media restriction is
#: one permission set with no ``until_date`` in its permanent form.
INDEFINITE_ACTIONS = frozenset(
    {ACTION_MUTE, ACTION_BAN, ACTION_MEDIA_RESTRICT, ACTION_DELETE_NEW})
#: Actions whose meaning survives the target being absent from the chat.
#: A voluntary leave does not cancel an approved ban or restriction; a
#: one-off kick is deliberately excluded (it must not become a permanent ban).
ABSENCE_DEFERRABLE_ACTIONS = frozenset(
    {ACTION_MUTE, ACTION_BAN, ACTION_MEDIA_RESTRICT})
REVERSE_ACTIONS = {
    ACTION_UNMUTE: ACTION_MUTE,
    ACTION_UNBAN: ACTION_BAN,
    ACTION_MEDIA_ALLOW: ACTION_MEDIA_RESTRICT,
}

# ── interaction outcomes (typed; the user-facing layer owns the wording) ──
OUTCOME_NEW = "new"
OUTCOME_INDEPENDENT = "independent"
OUTCOME_ACCUMULATED = "accumulated"
OUTCOME_EXTENDED = "extended"
OUTCOME_CANCELLED = "cancelled"
OUTCOME_OVERRIDDEN = "overridden"
OUTCOME_INVALID_REPEAT = "invalid_repeat"
OUTCOME_CLARIFICATION = "clarification"
OUTCOME_ALREADY_APPLIED = "already_applied"
OUTCOME_UNKNOWN = "unknown"
OUTCOME_FAILED = "failed"

#: Terminal effect-journal states and the reconciliation action they imply.
RECONCILE_EXECUTE = "execute"
RECONCILE_ALREADY_APPLIED = "already_applied"
RECONCILE_UNKNOWN = "unknown"
RECONCILE_FAILED = "failed"
RECONCILE_TERMINAL = "terminal"

#: Request modes.  ``add`` is the default accumulation; ``set`` replaces the
#: planned end (a shorter ``set`` is a clarification, never a silent downgrade);
#: ``cancel`` is a reverse action.
MODE_ADD = "add"
MODE_SET = "set"
MODE_CANCEL = "cancel"
REQUEST_MODES = frozenset({MODE_ADD, MODE_SET, MODE_CANCEL})

#: Reason codes (machine codes; never user prose).
REASON_TARGET_BANNED = "target_banned"
REASON_TARGET_NOT_MEMBER = "target_not_member"
#: The target is already under a different native restriction (a full
#: mute/ban).  Telegram stores one permission set per restricted member, so a
#: media request must not overwrite it; the media action is not executable.
REASON_TARGET_OTHER_RESTRICTION = "target_other_restriction"
REASON_ALREADY_INDEFINITE = "already_indefinite"
REASON_NOT_RESTRICTED = "not_restricted"
REASON_MESSAGE_ALREADY_DELETED = "message_already_deleted"
REASON_SHORTER_TERM = "shorter_term_requires_confirmation"
REASON_PARTIAL_CANCEL = "partial_cancel_requires_confirmation"
REASON_DURATION_REQUIRED = "duration_required"
REASON_DURATION_INVALID = "duration_invalid"
REASON_UNSUPPORTED_ACTION = "unsupported_action"
#: The capability itself cannot be bought as an indefinite term (kick/delete).
REASON_INDEFINITE_NOT_AVAILABLE = "indefinite_not_available"
#: An indefinite effect needs a server-validated indefinite authority; without
#: it a finite grant must never become a permanent Telegram call.
REASON_INDEFINITE_AUTHORITY_REQUIRED = "indefinite_authority_required"


def _now(now: float | int | None = None) -> int:
    return int(now if now is not None else time.time())


def _int_or_none(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Long-term sub-interval planning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SubInterval:
    """One finite Telegram restriction window."""

    index: int
    start: int
    end: int

    @property
    def duration(self) -> int:
        return max(0, int(self.end) - int(self.start))

    def as_dict(self) -> dict:
        return {"index": int(self.index), "start": int(self.start),
                "end": int(self.end)}


@dataclass(frozen=True)
class TermPlan:
    """An immutable ordered chain covering one logical moderation term."""

    logical_start: int
    logical_end: int
    logical_term_seconds: int
    sub_intervals: tuple[SubInterval, ...]
    plan_hash: str
    terms_version: int = 1
    sub_interval_seconds: int = SUB_INTERVAL_SECONDS

    @property
    def first(self) -> SubInterval:
        return self.sub_intervals[0]

    @property
    def last(self) -> SubInterval:
        return self.sub_intervals[-1]

    @property
    def count(self) -> int:
        return len(self.sub_intervals)

    def sub(self, index: int) -> SubInterval:
        if index < 0 or index >= len(self.sub_intervals):
            raise IndexError("sub-interval index out of range")
        return self.sub_intervals[index]

    def has_remaining(self, index: int) -> bool:
        return 0 <= int(index) < len(self.sub_intervals) - 1

    def terms(self) -> dict:
        """The frozen terms persisted with the order/directive."""
        return {
            "logical_start": int(self.logical_start),
            "logical_end": int(self.logical_end),
            "logical_term_seconds": int(self.logical_term_seconds),
            "sub_interval_max_seconds": int(self.sub_interval_seconds),
            "plan_hash": str(self.plan_hash),
            "terms_version": int(self.terms_version),
            "sub_intervals": [item.as_dict()
                              for item in self.sub_intervals],
        }

    def document(self) -> dict:
        """Canonical hashed document (absolute instants, no locale text)."""
        return {
            "kind": "moderation_term",
            "logical_start": int(self.logical_start),
            "logical_end": int(self.logical_end),
            "logical_term_seconds": int(self.logical_term_seconds),
            "sub_interval_seconds": int(self.sub_interval_seconds),
            "sub_intervals": [item.as_dict()
                              for item in self.sub_intervals],
        }


def _clean_sub_interval(sub_interval_seconds: int | None) -> int:
    value = _int_or_none(sub_interval_seconds)
    if value is None or value <= 0:
        return SUB_INTERVAL_SECONDS
    # One native Telegram call can never exceed the documented window.
    return min(int(value), SUB_INTERVAL_SECONDS)


def _build_plan(logical_start: int, logical_end: int, *,
                sub_interval_seconds: int | None = None,
                terms_version: int = 1) -> TermPlan:
    start = int(logical_start)
    end = int(logical_end)
    if end <= start:
        raise ValueError("logical term must end after it starts")
    step = _clean_sub_interval(sub_interval_seconds)
    intervals: list[SubInterval] = []
    cursor = start
    index = 0
    while cursor < end:
        stop = min(cursor + step, end)
        intervals.append(SubInterval(index=index, start=cursor, end=stop))
        cursor = stop
        index += 1
    # Telegram's hard floor is the same for every native call; a trailing slice
    # below it would be rejected by the executor (or, worse, interpreted as
    # permanent). Move the split point back so the final window is a valid
    # native interval while the preceding window stays <= one platform window.
    # If the preceding window is itself too short to give up that time, fold
    # the tail into one still-valid window instead of emitting a <30 s call.
    if len(intervals) >= 2 \
            and intervals[-1].duration < SEND_MIN_DURATION_SECONDS:
        last_start = end - SEND_MIN_DURATION_SECONDS
        previous = intervals[-2]
        if last_start - previous.start >= SEND_MIN_DURATION_SECONDS:
            intervals[-2] = SubInterval(
                index=previous.index, start=previous.start, end=last_start)
            intervals[-1] = SubInterval(
                index=intervals[-1].index, start=last_start, end=end)
        else:
            intervals[-2] = SubInterval(
                index=previous.index, start=previous.start, end=end)
            intervals.pop()
    plan = TermPlan(
        logical_start=start, logical_end=end,
        logical_term_seconds=end - start,
        sub_intervals=tuple(intervals), plan_hash="",
        terms_version=max(1, int(terms_version)),
        sub_interval_seconds=step)
    hashed = obligations.plan_hash(plan.document())
    return TermPlan(
        logical_start=plan.logical_start, logical_end=plan.logical_end,
        logical_term_seconds=plan.logical_term_seconds,
        sub_intervals=plan.sub_intervals, plan_hash=hashed,
        terms_version=plan.terms_version,
        sub_interval_seconds=plan.sub_interval_seconds)


def plan_subintervals(logical_term_seconds: int, now: float | int | None = None,
                      *, sub_interval_seconds: int | None = None,
                      terms_version: int = 1) -> TermPlan:
    """Plan a long logical term as ordered, non-overlapping sub-intervals.

    ``logical_term_seconds`` is the purchased term; ``now`` is the execution
    instant (the paid term is computed at execution, never at quote time).  The
    final sub-interval ends exactly at ``now + logical_term_seconds``.
    """
    duration = _int_or_none(logical_term_seconds)
    if duration is None or duration <= 0:
        raise ValueError("logical term must be positive")
    start = _now(now)
    return _build_plan(start, start + int(duration),
                       sub_interval_seconds=sub_interval_seconds,
                       terms_version=terms_version)


def plan_between(logical_start: int, logical_end: int, *,
                 sub_interval_seconds: int | None = None,
                 terms_version: int = 1) -> TermPlan:
    """Plan the chain for already frozen absolute bounds.

    Renewal recomputes the same chain from the persisted bounds, so a restart
    between sub-intervals produces the identical ordered plan and plan hash.
    """
    return _build_plan(logical_start, logical_end,
                       sub_interval_seconds=sub_interval_seconds,
                       terms_version=terms_version)


def renewal_end(*, logical_end: int, now: float | int | None = None,
                sub_interval_seconds: int | None = None) -> int:
    """End of the next renewal window: ``min(logical_end, now + sub)``."""
    moment = _now(now)
    step = _clean_sub_interval(sub_interval_seconds)
    return min(int(logical_end), moment + step)


def remaining_seconds(*, logical_end: int,
                      now: float | int | None = None) -> int:
    return max(0, int(logical_end) - _now(now))


def early_lift_disclosure(plan: TermPlan | None, *,
                          now: float | int | None = None,
                          last_applied_end: int | None = None) -> dict | None:
    """Disclose the physical early-lift window of a renewable long term.

    Telegram enforces only the restriction that is currently set.  If the bot
    is down (or the scheduler is idle) past ``last_applied_end``, the
    participant can write until the next sub-interval is applied.  The window is
    bounded by the sub-interval length, never by the whole logical term.  This
    returns a machine code + numbers; user-facing wording stays with the model.

    An indefinite term is applied once and has no renewal chain, so it has no
    early-lift window: ``plan=None`` returns ``None`` honestly.
    """
    if plan is None:
        return None
    moment = _now(now)
    end = _int_or_none(last_applied_end)
    if end is None:
        end = plan.first.end
    if moment <= int(end):
        return None
    remaining = remaining_seconds(logical_end=plan.logical_end, now=moment)
    if remaining <= 0:
        return None
    return {
        "code": "early_lift_risk",
        "last_applied_end": int(end),
        "gap_seconds": max(0, moment - int(end)),
        "remaining_seconds": remaining,
        "sub_interval_seconds": int(plan.sub_interval_seconds),
        "plan_hash": str(plan.plan_hash),
    }


# ---------------------------------------------------------------------------
# Moderation state and typed decisions
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ModerationState:
    """Server-observed moderation state of one target in one chat.

    ``mute_until``/``ban_until`` are absolute instants; ``None`` means the
    action is not active (or that the restriction is indefinite, distinguished
    by the matching ``*_indefinite`` flag).  The state is built from Telegram
    facts by the executor, never from user text.
    """

    member: bool = True
    muted: bool = False
    mute_until: int | None = None
    mute_indefinite: bool = False
    banned: bool = False
    ban_until: int | None = None
    ban_indefinite: bool = False
    deleted_message_ids: tuple[int, ...] = ()
    mute_contributions: tuple[int, ...] = ()
    #: The participant's current Telegram send permissions.  The executor
    #: snapshots this before a shop mute so an unmute can restore exactly the
    #: permissions the shop removed, without lifting an independent admin
    #: media restriction.
    send_permissions: Mapping[str, bool] = field(default_factory=dict)
    #: ``status == "restricted"`` (a per-user restriction exists).  Used to
    #: distinguish a media-only restriction from the chat's default send
    #: permissions for an ordinary member.
    restricted: bool = False
    #: Native ``until_date`` of a restricted member (finite term), and the
    #: explicit no-``until_date`` indefinite form.  Kept separately from
    #: mute/ban so a media-specific restriction never borrows another
    #: action's term.
    restriction_until: int | None = None
    restriction_indefinite: bool = False
    #: Exact Telegram `ChatMember.status` value observed for the target.
    #: ``kicked`` is the Bot API representation of ChatMemberBanned; a bare
    #: HTTP success or an absent target is never accepted as a permanent ban.
    member_status: str = ""

    def is_deleted(self, message_id: Any) -> bool:
        value = _int_or_none(message_id)
        return value is not None and value in {
            int(item) for item in self.deleted_message_ids}


@dataclass(frozen=True)
class ModerationRequest:
    """A structured action request (no natural-language parsing here)."""

    action: str
    duration_seconds: int | None = None
    indefinite: bool = False
    mode: str = MODE_ADD
    message_id: int | None = None
    #: The model/user explicitly confirmed a partial cancellation.
    partial_confirmed: bool = False
    #: An approved execution may apply a restriction to an absent target
    #: (Telegram call if allowed, otherwise durable deferred obligation).
    allow_absent: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "action", str(self.action or "").strip())
        mode = str(self.mode or MODE_ADD).strip()
        object.__setattr__(self, "mode",
                           mode if mode in REQUEST_MODES else MODE_ADD)


@dataclass(frozen=True)
class InteractionDecision:
    """Typed result of the interaction state machine."""

    outcome: str
    action: str
    reason: str = ""
    effective_until: int | None = None
    plan: TermPlan | None = None
    #: Effect resource keys that this action supersedes (must never re-apply).
    supersedes: tuple[str, ...] = ()
    #: Effect resource keys that this action reverts (applied effect removed).
    reverts: tuple[str, ...] = ()
    #: True when the new purchase contributes additional finite time.
    contribute: bool = False
    #: True when the executor must perform a native Telegram effect now.
    reapply: bool = True
    #: Explicit indefinite term: durable ``expires_at NULL``, never a
    #: far-future date or a 366-day substitute.
    indefinite: bool = False
    #: When a stronger native restriction occupies the same Telegram
    #: permission set, the independent effect must not be sent before this
    #: instant (the stronger restriction's real end). ``None`` = no wait.
    defer_until: int | None = None
    disclosure: Mapping[str, Any] | None = None

    @property
    def ok(self) -> bool:
        return self.outcome not in (OUTCOME_INVALID_REPEAT,
                                    OUTCOME_CLARIFICATION)

    @property
    def is_effect(self) -> bool:
        return self.reapply and self.ok

    def as_dict(self) -> dict:
        return {
            "outcome": self.outcome,
            "action": self.action,
            "reason": self.reason,
            "effective_until": self.effective_until,
            "plan_hash": (self.plan.plan_hash if self.plan else ""),
            "supersedes": list(self.supersedes),
            "reverts": list(self.reverts),
            "contribute": bool(self.contribute),
            "reapply": bool(self.reapply),
            "indefinite": bool(self.indefinite),
            "defer_until": (int(self.defer_until)
                            if self.defer_until is not None else None),
            "disclosure": dict(self.disclosure) if self.disclosure else None,
        }


def effective_until(*, current_until: int | None,
                    now: float | int | None,
                    duration_seconds: int) -> int:
    """``max(actual_current_until, execution_time) + purchased_duration``."""
    duration = _int_or_none(duration_seconds)
    if duration is None or duration <= 0:
        raise ValueError("purchased duration must be positive")
    moment = _now(now)
    current = _int_or_none(current_until)
    base = moment if current is None else max(int(current), moment)
    return base + int(duration)


def resource_key(chat_id: int, user_id: int, capability: str) -> str:
    """Deterministic resource key for the durable effect journal.

    One target/capability pair is the conflict unit, not the whole chat and not
    the product id.  Two mutes of the same participant conflict; mutes of
    different participants do not.  A mute and a ban are separate resources
    even on the same target; the ban's supersede decision, not a global lock,
    resolves that interaction.
    """
    return "moderation:%s:%s:%s" % (int(chat_id), int(user_id),
                                    str(capability or "").strip())


def message_resource_key(chat_id: int, message_id: int) -> str:
    """Resource key for one concrete message deletion.

    The message, not the author, is the affected resource: a repeated delete of
    the same message is a no-effect repeat, while deleting another message of
    the same author is independent.
    """
    return "moderation:%s:message:%s:delete_message" % (
        int(chat_id), int(message_id))


def cancel_effect_states(
        effects: Iterable[Mapping[str, Any]]) -> tuple[list[str], list[str]]:
    """Split active effects into (revert_keys, supersede_keys).

    ``pending`` never reached the external world, so it is superseded.  An
    ``applied``/``unknown`` effect may have reached Telegram, so it is reverted
    only after the reverse call (or reconciled as ``unknown`` if the reverse
    outcome is ambiguous).
    """
    revert: list[str] = []
    supersede: list[str] = []
    for item in effects or ():
        if not isinstance(item, Mapping):
            continue
        key = str(item.get("effect_key") or "")
        if not key:
            continue
        state = str(item.get("state") or "")
        if state == obligations.EFFECT_PENDING:
            supersede.append(key)
        elif state in (obligations.EFFECT_APPLIED, obligations.EFFECT_UNKNOWN):
            revert.append(key)
    return revert, supersede


def media_permissions_blocked(state: ModerationState) -> bool:
    """True when the target's observable send permissions block media."""
    media = state.send_permissions or {}
    return any(media.get(name) is False
               for name in MEDIA_SEND_PERMISSION_FIELDS if name in media)


def _active_mute_term(state: ModerationState, *,
                      now: int) -> tuple[bool, bool, int | None]:
    """``(active, indefinite, until)`` for the target's full text mute."""
    if not state.muted:
        return False, False, None
    if state.mute_indefinite:
        return True, True, None
    until = _int_or_none(state.mute_until)
    if until is not None and int(until) > int(now):
        return True, False, int(until)
    return False, False, None


def media_active(state: ModerationState, *,
                 now: int) -> tuple[bool, bool, int | None]:
    """``(active, indefinite, until)`` for the media action of this target.

    A full mute/ban already blocks media, but it is a *different* action with
    its own permission set.  Telegram keeps one restriction per member, so the
    media term is never borrowed from (or applied over) a mute/ban.
    """
    if state.muted or state.banned:
        return False, False, None
    if not state.restricted or not media_permissions_blocked(state):
        return False, False, None
    if state.restriction_indefinite:
        return True, True, None
    until = state.restriction_until
    if until is not None and int(until) > int(now):
        return True, False, int(until)
    return False, False, None


def _classify_media_indefinite(state: ModerationState,
                               request: ModerationRequest, *,
                               chat_id: int | None, user_id: int | None,
                               now: int) -> InteractionDecision:
    action = ACTION_MEDIA_RESTRICT
    if state.banned:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                   reason=REASON_TARGET_BANNED, reapply=False)
    if not state.member and not request.allow_absent:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                   reason=REASON_TARGET_NOT_MEMBER,
                                   reapply=False)
    active, indefinite, _until = media_active(state, now=now)
    if indefinite:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                   reason=REASON_ALREADY_INDEFINITE,
                                   reapply=False)
    mute_active, mute_indefinite, mute_end = _active_mute_term(state, now=now)
    if mute_active:
        if mute_indefinite:
            # A permanent full mute already blocks every media field forever;
            # a media restriction inside it changes no permission and must not
            # be sold as an independent effect.
            return InteractionDecision(
                OUTCOME_INVALID_REPEAT, action,
                reason=REASON_TARGET_OTHER_RESTRICTION, reapply=False,
                disclosure={"code": "fully_covered_by_mute",
                            "mute_indefinite": True})
        if state.restriction_indefinite:
            return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                       reason=REASON_ALREADY_INDEFINITE,
                                       reapply=False)
        # The finite mute ends; an indefinite media restriction then has an
        # independent remainder and must not overwrite the mute now.
        return InteractionDecision(
            OUTCOME_NEW, action, indefinite=True, contribute=True,
            reapply=False, defer_until=int(mute_end),
            disclosure={"code": "deferred_after_mute",
                        "mute_until": int(mute_end),
                        "indefinite": True})
    return InteractionDecision(
        OUTCOME_OVERRIDDEN if active else OUTCOME_NEW, action,
        indefinite=True, contribute=True, reapply=True)


def _classify_media_finite(state: ModerationState,
                           request: ModerationRequest, *,
                           chat_id: int | None, user_id: int | None,
                           now: int) -> InteractionDecision:
    duration, reason = _validate_duration(request)
    if reason:
        return InteractionDecision(OUTCOME_CLARIFICATION,
                                   ACTION_MEDIA_RESTRICT,
                                   reason=reason, reapply=False)
    assert duration is not None
    action = ACTION_MEDIA_RESTRICT
    if state.banned:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                   reason=REASON_TARGET_BANNED, reapply=False)
    if not state.member and not request.allow_absent:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                   reason=REASON_TARGET_NOT_MEMBER,
                                   reapply=False)
    active, indefinite, current_until = media_active(state, now=now)
    if indefinite:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                   reason=REASON_ALREADY_INDEFINITE,
                                   reapply=False)
    mute_active, mute_indefinite, mute_end = _active_mute_term(state, now=now)
    if mute_active:
        # A media call while a full mute is active would overwrite the mute's
        # permission set and silently open text.  Never send it.  Compare the
        # agreed media term with the mute's real end: a fully absorbed term is
        # refused (no independent effect), while a longer term carries a real
        # independent remainder that starts when the mute expires.
        if mute_indefinite:
            return InteractionDecision(
                OUTCOME_INVALID_REPEAT, action,
                reason=REASON_TARGET_OTHER_RESTRICTION, reapply=False,
                disclosure={"code": "fully_covered_by_mute",
                            "mute_indefinite": True})
        if state.restriction_indefinite:
            return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                       reason=REASON_ALREADY_INDEFINITE,
                                       reapply=False)
        hidden_end = None
        if mute_end is not None and state.restriction_until is not None \
                and int(state.restriction_until) > int(mute_end):
            # A durable media obligation folded into the state by
            # ``with_durable_term`` can outlast the native mute window.
            hidden_end = int(state.restriction_until)
        if request.mode == MODE_SET:
            target_end = int(now) + int(duration)
            if hidden_end is not None and hidden_end > target_end:
                return InteractionDecision(
                    OUTCOME_CLARIFICATION, action,
                    reason=REASON_SHORTER_TERM,
                    effective_until=target_end, reapply=False)
        else:
            target_end = effective_until(
                current_until=hidden_end, now=now,
                duration_seconds=duration)
        if int(target_end) <= int(mute_end):
            return InteractionDecision(
                OUTCOME_INVALID_REPEAT, action,
                reason=REASON_TARGET_OTHER_RESTRICTION, reapply=False,
                disclosure={"code": "fully_covered_by_mute",
                            "mute_until": int(mute_end),
                            "requested_until": int(target_end)})
        plan = plan_between(now, target_end)
        return InteractionDecision(
            OUTCOME_EXTENDED if hidden_end is not None else OUTCOME_NEW,
            action, effective_until=target_end, plan=plan,
            contribute=True, reapply=False, defer_until=int(mute_end),
            disclosure={"code": "deferred_after_mute",
                        "mute_until": int(mute_end),
                        "effective_until": int(target_end),
                        "independent_seconds": int(target_end - mute_end)})
    if request.mode == MODE_SET:
        target_end = now + int(duration)
        if active and current_until is not None and current_until > target_end:
            return InteractionDecision(
                OUTCOME_CLARIFICATION, action,
                reason=REASON_SHORTER_TERM, effective_until=target_end,
                reapply=False)
        plan = plan_between(now, target_end)
        return InteractionDecision(
            OUTCOME_NEW if not active else OUTCOME_OVERRIDDEN, action,
            effective_until=target_end, plan=plan, reapply=True)
    target_end = effective_until(
        current_until=current_until if active else None, now=now,
        duration_seconds=duration)
    plan = plan_between(now, target_end)
    return InteractionDecision(
        OUTCOME_ACCUMULATED if active else OUTCOME_NEW, action,
        effective_until=target_end, plan=plan, contribute=True, reapply=True)


def _classify_media_allow(state: ModerationState,
                          request: ModerationRequest, *,
                          chat_id: int | None, user_id: int | None,
                          now: int) -> InteractionDecision:
    action = ACTION_MEDIA_ALLOW
    if (not state.member and not request.allow_absent) or state.banned:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                   reason=REASON_TARGET_NOT_MEMBER,
                                   reapply=False)
    active, _indefinite, _until = media_active(state, now=now)
    if not active:
        # A full mute/ban is a different action; its permission set is not a
        # shop media restriction and must not be lifted by a media purchase.
        return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                   reason=REASON_NOT_RESTRICTED,
                                   reapply=False)
    key = (resource_key(chat_id, user_id, ACTION_MEDIA_RESTRICT)
           if chat_id is not None and user_id is not None else "")
    return InteractionDecision(
        OUTCOME_CANCELLED, action, effective_until=now,
        reverts=(key,) if key else (), contribute=False, reapply=True)


def _classify_indefinite(state: ModerationState, request: ModerationRequest,
                         *, chat_id: int | None, user_id: int | None,
                         now: int) -> InteractionDecision:
    """Classify an explicit indefinite mute/ban against the observed state.

    The term is first-class here: the decision carries ``indefinite=True`` and
    never a fabricated duration/end.  Invalid repeats (already indefinite,
    banned target, non-member) stay typed and are not paid effects.  A ban
    dominates an active mute; an indefinite term supersedes any prior finite
    obligation on the same resource so a stale renewal cannot resurrect it.
    """
    action = request.action
    if action not in INDEFINITE_ACTIONS:
        return InteractionDecision(
            OUTCOME_CLARIFICATION, action,
            reason=REASON_INDEFINITE_NOT_AVAILABLE, reapply=False)
    capability = action
    mute_active = state.muted and (
        state.mute_indefinite or int(state.mute_until or 0) > now)
    ban_active = state.banned and (
        state.ban_indefinite or int(state.ban_until or 0) > now)
    mute_key = (resource_key(chat_id, user_id, ACTION_MUTE)
                if chat_id is not None and user_id is not None else "")
    if capability == ACTION_MUTE:
        if ban_active:
            return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                       reason=REASON_TARGET_BANNED,
                                       reapply=False)
        if not state.member and not request.allow_absent:
            return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                       reason=REASON_TARGET_NOT_MEMBER,
                                       reapply=False)
        if state.mute_indefinite:
            return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                       reason=REASON_ALREADY_INDEFINITE,
                                       reapply=False)
        return InteractionDecision(
            OUTCOME_OVERRIDDEN if mute_active else OUTCOME_NEW, capability,
            indefinite=True, contribute=True, reapply=True)
    # ban
    if not state.member and not state.banned and not request.allow_absent:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                   reason=REASON_TARGET_NOT_MEMBER,
                                   reapply=False)
    if state.ban_indefinite:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                   reason=REASON_ALREADY_INDEFINITE,
                                   reapply=False)
    supersedes = (mute_key,) if mute_active and mute_key else ()
    return InteractionDecision(
        OUTCOME_OVERRIDDEN if (ban_active or supersedes) else OUTCOME_NEW,
        capability, indefinite=True, supersedes=supersedes,
        contribute=True, reapply=True)


def _validate_duration(request: ModerationRequest) -> tuple[int | None, str]:
    duration = _int_or_none(request.duration_seconds)
    if request.indefinite:
        return None, ""
    if request.action not in FINITE_ACTIONS:
        return duration, ""
    if duration is None:
        return None, REASON_DURATION_REQUIRED
    if duration < MIN_DURATION_SECONDS:
        return None, REASON_DURATION_INVALID
    return duration, ""


def _classify_reverse(state: ModerationState, request: ModerationRequest,
                      *, chat_id: int | None, user_id: int | None,
                      now: int) -> InteractionDecision:
    if request.action == ACTION_UNMUTE:
        capability = ACTION_MUTE
        active = state.muted and (
            state.mute_indefinite or int(state.mute_until or 0) > now)
    elif request.action == ACTION_UNBAN:
        capability = ACTION_BAN
        active = state.banned and (
            state.ban_indefinite or int(state.ban_until or 0) > now)
    else:                                  # pragma: no cover - guarded
        return InteractionDecision(OUTCOME_INVALID_REPEAT, request.action,
                                   reason=REASON_UNSUPPORTED_ACTION,
                                   reapply=False)
    key = (resource_key(chat_id, user_id, capability)
           if chat_id is not None and user_id is not None else "")
    if not active:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, request.action,
                                   reason=REASON_NOT_RESTRICTED, reapply=False)
    return InteractionDecision(
        OUTCOME_CANCELLED, request.action, effective_until=now,
        reverts=(key,) if key else (), contribute=False, reapply=True)


def _classify_finite(state: ModerationState, request: ModerationRequest,
                     *, chat_id: int | None, user_id: int | None,
                     now: int) -> InteractionDecision:
    duration, reason = _validate_duration(request)
    if reason:
        return InteractionDecision(OUTCOME_CLARIFICATION, request.action,
                                   reason=reason, reapply=False)
    assert duration is not None
    capability = request.action
    mute_active = state.muted and (
        state.mute_indefinite or int(state.mute_until or 0) > now)
    ban_active = state.banned and (
        state.ban_indefinite or int(state.ban_until or 0) > now)
    if capability == ACTION_MUTE:
        if ban_active:
            # A mute on a banned participant cannot change the state; a ban
            # overrides a mute, not the other way around.
            return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                       reason=REASON_TARGET_BANNED,
                                       reapply=False)
        if not state.member and not request.allow_absent:
            return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                       reason=REASON_TARGET_NOT_MEMBER,
                                       reapply=False)
        if state.mute_indefinite:
            return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                       reason=REASON_ALREADY_INDEFINITE,
                                       reapply=False)
        if request.mode == MODE_SET:
            target_end = now + int(duration)
            if mute_active and state.mute_until is not None \
                    and int(state.mute_until) > target_end:
                return InteractionDecision(
                    OUTCOME_CLARIFICATION, capability,
                    reason=REASON_SHORTER_TERM, effective_until=target_end,
                    reapply=False)
            return InteractionDecision(
                OUTCOME_OVERRIDDEN, capability, effective_until=target_end,
                plan=plan_between(now, target_end), reapply=True)
        # add: the canonical accumulation formula.
        target_end = effective_until(current_until=state.mute_until,
                                     now=now, duration_seconds=duration)
        plan = plan_between(now, target_end)
        if mute_active:
            return InteractionDecision(
                OUTCOME_ACCUMULATED, capability, effective_until=target_end,
                plan=plan, contribute=True, reapply=True)
        return InteractionDecision(
            OUTCOME_EXTENDED if state.muted else OUTCOME_NEW, capability,
            effective_until=target_end, plan=plan, contribute=True,
            reapply=True)
    # ban
    if not state.member and not state.banned and not request.allow_absent:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                   reason=REASON_TARGET_NOT_MEMBER,
                                   reapply=False)
    if state.ban_indefinite:
        return InteractionDecision(OUTCOME_INVALID_REPEAT, capability,
                                   reason=REASON_ALREADY_INDEFINITE,
                                   reapply=False)
    if request.mode == MODE_SET:
        target_end = now + int(duration)
        if ban_active and state.ban_until is not None \
                and int(state.ban_until) > target_end:
            return InteractionDecision(
                OUTCOME_CLARIFICATION, capability,
                reason=REASON_SHORTER_TERM, effective_until=target_end,
                reapply=False)
        supersedes = ()
        if mute_active:
            supersedes = (resource_key(chat_id, user_id, ACTION_MUTE),)
        return InteractionDecision(
            OUTCOME_OVERRIDDEN, capability, effective_until=target_end,
            plan=plan_between(now, target_end), supersedes=supersedes,
            reapply=True)
    target_end = effective_until(current_until=state.ban_until, now=now,
                                 duration_seconds=duration)
    plan = plan_between(now, target_end)
    supersedes: tuple[str, ...] = ()
    if mute_active:
        # Ban dominance: an active mute must not be resurrected by its stale
        # background task after the ban is lifted.
        supersedes = (resource_key(chat_id, user_id, ACTION_MUTE),)
    if ban_active:
        return InteractionDecision(
            OUTCOME_ACCUMULATED, capability, effective_until=target_end,
            plan=plan, supersedes=supersedes, contribute=True, reapply=True)
    return InteractionDecision(
        OUTCOME_OVERRIDDEN if supersedes else
        (OUTCOME_EXTENDED if state.banned else OUTCOME_NEW),
        capability, effective_until=target_end, plan=plan,
        supersedes=supersedes, contribute=True, reapply=True)


def classify(*, state: ModerationState, request: ModerationRequest,
             chat_id: int | None = None, user_id: int | None = None,
             now: float | int | None = None) -> InteractionDecision:
    """Classify one structured moderation request against the actual state."""
    moment = _now(now)
    action = str(request.action or "")
    if request.mode == MODE_CANCEL and action in FINITE_ACTIONS:
        if action == ACTION_MUTE:
            reverse = ACTION_UNMUTE
        elif action == ACTION_BAN:
            reverse = ACTION_UNBAN
        else:
            return _classify_media_allow(
                state, ModerationRequest(action=ACTION_MEDIA_ALLOW,
                                         mode=MODE_CANCEL),
                chat_id=chat_id, user_id=user_id, now=moment)
        return _classify_reverse(
            state, ModerationRequest(action=reverse, mode=MODE_CANCEL),
            chat_id=chat_id, user_id=user_id, now=moment)
    if action == ACTION_MEDIA_ALLOW:
        return _classify_media_allow(
            state, request, chat_id=chat_id, user_id=user_id, now=moment)
    if action == ACTION_MEDIA_RESTRICT:
        if request.indefinite:
            return _classify_media_indefinite(
                state, request, chat_id=chat_id, user_id=user_id, now=moment)
        return _classify_media_finite(
            state, request, chat_id=chat_id, user_id=user_id, now=moment)
    if action in REVERSE_ACTIONS:
        return _classify_reverse(state, request, chat_id=chat_id,
                                 user_id=user_id, now=moment)
    if request.indefinite and action not in INDEFINITE_ACTIONS:
        # The capability genuinely has no permanent executor; do not pretend.
        return InteractionDecision(
            OUTCOME_CLARIFICATION, action,
            reason=REASON_INDEFINITE_NOT_AVAILABLE, reapply=False)
    if action in FINITE_ACTIONS and request.indefinite:
        return _classify_indefinite(state, request, chat_id=chat_id,
                                    user_id=user_id, now=moment)
    if action in FINITE_ACTIONS:
        return _classify_finite(state, request, chat_id=chat_id,
                                user_id=user_id, now=moment)
    if action == ACTION_DELETE_MESSAGE:
        if state.is_deleted(request.message_id):
            return InteractionDecision(
                OUTCOME_INVALID_REPEAT, action,
                reason=REASON_MESSAGE_ALREADY_DELETED, reapply=False)
        return InteractionDecision(OUTCOME_NEW, action, reapply=True)
    if action == ACTION_KICK:
        if not state.member:
            if request.allow_absent and not state.banned \
                    and not state.restricted:
                # The approved one-shot kick is already fulfilled by the
                # target's absence; it must never become a deferred ban.
                return InteractionDecision(OUTCOME_ALREADY_APPLIED, action,
                                           reason=REASON_TARGET_NOT_MEMBER,
                                           reapply=True)
            return InteractionDecision(OUTCOME_INVALID_REPEAT, action,
                                       reason=REASON_TARGET_NOT_MEMBER,
                                       reapply=False)
        return InteractionDecision(OUTCOME_NEW, action, reapply=True)
    if action == ACTION_DELETE_NEW:
        return InteractionDecision(
            OUTCOME_NEW, action, indefinite=bool(request.indefinite),
            reapply=True)
    if action == ACTION_WARN:
        return InteractionDecision(OUTCOME_NEW, action, reapply=True)
    return InteractionDecision(OUTCOME_CLARIFICATION, action,
                               reason=REASON_UNSUPPORTED_ACTION,
                               reapply=False)


# ---------------------------------------------------------------------------
# Crash-window reconciliation (journal state + consumption fact)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ReconcileDecision:
    action: str
    reason: str = ""
    effect_state: str = ""

    @property
    def may_execute(self) -> bool:
        return self.action == RECONCILE_EXECUTE

    @property
    def applied(self) -> bool:
        return self.action == RECONCILE_ALREADY_APPLIED


def reconcile_effect(*, journal_state: str | None,
                     consumed: bool,
                     has_effect_key: bool = True) -> ReconcileDecision:
    """Decide what a restart may do with a durable effect marker.

    Ordering: ``pending`` is written before the grant consumption, then the
    external effect, then ``applied``.  The consumption fact disambiguates a
    crash between those steps:

    * no journal row -> fresh execution is allowed (the caller writes pending);
    * ``pending`` + not consumed -> the crash was before the effect; the same
      operation may safely consume and execute once;
    * ``pending`` + consumed -> the effect may already have happened; never
      execute again, resolve honestly as ``unknown``;
    * ``applied`` -> idempotent success without a second effect;
    * ``unknown`` -> no blind retry;
    * ``failed``/``superseded``/``reverted`` -> terminal, no execution.
    """
    state = str(journal_state or "")
    if not state:
        if not has_effect_key:
            return ReconcileDecision(RECONCILE_TERMINAL, "effect_key_missing")
        return ReconcileDecision(RECONCILE_EXECUTE)
    if state == obligations.EFFECT_APPLIED:
        return ReconcileDecision(RECONCILE_ALREADY_APPLIED, "",
                                 obligations.EFFECT_APPLIED)
    if state == obligations.EFFECT_UNKNOWN:
        return ReconcileDecision(RECONCILE_UNKNOWN, "effect_outcome_unknown",
                                 obligations.EFFECT_UNKNOWN)
    if state == obligations.EFFECT_FAILED:
        return ReconcileDecision(RECONCILE_FAILED, "effect_failed",
                                 obligations.EFFECT_FAILED)
    if state in (obligations.EFFECT_SUPERSEDED, obligations.EFFECT_REVERTED):
        return ReconcileDecision(RECONCILE_TERMINAL, "effect_terminal", state)
    if state == obligations.EFFECT_PENDING:
        if consumed:
            return ReconcileDecision(RECONCILE_UNKNOWN,
                                     "effect_outcome_unknown",
                                     obligations.EFFECT_PENDING)
        return ReconcileDecision(RECONCILE_EXECUTE)
    return ReconcileDecision(RECONCILE_TERMINAL, "effect_state_unknown", state)


__all__ = [
    "SUB_INTERVAL_SECONDS", "MIN_DURATION_SECONDS",
    "SEND_MIN_DURATION_SECONDS", "MAX_LOGICAL_TERM_SECONDS",
    "ACTION_MUTE", "ACTION_KICK", "ACTION_BAN", "ACTION_DELETE_MESSAGE",
    "ACTION_DELETE_NEW", "ACTION_MEDIA_RESTRICT", "ACTION_MEDIA_ALLOW",
    "ACTION_UNMUTE", "ACTION_UNBAN", "ACTION_WARN",
    "FINITE_ACTIONS", "INDEFINITE_ACTIONS", "REVERSE_ACTIONS", "REQUEST_MODES",
    "MEDIA_SEND_PERMISSION_FIELDS",
    "MODE_ADD", "MODE_SET", "MODE_CANCEL",
    "OUTCOME_NEW", "OUTCOME_INDEPENDENT", "OUTCOME_ACCUMULATED",
    "OUTCOME_EXTENDED", "OUTCOME_CANCELLED", "OUTCOME_OVERRIDDEN",
    "OUTCOME_INVALID_REPEAT", "OUTCOME_CLARIFICATION",
    "OUTCOME_ALREADY_APPLIED", "OUTCOME_UNKNOWN", "OUTCOME_FAILED",
    "RECONCILE_EXECUTE", "RECONCILE_ALREADY_APPLIED", "RECONCILE_UNKNOWN",
    "RECONCILE_FAILED", "RECONCILE_TERMINAL",
    "REASON_TARGET_BANNED", "REASON_TARGET_NOT_MEMBER",
    "REASON_TARGET_OTHER_RESTRICTION", "REASON_ALREADY_INDEFINITE",
    "REASON_NOT_RESTRICTED",
    "REASON_MESSAGE_ALREADY_DELETED", "REASON_SHORTER_TERM",
    "REASON_PARTIAL_CANCEL", "REASON_DURATION_REQUIRED",
    "REASON_DURATION_INVALID", "REASON_UNSUPPORTED_ACTION",
    "REASON_INDEFINITE_NOT_AVAILABLE", "REASON_INDEFINITE_AUTHORITY_REQUIRED",
    "ABSENCE_DEFERRABLE_ACTIONS",
    "SubInterval", "TermPlan", "ModerationState", "ModerationRequest",
    "InteractionDecision", "ReconcileDecision",
    "plan_subintervals", "plan_between", "renewal_end", "remaining_seconds",
    "early_lift_disclosure", "effective_until", "resource_key",
    "message_resource_key", "cancel_effect_states", "classify",
    "reconcile_effect",
]
